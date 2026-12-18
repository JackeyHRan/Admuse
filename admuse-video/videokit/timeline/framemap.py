"""videokit.timeline.framemap —— 三级显式帧映射 LUT"""
from __future__ import annotations

import bisect
import math
from dataclasses import dataclass, field


def _frames(x: float) -> int:
    """变速输出帧数取整：与 ffmpeg `setpts=PTS/s + fps=F` 的输出帧数一致（round half up）"""
    return int(math.floor(x + 0.5))


@dataclass
class FrameMap:
    """单个 shot 的源帧 → 段内输出帧 映射"""
    shot: str
    source_frames: int
    kept_runs: list[tuple[int, int]]
    speed: float = 1.0
    _lut: list[int] = field(default_factory=list, repr=False)

    def __post_init__(self) -> None:
        assert self.source_frames >= 0, f'{self.shot}: source_frames<0'
        assert 0.5 <= self.speed <= 4.0, (
            f'{self.shot}: speed={self.speed} 越界（0.5-4.0）。'
            f'<0.5 慢放画面必卡顿，>4 加速等于丢帧 —— 这两头都该重抽素材而不是硬变速')
        prev_end = 0
        for a, b in self.kept_runs:
            assert 0 <= a < b <= self.source_frames, f'{self.shot}: 区间越界 {(a, b)} / {self.source_frames}'
            assert a >= prev_end, f'{self.shot}: 区间未排序或重叠 {(a, b)} after {prev_end}'
            prev_end = b
        self._build()

    # ── 构建 LUT ─────────────────────────────────────────────────────────
    def _build(self) -> None:
        """source_to_output[i] = 源帧 i 对应的段内输出帧（单调不减，完全覆盖 0..source_frames）。"""
        lut: list[int] = []
        kept = 0
        idx = 0
        for i in range(self.source_frames + 1):
            # 跳到覆盖 i 的区间
            while idx < len(self.kept_runs) and self.kept_runs[idx][1] <= i:
                idx += 1
            in_run = idx < len(self.kept_runs) and self.kept_runs[idx][0] <= i < self.kept_runs[idx][1]
            lut.append(_frames(kept / self.speed))
            if in_run:
                kept += 1
        self._lut = lut

    def output_to_source(self, out_idx: int) -> int:
        """段内输出帧 → 源帧（PiP 段跟查表；取该输出帧**正在展示**的源帧）"""
        if self.source_frames <= 0 or not self._lut:
            return 0
        i = bisect.bisect_right(self._lut, int(out_idx)) - 1
        return max(0, min(i, self.source_frames - 1))

    @property
    def kept_frames(self) -> int:
        return sum(b - a for a, b in self.kept_runs)

    @property
    def output_frames(self) -> int:
        """段内输出帧数（整数帧，实测口径）。"""
        return _frames(self.kept_frames / self.speed)

    @property
    def removed_runs(self) -> list[tuple[int, int]]:
        out, prev = [], 0
        for a, b in self.kept_runs:
            if a > prev:
                out.append((prev, a))
            prev = b
        if prev < self.source_frames:
            out.append((prev, self.source_frames))
        return out

    # ── 查询 ─────────────────────────────────────────────────────────────
    def map_frame(self, raw_frame: int) -> int:
        """源帧 → 段内输出帧（钳制到有效域）。"""
        i = min(self.source_frames, max(0, int(raw_frame)))
        return self._lut[i]

    def map_time(self, raw_sec: float, fps: int) -> int:
        return self.map_frame(int(round(raw_sec * fps)))

    def is_removed(self, raw_frame: int) -> bool:
        i = int(raw_frame)
        return not any(a <= i < b for a, b in self.kept_runs)

    @classmethod
    def identity(cls, shot: str, source_frames: int) -> 'FrameMap':
        """不剪不变速（B 线纯口播段）。"""
        runs = [(0, source_frames)] if source_frames > 0 else []
        return cls(shot=shot, source_frames=source_frames, kept_runs=runs, speed=1.0)

    def to_json(self) -> dict:
        return {
            'segment': self.shot,
            'source_frames': self.source_frames,
            'kept_runs': [list(r) for r in self.kept_runs],
            'removed_runs': [list(r) for r in self.removed_runs],
            'speed': self.speed,
            'output_frames': self.output_frames,
            'source_to_output': self._lut,
        }

    @classmethod
    def from_json(cls, d: dict) -> 'FrameMap':
        return cls(shot=d['segment'], source_frames=d['source_frames'],
                   kept_runs=[tuple(r) for r in d['kept_runs']], speed=d.get('speed', 1.0))


@dataclass
class Timebase:
    """全片时间基：shot → 段起点（输出帧），以及 (shot, 源秒) → 全片帧"""
    fps: int
    maps: dict[str, FrameMap]
    order: list[str]
    _starts: dict[str, int] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        missing = [s for s in self.order if s not in self.maps]
        assert not missing, f'Timebase 缺 FrameMap: {missing}'
        t = 0
        for s in self.order:
            self._starts[s] = t
            t += self.maps[s].output_frames
        self._total = t

    @property
    def total_frames(self) -> int:
        return self._total

    @property
    def total_seconds(self) -> float:
        return self._total / self.fps

    def start_of(self, shot: str) -> int:
        return self._starts[shot]

    def end_of(self, shot: str) -> int:
        return self._starts[shot] + self.maps[shot].output_frames

    def frame_of(self, shot: str, raw_sec: float) -> int:
        """(shot, 源片秒) → 全片输出帧。一切锚点解析的终点。"""
        return self._starts[shot] + self.maps[shot].map_time(raw_sec, self.fps)

    def shot_at(self, out_frame: int) -> str | None:
        for s in self.order:
            if self._starts[s] <= out_frame < self.end_of(s):
                return s
        return None

    def local_frame(self, out_frame: int) -> tuple[str, int] | None:
        s = self.shot_at(out_frame)
        return (s, out_frame - self._starts[s]) if s else None


__all__ = ['FrameMap', 'Timebase']
