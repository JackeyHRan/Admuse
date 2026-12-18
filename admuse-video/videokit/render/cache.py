"""工单内可复用的渲染片段；写入原子落定，缓存不与可修改输出共用 inode。"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from functools import lru_cache
from contextlib import contextmanager
from pathlib import Path
from typing import Callable

from .. import media


def _stat_key(st) -> tuple:
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


@lru_cache(maxsize=512)
def _digest(path: str, stat_key: tuple) -> str:
    digest = hashlib.sha256()
    with open(path, 'rb') as source:
        if _stat_key(os.fstat(source.fileno())) != stat_key:
            raise media.MediaError('原素材在读取期间被替换，请等待素材稳定后重试。')
        for chunk in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(chunk)
        if _stat_key(os.fstat(source.fileno())) != stat_key:
            raise media.MediaError('原素材在读取期间被修改，请等待素材稳定后重试。')
    return digest.hexdigest()


def source_key(path: str | Path) -> dict:
    source = Path(path).resolve()
    st = source.stat()
    # stat 只决定是否重算摘要；chmod、硬链接或保留时间戳的替换不会误判内容身份。
    return {'path': str(source), 'size': st.st_size, 'sha256': _digest(str(source), _stat_key(st))}


@contextmanager
def artifact_lock(path: Path):
    import fcntl
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def materialize(cache_dir: Path, key: dict, dst: Path, *,
                build: Callable[[Path], object], validate: Callable[[Path], bool]) -> bool:
    """返回是否复用缓存；仅持本片段的锁，不串行其他镜头。"""
    digest = hashlib.sha256(json.dumps(key, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    cached = Path(cache_dir) / f'{digest}{dst.suffix}'
    with artifact_lock(cached.with_suffix('.lock')):
        hit = cached.is_file() and cached.stat().st_size > 1024
        if hit:
            try:
                hit = validate(cached)
            except (OSError, media.MediaError):
                hit = False
        if not hit:
            cached.unlink(missing_ok=True)
            with media.safe_output(cached) as staging:
                build(staging)
                if not validate(staging):
                    raise media.MediaError('渲染片段与计划帧数或画幅不一致，已停止，不能复用该片段。')
        with media.safe_output(dst) as tmp:
            shutil.copyfile(cached, tmp)
    return hit
