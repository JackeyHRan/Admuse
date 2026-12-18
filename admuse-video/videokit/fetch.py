"""Public URL downloads for `vk fetch` (images, videos, clipped segments) and product gallery helpers.

Everything here talks only to the URL you give it; nothing is internal to any platform.
"""
from __future__ import annotations

import re
import time
from pathlib import Path

from .providers.http import download as _download

PRODUCT_IMAGE_LIMIT = 9


def gallery_image_items(items, *, primary_file='', primary_url='', file_digest=None) -> list[dict]:
    """主图单列，图组按路径、URL 和可选内容指纹去重，保留首次出现的顺序。"""
    primary_file, primary_url = str(primary_file or '').strip(), str(primary_url or '').strip()
    primary_digest = file_digest(primary_file) if file_digest and primary_file else ''
    files, urls, digests, kept = set(), set(), set(), []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        file, url = str(item.get('file') or '').strip(), str(item.get('url') or '').strip()
        if not (file or url):
            continue
        digest = file_digest(file) if file_digest and file else ''
        if ((file and (file == primary_file or file in files))
                or (url and (url == primary_url or url in urls))
                or (digest and (digest == primary_digest or digest in digests))):
            continue
        if file: files.add(file)
        if url: urls.add(url)
        if digest: digests.add(digest)
        kept.append(item)
    return kept


_EXT_BY_CONTENT = {
    "image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp",
    "image/gif": ".gif", "image/bmp": ".bmp", "image/tiff": ".tiff",
    "video/mp4": ".mp4", "video/quicktime": ".mov", "video/webm": ".webm",
    "application/octet-stream": "", "": "",
}


def safe_name(raw: str, max_len: int = 48) -> str:
    """文件名安全化：去路径分隔/特殊字符，保 CJK，压空白，截长。"""
    s = re.sub(r"[\\/:*?\"<>|\s]+", "_", str(raw).strip())
    s = re.sub(r"_+", "_", s).strip("_.")
    return s[:max_len] or "img"


def _ext_from_url(url: str) -> str:
    path = url.split("?")[0].split("#")[0]
    base = path.rsplit("/", 1)[-1]
    m = re.search(r"\.([A-Za-z0-9]{2,5})$", base)
    return ("." + m.group(1).lower()) if m else ""


def download_image(url: str, dest: Path, *, force: bool = False, timeout: int = 60,
                   retries: int = 2) -> Path:
    """单个 URL → 本地文件。已存在且非 force 时直接复用（幂等，重跑不重下）。

    扩展名：URL 里带就用；不带按 Content-Type 补。返回落盘路径（已 resolve）。
    """
    dest = dest.resolve()
    if dest.exists() and not force:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    last_err = None
    for attempt in range(retries + 1):
        resp = None
        try:
            resp = _download(url, timeout=timeout, stream=True)
            resp.raise_for_status()
            tmp = dest.with_suffix(dest.suffix + ".part")
            with open(tmp, "wb") as f:
                for chunk in resp.iter_content(1 << 16):
                    f.write(chunk)
            # URL 没扩展名 → 按 Content-Type 补
            if not _ext_from_url(url):
                ct = (resp.headers.get("Content-Type") or "").split(";")[0].strip()
                ext = _EXT_BY_CONTENT.get(ct, "")
                if ext and dest.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp",
                                                       ".gif", ".bmp", ".mp4", ".mov"):
                    dest = dest.with_suffix(ext)
                    tmp.replace(dest)
                    tmp = dest
            tmp.replace(dest)
            return dest
        except Exception as e:  # noqa: BLE001 —— 网络错误统一重试
            last_err = e
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))
        finally:
            if resp is not None:
                resp.close()
    raise RuntimeError(f"下载失败（重试 {retries} 次）: {url}: {last_err}")


def snap_to_cut(point: float, cuts: list[float], thr: float) -> tuple[float, bool]:
    """切点吸附：把切入/切出点吸附到阈值内最近的硬切点（等距取更早）；返回 (结果, 是否真的动了)。

    阈值内无切点 → 保持原值（同 cut_at 口径：「没检出用计划值并记日志」）。
    """
    cand = [c for c in cuts if abs(c - point) <= thr]
    if not cand:
        return point, False
    best = min(cand, key=lambda c: (abs(c - point), c))
    return best, best != point


def fetch_clip(url: str, dest: Path, *, start: float = 0.0, end: float | None = None,
               fps: int | None = None, size: str | None = None,
               force: bool = False, timeout: int = 120, log=print,
               snap: str = 'both', snap_window: float = 1.0, snap_thr: float = 0.5,
               full_name: str | None = None) -> Path:
    """URL → 本地片段：全片下载（缓存复用）+ 截取 [start, end] + 归一化（fps/size）"""
    from . import media
    dest = dest.resolve()
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and not force:
        log(f'[fetch] {dest} 已存在（复用已下载结果；要重下先删掉它）')
        return dest
    full = dest.with_name(full_name) if full_name else dest.with_name(dest.stem + '__full' + dest.suffix)
    if full.exists() and not force:
        log(f'[fetch] 复用全片缓存 {full.name}')
    else:
        log(f'[fetch] 下载 {url.split("?")[0][-60:]}…')
        full = Path(download_image(url, full, force=force, timeout=timeout))
    mi = media.probe(full)
    s = max(0.0, float(start))
    e = float(end) if end is not None else (mi.duration or 0.0)
    if not e > s:
        raise RuntimeError(f'--end（{e:g}）必须大于 --start（{s:g}）')
    if mi.duration and e > mi.duration + 0.05:
        log(f'[fetch] ⚠ --end {e:g}s 超源片时长 {mi.duration:.1f}s（自动收到片尾）')
        e = mi.duration
    # ── 切点吸附：切入点/切出点先做局部 1s 分镜检测，吸到阈值内最近的硬切点 ──
    if snap in ('in', 'out', 'both') and mi.duration:
        d = mi.duration

        def _snap(point: float, label: str) -> float:
            lo, hi = max(0.0, point - snap_window), min(d, point + snap_window)
            cuts = media.local_scene_cuts(full, lo, hi)
            log(f'[fetch] {label} 局部{snap_window:g}s分镜检测 [{lo:.2f},{hi:.2f}]s：'
                f'{len(cuts)} 个硬切 ' + '、'.join(f'{c:.3f}' for c in cuts))
            np_, did = snap_to_cut(point, cuts, snap_thr)
            if did and mi.fps:
                frame_time = round(np_*mi.fps)/mi.fps
                if abs(frame_time-np_) < 0.001:
                    np_ = frame_time
            if did:
                log(f'[fetch] {label} 吸附 {point:.3f} → {np_:.3f}s（Δ{np_ - point:+.3f}s，'
                    f'阈值 ±{snap_thr:g}s 内最近切点）')
            else:
                log(f'[fetch] {label} ±{snap_thr:g}s 内无切点 → 保持原切点 {point:.3f}s')
            return np_

        if snap in ('in', 'both') and s > 0.02:
            s = _snap(s, '切入点')
        if snap in ('out', 'both') and e < d - 0.02:
            e2 = _snap(e, '切出点')
            if e2 > s + 0.2:
                e = e2
            else:
                log(f'[fetch] ⚠ 切出点吸附后窗长 <0.2s（{e2:.3f} ≤ 切入点 {s:.3f}+0.2）→ 保持 {e:.3f}s')
    import math
    out_fps = int(fps) if fps else int(round(mi.fps) or 25)
    count = max(1, math.ceil((e-s)*out_fps - 1e-6))
    vf = [f'fps={out_fps}:start_time=0']
    if size:
        w, h = (int(x) for x in str(size).lower().replace('*', 'x').split('x', 1))
        vf.append(f'scale={w}:{h}:force_original_aspect_ratio=increase')
        vf.append(f'crop={w}:{h}')
    vf += ['tpad=stop_mode=clone:stop_duration=1', f'trim=end_frame={count}',
           f'setpts=N/{out_fps}/TB']
    fmt = dest.suffix.lstrip('.').lower()
    tmp = dest.with_suffix(dest.suffix + '.part')
    media.run([media.FFMPEG, '-y', '-v', 'error',
               '-ss', f'{s:.9f}', '-i', str(full), '-t', f'{count/out_fps:.9f}',
               '-vf', ','.join(vf),
               '-c:v', 'libx264', '-crf', '18', '-preset', 'veryfast', '-pix_fmt', 'yuv420p',
               '-c:a', 'aac', '-b:a', '128k', '-ar', '44100',
               '-movflags', '+faststart', *(['-f', fmt] if fmt else []), str(tmp)])
    got = media.probe(tmp)
    if got.video_frames != count:
        raise RuntimeError(f'截取帧数 {got.video_frames} ≠ 预期 {count}，未替换输出 {dest}')
    tmp.replace(dest)
    log(f'[fetch] {dest.name} ← [{s:g}, {e:g}]s（源片 {mi.duration:.1f}s@{mi.fps:g}fps）'
        f'→ 实测 {got.duration:.2f}s@{got.fps:g}fps {got.width}x{got.height}')
    return dest




__all__ = ['safe_name', 'download_image', 'fetch_clip', 'snap_to_cut', 'gallery_image_items',
           'PRODUCT_IMAGE_LIMIT']
