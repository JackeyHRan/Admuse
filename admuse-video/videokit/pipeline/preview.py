"""videokit.pipeline.preview —— 特效窗口预览（渲染特定特效/时刻的一小段）"""
from __future__ import annotations

import math
import re
import shutil
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable

from ..media import FFMPEG, probe, run, safe_output
from ..model import Anchor, ShotAnchor, WordAnchor
from ..render.chrome import render_frames
from ..render.scene import build_scene
from ..render.video import IMG_EXTS, Insert, ShotCut, ViewMove, apply_views, build_base, build_insert, composite
from .compile import CompiledTimeline, CompileError, resolve_anchor


class PreviewError(RuntimeError):
    pass


@dataclass
class AtSpec:
    shot: str
    word: str | None = None
    occurrence: int = 1
    offset: float = 0.0
    edge: str = 'start'
    whole_shot: bool = False

    def anchor(self) -> Anchor:
        """转成 model 层锚点（与画布文件写法一一对应）。"""
        if self.word is None:
            return ShotAnchor(shot=self.shot, offset=self.offset, edge=self.edge)  # type: ignore[arg-type]
        return WordAnchor(shot=self.shot, word=self.word, occurrence=self.occurrence,
                          offset=self.offset, edge=self.edge)                      # type: ignore[arg-type]

    def describe(self) -> str:
        if self.whole_shot:
            return f'{self.shot}（整段）'
        if self.word is None:
            return f"{self.shot}:{self.edge}{self.offset:+g}s"
        occ = f'#{self.occurrence}' if self.occurrence > 1 else ''
        off = f'{self.offset:+g}s' if self.offset else ''
        return f"{self.shot}:「{self.word}」{occ}{off}"


def parse_at(spec: str) -> AtSpec:
    """解析 --at 表达式。语法错误当场报（带正确写法示例），绝不静默猜。"""
    s = (spec or '').strip()
    if not s:
        raise PreviewError('--at 不能为空。写法示例：S05（整个镜头）/ S05@2.5（镜头开始后 2.5 秒）/ '
                           "S05:奖励（台词里「奖励」这个词）/ S05:奖励#2@0.3（第 2 次出现「奖励」后 0.3 秒）")
    if re.fullmatch(r'\d+', s):
        raise PreviewError(
            f'--at {s!r} 是一个纯数字，预览不接受手算的帧号或秒数'
            f' → 用镜头或台词定位：S05 / S05@2.5 / S05:奖励；拿不准就先 vk preview <画布> --list 看各镜头和特效的时刻')
    m = re.match(r'^(?P<shot>[A-Za-z0-9_.\-]+)(?::(?P<tail>[^@]*))?(?P<off>@(?P<offv>[-+]?[\d.]+))?$', s)
    if not m:
        raise PreviewError(f'--at {spec!r} 的写法无法识别。写法示例：S05 / S05@2.5 / S05:奖励 / S05:奖励#2@0.3')
    at = AtSpec(shot=m.group('shot'))
    if m.group('off'):
        try:
            at.offset = float(m.group('offv'))
        except ValueError:
            raise PreviewError(f'--at {spec!r} 里 @ 后面的偏移 {m.group("offv")} 不是数字')
        if abs(at.offset) > 30:
            raise PreviewError(f'--at {spec!r} 的偏移超过 30 秒 → 想看别的位置请直接换成那个镜头或台词')
    tail = (m.group('tail') or '').strip()
    if not tail:
        # 裸段号（S05）= 整段；带 @（S05@2.5）= 段首 + 2.5s 的点锚。二者窗口语义不同。
        at.whole_shot = m.group('off') is None
        return at
    if tail in ('start', 'end'):
        at.edge = tail
        return at
    wm = re.match(r'^(?P<word>.+?)(?:#(?P<occ>\d+))?$', tail)
    at.word = wm.group('word')
    if wm.group('occ'):
        at.occurrence = int(wm.group('occ'))
        if at.occurrence < 1:
            raise PreviewError(f'--at {spec!r} 里 # 后面的出现次数从 1 开始')
    return at


def resolve_window(tl: CompiledTimeline, at: AtSpec, *, dur: float) -> tuple[int, int]:
    """锚点 → 全片输出帧窗口 [lo, hi)。整段锚 = 段首到段尾；点锚 = 以锚点为中心 ±dur/2。"""
    total = tl.total_frames
    if dur < 0:
        raise PreviewError(f'--dur {dur} 不能为负数（0 表示只看单帧）')
    try:
        if at.whole_shot:
            lo, hi = tl.timebase.start_of(at.shot), tl.timebase.end_of(at.shot)
        else:
            c = resolve_anchor(at.anchor(), tb=tl.timebase,
                               aligns={c.shot.id: c.alignment for c in tl.shots},
                               total=total,
                               srcs={c.shot.id: c.src for c in tl.shots if getattr(c, 'src', None)},
                               work=(Path(tl.work) if getattr(tl, 'work', None) else None),
                               planned_cuts={c.shot.id: getattr(c, 'planned_cuts', [])
                                                for c in tl.shots},
                               cut_cache={})
            half = int(round(dur * tl.fps / 2))
            lo, hi = c - half, c - half + max(1, int(round(dur * tl.fps)))
    except KeyError:
        raise PreviewError(f'镜头 {at.shot} 不在时间轴上（id 拼错，或这个镜头不在成片里）'
                           f' → 用 vk preview <画布> --list 查看镜头清单')
    lo, hi = max(0, lo), min(total, hi)
    if hi - lo < 1:
        raise PreviewError(f'{at.describe()} 对应的预览范围是空的（第 {lo}–{hi} 帧，全片共 {total} 帧）'
                           f' → 换一个位置或加大 --dur')
    return lo, hi


def _fmt(tl: CompiledTimeline, f: int) -> str:
    """全片帧 → 人读时刻（引擎实测信息的展示，不是给 agent 手算用的）。"""
    tb = tl.timebase
    shot = tb.shot_at(min(f, tl.total_frames - 1))
    local = f - tb.start_of(shot) if shot else 0
    return f'{f / tl.fps:.2f} 秒（镜头 {shot} 内第 {local / tl.fps:.2f} 秒，第 {f} 帧）'


def window_events(tl: CompiledTimeline, lo: int, hi: int, *,
                  fx_filter: set[str] | None, subs: bool) -> list[dict]:
    """返回 scene_data 需要的 events（窗内坐标）"""
    out: list[dict] = []
    for e in tl.events:
        if e.kind == 'subtitle':
            continue
        if e.end <= lo or e.start >= hi:
            continue
        if fx_filter is not None and not ({e.id, e.kind} & fx_filter):
            continue
        out.append({'id': e.id, 'kind': e.kind, 'layer': e.layer,
                    'start': e.start - lo, 'end': e.end - lo, 'data': dict(e.data)})
    if subs:
        sub_ev = next((e for e in tl.events if e.kind == 'subtitle'), None)
        if sub_ev:
            lines = [dict(l, start=l['start'] - lo, end=l['end'] - lo)
                     for l in sub_ev.data.get('lines', [])
                     if l['end'] > lo and l['start'] < hi]
            out.append({'id': 'subtitle', 'kind': 'subtitle', 'layer': 'hud',
                        'start': 0, 'end': hi - lo,
                        'data': {**sub_ev.data, 'lines': lines}})
    return out


def window_views(tl: CompiledTimeline, lo: int, hi: int) -> list[ViewMove]:
    n = hi - lo
    out = []
    for v in tl.views:
        if v.end <= lo or v.start >= hi:
            continue
        out.append(ViewMove(start=max(0, v.start - lo), end=min(n, v.end - lo),
                            scale=v.scale, focus_x=v.focus_x, focus_y=v.focus_y))
    return out


def window_inserts(tl: CompiledTimeline, lo: int, hi: int) -> list[Insert]:
    """跨窗插入：head 被裁掉的部分推进 src_offset（内容与全片逐帧对齐）。"""
    n = hi - lo
    out = []
    for ins in tl.inserts:
        if ins.end <= lo or ins.start >= hi:
            continue
        cut_head = max(0, lo - ins.start)
        out.append(replace(ins, start=ins.start - lo + cut_head, end=min(n, ins.end - lo),
                           src_offset=ins.src_offset + cut_head))
    return out


@dataclass
class PreviewResult:
    out: Path
    sheet: Path | None
    lo: int
    hi: int
    fps: int
    notes: list[str] = field(default_factory=list)
    stages: dict = field(default_factory=dict)

    @property
    def seconds(self) -> float:
        return (self.hi - self.lo) / self.fps

    def summary(self) -> str:
        rows = '\n'.join(f'  {k}：{v}' for k, v in self.stages.items())
        s = (f'预览已生成：{self.out}\n'
             f'  范围：第 {self.lo}–{self.hi} 帧（{self.lo / self.fps:.2f}–{self.hi / self.fps:.2f} 秒，'
             f'共 {self.seconds:.2f} 秒）\n')
        if self.sheet:
            s += f'  拼图：{self.sheet}\n'
        if rows:
            s += rows + '\n'
        for x in self.notes:
            s += f'  说明：{x}\n'
        return s


def _subset_base(tl: CompiledTimeline, lo: int, hi: int, work: Path, *,
                 fps: int, size: tuple[int, int], log: Callable) -> tuple[Path, int, list[str]]:
    """无转场时直接剪输出帧窗口；有转场时装配完整子集，再精确截窗。

    返回 (窗口 base 路径, 帧数, notes)。notes 记录与全片成片的已知像素差异（转场边界）。
    """
    notes: list[str] = []
    shots = [c for c in tl.shots if c.start >= 0 and c.start < hi and c.end > lo]
    if not shots:
        raise PreviewError(f'第 {lo}–{hi} 帧不在任何镜头上 → 用 vk preview <画布> --list 查看镜头时刻')
    first = shots[0]
    cut_by_id = {c.shot: c for c in tl.cuts}
    # 转场段恰好占据 tb 边界 ±T/2（各让一半，帧账本守恒）。 successor 不在窗内 →
    # 转场无处可转，preview 副本里摘掉；仅当窗口摸到被摘转场的混合区才与全片有像素差。
    subset: list[ShotCut] = []
    for c in shots:
        sc = cut_by_id[c.shot.id]
        if sc.out_frames != c.end - c.start:
            raise PreviewError(f'镜头 {c.shot.id} 的剪辑计划是 {sc.out_frames} 帧，'
                               f'时间轴窗口却是 {c.end - c.start} 帧，已停止预览'
                               ' → 这是工具内部问题，请把此报错转给开发排查')
        nxt_in = any(s.start == c.end for s in shots)
        if sc.trans_out and not nxt_in:
            if hi > c.end - sc.trans_frames // 2:
                notes.append(f'镜头 {c.shot.id} 结尾 {sc.trans_frames // 2} 帧在成片里是转场画面，'
                             f'预览范围没包含下一个镜头，这里按无转场显示')
            sc = replace(sc, trans_out='', trans_frames=0)
        subset.append(sc)
    prev = next((c for c in tl.cuts if c.trans_out
                 and tl.timebase.end_of(c.shot) == first.start), None)
    if prev is not None and lo < first.start + prev.trans_frames // 2:
        notes.append(f'镜头 {first.shot.id} 开头 {prev.trans_frames // 2} 帧在成片里是转场画面，'
                     f'预览范围没包含上一个镜头，这里按无转场显示')
    t0 = time.time()
    a = lo - first.start
    n = hi - lo
    windowed = not any(c.trans_out for c in subset)
    if windowed:
        subset = [replace(sc, output_window=(max(lo, c.start) - c.start,
                                             min(hi, c.end) - c.start))
                  for c, sc in zip(shots, subset)]
    expected = sum(c.out_frames if c.output_window is None
                   else c.output_window[1] - c.output_window[0] for c in subset)
    if (windowed and expected != n) or (not windowed and not 0 <= a < a + n <= expected):
        raise PreviewError(f'预览镜头子集不能覆盖第 {lo}–{hi} 帧，已停止预览'
                           ' → 这是工具内部问题，请把此报错转给开发排查')
    partial = work / 'base_partial.mp4'
    got = build_base(subset, work / 'cuts', partial, fps=fps, size=size, log=log,
                     cache_dir=work.parent / 'cache' / 'render' / 'cuts')
    if got != expected:
        raise PreviewError(f'预览主画面拼接出 {got} 帧，应为 {expected} 帧，已停止预览'
                           ' → 这是工具内部问题，请把此报错转给开发排查')
    if windowed or (a == 0 and n == expected):
        win = partial
    else:
        # 转场子集仍按原帧账本装配；偏移从完整首段起点计算。
        win = work / 'base_window.mp4'
        with safe_output(win) as tmp:
            run([FFMPEG, '-y', '-v', 'error', '-i', str(partial),
                 '-vf', f"select=between(n\\,{a}\\,{a + n - 1}),setpts=N/{fps}/TB",
                 '-an', '-r', str(fps), '-c:v', 'libx264', '-crf', '14', '-preset', 'veryfast',
                 '-pix_fmt', 'yuv420p', str(tmp)])
    info = probe(win)
    if info.video_frames != n:
        raise PreviewError(f'预览截取出 {info.video_frames} 帧，应为 {n} 帧，画面会和成片对不上，已停止'
                           ' → 这是工具内部问题，请把此报错转给开发排查')
    if ((info.width, info.height) != size or abs(info.fps - fps) > 0.01
            or abs(info.sample_aspect_ratio - 1.0) > 1e-6):
        raise PreviewError(f'预览主画面的画幅、帧率或像素比例与 {size[0]}×{size[1]}、{fps}fps、方形像素不一致，'
                           '已停止预览 → 这是工具内部问题，请把此报错转给开发排查')
    if win != partial:
        partial.unlink(missing_ok=True)
    log(f'[preview] 主画面已截取：{n} 帧，涉及 {len(subset)} 个镜头，用时 {time.time() - t0:.1f} 秒')
    return win, n, notes


def _latest_mix(work: Path) -> Path | None:
    """最新可用的全片混音：优先 runs/ 下按名字（时间戳）最大的 run，退化为旧版共享位"""
    cands = sorted((work / 'runs').glob('*/mix.wav')) if (work / 'runs').is_dir() else []
    legacy = work / 'mix.wav'
    if legacy.exists():
        cands.append(legacy)
    return cands[-1] if cands else None


def _slice_audio(mix: Path, lo: int, hi: int, fps: int, dst: Path) -> Path | None:
    """从全片 mix.wav 切出窗口音轨（同一时间轴的平移，零重算）。"""
    if not mix.exists():
        return None
    with safe_output(dst, suffix='.m4a') as tmp:
        run([FFMPEG, '-y', '-v', 'error', '-ss', f'{lo / fps:.6f}',
             '-t', f'{(hi - lo) / fps:.6f}', '-i', str(mix),
             '-c:a', 'aac', '-b:a', '192k', str(tmp)])
    return dst


def render_preview(project, tl: CompiledTimeline, *, repo_root: str | Path,
                   work: str | Path, out: str | Path, at: AtSpec, dur: float,
                   fx_filter: set[str] | None = None, subs: bool = True,
                   sheet: int = 0, log: Callable = print) -> PreviewResult:
    """窗口预览一条龙。project 只用 render 计划（fonts/workers/crf/preset/width/height）。"""
    repo_root, work, out = Path(repo_root), Path(work), Path(out)
    fps, size = tl.fps, (tl.width, tl.height)
    lo, hi = resolve_window(tl, at, dur=dur)
    single = (hi - lo == 1)
    img_out = out.suffix.lower() in IMG_EXTS
    if img_out and not single:
        raise PreviewError(f'-o {out.name}：只有 --dur 0（单帧）才能输出图片'
                           f' → 多帧预览请输出 .mp4，或加 --sheet 输出拼图')
    notes: list[str] = []
    stages: dict[str, str] = {}
    work = work / 'preview'
    work.mkdir(parents=True, exist_ok=True)
    log(f'[preview] {at.describe()}：预览第 {lo}–{hi} 帧（{(hi - lo) / fps:.2f} 秒），'
        f'定位点在 {_fmt(tl, lo if at.whole_shot else (lo + hi) // 2)}')

    # ── 1-2. base：相交段 → 截窗 → 推镜 ─────────────────────────────
    win, n, nt = _subset_base(tl, lo, hi, work, fps=fps, size=size, log=log)
    notes += nt
    views = window_views(tl, lo, hi)
    if views:
        win2 = work / 'base_window_view.mp4'
        apply_views(win, win2, views, fps=fps, size=size, total_frames=n)
        win.unlink(missing_ok=True)
        win = win2
        stages['推镜'] = f'{len(views)} 个'
    stages['截取主画面'] = f'{n} 帧'

    # ── 3. graphics：只截窗口帧 ─────────────────────────────────────
    scene_data = {'job': tl.job, 'fps': fps, 'width': tl.width, 'height': tl.height,
                  'total_frames': n, 'events': window_events(tl, lo, hi,
                                                             fx_filter=fx_filter, subs=subs)}
    from ..fx.tsx import build_fx_bundle
    from ..fx.jobfx import job_fx_of_timeline
    _job_fx = job_fx_of_timeline(tl)
    bundle = build_fx_bundle(repo_root, work, log=lambda *_: None, job_fx=_job_fx)
    _kinds = {e['kind'] for e in scene_data['events']}
    from ..fx.registry import stage_engine
    scene_data = dict(scene_data, vkfx={'engine': stage_engine(_kinds,
                                                               vk_compat={j['kind'] for j in _job_fx}),
                                        'no_video': 1,
                                        'static': {}, 'segments': [], 'subs': [], 'hideIn': [],
                                        'jobFull': (getattr(tl, 'vkfx', None) or {}).get('jobFull', [])})
    scene = build_scene(work / 'scene.html', timeline=scene_data,
                        fonts=project.render.fonts, repo_root=repo_root,
                        bundle_js=bundle)
    t0 = time.time()
    frames_dir = work / 'frames'
    shutil.rmtree(frames_dir, ignore_errors=True)
    frames_dir.mkdir(parents=True, exist_ok=True)
    from ..render.limits import resolve_workers
    render_frames(scene, frames_dir, width=tl.width, height=tl.height,
                  total_frames=n, workers=resolve_workers(project.render.workers))
    stages['渲染图形层'] = f'{n} 帧，用时 {time.time() - t0:.1f} 秒'

    # ── 4. inserts + 音频 + 合成 ────────────────────────────────────
    t0 = time.time()
    rendered: list[tuple[Insert, Path]] = []
    for i, ins in enumerate(window_inserts(tl, lo, hi)):
        p = (work / f'insert_{i:02d}').with_suffix('.mov' if ins.kind == 'pip' else '.mp4')
        got = build_insert(ins, p, fps=fps, size=size)
        if abs(got - (ins.end - ins.start)) > 1:
            raise PreviewError(f'插入片段 {ins.id} 实际 {got} 帧，与显示窗口 {ins.end - ins.start} 帧不一致'
                               f' → 检查该片段素材是否够长，或缩短对应特效的 duration')
        rendered.append((ins, p))
    audio = _slice_audio(mix, lo, hi, fps, work / 'audio.m4a') \
        if (mix := _latest_mix(work.parent)) is not None else None
    if audio is None:
        notes.append('预览没有声音：还没有完整渲染过，找不到混音结果'
                     ' → 先完整渲染一次（vk render），之后的预览就带声音')
    # 图片后缀输出先合成到临时 mp4 再抽帧（image2 muxer 无 %d 模式只允许 1 帧，
    # 直接把窗口合成进 .png 会报 Could not get frame filename number 2）
    comp_dst = work / 'preview.mp4' if img_out else out
    composite(win, _pattern(frames_dir, n), audio, comp_dst, fps=fps, total_frames=n,
              crf=project.render.crf, preset=project.render.preset, size=size,
              inserts=rendered, log=log)
    shutil.rmtree(frames_dir, ignore_errors=True)
    stages['合成'] = f'用时 {time.time() - t0:.1f} 秒（{len(rendered)} 个插入片段）'

    # ── 5. 单帧模式 → PNG；拼板 ────────────────────────────────────
    sheet_path: Path | None = None
    if single:
        png = out if img_out else Path(str(out).rsplit('.', 1)[0] + '.png')
        with safe_output(png) as tmp:
            run([FFMPEG, '-y', '-v', 'error', '-i', str(comp_dst), '-frames:v', '1', str(tmp)])
        log(f'[preview] 单帧截图：{png}')
        out = png
    if sheet and sheet > 0 and not single:
        sheet_path = _make_sheet(Path(out), sheet, work / 'sheet.png')
        log(f'[preview] {sheet} 帧拼图：{sheet_path}')
    return PreviewResult(out=Path(out), sheet=sheet_path, lo=lo, hi=hi, fps=fps,
                         notes=notes, stages=stages)


def _pattern(frames_dir: Path, n: int) -> str:
    # 位数必须与 render_frames 的 pad 口径一致（len(str(total))），10 的幂处才不会错位
    pad = len(str(max(1, n)))
    return str(frames_dir / f'f%0{pad}d.png')


def _make_sheet(mp4: Path, count: int, dst: Path) -> Path:
    """从预览片均匀抽 count 帧拼成一张 PNG（agent 可直接 read 看）。"""
    mi = probe(mp4)
    n = max(1, mi.video_frames)
    count = max(1, count)
    k = max(1, math.ceil(n / count))
    cols = math.ceil(math.sqrt(count))
    rows = math.ceil(count / cols)
    with safe_output(dst) as tmp:
        run([FFMPEG, '-y', '-v', 'error', '-i', str(mp4),
             '-vf', f"select=not(mod(n\\,{k})),scale=360:-1,tile={cols}x{rows}",
             '-frames:v', '1', '-update', '1', str(tmp)])
    return dst


def _anchor_src(fx) -> str:
    """画布文件里的锚点写法 → --at 表达式（抄过去就能用）。"""
    def one(a) -> str:
        if a is None:
            return '-'
        if isinstance(a, str):
            return a                                   # 'head'/'tail'
        if isinstance(a, ShotAnchor):
            return f"{a.shot}:{a.edge}{a.offset:+g}" if a.offset else f'{a.shot}:{a.edge}'
        occ = f'#{a.occurrence}' if a.occurrence > 1 else ''
        off = f'{a.offset:+g}' if a.offset else ''
        return f'{a.shot}:{a.word}{occ}{off}'
    return one(fx.start) + (' → ' + one(fx.end) if fx.end is not None else f'（+{fx.duration:g}s）')


def list_targets(project, tl: CompiledTimeline, log: Callable = print) -> None:
    """打印段表 + 事件表（全部引擎实测/解析值）。预览前先看这个挑 --at，全程零手算。"""
    fps = tl.fps
    log(f'【镜头】全片 {tl.total_frames} 帧（{tl.total_seconds:.2f} 秒，{fps} 帧/秒）—— --at 直接写镜头 id')
    for c in tl.shots:
        if c.start < 0:
            continue
        log(f'  {c.shot.id:<6} {c.start / fps:7.2f}s → {c.end / fps:7.2f}s'
            f'  （{(c.end - c.start) / fps:5.2f}s）{c.shot.kind}'
            + ('  [%.2f 倍速]' % c.framemap.speed if abs(c.framemap.speed - 1) > 1e-3 else ''))
    log('【特效】—— 最后一列的定位写法可直接用作 --at')
    fx_by_id = {f.id: f for f in project.fx}
    for e in tl.events:
        if e.kind == 'subtitle':
            log(f'  {"subtitle":<14} 字幕，全程 {len(e.data.get("lines", []))} 行（--no-subs 可关）')
            continue
        f = fx_by_id.get(e.id)
        src = _anchor_src(f) if f else ''
        log(f'  {e.id:<14} {e.kind:<10} {e.layer:<8} '
            f'{e.start / fps:7.2f}s → {e.end / fps:7.2f}s（{(e.end - e.start) / fps:4.2f}s）'
            f'  {src}'.rstrip())
    if tl.sfx:
        log('【音效】（不在画面里显示，预览声音来自最近一次完整渲染的混音）')
        for c in tl.sfx:
            log(f'  {c.id:<14} @{c.target_frame / fps:7.2f}s  gain={c.gain}')


__all__ = ['parse_at', 'AtSpec', 'resolve_window', 'render_preview', 'list_targets',
           'window_events', 'window_views', 'window_inserts', 'PreviewResult', 'PreviewError']
