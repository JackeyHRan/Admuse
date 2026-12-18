"""videokit.gen.prompts —— 提示词拼装（校验-001 / 校验-002 的代码化）"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Optional

from ..asr.pinyin import WORD_CHARS
from ..model import (Cast, Cut, Project, PromptBook, Shot, VideoRef, shot_order_seconds,
                    spoken_len)


class PromptError(ValueError):
    """提示词写法有问题（数据层错误，给可操作修法）。"""


_NEG_PATTERNS = [
    (r'\bno\s+(?:one|people|person|human[s]?|product|text|logo|subtitle|captions?|'
     r'lettering|graphics|watermarks?|props|music|bgm|music bed)\b', 'no X'),
    (r'\bwithout\s+(?:any\s+)?(?:people|person|humans?|product|text|logo|'
     r'lettering|captions?|graphics|watermarks?)\b', 'without X'),
    (r'\b(?:do\s+not|don\'t|never)\s+(?:show|include|display|add)\b', "don't show X"),
    (r'\bnegative(?:\s+prompt)?\s*[:：]', 'negative: 段'),
    (r'\bavoid\s+(?:showing|any)\b', 'avoid showing X'),
    (r'不要(?:出现|有|拍|加)', '不要出现 X'),
    (r'(?:没有|无)(?:人|商品|产品|字幕|文字)', '没有 X'),
    (r'禁止(?:出现|显示)', '禁止出现 X'),
]

# 标准正向模板：报错文案直接给可粘贴的改写，不再让 agent 自行绕词。
# 最高频场景=「画面无烧字」——排除式改写成正向场景事实（写画面里实际有什么）即可。
_NEG_FIX = {
    'no people': 'an unoccupied room / an empty desk lit by morning light',
    'no product': 'bare tabletop with only a notebook and a pen',
    'no text': 'clean surfaces, unmarked packaging',
}
_NEG_TEMPLATE = '写画面里实际有什么，不写「没有什么」（例："no people" 改成 "an unoccupied room"）'


def check_negatives(text: str, *, where: str) -> list[str]:
    """返回问题列表（空=干净）。出处：校验-001。"""
    bad = []
    for pat, label in _NEG_PATTERNS:
        for m in re.finditer(pat, text, re.IGNORECASE):
            frag = text[max(0, m.start() - 24):m.end() + 24].replace('\n', ' ').strip()
            bad.append(f'{where} 的提示词用了「{label}」这类否定写法（…{frag}…），'
                       f'生成模型反而容易把被排除的东西画出来')
    return bad


# ── 校验-002：口播话术串到非口播段 ───────────────────────────────────
_TALK_ONLY = ['这款', '这个产品', '给大家', '介绍一下', '对着镜头说', '看镜头',
              'talks to the camera', 'speaks to camera', 'direct address',
              'holds the product', 'presenter says',
              #补：B2 实测漏网——共用段的 "The speaker is…" 串进 broll，
              # 插片从口播画面开始；同根源：共用段商品语义 → 空镜凭空出白瓶商品
              'the speaker', 'speaker is', 'talks straight', 'speaks the line',
              'speaking into the camera']


def check_kind_leak(text: str, *, shot: Shot) -> list[str]:
    """非 talk 段不该带口播话术。出处：校验-002。"""
    if shot.kind == 'talk':
        return []
    hit = [w for w in _TALK_ONLY if w.lower() in text.lower()]
    if not hit:
        return []
    return [f'镜头 {shot.id} 不是口播镜头（kind={shot.kind}），提示词里却有口播用语'
            f'「{"」「".join(hit)}」，画面可能变成有人对着镜头说话或凭空出现商品']


# ── 台词注入 ────────────────────────────────────────────────────────
_SPOKEN_UNIT = re.compile(
    r'(?<![A-Za-z\d_.．])(\d{1,3}(?:[.．]\d{1,2})?)\s*'
    r'(mg|MG|ml|mL|ML|g|G)(?![A-Za-z0-9_])')


def _h3_spoken_text(text: str) -> str:
    text = re.sub(r'双\s?11(?![0-9])', '双十一', text)
    # 100%（允许中间一个空白、全角％）念作「百分之百」；2100%、100.0% 等不动
    text = re.sub(r'(?<![\d.．])100\s?[%％](?!\d)', '百分之百', text)

    def unit(m: re.Match) -> str:
        if (m[2].lower() == 'g'
                and re.match(r'\s*(?:手机|网络|信号|流量)', text[m.end():])):
            return m[0]
        name = {'mg': '毫克', 'ml': '毫升', 'g': '克'}[m[2].lower()]
        return m[1] + name

    return _SPOKEN_UNIT.sub(unit, text)


def _h3_dialogue_prompt(text: str) -> str:
    pattern = (r'(<d\b[^>]*>)(.*?)(</d>)' if re.search(r'<d\b[^>]*>', text)
               else r'(『)(.*?)(』)')
    return re.sub(pattern, lambda m: m[1] + _h3_spoken_text(m[2]) + m[3],
                  text, flags=re.S)


def _dialogue_scan(text: str, line, *, h3: bool = False) -> list[tuple]:
    """逐条台词返回 (原台词, 出现次数, 是否落在台词标签内, 标签文案) —— 复读/漏注入共用口径。"""
    lines = [line] if isinstance(line, str) else list(line)
    lines = [l for l in lines if l]
    if not lines:
        return []
    norm = (lambda t: _norm(_h3_spoken_text(t))) if h3 else _norm
    flat = norm(text)
    if re.search(r'<d\b[^>]*>', text):
        inside = norm(''.join(re.findall(r'<d\b[^>]*>(.*?)</d>', text, re.S)))
        tag = '<d>'
    else:
        inside = norm(''.join(re.findall(r'『(.*?)』', text, re.S)))
        tag = '『…』'
    out = []
    for l in lines:
        nl = norm(l)
        if nl:
            out.append((l, flat.count(nl), nl in inside, tag))
    return out


def check_dialogue_once(text: str, line: str | list[str], *, shot_id: str,
                        h3: bool = False) -> list[str]:
    """每条台词必须进 prompt 且只在台词标签内（缺/漏 = 会被当画面描述念出来或烧字）"""
    out = []
    for l, n, inside, tag in _dialogue_scan(text, line, h3=h3):
        if n == 0:
            out.append(f'镜头 {shot_id} 的台词「{l[:20]}…」没有出现在提示词里'
                       f'（台词标签 dialogue_tag 没生效），生成的视频里不会说这句话')
        elif n == 1 and not inside:
            out.append(f'镜头 {shot_id} 的台词「{l[:20]}…」写在了台词标签 {tag} 之外，'
                       f'视频模型会把它当画面描述，可能念错或把字画进画面')
    return out


def check_dialogue_repeat(text: str, line: str | list[str], *, shot_id: str,
                          h3: bool = False) -> list[str]:
    """台词在 prompt 里出现多次 → 模型复读（WARN，不挡单）"""
    return [f'镜头 {shot_id} 的台词「{l[:20]}…」在提示词里出现了 {n} 次，'
            f'视频里的人可能把这句话重复说好几遍'
            for l, n, _inside, _tag in _dialogue_scan(text, line, h3=h3) if n > 1]


_CJK_RUN = re.compile(
    r'[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]+')
_STRIP_D = re.compile(r'<d\b[^>]*>.*?</d>', re.S)


def check_cjk_outside_dialogue(text: str, *, shot_id: str) -> list[str]:
    """含 <d> 的英文式 prompt：<d> 外禁 CJK；英文弯引号、破折号不算中文。

    豁免：无 <d> 的中文一段式 prompt（整条本来就该是中文）。
    """
    if '<d>' not in text and '<d ' not in text:
        return []
    t = _STRIP_D.sub('', text)
    bad = [m.group() for m in _CJK_RUN.finditer(t)]
    if not bad:
        return []
    frag = ' / '.join(r[:12] for r in bad[:8])
    return [f'镜头 {shot_id} 的提示词在台词标签 <d>…</d> 之外写了中文「{frag}」，'
            '视频模型可能把它当台词念出来或画成画面里的字']


@dataclass
class _SubjectRef:
    """本镜一个主体条目（内部结构）。"""
    n: int                                # Subject 编号
    cast: 'Optional[Cast]'                # None = 场景 / 未注册 Cast 的独立 persona 图
    pics: list                            # 该主体对应的 Picture 号列表（可多张=同一人多图）


def shot_pictures(project: Project, shot: Shot) -> list:
    """本镜参考图有序表（Picture N = index+1）——与 runner._conditions 同源"""
    if getattr(shot, 'first_frame_mode', 'auto') == 'strict':
        return [p for p in (shot.first_frame, shot.last_frame) if p]
    sx = shot_speaker_order(project, shot)
    def _order(r: str) -> tuple:
        if r.startswith('scene:'):
            return (3, 0, '')
        c = next((cc for cc in project.cast if r in cc.look_ref_list()), None)
        if c is not None:
            return (1, sx.get(c.key, 999), r)      # 说话人按 Sx；非说话人按 refs 原序
        return (2, 0, r)
    pics = sorted(shot.refs, key=_order)
    if shot.first_frame:
        pics = list(pics) + [shot.first_frame]
    if shot.last_frame:
        pics = list(pics) + [shot.last_frame]
    return pics


def _scene_view(project: Project, ref: str) -> str:
    """场景参考图的形态：plate（单张广角空景）/ sheet（多视角平铺图）。

    未登记的图（直引路径、上传资产）按 plate 算 —— 老工单的提示词一字不变。
    """
    name = ref.split(':', 1)[1] if ':' in ref else ref
    spec = project.image_map.get(name)
    return getattr(spec, 'view', 'plate') if spec is not None else 'plate'


def _pic_person_key(project: Project, pics: list, i: int):
    """第 i 张图（1 基）归到哪个「人」：scene / Cast.key / 独立 persona（每图一个）"""
    p = str(pics[i - 1])
    if p.startswith('scene:'):
        return ('scene', p)
    c = next((cc for cc in project.cast if p in cc.look_ref_list()), None)
    if c is not None:
        return ('cast', c.key)
    if p.startswith('persona:'):
        return ('solo', i)
    return None


def shot_subjects(project: Project, shot: Shot) -> list:
    """本镜主体表（按 Subject 号顺序）：**1 基**（起）——角色按**首图出场"""
    if getattr(shot, 'first_frame_mode', 'auto') == 'strict':
        return []
    pics = shot_pictures(project, shot)
    n_pics = len(pics)
    order: list = []
    seen: set = set()
    for i in range(1, n_pics + 1):
        k = _pic_person_key(project, pics, i)
        if k is None or k[0] == 'scene' or k in seen:
            continue
        seen.add(k)
        order.append(k)
    out: list = []
    for n, k in enumerate(order, 1):
        pns = [i for i in range(1, n_pics + 1) if _pic_person_key(project, pics, i) == k]
        cast = project.cast_map.get(k[1]) if k[0] == 'cast' else None
        out.append(_SubjectRef(n=n, cast=cast, pics=pns))
    return out


def shot_speaker_order(project: Project, shot: Shot) -> dict:
    """本镜说话人编号表：Cast.key → Sx（**首个出声顺序**，只给出声者，全段复用）。
    唯一真源——build_cuts 行内 (Sx) 与开头申明对照行查同一张表。"""
    sx: dict = {}
    for c in shot.cuts:
        if c.speaker and c.speaker not in sx:
            sx[c.speaker] = len(sx) + 1
    return sx


def present_on(shot: Shot) -> bool:
    """出镜表模式（d817-v4）：本镜所有 cut 都填了 present"""
    return bool(shot.cuts) and all(c.present is not None for c in shot.cuts)


def shot_subject_numbers(project: Project, shot: Shot) -> dict:
    """Cast.key → Subject N（1 基稠密编号：角色按首图出场顺序；第一个角色 = 1；
    scene 不占主体号，§2.2：规划图独立声明）——speaker_tag /
    开头申明共用的唯一编号表。"""
    return {s.cast.key: s.n for s in shot_subjects(project, shot)
            if s.cast is not None}


_PH_SUBJ = re.compile(r'\{sub:([A-Za-z0-9_]+)\}')
_PH_PIC = re.compile(r'\{pic:([A-Za-z0-9_\-./]+)\}')


def _subject_of_ref(project: Project, shot: Shot, ref: str) -> Optional[int]:
    """某张参考图在本镜主体表里的 Subject 号（与 shot_subjects 同一张表）。"""
    pics = shot_pictures(project, shot)
    for s in shot_subjects(project, shot):
        for i in s.pics:
            if str(pics[i - 1]) == ref:
                return s.n
    return None


def resolve_ref_placeholders(project: Project, shot: Shot, text: str) -> str:
    """手写引用占位符 → 编号标签（唯一替换点，build_prompt 收尾统一过一遍）"""
    if '{sub:' not in text and '{pic:' not in text:
        return text

    cast_nums = shot_subject_numbers(project, shot)
    pics = shot_pictures(project, shot)
    named: dict = {}                    # 命名 ref 的 name 段 → Picture 号（1 基）
    for i, p in enumerate(pics, 1):
        q = str(p)
        if ':' in q:
            named[q.split(':', 1)[1]] = i

    def sub_subj(m: 're.Match') -> str:
        key = m.group(1)
        if key == 'scene':
            #§2.2/§3 契约：scene = 规划图，不占 <Subject N> 编号 ——
            # {sub:scene} 解析成裸主语（数据零改动）；恰好 1 张场景图的校验保留
            scene_refs = [r for r in shot.refs if r.startswith('scene:')]
            if len(scene_refs) != 1:
                raise PromptError(
                    f'镜头 {shot.id} 的提示词用了 {{sub:scene}}，但本镜场景图有 {len(scene_refs)} 张'
                    f'（{scene_refs or "无"}），只有恰好 1 张时才能用它指代场景'
                    f' → 怎么改：多张场景图时把 {{sub:scene}} 换成文字场景描述')
            return 'the scene'
        else:
            n = cast_nums.get(key)
            if n is None:
                c = project.cast_map.get(key)
                if c is None:
                    why = f'角色 {key} 没有在 Project.cast 里登记'
                else:
                    why = (f'角色 {key} 的参考图 {c.look_ref_list()} 都不在本镜参考图（refs）里，'
                           '也就是本镜没有这个角色出镜')
                raise PromptError(
                    f'镜头 {shot.id} 的提示词用了 {{sub:{key}}}，但{why}，无法对应到画面里的人。'
                    f' → 怎么改（二选一）：① 角色确实出镜 → 把他的任一张形象图（look_ref）加进本镜 refs；'
                    f'② 本镜没有他的参考图 → 删掉 {{sub:{key}}}，在 action 里用英文写清外貌/妆造/音色'
                    f'（写法见 vk doc canvas「提示词」）')
        return f'<Subject {n}>'

    def sub_pic(m: 're.Match') -> str:
        name = m.group(1)
        n = named.get(name)
        if n is None:
            raise PromptError(
                f'镜头 {shot.id} 的提示词用了 {{pic:{name}}}，但本镜参考图（refs）里没有叫'
                f' {name} 的图（本镜有名字的参考图：{"、".join(sorted(named)) or "无"}）'
                f' → 怎么改：把这张图加进本镜 refs，或改用上面列出的名字')
        return f'<Picture {n}>'

    text = _PH_SUBJ.sub(sub_subj, text)
    return _PH_PIC.sub(sub_pic, text)


def cast_shot_list(project: Project, cast: 'Cast') -> list:
    """该角色出现在哪些分镜（全 project：refs 含其任一参考图 = 出场）——
    供申明里的 retention 句（appears in shots …）。"""
    refs = cast.look_ref_list()
    return [s.id for s in project.shots if any(r in s.refs for r in refs)]


def _subject_shot_list(project: Project, s: '_SubjectRef', pics: list) -> list:
    """非 Cast 主体（场景 / 独立 persona）出现在哪些分镜：其任一参考图在
    shot.refs = 出场（与 cast_shot_list 同口径）。"""
    refs = {str(pics[p - 1]) for p in s.pics}
    return [sh.id for sh in project.shots if any(r in sh.refs for r in refs)]


def _body_cjk_ok(text: str) -> bool:
    """正文是中文一段式（唯一允许申明用中文名的情形）：无 <d> 且正文本身是中文"""
    if '<d>' in text:
        return False
    cjk = sum(1 for ch in text if '\u4e00' <= ch <= '\u9fff')
    return cjk > 20


def _decl_name(cast: 'Cast', *, cjk_ok: bool = False) -> str:
    """申明/标签里的角色名：<d> 式（cjk_ok=False）用英文别名，回退 ASCII 的
    Cast.name，再回退 Cast.key（<d> 外 0 CJK 硬约束）；中文一段式（cjk_ok=True）
    允许中文名。"""
    if cjk_ok:
        return cast.name
    for cand in (cast.name_en, cast.name, cast.key):
        if cand and not re.search(r'[\u4e00-\u9fff]', cand):
            return cand
    return cast.key


def build_reference_declaration(project: Project, shot: Shot, *,
                                cjk_ok: bool = False, task_hint: str = '') -> str:
    """开头申明部分：参考标签映射（ref-en §2 subject_definitions + §3 summary"""
    if getattr(shot, 'first_frame_mode', 'auto') == 'strict':
        return ''
    book: PromptBook = project.gen.prompts
    mode = book.declaration
    if mode == 'off':
        return ''
    if mode != 'auto':
        return mode

    subjects = shot_subjects(project, shot)
    vrefs = _video_refs_of(shot)
    if not subjects and not vrefs:
        return ''
    pics = shot_pictures(project, shot)
    sx = shot_speaker_order(project, shot)
    n_shots = len(shot.cuts) or 1
    appears_default = ', '.join(f'[Shot {i}]' for i in range(1, n_shots + 1))
    p_on = present_on(shot)

    n_cast = sum(1 for s in subjects if s.cast is not None)

    def _appears(cast_key: Optional[str]) -> str:
        """主体出现的机位：出镜表逐 cut 现算；单主体即全段；多人未写出镜表则不声明。"""
        if cast_key is None or not p_on:
            return appears_default if (cast_key is None or n_cast <= 1) else ''
        idx = [i for i, c in enumerate(shot.cuts, 1) if cast_key in c.present]
        return ', '.join(f'[Shot {i}]' for i in idx) or appears_default

    # ── ① subject_definitions：「<Subject M> 是什么」——每个 item 独立一行（ref-en §2）──
    defs: list = []
    rets: list = []
    for s in subjects:
        appears = _appears(s.cast.key if s.cast is not None else None)
        # 人物图引用带角色标注（ref-en §2.1：同一人多资产时说明各资产提供什么）——
        # 人物/场景图不另建独立 <Picture N> 行（ref-en §2.2）
        if s.cast is not None and len(s.pics) > 1:
            pns = ' and '.join(
                f'<Picture {p}>'
                + (' (primary face reference portrait)' if j == 0
                   else ' (in-scene reference shot)')
                for j, p in enumerate(s.pics))
        else:
            pns = ' and '.join(f'<Picture {p}>' for p in s.pics)
        if s.cast is None:
            if len(s.pics) == 1 and str(pics[s.pics[0] - 1]).startswith('scene:'):
                note = 'the scene layout only, not an opening frame'
            else:
                defs.append(f'<Subject {s.n}> is the person whose appearance '
                            f'comes from {pns}.')
                note = 'appearance stays exactly as defined above'
        else:
            c = s.cast
            idblock = f': {c.identity_block.rstrip(".")}' if c.identity_block else ''
            # 身份锚照抄 ref-en §2.2 官方句式：
            # <Subject 1> is the woman whose appearance comes from <Picture 2>
            defs.append(f'<Subject {s.n}> is {_decl_name(c, cjk_ok=cjk_ok)}, '
                        f'whose appearance comes from {pns}{idblock}.')
            note = ('face, hair and wardrobe stay exactly as anchored above'
                    if c.identity_block else 'appearance stays exactly as defined above')
            if c.timbre:
                defs.append(f'Their voice: {c.timbre}.')
        # ── ③ retention_analysis 行（ref-en §4：真首帧才 fully_preserved；身份锚
        # 行标 reference 并明写 not the opening frame，）──
        where = f' (appears in {appears})' if appears else ''
        rets.append(f'<Subject {s.n}>{where}: reference - not the '
                    f'opening frame; {note}.')
    lines = list(defs)

    scene_rows: list = []
    scene_ret: list = []
    for i, p in enumerate(pics, 1):
        if str(p).startswith('scene:'):
            shots_list = appears_default
            if _scene_view(project, str(p)) == 'sheet':
                # 多视角平铺图（一张图里多个机位）：只能当布局/陈设/光线参考。
                # 写真成「广角全景照」会让模型把整张拼版当成一个机位去复刻，
                # 它会去还原缩略图、面板分割线甚至俯视视角。
                scene_rows.append(
                    f'<Picture {i}> is a multi-view location sheet of the scene '
                    f'for {shots_list}: one image holding several different camera '
                    f'angles of the same space. Read it as the location board for '
                    f'the set, set dressing, materials and lighting — every element '
                    f'of that place belongs in the video, framed as one continuous '
                    f'single-camera film shot that sits well inside one of those '
                    f'angles: a full-frame photographic view of that place, one '
                    f'camera, one perspective, scene filling the frame edge to edge.')
                scene_ret.append(
                    f'<Picture {i}> (appears in {appears_default}): reference - a '
                    f'multi-view location sheet of the setting, not the opening '
                    f'frame; the video shows one continuous camera angle.')
            else:
                scene_rows.append(
                    f'<Picture {i}> is a wide-angle panoramic photograph of the '
                    f'scene for {shots_list}, showing its full layout and set '
                    f'dressing; the on-screen setting must '
                    f'match this exact room and lighting, filmed at eye-level '
                    f"camera angles, not from the photograph's overhead viewpoint.")
                scene_ret.append(
                    f'<Picture {i}> (appears in {appears_default}): reference - a '
                    f'wide-angle panoramic photograph of the setting, not the '
                    f'opening frame.')
    lines += scene_rows
    frame_kind: dict = {}
    if shot.first_frame:
        frame_kind[len(shot.refs) + 1] = 'first'
    if shot.last_frame:
        frame_kind[len(shot.refs) + (2 if shot.first_frame else 1)] = 'last'
    picts_ret: list = []
    for i, p in enumerate(pics, 1):
        fk = frame_kind.get(i)
        if fk:
            anchor = '[Shot 1]' if fk == 'first' else f'[Shot {n_shots}]'
            lines.append(f'<Picture {i}> is the {fk} frame of {anchor}: match its '
                         f'composition, faces and outfits exactly for the {fk} frame.')
            picts_ret.append(f'<Picture {i}> ({anchor} {fk} frame): fully_preserved - '
                             f'the {fk} frame matches its composition, faces and outfits.')
            continue
        if any(i in s.pics for s in subjects):
            continue        # 人物图：Subject 定义内已引用（§2.2），不独立成行
        if str(p).startswith('scene:'):
            continue        # 规划图：storyboard 行已声明（§2.2）
        nm = str(p).split(':', 1)[1] if ':' in str(p) else ''
        spec = project.image_map.get(nm) if nm else None
        who = f' for {spec.name}' if spec is not None else ''
        lines.append(f'<Picture {i}> is the reference image{who}: whenever it is '
                     f'on screen it must look exactly like this image.')
        picts_ret.append(f'<Picture {i}> (appears in {appears_default}): reference - not the '
                         f'opening frame; the prop keeps the exact look from the '
                         f'reference image whenever it is on screen.')

    # ── retention_analysis 块（ref-en §4；subject 行 → storyboard 行 → 帧锚/道具行）──
    ra = list(rets) + scene_ret + picts_ret

    # ── Audio：tts_ref 段 <Audio 1> = 本段配音，原样复用为成片音轨（runner 带 keep_original_ref_audio）──
    if project.voice_mode(shot) == 'tts_ref':
        spk = next(iter(sx), None)
        if spk is None:
            spk = next((b.speaker for b in project.beats_of(shot.id)), None)
        n = next((s.n for s in subjects
                  if s.cast is not None and s.cast.key == spk), None) if spk else None
        sxn = sx.get(spk) if spk else None
        who = ' '.join(x for x in (f'<Subject {n}>' if n else '', f'(S{sxn})' if sxn else '') if x)
        lines.append(f'<Audio 1> is the pre-recorded voice of {who or "the speaker"} speaking '
                     f'every line in <d>, reused 1:1 as the complete final audio track of this clip.')
        ra.append("<Audio 1>: fully_copy - <Audio 1> is reused 1:1 as this clip's complete "
                  "final audio track, and the speaker's lips follow it.")

    _ar = getattr(shot, 'audio_ref', None) or getattr(project.gen, 'audio_ref', None)
    if _ar is not None and project.voice_mode(shot) != 'tts_ref':
        lines.append('<Audio 1> is the complete soundtrack of this clip: a pre-recorded '
                     'song segment, reused 1:1 as the final audio track.')
        ra.append("<Audio 1>: fully_copy - <Audio 1> is reused 1:1 as this clip's "
                  'complete final audio track; the performer\'s mouth movements stay '
                  'in sync with its vocals.')

    # ── 参考视频：<Video N> 申明行（ref-en §2.3）+ §4 保留关系 ──
    for i, vr in enumerate(vrefs, 1):
        appears = appears_default
        lines.append(f'<Video {i}> is {_video_ref_desc(vr, appears)}.')
        ra.append(f'<Video {i}> ({appears} video reference): {vr.retention} - '
                  f'{_video_ref_retention(vr)}.')
    # 参考视频自带音轨（keep_audio=True）= 本片唯一音源，按 <Audio N> 声明
    for i, vr in enumerate(vrefs, 1):
        if not vr.keep_audio:
            continue
        lines.append(f'<Audio 1> is the synchronized audio track of <Video {i}> '
                     f'and is reused in the target video.')
        ra.append("<Audio 1>: fully_copy - <Audio 1> is reused 1:1 as this clip's "
                  'complete final audio track.')

    # ── 说话人对照：Sx=说话顺序 ↔ Subject=出场顺序（两套编号显式打通） ──
    if sx:
        pairs = []
        for key in sorted(sx, key=sx.get):
            c = project.cast_map.get(key)
            n = next((s.n for s in subjects
                      if s.cast is not None and s.cast.key == key), None)
            name = _decl_name(c, cjk_ok=cjk_ok) if c else key
            subjs = f' (<Subject {n}>)' if n is not None else ''
            pairs.append(f'S{sx[key]} = {name}{subjs}')
        lines.append('Speaker order (Sx = order of first speech, distinct from Subject '
                     'numbering by order of appearance): ' + ', '.join(pairs) + '.')

    cast_subs = [s for s in subjects if s.cast is not None]
    # 多人同段的出镜人数只由逐 cut 出镜表声明，不按参考图张数断言「全员在画面里」
    if (getattr(shot, 'headcount', 'auto') != 'off' and not present_on(shot)
            and len(cast_subs) == 1):
        lines.append(f'Exactly one person is visible in the frame: '
                     f'<Subject {cast_subs[0].n}>.')

    # ── summary 段（ref-en §3：任务类型前缀 + 一段英文摘要；六段之一，不可缺）──
    summary = _build_summary(project, shot, subjects, pics, n_shots,
                             _task_type(project, shot, task_hint), cjk_ok, vrefs)
    return ('subject_definitions:\n' + '\n'.join(lines) +
            '\n\nsummary:\n' + summary +
            '\n\nretention_analysis:\n' + '\n'.join(ra))


# ── 拼装 ────────────────────────────────────────────────────────────
def _norm(t: str) -> str:
    """归一化（去标点空白）后比对 —— 复读检测必须按归一化文本数。"""
    return re.sub(f'[^{WORD_CHARS}]', '', t)


def speaker_tag(project: Project, shot: Shot, cut: 'Cut') -> str:
    """一句台词的说话人锚定四件套（多人口径③，六段式必用）"""
    if not cut.speaker:
        return None
    member = project.cast_map.get(cut.speaker)
    if member is None:                     # guard CAST.speaker 已拦；装配侧兜底硬失败
        raise PromptError(
            f'镜头 {shot.id} 的机内切说话人 speaker={cut.speaker!r} 没有在 Project.cast 里登记'
            f' → 怎么改：在 Project.cast 里加 Cast(key={cut.speaker!r} …)，或改成已登记的角色')
    sx = shot_speaker_order(project, shot).get(cut.speaker)
    n = shot_subject_numbers(project, shot).get(cut.speaker)
    book: PromptBook = project.gen.prompts
    name = _decl_name(member, cjk_ok='<d>' not in book.dialogue_tag)
    pics = shot_pictures(project, shot)
    pns = [i for i, r in enumerate(pics, 1) if r in member.look_ref_list()]
    pic_anchor = (' shown in ' + ' and '.join(f'<Picture {p}>' for p in pns)) if pns else ''
    head = f'<Subject {n}> (S{sx}), ' if n is not None else f'(S{sx}), '
    others = ([s for s in shot_subjects(project, shot)
               if s.cast is not None and s.cast.key != cut.speaker
               and s.cast.key in cut.present]
              if cut.present is not None else [])   # 只对出镜表里同框的人说
    to = f' to <Subject {others[0].n}>' if len(others) == 1 else ''
    timbre = member.timbre.strip().rstrip('.')
    delivery = f' in {timbre}' if timbre else ''
    if cut.vo:
        return (f'{head}{name}{pic_anchor} says in an off-screen voiceover'
                f'{delivery}: ')
    sync = '<Audio 1>' if project.voice_mode(shot) == 'tts_ref' else 'the speech'
    return (f'{head}{name}{pic_anchor} says{to}{delivery}, with lips moving '
            f'in sync with {sync}, ')


from ..model import cut_beats  # noqa: F401


def build_cuts(project: Project, shot: Shot) -> str:
    """把 Shot.cuts 装成 [Shot N] 序列（按 H3 指南 base-en §4.2 对齐）"""
    book: PromptBook = project.gen.prompts
    beats = cut_beats(project, shot)
    subj_n = {s.cast.key: s.n for s in shot_subjects(project, shot)
              if s.cast is not None}
    out, t = [], 0.0
    for i, c in enumerate(shot.cuts):
        fr = (c.framing or '').strip()
        act = (c.action or '').strip()
        prefix_act = False                      # 新单字段分支：代词替换后再补前缀
        single_field = False                    # 新单字段路径（开头=布景句，小写保持小写）
        if fr:
            framing = fr
            if not framing.lower().startswith(('in ', 'a ', 'the ')):
                framing = f'In the established setting, {framing}'
            if not framing.endswith('.'):
                framing += '.'
        elif act:
            framing = ''
            single_field = True
            prefix_act = not act.lower().startswith(('in ', 'a ', 'the '))
        else:
            framing = ''
        pres = None
        if c.present is not None:
            present_set = set(c.present)
            for mkey in _PH_SUBJ.findall(c.action or ''):
                if mkey != 'scene' and mkey not in present_set:
                    raise PromptError(
                        f'镜头 {shot.id} 第 {i + 1} 个机内切的动作里写了 {{sub:{mkey}}}，'
                        f'但 {mkey} 不在这个机位的出镜表 present {tuple(c.present)} 里'
                        f' → 怎么改：不在画面里的人不要写动作，画外声音或视线改用文字描述，'
                        f'或把 {mkey} 加进 present')
            labels = sorted(n for n in (subj_n[k] for k in c.present) if n is not None)
            if not labels:
                pres = 'No cast character is in this shot.'
            elif len(labels) == 1:
                pres = f'Only <Subject {labels[0]}> is in this shot.'
            else:
                pres = ' and '.join(f'<Subject {n}>' for n in labels)
                pres += ' are the only cast characters in this shot.'
        n = subj_n.get(c.speaker) if c.speaker else None
        if n is not None:
            act = re.sub(r'^(she|he|they)\b', f'<Subject {n}>', act, count=1,
                         flags=re.IGNORECASE)
        if prefix_act and act and not act.lower().startswith(('in ', 'a ', 'the ')):
            act = f'In the established setting, {act}'   # 首字符原样（小写开头=旧口径风格）
        # 通用首字母大写只用于 legacy 两字段/轮转路径；新单字段路径开头=布景句，
        # 小写开头保持小写（legacy framing 行为，「cuts to: a close-up」）
        if act and act[0].islower() and not single_field:
            act = act[0].upper() + act[1:]
        if pres is not None:
            act = (pres + ' ' + act).strip() if act else pres
        # tts_broll 段的台词是旁白配音，画面静音生成：不进 <d>，否则模型会让画面里的人开口
        has_line = bool(c.text and c.text.strip()) and project.audio_from_h3(shot)
        if has_line:
            spoken = _h3_spoken_text(c.text) if project.gen.backend == 'h3' else c.text
            d = book.dialogue_tag.format(text=spoken)
            if c.cutoff:
                d += '<cutoff>'            # 故意拖尾截断显式标注（base-en §4.4）
            spk = speaker_tag(project, shot, c) or book.speaker
        else:
            # 静音 beat：无 <d>、无说话人锚；
            # "Nobody speaks" + 环境音由 action 显式写（主体 <Subject N> 已在 action 里锚）
            d, spk = '', ''
        if i:
            out.append(book.cut_head.format(
                n=i + 1, t=f'{int(t // 60):02d}:{t % 60:06.3f}',
                framing=framing, action=act, d=d, speaker=spk))
        else:
            out.append(book.cut_first.format(framing=framing, action=act, d=d,
                                             speaker=spk))
        if c.vo:
            m = subj_n.get(c.speaker) if c.speaker else None
            if m is not None:
                out[-1] += f" while <Subject {m}>'s lips remain completely closed."
            else:
                mem = project.cast_map.get(c.speaker)
                nm = (_decl_name(mem, cjk_ok='<d>' not in book.dialogue_tag)
                      if mem else 'the speaker')
                out[-1] += f" while {nm}'s lips remain completely closed."
        if c.speaker and c.present is not None:
            # 只给出镜表里同框的听者锁嘴；没写出镜表不替作者把其他人拉进画面
            close = [k for k in c.present if k != c.speaker]
            for k, m in sorted(((k, subj_n[k]) for k in close), key=lambda kv: kv[1]):
                out[-1] += (f' <Subject {m}> keeps lips closed, reacting only '
                            f'with eyes and small gestures.')
        out[-1] = re.sub(r' {2,}', ' ', out[-1]).rstrip()   # 空 action/speaker/d 的连空格与尾空格收拢
        # beat 时长（cut_beats 唯一真源）：显式 duration 优先（逐 shot ~N seconds
        # 节奏）；否则按字数/cps 估（静音 beat=0）。总和硬闸见累加后。
        beat = beats[i]
        if c.duration is not None and has_line and project.voice_mode(shot) != 'tts_ref':
            # 配音参考的完整音轨与生成窗口由实测时长兜底，不能按 cut 预算拦截。
            rate = (float(c.cps) if c.cps else
                    (float(shot.cps) if shot.cps else max(book.cps_est, 0.1)))
            need = spoken_len(c.text) / rate
            if need > beat + 0.6:
                raise PromptError(
                    f'镜头 {shot.id} 第 {i + 1} 个机内切的台词按 {rate:g} 字/秒要念约 {need:.1f} 秒，'
                    f'超过了这个机内切的时长 {beat:.1f} 秒，最后几个字会被赶着念或截掉'
                    f' → 怎么改：加长 Cut.duration，或调小语速 cps')
        t += beat
    dur = shot_order_seconds(project, shot)
    if t > dur + 0.05 and project.voice_mode(shot) != 'tts_ref':
        raise PromptError(
            f'镜头 {shot.id} 各机内切时长加起来 {t:.1f} 秒，超过了这一镜的下单时长 {dur:.1f} 秒，'
            f'最后的台词会被赶着念或截掉'
            f' → 怎么改：调整语速 cps 或机内切时长，或把镜头拆成两镜（单镜最长 15 秒）')
    if t > 15.0 + 0.05:
        # 显式 beat 的 shot 下单=Σ beat（强制覆盖 duration_hint），原「Σ>下单」闸恒等失效，
        # 15s 上限单独兜底（static GEN.cps 已提前拦，这里是 prompt 构建期背底）
        raise PromptError(
            f'镜头 {shot.id} 各机内切时长加起来 {t:.1f} 秒，超过视频模型（H3）单镜上限 15 秒'
            f' → 怎么改：在句号处把它拆成两个镜头')
    return '\n\n'.join(out)


def expected_lines(project: Project, shot: Shot) -> list[str]:
    """这一镜的 prompt 里**应该各出现一次**的台词（复读检测的唯一口径）"""
    if shot.kind != 'talk' or not project.audio_from_h3(shot):
        return []
    if shot.cuts:
        return [c.text for c in shot.cuts]
    return [shot.text] if shot.text else []


AUDIO_REF_DEF = (
    '<Audio 1> is the complete soundtrack of this clip: a pre-recorded song segment, '
    'reused 1:1 as the final audio track. The performer sings along with <Audio 1>, '
    'the mouth movements exactly in sync with its vocals; during instrumental passages '
    'the mouth stays closed. Keep the melody, timing and lyrics of <Audio 1> unchanged; '
    'its vocals are the only vocals in the clip.')
# PromptBook.music 的默认值（model.py 同步维护）：audio_ref 段把配乐行升级成
# 「全部音乐/人声来自 <Audio 1>」（用户显式覆写过 music 则不碰）
DEFAULT_MUSIC = 'non_diegetic_music: N/A'
_TASK_HINTS = ('reference generation', 'keyframe completion', 'video editing',
               'video continuation', 'audio reuse', 'audio reference')


def _video_refs_of(shot: Shot) -> list:
    """本镜参考视频（字符串自动包成 VideoRef）——<Video N> 编号 = 列表序 1 基"""
    return [v if isinstance(v, VideoRef) else VideoRef(asset=str(v))
            for v in (shot.video_refs or ())]


def _video_ref_desc(vr: VideoRef, appears: str) -> str:
    """<Video N> 定义行里的「这个视频提供什么」（ref-en §2.3）"""
    if vr.description:
        return vr.description.strip().rstrip('.')
    if vr.role == 'edit_source':
        return f'the source video for the target video edit of {appears}'
    if vr.role == 'continuation':
        return f'the source video that {appears} continues from'
    return (f'a reference video for {appears}, providing the subject\'s body motion, '
            f'camera framing, timing and editing rhythm')


def _video_ref_retention(vr: VideoRef) -> str:
    """retention_analysis 里 <Video N> 行的关系文案（ref-en §4.1）"""
    if vr.role == 'edit_source':
        return ('the original framing, subject motion and timing are retained while '
                'the described changes are applied')
    if vr.role == 'continuation':
        return ('the subject, wardrobe, lighting and camera direction continue from '
                'where it ends')
    return ('the framing, body motion and camera movement follow it, while the '
            'setting and content are those described in this prompt')


def _video_ref_contract(shot: Shot, vrefs: list) -> str:
    """参考视频段的 detailed_description 正文契约（与 audio_ref 同机制）"""
    labels = ' and '.join(f'<Video {i}>' for i in range(1, len(vrefs) + 1))
    has_edit = any(v.role == 'edit_source' for v in vrefs)
    has_cont = any(v.role == 'continuation' for v in vrefs)
    if has_edit:
        head = (f'The target video is an edited version of {labels}: keep its original '
                f'camera framing, subject motion and timing, and apply the described '
                f'changes on top of that source footage.')
    elif has_cont:
        head = (f'The target video continues from the end of {labels}: keep the same '
                f'subject, wardrobe, lighting and camera direction, and start exactly '
                f'where the source video ends.')
    else:
        head = (f'The shot structure follows {labels}: the subject placement, body '
                f'motion, camera framing and movement timing come from the reference '
                f'video, while the appearance and content are exactly those '
                f'described here.')
    if any(v.keep_audio for v in vrefs):
        tail = (' Its synchronized audio track is reused as the final audio track of '
                'this clip.')
    else:
        tail = (' It is a visual reference only: every sound in this clip comes from '
                'the ambience, physical sounds and dialogue described here.')
    return head + tail


def _task_type(project: Project, shot: Shot, hint: str) -> str:
    """summary 段任务类型前缀（ref-en §3）：画布文件 f_talk 手写的 [xxx] 优先；
    否则按参考图角色算。有首/末帧锚必补 keyframe completion（ref-en §3：图当
    具体帧锚 = keyframe completion；数据手写前缀漏写时引擎补齐）。"""
    t = hint or 'reference generation'
    if not hint:
        vrefs = _video_refs_of(shot)
        if vrefs:
            parts: list = []
            if any(v.role == 'edit_source' for v in vrefs):
                parts.append('video editing')
            elif any(v.role == 'continuation' for v in vrefs):
                parts.append('video continuation')
            if shot.refs or any(v.role == 'reference' for v in vrefs):
                parts.append('reference generation')
            if any(v.keep_audio for v in vrefs):
                parts.append('audio reuse')
            t = ' + '.join(dict.fromkeys(parts)) or 'reference generation'
    if (shot.first_frame or shot.last_frame) and 'keyframe completion' not in t:
        t += ' + keyframe completion'
    if project.voice_mode(shot) == 'tts_ref' and 'audio reuse' not in t:
        t += ' + audio reuse'
    return f'[{t}]'


def _build_summary(project: Project, shot: Shot, subjects: list, pics: list,
                   n_shots: int, task: str, cjk_ok: bool, vrefs: list | None = None) -> str:
    """summary 段（ref-en §3：一段英文，用已定义标签，不引入新标签）。
    机器拼装：任务类型 + 主体/镜头数 + 参考图角色。"""
    cast_subs = [s for s in subjects if s.cast is not None]
    scene = next((s for s in subjects
                  if s.cast is None
                  and str(pics[s.pics[0] - 1]).startswith('scene:')), None)

    def lab(s: '_SubjectRef') -> str:
        return (f'<Subject {s.n}> ({_decl_name(s.cast, cjk_ok=cjk_ok)})'
                if s.cast else f'<Subject {s.n}>')

    where = f' in {lab(scene)}' if scene else ' in the described setting'
    has_dialogue = bool(shot.cuts or shot.text) and project.voice_mode(shot) != 'tts_broll'
    if len(cast_subs) >= 2 and present_on(shot):
        verb = ' converse' if has_dialogue else ' appear'
        core = (f'The target video is a {n_shots}-shot segment in which '
                + ' and '.join(lab(s) for s in cast_subs) + verb + where + '.')
    elif len(cast_subs) == 1:
        verb = ' speaks' if has_dialogue else ' appears without speaking'
        core = (f'The target video is a {n_shots}-shot segment in which '
                f'{lab(cast_subs[0])}{verb}{where}.')
    else:
        core = f'The target video is a {n_shots}-shot segment of the described setting.'
    roles = []
    if any(str(p).startswith('scene:') for p in pics):
        roles.append('the scene layout')
    if cast_subs:
        roles.append('the characters\' appearances')
    # 道具图 = 声明过但既不是人物/场景/帧锚的 Picture（道具不占 Subject 号）
    person_pics = {i for s in subjects for i in s.pics}
    frame_idx = {len(shot.refs) + 1, len(shot.refs) + 2}
    n_props = sum(1 for i, p in enumerate(pics, 1)
                  if i not in person_pics and i not in frame_idx
                  and not str(p).startswith('scene:'))
    if n_props:
        roles.append('the prop' if n_props == 1 else f'{n_props} props')
    role_line = 'The reference images define ' + ', '.join(roles) + '.' if roles else ''
    frame_line = ''
    if shot.first_frame:
        frame_line = f'<Picture {len(shot.refs) + 1}> is the first frame of [Shot 1].'
    elif shot.last_frame:
        frame_line = (f'<Picture {len(shot.refs) + 1}> is the last frame '
                      f'of [Shot {n_shots}].')
    parts = [task]
    if any(v.role == 'edit_source' for v in (vrefs or [])):
        idx = next(i for i, v in enumerate(vrefs, 1) if v.role == 'edit_source')
        parts.append(f'The target video is an edited version of <Video {idx}>.')
    parts.append(core)
    if role_line:
        parts.append(role_line)
    vid_roles = []
    for i, v in enumerate(vrefs or [], 1):
        if v.role == 'edit_source':
            vid_roles.append(f'<Video {i}> is the source video for the edit')
        elif v.role == 'continuation':
            vid_roles.append(f'<Video {i}> is the video the target continues from')
        else:
            vid_roles.append(f'<Video {i}> provides the framing, body motion and '
                             f'camera movement')
    if vid_roles:
        parts.append('; '.join(vid_roles) + '.')
    if frame_line:
        parts.append(frame_line)
    return ' '.join(parts)


def build_prompt(project: Project, shot: Shot, *, strict: bool = True) -> str:
    """装出这一镜的最终 prompt。Shot.prompt 非空 = 全手写，直接用（仍过校验）。"""
    book: PromptBook = project.gen.prompts
    if shot.prompt:
        text = (_h3_dialogue_prompt(shot.prompt) if project.gen.backend == 'h3'
                else shot.prompt)
    else:
        # per_kind 纯可选（放宽）：没写该段型函数 = 落回 Shot.action/Shot.prompt 逐镜显式。
        # 不再强制「每段型必须有函数」——强制共用段 = 「每分镜加前缀」的设计根源（废弃）。
        fn: Optional[Callable] = book.per_kind.get(shot.kind)
        ar = getattr(shot, 'audio_ref', None) or project.gen.audio_ref   # 有效音频参考
        vrefs = _video_refs_of(shot)                                    # 参考视频
        if shot.cuts:
            shared = (fn(project, shot) if fn else '').strip()
            if project.gen.backend == 'h3':
                shared = _h3_dialogue_prompt(shared)
            cuts_body = build_cuts(project, shot)
            body = f'{shared}\n\n{cuts_body}' if shared else cuts_body
        else:
            body = fn(project, shot) if fn else (shot.action or '')
            if fn and project.gen.backend == 'h3':
                body = _h3_dialogue_prompt(body)
        if not body:
            raise PromptError(f'镜头 {shot.id} 没有画面描述 → 怎么改：写 action（场景、机位、动作）'
                              f'或完整 prompt；已有现成素材就写 source')
        parts = [body.strip()]
        if shot.kind == 'broll' and book.broll_rules:
            parts.append(book.broll_rules.strip())   # 画布显式写的附加契约（默认不加）
        if project.voice_mode(shot) == 'tts_ref':
            if book.audio_def:
                parts.append(book.audio_def.strip())
        elif ar is not None:
            # 对唱/对口型契约：歌曲切片 1:1 复用为最终音轨（否则模型重唱/变调）
            parts.append((book.audio_ref_def or AUDIO_REF_DEF).strip())
        if vrefs:
            # 参考视频契约：画面/动作/运镜/节奏取自参考片 + 音轨归属声明
            # （官方 ref-en §5.3：<Video N> 在生效的镜头处引用）
            parts.append((book.video_ref_def or _video_ref_contract(shot, vrefs)).strip())
        if shot.kind == 'talk' and shot.text and not shot.cuts and project.audio_from_h3(shot):
            spoken = _h3_spoken_text(shot.text) if project.gen.backend == 'h3' else shot.text
            d = book.dialogue_tag.format(text=spoken)
            if shot.cutoff:
                d += '<cutoff>'            # 故意拖尾截断显式标注（base-en §4.4）
            if project.voice_mode(shot) == 'tts_ref':
                d = 'The speaker says, with lips moving in sync with <Audio 1>, ' + d
            parts.append(d)
        if getattr(shot, 'soundscape', ''):
            # 逐段 soundscape（多分镜合并口径：段级氛围，优先于 PromptBook.soundscape；
            # ref-en §6：只写持续环境声，镜头同步单发音效写进 Cut.action）
            parts.append(f'overall_soundscape: {shot.soundscape.strip()}')
        elif book.soundscape:
            parts.append(f'overall_soundscape: {book.soundscape.strip()}')
        if book.music:
            if (vrefs and any(v.keep_audio for v in vrefs)
                    and not ar and project.voice_mode(shot) != 'tts_ref'
                    and book.music.strip() == DEFAULT_MUSIC):
                # 参考视频自带音轨复用：本片音乐/人声来自它（用户覆写过配乐则不碰）
                parts.append('non_diegetic_music: N/A - all music and vocals come '
                             'from <Audio 1>.')
            elif (ar is not None
                    and project.voice_mode(shot) != 'tts_ref'
                    and book.music.strip() == DEFAULT_MUSIC):
                # audio_ref 段默认升级：全部音乐/人声来自 <Audio 1>（用户覆写过则不碰）
                parts.append('non_diegetic_music: N/A - all music and vocals come '
                             'from <Audio 1>.')
            else:
                parts.append(book.music.strip())
        parts.append(book.suffix.strip())
        text = '\n\n'.join(p for p in parts if p)

    strict_kf = getattr(shot, 'first_frame_mode', 'auto') == 'strict'
    task_hint = ''
    if book.declaration == 'auto' and not strict_kf:
        m = re.match(r'^\s*\[([A-Za-z][A-Za-z0-9 +/()-]*)\]\s*\n?(.*)$', text, re.S)
        if m and any(k in m.group(1) for k in _TASK_HINTS):
            task_hint = m.group(1).strip()
            text = m.group(2).lstrip('\n')

    opening = ('' if strict_kf else
               build_reference_declaration(project, shot, cjk_ok=_body_cjk_ok(text),
                                           task_hint=task_hint))
    if opening:
        text = opening + '\n\ndetailed_description:\n' + text

    text = resolve_ref_placeholders(project, shot, text)

    # 下单期没有 guard 的 fix= 包装：每条问题自带「怎么改」
    # 否定式召唤是 H3 提示词的毛病；其他视频模型不受影响，不拦。
    problems = ([f'{m}\n    怎么改：{_NEG_TEMPLATE}'
                 for m in check_negatives(text, where=f'镜头 {shot.id}')]
                if project.gen.backend == 'h3' else [])
    problems += [f'{m}\n    怎么改：给这类镜头单独写画面和动作，不复用口播镜头的句子'
                 for m in check_kind_leak(text, shot=shot)]
    problems += [f'{m}\n    怎么改：台词只写在 text / Cut.text 里，画面和动作描述里不要再写台词原文'
                 for m in check_dialogue_once(text, expected_lines(project, shot), shot_id=shot.id,
                                              h3=project.gen.backend == 'h3')]
    problems += [f'{m}\n    怎么改：画面和动作描述改用英文；要让人说的话只放在 <d> 里'
                 for m in check_cjk_outside_dialogue(text, shot_id=shot.id)]
    # 台词重复（复读风险）只由 PROMPT.traps 报 WARN，不挡下单
    if problems and strict:
        raise PromptError(f'镜头 {shot.id} 的提示词有 {len(problems)} 处写法会让生成出错，'
                          '改完再提交：\n  - ' + '\n  - '.join(problems)
                          + '\n  否定写法的正向改写参考：'
                          + '；'.join(f'{k} → {v}' for k, v in _NEG_FIX.items()))
    return text


def build_image_prompt(project: Project, name: str, *, strict: bool = True) -> str:
    """图片提示词原样下发。"""
    return project.image_map[name].prompt


__all__ = [
    'expected_lines','build_prompt', 'build_image_prompt',
    'build_reference_declaration', 'shot_pictures', 'shot_subjects',
    'shot_speaker_order', 'shot_subject_numbers', 'cast_shot_list',
    'speaker_tag',
    'check_negatives', 'check_kind_leak',
    'check_cjk_outside_dialogue',
    'check_dialogue_once', 'check_dialogue_repeat',
    'resolve_ref_placeholders', 'PromptError']
