"""音乐节拍与电平分析：给原生代码视频卡点、画波形用（只依赖 numpy）。

时间口径与 DEMO.audio 一致：素材从 from 秒开始、按 rate 变速、在成片 at 秒响起，
输出的节拍时刻都已换算成成片时间。
"""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

SR = 22050
HOP = 256
WIN = 1024


@dataclass
class BeatMap:
    bpm: float                 # 成片里的速度（已乘 rate）
    beats: list[float]         # 成片时刻（秒）
    downbeats: list[float]     # 每小节第一拍（按 4/4 估计）
    strength: list[float]      # 每拍的起音强度 0..1，可用来决定动作幅度
    fps: int
    level: list[float]         # 每个成片帧的电平 0..1（画波形、做呼吸缩放）
    start: float               # 这段声音在成片里的起止
    end: float


def _onset_envelope(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """返回 (全频谱通量, 低频通量)，每 HOP 一个值。"""
    n = max(0, (len(x) - WIN) // HOP)
    if n < 8:
        return np.zeros(0), np.zeros(0)
    window = np.hanning(WIN).astype(np.float32)
    flux = np.zeros(n)
    low = np.zeros(n)
    prev = None
    low_bins = int(150 / (SR / WIN)) + 1
    for i0 in range(0, n, 2048):                      # 分块做 STFT，避免长曲子一次占满内存
        idx = np.arange(WIN)[None, :] + HOP * np.arange(i0, min(n, i0 + 2048))[:, None]
        spec = np.log1p(10 * np.abs(np.fft.rfft(x[idx] * window, axis=1)))
        if prev is not None:
            spec_prev = np.vstack([prev[None, :], spec[:-1]])
        else:
            spec_prev = np.vstack([spec[:1], spec[:-1]])
        d = np.maximum(0, spec - spec_prev)
        flux[i0:i0 + len(spec)] = d.sum(1)
        low[i0:i0 + len(spec)] = d[:, :low_bins].sum(1)
        prev = spec[-1]
    for env in (flux, low):
        env -= np.convolve(env, np.ones(16) / 16, 'same')   # 去掉慢变化，只留起音
        np.maximum(env, 0, out=env)
    return flux, low


def _tempo(env: np.ndarray, rate: float) -> float:
    """自相关找每拍周期（秒），偏好成片里 80–160 BPM 的解释。"""
    fps = SR / HOP
    e = env - env.mean()
    ac = np.correlate(e, e, 'full')[len(e) - 1:]
    lo, hi = int(fps * 60 / 200), min(len(ac) - 1, int(fps * 60 / 50))
    best, best_score = None, -np.inf
    for lag in range(max(1, lo), hi):
        bpm_out = 60 * fps / lag * rate
        prior = math.exp(-0.5 * (math.log2(bpm_out / 120) / 0.6) ** 2)
        score = ac[lag] * prior
        if score > best_score:
            best, best_score = lag, score
    # 抛物线插值到亚帧精度，再在 ±1% 内按梳状滤波对齐细化
    lag = float(best)
    if 0 < best < len(ac) - 1:
        a, b, c = ac[best - 1], ac[best], ac[best + 1]
        if a - 2 * b + c:
            lag = best + 0.5 * (a - c) / (a - 2 * b + c)
    period = lag / fps
    candidates = np.linspace(period * 0.99, period * 1.01, 81)
    scores = [_phase(env, p)[1] for p in candidates]
    return float(candidates[int(np.argmax(scores))])


def _phase(env: np.ndarray, period: float) -> tuple[float, float]:
    fps = SR / HOP
    length = len(env) / fps
    best = (0.0, -np.inf)
    for phase in np.arange(0, period, 1 / fps):
        t = np.arange(phase, length, period)
        score = float(np.interp(t * fps, np.arange(len(env)), env).sum()) / max(1, len(t))
        if score > best[1]:
            best = (float(phase), score)
    return best


def analyze(samples: np.ndarray, *, at: float = 0.0, rate: float = 1.0, fps: int = 30,
            duration: float | None = None) -> BeatMap:
    """samples：已按 from/dur 截好的单声道素材（SR 采样）。"""
    x = np.asarray(samples, dtype=np.float32)
    src_len = len(x) / SR
    out_len = src_len / rate
    flux, low = _onset_envelope(x)
    if flux.size == 0 or not flux.any():
        raise ValueError('这段声音太短或几乎无声，分析不出节拍')
    env = flux / (flux.max() or 1) + 0.5 * low / (low.max() or 1)
    period = _tempo(env, rate)
    # 相位按底鼓定：全频谱通量常被反拍上的镲/军鼓带偏半拍
    phase, _ = _phase(low / (low.max() or 1) + 0.25 * flux / (flux.max() or 1), period)
    efps = SR / HOP
    # 通量第 i 帧的窗口从 i*HOP 开始，起音落在窗口中心附近时通量最大；
    # 网格往前多放一拍，素材正好从拍点截取时第 0 拍不丢
    grid = np.arange(phase - period, src_len, period)
    grid = grid[grid + WIN / 2 / SR >= -0.03]
    strength = np.interp(grid * efps, np.arange(len(env)), env)
    src_beats = np.maximum(0.0, grid + WIN / 2 / SR)
    # 小节起点：4 个相位里低频起音最强的那一组
    low_n = low / (low.max() or 1)
    low_at = np.interp(grid * efps, np.arange(len(low_n)), low_n)
    bar = int(np.argmax([low_at[k::4].mean() if len(low_at[k::4]) else 0 for k in range(4)]))
    to_out = lambda t: at + t / rate  # noqa: E731
    beats = [round(to_out(t), 4) for t in src_beats]
    end = at + out_len if duration is None else min(at + out_len, duration)
    keep = [i for i, t in enumerate(beats) if t < end]
    # 每个成片帧的 RMS 电平
    frames = int(math.ceil(end * fps))
    level = np.zeros(frames)
    for f in range(frames):
        t0 = (f / fps - at) * rate
        t1 = ((f + 1) / fps - at) * rate
        if t1 <= 0 or t0 >= src_len:
            continue
        seg = x[max(0, int(t0 * SR)):int(t1 * SR)]
        level[f] = float(np.sqrt(np.mean(seg ** 2))) if seg.size else 0.0
    if level.max() > 0:
        level = level / level.max()
    peak = float(strength.max()) or 1.0
    return BeatMap(
        bpm=round(60 / period * rate, 2),
        beats=[beats[i] for i in keep],
        downbeats=[beats[i] for i in keep if (i - bar) % 4 == 0],
        strength=[round(float(strength[i]) / peak, 3) for i in keep],
        fps=fps,
        level=[round(float(v), 3) for v in level],
        start=round(at, 4), end=round(end, 4),
    )


def write_js(beat_map: BeatMap, path: Path, name: str = 'VK_BEATS') -> None:
    data = json.dumps(asdict(beat_map), ensure_ascii=False, separators=(',', ':'))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'window.{name} = {data};\n', encoding='utf-8')


__all__ = ['BeatMap', 'analyze', 'write_js', 'SR']
