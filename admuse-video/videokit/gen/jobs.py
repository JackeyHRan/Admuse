"""videokit.gen.jobs —— 异步任务台账（工作空间隔离）"""
from __future__ import annotations

import fcntl
import json
import os
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

TERMINAL = {'collected', 'failed'}


@dataclass
class TaskRecord:
    """一个已提交（或预取完成）的生成任务。"""
    tid: str                        # '<slot>.<attempt>'，工作空间内唯一
    kind: str                       # 'image' | 'video'
    slot: str
    attempt: int
    backend: str                    # 'h3' | 'sd25' | 'sd20-fast' | 图片后端名
    status: str = 'submitted'       # queued/blocked/submitted/fetched/running → collected | failed
    jid: str = ''
    endpoint: str = ''              # h3: 实例 base url（重启后仍可查/收）
    request: dict = field(default_factory=dict)   # 已 strip base64
    seed: int | None = None
    prompt: str = ''
    refs: list[str] = field(default_factory=list)
    seconds: float | None = None    # 视频段下单时长（收货 meta 用）
    error: str = ''
    ready: str = ''                 # 同步后端预取好的 tmp 文件路径
    deps: list[str] = field(default_factory=list)  # 依赖的图 slot 名（blocked 等谁：解锁/展示用）
    pid: int = 0                    # image running 在册进程 pid（跨轮失联回收判据）
    not_before: float = 0.0         # queued 的最早重下时刻（基础设施失败自动重试的退避）
    auto_retry: int = 0             # 基础设施失败自动重试代数（封顶后转终态失败）
    submitted: float = field(default_factory=time.time)
    collected: float = 0.0
    ready_at: float = 0.0             # 首次观察到远端结果就绪的时刻，不是供应商实际完成时刻
    take_tid: str = ''
    grant_id: str = ''
    grant_fingerprint: str = ''
    grant_expires_at: float = 0.0

    def to_json(self) -> dict:
        return asdict(self)

    @classmethod
    def from_json(cls, d: dict) -> 'TaskRecord':
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in known})

    @property
    def done(self) -> bool:
        return self.status in TERMINAL


class Ledger:
    """工作空间内的任务台账（单文件 JSON，原子写）。"""

    def __init__(self, work: str | Path):
        self.work = Path(work)
        self.path = self.work / 'jobs' / 'ledger.json'
        self._lock_path = self.work / 'jobs' / '.lock'
        self._known: dict | None = None   # 本对象上次读到/写下的任务内容

    # ── 读写 ──
    def load(self) -> dict[str, TaskRecord]:
        if not self.path.exists():
            self._known = {}
            return {}
        d = json.loads(self.path.read_text(encoding='utf-8'))
        self._known = d.get('tasks', {})
        return {k: TaskRecord.from_json(v) for k, v in d.get('tasks', {}).items()}

    def save(self, tasks: dict[str, TaskRecord]) -> None:
        data = {k: v.to_json() for k, v in tasks.items()}
        if data == self._known:
            return      # 内容没变不重写：收货每轮都会 save，共享盘上每次写都是几次远程往返
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps({'workspace': str(self.work.resolve()),
                                   'saved_at': time.time(), 'tasks': data},
                                  ensure_ascii=False, indent=1), encoding='utf-8')
        os.replace(tmp, self.path)                     # 原子写，不留半截台账
        self._known = data

    def upsert(self, rec: TaskRecord) -> None:
        tasks = self.load()
        tasks[rec.tid] = rec
        self.save(tasks)

    def pending(self, kind: str | None = None) -> list[TaskRecord]:
        return [t for t in self.load().values()
                if not t.done and (kind is None or t.kind == kind)]

    def has_active(self, tid: str) -> bool:
        t = self.load().get(tid)
        return t is not None and not t.done

    def slot_busy(self, slot: str, kind: str) -> bool:
        """该 slot 是否有未终态任务（queued/blocked/submitted/fetched/running）——
        在途不重复计划新 attempt，等 collect 收敛（防并发双下）。"""
        return any(not t.done and t.slot == slot and t.kind == kind
                   for t in self.load().values())

    # ── 收货互斥（多进程同时 collect 不双入库）──
    @contextmanager
    def lock(self):
        self._lock_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self._lock_path, 'w') as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)


def render_pid_file(work: str | Path) -> Path:
    return Path(work) / 'render.pid'


def render_log_file(work: str | Path) -> Path:
    return Path(work) / 'render.log'


def render_result_file(work: str | Path) -> Path:
    return Path(work) / 'render.result.json'


def new_render_run(work: str | Path) -> Path:
    """建一个新 run 目录并把它写成 LATEST 指针，返回目录路径。"""
    runs = Path(work) / 'runs'
    base = f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
    d = runs / base
    k = 1
    while d.exists():                       # 同秒同进程再提交（测试/连发）→ 加序号保证唯一
        k += 1
        d = runs / f'{base}-{k}'
    d.mkdir(parents=True)
    (runs / 'LATEST').write_text(d.name + '\n', encoding='utf-8')
    return d


def latest_render_run(work: str | Path) -> Path | None:
    """最近一次提交的 run 目录（LATEST 指针优先，退化为名字最大的；没有则 None）。"""
    w = Path(work)
    runs = w / 'runs'
    if runs.is_dir():
        ptr = runs / 'LATEST'
        if ptr.exists():
            d = runs / ptr.read_text(encoding='utf-8').strip()
            if d.is_dir():
                return d
        ds = sorted(p for p in runs.iterdir() if p.is_dir())
        if ds:
            return ds[-1]
    if (w / 'render.pid').exists() or (w / 'render.result.json').exists():
        return w
    return None


def pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except (ProcessLookupError, PermissionError):
        return False


def read_pid(work: str | Path) -> int | None:
    p = render_pid_file(work)
    if not p.exists():
        return None
    try:
        return int(p.read_text().strip())
    except ValueError:
        return None


__all__ = ['TaskRecord', 'Ledger', 'TERMINAL', 'render_pid_file', 'render_log_file',
           'render_result_file', 'new_render_run', 'latest_render_run',
           'pid_alive', 'read_pid']
