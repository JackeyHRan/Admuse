"""videokit.gen.videoref —— 参考视频归一化（Ref2VA 的 <Video N> 物料化）

裸生成（`vk raw video --video-ref`）与画布（`Shot.video_refs`）共用这一份实现：
两边的限制、编号、归一化口径必须同源，否则「裸命令跑通、画布下单炸」会反复发生。

官方限制（MiniMax H3 Ref2VA，platform.minimax.io / huggingface 模型卡 / vllm recipes）：

| 项 | 限制 |
|---|---|
| 段数 | ≤ 3 段（与 ≤9 图 + ≤3 音频合计 ≤12 个文件） |
| 单段时长 | [2, 15] s（1.08s 实测被引擎 500 拒：`duration must be in [2, 15] seconds`） |
| 总时长 | ≤ 15 s |
| 容器/编码 | MP4 / MOV；视频 H.264 / H.265，音频 AAC / MP3 |
| 单文件 | ≤ 50 MB（整请求体 ≤ 64 MB，故走 data-URL 时别塞满） |
| 宽高 | [256, 5760] px；长宽比 [0.4, 2.5]；帧率 [23.976, 60] |

引擎实测（本仓真实后端，2026-10）：

- **宽高必须是 32 的倍数**（VAE f16 + patch 2）：720×1280 直接 500
  `shape '[1, 24, 22, 1, 40, 2, 22, 2]' is invalid for input of size 1900800`；
  704×1280 / 736×1280 正常 —— 所以归一化把两条边吸到 32 的倍数。
- 段数 4 段引擎能收（比官方宽），按官方口径在画布层拦到 ≤3。
- **参考视频自带音轨会被 1:1 复用**（实测与源音轨波形相关 0.98）：要模型自己出声
  就把音轨剥掉（画布 `VideoRef.keep_audio=False` 默认即此），要复用原声（改编/续接）
  才留（keep_audio=True）。
"""
from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from .. import media
from ..model import VIDEO_REF_MAX_S, VIDEO_REF_MIN_S, VideoRef
from .vault import sha_file

VIDEO_REF_FPS = 24                 # 输出帧率固定 24fps（H3 原生）；参考片跟着重采样，节奏不漂
VIDEO_REF_MAX_BYTES = 50 * 1024 * 1024
VIDEO_REF_MIN_EDGE = 256
VIDEO_REF_MAX_EDGE = 5760
VIDEO_REF_EDGE_STEP = 32           # 引擎硬约束：宽高必须是 32 的倍数
VIDEO_REF_MAX_ASPECT = 2.5         # 长宽比 [0.4, 2.5]
VIDEO_REF_CONTENT_SHORT_EDGE = 768  # 输出短边（引擎固定）——面积口径的基准
# 输出画布面积（9:16 的 768×1344 ≈ 1.03MP；官方 768p 各画幅都在 1MP 量级）。
# 参考图默认口径就是「缩到输出画布像素面积」（runner 里 ref_scale 默认 match），
# 参考视频跟它对齐，不另起一套缩法。
VIDEO_REF_CONTENT_PIXELS = 768 * 1344
_PKG_ROOT = Path(__file__).resolve().parents[2]   # 技能包根（产物不许落这里）


class VideoRefError(RuntimeError):
    """参考视频备料失败（文件不存在/编解码读不出/超限且修不了）"""


def cache_dir(repo_root: str | Path, *, name: str = 'videoref') -> Path:
    """物料缓存目录：沙箱/Studio 走 VK_CACHE_ROOT（本单 .vk/cache），本地 CLI 落 runtime/。

    落点永不在技能包内：repo_root 被错传成包根（cwd=包根跑命令/测试）时改落系统临时
    目录——技能包只放代码与文档，归一化产物是临时物料。
    """
    root = os.environ.get('VK_CACHE_ROOT')
    if root:
        d = Path(root) / name
    else:
        d = Path(repo_root) / 'runtime' / name
        try:
            d.resolve().relative_to(_PKG_ROOT)
        except ValueError:
            pass
        else:
            d = Path(tempfile.gettempdir()) / f'vk-{name}'
    d.mkdir(parents=True, exist_ok=True)
    return d


def snap_edge(value: int | float) -> int:
    """单条边吸到 32 的倍数并钳到 [256, 5760]（最近档，不超上限）"""
    v = int(round(float(value) / VIDEO_REF_EDGE_STEP)) * VIDEO_REF_EDGE_STEP
    return max(VIDEO_REF_MIN_EDGE, min(VIDEO_REF_MAX_EDGE, v))


def snap_size(width: int, height: int) -> tuple[int, int]:
    """宽高同时吸到 32 的倍数；越界的长宽比（>2.5 或 <0.4）按边裁剪前的提示由调用方报错"""
    return snap_edge(width), snap_edge(height)


def target_size(width: int, height: int,
                *, max_pixels: int = VIDEO_REF_CONTENT_PIXELS) -> tuple[int, int]:
    """参考片归一化后的目标尺寸：**缩到输出画布像素面积**，再吸 32 的倍数（向下取整）。

    这是参考图那条已有口径的镜像（`ref_scale` 默认 match = 缩到输出画布像素面积），
    不为视频另设一套缩法：超过 max_pixels 就整体等比缩下来，不改构图。

    实测依据（docs/video-reference.md §2.1，同 seed 只改参考片短边 256/352/704/768）：
    输出清晰度不随参考分辨率上升——引擎把参考片重采样到自己那份预算。所以超过输出
    预算的参考片只多花上传时间与体积、不换画质；而体积压不住时只能拿 crf 硬构，
    那才是真画质损失。宁小勿大：向下取整，保证永不超预算。（小于预算的不放大：
    小片子实测也能跑，放大只浪费体积。）
    """
    step = VIDEO_REF_EDGE_STEP
    pixels = max(1, int(width) * int(height))
    # 先按面积比算缩放，两条边取最近的 32 倍数（cover 裁剪兜住亚像素差，构图不漂），
    # 再保证缩放后面积不超预算（超了就一直削长边）。
    scale = (max_pixels / pixels) ** 0.5 if pixels > max_pixels else 1.0
    w, h = snap_size(max(1, round(width * scale)), max(1, round(height * scale)))
    while w * h > max_pixels and min(w, h) > VIDEO_REF_MIN_EDGE:
        if w >= h and w > VIDEO_REF_MIN_EDGE:
            w -= step
        else:
            h -= step
    return w, h


def resolve_asset(asset: str, *, repo_root: str | Path, dest_dir: Path,
                  timeout: int = 600, log=print) -> Path:
    """asset（URL 或仓库根相对路径）→ 本地源文件（URL 走幂等下载缓存）"""
    a = str(asset)
    if a.startswith(('http://', 'https://')):
        return media.fetch_url_video(a, dest_dir, timeout=timeout, log=log)
    p = Path(a)
    if not p.is_absolute():
        p = Path(repo_root) / p
    if not p.exists():
        raise VideoRefError(
            f'参考视频不存在：{p}（相对路径按仓库根解析；或直接给 http(s) URL）')
    return p


def _probe_video(path: Path) -> media.MediaInfo:
    try:
        mi = media.probe(path)
    except Exception as e:                                   # noqa: BLE001
        raise VideoRefError(f'参考视频读不出时长/尺寸：{path}（{type(e).__name__}: {e}）') from e
    if not mi.width or not mi.height:
        raise VideoRefError(f'参考视频没有视频轨：{path}（Ref2VA 只吃 MP4/MOV 画面）')
    return mi


def _clip_window(vref: VideoRef, duration: float) -> tuple[float, float]:
    """实际截取窗口：显式 start/end 优先；否则从前端取到 15s 上限。"""
    start, end = vref.window()
    start = max(0.0, min(start, max(0.0, duration - 0.05)))
    end = duration if end is None else min(float(end), duration)
    if end - start > VIDEO_REF_MAX_S:
        end = start + VIDEO_REF_MAX_S
    return start, end


def _window_error(vref: VideoRef, asset: str, start: float, end: float) -> str | None:
    span = end - start
    if span < VIDEO_REF_MIN_S - 0.05:
        return (f'参考视频 {asset} 截取后只有 {span:.2f}s，官方/引擎硬约束单段 ≥'
                f'{VIDEO_REF_MIN_S:g}s（1.08s 实测被拒：duration must be in [2, 15] seconds）'
                f'——把窗口放大到 ≥{VIDEO_REF_MIN_S:g}s，或换一段更长的素材')
    return None


def _encode(src: Path, dst: Path, *, start: float, end: float, keep_audio: bool,
            size: tuple[int, int], crf: int = 20) -> None:
    w, h = size
    cmd = [media.FFMPEG, '-y', '-v', 'error']
    if start > 0.005:
        cmd += ['-ss', f'{start:.3f}']
    cmd += ['-i', str(src), '-t', f'{max(0.05, end - start):.3f}']
    vf = (f'scale={w}:{h}:force_original_aspect_ratio=increase,'
          f'crop={w}:{h},fps={VIDEO_REF_FPS}')
    cmd += ['-vf', vf, '-c:v', 'libx264', '-crf', str(crf), '-preset', 'veryfast',
            '-pix_fmt', 'yuv420p']
    if keep_audio:
        cmd += ['-c:a', 'aac', '-b:a', '128k', '-ar', '48000', '-ac', '2']
    else:
        cmd += ['-an']
    cmd += ['-movflags', '+faststart', str(dst)]
    media.run(cmd)


def materialize(vref: VideoRef, *, repo_root: str | Path, dest_dir: Path | None = None,
                log=print) -> tuple[Path, str]:
    """参考视频 → 归一化 mp4（幂等缓存）+ 失配指纹。

    归一化：裁窗（≤15s）→ 面积缩到输出画布预算并吸 32 的倍数 → 24fps →
    H.264/AAC（keep_audio=False 时剥音轨）→ 体积压到 ≤50MB。
    """
    repo_root = Path(repo_root)
    dest_dir = Path(dest_dir) if dest_dir is not None else cache_dir(repo_root)
    dest_dir.mkdir(parents=True, exist_ok=True)
    src = resolve_asset(vref.asset, repo_root=repo_root, dest_dir=dest_dir, log=log)
    mi = _probe_video(src)
    dur = float(mi.duration or mi.video_duration or 0.0)
    if dur <= 0:
        raise VideoRefError(f'参考视频时长读不出来：{src}')
    start, end = _clip_window(vref, dur)
    err = _window_error(vref, str(vref.asset), start, end)
    if err:
        raise VideoRefError(err)
    # 长宽比先校验（原始尺寸），越界素材在缩放前就报清楚
    ar = float(mi.width) / float(mi.height)
    if not (1 / VIDEO_REF_MAX_ASPECT - 1e-6 <= ar <= VIDEO_REF_MAX_ASPECT + 1e-6):
        raise VideoRefError(
            f'参考视频 {vref.asset} 长宽比 {ar:.2f} 越界（官方 [0.4, 2.5]）'
            f'——先 vk fetch 裁成接近目标的画幅再挂')
    size = target_size(mi.width, mi.height)
    tag = hashlib.md5(
        f'{vref.asset}|{vref.start}|{vref.end}|{int(vref.keep_audio)}|'
        f'{src.stat().st_size}|{size[0]}x{size[1]}'.encode()).hexdigest()[:16]
    out = dest_dir / f'vref_{tag}.mp4'
    if not out.exists():
        tmp = out.with_name(out.name + '.part.mp4')
        crf = 20
        _encode(src, tmp, start=start, end=end, keep_audio=vref.keep_audio, size=size, crf=crf)
        while tmp.stat().st_size > VIDEO_REF_MAX_BYTES and crf < 34:
            crf += 4
            log(f'[videoref] 参考视频 {tmp.stat().st_size // 1048576}MB，超过 50MB 上限，'
                f'降低画质重新压缩（crf={crf}）')
            _encode(src, tmp, start=start, end=end, keep_audio=vref.keep_audio,
                    size=size, crf=crf)
        if tmp.stat().st_size > VIDEO_REF_MAX_BYTES:
            raise VideoRefError(
                f'参考视频压不到 50MB（crf={crf}）：{vref.asset}——'
                f'缩短窗口（VideoRef(start=…, end=…)）或先降分辨率落盘再挂')
        os.replace(tmp, out)                                # 原子落定（并发同参数不串料）
    fp = (f'{vref.asset}|{vref.start}|{vref.end}|{int(vref.keep_audio)}|'
          f'{sha_file(out)}')
    log(f'[videoref] 参考视频 {vref.asset} 已处理好'
        f'（{size[0]}x{size[1]}@{VIDEO_REF_FPS}fps，{end - start:.1f} 秒，'
        f'{"保留原音轨" if vref.keep_audio else "已剥音轨"}）')
    return out, fp


# ── Seedance 2.5 视频编辑的原片（方舟编辑模式口径，与 H3 Ref2VA 归一化分开） ──
EDIT_SRC_MIN_S = 4.0
EDIT_SRC_MAX_S = 30.0
EDIT_SRC_MIN_FPS = 24.0 - 0.05        # 23.976 也收
EDIT_SRC_MAX_FPS = 60.0
EDIT_SRC_MAX_BYTES = 200 * 1024 * 1024


def edit_frame_count(frames: int) -> int:
    """编辑模式时长对齐：帧数向下取到 8k+1（官方：输入 8k+1 帧 → 输出帧数与输入一致）。"""
    if frames < 9:
        raise VideoRefError(f'原片只有 {frames} 帧，太短，编辑模式至少要 4 秒')
    return (frames - 1) // 8 * 8 + 1


def check_edit_source(*, duration: float, fps: float, size_bytes: int) -> str | None:
    """编辑原片硬约束（时长/帧率/体积）；不满足返回给人看的原因，满足返回 None。"""
    if not EDIT_SRC_MIN_S - 0.05 <= duration <= EDIT_SRC_MAX_S + 0.05:
        return (f'原片 {duration:.2f} 秒，编辑模式要求 4–30 秒（20 秒内效果好）'
                '——先截一段再编辑')
    if not EDIT_SRC_MIN_FPS <= fps <= EDIT_SRC_MAX_FPS + 0.01:
        return f'原片帧率 {fps:.2f}，编辑模式要求 24–60 帧/秒——先转帧率再编辑'
    if size_bytes > EDIT_SRC_MAX_BYTES:
        return f'原片 {size_bytes // 1048576}MB，编辑模式上限 200MB——先压缩再编辑'
    return None


def materialize_edit_source(asset: str, *, repo_root: str | Path, keep_audio: bool = True,
                            dest_dir: Path | None = None, log=print) -> tuple[Path, dict]:
    """原片 → 编辑模式可直送的 mp4（幂等缓存）。

    与 H3 归一化不同：不改尺寸、不改帧率，只把帧数裁到 8k+1（输出帧数与输入一致），
    H.264 高码率重编码以保细节；音轨按 keep_audio 保留并裁到同长。返回 (文件, 信息)。"""
    repo_root = Path(repo_root)
    dest_dir = Path(dest_dir) if dest_dir is not None else cache_dir(repo_root, name='videoedit')
    dest_dir.mkdir(parents=True, exist_ok=True)
    src = resolve_asset(asset, repo_root=repo_root, dest_dir=dest_dir, log=log)
    mi = _probe_video(src)
    fps = float(mi.fps or 0.0)
    dur = float(mi.video_duration or mi.duration or 0.0)
    err = check_edit_source(duration=dur, fps=fps, size_bytes=src.stat().st_size)
    if err:
        raise VideoRefError(err)
    frames = int(mi.video_frames or round(dur * fps))
    keep = edit_frame_count(frames)
    if keep / fps < EDIT_SRC_MIN_S - 0.05:
        raise VideoRefError(f'原片对齐到 {keep} 帧后不足 4 秒——换一段更长的原片')
    tag = hashlib.md5(f'{asset}|{src.stat().st_size}|{keep}|{int(keep_audio)}'.encode()).hexdigest()[:16]
    out = dest_dir / f'vedit_{tag}.mp4'
    if not out.exists():
        tmp = out.with_name(out.name + '.part.mp4')
        cmd = [media.FFMPEG, '-y', '-v', 'error', '-i', str(src), '-map', '0:v:0',
               '-frames:v', str(keep), '-c:v', 'libx264', '-crf', '14', '-preset', 'slow',
               '-pix_fmt', 'yuv420p']
        if keep_audio and mi.has_audio:
            cmd += ['-map', '0:a:0', '-c:a', 'aac', '-b:a', '192k', '-t', f'{keep / fps:.4f}']
        else:
            cmd += ['-an']
        cmd += ['-movflags', '+faststart', str(tmp)]
        media.run(cmd)
        if tmp.stat().st_size > EDIT_SRC_MAX_BYTES:
            raise VideoRefError('原片重编码后超过 200MB——先降分辨率或截短再编辑')
        os.replace(tmp, out)
    info = {'frames_in': frames, 'frames': keep, 'fps': fps, 'seconds': round(keep / fps, 3),
            'width': mi.width, 'height': mi.height}
    log(f'[videoedit] 原片已处理：{mi.width}x{mi.height}@{fps:g}fps，{frames} 帧 → {keep} 帧'
        f'（{keep / fps:.2f} 秒，8 的倍数加 1，输出帧数与之一致）')
    return out, info


def summarize(vref: VideoRef) -> str:
    """一行摘要（日志/报错用）"""
    win = ''
    if vref.start is not None or vref.end is not None:
        win = f' [{vref.start or 0:g}~{vref.end if vref.end is not None else "尾"}]'
    return f'{vref.asset}{win}（{vref.role}）'


__all__ = ['edit_frame_count', 'check_edit_source', 'materialize_edit_source',
           'VideoRefError', 'cache_dir', 'snap_edge', 'snap_size', 'target_size', 'resolve_asset',
           'materialize', 'summarize', 'VIDEO_REF_FPS', 'VIDEO_REF_MAX_BYTES']
