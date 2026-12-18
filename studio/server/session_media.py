"""会话过程媒体只读聚合：原文件原位展示，不扫描共享素材库。"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

from . import common, sandbox, store

_EXTENSIONS = {
    'video': {'.mp4', '.webm', '.mov', '.mkv', '.avi', '.m4v'},
    'audio': {'.mp3', '.wav', '.ogg', '.m4a', '.flac', '.aac', '.opus'},
    'image': {'.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp', '.svg'},
}
_SKIP_DIRS = {'output', 'clips', '.trash', 'previews', 'node_modules', '__pycache__',
              'cache', 'fonts', 'dist'}
_MAX_ENTRIES = 20000
_MAX_SECONDS = 15
_MAX_EVENTS_BYTES = 32 * 1024 * 1024
_INCOMPLETE = object()


def _skip(parts) -> bool:
    return any(p.startswith('.') or p in _SKIP_DIRS or p in sandbox._SECRET_NAMES for p in parts)


def _safe_file(raw: str, base: Path | None = None):
    if not isinstance(raw, str) or not raw or '://' in raw:
        return None
    p = Path(raw)
    if not p.is_absolute():
        p = (common.ROOT if p.parts[0] in {'production', 'assets', 'samples', 'data', '.muse'}
             else base or common.ROOT) / p
    try:
        p = sandbox.media_file(str(p))
        if _skip(p.relative_to(common.ROOT).parts):
            return None
        from .media_access import open_media
        p, fd = open_media(str(p))
        try:
            return p, os.fstat(fd)
        finally:
            os.close(fd)
    except (OSError, ValueError, PermissionError):
        return None


def _displayed_files(d: Path, job: str) -> set[Path]:
    """排除已登记的发布文件和最新时间轴主素材；辅助输入仍可浏览。"""
    from .media_access import open_media
    try:
        _, fd = open_media(str(d / 'manifest.json'))
        with os.fdopen(fd, 'rb') as f:
            mf = json.load(f) if os.fstat(f.fileno()).st_size <= 4 * 1024 * 1024 else {}
    except (OSError, ValueError, PermissionError):
        mf = {}
    if not isinstance(mf, dict):
        mf = {}
    out = set()

    def add(raw, relative=True):
        if isinstance(raw, str) and raw:
            p = Path(raw)
            if not p.is_absolute():
                p = (d if relative and not raw.startswith('production/') else common.ROOT) / p
            out.add(p)

    add(mf.get('master'))
    for v in mf.get('versions') or []:
        if isinstance(v, dict):
            add(v.get('master'))
    for group in ('shots', 'bgm', 'sfx'):
        for row in mf.get(group) or []:
            if isinstance(row, dict):
                add(row.get('clip') or row.get('file'))
    versions = [v for v in mf.get('versions') or [] if isinstance(v, dict)]
    latest = max(versions, key=lambda v: str(v.get('key') or ''), default={})
    if isinstance(latest.get('run'), str) and latest['run']:
        tl = store._job_timeline(d, job, common.find_data_file(d), latest['run']) or {}
        for group in ('shots', 'broll', 'fx', 'bgm', 'sfx'):
            for row in tl.get(group) or []:
                if isinstance(row, dict):
                    add(row.get('src') or row.get('file'), relative=False)
    return out


def _event_files(d: Path):
    """只取附件和工具明确读到的媒体路径，不把命令输出当目录扫描指令。"""
    try:
        with (d / 'events.jsonl').open('rb') as f:
            read = 0
            for line in iter(lambda: f.readline(_MAX_EVENTS_BYTES + 1), b''):
                read += len(line)
                if read > _MAX_EVENTS_BYTES:
                    yield _INCOMPLETE
                    return
                if len(line) > 4 * 1024 * 1024:
                    yield _INCOMPLETE
                    continue
                try:
                    e = json.loads(line)
                except (ValueError, UnicodeDecodeError):
                    continue
                if not isinstance(e, dict):
                    continue
                if e.get('type') == 'user':
                    for a in e.get('attachments') or []:
                        if isinstance(a, dict):
                            yield a.get('path') or a.get('file')
                elif e.get('type') == 'tool':
                    args = e.get('args') or {}
                    if e.get('name') == 'read' and isinstance(args, dict):
                        yield args.get('path')
                    for key in ('image', 'video', 'audio'):
                        yield e.get(key)
    except OSError:
        return


def list_media(job: str, sessions: list[dict], kind: str, offset=0, limit=48) -> dict:
    if kind not in _EXTENSIONS:
        raise ValueError('素材类型只能是视频、音频或图片')
    if not common.is_job_name(job):
        raise FileNotFoundError(job)
    d = store.job_dir(job)
    if d.is_symlink() or not d.is_dir():
        raise FileNotFoundError(job)
    offset, limit = max(0, int(offset)), max(1, min(100, int(limit)))
    roots: dict[Path, str] = {d: job}
    event_sources = []
    for meta in sessions:
        sid = str(meta.get('id') or '')
        if not common.SID_RE.fullmatch(sid):
            continue
        sd = common.session_dir(sid)
        if sd is None:
            continue
        roots[sd / 'work'] = sid
        roots[common.UPLOADS_DIR / sid] = sid
        bound = str(meta.get('job_tag') or job)
        event_sources.append((sd, store.job_dir(bound if common.is_job_name(bound) else job)))
        for other in meta.get('jobs') or []:
            if common.is_job_name(other):
                roots[store.job_dir(other)] = other
    excluded = set()
    for root, label in roots.items():
        if common.is_job_name(label) and not root.is_symlink() and root.is_dir():
            excluded.update(_displayed_files(root, label))
    items = {}
    seen_nodes = set()
    visited = 0
    deadline = time.monotonic() + _MAX_SECONDS
    truncated = False
    incomplete = False
    scanned_roots = []

    def add(p: Path, st, label: str):
        if p in excluded:
            return
        node = (st.st_dev, st.st_ino)
        if node in seen_nodes:
            return
        seen_nodes.add(node)
        path = str(p.relative_to(common.ROOT))
        items[path] = {'path': path, 'name': p.name, 'kind': kind,
                       'bytes': st.st_size, 'mtime': st.st_mtime, 'source': label}

    def walk(current: Path, fd: int, label: str, depth=0):
        nonlocal visited, truncated
        if depth > 64:
            truncated = True
            return
        try:
            with os.scandir(fd) as entries:
                for entry in entries:
                    visited += 1
                    if visited > _MAX_ENTRIES or time.monotonic() > deadline:
                        truncated = True
                        return
                    if _skip((entry.name,)) or entry.is_symlink():
                        continue
                    p = current / entry.name
                    if entry.is_dir(follow_symlinks=False):
                        child = os.open(entry.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                        try:
                            walk(p, child, label, depth + 1)
                        finally:
                            os.close(child)
                        if truncated:
                            return
                    elif p.suffix.lower() in _EXTENSIONS[kind] and entry.is_file(follow_symlinks=False):
                        add(p, entry.stat(follow_symlinks=False), label)
        except OSError:
            return

    for root, label in roots.items():
        fd = None
        try:
            if root.is_symlink():
                continue
            root = sandbox.media_file(str(root))
            if _skip(root.relative_to(common.ROOT).parts):
                continue
            base, parts = sandbox.trusted_base(root)
            fd = os.open(base, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            for part in parts:
                child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                os.close(fd)
                fd = child
            walk(root, fd, label)
            scanned_roots.append(root)
        except (OSError, ValueError, PermissionError):
            continue
        finally:
            if fd is not None:
                os.close(fd)
        if truncated:
            break
    for sd, base in event_sources:
        if truncated:
            break
        for raw in _event_files(sd):
            if raw is _INCOMPLETE:
                incomplete = True
                continue
            if time.monotonic() > deadline:
                truncated = True
                break
            if not isinstance(raw, str) or Path(raw).suffix.lower() not in _EXTENSIONS[kind]:
                continue
            p = Path(raw)
            if not p.is_absolute():
                p = (common.ROOT if p.parts[0] in {'production', 'assets', 'samples', 'data', '.muse'} else base) / p
            p = Path(os.path.abspath(p))
            if _skip(p.parts) or any(p.is_relative_to(root) for root in scanned_roots):
                continue
            found = _safe_file(raw, base)
            if found is not None:
                p, st = found
                add(p, st, sd.name)
    rows = sorted(items.values(), key=lambda row: row['path'])
    return {'job': job, 'kind': kind, 'items': rows[offset:offset + limit],
            'total': len(rows), 'offset': offset, 'limit': limit,
            'has_more': offset + limit < len(rows), 'truncated': truncated or incomplete}
