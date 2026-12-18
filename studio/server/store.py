"""工单、样本与资产的展示数据。"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
import stat
import sys
import threading
import time
import traceback
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import closing
from functools import partial
from itertools import islice

_log = logging.getLogger("studio.store")
from datetime import datetime
from pathlib import Path

from .common import (ARCHIVE_GROUP, ROOT, _ROOT_S, VIDEOKIT_DIR, data_file_title,
                     find_data_file,
                     is_job_name, now, read_json, rel, run_vk, vk_work_dir, write_json,
                     sample_id_of, sample_of_dir, sample_token, samples_dir, read_text_cached, _stat_of, _group_subdirs, invalidate_path, file_fingerprint,
                     tree_attr)


class _Memo:
    """列表级 stale-while-revalidate 缓存。"""

    def __init__(self, max_entries: int = 64):
        self.lock = threading.Lock()
        self.d: dict[tuple, tuple[float, object]] = {}
        self.max = max_entries
        self._refreshing: set[tuple] = set()
        self._pending: dict[tuple, Future] = {}
        self._generation = 0

    def invalidate(self, prefix: tuple) -> None:
        with self.lock:
            self._generation += 1
            self.d = {k: e for k, e in self.d.items() if k[:len(prefix)] != prefix}

    def _store(self, key: tuple, ttl: float, v: object, generation: int) -> None:
        now = time.monotonic()
        with self.lock:
            if generation != self._generation:
                return
            if len(self.d) >= self.max:
                self.d = {k: e for k, e in self.d.items() if e[0] > now}
            self.d[key] = (now + ttl, v)

    def _bg_refresh(self, key: tuple, ttl: float, fn, generation: int) -> None:
        token = (key, generation)
        try:
            v = fn()
            if v is not None:
                self._store(key, ttl, v, generation)
        except Exception:
            _log.warning("memo bg refresh failed: %r\n%s", key, traceback.format_exc())
        finally:
            with self.lock:
                self._refreshing.discard(token)

    def get(self, key: tuple, ttl: float, fn, prefix: tuple | None = None) -> object:
        with self.lock:
            generation = self._generation
            ent = self.d.get(key)
            exact = ent is not None
            if ent is None and prefix:
                cands = [e for k, e in self.d.items()
                         if k[:len(prefix)] == prefix and k != key]
                if cands:
                    ent = max(cands, key=lambda e: e[0])
            if ent is not None:
                if exact and ent[0] > time.monotonic():
                    return ent[1]
                token = (key, generation)
                busy = token in self._refreshing
                if not busy:
                    self._refreshing.add(token)
            else:
                token = (key, generation)
                pending = self._pending.get(token)
                leader = pending is None
                if leader:
                    pending = self._pending[token] = Future()
        if ent is not None:
            if not busy:
                _REFRESH_POOL.submit(self._bg_refresh, key, ttl, fn, generation)
            return ent[1]
        if not leader:
            return pending.result()
        try:
            v = fn()
            if v is not None:
                self._store(key, ttl, v, generation)
            pending.set_result(v)
            return v
        except BaseException as error:
            pending.set_exception(error)
            raise
        finally:
            with self.lock:
                self._pending.pop(token, None)


_memo = _Memo()
# SWR 后台重算专用池（不与 _SCAN_POOL/_IO_POOL 混用，防同池嵌套死锁）
_REFRESH_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix="memo-refresh")

_SCAN_POOL = ThreadPoolExecutor(max_workers=5, thread_name_prefix="jobs-scan")
_IO_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="jobs-io")


def _background_io_map(fn, items):
    """后台分批提交，给当前工单读取留出队列位置；结果保持输入顺序。"""
    items = iter(items)
    while batch := list(islice(items, 25)):
        yield from _IO_POOL.map(fn, batch)


def _dir_listing_key(base: Path) -> tuple | None:
    """目录条目 (name, mtime_ns) 序列作 key：新增/删除/改名条目必变 key。"""
    try:
        return tuple(sorted((d.name, d.stat().st_mtime_ns) for d in base.iterdir()))
    except OSError:
        return None

# ── 特效 / 花字（videokit 注册表进程内直读；缩略图 meta 来自 fxpreview）──────────
def _fx_title(doc: str) -> str:
    """展示名 = doc 首个冒号前的短语（「TikTok 原生文字贴纸：…」→「TikTok 原生文字贴纸」）。"""
    parts = [p.strip() for p in re.split(r"[：（(,，；;—]|(?<!\d):(?!\d)", doc) if p.strip()]
    if not parts:
        return ""
    head = parts[0] if len(parts[0]) >= 3 or len(parts) == 1 else parts[1]   # 「花字：荧光笔划线样式…」取后半
    return head if len(head) <= 24 else ""


def fx_list() -> list[dict]:
    from . import fxpreview
    _vk_reload_if_stale()
    if str(VIDEOKIT_DIR) not in sys.path:
        sys.path.insert(0, str(VIDEOKIT_DIR))
    from videokit.fx import registry as R
    previews = set(fxpreview.kinds())
    thumbs = fxpreview.thumb_meta()
    fxpreview.ensure_thumbs_async()
    items = []
    for cat, (cat_name, _desc, ks) in R.categories().items():
        for k in ks:
            sp = R.spec(k)
            g = R.group_of(k)
            tags = list(R.tags_of(k))
            items.append({
                "kind": k, "layer": sp.layer, "title": _fx_title(sp.doc), "desc": sp.doc,
                "fields": ",".join(n for n, v in sp.schema.items() if v[1]),
                "cat": cat, "cat_name": cat_name, "group": g, "group_name": R.GROUPS[g],
                "tags": tags, "preview": k in previews, "thumb": thumbs.get(k),
            })
    order = list(R.GROUPS)
    items.sort(key=lambda x: order.index(x["group"]))      # 「全部」按分组排，组内保持分类注册序
    return items


def fx_detail(kind: str) -> str:
    code, out = run_vk(["explain", "fx", kind], timeout=120)
    return out if code == 0 else f"未找到特效 {kind}"


# ── 音效 / BGM ────────────────────────────────────────────────────────
AUDIO_EXTS = {".mp3", ".wav", ".ogg", ".flac", ".m4a"}

import sqlite3

_AUDIO_DB = ROOT / "data" / "library.db"
_audio_conn: sqlite3.Connection | None = None
_audio_conn_key: tuple | None = None


def _audio_query(sql: str) -> list[dict]:
    global _audio_conn, _audio_conn_key
    if not _AUDIO_DB.exists():
        return []
    try:
        st = _AUDIO_DB.stat()
        key = (st.st_mtime_ns, st.st_size)
        if _audio_conn is None or _audio_conn_key != key:
            if _audio_conn is not None:
                try:
                    _audio_conn.close()
                except Exception:
                    pass
            _audio_conn = sqlite3.connect(f"file:{_AUDIO_DB}?mode=ro", uri=True, check_same_thread=False)
            _audio_conn.row_factory = sqlite3.Row
            _audio_conn_key = key
        return [dict(r) for r in _audio_conn.execute(sql).fetchall()]
    except Exception:
        _log.exception("audio db query failed")
        return []


def _parse_tags(v) -> list[str]:
    """tags 列：JSON 数组字符串（主流）；兼容分号/逗号分隔串。"""
    if not v:
        return []
    try:
        d = json.loads(v)
        if isinstance(d, list):
            return [str(x).strip() for x in d if str(x).strip()]
    except Exception:
        pass
    return [s.strip() for s in re.split(r"[;；,，]", str(v)) if s.strip()]


def _file_rel(file_path) -> str:
    """库内 file_path → /media?f= 可用的仓库相对路径；仓库外 = 空（前端跳过播放器）"""
    s = str(file_path or "").strip()
    if not s:
        return ""
    root_s = _ROOT_S or str(ROOT)
    if s.startswith(root_s):            # 仓库内绝对路径 → 纯字符串 relpath，零 IO
        relp = os.path.relpath(s, root_s)
    elif not s.startswith("/"):         # 相对路径（库主流形态）→ 直接归一化，零 IO
        relp = os.path.normpath(s)
    else:
        try:
            return rel(s)
        except Exception:
            return ""
    return "" if relp.startswith("..") else relp


def sfx_list() -> list[dict]:
    """音效库：data/library.db sfx_files 全字段——category（11 类）/"""
    rows = _audio_query(
        "SELECT sfx_id, name, description, category, tags, format, duration, "
        "file_path, source, license FROM sfx_files ORDER BY category, name")
    if rows:
        return [{
            "sfx_id": r.get("sfx_id"), "name": r.get("name"),
            "file": _file_rel(r.get("file_path")),
            "pack": Path(str(r.get("file_path") or "")).parent.name,
            "cat": r.get("category") or "",
            "desc": r.get("description") or "",
            "tags": _parse_tags(r.get("tags")),
            "format": r.get("format") or "",
            "duration": r.get("duration"),
            "source": r.get("source") or "", "license": r.get("license") or "",
        } for r in rows]

    # 兼容兜底：目录扫描（老字段名，cat = 包名去 kenney_ 前缀）
    base = ROOT / "assets" / "sfx-library"

    def _scan() -> list[dict]:
        items = []
        if not base.exists():
            return items
        for pack_dir in sorted(base.iterdir()):
            if not pack_dir.is_dir():
                continue
            for f in sorted(pack_dir.rglob("*")):
                if f.suffix.lower() in AUDIO_EXTS:
                    items.append({
                        "name": f.stem, "file": rel(f), "pack": pack_dir.name,
                        "cat": pack_dir.name.replace("kenney_", ""),
                    })
        return items

    key = _dir_listing_key(base)
    if key is None:
        return []
    return _memo.get(("sfx",) + key, 120.0, _scan, ("sfx",))


def bgm_list() -> list[dict]:
    """List the workspace BGM collection or the bundled starter catalogue."""
    try:
        with _vk_lock:
            from videokit.lookup import bgm_url, connect_bgm
            db = connect_bgm(ROOT)
        with closing(db):
            rows = [dict(row) for row in db.execute("SELECT * FROM bgm_files ORDER BY mood, name")]
    except (OSError, sqlite3.Error):
        _log.exception("BGM library query failed")
        return []
    if rows:
        out = []
        for r in rows:
            vocal = ""
            try:
                mi = json.loads(r["meta_info"]) if r.get("meta_info") else {}
                vocal = str(mi.get("vocal") or "")
            except Exception:
                pass
            out.append({
                "bgm_id": r.get("bgm_id"), "name": r.get("name"),
                "file": bgm_url(r) or '',
                "mood": r.get("mood") or "", "artist": r.get("artist") or "",
                "duration": r.get("duration"), "desc": r.get("description") or "",
                "tags": _parse_tags(r.get("tags")), "vocal": vocal,
                "gen_model": r.get("gen_model") or "",
                "source": r.get("source") or "", "license": r.get("license") or "",
            })
        return out

    return []


# ── 样本：git 跟踪的样本源码 + 本工作区素材；详情页就是工单页（工单名 sample-<id>）──
def _samples_lib():
    if str(VIDEOKIT_DIR) not in sys.path:
        sys.path.insert(0, str(VIDEOKIT_DIR))
    from videokit import samples
    return samples


def _sample_notes() -> dict[str, str]:
    """样本索引的一句话说明（唯一展示名）：卡片抬头、样本页标题、Agent 查样本都读它。"""
    base = ROOT / "samples" / "index"
    key = _dir_listing_key(base)
    if key is None:
        return {}

    def _scan() -> dict[str, str]:
        out: dict[str, str] = {}
        for e in _samples_lib().load_entries(ROOT):
            note = str(e.get("note") or "").strip()
            if note:
                out[str(e.get("id"))] = note
        return out

    # 前缀必须只圈本类缓存：("samples",) 会兜到样本列表的 list，取 .get 直接 AttributeError
    return _memo.get(("sample-notes",) + key, 30.0, _scan, ("sample-notes",))


def _sample_final(d: Path, mf: dict) -> Path | None:
    """样本的成片：manifest 登记的 master 优先；只拷过成片、没带 manifest 的样本目录取 output/ 里最新的 mp4。"""
    master = d / mf["master"] if mf.get("master") else None
    if master is not None and master.is_file():
        return master
    try:
        files = [p for p in (d / "output").iterdir() if p.is_file() and p.suffix.lower() == ".mp4"]
    except OSError:
        return None
    return max(files, key=lambda p: (p.stat().st_mtime_ns, p.stat().st_size), default=None)


def _job_manifest(d: Path, *, strict: bool = False) -> dict:
    """工单发布清单：只认 JSON 对象；工单根是 Agent 可写区，
    同名非契约文件（如评测脚本把分片表存成列表）按无清单处理，不打挂扫描。"""
    mf = read_json(d / "manifest.json", strict=strict)
    return mf if isinstance(mf, dict) else {}


def _sample_summary(entry: dict) -> dict:
    info = _samples_lib().inspect_entry(ROOT, entry)
    d = samples_dir() / info["id"]
    mf = _job_manifest(d)
    master = _sample_final(d, mf)
    tags = entry.get("tags") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in re.split(r"[;；,，/]", tags) if t.strip()]
    note = str(entry.get("note") or "").strip()
    size = mf.get("size") or {}
    width, height = size.get("width"), size.get("height")
    latest = max((v for v in (mf.get("versions") or []) if isinstance(v, dict)),
                 key=lambda v: str(v.get("key") or ""), default={})
    return {
        "id": info["id"],
        "job": sample_token(info["id"]),        # 打开样本页 / 绑定对话用的工单名
        "source_job": info["job"],              # 来源工单，只用于追溯
        "title": note or data_file_title(d) or mf.get("title") or "",
        "note": note,
        "tags": [str(t) for t in tags],
        "created": str(entry.get("created") or ""),
        "code": info["code"],
        "files": info["files"],
        "media": info["media"],
        "missing": info.get("missing") or [],
        "problems": info["problems"],
        "final": rel(master) if master else None,
        # 画幅与时长：样本库按画幅自适应排版，竖屏/横屏卡片不能都塑成 16:9
        "size": {"width": width, "height": height} if width and height else None,
        "seconds": latest.get("seconds"),
        "rendered": mf.get("updated") or None,
    }


def sample_detail(sample_id: str) -> dict | None:
    if not is_job_name(sample_id):
        return None
    entry = _samples_lib().entry_of(ROOT, sample_id)
    return _sample_summary(entry) if entry else None


def samples_list() -> list[dict]:
    """样本库列表（新收入的在前）。成片变化由渲染发布后的 note_job 失效。"""
    base = ROOT / "samples" / "index"
    key = _dir_listing_key(base)
    if key is None:
        return []

    def _scan() -> list[dict]:
        entries = _samples_lib().load_entries(ROOT)
        # 每条样本都要读源码 + manifest 判素材/待修（ceph 上单条几十 ms，串行 25 条就上秒）
        items = list(_background_io_map(_sample_summary, entries))
        items.sort(key=lambda x: (x["created"], x["id"]), reverse=True)
        return items

    return _memo.get(("samples",) + key, 30.0, _scan, ("samples",))


# ── 工单 ──────────────────────────────────────────────────────────────
JOBS_DIR = ROOT / "production" / "jobs"

JOB_GROUP_FRONT = "front"
JOB_GROUPS = ("front", "api")

_JOB_DIR_INDEX: dict[str, tuple[str, Path]] = {}   # job → (JOBS_DIR 基路径, 目录)（扫描循环回填，探测兑底也回填；
                                                 #  基路径分量让测试间 JOBS_DIR 切换后旧条目自动失效）
_JOB_DIR_LOCK = threading.Lock()


def _job_is_leaf(d: Path) -> bool:
    return is_job_name(d.name)


def _group_of_dir(d: Path) -> str:
    """工单目录 → 分组名（平铺根 = front）。"""
    try:
        rel = d.relative_to(JOBS_DIR)
    except (ValueError, OSError):
        return JOB_GROUP_FRONT
    return rel.parts[0] if len(rel.parts) > 1 else JOB_GROUP_FRONT


def job_dir(job: str) -> Path:
    """job → 工单目录（层级感知）：平铺根 → 各分组子目录；不存在时回平铺路径
    （调用方 is_dir()/read_json 自行判缺）。索引优先，探测兑底（仅未命中时 1~N 次 stat）。"""
    sample = sample_id_of(job)
    if sample:
        return samples_dir() / sample
    base = str(JOBS_DIR)
    with _JOB_DIR_LOCK:
        hit = _JOB_DIR_INDEX.get(job)
    if hit is not None and hit[0] == base and hit[1].is_dir():
        return hit[1]
    d = JOBS_DIR / job
    if d.is_dir():
        _JOB_DIR_INDEX[job] = (base, d)
        return d
    for group in JOB_GROUPS:
        if group == JOB_GROUP_FRONT:
            continue
        c = JOBS_DIR / group / job
        if c.is_dir():
            _JOB_DIR_INDEX[job] = (base, c)
            return c
    for g in _group_subdirs(JOBS_DIR, _job_is_leaf):   # 含 legacy 归档
        if g.name in JOB_GROUPS and g.name != JOB_GROUP_FRONT:
            continue
        c = g / job
        if c.is_dir():
            _JOB_DIR_INDEX[job] = (base, c)
            return c
    return d


def job_key(d: Path) -> str:
    """工单目录 → 工单接口里的名字：样本目录是 sample-<id>，其余就是目录名。"""
    sample = sample_of_dir(d)
    return sample_token(sample) if sample else d.name


def job_group(job: str) -> str:
    """工单 → 分组名（平铺根 = front）。"""
    return _group_of_dir(job_dir(job))

REVIEW_FILE = "review.json"
REVIEW_STATUS = ("pass", "fail", "pending")


def job_review(job: str, *, strict: bool = False) -> dict:
    """读工单人工核验标记 → {status, passed, updated_at}；无文件=默认待核验。"""
    j = read_json(job_dir(job) / REVIEW_FILE, strict=strict)
    if not isinstance(j, dict):
        j = {}
    st = j.get("status")
    if st not in REVIEW_STATUS:
        st = "pass" if j.get("passed") else "pending"
    return {
        "status": st,
        "passed": st == "pass",
        "updated_at": j.get("updated_at") or None,
    }


_JOBS_REV = {"n": 0}               # 变更信号（review 切换等无 mtime 可依的写路径拨号）


def jobs_rev() -> int:
    """变更拨号读数（_invalidate_job_entry 拨号）。跨模块缓存失效信号用：
    以 rev+TTL 为键的结果缓存据此即时失效。"""
    return _JOBS_REV["n"]


def _invalidate_job_entry(job: str) -> None:
    """使单条目及在途构建失效，供无展示数据的写路径使用。"""
    with _JOBS_SNAP_LOCK:
        _JOBS_ENTRIES.pop(job, None)
        _GENINFO_MEMO.pop(job, None)
        _memo.invalidate(("job", job))
        key = (str(JOBS_DIR), job)
        _JOBS_GENERATIONS[key] = _JOBS_GENERATIONS.get(key, 0) + 1
        _JOBS_REV["n"] += 1


def note_job(d: Path) -> None:
    """落盘后同步发布单条目，不等待后台扫描或目录属性缓存。"""
    sample = sample_of_dir(d)
    if sample:
        # 样本不进工单列表：只让样本页和样本库立刻看到新成片/新画布
        token = sample_token(sample)
        with _JOBS_SNAP_LOCK:
            key = (str(JOBS_DIR), token)
            _JOBS_GENERATIONS[key] = _JOBS_GENERATIONS.get(key, 0) + 1
            _GENINFO_MEMO.pop(token, None)
            _memo.invalidate(("job", token))
        _memo.invalidate(("samples",))
        return
    if not _job_is_leaf(d) or not d.is_dir():
        return
    with _JOBS_SNAP_LOCK:
        _JOBS_REV["n"] += 1
        key = (str(JOBS_DIR), d.name)
        _JOBS_GENERATIONS[key] = _JOBS_GENERATIONS.get(key, 0) + 1
        token = (str(JOBS_DIR), _JOBS_GENERATIONS[key])
        _JOBS_REMOVED.discard(key)
        _JOBS_ORDER["names"] = {**_JOBS_ORDER["names"], d.name: (d, _group_of_dir(d))}
        _GENINFO_MEMO.pop(d.name, None)
        _memo.invalidate(("job", d.name))
        with _JOB_DIR_LOCK:
            _JOB_DIR_INDEX[d.name] = (str(JOBS_DIR), d)
    try:
        _rebuild_job_entry(d.name, d, _shared_tasks(), time.time(), token)
        _publish_jobs_snap(ready=False)
    except (OSError, ValueError):
        _log.exception("job snapshot update failed: %s", d.name)


def forget_job(job: str) -> None:
    """仅在已确认成功删除后调用；拒绝在途扫描和陈旧目录属性复活工单。"""
    with _JOBS_SNAP_LOCK:
        _JOBS_REV["n"] += 1
        key = (str(JOBS_DIR), job)
        _JOBS_GENERATIONS[key] = _JOBS_GENERATIONS.get(key, 0) + 1
        _JOBS_REMOVED.add(key)
        _JOBS_ENTRIES.pop(job, None)
        _GENINFO_MEMO.pop(job, None)
        _memo.invalidate(("job", job))
        _JOBS_ORDER["names"] = {n: p for n, p in _JOBS_ORDER["names"].items() if n != job}
        _JOBS_SNAP["items"] = [it for it in _JOBS_SNAP["items"] if it["job"] != job]
        _JOBS_SNAP["rev"] = _JOBS_REV["n"]
        _JOBS_PENDING.discard(job)
        with _JOB_DIR_LOCK:
            _JOB_DIR_INDEX.pop(job, None)


def set_job_review(job: str, status: str | None = None) -> dict:
    """更新人工核验标记（部分更新：None=不动），原子写，返回最新状态。"""
    d = job_dir(job)
    if not d.is_dir() or not is_job_name(job):
        raise FileNotFoundError(job)
    if status is not None and status not in REVIEW_STATUS:
        raise ValueError(status)
    cur = read_json(d / REVIEW_FILE)
    if not isinstance(cur, dict):
        cur = {}
    cur.pop("required", None)  # 旧双位时代残留字段，写时清掉不留叠加态
    if status is not None:
        cur["status"] = status
        cur["passed"] = status == "pass"  # 旧布尔位保持同步（pass⇔true）
    cur["updated_at"] = now()
    write_json(d / REVIEW_FILE, cur)
    note_job(d)
    return job_review(job)


DESIGN_MD_NAMES = ("DESIGN.md", "JOB.md")
DESIGN_MD_MAX = 120_000  # 设计稿正文上限（字符）：工单页/对话卡直接内联渲染


def _design_md(d: Path) -> tuple[str | None, str | None]:
    """工单设计稿（DESIGN.md / JOB.md）：仓库相对路径 + 正文（截断，走文本缓存）。"""
    for name in DESIGN_MD_NAMES:
        p = d / name
        if p.is_file():
            content = read_text_cached(p, errors="replace") or ""
            if len(content) > DESIGN_MD_MAX:
                content = content[:DESIGN_MD_MAX] + f"\n\n…（已截断，全文 {p.stat().st_size} 字符）"
            return rel(p), content
    return None, None


def _design_title(d: Path) -> str | None:
    """设计稿首个 # 标题（进行中工单列表/卡片用；没有就 None）。"""
    for name in DESIGN_MD_NAMES:
        p = d / name
        if not p.is_file():
            continue
        t = read_text_cached(p, errors="replace")
        if t is None:
            continue
        for line in t.splitlines()[:30]:
            line = line.strip()
            if line.startswith("# "):
                return line[2:].strip()[:120]
    return None


def jobs_list(limit: int = 120, group: str = "") -> list[dict]:
    """兼容包装（旧调用点：app 预热 /api/jobs 默认路径）：见 jobs_browse。"""
    return jobs_browse(limit=limit, group=group)["items"]


def jobs_browse(limit: int = 120, group: str = "", offset: int = 0,
                q: str = "", published_only: bool = False) -> dict:
    """工单列表快照筛选与分页；已有快照不访问文件系统。"""
    nowm = time.monotonic()
    with _JOBS_SNAP_LOCK:
        for g in ((group,) if group else JOB_GROUPS):
            _JOBS_GROUP_SEEN[g] = nowm
    _ensure_jobs_snap(full=limit <= 0, group=group)
    with _JOBS_SNAP_LOCK:
        items = list(_JOBS_SNAP["items"])
    if published_only:
        items = [x for x in items if not x.get("pending")
                 and isinstance(x.get("master"), str) and x["master"].strip()]
    if group:
        items = [x for x in items if x.get("group", JOB_GROUP_FRONT) == group]
    if q:
        ql = q.lower()
        items = [x for x in items if ql in ((x.get("title") or "") + x["job"]).lower()]
    total = len(items)
    page = items if limit <= 0 else items[offset:offset + limit]
    return {"items": page, "total": total}


def _layout_group_dirs(top: list[Path]) -> list[Path]:
    """分组候选目录 = 一级非点号、非工单名目录（按名排序，key 确定性）"""
    return [d for d in sorted(top, key=lambda p: p.name)
            if d.is_dir() and not d.name.startswith(".") and not is_job_name(d.name)
            and d.name != ARCHIVE_GROUP]


def _jobs_layout_key() -> tuple:
    """后台布局指纹；仅确认缺失可为空，IO 错误必须保留旧快照。"""
    try:
        k0 = JOBS_DIR.stat().st_mtime_ns
        top = list(JOBS_DIR.iterdir())
    except FileNotFoundError:
        return ()
    k = (str(JOBS_DIR), k0)
    for g in _layout_group_dirs(top):
        k += (g.name, g.stat().st_mtime_ns)
    return k


_JOBS_REFRESH_LIMIT = 120        # 快照只热维护每组最新 N 条（工单号名序=时间序）
_JOBS_ENTRIES: dict[str, tuple[tuple, dict | None]] = {}   # job → (mtime 指纹, 条目)
_JOBS_ORDER: dict = {"key": None, "names": {}}        # readdir 记忆（根+组 mtime 复合键）→ job → (目录, 组)
_JOBS_SNAP: dict = {"ready": False, "items": [], "rev": -1}
_JOBS_SNAP_LOCK = threading.Lock()
_JOBS_REMOVED: set[tuple[str, str]] = set()
_JOBS_GENERATIONS: dict[tuple[str, str], int] = {}
_JOBS_GROUP_SEEN: dict[str, float] = {}       # 组 → monotonic（请求活跃组）
_JOBS_GROUP_REFRESHED: dict[str, float] = {}  # 组 → monotonic（热区上次指纹刷新）
_JOBS_GROUP_TTL = 300.0
_JOBS_FULL: dict = {"key": None, "ts": 0.0}   # ts=0：本次启动还没做过全量复核，后台下一拍就补
_JOBS_FULL_PERIOD = 1800.0   # 全量复核：每条一次递归属性读取，近万个工单要几分钟，不必常跑
# 后台快照周期（秒）：只影响跨实例/外部写入在列表里的可见延迟，本实例写入由 note_job/forget_job 立即发布。
_JOBS_RECHECK_PERIOD = float(os.environ.get('STUDIO_JOBS_RECHECK_S') or 120)
# 存储回收在跑时降频：它每秒都在 rename/rmdir 工单目录，扫描缓存必然失效，别和删除抢共享盘。
_JOBS_RECHECK_PERIOD_IDLE = _JOBS_RECHECK_PERIOD * 6
_JOBS_BUILD_LOCK = threading.Lock()
_JOBS_PENDING: set = set()   # 进行中（pending）条目名（_jobs_refresh 随快照重建）
_JOBS_RECHECK: dict = {"key": None, "ts": 0.0}   # pending 廉价重检的跳过戳（5s 窗口）
_JOBS_BG = {"on": False}
_JOBS_BG_GATE = {"on": True}   # 后台刷新开关（单测置 False，见 conftest：后台线程跨测试扫真目录
                                # + 持锁时请求路径回旧快照的兑底 = JOBS_DIR 换目录 flake 源）


def _mt_ns(p: Path | None) -> int:
    if p is None:
        return -1
    try:
        return p.stat().st_mtime_ns
    except OSError:
        return -1


def _job_fingerprint(d: Path) -> tuple:
    """后台单条目指纹；目录或文件 IO 失败不得当作删除。ceph 上读目录的递归改动时间
    （一次操作覆盖整棵子树），否则退回目录、manifest、review、画布四处 stat。"""
    rctime = tree_attr(d, "rctime")
    if rctime is not None:
        return ("rctime", rctime)
    st = d.stat()

    def mt(p: Path | None) -> tuple | None:
        if p is None:
            return None
        try:
            return file_fingerprint(p.stat())
        except FileNotFoundError:
            return None

    return (file_fingerprint(st), mt(d / "manifest.json"), mt(d / "review.json"),
            mt(find_data_file(d)))


def _needs_rebuild(prev: tuple | None, d: Path) -> bool:
    """进行中条目的进度来自任务表（不在工单目录里），总要重建；其余条目指纹没变就复用。
    非 ceph 盘的指纹只看四个文件，空条目也每轮重查。"""
    if prev is None or (prev[1] is not None and prev[1].get("pending")):
        return True
    fingerprint = _job_fingerprint(d)
    if fingerprint[0] == "rctime":
        return prev[0] != fingerprint
    return prev[1] is None or prev[0] != fingerprint


def _rebuild_job_entry(name: str, d: Path, all_tasks: list, now: float,
                       token: tuple | None = None) -> dict | None:
    with _JOBS_SNAP_LOCK:
        if token is None:
            token = (str(JOBS_DIR), _JOBS_GENERATIONS.get((str(JOBS_DIR), name), 0))
    invalidate_path(d / "manifest.json")
    ent = _jobs_list_one(d, all_tasks, now)
    fingerprint = _job_fingerprint(d)
    with _JOBS_SNAP_LOCK:
        if token == (str(JOBS_DIR), _JOBS_GENERATIONS.get((str(JOBS_DIR), name), 0)):
            _JOBS_ENTRIES[name] = (fingerprint, ent)
    return ent


def _scan_dirs(base: Path) -> list[tuple[Path, bool]]:
    """列目录并带回是否目录：用目录项自带的类型，不逐项 stat（上千个工单在共享盘上要一秒多）。"""
    with os.scandir(base) as entries:
        return [(Path(e.path), e.is_dir()) for e in entries]


def _jobs_names(groups: tuple[str, ...] | None = None) -> dict:
    """后台目录复核；热区只扫描活跃组，周期全量扫描保留双布局。"""
    with _JOBS_SNAP_LOCK:
        token = (str(JOBS_DIR), _JOBS_REV["n"])
    if groups is None:
        key = _jobs_layout_key()
        with _JOBS_SNAP_LOCK:
            if _JOBS_ORDER["key"] == key:
                return dict(_JOBS_ORDER["names"])
        top = _scan_dirs(JOBS_DIR) if key else []
        selected = None
    else:
        try:
            root_key = file_fingerprint(JOBS_DIR.stat())
            top = _scan_dirs(JOBS_DIR)
        except FileNotFoundError:
            root_key, top = None, []
        group_keys = {}
        for group in groups:
            try:
                st = (JOBS_DIR / group).stat()
                group_keys[group] = (str(JOBS_DIR), root_key, file_fingerprint(st))
            except FileNotFoundError:
                group_keys[group] = (str(JOBS_DIR), root_key, None)
        with _JOBS_SNAP_LOCK:
            previous = _JOBS_ORDER.get("groups", {})
            selected = {g for g in groups if previous.get(g) != group_keys[g]}
            if not selected:
                return dict(_JOBS_ORDER["names"])
    out: dict = {}
    for d, is_dir in top:
        if is_job_name(d.name):
            if (selected is None or JOB_GROUP_FRONT in selected) and is_dir:
                out[d.name] = (d, JOB_GROUP_FRONT)
        elif (not d.name.startswith(".") and d.name != ARCHIVE_GROUP
              and (selected is None or d.name in selected) and is_dir):
            for c, c_dir in _scan_dirs(d):
                if c_dir and is_job_name(c.name) and c.name not in out:
                    out[c.name] = (c, d.name)
    with _JOBS_SNAP_LOCK:
        if token != (str(JOBS_DIR), _JOBS_REV["n"]):
            return dict(_JOBS_ORDER["names"])
        if selected is not None:
            retained = {n: p for n, p in _JOBS_ORDER["names"].items() if p[1] not in selected}
            retained.update(out)
            out = retained
            _JOBS_ORDER.setdefault("groups", {}).update(group_keys)
            _JOBS_ORDER["key"] = None
        else:
            _JOBS_ORDER["key"] = key
            _JOBS_ORDER.pop("groups", None)
        out = {n: p for n, p in out.items() if (str(JOBS_DIR), n) not in _JOBS_REMOVED}
        _JOBS_ORDER["names"] = out
        with _JOB_DIR_LOCK:
            base = str(JOBS_DIR)
            _JOB_DIR_INDEX.clear()
            _JOB_DIR_INDEX.update({n: (base, p) for n, (p, _g) in out.items()})
    return dict(out)


def _publish_jobs_snap(token: tuple | None = None, *, ready: bool = True,
                       groups: tuple[str, ...] = ()) -> None:
    with _JOBS_SNAP_LOCK:
        if token is not None and token != (str(JOBS_DIR), _JOBS_REV["n"]):
            return
        items = [entry[1] for n in _JOBS_ORDER["names"]
                 if (entry := _JOBS_ENTRIES.get(n)) is not None and entry[1] is not None]
        items.sort(key=lambda x: x.get("job", ""), reverse=True)
        _JOBS_SNAP.update({"ready": _JOBS_SNAP["ready"] or ready, "root": str(JOBS_DIR),
                           "items": items, "rev": _JOBS_REV["n"]})
        _JOBS_SNAP.setdefault("groups_ready", set()).update(groups)
        _JOBS_PENDING.clear()
        _JOBS_PENDING.update(it["job"] for it in items if it.get("pending"))


_JOBS_TASKS: dict = {"ts": 0.0, "list": None}
_JOBS_TASKS_MAX_AGE = 3.0


def _shared_tasks() -> list:
    """后台构建与写后同步共享任务表，3s 内复用一次读取。"""
    now = time.time()
    if _JOBS_TASKS["list"] is not None and now - _JOBS_TASKS["ts"] < _JOBS_TASKS_MAX_AGE:
        return _JOBS_TASKS["list"]
    from . import tasks as _tasks  # 延迟导入避免模块级循环
    lst = _tasks.list_tasks(limit=100)
    _JOBS_TASKS.update({"ts": now, "list": lst})
    return lst


def _jobs_refresh(group: str | None = None) -> None:
    """既有后台热区刷新：失败保旧值，写路径已发布的新值不被旧构建覆盖。"""
    nowm = time.monotonic()
    with _JOBS_SNAP_LOCK:
        token = (str(JOBS_DIR), _JOBS_REV["n"])
        seen = dict(_JOBS_GROUP_SEEN)
        generations = dict(_JOBS_GENERATIONS)
    groups = (group,) if group else tuple(g for g, ts in seen.items()
                                        if nowm - ts < _JOBS_GROUP_TTL) or (JOB_GROUP_FRONT,)
    all_tasks = _shared_tasks()
    names = _jobs_names(groups)
    by_group: dict[str, list] = {}
    for n in sorted(names, reverse=True):
        by_group.setdefault(names[n][1], []).append(n)
    hot_pairs = [(n, names[n][0]) for g in groups for n in by_group.get(g, [])[:_JOBS_REFRESH_LIMIT]]

    def dirty(pair):
        name, d = pair
        with _JOBS_SNAP_LOCK:
            prev = _JOBS_ENTRIES.get(name)
        return _needs_rebuild(prev, d)

    changed = [pair for pair, changed in zip(hot_pairs, _background_io_map(dirty, hot_pairs)) if changed]
    now = time.time()
    list(_background_io_map(lambda pair: _rebuild_job_entry(
        pair[0], pair[1], all_tasks, now, (token[0], generations.get((token[0], pair[0]), 0))), changed))
    _publish_jobs_snap(token, groups=tuple(groups))
    with _JOBS_SNAP_LOCK:
        if token == (str(JOBS_DIR), _JOBS_REV["n"]):
            for g in groups:
                _JOBS_GROUP_REFRESHED[g] = nowm


def _ensure_jobs_snap(full: bool = False, group: str = "") -> None:
    """首次构建及既有后台循环；已有快照请求始终不做文件系统 IO。"""
    base = str(JOBS_DIR)
    with _JOBS_SNAP_LOCK:
        cold = (_JOBS_SNAP.get("root") != base or not _JOBS_SNAP["ready"]
                or bool(group and group not in _JOBS_SNAP.get("groups_ready", set())))
    if cold:
        with _JOBS_BUILD_LOCK:
            with _JOBS_SNAP_LOCK:
                if _JOBS_SNAP.get("root") != base:
                    _JOBS_SNAP.update({"root": base, "ready": False, "items": [],
                                       "groups_ready": set(), "rev": -1})
                    _JOBS_ORDER.update({"key": None, "names": {}, "groups": {}})
                    _JOBS_ENTRIES.clear()
                    _JOBS_FULL.update({"key": None, "ts": 0.0})
                cold = (not _JOBS_SNAP["ready"]
                        or bool(group and group not in _JOBS_SNAP.get("groups_ready", set())))
            if cold:
                try:
                    if full and not group:
                        _jobs_full_refresh_inner()
                    else:
                        # 冷启只建热区（每组最新 N 条），全量复核交给后台下一拍补上：
                        # 这里不打完成戳，否则列表在启动后半小时里只剩最近几十个工单。
                        _jobs_refresh(group or None)
                except (OSError, ValueError):
                    _log.exception("initial job snapshot failed")
    with _JOBS_SNAP_LOCK:
        if _JOBS_BG["on"] or not _JOBS_BG_GATE["on"]:
            return
        _JOBS_BG["on"] = True

    def loop():
        while True:
            time.sleep(_JOBS_RECHECK_PERIOD)
            if not _JOBS_BG_GATE["on"]:
                continue
            try:
                with _JOBS_BUILD_LOCK:
                    _jobs_refresh()
                    if (not _JOBS_FULL["ts"]
                            or time.monotonic() - _JOBS_FULL["ts"] >= _JOBS_FULL_PERIOD):
                        _jobs_full_refresh_inner()
            except RuntimeError as e:
                if "shutdown" in str(e):
                    break
                _log.exception("job snapshot refresh failed")
            except Exception:
                _log.exception("job snapshot refresh failed")
    threading.Thread(target=loop, daemon=True, name="jobs-snap").start()


def _jobs_full_refresh() -> None:
    """维护入口；请求只在首次构建时执行全扫。"""
    with _JOBS_BUILD_LOCK:
        _jobs_full_refresh_inner()


def _jobs_full_refresh_inner() -> None:
    """既有周期全量复核，扫描失败不发布空态或更新完成戳。"""
    with _JOBS_SNAP_LOCK:
        token = (str(JOBS_DIR), _JOBS_REV["n"])
        generations = dict(_JOBS_GENERATIONS)
    all_tasks = _shared_tasks()
    names = _jobs_names()
    now = time.time()

    def refresh(pair):
        name, d = pair
        with _JOBS_SNAP_LOCK:
            prev = _JOBS_ENTRIES.get(name)
        if _needs_rebuild(prev, d):
            _rebuild_job_entry(name, d, all_tasks, now,
                               (token[0], generations.get((token[0], name), 0)))

    list(_background_io_map(refresh, ((n, p) for n, (p, _g) in names.items())))
    _publish_jobs_snap(token, groups=tuple(set(JOB_GROUPS) | {g for _p, g in names.values()}))
    with _JOBS_SNAP_LOCK:
        if token == (str(JOBS_DIR), _JOBS_REV["n"]):
            _JOBS_FULL.update({"key": _JOBS_ORDER["key"], "ts": time.monotonic()})


def _jobs_pending_recheck() -> None:
    """请求路径廉价自愈：只重 stat pending（进行中）"""
    names = _JOBS_ORDER["names"]
    pend = [n for n in list(_JOBS_PENDING) if n in names]
    if not pend:
        return
    all_tasks = _shared_tasks()
    now = time.time()

    def _dirty(name: str) -> bool:
        prev = _JOBS_ENTRIES.get(name)
        d = names[name][0]
        invalidate_path(d / "manifest.json")
        return (prev is None or prev[1] is None
                or prev[0] != _job_fingerprint(d))

    changed = [n for n, r in zip(pend, _background_io_map(_dirty, pend)) if r]
    if not changed:
        return
    for n in changed:
        _rebuild_job_entry(n, names[n][0], all_tasks, now)
    _jobs_refresh()   # 重建快照（含 pending 集）；调用方已持 build 锁


def _jobs_list_one(d: Path, all_tasks: list, now: float) -> dict | None:
    """单目录摘要（已发布 manifest / 进行中 pending 两态），供 _jobs_refresh 并行重建。"""
    mf = _job_manifest(d, strict=True)
    if mf:
        latest = {}
        for v in mf.get("versions", []):
            if not latest or v.get("key", "") > latest.get("key", ""):
                latest = v
        m = latest.get("master") or mf.get("master")
        if not isinstance(m, str) or not m:
            m = None
        elif not (ROOT / m).exists() and (d / m).exists():
            m = rel(d / m)
        sid = sample_of_dir(d)
        return {
            "job": mf.get("job", d.name),
            "group": _group_of_dir(d),
            # 样本的展示名统一用索引里的那一句话，别再让画布 title / 原片标题各写一套
            "title": ((_sample_notes().get(sid) if sid else "")
                      or data_file_title(d) or mf.get("title") or d.name),
            "slug": mf.get("slug", ""),
            "updated": mf.get("updated", ""),
            "master": m,
            "seconds": latest.get("seconds"),
            "versions": len(mf.get("versions", [])),
            # 手写 manifest 可能把 shots 写成数字；不能让单个工单打断整次快照刷新
            "shots": len(s) if isinstance(s := mf.get("shots"), list) else 0,
            "review": job_review(d.name, strict=True),
            "pending": False,
        }
    html_source = _html_source(d, d.name)
    if not find_data_file(d) and not html_source and not _vk_dir(d, d.name).is_dir() and not any(
            (d / n).is_file() and now - (d / n).stat().st_mtime < 2 * 86400
            for n in DESIGN_MD_NAMES):
        return None
    pd = job_pending_summary(d, d.name, all_tasks)
    if not pd:
        return None
    return {
        "job": d.name,
        "group": _group_of_dir(d),
        "title": ((_sample_notes().get(sid) if (sid := sample_of_dir(d)) else "")
                  or _design_title(d) or None),
        "slug": "",
        "updated": "",
        "master": None,
        "seconds": None,
        "versions": 0,
        "shots": (pd.get("counts") or {}).get("total", 0),
        "review": job_review(d.name, strict=True),
        "pending": True,
        "stage": pd.get("stage"),
        "progress": pd.get("progress"),
        "counts": pd.get("counts"),
        "task": pd.get("task"),
        "last_active": pd.get("last_active"),
        "html_source": html_source,
    }


def _rel_to_job(job_dir: Path, p: str | None) -> str | None:
    """manifest 里的路径是相对工单目录的；转成仓库相对路径供 /media 用。"""
    if not p:
        return p
    if not isinstance(p, str):
        return None
    if (ROOT / p).exists():
        return p
    jp = job_dir / p
    if jp.exists():
        return rel(jp)
    return p


def _media_rel(p: str | None) -> str | None:
    """仓库内路径（绝对或相对 ROOT）→ 仓库相对路径供 /media 用；仓库外返回 None"""
    if not p:
        return None
    q = Path(p)
    cand = q if q.is_absolute() else (ROOT / q)
    if cand.is_absolute() and ".." not in cand.parts:
        s = str(cand)
        if s == str(ROOT) or s.startswith(_ROOT_S):
            return os.path.relpath(s, str(ROOT))
    try:
        return str(cand.resolve().relative_to(ROOT.resolve()))
    except (ValueError, OSError):
        return None


def _job_asset_data(job_dir: Path, mf: dict, tl: dict | None = None) -> dict | None:
    """从工单画布文件（j*.py）提取 FX / SFX / BGM 的轴点，解算成秒数，供前端资产时间轴。

    manifest 只收口播镜，纯 B-roll 的片子 shots 是空的 → 段表要退到时间轴（已换算成秒）补，
    否则所有 ShotAnchor 都解不出来，资产 tab 整页空。"""
    data_file = find_data_file(job_dir)
    if not data_file:
        return None
    try:
        if str(VIDEOKIT_DIR) not in sys.path:
            sys.path.insert(0, str(VIDEOKIT_DIR))
        import videokit.model as M  # noqa: PLC0415
        P = _job_project(job_dir)
        if P is None:
            return None

        # 由 manifest shots 累计每段 start/dur/end
        shot_times: dict[str, dict] = {}
        shot_texts: dict[str, str] = {}
        t = 0.0
        for s in mf.get("shots", []):
            sid = s.get("id") or ""
            dur = float(s.get("duration_s") or 0)
            shot_times[sid] = {"start": t, "dur": dur, "end": t + dur}
            shot_texts[sid] = s.get("text", "") or ""
            t += dur
        total = t
        # manifest 漏收的段（纯 B-roll 片整个 shots 为空）用时间轴补（tl 已换算成秒）
        for ts in (tl or {}).get("shots") or []:
            sid = ts.get("id") or ""
            if not sid or sid in shot_times or ts.get("start") is None or ts.get("end") is None:
                continue
            a, b = float(ts["start"]), float(ts["end"])
            shot_times[sid] = {"start": a, "dur": b - a, "end": b}
            total = max(total, b)

        def resolve(anchor) -> float | None:
            if anchor is None:
                return None
            if isinstance(anchor, M.WordAnchor):
                st = shot_times.get(anchor.shot)
                if not st:
                    return None
                text = shot_texts.get(anchor.shot, "")
                w = anchor.word or ""
                idx = text.find(w) if w else -1
                if idx >= 0 and text:
                    # 词被说出的时刻 ≈ 词在句中的字符位置比例（近似，够时间轴用）
                    center = (idx + len(w) / 2) / len(text)
                    base = st["start"] + center * st["dur"]
                else:
                    # 词没找到：退到段头/段尾锚
                    base = st["end"] if getattr(anchor, "edge", "start") == "end" else st["start"]
                return base + float(anchor.offset or 0)
            if isinstance(anchor, M.ShotAnchor):
                st = shot_times.get(anchor.shot)
                if not st:
                    return None
                base = st["end"] if anchor.edge == "end" else st["start"]
                return base + float(anchor.offset or 0)
            return None

        fx: list[dict] = []
        for f in (getattr(P, "fx", None) or []):
            st = resolve(f.start)
            if st is None:
                continue
            en = resolve(f.end)
            dur = float(f.duration) if getattr(f, "duration", None) is not None else 0.0
            if en is None:
                en = st + (dur or 1.0)
            data = getattr(f, "data", None)
            text = data.get("text", "") if isinstance(data, dict) else ""
            fx.append({"id": f.id, "kind": f.kind, "start": round(st, 2), "end": round(en, 2),
                       "text": text, "layer": getattr(f, "layer", None) or "",
                       "shot": data.get("shot") if isinstance(data, dict) else None})
        fx.sort(key=lambda x: x["start"])

        sfx_events: list[dict] = []           # 全部 SFX 事件（含同一素材复用），供时间轴
        sfx_first: dict[str, dict] = {}        # 每个可播放文件的首次出现
        for s in (getattr(P, "sfx", None) or []):
            at = resolve(s.at)
            if at is None:
                continue
            stem = os.path.splitext(os.path.basename(s.asset or ""))[0]
            if not stem:
                continue
            ev = {"name": stem, "at": round(at, 2), "gain": s.gain}
            sfx_events.append(ev)
            first = sfx_first.setdefault(stem, {"at": round(at, 2), "gain": s.gain, "uses": 0})
            first["uses"] += 1
            if ev["at"] < first["at"]:
                first["at"], first["gain"] = ev["at"], s.gain
        sfx_events.sort(key=lambda x: x["at"])

        # 合并 manifest 的 sfx（可播放 file）+ 首次出现轴点
        merged_sfx: list[dict] = []
        for ms in mf.get("sfx", []):
            stem = os.path.splitext(os.path.basename(ms.get("file", "")))[0]
            dt = sfx_first.get(stem)
            merged_sfx.append({**ms, "at": dt["at"] if dt else None,
                               "gain": dt["gain"] if dt else None,
                               "uses": dt["uses"] if dt else 0})

        bgm_plan: list[dict] = []
        for cue in (getattr(getattr(P, "audio", None), "bgm", None) or []):
            asset = getattr(cue, "asset", "") or ""
            if asset:
                bgm_plan.append({"name": os.path.splitext(os.path.basename(asset))[0], "file": asset,
                                 "start": getattr(cue, "start", None), "end": getattr(cue, "end", None),
                                 "level_dbfs": getattr(cue, "level_dbfs", None)})

        return {"total": round(total, 2), "fx": fx, "sfx": merged_sfx, "sfx_events": sfx_events,
                "bgm": bgm_plan}
    except Exception:
        return None


_TL_CACHE: dict[Path, tuple[int, int, int, dict | None]] = {}
_TL_CACHE_LOCK = threading.Lock()
_TL_CACHE_MAX = 512


def _timeline_transformed(p: Path) -> dict | None:
    """读 timeline.json 并变换成前端时间轴（带缓存）；无效（无 shots 列表）→ None。"""
    st = _stat_of(p)
    if st is None:
        return None
    with _TL_CACHE_LOCK:
        hit = _TL_CACHE.get(p)
    if hit is not None and hit[:3] == (st.st_ino, st.st_mtime_ns, st.st_size):
        return hit[3]
    tl = read_json(p)
    out: dict | None = None
    if tl and isinstance(tl.get("shots"), list):
        fps = float(tl.get("fps") or 24)

        def sec(fr, _fps=fps) -> float:
            return round(float(fr) / _fps, 3)

        shots = []
        for s in tl["shots"]:
            shots.append({"id": s.get("id"), "kind": s.get("kind", "talk"),
                          "start": sec(s.get("start", 0)), "end": sec(s.get("end", 0)),
                          "on_timeline": (s.get("end", 0) - (s.get("start", 0))) > 0,
                          "src": _media_rel(s.get("src"))})
        evts = []
        for e in tl.get("events") or []:
            kind = e.get("kind", "")
            if kind == "subtitle":     # 字幕包事件（subs 已单列）
                continue
            data = e.get("data") or {}
            evts.append({"id": e.get("id"), "kind": kind,
                         "start": sec(e.get("start", 0)), "end": sec(e.get("end", 0)),
                         "text": data.get("text") or "",
                         "shot": data.get("shot") or None,
                         "src": _media_rel(data.get("src")) if isinstance(data, dict) else None})
        sfx = [{"id": s.get("id"), "name": Path(s.get("file") or "").stem,
                "at": sec(s.get("target_frame", 0)), "gain": s.get("gain"),
                "file": _media_rel(s.get("file"))}
               for s in tl.get("sfx") or []]
        bgm = [{"name": Path(b.get("file") or "").stem,
                "start": sec(b.get("start", 0)), "end": sec(b.get("end", 0)),
                "level_dbfs": b.get("level_dbfs"),
                "fade_in": b.get("fade_in"), "fade_out": b.get("fade_out"),
                "file": _media_rel(b.get("file"))}
               for b in tl.get("bgm") or []]
        subs = [{"text": s.get("text"), "start": sec(s.get("start", 0)),
                 "end": sec(s.get("end", 0)), "shot": s.get("shot")}
                for s in tl.get("subs") or []]
        out = {"run": p.parent.name, "fps": fps,
               "total": round(float(tl.get("total_seconds")
                                    or (tl.get("total_frames", 0) / fps)), 3),
               "shots": shots,
               "broll": [e for e in evts if e["kind"] == "broll"],
               "fx": [e for e in evts if e["kind"] != "broll"],
               "sfx": sfx, "bgm": bgm, "subs": subs}
    with _TL_CACHE_LOCK:
        if len(_TL_CACHE) > _TL_CACHE_MAX:
            _TL_CACHE.clear()
        _TL_CACHE[p] = (st.st_ino, st.st_mtime_ns, st.st_size, out)
    return out


def _job_timeline(d: Path, job: str, data_file: Path | None, run_key: str | None) -> dict | None:
    """读某版本对应 run 的 timeline.json → 前端时间轴数据（帧号→秒，裁掉重字段）"""
    wk = vk_work_dir(d, job, data_file)
    runs_dir = wk / "runs"
    cands: list[Path] = []
    if run_key:
        if Path(run_key).name != run_key:
            return None
        exact = runs_dir / run_key / "timeline.json"
        if exact.is_file():
            return _timeline_transformed(exact)
        # 同工单可有 HTML / Python 多个源，只认本次 run，不能借其他版本的时间轴。
        vk_root = d / ".vk"
        if vk_root.is_dir():
            for source in vk_root.iterdir():
                exact = source / "runs" / run_key / "timeline.json"
                if source.is_dir() and exact.is_file():
                    return _timeline_transformed(exact)
        return None
    if not any(p.is_file() for p in cands):
        latest = runs_dir / "LATEST"
        if latest.exists():
            try:
                cands.append(runs_dir / latest.read_text(encoding="utf-8").strip() / "timeline.json")
            except OSError:
                pass
    if not any(p.is_file() for p in cands) and runs_dir.is_dir():
        cands.extend(sorted(runs_dir.glob("*/timeline.json")))
    cands.append(wk / "timeline.json")
    for p in cands:
        if p.is_file():
            out = _timeline_transformed(p)
            if out:
                return out
    return None


def _manifest_shots_plus_empty(d: Path, mf: dict, tl_latest: dict | None,
                               ars: dict) -> list[dict]:
    """manifest 口播镜 + 时间轴上 manifest 漏收的旁白镜（kind='empty'）"""
    base = [{**s, "clip": _rel_to_job(d, s.get("clip")), "ar": ars.get(s.get("id"))}
            for s in mf.get("shots", [])]
    if not tl_latest:
        return base
    known = {s.get("id") for s in base}
    start_of = {s.get("id"): s.get("start", 0)
                for s in tl_latest.get("shots", []) if s.get("on_timeline")}
    src_of = {s.get("id"): s.get("src") for s in tl_latest.get("shots", [])}
    # 台词真源：画布的 Shot.text（原句带标点，逐镜绑定）；时间轴 transformed 后
    # start/end 已是秒，subs 只作兑底
    text_by_shot: dict[str, str] = {}
    P = _job_project(d)
    if P is not None:
        for sh in getattr(P, "shots", None) or []:
            sid, txt = getattr(sh, "id", None), getattr(sh, "text", None)
            if sid and txt:
                text_by_shot[sid] = txt
    subs_by_shot: dict[str, list[str]] = {}
    for sub in tl_latest.get("subs") or []:
        sid, txt = sub.get("shot"), sub.get("text")
        if sid and txt:
            subs_by_shot.setdefault(sid, []).append(txt)
    clip_dirs = [d / v["clips"] for v in (mf.get("versions") or []) if v.get("clips")]
    extra: list[dict] = []
    for s in tl_latest.get("shots", []):
        sid = s.get("id")
        if not sid or sid in known or not s.get("on_timeline"):
            continue
        if s.get("kind", "talk") != "empty":
            continue  # broll 叙事镜另有 _broll_shots 通道
        clip = None
        for cd in clip_dirs:
            c = cd / f"{sid}.mp4"
            try:
                if c.exists() and c.stat().st_size > 1024:
                    clip = _rel_to_job(d, str(c))
                    break
            except OSError:
                pass
        if not clip:
            clip = src_of.get(sid)
        txt = text_by_shot.get(sid) or "".join(subs_by_shot.get(sid, []))
        extra.append({"id": sid, "kind": "empty",
                      "text": txt, "clip": clip,
                      "duration_s": round(s.get("end", 0) - s.get("start", 0), 3),
                      "ar": ars.get(sid)})
    if not extra:
        return base
    return sorted(base + extra, key=lambda s: start_of.get(s.get("id"), 1e12))


def _broll_shots(d: Path, job: str, data_file: Path | None, mf: dict,
                 tl_latest: dict | None) -> list[dict]:
    """B-roll 插片清单（manifest shots 只收口播段，B 段在这里补齐给前端分镜/时间轴）"""
    P = _job_project(d)
    if P is None:
        return []
    wk = vk_work_dir(d, job, data_file)
    tl_src: dict[str, str] = {s["id"]: s.get("src") or ""
                              for s in (tl_latest or {}).get("shots", [])}
    tl_ov: dict[str, dict] = {e.get("shot"): {"start": e["start"], "end": e["end"]}
                              for e in (tl_latest or {}).get("broll", []) if e.get("shot")}
    clip_dirs = [d / v["clips"] for v in (mf.get("versions") or []) if v.get("clips")]
    clip_dirs.append(d)
    out: list[dict] = []
    for s in getattr(P, "shots", None) or []:
        if getattr(s, "kind", "talk") != "broll":
            continue
        bid = s.id
        clip = None
        for cd in clip_dirs:
            c = cd / f"{bid}.mp4"
            try:
                if c.exists() and c.stat().st_size > 1024:
                    clip = rel(c)
                    break
            except OSError:
                pass
        if not clip and tl_src.get(bid):
            clip = _media_rel(tl_src[bid])
        if not clip:
            vid, _ = _slot_take(d, job, bid)
            clip = vid
        # 时长：vault take meta（生成实测）；无 meta=None（web 工程不用 ffprobe 兜底）
        dur: float | None = None
        sj = read_json(wk / "vault" / "shots" / bid / "slot.json") or {}
        take = next((t for t in sj.get("takes") or [] if t.get("tid") == sj.get("active")),
                    (sj.get("takes") or [{}])[-1])
        meta = take.get("meta") or {}
        if meta.get("duration"):
            try:
                dur = round(float(meta["duration"]), 3)
            except (TypeError, ValueError):
                dur = None
        out.append({"id": bid, "kind": "broll", "action": s.action or "",
                    "clip": clip, "duration_s": dur, "overlay": tl_ov.get(bid)})
    if not out:
        for e in (tl_latest or {}).get("broll", []):
            src = e.get("src") or ""
            if not src:
                continue
            m = re.search(r"[/\\]shots[/\\]([^/\\]+)[/\\][^/\\]+$", src)
            slot = m.group(1) if m else ""
            action, dur = "", None
            if slot:
                sj = read_json(wk / "vault" / "shots" / slot / "slot.json") or {}
                take = next((t for t in sj.get("takes") or [] if t.get("tid") == sj.get("active")),
                            (sj.get("takes") or [{}])[-1])
                action = take.get("prompt") or ""
                meta = take.get("meta") or {}
                if meta.get("duration"):
                    try:
                        dur = round(float(meta["duration"]), 3)
                    except (TypeError, ValueError):
                        dur = None
            out.append({"id": e.get("id"), "kind": "broll", "action": action,
                        "slot": slot or None, "clip": src, "duration_s": dur,
                        "overlay": {"start": e["start"], "end": e["end"]}})
    return out


_PROJECT_CACHE: dict[str, tuple[float, object]] = {}


_VK_MARKERS = ("__init__.py", "model.py", "story.py", "gen/__init__.py",
               "gen/prompts.py", "gen/vault.py", "fx/__init__.py", "fx/tsx/build.py")
_vk_lock = threading.Lock()
_vk_loaded_mt = 0.0     # 进程内 videokit (重)载入时的标记 mtime
_vk_check_at = 0.0      # 上次标记扫描时刻（monotonic）
_vk_check_mt = 0.0      # 上次扫描到的标记 max mtime


def _vk_marker_mt() -> float:
    """标记文件 max mtime；10s 内复用扫描结果（job_detail 前端 3s 轮询）。
    特效分类文件（fx/categories/*.py）也算标记：新增/下架特效只改这些文件，
    不进去就只能在重启后端后才从资产架消失。"""
    global _vk_check_at, _vk_check_mt
    now = time.monotonic()
    if now - _vk_check_at < 10:
        return _vk_check_mt
    mt = 0.0
    for relp in _VK_MARKERS:
        try:
            mt = max(mt, (VIDEOKIT_DIR / "videokit" / relp).stat().st_mtime)
        except OSError:
            pass
    for p in (VIDEOKIT_DIR / "videokit" / "fx" / "categories").glob("*.py"):
        try:
            mt = max(mt, p.stat().st_mtime)
        except OSError:
            pass
    _vk_check_at, _vk_check_mt = now, mt
    return mt


def _vk_purge(reset_baseline: bool = True) -> None:
    """从 sys.modules 驱逐 videokit*（已持有引用的模块对象不受影响，后续 import 重读磁盘）。"""
    global _vk_loaded_mt
    with _vk_lock:
        names = [n for n in sys.modules
                 if n == "videokit" or n.startswith("videokit.")]
        for n in names:
            del sys.modules[n]
        if reset_baseline:
            _vk_loaded_mt = _vk_check_mt or _vk_marker_mt()


def _vk_reload_if_stale() -> None:
    """磁盘 videokit 比进程内载入版本新 → 驱逐重导入。"""
    mt = _vk_marker_mt()
    if mt and mt > _vk_loaded_mt:
        _log.warning("videokit 磁盘已更新（mt %.0f > 进程内 %.0f）→ 驱逐进程内模块重导入", mt, _vk_loaded_mt)
        _vk_purge()


def _exec_project(data_file: Path):
    from types import SimpleNamespace
    from . import execution
    try:
        if str(VIDEOKIT_DIR) not in sys.path:
            sys.path.insert(0, str(VIDEOKIT_DIR))
        import videokit.model as M
        sb = execution.for_file(data_file, purpose="inspect")
        try:
            code, output = run_vk(["__inspect__", str(data_file)], timeout=60, sandbox=sb)
        finally:
            try:
                execution.finish(sb.id, "done")
            except Exception:  # noqa: BLE001
                pass
        if code:
            return None
        line = next(line for line in reversed(output.splitlines()) if line.startswith("STUDIO_PROJECT="))
        def decode(value):
            if isinstance(value, dict):
                if '$record' in value and set(value) <= {'$record', '$type'}:
                    fields = {k: decode(v) for k, v in value['$record'].items()}
                    anchors = {name: getattr(M, name) for name in ('WordAnchor', 'ShotAnchor', 'CutAnchor')}
                    if value.get('$type') in anchors:
                        return anchors[value['$type']](**fields)
                    return SimpleNamespace(**fields)
                return {k: decode(v) for k, v in value.items()}
            if isinstance(value, list):
                return [decode(v) for v in value]
            return value
        return decode(json.loads(line.partition("=")[2]))
    except (ValueError, PermissionError, OSError, StopIteration):
        return None


def _job_project(d: Path):
    data_file = find_data_file(d)
    if not data_file:
        return None
    try:
        fingerprint = (str(data_file.resolve()), data_file.stat().st_mtime_ns)
    except OSError:
        return None
    hit = _PROJECT_CACHE.get(str(data_file))
    if hit and hit[0] == fingerprint:
        return hit[1]
    project = _exec_project(data_file)
    if project is not None:
        _PROJECT_CACHE[str(data_file)] = (fingerprint, project)
    return project


_SHA256_MEMO: dict[tuple[str, int, int], str] = {}
_MAX_SHA256_BYTES = 64 * 1024 * 1024


def _open_confined_regular(p: str | Path, allowed_roots: tuple[Path, ...] | list[Path], *,
                           max_bytes: int | None = None) -> tuple[int, os.stat_result, str] | None:
    """仅当文件真实位于 allowed_roots 内、无符号链接越界、为普通文件且不超大小上限时打开返回 (fd, st, real_str)。"""
    from . import sandbox
    try:
        cand = Path(p)
        real = cand.resolve(strict=True)
    except OSError:
        return None
    if sandbox.sensitive(real):
        return None
    matched_root: Path | None = None
    rel_parts: tuple[str, ...] = ()
    for root in allowed_roots:
        try:
            rreal = root.resolve()
            if real.is_relative_to(rreal):
                parts = real.relative_to(rreal).parts
                if parts:
                    matched_root = rreal
                    rel_parts = parts
                    break
        except OSError:
            continue
    if matched_root is None:
        return None
    # 同时检验词法路径末端（若传入位于允许根内）不经符号链接逃逸
    try:
        parent = os.open(os.path.realpath(matched_root), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return None
    try:
        for part in rel_parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            os.close(parent)
            parent = child
        fd = os.open(rel_parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
    except OSError:
        os.close(parent)
        return None
    os.close(parent)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            os.close(fd)
            return None
        if max_bytes is not None and st.st_size > max_bytes:
            os.close(fd)
            return None
        return fd, st, str(real)
    except OSError:
        os.close(fd)
        return None


def _file_sha256_cached(p: str | Path, *, allowed_roots: tuple[Path, ...] | list[Path],
                        max_bytes: int = _MAX_SHA256_BYTES) -> str | None:
    opened = _open_confined_regular(p, allowed_roots, max_bytes=max_bytes)
    if opened is None:
        return None
    fd, st, real_str = opened
    key = (real_str, st.st_mtime_ns, st.st_size)
    hit = _SHA256_MEMO.get(key)
    if hit is not None:
        os.close(fd)
        return hit
    try:
        h = hashlib.sha256()
        with os.fdopen(fd, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        digest = h.hexdigest()
        if len(_SHA256_MEMO) > 4096:
            _SHA256_MEMO.clear()
        _SHA256_MEMO[key] = digest
        return digest
    except OSError:
        return None


def _ref_hash_roots(job_dir: Path | None, assets_root: Path | None) -> list[Path]:
    roots: list[Path] = [ROOT / "data" / "personas_v2", ROOT / "assets", ROOT / "samples" / "canvases"]
    if job_dir is not None:
        roots.insert(0, job_dir)
    if assets_root is not None:
        try:
            ar = assets_root.resolve()
            if ar != ROOT.resolve() and any(ar.is_relative_to(r.resolve()) for r in roots):
                roots.append(assets_root)
        except OSError:
            pass
    return roots


def _resolve_ref_safe(vault, ref, assets_root, data_dir, *,
                      job_dir: Path | None = None) -> dict:
    """单条参考图解析：成功→ {ref,file,kind=image,sha256}；失败（图未入库/资产不在）→ 带 error 原样
    返回，前端占位展示——「视频没生也要能看提示词和参考素材」，解析失败不能把整卡砸了。"""
    try:
        p = vault.resolve_ref(ref, assets_root=assets_root, repo_root=ROOT,
                              data_dir=data_dir)
        sha = _file_sha256_cached(p, allowed_roots=_ref_hash_roots(job_dir, assets_root))
        return {"ref": ref, "file": rel(p), "kind": "image", "sha256": sha}
    except Exception as e:  # noqa: BLE001
        return {"ref": ref, "file": None, "kind": "image", "sha256": None,
                "error": str(e).splitlines()[0][:200]}


_VIDEO_REF_ROLE = {"reference": "参考动作/运镜", "edit_source": "改编源片",
                   "continuation": "续接源片"}


def _ref_window_note(start, end) -> str:
    """参考视频/音频的截取窗口 → 「0–5s」（不给=整段/片尾）"""
    if start is None and end is None:
        return ""
    a = "0" if start is None else f"{float(start):g}"
    b = "片尾" if end is None else f"{float(end):g}"
    return f"{a}–{b}s"


def _video_ref_note(vref) -> str:
    """参考视频在卡片上的标签：提供什么 + 截取窗口 + 是否带源音轨"""
    role = _VIDEO_REF_ROLE.get(getattr(vref, "role", "reference"), "参考视频")
    parts = [role, _ref_window_note(getattr(vref, "start", None), getattr(vref, "end", None))]
    if getattr(vref, "keep_audio", False):
        parts.append("带源音轨")
    return " · ".join(p for p in parts if p)


def _resolve_media_ref_safe(ref, assets_root, assets_rel: str, data_dir: str,
                            kind: str, note: str = "", *, start=None, end=None,
                            keep_audio: bool = False) -> dict:
    """参考视频/音频解析：http(s) URL 直接给前端播；本地文件按画布 asset_candidates 同口径
    找，再转仓库相对路径（/media 只服务生产资源区）。找不到/在仓库外都给原因占位。"""
    out = {"ref": ref, "file": None, "kind": kind, "note": note}
    if kind == "video":
        if str(VIDEOKIT_DIR) not in sys.path:
            sys.path.insert(0, str(VIDEOKIT_DIR))
        from videokit.model import VIDEO_REF_MAX_S
        out.update(start=start, end=end, keep_audio=keep_audio, max_duration=VIDEO_REF_MAX_S)
    if isinstance(ref, str) and ref.lower().startswith(("http://", "https://")):
        out["file"] = ref
        return out
    try:
        from videokit.model import asset_candidates
        cands = [Path(assets_root) / str(ref), *asset_candidates(
            str(ref), repo_root=ROOT, assets_root=assets_rel, data_dir=data_dir)]
    except Exception as e:  # noqa: BLE001
        out["error"] = str(e).splitlines()[0][:200]
        return out
    for c in cands:
        if not Path(c).exists():
            continue
        try:
            out["file"] = rel(c)
        except ValueError:
            out["error"] = "文件在仓库外（/media 只服务生产资源区）：放到工单目录或改用 http(s) URL"
        return out
    out["error"] = f"文件不存在：{cands[0]}"
    return out


_GENINFO_MEMO: dict[str, tuple[tuple, float, dict | None]] = {}   # job → (指纹, at, v)
_GENINFO_TTL = 10.0


def job_geninfo(d: Path, job: str) -> dict | None:
    """生成信息（提示词+参考图），写后失效不得被旧计算回填。"""
    df = find_data_file(d)
    key = (str(d), _mt_ns(df), _mt_ns(_vk_dir(d, job)))
    now = time.monotonic()
    with _JOBS_SNAP_LOCK:
        token = (str(JOBS_DIR), _JOBS_GENERATIONS.get((str(JOBS_DIR), job), 0))
        hit = _GENINFO_MEMO.get(job)
        if hit is not None and hit[0] == key and now - hit[1] < _GENINFO_TTL:
            return hit[2]
    v = _job_geninfo_calc(d, job)
    with _JOBS_SNAP_LOCK:
        if token == (str(JOBS_DIR), _JOBS_GENERATIONS.get((str(JOBS_DIR), job), 0)):
            _GENINFO_MEMO[job] = (key, now, v)
    return v


_STD_ASPECTS = {
    '9:16': 9 / 16,
    '16:9': 16 / 9,
    '3:4': 3 / 4,
    '4:3': 4 / 3,
    '1:1': 1.0,
    '21:9': 21 / 9,
}
_BACKEND_TO_VIDEO_MODEL = {
    'h3': 'h3',
    'sd25': 'Seedance-2.5',
    'sd20-fast': 'Seedance-2.0-Fast',
}


def has_vk_parts(d: Path) -> bool:
    """工单目录或其 src/ 子目录下是否存在 vkpart_*.py 分片。"""
    try:
        if any(d.glob("vkpart_*.py")):
            return True
        src = d / "src"
        return src.is_dir() and any(src.glob("vkpart_*.py"))
    except OSError:
        return False


def _dims_to_aspect(width, height) -> str | None:
    try:
        w, h = float(width), float(height)
    except (TypeError, ValueError):
        return None
    if w <= 0 or h <= 0:
        return None
    ratio = w / h
    return min(_STD_ASPECTS, key=lambda k: abs(_STD_ASPECTS[k] - ratio))


def _size_to_aspect(size_str: str | None) -> str | None:
    if not size_str or not isinstance(size_str, str):
        return None
    m = re.fullmatch(r"\s*(\d+)\s*[xX×]\s*(\d+)\s*", size_str)
    if not m:
        return None
    return _dims_to_aspect(int(m.group(1)), int(m.group(2)))


def _take_role_summary(take: dict, slot_kind: str = "video") -> str:
    """根据下单体快照推断生成模式：fl2va / ref2va / t2va / image。"""
    if slot_kind == "image" or take.get("kind") == "image":
        return "image"
    req = take.get("request") or {}
    conds = req.get("conditions") or []
    if isinstance(conds, list):
        if any(isinstance(c, dict) and c.get("role") == "keyframe" for c in conds):
            return "fl2va"
        if any(isinstance(c, dict) and c.get("role") == "reference" for c in conds):
            return "ref2va"
    content = req.get("content") or []
    if isinstance(content, list):
        if any(isinstance(c, dict) and c.get("role") in ("reference_image", "reference_video", "reference_audio")
               for c in content):
            return "ref2va"
    task_name = str(req.get("task") or "").strip().lower()
    if task_name in ("fl2va", "i2va", "l2va"):
        return "fl2va"
    if task_name == "ref2va":
        return "ref2va"
    return "t2va"


def _take_aspect(take: dict) -> str | None:
    req = take.get("request") or {}
    meta = take.get("meta") or {}
    target = req.get("target") or {}
    if isinstance(target, dict) and target.get("aspect_ratio"):
        ar = str(target.get("aspect_ratio")).strip()
        if ar and ar != "auto":
            return ar
    for key in ("aspect", "ratio", "aspect_ratio"):
        val = req.get(key)
        if val and str(val).strip() not in ("", "auto", "adaptive"):
            return str(val).strip()
    if req.get("size"):
        ar = _size_to_aspect(str(req.get("size")))
        if ar:
            return ar
    return _dims_to_aspect(meta.get("width"), meta.get("height"))


def _job_geninfo_calc(d: Path, job: str) -> dict | None:
    """生成信息全量现算"""
    P = _job_project(d)
    if P is None:
        return None
    if str(VIDEOKIT_DIR) not in sys.path:
        sys.path.insert(0, str(VIDEOKIT_DIR))
    from videokit.gen.defaults import DEFAULT_IMAGE_MODEL
    from videokit.gen.vault import Vault
    vault = Vault(_vk_dir(d, job) / "vault")   # runner 同款：work/vault（shots|images 两级在其下）
    assets_root = (ROOT / P.assets_root) if P.assets_root else ROOT
    try:                                     # 画布给的 assets_root 可能是仓库外绝对路径
        sub = assets_root.relative_to(ROOT)
        assets_rel = "" if str(sub) == "." else str(sub)
    except ValueError:
        assets_rel = ""
    data_dir = P.meta.get("_data_dir", "")
    gen_obj = getattr(P, "gen", None)
    gen_audio = getattr(gen_obj, "audio_ref", None)

    def shot_info(s) -> dict:
        try:
            full = getattr(s, "_full_prompt", None) or s.prompt or s.action or ""
        except Exception:  # noqa: BLE001 —— 画布文件有错不挡看，降级原文
            full = s.prompt or s.action or ""
        seen: list[str] = []
        for r in [*s.refs, s.first_frame, s.last_frame]:
            if r and r not in seen:
                seen.append(str(r))
        ref_items = [_resolve_ref_safe(vault, str(r), assets_root, data_dir, job_dir=d)
                     for r in (getattr(s, "refs", ()) or ()) if r]
        ff_raw = getattr(s, "first_frame", None)
        lf_raw = getattr(s, "last_frame", None)
        first_frame = _resolve_ref_safe(vault, str(ff_raw), assets_root, data_dir, job_dir=d) if ff_raw else None
        last_frame = _resolve_ref_safe(vault, str(lf_raw), assets_root, data_dir, job_dir=d) if lf_raw else None
        vrefs = [_resolve_media_ref_safe(getattr(v, "asset", v), assets_root, assets_rel,
                                        data_dir, "video", _video_ref_note(v),
                                        start=getattr(v, "start", None), end=getattr(v, "end", None),
                                        keep_audio=getattr(v, "keep_audio", False))
                 for v in (getattr(s, "video_refs", ()) or ())]
        # 生效的音频参考：本镜覆盖 > GenPlan 整单（与 runner 的下单口径一致）
        aref = getattr(s, "audio_ref", None) or gen_audio
        ainfo = None
        if aref is not None:
            ainfo = _resolve_media_ref_safe(
                getattr(aref, "asset", aref), assets_root, assets_rel, data_dir, "audio",
                " · ".join(p for p in ("音频参考", _ref_window_note(
                    getattr(aref, "start", None), getattr(aref, "end", None))) if p))
        dur_raw = getattr(s, "duration_hint", None)
        try:
            dur_val = float(dur_raw) if dur_raw is not None else None
        except (TypeError, ValueError):
            dur_val = None
        return {"id": s.id, "kind": s.kind, "text": s.text or "",
                "action": s.action or "", "prompt": s.prompt or "",
                "full_prompt": full,
                "refs": [_resolve_ref_safe(vault, r, assets_root, data_dir, job_dir=d) for r in seen],
                "ref_items": ref_items,
                "first_frame": first_frame,
                "first_frame_mode": getattr(s, "first_frame_mode", "auto") or "auto",
                "last_frame": last_frame,
                "duration": dur_val,
                "seed": getattr(s, "seed", None),
                "source": getattr(s, "source", None) or None,
                "video_refs": vrefs, "audio_ref": ainfo}

    def image_info(im) -> dict:
        seen: list[str] = []
        for r in im.refs:
            if r and r not in seen:
                seen.append(str(r))
        act = vault.active_path(im.name, "image")
        return {"name": im.name, "kind": im.kind, "prompt": im.prompt or "",
                "file": rel(act) if act else None,
                "size": getattr(im, "size", None),
                "model": getattr(im, "model", None),
                "direct_file": getattr(im, "file", None) or None,
                "refs": [_resolve_ref_safe(vault, r, assets_root, data_dir, job_dir=d) for r in seen]}

    df = find_data_file(d)
    source_sha256 = None
    source_mtime = None
    if df and df.is_file():
        try:
            with df.open("rb") as f:
                st = os.fstat(f.fileno())
                source_mtime = st.st_mtime
                source_sha256 = hashlib.sha256(f.read()).hexdigest()
        except OSError:
            pass
    backend = str(getattr(gen_obj, "backend", "h3") or "h3")
    gen_aspect = getattr(gen_obj, "aspect", None) or getattr(P, "_video_aspect", None)
    if not gen_aspect and getattr(P, "render", None):
        gen_aspect = _dims_to_aspect(getattr(P.render, "width", None), getattr(P.render, "height", None))
    gen_info = {
        "backend": backend,
        "video_model": _BACKEND_TO_VIDEO_MODEL.get(backend, backend),
        "image_model": DEFAULT_IMAGE_MODEL,
        "aspect": gen_aspect,
        "duration_default": float(getattr(gen_obj, "duration_default", 8.0) or 8.0),
        "resolution": str(getattr(gen_obj, "resolution", "720p") or "720p"),
    }
    return {"job": job,
            "render": ({"width": P.render.width, "height": P.render.height, "fps": P.render.fps}
                       if getattr(P, "render", None) else None),
            "gen": gen_info,
            "source_sha256": source_sha256,
            "mtime": source_mtime,
            "has_parts": has_vk_parts(d),
            "shots": [shot_info(s) for s in P.shots],
            "images": [image_info(im) for im in P.images]}


def _parse_attempt(tid: str) -> int:
    """台账 tid（S01.7）→ attempt 号；无后缀算 0（老单没带序号）"""
    m = re.search(r"\.(\d+)$", str(tid) or "")
    return int(m.group(1)) if m else 0


def _take_gen_snapshot(take: dict) -> dict:
    """实际用的生成后端：下单体快照里的引擎模型名与 per-request LoRA。

    生成通道只有画布/部署默认显式挂了 LoRA 才会带 lora_path，所以快照里没有这个键
    就是没用 LoRA（旧卡同样适用），页面要说出来而不是留空。"""
    req = take.get("request") or {}
    model = str(req.get("model") or "").strip() or None
    raw = req.get("lora_path")
    if isinstance(raw, (list, tuple)):
        loras = [str(x) for x in raw if x]
    else:
        loras = [str(raw)] if raw else []
    return {"model": model, "lora": loras or None,
            "lora_state": 'used' if loras else 'disabled',
            "lora_scale": req.get("lora_scale"), "lora_alpha": req.get("lora_alpha")}


def _ledger_by_slot(d: Path, job: str) -> dict[str, dict]:
    """.vk/<JOB>/jobs/ledger.json → 逐镜（slot）最佳状态 + 下单时长 + 任务类型

    画幅/时长取 **最大 attempt** 的那次：重抽改过画幅时，早期 attempt 的画幅会把
    9:16 的卡撑成 16:9 横框（视频缩成一条）。"""
    ledger = read_json(_vk_dir(d, job) / "jobs" / "ledger.json") or {}
    out: dict[str, dict] = {}
    latest: dict[str, tuple[int, str, float | None, dict]] = {}   # slot → (attempt, ar, seconds, 生成后端快照)
    for tid, t in (ledger.get("tasks") or {}).items():
        slot = t.get("slot") or ""
        if not slot:
            continue
        st = t.get("status", "?")
        cur = out.setdefault(slot, {"status": "pending", "seconds": None, "error": "",
                                    "kind": t.get("kind") or ""})
        rank = {"done": 4, "running": 3, "blocked": 2, "failed": 1, "pending": 0}
        if st in ("collected", "done"):
            m = "done"
        elif st in ("submitted", "fetched", "queued", "running", "generating"):
            m = "running"          # queued（实例忙）并入生成中：等待型，不单列
        elif st == "blocked":
            m = "blocked"
        elif st in ("failed", "error"):
            m = "failed"
        else:
            m = "pending"
        if rank[m] > rank.get(cur["status"], 0):
            cur["status"] = m
        if not cur["error"]:
            cur["error"] = (t.get("error") or "")[:200]
        try:
            ar = str((((t.get("request") or {}).get("target") or {}).get("aspect_ratio")) or "")
        except (AttributeError, TypeError):
            ar = ""
        secs = t.get("seconds")
        try:
            secs = round(float(secs), 2) if secs else None
        except (TypeError, ValueError):
            secs = None
        att = _parse_attempt(tid)
        prev = latest.get(slot)
        if prev is None or att >= prev[0]:
            latest[slot] = (att, ar or (prev[1] if prev else ""),
                            secs if secs is not None else (prev[2] if prev else None),
                            _take_gen_snapshot(t))
    for slot, (_, ar, secs, gen) in latest.items():
        if ar:
            out[slot]["ar"] = ar
        if secs is not None:
            out[slot]["seconds"] = secs
        out[slot].update(gen)      # 最新 attempt 的模型/LoRA：进行中页面也能看到在跑哪个版本
    return out


def _slot_aspect_ratios(d: Path, job: str, takes: list[dict] | None) -> dict[str, str]:
    """逐镜画幅：以卡片/播放器实际显示的那条 take 为准（active，无则最新一条），
    查不到才回退台账。"""
    out = {k: v["ar"] for k, v in _ledger_by_slot(d, job).items() if v.get("ar")}
    for s in takes or []:
        tlist = s.get("takes") or []
        pick = next((t for t in tlist if t.get("active")), None) or (tlist[-1] if tlist else None)
        if pick and pick.get("ar"):
            out[s.get("slot")] = pick["ar"]
    return out


_DISK_CACHE: dict[str, tuple[int, dict[str, str]]] = {}


def _disk_result_files(d: Path, job: str) -> dict[str, str]:
    """tmp 已落盘的结果文件 → {slot: 仓库相对路径}（每 slot 取最新 attempt）"""
    tmp = _vk_dir(d, job) / "tmp"
    try:
        mtime = tmp.stat().st_mtime_ns
    except OSError:
        return {}
    hit = _DISK_CACHE.get(job)
    if hit and hit[0] == mtime:
        return hit[1]
    out: dict[str, str] = {}
    best_att: dict[str, int] = {}
    for f in list(tmp.iterdir()):
        if not f.is_file():
            continue
        s, _, att = f.stem.rpartition(".")
        slot = s or f.stem
        try:
            att_n = int(att)
        except ValueError:
            att_n = 0
        if slot not in best_att or att_n >= best_att[slot]:
            best_att[slot] = att_n
            try:
                out[slot] = rel(f)
            except Exception:  # noqa: BLE001
                pass
    if len(_DISK_CACHE) > 200:
        _DISK_CACHE.clear()
    _DISK_CACHE[job] = (mtime, out)
    return out


def _slot_take(d: Path, job: str, slot: str) -> tuple[str | None, str | None]:
    """vault 该格活动 take → (视频, 拼板) 仓库相对路径（生成完的镜头视频立即可播）。
    vault 未落（fetched 未 collect）时回退 tmp/ 最新结果文件，前端先行预览。"""
    slot_dir = _vk_dir(d, job) / "vault" / "shots" / slot
    sj = read_json(slot_dir / "slot.json") or {}
    takes = sj.get("takes") or []
    vid = board = None
    if takes:
        take = next((t for t in takes if t.get("tid") == sj.get("active")), takes[-1])
        f = take.get("file") or ""
        if f and Path(f).exists():
            try:
                vid = rel(f)
            except Exception:  # noqa: BLE001
                vid = None
        b = slot_dir / f"{take.get('tid', '')}.board.jpg"
        if b.exists():
            board = rel(b)
    if vid is None:
        p = _disk_result_files(d, job).get(slot)
        if p and p.lower().endswith(".mp4"):
            vid = p
    return vid, board


def _slot_image_take(d: Path, job: str, slot: str) -> str | None:
    """vault 图片格活动 take → 成图仓库相对路径"""
    slot_dir = _vk_dir(d, job) / "vault" / "images" / slot
    sj = read_json(slot_dir / "slot.json") or {}
    takes = sj.get("takes") or []
    if takes:
        take = next((t for t in takes if t.get("tid") == sj.get("active")), takes[-1])
        f = take.get("file") or ""
        if f and Path(f).exists():
            try:
                return rel(f)
            except Exception:  # noqa: BLE001
                return None
    p = _disk_result_files(d, job).get(slot)
    if p and p.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
        return p
    return None


def _linked_task(job: str) -> dict | None:
    """该工单关联的最新任务（generate/render；活跃任务优先，无活跃取最近终态）。"""
    from . import tasks  # 延迟导入避免模块级循环
    active = last = None
    for t in tasks.list_tasks(limit=100):  # mtime 倒序：先遇到的活跃即最新活跃
        if (t.get("detail") or {}).get("job") != job:
            continue
        if t.get("type") not in ("generate", "render"):
            continue
        if last is None:
            last = t
        if t.get("status") in ("queued", "running") and active is None:
            active = t
    return active or last


def _redraw_snapshot(d: Path, job: str) -> dict | None:
    """重抽卡快照：该工单有活跃 generate 任务（成片可能已发布）时，"""
    from . import tasks  # 延迟导入避免模块级循环
    t = None
    for x in tasks.list_tasks(limit=100):  # mtime 倒序：先遇到的活跃即最新活跃
        if x.get("type") != "generate" or (x.get("detail") or {}).get("job") != job:
            continue
        if x.get("status") in ("queued", "running"):
            t = x
            break
    if not t:
        return None
    scope = [s for s in (t.get("detail") or {}).get("shots_scope") or [] if s]
    slots: dict[str, dict] = {}
    if _vk_dir(d, job).is_dir():
        ledger = (read_json(_vk_dir(d, job) / "jobs" / "ledger.json") or {}).get("tasks") or {}
        for tid_, tt in ledger.items():
            slot, _, att = str(tid_).rpartition(".")
            slot = slot or str(tid_)
            try:
                att_n = int(att)
            except ValueError:
                att_n = 0
            st = str(tt.get("status", "?"))
            s = slots.setdefault(slot, {"best": -1, "status": st})
            if att_n >= s["best"]:
                s["best"], s["status"] = att_n, st

    def _map(st: str) -> str:
        if st in ("collected", "done"):
            return "done"
        if st in ("submitted", "fetched", "queued"):
            return "running"      # queued（实例忙）并入生成中（单列无信息量）
        if st in ("failed", "error"):
            return "failed"
        if st == "blocked":
            return "blocked"
        return "pending"

    shots = {slot: _map(s["status"]) for slot, s in slots.items()
             if not scope or slot in scope}
    return {"task": t["id"], "status": t.get("status"), "stage": t.get("stage", ""),
            "scope": scope, "shots": shots}


def _last_active(d: Path, job: str) -> int:
    """工单目录最后活动时间（epoch）：设计稿/画布文件/台账/目录 取最大 mtime。
    列表页用它区分「刚在动」与「搁置很久」——搁置的不该长得像卡住的进度卡。"""
    best = 0.0
    cands = [d, _vk_dir(d, job) / "jobs" / "ledger.json", *(d / n for n in DESIGN_MD_NAMES)]
    df = find_data_file(d)
    if df:
        cands.append(df)
    for p in cands:
        try:
            if p.exists():
                best = max(best, p.stat().st_mtime)
        except OSError:
            pass
    return int(best)


LEDGER_TERMINAL = ("collected", "done", "failed", "error")


def _declared_slots(d: Path) -> set[str] | None:
    """画布文件声明的全部待生成工作项（视频镜头 id + 图片规格名）；无画布文件/解析失败 → None"""
    P = _job_project(d)
    if P is None:
        return None
    slots = {s.id for s in (getattr(P, "shots", None) or [])}
    slots |= {im.name for im in (getattr(P, "images", None) or [])
              if not getattr(im, "file", "")}
    return slots


def _slot_status_in_ledger(raw: dict, slot: str,
                           disk: dict[str, str] | None = None) -> str:
    """该 slot 在台账里的最佳状态（与 _ledger_by_slot 同优先级）；未提交 → pending"""
    best = "pending"
    rank = {"pending": 0, "failed": 1, "blocked": 2, "running": 3, "done": 4}
    for t in raw.values():
        if t.get("slot") != slot:
            continue
        s = t.get("status", "?")
        if s in ("collected", "done"):
            m = "done"
        elif s in ("submitted", "fetched", "queued", "generating", "running"):
            m = "running"          # queued 并入生成中
        elif s == "blocked":
            m = "blocked"
        elif s in ("failed", "error"):
            m = "failed"
        else:
            m = "pending"
        if rank[m] > rank[best]:
            best = m
    if disk and slot in disk and best in ("running", "failed"):
        best = "done"
    return best


def _pending_stage(raw: dict, t: dict | None, declared: set[str] | None,
                   has_design: bool, has_data: bool,
                   disk: dict[str, str] | None = None) -> tuple[str, float]:
    """进行中工单的阶段与总进度（列表卡 + 详情页同源口径）"""
    if t and t.get("status") in ("queued", "running"):
        return ("render" if t.get("type") == "render" else "generate",
                float(t.get("progress") or 0))
    if t and t.get("status") == "failed":
        return ("render_failed" if t.get("type") == "render" else "generate_failed",
                float(t.get("progress") or 0))
    if declared:
        all_items = set(declared) | {x.get("slot") for x in raw.values() if x.get("slot")}
        st_map = {s: _slot_status_in_ledger(raw, s, disk) for s in all_items}
        done = {s for s, v in st_map.items() if v == "done"}
        undone = all_items - done
        progress = 100.0 * len(done) / len(all_items) if all_items else 0.0
        if not undone:
            return "ready", 100.0          # 全部工作项收货、未渲染（mode=generate 后等渲染）
        if undone and all(st_map[s] in ("failed", "blocked") for s in undone):
            return "generate_failed", progress   # 余项全失败/被依赖挡死且无在途：别假装还在生成
        return ("generate" if raw else "prepare"), progress
    nonterm = [x for x in raw.values() if x.get("status") not in LEDGER_TERMINAL]
    if raw and not nonterm:
        if not any(x.get("status") in ("collected", "done") for x in raw.values()):
            return "generate_failed", 0.0  # 无成功收货且无在途（防御：无画布文件的老工单）
        return "ready", 100.0
    if raw:
        return "generate", 100.0 * (len(raw) - len(nonterm)) / len(raw)
    if has_design and not has_data:
        return "design", 0.0
    return "prepare", 0.0


def _pending_counts_from_ledger(raw: dict, declared: set[str] | None = None,
                                disk: dict[str, str] | None = None) -> dict:
    """逐项（slot）计数（列表卡/详情页共用）。
    分母 = 画布声明的工作项（合同口径，不随重提漂移）；台账 slot 只提供状态。
    台账里画布没声明的 slot（改名残留/防御）单列 extra；无画布时退化台账口径。"""
    ledger_slots = {x.get("slot") for x in raw.values() if x.get("slot")}
    if declared is None:
        declared, extra = ledger_slots, set()
    else:
        extra = ledger_slots - declared
    counts = {"total": len(declared), "done": 0, "running": 0, "blocked": 0,
              "failed": 0, "pending": 0, "extra": len(extra)}   # queued 并入 running
    for s in declared:
        counts[_slot_status_in_ledger(raw, s, disk)] += 1
    return counts


def _html_source(d: Path, job: str) -> dict | None:
    """展示入口不执行页面；真实读取仍由 HTML 预览接口校验。"""
    from .html_preview import PreviewError, source_path
    try:
        source = source_path(d, job)
        return {"path": rel(source)} if source else None
    except PreviewError as error:
        return {"error": error.detail}
    except (ValueError, PermissionError, OSError):
        return None


def job_pending_summary(d: Path, job: str, all_tasks: list[dict] | None = None) -> dict | None:
    """进行中工单的轻量快照（工单列表用）：stage/progress/counts/task。
    与 job_pending 同源口径；画布文件项目走 mtime 缓存（_job_project），
    不逐格读 vault；任务表外部传入（避免每单一次 list_tasks 全表扫）。"""
    from . import tasks  # 延迟导入避免模块级循环
    data_file = find_data_file(d)
    has_design = any((d / n).is_file() for n in DESIGN_MD_NAMES)
    if not data_file and not _html_source(d, job) and not _vk_dir(d, job).is_dir() and not has_design:
        return None
    raw = (read_json(_vk_dir(d, job) / "jobs" / "ledger.json") or {}).get("tasks") or {}
    ts = all_tasks if all_tasks is not None else tasks.list_tasks(limit=100)
    t = None
    for x in ts:  # 与 _linked_task 同口径：最新活跃优先，无活跃取最近终态
        if (x.get("detail") or {}).get("job") != job or x.get("type") not in ("generate", "render"):
            continue
        if t is None:
            t = x
        if x.get("status") in ("queued", "running"):
            t = x
            break
    declared = _declared_slots(d)
    disk = _disk_result_files(d, job)
    stage, progress = _pending_stage(raw, t, declared, has_design, bool(data_file), disk)
    return {
        "job": job, "pending": True, "stage": stage,
        "progress": round(min(100.0, max(0.0, progress)), 1),
        "counts": _pending_counts_from_ledger(raw, declared, disk),
        "task": (None if not t else {"id": t["id"], "type": t.get("type"),
                                     "status": t.get("status"),
                                     "progress": t.get("progress", 0),
                                     "stage": t.get("stage", ""),
                                     "error": (t.get("error") or "")[:300]}),
        "last_active": _last_active(d, job),
    }


def _vk_dir(d: Path, job: str) -> Path:
    """工单 vk 状态目录（vault/ledger/tmp 宿主），样例直拷 404 修复"""
    vk = d / ".vk"
    if (vk / job).is_dir():
        return vk / job
    stem = (find_data_file(d) or Path()).stem
    if stem and (vk / stem).is_dir():
        return vk / stem
    try:
        subs = [x for x in vk.iterdir() if x.is_dir() and not x.name.startswith(".")]
    except OSError:
        subs = []
    if len(subs) == 1:
        return subs[0]
    return vk / job


def job_pending(d: Path, job: str) -> dict | None:
    """进行中工单：manifest 未发布时的只读快照（前端占位页数据源）。"""
    data_file = find_data_file(d)
    html_source = _html_source(d, job)
    has_design = any((d / n).is_file() for n in DESIGN_MD_NAMES)
    if not data_file and not html_source and not _vk_dir(d, job).is_dir() and not has_design:
        return None  # 空目录不算工单，设计稿或 HTML 入口落盘后即可预览。
    shots_meta: list[dict] = []
    image_meta: list[str] = []
    P = _job_project(d)
    if P is not None:
        for s in getattr(P, "shots", None) or []:
            shots_meta.append({"id": s.id, "text": s.text or "",
                               "kind": getattr(s, "kind", "talk")})
        for im in getattr(P, "images", None) or []:
            image_meta.append(im.name)
    ledger_map = _ledger_by_slot(d, job)
    disk = _disk_result_files(d, job)
    shots: list[dict] = []
    for m in shots_meta:
        lg = ledger_map.pop(m["id"], None) or {"status": "pending", "seconds": None, "error": ""}
        vid = board = None
        if lg["status"] == "done" or (lg["status"] == "running" and m["id"] in disk):
            vid, board = _slot_take(d, job, m["id"])
            if vid and lg["status"] == "running":
                lg = {**lg, "status": "done"}  # 结果已落盘 = 该格生成完（不等 collect）
        shots.append({**m, "seconds": lg["seconds"], "status": lg["status"],
                      "video": vid, "board": board, "error": lg["error"],
                      "ar": lg.get("ar") or None,
                      "model": lg.get("model"), "lora": lg.get("lora"),
                      "lora_scale": lg.get("lora_scale"), "lora_state": lg.get("lora_state")})
    # 图片格：画布文件声明的图片规格 + 台账里的 image 格（生成中/排队/失败/收货全可见）
    images_status: list[dict] = []

    def _img_item(slot: str, lg: dict, direct: bool = False) -> None:
        st = lg.get("status", "pending")
        file = _slot_image_take(d, job, slot) if st in ("done", "running") else None
        if file and st in ("running", "queued"):
            st = "done"  # 成图已落盘（fetched）= 该格已生成，不等 collect 落 vault
        if direct and st == "pending" and not lg:
            take = _slot_image_take(d, job, slot)
            if take:
                st, file = "done", take
        images_status.append({"name": slot, "status": st, "file": file,
                              "error": lg.get("error", ""), "seconds": lg.get("seconds")})

    direct_images = {im.name for im in (getattr(_job_project(d), "images", None) or [])
                     if getattr(im, "file", "")} if _job_project(d) is not None else set()
    declared_images = set(image_meta)
    for name in image_meta:
        _img_item(name, ledger_map.pop(name, None) or {}, direct=name in direct_images)
    for slot, lg in sorted(ledger_map.items()):  # 台账里有、画布文件里没有的格（防御）
        if lg.get("kind") == "image" or slot in declared_images:
            declared_images.add(slot)
            _img_item(slot, lg)
        else:
            vid = board = None
            if lg["status"] == "done" or (lg["status"] == "running" and slot in disk):
                vid, board = _slot_take(d, job, slot)
                if vid and lg["status"] == "running":
                    lg = {**lg, "status": "done"}
            shots.append({"id": slot, "text": "", "kind": "", "seconds": lg["seconds"],
                          "status": lg["status"], "video": vid, "board": board,
                          "error": lg["error"], "ar": lg.get("ar") or None,
                          "model": lg.get("model"), "lora": lg.get("lora"),
                          "lora_scale": lg.get("lora_scale"), "lora_state": lg.get("lora_state")})
    # 阶段与总进度：画布文件声明的全部工作项（镜头+图片）+ 台账，与列表卡同源口径
    raw = (read_json(_vk_dir(d, job) / "jobs" / "ledger.json") or {}).get("tasks") or {}
    t = _linked_task(job)
    task_stale = False
    if t and t.get("status") in ("queued", "running"):
        # 任务文件还在 running 但已 >3 分钟没更新（后端重启会杀线程，任务文件不动）
        # → 前端提示「任务可能已中断，可让 Agent 重试」，不假装还在跑
        try:
            up = datetime.strptime(str(t.get("updated", "")), "%Y-%m-%dT%H:%M:%S").timestamp()
            task_stale = (time.time() - up) > 180
        except (ValueError, TypeError):
            task_stale = False
    declared = ({m["id"] for m in shots_meta} | (set(image_meta) - direct_images)) or None
    stage, progress = _pending_stage(raw, t, declared, has_design, bool(data_file), disk)
    counts = _pending_counts_from_ledger(raw, declared, disk)   # 全工作项（镜头+图片）
    design_path, design_content = _design_md(d)
    recycled = read_json(d / ".vk" / "recycled.json")
    shot_takes, img_takes = ([], []) if recycled else job_vault_takes(d, job)
    return {
        "job": job, "pending": True,
        "title": _design_title(d), "stage": stage,
        "design_md": design_path, "design_md_content": design_content,
        "progress": round(min(100.0, max(0.0, progress)), 1),
        "task_stale": task_stale,
        "task": (None if not t else {"id": t["id"], "type": t.get("type"),
                                     "status": t.get("status"),
                                     "progress": t.get("progress", 0),
                                     "stage": t.get("stage", ""),
                                     "error": (t.get("error") or "")[:300]}),
        "shots": shots, "images_status": images_status, "counts": counts,
        "takes": shot_takes, "image_takes": img_takes,
        "review": job_review(job),
        "data_file": rel(data_file) if data_file else None,
        "html_source": html_source,
    }


def job_preview(job: str) -> dict | None:
    """首屏只读发布记录；不执行画布，不等待详情扫描线程池。"""
    base = str(JOBS_DIR)
    with _JOBS_SNAP_LOCK:
        if (base, job) in _JOBS_REMOVED:
            return None
        generation = _JOBS_GENERATIONS.get((base, job), 0)
    d = job_dir(job)
    if not d.is_dir():
        return None
    mf = _job_manifest(d, strict=True)
    paths = {}

    def media_path(path):
        if not isinstance(path, str) or not path:
            return None
        if path not in paths:
            paths[path] = _rel_to_job(d, path)
        return paths[path]

    versions = []
    for v in mf.get("versions") or []:
        item = {k: v[k] for k in ("key", "master", "srt", "clips", "run", "fps", "seconds",
                                  "size_bytes", "published_at", "frames") if k in v}
        for k in ("master", "srt"):
            if item.get(k):
                item[k] = media_path(item[k])
        versions.append(item)
    latest = max(versions, key=lambda v: v.get("key", ""), default={})
    result = {"preview_only": True, "job": mf.get("job") or job,
              "title": mf.get("title") or job, "slug": mf.get("slug"),
              "updated": mf.get("updated"), "size": mf.get("size"),
              "pending": not bool(mf), "master": media_path(mf.get("master")),
              "latest_version": latest, "versions_norm": versions}
    with _JOBS_SNAP_LOCK:
        if ((base, job) in _JOBS_REMOVED or base != str(JOBS_DIR)
                or generation != _JOBS_GENERATIONS.get((base, job), 0)):
            return None
    return result


def job_detail(job: str) -> dict | None:
    """详情展示缓存；写后失效及确认删除不依赖文件系统陈旧属性。"""
    base = str(JOBS_DIR)
    with _JOBS_SNAP_LOCK:
        if (base, job) in _JOBS_REMOVED:
            return None
        generation = _JOBS_GENERATIONS.get((base, job), 0)
    d = job_dir(job)
    if not d.is_dir():
        return None
    try:
        mft = (d / "manifest.json").stat().st_mtime_ns
    except OSError:
        mft = 0
    try:
        dmt = d.stat().st_mtime_ns
    except OSError:
        dmt = 0

    def scan():
        with _JOBS_SNAP_LOCK:
            if ((base, job) in _JOBS_REMOVED or base != str(JOBS_DIR)
                    or generation != _JOBS_GENERATIONS.get((base, job), 0)):
                return None
        return _job_detail_scan(job)

    result = _memo.get(("job", job, base, generation, mft, dmt), 3.0, scan)
    with _JOBS_SNAP_LOCK:
        if ((base, job) in _JOBS_REMOVED or base != str(JOBS_DIR)
                or generation != _JOBS_GENERATIONS.get((base, job), 0)):
            return None
    return result


def _take_video_refs(take: dict) -> list[dict] | None:
    """从采用卡的下单指纹读引用窗口，不用修改后的画布冒充历史引用。"""
    snapshot = (take.get("request") or {}).get("video_refs")
    if snapshot is None:
        return None
    refs = []
    try:
        for fingerprint in str(snapshot).split(";"):
            if not fingerprint:
                continue
            asset, a, b, audio, _ = fingerprint.rsplit("|", 4)
            start = None if a == "None" else float(a)
            end = None if b == "None" else float(b)
            if not asset or audio not in ("0", "1") or any(
                    v is not None and (not math.isfinite(v) or v < 0) for v in (start, end)):
                return None
            refs.append(_resolve_media_ref_safe(
                asset, ROOT, "", "", "video", _ref_window_note(start, end),
                start=start, end=end, keep_audio=audio == "1"))
    except (ValueError, TypeError):
        return None
    return refs


def _scan_vault_takes(vault: Path, default_kind: str = "video") -> list[dict]:
    """抽卡 vault slot 逐个读：_IO_POOL 并行（46 镜串行在 ceph 上可尖峰 1s+）。"""
    if not vault.is_dir():
        return []
    try:
        slot_dirs = sorted(vault.iterdir())
    except OSError:
        return []

    def one(slot_dir: Path):
        sj = read_json(slot_dir / "slot.json")
        if not sj:
            return None
        slot_kind = sj.get("kind", default_kind)
        items = []
        for t in sj.get("takes", []):
            meta = t.get("meta") or {}
            ar = _take_aspect(t)
            items.append({
                "tid": t.get("tid"),
                "file": t.get("file"),
                "board": t.get("file", "").rsplit(".", 1)[0] + ".board.jpg" if t.get("file") else "",
                "seed": t.get("seed"),
                "attempt": t.get("attempt"),
                "created": t.get("created"),
                "prompt": t.get("prompt") or (t.get("request") or {}).get("prompt") or "",
                "ar": ar,
                "aspect": ar,
                "role_summary": _take_role_summary(t, slot_kind),
                "fps": meta.get("fps"),
                "width": meta.get("width"),
                "height": meta.get("height"),
                "video_refs": _take_video_refs(t),
                **_take_gen_snapshot(t),
                "active": t.get("tid") == sj.get("active"),
            })
        return {
            "slot": slot_dir.name, "kind": slot_kind,
            "active": sj.get("active"),
            "takes": items,
        }

    out: list[dict] = []
    for r in _IO_POOL.map(one, slot_dirs):  # map 保序（slot 顺序即展示顺序）
        if r:
            out.append(r)
    return out


def job_vault_takes(d: Path, job: str) -> tuple[list[dict], list[dict]]:
    """同时返回工单 vault 的视频候选（shots）和图片候选（images）。"""
    vk = _vk_dir(d, job)
    return (
        _scan_vault_takes(vk / "vault" / "shots", default_kind="video"),
        _scan_vault_takes(vk / "vault" / "images", default_kind="image"),
    )


def _scan_timelines(d: Path, job: str, mf: dict):
    """渲染时间轴（每版本一份，帧级精确）：逐版本并行；返回 (timelines, tl_latest, data_file)。"""
    data_file = find_data_file(d)
    latest_key = ""
    for v in mf.get("versions", []):
        latest_key = max(latest_key, v.get("key", ""))

    def one(v: dict):
        tk = v.get("key") or ""
        if not tk:
            return None
        tlv = _job_timeline(d, job, data_file, v.get("run"))
        return (tk, tlv)

    timelines: dict[str, dict] = {}
    tl_latest: dict | None = None
    for r in _IO_POOL.map(one, mf.get("versions") or []):
        if not r:
            continue
        tk, tlv = r
        if tlv:
            timelines[tk] = tlv
            if tk == latest_key:
                tl_latest = tlv
    return timelines, tl_latest, data_file


def _scan_misc(d: Path, job: str):
    """review + 设计稿 + JOB.md 存在性（与 vault/时间轴/资产互不依赖，并行）。"""
    return (job_review(job), *(_design_md(d)), (d / "JOB.md").exists())


def _job_detail_scan(job: str) -> dict | None:
    d = job_dir(job)
    if not d.is_dir():
        return None
    mf = _job_manifest(d)
    if not mf:
        return job_pending(d, job)
    latest_key = ""
    for v in mf.get("versions", []):
        latest_key = max(latest_key, v.get("key", ""))
    latest = next((v for v in mf.get("versions", []) if v.get("key") == latest_key), {})

    def norm_version(v: dict) -> dict:
        v = dict(v)
        for k in ("master", "srt"):
            if v.get(k):
                v[k] = _rel_to_job(d, v[k])
        return v

    # 存储回收后候选镜头已删，只剩 slot.json：不再列出候选，页面改为提示
    recycled = read_json(d / ".vk" / "recycled.json")
    f_takes = _SCAN_POOL.submit(lambda: [] if recycled else _scan_vault_takes(_vk_dir(d, job) / "vault" / "shots", default_kind="video"))
    f_img_takes = _SCAN_POOL.submit(lambda: [] if recycled else _scan_vault_takes(_vk_dir(d, job) / "vault" / "images", default_kind="image"))
    f_tl = _SCAN_POOL.submit(_scan_timelines, d, job, mf)
    f_redraw = _SCAN_POOL.submit(_redraw_snapshot, d, job)
    f_misc = _SCAN_POOL.submit(_scan_misc, d, job)
    timelines, tl_latest, data_file = f_tl.result()
    # 段表兜底要用时间轴，所以资产轴点解算得等它先出来
    asset_data = _job_asset_data(d, mf, tl_latest)
    takes = f_takes.result()
    image_takes = f_img_takes.result()
    redraw = f_redraw.result()
    review, design_path, design_content, has_gongdan_md = f_misc.result()

    # 资产时间轴（FX/SFX 轴点 → 秒）；失败回退普通列表
    fx_list = asset_data["fx"] if asset_data else []
    sfx_events = asset_data["sfx_events"] if asset_data else []
    sfx_list = asset_data["sfx"] if asset_data else [
        {**s, "file": _rel_to_job(d, s.get("file")), "at": None, "gain": None, "uses": 0}
        for s in mf.get("sfx", [])
    ]
    if asset_data:
        sfx_list = [{**s, "file": _rel_to_job(d, s.get("file"))} for s in sfx_list]

    _ars = _slot_aspect_ratios(d, job, takes)

    sid = sample_of_dir(d) or sample_id_of(job)
    return {
        "job": mf.get("job", job),
        # 样本详情页抬头跟样本卡片、Agent 查到的说明同名（索引 note 是唯一展示名）
        "title": ((_sample_notes().get(sid) if sid else "")
                  or data_file_title(d) or mf.get("title")), "slug": mf.get("slug"),
        "spec": mf.get("spec"), "updated": mf.get("updated"), "size": mf.get("size"),
        "master": _rel_to_job(d, mf.get("master")), "manifest": mf, "latest_version": norm_version(latest),
        "shots": _manifest_shots_plus_empty(d, mf, tl_latest, _ars),
        "bshots": [{**b, "ar": _ars.get(b.get("slot") or b.get("id"))} for b in _broll_shots(d, job, data_file, mf, tl_latest)],
        "bgm": [{**b, "file": _rel_to_job(d, b.get("file"))}
                for b in (mf.get("bgm") or (asset_data or {}).get("bgm") or [])],
        "sfx": sfx_list,
        "sfx_events": sfx_events,
        "fx": fx_list,
        "track_total": asset_data["total"] if asset_data else None,
        "timelines": timelines,
        "versions_norm": [norm_version(v) for v in mf.get("versions", [])],
        "takes": takes,
        "image_takes": image_takes,
        "redraw": redraw,
        "review": review,
        "data_file": str(data_file) if data_file else None,
        "html_source": _html_source(d, job),
        "工单md": rel(d / "JOB.md") if has_gongdan_md else None,
        "design_md": design_path,
        "design_md_content": design_content,
        "recycled": recycled,
    }
