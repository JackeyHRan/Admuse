"""videokit.render.audio —— 采样级混音（numpy），音画同源"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ..media import FFMPEG, decode_f32, probe, run, safe_output, write_wav
from ..process import child_env, cpu_threads, ffmpeg_args

SR = 48000


def rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(x.astype(np.float64) ** 2) + 1e-14))


def dbfs(x: np.ndarray) -> float:
    return 20 * np.log10(max(rms(x), 1e-12))


@dataclass
class VoiceSlice:
    """一个 shot 的口播音频切片指令（与画面 ShotCut 同源）。"""
    shot: str
    src: str
    kept_runs: list[tuple[int, int]]     # 源**帧**区间（与画面完全相同）
    speed: float = 1.0
    out_frame_offset: int = 0            # 全片输出帧偏移（与画面完全相同）
    mute: bool = False


@dataclass
class SyncSlice:
    """一个镜头的**素材同期声**切片指令（与画面 ShotCut 同源）。

    与 VoiceSlice 的区别：不参与口播归一（那条会把环境声拉到人声响度）；
    这里按整条轨道统一电平，镜头之间保持原始响度关系。
    """
    shot: str
    src: str
    kept_runs: list[tuple[int, int]]     # 源**帧**区间（与画面完全相同）
    speed: float = 1.0
    out_frame_offset: int = 0            # 全片输出帧偏移（与画面完全相同）


@dataclass
class BeatClip:
    """一句配音的落点（外部 wav → 指定输出帧）"""
    beat_id: str
    file: str
    start_frame: int                     # 全片输出帧
    gain: float = 1.0
    shot: str = ''
    speed: float = 1.0                   # >1 = 音频等比压缩（装不下窗口时，atempo 保音高）


@dataclass
class SfxCue:
    id: str
    file: str
    target_frame: int          # 峰值应落在的输出帧
    gain: float = 0.5
    align: str = 'peak'


@dataclass
class BgmSpan:
    file: str
    start_frame: int
    end_frame: int
    level_dbfs: float = -32.0
    loop: bool = True
    crossfade: float = 0.6
    fade_in: float = 0.0     # 渐强时长（线性）；0=自动（段头不在片头时渐入 2×crossfade）
    fade_out: float = 0.0    # 渐弱时长（线性）；0=自动（段尾在片尾时渐弱 1.5s）


@dataclass
class DuckSpan:
    start_frame: int
    end_frame: int
    db: float = -3.0
    attack: float = 0.12
    release: float = 0.30


@dataclass
class AmbSpan:
    file: str
    start_frame: int
    end_frame: int
    gain: float = 0.5


_decode_cache: dict = {}
_decode_lock = threading.Lock()


def decode_f32_cached(path: str | Path, *, sr: int = SR, channels: int = 2,
                      threads: int | None = None) -> np.ndarray:
    """decode_f32 + 进程内缓存（键含 mtime/size，文件重生成自动失效）"""
    st = os.stat(path)
    key = (str(path), st.st_mtime_ns, st.st_size, sr, channels)
    with _decode_lock:
        hit = _decode_cache.get(key)
    if hit is not None:
        return hit
    arr = decode_f32(path, sr=sr, channels=channels, threads=threads)
    with _decode_lock:
        _decode_cache[key] = arr
    return arr


def _decode_many(paths, *, sr: int = SR, channels: int = 2, jobs: int = 8,
                 lenient: bool = False) -> dict:
    """并行解码一组文件（去重），返回 {path: 数组}"""
    uniq = sorted(set(str(p) for p in paths))
    if not uniq:
        return {}

    nj = max(1, min(jobs, len(uniq), cpu_threads()))
    decode_threads = None if nj == 1 else 1

    def _one(p):
        try:
            return p, decode_f32_cached(p, sr=sr, channels=channels, threads=decode_threads)
        except Exception:      # noqa: BLE001 —— MediaError/文件缺失，按 lenient 语义走
            if lenient:
                return p, np.zeros((0, channels), np.float32)
            raise

    if nj == 1:
        return dict(_one(p) for p in uniq)
    with ThreadPoolExecutor(max_workers=nj) as ex:
        return dict(ex.map(_one, uniq))


def peak_offset(file: str, *, sr: int = SR) -> tuple[float, float]:
    """(峰值时间, 总时长)。音效对位用（峰值前置）。"""
    x = decode_f32(file, sr=sr, channels=1)
    if x.size == 0:
        return (0.0, 0.0)
    return (float(np.argmax(np.abs(x))) / sr, x.size / sr)


def voice_gain(rms_value: float, *, target_dbfs: float, cap: float) -> float:
    """口播轨整体增益：把人声 RMS 拉到 target_dbfs，乘 boost 封顶 cap。

    单独抽出来是为了能直接测「默认口径就够了」：默认目标已经是拉满值，
    不需要 Agent 或人手动去推电平。
    """
    if rms_value <= 1e-9:
        return 1.0
    return min(cap, 10 ** (target_dbfs / 20) / rms_value)


def _voice_level(seg: np.ndarray) -> float:
    """用出声窗口测电平，静音留白不参与；相对门限兼容偏轻的配音。"""
    if not seg.size:
        return 0.0
    block = int(0.02 * SR)
    energy = np.mean(seg.astype(np.float64) ** 2, axis=1)
    padded = np.pad(energy, (0, (-len(energy)) % block))
    levels = np.sqrt(padded.reshape(-1, block).mean(axis=1))
    floor = max(0.001, float(levels.max()) * 10 ** (-35 / 20))
    active = np.repeat(levels > floor, block)[:len(seg)]
    return rms(seg[active]) if np.any(active) else 0.0


def build_voice(slices: list[VoiceSlice], *, total_frames: int, fps: int,
                target_dbfs: float = -10.0, gain_cap: float = 4.0,
                beats: list['BeatClip'] | None = None,
                log=print) -> tuple[np.ndarray, float]:
    """口播轨：原声切片（VoiceSlice）+ 配音句（BeatClip）叠在同一条轨上"""
    n = int(round(total_frames / fps * SR))
    track = np.zeros((n, 2), dtype=np.float32)
    live = [sl for sl in slices if not sl.mute]
    fulls = _decode_many([sl.src for sl in live], sr=SR, channels=2, lenient=True)
    has_audio = {p: arr.size > 0 for p, arr in fulls.items()}

    def place(seg: np.ndarray, off: int, label: str, gain: float = 1.0) -> None:
        end = min(n, off + len(seg))
        if end <= off:
            return
        seg = seg[:end - off]
        level = _voice_level(seg)
        g = voice_gain(level, target_dbfs=target_dbfs, cap=gain_cap)
        track[off:end] += seg * (g * gain)
        if level:
            log(f'[voice] {label} 已按出声区间均衡到 {20 * np.log10(level * g):.1f} dBFS'
                f'，音量调整 {g:.2f} 倍')

    for sl in live:
        if not has_audio.get(sl.src, False):
            log(f'[voice] 镜头 {sl.shot} 的素材没有声音，这段口播轨留空')
            continue
        full = fulls[sl.src]
        pieces = []
        for a, b in sl.kept_runs:
            # 帧区间 → 采样区间（同一个整数帧派生，与画面严格同源）
            i0 = int(round(a / fps * SR))
            i1 = int(round(b / fps * SR))
            pieces.append(full[i0:i1])
        seg = np.concatenate(pieces) if pieces else np.zeros((0, 2), np.float32)
        if sl.speed != 1.0:
            seg = _atempo(seg, sl.speed)
        off = int(round(sl.out_frame_offset / fps * SR))
        # 段长按输出帧数硬钳（画面就是这么长；多余截掉、不足补零）
        want = int(round(sum(b - a for a, b in sl.kept_runs) / sl.speed / fps * SR))
        if len(seg) > want:
            seg = seg[:want]
        elif len(seg) < want:
            seg = np.pad(seg, ((0, want - len(seg)), (0, 0)))
        place(seg, off, f'镜头 {sl.shot} 的人声')
    for lc in (beats or []):
        if not Path(lc.file).exists():
            log(f'[voice] 台词 {lc.beat_id} 的配音文件不存在，这句会没有声音：{lc.file} → 跑 vk tts <画布> 重新合成')
            continue
        seg = decode_f32(lc.file, sr=SR, channels=2)
        if lc.speed != 1.0:
            seg = _atempo(seg, lc.speed)          # 等比压缩保音高（layout 排轴决定倍率）
        off = int(round(lc.start_frame / fps * SR))     # 同一个换算，与画面同源
        end = min(n, off + len(seg))
        if end > off:
            place(seg, off, f'镜头 {lc.shot or lc.beat_id} 的配音', lc.gain)
        elif off < n:
            log(f'[voice] 台词 {lc.beat_id} 排在第 {lc.start_frame} 帧，超出成片长度，这句配音被丢弃')
    if beats:
        tail = max((lc.start_frame for lc in beats), default=0)
        if tail >= total_frames:
            log(f'[voice] 注意：有配音排在第 {tail} 帧，超出成片总长 {total_frames} 帧，结尾那句会听不到')
    log(f'[voice] 口播轨：原声 {len(slices)} 段、配音 {len(beats or [])} 句，共 {len(track) / SR:.1f} 秒，'
        f'已逐段均衡（整轨 {dbfs(track):.1f} dBFS）')
    return track, 1.0


def build_sync(slices: list[SyncSlice], *, total_frames: int, fps: int,
               level_dbfs: float = -22.0, gain_cap: float = 16.0,
               peak_ceiling_dbfs: float = -6.0, log=print) -> np.ndarray:
    """素材同期声轨：按镜头切段拼好，**逐镜**对到目标电平。

    逐镜归一而不是整条轨一个增益：生成出来的镜头电平能差 30dB（街景 -33、室内空镜 -64），
    一个增益要么把安静的镜头听不见，要么把响的推爆。逐镜增益封顶 `gain_cap`
    （默认 16 倍 ≈ +24dB），太轻的镜头（纯底噪）不会被拉成嘶声；
    同时按 `peak_ceiling_dbfs` 压住单镜峰值（关门、高跟鞋砸地这类瞬态），
    否则成片响度统一（线性增益）时会被推到 0dB 以上削波。
    """
    n = int(round(total_frames / fps * SR))
    track = np.zeros((n, 2), dtype=np.float32)
    placed: list[tuple[int, np.ndarray]] = []
    levels: list[str] = []
    for sl in slices:
        if not Path(sl.src).exists():
            log(f'[sync] 镜头 {sl.shot} 的素材文件不存在，同期声跳过：{sl.src}')
            continue
        try:
            full = decode_f32_cached(sl.src, sr=SR, channels=2)
        except Exception as e:                     # noqa: BLE001
            log(f'[sync] 镜头 {sl.shot} 的素材解码失败，同期声跳过：{e}')
            continue
        if full.size == 0:
            log(f'[sync] 镜头 {sl.shot} 的素材没有音轨，同期声跳过')
            continue
        pieces = [full[int(round(a / fps * SR)):int(round(b / fps * SR))]
                  for a, b in sl.kept_runs]
        seg = np.concatenate(pieces) if pieces else np.zeros((0, 2), np.float32)
        if sl.speed != 1.0:
            seg = _atempo(seg, sl.speed)
        want = int(round(sum(b - a for a, b in sl.kept_runs) / sl.speed / fps * SR))
        if len(seg) > want:
            seg = seg[:want]
        elif len(seg) < want:
            seg = np.pad(seg, ((0, want - len(seg)), (0, 0)))
        off = int(round(sl.out_frame_offset / fps * SR))
        end = min(n, off + len(seg))
        seg = seg[:end - off]
        if not np.any(seg):
            levels.append(f'{sl.shot}=静音')
            continue
        r = rms(seg)
        pk = float(np.max(np.abs(seg)))
        gain = min(gain_cap, 10 ** (level_dbfs / 20) / r) if r > 1e-9 else 0.0
        if pk > 1e-9:
            gain = min(gain, 10 ** (peak_ceiling_dbfs / 20) / pk)
        placed.append((off, seg * gain))
        levels.append(f'{sl.shot}={dbfs(seg * gain):.0f}')
    for off, seg in placed:
        track[off:off + len(seg)] += seg
    if placed:
        log(f'[sync] 素材同期声 {len(placed)} 段，逐镜对到 {level_dbfs:g} dBFS'
            f'（实际 dBFS：{"、".join(levels)}）')
    return track


def _atempo(x: np.ndarray, speed: float) -> np.ndarray:
    """变速（保音高）：走 ffmpeg atempo，与画面 setpts 同倍率（模板 v3 口径）。"""
    args = ['-v', 'error', '-f', 'f32le', '-ar', str(SR), '-ac', '2', '-i', 'pipe:0',
            '-filter:a', f'atempo={speed:.6f}', '-f', 'f32le', '-ar', str(SR), '-ac', '2', 'pipe:1']
    p = subprocess.run([FFMPEG, *ffmpeg_args(args)], input=x.tobytes(),
                       capture_output=True, env=child_env())
    if p.returncode != 0:
        raise RuntimeError(f'音频变速失败（ffmpeg atempo）：{(p.stderr or b"").decode()[-500:]}')
    return np.frombuffer(p.stdout, dtype='<f4').reshape(-1, 2).copy()


def build_bgm(spans: list[BgmSpan], ducks: list[DuckSpan], *, total_frames: int, fps: int,
              log=print) -> np.ndarray:
    """BGM 轨：循环 + crossfade + 渐入渐出 + duck"""
    n = int(round(total_frames / fps * SR))
    track = np.zeros((n, 2), dtype=np.float32)
    for sp in spans:
        a = max(0, int(round(sp.start_frame / fps * SR)))
        b = min(n, int(round(sp.end_frame / fps * SR)))
        if b <= a:
            continue
        seg = _loop_fill(sp.file, b - a, level=sp.level_dbfs, crossfade=sp.crossfade)
        # 段内渐入渐出（显式时长优先，0=自动规则）
        cross = int(round(sp.crossfade * SR))
        env = np.ones(b - a, dtype=np.float32)
        fi = sp.fade_in if sp.fade_in > 0 else (2.0 * sp.crossfade if a > 0 else 0.0)
        fo = sp.fade_out if sp.fade_out > 0 else (1.5 if b >= n else 0.0)
        ki = min(int(round(fi * SR)), b - a)
        ko = min(int(round(fo * SR)), b - a)
        if ki > 0:
            env[:ki] *= np.linspace(0.0, 1.0, ki)
        if ko > 0:
            env[-ko:] *= np.linspace(1.0, 0.0, ko)
        track[a:b] += seg * env[:, None]
    for dk in ducks:
        a = max(0, int(round(dk.start_frame / fps * SR)) - int(dk.attack * SR))
        b = min(n, int(round(dk.end_frame / fps * SR)) + int(dk.release * SR))
        if b <= a:
            continue
        lin = 10 ** (dk.db / 20)
        d = np.ones(b - a, dtype=np.float32) * lin
        w1 = min(int(dk.attack * SR), len(d))
        w2 = min(int(dk.release * SR), len(d))
        if w1:
            d[:w1] = np.linspace(1, lin, w1)
        if w2:
            d[-w2:] = np.linspace(lin, 1, w2)
        track[a:b] *= d[:, None]
    log(f'[bgm] BGM {len(spans)} 段' + (f'，{len(ducks)} 处特效出现时自动压低 BGM 音量' if ducks else ''))
    return track


def decode_source(file: str | Path, *, sr: int = SR, channels: int = 2,
                  start: float | None = None, duration: float | None = None) -> np.ndarray:
    """本地文件或 http(s) 音频解码；远程文件只落匿名临时文件，不建本地库。"""
    file = str(file)
    if file.startswith(('http://', 'https://')):
        from ..providers.http import download
        # Anonymous files disappear even when a worker is terminated during decoding.
        with tempfile.TemporaryFile() as stream, download(file, stream=True, timeout=600) as response:
            response.raise_for_status()
            for chunk in response.iter_content(1024 * 1024):
                stream.write(chunk)
            stream.seek(0)
            return decode_f32(stream, sr=sr, channels=channels, start=start, duration=duration)
    return decode_f32(file, sr=sr, channels=channels, start=start, duration=duration)


def _loop_fill(file: str, need: int, *, level: float, crossfade: float) -> np.ndarray:
    x = decode_source(file)
    if x.size == 0:
        return np.zeros((need, 2), np.float32)
    out = np.zeros((need, 2), np.float32)
    cross = int(round(crossfade * SR))
    pos = 0
    while pos < need:
        take = min(max(1, len(x) - 2 * cross), need - pos)
        y = x[:take].copy()
        if pos > 0 and cross and len(y) > cross:
            y[:cross] *= np.linspace(0, 1, cross)[:, None]
        if pos + take < need and cross and len(y) > cross:
            y[-cross:] *= np.linspace(1, 0, cross)[:, None]
        out[pos:pos + take] += y
        pos += max(take - cross, max(1, cross))
    r = rms(out)
    if r > 1e-9:
        out *= 10 ** (level / 20) / r
    return out


def build_sfx(cues: list[SfxCue], *, total_frames: int, fps: int, gain: float = 1.0,
              log=print) -> tuple[np.ndarray, list[dict]]:
    """音效轨：峰值精确对位到 target_frame。返回 (轨道, 对位报告)。"""
    n = int(round(total_frames / fps * SR))
    track = np.zeros((n, 2), dtype=np.float32)
    report: list[dict] = []
    fulls = _decode_many([c.file for c in cues], sr=SR, channels=2)   # 严格：坏了就炸
    for c in cues:
        x = fulls[c.file]
        if x.size == 0:
            continue
        pk = int(np.argmax(np.abs(x).max(axis=1))) if c.align == 'peak' else 0
        start = int(round(c.target_frame / fps * SR)) - pk
        x = x * (c.gain * gain)
        i0 = max(0, start)
        skip = i0 - start
        seg = x[skip:]
        i1 = min(n, i0 + len(seg))
        if i1 > i0:
            track[i0:i1] += seg[:i1 - i0]
        actual = (start + pk) / SR * fps
        report.append({'id': c.id, 'target_frame': c.target_frame,
                       'actual_peak_frame': round(actual, 4),
                       'error_frames': round(abs(actual - c.target_frame), 6)})
    if report:
        worst = max(r['error_frames'] for r in report)
        log(f'[sfx] 已放置 {len(report)} 条音效，响起时刻与设定位置最多差 {worst:.2f} 帧（半帧以内正常）')
    return track, report


def build_amb(spans: list[AmbSpan], *, total_frames: int, fps: int, log=print) -> np.ndarray:
    """环境音轨：demucs no_vocals 垫回口播下。

    混入前一律按窗口截断（demucs 产物通常长于镜头，不截断会污染下一段口播）。
    """
    n = int(round(total_frames / fps * SR))
    track = np.zeros((n, 2), dtype=np.float32)
    for sp in spans:
        a = max(0, int(round(sp.start_frame / fps * SR)))
        b = min(n, int(round(sp.end_frame / fps * SR)))
        if b <= a:
            continue
        want = b - a
        x = decode_f32(sp.file, sr=SR, channels=2, duration=want / SR)   # ← -t 截断
        x = x[:want] * sp.gain
        track[a:a + len(x)] += x
    if spans:
        log(f'[amb] 环境声 {len(spans)} 段（已按各镜头时长截断）')
    return track


def _floor(v, lo, hi=0.0):
    """静音/极低电平源的测量值是 -inf，钳到 ffmpeg 允许的地板值。"""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return lo
    if f == float('-inf') or f < lo:
        return lo
    return hi if f == float('inf') or f > hi else f


def measure_loudness(src: str | Path, *, i: float = -8.0, tp: float = -0.3,
                     lra: float = 11.0) -> dict:
    """ffmpeg loudnorm 测量一遍，返回 input_i / input_tp / input_lra 等字段。"""
    p = run([FFMPEG, '-hide_banner', '-i', str(src), '-af',
             f'loudnorm=I={i}:TP={tp}:LRA={lra}:print_format=json', '-f', 'null', '-'],
            check=False)
    err = p.stderr or ''
    j = err[err.rfind('{'):]
    try:
        stats = json.JSONDecoder().raw_decode(j)[0] if j.startswith('{') else {}
    except json.JSONDecodeError:
        stats = {}
    if not stats:
        raise RuntimeError(f'响度测量失败（ffmpeg loudnorm）：{err[-800:]}')
    return stats


_LIMITER_ATTACK_MS = 5


def _gain_then_limit(src: str | Path, dst: str | Path, gain_db: float, limit: float) -> None:
    """线性增益（该多响就多响，不管峰值）→ 真峰值限幅器兜底。

    alimiter 的 lookahead 会把整轨推迟一个 attack（ffmpeg 4.4 没有 latency 补偿项），
    多遍收口会累积成音画不同步；这里剪掉头部等长延迟、尾部补静音，保持时间与长度不变。
    """
    delay = int(round(_LIMITER_ATTACK_MS / 1000 * SR))
    filt = (f"volume={gain_db:.3f}dB,"
            f"alimiter=level_in=1:level_out=1:limit={limit:.6f}:attack={_LIMITER_ATTACK_MS}:release=50:level=false,"
            f"atrim=start_sample={delay},asetpts=PTS-STARTPTS,apad=pad_len={delay}")
    with safe_output(dst) as tmp:
        run([FFMPEG, '-y', '-v', 'error', '-i', str(src), '-af', filt,
             '-ar', str(SR), '-ac', '2', '-c:a', 'pcm_s16le', str(tmp)])


def loudnorm(src: str | Path, dst: str | Path, *, i: float = -7.5, tp: float = -0.3,
             lra: float = 11.0, log=print, max_passes: int = 6,
             max_gain_db: float = 24.0) -> dict:
    """成片响度收口：先按目标响度硬推增益，再真峰值限幅，限幅吃掉的响度补回来。

    为什么不继续用 loudnorm 的 linear 模式：linear 只做「线性增益」，增益被 TP 卡死
    —— 口播的峰均比常在 12~16dB，想在 -1dBTP 下做到 -14 LUFS 以上根本推不上去，
    成片就比对标片低 5~6 LU（实测：对标广告片 -7.9 LUFS / 本地默认口径 -14 LUFS）。
    现在改成「推过 TP → alimiter 压回来」，两三轮迭代把限幅损失补上，
    响度能顶到目标且峰值不越界（AAC 过冲另留 0.5dB）。

    lra 只用于测量口径（保留字段兼容旧画布），限幅式收口不再按 LRA 做动态门限。
    """
    stats = measure_loudness(src, i=i, tp=tp, lra=lra)
    in_i = _floor(stats.get('input_i'), -99.0)
    # 留 0.5dB 余量给 AAC 编码的过冲（编码后实测峰值会比源高一点点）
    limit = min(1.0, 10 ** ((tp - 0.5) / 20))
    gain = i - in_i
    if gain > max_gain_db:
        log(f'[loudnorm] 源太轻（{stats["input_i"]} LUFS），增益封顶 +{max_gain_db:g}dB 以免把底噪一起抬起来')
        gain = max_gain_db
    elif gain < -max_gain_db:
        log(f'[loudnorm] 源过响（{stats["input_i"]} LUFS），衰减封顶 -{max_gain_db:g}dB')
        gain = -max_gain_db
    applied = gain
    with tempfile.TemporaryDirectory(prefix='loudnorm-') as td:
        cur = Path(td) / 'pass0.wav'
        _gain_then_limit(src, cur, gain, limit)
        out_i = _floor(measure_loudness(cur, i=i, tp=tp, lra=lra).get('input_i'), -99.0)
        for k in range(1, max_passes):
            resid = i - out_i
            if abs(resid) < 0.3:      # 限幅损失已补平
                break
            # 补的这一刀也算进总增益预算（静音/极轻源不许把底噪抬上天）
            budget = max_gain_db - abs(applied)
            if budget <= 0.05:
                break
            resid = max(-budget, min(budget, resid))
            nxt = Path(td) / f'pass{k}.wav'
            _gain_then_limit(cur, nxt, resid, limit)
            cur = nxt
            applied += resid
            out_i = _floor(measure_loudness(cur, i=i, tp=tp, lra=lra).get('input_i'), -99.0)
        with safe_output(dst) as tmp:
            shutil.copyfile(cur, tmp)
    log(f'[loudnorm] 响度统一：{stats["input_i"]} LUFS → {out_i:.1f} LUFS（目标 {i} LUFS；'
        f'原始峰值 {stats["input_tp"]} dBTP → 限幅器 {20 * np.log10(limit):.1f} dBFS）')
    return stats


def mix(tracks: list[np.ndarray], *, headroom_db: float = -0.5) -> np.ndarray:
    """线性求和 + 削波保护（H3 音频过热削波，f32 才见真峰）"""
    n = max((len(t) for t in tracks), default=0)
    out = np.zeros((n, 2), dtype=np.float32)
    for t in tracks:
        out[:len(t)] += t
    peak = float(np.max(np.abs(out))) if out.size else 0.0
    limit = 10 ** (headroom_db / 20)
    if peak > limit:
        out *= limit / peak
    return out


__all__ = ['SR', 'VoiceSlice', 'SyncSlice', 'BeatClip', 'SfxCue', 'BgmSpan', 'DuckSpan', 'AmbSpan',
           'build_voice', 'build_sync', 'build_bgm', 'build_sfx', 'build_amb', 'mix', 'loudnorm',
           'decode_source',
           'measure_loudness', 'peak_offset', 'rms', 'dbfs', 'write_wav']
