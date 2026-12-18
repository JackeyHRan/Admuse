"""Native HTML input for the shared Chrome/ffmpeg render pipeline."""
from __future__ import annotations

import json
import math
import os
import time
from dataclasses import dataclass
from pathlib import Path

from .chrome import ChromeTab, RenderError, render_frames_stream
from ..observability import record_span


@dataclass(frozen=True)
class AudioClip:
    """页面声明的一段声音：DEMO.audio 的一项（时间都是秒）。"""
    src: str
    at: float = 0.0
    offset: float = 0.0        # JS 字段 from：从素材的第几秒开始取
    dur: float | None = None
    volume: float = 1.0
    fade_in: float = 0.0
    fade_out: float = 0.0
    loop: bool = False
    rate: float = 1.0
    align: str = 'start'


_CLIP_KEYS = {'src', 'at', 'from', 'dur', 'volume', 'fadeIn', 'fadeOut', 'loop', 'rate', 'align'}


def _parse_audio(value) -> tuple[AudioClip, ...]:
    if value is None:
        return ()
    if not isinstance(value, list):
        raise RenderError('页面声音清单 DEMO.audio 必须是数组，每项写成 {src, at, ...} → 按 '
                          'vk doc native-code-video 的「声音」一节改写')
    clips = []
    for i, item in enumerate(value, 1):
        where = f'DEMO.audio 第 {i} 段声音'
        if not isinstance(item, dict) or not isinstance(item.get('src'), str) or not item['src'].strip():
            raise RenderError(f'{where}缺少素材地址 src → 写本单相对路径、音效库返回的绝对路径或 BGM 的远程地址')
        unknown = sorted(set(item) - _CLIP_KEYS)
        if unknown:
            raise RenderError(f'{where}有不认识的字段 {"、".join(unknown)} → 可用字段：{"、".join(sorted(_CLIP_KEYS))}')

        def num(key, default, *, positive=False, allow_none=False):
            n = item.get(key, default)
            if n is None and allow_none:
                return None
            if isinstance(n, bool) or not isinstance(n, (int, float)) or not math.isfinite(n) \
                    or n < 0 or (positive and n == 0):
                rule = '正数' if positive else '0 或正数'
                raise RenderError(f'{where}的 {key} 必须是{rule}，现在是 {n!r} → 改成{rule}')
            return float(n)

        align = item.get('align', 'start')
        if align not in ('start', 'peak'):
            raise RenderError(f'{where}的 align 只能是 start（素材开头对齐 at）或 peak（最响的一下对齐 at）')
        loop = item.get('loop', False)
        if not isinstance(loop, bool):
            raise RenderError(f'{where}的 loop 只能是 true 或 false')
        dur = num('dur', None, positive=True, allow_none=True)
        if loop and dur is None:
            raise RenderError(f'{where}开了 loop 却没写 dur → 写上循环填满的时长（秒）')
        clips.append(AudioClip(item['src'].strip(), num('at', 0), num('from', 0), dur, num('volume', 1),
                               num('fadeIn', 0), num('fadeOut', 0), loop, num('rate', 1, positive=True),
                               align))
    return tuple(clips)


@dataclass(frozen=True)
class NativeSpec:
    width: int
    height: int
    fps: int
    duration: float
    audio: tuple[AudioClip, ...] = ()
    loudness: float | None = None

    @classmethod
    def from_metadata(cls, value):
        if not isinstance(value, dict):
            raise RenderError('HTML 页面没有声明画面规格 window.DEMO={width,height,fps,duration}'
                              ' → 在页面脚本里加上，写法见 vk doc native-code-video')
        for key in ('width', 'height', 'fps', 'duration'):
            n = value.get(key)
            if isinstance(n, bool) or not isinstance(n, (int, float)) or not math.isfinite(n) or n <= 0:
                raise RenderError(f'页面规格 DEMO.{key} 必须是正数，现在是 {n!r} → 改成正数')
        for key in ('width', 'height', 'fps'):
            if int(value[key]) != value[key]:
                raise RenderError(f'页面规格 DEMO.{key} 必须是整数 → 去掉小数部分')
        if value['width'] % 2 or value['height'] % 2:
            raise RenderError('页面规格 DEMO.width/height 必须是偶数，奇数宽高的视频无法编码 → 改成偶数')
        loudness = value.get('loudness')
        if loudness is not None and (isinstance(loudness, bool) or not isinstance(loudness, (int, float))
                                     or not -40 <= loudness < 0):
            raise RenderError(f'页面规格 DEMO.loudness 是成片响度（LUFS），应在 -40 到 0 之间，现在是 {loudness!r}'
                              f' → 改成如 -14，或删掉用默认值')
        return cls(int(value['width']), int(value['height']), int(value['fps']), float(value['duration']),
                   _parse_audio(value.get('audio')), None if loudness is None else float(loudness))

    @property
    def frames(self):
        return max(1, math.ceil(self.duration * self.fps - 1e-7))


@dataclass
class NativeDocument:
    job: str
    title: str
    slug: str = ''
    shots: tuple = ()
    source_path: Path | None = None


def is_bgm_id(src: str) -> bool:
    return src.startswith('bgm_') and '/' not in src and '.' not in src


def audio_source(src: str, page_dir: Path, repo_root: Path | None) -> str | None:
    """素材地址 → 可解码的本地路径或远程地址；BGM 编号查库换成登记的远程地址，查不到返回 None。"""
    if src.startswith(('http://', 'https://')):
        return src
    if src.startswith('asset://'):
        raise RenderError('asset:// 是托管平台的素材引用，本地渲染请改用音频文件路径或 URL。')
    if is_bgm_id(src):
        from ..lookup import resolve_bgm_id
        return resolve_bgm_id(src, repo_root) if repo_root else None
    path = Path(src)
    return str(path if path.is_absolute() else page_dir / path)


def missing_audio(spec: NativeSpec, page_dir: Path, repo_root: Path | None = None) -> list[str]:
    missing = []
    for clip in spec.audio:
        source = audio_source(clip.src, page_dir, repo_root)
        if source is None or (not source.startswith(('http://', 'https://')) and not Path(source).is_file()):
            missing.append(clip.src)
    return missing


def build_audio(spec: NativeSpec, page_dir: Path, work: Path, *, repo_root: Path | None = None,
                log=print) -> Path:
    """按 DEMO.audio 把 BGM/音效排到时间轴上、混音并做响度收口，返回与画面等长的 wav。"""
    import numpy as np
    from ..media import write_wav
    from ..model import AudioPlan
    from . import audio as A

    missing = missing_audio(spec, page_dir, repo_root)
    if missing:
        raise RenderError(f'页面声音清单 DEMO.audio 里有 {len(missing)} 个素材找不到：{"、".join(missing[:5])}'
                          f'（相对路径按页面所在目录解析，BGM 编号按 vk lookup bgm 的登记查）→ 改成存在的文件或已登记的编号')
    sr = A.SR
    n = int(round(spec.frames / spec.fps * sr))
    track = np.zeros((n, 2), dtype=np.float32)
    decoded: dict[str, np.ndarray] = {}
    placed = 0
    for i, clip in enumerate(spec.audio, 1):
        source = audio_source(clip.src, page_dir, repo_root)
        if source not in decoded:
            try:
                decoded[source] = A.decode_source(source)
            except Exception as error:  # noqa: BLE001 —— 下载/解码失败都按素材问题报
                raise RenderError(f'DEMO.audio 第 {i} 段声音 {clip.src} 读取失败：{error}'
                                  f' → 确认文件能正常播放、远程地址可访问') from error
        x = decoded[source][int(round(clip.offset * sr)):]
        if clip.rate != 1 and x.size:
            x = A._atempo(np.ascontiguousarray(x), clip.rate)
        if x.size == 0:
            raise RenderError(f'DEMO.audio 第 {i} 段声音 {clip.src} 从第 {clip.offset:g} 秒起没有内容 → 改小 from')
        if clip.dur is not None:
            need = int(round(clip.dur * sr))
            x = np.tile(x, (math.ceil(need / len(x)), 1))[:need] if clip.loop else x[:need]
        x = x * clip.volume
        start = int(round(clip.at * sr))
        if clip.align == 'peak':
            start -= int(np.argmax(np.abs(x).max(axis=1)))
        skip = max(0, -start)
        x = x[skip:min(len(x), n - start)] if start < n else x[:0]
        if x.size == 0:
            log(f'[audio] DEMO.audio 第 {i} 段声音 {clip.src} 落在成片时长之外，没有混进去')
            continue
        x = x.copy()
        for seconds, ramp in ((clip.fade_in, 1), (clip.fade_out, -1)):
            k = min(len(x), int(round(seconds * sr)))
            if k:
                curve = np.linspace(0, 1, k, dtype=np.float32)[:, None]
                if ramp > 0:
                    x[:k] *= curve
                else:
                    x[-k:] *= curve[::-1]
        lo = max(0, start)
        track[lo:lo + len(x)] += x
        placed += 1
    raw = work / 'mix_raw.wav'
    write_wav(raw, A.mix([track]), sr=sr)
    final = work / 'mix.wav'
    plan = AudioPlan()
    A.loudnorm(raw, final, i=plan.loudnorm_i if spec.loudness is None else spec.loudness,
               tp=plan.loudnorm_tp, lra=plan.loudnorm_lra, log=log)
    log(f'[audio] 已按页面声音清单混好 {placed} 段声音（共 {len(decoded)} 个素材），与画面等长')
    return final


def preview_frames(spec: NativeSpec, times: list[float] | None = None, sheet: int = 0) -> list[int]:
    if sheet:
        last = spec.frames - 1
        return sorted({round(i * last / (sheet - 1)) for i in range(sheet)}) if sheet > 1 else [0]
    frames = []
    for seconds in times or [0.0]:
        if not math.isfinite(seconds) or seconds < 0:
            raise RenderError('预览时间 --at 必须是 0 或正的秒数')
        frame = round(seconds * spec.fps)
        if frame >= spec.frames:
            raise RenderError(f'预览时间 {seconds:g} 秒超出页面时长 {spec.duration:g} 秒 → 改小 --at')
        frames.append(frame)
    return frames


def _contact_sheet(shots: list[tuple[int, bytes]], spec: NativeSpec, out: Path) -> None:
    import io
    from PIL import Image, ImageDraw, ImageFont
    landscape = spec.width >= spec.height
    tile_w = 480 if landscape else 270
    tile_h = round(tile_w * spec.height / spec.width)
    cols = min(len(shots), 4 if landscape else 6)
    rows = math.ceil(len(shots) / cols)
    sheet = Image.new('RGB', (cols * tile_w, rows * tile_h), '#202020')
    font = ImageFont.load_default(size=22)
    for i, (frame, data) in enumerate(shots):
        with Image.open(io.BytesIO(data)) as png:
            tile = png.convert('RGB').resize((tile_w, tile_h), Image.LANCZOS)
        draw = ImageDraw.Draw(tile)
        label = f'{frame / spec.fps:.2f}s'
        box = draw.textbbox((8, 6), label, font=font)
        draw.rectangle((box[0] - 4, box[1] - 3, box[2] + 4, box[3] + 3), fill='#000000')
        draw.text((8, 6), label, fill='#ffffff', font=font)
        sheet.paste(tile, ((i % cols) * tile_w, (i // cols) * tile_h))
    sheet.save(out)


def preview_html(path: Path, out: Path, times: list[float] | None = None, *, sheet: int = 0):
    """同一个 Chrome 里截一张或多张；多张时输出带时间标注的拼板。返回 (输出, 规格, 帧号)。"""
    if not path.is_file():
        raise RenderError(f'找不到页面文件 {path} → 检查路径')
    with ChromeTab(1280, 720) as chrome:
        chrome.open(path, contract='native')
        spec = chrome.native_spec
        frames = preview_frames(spec, times, sheet)
        out.parent.mkdir(parents=True, exist_ok=True)
        if len(frames) == 1 and not sheet:
            chrome.shoot(frames[0], out)
        else:
            _contact_sheet([(f, chrome.shoot_bytes(f)) for f in frames], spec, out)
    return out, spec, frames


def _check_pure(chrome: ChromeTab, spec: NativeSpec, first: bytes) -> None:
    """帧交错分给多个 Chrome，renderAt 依赖上一帧就会逐帧闪：跳走再回来重画第 0 帧比对。"""
    import io
    import numpy as np
    from PIL import Image
    away = spec.frames // 2
    chrome.shoot_bytes(away)
    again = chrome.shoot_bytes(0)
    if again == first:
        return
    a, b = (np.asarray(Image.open(io.BytesIO(d)).convert('RGBA'), dtype=np.int16) for d in (first, again))
    changed = float((np.abs(a - b).max(axis=2) > 16).mean())
    if changed > 0.002:
        raise RenderError(
            f'页面不是「同一个 t 同一画面」：先画第 0 帧、跳到第 {away / spec.fps:g} 秒再回来重画第 0 帧，'
            f'有 {changed:.1%} 的像素变了。导出时多个 Chrome 交错画各帧，这样的页面成片会跳帧、闪烁，已停止'
            f' → 让 renderAt(t) 只由 t 算出画面：不在 renderAt 里累加位置/角度/计数，'
            f'不用 Date.now、performance.now、THREE.Clock 或 requestAnimationFrame 循环，粒子等模拟按 t 从头算')


def default_workers() -> int:
    """按容器配额算并发（宿主核数不等于可用核数，见 render/limits.py 的实测表）。"""
    from .limits import default_workers as budget_workers
    return budget_workers()


def render_html(path: Path, *, work: Path, out: Path, document: NativeDocument,
                audio: Path | None = None, workers: int | None = None, keep_frames=False,
                repo_root: Path | None = None, log=print, stream_format: str = 'png'):
    import threading
    from ..media import FFMPEG, probe, run, safe_output
    from ..pipeline.render import RenderResult
    from .video import composite_fused

    if workers is not None and workers < 1:
        raise RenderError('--workers 至少为 1')
    from .limits import resolve_workers
    workers = resolve_workers(workers)
    if audio is not None and not audio.is_file():
        raise RenderError(f'指定的音轨文件不存在：{audio}（网页里播放的声音不会被录进成片，'
                          f'声音只能用独立音轨提供）→ 改成存在的音频文件路径')
    work.mkdir(parents=True, exist_ok=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    started_at = time.time()
    if stream_format not in ('png', 'raw_rgba'):
        raise RenderError(f'未知图形流格式：{stream_format}（可用 png / raw_rgba）')
    # color_type=None：首帧原样探规格与页面健康，不凭首帧不透明丢弃后续 alpha
    with ChromeTab(1280, 720, color_type=None) as chrome:
        chrome.open(path, contract='native')
        spec = chrome.native_spec
        title = chrome.eval('document.title')
        if title:
            document.title = title
        # 编码前暴露初始化/首帧错误；不以首帧颜色类型决定整条流，避免丢弃后续 alpha。
        first = chrome.shoot_bytes(0)
        if spec.frames > 2:
            _check_pure(chrome, spec, first)
    record_span(work, '初始化网页与首帧', 'render', started_at, time.time())
    if spec.audio:
        if audio is not None:
            raise RenderError('页面已声明声音清单 DEMO.audio，又传了 --audio 整轨，只能二选一'
                              ' → 去掉 --audio，或删掉页面里的 DEMO.audio')
        mixed_at = time.time()
        audio = build_audio(spec, path.parent, work, repo_root=repo_root, log=log)
        record_span(work, '页面声音混音', 'render', mixed_at, time.time())
    usage = {}
    tl = {'job': document.job, 'input': str(path), 'input_type': 'html',
          'width': spec.width, 'height': spec.height, 'fps': spec.fps,
          'total_frames': spec.frames, 'total_seconds': spec.frames/spec.fps,
          'shots': [], 'subs': [], 'events': [], 'bgm': [], 'sfx': []}
    (work / 'timeline.json').write_text(json.dumps(tl, ensure_ascii=False, indent=1))
    log(f'[native] 渲染 HTML 页面：{spec.width}×{spec.height}，{spec.fps} 帧/秒，'
        f'共 {spec.frames} 帧（{spec.frames / spec.fps:.1f} 秒）')

    cancel = threading.Event()

    def feed(fd):
        return render_frames_stream(path, fd, width=spec.width, height=spec.height,
                                    total_frames=spec.frames, workers=workers, contract='native',
                                    color_type=None, media_usage=usage, stream_format=stream_format,
                                    cancel_event=cancel,
                                    frames_dir=work / 'frames' if keep_frames else None, log=log)

    # Validate a temporary product before replacing an existing delivered movie.
    with safe_output(out) as staged:
        render_started = time.time()
        composite_fused(None, audio, staged, fps=spec.fps, total_frames=spec.frames,
                        size=(spec.width, spec.height), feed=feed, log=log,
                        stream_format=stream_format, cancel_event=cancel)
        record_span(work, '网页逐帧渲染与编码', 'render', render_started, time.time())
        checked_at = time.time()
        info = probe(staged)
        if (info.video_frames != spec.frames or (info.width, info.height) != (spec.width, spec.height)
                or abs(info.fps-spec.fps) > 1e-6):
            raise RenderError(f'成片与页面规格 DEMO 不符：实际 {info.video_frames} 帧、{info.width}×{info.height}，'
                              f'应为 {spec.frames} 帧、{spec.width}×{spec.height}，已停止，原有成片不受影响'
                              f' → 这是工具内部问题，请把此报错转给开发排查')
        if audio and abs(info.audio_duration - spec.frames/spec.fps) > 1/spec.fps:
            raise RenderError(f'声音和画面不等长：音轨 {info.audio_duration:.2f} 秒，画面 {spec.frames/spec.fps:.2f} 秒'
                              f' → 换一条与页面时长 DEMO.duration 等长的音轨')
        run([FFMPEG, '-v', 'error', '-xerror', '-i', str(staged), '-f', 'null', '-'])
    from ..timeline.provenance import native_layers
    tl['visual_layers'] = native_layers(usage, spec.frames)
    (work / 'timeline.json').write_text(json.dumps(tl, ensure_ascii=False, indent=1))
    record_span(work, '网页成片验收', 'render', checked_at, time.time())
    finished = time.time()
    record_span(work, '渲染完成', 'milestone', finished, finished)
    return RenderResult(out, spec.frames, spec.frames/spec.fps,
                        stages={'渲染网页': f'用时 {time.monotonic()-start:.1f} 秒，成片已通过完整解码检查'}, work=work)
