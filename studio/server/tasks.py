"""生成、渲染与后台任务恢复。"""
from __future__ import annotations

import fcntl
import hashlib
import heapq
import json
import os
import re
import threading
import time
import traceback
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from weakref import WeakValueDictionary

from . import execution, session_runtime
from .sandbox import FsSandbox
from .common import (ROOT, SESSIONS_DIR, TASKS_DIR,
                     SID_RE, append_jsonl, ensure_dirs, find_data_file,
                     invalidate_path, job_download_name, now, now_ts, pool_closed_error,
                     read_json, rel, run_vk, session_dir, vk_work_dir,
                     write_json)

_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="vktask")
_shell_pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="studio-shell")
_agent_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="studio-subagent")
_gen_pool = ThreadPoolExecutor(max_workers=64, thread_name_prefix="vkgen")
_render_pool = ThreadPoolExecutor(max_workers=16, thread_name_prefix="vkrender")
_ACTIVE_TASKS: set[str] = set()
NATIVE_TYPES = frozenset({"shell", "agent"})


def is_active(tid: str) -> bool:
    with _TASK_MT_LOCK:
        return tid in _ACTIVE_TASKS


# ── 状态读写 ──────────────────────────────────────────────────────────
_TASK_ID = re.compile(r'[A-Za-z0-9_-]{1,128}\Z')
_TASK_SESSION_ID = re.compile(r'(?:generate|render|shell|agent)-((?:vk-)?\d{6}-\d{4}-[0-9a-f]{4}|(?:\d{6}-\d{4}-)?[0-9a-f]{12})-[0-9a-f]{32}\Z')


def task_path(tid: str) -> Path:
    if not isinstance(tid, str) or not _TASK_ID.fullmatch(tid):
        raise ValueError('任务编号无效')
    return TASKS_DIR / f"{tid}.json"


def _task_id(kind: str, detail: dict, token: str) -> str:
    sids = detail.get('session_ids') or []
    sid = sids[0] if sids and SID_RE.fullmatch(str(sids[0])) else ''
    return f'{kind}-{sid}-{token}' if sid and (kind in ('generate', 'render') or kind in NATIVE_TYPES) else f'{kind}-{token}'


def session_task_ids(sid: str, *, strict: bool = False) -> list[str]:
    directory = session_dir(sid)
    refs = read_json(directory / 'tasks.json', [], strict=strict) if directory else []
    return [ref['id'] if isinstance(ref, dict) else ref for ref in refs]


def session_tasks(sid: str, *, strict: bool = False) -> list[dict]:
    directory = session_dir(sid)
    refs = read_json(directory / 'tasks.json', [], strict=strict) if directory else []
    return [t for ref in refs if (t := get_task(ref, strict=strict))]


def _saved_task(tid: str, *, strict: bool = False) -> dict | None:
    match = _TASK_SESSION_ID.fullmatch(tid)
    if not match:
        return None
    directory = session_dir(match[1])
    refs = read_json(directory / 'tasks.json', [], strict=strict) if directory else []
    return next((ref for ref in refs if isinstance(ref, dict) and ref.get('id') == tid), None)


def get_task(tid: str | dict, *, strict: bool = False) -> dict | None:
    """运行态读本机；终态从内存或编号指定的会话读取，不搜索任务库。"""
    if isinstance(tid, dict):
        return deepcopy(tid)
    with _TASK_MT_LOCK:
        _task_root_locked()
        f = task_path(tid)
        root_version = _TASK_ROOT_VERSION
        hit = _TASK_TERM_MEMO.get(tid)
        version = _TASK_VERSION.get(f)
        generation = _TASK_GENERATION
    if hit is not None:
        return deepcopy(hit)
    t = read_json(f, strict=strict) or _saved_task(tid, strict=strict)
    # 仅精确读取升级前编号；不发现或恢复共享盘的历史任务。
    if not t and re.fullmatch(r'[a-z]+-[0-9a-f]{32}', tid):
        t = read_json(ROOT / 'production/studio/tasks' / f'{tid}.json', strict=strict)
    if t and t.get("status") in ("collected", "done", "failed", "error") \
            and (_age_seconds(t.get('updated')) or 0) < _TASK_IDLE_S \
            and not (t.get("detail") or {}).get("redriven"):
        doc = deepcopy(t)
        with _TASK_MT_LOCK:
            if (_TASK_ROOT_VERSION == root_version and TASKS_DIR == f.parent
                    and _TASK_VERSION.get(f) == version
                    and (version is not None or _TASK_GENERATION == generation)):
                if len(_TASK_TERM_MEMO) > 8192:
                    _TASK_TERM_MEMO.clear()   # 有界：超限整体重建一次
                _TASK_TERM_MEMO[tid] = doc
    return t


def published_delivery_tasks(items: list[dict]) -> list[dict]:
    """旧调用方只取最后一条 render：交付视图只保留最新已发布任务。"""
    published = [task for task in items if task.get('type') == 'render'
                 and task.get('status') == 'done' and (task.get('result') or {}).get('url')]
    latest = max(published, key=lambda task: str(task.get('updated') or ''), default=None)
    return [latest] if latest is not None else []


_TASK_TERM_MEMO: dict[str, dict] = {}
_TASK_LOG_MEMO: dict[str, list[dict]] = {}
_TASK_IDLE_S = 3600


class _TaskOrder:
    """按 mtime 的带位置索引小顶堆：每文件一项，无惰性删除/tombstone。

    单条更新/删除 O(log N)，取头部 O(K log K)，不复制或排序全历史。
    调用方持 _TASK_MT_LOCK；相同 mtime 按路径稳定打破平局。
    """
    def __init__(self):
        self.heap: list[tuple[int, Path]] = []
        self.positions: dict[Path, int] = {}

    def _swap(self, a: int, b: int) -> None:
        self.heap[a], self.heap[b] = self.heap[b], self.heap[a]
        self.positions[self.heap[a][1]] = a
        self.positions[self.heap[b][1]] = b

    def _repair(self, i: int) -> None:
        while i and self.heap[i] < self.heap[(i - 1) // 2]:
            parent = (i - 1) // 2
            self._swap(i, parent)
            i = parent
        while 2 * i + 1 < len(self.heap):
            child = 2 * i + 1
            if child + 1 < len(self.heap) and self.heap[child + 1] < self.heap[child]:
                child += 1
            if self.heap[i] <= self.heap[child]:
                break
            self._swap(i, child)
            i = child

    def update(self, f: Path, mt: int) -> None:
        i = self.positions.get(f)
        if i is None:
            i = len(self.heap)
            self.positions[f] = i
            self.heap.append((-mt, f))
        else:
            self.heap[i] = (-mt, f)
        self._repair(i)

    def remove(self, f: Path) -> None:
        i = self.positions.pop(f, None)
        if i is None:
            return
        last = self.heap.pop()
        if i < len(self.heap):
            self.heap[i] = last
            self.positions[last[1]] = i
            self._repair(i)

    def head(self, n: int) -> list[Path]:
        pending = [(self.heap[0], 0)] if self.heap and n > 0 else []
        out = []
        while pending and len(out) < n:
            (_, f), i = heapq.heappop(pending)
            out.append(f)
            for child in (2 * i + 1, 2 * i + 2):
                if child < len(self.heap):
                    heapq.heappush(pending, (self.heap[child], child))
        return out


_TASK_MT: dict[Path, int] = {}       # 已知任务文件 → mtime_ns
_TASK_ORDER = _TaskOrder()
_TASK_DOC: dict[Path, dict] = {}
_TASK_HEAD_PATHS: list[Path] = []
_TASK_VERSION: dict[Path, int] = {}  # 仅已知/待复核文件；删除时移除，重建分配新 token
_TASK_GENERATION = 0
_TASK_ROOT = TASKS_DIR
_TASK_ROOT_VERSION = 0
_TASK_MT_LOCK = threading.Lock()
_WRITE_LOCKS: WeakValueDictionary = WeakValueDictionary()


def _write_lock(kind: str, identifier: str = ""):
    """只串行同一资源的写入；读者依靠原子文件替换，不等写锁。"""
    key = (TASKS_DIR, kind, identifier)
    with _TASK_MT_LOCK:
        lock = _WRITE_LOCKS.get(key)
        if lock is None:
            lock = threading.RLock()
            _WRITE_LOCKS[key] = lock
        return lock


def _task_root_locked() -> None:
    """根路径切换隔离（含测试临时目录）；持索引锁，不做文件 I/O。"""
    global _TASK_ROOT, _TASK_ROOT_VERSION, _TASK_HEAD_PATHS
    global _LIVE_LOADED
    if _TASK_ROOT == TASKS_DIR:
        return
    _TASK_ROOT = TASKS_DIR
    _TASK_ROOT_VERSION += 1
    _TASK_MT.clear()
    _TASK_ORDER.heap.clear()
    _TASK_ORDER.positions.clear()
    _TASK_VERSION.clear()
    _TASK_DOC.clear()
    _TASK_HEAD_PATHS = []
    _TASK_TERM_MEMO.clear()
    _TASK_LOG_MEMO.clear()
    _LIVE.clear()
    _LIVE_LOADED = False
    with _TASK_SNAP_LOCK:
        _TASK_SNAP.update({"ready": False, "items": []})


def _task_version_locked(f: Path) -> int:
    global _TASK_GENERATION
    _TASK_GENERATION += 1
    _TASK_VERSION[f] = _TASK_GENERATION
    return _TASK_GENERATION


def _task_forget_locked(f: Path) -> None:
    # 调用者持索引锁；删除不能被在途 stat/read 回填。
    _TASK_MT.pop(f, None)
    _TASK_ORDER.remove(f)
    _TASK_VERSION.pop(f, None)
    _TASK_DOC.pop(f, None)
    _TASK_TERM_MEMO.pop(f.stem, None)
    _TASK_LOG_MEMO.pop(f.stem, None)


def _task_publish_locked(*, ready: bool = False) -> None:
    global _TASK_HEAD_PATHS
    _TASK_HEAD_PATHS = _TASK_ORDER.head(_TASK_SNAP_N)
    head = set(_TASK_HEAD_PATHS)
    for f in list(_TASK_DOC):  # 头部窗口和在途任务；取消不依赖展示窗口或磁盘扫描。
        if f not in head and f.stem not in _ACTIVE_TASKS:
            _TASK_DOC.pop(f)
    items = [_TASK_DOC[f] for f in _TASK_HEAD_PATHS if f in _TASK_DOC]
    with _TASK_SNAP_LOCK:  # 锁顺序：MT → SNAP；请求只拿 SNAP
        _TASK_SNAP["items"] = items
        if ready:
            _TASK_SNAP["ready"] = True


_TASK_SNAP: dict = {"ready": False, "items": []}   # 受控写发布的内存快照
_TASK_SNAP_LOCK = threading.Lock()
_TASK_BG_LOCK = threading.Lock()
_COLLECT_INTERVAL_S = 8.0   # 生成驱动轮（collect）轮询间隔（测试可 monkeypatch 加速）
_TASK_SNAP_N = 200          # 快照维护头部 N 条（调用方最多用 100）


def list_tasks(limit: int = 100, job: str | None = None) -> list[dict]:
    """按更新时间返回本实例最近一小时的任务快照；job 只保留该工单的任务
    （工单页按工单轮询，不整表传输；过滤先于截断，避免头部窗口漏掉本工单任务）。"""
    _ensure_tasks_bg()
    with _TASK_SNAP_LOCK:
        items = _TASK_SNAP["items"]
    if job:
        items = [t for t in items if (t.get("detail") or {}).get("job") == job]
    return deepcopy(items if limit <= 0 else items[:limit])


def _ensure_tasks_bg() -> None:
    # 只在启动时读取本机在途索引；受控写同步更新快照，不启动扫描线程。
    with _TASK_BG_LOCK:
        with _TASK_MT_LOCK:
            _task_root_locked()
            if _TASK_SNAP['ready']:
                return
            root_version = _TASK_ROOT_VERSION
        for tid in _live_ids():
            task = get_task(tid)
            with _TASK_MT_LOCK:
                if root_version != _TASK_ROOT_VERSION:
                    return
                f = task_path(tid)
                if task and f not in _TASK_VERSION:
                    _task_version_locked(f)
                    mt = time.time_ns() - int((_age_seconds(task.get('updated')) or 0) * 10**9)
                    _TASK_MT[f] = mt
                    _TASK_ORDER.update(f, mt)
                    _TASK_DOC[f] = deepcopy(task)
        with _TASK_MT_LOCK:
            _task_publish_locked(ready=True)


# 本机在途索引仅用于服务重启；目录整体丢失时由原会话重新提交。
_LIVE_FILE = ".live.json"
_LIVE: set[str] = set()
_LIVE_LOADED = False


def _live_sync(tid: str, status: str | None) -> None:
    """维护未终态索引；只在成员变化时写盘（每个任务最多 2 次）。"""
    with _TASK_MT_LOCK:
        _task_root_locked()
        if _LIVE_LOADED and (tid in _LIVE) == (status in ("queued", "running")):
            return
    with _write_lock("live"):
        _live_ids()
        with _TASK_MT_LOCK:
            before = tid in _LIVE
            if status in ("queued", "running"):
                _LIVE.add(tid)
            else:
                _LIVE.discard(tid)
            if before == (tid in _LIVE):
                return
            ids = sorted(_LIVE)
            path = TASKS_DIR / _LIVE_FILE
        try:
            write_json(path, {"ids": ids})
        except OSError:
            pass   # 索引失败不重下单；会话恢复时按关联编号重新提交。


def _live_ids() -> list[str]:
    """在途任务：本进程维护的集合；首次读取本机索引。"""
    global _LIVE_LOADED
    with _TASK_MT_LOCK:
        _task_root_locked()
        if _LIVE_LOADED:
            return sorted(_LIVE)
    with _write_lock("live"):
        with _TASK_MT_LOCK:
            _task_root_locked()
            if _LIVE_LOADED:
                return sorted(_LIVE)
            root, version = _TASK_ROOT, _TASK_ROOT_VERSION
        data = read_json(root / _LIVE_FILE) or {}
        ids = [tid for tid in (data.get('ids') or [])
               if isinstance(tid, str) and _TASK_ID.fullmatch(tid)]
        with _TASK_MT_LOCK:
            if _TASK_ROOT_VERSION != version or TASKS_DIR != root:
                return []
            _LIVE.update(ids)
            _LIVE_LOADED = True
            return sorted(_LIVE)


def _write_task(tid: str, t: dict) -> None:
    # 同任务串行；generation 在写前推进，拒绝旧读取回填。
    with _write_lock("task", tid):
        with _TASK_MT_LOCK:
            _task_root_locked()
            f = task_path(tid)
            root_version = _TASK_ROOT_VERSION
            _task_version_locked(f)
            _TASK_TERM_MEMO.pop(tid, None)
        write_json(f, t)
        doc = deepcopy(t)  # 快照不共享 _update 后续原地修改的对象
        with _TASK_MT_LOCK:
            if _TASK_ROOT_VERSION != root_version or TASKS_DIR != f.parent:
                return
            # 提交后推进版本，拒绝写入期间完成的旧读取。
            _task_version_locked(f)
            _TASK_TERM_MEMO.pop(tid, None)
            mt = time.time_ns()
            _TASK_MT[f] = mt
            _TASK_ORDER.update(f, mt)
            _TASK_DOC[f] = doc
            _task_publish_locked()


def _new_task(tid: str, ttype: str, title: str, detail: dict | None = None) -> dict:
    t = {"id": tid, "type": ttype, "title": title, "status": "queued",
         "instance": session_runtime.instance_id(),
         "progress": 0, "stage": "排队中", "detail": detail or {},
         "result": None, "error": None, "created": now(), "updated": now()}
    _write_task(tid, t)
    TASKS_DIR.joinpath(f"{tid}.events.jsonl").unlink(missing_ok=True)
    _live_sync(tid, "queued")
    return t


_HEARTBEAT_S = 60.0


def _update(tid: str, **kw) -> dict:
    with _write_lock("task", tid):
        t = get_task(tid) or {}
        if stop_event(tid).is_set() and kw.get('status') != 'failed':
            return t
        previous_phase = (t.get("stage"), t.get("status"))
        prev = float(t.get("progress") or 0)
        if "progress" in kw:
            # 单调不降：阶段估算会有抖动（如「启动 0%」→「编译 12%」之间产物兑底/日志标记
            # 采样交错），不允许把进度条往回拨（前端卡片会看到百分比回退）
            kw["progress"] = max(0, min(100, round(float(kw["progress"]), 1)))
            kw["progress"] = max(kw["progress"], prev)
        if 'detail' in kw:
            kw['detail'] = {**(t.get('detail') or {}), **kw['detail']}
        before = {k: v for k, v in t.items() if k != "updated"}
        t.update(kw)
        if before == {k: v for k, v in t.items() if k != "updated"} and \
                (_age_seconds(t.get("updated")) or _HEARTBEAT_S) < _HEARTBEAT_S:
            return t   # 内容没变：心跳一分钟写一次就够判活（scan_stale 阈值 15 分钟起），不每轮重写
        t["updated"] = now()
        _write_task(tid, t)
        if previous_phase != (t.get("stage"), t.get("status")):
            try:
                append_jsonl(TASKS_DIR / f"{tid}.events.jsonl", {
                    "type": "phase", "ts": now_ts(), "stage": t.get("stage"),
                    "status": t.get("status"), "line": f"阶段：{t.get('stage') or ''}",
                })
            except OSError:
                pass
        _live_sync(tid, t.get("status"))
    return t


def _log(tid: str, line: str) -> None:
    append_jsonl(TASKS_DIR / f"{tid}.events.jsonl",
                 {"ts": now_ts(), "line": line[:500]})


def _clear_recovering(tid: str) -> None:
    """清 detail.recovering 去重标记（恢复路径专用；任务到终态时调用）。"""
    with _write_lock("task", tid):
        t = get_task(tid) or {}
        d = t.get("detail") or {}
        if d.get("recovering"):
            d.pop("recovering", None)
            t["detail"] = d
            t["updated"] = now()
            _write_task(tid, t)


def task_events(tid: str, after: int = 0) -> list[dict]:
    task_path(tid)
    with _TASK_MT_LOCK:
        cached = _TASK_LOG_MEMO.get(tid)
    if cached is not None:
        return deepcopy(cached[after:])
    p = TASKS_DIR / f"{tid}.events.jsonl"
    from .common import read_text_cached
    txt = read_text_cached(p)
    if not txt:
        return ((get_task(tid) or {}).get('events') or [])[after:]
    out = []
    for i, line in enumerate(txt.splitlines()):
        if i >= after and line.strip():
            try:
                out.append(json.loads(line))
            except Exception:
                pass
    return out


@contextmanager
def _session_task_write(directory: Path, sid: str):
    # 后台收尾可能晚于会话回合结束，跨实例写同一会话也必须串行。
    with _write_lock('session', sid):
        fd = os.open(directory / '.tasks.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            os.close(fd)


def _checkpoint_task(tid: str) -> bool:
    """终态并入现有会话记录；只保留阶段时间点，不存调试日志。"""
    task = get_task(tid, strict=True)
    if not task or task.get('status') in ('queued', 'running'):
        return False
    sids = (task.get('detail') or {}).get('session_ids') or []
    if not sids:
        return False
    events = task_events(tid)
    saved = {**task, 'events': [e for e in events if e.get('type') == 'phase']}
    for sid in sids:
        directory = session_dir(sid)
        if directory is None:
            continue
        with _session_task_write(directory, sid):
            path = directory / 'tasks.json'
            refs = read_json(path, [], strict=True)
            found = False
            for i, ref in enumerate(refs):
                if (ref.get('id') if isinstance(ref, dict) else ref) == tid:
                    refs[i] = saved
                    found = True
                    break
            if not found:
                refs.append(saved)
            write_json(path, refs)
    with _TASK_MT_LOCK:
        _TASK_TERM_MEMO[tid] = deepcopy(task)
        _TASK_LOG_MEMO[tid] = events
    return True


def _delete_task_files(tid: str) -> None:
    for path in (task_path(tid), TASKS_DIR / f'{tid}.events.jsonl'):
        path.unlink(missing_ok=True)
        invalidate_path(path)
    # 只清任务绑定；任务可能借用回合执行，不能结束或删除回合的授权。
    digest = hashlib.sha256(tid.encode()).hexdigest()
    (execution.user_config.PRIVATE_ROOT / 'bindings/task' / f'{digest}.json').unlink(missing_ok=True)
    _live_sync(tid, None)


def _retire_task(tid: str) -> None:
    with _write_lock('task', tid):
        if is_active(tid):
            return
        if _checkpoint_task(tid):
            _delete_task_files(tid)


def cleanup() -> None:
    """每轮只列本机临时盘；终态即时清，孤儿静默一小时后回收。"""
    from . import locks
    with _TASK_MT_LOCK:
        _task_root_locked()
        expired = [f for f, mt in _TASK_MT.items()
                   if f.stem not in _ACTIVE_TASKS and time.time_ns() - mt >= _TASK_IDLE_S * 10**9]
        for f in expired:
            _task_forget_locked(f)
        for tid, task in list(_TASK_TERM_MEMO.items()):
            if tid not in _ACTIVE_TASKS and (_age_seconds(task.get('updated')) or 0) >= _TASK_IDLE_S:
                _TASK_TERM_MEMO.pop(tid, None)
                _TASK_LOG_MEMO.pop(tid, None)
        _task_publish_locked()
    with _STOPS_LOCK:
        for f in expired:
            _TASK_STOPS.pop(f.stem, None)
    try:
        with os.scandir(TASKS_DIR) as entries:
            candidates = [(e.name, e.stat(follow_symlinks=False).st_mtime)
                          for e in entries if e.is_file(follow_symlinks=False)]
    except FileNotFoundError:
        return
    for name, mt in candidates:
        if time.time() - mt < _TASK_IDLE_S or name == _LIVE_FILE:
            continue
        tid = name.removesuffix('.events.jsonl').removesuffix('.json')
        if not _TASK_ID.fullmatch(tid):
            # 原子写被中断的 .tmp 文件也是本机垃圾。
            if name.startswith('.') and '.tmp.' in name:
                (TASKS_DIR / name).unlink(missing_ok=True)
            continue
        with _write_lock('task', tid):
            if is_active(tid):
                continue
            task = read_json(task_path(tid), strict=True)
            if task and (_age_seconds(task.get('updated')) or 0) < _TASK_IDLE_S:
                continue
            task_lock = locks.hold_task(tid)
            if task_lock is None:
                continue
            try:
                if task and task.get('status') in ('queued', 'running'):
                    _update(tid, status='failed', stage='已中断',
                            error='本机运行状态已过期，请重新提交；已生成的素材和成片不会删除')
                if task:
                    _checkpoint_task(tid)
                _delete_task_files(tid)
                with _TASK_MT_LOCK:
                    _task_forget_locked(task_path(tid))
                    _task_publish_locked()
                with _STOPS_LOCK:
                    _TASK_STOPS.pop(tid, None)
            finally:
                task_lock.release()
    for tid in _live_ids():
        if not is_active(tid) and not task_path(tid).exists():
            _live_sync(tid, None)


class NativeTaskFailure(RuntimeError):
    def __init__(self, message: str, result: dict):
        super().__init__(message)
        self.result = result


def update_native_output(tid: str, output: str, *, truncated: bool = False, file_error: bool = False) -> None:
    _update(tid, output=output, output_truncated=truncated,
            **({"output_file_error": True} if file_error else {}))


def record_agent_activity(tid: str, event: dict) -> None:
    with _write_lock("task", tid):
        task = get_task(tid)
        if task and task["status"] == "running":
            activity = task.get("activity") or []
            _update(tid, activity=[*activity, {"ts": now_ts(), **event}])


def submit_task(ttype: str, title: str, fn, detail: dict | None = None,
                tid: str | None = None, execution_id: str = "", parent_stop=None,
                completion_event: threading.Event | None = None) -> dict:
    """建任务并进线程池跑 fn(tid)（generate→_gen_pool 无上限，render→_render_pool，"""
    from . import locks
    ensure_dirs()
    reuse = tid is not None
    tid = tid or _task_id(ttype, detail or {}, uuid.uuid4().hex)
    with _write_lock("task", tid):
        t = get_task(tid) if reuse else None
        if t:
            session_runtime.require_owner(t.get('instance') or '')
        if is_active(tid):
            return t
        resumed = t is not None
        # 锁只保「同一个任务被两个实例接着跑」：新任务号由本实例生成，他实例不可能
        # 同时在跑同一号，不为此付一次连接。
        task_lock = locks.hold_task(tid) if resumed else locks.NO_LOCK
        if task_lock is None:
            raise locks.LockBusy(f"任务 {tid} 正在其他实例执行")
        try:
            if resumed and detail:
                merged = dict(t.get("detail") or {})
                merged.update({k: v for k, v in detail.items() if v is not None})
                t["detail"] = merged
                t["updated"] = now()
                _write_task(tid, t)
            if execution_id:
                execution.save_binding("task", tid, execution_id)
            if t is None:
                t = _new_task(tid, ttype, title, detail)
            task_stop = stop_event(tid)
            with _TASK_MT_LOCK:
                _TASK_DOC[task_path(tid)] = deepcopy(t)
                _ACTIVE_TASKS.add(tid)
                if parent_stop is not None and parent_stop.is_set():
                    task_stop.set()
            attach_task_to_sessions(tid, (t.get('detail') or {}).get('session_ids') or [])
        except BaseException:
            with _TASK_MT_LOCK:
                _ACTIVE_TASKS.discard(tid)
            task_lock.release()
            raise

    def wrap():
        try:
            if stop_event(tid).is_set():
                return
            if resumed:
                _update(tid, status="running", stage="重启恢复")
                _log(tid, "↻ 后端重启，任务自动恢复，重新入池")
            else:
                _update(tid, status="running", stage="启动",
                        **({"native_started": now_ts()} if ttype in NATIVE_TYPES else {}))
                _log(tid, f"▶ {title}")
            try:
                result = fn(tid) or {}
                _finish_guarded(tid, "done", progress=100, stage="完成", result=result,
                                log=f"✔ 完成 {json.dumps(result, ensure_ascii=False)[:300]}")
            except NativeTaskFailure as e:
                _finish_guarded(tid, "failed", stage="失败", error=str(e), result=e.result, log=str(e))
            except BaseException as e:  # noqa: BLE001 —— BaseException 兜 SystemExit（lookup.connect
                _finish_guarded(tid, "failed", stage="失败", error=str(e)[:6000],
                                log=f"✘ 失败: {e}\n{traceback.format_exc()[-800:]}")
        finally:
            if ttype in NATIVE_TYPES and execution_id:
                try:
                    execution.finish(execution_id, "stopped" if stop_event(tid).is_set() else (get_task(tid) or {}).get("status", "failed"))
                except (PermissionError, OSError):
                    traceback.print_exc()
            # 执行可能先于停止请求的状态写入退出，先保存取消终态再归档。
            if stop_event(tid).is_set():
                try:
                    stop_task(tid, '会话或任务已停止')
                except Exception:
                    traceback.print_exc()
            task_lock.release()  # 持锁贯穿任务全程（单实例部署为无锁占位）
            with _TASK_MT_LOCK:
                _ACTIVE_TASKS.discard(tid)
            if completion_event is not None:
                completion_event.set()
            try:
                _retire_task(tid)
            except Exception:
                # 保存失败时留本机文件，定时回收会再尝试，不能丢取件结果。
                traceback.print_exc()

    try:
        (_gen_pool if ttype == "generate"
         else _render_pool if ttype == "render"
         else _shell_pool if ttype == "shell"
         else _agent_pool if ttype == "agent"
         else _pool).submit(wrap)
    except BaseException:
        with _TASK_MT_LOCK:
            _ACTIVE_TASKS.discard(tid)
        task_lock.release()
        raise
    return t


def _finish_guarded(tid: str, status: str, log: str, **kw) -> None:
    """写终态；任务已被 redrive（detail.redriven）则不翻转状态只补日志——
    旧驱动线程晚到收尾时不能把「已判失败已重发」的卡改回 done/failed(旧因)。"""
    with _write_lock("task", tid):
        if stop_event(tid).is_set():
            return
        t = get_task(tid) or {}
        if (t.get("detail") or {}).get("redriven"):
            t["updated"] = now()
            _write_task(tid, t)
            _log(tid, f"⊘ 原线程已收尾（本任务已 redrive，状态不回写）：{log[:200]}")
            return
        _clear_recovering(tid)
        if t.get("type") in NATIVE_TYPES:
            kw["native_ended"] = now_ts()
        _update(tid, status=status, **kw)
    _log(tid, log)


def _source_key(data_file: Path) -> str:
    digest = hashlib.sha256(data_file.read_bytes())
    return digest.hexdigest()


def production_task(job: str, data_file: Path, session_ids: list[str],
                    kind: str, options: dict) -> dict | None:
    """只查当前会话关联任务和本进程活动任务，不扫描共享任务库。"""
    with _TASK_MT_LOCK:
        active = list(_ACTIVE_TASKS)
    candidates = {tid: get_task(tid) for tid in active}
    for sid in session_ids:
        candidates.update((task['id'], task) for task in session_tasks(sid))
    source_key = _source_key(data_file)
    matches = []
    for task in candidates.values():
        if not task or task.get('instance') != session_runtime.instance_id():
            continue
        detail = task.get('detail') or {}
        if detail.get('job') != job or task.get('type') != kind:
            continue
        child_id = (task.get('result') or {}).get('render_task')
        child = get_task(child_id) if kind == 'generate' and child_id else None
        if task.get('status') not in ('queued', 'running') and not (
                task.get('status') == 'done' and child and child.get('status') in ('queued', 'running')):
            continue
        if detail.get('data_file') and (ROOT / detail['data_file']).resolve() != data_file.resolve():
            continue
        if detail.get('source_key') and detail['source_key'] != source_key:
            raise PermissionError('工单仍有生产任务；分镜脚本已经修改，请先停止原任务再重新提交')
        if any(detail.get(key) != value for key, value in options.items() if key != 'tts'):
            raise PermissionError('工单仍有不同范围的生产任务，请先等待完成或停止原任务')
        matches.append(task)
    return min(matches, key=lambda task: (task.get('created') or '', task['id'])) if matches else None


def _start_production(kind, job, data_file, sb, fn, options, session_ids, reuse_tid, borrowed,
                      parent_stop=None):
    # 同工单的自动恢复与重新等待共用启动互斥。
    with _write_lock("job", job):
        existing = production_task(job, data_file, session_ids, kind, options)
        if existing and not reuse_tid:
            session_runtime.require_owner(existing.get('instance') or '')
            if not is_active(existing['id']) and existing.get('status') in ('queued', 'running'):
                if kind == 'generate':
                    return start_generate(job, data_file, session_ids=session_ids,
                        render=options['render'], tts=options['tts'], shots=options['shots_scope'],
                        reuse_tid=existing['id'], execution_id=sb.id, borrowed=borrowed)
                return start_render(job, data_file, session_ids=session_ids,
                    reuse_tid=existing['id'], execution_id=sb.id, borrowed=borrowed)
            else:
                child_id = (existing.get('result') or {}).get('render_task')
                child = get_task(child_id) if kind == 'generate' and child_id else None
                if child and child.get('status') in ('queued', 'running') and not is_active(child['id']):
                    start_render(job, data_file, session_ids=session_ids,
                        reuse_tid=child['id'], execution_id=sb.id, borrowed=borrowed)
                attach_task_to_sessions(existing['id'], session_ids)
                return existing
        if not borrowed and sb.sid:
            try:
                borrowed = execution.binding('turn', sb.sid) == sb.id
            except PermissionError:
                pass  # 没有有效回合绑定时，任务仍按独立执行处理。
        title = f'{"镜头生成" if kind == "generate" else "渲染成片"} · {job}'
        previous = ((get_task(reuse_tid) or {}).get('detail') or {}) if reuse_tid else {}
        # 仅旧任务未记录 run 时兼容最近版本；新任务必须保存本次 run 后才能续等。
        legacy_run = bool(previous and previous.get('legacy_run', not previous.get('source_key')))
        return submit_task(kind, title,
                           (execution.held if borrowed else execution.leased)(fn, sb, kind),
                           {'job': job, 'data_file': rel(data_file), 'source_key': _source_key(data_file),
                            'session_ids': session_ids, 'legacy_run': legacy_run, **options},
                           tid=reuse_tid, execution_id=sb.id, parent_stop=parent_stop)


def attach_task_to_sessions(tid: str, session_ids: list[str]) -> None:
    """把任务挂到会话（会话侧轮询渲染进度条用）。"""
    with _write_lock('task', tid):
        task = get_task(tid)
        if task:
            session_runtime.require_owner(task.get('instance') or '')
            current = (task.get('detail') or {}).get('session_ids') or []
            merged = list(dict.fromkeys([*current, *session_ids]))
            if merged != current:
                _update(tid, detail={'session_ids': merged})
        child_id = (task.get('result') or {}).get('render_task') if task else None
    if child_id and child_id != tid:
        attach_task_to_sessions(child_id, session_ids)
    for sid in session_ids:
        d = session_dir(sid)
        if d is None or not d.is_dir():
            continue
        with _session_task_write(d, sid):
            f = d / "tasks.json"
            refs = read_json(f, [], strict=True)
            ids = [ref.get('id') if isinstance(ref, dict) else ref for ref in refs]
            if tid not in ids:
                refs.append(tid)
                write_json(f, refs)
        control = session_runtime.active(sid)
        if control and control.stop.is_set():
            stop_task(tid, '会话已停止')


_TASK_STOPS: dict[str, threading.Event] = {}
_STOPS_LOCK = threading.Lock()


def stop_event(tid: str) -> threading.Event:
    """取（或建）该任务的终止 Event。fn 内自查 + 传给 run_vk(stop_ev=...)。"""
    with _STOPS_LOCK:
        ev = _TASK_STOPS.get(tid)
        if ev is None:
            ev = threading.Event()
            _TASK_STOPS[tid] = ev
        return ev


def stop_session_tasks(sid: str, reason: str = "会话已停止") -> list[str]:
    """仅停止本实例关联的在途生产；先发全部停止信号，再持久化任务状态。"""
    local = session_runtime.instance_id()
    with _TASK_MT_LOCK:
        tids = [task['id'] for task in _TASK_DOC.values()
                if task['id'] in _ACTIVE_TASKS and task.get('instance') == local
                and sid in ((task.get('detail') or {}).get('session_ids') or [])
                and task.get('status') in ('queued', 'running')]
        for tid in tids:
            stop_event(tid).set()
    for tid in tids:
        stop_task(tid, reason)
    return tids


def stop_native_tasks(sid: str | None, reason: str, *, parent_task: str = "",
                      keep_for: str = "") -> list[str]:
    local = session_runtime.instance_id()
    with _TASK_MT_LOCK:
        tids = [task["id"] for task in _TASK_DOC.values()
                if task["type"] in NATIVE_TYPES and task["id"] in _ACTIVE_TASKS
                and task.get("instance") == local
                and (not keep_for or (task.get("detail") or {}).get("actor") != keep_for)
                and (not parent_task or (task.get("detail") or {}).get("agent_task_id") == parent_task)
                and (sid is None or sid in (task.get("detail") or {}).get("session_ids", []))]
        for tid in tids:
            stop_event(tid).set()
    for tid in tids:
        stop_task(tid, reason)
    return tids


def stop_task(tid: str, reason: str = "已手动终止", *, user_requested: bool = False) -> bool:
    """终止一个 queued/running 任务：置位 stop Event + 标 failed。返回是否动了状态。"""
    with _write_lock("task", tid):
        t = get_task(tid)
        if t:
            session_runtime.require_owner(t.get('instance') or '')
        if not t or t.get("status") not in ("queued", "running"):
            return False
        notify_owner = user_requested and t["type"] == "shell" and (t.get("detail") or {}).get("handoff")
        stop_event(tid).set()
        _update(tid, status="failed", stage="已手动终止", error=reason,
                **({"user_stopped_background_shell": True} if notify_owner else {}),
                **({"native_ended": now_ts()} if t["type"] in NATIVE_TYPES else {}))
    _log(tid, f"⊘ {reason}")
    if t["type"] == "agent":
        stop_native_tasks(None, reason, parent_task=tid)
    return True


# ── ① 生成（collect）→ 自动接渲染 ─────────────────────────────────────
def start_generate(job: str, data_file: Path, session_ids: list[str] | None = None,
                   wait: int = 5400, render: bool = True, tts: bool = False,
                   shots: list[str] | None = None, reuse_tid: str | None = None, execution_id: str = "",
                   borrowed: bool = False) -> dict:
    """收货生成结果"""
    sb = FsSandbox.from_execution(execution_id) if execution_id else execution.for_file(data_file)
    sb.resolve(data_file, write=True)
    if reuse_tid:
        previous = get_task(reuse_tid) or {}
        session_runtime.require_owner(previous.get('instance') or '')
        if previous and previous.get('status') not in ('queued', 'running'):
            return previous
        detail = previous.get('detail') or {}
        if detail.get('source_key') and detail['source_key'] != _source_key(data_file):
            raise PermissionError('分镜脚本已经修改，不能用修改后的分镜脚本恢复原生产任务')
    ledger = vk_work_dir(data_file.parent, data_file.parent.name, data_file) / "jobs" / "ledger.json"
    scope = [s for s in (shots or []) if s]  # 本次抽卡的逻辑镜；空 = 全量生成

    def _slot_of(tid_: str) -> tuple[str, str]:
        """ledger tid（如 B1.2）→（逻辑镜 B1，attempt 2）。无点则整串即逻辑镜。"""
        s, _, a = tid_.rpartition(".")
        return (s or tid_), (a or "1")

    def slot_info() -> dict[str, dict]:
        """ledger → {逻辑镜(仅段): {status: 最新attempt状态, collected: 是否有可播take, attempt: 最新号}}"""
        j = read_json(ledger) or {}
        slots: dict[str, dict] = {}
        for tid_, t in (j.get("tasks") or {}).items():
            if t.get("kind") == "image":
                continue
            slot, att = _slot_of(tid_)
            try:
                att_n = int(att)
            except ValueError:
                att_n = 0
            st = t.get("status", "?")
            s = slots.setdefault(slot, {"best_att": -1, "status": "queued",
                                        "collected": False, "attempt": 0, "error": ""})
            if st in ("collected", "done"):
                s["collected"] = True
            if att_n >= s["best_att"]:
                s["best_att"] = att_n
                s["status"] = st
                s["attempt"] = att_n
                s["error"] = t.get("error") or ""
        return slots

    def ledger_tasks() -> dict[str, dict]:
        """台账原始任务（tid → record dict）；文件不在 → 空。"""
        return (read_json(ledger) or {}).get("tasks") or {}

    def all_work_items() -> list[dict]:
        """本次范围的全部工作项：范围内段任务 + **全部图任务**（全异步"""
        out = []
        for tid_, t in ledger_tasks().items():
            if t.get("kind") == "image":
                out.append({"tid": tid_, **t})
                continue
            slot = t.get("slot") or _slot_of(tid_)[0]
            if not scope or slot in scope:
                out.append({"tid": tid_, **t})
        return out

    def _item_terminal(t: dict) -> bool:
        return t.get("status") in ("collected", "done", "failed", "error")

    def stuck_blocked() -> list[dict]:
        """被依赖失败挡死的工作项：全部未终态项都是 blocked 且带根因 →
        循环不再空轮询到超时，抛错给 Agent（修数据重提幂等续跑）。"""
        nonterm = [t for t in all_work_items() if not _item_terminal(t)]
        if not nonterm or not all(t.get("status") == "blocked" for t in nonterm):
            return []
        return [t for t in nonterm if t.get("error")]

    def slot_matrix() -> list[dict]:
        """逻辑镜逐格明细（id/status/attempt/video），按 id 排序；video=活动/最新 take。
        抽卡重渲（scope 非空）只显本次重抽的格；全量生成（scope 空）显全部。"""
        info = slot_info()
        slots = [s for s in info if (not scope or s in scope)]
        out = [{"id": s, "status": info[s]["status"], "attempt": info[s]["attempt"],
                "video": _slot_video(data_file, job, s)} for s in slots]
        out.sort(key=lambda x: x["id"])
        return out

    def logical_items() -> list[dict]:
        """去重到逻辑工作项（段按 slot、图按 slot 各取最新 attempt）。
        进度展示用——台账里一次重试就是一条记录，逐条计数会把「重试 4 次」
        显示成「4 个工作项、3 个失败」，观感像无限重试（3c76 压测反馈）。"""
        groups: dict[tuple[str, str], list[dict]] = {}
        for t in all_work_items():
            kind = t.get("kind") or "video"
            slot = t.get("slot") or (t["tid"] if kind == "image" else _slot_of(t["tid"])[0])
            groups.setdefault((kind, slot), []).append(t)
        out = []
        for (_kind, _slot), ts in groups.items():
            best = max(ts, key=lambda x: int(x.get("attempt") or 0))
            out.append({"kind": _kind, "slot": _slot, "status": best.get("status", "?"),
                        "error": best.get("error") or ""})
        return out

    def scope_progress() -> tuple[float, str]:
        """本次范围进度：逻辑工作项（去重到 slot，最新 attempt 定状态）已终态占比。"""
        items = logical_items()
        if not items:
            return (0.0, "0/0")
        total = len(items)
        term = sum(1 for t in items if _item_terminal(t))
        failed = sum(1 for t in items if t.get("status") in ("failed", "error"))
        return (100.0 * term / total,
                f"{term}/{total}" + (f"（{failed} 失败）" if failed else ""))

    def fn(tid: str):
        t_start = time.time()
        _se = stop_event(tid)   # 手动终止（量产批次 stop）：循环边界自查 + run_vk 杀进程组

        def _stopped() -> bool:
            if _se.is_set():
                raise RuntimeError("已手动终止")
            return False

        # 重启恢复快路径：上一轮已转渲染（start_render 返回后的窄窗口里崩掉）→
        # 不重链第二个渲染任务，直接沿用原渲染任务 id
        _prev_rt = ((get_task(tid) or {}).get("result") or {}).get("render_task")
        # 接渲染时生成阶段封顶 80（留 20% 给「已转渲染」→完成）；纯生成封顶 100
        gen_cap = 80.0 if render else 100.0
        _update(tid, stage="准备素材收集", progress=0, shots=slot_matrix())
        seen_lines: set[str] = set()
        if tts:
            _update(tid, stage="检查音频策略（按需处理独立TTS）", progress=0)
            _stopped()
            code, out = run_vk(["tts", str(data_file)], timeout=1800, stop_ev=_se, sandbox=sb)
            for line in (out or "").splitlines():
                line = line.strip()
                if line and line not in seen_lines:
                    seen_lines.add(line)
                    _log(tid, line[:400])
            if not (out or "").strip():
                _log(tid, "(tts 无输出)")
            if code != 0:
                raise RuntimeError("vk tts 失败：\n" + out[-600:])
        _update(tid, stage="等待并收集素材", progress=0)
        while True:
            _stopped()
            code, out = run_vk(["collect", str(data_file)], timeout=1800, stop_ev=_se, sandbox=sb)
            for line in (out or "").splitlines():
                line = line.strip()
                if not line or line in seen_lines:
                    continue
                seen_lines.add(line)
                _log(tid, line[:400])
            sm = slot_matrix()
            lp = scope_progress()
            _update(tid, stage=f"等待生成结果并收集素材 · 已完成 {lp[1]}", progress=gen_cap * lp[0] / 100.0, shots=sm)
            stuck = stuck_blocked()
            if stuck:
                raise RuntimeError(
                    "生成被依赖失败挡死（修复后重新提交即可续跑，不会重复已完成的任务）：\n"
                    + "\n".join(f"  {t.get('slot') or t.get('tid')}: {t.get('error')}"
                                  for t in stuck[:10]))
            # 终态判定覆盖段 + 图（图还在跑绝不误判收工）
            items = all_work_items()
            all_term = (not items) or all(_item_terminal(t) for t in items)
            if all_term:
                break
            if time.time() - t_start > wait:
                raise RuntimeError(f"生成超时（>{wait // 60} 分钟）")
            _se.wait(_COLLECT_INTERVAL_S)
        _stopped()
        info = slot_info()
        scoped = [s for s in info if (not scope or s in scope)]
        failed_slots = [s for s in scoped
                        if info[s]["status"] in ("failed", "error") and not info[s]["collected"]]
        img_fail = []
        for t in all_work_items():
            if t.get("kind") == "image" and t.get("status") in ("failed", "error"):
                slot = t.get("slot") or ""
                sj = read_json(vk_work_dir(data_file.parent, data_file.parent.name, data_file) / "vault" / "images" / slot
                               / "slot.json") or {}
                if not sj.get("active"):
                    img_fail.append((slot, t.get("error") or ""))
        if failed_slots or img_fail:
            parts = []
            if failed_slots:
                parts.append(f"生成失败（无可播镜头）：{', '.join(failed_slots[:8])}")
                # 逐镜根因随 error 直接交回 Agent（ledger 的 error 字段）——
                # 此前只报镜头名，Agent 还得二次扒 ledger/slot.json 找原因
                for s in failed_slots[:8]:
                    err = str(info[s].get("error") or "").strip()
                    if err:
                        parts.append(f"  {s}: {err[:300]}")
            for slot, err in img_fail[:8]:
                parts.append(f"图 {slot} 生成失败且无可入库成图（依赖它的镜头回不来）：{err[:300]}")
            raise RuntimeError("\n".join(parts))
        lp = scope_progress()
        _update(tid, stage="素材已收齐", progress=gen_cap, shots=slot_matrix())
        if not render:
            _update(tid, stage="素材已收齐（不渲染）", progress=100, shots=slot_matrix())
            return {"job": job, "ledger": lp[1] if lp else "",
                    "msg": "素材已收齐；确认选片后再发起渲染（submit_job mode=render）"}
        # 自动接渲染
        if _prev_rt:
            _update(tid, stage="重启恢复：沿用原渲染任务", progress=gen_cap,
                    result={"job": job, "render_task": _prev_rt})
            return {"job": job, "render_task": _prev_rt}
        _stopped()
        # 同一生成任务固定一个渲染任务号，覆盖建子任务后、回写父任务前的崩溃窗口。
        child_tid = _task_id('render', {'session_ids': session_ids or []},
                             hashlib.sha256(tid.encode()).hexdigest()[:32])
        # 子任务建立与父任务关联提交串行，新增会话不会漏掉正在接出的渲染。
        with _write_lock('job', job), _write_lock('task', tid):
            linked_sessions = ((get_task(tid) or {}).get('detail') or {}).get('session_ids') or []
            rt = start_render(job, data_file, session_ids=linked_sessions, execution_id=sb.id,
                              borrowed=borrowed, reuse_tid=child_tid, parent_stop=_se)
            if _se.is_set():
                stop_task(rt['id'], '会话已停止')
                _stopped()
            _update(tid, stage="已转渲染", progress=gen_cap, result={"job": job, "render_task": rt["id"]})
        # 返回值会被 submit_task 的 wrap 写进最终 result：保留 render_task id，
        # 供同步等待方（tool_submit_job）在生成完成后继续等渲染
        return {"job": job, "render_task": rt["id"]}

    return _start_production('generate', job, data_file, sb, fn,
                             {'shots_scope': scope, 'render': render, 'tts': tts},
                             session_ids or [], reuse_tid, borrowed)


# ── ② 渲染 ────────────────────────────────────────────────────────────
def start_render(job: str, data_file: Path, session_ids: list[str] | None = None,
                 reuse_tid: str | None = None, execution_id: str = "", borrowed: bool = False,
                 parent_stop=None) -> dict:
    sb = FsSandbox.from_execution(execution_id) if execution_id else execution.for_file(data_file)
    sb.resolve(data_file, write=True)
    if reuse_tid:
        previous = get_task(reuse_tid) or {}
        session_runtime.require_owner(previous.get('instance') or '')
        if previous and previous.get('status') not in ('queued', 'running'):
            return previous
        detail = previous.get('detail') or {}
        if detail.get('source_key') and detail['source_key'] != _source_key(data_file):
            raise PermissionError('分镜脚本已经修改，不能用修改后的分镜脚本恢复原渲染任务')
    resuming = bool(reuse_tid and get_task(reuse_tid))
    out_mp4 = data_file.parent / "output" / f"{job}-studio.mp4"

    def fn(tid: str):
        t_start = time.time()
        _se = stop_event(tid)   # 手动终止：循环自查 + run_vk 杀进程组

        def _stopped() -> bool:
            if _se.is_set():
                raise RuntimeError("已手动终止")
            return False

        RENDER_WALL_CAP = 7200  # 渲染总墙钟 2h：worker 真卡死（chrome 挂起等）时
        run_name = ""  # 本次等的是哪个 run（发布到账校验用）
        saved_run = ((get_task(tid) or {}).get('detail') or {}).get('run')
        run_path = (_run_path_by_name(data_file, saved_run) if resuming and saved_run
                    else _latest_run_path(data_file) if resuming and (
                        (get_task(tid) or {}).get('detail') or {}).get('legacy_run') else None)
        if (resuming and run_path is not None
                and _render_run_resumable(run_path)):
            _log(tid, f"↻ 沿用原渲染 run={run_path.name}（worker 存活或已有结果）")
            run_name = run_path.name
            _update(tid, stage="渲染中（重启恢复）", progress=2,
                    detail={"job": job, "run": run_path.name})
        else:
            if not resuming:
                _log(tid, '开始新的渲染请求，开新 run，不复用其他请求的结果')
            if run_path is not None:
                if resuming:
                    _log(tid, f"↻ 原渲染 run={run_path.name} 进程已死且无结果，重新提交")
                else:
                    _log(tid, f"↻ 开新 run（上一 run={run_path.name} 属于旧请求，" f"分镜脚本可能已变更）")
            _update(tid, stage="提交渲染（vk render submit）", progress=0)
            progress_stop = threading.Event()
            previous_run = _latest_run(data_file)
            def report_progress():
                while not progress_stop.wait(2):
                    current_run = _latest_run(data_file)
                    if current_run and current_run != previous_run:
                        progress = _render_progress(data_file)
                        if progress:
                            _update(tid, stage=progress[1], progress=progress[0],
                                    detail={'run': current_run})
            progress_thread = threading.Thread(target=report_progress, daemon=True)
            progress_thread.start()
            try:
                # 执行环境（bwrap pidns / 本机隔离）随 submit 退出回收守护进程：worker 必须同步跑
                submit_argv = ["render", "submit", str(data_file), "-o", str(out_mp4), "--foreground"]
                code, out = run_vk(submit_argv,
                                   timeout=7200, stop_ev=_se, sandbox=sb)
            finally:
                progress_stop.set()
                progress_thread.join()
            _log(tid, out[-800:])
            run_dir = ""
            _mrun = re.search(r"(?:[前后]台渲染已启动|后台渲染已提交) run=(\S+) pid=", out or "")
            if _mrun:
                run_dir = _mrun.group(1)
            if code != 0:
                detail = (_render_fail_detail(data_file, out, run_name=run_dir)
                          if run_dir else out[-1500:])
                raise RuntimeError("渲染失败：\n" + detail)
            if not run_dir:
                for _ in range(20):
                    run_dir = _latest_run(data_file)
                    if run_dir:
                        break
                    time.sleep(0.1)
            run_name = run_dir
            # 进度直接取 _render_progress 的 0–100 标度（不再 10+0.88p 偏移）：
            # 从 0 起步、随管线阶段单调爬升，不再「先跳到 30% 再回 10%」
            _update(tid, stage="渲染中（启动）", progress=2, detail={"job": job, "run": run_dir})
        while True:
            _stopped()
            wait_argv = ["render", "wait", str(data_file), "5"]
            if run_name:
                wait_argv += ['--run', str(vk_work_dir(data_file.parent, job, data_file) / 'runs' / run_name)]
            code, out = run_vk(wait_argv, timeout=30, stop_ev=_se, sandbox=sb)
            if out:
                _log(tid, out[-500:])
            if time.time() - t_start > RENDER_WALL_CAP:
                raise RuntimeError(f"渲染总时长超过 {RENDER_WALL_CAP // 3600}h，worker 疑似卡死，已中止（可重新发起渲染）")
            p = _render_progress(data_file)
            if p:
                _update(tid, stage=f"渲染中 {p[1]}", progress=min(100.0, max(0.0, p[0])))
            if code == 0:
                break
            if code == 2:
                continue  # 仍在渲，再 wait
            raise RuntimeError(f"渲染失败（退出码 {code}）：\n" + _render_fail_detail(data_file, out))
        _stopped()
        _update(tid, stage="等待成片发布确认")
        if not _wait_manifest_published(data_file, run_name, stop_ev=_se,
                                        log=lambda m: _log(tid, m)):
            raise RuntimeError('本次渲染未确认发布，不能交付其他版本；请检查本次渲染结果')
        _stopped()
        _mf = read_json(data_file.parent / "manifest.json")
        # 工单根是 Agent 可写区：同名非契约文件按无清单处理，不让发布链路崩掉
        manifest = _mf if isinstance(_mf, dict) else {}
        version = next((v for v in manifest.get('versions', []) if v.get('run') == run_name), {})
        master = version.get('master')
        if not master:
            raise RuntimeError('本次渲染发布记录缺少成片路径，不能交付其他版本')
        master_url = f"/media?f={rel(data_file.parent / master)}" if master else None
        dl = job_download_name(job, data_file.parent / master) if master else None
        from . import store
        store.note_job(data_file.parent)
        run_timeline = read_json(vk_work_dir(data_file.parent, job, data_file) /
                                 'runs' / run_name / 'timeline.json') or {}
        size = ({key: run_timeline[key] for key in ('width', 'height', 'fps') if key in run_timeline}
                if isinstance(run_timeline, dict) else {})
        if not size and manifest.get('master') == master:
            size = manifest.get('size')
        delivery = {"job": job, "master": master, "url": master_url, "dl": dl,
                    "seconds": version.get('seconds'), "size": size}
        _update(tid, stage="渲染完成，已发布", progress=100, result=delivery)
        # 会话事件里追加成片卡片
        for sid in session_ids or []:
            _stopped()
            _sd = session_dir(sid) or SESSIONS_DIR / sid
            from .common import read_text_cached
            previous = read_text_cached(_sd / 'events.jsonl') or ''
            if any(e.get('type') == 'product' and e.get('task_id') == tid
                   for e in (json.loads(line) for line in previous.splitlines() if line.strip())):
                continue
            append_jsonl(_sd / "events.jsonl", {
                "ts": now_ts(), "type": "product", "kind": "video", "job": job, "task_id": tid,
                "title": manifest.get("title", job),
                "url": master_url,
                "dl": dl,
                "text": f"🎬 工单 {job} 渲染完成：{manifest.get('title', '')}",
            })
        # 必须 return：submit_task 的 wrap() 会用 fn 的返回值覆写 result（None→{}），
        # 不 return 会把上面刚写的 result 洗掉 → 任务卡拿不到 url/master 放不了成片
        return delivery

    return _start_production('render', job, data_file, sb, fn, {},
                             session_ids or [], reuse_tid, borrowed, parent_stop=parent_stop)


def _wait_manifest_published(data_file: Path, run_name: str, timeout: float = 120.0,
                             poll: float = 2.0, log=None, stop_ev=None) -> bool:
    """等待当前渲染版本出现在发布清单中。"""
    man_path = data_file.parent / "manifest.json"
    if not run_name:
        return False

    def _landed() -> bool:
        m = read_json(man_path) or {}
        if run_name and any(v.get("run") == run_name for v in (m.get("versions") or [])):
            return True
        return False

    deadline = time.time() + timeout
    while True:
        if stop_ev is not None and stop_ev.is_set():
            return False
        if _landed():
            return True
        if time.time() >= deadline:
            if log:
                log("本次渲染尚未确认发布，不能交付其他版本的成片")
            return False
        if stop_ev is not None:
            stop_ev.wait(poll)
        else:
            time.sleep(poll)


def _render_run_resumable(run_path: Path) -> bool:
    """旧渲染 run 能否续等：
    结果文件在（成功/失败都行，wait 循环按退出码裁决）→ True；
    无结果但 pid 还活着 → True；否则 False（重新提交）。"""
    if (run_path / "render.result.json").exists():
        return True
    pid_f = run_path / "render.pid"
    if not pid_f.exists():
        return False
    try:
        pid = int(pid_f.read_text(encoding="utf-8", errors="ignore").strip())
    except ValueError:
        return False
    # 隔离 worker 的 PID 属于另一个 namespace，宿主不能据此判断存活。
    from .runtime import local_development
    if not local_development():
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _slot_video(data_file: Path, job: str, slot: str) -> str | None:
    """vault 某格的活动/最新 take 视频 → 仓库相对路径（生成完的镜头立即可预览）。
    与 store._slot_take 同口径：active 优先，回退最新 take。"""
    slot_dir = vk_work_dir(data_file.parent, data_file.parent.name, data_file) / "vault" / "shots" / slot
    sj = read_json(slot_dir / "slot.json") or {}
    takes = sj.get("takes") or []
    if not takes:
        return None
    take = next((t for t in takes if t.get("tid") == sj.get("active")), takes[-1])
    f = take.get("file") or ""
    if f and Path(f).exists():
        try:
            return rel(f)
        except Exception:  # noqa: BLE001
            return None
    return None


def _run_path_by_name(data_file: Path, run_name: str) -> Path | None:
    if not run_name or Path(run_name).name != run_name or run_name in ('.', '..'):
        raise PermissionError('渲染版本路径无效')
    path = vk_work_dir(data_file.parent, data_file.parent.name, data_file) / 'runs' / run_name
    if path.is_symlink():
        raise PermissionError('渲染版本不能是符号链接')
    return path if path.is_dir() else None


def _latest_run(data_file: Path) -> str:
    """work 目录（vk_work_dir，与 videokit 同源命名），runs/ 下取最新（返回目录名，展示用）。"""
    p = _latest_run_path(data_file)
    return p.name if p else ""


def _latest_run_path(data_file: Path) -> Path | None:
    """最新 run 目录的完整路径（未提交过渲染 → None）。"""
    runs_dir = vk_work_dir(data_file.parent, data_file.parent.name, data_file) / "runs"
    if runs_dir.is_dir():
        rs = sorted([d for d in runs_dir.iterdir() if d.is_dir()])
        if rs:
            return rs[-1]
    return None


def _render_fail_detail(data_file: Path, wait_out: str, *, run_name: str = "") -> str:
    """渲染失败全量报错（随 submit_job 原样交回 Agent，免二次找错）"""
    parts: list[str] = []
    wait_out = (wait_out or "").strip()
    if wait_out:
        parts.append(wait_out[-800:])
    run = None
    if run_name:
        if re.fullmatch(r"[A-Za-z0-9_-]+", run_name):
            run = vk_work_dir(data_file.parent, data_file.parent.name, data_file) / "runs" / run_name
    else:
        run = _latest_run_path(data_file)
    if run is not None:
        logf = run / "render.log"
        try:
            lines = (logf.read_text(encoding="utf-8", errors="replace").splitlines()
                     if logf.exists() else [])
        except OSError:
            lines = []
        block: list[str] | None = None
        for i in range(len(lines) - 1, -1, -1):
            if lines[i].startswith("检查不通过"):   # vk guards/base.py FAIL_HEAD
                block = lines[i:]
                # Keep the actionable report, not the Python stack that follows it.
                end = next((j for j, line in enumerate(block)
                            if line.startswith("Traceback (most recent call last):")), len(block))
                block = block[:end]
                break
        if block is None:
            block = lines[-30:]
        block_txt = "\n".join(block)
        if len(block_txt) > 5000:
            block_txt = block_txt[:4900] + "\n…（检查报告过长，其余内容见渲染日志）…"
        if block_txt.strip():
            parts.append(f"── render.log（run {run.name}）──\n{block_txt}")
    detail = "\n".join(p for p in parts if p)
    return detail


_GRAPHICS_RE = re.compile(r"\[graphics\] 特效图层渲染进度 (\d+)/(\d+) 帧")


def _render_progress(data_file: Path) -> tuple[float, str] | None:
    """从最新 run 的 render.log（主源）+ 产物粗算渲染进度"""
    wk = vk_work_dir(data_file.parent, data_file.parent.name, data_file)
    runs = wk / "runs"
    if not runs.is_dir():
        return None
    rs = sorted([d for d in runs.iterdir() if d.is_dir()])
    if not rs:
        return None
    run = rs[-1]
    total_frames = None
    # timeline.json 写在 run/ 里（render_project 的 work 参数 = run），不是 wk/ 根
    timeline = read_json(run / "timeline.json")
    if timeline:
        total_frames = timeline.get("total_frames") or timeline.get("frames")
    result = read_json(run / "render.result.json")
    if result and result.get("ok"):
        return (100.0, "收尾")
    log = run / "render.log"
    if log.exists():
        try:
            text = log.read_text(encoding="utf-8", errors="replace")[-4000:]
        except OSError:
            text = ""
        if "[deliver] 已发布" in text or "[render] 叠加图形并合成完成" in text \
                or "[render] 渲染全部完成" in text:
            return (95.0, "收尾（发布中）")
        ms = _GRAPHICS_RE.findall(text)
        if ms:
            done, total = int(ms[-1][0]), int(ms[-1][1])
            if total > 0:
                # 底片/混音已完成约占三成，graphics+编码占后六成，收尾一成
                return (30.0 + 60.0 * min(1.0, done / total),
                        f"正在叠加特效并编码 {done}/{total} 帧")
        if "[render] 拼接主画面完成" in text:
            return (30.0, "主画面已拼好，正在混音/加特效")
        if "[compile]" in text:
            return (12.0, "正在排时间轴")
    # 产物阶段估算（与 render.log 阶段对应：base → mix → chrome 特效截帧 → 收尾）；
    # 只有产出逐帧目录（frames/，旧引擎/keep_frames 路径）时才用帧数精算
    done_dir = run / "frames"
    if done_dir.is_dir():
        done = sum(1 for _ in done_dir.glob("*.png")) + sum(1 for _ in done_dir.glob("*.jpg"))
        if total_frames and done:
            return (30.0 + 60.0 * min(1.0, done / total_frames), f"{done}/{total_frames} 帧")
    has_base = (run / "base.mp4").exists()
    has_mix = (run / "mix.wav").exists()
    if has_base and has_mix:
        return (70.0, "特效合成（chrome 截帧）")
    if has_base:
        return (30.0, "底片完成，混音中")
    return (0.0, "启动渲染（编译时间轴）")


_RECOVER_LOCK = threading.Lock()


def sessions_of_task(tid: str) -> list[str]:
    """按任务记录中的会话编号定位，不遍历其他会话。"""
    detail = (get_task(tid) or {}).get("detail") or {}
    return [sid for sid in detail.get('session_ids') or [] if session_dir(sid) is not None]


def _data_file_of(d: dict, job: str) -> Path | None:
    """从任务 detail 还原画布文件；detail 缺失/文件已丢 → 按工单目录画布文件兜底（j*.py / vk-*.py）。"""
    from . import store  # 延迟导入（store 模块内对 tasks 亦延迟，避免加载序循环）
    df = ROOT / d["data_file"] if d.get("data_file") else None
    if (df is None or not df.exists()) and job:
        cand = find_data_file(store.job_dir(job))
        if cand and cand.exists():
            df = cand
    return df if df and df.exists() else None


def _age_seconds(ts: str | None) -> float | None:
    if not ts:
        return None
    try:
        return max(0.0, now_ts() - time.mktime(time.strptime(ts, "%Y-%m-%dT%H:%M:%S")))
    except ValueError:
        return None


def _orphan_candidates() -> Iterator[dict]:
    """仅恢复本机在途索引，不扫描目录或等待历史快照。"""
    for tid in _live_ids():
        task = read_json(task_path(tid))
        if isinstance(task, dict) and task.get('status') in ('queued', 'running'):
            yield task


def recover_orphans(*, native_only: bool = False) -> list[dict]:
    """启动时调用：把卡在 queued/running 的任务全部重新驱动。返回恢复的任务列表。
    只恢复本实例执行过的任务；任务被其他实例持有（LockBusy）→ 跳过且不改共享状态文件。"""
    from . import locks
    if not _RECOVER_LOCK.acquire(blocking=False):
        return []
    try:
        out: list[dict] = []
        for t in _orphan_candidates():
            if t.get('instance') != session_runtime.instance_id():
                continue
            if is_active(t['id']):
                continue
            d = t.get("detail") or {}
            if native_only and t["type"] not in NATIVE_TYPES:
                continue
            try:
                if t.get("type") == "generate":
                    _resume_generate(t, d)
                elif t.get("type") == "render":
                    _resume_render(t, d)
                elif t.get("type") in NATIVE_TYPES:
                    stop_task(t["id"], "服务已重启，原任务已停止")
                    _retire_task(t["id"])
                    continue
                else:
                    _update(t["id"], status="failed", stage="失败",
                            error="后端重启，该类型任务无法自动恢复，请重新发起")
                    continue
                out.append(t)
            except locks.LockBusy as e:
                print(f"[studio] 恢复跳过 {t['id']}（{e}，他实例在跑）", flush=True)
            except Exception as e:  # noqa: BLE001
                if pool_closed_error(e):
                    continue
                _update(t["id"], status="failed", stage="失败",
                        error=f"重启自动恢复失败：{e}")
        return out
    finally:
        _RECOVER_LOCK.release()


def _resume_generate(t: dict, d: dict, reuse: bool = True) -> dict | None:
    session_runtime.require_owner(t.get('instance') or '')
    job = d.get("job") or ""
    df = _data_file_of(d, job)
    if not job or df is None:
        _update(t["id"], status="failed", stage="失败",
                error="生成因后端重启中断，且分镜脚本已不在，无法自动恢复")
        return None
    # 音频准备未完成才补跑；旧在途任务收完后可移除旧名恢复分支。collect 本身幂等。
    stage = str(t.get("stage") or "")
    tts = bool(d.get("tts", True)) and stage in (
        "排队中", "启动", "合成配音（vk tts，native 片自动跳过）", "检查音频策略（按需处理独立TTS）")
    actor = execution.CURRENT_USER.get()
    identifier = execution.for_file(df, user=actor).id if actor else execution.binding('task', t['id'])
    return start_generate(job, df, execution_id=identifier, render=bool(d.get("render", True)), tts=tts,
                          shots=d.get("shots_scope") or None,
                          session_ids=sessions_of_task(t["id"]),
                          reuse_tid=t["id"] if reuse else None)


def _resume_render(t: dict, d: dict, reuse: bool = True) -> dict | None:
    session_runtime.require_owner(t.get('instance') or '')
    job = d.get("job") or ""
    df = _data_file_of(d, job)
    if not job or df is None:
        _update(t["id"], status="failed", stage="失败",
                error="渲染因后端重启中断，且分镜脚本已不在，无法自动恢复")
        return None
    actor = execution.CURRENT_USER.get()
    identifier = execution.for_file(df, user=actor).id if actor else execution.binding('task', t['id'])
    return start_render(job, df, execution_id=identifier, session_ids=sessions_of_task(t["id"]),
                        reuse_tid=t["id"] if reuse else None)


STALE_SECONDS = {"generate": 40 * 60, "render": 15 * 60}


def scan_stale() -> list[dict]:
    """返回「驱动线程已死」的任务列表（后端本身活着）。"""
    out: list[dict] = []
    for t in list_tasks():
        if t.get("status") not in ("queued", "running"):
            continue
        if (t.get("detail") or {}).get("redriven"):
            continue
        created_age = _age_seconds(t.get("created"))
        if created_age is not None and created_age < 300:
            continue                      # 太新，等 wrap() 起来先
        age = _age_seconds(t.get("updated"))
        cap = STALE_SECONDS.get(t.get("type") or "")
        # queued 放宽 3 倍：线程池 max_workers=4，排队等池是合法状态
        if cap and age is not None and age > cap * (3 if t.get("status") == "queued" else 1):
            out.append(t)
    return out


def redrive_task(t: dict, reason: str = "") -> dict | None:
    """重驱停滞任务：旧卡 → failed（redriven 标记，旧线程晚到的 wrap 不会翻回状态），
    同参重发新任务（新 tid；两类 fn 均幂等，重跑安全）。返回新任务。"""
    with _write_lock("task", t["id"]):
        t = get_task(t["id"]) or {}
        session_runtime.require_owner(t.get('instance') or '')
        d = t.get("detail") or {}
        if t.get("status") not in ("queued", "running") or d.get("redriven"):
            return None
        age = int((_age_seconds(t.get("updated")) or 0) // 60)
        err = reason or f"驱动线程停滞（{age} 分钟无进展），已自动重发"
        tt = dict(t)
        tt["detail"] = {**d, "redriven": True}
        tt["status"] = "failed"
        tt["stage"] = "驱动停滞"
        tt["error"] = err
        tt["updated"] = now()
        _write_task(t["id"], tt)
    _log(t["id"], f"⊘ 驱动停滞，判死并重发：{err}")
    try:
        if t.get("type") == "generate":
            return _resume_generate(t, d, reuse=False)
        if t.get("type") == "render":
            return _resume_render(t, d, reuse=False)
    except Exception as e:  # noqa: BLE001 —— 重发失败（参数缺等）：旧卡已 failed，补日志
        _log(t["id"], f"⊘ 重发失败：{e}")
    return None
