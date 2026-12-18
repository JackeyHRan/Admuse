"""videokit.pipeline.compile —— 数据 → 派生时间轴（编译器）"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from ..asr import pinyin
from ..asr.words import (Alignment, AsrError, Word, WordStream, align, asr_plain_text,
                         cache_is_current, load_asr_json, transcribe, write_asr_cache)
from ..fx.jobfx import collect_job_fx, contract_of
from ..fx.registry import ASSETS, layer_of, spec, stage_engine, kinds as fx_kinds
from ..gen.prompts import cut_beats
from ..media import frames_of, is_still, probe, silences
from .. import media
from ..lookup import resolve_bgm_id
from ..model import (Anchor, BgmCue, CutAnchor, Fx, Project, Sfx, Shot, ShotAnchor, asr_engine,
                     WordAnchor, asset_candidates, is_url_source, mix_source_audio,
                     shot_order_seconds, source_audio_reason)
from ..parallel import pmap
from ..render.audio import (AmbSpan, BeatClip, BgmSpan, DuckSpan, SfxCue, SyncSlice,
                            VoiceSlice, peak_offset)
from ..render.video import Insert, ShotCut, ViewMove
from ..timeline.framemap import FrameMap, Timebase
from ..timeline.layout import VoiceLayout, cps_report, plan_windows, relayout_from_measured
from ..timeline.subtitle import (HL_FULL_SCALE, SubLine, build_lines, char_frames,
                                 dedup_flower_subs, emphasis_frames, finalize, fit_font_size,
                                 hl_known, line_marks, line_words, norm, norm_spans, preset_of,
                                 remove_chunk, verbatim_check)


class CompileError(RuntimeError):
    pass


@dataclass
class CompiledShot:
    shot: Shot
    src: str
    source_frames: int
    framemap: FrameMap
    start: int                      # 全片输出帧
    end: int
    stream: WordStream | None = None
    alignment: Alignment | None = None
    homophone: Any = None
    planned_cuts: list[float] = field(default_factory=list)   # 计划机内切位（源秒，内部切点数 len(cuts)-1）
                                                  # —— CutAnchor 解析与 preview 共用
    asr_text: str = ''       # 本段说话的原文（识别结果；没有音轨时退回画布台词），随版本快照留存


@dataclass
class CompiledFx:
    id: str
    kind: str
    layer: str
    start: int
    end: int
    data: dict
    speed: float = 1.0        # 源帧/输出帧（1.0=原速；<1=整体慢放，broll 分镜吸附，）

    def to_json(self) -> dict:
        return {'id': self.id, 'kind': self.kind, 'layer': self.layer,
                'start': self.start, 'end': self.end, 'data': self.data}


@dataclass
class CompiledTimeline:
    job: str
    title: str
    fps: int
    width: int
    height: int
    total_frames: int
    shots: list[CompiledShot]
    events: list[CompiledFx]
    subs: list[SubLine]
    cuts: list[ShotCut]
    views: list[ViewMove]
    inserts: list[Insert]
    voice: list[VoiceSlice]
    beats: list[BeatClip]
    sfx: list[SfxCue]
    bgm: list[BgmSpan]
    ducks: list[DuckSpan]
    amb: list[AmbSpan]
    timebase: Timebase
    sync: list[SyncSlice] = field(default_factory=list)   # 素材同期声（AudioPlan.keep_source_audio）
    layout: VoiceLayout | None = None      # 配音排轴（含 tts 段时有值）
    subs_suppressed: list[SubLine] = field(default_factory=list)  # 被屏蔽的行（SubtitlePolicy.suppress 手工 /
                                                  # 花字同屏去重自动，；回读豁免用）
    warnings: list[str] = field(default_factory=list)
    reports: dict = field(default_factory=dict)
    vkfx: dict | None = None               # TSX 通道 scene 数据（静态资产映射/段窗/字幕/视频开关）
    media_sources: dict = field(default_factory=dict)
    visual_layers: list[dict] = field(default_factory=list)

    @property
    def total_seconds(self) -> float:
        return self.total_frames / self.fps

    def scene_data(self) -> dict:
        """喂给 scene.html 的数据（只含图形层需要的）。"""
        return {
            'job': self.job, 'fps': self.fps, 'width': self.width, 'height': self.height,
            'total_frames': self.total_frames,
            'events': [e.to_json() for e in self.events],
            'vkfx': self.vkfx,
        }

    def to_json(self) -> dict:
        return {
            'visual_layers': self.visual_layers,
            'job': self.job, 'title': self.title, 'fps': self.fps,
            'width': self.width, 'height': self.height,
            'total_frames': self.total_frames, 'total_seconds': round(self.total_seconds, 4),
            'shots': [{'id': c.shot.id, 'src': c.src, 'kind': c.shot.kind,
                       'source_frames': c.source_frames, 'start': c.start, 'end': c.end,
                       'framemap': c.framemap.to_json(),
                       **({'text': c.asr_text} if c.asr_text else {})} for c in self.shots],
            'events': [e.to_json() for e in self.events],
            'subs': [{'text': s.text, 'start': s.start, 'end': s.end, 'shot': s.shot,
                      'font_size': s.font_size,
                      **({'region': list(s.region)} if s.region is not None else {}),
                      **({'hl': s.hl, 'full': s.full} if s.hl else {})} for s in self.subs],
            'subs_suppressed': [{'text': s.text, 'start': s.start, 'end': s.end, 'shot': s.shot}
                                 for s in self.subs_suppressed],
            'beats': [{'id': b.beat_id, 'shot': b.shot, 'file': b.file,
                       'start': b.start_frame} for b in self.beats],
            'layout': self.layout.to_json() if self.layout else None,
            'sfx': [{'id': c.id, 'file': c.file, 'target_frame': c.target_frame, 'gain': c.gain}
                    for c in self.sfx],
            'sync': [{'shot': s.shot, 'src': s.src, 'speed': s.speed,
                      'at': s.out_frame_offset} for s in self.sync],
            'bgm': [{'file': b.file, 'start': b.start_frame, 'end': b.end_frame,
                     'level_dbfs': b.level_dbfs,
                     'fade_in': b.fade_in, 'fade_out': b.fade_out} for b in self.bgm],
            'warnings': self.warnings,
            'reports': self.reports,
            'vkfx': self.vkfx,
        }


def _flower_dup_texts(kind: str, d: dict) -> list[str]:
    if kind in ('popword', 'wordpop'):
        t = d.get('text') or ''
        return [t.strip()] if t.strip() else []
    if kind in ('pointcard', 'emphhook'):
        if d.get('text'):
            return [str(d['text']).strip()]
        return [str(r.get('v', '')).strip() for r in d.get('rows') or [] if r.get('v')]
    if kind == 'headline':
        return [str(t).strip() for t in (d.get('text'), d.get('sub')) if t]
    if kind == 'goldencard':
        ls = d.get('lines')
        if not ls and d.get('text'):
            ls = [d['text']]
        return [str(x).strip() for x in (ls or []) if x]
    return []


@media.probe_scope()
def compile_project(project: Project, *, repo_root: str | Path, work: str | Path,
                    asr_dir: str | Path | None = None, log: Callable = print,
                    near_writeback: bool = False,
                    takes: dict | None = None,
                    asr_sidecars: dict[str, str] | None = None,
                    state_dir: str | Path | None = None) -> CompiledTimeline:
    """takes: line_id -> TtsTake（有 .seconds/.file）"""
    repo_root = Path(repo_root)
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    assets = repo_root / project.assets_root if project.assets_root else repo_root
    fps = project.render.fps
    warnings: list[str] = []

    stills: dict[str, bool] = {}
    srcs: dict[str, str] = {}
    audio_sources: dict[str, str] = {}
    source_work = Path(state_dir or work) / 'cache' / 'render' / 'sources'
    src_frames: dict[str, int] = {}
    media_sources: dict[str, dict] = {}
    from ..timeline.provenance import media_identity
    subtitle_regions = {sh.id: sh.subtitle_region for sh in project.shots
                        if sh.subtitle_region is not None}
    for sh in project.shots:
        if sh.kind == 'blank':
            # blank 纯色/黑场保持（不生成）：编译期合成 1 帧纯色 PNG，下游全走 still 板式路径
            png = _blank_frame(sh, project, work, log)
            stills[sh.id] = True
            srcs[sh.id] = str(png)
            src_frames[sh.id] = 0          # 占位：板式帧数=duration_hint，在 4. 填（不参与慢放适配）
            media_sources[sh.id] = {'kind': 'code'}
            continue
        if not sh.source:
            raise CompileError(
                f'镜头 {sh.id} 还没有视频素材（source 为空），无法编译 → 下一步：先 vk submit <画布> 提交生成，'
                f'再 vk collect <画布> 取回生成结果；或在画布里给该镜头的 source 填已有素材路径')
        if is_url_source(sh.source):
            p = media.fetch_url_source(
                sh.source, source_work,
                start=sh.start, end=sh.end, log=log)
        else:
            p = _resolve_source(sh.source, project, repo_root)
            if p is None:
                tried = ' / '.join(str(x) for x in _source_candidates(sh.source, project, repo_root))
                raise CompileError(f'镜头 {sh.id} 的素材文件不存在：{sh.source}（找过：{tried}）'
                                   f' → 把 source 改成存在的路径，或重新取回生成结果')
        media_sources[sh.id] = media_identity(sh.source, p)
        audio_sources[sh.id] = str(p)
        if is_still(p):
            stills[sh.id] = True
            srcs[sh.id] = str(p)
            src_frames[sh.id] = 0          # 占位：配音窗口算出后在 4. 重填（不参与慢放适配）
            continue
        # 帧域必须先归一；画幅适配（等比铺满 + 居中裁切）留给剪辑的同一次编码，
        # 不改变分析用原片，也不提示——尺寸不一致是常态，成片规格由 RenderPlan 决定。
        mi = probe(p)
        want = (project.render.width, project.render.height)
        if sh.id in subtitle_regions:
            from ..subtitles import map_region
            subtitle_regions[sh.id] = map_region(subtitle_regions[sh.id], mi.width, mi.height, *want)
        if mi.fps and abs(mi.fps - fps) > 0.01:
            before = mi.fps
            p = media.normalize_clip(p, source_work, fps=fps, log=log)
            mi = probe(p)
            warnings.append(f'镜头 {sh.id} 的素材是 {before:g}fps，已按 {fps}fps 对齐帧时间轴；'
                            '音频识别仍复用原片结果，无需操作')
        srcs[sh.id] = str(p)
        src_frames[sh.id] = frames_of(p, fps)
        # tts_ref 段的成片音轨就是配音本身（keep_original_ref_audio 1:1 复用）。生成片比配音短，
        # 说明窗口装不下、模型把末字收在边界上（听感 = 最后一句说到一半断了），成片看不出来 →
        # 这里按帧数兜住：差超过 0.15 秒就拦下来重抽。
        if project.voice_mode(sh) == 'tts_ref':
            _ref = work / 'tts' / f'{sh.id}.ref.wav'
            if _ref.exists():
                _take_s = src_frames[sh.id] / fps
                _ref_s = probe(_ref).duration
                if _ref_s - _take_s > 0.15:
                    raise CompileError(
                        f'镜头 {sh.id} 的生成片只有 {_take_s:.2f} 秒，比它的配音 {_ref_s:.2f} 秒短 '
                        f'{_ref_s - _take_s:.2f} 秒：生成窗口装不下这句配音，末字被截在生成窗口边界上'
                        f'（听感就是最后一句说到一半断了，字幕和识别结果都还是全的，只有听才发现）'
                        f' → 该镜 duration 写足 {math.ceil((_ref_s + 0.35) * 2) / 2:.1f} 秒后重新生成这一镜')
        # 直引 broll 素材尾切点守卫：源片尾部 ±8 帧内有切点 = 尾部混进了下一镜头
        # （vk fetch --end 未落在硬切上）→ 叠加窗最后一帧漏出原片另一镜头（闪帧）
        if sh.kind in ('broll', 'empty') and not is_still(p):
            try:
                _n = src_frames[sh.id]
                _cands = [c for c in scene_cut_frames(str(p), work, thr=0.1)
                          if 0 < _n - c * fps <= 8]
                if _cands:
                    warnings.append(
                        f'镜头 {sh.id} 直接使用的素材在结尾 {_n - _cands[0] * fps:.0f} 帧处有一次切镜，'
                        f'尾部可能混进了原片下一个镜头的画面（B-roll 窗口结尾会闪出别的画面）'
                        f' → 用 vk fetch --end 重新截取，让结尾落在切镜处')
            except Exception:
                pass

    # ── 2-3. ASR + 拼音同音判定 + 对齐 ──────────────────────────────
    streams: dict[str, WordStream] = {}
    aligns: dict[str, Alignment] = {}
    homophones: dict[str, Any] = {}
    asr_dir = Path(asr_dir) if asr_dir else (work / 'asr')
    voiced = _h3_voiced_shots(project)
    for sh in voiced:
        side = (asr_sidecars or {}).get(sh.id)
        if side and Path(side).is_file():
            cache = asr_dir / f'{sh.id}.asr.json'
            if cache_is_current(audio_sources[sh.id], side, engine=asr_engine(project.lang)):
                fresh = json.loads(Path(side).read_text(encoding='utf-8'))
                try:
                    write_asr_cache(audio_sources[sh.id], cache, fresh, engine=asr_engine(project.lang))
                except OSError:
                    if not cache_is_current(audio_sources[sh.id], cache, engine=asr_engine(project.lang)):
                        raise
            elif cache.is_file() and cache.read_bytes() == Path(side).read_bytes():
                cache.unlink()  # 旧入口复制过来的失效结果不能通过复制时间被重新信任。
    from ..observability import span
    with span(work, '复用或识别原片音频', 'render'):
        asr_errors = _warm_asr([(audio_sources[sh.id], asr_dir / f'{sh.id}.asr.json')
                               for sh in voiced], lang=project.lang, log=log)
    for sh in voiced:
        cache = asr_dir / f'{sh.id}.asr.json'
        failure = asr_errors.get(str(cache))
        if failure is not None:
            raise CompileError(
                f'镜头 {sh.id} 的原片语音识别失败：{failure}。'
                f'没有逐字时间戳就无法对齐字幕和特效 → 下一步：跑 vk asr <画布> {sh.id} 重新识别') from failure
        st = WordStream.from_asr(sh.id, load_asr_json(cache))
        # 需求 7：拼音判同音 → 自动生成回写 LUT（字幕写回原字，）
        rep = pinyin.analyze(sh.id, sh.text, st.comparison_text, near_writeback=near_writeback)
        lut = list(project.homophone_lut.get(sh.id, ())) + rep.lut
        if lut:
            st = st.apply_lut(lut)
        homophones[sh.id] = rep
        for d in rep.needs_attention:
            warnings.append(f'镜头 {sh.id} 需要人工确认：{d.description} → {d.action}')
        streams[sh.id] = st
        aligns[sh.id] = align(sh.id, sh.text, st)

    # ── 3b. 逐镜转写：每段说的话都留一份原文 ───────────────────────────
    # 口播段上面已按对齐逻辑识别过；客户原片直引段、B-roll 素材段同样要识别——它们的说话
    # 内容不在画布台词里，导出审核材料时只能靠这份文字在历史在投广告里找回原文。识别结果落
    # asr/<镜头>.asr.json，并写进本版本时间线快照（shots[].text）。失败只提示，不拦出片。
    spoken: dict[str, str] = {}

    def _has_audio(path: str) -> bool:
        try:
            return probe(path).has_audio
        except Exception:                                    # noqa: BLE001  探不出来就交给识别自己报
            return False

    todo = [sh for sh in project.shots
            if sh.id in srcs and sh.id not in streams
            and project.voice_mode(sh) != 'tts_broll'   # 配音段的台词就是文案，不比对着画面识别
            and _has_audio(srcs[sh.id])]                # 图片、没音轨的片段：没东西可识别
    asr_errors = _warm_asr([(audio_sources[sh.id], asr_dir / f'{sh.id}.asr.json')
                            for sh in todo], lang=project.lang, log=log)
    for sh in todo:
        cache = asr_dir / f'{sh.id}.asr.json'
        try:
            if str(cache) in asr_errors:
                raise asr_errors[str(cache)]
            text = asr_plain_text(cache)
        except Exception as e:                                   # noqa: BLE001
            text = ''
            warnings.append(f'镜头 {sh.id} 的素材语音识别失败：{e} → 只影响导出审核材料里的原话，'
                            f'不影响出片；需要时补跑 vk asr <画布> {sh.id} 后重新发布')
        if text.strip():
            spoken[sh.id] = text.strip()
            log(f'[asr] 镜头 {sh.id} 素材语音识别完成（{len(text.strip())} 字，供导出审核材料匹配原片原文）')
    for sh in project.shots:
        if spoken.get(sh.id):
            continue
        said = (streams[sh.id].text if sh.id in streams else '') or (sh.text or '')
        if said.strip():
            spoken[sh.id] = said.strip()

    # ── 4. 剪辑 → FrameMap（三级 LUT）+ 配音排轴合流 ────────────────
    takes = dict(takes or {})
    # 成片音轨来自配音的只有 tts_broll 段（画面静音生成、配音铺进去）。tts_ref 段和 native 一样
    # 用 H3 返回的音轨，配音只是生成时的参考音 → 不排轴、不铺配音、不走配音字幕
    need_tts = [sh for sh in project.shots if project.voice_mode(sh) == 'tts_broll']
    layout: VoiceLayout | None = None
    if need_tts:
        missing = [l.id for l in project.tts_beats() if l.id not in takes]
        if missing:
            raise CompileError(
                f'{len(missing)} 句配音还没合成：{"、".join(missing[:6])}{" 等" if len(missing) > 6 else ""}。'
                f'这些镜头的时长由配音决定，缺一句就排不出时间轴 → 下一步：跑 vk tts <画布>')
        # 排轴要先知道画面实测帧数（tts_ref 段视频定长、tts_broll 段要算慢放系数）
        layout = plan_windows(project, takes, fps=fps, source_frames=src_frames)
        for w in layout.warnings:
            warnings.append(w)

    maps: dict[str, FrameMap] = {}
    for sh in project.shots:
        if stills.get(sh.id):
            # 板式镜头：帧数=配音窗口（tts_broll）或 duration_hint（silent/native），恒等映射不变速
            if project.voice_mode(sh) == 'tts_broll' and layout is not None:
                n = layout.window_of(sh.id).out_frames
            else:
                n = max(1, int(round(shot_order_seconds(project, sh) * fps)))
            maps[sh.id] = FrameMap.identity(sh.id, n)
            continue
        n = src_frames[sh.id]
        runs = _kept_runs(project, sh, n, fps, aligns.get(sh.id), srcs[sh.id], log=log)
        sp = project.edit.speed_per_shot.get(sh.id, project.edit.speed)
        if (sh.id in project.edit.speed_target
                and sh.id not in project.edit.speed_per_shot):
            # 目标成片秒数（意图）→ 实测 kept 帧现算倍率（重生成免手调）
            kept = sum(b - a for a, b in runs) or n
            target_frames = max(1, int(round(float(project.edit.speed_target[sh.id]) * fps)))
            sp2 = kept / target_frames
            if sp2 < 1.0:
                warnings.append(f'镜头 {sh.id} 的素材剪后 {kept / fps:.1f} 秒，短于目标 '
                                f'{project.edit.speed_target[sh.id]} 秒；不做慢放，按原速播放，'
                                f'这段会比目标短 → 想补足时长可重新生成更长的素材')
                sp = 1.0
            elif sp2 > 1.25 and project.voice_mode(sh) != 'tts_broll':
                take_s = kept / fps
                sp = 1.25
                want = max(1, int(round(target_frames * sp)))
                delta = kept - want
                if delta > 0:
                    runs = list(runs)
                    left = delta
                    while left > 0 and runs:
                        a, b = runs[-1]
                        cut = min(b - a, left)
                        b -= cut
                        left -= cut
                        if b - a <= 0:
                            runs.pop()
                        else:
                            runs[-1] = (a, b)
                    kept = sum(b2 - a2 for a2, b2 in runs)
                warnings.append(f'镜头 {sh.id} 的素材剪后 {take_s:.1f} 秒，超过目标 '
                                f'{project.edit.speed_target[sh.id]} 秒，需要 {sp2:.2f} 倍速才放得下，'
                                f'超过 1.25 倍上限 → 已按 1.25 倍速播放并截断尾部 {delta / fps:.1f} 秒；'
                                f'尾部有重要内容时请缩短台词或调大 speed_target')
            else:
                sp = round(sp2, 6)
            log(f'[compile] 镜头 {sh.id} 目标时长 {project.edit.speed_target[sh.id]} 秒（speed_target），'
                f'素材剪后 {kept / fps:.1f} 秒，按 {sp:.3f} 倍速播放')
        if layout is not None and project.voice_mode(sh) == 'tts_broll':
            # 音频定长：画面变速去贴窗口（慢放填窗 / 加速塞进窗）
            # 只在这一处算变速倍率；layout 只说「窗口多少帧」，不碰 ffmpeg（坑①）
            win = layout.window_of(sh.id).out_frames
            kept = sum(b - a for a, b in runs) or n
            sp = _fit_speed(sh.id, kept, win, project.tts, warnings)
        maps[sh.id] = FrameMap(shot=sh.id, source_frames=n, kept_runs=runs, speed=sp)

    order = [s.id for s in project.timeline_shots()]
    tb = Timebase(fps=fps, maps=maps, order=order)
    total = tb.total_frames
    target = project.edit.duration_target
    if target is not None:
        delta = total / fps - target
        if abs(delta) > 1 / fps:
            warnings.append(f'成片时长 {total / fps:.2f} 秒，目标 {target:.2f} 秒（偏差 {delta:+.2f} 秒）'
                            ' → 核对素材切点与逐镜 speed_target')
    log(f'[compile] 时间轴：{len(order)} 个镜头，共 {total} 帧（{total / fps:.1f} 秒）'
        + (f'，按 {len(takes)} 句配音排好时长' if layout else ''))
    if layout is not None:
        # 坑②：按**实测 output_frames** 重建偏移，layout 与 Timebase 对齐到同一真源
        layout = relayout_from_measured(layout, {s: maps[s].output_frames for s in order})
        if abs(layout.total_frames - total) > 0:
            raise CompileError(
                f'配音排轴算出 {layout.total_frames} 帧，与时间轴 {total} 帧不一致，已停止编译'
                f' → 这是工具内部问题，请把此报错转给开发排查')

    compiled_shots = [
        CompiledShot(shot=sh, src=srcs[sh.id],
                     # 板式镜头：probe 拿不到有意义的帧数（图只有 1 帧），报窗口帧数
                     source_frames=maps[sh.id].source_frames,
                     framemap=maps[sh.id], start=tb.start_of(sh.id) if sh.id in order else -1,
                     end=tb.end_of(sh.id) if sh.id in order else -1,
                     stream=streams.get(sh.id), alignment=aligns.get(sh.id),
                     homophone=homophones.get(sh.id),
                     planned_cuts=_planned_cut_bounds(project, sh),
                     asr_text=spoken.get(sh.id, ''))
        for sh in project.shots]

    if layout is not None:
        _warm_asr([(takes[p.beat_id].file, asr_dir / f'{p.beat_id}.tts.asr.json')
                   for sh in project.shots
                   if project.voice_mode(sh) == 'tts_broll' and sh.id in maps
                   for p in layout.places if p.shot == sh.id and p.beat_id in takes],
                  lang=project.lang)
        for sh in project.shots:
            if project.voice_mode(sh) != 'tts_broll' or sh.id not in maps:
                continue
            places = [p for p in layout.places if p.shot == sh.id]
            if not places:
                continue
            words: list[Word] = []
            raw_texts: list[str] = []
            failed = False
            for p in places:
                cache = asr_dir / f'{p.beat_id}.tts.asr.json'
                try:
                    segs = transcribe(takes[p.beat_id].file, cache=cache, engine=asr_engine(project.lang))
                except Exception as e:                            # noqa: BLE001
                    warnings.append(f'镜头 {sh.id} 的配音语音识别失败（{e}），这段不能用 word() 按词定位特效'
                                    f' → 改用 shot_at() 按镜头定位')
                    failed = True
                    break
                delta = (p.start - tb.start_of(sh.id)) / fps
                st = WordStream.from_asr(p.beat_id, segs)
                raw_texts.append(st.comparison_text)
                words += [Word(w.text, w.start + delta, w.end + delta) for w in st.words]
            if failed or not words:
                continue
            combined = WordStream(shot=sh.id, words=words, raw_text='，'.join(raw_texts))
            rep = pinyin.analyze(sh.id, project.text_of(sh), combined.comparison_text,
                                 near_writeback=near_writeback)
            lut = list(project.homophone_lut.get(sh.id, ())) + rep.lut
            if lut:
                combined = combined.apply_lut(lut)
            try:
                aligns[sh.id] = align(sh.id, project.text_of(sh), combined)
            except AsrError as e:
                # 配音=台词的 TTS，文案即真源；外语 TTS 的 ASR 回读噪声大（es 尤甚），
                # 对位失败只降级词锚，不拦片
                warnings.append(f'镜头 {sh.id} 的配音没法逐字对齐（{e}）→ 这段不能用 word() 按词定位特效，'
                                f'改用 shot_at() 按镜头定位')
                continue
            log(f'[compile] 镜头 {sh.id} 配音逐字对齐完成（{len(words)} 字），可以用 word() 按词定位特效')

    # ── 5-6. 锚点解析（唯一实现，预览窗口复用同一函数 —— 见 pipeline/preview.py）
    cut_cache: dict[str, list[float]] = {}

    def resolve(a: Anchor) -> int:
        return resolve_anchor(a, tb=tb, aligns=aligns, total=total, srcs=srcs,
                              work=work, planned_cuts={c.shot.id: c.planned_cuts
                                                        for c in compiled_shots},
                              cut_cache=cut_cache, log=log)

    legacy_tl = None
    if project.meta.get('legacy_tl'):
        legacy_tl = _resolve_legacy_tl(project.meta['legacy_tl'], resolve, tb, total, fps, log)

    # 单通道（VK-CH1 收敛完成）：全部特效都是 TSX 件，不再有 JS/TSX 之分与混用 guard。
    # 有特效 → 必建 vkfx（scene 由 TSX bundle 渲）；舞台引擎由 stage_engine 按 kind 集判定。
    _kinds = {f.kind for f in project.fx}
    _tsx_channel = bool(_kinds)
    # 工单级自定义特效（job-local jsx/tsx）：guard 已报过，这里双闸再断言一次。
    job_fx, _job_errs = collect_job_fx(project, repo_root)
    for _m in _job_errs:
        raise CompileError(_m)
    _job_kinds = {j.kind for j in job_fx}

    events: list[CompiledFx] = []
    # broll 吸附锚点集：a-roll 机内切（scene 检测经 frame map 映射到输出帧）
    # + 段切换点（各时间轴段 start）+ 0/总长；broll_snap=0 不建
    snap_thr_f = round(project.edit.broll_snap * fps)
    bnds: list[int] = []
    edge_cuts: dict[str, list[int]] = {}   # 段 → 段内输出帧机内切（低阈值，边缘守卫用）
    if snap_thr_f > 0:
        _b: set[int] = {0, total}
        for sh in project.shots:
            if sh.id not in order or sh.kind in ('broll', 'blank'):
                continue
            _b.add(tb.start_of(sh.id))
            for _t in scene_cut_frames(srcs[sh.id], work, thr=0.3):
                _b.add(tb.frame_of(sh.id, _t))
        bnds = sorted(_b)
        log(f'[compile] 找到 {len(bnds)} 个切镜点（含机内切和镜头衔接处），'
            f'B-roll 窗口离切镜点 {project.edit.broll_snap:g} 秒以内会自动对齐过去')
        if any(f.kind == 'broll' for f in project.fx):
            for sh in project.shots:
                if sh.id not in order or sh.kind in ('broll', 'blank'):
                    continue
                _lc = {tb.frame_of(sh.id, _t) - tb.start_of(sh.id)
                       for _t in scene_cut_frames(srcs[sh.id], work, thr=0.1)}
                if _lc:
                    edge_cuts[sh.id] = sorted(_lc)
            if edge_cuts:
                log(f'[compile] 另在 {len(edge_cuts)} 个镜头里检出 {sum(len(v) for v in edge_cuts.values())} 个'
                    f'不明显的切镜点，用于防止 B-roll 窗口边缘漏出别的画面')
    _pip_auto_geom: dict | None = None      # 惰性单例：pip geom='auto' 人脸实测（多 pip Fx 共享）
    for fx in project.fx:
        s = resolve(fx.start)
        if fx.end is not None:
            e = resolve(fx.end)
        elif fx.kind == 'broll':
            e = s + math.ceil(float(fx.duration) * fps - 1e-6)
        else:
            e = s + int(round(float(fx.duration) * fps))
        e = max(s + 1, min(total, e))
        data = dict(fx.data)
        # legacy manifest 注入（'@legacy' 标记，）：画布文件只写锚点，
        # 帧域 manifest 由编译期实测时间轴解析（重生成免手调）
        if data.get('tl') == '@legacy':
            if legacy_tl is None:
                raise CompileError(
                    f'特效 {fx.id} 的 data.tl 写了 @legacy，但画布 meta["legacy_tl"] 没有填'
                    ' → 在 meta["legacy_tl"] 写锚点清单：events=[{id,kind,at:word()/shot_at()/cut_at(),dur,…}] '
                    '+ t0={展示名: 镜头 id}')
            data['tl'] = legacy_tl
        if fx.kind == 'pip' and data.get('geom') == 'auto':
            # 自动人脸几何：逐 talk 段机内切中点 face-detect（缓存在
            # work/face_cache.json），重生成自动跟新 take；替代手测 TL segments.face
            if _pip_auto_geom is None:
                _pip_auto_geom = _auto_pip_geom(project, srcs, work, cut_cache, fps, log)
            data['geom'] = _pip_auto_geom
        # 内部锚点 → 窗内相对帧（具名元素跟说出点）；
        # 静态数（int/float）= 原版 TSX 组件的编舞节拍，直接透传（原版 timeline 同值）
        for name, anc in fx.beats.items():
            data[name] = anc if isinstance(anc, (int, float)) else resolve(anc) - s
        # progressrail：c1..cN 节拍 = 第 i 章点亮时刻（回写全片绝对帧，组件拿 ctx.frame 比对）
        if fx.kind == 'progressrail':
            for i, ch in enumerate(data.get('chapters') or [], start=1):
                k = f'c{i}'
                if k in data:
                    ch['at'] = s + data.pop(k)
        if fx.kind == 'broll' and data.get('shot'):
            _sr = data['shot']
            if _sr not in srcs:
                raise CompileError(
                    f'特效 {fx.id} 的 data.shot={_sr!r} 不在镜头列表里'
                    f' → B-roll 引用生成的镜头时，data.shot 要写该镜头的 id')
            # 用未钳制的意图窗判断（e 已钳到 total，会掩盖超窗）；帧数口径与
            # 上方 ceil 一致，否则整帧窗恰好卡在素材长度时漏炸
            _win = (math.ceil(float(fx.duration) * fps - 1e-6)
                    if fx.duration is not None else e - s)
            if _win > src_frames[_sr]:
                raise CompileError(
                    f'特效 {fx.id} 的显示窗口 {_win / fps:.2f} 秒，超出 broll 素材 {_sr} 的实际时长 '
                    f'{src_frames[_sr] / fps:.2f} 秒，渲染时会缺帧'
                    f' → 缩短该特效的 duration，或重新生成更长的 B-roll')
            _seg = project.meta.get('vkfx_seg_prefix', f'{project.job.lower()}/')
            data['src'] = f'{_seg}{_sr}.mp4' if _tsx_channel else srcs[_sr]
        if fx.kind == 'tkcaption' and data.get('shot') and not data.get('words'):
            _cs = data.pop('shot')
            _sh = next((x for x in project.shots if x.id == _cs), None)
            _txt = ' '.join(c.text for c in _sh.cuts if c.text) if _sh and _sh.cuts else (_sh.text if _sh else '')
            data['words'] = _caption_words(fx.id, _cs, _txt, aligns, tb, s, e, fps)   # 机内切台词以空格相接，防跨句粘词
        def _uri(fld: str, v: str) -> str:
            if not v.strip():
                return v   # 空串是「不显示」，不是路径；按路径解析会命中仓库根、把 file:// 写进文字字段
            # vault 生成图直引：'img:图名'/'persona:/scene:/prop:图名'
            # → _inject_sources 回填的 project.meta['vk_images'] 唯一活动 take
            _m = re.match(r'^(?:img|persona|scene|prop):(.+)$', v)
            if _m:
                _p = (project.meta.get('vk_images') or {}).get(_m.group(1))
                if not _p:
                    raise CompileError(
                        f'特效 {fx.id} 的 {fld}={v!r} 引用的生成图片还不存在'
                        f' → 先 vk submit <画布> 生成图片、vk collect <画布> 取回后再渲染；'
                        f'当前已有的图片：{"、".join(sorted(project.meta.get("vk_images") or {})) or "无"}')
                return Path(_p).resolve().as_uri()
            for cand in asset_candidates(v, repo_root=repo_root, assets_root=project.assets_root,
                                         data_dir=project.meta.get('_data_dir', '')):
                if Path(cand).exists():
                    return Path(cand).resolve().as_uri()
            # 图片字段找不到文件时浏览器只画空框，check 与渲染都不会报错，必须在这里拦下
            if (fx.kind in fx_kinds() and fld in spec(fx.kind).needs_assets
                    and re.search(r'\.(jpe?g|png|webp|gif)$', v, re.I)
                    and not re.match(r'^(https?|data):', v)):
                raise CompileError(
                    f'特效 {fx.id} 的图片 {fld}={v!r} 找不到文件，渲染出来会是空框'
                    f' → 改成仓库相对路径或本单 assets/ 下实际存在的图片')
            return v

        for fld in (spec(fx.kind).needs_assets if fx.kind in fx_kinds() else list(data.keys())):
            v = data.get(fld)
            # 跳过 URI 化：'src'（仅 broll）与 'bg_video'（任意 kind）—— 都是 ffmpeg 侧
            # Insert 的素材路径；其余 fx 的 src 是图形层图片，必须 URI 化
            if fld == 'bg_video' or (fld == 'src' and fx.kind == 'broll'):
                continue
            if isinstance(v, str) and not v.startswith('file:'):
                data[fld] = _uri(fld, v)
            elif isinstance(v, list) and fx.kind in fx_kinds() and fld in spec(fx.kind).needs_assets:   # 图片列表字段（tkcart.imgs）
                data[fld] = [_uri(fld, x) if isinstance(x, str) and not x.startswith('file:') else x for x in v]
        spd = 1.0
        if fx.kind == 'broll' and bnds:
            # b-roll 分镜吸附（，默认开）：开始优先吸附 a-roll 切点，
            # 结束后阈值内遇切点 → 裁多余 / 整体慢放延到切点
            if data.get('shot'):
                _avail = src_frames[data['shot']]
            else:
                _sp = _broll_src_path(data, project, repo_root, assets, _tsx_channel)
                if _sp is None:
                    log(f'[broll-snap] B-roll {fx.id} 的素材 {data["src"]} 没找到，窗口不做切镜对齐')
                    _sp = None
                _avail = media.frames_of(_sp, fps) if _sp else 0
            s0, e0 = s, e
            s, e, spd = (snap_broll_window(s, e, bnds, thr=snap_thr_f, src_frames=_avail,
                                           fps=fps, log=log)
                         if _avail else (s, e, 1.0))
            if (s, e, spd) != (s0, e0, 1.0):
                log(f'[broll-snap] B-roll {fx.id} 窗口 {s0 / fps:.2f}–{e0 / fps:.2f} 秒'
                    f' 已对齐到切镜点 {s / fps:.2f}–{e / fps:.2f} 秒'
                    + (f'，素材按 {spd:g} 倍速播放' if spd != 1.0 else ''))
            if _avail and edge_cuts:
                # 边缘切点守卫：补全局检测（thr=0.3）漏掉的低分硬切，
                # 窗边 ±2 帧内的切点精确吸到切点帧——broll 窗边不漏 a-roll 帧。
                s, e, spd = guard_broll_edges(s, e, avail=_avail, spd_in=spd,
                                              fps=fps, tb=tb, total=total,
                                              edge_cuts=edge_cuts, log=log, fxid=fx.id)
        events.append(CompiledFx(id=fx.id, kind=fx.kind,
                                 layer=fx.layer or (layer_of(fx.kind)
                                                    if fx.kind in fx_kinds() else 'overlay'),
                                 start=s, end=e, data=data, speed=spd))

    _brs = [ev for ev in events if ev.kind == 'broll']
    _order = {id(ev): i for i, ev in enumerate(events)}
    for _lay in {ev.layer for ev in _brs}:
        _grp = sorted((ev for ev in _brs if ev.layer == _lay),
                      key=lambda ev: (ev.start, _order[id(ev)]))
        for _a, _b in zip(_grp, _grp[1:]):
            if _a.end > _b.start >= _a.start:
                _ov = _a.end - _b.start
                _a.end = _b.start
                log(f'[broll-merge] B-roll {_a.id} 与 {_b.id} 重叠 {_ov} 帧，'
                    f'已把 {_a.id} 的结尾裁到 {_b.id} 开始处（第 {_b.start} 帧）')
    events = [ev for ev in events if ev.kind != 'broll' or ev.end > ev.start]

    # ── 7. 字幕（代码固定分块）──────────────────────────────────────
    subs: list[SubLine] = []
    subs_suppressed: list[SubLine] = []
    # 字幕点位/字号：画布写的是 720×1280 设计稿口径，这里按画幅换算成成片像素
    spx = project.subtitle.resolved(project.render)
    if spx.enabled:
        if spx.legacy_file:
            # 预建字幕轨直通（legacy/GT）：旧管线已优化好的字幕原样进片，不重走分块。
            # 行可能跨段（原版分块不认段边界）→ 逐字回读按段比对会误报 → legacy 豁免（原版轨已过原版 QC）
            _lf = Path(spx.legacy_file)
            if not _lf.is_absolute():
                _lf = Path(project.meta.get('_data_dir', '')) / _lf
            _legacy = json.loads(_lf.read_text(encoding='utf-8'))
            for _row in _legacy:
                _a, _b = int(_row['start']), int(_row['end'])
                if _a >= _b or _a >= total:
                    continue
                subs.append(SubLine(text=_row['text'], start=_a, end=min(_b, total),
                                    shot=str(_row.get('seg', '?')),
                                    font_size=spx.font_size))
            log(f'[compile] 字幕：直接使用预制字幕文件 {spx.legacy_file}，'
                f'共 {len(subs)} 行（不做逐字核对）')
        elif spx.chunked_file:
            # 预建分块·时间自动：行文本 = GT 定块，字级 ASR 时间自动重算
            # （逐行在 shot 文案里定位 → 与 build_lines 同一时间源；重生成免手调）
            _cf = Path(spx.chunked_file)
            if not _cf.is_absolute():
                _cf = Path(project.meta.get('_data_dir', '')) / _cf
            if not _cf.exists():
                raise CompileError(f'字幕分块文件 SubtitlePolicy.chunked_file 找不到：{_cf} → 改成存在的路径')
            _rows = json.loads(_cf.read_text(encoding='utf-8'))
            for _row in _rows:
                _sid = str(_row.get('shot') or _row.get('seg') or '')
                _al = aligns.get(_sid)
                if _al is None:
                    raise CompileError(
                        f'字幕分块文件里的「{_row.get("text")}」标的镜头 {_sid!r} 不是口播镜头'
                        '（没有语音识别结果，算不出显示时间）→ 改成正确的口播镜头 id')
                _t = pinyin.norm(_row['text'])
                _pos = _al.script.find(_t)
                if _pos < 0:
                    raise CompileError(
                        f'字幕分块文件里的「{_row["text"]}」不在镜头 {_sid} 的文案里'
                        ' → 分块文字必须逐字取自口播原文')
                _a, _ = _al.time_of_char(_pos)
                _, _b = _al.time_of_char(_pos + len(_t) - 1)
                if _b <= _a:
                    continue
                _f0 = tb.frame_of(_sid, _a)
                _f1 = tb.frame_of(_sid, _b + float(spx.line_pad))
                _min_f = max(int(round(float(spx.min_line_dur) * fps)),
                             int(round(len(_t) * float(spx.per_char_dur) * fps)))
                _f1 = max(_f1, _f0 + _min_f)
                # 台词 【】 高亮（定块行同样认 Shot.hl_spans；_pos 与 subtitle.norm 同域）
                _sh = project.shot_map[_sid]
                _hl, _full = line_marks(_row['text'], _pos,
                                        norm_spans(_sh.text, _sh.hl_spans),
                                        tuple(spx.highlight))
                _fs = fit_font_size(_row['text'], spx,
                                    project.render.width - 2 * spx.side_margin,
                                    scale=HL_FULL_SCALE if _full else 1.0,
                                    hl=() if _full else _hl)
                _chars = char_frames(_row['text'], _pos,
                                     lambda k, _s=_sid, _al=_al: tb.frame_of(_s, _al.time_of_char(k)[0]))
                subs.append(SubLine(text=_row['text'], start=_f0, end=_f1, shot=_sid,
                                    font_size=_fs, hl=_hl, full=_full, chars=_chars,
                                    words=line_words(_row['text'])))
            subs = finalize(subs, total_frames=total, policy=spx)
            log(f'[compile] 字幕：按分块文件 {spx.chunked_file} 共 {len(subs)} 行，'
                f'显示时间按当前素材的语音识别自动计算')
        else:
            # 原声段与配音段同一条字幕链：台词分块 + 逐字对齐的字时间。
            # 配音段的对齐已在上面按全片输出时间算好，不再过素材变速，所以用恒等帧映射。
            tts_shots = [sh for sh in project.shots
                         if layout is not None and project.voice_mode(sh) == 'tts_broll'
                         and sh.id in aligns and sh.id in maps]
            for sh in _h3_voiced_shots(project) + tts_shots:
                _ends, _acc = [], 0
                for _c in sh.cuts:
                    _acc += len(_c.text)
                    _ends.append(_acc)
                fm = maps[sh.id]
                if sh in tts_shots:
                    fm = FrameMap.identity(sh.id, fm.output_frames)
                subs += build_lines(shot=sh.id, script_text=sh.text, align=aligns[sh.id],
                                    framemap=fm, shot_start=tb.start_of(sh.id), fps=fps,
                                    policy=spx, canvas_width=project.render.width,
                                    hl_spans=sh.hl_spans, cut_ends=tuple(_ends))
            if layout is not None:
                # 配音没法逐字对齐时（外语配音的识别噪声大）退回按字数在该句实测时长内摊
                done = {sh.id for sh in tts_shots}
                subs += _tts_subs(project, layout, fps=fps, skip=done)
            subs = finalize(subs, total_frames=total, policy=spx)
        # 期望表统一走 Project.text_of（两种范式的唯一出口）
        expect = {s.id: project.text_of(s) for s in project.spoken_shots()}
        supp = list(dict.fromkeys(spx.suppress or ()))
        if supp:
            _sset = set(supp)
            _drop = [s for s in subs if s.text in _sset]
            subs_suppressed.extend(_drop)
            subs = [s for s in subs if s.text not in _sset]
            for s in sorted(_drop, key=lambda x: x.start):
                exp = expect.get(s.shot, '')
                expect[s.shot] = remove_chunk(exp, s.text)
            log(f'[compile] 字幕：按 SubtitlePolicy.suppress 隐藏了 {len(_drop)} 行：'
                + '、'.join(f'「{s.text}」' for s in _drop))
        if spx.suppress_dup_flower and subs:
            _fw: list[tuple[int, int, str]] = []
            for _e in events:
                for _t in _flower_dup_texts(_e.kind, _e.data or {}):
                    _fw.append((_e.start, _e.end, _t))
            if _fw:
                subs, _auto = dedup_flower_subs(subs, _fw)
                if _auto:
                    subs_suppressed.extend(_auto)
                    for s in sorted(_auto, key=lambda x: x.start):
                        exp = expect.get(s.shot, '')
                        expect[s.shot] = remove_chunk(exp, s.text)
                    log(f'[compile] 字幕：{len(_auto)} 行与同时出现的花字内容重复，已自动隐藏：'
                        + '、'.join(f'「{s.text}」' for s in _auto))
        if spx.legacy_file:
            log(f'[compile] 字幕共 {len(subs)} 行（预制字幕文件，不做逐字核对）')
        else:
            bad = verbatim_check(expect, subs)
            if bad:
                raise CompileError('字幕和口播文案逐字核对不一致（分行时丢了字或顺序错乱），已停止编译：\n  '
                                   + '\n  '.join(bad)
                                   + '\n→ 这是工具内部问题，请把此报错转给开发排查')
            log(f'[compile] 字幕共 {len(subs)} 行，已逐字核对与文案一致')
        if subtitle_regions:
            from ..subtitles import apply_region
            for _line in subs:
                if _line.shot in subtitle_regions:
                    _region = subtitle_regions[_line.shot]
                    apply_region(_line, _region, project.render.width, project.render.height)
                    if any(abs(a - b) > .001 for a, b in zip(_region, _line.region)):
                        _msg = f'镜头 {_line.shot} 的原位字幕区域侵入安全边或警示带，已平移避让'
                        if _msg not in warnings:
                            warnings.append(_msg)
        events.append(CompiledFx(
            id='subtitle', kind='subtitle', layer='hud', start=0, end=total,
            data={'lines': [{'text': s.text, 'start': s.start, 'end': s.end,
                             'font_size': s.font_size,
                             **({'region': list(s.region)} if s.region is not None else {}),
                             **({'hl': s.hl, 'full': s.full} if s.hl else {}),
                             **({'chars': s.chars, 'words': s.words}
                                if preset_of(spx)['karaoke'] and s.chars else {})} for s in subs],
                  'bottom': spx.bottom, 'margin': spx.side_margin,
                  'style': spx.style, 'highlight': list(spx.highlight)}))

    # ── 画面指令 ────────────────────────────────────────────────
    # 转场：只挂在「下一镜也在成片里」的镜上；末镜的 transition_out 无处可转，丢弃并记 WARN。
    _order_idx = {sid: i for i, sid in enumerate(order)}
    for _i, _sh in enumerate(project.shots):
        if _sh.transition_out and _sh.id in _order_idx \
                and _order_idx[_sh.id] + 1 >= len(order):
            warnings.append(f'镜头 {_sh.id} 是最后一个镜头，它的转场 transition_out={_sh.transition_out!r} '
                            f'没有下一个镜头可以转，已忽略 → 要转场请写在倒数第二个镜头上')
    cuts = [ShotCut(shot=sh.id, src=srcs[sh.id], kept_runs=maps[sh.id].kept_runs,
                    speed=maps[sh.id].speed, out_frames=maps[sh.id].output_frames,
                    mute=sh.mute,
                    still=stills.get(sh.id, False),
                    trans_out=(sh.transition_out
                               if sh.transition_out and sh.id in _order_idx
                               and _order_idx[sh.id] + 1 < len(order) else ''),
                    trans_frames=(sh.transition_frames or project.render.transition_frames)
                    if sh.transition_out else 0)
            for sh in project.shots if sh.id in order]
    views = _views_from_meta(project, tb, total, srcs=srcs, work=work,
                             planned_cuts={c.shot.id: c.planned_cuts for c in compiled_shots},
                             cut_cache=cut_cache, log=log)
    _pips = sorted((e for e in events if e.kind == 'pip' and (e.data or {}).get('chain', True)),
                   key=lambda x: x.start)
    for _a, _b in zip(_pips, _pips[1:]):
        if 0 < _b.start - _a.end <= int(round(0.5 * fps)):
            log(f'[pip-chain] 画中画 {_a.id} 延长 {(_b.start - _a.end) / fps:.2f} 秒接到 {_b.id}，'
                f'两个小窗连续显示不闪断')
            _a.end = _b.start
    inserts = _inserts(project, events, srcs, assets, fps, compiled_shots,
                       repo_root=repo_root, tsx_channel=_tsx_channel)

    _emb = (Path(state_dir) if state_dir else work) / 'embedded_subs.json'
    _sub_ev = next((e for e in events if e.id == 'subtitle'), None)
    if _sub_ev is not None and _emb.exists():
        try:
            _emb_rows = {r.get('shot'): r for r in
                         json.loads(_emb.read_text(encoding='utf-8')).get('rows', [])}
        except Exception:
            _emb_rows = {}
        for _sh in project.shots:
            _r = _emb_rows.get(_sh.id)
            if not _r or not _r.get('hit') or _sh.subs is not None:
                continue   # 没扫到 / subs 已显式指定（True=尊重常开，False=已关）
            if _sh.kind == 'talk' and _sh.id in order and project.text_of(_sh):
                _sh.subs = False
                warnings.append(f'镜头 {_sh.id} 的口播画面里检测到画面自带的字幕（内嵌字幕），'
                                f'已自动关闭这段的后期字幕（subs=False），避免两层字幕叠在一起'
                                f' → 如仍要后期字幕，在该镜头设 subs=True')

    _sub_ev = next((e for e in events if e.id == 'subtitle'), None)
    if _sub_ev is not None:
        _suppress: list[list[int]] = []
        for _sh in project.shots:
            if _sh.subs is not False or _sh.id not in order:
                continue
            _segs = [(tb.start_of(_sh.id), tb.end_of(_sh.id))]
            # 全屏覆盖 = broll 插入 + full 层图文屏（doc/quote/infoscreen…）——
            # 这些窗口里 a-roll 被盖住，烧字不可见，后期字幕照常
            _covers = ([(i.start, i.end) for i in inserts if i.kind == 'broll']
                       + [(e.start, e.end) for e in events if e.layer == 'full']) if _sh.kind == 'talk' else []
            for _a0, _b0 in _covers:
                _nxt: list[tuple[int, int]] = []
                for _a, _b in _segs:
                    if _b0 <= _a or _a0 >= _b:
                        _nxt.append((_a, _b))
                        continue
                    if _a0 > _a:
                        _nxt.append((_a, _a0))
                    if _b0 < _b:
                        _nxt.append((_b0, _b))
                _segs = _nxt
            _suppress += [[_a, _b] for _a, _b in _segs if _b - _a > 2]
        if _suppress:
            _sub_ev.data['suppress'] = _suppress
            log(f'[compile] {len(_suppress)} 个时间段不显示后期字幕（这些镜头设了 subs=False）')

    # ── 7.6 TSX 通道 scene 数据（特效层 = 原版组件 DOM 渲染；从
    #    视频贴片 broll 走 ffmpeg insert，DOM 不再挂 <video>）──
    vkfx: dict | None = None
    if _tsx_channel:
        static_map: dict[str, str] = {}
        for _name, _rel in (project.meta.get('vkfx_static') or {}).items():
            if _rel == '_transparent':
                static_map[_name] = (ASSETS / 'transparent.png').resolve().as_uri()
                continue
            _p = _resolve_source(_rel, project, repo_root) or (repo_root / _rel)
            static_map[_name] = Path(_p).resolve().as_uri()
        from ..fonts import font_file, font_files
        static_map.update({f'fonts/{name}': path.resolve().as_uri()
                           for name, path in font_files(repo_root).items()})
        static_map['fonts/VKSans'] = font_file('NotoSansSC.ttf', repo_root).resolve().as_uri()
        _seg_prefix = project.meta.get('vkfx_seg_prefix', f"{project.job.lower()}/")
        for c in compiled_shots:
            if c.src:
                static_map[f"{_seg_prefix}{c.shot.id}.mp4"] = Path(c.src).resolve().as_uri()
        _suppress = list((_sub_ev.data.get('suppress') or []) if _sub_ev is not None else [])
        # 水印数据驱动：brand 存在=受控模式（''=隐藏，缺省键=原版硬编码）；
        # ai_banner=底部通栏 AI 标识（与 JS 通道 overlays.js 同式）
        _wm = next((e for e in events if e.kind == 'watermark'), None)
        _fk = project.meta.get('vkfx_faces') or {}
        _segments = []
        for c in compiled_shots:
            _seg = {'id': c.shot.id, 'start': c.start, 'end': c.end,
                    'src': f"{_seg_prefix}{c.shot.id}.mp4",
                    'face': (project.meta.get('vkfx_face') or {}).get(c.shot.id,
                                                                      {'cx': 384, 'cy': 430, 'w': 300, 'h': 400})}
            if c.shot.id in _fk:     # 段内多 face 子窗（legacy/GT：原版 Host 逐帧查 face）
                _seg['faces'] = _fk[c.shot.id]
            _segments.append(_seg)
        vkfx = {
            'static': static_map,
            'engine': stage_engine(_kinds, vk_compat=_job_kinds),
            'no_video': int(project.meta.get('vkfx_no_video', 0)),
            'subs': [{'text': s.text, 'startMs': s.start / fps * 1000,
                      'endMs': s.end / fps * 1000, 'timestampMs': s.start / fps * 1000,
                      'confidence': None,
                      # 高亮/原位行带字号；其余保持存量组件口径。
                      **({'region': list(s.region), 'font_size': s.font_size} if s.region is not None else {}),
                      **({'hl': s.hl, 'full': s.full, 'font_size': s.font_size}
                         if s.hl else {})} for s in subs],
            'hideIn': _suppress,
            'segments': _segments,
            # 工单级自定义特效（bundle 期 esbuild 生成 entry 并入舞台组件表；
            # jobFull = classic 舞台压暗跟随的全屏件）
            'job_fx': [{'kind': j.kind, 'module': str(j.module), 'export': j.export}
                       for j in job_fx],
        }
        if job_fx:
            for j in job_fx:
                _s, _m, _w = contract_of(j.module)
                if _m.get(j.export, {}).get('full'):
                    vkfx.setdefault('jobFull', []).append(j.kind)
            log(f'[compile] 使用工单目录里的自定义特效 {len(job_fx)} 个：'
                + '、'.join(f'{j.kind}（{j.module.name} 的 {j.export} 组件）' for j in job_fx))
        if 'vkfx_chapterFadeIn' in (project.meta or {}):
            vkfx['chapterFadeIn'] = int(project.meta['vkfx_chapterFadeIn'])
        #  去硬编码：字幕高亮词表数据化（meta.vkfx_highlight → timeline.highlight →
        # scene.py → FXStage hud.subtitle → CaptionTrack.highlight；缺省=不高亮）
        if project.meta.get('vkfx_highlight'):
            vkfx['highlight'] = [str(w) for w in project.meta['vkfx_highlight']]
        if _wm is not None:
            # watermark 事件存在即受控模式：data 缺 brand 键时缺省 ''（隐藏角标），
            # 不回退 j061 manifest 的品牌数据（否则别的工单品牌会烧进本片）
            vkfx['brand'] = (_wm.data or {}).get('brand', '')
            if (_wm.data or {}).get('ai_banner'):
                vkfx['aiBanner'] = _wm.data['ai_banner']
        log(f"[compile] 特效图层数据已准备：素材 {len(static_map)} 个，镜头 {len(compiled_shots)} 个，"
            f"字幕 {len(subs)} 行")
    else:
        vkfx = {
            'static': {},
            'engine': stage_engine(set(), vk_compat=_job_kinds),
            'no_video': int(project.meta.get('vkfx_no_video', 0)),
            'subs': [{'text': s.text, 'startMs': s.start / fps * 1000,
                      'endMs': s.end / fps * 1000, 'timestampMs': s.start / fps * 1000,
                      'confidence': None,
                      **({'region': list(s.region), 'font_size': s.font_size} if s.region is not None else {}),
                      **({'hl': s.hl, 'full': s.full, 'font_size': s.font_size}
                         if s.hl else {})} for s in subs],
            'hideIn': list((_sub_ev.data.get('suppress') or []) if _sub_ev is not None else []),
            'segments': [],
            'job_fx': [],
        }
        log(f"[compile] 本片没有特效，只准备字幕图层（字幕 {len(subs)} 行）")

    voice = [VoiceSlice(shot=sh.id, src=srcs[sh.id], kept_runs=maps[sh.id].kept_runs,
                        speed=maps[sh.id].speed, out_frame_offset=tb.start_of(sh.id),
                        mute=sh.mute or stills.get(sh.id, False)
                        or not project.audio_from_h3(sh))
             for sh in project.shots if sh.id in order]
    # 素材同期声：直引的外部实拍素材跟镜头自己的 mute 走（默认保留原声），
    # 模型生成的无台词段要 AudioPlan(keep_source_audio=True) 才收
    sync = [SyncSlice(shot=sh.id, src=srcs[sh.id], kept_runs=maps[sh.id].kept_runs,
                      speed=maps[sh.id].speed, out_frame_offset=tb.start_of(sh.id))
            for sh in project.shots
            if sh.id in order and not project.audio_from_h3(sh)
            and mix_source_audio(project, sh, still=stills.get(sh.id, False))]
    for sh in project.shots:
        if sh.id not in order or project.audio_from_h3(sh):
            continue
        why = source_audio_reason(project, sh, still=stills.get(sh.id, False))
        if why and not stills.get(sh.id, False):
            log(f'[compile] 镜头 {sh.id} 的素材原声不进成片：{why}')
    if sync:
        log(f'[compile] 素材同期声进成片：{len(sync)} 段（'
            + '、'.join(s.shot for s in sync) + f'），电平 {project.audio.source_audio_dbfs:g} dBFS')
    beat_clips = [BeatClip(beat_id=p.beat_id, file=p.file, start_frame=p.start, shot=p.shot,
                           speed=p.speed)
                  for p in (layout.places if layout else [])]

    sfx_cues: list[SfxCue] = []
    for s in project.sfx:
        f = resolve(s.at)
        p = _sfx_path(s.asset, repo_root, assets)
        sfx_cues.append(SfxCue(id=s.id, file=str(p), target_frame=f, gain=s.gain, align=s.align))
    if spx.enabled and spx.emphasis_sfx and subs:
        _ep = _sfx_path(spx.emphasis_sfx, repo_root, assets)
        _taken = [c.target_frame for c in sfx_cues]
        _hits = [(f, t) for f, t in emphasis_frames(subs, fps=fps)
                 if all(abs(f - g) >= fps * 0.6 for g in _taken)]
        for _i, (_f, _t) in enumerate(_hits):
            sfx_cues.append(SfxCue(id=f'emph{_i + 1:02d}', file=str(_ep), target_frame=_f,
                                   gain=spx.emphasis_sfx_gain, align='start'))
        if _hits:
            log(f'[compile] 字幕强调音效：{len(_hits)} 处（' + '、'.join(f'「{t}」' for _, t in _hits[:8])
                + ('…' if len(_hits) > 8 else '') + '）')

    bgm_spans: list[BgmSpan] = []
    for cue in project.audio.bgm:
        a = 0 if cue.start == 'head' else resolve(cue.start)
        b = total if cue.end == 'tail' else resolve(cue.end)
        p = _bgm_path(cue.asset, repo_root, assets, log=log)
        bgm_spans.append(BgmSpan(file=str(p), start_frame=a, end_frame=b,
                                 level_dbfs=cue.level_dbfs, loop=cue.loop,
                                 crossfade=float(cue.crossfade),
                                 fade_in=float(cue.fade_in), fade_out=float(cue.fade_out)))
    ducks = [DuckSpan(start_frame=e.start, end_frame=e.end, db=project.audio.duck_db)
             for e in events if e.kind in set(project.audio.duck_on_fx)]
    amb = []
    for shot_id, wav in project.audio.amb.items():
        p = (assets / wav) if not Path(wav).is_absolute() else Path(wav)
        amb.append(AmbSpan(file=str(p), start_frame=tb.start_of(shot_id),
                           end_frame=tb.end_of(shot_id)))

    reports = {
        'homophone': {k: {'summary': v.summary(),
                          'divergences': [{'asr': d.asr, 'script': d.script,
                                           'verdict': d.verdict, 'action': d.action,
                                           'asr_pinyin': d.asr_pinyin,
                                           'script_pinyin': d.script_pinyin}
                                          for d in v.divergences]}
                      for k, v in homophones.items() if v.divergences},
        'cps': cps_report(project, takes) if takes else [],
        'edit': {s: {'source_frames': maps[s].source_frames,
                     'output_frames': maps[s].output_frames,
                     'removed': maps[s].removed_runs, 'speed': maps[s].speed}
                 for s in order},
    }

    tl = CompiledTimeline(
        job=project.job, title=project.title, fps=fps,
        width=project.render.width, height=project.render.height,
        total_frames=total, shots=compiled_shots, events=events, subs=subs,
        subs_suppressed=subs_suppressed,
        cuts=cuts, views=views, inserts=inserts, voice=voice, beats=beat_clips,
        sfx=sfx_cues, bgm=bgm_spans, ducks=ducks, amb=amb, timebase=tb, sync=sync,
        layout=layout,
        warnings=warnings, reports=reports, vkfx=vkfx, media_sources=media_sources)
    from ..timeline.provenance import canvas_layers
    tl.visual_layers = canvas_layers(tl)
    tl.work = str(work)          # 供 FX.edge guard 用（DOM 实测要 scene.html）
    tl.repo_root = str(repo_root)
    return tl


# ── 锚点解析（compile 与 preview 共用的唯一实现）──────────────────────
def _planned_cut_bounds(project: Project, shot: Shot) -> list[float]:
    """计划机内切位（源秒）：cut_beats 累加的内部切点（len(cuts)-1 个）。
    CutAnchor 吸附基准与 [Shot N] 时间戳同一真源。"""
    out: list[float] = []
    t = 0.0
    for b in cut_beats(project, shot)[:-1]:
        t += b
        out.append(t)
    return out


def _cut_boundaries(shot_id: str, planned: list[float], src: str, work: Path, *,
                    cache: dict[str, list[float]], fps: int, log=print) -> list[float]:
    """实际机内切位（源秒）= [0, t1..tn-1, take 长度]（n = 机位数）"""
    if shot_id in cache:
        return cache[shot_id]
    dur = frames_of(src, fps) / fps
    detected = scene_cut_frames(src, work, thr=0.3) if len(planned) > 0 else []
    out = [0.0]
    for p in planned:
        best, bd = None, 1.5
        for d in detected:
            ad = abs(d - p)
            if ad <= bd:
                best, bd = d, ad
        if best is not None:
            out.append(best)
        else:
            log(f'[cut-anchor] 镜头 {shot_id} 计划在 {p:.2f} 秒处的机内切，在素材前后 1.5 秒内没检测到，按计划时间处理')
            out.append(p)
    out.append(dur)
    cache[shot_id] = out
    return out


_PHRASE_SPLIT = re.compile(r'(?<=[、。，！？!?])')


def _caption_tokens(text: str) -> list[str]:
    """字幕词：空格分词（拉丁/韩文）；无空格的日中长串按句读再切成短语。"""
    out: list[str] = []
    for w in text.split():
        out += [p for p in _PHRASE_SPLIT.split(w) if p] if len(w) > 8 and pinyin.norm(w) != w else [w]
    return out


def _caption_words(fx_id: str, shot: str, text: str, aligns: dict[str, Alignment], tb: Timebase,
                   s: int, e: int, fps: int) -> list[dict]:
    """tkcaption 逐词时序：台词按词切分，经词级对位（含裁边/气口/变速映射）→ 事件内相对秒。"""
    al = aligns.get(shot)
    if al is None:
        raise CompileError(f'特效 {fx_id}（tkcaption）引用的镜头 {shot} 没有逐字时间戳'
                           f'（不是口播镜头，或还没取回生成结果）'
                           f' → 改用 words=[{{t,s,e}}] 手写每个词的时间，或只给 text 让文字均匀分布')
    out, pos = [], 0
    for w in _caption_tokens(text):
        nw = pinyin.norm(w)
        if not nw:
            continue
        i = al.script.find(nw, pos)
        i = pos if i < 0 else i
        pos = i + len(nw)
        a = tb.frame_of(shot, al.time_of_char(i)[0])
        b = tb.frame_of(shot, al.time_of_char(pos - 1)[1])
        if b > s and a < e:
            out.append({'t': w, 's': round(max(0, a - s) / fps, 3),
                        'e': round(max(a + 1, min(e, b)) / fps - s / fps, 3)})
    if not out:
        raise CompileError(f'特效 {fx_id}（tkcaption）的显示窗口内没有镜头 {shot} 的口播内容'
                           f' → 检查 start/duration 是否覆盖了说话的时间段')
    return out


def resolve_anchor(a: Anchor, *, tb: Timebase, aligns: dict[str, Alignment],
                   total: int, srcs: dict[str, str] | None = None, work: Path | None = None,
                   planned_cuts: dict[str, list[float]] | None = None,
                   cut_cache: dict[str, list[float]] | None = None, log=print) -> int:
    """锚点 → 全片输出帧"""
    fps = tb.fps
    if isinstance(a, ShotAnchor):
        if a.shot not in tb.order:
            raise CompileError(
                f'shot_at({a.shot!r}) 指向了主时间轴之外的镜头：被 B-roll 特效叠加使用的镜头不占主时间轴，'
                f'没有开始/结束时刻 → 改用该 B-roll 特效自身的 start/end，'
                f'或它盖住的口播镜头的锚点 word()/shot_at()')
        base = tb.start_of(a.shot) if a.edge == 'start' else tb.end_of(a.shot)
        return max(0, min(total, base + int(round(float(a.offset) * fps))))
    if isinstance(a, CutAnchor):
        if srcs is None or work is None or planned_cuts is None or a.shot not in (planned_cuts or {}):
            raise CompileError(
                f'cut_at({a.shot!r}, {a.cut}) 无法定位：镜头 {a.shot} 还没有生成结果，测不出机内切的位置'
                f' → 先 vk submit <画布> 提交生成、vk collect <画布> 取回生成结果')
        cache = cut_cache if cut_cache is not None else {}
        bnds = _cut_boundaries(a.shot, planned_cuts[a.shot], srcs[a.shot], work,
                               cache=cache, fps=fps, log=log)
        t = bnds[a.cut] if a.edge == 'start' else bnds[a.cut + 1]
        return max(0, min(total, tb.frame_of(a.shot, t + float(a.offset))))
    al = aligns.get(a.shot)
    if al is None:
        raise CompileError(f'特效锚点 word() 指向了非口播镜头 {a.shot}（没有语音识别结果）'
                           f' → 改用 shot_at() 按镜头定位')
    t0, t1 = al.find_word(a.word, a.occurrence)
    t = (t0 if a.edge == 'start' else t1) + float(a.offset)
    return max(0, min(total, tb.frame_of(a.shot, t)))


# ── 素材路径解析 ────────────────────────────────────────────────────
def _source_candidates(src: str, project: Project, repo_root: Path) -> list[Path]:
    """查找顺序统一走 model.asset_candidates（guard 与 compile 必须同一套）。"""
    return asset_candidates(src, repo_root=repo_root, assets_root=project.assets_root,
                            data_dir=project.meta.get('_data_dir', ''))


def _resolve_source(src: str, project: Project, repo_root: Path) -> Path | None:
    for c in _source_candidates(src, project, repo_root):
        if c.exists():
            return c
    return None


def _blank_frame(sh: Shot, project: Project, work: Path, log=print) -> Path:
    """blank 纯色帧（1 帧 PNG）合成（幂等：同 shot+颜色复用既有文件）"""
    d = work / 'blank'
    d.mkdir(parents=True, exist_ok=True)
    hexc = sh.color.lstrip('#').lower()
    png = d / f'{sh.id}_{hexc}.png'
    if not png.exists():
        media.ff(['-f', 'lavfi', '-i',
                  f'color=c={sh.color}:s={project.render.width}x{project.render.height}:d=1',
                  '-frames:v', '1', str(png)])
        log(f'[blank] 镜头 {sh.id} 使用纯色画面 {sh.color}（不需要视频生成）')
    return png


# ── 配音模式辅助 ────────────────────────────────────────────────────
def _warm_asr(pairs: list[tuple[str, Path]], *, lang: str, log=None) -> dict[str, Exception]:
    """先核对原片身份，再并发识别真正缺失的结果；错误交给逐镜逻辑解释，不重发。"""
    todo, seen = [], set()
    reused, failures = 0, {}
    engine = asr_engine(lang)
    for src, cache in pairs:
        key = str(cache)
        if not src or key in seen:
            continue
        seen.add(key)
        try:
            if cache_is_current(src, cache, engine=engine):
                transcribe(src, cache=cache, engine=engine)
                reused += 1
            else:
                todo.append((src, Path(cache)))
        except Exception as error:
            failures[key] = error
    results = pmap(lambda pair: transcribe(pair[0], cache=pair[1], engine=engine),
                   todo, on_error='ignore')
    if log and seen:
        log(f'[asr] 原片音频识别复用 {reused} 段，仅为 {len(todo)} 段新增或更新的原片请求识别；'
            '画幅、字幕和剪辑规划变化不触发重新识别。')
    failures.update({str(pair[1]): result for pair, result in zip(todo, results)
                     if isinstance(result, Exception)})
    return failures


def _h3_voiced_shots(project: Project) -> list[Shot]:
    """成片音轨来自 H3 的口播段（native 与 tts_ref）：要对台词、要靠 ASR 找词。
    tts_broll 段的台词就是配音原件，不用 ASR 反推。"""
    return [s for s in project.shots
            if s.kind == 'talk' and project.audio_from_h3(s) and s.text]


def _in_timeline(project: Project, sh: Shot) -> bool:
    """该段是否占主时间轴"""
    return any(s.id == sh.id for s in project.timeline_shots())


# ── b-roll 分镜吸附（，默认开，EditPlan.broll_snap=0.4）────────

def _broll_src_path(data: dict, project: 'Project', repo_root: Path, assets: Path,
                    tsx: bool) -> Path | None:
    """broll 静态 src 素材定位（吸附用）：同 _inserts 的 asset_candidates 口径；
    TSX 额外兑底 public/<job>/（Broll48 staticFile 真源）；都找不到 → None（不吸附）。"""
    sp = Path(data['src'])
    p = sp if sp.is_absolute() else (assets / sp)
    if p.exists():
        return p
    hit = asset_candidates(data['src'], repo_root=repo_root, assets_root=project.assets_root,
                           data_dir=project.meta.get('_data_dir', ''))
    for cand in hit:
        if Path(cand).exists():
            return Path(cand)
    return None


def scene_cut_frames(src: str, work: Path, *, thr: float = 0.3) -> list[float]:
    """a-roll 片段机内切点（源秒）；缓存 work/scene_cuts/<path-hash>_<thr>.json。"""
    import hashlib
    h = hashlib.sha1(src.encode('utf-8')).hexdigest()[:16]
    cache = work / 'scene_cuts' / f'{h}_{thr}.json'
    if cache.exists():
        return json.loads(cache.read_text(encoding='utf-8'))
    times = media.scene_cut_times(src, thr=thr)
    cache.parent.mkdir(parents=True, exist_ok=True)
    tmp = cache.with_suffix('.tmp')
    tmp.write_text(json.dumps(times), encoding='utf-8')
    tmp.replace(cache)
    return times


def snap_broll_window(s: int, e: int, bnds: list[int], *, thr: int, src_frames: int,
                      fps: int = 24,
                      log=print) -> tuple[int, int, float]:
    """broll 叠加窗吸附到 a-roll 切点"""
    L0 = e - s
    s2 = min((b for b in bnds if abs(b - s) <= thr), key=lambda b: (abs(b - s), -b), default=s)
    if e - s2 < 6:
        s2 = s                                   # 开始吸附把窗挤碎 → 放弃吸附
    e2 = e
    near = [b for b in bnds if s2 < b and abs(b - e) <= thr]
    if near:
        b = min(near, key=lambda x: (abs(x - e), x))
        if b < e:
            e2 = b                               # 裁多余：a-roll 已切走，插片别压进下一段超阈值
            if e2 - s2 < 6:
                e2 = e                           # 尾裁剪把窗挤碎 → 保原 end
        else:
            L2 = b - s2                           # 延长：end 拉到下一个 a-roll 切点
            speed2 = 1.0 if L2 <= src_frames else src_frames / L2
            if speed2 >= 0.8:
                e2 = b                           # 整体慢放（下限 0.8x）：JS=Insert.speed，TSX=data.rate
    L = e2 - s2
    speed = 1.0 if L <= src_frames else src_frames / L
    if speed < 0.8:
        return s, e, 1.0                         # 慢放超下限 → 整体放弃吸附，保原窗
    return s2, e2, round(speed, 4)


def guard_broll_edges(s: int, e: int, *, avail: int, spd_in: float, fps: int,
                      tb, total: int, edge_cuts: dict[str, list[int]],
                      log=print, fxid: str = '') -> tuple[int, int, float]:
    """broll 窗边缘切点守卫（vk-1130 闪帧闭环）"""
    def _cands(f: int) -> list[int]:
        out: list[int] = []
        for x in (f - 1, f):
            seg = tb.shot_at(max(0, min(x, total - 1)))
            if seg:
                _base = tb.start_of(seg)
                out += [_base + c for c in edge_cuts.get(seg, ())]
        return out

    s2, e2 = s, e
    _ce = [c for c in _cands(e) if e <= c <= e + 2]
    if _ce:
        e2 = min(_ce)                            # 结束边：盖到切点前的旧镜尾帧
    _cs = [c for c in _cands(s) if s - 2 <= c <= s - 1]
    if _cs:
        s2 = max(_cs)                            # 开始边：吸到切点，新镜头帧不漏
    if (s2, e2) == (s, e):
        return s, e, spd_in
    L = e2 - s2
    if L < 6:
        return s, e, spd_in                      # 守卫把窗挤碎 → 放弃
    spd2 = 1.0 if L <= avail else avail / L
    if spd2 < 0.8:
        return s, e, spd_in                      # 慢放超下限 → 放弃
    log(f'[broll-guard] B-roll {fxid} 窗口从 {s / fps:.2f}–{e / fps:.2f} 秒微调到 '
        f'{s2 / fps:.2f}–{e2 / fps:.2f} 秒，盖住边缘 2 帧内的切镜点'
        + (f'，素材按 {spd2:g} 倍速播放' if spd2 != 1.0 else ''))
    return s2, e2, round(spd2, 4)


def _fit_speed(shot: str, kept: int, window: int, tp, warnings: list[str]) -> float:
    """画面帧数 → 贴合配音窗口的变速倍率（唯一计算处）。

    配音窗口优先于画面观感：窗口没填满时下一镜头会提前开始，两段配音叠在一起。
    """
    if window <= 0 or kept <= 0:
        return 1.0
    sp = kept / window                       # >1 加速；<1 慢放
    if sp < 0.5:
        raise CompileError(
            f'镜头 {shot} 的画面只有 {kept} 帧，配音窗口要 {window} 帧，需要慢放到 {sp:.2f} 倍速，'
            f'低于 FrameMap 允许的 0.5 倍 → 下一步：把这个镜头的时长加长后重新生成，或缩短台词')
    if sp < tp.slow_cap:
        warnings.append(
            f'镜头 {shot} 画面 {kept} 帧要撑满配音的 {window} 帧，已慢放到 {sp:.2f} 倍速'
            f'（低于建议的 {tp.slow_cap} 倍），画面可能发卡 → 建议加长这个镜头重新生成')
    elif sp > 2.0:
        warnings.append(f'镜头 {shot} 画面 {kept} 帧要压进配音的 {window} 帧，需要 {sp:.2f} 倍速，'
                        f'画面会显得很急 → 可加长台词或缩短该镜头素材')
    return round(max(0.5, min(4.0, sp)), 6)


def _tts_subs(project: Project, layout: VoiceLayout, *, fps: int,
              skip: set[str] = frozenset()) -> list[SubLine]:
    """配音段字幕的降级口径：一句配音 = 一组字幕行，时间按字数在该句实测时长内线性摊"""
    from ..timeline.subtitle import split_text
    pol = project.subtitle.resolved(project.render)
    line_of = {l.id: l for l in project.all_beats()}
    avail = project.render.width - 2 * pol.side_margin
    out: list[SubLine] = []
    for place in layout.places:
        if place.shot in skip:
            continue
        vl = line_of.get(place.beat_id)
        text = vl.text if vl else ''
        if not text or place.frames <= 0:
            continue
        chunks = split_text(text, max_chars=pol.max_chars,
                            known=tuple(pol.known_phrases) + hl_known(text, vl.hl_spans))
        nspans = norm_spans(text, vl.hl_spans)
        tnorm, cursor = norm(text), 0
        total_ch = sum(len(c) for c in chunks) or 1
        cur = place.start
        for c in chunks:
            n = max(1, int(round(place.frames * len(c) / total_ch)))
            pos = tnorm.find(norm(c), cursor)
            pos = cursor if pos < 0 else pos
            cursor = pos + len(norm(c))
            hl, full = line_marks(c, pos, nspans, tuple(pol.highlight))
            _nc = max(1, len(norm(c)))
            chars = char_frames(c, 0, lambda k, _c0=cur, _n=n, _nc=_nc: _c0 + int(k * _n / _nc))
            out.append(SubLine(text=c, start=cur, end=cur + n, shot=place.shot,
                               font_size=fit_font_size(c, pol, avail,
                                                       scale=HL_FULL_SCALE if full else 1.0,
                                                       hl=() if full else hl),
                               hl=hl, full=full, chars=chars, words=line_words(c)))
            cur += n
    return out


# ── 剪辑：保留区间计算 ──────────────────────────────────────────────
def _kept_runs(project: Project, sh: Shot, n: int, fps: int, al: Alignment | None,
               src: str, *, log=print) -> list[tuple[int, int]]:
    """按 EditPlan 算保留的源帧区间。

    默认（全开关关）= 全长保留（源片多长用多长）。
    """
    ed = project.edit
    if n <= 0:
        return []
    import math
    lo, hi = 0, n
    sil: list[tuple[float, float]] | None = None
    words: list = al.stream.words if al is not None else []

    if ed.trim_edges and al is not None:
        sil = silences(src)
        first, last = al.first_time, al.last_time
        # 首字时间来自语音识别，通常比真实出声晚 60~120ms（识别把起点放在元音上）。
        # 只按它减 head_pad 会切到首字辅音的起振（实测：识别 0.81s、真实出声 0.70s、
        # head_pad 0.08 → 切口落在 0.708s，正好把「越」的起振削掉）。
        # 所以取「识别首字」与「开头那段静音的结束点（=声学起点）」里更早的那个当锚。
        onset = _lead_onset(sil, first)
        anchor = first if onset is None else min(first, onset)
        lo = max(0, math.floor(max(0.0, anchor - float(ed.head_pad)) * fps))
        if ed.tail_policy == 'silence' and tail_trim_applies(project, sh):
            hi = _tail_hi(ed, sil, words, n, fps, last)
    # 手术剪 + 气口 → 挖洞
    holes: list[tuple[int, int]] = []
    for shot_id, t0, t1 in ed.surgical_cuts:
        if shot_id != sh.id:
            continue
        holes.append((int(round(t0 * fps)), int(round(t1 * fps))))
    if ed.trim_breath and al is not None and words:
        if sil is None:
            sil = silences(src)
        g = float(ed.breath_guard)
        keep = int(round(float(ed.breath_keep) * fps))
        protected = sorted((max(0.0, w.start - g), min(n / fps, w.end + g)) for w in words)
        w_first = words[0].end + g          # 气口只剪字间（头静音归 trim_edges）
        w_last = words[-1].start - g
        for a, b in sil:
            if b <= w_first or a >= w_last:
                continue
            hi_t = min(b, w_last)
            free: list[tuple[float, float]] = []
            cur = max(a, w_first)
            for pa, pb in protected:
                if pb <= cur or pa >= hi_t:
                    continue
                if pa > cur:
                    free.append((cur, min(pa, hi_t)))
                cur = max(cur, pb)
            if cur < hi_t:
                free.append((cur, hi_t))
            for fa, fb in free:
                if fb - fa <= float(ed.breath_min_silence):
                    continue
                ca = math.ceil(fa * fps)
                cb = math.floor(fb * fps)
                # 保 ≥breath_keep 的气口（禁剪成零，禁 tpad 补帧 —— ）
                if cb - ca > keep:
                    holes.append((ca, cb - keep))
    holes = _merge(holes)
    runs: list[tuple[int, int]] = []
    cur = lo
    for a, b in holes:
        a, b = max(lo, a), min(hi, b)
        if b <= a:
            continue
        if a > cur:
            runs.append((cur, a))
        cur = max(cur, b)
    if cur < hi:
        runs.append((cur, hi))
    return [(a, b) for a, b in runs if b > a]


def _lead_onset(sil: list[tuple[float, float]], first: float) -> float | None:
    """素材开头的静音段结束点 = 真实出声起点（没有开头静音返回 None）。"""
    lead = [b for a, b in sil if a <= 0.02 and b <= first + 0.5]
    return max(lead) if lead else None


def tail_trim_applies(project: Project, sh: Shot) -> bool:
    """片尾静音裁剪是否对这一段生效（tail_policy='silence' 的适用面）。

    只对「有模型原声台词」的段生效（native / tts_ref 且写了台词）——那片里最后一个字是
    模型自己说出来的，能量静音才有主体。
    tts_broll 旁白段（voice='tts_broll'）与静音/空镜段没有这件事：它们要么长度由配音窗口决定（剪尾会
    和窗口打架，画面被迫慢放/定帧），要么根本没有末字可对齐。这两种情况一律原长保留，
    不报错也不剪，当作默认行为。
    """
    return project.audio_from_h3(sh) and bool((sh.text or '').strip())


def _tail_hi(ed: EditPlan, sil: list[tuple[float, float]], words: list,
             n: int, fps: int, last: float) -> int:
    """尾部收到第几帧（tail_policy='silence' 才收，否则全长）。

    什么叫“尾部静音”只看两点：这段能量静音一直延续到素材末尾，且它结束时已经过了末字。
    **起点落在末字里也算**——字尾读得轻、气声收得快，能量静音会提前起。

    收边位置 = 起点 + tail_silence_pad（收尾气口）。起点由响度与 ASR 交叉检查定：
      · 能量静音起点落在「末字尾 - 保护带」之后（两边说的是同一件事）→ 取响度起点与末字尾的较晚处，
        不多留保护带，否则尾部会多挂一截死音（生成音轨比画面短时最明显）；
      · 能量静音起点早太多（末字拖得长、读得轻）→ 退到末字尾 + 保护带，宁多留不切字。
    字帧不会被剪：EDIT.integrity 按「整字覆盖」执法。
    字级对齐无论来自 TTS 配音还是 H3 原声（native / tts_ref）走同一套口径。
    """
    import math
    dur = n / fps
    tail = [(a, b) for a, b in sil if b >= dur - 0.05 and b > last]
    if not tail:
        return n
    a_late = max(a for a, _ in tail)
    w_end = words[-1].end if words else 0.0
    guard = float(ed.breath_guard)
    base = max(a_late, w_end) if a_late >= w_end - guard else w_end + guard
    return min(n, math.ceil((base + float(ed.tail_silence_pad)) * fps))


def _merge(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for a, b in sorted(spans):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


_DEFAULT_PHASES = ((1.0, 50.0), (1.105, 47.0), (1.045, 53.0))   # 三态推镜（scale, focus_x%）


def _view_spec_time(v: dict, key: str, *, shot_id: str, srcs: dict[str, str], work: Path,
                    planned_cuts: dict[str, list[float]], cut_cache: dict[str, list[float]],
                    fps: int, log, end_default: float) -> float:
    """view 区域端点：float 秒 / {'cut': 机位序号}（切位实测）/ None → end_default。"""
    s = v.get(key)
    if s is None:
        return end_default
    if isinstance(s, dict):
        return _cut_boundaries(shot_id, planned_cuts.get(shot_id, []), srcs[shot_id], work,
                               cache=cut_cache, fps=fps, log=log)[int(s['cut'])]
    return float(s)


def _views_from_meta(project: Project, tb: Timebase, total: int, *, srcs: dict[str, str],
                     work: Path, planned_cuts: dict[str, list[float]],
                     cut_cache: dict[str, list[float]], log=print) -> list[ViewMove]:
    """推镜 meta['views'] 两种形态（秒域、段内相对；切位用实测，）"""
    out: list[ViewMove] = []
    fps = tb.fps
    for v in project.meta.get('views', []):
        sh = v['shot']
        if 'from' in v:
            f0 = _view_spec_time(v, 'from', shot_id=sh, srcs=srcs, work=work,
                                 planned_cuts=planned_cuts, cut_cache=cut_cache,
                                 fps=fps, log=log, end_default=0.0)
            f1 = _view_spec_time(v, 'to', shot_id=sh, srcs=srcs, work=work,
                                 planned_cuts=planned_cuts, cut_cache=cut_cache,
                                 fps=fps, log=log,
                                 end_default=frames_of(srcs[sh], fps) / fps)
            cycle = float(v.get('cycle', 76.0 / fps))
            phases = v.get('phases') or _DEFAULT_PHASES
            k = 0
            while f0 + k * cycle < f1 - 1e-6:
                w0 = f0 + k * cycle
                w1 = min(f1, f0 + (k + 1) * cycle)
                if w1 - w0 > 1 / fps:
                    scale, x = phases[k % len(phases)]
                    out.append(ViewMove(start=max(0, tb.frame_of(sh, w0)),
                                        end=min(total, tb.frame_of(sh, w1)),
                                        scale=float(scale), focus_x=float(x),
                                        focus_y=float(v.get('y', 42.0))))
                k += 1
            continue
        a = tb.frame_of(sh, float(v.get('at', 0.0)))
        b = tb.frame_of(sh, float(v.get('at', 0.0)) + float(v['dur'])) if 'dur' in v else tb.end_of(sh)
        out.append(ViewMove(start=max(0, a), end=min(total, b), scale=float(v.get('scale', 1.0)),
                            focus_x=float(v.get('x', 50.0)), focus_y=float(v.get('y', 42.0))))
    return out


def _resolve_legacy_tl(man: dict, resolve: Callable[[Anchor], int], tb: Timebase,
                       total: int, fps: int, log=print) -> dict:
    """meta['legacy_tl'] 锚点 manifest → 帧域 manifest（job-local tsx 整编层，）"""
    events = []
    for ev in man.get('events') or []:
        s = resolve(ev['at'])
        e = min(total, s + int(round(float(ev['dur']) * fps)))
        payload = {k: v for k, v in ev.items() if k not in ('at', 'dur')}
        events.append({**payload, 'start': s, 'end': max(s + 1, e)})
    t0 = {k: tb.start_of(v) for k, v in (man.get('t0') or {}).items()}
    log(f'[legacy-tl] 旧时间轴清单的 {len(events)} 个事件、{len(t0)} 个镜头锚点已换算到当前时间轴')
    return {'fps': fps, 'total_frames': total, 'events': events, 't0': t0}


def _auto_pip_geom(project: Project, srcs: dict[str, str], work: Path,
                   cut_cache: dict[str, list[float]], fps: int, log=print) -> dict:
    """自动人脸几何（pip geom='auto'，）：逐 talk 段在机内切中点采样"""
    from statistics import median
    from ..render.face import face_rect
    out: dict[str, dict] = {}
    for sh in project.shots:
        if sh.kind != 'talk' or sh.id not in srcs:
            continue
        src = srcs[sh.id]
        dur = frames_of(src, fps) / fps
        if sh.cuts:
            bnds = _cut_boundaries(sh.id, _planned_cut_bounds(project, sh), src, work,
                                   cache=cut_cache, fps=fps, log=log)
            times = [(bnds[i] + bnds[i + 1]) / 2 for i in range(len(sh.cuts))]
        else:
            times = [dur * f for f in (0.25, 0.5, 0.75)]
        rects = [r for r in (face_rect(src, t, work, log=log) for t in times) if r]
        if not rects:
            log(f'[pip-geom] 镜头 {sh.id} 没检测到人脸，这段不显示跟随人脸的画中画')
            continue
        out[sh.id] = {'cx': median(r[0] for r in rects), 'cy': median(r[1] for r in rects),
                      'w': median(r[2] for r in rects), 'h': median(r[3] for r in rects)}
    log(f'[pip-geom] 画中画自动跟随人脸：{len(out)} 个镜头' + (f'（{"、".join(out)}）' if out else ''))
    return out


def _inserts(project: Project, events: list[CompiledFx], srcs: dict[str, str],
             assets: Path, fps: int,
             compiled_shots: list[CompiledShot] | None = None,
             repo_root: Path | None = None, tsx_channel: bool = False) -> list[Insert]:
    """视频类插入：broll 的 src + pip 段跟小窗 + bg_video 屏底"""
    out: list[Insert] = []
    for e in events:
        bg = e.data.get('bg_video')
        if bg and not tsx_channel:
            p = (assets / bg) if not Path(bg).is_absolute() else Path(bg)
            if not p.exists():
                hit = asset_candidates(bg, repo_root=repo_root or assets.parents[2],
                                       assets_root=project.assets_root,
                                       data_dir=project.meta.get('_data_dir', ''))
                p = Path(next((c for c in hit if Path(c).exists()), bg))
            out.append(Insert(id=f'{e.id}.bg', kind='bgvideo', src=str(p),
                              start=e.start, end=e.end))
        if e.kind != 'broll':
            continue
        src = e.data.get('src')
        if not src:
            continue
        if tsx_channel:
            # TSX 通道 src 是素材键（'<job>/<shot>.mp4'）：shot 引用 → take 真源
            # （srcs 唯一定处）；静态 src → 定位链兑底（assets→candidates→public/）
            if e.data.get('shot'):
                p = Path(srcs[e.data['shot']])
            else:
                p = _broll_src_path(e.data, project, repo_root, assets, tsx=True)
                if p is None:
                    raise CompileError(
                        f'特效 {e.id} 的 B-roll 素材找不到：{src!r}'
                        f'（素材目录、工单目录、public/<工单号>/ 都找过）→ 改成存在的路径')
        else:
            p = (assets / src) if not Path(src).is_absolute() else Path(src)
        out.append(Insert(id=e.id, kind='broll', src=str(p), start=e.start, end=e.end,
                          src_offset=int(e.data.get('offset', 0)), speed=e.speed))
    out += _pip_inserts(events, compiled_shots or [])
    rank = {'bgvideo': 0, 'broll': 1, 'pip': 2}
    out.sort(key=lambda i: (rank.get(i.kind, 1), i.start))
    return out


def _pip_inserts(events: list[CompiledFx],
                 compiled_shots: list[CompiledShot]) -> list[Insert]:
    """PiP 活体小窗：**段跟** —— 把 pip 事件窗口按相交的口播段切开，每段一条 insert，"""
    out: list[Insert] = []
    for e in events:
        if e.kind != 'pip':
            continue
        d = e.data
        size = int(d.get('size', 300))
        h = int(d.get('h', size))          # 矩形窗（doc 屏 170×240）；缺省正方
        x = int(d.get('x', 384 - size // 2))
        y = int(d.get('y', 540))
        shape = d.get('shape', 'circle')
        geom = d.get('geom') or {}
        for c in compiled_shots:
            if c.shot.kind != 'talk' or not c.src or c.start < 0:
                continue
            s, t = max(e.start, c.start), min(e.end, c.end)
            if t - s < 2:
                continue                      # 交叠不足 2 帧：不可见
            g = geom.get(c.shot.id)
            if not g or not g.get('h'):
                continue
            out.append(Insert(
                id=f'{e.id}.{c.shot.id}', kind='pip', src=c.src,
                start=s, end=t,
                src_offset=c.framemap.output_to_source(s - c.start),
                kept_runs=list(c.framemap.kept_runs), speed=c.framemap.speed,
                win=(s - c.start, t - c.start),
                box=(x, y, size, h),
                # 显式 radius 优先（hook 26 圆角方 / doc 12 方框）；未给时 circle → 全圆
                radius=(int(d['radius']) if 'radius' in d else
                        (min(size, h) // 2 if shape == 'circle' else 26)),
                face=(float(g['cx']), float(g['cy']),
                      float(g.get('w', g['h'])), float(g['h'])),
                fit_scale=(float(d['fit']) if 'fit' in d else None),
                anchor=float(d.get('anchor', 0.45)),
            ))
    return out


def _sfx_path(asset: str, repo_root: Path, assets: Path) -> Path:
    from ..lookup import resolve_sfx_id
    reg = resolve_sfx_id(asset, repo_root)
    if reg:
        asset = reg
    for c in [Path(asset), assets / asset, repo_root / asset,
              repo_root / 'assets/sfx-library' / asset]:
        if c.exists():
            return c
    raise CompileError(f'音效文件找不到：{asset}（素材目录、仓库根、assets/sfx-library 都找过）'
                       f' → 用 vk lookup sfx <关键词> 选已登记的音效')


def _bgm_path(asset: str, repo_root: Path, assets: Path, *, log=print) -> str:
    path = Path(str(asset))
    for c in ([path] if path.is_absolute() else [assets / path, repo_root / path]):
        if c.is_file():
            return str(c.resolve())
    url = asset if is_url_source(asset) else resolve_bgm_id(asset, repo_root)
    if url:
        return url
    raise CompileError(f'BGM {asset} 没有登记远程地址，无法使用 → 用 vk lookup bgm <关键词> 选已登记的 BGM ID')


__all__ = ['compile_project', 'CompiledTimeline', 'CompiledShot', 'CompiledFx', 'CompileError',
           'resolve_anchor']
