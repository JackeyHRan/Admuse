"""videokit.media —— ffmpeg/ffprobe 薄封装"""
from __future__ import annotations

import hashlib
import json
import re
import os
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from .process import child_env, ffmpeg_args

FFMPEG = os.environ.get('VK_FFMPEG', 'ffmpeg')
FFPROBE = os.environ.get('VK_FFPROBE', 'ffprobe')


def _cfr_flag() -> list[str]:
    """恒定帧率开关：ffmpeg>=5 用 -fps_mode cfr，4.x 只有 -vsync cfr（本机是 4.4）。"""
    try:
        h = subprocess.run([FFMPEG, '-hide_banner', '-h', 'full'], capture_output=True, text=True, errors='replace',
                           env=child_env()).stdout
        return ['-fps_mode', 'cfr'] if '-fps_mode' in h else ['-vsync', 'cfr']
    except Exception:
        return ['-vsync', 'cfr']


CFR: list[str] = _cfr_flag()


class MediaError(RuntimeError):
    pass


def run(cmd: list[str], *, check: bool = True, capture: bool = True,
        timeout: float | None = None, threads: int | None = None) -> subprocess.CompletedProcess:
    command = [str(c) for c in cmd]
    if command[0] == FFMPEG:
        command = [command[0], *ffmpeg_args(command[1:], threads=threads)]
    p = subprocess.run(command, capture_output=capture, text=True,
                       errors='replace', env=child_env(), timeout=timeout)
    if check and p.returncode != 0:
        tail = (p.stderr or '')[-2500:]
        raise MediaError(f'{Path(str(cmd[0])).name} 处理失败（退出码 {p.returncode}）：'
                         f'{" ".join(str(c) for c in cmd[1:12])} …\n{tail}')
    return p


@dataclass(frozen=True)
class MediaInfo:
    path: str
    has_video: bool
    has_audio: bool
    width: int = 0
    height: int = 0
    fps: float = 0.0
    video_frames: int = 0
    video_duration: float = 0.0
    audio_duration: float = 0.0
    sample_rate: int = 0
    channels: int = 0
    sample_aspect_ratio: float = 1.0

    @property
    def duration(self) -> float:
        return max(self.video_duration, self.audio_duration)

    @property
    def av_skew(self) -> float:
        """音轨比视频轨长多少秒（正=音频长）。音画不齐是音画不同步的源头之一。"""
        if not (self.has_video and self.has_audio):
            return 0.0
        return self.audio_duration - self.video_duration


def _stream_sar(stream) -> float:
    try:
        num, den = str((stream or {}).get('sample_aspect_ratio', '1:1')).split(':')
        return float(num) / float(den) if float(den) else 1.0
    except (TypeError, ValueError):
        return 1.0


def probe_url(url: str, *, timeout: float = 30.0) -> MediaInfo:
    """远程素材只读探规格：ffprobe 直接读 URL（靠 Range 只取目录），不下载整片。

    选在投素材（看画幅是不是 9:16）用它，别为了看规格把整片 down 下来。"""
    target = url
    p = run([FFPROBE, '-v', 'error', '-show_streams', '-show_format', '-of', 'json', target],
            timeout=timeout)
    d = json.loads(p.stdout)
    v = next((s for s in d['streams'] if s['codec_type'] == 'video'), None)
    a = next((s for s in d['streams'] if s['codec_type'] == 'audio'), None)
    fps = 0.0
    if v and v.get('r_frame_rate', '0/0') != '0/0':
        num, den = v['r_frame_rate'].split('/')
        fps = float(num) / float(den) if float(den) else 0.0
    dur = float((d.get('format') or {}).get('duration') or (v or {}).get('duration') or 0)
    return MediaInfo(
        path=url, has_video=v is not None, has_audio=a is not None,
        width=int(v.get('width') or 0) if v else 0,
        height=int(v.get('height') or 0) if v else 0,
        fps=fps, video_frames=int(round(dur * fps)) if fps and dur else 0,
        video_duration=dur,
        audio_duration=float(a.get('duration') or 0) if a else 0.0,
        sample_rate=int(a.get('sample_rate') or 0) if a else 0,
        channels=int(a.get('channels') or 0) if a else 0,
    )


def fetch_url_audio_track(url: str, dest_dir: str | Path, *, start: float | None = None,
                         end: float | None = None, timeout: int = 600,
                         log=print) -> Path:
    """远程视频 → 只抽音轨的 16k 单声道 mp3（幂等）。

    ASR/逐字稿只需要声音：ffmpeg 直接从 URL 抽音频，不落视频原片、不转视频归一化
    （远程视频动辄几十 MB，归一化重编码纯白花）。
    输出 16k 单声道 mp3 正好是 ASR 想要的格式，识别前不再转一次。"""
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    key = url + (f'#{start:g}-{end:g}' if start is not None or end is not None else '')
    dest = dest_dir / f'aud_{hashlib.md5(key.encode("utf-8")).hexdigest()[:16]}.mp3'
    if dest.exists():
        return dest
    target = url
    log(f'[fetch] 只抽音频（不下载整片）…{url.split("?")[0][-60:]}')
    cmd = [FFMPEG, '-y', '-v', 'error']
    if start:
        cmd += ['-ss', f'{float(start):g}']
    cmd += ['-i', target]
    if end is not None:
        cmd += ['-t', f'{max(0.0, float(end) - float(start or 0)):g}']
    tmp = dest.with_name(dest.name + f'.{os.getpid()}.part.mp3')
    cmd += ['-vn', '-ac', '1', '-ar', '16000', '-c:a', 'libmp3lame', '-b:a', '64k', str(tmp)]
    p = run(cmd, check=False, timeout=timeout)
    if p.returncode != 0 or not tmp.exists():
        tmp.unlink(missing_ok=True)
        raise MediaError(f'从远程素材抽音频失败（ffmpeg 退出码 {p.returncode}）：'
                         f'{(p.stderr or "")[-400:]}')
    os.replace(tmp, dest)
    return dest


_PROBE_CACHE = ContextVar('videokit_media_probe', default=None)


@contextmanager
def probe_scope():
    """一次编译/渲染内复用媒体探测；每次仍 stat，替换文件立即失效。"""
    if _PROBE_CACHE.get() is not None:
        yield
        return
    token = _PROBE_CACHE.set({})
    try:
        yield
    finally:
        _PROBE_CACHE.reset(token)


def probe(path: str | Path) -> MediaInfo:
    p = Path(path)
    try:
        st = p.stat()
    except FileNotFoundError:
        raise MediaError(f'媒体文件不存在：{p}') from None
    key = (str(p.absolute()), st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    cache = _PROBE_CACHE.get()
    if cache is not None and key in cache:
        return cache[key]
    out = run([FFPROBE, '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(p)]).stdout
    d = json.loads(out)
    v = next((s for s in d['streams'] if s['codec_type'] == 'video'), None)
    a = next((s for s in d['streams'] if s['codec_type'] == 'audio'), None)
    fps = 0.0
    if v and v.get('r_frame_rate', '0/0') != '0/0':
        num, den = v['r_frame_rate'].split('/')
        fps = float(num) / float(den) if float(den) else 0.0
    vdur = float(v.get('duration') or 0) if v else 0.0
    nbf = int(v.get('nb_frames') or 0) if v else 0
    if v and not nbf and fps and vdur:
        nbf = int(round(vdur * fps))
    info = MediaInfo(
        path=str(p), has_video=v is not None, has_audio=a is not None,
        width=int(v.get('width') or 0) if v else 0,
        height=int(v.get('height') or 0) if v else 0,
        fps=fps, video_frames=nbf, video_duration=vdur,
        audio_duration=float(a.get('duration') or 0) if a else 0.0,
        sample_rate=int(a.get('sample_rate') or 0) if a else 0,
        channels=int(a.get('channels') or 0) if a else 0,
        sample_aspect_ratio=_stream_sar(v),
    )
    if cache is not None:
        if len(cache) >= 512:
            cache.pop(next(iter(cache)))
        cache[key] = info
    return info


def is_still(path: str | Path) -> bool:
    """板式镜头判据：素材是静态图（视频流 1 帧或图片编解码）。"""
    mi = probe(path)
    if mi.video_frames <= 1:
        return True
    return False


def frames_of(path: str | Path, fps: int) -> int:
    """实测整数帧数（时间轴的唯一真源）。"""
    mi = probe(path)
    if mi.video_frames:
        return mi.video_frames
    return int(round(mi.duration * fps))


@probe_scope()
def normalize_clip(src: str | Path, dest_dir: str | Path, *, fps: int,
                   size: tuple[int, int] | None = None, log=print) -> Path:
    """按帧率重采样；不指定画幅时仅补齐偶数尺寸，音频分析仍使用原片。"""
    from .render.cache import artifact_lock, source_key
    src = Path(src).resolve()
    mi = probe(src)
    if not mi.has_video or mi.video_frames <= 1 or not mi.fps:
        return src
    W, H = size or (mi.width + mi.width % 2, mi.height + mi.height % 2)
    if abs(mi.fps - fps) <= 0.01 and (mi.width, mi.height) == (W, H):
        return src
    identity = source_key(src)
    key = {'version': 2, 'source': identity, 'fps': fps, 'size': [W, H]}
    tag = hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()[:24]
    dest = Path(dest_dir) / f'{src.stem}.{tag}.mp4'

    def valid(path: Path) -> bool:
        got = probe(path)
        return ((got.width, got.height) == (W, H) and abs(got.fps - fps) <= 0.01
                and abs(got.sample_aspect_ratio - 1.0) <= 1e-6
                and (not mi.has_audio or got.has_audio)
                and abs(got.video_duration - mi.video_duration) <= 0.1)

    with artifact_lock(dest.with_suffix('.lock')):
        if dest.is_file():
            try:
                if valid(dest):
                    return dest
            except MediaError:
                pass
            dest.unlink()
        vf = [f'fps={fps}:start_time=0']
        if (mi.width, mi.height) != (W, H):
            vf += [f'scale={W}:{H}:force_original_aspect_ratio=increase', f'crop={W}:{H}']
        vf += ['setsar=1', 'setpts=PTS-STARTPTS']
        with safe_output(dest) as tmp:
            def encode(audio_args: list[str]) -> None:
                run([FFMPEG, '-y', '-v', 'error', '-i', str(src), '-map', '0:v:0', *audio_args,
                     '-vf', ','.join(vf), *CFR, '-r', str(fps),
                     '-c:v', 'libx264', '-crf', '16', '-preset', 'veryfast', '-pix_fmt', 'yuv420p',
                     '-movflags', '+faststart', str(tmp)])
            try:
                encode(['-map', '0:a:0', '-c:a', 'copy'] if mi.has_audio else ['-an'])
            except MediaError:
                if not mi.has_audio:
                    raise
                encode(['-map', '0:a:0', '-c:a', 'aac', '-b:a', '192k'])
            if source_key(src) != identity or not valid(tmp):
                raise MediaError(f'镜头素材 {src.name} 在处理期间发生变化，或帧率、尺寸、时长不符，'
                                 '已停止，请等待原素材稳定后重试。')
    log(f'[素材] {src.name} 已按 {fps}fps 对齐，画幅为 {W}×{H}（原 {mi.fps:g}fps {mi.width}×{mi.height}）。')
    return dest


def ff(args: list[str], *, check: bool = True) -> subprocess.CompletedProcess:
    """跑 ffmpeg（自动补 -y -v error 与可执行路径）。调用方只写业务参数。"""
    return run([FFMPEG, '-y', '-v', 'error', *args], check=check)


def stream_duration(path: str | Path, stream: str) -> float | None:
    """单流时长（stream='v'/'a'）"""
    p = run([FFPROBE, '-v', 'error', '-select_streams', f'{stream}:0',
             '-show_entries', 'stream=duration', '-of', 'csv=p=0', str(path)], check=False)
    try:
        return float((p.stdout or '').strip().splitlines()[0])
    except (ValueError, IndexError):
        return None


def silences(path: str | Path, *, noise_db: int = -38, min_dur: float = 0.15) -> list[tuple[float, float]]:
    """静音区间（用于剪气口 / 判段尾长静音）。"""
    import re
    p = run([FFMPEG, '-v', 'info', '-i', str(path), '-vn',
             '-af', f'silencedetect=n={noise_db}dB:d={min_dur}', '-f', 'null', '-'], check=False)
    err = p.stderr or ''
    starts = [float(x) for x in re.findall(r'silence_start: ([-\d.]+)', err)]
    ends = [float(x) for x in re.findall(r'silence_end: ([-\d.]+)', err)]
    dur = probe(path).duration
    if len(starts) > len(ends):
        ends.append(dur)
    return [(max(0.0, s), min(dur, e)) for s, e in zip(starts, ends) if e > s]


def scene_cut_times(path: str | Path, *, thr: float = 0.3) -> list[float]:
    """机内切点（源秒）：ffmpeg scene 滤镜，分数 > thr 的帧 = 切镜（硬切/大光变）"""
    import re
    p = run([FFMPEG, '-v', 'info', '-i', str(path), '-an',
             '-vf', f"select='gt(scene,{thr})',showinfo", '-f', 'null', '-'], check=False)
    return [float(m) for m in re.findall(r'pts_time:(\d+(?:\.\d+)?)', p.stderr or '')]


def local_scene_cuts(path: str | Path, lo: float, hi: float, *, thr: float = 0.3,
                     warmup: float = 0.15) -> list[float]:
    """局部分镜检测：只解码 [lo, hi] 窗口（input seek，不跑全片），返回窗内切点（绝对源秒）"""
    import re
    lo, hi = float(lo), float(hi)
    seek = max(0.0, lo - warmup)
    p = run([FFMPEG, '-v', 'info', '-ss', f'{seek:.6f}', '-i', str(path),
             '-t', f'{max(0.0, hi - seek) + 0.25:.6f}', '-an',
             '-vf', f"select='gt(scene,{thr})',showinfo", '-f', 'null', '-'], check=False)
    out: set[float] = set()
    for m in re.finditer(r'pts_time:(\d+(?:\.\d+)?)', p.stderr or ''):
        t = seek + float(m.group(1))          # input seek 后 pts_time 相对 seek 点（实测偏移精确）
        if lo <= t <= hi:
            out.add(round(t, 6))
    return sorted(out)


def decode_f32(path: str | Path | BinaryIO, *, sr: int = 48000, channels: int = 2,
               start: float | None = None, duration: float | None = None,
               threads: int | None = None):
    """解码为 float32 numpy 数组 (n, channels)"""
    import numpy as np
    stream = path if hasattr(path, 'fileno') else None
    source = 'pipe:0' if stream is not None else str(path)
    cmd = [FFMPEG, '-v', 'error']
    if start:
        cmd += ['-ss', f'{start:.6f}']
    cmd += ['-i', source]
    if duration:
        cmd += ['-t', f'{duration:.6f}']
    cmd += ['-ac', str(channels), '-ar', str(sr), '-f', 'f32le', '-']
    p = subprocess.run([cmd[0], *ffmpeg_args(cmd[1:], threads=threads)], capture_output=True,
                       stdin=stream, env=child_env())
    if p.returncode != 0:
        raise MediaError(f'音频解码失败：{source}（文件可能损坏或格式不支持）：{(p.stderr or b"").decode()[-800:]}')
    arr = np.frombuffer(p.stdout, dtype='<f4')
    if channels > 1:
        arr = arr.reshape(-1, channels)
    return arr.copy()


def write_wav(path: str | Path, data, sr: int = 48000) -> None:
    """f32 numpy → 16bit wav"""
    import numpy as np
    data = np.clip(np.asarray(data, dtype='<f4'), -1.0, 1.0)
    with safe_output(path, suffix='.wav') as tmp:
        ch = data.shape[1] if data.ndim > 1 else 1
        args = ['-y', '-v', 'error', '-f', 'f32le', '-ar', str(sr),
                '-ac', str(ch), '-i', 'pipe:0', '-c:a', 'pcm_s16le', str(tmp)]
        p = subprocess.run([FFMPEG, *ffmpeg_args(args)], input=data.tobytes(),
                           capture_output=True, env=child_env())
        if p.returncode != 0:
            raise MediaError(f'写音频文件失败：{(p.stderr or b"").decode()[-800:]}')


class safe_output:
    """同目录临时名 + 体积闸门 + 原子改名。

    不能直接写目标名：ffmpeg 半途失败会留下半截文件，被当成产物继续往下走。
    """

    def __init__(self, dst: str | Path, *, suffix: str | None = None, min_bytes: int = 1024,
                 max_bytes: int = 50 * 1024 ** 3):
        self.dst = Path(dst)
        self.suffix = suffix if suffix is not None else self.dst.suffix
        self.min_bytes, self.max_bytes = min_bytes, max_bytes
        self.dst.parent.mkdir(parents=True, exist_ok=True)
        fd, name = tempfile.mkstemp(dir=self.dst.parent, prefix=f'.{self.dst.name}.',
                                    suffix=self.suffix)
        os.close(fd)
        os.unlink(name)          # 让 ffmpeg 按后缀自己创建，空文件会被当成产物
        self.tmp = Path(name)

    def __enter__(self) -> Path:
        return self.tmp

    def __exit__(self, exc_type, exc, tb) -> bool:
        try:
            if exc_type is not None:
                return False
            if not self.tmp.exists():
                raise MediaError(f'没有生成输出文件：{self.dst}')
            sz = self.tmp.stat().st_size
            if sz < self.min_bytes:
                raise MediaError(f'输出文件只有 {sz} 字节，判定为损坏：{self.dst}')
            if sz > self.max_bytes:
                raise MediaError(f'输出文件异常大（{sz/1024**3:.1f} GB，超过上限），判定为损坏：{self.dst}')
            self.dst.parent.mkdir(parents=True, exist_ok=True)
            os.replace(self.tmp, self.dst)
            return False
        finally:
            if self.tmp.exists():
                try:
                    self.tmp.unlink()
                except OSError:
                    pass


def require_writable(dst: str | Path, label: str = '输出路径') -> Path:
    """落盘前预检目标可写，返回解析后的路径。

    渲染要跑几分钟到几十分钟，输出落在只读盘（Studio 沙箱里仓库根是 ro-bind，
    只有工单目录与 session work 可写）会在成片拷回时才炸，白跑一趟。
    """
    dst = Path(dst)
    parent = dst.parent
    try:
        parent.mkdir(parents=True, exist_ok=True)
        fd, probe = tempfile.mkstemp(dir=str(parent), prefix='.vk-wtest-')
        os.close(fd)
        os.unlink(probe)
    except OSError as exc:
        raise MediaError(
            f'{label}不可写：{dst}（{exc.strerror or exc}）'
            f' → 成片请输出到工单目录（production/jobs/<工单号>/）或会话工作目录') from exc
    return dst


def _ext_from_url(url: str) -> str:
    """URL 路径里的扩展名（'.mp4'）；没有就返回空串。"""
    base = url.split('?')[0].split('#')[0].rsplit('/', 1)[-1]
    m = re.search(r'\.([A-Za-z0-9]{2,5})$', base)
    return ('.' + m.group(1).lower()) if m else ''


def _download_unique(url: str, src: Path, *, timeout: int) -> None:
    """下载到临时文件再原子落定（并发同 URL 不能共用固定 .part 名：
    多线程同时 truncate/rename 会 FileNotFoundError 或串料）。"""
    from .providers.http import download
    fd, tmp_name = tempfile.mkstemp(dir=src.parent, prefix=src.name + '.', suffix='.part')
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        with download(url, stream=True, timeout=timeout) as r:
            r.raise_for_status()
            with open(tmp, 'wb') as f:
                for chunk in r.iter_content(chunk_size=1 << 20):
                    f.write(chunk)
        os.replace(tmp, src)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def fetch_url_audio(url: str, dest_dir: str | Path, *, timeout: int = 600, log=print) -> Path:
    """http(s) 音频参考 → 本地缓存（幂等，md5 命名原子落定）。

    用于歌曲/AudioRef 备料；BGM 渲染另走匿名临时解码，不使用此缓存。
    音频不走 fetch_url_source，避免视频归一化改变纯音频流。"""
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    tag = hashlib.md5(url.encode('utf-8')).hexdigest()[:16]
    src = dest_dir / f'src_{tag}{_ext_from_url(url) or ".mp3"}'
    if src.exists():
        return src
    log(f'[fetch] 下载远程音频 …{url.split("?")[0][-60:]}')
    _download_unique(url, src, timeout=timeout)
    return src


def fetch_url_video(url: str, dest_dir: str | Path, *, timeout: int = 600,
                    log=print) -> Path:
    """http(s) 视频素材 → 本地原片缓存（幂等，md5 命名原子落定）。

    只负责下载，不转码：参考视频的裁窗/吸尺寸/fps 归一化在 gen/videoref.py。"""
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    tag = hashlib.md5(url.encode('utf-8')).hexdigest()[:16]
    src = dest_dir / f'src_{tag}{_ext_from_url(url) or ".mp4"}'
    if src.exists():
        return src
    log(f'[fetch] 下载远程视频 …{url.split("?")[0][-60:]}')
    _download_unique(url, src, timeout=timeout)
    return src


def fetch_url_source(url: str, dest_dir: str | Path, *, fps: int | None = None,
                     size: tuple[int, int] | None = None, start: float | None = None,
                     end: float | None = None, timeout: int = 600, log=print) -> Path:
    """http(s) URL → 本地归一化片段（幂等）—— `Shot(source='http(s)://…')` 直引的物料化"""
    from .render.cache import artifact_lock
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    tag = hashlib.md5(url.encode('utf-8')).hexdigest()[:16]
    ext = _ext_from_url(url) or ".mp4"
    window = start is not None or end is not None
    s = max(0.0, float(start)) if start is not None else 0.0
    if window:
        e = f'{float(end):g}' if end is not None else 'full'
        dest = dest_dir / f'{tag}__{s:g}-{e}{ext}'
        full_name = f'{tag}__full{ext}'
    else:
        dest = dest_dir / f'{tag}__full{ext}'
        full_name = dest.name
    if fps is not None or size is not None:
        transform = hashlib.sha256(json.dumps([fps, size]).encode()).hexdigest()[:12]
        dest = dest.with_name(f'{dest.stem}.{transform}{ext}')
    with artifact_lock(dest_dir / f'{tag}.download.lock'):
        if dest.is_file():
            try:
                if probe(dest).has_video:
                    return dest
            except MediaError:
                pass
            dest.unlink()
        if not window and fps is None and size is None:
            log('[fetch] 下载并复用远程原片，不提前缩放或重新编码音视频。')
            _download_unique(url, dest, timeout=timeout)
            if not probe(dest).has_video:
                dest.unlink(missing_ok=True)
                raise MediaError('远程素材不是有效的视频或图片，请检查素材链接。')
            return dest
        full = dest_dir / full_name
        if full.is_file():
            try:
                if not probe(full).has_video:
                    full.unlink()
            except MediaError:
                full.unlink()
        log('[fetch] 按指定截取窗口下载远程素材，画幅处理留给渲染剪辑。')
        with safe_output(dest) as tmp:
            P.fetch_clip(url, tmp, start=s if window else 0.0,
                         end=float(end) if window and end is not None else None,
                         fps=fps, size=f'{size[0]}x{size[1]}' if size else None,
                         timeout=timeout, snap='both' if window else 'none', log=log,
                         full_name=full_name)
            if not probe(tmp).has_video:
                raise MediaError('远程素材截取没有得到有效视频，未替换已有素材，请检查素材链接。')
        return dest


def to_cfr(src: str | Path, dst: str | Path, fps: int, *, size: tuple[int, int] | None = None) -> None:
    """转成目标 fps 的 CFR（混合帧率 concat = 时间戳膨胀，逐段先转 CFR）"""
    vf = [f'fps={fps}']
    if size:
        vf.append(f'scale={size[0]}:{size[1]}:force_original_aspect_ratio=increase')
        vf.append(f'crop={size[0]}:{size[1]}')
    with safe_output(dst) as tmp:
        run([FFMPEG, '-y', '-v', 'error', '-i', str(src), '-vf', ','.join(vf),
             *CFR, '-r', str(fps), '-an',
             '-c:v', 'libx264', '-crf', '14', '-preset', 'veryfast', '-pix_fmt', 'yuv420p', str(tmp)])


def normalize_av(src: str | Path, dst: str | Path, fps: int) -> None:
    """音画归一：音轨 pad/截尾到视频长（pad==0 不许 apad）"""
    mi = probe(src)
    if not mi.has_audio:
        shutil.copy2(src, dst)
        return
    vdur = mi.video_duration or (mi.video_frames / fps)
    pad = vdur - mi.audio_duration
    af = f'apad=pad_dur={pad:.6f}' if pad > 0.001 else f'atrim=0:{vdur:.6f}'
    with safe_output(dst) as tmp:
        run([FFMPEG, '-y', '-v', 'error', '-i', str(src), '-af', af,
             '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', str(tmp)])


__all__ = ['MediaInfo', 'CFR', 'MediaError', 'probe', 'frames_of', 'silences', 'decode_f32',
           'fetch_url_source', 'fetch_url_audio', 'fetch_url_video', 'write_wav', 'safe_output',
           'to_cfr', 'normalize_av', 'run', 'ff',
           'stream_duration', 'FFMPEG', 'FFPROBE', 'require_writable']
