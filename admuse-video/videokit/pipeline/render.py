"""videokit.pipeline.render —— 总装（CompiledTimeline → 成片）"""
from __future__ import annotations

import json
import os
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Optional

from .. import media
from ..guards import run_output_guards, run_timeline_guards
from ..guards.base import Report
from ..guards.static import check_fx_bounds
from ..model import Project
from ..observability import record_span, span
from ..process import child_env
from ..render import audio as A
from ..render.chrome import frame_pattern, render_frames, render_frames_stream
from ..render.scene import build_scene
from ..render.video import Insert, build_base, build_insert, composite, composite_fused
from .compile import CompiledTimeline, compile_project


class RenderError(RuntimeError):
    pass


_INSERT_KIND = {'broll': 'B-roll', 'pip': '画中画小窗', 'bgvideo': '背景视频'}


@dataclass
class RenderResult:
    out: Path
    total_frames: int
    seconds: float
    stages: dict = field(default_factory=dict)
    guard_report: object = None
    work: Optional[Path] = None

    def summary(self) -> str:
        rows = '\n'.join(f'  {k}：{v}' for k, v in self.stages.items())
        return (f'成片已生成：{self.out}\n'
                f'  共 {self.total_frames} 帧（{self.seconds:.1f} 秒）\n{rows}')


def render_timeline(project: Project, tl: CompiledTimeline, *, repo_root: str | Path,
                    work: str | Path, out: str | Path,
                    log: Callable = print, keep_frames: bool = False,
                    skip_guards: bool = False, cache_dir: Path | None = None) -> RenderResult:
    """把编译好的时间轴装成成片。"""
    repo_root, work, out = Path(repo_root), Path(work), Path(out)
    work.mkdir(parents=True, exist_ok=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    fps, size = tl.fps, (tl.width, tl.height)
    stages: dict[str, str] = {}
    t_all = time.time()

    def stage(name: str, t0: float, extra: str = '') -> None:
        if name != '混音':
            record_span(work, name, 'render', t0, time.time())
        stages[name] = f'用时 {time.time() - t0:.1f} 秒' + (f'，{extra}' if extra else '')
        log(f'[render] {name}完成：{stages[name]}')

    # ── 0. 时间轴自检（先炸在渲染前，别等 20 分钟后）────────────────
    if not skip_guards:
        rep = run_timeline_guards(project, tl)
        log(rep.render())
        if not rep.ok:
            raise RenderError(f'时间轴检查不通过（{len(rep.errors)} 条必须修改），本次没有渲染 → '
                              f'下一步：按上面的检查报告改画布，先跑 vk compile <画布> 复查'
                              f'（同一套检查，不渲染），通过后再提交渲染')

    def prepare_scene():
        from ..fx.jobfx import job_fx_of_timeline
        from ..fx.tsx import build_fx_bundle
        with span(work, '构建图形场景（与主画面并行）', 'render'):
            bundle = build_fx_bundle(repo_root, work, log=log, job_fx=job_fx_of_timeline(tl))
            scene = build_scene(work / 'scene.html', timeline=tl.scene_data(),
                                fonts=project.render.fonts, repo_root=repo_root, bundle_js=bundle)
            return scene, bundle

    def prepare_mix():
        with span(work, '混音（与主画面并行）', 'render'):
            return _build_mix_cached(project, tl, work, repo_root=repo_root,
                                     cache_dir=cache_dir, log=log)

    t_mix = time.time()
    with ThreadPoolExecutor(max_workers=2) as preparation:
        mix_future = preparation.submit(prepare_mix)
        scene_future = preparation.submit(prepare_scene)
        t0 = time.time()
        base = work / 'base.mp4'
        got = build_base(tl.cuts, work / 'cuts', base, fps=fps, size=size,
                         views=tl.views, log=log,
                         cache_dir=cache_dir / 'cuts' if cache_dir is not None else None)
        if got != tl.total_frames:
            raise RenderError(
                f'拼接主画面实际得到 {got} 帧，与编译时间轴的 {tl.total_frames} 帧不一致，已停止渲染。'
                '字幕和特效都按编译帧号定位，差一帧就会全片错位 → 请把此报错转给开发排查')
        stage('拼接主画面', t0, f'共 {got} 帧（{got / fps:.1f} 秒）')
        t0 = time.time()
        rendered: list[tuple[Insert, Path]] = []
        for i, ins in enumerate(tl.inserts):
            p = (work / f'insert_{i:02d}_{ins.kind}').with_suffix('.mov' if ins.kind == 'pip' else '.mp4')
            n = build_insert(ins, p, fps=fps, size=size)
            want = ins.end - ins.start
            tol = 5 if ins.kind == 'broll' else 1
            if abs(n - want) > tol:
                raise RenderError(f'第 {i + 1} 个插入片段（{_INSERT_KIND.get(ins.kind, ins.kind)} {ins.id}）'
                                  f'实际 {n} 帧，与显示窗口 {want} 帧不一致（允许差 {tol} 帧），已停止渲染 → '
                                  '检查素材是否够长，或缩短该片段的 duration')
            rendered.append((ins, p))
        if rendered:
            stage('插入片段', t0, f'共 {len(rendered)} 个')
        mix_wav = mix_future.result()
        scene, scene_bundle = scene_future.result()
    stage('混音', t_mix, f'音轨 {media.probe(mix_wav).duration:.1f} 秒（与拼接主画面同时进行）')
    t_scene = time.time()
    from ..render.pm_background import prepare_background
    try:
        adapted = prepare_background(tl, scene=scene, base=base, rendered=rendered,
                                     work=work, log=log)
    except Exception as error:
        raise RenderError('商品蒙太奇花字的背景采样没有完成，已停止渲染，不能按已适配交付。'
                          ' → 检查特效位置、素材和 Chrome 环境后重新提交；'
                          '需要严格保留原片样式时可显式设置 adaptive=False。') from error
    if adapted:
        scene = build_scene(work / 'scene.html', timeline=tl.scene_data(),
                            fonts=project.render.fonts, repo_root=repo_root,
                            bundle_js=scene_bundle)
    record_span(work, '适配图形背景', 'render', t_scene, time.time())
    use_pipe = (not keep_frames) and os.environ.get('VK_GRAPHICS', 'pipe') != 'file'

    t0 = time.time()
    # 并发按容器配额夹紧：画布写多少都不能超本机预算（超出只会更慢且逼近 OOM）
    from ..render.limits import resolve_workers
    workers = resolve_workers(project.render.workers)
    if use_pipe:
        from threading import Event
        cancel = Event()

        def feed(w_fd: int):
            return render_frames_stream(
                scene, w_fd, width=tl.width, height=tl.height,
                total_frames=tl.total_frames, workers=workers,
                cancel_event=cancel, log=log)
        st = composite_fused(base, mix_wav, out, fps=fps, total_frames=tl.total_frames,
                             crf=project.render.crf, preset=project.render.preset,
                             size=size, inserts=rendered, log=log, feed=feed, cancel_event=cancel)
        stage('叠加图形并合成', t0, f'图形层渲染速度 {st.fps:.0f} 帧/秒（边渲染边编码）')
    else:
        # 落盘回退：需要逐帧 PNG 留现场（--keep）或显式 VK_GRAPHICS=file 时走这里
        frames_dir = work / 'frames'
        shutil.rmtree(frames_dir, ignore_errors=True)
        frames_dir.mkdir(parents=True, exist_ok=True)
        st = render_frames(scene, frames_dir, width=tl.width, height=tl.height,
                           total_frames=tl.total_frames, workers=workers)
        n_png = len(list(frames_dir.glob('*.png')))
        if n_png != tl.total_frames:
            raise RenderError(f'特效图形层只截到 {n_png} 张，应有 {tl.total_frames} 帧（截图丢帧），'
                              f'已停止渲染 → 重新提交渲染；仍出现请转给开发排查')
        stage('渲染图形层', t0, f'{n_png} 帧，{st.fps:.0f} 帧/秒（逐帧存图模式）')

        t1 = time.time()
        composite(base, frame_pattern(frames_dir, tl.total_frames), mix_wav, out,
                  fps=fps, total_frames=tl.total_frames, crf=project.render.crf,
                  preset=project.render.preset, size=size, inserts=rendered, log=log)
        stage('合成成片', t1)

        if not keep_frames:
            shutil.rmtree(frames_dir, ignore_errors=True)

    t_check = time.time()
    _broll_coverage_check(base, out, rendered, fps=tl.fps, total=tl.total_frames, log=log)

    # ── 7. 出片自检 ─────────────────────────────────────────────────
    guard_rep = None
    if not skip_guards:
        guard_rep = run_output_guards(project, tl, out)
        log(guard_rep.render())
        if not guard_rep.ok:
            raise RenderError(f'成片检查不通过（{len(guard_rep.errors)} 条必须修改），不能交付；'
                              f'成片文件保留在 {out} 供查看 → 下一步：按上面的检查报告修改后重新渲染')

    mi = media.probe(out)
    record_span(work, '成片验收', 'render', t_check, time.time())
    finished = time.time()
    record_span(work, '渲染完成', 'milestone', finished, finished)
    log(f'[render] 渲染全部完成，总用时 {time.time() - t_all:.1f} 秒')
    return RenderResult(out=out, total_frames=mi.video_frames, seconds=mi.duration,
                        stages=stages, guard_report=guard_rep, work=work)


def _broll_coverage_check(base: Path, out: Path, rendered: list[tuple[Insert, Path]],
                          *, fps: int, total: int, log=print) -> None:
    """broll 窗覆盖验收（防闪帧保险）：每个 broll 窗的首/尾边帧，成片必须与 base 不同"""
    import subprocess
    from ..render.video import FFMPEG

    brolls = [ins for ins, _p in rendered if ins.kind == 'broll']
    if not brolls:
        return
    W, H = 160, 90

    def _edge_frames(path: Path) -> dict[int, bytes]:
        # 每窗取 start+1 / end-2（窗内边帧，避开 enable 半帧边界），一次抽取
        poss = sorted({max(0, min(total - 1, ins.start + 1)) for ins in brolls}
                      | {max(0, min(total - 1, ins.end - 2)) for ins in brolls})
        sel = '+'.join(f'eq(n\\,{n})' for n in poss)
        r = subprocess.run(
            [FFMPEG, '-v', 'error', '-i', str(path),
             '-vf', f'select={sel},scale={W}:{H}', '-frames:v', str(len(poss)), '-f', 'rawvideo', '-pix_fmt', 'gray', '-'],
            capture_output=True, env=child_env())
        if r.returncode != 0 or len(r.stdout) != len(poss) * W * H:
            raise RenderError(f'B-roll 覆盖检查抽帧失败：{path}（ffmpeg：{r.stderr[:200].decode(errors="replace")}）'
                              f' → 重新提交渲染；仍出现请转给开发排查')
        size = W * H
        return {n: r.stdout[i * size:(i + 1) * size] for i, n in enumerate(poss)}

    fb = _edge_frames(base)
    fo = _edge_frames(out)
    bad: list[str] = []
    for ins in brolls:
        for pos in (max(0, min(total - 1, ins.start + 1)),
                    max(0, min(total - 1, ins.end - 2))):
            a, b = fb[pos], fo[pos]
            diff = sum(abs(x - y) for x, y in zip(a, b)) / len(a)
            if diff < 1.0:
                bad.append(f'{ins.id} 第 {pos} 帧')
    if bad:
        raise RenderError(
            'B-roll 没有完全盖住它的显示窗口，窗口边缘漏出了底下的口播画面'
            '（成片在相邻 B-roll 之间会闪一下）：' + '、'.join(bad)
            + ' → 下一步：先看该 B-roll 素材是否短于显示窗口（重新生成更长的素材或缩短窗口）；'
              '素材开头有重复帧的，可在该特效的 data.offset 填要跳过的帧数')


def _build_mix_cached(project: Project, tl: CompiledTimeline, work: Path, *, repo_root: Path,
                      cache_dir: Path | None, log=print) -> Path:
    if cache_dir is None:
        return _build_mix(project, tl, work, repo_root=repo_root, log=log)
    from ..model import asset_candidates, is_url_source
    from ..render.cache import materialize, source_key

    sources = {}

    def identity(file: str) -> dict:
        if is_url_source(file):
            return {'url': file}
        candidates = asset_candidates(file, repo_root=repo_root, assets_root=project.assets_root,
                                      data_dir=project.meta.get('_data_dir', ''))
        source = next((p for p in candidates if p.is_file()), None)
        if source is None:
            return {'missing': file}
        result = source_key(source)
        sources[str(source)] = result
        return result

    tracks = {}
    for name in (() if project.audio.master else ('voice', 'beats', 'sync', 'sfx', 'bgm', 'amb')):
        rows = []
        for item in getattr(tl, name):
            if getattr(item, 'mute', False):
                continue
            row = asdict(item)
            for field in ('src', 'file'):
                if field in row:
                    row[field] = identity(row[field])
            rows.append(row)
        tracks[name] = rows
    key = {'version': 1, 'fps': tl.fps, 'frames': tl.total_frames}
    if project.audio.master:
        key['master'] = identity(project.audio.master)
    else:
        key.update(audio=asdict(project.audio), tracks=tracks,
                   ducks=[asdict(d) for d in tl.ducks])
    final = work / 'mix.wav'

    def build(dst: Path) -> None:
        result = _build_mix(project, tl, work, repo_root=repo_root, log=log)
        if any(source_key(path) != expected for path, expected in sources.items()):
            raise RenderError('混音使用的素材在处理期间被修改，未保存该次音轨，请等待素材稳定后重试。')
        with media.safe_output(dst) as tmp:
            shutil.copyfile(result, tmp)

    def valid(path: Path) -> bool:
        info = media.probe(path)
        return info.has_audio and abs(info.duration - tl.total_seconds) <= 0.05

    materialize(cache_dir / 'audio', key, final, build=build, validate=valid)
    return final


def _build_mix(project: Project, tl: CompiledTimeline, work: Path, *, repo_root: Path,
               log=print) -> Path:
    """混音：口播 + 素材同期声 + 音效 + BGM + 环境声 → loudnorm"""
    fps, total = tl.fps, tl.total_frames
    ap = project.audio
    if ap.master:
        # 整轨直通（legacy/GT）：预混好的最终音轨原样进片，只锁音画等长。
        # 必须走 asset_candidates（与 compile/guard 同一套）：渲染 worker 的 cwd
        # 是 run 目录，按 cwd 解析会把仓库相对路径解析成「找不到」
        from ..model import asset_candidates
        cands = asset_candidates(ap.master, repo_root=repo_root,
                                 assets_root=project.assets_root,
                                 data_dir=project.meta.get('_data_dir', ''))
        _m = next((c for c in cands if c.exists()), None)
        if _m is None:
            raise RenderError('整轨音频 AudioPlan.master 的文件找不到：' + ap.master
                              + '；找过：' + ' / '.join(str(c) for c in cands)
                              + ' → 改成存在的文件路径')
        raw = work / 'mix_raw.wav'
        shutil.copyfile(_m, raw)
        final = work / 'mix.wav'
        final.parent.mkdir(parents=True, exist_ok=True)
        # 转成 PCM 再裁剪：master 允许是 mp3/m4a/mp4 等压缩音频，`-c copy` 会把
        # AAC 流装进 wav 壳，得到一个头对得上、数据不全的坏文件（下游量到 0.05 秒）
        media.run([media.FFMPEG, '-y', '-v', 'error', '-i', str(raw),
                   '-t', f'{total / fps:.6f}', '-vn', '-c:a', 'pcm_s16le', str(final)])
        got = media.probe(final).duration
        want = total / fps
        if abs(got - want) > 0.05:
            raise RenderError(f'整轨音频 {got:.2f} 秒与画面 {want:.2f} 秒不等长（差 {(got - want) * 1000:.0f} 毫秒）'
                              f' → 换一条与成片等长的音频，或调整画面时长')
        log(f'[audio] 直接使用整轨音频 {_m.name}（{got:.1f} 秒，不再单独混口播/sfx/BGM）')
        return final
    voice, _ = A.build_voice(tl.voice, total_frames=total, fps=fps,
                             target_dbfs=ap.voice_target_dbfs,
                             gain_cap=ap.voice_gain_cap, beats=tl.beats, log=log)
    tracks = [voice]
    sfx_report: list[dict] = []
    if tl.sfx:
        sfx_track, sfx_report = A.build_sfx(tl.sfx, total_frames=total, fps=fps,
                                            gain=ap.sfx_gain, log=log)
        tracks.append(sfx_track)
    if tl.bgm:
        tracks.append(A.build_bgm(tl.bgm, tl.ducks, total_frames=total, fps=fps, log=log))
    if tl.amb:
        tracks.append(A.build_amb(tl.amb, total_frames=total, fps=fps, log=log))
    if tl.sync:
        tracks.append(A.build_sync(tl.sync, total_frames=total, fps=fps,
                                   level_dbfs=ap.source_audio_dbfs, log=log))
    # 音效对位复核：峰值误差超半帧就是排轴/解码出了问题（不该靠肉眼听）
    off = [r for r in sfx_report if r.get('error_frames', 0) > 0.5]
    if off:
        raise RenderError(f'{len(off)} 条音效的实际响起时刻偏离设定位置超过半帧：'
                          + '、'.join(f'音效 {r["id"]} 偏 {r["error_frames"]:.1f} 帧' for r in off[:5])
                          + ' → 这是工具内部问题，请把此报错转给开发排查')
    mixed = A.mix(tracks)
    raw = work / 'mix_raw.wav'
    media.write_wav(raw, mixed, sr=A.SR)
    final = work / 'mix.wav'
    A.loudnorm(raw, final, i=ap.loudnorm_i, tp=ap.loudnorm_tp, lra=ap.loudnorm_lra, log=log)
    # 音轨长度复核（音画等长是硬约束，不是「尽量」）
    want = total / fps
    got = media.probe(final).duration
    if abs(got - want) > 0.05:
        raise RenderError(f'混音后的音轨 {got:.2f} 秒与画面 {want:.2f} 秒不等长（差 {(got - want) * 1000:.0f} 毫秒），'
                          f'已停止渲染 → 这是工具内部问题，请把此报错转给开发排查')
    return final


@media.probe_scope()
def render_project(project: Project, *, repo_root: str | Path, work: str | Path,
                   out: str | Path, asr_dir: str | Path | None = None,
                   takes: dict | None = None, log: Callable = print,
                   keep_frames: bool = False, skip_guards: bool = False,
                   asr_sidecars: dict[str, str] | None = None,
                   state_dir: str | Path | None = None) -> RenderResult:
    """编译 + 总装一条龙（cli `vk render` 的入口）"""
    from ..render.ocr import check_project
    if not skip_guards:
        bounds = Report(check_fx_bounds(project))
        if not bounds.ok:
            log(bounds.render())
            raise RenderError(f'特效定位检查不通过（{len(bounds.errors)} 条必须修改），本次没有编译/渲染 → '
                              f'按上面的报告改 data 字段后，先跑 vk check <画布> 复查')
    with span(Path(work), '口播与字幕检查', 'render'):
        check_project(project, Path(repo_root), Path(state_dir or work), log=log)
    with span(Path(work), '编译时间轴', 'render'):
        tl = compile_project(project, repo_root=repo_root, work=work,
                             asr_dir=asr_dir, takes=takes, log=log,
                             asr_sidecars=asr_sidecars, state_dir=state_dir)
    (Path(work) / 'timeline.json').write_text(
        json.dumps(tl.to_json(), ensure_ascii=False, indent=1), encoding='utf-8')
    for w in tl.warnings:
        log(f'[warn] {w}')
    return render_timeline(project, tl, repo_root=repo_root, work=work, out=out,
                           log=log, keep_frames=keep_frames, skip_guards=skip_guards,
                           cache_dir=Path(state_dir or work) / 'cache' / 'render')


__all__ = ['render_project', 'render_timeline', 'RenderResult', 'RenderError']
