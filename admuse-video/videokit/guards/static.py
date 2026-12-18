"""videokit.guards.static —— 静态 guard（不需要素材，vk check 就能跑）"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

from ..fx.jobfx import collect_job_fx, contract_of, schema_of, validate_data as jobfx_validate
from ..fx.registry import ALIASES, check_tsx_assets, layer_of, spec, validate_data, kinds as fx_kinds
from .. import packaging
from ..lookup import resolve_bgm_id
from ..media import probe
from ..model import (ALLOWED_RESOLUTIONS, CutAnchor, LAYER_ORDER, TRANSITIONS, Project,
                     ShotAnchor, WordAnchor, aspect_mismatch_reason, asset_candidates,
                     cut_beats, external_source, is_url_source, shot_order_seconds,
                     source_audio_reason, spoken_len)
from .base import Finding, err, guard, info, subtitle_px, warn
from .context import anchor_shot, field_hint, outside
from .timeline import (_NONTXT_KINDS, _fx_boxes, _hit_boxes, _text_collision_severe)   # 几何单一真源：与 compile 期 FX.overlap 同判据


def _rel(p, root=None) -> str:
    """报告里的路径：在仓库内就显示相对路径。"""
    if root is not None:
        for a, b in ((Path(p), Path(root)), (Path(p).resolve(), Path(root).resolve())):
            try:
                return str(a.relative_to(b))
            except ValueError:
                pass
    return str(p)


@guard('TEXT.chars', '口播文本无超长英文串（字幕分块超宽）')
def check_text_chars(project: Project, **_) -> list[Finding]:
    """出处：字幕分块按整词原子处理，≥20 连续字母可能超宽。

：_BAD_IN_TEXT 脏字符闸已删（省略号/破折号/引号等不再拦口播文本）。
    """
    out = []
    for s in project.talk_shots():
        if re.search(r'[a-zA-Z]{20,}', s.text):
            out.append(warn('TEXT.chars', f'镜头 {s.id} 的口播文本（text）里有 20 个字母以上的连续英文，'
                                          f'字幕切分时不会拆开它，这一行字幕可能超出画面',
                            fix='在长英文中间加空格或改写成中文；必须原样保留时，渲染后检查这一行字幕的宽度'))
    return out


@guard('TEXT.length', '单段口播长度与时长匹配')
def check_text_length(project: Project, **_) -> list[Finding]:
    """按 9 字/秒提示口播密度风险，仅警告；不阻断生成。

    source 已有音频；tts_ref 按配音实测时长生成，不用画布预算估算语速。
    """
    out = []
    for s in project.talk_shots():
        if s.source or project.voice_mode(s) == 'tts_ref':
            continue
        n = round(spoken_len(project.text_of(s)), 1)   # 有效音节（拉丁/假名/韩文按语速折算）
        budget = shot_order_seconds(project, s)
        explicit_beats = bool(s.cuts and any(
            c.duration is not None or c.cps for c in s.cuts))
        lo, hi = budget * 3.2, budget * 9.0 * 1.02
        if n > hi:
            out.append(warn('TEXT.length',
                           f'镜头 {s.id} 有 {n:g} 字口播，计划生成 {budget:.1f} 秒'
                           f'（按 9 字/秒最多约 {hi:.0f} 字），语速偏快，可能加速吞字；不挡提交',
                           fix=f'在句号处拆成两个镜头，或把 duration_hint（计划时长）加到 '
                               f'{min(15, n / 5.2):.1f} 秒（不超过 15 秒）'))
        elif not explicit_beats and n < lo * 0.6 and n > 0:
            out.append(warn('TEXT.length',
                            f'镜头 {s.id} 只有 {n:g} 字口播，却计划生成 {budget:.1f} 秒，镜头结尾会留下长时间静音',
                            fix='缩短 duration_hint（计划时长），或打开 EditPlan(trim_edges=True) 自动剪掉首尾静音'))
    return out


@guard('ANCHOR.word', '词锚点的词确实在该段文本里；机内切锚点的序号在机位数内')
def check_anchor_words(project: Project, **_) -> list[Finding]:
    """出处：经验 032（词级锚点）—— 锚词不在文本里 = 渲染时才炸。
   补 CutAnchor 序号闸（机位不存在 = 渲染时才炸）。"""
    out = []
    smap = project.shot_map

    def _chk(fctx: str, name: str, a) -> None:
        if isinstance(a, CutAnchor):
            sh = smap.get(a.shot)
            nc = len(sh.cuts) if sh and sh.cuts else 0
            if a.cut >= nc:
                out.append(err('ANCHOR.cut',
                               f'{fctx}的 {name} 锚点 cut_at({a.shot!r}, {a.cut}) 指向第 {a.cut + 1} 个机内切，'
                               f'但镜头 {a.shot} 只有 {nc} 个机内切，渲染时会找不到位置',
                               fix='cut_at 的序号从 0 开始数；该镜头没写 cuts（机内切）时改用 shot_at() 或 word()'))
            return
        if not isinstance(a, WordAnchor):
            return
        sh = smap.get(a.shot)
        if sh is None:
            return
        cnt = project.text_of(sh).count(a.word)
        if cnt == 0:
            out.append(err('ANCHOR.word',
                           f'{fctx}的 {name} 锚点词「{a.word}」不在镜头 {a.shot} 的口播文本里，渲染时会找不到位置',
                           fix=f'改成镜头 {a.shot} 原文里有的词。原文：{project.text_of(sh)[:40]}…'))
        elif a.occurrence > cnt:
            out.append(err('ANCHOR.word',
                           f'{fctx}的 {name} 锚点要找第 {a.occurrence} 次出现的「{a.word}」，'
                           f'但镜头 {a.shot} 里只出现了 {cnt} 次',
                           fix=f'把 occurrence 改成 1–{cnt}，或换一个锚点词'))

    for fx in project.fx:
        for name, a in [('start', fx.start), ('end', fx.end), *fx.beats.items()]:
            if not isinstance(a, (WordAnchor, ShotAnchor, CutAnchor)):
                continue
            _chk(f'特效 {fx.id} ', name, a)
    for s in project.sfx:
        _chk(f'音效 {s.id} ', 'at', s.at)
    for cue in project.audio.bgm:
        for name, a in [('start', cue.start), ('end', cue.end)]:
            if isinstance(a, (WordAnchor, ShotAnchor, CutAnchor)):
                _chk(f'BGM {Path(cue.asset).name} ', name, a)
    return out


@guard('LEGACY.tl', 'meta.legacy_tl 锚点 legacy manifest 结构合法（events 锚点/时长/t0 段键）')
def check_legacy_tl(project: Project, **_) -> list[Finding]:
    """job-local tsx 整编层：画布文件只写锚点+设计时长，编译期解析帧。
    结构错在 check 期炸，不带到渲染。"""
    man = project.meta.get('legacy_tl')
    if not man:
        return []
    out = []
    smap = project.shot_map
    seen: set[str] = set()
    for ev in man.get('events') or []:
        eid = ev.get('id')
        if not eid:
            out.append(err('LEGACY.tl', 'meta.legacy_tl 里有一个事件（event）缺少 id',
                           fix='给每个事件写一个唯一的 id'))
            continue
        if eid in seen:
            out.append(err('LEGACY.tl', f'meta.legacy_tl 里事件 id {eid!r} 重复出现',
                           fix='每个事件的 id 要唯一'))
        seen.add(eid)
        a = ev.get('at')
        if not isinstance(a, (WordAnchor, ShotAnchor, CutAnchor)):
            out.append(err('LEGACY.tl', f'meta.legacy_tl 事件 {eid!r} 的 at 不是锚点（现在是 {type(a).__name__}）',
                           fix='at 要写成 word() / shot_at() / cut_at() 锚点'))
            continue
        sh = smap.get(a.shot)
        if isinstance(a, WordAnchor) and sh is not None:
            if a.occurrence > project.text_of(sh).count(a.word):
                out.append(err('LEGACY.tl', f'meta.legacy_tl 事件 {eid!r} 的锚点词「{a.word}」'
                                           f'在镜头 {a.shot} 里出现不到 {a.occurrence} 次'))
        if isinstance(a, CutAnchor) and (sh is None or not sh.cuts or a.cut >= len(sh.cuts)):
            out.append(err('LEGACY.tl', f'meta.legacy_tl 事件 {eid!r} 的 cut_at({a.shot!r}, {a.cut}) '
                                       f'超出了该镜头的机内切数量'))
        if not ev.get('dur'):
            out.append(err('LEGACY.tl', f'meta.legacy_tl 事件 {eid!r} 缺少 dur（显示时长，单位秒）'))
    for k, v in (man.get('t0') or {}).items():
        if v not in smap:
            out.append(err('LEGACY.tl', f'meta.legacy_tl 的 t0[{k!r}] 写的 {v!r} 不是已有的镜头 id',
                           fix=f'可选镜头：{sorted(smap)}'))
    return out


@guard('FX.kind', '特效类型已注册或工单级自定义（tsx），且数据字段合法')
def check_fx_kinds(project: Project, *, repo_root: Path | None = None, **_) -> list[Finding]:
    out = []
    # 工单级自定义特效（job-local jsx/tsx）：未注册 kind + tsx 指向画布文件同目录 = 合法
    job_fx, job_errs = collect_job_fx(project, repo_root)
    out += [err('FX.kind', m) for m in job_errs]
    jmap = {j.kind: j for j in job_fx}
    contracts = {}
    for fx in project.fx:
        KINDS = fx_kinds()
        if fx.kind in jmap:      # 工单级自定义（job-local 优先，同 kind 时盖过注册表）
            j = jmap[fx.kind]
            export = fx.tsx.split('::', 1)[1] if fx.tsx else ''
            if j.module not in contracts:
                contracts[j.module] = contract_of(j.module)
            schemas, _meta, warns = contracts[j.module]
            out += [warn('FX.kind', f'特效 {fx.id}：{w}') for w in warns]
            sc = schema_of(j.module, export, schemas=schemas)
            if sc:
                out += [err('FX.kind', f'特效 {fx.id}：{m}')
                        for m in jobfx_validate(fx.kind, export, fx.data, sc)]
            continue
        if fx.kind not in KINDS:
            near = [k for k in KINDS if k[:3] == fx.kind[:3]]
            fix = ('可用类型：' + str(sorted(KINDS)) + (f'；你可能想写 {near}' if near else '')
                   + '。也可以写工单自定义特效：tsx=\'<模块名>::<导出名>\'，组件 .jsx 放在画布文件同目录'
                     '（写法见 vk doc custom-fx）')
            out.append(err('FX.kind', f'特效 {fx.id} 是未知类型 {fx.kind!r}：既不是已注册的特效，'
                                      f'也没有对应的工单自定义组件，渲染时无法生成', fix=fix))
            continue
        if fx.kind in ALIASES:
            out.append(warn('FX.kind', f'特效 {fx.id} 的类型名 {fx.kind!r} 是旧名，现在叫 '
                                       f'{ALIASES[fx.kind]!r}；旧名只为兼容历史工单保留',
                            fix=f'新工单改写成 kind={ALIASES[fx.kind]!r}'))
        if fx.tsx is not None:      # 已注册 kind 带 tsx：指向全局库 = 冗余提醒；本地已在 jmap 处理
            out.append(warn('FX.kind',
                            f'特效 {fx.id} 的类型 {fx.kind!r} 已在公共特效库注册，'
                            f'再写 tsx 指向公共库是多余的（以注册表为准）',
                            fix='删掉 tsx 参数；或把组件复制到画布文件同目录，做成工单自定义特效'))
        for msg in validate_data(fx.kind, fx.data):
            out.append(err('FX.kind', f'特效 {fx.id}：{msg}'))
        hidden = [n for n in spec(fx.kind).hidden_fields if n in fx.data]
        for name in hidden:
            out.append(warn('FX.kind',
                            f'特效 {fx.id} 写了已下线的字段 {name}：它会画一条底部通栏文字，'
                            f'和工程链路统一添加的警示行叠字',
                            fix=f'删掉 {name}：AI 标识不写字段就是默认左下 MUSE 位置，已是所需形态'))
    # TSX 通道：kind→原版 TSX 源 的静态体检（文件/ export 缺失 = 哑事件，渲染时才炸）
    # （工单级 kind 不在注册表，这里只体检注册件；job-local 文件存在性上面已查）
    used_tsx = [f.kind for f in project.fx if f.kind in fx_kinds() and spec(f.kind).tsx]
    if repo_root is not None and used_tsx:
        for msg in check_tsx_assets(Path(repo_root), used_tsx):
            out.append(err('FX.kind', msg))
        # meta.vkfx_static：TSX 静态资产名映射要能解析到真文件（_transparent 除外）
        for name, rel in (project.meta.get('vkfx_static') or {}).items():
            if rel == '_transparent':
                continue
            cands = asset_candidates(rel, repo_root=repo_root,
                                     assets_root=project.assets_root,
                                     data_dir=project.meta.get('_data_dir', ''))
            if not any(Path(c).exists() for c in cands):
                out.append(err('FX.kind', f'meta.vkfx_static 里 {name!r} 指向的文件找不到：{rel}，'
                                          f'渲染时这个特效素材会缺失',
                               fix='路径相对仓库根写；特效素材放在工单 assets/ 目录或特效源码目录'))
    return out


@guard('FX.layer', '特效层级合法；改层要显式确认')
def check_fx_layers(project: Project, **_) -> list[Finding]:
    """特效层级合法；改层要显式确认"""
    out = []
    KINDS = fx_kinds()
    for fx in project.fx:
        if fx.kind not in KINDS:
            continue                      # FX.kind 已经报过，这里不重复也不崩
        default = layer_of(fx.kind)
        lay = fx.layer or default
        if lay not in LAYER_ORDER:
            out.append(err('FX.layer', f'特效 {fx.id} 的层级 layer={lay!r} 不合法',
                           fix=f'只能是 {list(LAYER_ORDER)}'))
        elif fx.layer and fx.layer != default:
            out.append(warn('FX.layer',
                            f'特效 {fx.id}（{fx.kind}）从默认层 {default} 改到了 {fx.layer}',
                            fix='浮卡改成 full 会遮住画面；全屏特效改成 float 会被后面出现的全屏特效盖住。'
                                '确认是有意的就不用改',
                            source='实测经验'))
    return out


@guard('FX.taglabel_text', 'taglabel 卖点标签禁写「剧情演绎」（合规声明不是卖点）')
def check_taglabel_text(project: Project, **_) -> list[Finding]:
    """：taglabel = 红底白字卖点标签（标签=卖点词/字幕=口播两套文字系统，
    不混排）；「剧情演绎」是虚构短剧的合规声明，不是卖点，贴进卖点标签位会混掉两套文字。
    合规声明走小字角标件（watermark 等），不进 taglabel。"""
    out = []
    for fx in project.fx:
        if ALIASES.get(fx.kind, fx.kind) != 'taglabel':
            continue
        text = (fx.data or {}).get('text')
        if isinstance(text, str) and '剧情演绎' in text:
            out.append(err('FX.taglabel_text',
                           f'特效 {fx.id} 是卖点标签（taglabel），文案 {text!r} 里写了「剧情演绎」；'
                           f'卖点标签只放卖点词，不放合规声明',
                           fix='「剧情演绎」改用 watermark 等小字角标特效显示；taglabel 只留卖点词',
                           source=''))
    return out


#: 短剧包装模式下不该出现的硬广/带货文字件（彩描边大字、红黑色块、价签、斜贴纸、白卡、黑屏卡）
DRAMA_BANNED_FX = ('barwipe', 'emphhook', 'ephook', 'epbanner', 'epnext', 'taglabel', 'popword', 'timecard')


def drama_packaging_on(project: Project) -> bool:
    """画布声明 meta['packaging']='drama'，或已用了短剧包装族 dr* —— 即按短剧包装校验。"""
    if (project.meta or {}).get('packaging') == 'drama':
        return True
    return any(ALIASES.get(fx.kind, fx.kind) in _DRAMA_KINDS for fx in project.fx)


_DRAMA_KINDS = ('drtitle', 'drname', 'drtime', 'drnext', 'drmark', 'drcorner')


@guard('FX.drama_pack', '短剧包装模式不混用硬广/带货文字件')
def check_drama_packaging(project: Project, **_) -> list[Finding]:
    """真实在投短剧文字层只有两种：白字黑描边台词字幕 + 压在画面里的书法/艺术字卡（竖排人名、时间、未完待续）。
    声明了短剧包装（meta['packaging']='drama' 或已用 dr* 件）又混硬广件就是广告观感，报错；
    没声明的剧情片不拦也不提醒。"""
    used = [fx for fx in project.fx if ALIASES.get(fx.kind, fx.kind) in DRAMA_BANNED_FX]
    if not used or not drama_packaging_on(project):
        return []
    names = '、'.join(f'{fx.id}({ALIASES.get(fx.kind, fx.kind)})' for fx in used[:8])
    fix = ('换成「短剧包装」类：片名→drtitle，人物条→drname（竖排），时间卡→drtime，'
           '下集/未完待续→drnext（压最后一镜，不黑屏），产品段卖点→drmark；见 vk explain fx --cat drama')
    return [err('FX.drama_pack', f'短剧包装里混用了硬广/带货文字件：{names}', fix=fix, source='')]


@guard('ASSET.declared', '数据里引用的资产文件存在')
def check_assets(project: Project, *, repo_root: Path | None = None, **_) -> list[Finding]:
    out = []
    if repo_root is None:
        return [info('ASSET.declared', '没有提供仓库根目录，本次不检查素材文件是否存在')]
    assets = (repo_root / project.assets_root) if project.assets_root else repo_root
    if project.assets_root and not assets.exists():
        return [err('ASSET.declared', f'素材根目录 assets_root 不存在：{_rel(assets, repo_root)}，'
                                      f'画布里引用的素材都会找不到',
                    fix='把 assets_root 改成实际存在的目录（相对仓库根）')]

    def probe(rel: str, what: str) -> None:
        cands = asset_candidates(rel, repo_root=repo_root,
                                 assets_root=project.assets_root,
                                 data_dir=project.meta.get('_data_dir', ''))
        if not any(c.exists() for c in cands):
            out.append(err('ASSET.declared', f'{what}找不到文件：{rel}，渲染时会缺这段素材',
                           fix='确认文件名和路径；已查找过：'
                               + ' / '.join(_rel(c, repo_root) for c in cands)))

    for s in project.shots:
        if s.source:
            if is_url_source(s.source):
                win = ''
                if s.start is not None:
                    win = (f'，截取 {s.start:g} 秒到 {s.end:g} 秒' if s.end is not None
                           else f'，截取 {s.start:g} 秒到片尾')
                out.append(info(
                    'ASSET.declared',
                    f'镜头 {s.id} 使用远程素材（网址）：渲染时临时下载{win}，发布后自动清理'))
                continue
            probe(s.source, f'镜头 {s.id} 的素材（source）')
    from ..fx.registry import REGISTRY
    for fx in project.fx:
        sp = REGISTRY.get(fx.kind)
        for fld in (sp.needs_assets if sp and not fx.tsx else ()):
            vals = fx.data.get(fld)
            for v in (vals if isinstance(vals, list) else [vals]):
                if (isinstance(v, str) and v.strip() and not is_url_source(v)
                        and not re.match(r'^(file|data|img|persona|scene|prop):', v)):
                    probe(v, f'特效 {fx.id} 的图片（{fld}）')
    from ..lookup import resolve_sfx_id
    for s in project.sfx:
        probe(resolve_sfx_id(s.asset, repo_root) or s.asset, f'音效 {s.id} 的音频（asset）')
    if project.subtitle.emphasis_sfx:
        _e = project.subtitle.emphasis_sfx
        probe(resolve_sfx_id(_e, repo_root) or _e, '字幕强调音效（SubtitlePolicy.emphasis_sfx）')
    for cue in project.audio.bgm:
        if is_url_source(cue.asset) or resolve_bgm_id(cue.asset, repo_root) is not None:
            continue
        if any(c.is_file() for c in asset_candidates(str(cue.asset), repo_root=repo_root,
                                                     assets_root=project.assets_root,
                                                     data_dir=project.meta.get('_data_dir', ''))):
            continue
        out.append(err('ASSET.declared', f'BGM {cue.asset} 不是已登记的 BGM，也不是网址，渲染时取不到音乐',
                       fix=('把音乐文件放进本单 assets/ 写相对路径，或写可访问的 URL；'
                            '有本地曲库时用 vk lookup bgm 选一个已登记的 BGM ID')))
    if project.audio.master:
        probe(project.audio.master, '整片音轨（AudioPlan.master）')
    for shot, rel in (project.audio.amb or {}).items():
        probe(str(rel), f'镜头 {shot} 的环境声（AudioPlan.amb）')
    # 字体按渲染期同一个解析器判定（画布文件名 → 工作区 runtime/fonts → 包内标准字体），
    # 否则只写文件名的画布会被误判成缺字体文件。
    from ..fonts import resolve_font
    for fam, fp in project.render.fonts.items():
        try:
            path = resolve_font(fp, repo_root)
        except (FileNotFoundError, ValueError) as error:
            out.append(err('ASSET.declared', f'字体 {fam} 取不到：{error}',
                           fix='用 vk lookup font 查到的文件名或路径；包内标准字体只写文件名即可'))
            continue
        if not path.exists():
            out.append(err('ASSET.declared', f'字体 {fam} 的文件不存在：{fp}，花字和标题会显示不出这个字体',
                           fix='字体必须指向本地字体文件，不能依赖系统字体'))
    return out


@guard('PROMPT.traps', '提示词无召唤/串型/复读陷阱')
def check_prompts(project: Project, **_) -> list[Finding]:
    """出处：校验-001（否定式召唤）/ 校验-002（模板串型）/ 骨架 check_lines_once（复读，WARN）+
：<d> 外禁任何 CJK（WARN——H3 可能把 <d> 外中文复述/烧字，提示不挡单）。"""
    from ..gen.prompts import (check_cjk_outside_dialogue, check_dialogue_once,
                               check_dialogue_repeat, check_kind_leak, check_negatives,
                               build_prompt, expected_lines, PromptError)
    out = []
    for s in project.shots:
        if s.source or s.kind == 'blank':
            continue                       # 已有素材/blank 纯色保持，不再下单
        try:
            text = build_prompt(project, s, strict=False)
        except PromptError as e:
            out.append(err('PROMPT.traps', str(e)))
            continue
        # 否定式召唤是 H3 的提示词问题；其他视频模型与图片生成不吃这一套，不拦。
        if project.gen.backend == 'h3':
            for m in check_negatives(text, where=f'镜头 {s.id}'):
                out.append(err('PROMPT.traps', m,
                               fix='写画面里实际有什么，不写「没有什么」'
                                   '（例："no people" 改成 "an unoccupied room"）',
                               source='校验-001'))
        for m in check_kind_leak(text, shot=s):
            out.append(err('PROMPT.traps', m,
                           fix='在 PromptBook.per_kind 里给这类镜头单独写提示词函数，不复用口播镜头的句子',
                           source='校验-002'))
        for m in check_dialogue_once(text, expected_lines(project, s), shot_id=s.id,
                                     h3=project.gen.backend == 'h3'):
            out.append(err('PROMPT.traps', m,
                           fix='台词写在镜头的 text / Cut.text 里（工具会自动放进台词标签 <d>…</d>）；'
                               '画面和动作描述里不要再写台词原文',
                           source='骨架 check_lines_once'))
        for m in check_dialogue_repeat(text, expected_lines(project, s), shot_id=s.id,
                                       h3=project.gen.backend == 'h3'):
            out.append(warn('PROMPT.traps', m,
                            fix='只保留台词标签 <d>…</d> 里那一处，删掉 action / summary 里重复的台词',
                            source='骨架 check_lines_once'))
        for m in check_cjk_outside_dialogue(text, shot_id=s.id):
            out.append(warn('PROMPT.traps', m,
                            fix='画面和动作描述改用英文；要让人说的话只放在 <d> 里',
                            source='check_lines_once'))
    return out


@guard('GEN.refs', '口播段有足够的一致性参考')
def check_gen_refs(project: Project, **_) -> list[Finding]:
    """出处：SKILL 场景一致性规范 —— 多分镜必须用场景设定图 + Ref2VA，否则环境漂移。"""
    out = []
    pend = [s for s in project.shots if not s.source and s.kind == 'talk']
    if len(pend) >= 3:
        noref = [s.id for s in pend if not s.refs and not s.first_frame and not s.video_refs]
        if len(noref) == len(pend):
            out.append(warn('GEN.refs',
                            f'{len(pend)} 个口播镜头都没有挂参考图，人物长相和场景会一个镜头一个样',
                            fix='加人设图 / 场景图 ImageSpec(kind="persona" 或 "scene")，'
                                '并写进每个镜头的参考图列表 Shot.refs',
                            source='SKILL 场景一致性规范'))
    for s in project.shots:
        scene_refs = [r for r in s.refs if r.startswith('scene:')]
        if scene_refs and list(s.refs).index(scene_refs[0]) != len(s.refs) - 1:
            out.append(warn('GEN.refs', f'镜头 {s.id} 的场景图没有排在参考图（refs）最后；'
                                        f'提交时已自动挪到最后，不影响生成',
                            fix='在 refs 里把 scene: 开头的场景图移到最后一项，画布写法和实际提交一致'))
    return out


@guard('GEN.duration', '每个镜头的生成时长不低于视频模型 4 秒下限')
def check_gen_duration(project: Project, **_) -> list[Finding]:
    """单次视频生成请求时长 ≥4s（后端下限：seedance 硬拒，h3 软经验）"""
    from ..gen.jobs import Ledger
    done_slots: set = set()
    dp = _.get('data_path')
    if dp is not None:
        try:
            tasks = Ledger(Path(dp).parent / '.vk' / project.job).load()
            done_slots = {t.slot for t in tasks.values()
                          if t.kind == 'video' and t.status == 'collected'}
        except Exception:
            pass                            # 台账读不到就按全待生成算（保守方向）
    out = []
    shots = project.shots
    for i, s in enumerate(shots):
        if s.source or s.kind == 'blank':
            continue                      # 已有素材/blank 纯色保持不下单，不占生成请求
        if s.id in done_slots:
            continue                      # 已有 collected take，不再下单
        if s.cps:
            continue                      # cps 模式：解析时长夹在 ≥4（GEN.cps 管可行性）
        seconds = shot_order_seconds(project, s)
        if seconds + 1e-9 >= 4.0:
            continue
        neighbours = [x.id for x in (*reversed(shots[:i]), *shots[i + 1:])
                      if not x.source][:2]
        hint = f'（可合并的相邻镜头：{" / ".join(neighbours)}）' if neighbours else ''
        out.append(err('GEN.duration',
                       f'镜头 {s.id} 的生成时长 {seconds:.1f} 秒，低于视频模型 4 秒的下限，提交会被拒绝',
                       fix='把它并进相邻镜头，用 cuts（机内切）在一次生成里换机位、人声不断；'
                           '或把 duration_hint 提到 Seconds(4.0) 以上' + hint,
                       source='后端单任务 4-15s（h3/sd25/sd20-fast 同限）'))
    return out


@guard('GEN.cps', '按语速定时长的镜头：字数与目标语速在 4–15 秒内可行')
def check_gen_cps(project: Project, **_) -> list:
    """CPS 模式可行性：文案密度在 H3 4s 下限上到得了目标语速"""
    out = []
    speed = float(project.edit.speed or 1.0)
    for s in project.shots:
        cut_beat = bool(s.cuts and any(getattr(c, 'duration', None) is not None
                                       or getattr(c, 'cps', None) for c in s.cuts))
        if not s.cps and not cut_beat:
            continue
        if s.source:
            continue
        if s.cps and not cut_beat:
            chars = spoken_len(s.text)
            floor_cps = chars * speed / 4.0
            if floor_cps + 1e-9 < float(s.cps):
                out.append(err(
                    'GEN.cps',
                    f'镜头 {s.id} 按语速定时长：台词只有 {chars:.0f} 字，生成最短 4 秒'
                    f'（变速 {speed:g} 倍），语速最多只能到 {floor_cps:.1f} 字/秒，达不到目标 {s.cps:g} 字/秒',
                    fix=f'台词加词到 {4.0 * float(s.cps) / speed:.0f} 字以上；或并入相邻镜头（cuts 机内切）；'
                        f'或把 cps（目标语速）降到 {floor_cps:.1f}；或改回用 duration_hint 定时长'))
                continue
            need = chars * speed / float(s.cps)
            if need > 15.0 + 1e-9:
                out.append(err(
                    'GEN.cps',
                    f'镜头 {s.id} 有 {chars:.0f} 字台词，按 {s.cps:g} 字/秒需要 {need:.1f} 秒，'
                    f'超过视频模型（H3）单次最长 15 秒，无法一次生成',
                    fix='在句号处拆成两个镜头，或删减台词'))
                continue
            continue
        beats = cut_beats(project, s)
        total = sum(beats)
        if total > 15.0 + 1e-9:
            out.append(err(
                'GEN.cps',
                f'镜头 {s.id} 各机内切的时长加起来 {total:.1f} 秒，超过视频模型（H3）单次最长 15 秒，'
                f'无法一次生成',
                fix='在句号处拆成两个镜头；或调高各 Cut 的 cps（语速）压缩时长；或删减台词'))
            continue
    return out


@guard('SUB.policy', '字幕策略与画幅匹配')
def check_subtitle_policy(project: Project, **_) -> list[Finding]:
    out = []
    p, r = project.subtitle, project.render
    pz = subtitle_px(project)   # 成片像素口径（竖版规范 ×画幅高/1280）
    if not p.enabled:
        return out
    try:
        _has_text = any(project.text_of(s).strip() for s in project.shots)
    except Exception:  # noqa: BLE001  单测替身可能没有 shots
        _has_text = True
    if not (p.legacy_file or p.chunked_file or _has_text):
        return out
    _aspect = '竖版' if r.height > r.width else '横版'
    _h = _aspect == '横版'
    _max_chars = packaging.LANDSCAPE_SUBTITLE_MAX_CHARS if _h else packaging.SUBTITLE_MAX_CHARS
    _font = packaging.LANDSCAPE_SUBTITLE_FONT if _h else packaging.SUBTITLE_FONT
    _bottom = packaging.LANDSCAPE_SUBTITLE_BOTTOM if _h else packaging.SUBTITLE_BOTTOM
    _zone_w = packaging.LANDSCAPE_SUBTITLE_WIDTH if _h else packaging.BAND_WIDTH
    if not _h and p.bottom < _bottom:
        out.append(warn('SUB.policy', f'字幕下边线离画面底边只有 {p.bottom}px，低于字幕规范的 '
                                       f'{_bottom}px'
                                       f'（规范：字幕区位于画面中下部，区宽 {_zone_w}、'
                                       f'高 {packaging.SUBTITLE_HEIGHT}）',
                        fix=f'SubtitlePolicy 的 bottom 设为 {_bottom}（720×1280 画幅的规范值）；'
                            '小画幅按高度等比缩：bottom = 400 × 画面高/1280'))
    if _h and abs(pz.bottom - _bottom) > .51:
        out.append(warn('SUB.policy', f'横版字幕下边线距底 {pz.bottom}px，规范是贴底单行窄条、'
                                       f'下边距 {_bottom}px（区高 {packaging.LANDSCAPE_SUBTITLE_HEIGHT}、'
                                       f'区宽 {_zone_w}）',
                        fix=f'把 SubtitlePolicy 的 bottom 改成 {_bottom}；横版不按竖版 400 的位置放'))
    _off = [s for s, bad in ((f'每行 {p.max_chars} 字（规范 {_max_chars}）',
                              p.max_chars > _max_chars),
                              (f'字号 {p.font_size}px（规范 {_font}）',
                               p.font_size > _font)) if bad]
    if _off:
        out.append(warn('SUB.policy', f'字幕{"、".join(_off)}，超出{_aspect}字幕规范',
                        fix=f'把 max_chars 改回 {_max_chars}、font_size 改回 {_font}'
                            f'（{_aspect}字幕规范值）；确需放大字号时先确认与画面文字不撞、'
                            f'且单行字数让行宽不超 {_zone_w}px'))
    _avail = _zone_w if _h else r.width - 2 * pz.side_margin
    if pz.max_chars * pz.font_size > _avail * 1.05:
        out.append(err('SUB.policy',
                       f'字幕每行最多 {pz.max_chars} 字、字号 {pz.font_size}px，一行最宽会超过'
                       f'{_aspect}字幕区可用宽度 {_avail}px，字幕会超出画面或被裁掉',
                       fix=f'把 max_chars（每行字数）改到 {int(_avail / pz.font_size)} 以内，'
                           f'或调小 font_size'))
    # 字幕同样受画幅安全边约束；竖版再受底部警示语预留区约束，横版字幕按图贴底单行。
    _s = r.width / (1080.0 if _aspect == '竖版' else 1920.0)
    _safe_side = (46 if _aspect == '竖版' else 48) * _s
    _band_h = r.height - packaging.zones(r.width, r.height).bottom_keep_top
    if not _h and pz.bottom < _band_h - .51:
        out.append(warn('SUB.policy',
                        f'字幕下边线离画面底只有 {pz.bottom}px，进入底部警示语预留区'
                        f'（至少留 {_band_h:.0f}px），会和后期贴的警示语叠在一起',
                        fix=f'把 SubtitlePolicy 的 bottom 调到 {int(_band_h)} 以上；'
                            f'竖版 720×1280 用 {packaging.SUBTITLE_BOTTOM} 即可'))
    _line_w = pz.max_chars * pz.font_size
    if _line_w:
        _left = (r.width - _line_w) / 2
        if _left < _safe_side - .51:
            out.append(warn('SUB.policy',
                            f'字幕按每行 {pz.max_chars} 字、字号 {pz.font_size}px 估算，'
                            f'最宽一行距左右边只有 {_left:.0f}px，低于安全边 {_safe_side:.0f}px',
                            fix=f'减少 max_chars 或调小 font_size，或增大 side_margin，'
                                f'让最宽一行仍留在左右 {_safe_side:.0f}px 安全边内'))
    if p.chunked_file:
        # 定块自动时序：行文本必须逐字来自口播原文（check 期就能验，不等 compile）
        _cf = Path(p.chunked_file)
        if not _cf.is_absolute():
            _cf = Path(project.meta.get('_data_dir', '')) / _cf
        if not _cf.exists():
            out.append(err('SUB.chunked', f'字幕分块文件 chunked_file 找不到：{_rel(_cf, _.get("repo_root"))}',
                           fix='确认路径；相对路径按画布文件所在目录解析'))
        else:
            try:
                import json as _json
                from ..asr.pinyin import norm as _norm
                _rows = _json.loads(_cf.read_text(encoding='utf-8'))
                smap = project.shot_map
                for _row in _rows:
                    _sid = str(_row.get('shot') or _row.get('seg') or '')
                    _sh = smap.get(_sid)
                    if _sh is None:
                        out.append(err('SUB.chunked', f'字幕分块文件里「{_row.get("text")}」这一行的镜头 '
                                                      f'{_sid!r} 不存在',
                                       fix=f'shot 改成已有的镜头 id：{sorted(smap)}'))
                    elif _norm(_row['text']) not in _norm(project.text_of(_sh)):
                        out.append(err('SUB.chunked', f'字幕分块文件里「{_row["text"]}」这一行不在镜头 '
                                                      f'{_sid} 的口播原文里，无法对上时间',
                                       fix='每行字幕必须逐字取自该镜头的口播原文（text）'))
            except Exception as e:  # noqa: BLE001
                out.append(err('SUB.chunked', f'字幕分块文件 chunked_file 读取失败：{e}',
                               fix='检查文件是不是合法的 JSON 列表，每行含 shot 和 text'))
    return out


# ── 内嵌字幕 × 后期字幕同屏（S2 实测；升格 check 硬门）──────
@guard('SUB.embedded', '口播画面自带字幕时自动关掉该镜头的后期字幕，避免双层字幕')
def check_embedded_subs(project: Project, *, data_path: Path | None = None,
                        **_) -> list[Finding]:
    """a-roll 检出内嵌字幕 × 后期字幕层仍开 → compile 已自动 subs=False（显式 subs=True 尊重传参）"""
    if data_path is None:
        return []                      # 非.cli 入口（单测等）没有画布文件路径，跳过
    # work 目录口径同 cli._work_dir：画布文件旁 .vk/<key>
    _stem = data_path.stem
    _key = project.job if _stem.lower() == project.job.lower() else _stem
    emb = data_path.resolve().parent / '.vk' / _key / 'embedded_subs.json'
    if not project.talk_shots():
        return []
    if not emb.exists():
        return []                      # 还没扫过就没有可判的记录，画面自带字幕检查由渲染前必检负责
    try:
        rep = json.loads(emb.read_text(encoding='utf-8'))
    except Exception as e:  # noqa: BLE001
        return [warn('SUB.embedded', f'画面自带字幕的检查记录损坏，读不出来（{e}），这项检查本次没做',
                     fix=f'删掉 {_rel(emb, _.get("repo_root"))} 后重跑 vk ocrscan')]
    if not rep.get('available'):
        return [warn('SUB.embedded',
                     '画面自带字幕检查未完成，文字识别组件不可用，不能当作没有双层字幕',
                     fix='修复 RapidOCR 组件后重跑 vk ocrscan；渲染入口不会跳过这项检查')]
    rows = rep.get('rows') or []
    if not rows:
        return []                      # 没有可扫的视频（空镜/图片/还没素材），无可判
    smap = project.shot_map
    out: list[Finding] = []
    for r in rows:
        sid = str(r.get('shot') or '')
        sh = smap.get(sid)
        if sh is None:
            out.append(warn('SUB.embedded',
                            f'画面自带字幕的检查记录里有镜头 {sid}，但画布里已经没有这个镜头，记录可能过期了',
                            fix='重跑 vk ocrscan 刷新检查记录'))
            continue
        if not r.get('hit'):
            continue
        ratio = float(r.get('ratio') or 0.0)
        # 口播镜的自带字幕会在编译时自动关掉后期字幕（编译提示会说），这里只报不该出现的组合
        if not (sh.kind == 'talk' and project.text_of(sh)) and sh.subs is not False:
            out.append(warn('SUB.embedded',
                            f'镜头 {sid} 的画面里识别到自带字幕（吻合度 {ratio:.0%}），但它不是口播镜头'
                            f'（kind={sh.kind}），后期字幕开关对它不起作用；检查记录或画布可能过期了',
                            fix=f'重跑 vk ocrscan 刷新；并核对镜头 {sid} 的 kind 是否写对'))
    return out


# ── 转场（默认硬切；xfade 白名单见 model.TRANSITIONS）──────────
@guard('TRANS.kind', '转场种类在白名单内 + 时长合理 + 不挂在末镜')
def check_transitions(project: Project, **_) -> list:
    """转场是掩蔽手段不是主角：种类只能从 TRANSITIONS 白名单取，时长 ≤ 半秒。

    末镜 transition_out 无处可转（compile 会静默丢弃，这里提前报出来）。"""
    out = []
    shots = project.shots
    fps = project.render.fps
    for i, sh in enumerate(shots):
        if not sh.transition_out:
            continue
        if sh.transition_out not in TRANSITIONS:      # model 构造期已拦，这里兜底（直改数据的场景）
            out.append(err('TRANS.kind', f'镜头 {sh.id} 的转场 transition_out={sh.transition_out!r} 不是支持的转场',
                           fix=f'可选：{sorted(TRANSITIONS)}'))
        t = sh.transition_frames or project.render.transition_frames
        if not (2 <= t <= fps // 2):
            out.append(err('TRANS.kind', f'镜头 {sh.id} 的转场时长 {t} 帧，不在 2–{fps // 2} 帧（半秒以内）范围',
                           fix=f'transition_frames 改成 2–{fps // 2}；快节奏带货片转场超过半秒会显得拖沓，'
                               f'要慢过渡请改成两个镜头各自的运镜'))
        if i + 1 >= len(shots):
            out.append(err('TRANS.kind', f'镜头 {sh.id} 是最后一个镜头，后面没有镜头可以转场，transition_out 不会生效',
                           fix='把转场写到倒数第二个镜头上，或删掉'))
    return out


@guard('EDIT.trim_edges', 'trim_edges 只对有 H3 原声台词的段生效')
def check_trim_edges(project: Project, **_) -> list[Finding]:
    """trim_edges 只对有 H3 原声台词的段生效；首/末镜没有时提示该段原长保留"""
    ed = project.edit
    if not ed.trim_edges:
        return []
    tl = project.timeline_shots()
    if not tl:
        return []

    def _spoken(sh: Shot) -> bool:
        return sh.kind == 'talk' and project.audio_from_h3(sh) and bool(sh.text.strip())

    out = []
    first, last = tl[0], tl[-1]
    if not _spoken(first):
        # 首尾裁剪逐段按各自的首末字生效；首镜没有原声台词只是这一段保持原长，其余有台词的段照剪。
        out.append(info(
            'EDIT.trim_edges',
            f'第一个镜头 {first.id} 没有视频模型原声台词（kind={first.kind}，'
            f'voice={project.voice_mode(first)}）→ 这一段不做首尾裁剪，按素材原长保留；'
            f'其余有原声台词的镜头照常剪掉首尾静音',
            source=''))
    if ed.tail_policy == 'silence' and not _spoken(last):
        # 没有模型自己说出来的末字，片尾就无从按字收边：默认什么都不做（素材原长保留），
        # 只留一条说明，不拦提交。常见于末镜是 tts 旁白 / 空镜的片子。
        out.append(info(
            'EDIT.trim_edges',
            f'最后一个镜头 {last.id} 没有视频模型原声台词（kind={last.kind}，'
            f'voice={project.voice_mode(last)}）→ 片尾裁剪（tail_policy="silence"）在本片不生效，'
            f'片尾按素材原长保留',
            source=''))
    return out


@guard('GEN.audioref', 'audio_ref 音频参考口径：互斥/文件存在/窗口对齐')
def check_audio_ref(project: Project, **_) -> list[Finding]:
    """audio_ref 音频参考口径：互斥/文件存在/窗口对齐"""
    out: list = []
    for s in project.shots:
        ar = s.audio_ref or project.gen.audio_ref
        if ar is None or s.source or s.kind == 'blank':
            continue                      # 不生成的段无音频参考；Shot 级互斥/blank 校验在 model 层
        if project.voice_mode(s) == 'tts_ref':
            out.append(err('GEN.audioref',
                           f'镜头 {s.id} 同时设置了音频参考（audio_ref）和配音参考（tts_ref），两者互斥，只能选一个',
                           fix='tts_ref 镜头的声音就是配音合成的，不能再挂歌曲片段；'
                               '唱歌的镜头把 voice 改成 native（或 silent）',
                           source='画布版 --audio-ref 契约'))
        if not str(ar.asset).startswith(('http://', 'https://')):
            if _.get('repo_root') is None:
                out.append(info('GEN.audioref',
                                f'镜头 {s.id} 的音频参考 {ar.asset}：没有提供仓库根目录，本次不检查文件是否存在'))
            else:
                cands = asset_candidates(str(ar.asset), repo_root=_.get('repo_root'),
                                         assets_root=project.assets_root,
                                         data_dir=project.meta.get('_data_dir', ''))
                if not any(c.exists() for c in cands):
                    out.append(err('GEN.audioref',
                                   f'镜头 {s.id} 的音频参考（audio_ref）找不到文件：{ar.asset}，提交生成会失败',
                                   fix='确认路径，已查找过：'
                                       + ' / '.join(_rel(c, _.get('repo_root')) for c in cands)
                                       + '；也可以直接写网址（生成时自动下载并截取）',
                                   source='画布版 --audio-ref 契约'))
        if ar.start is not None and ar.end is not None:
            win = float(ar.end) - float(ar.start)
            order = shot_order_seconds(project, s)
            if abs(win - float(order)) > 0.6:
                out.append(warn('GEN.audioref',
                                f'镜头 {s.id} 的音频参考截取的切片窗口 {win:.1f} 秒，和这个镜头的生成时长 '
                                f'{float(order):.1f} 秒相差 {abs(win - float(order)):.1f} 秒（超过 0.6 秒）；'
                                f'短了模型会硬拉或提前唱完，长了会切掉半句',
                                fix='调整 audio_ref 的 start/end，让长度接近镜头生成时长，'
                                    '并把起止点放在两句歌词之间的空隙',
                                source='hybrid 批次 SEC 漂移同根（261010 实锤）'))
        vr = [c.key for c in project.cast
              if getattr(c, 'voice_ref', '') and any(
                  sub.cast is not None and sub.cast.key == c.key
                  for sub in shot_subjects_safe(project, s))]
        if vr:
            vr_txt = ','.join(vr)
            out.append(warn('GEN.audioref',
                            f'镜头 {s.id} 里的角色 {vr_txt} 设置了音色参考（Cast.voice_ref），但这个镜头有音频参考'
                            f'（audio_ref），音色参考会被忽略，声音以歌曲本身为准',
                            fix='二选一：删掉这些角色的 voice_ref，或删掉本镜头的 audio_ref',
                            source='画布版 --audio-ref 契约'))
    return out


@guard('GEN.videoref', 'video_refs 参考视频口径：时长窗口/总时长/文件存在/音轨归属')
def check_video_ref(project: Project, **_) -> list[Finding]:
    """参考视频口径（官方 Ref2VA 限制 + 引擎硬约束，见 docs/video-reference.md）

    官方：≤3 段 / 每段 2-15s / 总 ≤15s / 宽高 [256,5760] 且长宽比 [0.4,2.5] /
    单文件 ≤50MB。引擎额外硬约束：宽高必须是 32 的倍数（否则 500 shape 错误）。
    归一化在 videoref.materialize；这里只做「不跑模型就能看到的早报」。
    """
    from ..gen.videoref import VIDEO_REF_MAX_S, VIDEO_REF_MIN_S, resolve_asset
    from ..model import VIDEO_REF_MAX, VIDEO_REF_TOTAL_S, VideoRef
    out: list = []
    root = _.get('repo_root')
    for s in project.shots:
        vrefs = [v if isinstance(v, VideoRef) else VideoRef(asset=str(v))
                 for v in (s.video_refs or ())]
        if not vrefs or s.source or s.kind == 'blank':
            continue
        if len(vrefs) > VIDEO_REF_MAX:
            out.append(err('GEN.videoref',
                           f'镜头 {s.id} 挂了 {len(vrefs)} 段参考视频，视频模型最多只接受 {VIDEO_REF_MAX} 段',
                           fix=f'减少参考视频，或拆成多个镜头（每个镜头最多 {VIDEO_REF_MAX} 段、总长不超过 '
                               f'{VIDEO_REF_TOTAL_S:g} 秒）',
                           source='官方 H3 Ref2VA 输入限制（vk doc video-reference）'))
        total = 0.0
        for i, vr in enumerate(vrefs, 1):
            if vr.keep_audio and (s.audio_ref or project.gen.audio_ref
                                  or project.voice_mode(s) == 'tts_ref'):
                out.append(err('GEN.videoref',
                               f'镜头 {s.id} 的第 {i} 段参考视频保留了原声（keep_audio=True），'
                               f'但这个镜头还有音频参考或配音参考（audio_ref / tts_ref），两套音轨会互抢',
                               fix='二选一：设 keep_audio=False，用镜头自己的声音；'
                                   '或删掉 audio_ref / tts_ref，把 voice 改成 native 或 silent，让参考视频的原声作唯一音源',
                               source='画布版 --video-ref 契约'))
            if str(vr.asset).startswith(('http://', 'https://')):
                out.append(info('GEN.videoref',
                                f'镜头 {s.id} 的第 {i} 段参考视频是网址（{str(vr.asset)[:60]}…），'
                                f'时长和尺寸在提交生成时下载后再检查'))
                continue
            if root is None:
                out.append(info('GEN.videoref',
                                f'镜头 {s.id} 的第 {i} 段参考视频：没有提供仓库根目录，本次不检查文件和时长'))
                continue
            try:
                src = resolve_asset(str(vr.asset), repo_root=root,
                                    dest_dir=Path(root) / 'runtime' / 'videoref')
            except Exception as e:                             # noqa: BLE001
                why = str(e).replace(f'{Path(root).resolve()}/', '').replace(f'{root}/', '')
                out.append(err('GEN.videoref', f'镜头 {s.id} 的第 {i} 段参考视频用不了：{why}',
                               fix='确认路径（相对仓库根）；远程素材直接写网址',
                               source='vk doc video-reference'))
                continue
            try:
                mi = probe(src)
            except Exception as e:                             # noqa: BLE001
                out.append(err('GEN.videoref', f'镜头 {s.id} 的第 {i} 段参考视频读不出来（{e}），文件可能损坏或格式不支持',
                               fix='换一个能正常播放的 mp4 文件',
                               source='vk doc video-reference'))
                continue
            dur = float(mi.duration or 0.0)
            start, end = vr.window()
            end = dur if end is None else min(end, dur)
            end = min(end, start + VIDEO_REF_MAX_S)
            span = max(0.0, end - start)
            total += span
            if span + 1e-6 < VIDEO_REF_MIN_S:
                out.append(err('GEN.videoref',
                               f'镜头 {s.id} 的第 {i} 段参考视频截取后只有 {span:.1f} 秒，'
                               f'视频模型要求每段至少 {VIDEO_REF_MIN_S:g} 秒，提交会被拒绝',
                               fix=f'把截取范围放大到 {VIDEO_REF_MIN_S:g} 秒以上（VideoRef(start=…, end=…)），'
                                   f'或换一段更长的素材',
                               source='引擎实测：1.08s 被拒（duration must be in [2, 15] seconds）'))
            if mi.width and mi.height:
                ar = mi.width / mi.height
                if not (0.4 - 1e-6 <= ar <= 2.5 + 1e-6):
                    out.append(err('GEN.videoref',
                                   f'镜头 {s.id} 的第 {i} 段参考视频宽高比 {ar:.2f}，超出视频模型支持的 0.4–2.5 范围',
                                   fix='先用 vk fetch 裁成接近成片画幅的比例再挂上',
                                   source='vk doc video-reference'))
                elif mi.width % 32 or mi.height % 32:
                    out.append(info('GEN.videoref',
                                    f'镜头 {s.id} 的第 {i} 段参考视频尺寸 {mi.width}×{mi.height} '
                                    f'不是 32 的倍数，提交时会自动调整到最近的 32 的倍数，无需操作'))
        if total > VIDEO_REF_TOTAL_S + 0.05:
            out.append(err('GEN.videoref',
                           f'镜头 {s.id} 的参考视频加起来 {total:.1f} 秒，超过视频模型上限 '
                           f'{VIDEO_REF_TOTAL_S:g} 秒，提交会被拒绝',
                           fix=f'缩短各段的截取范围（每段 {VIDEO_REF_MIN_S:g}–{VIDEO_REF_MAX_S:g} 秒，'
                               f'总和不超过 {VIDEO_REF_TOTAL_S:g} 秒）',
                           source='官方 H3 Ref2VA 输入限制'))
    return out


def shot_subjects_safe(project, shot):
    """shot_subjects 的防御性包装（缺图/缺 cast 时不炸 guard）。"""
    try:
        from ..gen.prompts import shot_subjects
        return shot_subjects(project, shot)
    except Exception:                                 # noqa: BLE001
        return []


STATIC_GUARDS = [check_text_chars, check_text_length, check_anchor_words, check_fx_kinds,
                 check_fx_layers, check_taglabel_text, check_drama_packaging, check_assets, check_prompts,
                 check_gen_refs, check_subtitle_policy, check_transitions, check_gen_cps,
                 check_trim_edges, check_legacy_tl, check_audio_ref, check_video_ref]

__all__ = ['STATIC_GUARDS']


# ── 配音模式（实证）────────────────────────────
@guard('VOICE.mix', '声音来源配置自洽')
def check_voice_mix(project: Project, **_) -> list[Finding]:
    """适用范围：A-roll tts_ref + B-roll silent 混合的配音模式。"""
    out = []
    # 旧名兼容：voice='tts' 已改名为 tts_broll（voice_mode() 归一，旧画布仍能编能渲，这里引导改名）
    _old = [sh.id for sh in project.shots if sh.voice == 'tts']
    if _old:
        out.append(warn('VOICE.mix',
                        f'镜头 {"、".join(_old)} 的声音来源写的是旧名 tts，现在叫 tts_broll —— '
                        f'原名看不出旁白是盖在 B-roll/空镜上；不改也能照常出片',
                        fix="把这几段的 voice 改写成 'tts_broll'（新工单不要再用旧名）"))
    dist = project.mixed_voice()
    if len(dist) > 1:
        _vm = {'native': '视频模型原声', 'tts_broll': '配音合成',
               'tts_ref': '配音参考', 'silent': '静音'}
        out.append(info('VOICE.mix', '本片混用多种声音来源：' + '、'.join(
            f'{_vm.get(k, k)} {len(v)} 个镜头' for k, v in sorted(dist.items()))))
    for sh in project.shots:
        mode = project.voice_mode(sh)
        if mode != 'tts_ref':
            continue
        if sh.source:
            continue                      # 已有视频不再下单
        out.append(info('VOICE.mix',
                        f'镜头 {sh.id} 用配音参考（tts_ref），生成时长自动跟随配音实测长度并留收尾余量；'
                        f'不按预算截断或加速配音；计划窗口和实测窗口均须满足 4–15 秒范围，不自动补长短镜头',
                        source='J088.3'))
    return out


@guard('AUDIO.source', '直引素材的原声取舍在渲染前说清楚')
def check_source_audio(project: Project, **_) -> list[Finding]:
    """直引外部素材默认带原声；哪些镜会出声、哪些被主动静音，提交前就列出来。"""
    silent = [sh for sh in project.shots
              if project.voice_mode(sh) == 'silent' and external_source(project, sh)]
    keep = [sh.id for sh in silent if not source_audio_reason(project, sh)]
    out = []
    if keep:
        out.append(info('AUDIO.source',
                        f'镜头 {"、".join(keep)} 直引外部素材，成片会保留它们自带的原声'
                        f'（同期声 {project.audio.source_audio_dbfs:g} dBFS）；'
                        f'不想要写 Shot.mute=True，全片都不要写 AudioPlan(keep_source_audio=False)'))
    for sh in silent:
        why = source_audio_reason(project, sh)
        if why:
            out.append(info('AUDIO.source', f'镜头 {sh.id} 的素材原声不进成片：{why}'))
    return out


@guard('BROLL.sequential', '静音 B-roll 不单独占主时间轴打断口播')
def check_broll_sequential(project: Project, **_) -> list[Finding]:
    """静音 B-roll 顺序占时间轴 = 打断口播"""
    out = []
    if not any(s.kind == 'talk' and project.audio_from_h3(s) for s in project.shots):
        return out
    for sh in project.shots:
        if sh.kind != 'broll' or project.voice_mode(sh) != 'silent':
            continue
        if any(fx.data.get('shot') == sh.id for fx in project.fx):
            continue      # 叠加窗：被 Fx 引用，compile 会把它移出主时间轴
        out.append(warn('BROLL.sequential',
                        f'镜头 {sh.id} 是静音 B-roll，却单独占了一段主时间轴；放在口播中间会变成一段'
                        f'画面切走、人声中断的空档',
                        fix=("改成叠在口播上的插片：Fx(id=…, kind='broll', start=shot_at('要盖住的口播镜头', "
                             "'start'), duration=Seconds(1.5), data={'shot': '%s'})；"
                             "确实想留一段无声停顿可以不改" % sh.id),
                        source='J092'))
    return out


def _design_axis(project: Project) -> tuple[dict[str, tuple[float, float]], float]:
    """主时间轴设计秒（逐段下单时长）与总长 —— FX.text_overlap / FX.broll_window
    共用。主轨范围由 Project.timeline_shots 决定，返回 (spans, total)。"""
    axis = project.timeline_shots()
    spans: dict[str, tuple[float, float]] = {}
    t = 0.0
    for sh in axis:
        d = shot_order_seconds(project, sh)
        spans[sh.id] = (t, t + d)
        t += d
    return spans, t


def _anchor_design_pos(a, spans: dict[str, tuple[float, float]], smap, total: float) -> float:
    """锚点 → 设计秒（估算口径，零生成成本）：shot_at 按段设计时长、
    word 锚按词在段文本里的字占比位置估算、cut_at 按机位字数占比。
    未知段/未知锚 → 0.0。结果钳到 [0, total]。"""
    sp = spans.get(getattr(a, 'shot', ''))
    if sp is None:
        return 0.0
    s0, s1 = sp
    if isinstance(a, ShotAnchor):
        base = s1 if a.edge == 'end' else s0
    elif isinstance(a, WordAnchor):
        sh = smap.get(a.shot)
        text = ''.join(c.text for c in sh.cuts) if sh is not None else ''
        idx = -1
        if text:
            for _ in range(a.occurrence):
                idx = text.find(a.word, idx + 1)
                if idx < 0:
                    break
        frac = ((idx + len(a.word)) / len(text)) if (idx >= 0 and text) else 0.5
        base = s0 + frac * (s1 - s0)
    elif isinstance(a, CutAnchor):
        sh = smap.get(a.shot)
        cuts = list(sh.cuts) if sh is not None else []
        tot = sum(len(c.text) for c in cuts)
        acc = sum(len(c.text) for c in cuts[:a.cut])
        if a.edge == 'end' and a.cut < len(cuts):
            acc += len(cuts[a.cut].text)
        base = s0 + ((acc / tot) if tot else 0.5) * (s1 - s0)
    else:
        base = s0
    return max(0.0, min(total, base + float(getattr(a, 'offset', 0.0) or 0.0)))


@guard('FX.broll_window', 'B-roll 插片要盖住的时长不超过插片本身的长度')
def check_broll_window(project: Project, *, data_path: Path | None = None, **_) -> list[Finding]:
    """broll 叠加意图窗 vs 素材实测/下单：窗比素材长 = 渲不出帧数"""
    if data_path is None:
        return []                      # 单测等无画布文件入口；compile 期兜底
    # work 目录口径同 cli._work_dir：画布文件旁 .vk/<key>
    _stem = data_path.stem
    _key = project.job if _stem.lower() == project.job.lower() else _stem
    vault = data_path.resolve().parent / '.vk' / _key / 'vault' / 'shots'
    smap = project.shot_map
    spans, total = _design_axis(project)

    def _take_dur(shot_id: str) -> float | None:
        slot = vault / shot_id / 'slot.json'
        if not slot.exists():
            return None
        try:
            active = json.loads(slot.read_text(encoding='utf-8')).get('active')
            f = vault / shot_id / f'{active}.mp4'
            if active and f.exists():
                return probe(f).duration
        except Exception:              # noqa: BLE001 —— 探测失败当无 take，不拦 check
            return None
        return None

    out: list[Finding] = []
    for fx in project.fx:
        if fx.kind != 'broll' or not fx.data.get('shot'):
            continue
        sr = fx.data['shot']
        sh = smap.get(sr)
        if sh is None:
            continue                   # shot 引用缺失由 compile FX(broll shot) 报，不重复
        order = shot_order_seconds(project, sh)
        # 窗设计值：显式 duration；段尾窗（end 锚）= end 设计位 − start 设计位
        if fx.duration is not None:
            win_design = float(fx.duration)
        elif fx.end is not None:
            t0 = _anchor_design_pos(fx.start, spans, smap, total)
            t1 = _anchor_design_pos(fx.end, spans, smap, total)
            win_design = max(0.0, t1 - t0)
        else:
            win_design = None
        measured = _take_dur(sr)
        if measured is None:
            if win_design is not None and win_design >= order:
                out.append(err(
                    'FX.broll_window',
                    f'特效 {fx.id} 要用插片 {sr} 盖住 {win_design:.2f} 秒，不短于插片 {sr} 计划生成的 '
                    f'{order:.2f} 秒；插片实际长度只会比计划多 0–0.7 秒，渲染时很可能不够长'
                    f'（开头还可能提前对齐到切点，最多 {project.edit.broll_snap:g} 秒）',
                    fix=f'把叠加时长缩到 {order:.2f} 秒以内（start 往后挪或缩短 duration），'
                        f'或调大镜头 {sr} 的 duration_hint，让插片生成得更长',
                    source='261004-1133 批实锤（窗 5.00/5.29/6.58s vs 实测 '
                           '4.46/5.17/4.46s，全拖到 compile 才炸）'))
            continue
        # ② take 已在 vault = 实测实判
        if fx.duration is not None:
            if win_design > measured + 1.0 / 24:
                out.append(err(
                    'FX.broll_window',
                    f'特效 {fx.id} 要用插片 {sr} 盖住 {win_design:.2f} 秒，但插片 {sr} 生成出来只有 '
                    f'{measured:.2f} 秒，渲染时画面不够长',
                    fix=f'把 duration 缩到 {measured:.2f} 秒以内；或调大镜头 {sr} 的 duration_hint / cps '
                        f'后重新生成更长的插片',
                    source='vk-1123-8bd0 实锤（compile 才炸，白烧一遍口播重抽）'))
            continue
        # 段尾窗：运行窗 = 口播段实测 − start offset（同 compile e−s 预吸附口径）
        rw = None
        a, b = fx.start, fx.end
        if (isinstance(a, ShotAnchor) and isinstance(b, ShotAnchor)
                and a.shot == b.shot and a.edge == 'start' and b.edge == 'end'):
            talk_meas = _take_dur(a.shot)
            if talk_meas is not None:
                rw = talk_meas - float(a.offset)
        if rw is not None:
            if rw > measured + 1.0 / 24:
                out.append(err(
                    'FX.broll_window',
                    f'特效 {fx.id} 的插片要盖到口播镜头结尾，按生成结果实际需要 {rw:.2f} 秒'
                    f'（口播比计划长），但插片 {sr} 只有 {measured:.2f} 秒，渲染时画面不够长',
                    fix=f'把 start 的 offset 从 {float(a.offset):.2f} 秒调大，缩短叠加时长；'
                        f'或调大镜头 {sr} 的 duration_hint 后重新生成更长的插片',
                    source='261004-1133 批 P03 实锤（口播段实测拉长，窗 5.29s > '
                           'R2 实测 5.17s，compile 才炸）'))
            elif (project.edit.broll_snap > 0
                    and rw + project.edit.broll_snap > measured + 1.0 / 24):
                out.append(warn(
                    'FX.broll_window',
                    f'特效 {fx.id} 的插片按生成结果需要 {rw:.2f} 秒，插片 {sr} 有 {measured:.2f} 秒，'
                    f'余量不到 {project.edit.broll_snap:g} 秒；开头对齐到更早的切点时可能不够长',
                    fix=f'再缩短叠加时长（留出 {project.edit.broll_snap:g} 秒以上余量），'
                        f'或调大镜头 {sr} 的 duration_hint 后重新生成'))
        elif win_design is not None and win_design > measured + 1.0 / 24:
            out.append(warn(
                'FX.broll_window',
                f'特效 {fx.id} 的插片按计划要盖 {win_design:.2f} 秒，超过插片 {sr} 生成出来的 '
                f'{measured:.2f} 秒；实际要盖多久取决于口播镜头生成的长度，可能够也可能不够',
                fix=f'缩短叠加时长并留些余量，或重新生成更长的插片 {sr}',
                source='vk-1123-8bd0 实锤（设计级前瞻）'))
    return out


@guard('FX.text_overlap', '多个文字特效/字幕设计坐标重合（零成本前置拦截，同 compile 期 FX.overlap 判据）')
def check_fx_text_overlap(project: Project, **_) -> list[Finding]:
    """多个文字特效/字幕设计坐标重合（零成本前置拦截，同 compile 期 FX.overlap 判据）"""
    if not project.fx:
        return []
    W, H = project.render.width, project.render.height
    # 主时间轴设计秒（与 FX.broll_window 共用 _design_axis/_anchor_design_pos 口径）
    spans, total = _design_axis(project)
    if total <= 0:
        return []
    smap = project.shot_map

    def _resolve(a) -> float:
        """锚点 → 设计秒（估算口径，见 docstring）。"""
        return _anchor_design_pos(a, spans, smap, total)

    # 文本层条目：(id, 展示名, t0, t1, 盒列表, 是否文字件)
    items: list[tuple] = []
    for fx in project.fx:
        if getattr(fx, 'tsx', None):
            continue  # Custom JSX layout cannot be inferred from arbitrary data keys.
        if fx.end is not None:
            t0, t1 = _resolve(fx.start), _resolve(fx.end)
        elif fx.duration is not None:
            t0 = _resolve(fx.start)
            t1 = max(0.0, min(total, t0 + float(fx.duration)))
        else:
            continue
        if t1 < t0:
            t0, t1 = t1, t0
        if t1 - t0 <= 0:
            continue
        boxes = _fx_boxes(fx, W, H)
        if not boxes:
            continue
        items.append((fx.id, f'特效 {fx.id}', t0, t1, boxes,
                      ALIASES.get(fx.kind, fx.kind) not in _NONTXT_KINDS))
    # 字幕带（分块上界：整段窗 × max_chars 行宽）
    sp = subtitle_px(project)
    if sp.enabled and not sp.legacy_file:
        h = sp.font_size * 1.65 + 16
        w = min(W - 2 * sp.side_margin, sp.max_chars * sp.font_size)
        sb = ((W - w) / 2, H - sp.bottom - h, (W + w) / 2, H - sp.bottom)
        for sh in project.shots:
            if sh.id not in spans:
                continue
            if sh.kind != 'talk' or sh.subs is False:
                continue
            if not ''.join(c.text for c in sh.cuts):
                continue
            s0, s1 = spans[sh.id]
            if s1 > s0:
                items.append((f'sub:{sh.id}', f'镜头 {sh.id} 的字幕', s0, s1, [sb], True))
    out: list[Finding] = []
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            ia, ib = items[i], items[j]
            t0, t1 = max(ia[2], ib[2]), min(ia[3], ib[3])
            if t1 - t0 < 0.1:
                continue
            hit = None
            sev = False
            for ba in ia[4]:
                for bb in ib[4]:
                    r = _hit_boxes(ba, bb)
                    if r and (hit is None or r[0] > hit[0]):
                        hit = r
                    if r and ia[5] and ib[5] and _text_collision_severe(ba, bb):
                        sev = True
            if hit is None:
                continue
            lvl = err if (ia[5] and ib[5] and sev) else warn
            out.append(lvl('FX.text_overlap',
                           f'{ia[1]} 和 {ib[1]} 在约 {t0:.1f}–{t1:.1f} 秒同时出现，位置也重叠'
                           f'（约占较小一方的 {hit[0] / hit[3]:.0%}），文字会压在一起',
                           fix='把其中一个的 y（top 或坐标）挪开，上下至少留 12px；或错开两者出现的时间',
                           source='vk-2244-c883 banner×tiny 叠穿实锤（设计级左移拦截）'))
    return out


STATIC_GUARDS += [check_fx_text_overlap]


@guard('FX.bounds', '特效显式定位/尺寸让可见内容越出画幅，报告镜头与字段')
def check_fx_bounds(project: Project, **_) -> list[Finding]:
    """Design-time bounds check for effects whose geometry is known.

    The browser-measured ``FX.edge`` catches clipping only after compile and
    only when Chrome can render the scene.  A wrong ``top``/``width`` should
    fail at ``vk check`` time, before a render is submitted, and the report must
    say which shot and which data field to change.
    """
    if not project.fx:
        return []
    W, H = project.render.width, project.render.height
    out: list[Finding] = []
    for fx in project.fx:
        if getattr(fx, 'tsx', None):
            continue                        # custom TSX: geometry cannot be inferred statically
        try:
            boxes = _fx_boxes(fx, W, H)
        except Exception:
            continue                        # 组件几何不可解析时留给渲染期 FX.edge 实测
        if not boxes:
            continue
        for box in boxes:
            vertical, horizontal = outside(box, W, H)
            if vertical or horizontal:
                break
        else:
            continue
        fields = field_hint(fx.data, vertical=vertical, horizontal=horizontal)
        field_txt = ' / '.join(fields) if fields else 'data（定位/尺寸字段）'
        shot = anchor_shot(fx.start) or '?'
        l, t, r, b = box
        out.append(err(
            'FX.bounds',
            f'镜头 {shot} · 特效 {fx.id}（{fx.kind}）的字段 {field_txt} 让可见内容越出画面：'
            f'内容范围 {l:.0f},{t:.0f}–{r:.0f},{b:.0f}，画幅 {W}×{H}',
            fix=(f'改 {field_txt.split("=", 1)[0].strip()}（或缩小内容/换行），让整个内容盒落在 '
                 f'0,0–{W},{H} 内；若是故意做出血效果，请改成明确的全屏/背景层组件'),
            source='VK-6 越界定位：check 阶段硬错误，不再留到 compile 后只报建议'))
    return out


STATIC_GUARDS += [check_fx_bounds]


@guard('REF.tag', 'prompt 手写 <Subject N>/<Picture N> 引用在本段参考图表界内')
def check_ref_tags(project: Project, **_) -> list[Finding]:
    """prompt 手写 <Subject N>/<Picture N> 引用在本段参考图表界内"""
    from ..gen.prompts import (PromptError, build_prompt, shot_pictures,
                               shot_subjects)
    out = []
    for s in project.shots:
        if s.source:
            continue                      # 已有素材不再下单，prompt 不会进 H3
        if not s.refs and not s.first_frame and not s.last_frame:
            continue
        subjects = shot_subjects(project, s)
        try:
            text = build_prompt(project, s, strict=False)
        except PromptError:
            continue                      # 提示词本身装不出（PROMPT.traps 记），不重复报
        body = (text.split('detailed_description:', 1)[-1]
                if 'detailed_description:' in text else text)
        valid = {x.n for x in subjects}
        if subjects and 'appearance anchored by' in body.split('[Shot 1]', 1)[0]:
            out.append(err(
                'REF.tag',
                f'镜头 {s.id} 的提示词在 [Shot 1] 之前又定义了一遍人物外观（「appearance anchored by」），'
                f'和开头的主体声明重复，视频模型可能把同一个人当成两个人',
                fix='删掉自定义提示词函数（如 f_talk）里追加的人物外观定义；'
                    '人物身份和音色只在开头的主体声明里写一次，后面直接用标签',
                source='ref-en §5.3 / s5c 逐条核查'))
        for m in re.finditer(r'<Subject (\d+)>', body):
            n = int(m.group(1))
            if subjects and n not in valid:
                out.append(err(
                    'REF.tag',
                    f'镜头 {s.id} 的提示词里手写了 <Subject {n}>，但本镜头的主体编号只有 {sorted(valid)}'
                    f'（从 1 开始：场景是 1，角色按参考图顺序往后排），视频模型会把它当成没定义的标签',
                    fix='改用 {sub:角色key} / {sub:scene} 占位符，编号由工具自动算；或手写正确的编号',
                    source='s5c 实锤（0 基旧口径漂移）'))
        n_pics = len(shot_pictures(project, s))
        for m in re.finditer(r'<Picture (\d+)>', body):
            n = int(m.group(1))
            if n < 1 or n > n_pics:
                out.append(err(
                    'REF.tag',
                    f'镜头 {s.id} 的提示词里手写了 <Picture {n}>，但本镜头只有 {n_pics} 张参考图'
                    f'（编号从 1 开始），这张图不存在',
                    fix='改用 {pic:图片名} 占位符（图片名就是 refs 里冒号后面的名字），编号由工具自动算；'
                        '或手写 1–' + str(n_pics) + ' 之间的编号',
                    source='s5c 实锤'))
    return out


@guard('CAST.speaker', '机内切说话人注册与出镜一致（多说话人段）')
def check_cast_speakers(project: Project, **_) -> list[Finding]:
    """机内切说话人注册与出镜一致（多说话人段）"""
    out = []
    cast_map = project.cast_map
    for s in project.shots:
        for i, c in enumerate(s.cuts):
            if not c.speaker:
                continue
            m = cast_map.get(c.speaker)
            if m is None:
                out.append(err(
                    'CAST.speaker',
                    f'{s.id} 第 {i + 1} 个机内切的说话人 {c.speaker!r} 没有在角色表（Project.cast）里登记，'
                    f'生成时不知道这是谁',
                    fix=f'在 Project.cast 里加 Cast(key={c.speaker!r}, name=…, '
                        f'identity_block=…, look_ref=…)'))
                continue
            if (not c.vo and m.look_ref_list()
                    and not any(r in s.refs for r in m.look_ref_list())):
                out.append(err(
                    'CAST.speaker',
                    f'{s.id} 第 {i + 1} 个机内切由角色 {c.speaker}（{m.name}）说话，但他的参考图 '
                    f'{m.look_ref_list()} 一张都不在这个镜头的参考图（refs）里，画面里没有这个人却在说话',
                    fix=f'把 {m.look_ref_list()} 中任一张加进这个镜头的 refs；或把这句改成画外音、拆到别的镜头'
                        f'（画外音必须显式设 Cut(vo=True)，不由参考图有无决定）'))
    return out


@guard('VOICE.cast', '角色与音色配置完整（短剧）')
def check_voice_cast(project: Project, **_) -> list[Finding]:
    """identity_block 是保人物一致性的核心；缺了人物逐镜漂。"""
    out = []
    beats = project.all_beats()
    if not beats:
        return []
    speakers = {b.speaker for b in beats}
    if len(speakers) >= 2 and not project.cast:
        out.append(warn('VOICE.cast',
                        f'台词里有 {len(speakers)} 个说话人，但没有写角色表 cast=[Cast(...)]，'
                        f'人物长相会一个镜头一个样',
                        fix='为每个说话人写 Cast，填 identity_block（英文外观描述）或挂人设图 look_ref',
                        source='J142.2'))
    for c in project.cast:
        if not c.identity_block and not c.look_ref_list():
            out.append(warn('VOICE.cast',
                            f'角色 {c.key} 既没有外观描述（identity_block）也没有参考图，长相会一个镜头一个样',
                            fix='写 identity_block（英文外观描述，每个镜头的提示词都会带上），或挂人设图'
                                '（同一人多张图：look_ref 放主图，look_refs 放场景内的图）',
                            source='J142.2'))
    # 同音色演多角 = 观众分不清谁在说话
    by_voice: dict[str, list[str]] = {}
    for c in project.cast:
        if c.voice:
            by_voice.setdefault(c.voice, []).append(c.key)
    for v, ks in by_voice.items():
        if len(ks) > 1:
            out.append(warn('VOICE.cast', f'角色 {"、".join(ks)} 用的是同一个音色 {v}，观众会分不清谁在说话',
                            fix='给每个角色配不同的音色（火山预置音色足够多）'))
    return out


@guard('VOICE.cps', '台词近重复去重（同一句别写两遍）')
def check_voice_cps(project: Project, **_) -> list[Finding]:
    """同一句台词在两处近重复，生成时只会说一遍。"""
    out = []
    beats = project.all_beats()
    if not beats:
        return []
    for i, a in enumerate(beats):
        for b in beats[i + 1:i + 4]:
            x, y = _han(a.text), _han(b.text)
            if len(x) < 4 or len(y) < 4:
                continue
            short, long_ = (x, y) if len(x) <= len(y) else (y, x)
            if _lcs(short, long_) / len(short) >= 0.75:
                out.append(warn('VOICE.cps',
                                f'台词 {a.id} 和 {b.id} 几乎一样（「{x[:12]}」/「{y[:12]}」），'
                                f'生成时可能只说一遍',
                                fix='删掉其中一处，或换一种说法',
                                source='J142.2 近重复去重'))
    return out


@guard('FX.library', '特效都在公共库且可复用（无一次性私有件）')
def check_fx_library(project: Project, **kw) -> list:
    """特效都在公共库且可复用（无一次性私有件）"""
    out = []
    known = fx_kinds()
    smell = re.compile(r'(?:^|_)(?:j\d{2,}|ch\d+|s\d{2,})(?:_|$)', re.I)
    for fx in project.fx:
        if fx.kind not in known:
            continue                       # FX.kind 已报
        if smell.search(fx.kind):
            out.append(warn('FX.library',
                            f'特效 {fx.id} 的类型名 {fx.kind!r} 像是按工单号或镜头号命名的一次性特效，换个主题就没法复用',
                            fix='公共库特效按画面样式命名（例如「底部横幅」「弹出大字」），不按内容或工单命名'))
    return out


def _han(t: str) -> str:
    return re.sub(r'[^\u4e00-\u9fff]', '', t)


def _lcs(a: str, b: str) -> int:
    """最长公共子序列长度（抓「中间插字」式近重复）。"""
    prev = [0] * (len(b) + 1)
    for ca in a:
        cur = [0]
        for j, cb in enumerate(b):
            cur.append(prev[j] + 1 if ca == cb else max(cur[j], prev[j + 1]))
        prev = cur
    return prev[-1]


STATIC_GUARDS += [check_voice_mix, check_voice_cast, check_voice_cps,
                  check_fx_library, check_gen_duration, check_source_audio]


@guard('TEXT.cutoff', '台词以非终止标点收尾 → 必须显式标 cutoff 或补全句子')
def check_text_cutoff(project: Project, **_) -> list[Finding]:
    """台词以非终止标点收尾 → 必须显式标 cutoff 或补全句子"""
    out = []
    _NONTERM = '，、；：,;:·'
    for s in project.shots:
        if s.kind != 'talk':
            continue
        if s.cuts:
            for i, c in enumerate(s.cuts):
                t = c.text.strip()
                if not t or t[-1] not in _NONTERM:
                    continue
                nxt = s.cuts[i + 1] if i + 1 < len(s.cuts) else None
                same = (nxt is not None and
                        ((not c.speaker and not nxt.speaker) or
                         (c.speaker and c.speaker == nxt.speaker)))
                if c.cutoff:
                    continue              # 显式故意拖尾截断（被下一说话人打断/段尾有意说半句）
                if same:
                    continue              # 同一说话人跨切续说： 机内片段范式
                out.append(err(
                    'TEXT.cutoff',
                    f'{s.id} 第 {i + 1} 个机内切的台词以「{t[-1]}」结尾（「…{t[-8:]}」），句子没说完，'
                    f'视频模型可能把话说得不完整或乱接',
                    fix='把句子补完整，结尾改成。？！；如果是故意说半句（被下一个人打断、或有意留半句），'
                        '在这个 Cut 上写 cutoff=True',
                    source='ref-en §5.4 / base-en §4.4'))
        else:
            t = s.text.strip()
            if t and t[-1] in _NONTERM and not s.cutoff:
                out.append(err(
                    'TEXT.cutoff',
                    f'镜头 {s.id} 的台词以「{t[-1]}」结尾（「…{t[-8:]}」），句子没说完，'
                    f'视频模型可能把话说得不完整或乱接',
                    fix='把句子补完整，结尾改成。？！；如果是故意说半句，在这个镜头上写 cutoff=True',
                    source='ref-en §5.4 / base-en §4.4'))
    return out


_SS_SHOT_SYNCED = (
    (r'\bone\s+\w+(?:\s+\w+)?\s+(?:sigh|knock|tap|footstep|heartbeat|bell|clang|thud|ring)\b',
     '单发音（one …）'),
    (r'\ba\s+single\b', '单发音（a single …）'),
    (r'\bat\s+the\s+(?:very\s+)?end\b', '尾部定位（at the … end）'),
    (r'\bthen\s+the\b', '随后特定事件（then the …）'),
)


@guard('SOUNDSCAPE.shot_synced', 'soundscape 只载持续环境声，镜头同步单发音效疑似混入')
def check_soundscape_shot_synced(project: Project, **_) -> list[Finding]:
    """soundscape 只载持续环境声，镜头同步单发音效疑似混入"""
    out = []
    sources = []
    for s in project.shots:
        ss = getattr(s, 'soundscape', '')
        if ss:
            sources.append((f'镜头 {s.id} 的环境声描述（soundscape）', ss))
    book_ss = project.gen.prompts.soundscape
    if book_ss:
        sources.append(('全片通用的环境声描述（PromptBook.soundscape）', book_ss))
    for where, text in sources:
        for pat, label in _SS_SHOT_SYNCED:
            m = re.search(pat, text, re.IGNORECASE)
            if m:
                out.append(warn(
                    'SOUNDSCAPE.shot_synced',
                    f'{where}里像是写了要和画面动作对齐的单次音效（{label}：{m.group().strip()!r}），'
                    f'放在环境声里不会和动作对上',
                    fix='单次音效（梳头、关门、脚步、心跳等）写进对应机内切的 Cut.action；'
                        'soundscape 只写持续的环境声（room tone / crowd murmur / wind）',
                    source='ref-en §6'))
                break          # 每处只报第一条命中
    return out


@guard('DELIVER.filename', '成片文件名不超过 255 字节（标题过长会发布失败）')
def check_deliver_filename(project: Project, **_) -> list[Finding]:
    """发布成片文件名不超文件系统 255 字节上限（title 过长 = 发布 OSError 不写 manifest）"""
    from ..deliver import slug_of
    slug = slug_of(project)
    sb = len(slug.encode('utf-8'))
    n = 15 + sb + 4
    if n <= 255:
        return []
    return [err(
        'DELIVER.filename',
        f'成片文件名会有 {n} 字节，超过文件系统 255 字节的上限'
        f'（「V<日期>-<时间>-{slug[:30]}…{slug[-6:]}.mp4」）；渲染能完成，但发布会失败，'
        f'Studio 里的工单会一直停在「进行中」',
        fix=f'缩短 Project.title（文件名部分最多 236 字节，约 78 个汉字；现在是 {sb} 字节）；'
            f'也可以直接写一个短的 Project.slug 作为文件名',
        source='vk-1607-08e2 实锤（前端卡进行中）')]


STATIC_GUARDS += [check_text_cutoff, check_soundscape_shot_synced, check_ref_tags,
                  check_embedded_subs, check_deliver_filename, check_broll_window]


def _eff_len(s: str) -> float:
    """有效字数：与 TSX util.effLen 同口径（全宽 1.0 / 半宽 0.56）——两侧必须同步改。"""
    return sum(1.0 if re.match(r'[\u2e80-\u9fff\uff00-\uffef]', c) else 0.56 for c in s or '')


def _fx_item_text(it) -> str:
    """与 TSX util.itemText 同构（{title}/{text}/{v}/{cn}/{label}/{k,v}）。"""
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


def _model_emphhook(d, cw):
    rows = d.get('rows') or []
    strs = [_fx_item_text(r) for r in rows] if rows else \
           ([d['text']] if isinstance(d.get('text'), str) and d.get('text') else [])
    strs = [s for s in strs if s]
    if not strs:
        return []
    longest = max(1.0, max(_eff_len(s) for s in strs))
    if rows:   # 多行 = 组件逐式（W=768 基准）
        fs = max(60, min(108, math.floor(768 * 0.9 / (longest + 0.5))))
    else:      # 单行 = fit(108, text, 768*0.9, 60)
        fs = max(60, min(108, math.floor(768 * 0.9 / (max(1.0, _eff_len(d['text'])) + 0.5))))
    if isinstance(d.get('fontSize'), (int, float)) and d['fontSize'] > 0:
        fs = d['fontSize']
    ls = round(fs * 0.04)
    avail = cw - 32
    fix = ('手动换行：把长句拆成两句，在 rows=[{v:…}] 里多加一行（单行字号最小 60px，'
           '中文超过约 11 字就会出画面）；或缩短这一行')
    out = []
    for s in strs:
        wpx = _eff_len(s) * fs + max(0, len(s) - 1) * ls
        if wpx > avail:
            out.append((s, wpx, avail, '一行放不下，会超出画面左右边缘', fix))
    return out


def _model_goldencard(d, cw):
    lines = d.get('lines') or []
    strs = [it.get('text') or '' if isinstance(it, dict) else str(it) for it in lines]
    strs = [s for s in strs if s]
    if not strs:
        return []
    maxeff = max(1.0, max(_eff_len(s) for s in strs))
    fs = max(40, min(62, math.floor(768 * 0.86 / maxeff) - 6))
    ls = round(fs * 0.04)
    avail = cw - 80            # 容器 padding 0 40px
    fix = ('手动换行：把长句拆成两句，在 lines=[{text:…, c:…}] 里多加一行（单行字号最小 '
           '40px，中文超过约 16 字就会出画面）；或缩短这一行')
    out = []
    for s in strs:
        wpx = _eff_len(s) * fs + max(0, len(s) - 1) * ls
        if wpx > avail:
            out.append((s, wpx, avail, '一行放不下，会超出画面左右边缘', fix))
    return out


def _model_ephook(d, cw):
    lines = d.get('lines') or []
    if not lines:
        return []
    s = cw / 1080.0            # useVScale：1080 基准随画布宽等比
    avail = cw - 24
    fix = ('手动换行：把长句拆成两句，在 lines=[…] 里多加一个元素'
           '（每行约 11 个汉字）；不改的话超长行会被自动折成两行')
    out = []
    for it in lines:
        t = it if isinstance(it, str) else _fx_item_text(it)
        if not t:
            continue
        wpx = _eff_len(t) * 91 * s + 13 * s      # 宋体 1em + 描边 13px
        if wpx > avail:
            out.append((t, wpx, avail, '会被自动折成两行（不是手动换的行，断句位置不可控）', fix))
    return out


def _model_hook_title(d, cw):
    # HookTitle48（goldbevelhook/headline）：单行组件（无多行字段），超长 = 自动折 2 行
    avail = cw - 48
    out = []
    for fld, em, ls, fix in (
            ('text', 104, 8,
             '这个特效只能显示一行：把主标题缩短到约 6 个汉字以内（104px 金色大字），'
             '其余内容挪到 small；需要两行时改用 ephook（钩子卡）或 emphhook（大字）'),
            ('small', 26, 10, '缩短副标题 small（26px 小字，太长会被自动折行）')):
        t = d.get(fld)
        if not isinstance(t, str) or not t:
            continue
        wpx = _eff_len(t) * em + max(0, len(t) - 1) * ls
        if wpx > avail:
            out.append((t, wpx, avail, '会被自动折成两行（不是手动换的行，断句位置不可控）', fix))
    return out


def _model_epnext(d, cw):
    # epnext.tsx（改版）：只支持手动 \n 换行，每行单行 nowrap，无自动折行；
    # 字号 75 @1080 基准 × useVScale，letterSpacing 0。
    text = d.get('text')
    if not isinstance(text, str) or not text:
        return []
    s = cw / 1080.0
    fs = 75 * s
    avail = cw - 32
    fix = ('手动换行：在 text 里用 \\n 拆行（这个特效不会自动折行）；'
           '720 宽画面每行约 13 个汉字；或缩短这一行')
    out = []
    for line in (l.strip() for l in text.split('\n')):
        if not line:
            continue
        wpx = _eff_len(line) * fs
        if wpx > avail:
            out.append((line, wpx, avail,
                        '一行放不下，会超出画面左右边缘（这个特效只认手动 \\n 换行）', fix))
    return out


def _model_epaside(d, cw):
    # epaside.tsx：旁白小字单行 nowrap，字号 44 @1080 基准 × useVScale。
    text = d.get('text')
    if not isinstance(text, str) or not text:
        return []
    s = cw / 1080.0
    fs = 44 * s
    avail = cw - 32
    fix = ('旁白小字只显示一行：缩短文本（720 宽画面每行约 23 个汉字）；'
           '或拆成两条 epaside 特效分两次出现')
    wpx = _eff_len(text) * fs
    if wpx > avail:
        return [(text, wpx, avail, '一行放不下，会超出画面左右边缘', fix)]
    return []


def _model_epbanner(d, cw):
    # epbanner.tsx：定宽 890 黑半透明条内 nowrap，字号 51 @1080 基准 × useVScale，ls 5。
    text = d.get('text')
    if not isinstance(text, str) or not text:
        return []
    s = cw / 1080.0
    fs = 51 * s
    ls = 5 * s
    avail = 890 * s - 40 * s        # 条内留边
    fix = ('时空横幅只显示一行：缩短文本（720 宽画面每条约 15 个汉字）；'
           '或去掉中点分隔、拆短')
    wpx = _eff_len(text) * fs + max(0, len(text) - 1) * ls
    if wpx > avail:
        return [(text, wpx, avail, '一行放不下，会超出横幅条左右边缘', fix)]
    return []


def _model_watermark(d, cw):
    # j048/Hud48.tsx AiBanner48：底部 AI 标识 22px 定字号单行居中，ls 4（无 useVScale）。
    text = d.get('ai_banner')
    if not isinstance(text, str) or not text:
        return []
    fs = 22
    ls = 4
    avail = cw - 40
    fix = ('缩短 AI 标识（22px 固定字号，720 宽画面每行约 26 个汉字）；'
           '一般写「本视频由 AI 生成」这样的短句')
    wpx = _eff_len(text) * fs + max(0, len(text) - 1) * ls
    if wpx > avail:
        return [(text, wpx, avail, 'AI 标识一行放不下，会超出画面左右边缘', fix)]
    return []


def _model_autofit_word(base: int, frac: float, floor: int):
    """扩库花字四件的共用宽度模型工厂（公式逐式镜像组件）"""
    def _m(d, cw):
        text = d.get('text')
        if not isinstance(text, str) or not text:
            return []
        n = max(1, len(text))
        size = d.get('size')
        cap = size if isinstance(size, int) and size > 0 else base
        fs = max(floor, min(cap, math.floor(1080 * frac / n)))
        ls = round(fs * 0.04)
        # 组件几何在 1080 基准空间（再×s 缩到画布）→ 可用宽同比例换算
        avail = 1080 - 32
        wpx = _eff_len(text) * fs + max(0, len(text) - 1) * ls
        if wpx > avail:
            return [(text, wpx, avail, '一行放不下，会超出画面左右边缘',
                     f'缩短这一行（字号最小 {floor}px，超过约 '
                     f'{int(avail / floor)} 个汉字就会出画面）；或拆成两条花字特效分两次出现'
                     f'（花字最好不超过 10 个字）')]
        return []
    return _m


def _model_barwipe(d, cw):
    # barwipe.tsx：标题单行 nowrap，字号 = max(44, min(size or 84, 1080*0.78/n))；sub = 主字 34%
    out = []
    text = d.get('text')
    if isinstance(text, str) and text:
        n = max(1, len(text))
        size = d.get('size')
        cap = size if isinstance(size, int) and size > 0 else 84
        fs = max(44, min(cap, math.floor(1080 * 0.78 / n)))
        ls = round(fs * 0.05)
        avail = 1080 - 32
        wpx = _eff_len(text) * fs + max(0, len(text) - 1) * ls
        if wpx > avail:
            out.append((text, wpx, avail, '一行放不下，会超出色块条左右边缘',
                        '缩短标题（字号最小 44px，约 23 个汉字以内）；或把补充信息挪到副标题 sub'))
    sub = d.get('sub')
    if isinstance(sub, str) and sub:
        # 副标字号 = 主字×0.34（主字取设计上限估），带大字距 0.12em
        fs_sub = round(84 * 0.34)
        ls_sub = round(84 * 0.12)
        avail = 1080 - 32
        wpx = _eff_len(sub) * fs_sub + max(0, len(sub) - 1) * ls_sub
        if wpx > avail:
            out.append((sub, wpx, avail, '副标题一行放不下，会溢出',
                        '缩短副标题（字距较大，约 19 个汉字以内）'))
    return out


def _model_hardad_topcard(d, cw):
    out = []
    for row in d.get('rows') or []:
        if not isinstance(row, dict):
            continue
        h = row.get('h')
        if not isinstance(h, (int, float)) or h <= 0:
            continue
        t = _fx_item_text(row)
        if not t:
            continue
        if row.get('kind') == 'bar':
            # bar：字号 = h*0.55，左右内边距 26*2，emph 强调块另加 11*2
            fs = h * 0.55
            wpx = _eff_len(t) * fs + 52 + (22 if row.get('emph') else 0)
            if wpx > 1080 - 32:
                out.append((t, wpx, 1080 - 32, 'bar 行一行放不下，会超出画面左右边缘',
                            f'缩短 bar 行文字（行高 {h:g}px → 字号 {fs:g}px，可用约 '
                            f'{int((1080 - 32 - 52) / fs)} 个汉字）；或拆成两条 bar 行'))
        elif row.get('kind') == 'text':
            fs = h * 0.62
            wpx = _eff_len(t) * fs
            if wpx > 1080 - 32:
                out.append((t, wpx, 1080 - 32, 'text 行一行放不下，会超出画面左右边缘',
                            f'缩短 text 行文字（行高 {h:g}px → 字号 {fs:g}px）'))
        elif row.get('kind') == 'chips':
            # chips：单行 flex 不折行；chip = 文字 + 横边距 18*2，chip 间距 13.5
            fs = h * 0.52
            total, txts = 0.0, []
            for c in row.get('items') or []:
                ct = _fx_item_text(c)
                if not ct:
                    continue
                txts.append(ct)
                total += _eff_len(ct) * fs + 36
            total += max(0, len(txts) - 1) * 13.5
            if total > 1080 - 48:
                out.append(('·'.join(txts), total, 1080 - 48, 'chips 行的标签排成一行放不下，会溢出',
                            '减少标签数量或缩短文字（每个标签除文字外还要占约 50px 边距和间距）'))
    return out


def _model_hardad_banner(d, cw):
    out = []
    rows = d.get('rows') or []
    for i, (fs, ls) in enumerate(((32, 1.5), (26, 0.0))):
        if i >= len(rows):
            continue
        t = _fx_item_text(rows[i])
        if not t:
            continue
        wpx = _eff_len(t) * fs + max(0, len(t) - 1) * ls
        avail = 1080 - 32 - 48  # 面板左右内边距 24*2
        if wpx > avail:
            out.append((t, wpx, avail, f'横幅第 {i + 1} 行一行放不下，会溢出',
                        f'缩短 banner 第{i + 1}行（字号 {fs}px，含面板边距可用约 {int(avail / fs)} 个汉字）'))
    return out


def _model_hardad_rushpop(d, cw):
    t = d.get('t')
    if not isinstance(t, str) or not t:
        return []
    fs = 56
    wpx = _eff_len(t) * fs
    # 三固定位 left 18%/55%/32%（左缘起），最窄 = 55% 位 → 可用 45% 画幅
    avail = int(1080 * 0.45)
    if wpx > avail:
        return [(t, wpx, avail, '弹出文字一行放不下，会溢出',
                 f'缩短弹出文字（字号 {fs}px，55% 位最窄可用约 {int(avail / fs)} 个汉字）')]
    return []


def _model_hardad_tinysub(d, cw):
    t = d.get('text')
    if not isinstance(t, str) or not t:
        return []
    fs = d.get('size')
    fs = fs if isinstance(fs, (int, float)) and fs > 0 else 24
    if d.get('align') == 'right':
        right = d.get('right')
        right = right if isinstance(right, (int, float)) and right >= 0 else 90
        avail = 1080 - right - 32
    else:
        avail = 1080 - 32
    wpx = _eff_len(t) * fs
    if wpx > avail:
        return [(t, wpx, avail, '小字一行放不下，会溢出',
                 f'缩短小字（字号 {fs:g}px），或拆成两条特效分两次出现')]
    return []


def _model_hardad_timecard(d, cw):
    t = d.get('t')
    if not isinstance(t, str) or not t:
        return []
    x = d.get('x')
    x = x if isinstance(x, (int, float)) else 660
    fs = d.get('size')
    fs = fs if isinstance(fs, (int, float)) and fs > 0 else 84
    avail = 2 * min(x, 1080 - x)  # 居中卡面，两侧各 x/剩余
    wpx = _eff_len(t) * fs
    if wpx > avail:
        return [(t, wpx, avail, '卡面文字一行放不下，会溢出',
                 f'缩短卡面文字（字号 {fs:g}px，卡面中心 x={x:g} 两侧可用约 {int(avail / fs)} 个汉字）')]
    return []


def _model_hardad_topclaim(d, cw):
    out = []
    for field, key, default in (('l1', 'size1', 84), ('l2', 'size2', 104)):
        t = d.get(field)
        if not isinstance(t, str) or not t:
            continue
        size = d.get(key)
        fs = size if isinstance(size, (int, float)) and size > 0 else default
        wpx = _eff_len(t) * fs
        if wpx > 1080 - 32:
            out.append((t, wpx, 1080 - 32, f'{field} 一行放不下，会溢出',
                        f'缩短 {field}（字号 {fs:g}px，可用约 {int((1080 - 32) / fs)} 个汉字）'))
    return out


def _model_hardad_nameplate(d, cw):
    t = d.get('t')
    if not isinstance(t, str) or not t:
        return []
    fs = d.get('size')
    fs = fs if isinstance(fs, (int, float)) and fs > 0 else 75
    wpx = _eff_len(t) * fs + 180  # 名牌左右内边距 90*2
    if wpx > 1080 - 32:
        return [(t, wpx, 1080 - 32, '名牌一行放不下（含左右各 90px 边距），会溢出',
                 f'缩短名牌文字（字号 {fs:g}px，文字本体可用约 {int((1080 - 32 - 180) / fs)} 个汉字）')]
    return []


def _model_hardad_yellowsun(d, cw):
    t = d.get('t')
    if not isinstance(t, str) or not t:
        return []
    fs = d.get('size')
    fs = fs if isinstance(fs, (int, float)) and fs > 0 else 72
    wpx = _eff_len(t) * fs
    if wpx > 1080 - 32:
        return [(t, wpx, 1080 - 32, '黄字一行放不下，会溢出',
                 f'缩短黄字（字号 {fs:g}px），或拆成两条特效逐句出现')]
    return []


def _model_hardad_prodbanner(d, cw):
    out = []
    for field, key, default in (('l1', 'size1', 71), ('l2', 'size2', 59)):
        t = d.get(field)
        if not isinstance(t, str) or not t:
            continue
        size = d.get(key)
        fs = size if isinstance(size, (int, float)) and size > 0 else default
        wpx = _eff_len(t) * fs
        if wpx > 1080 - 32:
            out.append((t, wpx, 1080 - 32, f'{field} 一行放不下，会溢出',
                        f'缩短 {field}（字号 {fs:g}px，可用约 {int((1080 - 32) / fs)} 个汉字）；'
                        '品名过长时降 size1/size2'))
    return out


def _model_hardad_jtext(d, cw):
    out = []
    st = d.get('st') or 'center'
    size = d.get('size')
    size = size if isinstance(size, (int, float)) and size > 0 else None
    if st == 'topband':
        l1, l2 = d.get('l1'), d.get('l2')
        if not (l1 or l2) and isinstance(d.get('text'), str) and d.get('text'):
            parts = d['text'].split(None, 1)
            l1 = l1 or parts[0]
            l2 = l2 or (parts[1] if len(parts) > 1 else '')
        fs = 66
        total = _eff_len(l1 or '') * fs + _eff_len(l2 or '') * fs + 10
        avail = 1080 - 16  # 通栏 inset 8*2
        if total > avail:
            out.append((f'{l1} {l2}', total, avail, 'topband 两段文字并排放不下，会溢出',
                        '缩短 topband 的 l1 / l2（各 66px 字号）'))
    elif st in ('center', 'banner'):
        t = d.get('text')
        if isinstance(t, str) and t:
            fs = size or 66
            wpx = _eff_len(t) * fs
            if wpx > 1080 - 32:
                out.append((t, wpx, 1080 - 32, '大字一行放不下，会溢出',
                            f'缩短大字（字号 {fs:g}px，可用约 {int((1080 - 32) / fs)} 个汉字）'))
    elif st == 'nametag':
        t = d.get('text')
        if isinstance(t, str) and t:
            m = re.match(r'^(\d+岁)\s*(.*)$', t)
            if m and m.group(2):
                # 年龄变体：「N岁」蓝渐变牌 + 青胶囊身份条（380 设计宽）
                fs, rest = 35, m.group(2)
            else:
                fs, rest = size or 54, t
            wpx = _eff_len(rest) * fs
            avail = 380 - 16
            if wpx > avail:
                out.append((rest, wpx, avail, '名牌/身份条一行放不下，会超出牌面',
                            f'缩短名牌文字（字号 {fs:g}px，可用约 {int(avail / fs)} 个汉字）'))
    elif st in ('toplabel', 'ts'):
        t = d.get('text')
        if isinstance(t, str) and t:
            fs = 36 if st == 'toplabel' else 26
            wpx = _eff_len(t) * fs
            if wpx > 1080 - 64:
                out.append((t, wpx, 1080 - 64, f'{st} 一行放不下，会溢出',
                            f'缩短小字（字号 {fs}px）'))
    return out


def _model_hardad_jbar(d, cw):
    out = []
    line1 = d.get('line1')
    if isinstance(line1, str) and line1:
        fs = d.get('size1')
        fs = fs if isinstance(fs, (int, float)) and fs > 0 else 64
        wpx = _eff_len(line1) * fs
        if wpx > 1080 - 32:
            out.append((line1, wpx, 1080 - 32, '品名行一行放不下，会溢出',
                        f'缩短品名（字号 {fs:g}px）'))
    line2 = d.get('line2')
    if isinstance(line2, str) and line2:
        fs = d.get('size2')
        fs = fs if isinstance(fs, (int, float)) and fs > 0 else 48
        wpx = _eff_len(line2) * fs + 48 + 9  # 红框 hug：横边距 24*2 + 边框 4.5*2
        if wpx > 1080 - 32:
            out.append((line2, wpx, 1080 - 32, '副行红框放不下，会溢出',
                        f'缩短副行（字号 {fs:g}px，含框边距可用约 {int((1080 - 32 - 57) / fs)} 个汉字）'))
    return out


def _model_hardad_jdisc(d, cw):
    out = []
    t = d.get('text')
    if isinstance(t, str) and t:
        fs = d.get('size')
        fs = fs if isinstance(fs, (int, float)) and fs > 0 else 30
        wpx = _eff_len(t) * fs
        if wpx > 1080 - 64:
            out.append((t, wpx, 1080 - 64, '声明小字一行放不下，会溢出',
                        f'缩短声明小字（字号 {fs:g}px）'))
    ai = d.get('ai')
    if isinstance(ai, str) and ai:
        fs = d.get('aiSize')
        fs = fs if isinstance(fs, (int, float)) and fs > 0 else 24
        wpx = _eff_len(ai) * fs
        if wpx > 1080 - 64:
            out.append((ai, wpx, 1080 - 64, 'AIGC 声明一行放不下，会溢出',
                        f'缩短 AIGC 声明（字号 {fs:g}px）'))
    return out


def _model_adpack_lines(default_size, stroke, avail):
    def model(d, cw):
        out = []
        size = d.get('size')
        fs = size if isinstance(size, (int, float)) and size > 0 else default_size
        for field in ('l1', 'l2'):
            t = d.get(field)
            if isinstance(t, str) and t:
                wpx = _eff_len(t) * fs + stroke
                if wpx > avail:
                    out.append((t, wpx, avail, f'{field} 一行放不下，会超出画面',
                                f'缩短 {field}（字号 {fs:g}px，可用约 {int((avail - stroke) / fs)} 个汉字）'))
        return out
    return model


def _model_feed(field, default_size, extra, per_char=1.02):
    # feedkit：单行 nowrap，字宽 ×1.02（字距 0.02em），extra = 描边/内边距/底板两侧
    def model(d, cw):
        size = d.get('size')
        fs = size if isinstance(size, (int, float)) and size > 0 else default_size
        texts = d.get(field)
        texts = texts if isinstance(texts, list) else [texts]
        out = []
        for t in texts:
            if isinstance(t, str) and t:
                wpx = _eff_len(t) * fs * per_char + extra
                if wpx > 1080 - 16:
                    out.append((t, wpx, 1080 - 16, '一行放不下，会超出画面',
                                f'缩短文字（字号 {fs:g}px，约 {int((1064 - extra) / (fs * per_char))} 个汉字）'))
        return out
    return model


def _model_feedtitle(d, cw):
    out = []
    for r in d.get('rows') or []:
        if not isinstance(r, dict):
            continue
        size = r.get('size')
        fs = size if isinstance(size, (int, float)) and size > 0 else 108
        parts = [(r.get('t'), r.get('style'))] + ([(r.get('t2'), r.get('style2') or r.get('style'))] if r.get('t2') else [])
        text = ''.join(str(t or '') for t, _ in parts)
        pad = sum(80 if st == 'greencard' else 32 if st == 'redblock' else 30
                  for _, st in parts) + 18 * (len(parts) - 1)
        wpx = _eff_len(text) * fs * 1.02 + pad
        if wpx > 1080 - 16:
            out.append((text, wpx, 1080 - 16, '标题一行放不下，会超出画面',
                        f'缩短这一行或把 size 降到 {int((1064 - pad) / max(_eff_len(text) * 1.02, 1))} 以内'))
    return out


def _model_promofire(d, cw):
    # promofire.tsx：火焰大字单行 nowrap，size（默认 56）按 720×1280 画布像素直排
    #（组件不随画幅缩放，本技能固定 720 宽），整体 skewX(-2deg) 给 4px 余量。
    text = d.get('l1')
    if not isinstance(text, str) or not text:
        return []
    size = d.get('size')
    fs = size if isinstance(size, (int, float)) and size > 0 else 56
    wpx = _eff_len(text) * fs + 4
    avail = cw
    fix = (f'缩短文本，或把 data.size 降到 {int((cw - 4) / max(_eff_len(text), 0.56))} 以内'
           f'（画面 {cw:g}px，当前字号 {fs:g}px）')
    if wpx > avail:
        return [(text, wpx, avail, '一行放不下，会超出画面左右边缘', fix)]
    return []


# 逐 kind 精确宽度模型（公式镜像组件；新增 kind 有单行文本风险时优先补这里）
TEXT_WIDTH_MODELS: dict = {
    'emphhook': _model_emphhook,
    'goldencard': _model_goldencard,
    'ephook': _model_ephook,
    'goldbevelhook': _model_hook_title,   # hooktitle 旧名按 ALIASES 归一后同判
    'headline': _model_hook_title,        # 与 goldbevelhook 同 HookTitle48 组件同口径
    'epnext': _model_epnext,              #+（只许手动 \n 换行）
    'epaside': _model_epaside,            #+
    'epbanner': _model_epbanner,          #+
    'watermark': _model_watermark,        #+（角标 brand/studio/ai_label 是角标短文案，不查）
    #扩库：花字四件均为「自适应字号+下限」单行件（参数逐式镜像各组件）
    'kinetic': _model_autofit_word(104, 0.92, 48),
    'neonword': _model_autofit_word(110, 0.90, 46),
    'varietyword': _model_autofit_word(118, 0.88, 52),
    'stampword': _model_autofit_word(120, 0.86, 50),
    'barwipe': _model_barwipe,            # 标题+副标双行各自 nowrap
    # 硬广大字卡后期套（hardadkit；逐式镜像 1080 设计几何）
    'topcard': _model_hardad_topcard,
    'banner': _model_hardad_banner,
    'rushpop': _model_hardad_rushpop,
    'tinysub': _model_hardad_tinysub,
    'timecard': _model_hardad_timecard,
    'topclaim': _model_hardad_topclaim,
    'nameplate': _model_hardad_nameplate,
    'yellowsun': _model_hardad_yellowsun,
    'prodbanner': _model_hardad_prodbanner,
    'jtext': _model_hardad_jtext,
    'jbar': _model_hardad_jbar,
    'jdisc': _model_hardad_jdisc,
    'promofire': _model_promofire,        # 火焰促销大字（单行 nowrap，720 像素直排）
    # adpack：1080 设计坐标单行 nowrap（字距 4 + 白描边 20 计入）
    'yellowtop': _model_adpack_lines(82, 20, 1080 - 40),
    'hookline': _model_adpack_lines(99, 22, 1080 - 40),
    'feedtitle': _model_feedtitle,
    'feedpill': _model_feed('t', 100, 66),
    'feedtape': _model_feed('t', 108, 70),
    'feedbeads': _model_feed('t', 92, 0),
    'feedpanel': _model_feed('lines', 92, 130),
    'feedbadge': _model_feed('t', 78, 200, 1.04),
}

# 白名单 = 显式豁免（kind → 理由）：几何设计上安全 / 另有守卫 / 无单行长文风险。
# 新 kind 默认**不在**白名单 → 走泛型模型兜底（全局启动的安全网）。
TEXT_WIDTH_WHITELIST: dict = {
    # 全屏数据屏：行自适应字号 / 单元格布局（逐组件几何，非单行大字）
    'catalog': 'rows 自适应字号（屏类），无单行溢出',
    'tierlist': '行自适应布局字号（屏类），无单行溢出',
    'infoscreen': '行自适应（屏类），无单行溢出',
    'balanced': '多元素屏布局，行自适应',
    'pathcards': '双卡短标签，卡内自适应',
    'dualreward': '多元素屏布局，行自适应',
    'abtable': '表格单元格布局，单元格自适应',
    'loop': '环图短标签，环布局',
    'exec': '流水线短标签，单元格自适应',
    'datahalo': '数值+短标签（半宽字符为主）',
    'cameraman': '双栏屏，单元格自适应',
    'takeaways': '启示卡行自适应',
    'doc': '文档屏，行自适应（en/zh 行）',
    'docscroll': '文档滚屏，行自适应',
    'quote': '文章式引用，行自适应',
    # 自适应文本组件（字号随字数收缩，结构上不出画）
    'chapter': '主字自适应缩字号（680px 宽口径，ChapterCard）',
    'checkcard': 'title/rows fit() 自适应，无溢出',
    'popword': 'WordPop48 字号随字数收缩（画幅宽 94% 口径），无溢出',
    'productbar': 'fit() 自适应',
    'taglabel': 'fit() 自适应',
    # 卡内折行（定宽卡内自动折行，contained 不出画）
    'floatcard': '定宽浮卡，长文卡内折行（contained）',
    'float': '定宽浮卡，长文卡内折行（contained）',
    'halochips': 'chips 小字，无单行长文风险',
    #扩库：卡内折行 / 层级小字 / 无文本件
    'cornerstack': '角标三层均为小字块（数字 96 / 手写标题 52 / 说明 34），贴边排版且内容惯例短，'
                   '说明小字过长可自然换行（note 收列表）',
    'chatbubble': '气泡定宽卡内折行（wordBreak: break-word，contained 不出画）',
    'stickernote': '便签定宽纸片内折行（wordBreak: break-word，contained）',
    'notecard': '各行按纸内可用宽 fit 自动收字号（下限 40/36），纸宽跟字走、上限 888',
    'blockhook': '每行按 1000px 可用宽 fit 自动收字号（下限 48），色块跟字走',
    'pricetag': '星形内数字/短标签，字号随星形 size 等比，内容惯例极短',
    'speedline': '无文本字段（纯矢量线束）',
    # 硬广大字卡后期套（hardadkit）：竖排件 / 设计性右裁切 / 自适配 / 无文本件
    'vertlabel': '竖排逐字（单字一行），无单行横向溢出',
    'yellowbar': '满幅黄条左对齐大字，超宽自动右裁切（原片屏上字版式，右裁=原样）',
    'whitepill': '字号逐句自适应（min(size, 920/字数)），结构上不出画',
    'pipface': '无文本字段（脸图 + 圈环）',
    'softpatch': '无文本字段（软模糊补丁）',
    'jribbon': '竖排逐字（单字一行），无单行横向溢出',
    'hotcorner': '角标内 ≤2 字短词',
    'idplate': '竖排逐字（单字一行），无单行横向溢出',
    # 小字标注 / 另有守卫 / 短文案惯例
    'dashmark': '标注标签（40px，线上方），惯例短标签',
    'progressrail': '进度轨标签，轨内小字',
    'broll': 'broll 叠窗 title/sub 窗口内小字（原版几何）',
    'bigimg': '静图侧标小字',
    'subtitle': '字幕轨，SUB.policy/SUB.chunks 单独守卫',
    # TikTok/海外族：定宽折行 / 逐行按宽倒推字号
    'tktext': '定宽 w 内自动折行（wordBreak: break-word）',
    'tkcaption': '每组 2-3 词 flex-wrap 折行，单词 nowrap',
    'tkreply': '定宽白卡内折行（wordBreak: break-word）',
    'tkcta': '字号按字数倒推（min(size, 760/估宽)）',
    'boldword': '逐行按 960px 行宽倒推字号（下限 36px），超长行由 FX.edge 实测兜底',
    'tkfeed': '文案定宽 800px 折行，音乐行单行省略号',
    'tkbadge': '短标签单行，超宽由 FX.edge 实测兜底',
    'tkrank': '序号/品类为短串，超宽由 FX.edge 实测兜底',
    'tkprice': '价格/销量为短串，超宽由 FX.edge 实测兜底',
    'tkcart': '标题 pre-line 显式分行，CTA 短串，超宽由 FX.edge 实测兜底',
    **{k: '原片像素坐标和字距，超宽由 FX.edge / FX.fit 实测拒绝，不套通用72px模型'
       for k in ('pmbanner', 'pmgrab', 'pmlabel', 'pmstack', 'pmendtitle', 'pmname',
                 'pmtext', 'pmbar', 'pmcard')},
    'pmintro': '整帧图片，无文本字段',
    # 短剧包装族（drama.tsx）：每行按字数倒推字号到固定可用宽（片名 86%、人名 60%、悬念句 84%），
    # 单行 nowrap 不会自动折行；drnext 只认手动 \n；指向点贴边导致的出画由 FX.edge 实测兜底
    **{k: '按字数倒推字号到固定可用宽，单行不折行；出画由 FX.edge 实测兜底'
       for k in ('drtitle', 'drname', 'drtime', 'drnext', 'drmark', 'drcorner')},
    # 无文本字段（glitchflash / ringpulse / pip / poolimg）→ 泛型提取为空，自然跳过
}

# 泛型宽度模型兜底（未建模 + 未白名单的 kind，起为新件安全网）：
# 72px 全角字 + ls 2px，可用 = 画布 - 32 —— 宁可用这个粗模型拦住，也不许静默溢出。
_GENERIC_SKIP_FIELDS = frozenset({
    'bg', 'bgSrc', 'img', 'image', 'png', 'src', 'bandSrc', 'pageSrc', 'side', 'enter',
    'exit', 'shape', 'color', 'outline_color', 'shadow', 'check', 'preset', 'pos'})


def _generic_lines(d: dict) -> list[str]:
    lines: list[str] = []
    for k, v in (d or {}).items():
        if k in _GENERIC_SKIP_FIELDS:
            continue
        if isinstance(v, str) and v:
            lines.append(v)
        elif isinstance(v, list):
            lines.extend(t for t in (_fx_item_text(it) for it in v) if t)
    return lines


@guard('FX.textwidth', '特效文字一行放得下，放不下要手动换行')
def check_fx_text_width(project: Project, **_) -> list[Finding]:
    """静态像素排版查单行宽度。"""
    out = []
    cw = project.render.width
    for fx in project.fx:
        if fx.tsx:
            # 自定义 TSX 不推测几何，不套静态宽度模型。
            continue
        kind = ALIASES.get(fx.kind, fx.kind)
        d = fx.data or {}
        model = TEXT_WIDTH_MODELS.get(kind)
        if model is not None:
            for line, wpx, avail, how, fix in model(d, cw):
                out.append(err('FX.textwidth',
                               f'特效 {fx.id}（{fx.kind}）的文字「{line}」估计宽 {wpx:.0f}px，'
                               f'超过可用宽度 {avail:.0f}px：{how}',
                               fix=fix))
            continue
        if kind in TEXT_WIDTH_WHITELIST:
            continue
        for line in _generic_lines(d):
            wpx = _eff_len(line) * 72 + max(0, len(line) - 1) * 2
            if wpx > cw - 32:
                out.append(err('FX.textwidth',
                               f'特效 {fx.id}（{fx.kind}）的文字「{line}」按通用规则估计宽 {wpx:.0f}px'
                               f'（按 72px 字号算），超过画面可用宽度 {cw - 32}px，可能一行放不下',
                               fix=(f'先确认 {fx.kind} 特效会不会自动换行：不会的话把文字拆成多行手动换行或缩短；'
                                    f'确认不会出画的，在 guards/static.py 给 {fx.kind} 补宽度规则'
                                    f'（TEXT_WIDTH_MODELS）或写明理由加进豁免表（TEXT_WIDTH_WHITELIST）')))
    return out


STATIC_GUARDS += [check_fx_text_width]


# ── 分辨率白名单（量产口径统一）──────────────────────
@guard('RENDER.resolution', '成片分辨率只支持 720×1280 / 1280×720 / 1080×1920 / 1920×1080')
def check_render_resolution(project: Project, **_) -> list[Finding]:
    r = project.render
    got = (r.width, r.height)
    if got not in ALLOWED_RESOLUTIONS:
        return [err('RENDER.resolution',
                    f'成片分辨率 {r.width}×{r.height} 不是支持的规格（只支持 '
                    f'720×1280 / 1280×720 / 1080×1920 / 1920×1080）',
                    fix='竖屏默认写 RenderPlan(width=720, height=1280)；横屏 1280×720；'
                        '高清用 1080×1920 / 1920×1080',
                    source='量产分辨率口径')]
    return []


STATIC_GUARDS += [check_render_resolution]


# ── 帧率钉死 24（排轴真源 = take 帧率）───────────────────────
@guard('RENDER.fps', '成片帧率固定 24fps（与生成视频一致）')
def check_render_fps(project: Project, **_) -> list[Finding]:
    r = project.render
    if r.fps != 24:
        return [err('RENDER.fps', f'成片帧率写成了 {r.fps}fps，必须是 24fps：生成的视频都是 24fps，'
                                  f'帧率不一致会让每个镜头变短、句尾的字被剪掉',
                    fix='改成 RenderPlan(fps=24)（外部素材的帧率/画幅不一致会在编译时自动归一）',
                    source='24fps take 按 30fps 排轴 → 时长压缩 20% 尾字裁切'
                           '（vk-261002-2303-4fa4 实锤）')]
    return []


STATIC_GUARDS += [check_render_fps]


# ── 商品露出参考图闸（带货单：画面提商品但没挂 prop 参考图 → 外观无锚）────
# H3 prompt 全英文为主（词边界 \b），中文做防御匹配。
_PROP_EN_RE = re.compile(
    r'(?ix)\b(product|packaging|package|box|boxes|jar|jars|bottle|bottles'
    r'|can|cans|container|containers|label|labels|tube|tubes|eye[- ]?mask'
    r'|patch|patches|gel|cream|creams|serum|serums|lotion|lotions'
    r'|cosmetic|cosmetics|skincare|vial|vials)\b')
_PROP_ZH_RE = re.compile(
    r'包装|商品|礼盒|膜布|面膜|产品|瓶子|罐子|盒子|眼霜|正装|试用装')


def _shot_visual_text(sh) -> str:
    """该镜进 H3 的视觉描述文本（prompt 全手写 或 action + 各 cut.action）。

    挂商品参考图是给画面用的 → 查画面描述（不是口播台词 text）。"""
    parts = [sh.prompt or sh.action]
    for c in sh.cuts:
        parts.append(c.action)
    return ' '.join(p for p in parts if p)


def _has_prop_ref(sh, prop_names: set, prop_files: set) -> bool:
    for r in sh.refs:
        if not isinstance(r, str) or not r:
            continue
        if ':' in r:
            prefix, name = r.split(':', 1)
            if prefix == 'prop' and name in prop_names:
                return True
        elif r in prop_files:
            return True
    return False


@guard('PROP.ref', '画面描述提及商品但没挂商品参考图 → 商品外观无锚（t2va 漂移）')
def check_prop_ref(project: Project, **_) -> list[Finding]:
    """画面描述提及商品但没挂商品参考图 → 商品外观无锚（t2va 漂移）"""
    prop_names = {i.name for i in project.images if i.kind == 'prop'}
    if not prop_names:
        return []
    prop_files = {i.file for i in project.images if i.kind == 'prop' and i.file}
    out = []
    for sh in project.pending_shots():
        if _has_prop_ref(sh, prop_names, prop_files):
            continue
        txt = _shot_visual_text(sh)
        if not txt:
            continue
        hits = set(_PROP_EN_RE.findall(txt.lower()))
        hits |= set(_PROP_ZH_RE.findall(txt))
        if hits:
            out.append(warn(
                'PROP.ref',
                f'镜头 {sh.id} 的画面描述提到了商品（{"、".join(sorted(hits))}），但参考图（refs）里没有挂商品图'
                f'（本片商品图：{"、".join(sorted(prop_names))}），生成的商品外观可能和实物不一样',
                fix=f'在镜头 {sh.id} 的 refs 里加上商品图，例如 refs=[\'prop:{sorted(prop_names)[0]}\', …]；'
                    f'商品只是在背景里一带而过、不需要和实物一致的，可以不改',
                source='vk-261004-0016-638c 口播 A-roll 商品露出无锚'))
    return out


STATIC_GUARDS += [check_prop_ref]


@guard('EDIT.cuts', 'EditPlan.surgical_cuts 是「剪掉」的区间（不是保留区间）')
def check_edit_cuts(project: Project, **_) -> list[Finding]:
    """surgical_cuts 语义写反是高频事故：写 (设计秒, 实测秒) 才是裁尾 pad。

    写反（从 0 剪到设计段长）会把整段头挖掉，成片塌成几秒，下游报一堆
    EVENT.window / FX.overlap —— 在 vk check 就把方向错拦下来。
    """
    out = []
    design = {s.id: getattr(s, 'duration', None) for s in project.shots}
    for shot, t0, t1 in (project.edit.surgical_cuts or ()):
        t0, t1 = float(t0), float(t1)
        if t1 <= t0:
            out.append(err('EDIT.cuts', f'剪切区间 surgical_cuts({shot}, {t0:g}, {t1:g}) 的结束时间不大于开始时间，区间无效',
                           fix='写成 (镜头, 开始秒, 结束秒) 且结束 > 开始；整段都要保留就删掉这一条'))
            continue
        if t0 <= 0.02 and t1 >= 1.0:
            out.append(err(
                'EDIT.cuts',
                f'剪切区间 surgical_cuts({shot}, {t0:g}, {t1:g}) 从 0 秒剪到 {t1:g} 秒，会把镜头 {shot} 的开头整段剪掉',
                fix='surgical_cuts 写的是要「剪掉」的部分，不是要保留的部分：剪掉结尾多出来的一点写'
                    '（计划秒数, 实际秒数），如 (\'A1\', 12.8, 13.1)；想让镜头长度对齐优先用 speed_target'))
            continue
        dur = design.get(shot)
        dur = float(dur) if dur else 0.0
        if dur > 1.0 and (t1 - t0) > 0.9 * dur:
            # WARN 不是 ERROR：MV 用长 take 截取窗口时确实会剪掉大半，
            # 只有「方向写反」才是硬错（上一条）
            out.append(warn(
                'EDIT.cuts',
                f'剪切区间 surgical_cuts({shot}, {t0:g}, {t1:g}) 要剪掉 {t1 - t0:.1f} 秒，'
                f'占镜头 {shot} 总长 {dur:g} 秒的 90% 以上，这个镜头只会剩下很短一点',
                fix='检查区间是不是写反了：剪结尾只需剪掉计划秒数到实际秒数之间那一小段；'
                    '整个镜头都不要就直接删掉这个镜头'))
    return out


@guard('GEN.keyframe_aspect', '严格首帧模式的帧锚图画幅与输出视频画幅一致')
def check_keyframe_aspect(project: Project, *, repo_root: Path | None = None,
                          data_path: Path | None = None, **_) -> list[Finding]:
    """严格首帧（H3 fl2va）的本地首/末帧图像素比例须与输出视频画幅一致，提前在 check 期拦截。"""
    from ..gen.backends import _image_dims
    from ..gen.vault import Vault
    out: list[Finding] = []
    target_ar = project.video_aspect()
    data_dir = project.meta.get('_data_dir', '')
    vault: Vault | None = None
    if data_path is not None and project.job:
        vault = Vault(Path(data_path).parent / '.vk' / project.job / 'vault')

    def _resolve_local(rel: str) -> Path | None:
        if str(rel).startswith(('http://', 'https://', 'asset://', 'data:')):
            return None
        p = Path(rel)
        if p.is_absolute():
            return p if p.is_file() else None
        if repo_root is None:
            if data_dir:
                cand = Path(data_dir) / rel
                if cand.is_file():
                    return cand
            return None
        cands = asset_candidates(rel, repo_root=repo_root,
                                 assets_root=project.assets_root, data_dir=data_dir)
        return next((Path(c) for c in cands if Path(c).is_file()), None)

    for s in project.shots:
        if s.source or s.kind == 'blank' or getattr(s, 'first_frame_mode', 'auto') != 'strict':
            continue
        for ref, label in ((s.first_frame, '首帧图'), (s.last_frame, '末帧图')):
            if not ref:
                continue
            ref_str = str(ref)
            dims: tuple[int, int] | None = None
            checked_file: Path | None = None
            if ':' in ref_str and ref_str.split(':', 1)[0] in ('persona', 'scene', 'prop'):
                nm = ref_str.split(':', 1)[1]
                im = project.image_map.get(nm)
                if im is not None and im.file:
                    checked_file = _resolve_local(im.file)
                    if checked_file is not None:
                        dims = _image_dims(str(checked_file))
                elif vault is not None:
                    act_path = vault.active_path(nm, 'image')
                    if act_path and Path(act_path).is_file():
                        checked_file = Path(act_path)
                        dims = _image_dims(act_path)
                if dims is None and checked_file is None and im is not None and not im.file:
                    m = re.fullmatch(r'(\d+)x(\d+)', im.size or '')
                    if m:
                        dims = (int(m.group(1)), int(m.group(2)))
            else:
                checked_file = _resolve_local(ref_str)
                if checked_file is not None:
                    dims = _image_dims(str(checked_file))
            if checked_file is not None and dims is None:
                out.append(err(
                    'GEN.keyframe_aspect',
                    f'镜头 {s.id} 的{label}无法读取图片尺寸（{_rel(checked_file, repo_root)}），无法校验画幅比例',
                    fix=f'检查{label}文件是否完整，或重新导出合规图片'))
                continue
            if dims is None:
                continue
            reason = aspect_mismatch_reason(dims, target_ar, shot_id=s.id, label=label)
            if reason:
                out.append(err(
                    'GEN.keyframe_aspect', reason,
                    fix=f'把输出画幅（GenPlan.aspect）改为与{label}一致，或先将{label}裁切到 {target_ar}'))
    return out


STATIC_GUARDS += [check_edit_cuts, check_keyframe_aspect]
