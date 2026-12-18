"""视频首帧图 / 图片缩略图：网格页用一张小图代替原文件。

视频卡片光"看一眼"就要发 Range 请求取 metadata，而 videoQueue 是串行的（不串行会同时
拉多个成片），一屏十几张就是数秒白屏；图片卡片更直接：原图每张 1MB 以上，一屏十几张
就是十几 MB。一次抽帧/缩放后按（路径, 大小, mtime, 宽度）缓存到私有目录，后续只发一个
几十 KB 的图片请求。
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import threading
from pathlib import Path

from . import user_config

CACHE_ROOT = user_config.PRIVATE_ROOT / "thumbs"   # 私有目录：不往仓库盘上堆小文件
# 抽帧口径变了就得换键：老缓存留着不动，但不会再被取到
CACHE_VERSION = "v2"
MIN_WIDTH, MAX_WIDTH = 160, 960
_VIDEO_SLOTS = threading.Semaphore(3)   # 抽帧是外部进程：压住并发，不和生产渲染抢机器
_IMG_SLOTS = threading.Semaphore(8)     # Pillow 进程内缩放，放宽并发避免阻塞网格出图
_LOCKS: dict[str, threading.Lock] = {}
_LOCKS_GUARD = threading.Lock()


def clamp_width(width: int | str | None) -> int:
    try:
        w = int(width or 0)
    except (TypeError, ValueError):
        w = 0
    return max(MIN_WIDTH, min(w or 480, MAX_WIDTH))


def cache_path(src: Path, width: int | str | None, *, stat_result: os.stat_result | None = None) -> Path | None:
    try:
        st = stat_result if stat_result is not None else src.stat()
    except OSError:
        return None
    key = hashlib.sha1(
        f"{CACHE_VERSION}|{src}|{st.st_size}|{st.st_mtime_ns}|{clamp_width(width)}".encode()).hexdigest()[:32]
    return CACHE_ROOT / key[:2] / f"{key}.jpg"


def _key_lock(name: str) -> threading.Lock:
    with _LOCKS_GUARD:
        lock = _LOCKS.get(name)
        if lock is None:
            lock = _LOCKS[name] = threading.Lock()
        return lock


def _is_nonempty(p: Path) -> bool:
    try:
        return p.stat().st_size > 0
    except OSError:
        return False


def _extract(src: Path, dst: Path, width: int, seek: str) -> bool:
    try:
        r = subprocess.run(["nice", "-n", "10", "ffmpeg", "-y", "-v", "quiet",
                            "-ss", seek, "-i", str(src), "-frames:v", "1",
                            "-vf", f"scale={width}:-2", "-q:v", "5", str(dst)],
                           capture_output=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0 and _is_nonempty(dst)


def _thumbnail(src: Path, width: int | str | None, build, *,
               slots: threading.Semaphore, stat_result: os.stat_result | None = None) -> Path | None:
    """缓存 + 单飞 + 原子落盘：同一来源同一宽度只生成一次，失败不留半成品。"""
    out = cache_path(src, width, stat_result=stat_result)
    if out is None:
        return None
    if _is_nonempty(out):
        return out
    w = clamp_width(width)
    with _key_lock(str(out)):
        if _is_nonempty(out):   # 等锁期间别的请求已经生成
            return out
        try:
            out.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            return None
        # 编码器按扩展名选封装格式：临时名必须以 .jpg 结尾
        tmp = out.with_name(f"{out.stem}.{os.getpid()}.{threading.get_ident()}.tmp.jpg")
        try:
            with slots:
                ok = build(src, tmp, w)
            if ok:
                os.replace(tmp, out)
                return out
        except OSError:
            return None
        finally:
            try:
                tmp.unlink()
            except OSError:
                pass
    return None


def poster(src: Path, width: int | str | None = 480, *, stat_result: os.stat_result | None = None) -> Path | None:
    """首帧图路径，就是第 0 帧；抽不出来（无 ffmpeg / 不是视频 / 失败）返回 None，调用方回退原文件。

    必须是第 0 帧：这张图既是列表卡片的封面，也是播放器还没解码时顶上的那张图。工单页
    在播放头 0 秒点选元素时，量的是第 0 帧的图形层——封面若取自别的时间点，看到的画面
    和量到的元素就对不上。
    """
    if not shutil.which("ffmpeg"):
        return None

    def build(path: Path, dst: Path, w: int) -> bool:
        return _extract(path, dst, w, "0")

    return _thumbnail(src, width, build, slots=_VIDEO_SLOTS, stat_result=stat_result)


def image_thumb(src: Path, width: int | str | None = 480, *, stat_result: os.stat_result | None = None) -> Path | None:
    """图片缩略图：人设网格一屏十几张原图各 1MB 以上，缩到卡片宽度只要几十 KB。"""
    return _thumbnail(src, width, _resize_image, slots=_IMG_SLOTS, stat_result=stat_result)


def _resize_image(src: Path, dst: Path, width: int) -> bool:
    try:
        from PIL import Image
    except ImportError:
        return False
    try:
        with Image.open(src) as im:
            # 透明图垫白底：JPEG 不保存 alpha，直接转 RGB 会变黑
            if im.mode in ("RGBA", "LA", "P"):
                im = im.convert("RGBA")
                flat = Image.new("RGB", im.size, "white")
                flat.paste(im, mask=im.split()[-1])
                im = flat
            else:
                im = im.convert("RGB")
            if im.width > width:
                im = im.resize((width, max(1, round(im.height * width / im.width))), Image.LANCZOS)
            im.save(dst, "JPEG", quality=82)
    except (OSError, ValueError, Image.DecompressionBombError):
        return False
    return dst.is_file() and dst.stat().st_size > 0
