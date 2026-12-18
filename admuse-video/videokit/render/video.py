"""videokit.render.video —— 画面层合成（ffmpeg）"""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path

from ..media import CFR, FFMPEG, FFPROBE, MediaError, probe, probe_scope, run, safe_output
from ..process import child_env, cpu_threads, ffmpeg_args
from .chrome import RenderError

_DEV = ' → 这是工具内部问题，请把此报错转给开发排查'


def _auto_jobs(n: int, *, per_job_cores: int = 1) -> int:
    """按本进程的计算线程预算折算并行任务数，不按整机核数发车。"""
    return max(1, min(n, cpu_threads() // per_job_cores))


@dataclass
class ShotCut:
    """一个 shot 的剪辑指令（全部帧域，来自 FrameMap）。"""
    shot: str
    src: str
    kept_runs: list[tuple[int, int]]     # 源帧区间（半开）
    speed: float = 1.0
    out_frames: int = 0                  # 期望输出帧数（断言用）
    mute: bool = False
    trans_out: str = ''                  # 与下一镜之间的转场（''=硬切；白名单见 model.TRANSITIONS）
    trans_frames: int = 0                # 转场时长（帧）；本镜尾部与下镜头部各被吃 T 帧，转场段补回 T 帧
    still: bool = False                  # 板式镜头：素材是静态图，-loop 1 补满 out_frames 帧（图文片）
    output_window: tuple[int, int] | None = None  # 剪辑变速及 fps 重采样后的输出帧窗口 [lo, hi)


@dataclass
class ViewMove:
    """推镜/缩放（段内子窗口）：scale + 焦点百分比，纯 ffmpeg 几何。"""
    start: int          # 全片输出帧
    end: int
    scale: float = 1.0
    focus_x: float = 50.0   # 百分比
    focus_y: float = 42.0


@dataclass
class Insert:
    """视频类插入：B-roll 全屏 / PiP 小窗。"""
    id: str
    kind: str                      # 'broll' | 'pip'
    src: str
    start: int                     # 全片输出帧
    end: int
    src_offset: int = 0            # 源起始帧
    speed: float = 1.0             # 源帧/输出帧（1.0=原速；<1=整体慢放，broll 分镜吸附延长按钮，）
    kept_runs: list[tuple[int, int]] | None = None
    win: tuple[int, int] | None = None
    # 几何（PiP）
    box: tuple[int, int, int, int] | None = None     # x,y,w,h
    radius: int = 0
    face: tuple[float, float, float, float] | None = None   # cx,cy,w,h（源像素）
    fit_scale: float | None = None   # 人脸高占窗比例（人脸约占窗口高 0.66；缺省 0.78）
    anchor: float = 0.45             # 人脸中心纵向锚点（窗高比例）
    fit: str = 'cover'
    opacity_in: int = 0            # 淡入帧数


def _vf_trim_runs(runs: list[tuple[int, int]], fps: int) -> str:
    """多段保留 → select 表达式（帧精确，比 trim 链省进程）。"""
    if not runs:
        return 'select=0'
    conds = '+'.join(f'between(n\\,{a}\\,{b - 1})' for a, b in runs)
    return f'select={conds},setpts=N/{fps}/TB'


@probe_scope()
def cut_shot(cut: ShotCut, dst: str | Path, *, fps: int, size: tuple[int, int],
             threads: int | None = None, cache_dir: Path | None = None, log=None) -> int:
    """剪一个 shot → CFR 片段（无音轨；音频由 audio 模块另行处理，避免两条时间轴）。

    返回实测输出帧数；output_window 只在 fps 重采样之后截取，不改变源帧选择与变速相位。
    """
    W, H = size
    src = cut.src
    window = cut.output_window
    want = cut.out_frames
    if window is not None:
        lo, hi = window
        if (not isinstance(lo, int) or not isinstance(hi, int)
                or not 0 <= lo < hi <= cut.out_frames):
            raise MediaError(f'镜头 {cut.shot} 的输出帧窗口 {window} 超出计划范围 [0, {cut.out_frames})，'
                             f'已停止剪辑{_DEV}')
        want = hi - lo
        if window == (0, cut.out_frames):
            window = None  # 完整窗口沿用全片剪辑缓存及编码路径。
    window_vf = ([f'trim=start_frame={window[0]}:end_frame={window[1]},setpts=N/{fps}/TB']
                 if window is not None else [])

    def measured_output() -> int:
        got = probe(dst).video_frames
        if cut.output_window is not None and got != want:
            raise MediaError(f'镜头 {cut.shot} 的输出帧窗口剪出来 {got} 帧，应为 {want} 帧，'
                             f'继续渲染会让字幕和特效错位，已停止{_DEV}')
        return got

    if cache_dir is not None:
        from .cache import materialize, source_key
        identity = source_key(src)
        key = {'version': 2, 'source': identity, 'runs': cut.kept_runs,
               'speed': cut.speed, 'frames': cut.out_frames, 'still': cut.still,
               'fps': fps, 'size': size, 'encoder': 'libx264-crf14-veryfast', 'cfr': CFR}
        if window is not None:
            key.update(version=3, output_window=window)

        def valid(path: Path) -> bool:
            info = probe(path)
            return ((info.width, info.height) == size and abs(info.fps - fps) <= 0.01
                    and abs(info.sample_aspect_ratio - 1.0) <= 1e-6
                    and (not want or info.video_frames == want))

        def build(path: Path) -> None:
            cut_shot(cut, path, fps=fps, size=size, threads=threads)
            if source_key(src) != identity:
                raise MediaError(f'镜头 {cut.shot} 的原片在剪辑期间被修改，已停止，避免复用错误片段。')

        hit = materialize(cache_dir, key, Path(dst), build=build, validate=valid)
        if log:
            log(f'[base] 镜头 {cut.shot} ' + ('剪辑内容未变化，复用已编码片段。' if hit else '已完成剪辑与画幅处理，后续相同剪辑可直接复用。'))
        return measured_output()
    mi = probe(src)
    if cut.still:
        # 板式镜头：静态图 -loop 1 补满窗口帧数（帧数由配音窗口/时长给出，见 compile）。
        # 不走 select（图片没有源帧概念），直接 -frames:v 钉死输出帧数 —— 帧账本断言在 build_base。
        vf = []
        if (mi.width, mi.height) != (W, H):
            vf.append(f'scale={W}:{H}:force_original_aspect_ratio=increase')
            vf.append(f'crop={W}:{H}')
        vf += [f'fps={fps}', 'setsar=1', *window_vf]
        with safe_output(dst) as tmp:
            run([FFMPEG, '-y', '-v', 'error', '-loop', '1', '-i', str(src),
                 '-vf', ','.join(vf), '-frames:v', str(want), '-an', *CFR,
                 '-c:v', 'libx264', '-crf', '14', '-preset', 'veryfast', '-pix_fmt', 'yuv420p',
                 '-movflags', '+faststart', str(tmp)], threads=threads)
        return measured_output()
    vf = [_vf_trim_runs(cut.kept_runs, fps)]
    if cut.speed != 1.0:
        vf.append(f'setpts=PTS/{cut.speed}')
    # Resample before scaling: the scaler can drop the final frame duration.
    vf.append(f'fps={fps}')
    vf.extend(window_vf)
    if (mi.width, mi.height) != (W, H):
        vf.append(f'scale={W}:{H}:force_original_aspect_ratio=increase')
        vf.append(f'crop={W}:{H}')
    vf.append('setsar=1')
    with safe_output(dst) as tmp:
        run([FFMPEG, '-y', '-v', 'error', '-i', str(src),
             '-vf', ','.join(vf), '-an', *CFR, '-r', str(fps),
             '-c:v', 'libx264', '-crf', '14', '-preset', 'veryfast', '-pix_fmt', 'yuv420p',
             '-movflags', '+faststart', str(tmp)], threads=threads)
    return measured_output()


def _transition_segment(a_path: Path, b_path: Path, n_a: int, mode: str, t: int,
                        dst: Path, *, fps: int) -> int:
    """边界转场段（时长守恒版）：恰好 t 帧，两侧镜各让 t/2"""
    assert t % 2 == 0, f'转场帧数必须为偶数：{t}'
    h = t // 2
    td = t / fps
    with safe_output(dst) as tmp:
        run([FFMPEG, '-y', '-v', 'error',
             '-i', str(a_path), '-i', str(b_path),
             '-filter_complex',
             f'[0:v]trim=start_frame={n_a-h}:end_frame={n_a},setpts=PTS-STARTPTS,fps={fps},'
             f'tpad=stop_mode=clone:stop={h}[a];'
             f'[1:v]trim=end_frame={h},setpts=PTS-STARTPTS,fps={fps},'
             f'tpad=start={h}:start_mode=clone[b];'
             f'[a][b]xfade=transition={mode}:duration={td:.6f}:offset=0[v]',
             '-map', '[v]', '-an', *CFR, '-r', str(fps),
             '-c:v', 'libx264', '-crf', '14', '-preset', 'veryfast', '-pix_fmt', 'yuv420p',
             str(tmp)])
    got = probe(dst).video_frames
    if got != t:
        raise AssertionError(f'转场片段 {dst.name} 实际 {got} 帧，应为 {t} 帧，已停止渲染{_DEV}')
    return got


def _concat_cfr(parts: list[Path], dst: Path, fps: int) -> None:
    """CFR 段拼接重编码——用 concat **filter**（帧精确：输出帧数 = 各输入帧数之和）"""
    fc = ';'.join(f'[{i}:v]setpts=PTS-STARTPTS[v{i}]' for i in range(len(parts)))
    fc += ';' + ''.join(f'[v{i}]' for i in range(len(parts))) + f'concat=n={len(parts)}:v=1:a=0[v]'
    with safe_output(dst) as tmp:
        run([FFMPEG, '-y', '-v', 'error', *[a for p in parts for a in ('-i', str(p.resolve()))],
             '-filter_complex', fc, '-map', '[v]',
             *CFR, '-r', str(fps),
             '-c:v', 'libx264', '-crf', '14', '-preset', 'veryfast', '-pix_fmt', 'yuv420p',
             str(tmp)])


def _concat_compatible(parts: list[Path]) -> bool:
    """Stream copy requires matching codec headers, geometry and timebase."""
    import json

    keys = ('codec_name', 'profile', 'level', 'width', 'height', 'pix_fmt',
            'sample_aspect_ratio', 'time_base', 'r_frame_rate', 'extradata_hash',
            'color_range', 'color_space', 'color_transfer', 'color_primaries', 'field_order')
    signatures = []
    for part in parts:
        data = json.loads(run([FFPROBE, '-v', 'error', '-select_streams', 'v:0',
                               '-show_streams', '-show_data_hash', 'sha256',
                               '-of', 'json', str(part)]).stdout)
        streams = data.get('streams') or []
        if not streams or not streams[0].get('extradata_hash'):
            return False
        signatures.append(tuple(streams[0].get(k) for k in keys))
    return bool(signatures) and all(s == signatures[0] for s in signatures)


def _concat_shot_cuts(parts: list[Path], counts: list[int], dst: str | Path,
                      fps: int) -> None:
    """Only freshly encoded, uniform hard-cut clips may skip a second encode."""
    import tempfile

    if len(parts) == 1:
        import shutil
        with safe_output(dst) as tmp:
            shutil.copyfile(parts[0], tmp)
        return
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=Path(dst).parent, suffix='.ffconcat')
    try:
        with os.fdopen(fd, 'w') as manifest:
            manifest.write('ffconcat version 1.0\n')
            for part, count in zip(parts, counts):
                path = str(part.resolve()).replace("'", "'\\''")
                # Container duration may be rounded; offsets use the frame clock.
                manifest.write(f"file '{path}'\nduration {count / fps:.9f}\n")
        try:
            if not _concat_compatible(parts):
                raise MediaError('硬切片段的编码信息不一致')
            with safe_output(dst) as tmp:
                run([FFMPEG, '-y', '-v', 'error', '-f', 'concat', '-safe', '0',
                     '-i', name, '-map', '0:v:0', '-an', '-c:v', 'copy', str(tmp)])
                mi = probe(tmp)
                if (mi.video_frames != sum(counts) or abs(mi.fps - fps) > 0.01
                        or abs(mi.video_duration - sum(counts) / fps) > 0.5 / fps):
                    raise MediaError('硬切拼接结果与帧时间轴不一致')
        except MediaError:
            _concat_cfr(parts, dst, fps)
    finally:
        Path(name).unlink(missing_ok=True)


def build_base(cuts: list[ShotCut], work: str | Path, dst: str | Path, *,
               fps: int, size: tuple[int, int], views: list[ViewMove] | None = None,
               jobs: int = 0, log=print, cache_dir: Path | None = None) -> int:
    """逐 shot 剪（并行）→ 硬切无损拼接 / 转场重编码 → base.mp4"""
    if any(c.output_window is not None for c in cuts) and any(c.trans_out for c in cuts):
        raise MediaError(f'输出帧窗口不能用于带转场的镜头子集，已停止剪辑{_DEV}')
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    (work / 'clips.json').unlink(missing_ok=True)
    parts: list = [None] * len(cuts)
    counts: list[int] = [0] * len(cuts)

    nj = max(1, min(jobs or _auto_jobs(len(cuts)), len(cuts), cpu_threads()))
    # 多路并行时每路只给一个线程，并行度全交给任务池；单路才用满预算。
    shot_threads = None if nj == 1 else 1

    def _one(i: int, c: ShotCut) -> None:
        p = work / f'cut_{c.shot}.mp4'
        from ..observability import span
        with span(work.parent, '剪辑与画幅处理', 'render', unit=f'镜头 {c.shot}'):
            got = cut_shot(c, p, fps=fps, size=size, threads=shot_threads, cache_dir=cache_dir, log=log)
        want = c.out_frames if c.output_window is None else c.output_window[1] - c.output_window[0]
        if want and got != want:
            raise AssertionError(
                f'镜头 {c.shot} 剪出来 {got} 帧，与时间轴计划的 {want} 帧不一致，'
                f'继续渲染会让字幕和特效错位，已停止{_DEV}')
        parts[i] = p
        counts[i] = got

    if nj > 1:
        with ThreadPoolExecutor(max_workers=nj) as ex:
            futs = [ex.submit(_one, i, c) for i, c in enumerate(cuts)]
            for f in as_completed(futs):
                f.result()          # 第一个异常直接抛出，其余任务随 with 退出等完
    else:
        for i, c in enumerate(cuts):
            _one(i, c)
    parts = [p for p in parts if p is not None]

    # ── 转场段 + 让位后的镜身（默认无转场 = 零额外工作，原样 concat）──
    # pieces[idx] 是第 idx 镜的装配件（镜身 [+ 转场段]），并行填充后按序展平。
    pieces: list[list[tuple[Path, int]]] = [[] for _ in cuts]

    def _piece(idx: int, c: ShotCut, nxt: ShotCut | None) -> None:
        """本镜的装配件：无转场直接用整段；有转场则镜身裁尾 + 生成转场段。"""
        n_i = probe(parts[idx]).video_frames
        t_out = c.trans_frames if c.trans_out else 0
        t_in = cuts[idx - 1].trans_frames if idx > 0 and cuts[idx - 1].trans_out else 0
        if t_out:
            if nxt is None:
                raise AssertionError(f'镜头 {c.shot} 是最后一镜，转场 transition_out 没有下一个镜头可以转'
                                     f' → 删掉它，或写在倒数第二个镜头上')
            if not (0 < t_out and t_out % 2 == 0 and 2 * t_out < n_i
                    and c.speed == 1.0 and nxt.speed == 1.0):
                raise AssertionError(
                    f'镜头 {c.shot} 的转场 {c.trans_out}（{t_out} 帧）不合法：转场帧数必须是偶数、'
                    f'小于本镜头帧数的一半（本镜 {n_i} 帧），且前后两个镜头都不能变速'
                    f' → 调小 transition_frames，或去掉变速镜头上的转场')
        if t_in == 0 and t_out == 0:
            pieces[idx].append((parts[idx], n_i))
            return
        lo, hi = t_in // 2, n_i - t_out // 2     # 各让转场长的一半（守恒，见 _transition_segment）
        if not (0 <= lo < hi):
            raise AssertionError(f'镜头 {c.shot} 被前后转场占满，镜头本身没有画面了 → 调小 transition_frames')
        body = work / f'body_{c.shot}.mp4'
        with safe_output(body) as tmp:
            run([FFMPEG, '-y', '-v', 'error',
                 *([] if lo == 0 else ['-ss', f'{lo / fps:.6f}']), '-i', str(parts[idx]),
                 '-frames:v', str(hi - lo), *CFR, '-r', str(fps),
                 '-c:v', 'libx264', '-crf', '14', '-preset', 'veryfast', '-pix_fmt', 'yuv420p',
                 str(tmp)])
        got = probe(body).video_frames
        if got != hi - lo:
            raise AssertionError(f'镜头 {c.shot} 去掉转场部分后实际 {got} 帧，应为 {hi - lo} 帧，已停止渲染{_DEV}')
        pieces[idx].append((body, got))
        if t_out:
            tr = work / f'trans_{c.shot}_{c.trans_out}.mp4'
            got = _transition_segment(parts[idx], parts[idx + 1], n_i,
                                      c.trans_out, t_out, tr, fps=fps)
            pieces[idx].append((tr, got))

    if any(c.trans_out for c in cuts):
        if nj > 1:
            with ThreadPoolExecutor(max_workers=nj) as ex:
                futs = [ex.submit(_piece, i, c, cuts[i + 1] if i + 1 < len(cuts) else None)
                        for i, c in enumerate(cuts)]
                for f in as_completed(futs):
                    f.result()
        else:
            for i, c in enumerate(cuts):
                _piece(i, c, cuts[i + 1] if i + 1 < len(cuts) else None)
        parts = [p for piece in pieces for p, _ in piece]

    # Transition pieces keep the frame-exact filter path; hard cuts are uniform encodes.
    if cuts and not any(c.trans_out for c in cuts):
        _concat_shot_cuts(parts, counts, dst, fps)
    else:
        _concat_cfr(parts, dst, fps)
    total = probe(dst).video_frames
    log(f'[base] 主画面已拼接：{len(parts)} 个片段，共 {total} 帧（{total / fps:.1f} 秒）'
        + (f'，含 {sum(1 for c in cuts if c.trans_out)} 个转场'
           if any(c.trans_out for c in cuts) else ''))
    if views:
        dst2 = Path(str(dst).replace('.mp4', '.view.mp4'))
        total = apply_views(dst, dst2, views, fps=fps, size=size, total_frames=total)
        Path(dst2).replace(dst)
    elif cuts and not any(c.trans_out for c in cuts):
        from ..asr.tencent import write_json_atomic
        clips, start = [], 0
        for cut, part, count in zip(cuts, parts, counts):
            clips.append({'id': cut.shot, 'start': start, 'end': start + count, 'file': part.name})
            start += count
        if start == total:
            write_json_atomic(work / 'clips.json', {'fps': fps, 'width': size[0],
                                                    'height': size[1], 'clips': clips})
    return total


def apply_views(src: str | Path, dst: str | Path, views: list[ViewMove], *,
                fps: int, size: tuple[int, int], total_frames: int,
                jobs: int = 0) -> int:
    """推镜：按 view 区间分段缩放裁切后重拼（段内恒定 scale）"""
    W, H = size
    src, dst = Path(src), Path(dst)
    work = dst.parent / (dst.stem + '_views')
    work.mkdir(parents=True, exist_ok=True)
    filled = _fill_views(views, total_frames)

    nj = max(1, min(jobs or _auto_jobs(len(filled)), len(filled), cpu_threads()))
    seg_threads = None if nj == 1 else 1

    def _render_seg(i: int, v: ViewMove) -> Path:
        out = work / f'v{i:04d}.mp4'
        n = v.end - v.start
        ss = v.start / fps
        if v.scale <= 1.0001:
            vf = f'setpts=N/{fps}/TB'
        else:
            sw, sh = int(round(W * v.scale)), int(round(H * v.scale))
            sw += sw % 2
            sh += sh % 2
            x = int(round((sw - W) * v.focus_x / 100.0))
            y = int(round((sh - H) * v.focus_y / 100.0))
            x = max(0, min(sw - W, x))
            y = max(0, min(sh - H, y))
            vf = f'setpts=N/{fps}/TB,scale={sw}:{sh},crop={W}:{H}:{x}:{y}'
        with safe_output(out) as tmp:
            run([FFMPEG, '-y', '-v', 'error', '-ss', f'{ss:.6f}', '-i', str(src),
                 '-frames:v', str(n), '-vf', vf, '-an', *CFR, '-r', str(fps),
                 '-c:v', 'libx264', '-crf', '14', '-preset', 'veryfast',
                 '-pix_fmt', 'yuv420p', str(tmp)], threads=seg_threads)
        got = probe(out).video_frames
        if got != n:
            raise AssertionError(f'第 {i + 1} 个推镜（第 {v.start}–{v.end} 帧）实际输出 {got} 帧，'
                                 f'应为 {n} 帧（截取定位不准），已停止渲染{_DEV}')
        return out

    segs: list = [None] * len(filled)
    if nj > 1:
        with ThreadPoolExecutor(max_workers=nj) as ex:
            futs = {ex.submit(_render_seg, i, v): i for i, v in enumerate(filled)}
            for f in as_completed(futs):
                segs[futs[f]] = f.result()
    else:
        for i, v in enumerate(filled):
            segs[i] = _render_seg(i, v)
    segs = [p for p in segs if p is not None]
    _concat_shot_cuts(segs, [v.end - v.start for v in filled], dst, fps)
    return probe(dst).video_frames


def _fill_views(views: list[ViewMove], total: int) -> list[ViewMove]:
    """补齐空隙为 scale=1.0，保证完整覆盖 [0,total)，且严格不重叠"""
    vs = sorted(views, key=lambda v: v.start)
    out: list[ViewMove] = []
    cur = 0
    for v in vs:
        if v.start > cur:
            out.append(ViewMove(cur, v.start))
        lo = max(v.start, cur)
        if v.end > lo:
            out.append(ViewMove(lo, v.end, v.scale, v.focus_x, v.focus_y))
            cur = v.end
    if cur < total:
        out.append(ViewMove(cur, total))
    return [v for v in out if v.end > v.start]


def _pip_mask(w: int, h: int, radius: int, dst: Path) -> Path:
    """生成一次圆角矩形 alpha 蒙版 PNG（确定性，同几何复用）"""
    if dst.exists():
        return dst
    r = max(1.0, min(float(radius), min(w, h) / 2 - 0.5))
    dx = f'max(0\\,abs(X-{w / 2:.1f})-{w / 2 - r:.1f})'
    dy = f'max(0\\,abs(Y-{h / 2:.1f})-{h / 2 - r:.1f})'
    shape = f"255*clip(({r:.1f}-hypot({dx}\\,{dy}))/1.5\\,0\\,1)"
    run([FFMPEG, '-y', '-v', 'error', '-filter_complex',
         f"color=black:s={w}x{h}:d=1,format=rgba,"
         f"geq=r='{shape}':g='{shape}':b='{shape}':a='{shape}'[mask]",
         '-map', '[mask]', '-frames:v', '1', str(dst)])
    return dst


def build_insert(ins: Insert, dst: str | Path, *, fps: int, size: tuple[int, int]) -> int:
    """把一个 insert 渲成带 alpha 的片段（PiP 走圆角遮罩；broll 走全屏不透明）。"""
    W, H = size
    src = ins.src
    n = ins.end - ins.start
    if ins.kind == 'broll':
        # speed<1 = 整体慢放（分镜吸附把窗延长到下一个 a-roll 切点：源内容不变、帧间隔拉长，
        # setpts 乘 1/speed 后由 fps 滤镜补帧，输出帧数 = 窗长， CFR 不变）
        vf = [f'select=gte(n\\,{ins.src_offset}),setpts=N/{fps * ins.speed:g}/TB',
              f'scale={W}:{H}:force_original_aspect_ratio=increase', f'crop={W}:{H}',
              f'fps={fps}', f'tpad=stop_mode=clone:stop_duration={4 / fps:.6f}',
              f'trim=end_frame={n}', 'setpts=N/%d/TB' % fps,
              f'settb=1/{fps}']   # 整数 PTS（tb=1/fps，PTS=N）：composite 防闪烁吸附的前提
        with safe_output(dst) as tmp:
            run([FFMPEG, '-y', '-v', 'error', '-i', str(src), '-vf', ','.join(vf), '-an',
                 *CFR, '-r', str(fps), '-c:v', 'libx264', '-crf', '14',
                 '-preset', 'veryfast', '-pix_fmt', 'yuv420p', str(tmp)])
        return probe(dst).video_frames
    if ins.kind == 'bgvideo':
        # 屏底：同主题 b-roll 模糊压暗垫在全屏机制屏下（禁纯渐变断档）；
        # 组件侧用 bg_video 的存在性切半透明渐变，视频本体由这里贴入
        vf = [f'select=gte(n\\,{ins.src_offset}),setpts=N/{fps}/TB',
              f'scale={W}:{H}:force_original_aspect_ratio=increase', f'crop={W}:{H}',
              'boxblur=18:2', 'eq=brightness=-0.18:saturation=0.8',
              f'fps={fps}', f'trim=end_frame={n}', 'setpts=N/%d/TB' % fps,
              f'settb=1/{fps}']
        with safe_output(dst) as tmp:
            run([FFMPEG, '-y', '-v', 'error', '-i', str(ins.src), '-vf', ','.join(vf), '-an',
                 *CFR, '-r', str(fps), '-c:v', 'libx264', '-crf', '14',
                 '-preset', 'veryfast', '-pix_fmt', 'yuv420p', str(tmp)])
        return probe(dst).video_frames
    if ins.kind == 'pip':
        if not ins.face or not ins.box:
            raise ValueError(f'画中画 {ins.id} 缺少人脸位置或小窗位置（face/box），无法渲染{_DEV}')
        x, y = ins.box[0], ins.box[1]
        w0, h0 = ins.box[2], (ins.box[3] if len(ins.box) > 3 else ins.box[2])
        cx, cy, _fw, fh = ins.face
        mi = probe(src)
        if ins.fit_scale is not None:
            # 口径：min(高向 fit, 宽向 fit*1.09)，恰好盖满窗口即可
            s = max(min(w0 * ins.fit_scale / fh, h0 * ins.fit_scale * 1.09 / _fw),
                    w0 / mi.width, h0 / mi.height)
        else:
            s = max(min(w0, h0) * 0.78 / fh,
                    w0 * 1.15 / mi.width, h0 * 1.15 / mi.height)
        tx = min(0.0, max(w0 - mi.width * s, w0 / 2 - cx * s))
        ty = min(0.0, max(h0 - mi.height * s, h0 * ins.anchor - cy * s))
        if ins.kept_runs is not None and ins.win is not None:
            lo, hi = ins.win
            vf = [_vf_trim_runs(ins.kept_runs, fps)]
            if ins.speed != 1.0:
                vf.append(f'setpts=PTS/{ins.speed}')
            vf += [f'crop={w0 / s:.3f}:{h0 / s:.3f}:{-tx / s:.3f}:{-ty / s:.3f}',
                   f'scale={w0}:{h0}', f'fps={fps}',
                   f'trim=start_frame={lo}:end_frame={hi}',
                   'tpad=stop_mode=clone:stop_duration=1',
                   f'trim=end_frame={n}',
                   'setpts=N/%d/TB' % fps, f'settb=1/{fps}']
        else:
            vf = [f'select=gte(n\\,{ins.src_offset}),setpts=N/{fps}/TB',
              f'crop={w0 / s:.3f}:{h0 / s:.3f}:{-tx / s:.3f}:{-ty / s:.3f}',
              f'scale={w0}:{h0}', f'fps={fps}', f'trim=end_frame={n}',
              'setpts=N/%d/TB' % fps, f'settb=1/{fps}']
        dst = Path(dst)
        mask = _pip_mask(w0, h0, ins.radius or min(w0, h0) // 2,
                         dst.parent / f'pip_mask_{w0}x{h0}r{ins.radius or 0}.png')
        with safe_output(dst.parent / (dst.stem + '_sq.mp4')) as sq, \
                safe_output(dst) as tmp:
            run([FFMPEG, '-y', '-v', 'error', '-i', str(src),
                 '-vf', ','.join(vf), '-an', *CFR, '-r', str(fps),
                 '-c:v', 'libx264', '-crf', '14', '-preset', 'veryfast',
                 '-pix_fmt', 'yuv420p', str(sq)])
            # alphamerge：方窗视频 + 圆形蒙版 → alpha；ProRes 4444 保 alpha 进 overlay
            run([FFMPEG, '-y', '-v', 'error', '-i', str(sq), '-loop', '1', '-i', str(mask),
                 '-filter_complex', '[0:v][1:v]alphamerge=shortest=1', '-an',
                 '-c:v', 'prores_ks', '-profile:v', '4444',
                 '-pix_fmt', 'yuva444p10le', str(tmp)])
        return probe(dst).video_frames
    raise ValueError(f'插入片段 {ins.id} 的类型 {ins.kind} 不支持（只支持 broll / pip / bgvideo）')


def _overlay_chain(inserts: list[tuple[Insert, Path]] | None,
                   fps: int, *, background: str | None = None) -> tuple[list[str], str, int, list[str], str]:
    """composite 与 composite_fused 共用的 filter_complex 片段（inserts + 图形层 overlay）"""
    inserts = inserts or []

    def step(i: int, ins: Insert, src: str) -> str:
        px, py = (ins.box[0], ins.box[1]) if (ins.kind == 'pip' and ins.box) else (0, 0)
        lo, hi = (ins.start - 0.5) / fps, (ins.end - 0.5) / fps
        # ⚠ setpts 子链与 overlay 子链必须用 ';' 分隔——拼成同一条链会把 [0:v] 消费两次
        return (f'[{i}:v]settb=1/{fps},setpts={ins.start}+N[s{i}];'
                f'{src}[s{i}]overlay={px}:{py}:eof_action=pass:'
                f"enable='between(t,{lo:.6f},{hi:.6f})'[o{i}]")

    start = 0 if background else 1
    pre = [(i, ins) for i, (ins, _) in enumerate(inserts, start=start) if ins.kind != 'pip']
    post = [(i, ins) for i, (ins, _) in enumerate(inserts, start=start) if ins.kind == 'pip']
    # 色底在受控滤镜图中生成，不另建 lavfi 虚拟输入的整机线程池。
    source = background + ',' if background else '[0:v]'
    pre_lines = [f'{source}settb=1/{fps},setpts=N,fps={fps}[bmain]']
    cur = '[bmain]'
    for i, ins in pre:
        pre_lines.append(step(i, ins, cur))
        cur = f'[o{i}]'
    # pip 串联（图形层输出 [gx] 只能被消费一次）：前一条 pip 的输出接下一条，
    # 窗口互不重叠时与并联等价（实测各窗位置互斥）
    post_lines, cur_p = [], '{cur}'
    for i, ins in post:
        post_lines.append(step(i, ins, cur_p))
        cur_p = f'[o{i}]'
    cur_post = cur_p if post else cur
    return pre_lines, cur, len(inserts), post_lines, cur_post


def _out_opts(fps: int, crf: int, preset: str) -> list[str]:
    """composite 与 composite_fused 共用的输出参数。
    不设 -frames:v：帧数上限一到 ffmpeg 会结束整个转码，把音轨尾部在途数据一并
    丢掉（音画差可达数秒）；视频一律由输入自然 EOF，长度由调用方 probe 断言兜底。"""
    return ['-c:v', 'libx264', '-crf', str(crf), '-preset', preset, '-pix_fmt', 'yuv420p',
            *CFR, '-r', str(fps), '-movflags', '+faststart']


IMG_EXTS = {'.png', '.jpg', '.jpeg', '.bmp', '.webp'}


def composite(base: str | Path, overlay_pattern: str, mix_wav: str | Path | None,
              dst: str | Path, *, fps: int, total_frames: int, crf: int = 23,
              preset: str = 'medium', size: tuple[int, int] | None = None,
              inserts: list[tuple[Insert, Path]] | None = None, log=print) -> None:
    """base + 视频插入 + 图形层 PNG + 音轨 → 成片（图形层来自 PNG 序列文件）"""
    cmd = [FFMPEG, '-y', '-v', 'error', '-i', str(base)]
    for ins, p in (inserts or []):
        if ins.kind == 'pip':
            cmd += ['-stream_loop', '-1']
        cmd += ['-i', str(p)]
    cmd += ['-framerate', str(fps), '-start_number', '0', '-i', overlay_pattern]
    if mix_wav:
        cmd += ['-i', str(mix_wav)]

    chain, cur, n_ins, post, cur_post = _overlay_chain(inserts, fps)
    ov_idx = 1 + n_ins
    aud_idx = ov_idx + 1
    # 图形层接在 pre（broll/bgvideo）之上；pip 圆窗再叠在图形层之上
    if post:
        chain.append(f'{cur}[{ov_idx}:v]overlay=0:0:format=auto:shortest=0[gx]')
        chain += [p.format(cur='[gx]') for p in post]
        chain.append(f'{cur_post}null[vout]')
    else:
        chain.append(f'{cur}[{ov_idx}:v]overlay=0:0:format=auto:shortest=0[vout]')
    cmd += ['-filter_complex', ';'.join(chain), '-map', '[vout]']
    still = Path(dst).suffix.lower() in IMG_EXTS
    if still:
        # 单帧图输出：不接音轨、不用视频编码/-t/-movflags（image2 自己按后缀选编码器）
        cmd += ['-frames:v', '1']
    else:
        if mix_wav:
            cmd += ['-map', f'{aud_idx}:a', '-c:a', 'aac', '-b:a', '256k']
        cmd += _out_opts(fps, crf, preset)
    with safe_output(dst) as tmp:
        run(cmd + [str(tmp)])
    mi = probe(dst)
    log(f'[composite] 成片已合成：{mi.video_frames} 帧（{mi.duration:.1f} 秒）')
    if mi.video_frames != total_frames:
        raise AssertionError(f'成片实际 {mi.video_frames} 帧，应为 {total_frames} 帧，已停止渲染{_DEV}')


def composite_fused(base: str | Path | None, mix_wav: str | Path | None, dst: str | Path, *,
                    fps: int, total_frames: int, crf: int = 23, preset: str = 'medium',
                    size: tuple[int, int] | None = None,
                    inserts: list[tuple[Insert, Path]] | None = None,
                    log=print, feed, stream_format: str = 'png', cancel_event=None,
                    threads: int | None = None) -> object:
    """feed(w_fd) 边渲染边喂数；PNG 默认，raw_rgba 必须与 feed 的格式一致。

    PNG 由 FFmpeg 一次解码并固定 RGBA 滤镜图，Chrome RGB/RGBA 切换不重建图；
    feed 应保证固定分辨率和 8 位位深（render_frames_stream 已验证），不能只改一端格式。
    feed 独占写端并负责关闭；可与 render_frames_stream 共用 cancel_event。
    编码进程由主线程监控，错误不必等 feed 返回；threads=None 保持默认 CPU 预算。
    """
    import os as _os
    import subprocess as _sp
    import threading as _threading
    import time as _time

    if stream_format not in ('png', 'raw_rgba'):
        raise ValueError(f'未知图形流格式：{stream_format}（可用 png / raw_rgba）')
    if (base is None or stream_format == 'raw_rgba') and not size:
        raise ValueError('原生页面或 RGBA 原始流编码需要明确 size=(width,height)')
    if fps <= 0 or total_frames <= 0 or (size and min(size) <= 0):
        raise ValueError('合成帧率、帧数和画面尺寸必须为正数')
    cancel = cancel_event if cancel_event is not None else _threading.Event()
    if cancel.is_set():
        raise RenderError('合成已取消，未启动编码程序')
    # 建图阶段用占位符，不先占 fd；参数/输出路径报错不会泄漏管道。
    pipe_input = '__vk_graphics_pipe__'
    cmd = [FFMPEG, '-y', '-v', 'error']
    background = None
    if base is None:
        if not size:
            raise ValueError('原生页面编码需要明确 size=(width,height)')
        # 有限色底自然 EOF，不能用帧数上限提前截掉在途音轨。
        background = f'color=c=black:s={size[0]}x{size[1]}:r={fps}:d={total_frames/fps}'
    else:
        cmd += ['-i', str(base)]
    # pip 副轨 -stream_loop -1：同 composite（ffmpeg 4.4 overlay 主链带 alpha 上游时
    # 副轨被提前 EOF，见 composite 内注释）
    for ins, p in (inserts or []):
        if ins.kind == 'pip':
            cmd += ['-stream_loop', '-1']
        cmd += ['-i', str(p)]
    if stream_format == 'raw_rgba':
        cmd += ['-f', 'rawvideo', '-pixel_format', 'rgba',
                '-video_size', f'{size[0]}x{size[1]}', '-framerate', str(fps), '-i', pipe_input]
    else:
        # Chrome 可在 RGB/RGBA 之间切换；固定尺寸/位深，由下面的 format=rgba
        # 在 FFmpeg 一次解码后归一。禁止重建图，否则切换时会重置色底/帧同步并多帧。
        cmd += ['-reinit_filter', '0', '-f', 'image2pipe', '-framerate', str(fps),
                '-c:v', 'png', '-i', pipe_input]
    if mix_wav:
        cmd += ['-i', str(mix_wav)]
    chain, cur, n_ins, post, cur_post = _overlay_chain(inserts, fps, background=background)
    ov_idx = (0 if background else 1) + n_ins
    aud_idx = ov_idx + 1
    # 图形输入单独固定 RGBA，第一帧为 RGB 也不能锁死后续透明帧的 alpha。
    chain.append(f'[{ov_idx}:v]format=rgba[ginput]')
    # 图形层接在 pre（broll/bgvideo）之上；pip 圆窗再叠在图形层之上
    if post:
        chain.append(f'{cur}[ginput]overlay=0:0:format=auto:shortest=0[gx]')
        chain += [p.format(cur='[gx]') for p in post]
        chain.append(f'{cur_post}null[vout]')
    else:
        chain.append(f'{cur}[ginput]overlay=0:0:format=auto:shortest=0[vout]')
    cmd += ['-filter_complex', ';'.join(chain), '-map', '[vout]']
    if mix_wav:
        cmd += ['-map', f'{aud_idx}:a']
        if base is None:
            cmd += ['-af', f'apad,atrim=duration={total_frames/fps}']
        cmd += ['-c:a', 'aac', '-b:a', '256k']
    cmd += _out_opts(fps, crf, preset)

    # stderr 落文件（不能 PIPE：无人读会塞满缓冲把 ffmpeg 卡死），失败时给出尾部。
    # 它与成片同目录，正常出片后即删；失败留下现场，路径写进报错。
    err_path = Path(dst).parent / f'{Path(dst).stem}.ffmpeg.log'
    so = safe_output(dst)
    tmp = so.tmp
    err_f = open(err_path, 'w+b')

    def _take_tail(n: int = 1500) -> str:
        tail = err_path.read_text(errors='replace')[-n:] if err_path.exists() else ''
        err_path.unlink(missing_ok=True)
        return tail

    done = False
    proc = None
    feed_thread = None
    feed_started = False
    r_fd = w_fd = None
    feed_done = _threading.Event()
    feed_errors = []
    feed_stats = []

    def feed_worker() -> None:
        try:
            feed_stats.append(feed(w_fd))
        except BaseException as error:  # noqa: BLE001 —— 不许线程异常静默造成少帧成片
            feed_errors.append(error)
            cancel.set()
        finally:
            feed_done.set()

    def encoding_error() -> RenderError:
        tail = err_path.read_text(errors='replace')[-1500:] if err_path.exists() else ''
        return RenderError(f'成片合成失败（FFmpeg 退出码 {proc.returncode}），已取消图形流'
                           f' → 查看编码日志（现场在 {err_path}）：\n{tail}')

    try:
        r_fd, w_fd = _os.pipe()
        cmd[cmd.index(pipe_input)] = f'pipe:{r_fd}'
        actual_threads = cpu_threads() if threads is None else max(1, min(threads, cpu_threads()))
        log(f'[composite] 流式合成输入 {stream_format}，FFmpeg 解码/滤镜/编码线程上限 '
            f'{actual_threads}（{"默认 CPU 预算" if threads is None else "调用方联合预算"}）；'
            '编码退出即时取消，图形写端由 feed 独占并负责关闭；'
            + ('PNG 由 FFmpeg 一次解码并固定 RGBA 图，不在 Python 重编码，'
               'FFmpeg 解码/颜色归一与编码耗时属于合成阶段，不混入 Pillow 统计'
               if stream_format == 'png' else
               'PNG 在 Pillow 一次解码为 RGBA 原始字节，FFmpeg 不再解码 PNG'))
        try:
            proc = _sp.Popen([cmd[0], *ffmpeg_args(cmd[1:] + [str(tmp)], threads=threads)],
                             stdout=_sp.DEVNULL, stderr=err_f,
                             pass_fds=(r_fd,), env=child_env())
        finally:
            err_f.close()
        _os.close(r_fd)   # 父进程只留写端；读端由 ffmpeg 独占
        r_fd = None
        feed_thread = _threading.Thread(target=feed_worker, daemon=True)
        feed_thread.start()
        feed_started = True
        # feed 可能正在等 Chrome；编码失败仍必须立即报出并触发共享取消事件。
        exited_at = None
        while not feed_done.wait(timeout=0.1):
            rc = proc.poll()
            if rc is not None and rc != 0:
                raise encoding_error()
            if rc == 0:
                exited_at = exited_at or _time.monotonic()
                if _time.monotonic() - exited_at > 2.0:
                    raise RenderError('FFmpeg 已结束，但图形流还未完成，已取消，不能交付可能缺帧的成片')
            if cancel.is_set() and not feed_errors:
                raise RenderError('合成已取消，已停止编码程序和图形流')
        if feed_errors:
            if proc.poll() is not None and proc.returncode != 0:
                raise encoding_error() from feed_errors[0]
            raise feed_errors[0]
        st = feed_stats[0]
        drain_started = _time.monotonic()
        while proc.poll() is None:
            if cancel.wait(timeout=0.1):
                raise RenderError('合成收尾阶段已取消，已停止编码程序')
            if _time.monotonic() - drain_started > 120:
                raise RenderError('图形流已结束，但 FFmpeg 超过 120 秒没有收尾，已停止'
                                  f' → 查看编码日志 {err_path}')
        if proc.returncode != 0:
            raise encoding_error()
        mi = probe(tmp)
        if mi.video_frames != total_frames:
            raise AssertionError(f'成片实际 {mi.video_frames} 帧，应为 {total_frames} 帧，已停止渲染{_DEV}'
                                 f'\n编码日志尾部：\n{_take_tail()}')
        so.__exit__(None, None, None)   # 帧数验证、体积闸门通过后才原子替换原有成片
        done = True
        log(f'[composite] 成片已合成：{mi.video_frames} 帧（{mi.duration:.1f} 秒）')
        return st
    except BaseException:
        # feed 的页面异常也附编码现场；保留原始异常类型，不以少帧/线程告警掩盖根因。
        tail = err_path.read_text(errors='replace')[-1500:] if err_path.exists() else ''
        log(f'[composite] 流式合成未完成，正在取消图形与编码，编码现场：{err_path}'
            + (f'\n编码日志尾部：\n{tail}' if tail else '（编码日志暂无输出）'))
        raise
    finally:
        err_f.close()
        if not done:
            cancel.set()
            if proc is not None and proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
        if feed_started:
            feed_thread.join(timeout=2)
            # 已交给 feed 的 fd 不能从主线程再 close，避免复用后误关其他线程的 fd。
        elif w_fd is not None:
            _os.close(w_fd)
        if r_fd is not None:
            _os.close(r_fd)
        if done:
            err_path.unlink(missing_ok=True)    # 正常出片不把编码日志留在交付目录
        else:
            tmp.unlink(missing_ok=True)         # 失败不留半截文件；编码日志留下给开发


__all__ = ['ShotCut', 'ViewMove', 'Insert', 'cut_shot', 'build_base', 'apply_views',
           'build_insert', 'composite', 'composite_fused']
