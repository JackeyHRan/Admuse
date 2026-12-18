"""videokit.guards.timeline -- 时间轴 guard(编译后、渲染前跑)"""
from __future__ import annotations

import math
from collections import defaultdict
from contextlib import contextmanager
from pathlib import Path

from ..fx.registry import ALIASES
from .. import packaging
from ..model import LAYER_ORDER, Project
from ..render.chrome import ChromeUnavailable
from .base import Finding, err, guard, info, subtitle_px, warn
from .context import field_hint, fx_shot

FULL_LAYERS = ('bg', 'full')
_INTERNAL_FIX = '这是 vk 内部的排轴计算出错，不是画布写错了；保留这条报告反馈给 vk 维护者'
_CHROME_RETRY_FIX = '多半是环境临时问题，重跑即可；一直失败就按报错信息排查 Chrome 安装'


def _span(a: float, b: float, fps: float) -> str:
    """帧区间 [a, b) 写成秒，报告给人看。"""
    return f'{a / fps:.2f}–{b / fps:.2f} 秒'


def _chrome_skipped(what: str, ex) -> str:
    return f'浏览器（Chrome）启动失败，这次跳过了{what}，渲染时会再测一次：{ex}'


def _measure_failed(what: str, ex) -> str:
    return f'{what}运行失败，尚未确认布局是否正确：{ex}（{type(ex).__name__}）'


@guard('SYNC.duration', '音频总长 == 画面总帧(音画同步的算术前提)')
def check_sync_duration(project: Project, tl, **_) -> list[Finding]:
    """音频总长 == 画面总帧(音画同步的算术前提)"""
    out = []
    if not tl.voice:
        return out
    exp = {c.shot.id: (c.start, c.end) for c in tl.shots if c.start >= 0}
    for v in tl.voice:
        if v.shot not in exp:
            continue
        start, end = exp[v.shot]
        if v.out_frame_offset != start:
            out.append(err('SYNC.duration',
                           f'镜头 {v.shot} 的声音从第 {v.out_frame_offset} 帧开始，画面从第 {start} 帧'
                           f'（{start / tl.fps:.2f} 秒）开始，声音和画面会错位',
                           fix=_INTERNAL_FIX,
                           source='经验 026'))
        got = sum(b - a for a, b in v.kept_runs)
        want_src = sum(b - a for a, b in
                       next(c.framemap.kept_runs for c in tl.shots if c.shot.id == v.shot))
        if got != want_src:
            out.append(err('SYNC.duration',
                           f'镜头 {v.shot} 剪辑后保留的声音有 {got} 帧，画面有 {want_src} 帧，'
                           f'长度不一致，会音画不同步',
                           fix=_INTERNAL_FIX,
                           source='经验 026'))
    last = max((c.end for c in tl.shots if c.end > 0), default=0)
    if last != tl.total_frames:
        out.append(err('SYNC.duration',
                       f'最后一个镜头结束在第 {last} 帧，但成片总长是 {tl.total_frames} 帧'
                       f'（{tl.total_frames / tl.fps:.1f} 秒），片尾会多出空白或被截掉',
                       fix=_INTERNAL_FIX))
    return out


@guard('SYNC.voice', '配音不超出所在镜头(否则与下一镜声音叠播)')
def check_voice_fits_shot(project: Project, tl, **_) -> list[Finding]:
    """配音排轴后每句都要落在所在镜头窗口内，1 帧以内是取整误差。"""
    if tl.layout is None:
        return []
    out = []
    for w in tl.layout.windows:
        for b in w.beats:
            over = b.end - w.end
            if over > 1:
                out.append(err('SYNC.voice',
                               f'镜头 {b.shot} 的配音比镜头长 {over / tl.fps:.2f} 秒'
                               f'（{_span(w.end, b.end, tl.fps)}），会和下一镜的声音叠在一起或被片尾截断',
                               fix=_INTERNAL_FIX))
    return out


@guard('SYNC.framemap', 'FrameMap 自洽(输出帧 ↔ 源帧双向可逆)')
def check_framemap(project: Project, tl, **_) -> list[Finding]:
    """时间换算只有一套 LUT：输出帧 ↔ 源帧必须双向可逆。"""
    out = []
    for c in tl.shots:
        fm = c.framemap
        n = fm.output_frames
        if n == 0:
            out.append(warn('SYNC.framemap',
                            f'镜头 {c.shot.id} 剪辑后一帧都没剩下，成片里这个镜头会消失',
                            fix='检查该镜头的剪辑设置（surgical_cuts / 自动去气口）是否把整段都剪掉了'))
            continue
        if sum(b - a for a, b in fm.kept_runs) == 0:
            out.append(err('SYNC.framemap',
                           f'镜头 {c.shot.id} 剪辑后没有任何保留片段，却要输出 {n} 帧，剪辑结果前后矛盾',
                           fix=_INTERNAL_FIX))
        for f in (0, n // 2, n - 1):
            src = fm.output_to_source(f)
            back = fm.map_frame(src)
            if abs(back - f) > 1:
                out.append(err('SYNC.framemap',
                               f'镜头 {c.shot.id} 的帧换算前后对不上：成片第 {f} 帧对应原视频第 {src} 帧，'
                               f'换回来却是成片第 {back} 帧，剪辑点会错位',
                               fix=_INTERNAL_FIX,
                               source='时间换算各算一套的 LUT'))
    return out


@guard('EVENT.exclusive', '同层全屏事件不重叠(浮卡不被盖)')
def check_event_exclusive(project: Project, tl, **_) -> list[Finding]:
    """同层全屏事件不重叠(浮卡不被盖)"""
    out = []
    by_layer = defaultdict(list)
    for e in tl.events:
        by_layer[e.layer].append(e)
    for lay in FULL_LAYERS:
        evs = sorted(by_layer.get(lay, []), key=lambda e: e.start)
        for a, b in zip(evs, evs[1:]):
            if b.start < a.end:
                # legacy/GT 直通(SubtitlePolicy.legacy_file):原版时间轴自带的重叠(如 halo-money
                # halo-money 与 chap-CH8 叠 4 帧)忠实保留,渲染顺序 = 列表序(后声明者在上,与原版同构)→ 只记账
                if project.subtitle.legacy_file:
                    out.append(info('EVENT.exclusive',
                                    f'全屏特效 {a.id}（{_span(a.start, a.end, tl.fps)}）和 {b.id}'
                                    f'（{_span(b.start, b.end, tl.fps)}）在 {lay} 层重叠 '
                                    f'{(a.end - b.start) / tl.fps:.2f} 秒；这是原版时间轴自带的重叠，'
                                    f'按原版顺序渲染（后写的在上层）'))
                else:
                    out.append(err('EVENT.exclusive',
                                   f'全屏特效 {a.id}（{_span(a.start, a.end, tl.fps)}）和 {b.id}'
                                   f'（{_span(b.start, b.end, tl.fps)}）在 {lay} 层重叠 '
                                   f'{(a.end - b.start) / tl.fps:.2f} 秒（{a.end - b.start} 帧），'
                                   f'同一时刻只能显示一个全屏特效，后一个会盖住前一个',
                                   fix='把后一个特效的开始锚点往后挪，或让前一个特效提前结束，两者时间错开',
                                   source='实测经验'))
    fulls = [e for lay in FULL_LAYERS for e in by_layer.get(lay, [])]
    for e in by_layer.get('float', []) + by_layer.get('overlay', []):
        covered = sum(max(0, min(e.end, f.end) - max(e.start, f.start)) for f in fulls)
        if covered >= (e.end - e.start) * 0.95:
            out.append(info('EVENT.exclusive',
                            f'特效 {e.id}（{e.layer} 层）全程和全屏特效同时出现，'
                            f'它会显示在全屏特效上面，能正常看到',
                            source='J061 v6.1'))
    return out


@guard('EVENT.window', '事件窗口有效(非零长、不越界、不被钳断)')
def check_event_window(project: Project, tl, **_) -> list[Finding]:
    """出处:历史版本(事件钳断 bug -- end 被钳到 start 之前,特效一闪而过/不出现)。"""
    out = []
    for e in tl.events:
        dur = e.end - e.start
        if dur <= 0:
            out.append(err('EVENT.window',
                           f'特效 {e.id} 的结束时间不晚于开始时间（开始第 {e.start} 帧、结束第 {e.end} 帧），'
                           f'这个特效不会出现',
                           fix='结束锚点排在了开始锚点之前，多半是两个锚词顺序写反了；交换锚词或换一个更晚的结束锚点',
                           source='timeline'))
        elif dur < 8 and e.kind != 'glitchflash':
            out.append(warn('EVENT.window',
                            f'特效 {e.id} 只显示 {dur / tl.fps:.2f} 秒（{dur} 帧），观众来不及看清',
                            fix='入场动画本身就要 0.3–0.5 秒，显示时长至少给 0.8 秒',
                            source='timeline'))
        if e.start < 0 or e.end > tl.total_frames:
            out.append(err('EVENT.window',
                           f'特效 {e.id} 的显示时间 {_span(e.start, e.end, tl.fps)}超出了成片范围'
                           f'（成片共 {tl.total_frames / tl.fps:.2f} 秒），超出部分不会显示',
                           fix='把该特效的开始/结束锚点改到成片时长以内'))
        for k, v in e.data.items():
            if isinstance(v, int) and k in ('hl', 'zh_at', 'num', 'a', 'b', 'frozen',
                                            'title_at', 'note_at',
                                            # TSX 通道原版 beat 名(同语义:窗内相对帧)
                                            'hlAt', 'zhAt', 'at1', 'at2', 'arrowAt', 'frozenAt',
                                            'modelAt', 'capcutAt', 'seedAt', 'chipAt', 'doneAt',
                                            'left', 'right', 'pyrAt', 'pool', 'thr',
                                            'row1', 'row2', 'advv', 'popAt', 'badge2At') or (
                    isinstance(v, int) and len(k) == 2 and k[0] in ('r', 'd', 'c', 'i') and k[1].isdigit()):
                if v < 0:
                    # 负值 = 首卡随屏现(原版 takeaways c1=-8 口径:第一张启示卡在屏开时已在场)
                    out.append(warn('EVENT.window',
                                    f'特效 {e.id} 的节拍 {k}={v} 是负数，对应元素在特效一出现时就已在画面上；'
                                    f'有意这样设计可忽略'))
                elif v > dur:
                    out.append(err('EVENT.window',
                                   f'特效 {e.id} 的节拍 {k} 设在第 {v} 帧，超出窗口长度（特效只显示 {dur} 帧，'
                                   f'{dur / tl.fps:.2f} 秒），这部分内容永远不会出现',
                                   fix=f'延长该特效的结束时间，或把节拍 {k} 锚到更早的词'))
    return out


@guard('SUB.chunks', '字幕分块符合规则且逐字可回读')
def check_subtitles(project: Project, tl, **_) -> list[Finding]:
    """出处:需求 1(字幕不按标点/字数拆是反复出现的 bug)+ 经验 064。"""
    out = []
    if not tl.subs:
        return out
    pol = project.subtitle
    from ..timeline.subtitle import _eff_len, remove_chunk
    for s in tl.subs:
        n = _eff_len(s.text)
        if s.region is not None:
            l, t, r, b = s.region
            if n * s.font_size > (r - l) * tl.width + 1:
                out.append(err('SUB.chunks', f'原位字幕「{s.text}」超出指定区域的宽度',
                               fix='缩短每行字幕字数或扩大 Shot.subtitle_region'))
            if tl.height > tl.width and b > 1 - 196 / 1280 + .001:
                out.append(err('SUB.chunks', f'原位字幕「{s.text}」压入底部警示语预留区',
                               fix='向上移动 Shot.subtitle_region，不要关闭检查'))
        # 容差 = 孤字合并:eff<2 的尾块并入前块,允许超 max_chars 2 字 --
        # 「定义的。」孤字行比超两字更难看,这是分块器的**有意取舍**不是漏。
        if n > pol.max_chars + 2.0:
            out.append(err('SUB.chunks',
                           f'字幕「{s.text}」有 {n:.1f} 个字（按有效字数计），超过每行上限 {pol.max_chars} 字，'
                           f'一行显示不下',
                           fix='这是 vk 自动拆分字幕时出错，不是画布写错了；保留这条报告反馈给 vk 维护者'))
        if s.end <= s.start:
            out.append(err('SUB.chunks',
                           f'字幕「{s.text}」的显示时长为零或结束早于开始（第 {s.start}–{s.end} 帧），不会显示',
                           fix=_INTERNAL_FIX))
        if (s.end - s.start) < 6:
            out.append(warn('SUB.chunks',
                            f'字幕「{s.text}」只显示 {(s.end - s.start) / tl.fps:.2f} 秒'
                            f'（{s.end - s.start} 帧），观众读不完'))
    for a, b in zip(tl.subs, tl.subs[1:]):
        if b.start < a.end:
            out.append(err('SUB.chunks',
                           f'字幕「{a.text}」和「{b.text}」在 {_span(b.start, a.end, tl.fps)}同时显示，'
                           f'两行字会叠在一起',
                           fix='字幕时间由 vk 按口播自动排出，画布里没有可改的字段；'
                               '保留这条报告反馈给 vk 维护者'))
    # 逐字回读(分块不许吞字/错序)
    per_shot = defaultdict(str)
    for s in tl.subs:
        per_shot[s.shot] += s.text
    import re as _re
    _supp_by_shot: dict[str, list] = defaultdict(list)
    for _s in getattr(tl, 'subs_suppressed', None) or []:
        _supp_by_shot[_s.shot].append(_s)
    for sh in project.spoken_shots() if not project.subtitle.legacy_file else []:
        # legacy 直通轨可能跨段(原版分块不认段边界)→ 按段回读会误报,豁免(原版轨已过原版 QC)
        want_raw = project.text_of(sh)
        for _s in sorted(_supp_by_shot.get(sh.id, []), key=lambda x: x.start):
            # 跳标点对位():屏蔽行是分块产物,原文对应片段带标点
            # (「给,先贴为敬」vs 行「给先贴为敬」),str.replace 会静默失配
            want_raw = remove_chunk(want_raw, _s.text)
        # 归一化口径 = 分块器 PUNCT 切分表（CJK + ASCII 标点都进不了字幕文本）
        want = _re.sub(r'[\s，。！？、：；“”‘’—…,.?!;:]', '', want_raw)
        got = _re.sub(r'[\s，。！？、：；“”‘’—…,.?!;:]', '', per_shot.get(sh.id, ''))
        if want != got:
            out.append(err('SUB.chunks',
                           f'镜头 {sh.id} 的字幕连起来和口播原文不一致（字幕漏字或顺序错了）：'
                           f'\n    原文 {want[:50]}\n    字幕 {got[:50]}',
                           fix='这是 vk 自动拆分字幕时出错，不是画布写错了；保留这条报告反馈给 vk 维护者',
                           source='经验 064'))
    # suppress 是**精确匹配**口径 -- 条目一条都没命中 = 静默 no-op
    # (整句当条目、分块器又拆短 → 永远不命中,字幕该让位花字却没让,漏到成片才看见)。
    _chunks = {s.text for s in tl.subs}
    _chunks |= {s.text for s in getattr(tl, 'subs_suppressed', None) or []}
    for _e in (project.subtitle.suppress or ()):
        if _e not in _chunks:
            out.append(warn('SUB.chunks',
                           f'字幕屏蔽列表 SubtitlePolicy.suppress 里的「{_e[:20]}'
                           f'{"…" if len(_e) > 20 else ""}」没有对上任何一行字幕，这条屏蔽没有生效',
                           fix=f'条目要和拆分后的某一整行字幕一字不差（每行最多 {pol.max_chars} 字）；'
                               f'要关掉整个镜头的字幕，在该镜头写 Shot(subs=False)',
                           source='vk-1321 suppress no-op；a375 街采黄卡'))
    return out


@guard('AUDIO.levels', 'BGM/音效不会压住人声')
def check_audio_levels(project: Project, tl, **_) -> list[Finding]:
    out = []
    for b in tl.bgm:
        if b.level_dbfs > -14:
            out.append(warn('AUDIO.levels',
                            f'BGM {Path(b.file).name} 的音量 {b.level_dbfs} dBFS 太响，会盖住人声',
                            fix='口播片 BGM 建议 -32 ~ -26 dBFS（默认 -32），最高不要超过 -14 dBFS'))
        if b.end_frame <= b.start_frame:
            out.append(err('AUDIO.levels',
                           f'BGM {Path(b.file).name} 的结束时间不晚于开始时间，这段 BGM 不会播放',
                           fix='检查这段 BGM 的开始/结束锚点'))
    for c in tl.sfx:
        if c.target_frame < 0 or c.target_frame >= tl.total_frames:
            out.append(err('AUDIO.levels',
                           f'音效 {c.id} 的播放点（第 {c.target_frame} 帧，{c.target_frame / tl.fps:.2f} 秒）'
                           f'在成片范围之外（成片共 {tl.total_frames / tl.fps:.2f} 秒），不会播放',
                           fix='把该音效锚到成片范围内的词或时间点'))
        if c.gain > 3:
            out.append(warn('AUDIO.levels', f'音效 {c.id} 音量增益 +{c.gain} dB 偏高，可能刺耳或盖住人声',
                            fix='把该音效的 gain 调到 +3 dB 以内'))
    return out


@guard('BROLL.cover', 'B-roll 插入不吃掉口播')
def check_broll(project: Project, tl, **_) -> list[Finding]:
    """B-roll 插入不吃掉口播"""
    out = []
    for ins in tl.inserts:
        if ins.start < 0 or ins.end > tl.total_frames:
            out.append(err('BROLL.cover',
                           f'插入片段 {ins.id} 的时间 {_span(ins.start, ins.end, tl.fps)}超出了成片范围'
                           f'（成片共 {tl.total_frames / tl.fps:.2f} 秒），超出部分不会显示',
                           fix='把该插入片段的开始/结束锚点改到成片时长以内'))
        dur = (ins.end - ins.start) / tl.fps
        if dur > 4.5:
            out.append(warn('BROLL.cover',
                            f'插入片段 {ins.id} 连续 {dur:.1f} 秒盖住口播画面，观众太久看不到说话的人',
                            fix='每段 B-roll 建议不超过 4 秒；太长的拆成两段，中间露出人物'))
        if not Path(ins.src).exists():
            out.append(err('BROLL.cover', f'插入片段 {ins.id} 的素材文件不存在（{ins.src}），渲染会失败',
                           fix='检查素材路径是否写对，或重新生成/下载这段素材'))
    return out


@guard('FX.static', 'staticFile 消费的素材键必须已在 VKFX_STATIC 注册(J210  实锤)')
def check_fx_static(project: Project, tl, **_) -> list[Finding]:
    """staticFile 消费的素材键必须已在 VKFX_STATIC 注册(J210  实锤)"""
    vk = tl.vkfx or {}
    static = vk.get('static') or {}
    if not static or int(vk.get('no_video', 0)):
        return []
    out = []
    _fields = ('src', 'bg', 'bgSrc', 'pageSrc', 'bandSrc')
    for e in tl.events:
        for fld in _fields:
            v = (e.data or {}).get(fld)
            if not isinstance(v, str) or not v or v.startswith('file:'):
                continue          # 空值/已 URI 化(needs_assets 通路)不检查
            if v in static:
                continue
            out.append(err('FX.static',
                           f'特效 {e.id}（{e.kind}）的 {fld} 素材「{v}」没有登记到渲染素材表，'
                           f'渲染时会找不到这个文件（视频素材会让整单渲染卡住失败）',
                           fix=f'{fld} 改填工单 assets/ 下的文件或仓库相对路径；'
                               f'要把生成好的镜头当 B-roll 用，改写 shot=镜头 id',
                           source='J210'))
    return out


def _word_frame_span(start: float, end: float, fps: int,
                     source_frames: int) -> tuple[int, int] | None:
    """ASR 字在源片内的半开帧区间；源片外的时间不属于剪辑损失。"""
    start, end = max(0.0, start), min(end, source_frames / fps)
    if end <= start:
        return None
    # 只消除浮点乘法的误差，不给真实剪切增加容差。
    a = math.ceil(start * fps - 1e-9)
    b = math.floor(end * fps + 1e-9)
    if b <= a:
        mid = min(source_frames - 1, int((start + end) / 2 * fps))
        return mid, mid + 1
    return a, min(source_frames, math.ceil(end * fps - 1e-9))


@guard('EDIT.integrity', '剪辑没把话剪断')
def check_edit(project: Project, tl, **_) -> list[Finding]:
    """剪辑没把话剪断"""
    out = []
    for c in tl.shots:
        fm = c.framemap
        removed = fm.source_frames - sum(b - a for a, b in fm.kept_runs)
        if removed > fm.source_frames * 0.45:
            out.append(warn('EDIT.integrity',
                            f'镜头 {c.shot.id} 剪掉了 {removed / fm.source_frames:.0%}'
                            f'（{removed / tl.fps:.1f} 秒 / 共 {fm.source_frames / tl.fps:.1f} 秒），'
                            f'可能剪过头、剪掉了内容',
                            fix='确认是否有意；不是的话调高 breath_min_silence（只剪更长的停顿）'
                                '或减少 surgical_cuts',
                            source='剪掉帧数比例过高'))
        if c.alignment is not None:
            # 只检查剪辑是否丢了源片内的字帧，不据 ASR 越界推断原片吞字。
            words = c.alignment.stream.words
            for w in words:
                span = _word_frame_span(w.start, w.end, tl.fps, fm.source_frames)
                if span is None:
                    continue
                a, b = span
                if any(lo <= a and b <= hi for lo, hi in fm.kept_runs):
                    continue
                got = str(a) if b == a + 1 else f'{a}-{b - 1}'
                out.append(err('EDIT.integrity',
                               f'镜头 {c.shot.id} 剪辑时把正在说的字「{w.text}」剪掉了'
                               f'（原视频 {w.start:.2f}–{w.end:.2f} 秒，第 {got} 帧），成片会吞字',
                               fix='检查剪辑设置：若开启自动去气口，调高 breath_min_silence；'
                                   '若设置了 surgical_cuts，把剪切点挪到两个字之间；'
                                   '若开启片头片尾裁剪，增加保留时长或关闭 trim_edges，'
                                   '再运行 vk compile 复查',
                               source='剪辑保留区间未覆盖源片内的字帧'))
                break
    return out


@guard('TIME.units', '时间单位没有混用')
def check_time_units(project: Project, tl, **_) -> list[Finding]:
    """时间单位没有混用"""
    out = []
    for fx in project.fx:
        if fx.end is None and fx.duration is not None:
            d = float(fx.duration)
            if 30 < d < 60 and abs(d - round(d)) < 0.02:
                out.append(err('TIME.units',
                               f'特效 {fx.id} 的 duration={d:g} 看起来是帧数而不是秒数，'
                               f'按秒算它会显示 {d:g} 秒',
                               fix=f'duration 的单位是秒；想写帧数就换算成 秒 = 帧数 ÷ 帧率'
                                   f'（{d:g} 帧按每秒 {tl.fps} 帧 = {d / tl.fps:.2f} 秒）',
                               source='duration 误写成帧数'))
    if tl.total_frames > 0 and tl.fps:
        secs = tl.total_frames / tl.fps
        if secs > 600:
            out.append(warn('TIME.units', f'成片长达 {secs / 60:.1f} 分钟，请确认是有意做这么长'))
    return out


# ── 视觉纪律(:加 guard)─────────────────────────────
@guard('FX.brief', '浮卡/叠层特效出现时长下限')
def check_fx_brief(project: Project, tl, **_) -> list:
    """浮卡/叠层特效出现时长下限"""
    out = []
    for e in tl.events:
        if e.layer not in ('overlay', 'float', 'full') or e.kind == 'glitchflash':
            continue
        dur = e.end - e.start
        if dur >= 0.6 * tl.fps:
            continue
        if e.start <= 0.25 * tl.fps:      # 开头闪帧:片头 0.25s 内起 → 豁免
            continue
        out.append(err('FX.brief',
                       f'特效 {e.id}（{e.kind}）只显示 {dur / tl.fps:.2f} 秒，观众还没看清就消失了',
                       fix='把显示时长（duration）设到 0.6 秒以上；按词锚定的特效挨得太紧时减少数量'
                           '（相邻两个开始时间间隔不到 1.5 秒的只留第一个）；片头 0.25 秒内出现的品牌闪帧不受此限',
                       source='评审'))
    return out


def _guard_static(work: Path) -> dict:
    """FX.edge 实测页用的 static 映射:直接取 compile 落盘的 timeline.json(fonts/* 全量)。"""
    try:
        import json as _json
        _tl = _json.loads((work / 'timeline.json').read_text())
        return (_tl.get('vkfx') or {}).get('static') or {}
    except Exception:
        return {}


def _guard_vkfx(work: Path, tl) -> tuple[dict, list[dict]]:
    """guard 实测页的 vkfx(engine 含工单级 kind 的 vk_compat + compile 全量 static + jobFull)。"""
    from ..fx.jobfx import job_fx_of_timeline
    from ..fx.registry import stage_engine
    _job_fx = job_fx_of_timeline(tl)
    _kinds = {e.kind for e in tl.events}
    return ({
        'engine': stage_engine(_kinds, vk_compat={j['kind'] for j in _job_fx}),
        'no_video': 1,
        'static': _guard_static(work),
        'segments': [], 'subs': [], 'hideIn': [],
        'jobFull': (getattr(tl, 'vkfx', None) or {}).get('jobFull', []),
    }, _job_fx)


class _EdgeFitMeasurements:
    """仅在本轮 edge/fit 内共享相同场景；其他实测页保持独立。"""

    def __init__(self, project, tl):
        self.project, self.tl = project, tl
        self.scene = None
        self.browser = self.owner = None
        self.frame = None
        self.failure = None
        self.keep_open = False

    def __enter__(self):
        self.keep_open = True
        return self

    def __exit__(self, *exc):
        self.keep_open = False
        self._close(*exc)

    def _close(self, *exc):
        owner, self.owner = self.owner, None
        self.browser = None
        self.frame = None
        if owner is not None:
            owner.__exit__(*exc)

    def prepare(self, name):
        if self.scene is None:
            from ..render.scene import build_scene
            tl = self.tl
            work = Path(tl.work)
            vkfx, job_fx = _guard_vkfx(work, tl)
            bundle = _fx_bundle(Path(tl.repo_root), work, job_fx)
            self.scene = build_scene(
                work / name,
                timeline={'job': tl.job, 'fps': tl.fps, 'width': tl.width,
                          'height': tl.height, 'total_frames': tl.total_frames,
                          'events': [e.to_json() for e in tl.events], 'vkfx': vkfx},
                fonts=getattr(getattr(self.project, 'render', None), 'fonts', None),
                repo_root=Path(tl.repo_root), bundle_js=bundle)
        return self.scene

    @contextmanager
    def page(self, chrome_type):
        try:
            if self.failure is not None:
                raise self.failure
            if self.browser is None:
                self.owner = chrome_type(self.tl.width, self.tl.height)
                self.browser = self.owner.__enter__()
                self.browser.open(self.scene)
            self.eval('null')
            yield self
            self.eval('null')
        except Exception as ex:
            self.failure = ex
            self.frame = None
            raise
        finally:
            if not self.keep_open:
                self._close(None, None, None)

    def eval(self, expression):
        if self.failure is not None:
            raise self.failure
        try:
            self.browser.assert_healthy()
            result = self.browser.eval('''(() => {
              const healthy = () => {
                if (window.__error) throw new Error(window.__error);
              };
              healthy();
              const result = (''' + expression + ''');
              healthy();
              return result;
            })()''')
            self.browser.assert_healthy()
            return result
        except Exception:
            self.frame = None
            # A failed optional measurement is not a failed page; preserve its warning level.
            try:
                self.browser.assert_healthy()
                self.browser._assert_frame_ok(0)
            except Exception as failure:
                self.failure = failure
            raise

    def seek(self, frame):
        # 同帧也检查页面健康；不缓存发现项或省掉各事件的测量。
        self.eval('null' if self.frame == frame else f'window.seek({frame})')
        self.frame = frame


def _measured_guard(fn):
    from functools import wraps

    @wraps(fn)
    def checked(project, tl, **kwargs):
        try:
            return fn(project, tl, **kwargs)
        except Exception as ex:
            if isinstance(ex, ChromeUnavailable):
                return [warn(checked.guard_code, _chrome_skipped('特效版面的实际测量', ex),
                             fix=_CHROME_RETRY_FIX)]
            return [err(checked.guard_code, _measure_failed('特效版面测量', ex),
                        fix='修复报错里提到的特效组件代码、字体或 Chrome 环境问题，再重新提交渲染')]
    return checked


@guard('FX.edge', '可见前景越出画幅(DOM 几何实测，贴边允许)')
@_measured_guard
def check_fx_edge(project: Project, tl, **_) -> list:
    """特效元素离画幅边缘过近(DOM 几何实测)。"""
    import json as _json
    try:
        from ..render.chrome import ChromeTab as Chrome
    except Exception:
        return [info('FX.edge', '浏览器（Chrome）不可用，跳过特效出画检查')]
    out = []
    work = Path(tl.work) if getattr(tl, 'work', None) else None
    if work is None:
        return [info('FX.edge', '还没有编译结果，跳过特效出画检查')]
    events = [e for e in tl.events if e.layer in ('overlay', 'float', 'full')]
    if not events:
        return []
    measurements = _.get('_measurements') or _EdgeFitMeasurements(project, tl)
    measurements.prepare('scene_guard.html')
    audit_js = """
    ((eid) => {
      const W=innerWidth, H=innerHeight, bad=[];
      const root = document.querySelector(`[data-fx-id="${eid}"]`);
      if (!root) return '[]';
      const audit = (el, r, leaf) => {
        let l=r.left, rr=r.right, t=r.top, b=r.bottom;
        for(let p=el.parentElement;p&&p!==document.body&&p.id!=='vkfx';p=p.parentElement){
          const st=getComputedStyle(p), box=p.getBoundingClientRect();
          if(['hidden','clip','scroll','auto'].includes(st.overflowX)){l=Math.max(l,box.left);rr=Math.min(rr,box.right);}
          if(['hidden','clip','scroll','auto'].includes(st.overflowY)){t=Math.max(t,box.top);b=Math.min(b,box.bottom);}
        }
        r={left:l,right:rr,top:t,bottom:b,width:rr-l,height:b-t};
        if (r.width < 2 || r.height < 2) return;
        if (r.right<=0 || r.left>=W || r.bottom<=0 || r.top>=H) return;
        const st = getComputedStyle(el);
        if (st.display === 'none' || st.visibility === 'hidden') return;
        if (parseFloat(st.opacity) === 0) return;
        for(let p=el.parentElement;p;p=p.parentElement){
          const ps=getComputedStyle(p);
          if(ps.display==='none'||ps.visibility==='hidden'||Number(ps.opacity)===0) return;
        }
        if (r.width >= W*0.98 && r.height >= H*0.9) return;  // 全出血背景豁免
        if (el.closest('[data-vk-collision="background"]')) return;
        if(!leaf && el.dataset.vkCollision!=='foreground'
           && ((r.left<=1&&r.right>=W-1)||(r.top<=1&&r.bottom>=H-1))) return;
        const visible = leaf || el.tagName === 'IMG' || el.tagName === 'svg'
          || el.dataset.vkCollision === 'foreground';
        if (!visible) return;
        if (r.left < -1 || r.right > W+1 || r.top < -1 || r.bottom > H+1)
          bad.push({text:(el.textContent||el.tagName).trim().slice(0,14) || el.tagName,
                    l:Math.round(r.left), rr:Math.round(W-r.right), t:Math.round(r.top),
                    outside:r.left < -1 || r.right > W+1 || r.top < -1 || r.bottom > H+1});
      };
      root.querySelectorAll('*').forEach(el => {
        const st = getComputedStyle(el);
        const leaf = el.children.length === 0 && (el.textContent||'').trim().length > 0;
        if (leaf) {
          // 文字墨迹矩形(Range):块级叶子 div 占满宽但文字居中,元素 rect 会误报
          const rg = document.createRange();
          rg.selectNodeContents(el);
          const r = rg.getBoundingClientRect();
          audit(el, r, true);
        } else if (el.tagName === 'IMG' || el.tagName === 'svg') {
          audit(el, el.getBoundingClientRect(), false);
        } else {
          // 有边框/背景的容器(卡壳贴边也要抓)
          const bg = st.backgroundColor || 'rgba(0, 0, 0, 0)';
          if (st.borderTopWidth !== '0px'
              || el.dataset.vkCollision === 'foreground'
              || (bg && !bg.endsWith(', 0)') && bg !== 'rgba(0, 0, 0, 0)'))
            audit(el, el.getBoundingClientRect(), false);
        }
      });
      return JSON.stringify(bad.slice(0, 50));
    })
    """
    try:
        with measurements.page(Chrome) as c:
            for e in events:
                if e.kind == 'glitchflash':
                    continue    # 撕裂线横贯全宽是设计意图
                mid = (e.start + e.end) // 2
                c.seek(mid)
                r = c.eval(audit_js + f'({e.id!r})')
                try:
                    bad = _json.loads(r)
                except Exception:
                    continue
                if bad:
                    shot = fx_shot(project, e.id) or '?'
                    fields: list[str] = []
                    W, H = project.render.width, project.render.height
                    for b in bad:
                        fields.extend(field_hint(
                            e.data,
                            vertical=(b['t'] < 0 or b['t'] > H),
                            horizontal=(b['l'] < 0 or b['rr'] < 0)))
                    field_txt = ' / '.join(dict.fromkeys(fields)) or 'data（位置/尺寸字段）'
                    details = '；'.join(dict.fromkeys(
                        f'「{b["text"]}」距左边 {b["l"]}px、距右边 {b["rr"]}px、距顶部 {b["t"]}px'
                        for b in bad))
                    out.append(err('FX.edge',
                                     f'镜头 {shot} · 特效 {e.id} 的字段 {field_txt} 让内容超出画面'
                                     f'（{mid / tl.fps:.2f} 秒时）：{details[:420]}'
                                     f'（负数 = 超出画面的像素），超出部分会被裁掉',
                                     fix='调整该特效的位置或字号，让文字和图形都落在画面内；'
                                         '刚好贴边不算问题，被容器裁掉的部分按实际能看到的范围算，背景板不受此限'))
    except ChromeUnavailable as ex:
        return [warn('FX.edge', _chrome_skipped('特效出画的实际测量', ex), fix=_CHROME_RETRY_FIX)]
    except Exception as ex:
        return [err('FX.edge', _measure_failed('特效出画检查', ex),
                    fix='修复特效组件代码（语法或渲染报错），再重新提交渲染')]
    return out


FIT_NOWRAP_KINDS = {'popword', 'wordpop', 'headline', 'goldbevelhook', 'hooktitle',
                    'pointcard', 'emphhook', 'taglabel', 'halochips', 'productbar'}


def _fx_bundle(repo_root: Path, work: Path, job_fx: list[dict] | None = None):
    """fx bundle(FX.fit 用;测试可 monkeypatch 换手写 bundle 做确定性反例)。"""
    from ..fx.tsx import build_fx_bundle
    return build_fx_bundle(repo_root, work, log=lambda *_: None, job_fx=job_fx)


@guard('LAYOUT.text_boundary', '文字安全边建议（复用 FX.fit 当前浏览器帧，仅 WARN/INFO）')
def check_text_boundary(project=None, tl=None, *, browser=None, event=None, frame=0, **_):
    try:
        if browser is None or event is None:
            return [info('LAYOUT.text_boundary', '文字安全边随花字排版检查复用当前浏览器帧，'
                         '不独立打开页面；本次单独调用未完成度量，不挡提交。')]
        from .text_bounds import check_text_bounds
        return check_text_bounds(browser, tl, event, frame)
    except Exception:
        return [warn('LAYOUT.text_boundary', '文字安全边的版式提醒本次未完成，'
                     '原有检查照常生效，不挡提交。')]


@guard('FX.fit', '花字稳态适配(DOM 实测:稳态溢出画幅 / 大字意外折行)')
@_measured_guard
def check_fx_fit(project: Project, tl, **_) -> list:
    """花字稳态适配(DOM 实测:稳态溢出画幅 / 大字意外折行)。"""
    import json as _json
    try:
        from ..render.chrome import ChromeTab as Chrome
    except Exception:
        return [info('FX.fit', '浏览器（Chrome）不可用，跳过花字排版检查')]
    work = Path(tl.work) if getattr(tl, 'work', None) else None
    if work is None:
        return [info('FX.fit', '还没有编译结果，跳过花字排版检查')]
    fit_layers = ('overlay', 'float', 'full')
    if not any(e.layer in fit_layers for e in tl.events):
        return []
    # 只在原本需要浏览器时顺带度量 hud 文字，不为建议新增浏览器检查。
    events = [e for e in tl.events if e.layer in (*fit_layers, 'hud')]
    measurements = _.get('_measurements') or _EdgeFitMeasurements(project, tl)
    measurements.prepare('scene_fit.html')
    audit_js = """
    ((eid, doWrap) => {
      const W=innerWidth, H=innerHeight, out=[];
      const root = document.querySelector(`[data-fx-id="${eid}"]`);
      if (!root) return '[]';
      const lineBoxes=(el)=>{const rg=document.createRange();rg.selectNodeContents(el);
        return [...rg.getClientRects()].filter(r=>r.width>1).length;};
      const walk=(el)=>{
        const st=getComputedStyle(el);
        if(st.display==='none'||st.visibility==='hidden') return;
        const r=el.getBoundingClientRect();
        if(r.width>=2&&r.height>=2&&(parseFloat(st.opacity)||1)>0.05){
          const fullBleed=r.width>=W*0.98&&r.height>=H*0.9;
          if(!fullBleed&&(r.left<-2||r.right>W+2||r.top<-2||r.bottom>H+2))
            out.push({t:'overflow',s:(el.textContent||el.tagName).trim().slice(0,14)||el.tagName,
                      l:Math.round(r.left),rr:Math.round(W-r.right),b:Math.round(H-r.bottom)});
        }
        if(el.children.length===0){
          if(doWrap&&(el.textContent||'').trim().length>0&&lineBoxes(el)>1)
            out.push({t:'wrap',s:(el.textContent||'').trim().slice(0,14)});
          return;
        }
        [...el.children].forEach(walk);
      };
      walk(root);
      return JSON.stringify(out.slice(0,30));
    })
    """
    out = []
    try:
        with measurements.page(Chrome) as c:
            for e in events:
                if e.kind == 'glitchflash':
                    continue    # 撕裂线横贯全宽是设计意图
                mid = (e.start + e.end) // 2
                fit_layer = e.layer in fit_layers
                if fit_layer:
                    c.seek(mid)
                try:
                    if not fit_layer:  # 新纳入的字幕等事件，seek 失败也只给版式提醒。
                        c.seek(mid)
                    out.extend(check_text_boundary(project, tl, browser=c, event=e, frame=mid))
                except Exception:
                    out.append(warn('LAYOUT.text_boundary', '文字安全边的版式提醒本次未完成，'
                                    '原有检查照常生效，不挡提交。'))
                if not fit_layer:
                    continue
                do_wrap = 'true' if e.kind in FIT_NOWRAP_KINDS else 'false'
                r = c.eval(audit_js + f'({e.id!r},{do_wrap})')
                try:
                    bad = _json.loads(r)
                except Exception:
                    continue
                for b in bad:
                    shot = fx_shot(project, e.id) or '?'
                    if b['t'] == 'overflow':
                        fields = field_hint(e.data,
                                            vertical=b['b'] < 0,
                                            horizontal=(b['l'] < 0 or b['rr'] < 0))
                        field_txt = ' / '.join(dict.fromkeys(fields)) or 'data（位置/尺寸字段）'
                        out.append(warn('FX.fit',
                                       f'镜头 {shot} · 特效 {e.id} 的字段 {field_txt} 让花字'
                                       f'「{b["s"]}」在动画停稳后仍超出画面'
                                       f'（距左边 {b["l"]}px、距右边 {b["rr"]}px、距底部 {b["b"]}px，'
                                       f'负数 = 超出的像素），会被裁掉一部分',
                                       fix='停稳后的花字必须完整落在画面内：长句按画面宽度缩小字号，或改短文案',
                                       source='J212；WordPop48'))
                    else:
                        out.append(warn('FX.fit',
                                       f'镜头 {shot} · 特效 {e.id} 的花字「{b["s"]}」在动画停稳后被自动折行成了多行，'
                                       f'大字花字应该只占一行',
                                       fix='减少字数、缩小字号，或给这段文字加 white-space: nowrap 禁止换行',
                                       source='J212'))
    except Exception as ex:
        if isinstance(ex, ChromeUnavailable):
            return [warn('FX.fit', _chrome_skipped('花字排版的实际测量', ex), fix=_CHROME_RETRY_FIX)]
        return [err('FX.fit', _measure_failed('花字排版检查', ex),
                    fix='修复特效组件代码或 Chrome 环境问题，再重新提交渲染')]
    return out


# ── 转场余量(:转场吃两侧镜各 T 帧 -- 余量不足就炸在渲染前)──────
@guard('TRANS.stock', '转场两侧镜的帧数余量与变速限制')
def check_transition_stock(project: Project, tl, **_) -> list:
    """转场两侧镜的帧数余量与变速限制"""
    out: list = []
    # 用编译产物 tl.cuts(与 render 同源的 ShotCut 列表,含 trans_out/trans_frames/out_frames)
    return _transition_stock_from_cuts(project, tl, out)


def _transition_stock_from_cuts(project: Project, tl, out: list) -> list:
    fps = tl.fps
    order = getattr(tl, 'cuts', None)
    if not order:
        return out
    for c, nxt in zip(order, order[1:]):
        if not c.trans_out:
            continue
        t = c.trans_frames
        if not (2 * t < c.out_frames and 2 * t < nxt.out_frames):
            out.append(err('TRANS.stock',
                           f'镜头 {c.shot} 到 {nxt.shot} 的转场要 {t} 帧（{t / fps:.2f} 秒），'
                           f'但两侧镜头只有 {c.out_frames} / {nxt.out_frames} 帧，不够做转场'
                           f'（每侧镜头都要长于转场的 2 倍）',
                           fix='缩短 transition_frames（转场帧数），或把两侧镜头加长'))
        if c.speed != 1.0 or nxt.speed != 1.0:
            out.append(err('TRANS.stock',
                           f'镜头 {c.shot} 到 {nxt.shot} 的转场两侧有变速镜头'
                           f'（{c.speed}x / {nxt.speed}x），变速镜头上加转场会让时间换算错乱，不支持',
                           fix='去掉这两个镜头之间的转场，或取消变速'))
    return out


FLOWER_TEXT_KINDS = ('pointcard', 'emphhook', 'headline', 'goldencard', 'wordpop')


def _flower_texts(kind: str, d: dict) -> list[str]:
    """花字(装饰大字)类组件的明星文本。信息卡(floatcard/infoscreen)
    的行与口播逐字对位是节拍设计(经验 061),不算重复,不入此。"""
    if kind in ('pointcard', 'emphhook', 'wordpop'):
        t = d.get('text') or ''
        return [t] if t else []
    if kind == 'headline':
        return [t for t in (d.get('text'), d.get('sub')) if t]
    if kind == 'goldencard':
        ls = d.get('lines')
        if not ls and d.get('text'):
            ls = [d['text']]
        return [str(x) for x in (ls or []) if x]
    return []


@guard('FX.subs_dup', '同屏重复字幕(花字与字幕同词同屏)')
def check_fx_subs_dup(project: Project, tl, **_) -> list[Finding]:
    """同屏重复字幕(花字与字幕同词同屏)"""
    out = []
    lines = tl.subs or []
    if not lines:
        return []
    for e in tl.events:
        texts = _flower_texts(e.kind, e.data or {})
        if not texts:
            continue
        for ln in lines:
            if ln.end <= e.start or ln.start >= e.end:
                continue
            for t in texts:
                a, b = ln.text.strip(), str(t).strip()
                if len(a) >= 2 and len(b) >= 2 and (a == b or a in b or b in a):
                    out.append(warn('FX.subs_dup',
                                    f'特效 {e.id}（{e.kind}）的花字「{t}」和字幕「{ln.text}」'
                                    f'在 {_span(ln.start, ln.end, tl.fps)}同时出现，同一句话在屏幕上显示了两遍',
                                    fix='只保留花字：把这行字幕原文加进 SubtitlePolicy.suppress（字幕屏蔽列表，'
                                        '整行不显示）；或缩短花字显示时间、换锚词，避开这行字幕。'
                                        '（文字相同、时间大部分重合的情况已自动去重，这里报的是只部分重合的情况）',
                                    source='J177 活着'))
                    break
    return out


def _eff_len_guard(s: str) -> float:
    from ..timeline.subtitle import _eff_len
    return _eff_len(s)


def _box_area(b) -> float:
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def _hit_boxes(a: tuple, b: tuple) -> tuple | None:
    """两盒相交判定,返回 (area, w, h, min_area) 或 None( 从 check_fx_overlap"""
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    w, h = x1 - x0, y1 - y0
    if w < 8 or h < 8:
        return None
    area = w * h
    ma = min(_box_area(a), _box_area(b))
    mw = min(a[2] - a[0], b[2] - b[0])
    mh = min(a[3] - a[1], b[3] - b[1])
    if area >= 0.30 * ma or (w >= 0.30 * mw and h >= 0.12 * mh):
        return area, w, h, ma
    return None


_NONTXT_KINDS = ('barwipe', 'watermark', 'ai_banner_muse')


def _text_collision_severe(ba: tuple, bb: tuple) -> bool:
    """文字×文字:是否为真叠穿( 二审口径;a718 误报复盘)"""
    ha, hb = ba[3] - ba[1], bb[3] - bb[1]
    if abs(ba[1] - bb[1]) <= 6 and abs(ha - hb) <= 0.25 * max(ha, hb):
        return False                       # 同槽替换 / hold
    vo = min(ba[3], bb[3]) - max(ba[1], bb[1])
    return vo >= 0.5 * min(ha, hb)


def _generic_text_boxes(d: dict, W: int, s: float) -> list[tuple]:
    """未镜像 kind(job-local 组件)的通用文字几何兜底( )"""
    out: list[tuple] = []
    if d.get('basis') == 'canvas':
        s = 1.0   # 720p 画布 px 基准：直用不缩放
    rows = d.get('rows')
    if isinstance(rows, list) and rows:
        if all(isinstance(r, str) for r in rows):
            # banner 式双行卡(a375/c883 组件:padding 10*s,行字号 26*s/20*s,marginTop 4*s)
            y = float(d.get('y') or 1650) * s
            fs1, fs2 = 26.0 * s, 20.0 * s
            w = max(_eff_len_guard(rows[0]) * fs1,
                    _eff_len_guard(rows[1]) * fs2 if len(rows) > 1 else 0.0) + 48 * s
            h = (10 + 26 * 1.25 + 4 + (20 * 1.25 if len(rows) > 1 else 0) + 10) * s
            out.append(((W - w) / 2, y, (W + w) / 2, y + h))
            return out
        for r in rows:
            if not isinstance(r, dict) or r.get('y') is None:
                continue
            y = float(r['y']) * s
            h = float(r.get('h') or 60)
            rk = r.get('kind', 'bar')
            if rk == 'chips':
                chips = [c for c in (r.get('chips') or []) if isinstance(c, dict)]
                w = sum(_eff_len_guard(c.get('t', '')) * (h * 0.52) + 36 * s
                        for c in chips) + 14 * s * max(0, len(chips) - 1)
                hh = h * 1.4
            elif rk == 'text':
                w = _eff_len_guard(r.get('t', '')) * (h * 0.62)
                hh = h * 1.5
            else:
                w = _eff_len_guard(r.get('t', '')) * (h * 0.55) + 52 * s \
                    + (24 * s if r.get('emph') else 0)
                hh = h * 1.3
            out.append(((W - w) / 2, y, (W + w) / 2, y + hh * s))
        return out
    y = d.get('y')
    text = d.get('text') or d.get('t') or ''
    if not isinstance(text, str) or not text:
        return out
    if 'x' in d:
        # vertlabel 式竖排字列(x=列中心,y0=首字顶,dy=行距,size=字号)
        if d.get('y0') is not None:
            x = float(d['x']) * s
            y0 = float(d['y0']) * s
            # 竖排步距：vertlabel 用 dy，jribbon 用 lh（缺省 62）——原先只认 dy，
            # jribbon(lh=12.5) 盒被高估到近全屏，纵向误判源
            dy = float(d.get('dy') or d.get('lh') or 62) * s
            sz = float(d.get('size') or 34) * s
            n = max(1, len(text))
            out.append((x - sz / 2, y0, x + sz / 2, y0 + (n - 1) * dy + sz))
        return out
    h = d.get('h')
    if y is None:
        if h is not None:
            y = 1350.0
        else:
            return out
    y = float(y) * s
    if h is not None:
        # streetcard 式卡片:高 h + 内/外 padding 16
        w = _eff_len_guard(text) * (float(h) * 0.56) + 52 * s
        out.append(((W - w) / 2, y, (W + w) / 2, y + (float(h) + 16) * s))
    else:
        # tinysub / jtext 式单行文字(字号 size,行高 1.45)
        sz = float(d.get('size') or 40) * s
        w = _eff_len_guard(text) * sz
        x0 = (W - w) / 2
        if d.get('align') == 'left':
            x0 = 24 * s
        elif d.get('align') == 'right':
            x0 = W - 24 * s - w
        out.append((x0, y, x0 + w, y + sz * 1.45))
    return out


def _drama_boxes(k: str, d: dict, W: int, s: float) -> list[tuple]:
    """drama.tsx 短剧包装族内容盒估算（1080 基准 ×s；只为编译前重合预判，编译后走 DOM 实测）"""
    def fit(text, base, avail, ls=0.0, lo=28.0):
        n = max(1.0, _eff_len_guard(text or ''))
        return max(lo, min(float(base), avail / (n * (1 + ls))))
    st = d.get('style') or 'gold'
    if k == 'drtitle':
        t = d.get('title') or ''
        if not t:
            return []
        base = {'ink': 200, 'bold': 176, 'film': 116}.get(st, 156)
        fs = fit(t, base, 1080 * 0.86, 0.1)
        h = fs * 1.15 + (60 if d.get('ep') and st not in ('ink', 'bold') else 0) \
            + (70 if d.get('tagline') else 0) + (30 if st == 'gold' else 0)
        cy = float(d.get('y') if d.get('y') is not None else 960)
        return [(W * 0.07, (cy - h / 2) * s, W * 0.93, (cy + h / 2) * s)]
    if k == 'drname':
        name = d.get('name') or ''
        if not name:
            return []
        right = d.get('side') == 'right'
        if d.get('dir') != 'h':
            n = max(1.0, _eff_len_guard(name))
            nfs = max(64.0, min(float({'ink': 150, 'bold': 128}.get(st, 124)), 600 / (n * 1.1)))
            rfs = fit(d.get('role') or '', 42, 560, 0.18, 26)
            w = nfs + 34 + (rfs * 1.2 if d.get('role') else 0) + (rfs + 20 if d.get('note') else 0)
            h = max(nfs * len(name) * 1.1,
                    nfs * 0.62 + len(d.get('role') or '') * rfs * 1.18 + 20,
                    nfs * 0.62 + rfs * 1.2 + len(d.get('note') or '') * rfs * 0.92 + 20)
            top = float(d.get('y') if d.get('y') is not None else 300)
            mx = float(d.get('x') if d.get('x') is not None else 96)
            x0 = 1080 - mx - w if right else mx
            return [(x0 * s, top * s, (x0 + w) * s, (top + h) * s)]
        nfs = fit(name, {'ink': 128, 'bold': 112}.get(st, 100), 1080 * 0.6, 0.06)
        h = nfs * 1.1 + 12 + (64 if d.get('role') else 0) + (48 if d.get('note') else 0)
        w = min(1080 * 0.66, max(nfs * _eff_len_guard(name) * 1.1, 320))
        top = float(d.get('y') if d.get('y') is not None else 860)
        mx = float(d.get('x') if d.get('x') is not None else 72)
        x0 = 1080 - mx - w if right else mx
        return [(x0 * s, top * s, (x0 + w) * s, (top + h) * s)]
    if k == 'drtime':
        text = d.get('text') or ''
        if not text:
            return []
        center = d.get('pos') == 'center'
        fs = fit(text, 76 if center else 60, 1080 * 0.7, 0.1)
        h = fs * 1.2 + (fs * 0.7 if d.get('sub') else 0)
        w = _eff_len_guard(text) * fs * 1.1 + 40
        if center:
            cy = float(d.get('y') if d.get('y') is not None else 620)
            w += 220
            return [((W - w * s) / 2, (cy - h / 2) * s, (W + w * s) / 2, (cy + h / 2) * s)]
        top = float(d.get('y') if d.get('y') is not None else 250)
        return [(64 * s, top * s, (64 + w) * s, (top + h) * s)]
    if k == 'drnext':
        tail = d.get('tail') if d.get('tail') is not None else '未完待续'
        lines = [x for x in str(d.get('text') or '').split('\n') if x.strip()]
        if not tail and not lines:
            return []
        if d.get('dir') != 'h':
            tfs = fit(tail or '未完待续', 150 if st == 'ink' else 132, 640, 0.12, 72)
            lfs = min([fit(x, 50, 640, 0.14, 30) for x in lines] + [50.0])
            w = (tfs * 1.0 if tail else 0) + len(lines) * (lfs + 28)
            h = max([tfs * len(tail) * 1.12] + [tfs * (0.5 + i * 0.35) + len(x) * lfs * 1.14
                                                for i, x in enumerate(lines)])
            top = float(d.get('y') if d.get('y') is not None else 380)
            mx = float(d.get('x') if d.get('x') is not None else 90)
            x0 = mx if d.get('side') == 'left' else 1080 - mx - w
            return [(x0 * s, top * s, (x0 + w) * s, (top + h) * s)]
        lfs = min([fit(x, 66, 1080 * 0.84, 0.04) for x in lines] + [66.0])
        h = (70 if d.get('label') else 0) + 22 + len(lines) * lfs * 1.3 + (64 if tail else 0)
        w = max([_eff_len_guard(x) * lfs * 1.06 for x in lines] + [_eff_len_guard(tail) * 40 * 1.5])
        cy = float(d.get('y') if d.get('y') is not None else 760)
        return [((W - w * s) / 2, (cy - h / 2) * s, (W + w * s) / 2, (cy + h / 2) * s)]
    if k == 'drmark':
        text = d.get('text') or ''
        if not text:
            return []
        fs = fit(text, 64, 1080 * 0.5, 0.06)
        ax = float(d.get('x') if d.get('x') is not None else 540)
        ey = float(d.get('y') if d.get('y') is not None else 980) - 70
        w = max(_eff_len_guard(text) * fs * 1.08, _eff_len_guard(d.get('sub') or '') * fs * 0.62)
        x0 = ax + 70 if d.get('side') != 'left' else ax - 70 - w
        return [(x0 * s, (ey - fs * 1.32) * s, (x0 + w) * s, (ey + (fs * 0.9 if d.get('sub') else 0)) * s)]
    if k == 'drcorner':
        t = d.get('title') or ''
        if not t:
            return []
        fs = fit(t, 40, 1080 * 0.42, 0.06)
        top = float(d.get('y') if d.get('y') is not None else 92)
        w = _eff_len_guard(t) * fs * 1.1 + (_eff_len_guard(d.get('ep') or '') * fs * 0.8 + 40)
        return [(48 * s, top * s, (48 + w) * s, (top + fs * 1.4) * s)]
    return []


def _fx_event_has_text(kind: str, d: dict) -> bool:
    """事件是否带屏上文字(FX.overlap「文字组件几何不全」告警用)"""
    if kind in ('broll', 'glitchflash', 'watermark', 'subtitle'):
        return False
    for k in ('text', 't', 'l1', 'l2', 'line1', 'line2'):
        v = d.get(k)
        if isinstance(v, str) and v:
            return True
    rows = d.get('rows')
    if isinstance(rows, list):
        if any(isinstance(r, str) and r for r in rows):
            return True
        if any(isinstance(r, dict) and (r.get('t') or r.get('text')) for r in rows):
            return True
    lines = d.get('lines')
    if isinstance(lines, list) and any(_fx_box_item_text(x) for x in lines):
        return True
    return False


def _fx_box_item_text(it) -> str:
    """行/条目对象文本取值(与 TSX util.itemText / guards.static._fx_item_text 同构)。"""
    if it is None:
        return ''
    if isinstance(it, str):
        return it
    if isinstance(it, (int, float)):
        return str(it)
    if isinstance(it, dict):
        for k in ('title', 'text', 'v', 'cn', 'label'):
            v = it.get(k)
            if isinstance(v, str) and v:
                return v
        if it.get('k'):
            return f"{it.get('k')} {it.get('v') or ''}".strip()
    return ''


def _fx_boxes(e, W: int, H: int) -> list[tuple]:
    """内容盒估算(镜像组件布局,只为重合判定,不代替渲染验收)。"""
    d = e.data or {}
    k = ALIASES.get(e.kind, e.kind)
    s = W / 1080.0          # useVScale:1080 基准随画布宽等比
    out: list[tuple] = []
    if k in ('pmbanner', 'pmgrab', 'pmbar'):
        # Montage coordinates and sizes are output pixels, never @1080 design units.
        portrait = W < H
        lx, top, bw, bh = {
            'pmbanner': (80 if portrait else 420, 128 if portrait else 76,
                         560 if portrait else 440, 64 if portrait else 52),
            'pmgrab': (150 if portrait else 858, 340 if portrait else 386, 420, 100),
            'pmbar': (680, 136, 560, 58),
        }[k]
        x, y = d.get('lx', lx), d.get('top', top)
        out.append((x, y, x + d.get('w', bw), y + d.get('h', bh)))
    elif k in ('pmlabel', 'pmname', 'pmtext', 'pmstack', 'pmendtitle', 'pmcard'):
        portrait = W < H
        def text_box(text, x, y, fs, ls):
            if not isinstance(text, str) or not text:
                return
            width = _eff_len_guard(text) * fs + max(0, len(text)-1) * ls
            left = (W-width)/2 if x is None else x
            out.append((left, y, left+width, y+fs*1.3))
        if k == 'pmstack':
            for i, text in enumerate(d.get('lines') or []):
                text_box(text, d.get('lx', 64 if portrait else 287) + i*d.get('indent',44 if portrait else 46),
                         d.get('top',560 if portrait else 264) + i*d.get('gap',78 if portrait else 81),
                         d.get('fontSize',54 if portrait else 56), d.get('letterSpacing',8))
        elif k in ('pmendtitle','pmcard'):
            defaults = ((470 if portrait else 22, 550 if portrait else 92,56,44,3,12)
                        if k == 'pmendtitle' else (310,374,62,38,6,5))
            for i in (1,2):
                text_box(d.get(f'line{i}'), None, d.get(f'top{i}', defaults[i-1]),
                         d.get(f'fontSize{i}',defaults[i+1]), d.get(f'letterSpacing{i}',defaults[i+3]))
        else:
            fs, ls, top, x = {
                'pmlabel': (34,8 if portrait else 10,470 if portrait else 190,44 if portrait else 56),
                'pmname': (44,3,1000 if portrait else 30,None),
                'pmtext': (44,3,414,132),
            }[k]
            fs, ls = d.get('fontSize',fs), d.get('letterSpacing',ls)
            if k == 'pmtext' and d.get('right') is not None:
                text = d.get('text') or ''
                x = W-d['right']-(_eff_len_guard(text)*fs+max(0,len(text)-1)*ls)
            left = x if k == 'pmtext' and d.get('right') is not None else d.get('lx',x)
            text_box(d.get('text'), left, d.get('top',top), fs, ls)
    elif k in ('pointcard', 'emphhook'):
        rows = d.get('rows') or []
        strs = [_fx_box_item_text(r) for r in rows] if rows else \
               ([d['text']] if isinstance(d.get('text'), str) and d.get('text') else [])
        strs = [x for x in strs if x]
        if not strs:
            return out
        longest = max(1.0, max(_eff_len_guard(x) for x in strs))
        if rows:   # 多行 = 组件逐式(W=768 基准 autofit)
            fs = max(60.0, min(108.0, math.floor(768 * 0.9 / (longest + 0.5))))
        else:
            fs = max(60.0, min(108.0, math.floor(768 * 0.9 / (longest + 0.5))))
        if isinstance(d.get('fontSize'), (int, float)) and d['fontSize'] > 0:
            fs = float(d['fontSize'])
        lead = (d.get('leading') or 1.45) if len(strs) > 1 else 1.15
        w = longest * fs * 1.04            # 含 letter-spacing 4%
        h = len(strs) * fs * lead
        if d.get('top') is not None:       # 列向 flex:top = 文字中心线距顶 px
            top = max(0, d['top'] - fs / 2)
            out.append((W / 2 - w / 2, top, W / 2 + w / 2, top + h))
        else:                              # flex 居中 + marginBottom 170
            cy = H / 2 - 85
            out.append((W / 2 - w / 2, cy - h / 2, W / 2 + w / 2, cy + h / 2))
    elif k == 'goldencard':
        ls = d.get('lines')
        if not ls and d.get('text'):
            ls = [d['text']]
        ls = [str(x) for x in (ls or []) if x]
        if not ls:
            return out
        nmax = max(_eff_len_guard(x) for x in ls)
        fs = 54.0
        if nmax * fs > W * 0.9:
            fs = max(30.0, W * 0.9 / nmax)
        w, h = nmax * fs, len(ls) * fs * 1.5
        out.append((W / 2 - w / 2, H / 2 - h / 2, W / 2 + w / 2, H / 2 + h / 2))
    elif k == 'headline':
        fs = 44.0 if d.get('small') else 49.0
        n = max(_eff_len_guard(d.get('text') or ''), 1.0)
        per_line = max(1.0, (W - 108) / fs)
        nl = max(1, math.ceil(n / per_line))
        h = nl * fs * 1.3
        if d.get('sub'):
            h += 11 + 25 * 1.35
        out.append((54, 200, W - 54, 200 + h))
    elif k == 'epbanner':
        # epbanner.tsx:定宽 890 黑半透明条 @1080 基准,marginTop 1280×s;dy=垂直偏移旋钮(+)
        dy = d.get('dy') or 0
        bw = 890 * s
        out.append(((W - bw) / 2, 1280 * s + dy, (W + bw) / 2, 1280 * s + 120 * s + dy))
    elif k == 'epaside':
        # epaside.tsx:旁白小字单行,marginTop 200×s,字号 44×s
        fs = 44 * s
        text = d.get('text') or ''
        w = _eff_len_guard(text) * fs
        out.append(((W - w) / 2, 200 * s, (W + w) / 2, 200 * s + fs * 1.3))
    elif k == 'epnext':
        # epnext.tsx:手动 \n 多行块,块中心 = 原单行锚点 858×s
        lines = [l.strip() for l in str(d.get('text') or '').split('\n') if l.strip()]
        n = max(1, len(lines))
        fs = 75 * s
        lh = fs * 1.3
        top = 858 * s - (n - 1) * lh / 2
        w = max((_eff_len_guard(l) for l in lines), default=1.0) * fs
        out.append(((W - w) / 2, top, (W + w) / 2, top + n * lh))
    elif k == 'ephook':
        # ephook.tsx:marginTop 323×s,lineHeight 135×s/行,宋体 91×s+描边 13×s
        lines = [it if isinstance(it, str) else _fx_box_item_text(it)
                 for it in (d.get('lines') or [])]
        n = max(1, len([l for l in lines if l]))
        fs = 91 * s
        w = max((_eff_len_guard(l) for l in lines if l), default=1.0) * fs + 13 * s
        out.append(((W - w) / 2, 323 * s, (W + w) / 2, 323 * s + n * 135 * s))
    elif k in ('popword', 'wordpop'):
        # WordPop48:top 固定 175,字号随字数收缩(画幅宽 94% 口径),带宽 ≈1.12em/字
        text = d.get('text') or ''
        if text:
            fs = min(96 if d.get('strong') is True else 60,
                     math.floor((W * 0.94) / (len(text) * 1.12 + 1.1)))
            w = len(text) * fs * 1.12 + fs * 1.1
            out.append(((W - w) / 2, 175, (W + w) / 2, 175 + fs * 1.55))
    elif k == 'watermark':
        if d.get('ai_banner'):
            out.append((0, H - 44, W, H))
        if d.get('brand'):
            bw = _eff_len_guard(d['brand']) * 28
            out.append((W - 52 - bw, 62, W - 52, 62 + 34))
        if d.get('studio') or d.get('ai_label'):
            out.append((26, H - 40 - 42, 26 + 150, H - 40))
        if not (d.get('brand') or d.get('ai_banner') or d.get('studio') or d.get('ai_label')):
            w = 112
            out.append((26, H - 40 - w * 29 / 92, 26 + w, H - 40))
    elif k == 'ai_banner_muse':
        # j048/Hud48 AiBannerMuse48:MUSE logo(宽 w、高 w*29/92;缺省=左下 left 26 / bottom 40;
        # 显式 top/right=旧右上定位 top 62 / right 52)
        w = d.get('w') if isinstance(d.get('w'), int) else 112
        if d.get('top') is not None or d.get('right') is not None:
            top = d.get('top') if isinstance(d.get('top'), int) else 62
            right = d.get('right') if isinstance(d.get('right'), int) else 52
            out.append((W - right - w, top, W - right, top + w * 29 / 92))
        else:
            left = d.get('left') if isinstance(d.get('left'), int) else 26
            bottom = d.get('bottom') if isinstance(d.get('bottom'), int) else 40
            out.append((left, H - bottom - w * 29 / 92, left + w, H - bottom))
    elif k == 'floatcard':
        w = d.get('width') or 352
        x0 = 36 if d.get('side') == 'left' else W - 36 - w
        y0 = d.get('top') or 400
        # 头 84 + 分隔 30 + 行×33 + 脚注 66 + 底 margin 18(实测卡高 323/4行)
        h = 84 + 30 + len(d.get('rows') or []) * 33 + (66 if d.get('footer') else 0) + 18
        out.append((x0, y0, x0 + w, y0 + h))
    elif k == 'infoscreen':
        out.append((0, 180, W, 272))  # 标题带
        preset = d.get('preset') or 'rail'
        if preset in ('rail', 'flow'):
            y0 = d.get('y0') or 380
            sh = d.get('row_height') or 84
            gap = d.get('row_gap') or 16
            wc = d.get('width') or 556
            for i in range(len(d.get('rows') or [])):
                y = y0 + i * (sh + gap)
                out.append((152, y, 152 + wc, y + sh))
        elif preset == 'pair':
            y0 = d.get('y0') or 420
            for i, c in enumerate(d.get('cols') or []):
                cw = c.get('width') or 340
                x0 = 44 if i == 0 else W - 44 - cw
                out.append((x0, y0, x0 + cw, y0 + 320))
        if d.get('footer'):
            fb = d.get('footer_bottom') or 180
            out.append((0, H - fb - 24, W, H - fb))  # 脚注文字带(16px)
    elif k == 'kinetic':
        # kinetic.tsx:逐字横排居中,top @1080 基准;fs = max(48, min(size or 104, 1080*0.92/n))
        text = d.get('text') or ''
        if text:
            n = max(1, len(text))
            size = d.get('size')
            cap = size if isinstance(size, int) and size > 0 else 104
            fs = max(48.0, min(float(cap), 1080 * 0.92 / n)) * s
            w = n * fs * 1.06
            top = (d.get('top') if d.get('top') is not None else 620) * s
            out.append(((W - w) / 2, top, (W + w) / 2, top + fs * 1.3))
    elif k == 'neonword':
        # neonword.tsx:单行居中,fs = max(46, min(size or 110, 1080*0.90/n))
        text = d.get('text') or ''
        if text:
            n = max(1, len(text))
            size = d.get('size')
            cap = size if isinstance(size, int) and size > 0 else 110
            fs = max(46.0, min(float(cap), 1080 * 0.90 / n)) * s
            w = n * fs * 1.08
            top = (d.get('top') or 560) * s
            out.append(((W - w) / 2, top, (W + w) / 2, top + fs * 1.25))
    elif k in ('varietyword', 'stampword'):
        # varietyword/stampword.tsx:单行大字,fs = max(floor, min(size or base, 1080*frac/n))
        text = d.get('text') or ''
        if text:
            n = max(1, len(text))
            if k == 'varietyword':
                cap, floorfs, frac = 118, 52, 0.88
            else:
                cap, floorfs, frac = 120, 50, 0.86
            size = d.get('size')
            cap = size if isinstance(size, int) and size > 0 else cap
            fs = max(float(floorfs), min(float(cap), 1080 * frac / n)) * s
            w = n * fs * 1.07
            top = (d.get('top') or (420 if k == 'varietyword' else 500)) * s
            out.append(((W - w) / 2, top, (W + w) / 2, top + fs * 1.35))
    elif k == 'cornerstack':
        # cornerstack.tsx:左/右上角三层小字块(数字 96 / 手写 52 / 说明 34 @1080 基准)
        lines: list[float] = []
        if d.get('num'):
            lines.append(96)
        if d.get('title'):
            lines.append(52 * 1.25)
        notes = d.get('note')
        notes = [notes] if isinstance(notes, str) else list(notes or [])
        for _ in notes:
            lines.append(34 * 1.45)
        if lines:
            h = sum(lines) + 10 * s
            x0 = 56 * s if d.get('side') != 'right' else W - 56 * s - 420 * s
            top = (d.get('top') or 150) * s
            out.append((x0, top, x0 + 420 * s, top + h))
    elif k == 'chatbubble':
        # chatbubble.tsx:定宽气泡堆叠(w 默认 620,逐条 ≈110px 高 @1080 基准)
        items = d.get('items') or []
        if items:
            w = (d.get('w') or 620) * s
            x0 = 48 * s if d.get('side') != 'right' else W - 48 * s - w
            top = (d.get('top') or 700) * s
            h = len(items) * 118 * s
            out.append((x0, top, x0 + w, top + h))
    elif k == 'stickernote':
        # stickernote.tsx:定宽纸片(w 默认 440),高按行数估(正文 46px 行高 1.42)
        if d.get('text'):
            w = (d.get('w') or 440) * s
            x0 = 56 * s if d.get('side') == 'left' else \
                (W / 2 - w / 2 if d.get('side') == 'center' else W - 56 * s - w)
            top = (d.get('top') or 640) * s
            chars = len(str(d.get('text')))
            per_line = max(1.0, ((d.get('w') or 440) - 56) / 46)
            nrows = math.ceil(chars / per_line)
            h = (34 + nrows * 46 * 1.42 + (40 if d.get('title') else 0)) * s
            out.append((x0, top, x0 + w, top + h))
    elif k == 'notecard':
        # notecard.tsx:纸宽跟字走(≤888),x/y=纸心 @1080;字号 fit(size, 字, 750)
        title = str(d.get('title') or '')
        if title:
            def _fit(base, t):
                return max(40.0, min(float(base), math.floor(750 / max(1.0, _eff_len_guard(t) + 0.5))))
            size = d.get('size') or 96
            fs_t = _fit(size, title)
            rows = [_fx_box_item_text(r) for r in (d.get('rows') or [])][:3]
            body = '' if rows else str(d.get('body') or '')
            fs_b = _fit(d.get('bodySize') or round(size * 0.85), body) if body else 0
            fs_r = min(d.get('bodySize') or round(size * 0.8), 84)
            wt = max(_eff_len_guard(title) * fs_t, _eff_len_guard(body) * fs_b,
                     max([_eff_len_guard(r) * fs_r + 72 for r in rows] or [0])) * 1.04
            w = min(888.0, max(360.0, wt + 108))
            h = fs_t * (0.5 + 1.2 + 0.45) + (fs_t * 0.25 + fs_b * 1.2 if body else 0) \
                + (fs_t * 0.25 + len(rows) * fs_r * 1.3 if rows else 0)
            cx, cy = (d.get('x') or 540) * s, (d.get('y') or 330) * s
            out.append((cx - w * s / 2, cy - h * s / 2, cx + w * s / 2, cy + h * s / 2))
    elif k == 'blockhook':
        # blockhook.tsx:居中两行色块(内边距 45/27,行距 39),y=整体中心 @1080
        ls = [str(t) for t in (d.get('l1'), d.get('l2')) if t]
        if ls:
            fss = [max(48.0, min(float((d.get('size2') if i else None) or d.get('size') or 102),
                                 math.floor(1000 / max(1.0, _eff_len_guard(t) + 0.5))))
                   for i, t in enumerate(ls)]
            w = max(_eff_len_guard(t) * fs * 1.05 for t, fs in zip(ls, fss)) + 90
            h = sum(fs + 54 for fs in fss) + 39 * (len(ls) - 1)
            cy = (d.get('y') or 375) * s
            out.append((W / 2 - w * s / 2, cy - h * s / 2, W / 2 + w * s / 2, cy + h * s / 2))
    elif k == 'pricetag':
        # pricetag.tsx:星形盘 size 外径(默认 380 @1080 基准);
        # 中心 x/y 也是 1080 基准 → 乘 s;不给 = 画布比位置(72%W, 34%H)
        size = (d.get('size') or 380) * s
        cx_px = (d.get('x') * s) if d.get('x') is not None else W * 0.72
        cy_px = (d.get('y') * s) if d.get('y') is not None else H * 0.34
        out.append((cx_px - size / 2, cy_px - size / 2, cx_px + size / 2, cy_px + size / 2))
    elif k == 'barwipe':
        # barwipe.tsx:全宽色块条,top @1080 基准,高 h(默认 132)
        bh = (d.get('h') or 132) * s
        top = (d.get('top') or 760) * s
        out.append((0, top, W, top + bh))
    elif k == 'productbar':
        out.append((44, H - 74 - 130, W - 44, H - 74))
    elif k == 'topclaim':
        # topclaim.tsx:顶部双行花字(l1 黄字黑描 / l2 白字红描),
        # l1@108×s(默认 84) / l2@200×s(默认 104),lineHeight 1.3,nowrap 居中
        for text, top0, fs0, szkey in ((d.get('l1'), 108, 84, 'size1'),
                                       (d.get('l2'), 200, 104, 'size2')):
            if not isinstance(text, str) or not text:
                continue
            fs = float(d.get(szkey) or fs0) * s
            w = _eff_len_guard(text) * fs * 1.05
            out.append(((W - w) / 2, top0 * s, (W + w) / 2, top0 * s + fs * 1.3))
    elif k == 'prodbanner':
        # prodbanner.tsx:底部品名带(y 缺省 1708,×s→画底),
        # l1@带内+35×s(默认 71) / l2@+101×s(默认 59),nowrap 居中
        y = float(d.get('y') or 1708) * s
        for text, dy0, fs0, szkey in ((d.get('l1'), 35, 71, 'size1'),
                                      (d.get('l2'), 101, 59, 'size2')):
            if not isinstance(text, str) or not text:
                continue
            fs = float(d.get(szkey) or fs0) * s
            w = _eff_len_guard(text) * fs * 1.05
            out.append(((W - w) / 2, y + dy0 * s, (W + w) / 2, y + dy0 * s + fs * 1.3))
    elif k == 'jbar':
        # jbar.tsx:底部品名白条(barTop 缺省 1738,×s→画底),
        # line1@y1 缺省 1754(字号缺省 64) / line2@y2 缺省 1844(字号缺省 48,红框 hug +57×s),居中
        for text, ykey, y0, fs0, szkey, extra in (
                (d.get('line1'), 'y1', 1754, 64, 'size1', 0.0),
                (d.get('line2'), 'y2', 1844, 48, 'size2', 57 * s)):
            if not isinstance(text, str) or not text:
                continue
            fs = float(d.get(szkey) or fs0) * s
            y = float(d.get(ykey) or y0) * s
            w = _eff_len_guard(text) * fs * 1.05 + extra
            out.append(((W - w) / 2, y, (W + w) / 2, y + fs * 1.3))
    elif k == 'jtext' and d.get('st') in ('topband', 'center', 'banner',
                                          'nametag', 'toplabel', 'ts'):
        st = d.get('st')
        if st == 'topband':
            y = float(d.get('y') or 75) * s
            out.append((0, y, W, y + 258 * s))
        elif st == 'nametag':
            # 年龄牌/人名牌两模式的外包络(青胶囊 380×59@1223 / 蓝牌 380×86@1181)
            out.append((8 * s, 1172 * s, 876 * s, 1282 * s))
        elif st == 'ts':
            text = d.get('text') or ''
            if isinstance(text, str) and text:
                w = _eff_len_guard(text) * 26 * s
                out.append((W - 14 * s - w, 1877 * s, W - 14 * s,
                            1877 * s + 26 * s * 1.3))
        elif st == 'toplabel':
            text = d.get('text') or ''
            if isinstance(text, str) and text:
                fs, top = 36 * s, float(d.get('y') or 134) * s
                w = _eff_len_guard(text) * fs * 1.05
                out.append((24 * s, top, 24 * s + w, top + fs * 1.3))
        else:      # center / banner
            text = d.get('text') or ''
            if isinstance(text, str) and text:
                fs = float(d.get('size') or 66) * s
                top = float(d.get('y') or (1095 if st == 'center' else 165)) * s
                w = _eff_len_guard(text) * fs * 1.05
                x0 = 41 * s if (st == 'banner' and d.get('align') == 'left') \
                    else (W - w) / 2
                out.append((x0, top, x0 + w, top + fs * 1.3))
    elif k == 'timecard':
        # timecard.tsx:时间卡贴字(白卡道具+黑大字),中心点 (x 缺省 660, y 缺省 1130)×s
        text = d.get('t') or d.get('text') or ''
        if isinstance(text, str) and text:
            fs = float(d.get('size') or 84) * s
            cx, cy = float(d.get('x') or 660) * s, float(d.get('y') or 1130) * s
            w = _eff_len_guard(text) * fs * 1.05
            out.append((cx - w / 2, cy - fs * 0.65, cx + w / 2, cy + fs * 0.65))
    elif k == 'nameplate':
        # nameplate.tsx:白底黑字名牌(贴左缘 left:0),padding 30×s/90×s,
        # fontSize 缺省 75,nowrap —— 泛型兜底按居中算,贴边件要镜像左缘
        text = d.get('t') or ''
        if isinstance(text, str) and text:
            fs = float(d.get('size') or 75) * s
            y = float(d.get('y') or 1088) * s
            w = _eff_len_guard(text) * fs + 180 * s
            out.append((0, y, w, y + fs * 1.3 + 60 * s))
    elif k in ('drtitle', 'drname', 'drtime', 'drnext', 'drmark', 'drcorner'):
        out.extend(_drama_boxes(k, d, W, s))
    else:
        # job-local 文字组件几何兜底 -- 原先未镜像的 kind
        # 静默跳过不判,banner×tiny 免责声明叠穿从 FX.overlap 漏网到成片才被看见。
        out.extend(_generic_text_boxes(d, W, s))
    return out


@guard('FX.overlap', '逐帧 DOM 前景重叠；无编译目录时仅估算')
def check_fx_overlap(project: Project, tl, **_) -> list[Finding]:
    """Compiled layouts are measured; design-only callers use estimated geometry."""
    if getattr(tl, 'work', None):
        from .overlap import check_dom_overlap
        return check_dom_overlap(project, tl)
    out = []
    W, H = tl.width, tl.height
    # 字幕行盒(居中,bottom 定底,字号按行);盒尾 True = 文字件
    # Shot.subs=False 段(compile 7.5 内嵌字幕抑制窗口):渲染器不显示这些行 → 不判重合
    _sub_ev = next((e for e in tl.events if e.id == 'subtitle'), None)
    # 字幕点位：优先用编译进事件里的成片像素值（compile 已把规范值按画幅换算过），
    # 没有事件时按画布策略换算；都缺则用 720×1280 规范原点位。
    _pz = subtitle_px(project)
    _sd = (_sub_ev.data or {}) if _sub_ev is not None else {}
    bottom = int(_sd.get('bottom') or (_pz.bottom if _pz else packaging.SUBTITLE_BOTTOM))
    margin = int(_sd.get('margin') or (_pz.side_margin if _pz else packaging.SIDE_MARGIN))
    _sup_wins = ([tuple(w) for w in (_sub_ev.data.get('suppress') or [])]
                 if _sub_ev is not None else [])
    sub_items = []
    for ln in (tl.subs or []):
        dur = max(1, ln.end - ln.start)
        covered = sum(max(0, min(ln.end, b) - max(ln.start, a)) for a, b in _sup_wins)
        if covered >= 0.7 * dur:
            continue
        fs = ln.font_size or packaging.SUBTITLE_FONT
        w = min(W - 2 * margin, _eff_len_guard(ln.text) * fs)
        h = fs * 1.65 + 16  # 文本 + 底板 padding
        sub_items.append((ln, ((W - w) / 2, H - bottom - h, (W + w) / 2, H - bottom, True)))

    evs = [(e, [(*b, ALIASES.get(e.kind, e.kind) not in _NONTXT_KINDS)
                for b in _fx_boxes(e, W, H)]) for e in tl.events]
    # 文字组件但盒估算不出(几何不全,如缺 y)× 同窗字幕行 → WARN 留账。
    # 原先静默跳过不判,街采黄卡×字幕叠穿一路漏到成片才被看见。
    for e, boxes in evs:
        if boxes or not _fx_event_has_text(e.kind, e.data or {}):
            continue
        for ln, _sb in sub_items:
            if ln.end <= e.start or ln.start >= e.end:
                continue
            out.append(warn('FX.overlap',
                           f'特效 {e.id}（{e.kind}）是文字特效，但没写纵向位置 y，'
                           f'没法判断它会不会压住字幕「{ln.text}」',
                           fix='在该特效的 data 里显式写 y（填组件默认值即可），让检查能算出它的位置',
                           source='vk-1321 streetcard 漏检'))
            break
    evs = [(e, boxes) for e, boxes in evs if boxes]
    # 聚合:同一 (fx, 对方) 多行/多带命中只报一条,取最重 + 时间并集
    agg: dict[tuple, dict] = {}

    def _record(key, t0, t1, area, ma, other_desc, fix, text=False):
        rec = agg.get(key)
        if rec is None or area / ma > rec['ratio']:
            rec = {'ratio': area / ma, 't0': t0, 't1': t1, 'other': other_desc, 'fix': fix,
                   'text': text}
            agg[key] = rec
        else:
            rec['t0'], rec['t1'] = min(rec['t0'], t0), max(rec['t1'], t1)
            rec['text'] = rec['text'] or text

    for e, boxes in evs:
        # fx × 字幕行
        for ln, sb in sub_items:
            if ln.end <= e.start or ln.start >= e.end:
                continue
            t0, t1 = max(e.start, ln.start), min(e.end, ln.end)
            for bx in boxes:
                r = _hit_boxes(bx, sb)
                if r:
                    _record((e.id, 'subtitle'), t0, t1, r[0], r[3],
                            f'字幕「{ln.text}」',
                            '调位置参数把两者错开：floatcard.top / infoscreen.footer_bottom / epbanner.dy / '
                            'emphhook.top，或调高/调低字幕的 bottom；也可以让两者出现时间错开')
        # fx × fx
        for f, fboxes in evs[evs.index((e, boxes)) + 1:]:
            if f.end <= e.start or e.end <= f.start:
                continue
            t0, t1 = max(e.start, f.start), min(e.end, f.end)
            hit = False
            for bx in boxes:
                for fx_ in fboxes:
                    r = _hit_boxes(bx, fx_)
                    if r:
                        _record((e.id, f.id), t0, t1, r[0], r[3],
                                f'特效 {f.id}（{f.kind}）',
                                '调整其中一个特效的位置（top / footer_bottom / 坐标 / y），或让两者出现时间错开',
                                text=bool(bx[4]) and bool(fx_[4])
                                and _text_collision_severe(bx, fx_))
                        hit = True
                        break
                if hit:
                    break

    for (aid, bid), rec in sorted(agg.items()):
        other = rec['other']
        head = (f'特效 {aid} 和{other}在 {_span(rec["t0"], rec["t1"], tl.fps)}内位置重叠'
                f'（约占较小一方的 {rec["ratio"]:.0%}）')
        if bid == 'subtitle':
            out.append(err('FX.overlap', f'{head}，花字会压住字幕',
                           fix=rec['fix'],
                           source='J177 浮卡底行被字幕盖;花字×字幕升级为 ERROR'))
        elif rec.get('text'):
            out.append(err('FX.overlap', f'{head}，两段文字会叠在一起看不清',
                           fix=rec['fix'],
                           source=' banner×tiny 叠穿(旧口径 WARN,升级 ERROR)'))
        else:
            out.append(warn('FX.overlap', f'{head}，可能互相遮挡',
                            fix=rec['fix'], source='J177 浮卡底行被字幕盖'))
    return out


TIMELINE_GUARDS = [check_sync_duration, check_framemap,
                   check_event_exclusive, check_event_window, check_subtitles,
                   check_audio_levels, check_broll, check_edit, check_time_units,
                   check_fx_brief, check_fx_edge, check_fx_fit, check_transition_stock,
                   check_fx_subs_dup, check_fx_overlap]

__all__ = ['TIMELINE_GUARDS']
