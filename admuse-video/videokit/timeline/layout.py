"""videokit.timeline.layout —— 配音驱动排轴（voice='tts_broll' 段：成片音轨就是配音）"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional, Sequence

from ..model import Project, Shot, TtsPlan, VoiceBeat, shot_order_seconds


@dataclass
class BeatPlace:
    """一句配音在时间轴上的落点（全部是帧，秒只在入口出现一次）。"""
    beat_id: str
    shot: str
    file: str
    start: int                   # 全片输出帧（该句出声的第一帧）
    frames: int                  # 该句音频的帧长（实测）
    seconds: float
    cps: float = 0.0
    speaker: str = ''
    speed: float = 1.0           # >1 = 音频等比压缩（装不下窗口时，atempo 保音高）

    @property
    def end(self) -> int:
        return self.start + self.frames


@dataclass
class ShotWindow:
    """一个镜头的时间窗（配音模式下由配音时长反推）。"""
    shot: str
    start: int                   # 全片输出帧
    out_frames: int              # 该段最终占用的输出帧数
    beats: list[BeatPlace] = field(default_factory=list)
    beat: int = 0                # 段首静默帧
    pad: int = 0                 # 段尾留白帧
    source_frames: int = 0       # 素材实测帧数（0=还没生成）
    speed: float = 1.0           # <1 = 慢放填窗（画面短于窗口时）

    @property
    def end(self) -> int:
        return self.start + self.out_frames

    def overflow(self) -> int:
        """配音尾超出窗口的帧数（>0 = 装不下；非最末段时音轨会顺延进下一段画面）。"""
        if not self.beats:
            return 0
        last = max(b.end for b in self.beats) - self.start
        return max(0, last + self.pad - self.out_frames)

    def check(self, fps: int) -> None:
        """自证：窗口帧数非负。配音装不装得下由 plan_windows 按容差分级处理。"""
        if self.out_frames <= 0:
            raise ValueError(f'ShotWindow({self.shot}) 帧数 {self.out_frames} ≤ 0')


@dataclass
class VoiceLayout:
    """配音排轴结果。"""
    fps: int
    windows: list[ShotWindow]
    places: list[BeatPlace]
    total_frames: int
    warnings: list[str] = field(default_factory=list)

    @property
    def total_seconds(self) -> float:
        return self.total_frames / self.fps

    def window_of(self, shot: str) -> ShotWindow:
        for w in self.windows:
            if w.shot == shot:
                return w
        raise KeyError(f'没有 {shot} 的窗口')

    def to_json(self) -> dict:
        return {
            'fps': self.fps, 'total_frames': self.total_frames,
            'total_seconds': round(self.total_seconds, 4),
            'windows': [{'shot': w.shot, 'start': w.start, 'out_frames': w.out_frames,
                         'source_frames': w.source_frames, 'speed': round(w.speed, 5),
                         'beat': w.beat, 'pad': w.pad,
                         'beats': [{'id': b.beat_id, 'start': b.start, 'frames': b.frames,
                                    'seconds': b.seconds, 'cps': b.cps, 'speaker': b.speaker}
                                   for b in w.beats]}
                        for w in self.windows],
            'warnings': self.warnings,
        }


def plan_windows(project: Project, takes: dict[str, 'object'], *, fps: int,
                 source_frames: Optional[dict[str, int]] = None) -> VoiceLayout:
    """按**逐句实测配音时长**排出每段窗口"""
    tp: TtsPlan = project.tts
    src = source_frames or {}
    warnings: list[str] = []
    f = lambda sec: int(round(float(sec) * fps))          # noqa: E731 秒→帧唯一入口

    beat_f, lead_f = f(tp.beat), f(tp.lead)
    pad_f, min_f = f(tp.shot_pad), f(tp.shot_min)

    windows: list[ShotWindow] = []
    places: list[BeatPlace] = []
    cursor = 0

    for sh in project.timeline_shots():
        mode = project.voice_mode(sh)
        beats = project.beats_of(sh.id)
        w = ShotWindow(shot=sh.id, start=cursor, out_frames=0,
                       beat=beat_f, pad=pad_f if beats else 0,
                       source_frames=src.get(sh.id, 0))

        if mode == 'tts_broll':
            # 配音定长：段首静默 + 领读 + 句长 + 尾白（一个分镜一次合成，句与句之间不留气口）
            t = cursor + beat_f
            for i, b in enumerate(beats):
                tk = takes.get(b.id)
                if tk is None:
                    warnings.append(f'台词 {b.id} 还没合成配音，先跳过（跑 vk tts 合成）')
                    continue
                at = t + (lead_f if i == 0 else 0)
                dur = f(tk.seconds)
                places.append(BeatPlace(b.id, sh.id, tk.file, at, f(tk.seconds), tk.seconds,
                                        getattr(tk, 'cps', 0.0), b.speaker))
                t = at + dur
            body = (t if beats else cursor + beat_f) - cursor
            w.out_frames = max(body + pad_f, min_f if beats else max(beat_f, 1))
            # 画面适配窗口：不够长就慢放填满，够长就正常取窗；过慢的提醒由 compile._fit_speed 给
            n = src.get(sh.id, 0)
            if n and tp.stretch_video and n < w.out_frames:
                w.speed = n / w.out_frames
        else:
            # native / tts_ref / silent：视频定长（这三个模式的音轨都是 H3 返回的那条，
            # 或者根本没有音轨；配音不进成片）
            n = src.get(sh.id, 0)
            w.out_frames = n if n else f(shot_order_seconds(project, sh))
            w.pad = 0

        w.beats = [p for p in places if p.shot == sh.id]
        w.check(fps)
        over = w.overflow()
        if over:
            raise ValueError(
                f'ShotWindow({sh.id}) 装不下配音：超 {over} 帧'
                f'（音频等比压缩后仍装不下 —— 加 duration_hint 重抽该段）')
        windows.append(w)
        cursor = w.end

    return VoiceLayout(fps=fps, windows=windows, places=places,
                       total_frames=cursor, warnings=warnings)


def relayout_from_measured(layout: VoiceLayout, measured: dict[str, int]) -> VoiceLayout:
    """按各段**实测输出帧数**重建偏移（帧量化每段 +27ms，50 段累计 1.3s）"""
    cursor = 0
    new_windows: list[ShotWindow] = []
    new_places: list[BeatPlace] = []
    for w in layout.windows:
        if w.shot not in measured:
            continue
        n = measured[w.shot]
        shift = cursor - w.start
        moved = [BeatPlace(p.beat_id, p.shot, p.file, p.start + shift, p.frames,
                           p.seconds, p.cps, p.speaker, p.speed) for p in w.beats]
        nw = ShotWindow(shot=w.shot, start=cursor, out_frames=n, beats=moved,
                        beat=w.beat, pad=w.pad, source_frames=w.source_frames,
                        speed=w.speed)
        new_windows.append(nw)
        new_places += moved
        cursor += n
    return VoiceLayout(fps=layout.fps, windows=new_windows, places=new_places,
                       total_frames=cursor, warnings=list(layout.warnings))


def cps_report(project: Project, takes: dict[str, 'object']) -> list[dict]:
    """逐句实测语速报告（CPS>6.5 是吞句高发区，必须在成片前看见）。"""
    import re
    out = []
    warn_at = project.tts.cps + 0.5
    for l in project.all_beats():
        tk = takes.get(l.id)
        if tk is None:
            continue
        n = len(re.sub(r'[^\u4e00-\u9fffa-zA-Z0-9]', '', l.text))
        cps = getattr(tk, 'cps', 0.0)
        item = {'id': l.id, 'speaker': l.speaker, 'chars': n,
                'seconds': getattr(tk, 'seconds', 0.0), 'cps': cps,
                'f0': getattr(tk, 'f0', 0.0), 'text': l.text[:24]}
        if cps > warn_at:
            item['flag'] = f'偏快（>{warn_at:.1f}）：易吞句首/尾字'
        elif cps and cps < project.tts.cps - 2.0:
            item['flag'] = '偏慢：观众会觉得拖'
        asr = getattr(tk, 'asr_text', '')
        if asr:
            a = re.sub(r'[^\u4e00-\u9fffa-zA-Z0-9]', '', asr)
            b = re.sub(r'[^\u4e00-\u9fffa-zA-Z0-9]', '', l.text)
            if a != b:
                item['asr_mismatch'] = {'want': b, 'got': a}
        out.append(item)
    return out


__all__ = ['plan_windows', 'relayout_from_measured', 'cps_report',
           'VoiceLayout', 'ShotWindow', 'BeatPlace']
