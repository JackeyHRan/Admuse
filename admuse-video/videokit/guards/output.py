"""videokit.guards.output —— 产物验收（渲完自己量一遍，不靠人眼）"""
from __future__ import annotations

from pathlib import Path

from .. import media
from ..model import ALLOWED_RESOLUTIONS, Project
from .base import Finding, err, guard, warn


@guard('OUT.frames', '成片帧数 == 编译帧数')
def check_out_frames(project: Project, tl, out: Path) -> list[Finding]:
    """帧数必须等于时间轴：跨帧率取整漂移会让成片和排轴对不上。"""
    if not Path(out).exists():
        return [err('OUT.frames', f'成片文件不存在（{out}），渲染没有产出视频',
                    fix='查看渲染日志里的报错，修复后重新渲染')]
    got = media.frames_of(out, tl.fps)
    if got != tl.total_frames:
        return [err('OUT.frames',
                    f'成片有 {got} 帧（{got / tl.fps:.1f} 秒），时间轴是 {tl.total_frames} 帧'
                    f'（{tl.total_frames / tl.fps:.1f} 秒），差 {got - tl.total_frames} 帧，'
                    f'画面会和字幕、特效对不上',
                    fix='这是渲染拼接的内部问题（拼接时时间戳漂移，或某段素材不是固定帧率）；'
                        '重新渲染一次，仍复现就保留报告反馈给 vk 维护者',
                    source='跨帧率 concat 未逐段转 CFR')]
    return []


@guard('OUT.av', '成片音轨与视频轨等长')
def check_out_av(project: Project, tl, out: Path) -> list[Finding]:
    """出处：H3 音画不同长（音频短 64-92ms → 逐段累积）。"""
    if not Path(out).exists():
        return []
    v = media.stream_duration(out, 'v')
    a = media.stream_duration(out, 'a')
    if v is None:
        return [err('OUT.av', '成片里没有视频画面，文件不可用',
                    fix='查看渲染日志里的报错，修复后重新渲染')]
    if a is None:
        return [warn('OUT.av', '成片没有声音；如果本来就是无声片可以忽略')]
    delta = abs(a - v)
    if delta > 0.042:                       # 1 帧 @24fps
        return [err('OUT.av',
                    f'成片的声音长 {a:.2f} 秒、画面长 {v:.2f} 秒，相差 {delta * 1000:.0f} 毫秒（超过 1 帧），'
                    f'结尾会音画不齐',
                    fix='这是混音的内部问题（声音长度应跟成片总帧数一致，而不是跟素材长度）；'
                        '重新渲染一次，仍复现就保留报告反馈给 vk 维护者',
                    source='H3 音画不同长')]
    return []


@guard('OUT.notblack', '成片不是黑屏/静帧/黑帧闪')
def check_out_content(project: Project, tl, out: Path) -> list[Finding]:
    """成片不是黑屏/静帧/黑帧闪"""
    if not Path(out).exists():
        return []
    import re
    p = media.run([media.FFMPEG, '-v', 'error', '-i', str(out),
                   '-vf', 'signalstats,metadata=print:file=-', '-f', 'null', '-'],
                  check=False)
    frames: dict[int, float] = {}
    cur = None
    for line in ((p.stdout or '') + (p.stderr or '')).splitlines():
        m = re.match(r'frame:(\d+)\s+pts:\d+\s+pts_time:', line)
        if m:
            cur = int(m.group(1))
            continue
        m = re.search(r'lavfi\.signalstats\.YAVG=([\d.]+)', line)
        if m and cur is not None:
            frames[cur] = float(m.group(1))
            cur = None
    if not frames:
        return [warn('OUT.notblack', '没能测出成片亮度，跳过了黑屏检查；请人工看一眼成片')]

    out_f: list[Finding] = []
    lums = [frames[k] for k in sorted(frames)]
    if max(lums) < 18:
        out_f.append(err('OUT.notblack',
                         f'成片疑似全黑（亮度 {min(lums):.0f}–{max(lums):.0f}，16 即纯黑），可能什么都没画出来',
                         fix='检查拼接主画面和特效页面（scene.html）是否真的有内容，修复后重新渲染'))
    if max(lums) - min(lums) < 1.0:
        out_f.append(warn('OUT.notblack',
                          f'成片从头到尾亮度几乎不变（{min(lums):.1f}–{max(lums):.1f}），可能是静帧（画面不动）'))

    # 逐帧黑闪（f20）：按连续暗帧段判定（编码器会把单帧闪洇 1-2 帧，
    # 逐帧孤立判定会漏；段长 ≤6 帧且两端邻域都亮 = 黑闪，客户可见）
    runs: list[tuple[int, int]] = []
    i = 0
    while i < len(lums):
        if lums[i] < 30:
            j = i
            while j < len(lums) and lums[j] < 30:
                j += 1
            runs.append((i, j))
            i = j
        else:
            i += 1
    for s, e in runs:
        n_run = e - s
        peak = max(lums[s:e])
        left = lums[max(0, s - 6):s]
        right = lums[e:e + 6]
        isolated = not left or min(left) > 40
        isolated = isolated and (not right or min(right) > 40)
        if peak < 18 and not isolated:
            # 大段纯黑（非闪）→ 暗场/压暗镜头，交人确认
            out_f.append(warn('OUT.notblack',
                              f'成片 {s / tl.fps:.2f}–{e / tl.fps:.2f} 秒（第 {s}–{e - 1} 帧）连续 {n_run} 帧纯黑，'
                              f'前后画面也偏暗，可能是有意的暗场镜头，请人工确认'))
        elif isolated and n_run <= 6:
            out_f.append(err('OUT.notblack',
                             f'成片 {s / tl.fps:.2f} 秒处（第 {s}–{e - 1} 帧）突然闪了 {n_run} 帧黑帧'
                             f'（最亮 {peak:.1f}，前后画面亮度 {min([*left, *right] or [255]):.0f} 以上），'
                             f'观众能看到这次黑帧闪烁',
                             fix='通常是 B-roll 或叠加视频的第一帧还没画出来；重新渲染一次确认，'
                                 '能复现就反馈给 vk 维护者排查渲染器的视频加载等待'))
        else:
            out_f.append(warn('OUT.notblack',
                              f'成片 {s / tl.fps:.2f}–{e / tl.fps:.2f} 秒（第 {s}–{e - 1} 帧）有 {n_run} 帧'
                              f'暗画面（最亮 {peak:.1f}），可能是正常的暗场，请人工确认'))
    return out_f


@guard('OUT.size', '成片尺寸/帧率符合 RenderPlan')
def check_out_format(project: Project, tl, out: Path) -> list[Finding]:
    if not Path(out).exists():
        return []
    mi = media.probe(out)
    res = []
    if (mi.width, mi.height) != (project.render.width, project.render.height):
        res.append(err('OUT.size',
                       f'成片尺寸 {mi.width}×{mi.height} 和画布设定的 '
                       f'{project.render.width}×{project.render.height} 不一致',
                       fix='重新渲染一次，仍不一致就保留报告反馈给 vk 维护者'))
    if mi.fps and abs(mi.fps - tl.fps) > 0.01:
        res.append(err('OUT.size', f'成片帧率每秒 {mi.fps:g} 帧，和设定的每秒 {tl.fps} 帧不一致',
                       fix='重新渲染一次，仍不一致就保留报告反馈给 vk 维护者',
                       source='成片 fps 与 RenderPlan 不一致'))
    return res


@guard('OUT.resolution', '成片分辨率在白名单内（720×1280 / 1280×720 / 1080×1920 / 1920×1080）')
def check_out_resolution(project: Project, tl, out: Path) -> list[Finding]:
    """出处：量产批次分辨率普查——历史混出过 1080×1920 / 1280×720 / 768×1344。
    check 期 RENDER.resolution 拦设定值；这里量真实产物——render-only 重渲路径不跑 check，
    只有产物验收兕得住。"""
    if not Path(out).exists():
        return []
    mi = media.probe(out)
    got = (mi.width, mi.height)
    if got not in ALLOWED_RESOLUTIONS:
        return [err('OUT.resolution',
                    f'成片分辨率 {got[0]}×{got[1]} 不是支持的规格（只支持 '
                    f'720×1280 / 1280×720 / 1080×1920 / 1920×1080），不能交付',
                    fix='把画布 RenderPlan 的分辨率改成这四档之一后重新渲染（竖屏默认 720×1280）',
                    source='量产分辨率口径')]
    return []


OUTPUT_GUARDS = [check_out_frames, check_out_av, check_out_content, check_out_format,
                 check_out_resolution]

__all__ = ['OUTPUT_GUARDS']
