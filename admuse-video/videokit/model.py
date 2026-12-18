"""画布数据契约与构造校验。"""
from __future__ import annotations

import dataclasses
import copy
import math
import re
from dataclasses import InitVar, dataclass, field
from typing import Any, Literal, NewType, Optional, Sequence

from . import packaging
from .gen.defaults import DEFAULT_IMAGE_MODEL, DEFAULT_VIDEO_MODEL

Frames = NewType('Frames', int)
Seconds = NewType('Seconds', float)

LAYER_ORDER = {'bg': 0, 'full': 10, 'overlay': 20, 'float': 30, 'hud': 40}
Layer = Literal['bg', 'full', 'overlay', 'float', 'hud']


class DataError(ValueError):
    """画布文件写错了（不是代码 bug）。消息里必须给出可操作的修法。"""


def _req(cond: bool, msg: str) -> None:
    if not cond:
        raise DataError(msg)


HL_OPEN, HL_CLOSE = '【', '】'


def parse_marks(text: str, *, where: str = 'text') -> tuple[str, tuple[tuple[int, int], ...]]:
    """剥掉 【】 高亮标记 → (干净文本, 高亮跨度 [(a, b), …]，干净文本字符偏移·半开)。"""
    if not text or (HL_OPEN not in text and HL_CLOSE not in text):
        return text, ()
    out: list[str] = []
    spans: list[tuple[int, int]] = []
    start: Optional[int] = None
    for ch in text:
        if ch == HL_OPEN:
            _req(start is None, f'{where} 高亮标记 【 嵌套/未闭合：{text!r}'
                                f'（【】 不能嵌套，整句高亮直接把整句包进一对 【】）')
            start = len(out)
        elif ch == HL_CLOSE:
            _req(start is not None, f'{where} 高亮标记 】 多余（前面没有 【）：{text!r}')
            _req(len(out) > start, f'{where} 空高亮 【】：{text!r}')
            spans.append((start, len(out)))
            start = None
        else:
            out.append(ch)
    _req(start is None, f'{where} 高亮标记 【 未闭合：{text!r}')
    return ''.join(out), tuple(spans)


@dataclass(frozen=True)
class WordAnchor:
    """词锚点：镜头内指定词第 occurrence 次出现的时刻。"""
    shot: str
    word: str
    occurrence: int = 1
    offset: Seconds = Seconds(0.0)     # 相对词起点微调（±），允许负
    edge: Literal['start', 'end'] = 'start'

    def __post_init__(self) -> None:
        _req(bool(self.shot), 'WordAnchor.shot 不能为空')
        _req(bool(self.word), f'WordAnchor({self.shot}) word 不能为空')
        _req(self.occurrence >= 1, f'WordAnchor({self.shot},{self.word}) occurrence 从 1 开始')
        _req(abs(self.offset) <= 3.0,
             f'WordAnchor({self.shot},{self.word}) offset={self.offset} 超过 ±3s；'
             f'要挪这么远说明锚错了词，换词或换 shot')


@dataclass(frozen=True)
class ShotAnchor:
    """段锚点：shot 起点 + 偏移（用于没有合适词锚的场合，如章卡压在段首）。"""
    shot: str
    offset: Seconds = Seconds(0.0)
    edge: Literal['start', 'end'] = 'start'

    def __post_init__(self) -> None:
        _req(bool(self.shot), 'ShotAnchor.shot 不能为空')


@dataclass(frozen=True)
class CutAnchor:
    """机内切边界锚点，优先使用实测切点。"""
    shot: str
    cut: int
    offset: Seconds = Seconds(0.0)
    edge: Literal['start', 'end'] = 'start'

    def __post_init__(self) -> None:
        _req(bool(self.shot), 'CutAnchor.shot 不能为空')
        _req(isinstance(self.cut, int) and self.cut >= 0,
             f'CutAnchor({self.shot}).cut 从 0 开始（第 cut+1 个机位），实际：{self.cut!r}')


Anchor = WordAnchor | ShotAnchor | CutAnchor


def word(shot: str, w: str, occurrence: int = 1, offset: float = 0.0) -> WordAnchor:
    """画布文件糖：word('S30', '奖励')"""
    return WordAnchor(shot=shot, word=w, occurrence=occurrence, offset=Seconds(offset))


def cut_at(shot: str, cut: int, edge: str = 'start', offset: float = 0.0) -> CutAnchor:
    """画布文件糖：cut_at('G1', 3) = G1 第 4 个机位（0 基）起始切点的实测位。

    edge='end' = 该机位结束；offset = 相对切点的秒级微调（±）。
    前提：该 shot 写了 cuts（机内切）且 cut < 机位数——check 期 ANCHOR.cut 校验。
    """
    _req(isinstance(cut, int), f'cut_at({shot!r}, {cut!r}) 的机位序号要是整数（0 基）')
    _req(edge in ('start', 'end'),
         f"cut_at({shot!r}, {cut!r}, {edge!r}) 的 edge 只许 'start'/'end'")
    return CutAnchor(shot=shot, cut=cut, offset=Seconds(offset), edge=edge)  # type: ignore[arg-type]


def asset_candidates(rel: str, *, repo_root, assets_root: str = '',
                     data_dir: str = '') -> list:
    """资产相对路径的查找顺序（**唯一定义处**）。

    guard 与 compile 曾各写一套：compile 认「画布文件同目录」，guard 不认，
    于是 `vk check` 报找不到、`vk render` 却跑通 —— 两套真相比找不到文件更糟。
    """
    from pathlib import Path as _P
    p = _P(rel)
    if p.is_absolute():
        return [p]
    root = _P(repo_root)
    assets = (root / assets_root) if assets_root else root
    out = [assets / rel, root / rel]
    if data_dir:
        out += [_P(data_dir) / rel, _P(data_dir).parent / rel]
    out += [root / 'assets/sfx-library' / rel, root / 'assets/bgm' / rel]
    return out


def is_url_source(src: str) -> bool:
    """Shot.source 是否远程素材（http(s) URL）。

    远程 source 不走 asset_candidates 本地解析：渲染 compile 期临时下载+归一化
    （media.fetch_url_source），渲染发布后随 run 中间产物清理（历史素材
    直引不落地工单目录）；guard 对 URL source 跳过本地存在性检查。"""
    return isinstance(src, str) and src.lower().startswith(('http://', 'https://'))


def shot_at(shot: str, edge: str = 'start', offset: float = 0.0) -> ShotAnchor:
    """画布文件糖：shot_at('S02', 'start', 0.2) = S02 段首后 0.2s。

    参数顺序按中文语序读：「哪段、哪一头、偏多少」。
    （曾把 offset/edge 写反 —— 现在写反会当场报错而不是静默算成 0。）
    """
    _req(edge in ('start', 'end'),
         f"shot_at({shot!r}, {edge!r}) 的第二个参数是边（'start'/'end'），"
         f"偏移写第三个：shot_at({shot!r}, 'start', {edge if isinstance(edge, (int, float)) else 0.2})")
    _req(isinstance(offset, (int, float)),
         f'shot_at({shot!r}, {edge!r}, {offset!r}) 的偏移要是数字（秒）')
    return ShotAnchor(shot=shot, offset=Seconds(offset), edge=edge)  # type: ignore[arg-type]


# ── CPS 模式：时长提示之外的第二种下单时长写法 ──────
#
_LATIN_WORD = re.compile(r'[A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f]+')
_VOWEL_RUN = re.compile(r'[aeiouyà-æè-ïò-öù-üÿāăąēĕėęěīĭįıōŏőœūŭůűų]+', re.I)


def spoken_len(text: str) -> float:
    """口播有效音节数（CPS 口径，单位 = 中文 1 字）：
    汉字 1.0；假名 0.7（日语按拍，语速约为汉语 1.4 倍）；韩文音节 0.8；
    拉丁词按元音组数计音节 × 0.85（西/葡偏快、英语音节偏长的折中）；数字 0.56；标点/空白不计。"""
    n = 0.0
    for w in _LATIN_WORD.findall(text or ''):
        n += 0.85 * max(1, len(_VOWEL_RUN.findall(w)))
    for ch in _LATIN_WORD.sub(' ', text or ''):
        if ch.isascii():
            if ch.isdigit():
                n += 0.56
        elif '\u3040' <= ch <= '\u30ff':
            n += 0.7
        elif '\uac00' <= ch <= '\ud7af':
            n += 0.8
        elif '\u2e80' <= ch <= '\u9fff':
            n += 1.0
    return n


def resolve_duration_hint(project, shot) -> Seconds:
    """CPS 模式 → 下单时长（唯一定义处）。

    源时长 = 字数 × speed / cps（成片语速反推源语速），夹在 [4, 15]
    —— H3 后端单任务下限/上限；下限截断时实际语速到不了目标，
    由 guard GEN.cps 提前报修法（加词/并镜/降 cps）。
    """
    speed = float(getattr(project.edit, 'speed', 1.0) or 1.0)
    src = spoken_len(shot.text) * speed / float(shot.cps)
    return Seconds(min(15.0, max(4.0, src)))


def cut_beats(project: 'Project', shot) -> list[float]:
    """按显式时长与语速目标计算逐 cut 节奏。"""
    book: 'PromptBook' = project.gen.prompts
    est_rate = max(float(book.cps_est), 0.1)
    out: list[float] = []
    for c in shot.cuts:
        has_line = bool(getattr(c, 'text', '') and c.text.strip())
        if getattr(c, 'duration', None) is not None:
            out.append(float(c.duration))
        elif getattr(c, 'cps', None):
            out.append(spoken_len(c.text) / float(c.cps) if has_line else 0.0)
        elif getattr(shot, 'cps', 0.0):
            out.append(spoken_len(c.text) / float(shot.cps) if has_line else 0.0)
        else:
            out.append(spoken_len(c.text) / est_rate if has_line else 0.0)
    return out


def shot_order_seconds(project, shot) -> float:
    """计算生成段时长，兼容 duration_hint。"""
    if shot.cuts and any(getattr(c, 'duration', None) is not None
                         or getattr(c, 'cps', None) for c in shot.cuts):
        return sum(cut_beats(project, shot))
    if shot.duration_hint is not None:
        return float(shot.duration_hint)
    if getattr(shot, 'cps', 0.0):
        return float(resolve_duration_hint(project, shot))
    return float(project.gen.duration_default)


VoiceMode = Literal['native', 'tts_broll', 'tts_ref', 'silent']

# 废弃名兼容：voice='tts' 已改名为 tts_broll（原名看不出旁白是盖在 B-roll/空镜上）。
# 旧画布/旧技能仍可编可渲（voice_mode() 归一），vk check 对旧名给 WARN 引导改名。
VOICE_ALIASES: dict[str, str] = {'tts': 'tts_broll'}


def voice_name(v: Optional[str]) -> Optional[str]:
    """声音模式名归一：废弃别名 → 现行名（None / 未知值原样返回）。"""
    return VOICE_ALIASES.get(v, v) if v else v


# 口播语种（Project.lang）：H3 台词标签语言 + 腾讯极速版 ASR 引擎。zh 保持原默认（大模型中文引擎）。
LANGS: dict[str, tuple[str, str]] = {
    'zh': ('Chinese', '16k_zh_large'), 'en': ('English', '16k_en'), 'es': ('Spanish', '16k_es'),
    'pt': ('Portuguese', '16k_pt'), 'ja': ('Japanese', '16k_ja'), 'ko': ('Korean', '16k_ko'),
    'fr': ('French', '16k_fr'), 'de': ('German', '16k_de'), 'id': ('Indonesian', '16k_id'),
    'vi': ('Vietnamese', '16k_vi'), 'th': ('Thai', '16k_th'), 'ms': ('Malay', '16k_ms'),
    'ar': ('Arabic', '16k_ar'), 'tr': ('Turkish', '16k_tr'), 'hi': ('Hindi', '16k_hi'),
}


def asr_engine(lang: str) -> str | None:
    """口播语种 → ASR 引擎；zh 返回 None = 沿用 VK_ASR_ENGINE / 默认中文大模型。"""
    return None if lang == 'zh' else LANGS[lang][1]


# 人设参考音色档案可登记的语种（人设库字段；当前内置 TTS 只用预置音色）。
VOICE_LANGS: tuple[str, ...] = ('Chinese', 'English', 'Japanese', 'Korean', 'French',
                                'German', 'Russian', 'Italian', 'Spanish', 'Portuguese')


def voice_language_default(lang: str) -> str:
    """Project.lang（zh/en/de…）→ 参考音色语种名；不在表内回退中文。"""
    return LANGS.get(lang, ('Chinese',))[0] if LANGS.get(lang, ('Chinese',))[0] in VOICE_LANGS \
        else 'Chinese'


@dataclass
class Cut:
    """同一生成段内的机位、对白与节奏；present 指定当前机位出镜角色。"""
    text: str = ''                       # 这个机位说的话（空=静音 beat：无机位台词，
                                         # action 载动作/环境音，不许带 speaker）
    action: str = ''                     # 机位+动作（单一字段，起）：首句写静态布景
    framing: str = ''                    # 【已并入 action，弃用】机位（静态布景）。
    speaker: str = ''                    # 说话人 key（=Project.cast 的 Cast.key）；
    vo: bool = False                     # 画外音（内心独白/旁白/系统音）：说话行装配画外音
    duration: Optional[Seconds] = None   # 显式 beat 时长（秒）：给了时机内切时间戳按它累加
    cps: Optional[float] = None          # 台词 cut 语速目标（字/秒）：
    cutoff: bool = False                 # 故意拖尾截断（base-en §4.4）：台词被下一说话人
                                         # 打断/在段尾有意说半句 → 引擎在 </d> 后追加 <cutoff>
    present: Optional[Sequence[str]] = None   # 本机位出镜演员（d817-v4，Cast.key 序列）：
    hl_spans: Sequence[tuple[int, int]] = ()   # 【引擎填，别手写】text 里 【】 高亮标记剥掉后的
                                         # 跨度（干净 text 字符偏移）；写法见 parse_marks 注释

    def __post_init__(self) -> None:
        self.text, _sp = parse_marks(self.text, where='Cut.text')
        self.hl_spans = tuple(self.hl_spans) + _sp
        _req(self.duration is None or float(self.duration) > 0,
             'Cut.duration 给了必须 >0（秒）')
        _req(self.cps is None or self.cps > 0, 'Cut.cps 给了必须 >0（字/秒）')
        _req(self.cps is None or bool(self.text and self.text.strip()),
             'Cut.cps 只对台词 cut 有意义（静音 beat 无台词节奏——用 duration 指定时长）')
        _req(self.cps is None or 0.5 <= self.cps <= 15,
             f'Cut.cps={self.cps} 越界（合理区间 0.5-15 字/秒；快抢话可到 ~8，参考 5-6）')
        _req(not (self.speaker and not (self.text and self.text.strip())),
             f'Cut.speaker={self.speaker!r} 给了但 text 为空 —— 静音 beat（text 空）'
             f'不能带说话人；该机位角色确实没台词就 speaker 留空，台词写进相邻开口 beat')
        _req(not (self.vo and not self.speaker),
             'Cut.vo=True 必须配 speaker（画外音也要锚发声角色/音色）')
        _req(self.present is None or
             len(set(self.present)) == len(self.present),
             f'Cut.present 有重复角色：{tuple(self.present or ())}')

# ── 转场（默认硬切；xfade 白名单 —— 只收「能掩蔽生成不一致」的 19 种）──
TRANSITIONS = frozenset({
    'fade',                                      # 均匀交叉淡化
    'fadeblack', 'fadewhite',                    # 经黑场/白场过渡
    'distance',                                  # 距离场
    'hblur',                                     # 横向模糊（最接近剪映「模糊滑动」的掩盖感）
    'smoothleft', 'smoothright', 'smoothup', 'smoothdown',       # 边缘羽化滑入（4）
    'circleopen', 'circleclose',                 # 圆形展开/收拢
    'vertopen', 'vertclose', 'horzopen', 'horzclose',           # 方向开合（4）
    'diagtl', 'diagtr', 'diagbl', 'diagbr',      # 对角线（4）
})


VIDEO_REF_MAX = 3            # 官方口径：参考视频 ≤3 段（引擎实测可收 4，按官方收紧）
VIDEO_REF_MIN_S = 2.0        # 官方/引擎硬约束：单段时长 [2, 15]s（1.08s 实测被拒）
VIDEO_REF_MAX_S = 15.0
VIDEO_REF_TOTAL_S = 15.0     # 官方：参考视频总时长 ≤15s


@dataclass
class VideoRef:
    """生成段的参考视频（Ref2VA 的 <Video N>）：动作/运镜/风格/剪辑源。

    与 `vk raw video --video-ref` 同一能力，走画布台账（抽卡/失配重抽/收货）。
    素材在提交期归一化：裁窗 → 帧率 24 → 尺寸吸 32 的倍数（256-5760）。
    """
    asset: str                                  # 参考视频（http(s) URL 或仓库根相对路径）
    start: Optional[Seconds] = None             # 源视频截取窗口（秒；不给=整段，超 15s 截前 15s）
    end: Optional[Seconds] = None               # 截取终点（秒；不给=到片尾，超 15s 截前 15s）
    role: Literal['reference', 'edit_source', 'continuation'] = 'reference'
    # reference=提供动作/运镜/节奏/风格；edit_source=整片改编（原片剪辑）；continuation=续接原片结尾
    description: str = ''                       # 这个视频提供什么（英文，写进 <Video N> 定义行；空=按 role 默认句）
    retention: Literal['fully_preserved', 'partially_preserved', 'attribute_transfer',
                       'weak_reference'] = 'fully_preserved'
    keep_audio: bool = False                    # 保留参考视频自带音轨（默认剥掉：实测带音轨会被 1:1 复用）

    def __post_init__(self) -> None:
        _req(isinstance(self.asset, str) and bool(self.asset.strip()),
             f'VideoRef.asset 必须是非空字符串（http(s) URL 或仓库根相对路径），'
             f'实际：{self.asset!r}')
        _req(not self.asset.startswith('data:'),
             'VideoRef.asset 不接受 data: URI——传 URL 或本地路径，归一化由引擎管')
        _req(self.role in ('reference', 'edit_source', 'continuation'),
             f'VideoRef.role 只能 reference/edit_source/continuation，实际：{self.role!r}')
        _req(self.retention in ('fully_preserved', 'partially_preserved',
                               'attribute_transfer', 'weak_reference'),
             f'VideoRef.retention 只能 fully_preserved/partially_preserved/'
             f'attribute_transfer/weak_reference，实际：{self.retention!r}')
        if self.start is not None:
            _req(float(self.start) >= 0,
                 f'VideoRef.start={self.start!r} 不能为负（视频文件内的秒）')
        if self.end is not None and self.start is not None:
            _req(float(self.end) > float(self.start),
                 f'VideoRef.end={self.end!r} 必须大于 start={self.start!r}'
                 f'（视频文件内切片窗口 [start, end]）')

    def window(self) -> tuple[float, Optional[float]]:
        """(start, end) 截取窗口（end=None 表示切到片尾）"""
        return (float(self.start) if self.start is not None else 0.0,
                float(self.end) if self.end is not None else None)


@dataclass
class Shot:
    """镜头的生成意图或已有素材引用。"""
    id: str
    text: str = ''                       # 口播原文（字幕的唯一真源；空=无口播段）
    prompt: str = ''                     # 完整生成提示词（写了就不再走 PromptBook 拼装）
    action: str = ''                     # 本镜场景、机位和动作；台词/参考图声明由引擎自动补齐
    cuts: Sequence['Cut'] = ()           # 机内切（同次生成内换机位，人声不断）；非空则 text 由此拼出
    kind: Literal['auto', 'talk', 'broll', 'empty', 'blank'] = 'auto'  # 默认按台词/声音与叠层用途推断，不必填写
    voice: Optional[VoiceMode] = None    # 本段声音来源；None=口播 native，空镜/B-roll silent
    speaker: str = ''                    # 本段台词的说话人（=Cast.key 或 Voice.key）：单人独白/旁白靠它定音色；
                                         # 有 cuts 时由各 Cut.speaker 逐句决定，这里不用写
    source: Optional[str] = None         # 已有素材绝对路径、相对路径（依次查 project.assets_root、仓库根、画布目录）或 http(s) URL（渲染 compile 临时下载到 work/sources 并归一化到 RenderPlan fps/size，渲染发布后随 run 中间产物自动清理，不落工单目录）；None=需生成
    start: Optional[Seconds] = None      # source 截取窗口（秒，URL 直引扩展）：仅 source 为 http(s) URL 时
    end: Optional[Seconds] = None
    refs: Sequence[str] = ()             # 参考图（Ref2VA 锚）；支持 'persona:角色名' / 'scene:场景名' 引用
    first_frame: Optional[str] = None    # 首帧图（给了 first 不给 last = I2VA；两者都给 = FL2VA）
    last_frame: Optional[str] = None     # 末帧图（只给 last = L2VA）
    first_frame_mode: Literal['auto', 'strict', 'ref'] = 'auto'
                                         # 首帧模式：auto=沿用默认 ref2va 参考图通道；strict=H3 严格首帧 fl2va（不可混普通参考图/视频/音频）；ref=显式走参考图通道
    video_refs: Sequence['VideoRef | str'] = ()  # 参考视频（Ref2VA 的 <Video N>）：动作/运镜/风格/剪辑源；
                                         # 字符串 = VideoRef(asset=str)；≤3 段、每段 2-15s、总 ≤15s
    audio_ref: Optional[AudioRef] = None # 本段音频参考覆盖（对口型/对唱，画布版 --audio-ref）：
    seed: Optional[int] = None
    duration_hint: Optional[Seconds] = None   # 仅供生成侧下单用，禁止参与时间轴计算
    cps: float = 0.0                     # 口播语速目标（字/秒，成片口径）：与 duration_hint 二选一；
    soundscape: str = ''                 # 本段 overall_soundscape 行（ref-en §6；空=PromptBook.soundscape
    headcount: str = 'auto'              # 开头申明的人数门禁行（多人口径①）：
    mute: bool = False                   # 本镜不出素材声音（直引素材的原声也跟着丢；素材本身不被改写）
    subs: Optional[bool] = None          # 后期字幕开关：None=默认（a-roll 检出内嵌字幕时 compile 自动关）；
    transition_out: str = ''             # 本镜与下一镜之间的转场（'' = 硬切默认）；种类见 TRANSITIONS
    transition_frames: int = 0           # 转场时长（帧）；0 = 用 RenderPlan.transition_frames 默认
    color: str = '#000000'               # blank 纯色保持颜色（#RRGGBB hex）；仅 kind='blank' 有意义（#000000=黑场）
    tags: Sequence[str] = ()
    note: str = ''
    cutoff: bool = False                 # 同 Cut.cutoff：无 cuts 单 take 段台词为故意拖尾截断 →
                                         # 引擎在 </d> 后追加 <cutoff>（base-en §4.4）
    hl_spans: Sequence[tuple[int, int]] = ()   # 【引擎填，别手写】字幕高亮跨度：text/各 Cut.text 里
                                         # 【】 标记剥掉后的位置（干净 text 字符偏移）；
                                         # 写法：'这口锅是【304不锈钢】的' 关键词 / '【整句】' 整句高亮
    duration: Optional[Seconds] = None  # 设计时长（秒），用于生成；渲染长度按素材实测
    subtitle_region: Optional[Sequence[float]] = None  # 单镜原位字幕：[left,top,right,bottom]，0–1 原片坐标；自动避让警示区

    def __post_init__(self) -> None:
        if self.subtitle_region is not None:
            from .subtitles import validate_region
            self.subtitle_region = validate_region(self.subtitle_region)
        cuts = []
        for i, value in enumerate(self.cuts):
            if isinstance(value, dict):
                try:
                    value = Cut(**value)
                except (TypeError, ValueError) as ex:
                    raise DataError(f'Shot({self.id}).cuts[{i}]: {ex}') from ex
            _req(isinstance(value, Cut), f'Shot({self.id}).cuts[{i}] 应为 Cut 或字段字典')
            cuts.append(value)
        self.cuts = tuple(cuts)
        if self.duration is not None:
            _req(self.duration_hint is None or self.duration_hint == self.duration,
                 f'Shot({self.id}) duration 与 duration_hint 冲突，只需写 duration 秒数')
            self.duration_hint = self.duration
        if self.cuts:
            _off, _sp = 0, []
            for c in self.cuts:
                _sp += [(a + _off, b + _off) for a, b in c.hl_spans]
                _off += len(c.text)
            object.__setattr__(self, 'hl_spans', tuple(_sp))
        else:
            _t, _sp = parse_marks(self.text, where=f'Shot({self.id}).text')
            object.__setattr__(self, 'text', _t)
            object.__setattr__(self, 'hl_spans', tuple(self.hl_spans) + _sp)
        _req(re.fullmatch(r'[A-Za-z0-9_.\-]+', self.id or ''),
             f'Shot.id={self.id!r} 只能用字母数字 _.-（要进文件名）。'
             f'用显式命名（S01 / S04b / hook2 都行）：顺序=镜头表列表顺序，'
             f'中间加镜=插一行新 id，不要重排后面编号（vault/台账/词锚全按 id 定位）')
        if self.cuts:
            _req(not self.text,
                 f'Shot({self.id}) 同时写了 cuts 和 text —— 台词只能有一个真源。'
                 f'有 cuts 时整段口播 = 各 cut.text 依次拼接（自动算，别手抄一遍）')
            object.__setattr__(self, 'text', ''.join(c.text for c in self.cuts))
        _v = voice_name(self.voice)        # 废弃名 voice='tts' 按 tts_broll 走
        self._kind_auto = self.kind == 'auto'
        if self._kind_auto:
            # 有台词且不是旁白配音 → 口播镜；旁白配音（voice='tts_broll'）盖的默认是空镜
            self.kind = ('talk' if (self.text and _v != 'tts_broll')
                         or _v in ('native', 'tts_ref') else 'empty')
        _req(self.kind in ('talk', 'broll', 'empty', 'blank'),
             f'Shot({self.id}) 的 kind={self.kind!r} 无效；一般省略，由内容自动判断')
        if self.kind == 'talk' and _v in (None, 'native'):
            # talk 段必须有台词，但 voice=None 时还不知道 Project 默认是什么，
            # 故留给 Project.__post_init__ 复核（native 要 text；tts_broll/tts_ref 由 text 折出配音句）
            pass
        if self.kind == 'broll':
            _req(not self.text or _v in (None, 'tts_broll'),
                 f'Shot({self.id}) kind=broll 的台词只能配 voice="tts_broll"（旁白盖在这段画面上）——'
                 f'B-roll 自己不出声，人声来自它盖的 talk 段')
        if self.kind == 'empty':
            _req(not self.text or _v in (None, 'tts_broll'),
                 f'Shot({self.id}) kind=empty 的台词只能配 voice="tts_broll"（旁白盖在这段画面上）')
        if self.kind == 'blank':
            _req(not self.text,
                 f'Shot({self.id}) kind=blank 不该有 text——纯色保持不说台词')
        if self.source:
            _req(self.duration_hint is None or 0 < self.duration_hint,
                 f'Shot({self.id}) duration_hint 必须 >0s（source 直引段：记录源段长度，无 15s 上限）')
        if self.start is not None or self.end is not None:
            _req(bool(self.source) and is_url_source(self.source),
                 f'Shot({self.id}) start/end 只在 source 为 http(s) URL 时有效'
                 f'（本地素材先 vk fetch --start --end 落盘再直引）')
            _s = float(self.start) if self.start is not None else 0.0
            _req(_s >= 0, f'Shot({self.id}).start 不能为负')
            if self.end is not None:
                _req(float(self.end) > _s, f'Shot({self.id}) end 必须大于 start')
        else:
            _cap = 999 if self.kind == 'blank' else 15   # blank 纯色保持不生成，无 15s 上限
            _req(self.duration_hint is None or 0 < self.duration_hint <= _cap,
                 f'Shot({self.id}) duration_hint 必须 0-{_cap}s'
                 f'（H3 后端单任务 ≤15s，超长在句号处拆；blank 保持段无上限）')
        _req(self.cps >= 0, f'Shot({self.id}) cps 不能为负')
        _req(self.headcount in ('auto', 'off'),
             f'Shot({self.id}).headcount={self.headcount!r} 只许 auto/off'
             f'（off=关人数门禁行，人群场景用）')
        if self.cps:
            _req(self.kind == 'talk',
                 f'Shot({self.id}) cps 只对 talk 口播段有意义（broll/empty 没有台词节奏）')
            _req(bool(self.text),
                 f'Shot({self.id}) cps 模式需要 text 台词才能反推时长')
            _req(self.duration_hint is None,
                 f'Shot({self.id}) duration_hint 与 cps 二选一：'
                 f'cps=给语速目标让工具反推时长；duration_hint=直接给时长')
            _req(1.0 <= self.cps <= 15,
                 f'Shot({self.id}) cps={self.cps} 越界（合理区间 1-15 字/秒；'
                 f'口播种草参考 5-6，对标片口径见样本库拆解）')
        _req(not (self.prompt and self.action),
             f'Shot({self.id}) prompt 与 action 只能写一个'
             f'（action=走 PromptBook 分叉拼装[推荐]；prompt=整段全手写）')
        if self.kind in ('broll', 'empty'):
            _req(_v in (None, 'silent', 'tts_broll'),
                 f'Shot({self.id}) kind={self.kind} 的 voice 只能是 silent（纯垫画面）'
                 f'或 tts_broll（旁白盖在空镜上）；native/tts_ref 要对口型，必须是 talk 段')
        if self.kind == 'blank':
            # blank = 纯色/黑场保持（不生成）：编译期合成 1 帧纯色 PNG 走 still 板式路径
            _req(self.duration_hint is not None and 0 < self.duration_hint,
                 f'Shot({self.id}) kind=blank 必须给 duration_hint >0s（纯色保持时长，无 15s 生成上限）')
            _req(not self.source,
                 f'Shot({self.id}) kind=blank 是纯色保持，不写 source（无素材、不生成；'
                 f'黑场/色板镜头就是为它而生的标准写法）')
            _req(not (self.refs or self.first_frame or self.last_frame),
                 f'Shot({self.id}) kind=blank 不挂 refs/first_frame/last_frame（不生成，无参考图）')
            _req(self.first_frame_mode == 'auto',
                 f'Shot({self.id}) kind=blank 是纯色保持，不能设置 first_frame_mode={self.first_frame_mode!r}')
            _req(not (self.prompt or self.action),
                 f'Shot({self.id}) kind=blank 不写 prompt/action（纯色无生成提示词；'
                 f'要氛围光/呼吸感用 Fx 叠层）')
            _req(not self.cuts,
                 f'Shot({self.id}) kind=blank 不写 cuts（纯色无机内切）')
            _req(self.start is None and self.end is None,
                 f'Shot({self.id}) kind=blank 不写 start/end（URL 直引截取字段，blank 无源）')
            _req(not self.cps,
                 f'Shot({self.id}) kind=blank 不写 cps（无台词）')
            _req(self.voice in (None, 'silent'),
                 f'Shot({self.id}) kind=blank 的 voice 只能是 silent（纯色保持无声音来源）')
            _req(re.fullmatch(r'#[0-9a-fA-F]{6}', self.color or ''),
                 f'Shot({self.id}) kind=blank 的 color 要 #RRGGBB hex（如 #000000 纯黑、'
                 f'#FFFFFF 纯白）；实际 {self.color!r}')
        if self.transition_out:
            _req(self.transition_out in TRANSITIONS,
                 f'Shot({self.id}).transition_out={self.transition_out!r} 不在白名单：'
                 f'{sorted(TRANSITIONS)}（写错名字到 concat 阶段才炸，不如现在炸）')
        _req(self.transition_frames >= 0,
             f'Shot({self.id}).transition_frames={self.transition_frames} 不能为负'
             f'（0=用 RenderPlan.transition_frames 默认；转场不写在本镜上就在 RenderPlan 全局关）')
        if self.audio_ref is not None:
            _req(self.kind != 'blank',
                 f'Shot({self.id}) kind=blank 不写 audio_ref（纯色保持无音频参考）')
            _req(not self.source,
                 f'Shot({self.id}) 写了 source 就不生成，audio_ref 无意义——删掉 audio_ref')
        self._check_video_refs()
        _req(self.first_frame_mode in ('auto', 'strict', 'ref'),
             f'镜头 {self.id} 的 first_frame_mode={self.first_frame_mode!r} 无效；'
             f'只支持 auto / strict / ref')
        if self.first_frame_mode == 'strict':
            _req(bool(self.first_frame),
                 f'镜头 {self.id} 开启了严格首帧模式（first_frame_mode="strict"），'
                 f'但没有指定首帧图（first_frame）；请提供首帧图，或改用默认模式。')
            _req(not self.refs and not self.video_refs,
                 f'镜头 {self.id} 开启了严格首帧模式，不能同时绑定普通参考图或参考视频；'
                 f'请改为普通参考图连接，或移除额外参考素材。')
            _req(self.audio_ref is None,
                 f'镜头 {self.id} 开启了严格首帧模式，不能同时绑定参考音频（audio_ref）；'
                 f'请改为普通参考图连接，或移除参考音频。')

    def _check_video_refs(self) -> None:
        """参考视频字段归一（字符串 → VideoRef）；跨字段校验见 _validate_video_refs。"""
        refs = []
        for i, v in enumerate(self.video_refs):
            if isinstance(v, str):
                v = VideoRef(asset=v)
            _req(isinstance(v, VideoRef),
                 f'Shot({self.id}).video_refs[{i}] 应为 VideoRef 或路径字符串')
            refs.append(v)
        object.__setattr__(self, 'video_refs', tuple(refs))

    def _validate_video_refs(self, backend: str) -> None:
        """跨字段校验（需要知道后端/是否帧锚）——由 Project 统一调用。"""
        refs = list(self.video_refs)
        if not refs:
            return
        _req(self.kind != 'blank',
             f'Shot({self.id}) kind=blank 是纯色保持，不写 video_refs（不生成）')
        _req(not self.source,
             f'Shot({self.id}) 写了 source 就是已有素材直引、不生成，video_refs 无意义——'
             f'删掉 video_refs（要重生成才用参考视频）')
        _req(len(refs) <= VIDEO_REF_MAX,
             f'Shot({self.id}) 挂了 {len(refs)} 段参考视频，官方上限 {VIDEO_REF_MAX} 段'
             f'（每段 2-15s、总时长 ≤{VIDEO_REF_TOTAL_S:g}s）——合并/拆镜到多个 Shot')
        _req(self.first_frame is None and self.last_frame is None,
             f'Shot({self.id}) 同时写了 video_refs 与首/末帧锚——H3 的 Ref2VA（参考）与 '
             f'FL2VA（首尾帧）是两套互斥通道（引擎按 frame_index 签名硬拒）：\n'
             f'  修法：要首帧锚就传 --first-frame/--last-frame 或 Shot.first_frame，'
             f'不要同时挂参考视频；要参考视频就把首帧图当普通 refs（成 <Picture N>）'
             f'并在 action 里声明它对齐 [Shot 1] 的开头')
        if backend != 'h3':
            _req(all(v.role == 'reference' for v in refs),
                 f'Shot({self.id}) 在 GenPlan.backend={backend!r} 下挂的参考视频只能是 '
                 f'role="reference"（动作/运镜/节奏）；整片改编的 edit_source、续接的 '
                 f'continuation 是 H3 的 Ref2VA 语义，seedance 走 vk raw video --edit（视频编辑）')


@dataclass
class ImageSpec:
    """人设、场景或道具图片的生成配置。

    优先使用以下参考图请求尺寸，不自行提高分辨率预算。
    实际输出规格由环境默认模型决定，请求尺寸不等于精确输出承诺：
      9:16 768x1376 ｜ 16:9 1376x768 ｜ 1:1 1024x1024 ｜ 3:4 896x1184 ｜ 4:3 1184x896
      2:3 832x1264 ｜ 3:2 1264x832 ｜ 4:5 912x1152 ｜ 5:4 1152x912 ｜ 21:9 1568x672
    已有素材用 file 直接引用，不重复生成；生产时省略 model。
    """
    name: str
    prompt: str = ''                     # file= 直引时可空（留作描述存档）；生成时必填
    kind: Literal['persona', 'scene', 'prop'] = 'prop'
    size: str = '768x1376'                # 默认竖版请求尺寸，实际输出规格由环境决定
    quality: Literal['low', 'medium', 'high'] = 'high'
    model: str = DEFAULT_IMAGE_MODEL      # 环境默认图片模型（vk capabilities 可查），生产时省略
    refs: Sequence[str] = ()              # i2i 参考图（路径或 'persona:xxx'）；非空即图生图
    view: Literal['plate', 'sheet'] = 'plate'
                                         # 场景图形态（拍提示词用）：
                                         # plate = 一张广角全景空景；
                                         # sheet = 多视角平铺图（一张图里多个机位，如六视角 location sheet），
                                         #   这种图只能当「布局/陈设/光线」参考，不能对模型说是广角照
    note: str = ''
    file: str = ''                        # 现成资产图直引（非空=不生成，runner adopt 入 vault）

    def __post_init__(self) -> None:
        _req(bool(self.name) and bool(re.fullmatch(r'[^\s/\\:]+', self.name or '')),
             f'ImageSpec.name={self.name!r} 不能带空格/斜杠/冒号（要进文件名与 refs 引用）')
        _req(bool(self.prompt) or self.file,
             f'ImageSpec({self.name}) prompt 不能为空（file= 直引时可空，留作描述存档）')
        _req(self.view in ('plate', 'sheet'),
             f'ImageSpec({self.name}).view={self.view!r} 只能是 plate（单张广角空景）'
             f'或 sheet（多视角平铺图）')
        m = re.fullmatch(r'(\d+)x(\d+)', self.size)
        _req(bool(m), f'ImageSpec({self.name}).size={self.size!r} 要形如 768x1376'
                     f'（推荐请求尺寸见 vk doc generation-params）')
        w, h = int(m.group(1)), int(m.group(2))          # type: ignore[union-attr]
        _req(w % 16 == 0 and h % 16 == 0,
             f'ImageSpec({self.name}).size 宽高必须被 16 整除，请改用推荐请求尺寸')
        _req(w * h >= 1024 * 1024,
             f'ImageSpec({self.name}).size 总像素须 ≥1024×1024，请改用推荐请求尺寸')


@dataclass
class PromptBook:
    """提示词共用段落与构造器。"""
    suffix: str = ''                                        # 全局尾缀（画质/镜头语言）
    # broll 段型附加契约：默认不加，确有需要时画布显式写这个字段，场景内容仍显式写在 action/per_kind。
    broll_rules: str = ''
    per_kind: dict[str, Any] = field(default_factory=dict)  # kind -> fn(project, shot) -> str
    dialogue_tag: str = '<d>[Chinese] {text}</d>'           # 台词包裹（H3 契约）
    cut_head: str = '[Shot {n}] At {t}, the shot cuts to: {framing} {action} {speaker}{d}'
    cut_first: str = '[Shot 1] {framing} {action} {speaker}{d}'
    speaker: str = '<Subject 1> says '          # Cut.speaker 空时的兜底（须自带 says）
    cps_est: float = 6.2                                    # 机内切时间戳估算用语速
    audio_def: str = ''                                     # tts_ref 段正文追加的 <Audio 1> 说明（空=不追加；申明段已写明原样复用）
    audio_ref_def: str = ''                                 # audio_ref 段（对口型/对唱）的 <Audio 1> 正文契约
                                                            #（空=用内置口径：切片 1:1 复用为完整音轨、
                                                            # 人物对唱对口型、器乐段闭嘴）
    video_ref_def: str = ''                                 # 参考视频段（Ref2VA <Video N>）的正文契约
                                                            #（空=用内置口径：画面/动作/运镜/节奏取自参考视频）
    soundscape: str = ''                                    # overall_soundscape 段（空=不写该节，需要环境声就显式写）
    music: str = 'non_diegetic_music: N/A'                  # 不要模型配乐（BGM 本工具铺）；无配乐必写 N/A（base-en §4.7，'none' 非指南值）
    declaration: str = 'auto'

    def __post_init__(self) -> None:
        _req('{text}' in self.dialogue_tag,
             'PromptBook.dialogue_tag 必须含 {text} 占位（台词注入点）')
        for k in self.per_kind:
            _req(k in ('talk', 'broll', 'empty'),
                 f'PromptBook.per_kind 未知段型 {k!r}（只有 talk/broll/empty）')


@dataclass
class AudioRef:
    """生成段的对口型或演唱音频参考。"""
    asset: str
    start: Optional[Seconds] = None
    end: Optional[Seconds] = None

    def __post_init__(self) -> None:
        _req(isinstance(self.asset, str) and bool(self.asset.strip()),
             f'AudioRef.asset 必须是非空字符串（http(s) URL 或仓库根相对路径），'
             f'实际：{self.asset!r}')
        _req(not self.asset.startswith('data:'),
             'AudioRef.asset 不接受 data: URI——传 URL 或本地路径，切片物化由引擎管')
        if self.start is not None:
            _req(float(self.start) >= 0,
                 f'AudioRef.start={self.start!r} 不能为负（音频文件内的秒）')
        if self.end is not None and self.start is not None:
            _req(float(self.end) > float(self.start),
                 f'AudioRef.end={self.end!r} 必须大于 start={self.start!r}'
                 f'（音频文件内切片窗口 [start, end]）')


@dataclass
class GenPlan:
    """生成与抽卡策略（需求 6：全留 + 可回溯/对比/回滚）。"""
    seed_base: int = 60010                # 每条达人线换基数，与既有线错开（骨架约定）
    duration_default: Seconds = Seconds(8.0)
    short_edge: int = 768                 # H3 硬约束：只接受 768（2K 会被拒）
    aspect: Optional[str] = None          # None = 视频生成画幅自动对齐成片 RenderPlan width:height（最近合法档）；显式写则优先
    steps: int = 50
    poll_timeout: Seconds = Seconds(1800.0)   # 单任务 30 分钟（SKILL 硬规定，不可更短）
    max_parallel: int = 20                # 单工单视频段并发提交；单实例容量由后端控制
    image_parallel: int = 10              # 生图波内并发上限（供应商限流 429 时自动退避重试）
    asr_parallel: int = 2                 # 单 GPU ASR 并发闸
    auto_asr: bool = True                 # 收货即 ASR（字级时间戳，编译阶段必需）
    auto_board: bool = True               # 收货即拼板（目检烧字/构图/脸一致）
    normalize_av: bool = True             # 收货即音画归一（H3 源片音频短 64-92ms，源头修）
    ref_scale: Optional[float] = None     # H3 ref2va 参考图尺寸系数（显式覆盖；透传引擎 request 级 ref_scale，
    audio_ref: Optional[AudioRef] = None  # 生成段音频参考（画布版 --audio-ref，对口型/对唱）：
    backend: str = DEFAULT_VIDEO_MODEL    # 视频生成后端：部署默认（TokenHub=h3；BYO 可覆盖）/
                                          # sd25 / sd20-fast（Seedance，BYO）
    resolution: str = '720p'              # Seedance 输出分辨率：'480p'｜'720p'｜'1080p'；h3 忽略
    prompts: PromptBook = field(default_factory=PromptBook)

    def __post_init__(self) -> None:
        _req(self.short_edge == 768, 'H3 后端只接受 short_edge=768（2K 被拒：short_edge must be 768）')
        _req(0 < self.duration_default <= 15, '视频单任务时长 ≤15s（H3/SD25 硬上限；sd25 下限 4s，短镜下单期自动 clamp）')
        _req(self.poll_timeout >= 1800,
             'poll_timeout 不得小于 1800s（SKILL 硬规定：Ref2VA 3+ 参考图排队可达 10-20 分钟）')
        _req(1 <= self.asr_parallel <= 2, 'asr_parallel 只能 1 或 2（单 GPU 显存，并发 2 已是上限）')
        _req(self.backend in ('h3', 'sd25', 'sd20-fast'),
             f"GenPlan.backend 只能 'h3'（默认）/ 'sd25' / 'sd20-fast'，实际：{self.backend!r}")
        if self.ref_scale is not None:
            _req(isinstance(self.ref_scale, (int, float)) and not isinstance(self.ref_scale, bool)
                 and float(self.ref_scale) > 0 and float(self.ref_scale) != float('inf'),
                 f'GenPlan.ref_scale 必须是正的有限数，实际：{self.ref_scale!r}')
        if self.audio_ref is not None:
            _req(self.backend == 'h3',
                 f"GenPlan.audio_ref 只有 h3 后端消费（{self.backend} 无音频参考通道）"
                 "——删掉 audio_ref 或改用 h3")
        if self.backend == 'h3' and self.aspect is not None:
            _req(self.aspect in VIDEO_ASPECT_RATIOS,
                 f"GenPlan.backend='h3' 的 aspect 只支持 21:9/16:9/4:3/1:1/3:4/9:16，实际：{self.aspect!r}")
        if self.backend in ('sd25', 'sd20-fast'):
            _req(self.resolution in ('480p', '720p', '1080p'),
                 f"GenPlan.resolution 只能 '480p'/'720p'/'1080p'，实际：{self.resolution!r}")
            if self.aspect is not None:
                _req(self.aspect in ('21:9', '16:9', '4:3', '1:1', '3:4', '9:16', 'adaptive'),
                     f"GenPlan.backend='{self.backend}' 的 aspect 只支持 21:9/16:9/4:3/1:1/3:4/9:16/adaptive，实际：{self.aspect!r}")


@dataclass
class Fx:
    """特效事件，引用公共 kind 或工单组件 tsx。"""
    id: str
    kind: str
    start: Anchor
    end: Optional[Anchor] = None
    duration: Optional[Seconds] = None   # end 缺省时用；两者必须给且只给一个
    data: dict[str, Any] = field(default_factory=dict)
    beats: dict[str, Any] = field(default_factory=dict)
    layer: Optional[Layer] = None        # 缺省用注册表的默认层（job-local kind 缺省 'overlay'）
    tsx: Optional[str] = None            # 自定义特效 '<module>::<Export>'（job-local 优先，见类 docstring）

    def __post_init__(self) -> None:
        _req(bool(self.id), 'Fx.id 不能为空')
        _req(bool(self.kind), f'Fx({self.id}).kind 不能为空')
        if self.tsx is not None:
            _req(bool(re.fullmatch(r'[A-Za-z_][A-Za-z0-9_\-]*::[A-Za-z_][A-Za-z0-9_\-]*',
                                   self.tsx or '')),
                 f"Fx({self.id}).tsx 要形如 '<module>::<Export>'（例 'j232_fx::RedArrow'，"
                 f"module = 画布文件同目录的 .jsx/.tsx 文件名去后缀）；实际：{self.tsx!r}")
        has_end, has_dur = self.end is not None, self.duration is not None
        _req(has_end != has_dur,
             f'Fx({self.id}) 必须给 end 或 duration，二者其一（给了 end={has_end} duration={has_dur}）')
        if has_dur:
            _req(self.duration > 0, f'Fx({self.id}).duration 必须 >0')
        if self.layer is not None:
            _req(self.layer in LAYER_ORDER, f'Fx({self.id}).layer={self.layer} 不认识；可选 {list(LAYER_ORDER)}')


@dataclass
class Sfx:
    """音效：播点 = 峰值对齐到锚点（模板 v3：峰值前置由引擎算，数据只给意图）。"""
    id: str
    asset: str                            # 音效库短名或路径
    at: Anchor
    gain: float = 0.5
    align: Literal['peak', 'start'] = 'peak'

    def __post_init__(self) -> None:
        _req(0 < self.gain <= 4.0, f'Sfx({self.id}).gain={self.gain} 越界（0-4）')


@dataclass
class BgmCue:
    """BGM 段：永远原速（模板 v3 铁律：BGM 永远原速，禁混音后整条加速）。"""
    asset: str
    start: Anchor | Literal['head']
    end: Anchor | Literal['tail'] = 'tail'
    level_dbfs: float = -32.0             # 垫底 -30~-34dBFS（默认更轻，人声优先）
    loop: bool = True
    crossfade: Seconds = Seconds(0.6)
    fade_in: Seconds = Seconds(0.0)       # 渐强时长（线性）；0=自动（仅段头不在片头时渐入，时长 2×crossfade）
    fade_out: Seconds = Seconds(0.0)      # 渐弱时长（线性）；0=自动（仅段尾在片尾时 1.5s 渐弱）

    def __post_init__(self) -> None:
        _req(-60 <= self.level_dbfs <= -6, f'BgmCue({self.asset}) level_dbfs={self.level_dbfs} 越界')
        _req(self.fade_in >= 0 and self.fade_out >= 0,
             f'BgmCue({self.asset}) fade_in/fade_out 必须 ≥0（0=自动渐入渐出）')


@dataclass
class EditPlan:
    """剪辑开关。全部默认关；打开即走引擎里固定的那条代码路径。"""
    trim_breath: bool = False             # 剪气口：只剪字间确认静音（ASR 保护区「字±breath_guard」
                                          # 内不能减——差集构造，洞从构造上碰不到字帧；
                                          # 保 ≥breath_keep，禁 tpad 补帧，）
    breath_min_silence: Seconds = Seconds(0.52)
    breath_keep: Seconds = Seconds(0.25)
    breath_guard: Seconds = Seconds(0.14)   # 静音段两端保护带

    trim_edges: bool = False              # 剪段落前后
    head_pad: Seconds = Seconds(0.10)     # 首字前保留
    tail_policy: Literal['source', 'silence'] = 'source'
    #：源片多长用多长；仅当尾部长静音才收「尾静音起点 + 0.6s 气口」
    tail_silence_pad: Seconds = Seconds(0.60)

    surgical_cuts: Sequence[tuple[str, float, float]] = ()   # ASR 手术剪 (shot, t0, t1) = **剪掉**这段区间
                                          # （不是保留区间；裁尾 pad 写 (设计秒, 实测秒)）

    speed: float = 1.0                    # 变速；封顶 1.25（模板 v3）
    speed_per_shot: dict[str, float] = field(default_factory=dict)
    speed_target: dict[str, float] = field(default_factory=dict)   # shot → 目标成片秒数：

    broll_snap: float = 0.4               # broll 叠加窗吸附 a-roll 切点（秒阈值； 默认开，0=关）：
                                          #   ① 开始时间优先吸附（机内切/段切换点，≤阈值取最近）
                                          #   ② 开始后结束点阈值内遇切点 → 切点在前=裁多余，在后=整体慢放延长（慢放下限 0.8x）

    duration_target: Optional[Seconds] = None  # 全片成片目标（秒），编译时提示偏差

    def __post_init__(self) -> None:
        _req(self.duration_target is None or (
                 type(self.duration_target) in (int, float)
                 and math.isfinite(self.duration_target) and self.duration_target > 0),
             'EditPlan.duration_target 必须是正数秒')
        _req(1.0 <= self.speed <= 1.25,
             f'EditPlan.speed={self.speed} 越界——变速封顶 1.25（模板 v3：setpts+atempo 封顶 1.25）')
        for s, v in self.speed_per_shot.items():
            _req(1.0 <= v <= 1.25, f'EditPlan.speed_per_shot[{s}]={v} 越界（≤1.25）')
        for s, v in self.speed_target.items():
            _req(isinstance(v, (int, float)) and 0.2 <= float(v) <= 600,
                 f'EditPlan.speed_target[{s}]={v} 要在 0.2-600s（目标成片秒数）')
        _req(self.breath_keep >= 0.15,
             f'breath_keep={self.breath_keep} 太小——气口至少保 0.15s，标准 0.25s')
        _req(0.0 <= self.broll_snap <= 1.0,
             f'EditPlan.broll_snap={self.broll_snap} 越界（0-1s 阈值；0=关吸附，默认 0.4）')


@dataclass
class SubtitlePolicy:
    """字幕策略：只有阈值旋钮，分块算法在代码里（需求 1：字幕忘记按标点和字数拆）。"""
    enabled: bool = True
    max_chars: int = packaging.SUBTITLE_MAX_CHARS   # 单行≤12 字（超了从词边界处拆）
    known_phrases: Sequence[str] = ()     # 保整的短语（数字/专名）
    # 下面这组都是 **720×1280 设计稿口径**（竖版包装规范，见 videokit.packaging）：
    # 字幕区下边线距底 400、区高 120、区宽 627、左右各 46、字号 42。
    # 画幅不是 720×1280 时由 resolved() 等比换算成成片像素（1080×1920 → ×1.5），
    # 画布一律照 720×1280 口径写，不要自己乘。
    # 横版是另一套（packaging.LANDSCAPE_SUBTITLE_*）：650×60、bottom 40、字号 36、单行 18，
    # 不走下面这组竖版默认值；SUB.policy 按画幅分别检查。
    font_size: int = packaging.SUBTITLE_FONT
    font_size_min: int = 20                # 字号按「最长行×字号≤可用宽」倒推，下限 20px
    bottom: int = packaging.SUBTITLE_BOTTOM
    side_margin: int = packaging.SIDE_MARGIN
    line_pad: Seconds = Seconds(0.15)     # 行尾余量
    min_line_dur: Seconds = Seconds(0.5)
    per_char_dur: Seconds = Seconds(0.12)
    fill_gaps: bool = True                # 连续覆盖延伸到下一行首=100% 覆盖
    highlight: Sequence[str] = ()         # 全局高亮词表（旧口径：按文本匹配，全片同词都亮，每行只亮
    suppress: Sequence[str] = ()
    suppress_dup_flower: bool = True
    # 字幕预设（一个预设 = 字形 + 配色 + 【】强调画法 + 动效），全片统一：
    # 样式定义在 fx_src/src/subtitle/substyles/<id>.ts，一个样式一个文件，id 就是这里填的值；
    # 名单、说明、强调画法与排版参数集中在 videokit/substyles.py 的 STYLES 表（`vk doc canvas` 的表由它生成）：
    #   stroke_shadow（默认）白字细黑描边柔影，强调暖黄
    #   feed        白字黑描边硬投影，强调金色渐变（亮黄→橙）黑描边、略放大弹一下（信息流在投最常见）
    #   feed_yellow 暖黄字黑描边，强调焰色渐变（橙→朱红）白内描边 + 深外描边
    #   feed_burst / feed_burst_flame  同 feed，且每行第一处强调另在字幕上方弹出倾斜大字（金 / 焰）
    #   karaoke_glow 逐字点亮：三档白（未读灰白→已读白→在读纯白微放大）+ 墨绿细描边与薄荷柔光，强调琥珀
    #   karaoke_soft 逐字点亮：三档白 + 黑描边，强调琥珀
    #   neon_green  黑字 + 荧光泛光（泛光横向绿→白→绿渐变，近字浓远处散），强调纯白
    #   stroke / stroke_hard / plate / pill / gold / plain：复刻参考片用
    #   pill_white：已停用（不在下拉、特效页与文档里），工单里写仍照常渲染
    style: str = 'stroke_shadow'
    # 说到 【】 强调时同步放的音效（vk lookup sfx --cat emphasis 里的文件名）；相邻两次至少隔 1.2 秒
    emphasis_sfx: Optional[str] = None
    emphasis_sfx_gain: float = 0.6
    # 预建字幕轨直通（legacy/GT 对齐）：JSON 列表 [{text, start, end, seg}]（帧域·全片），
    # 跳过 build_lines/finalize 分块（逐字回读仍跑）。路径相对画布文件目录或绝对。
    legacy_file: Optional[str] = None
    chunked_file: Optional[str] = None

    def __post_init__(self) -> None:
        _req(4 <= self.max_chars <= 20, f'SubtitlePolicy.max_chars={self.max_chars} 越界（4-20）')
        _req(self.font_size_min <= self.font_size, 'font_size_min 不能大于 font_size')
        _req(not (self.legacy_file and self.chunked_file),
             'SubtitlePolicy.legacy_file（定帧直通）与 chunked_file（定块自动时序）'
             '二选一——都写会互相打架')
        _req(0 < self.emphasis_sfx_gain <= 2.0,
             f'SubtitlePolicy.emphasis_sfx_gain={self.emphasis_sfx_gain} 越界（0-2）')

    def resolved(self, render: RenderPlan) -> SubtitlePolicy:
        """把 720×1280 设计稿口径的点位/字号换成这个画幅的成片像素。

        竖版按画面高等比（720×1280 → 原值、1080×1920 → ×1.5、横版不缩放）；
        出图与守卫都该用换算后的值，画布仍照设计稿口径写。
        """
        s = packaging.scale_of(render.width, render.height)
        if abs(s - 1.0) < 1e-6:
            return self
        return dataclasses.replace(
            self,
            bottom=int(round(self.bottom * s)),
            side_margin=int(round(self.side_margin * s)),
            font_size=int(round(self.font_size * s)),
            font_size_min=max(1, int(round(self.font_size_min * s))))


@dataclass
class VoiceBeat:
    """一句配音（引擎内部单位：一段台词 = 一个合成/排轴单位，不是镜头）。

    **画布不直接写它**：画布只写 Shot.text（有机内切时 = 各 Cut.text），
    工具自己按镜头/机内切折出配音句 —— native / tts / tts_ref 三种声音来源走同一份台词、
    同一条排轴代码，不做分叉。

    关键教训：**镜头切点要从台词反推**，不是先定镜头再塞台词。
    均匀压缩时间戳会把尾句挤到 6.5+ CPS，触发 H3/TTS 吞句（4 轮实验实证）。
    """
    id: str
    speaker: str                          # 对应 Cast.key 或 Voice.key
    text: str
    shot: str = ''                        # 属于哪个镜头
    hl_spans: Sequence[tuple[int, int]] = ()   # 【引擎填，别手写】text 里 【】 高亮标记剥掉后的跨度

    def __post_init__(self) -> None:
        self.text, _sp = parse_marks(self.text, where=f'配音句({self.id}).text')
        self.hl_spans = tuple(self.hl_spans) + _sp
        _req(bool(self.id) and bool(re.fullmatch(r'[A-Za-z0-9_.\-]+', self.id or '')),
             f'配音句 id={self.id!r} 只能用字母数字 _.-')
        _req(bool(self.text), f'配音句({self.id}) text 不能为空')
        _req(bool(self.speaker), f'配音句({self.id}) 必须指明 speaker')


@dataclass
class Voice:
    """一个预置音色：TokenHub MiniMax 语音（默认）或火山引擎语音（BYO）。"""
    key: str
    engine: Literal['minimax', 'volcano', ''] = ''   # 空=VK_TTS_ENGINE，再缺省 minimax
    voice_type: str = ''                  # minimax: male-qn-qingse 等；volcano: BV701_streaming 等
    speed: float = 1.0                    # 引擎内语速
    atempo: float = 1.0                   # 合成后变速（speed1.2 仍偏慢 → atempo 1.15）
    seed: int = 1024
    desc: str = ''

    def __post_init__(self) -> None:
        _req(bool(self.key), 'Voice.key 不能为空')
        if not self.engine:
            import os
            env = (os.environ.get('VK_TTS_ENGINE') or 'minimax').strip().lower()
            self.engine = env if env in ('minimax', 'volcano') else 'minimax'
        _req(self.engine in ('minimax', 'volcano'),
             f"Voice({self.key}).engine 只支持 'minimax'（TokenHub）或 'volcano'（火山，BYO）")
        _req(bool(self.voice_type),
             f'Voice({self.key}) 必须给 voice_type（MiniMax voice_id 如 male-qn-qingse，'
             f'或火山音色如 BV701_streaming）')
        _req(0.8 <= self.speed <= 1.3, f'Voice({self.key}).speed 建议 0.9-1.2（过大吐字不清）')
        _req(0.8 <= self.atempo <= 1.25,
             f'Voice({self.key}).atempo 封顶 1.25（>1.25 明显失真）')


@dataclass
class Cast:
    """角色及其形象、音色与一致性约束。"""
    key: str
    name: str
    name_en: str = ''                     # 英文别名（参考映射申明用；<d> 式 <d> 外 0 CJK
                                          # 硬约束 → 申明里不写中文名，空则回退 key）
    identity_block: str = ''              # 英文外观描述（每镜 prompt 复用 → 人物不漂）
    look_ref: str = ''                    # 主参考图（'persona:xxx' 或路径；seed 大脸）
    look_refs: Sequence[str] = ()         # 追加参考图（场景内图等，可多张）
    voice: str = ''                       # 对应 Voice.key
    voice_ref: str = ''                   # 音色参考 wav（native 段挂 ref_audio 锚住音色；
    comedy_lang: str = ''                 # 该角色的喜剧语言（短剧用）
    role: str = ''
    timbre: str = ''                      # 英文音色锚（native 多人段 subject_definitions
                                          # 里出 Their voice: …；TTS 线仍用 voice=Voice.key）

    def __post_init__(self) -> None:
        _req(bool(self.key) and bool(self.name), 'Cast 必须有 key 与 name')

    def look_ref_list(self) -> list[str]:
        """该角色全部参考图（look_ref + look_refs，去重保序）——
        「这个人的图有哪些」的唯一口径（guards/编号表/申明共用）。"""
        out: list[str] = []
        for r in (self.look_ref, *self.look_refs):
            if r and r not in out:
                out.append(r)
        return out


@dataclass
class TtsPlan:
    """配音模式的排轴策略（voice='tts_broll' 时生效）。"""
    cps: float = 6.0                      # 字/秒预算（6 可以，6.5 太快）
    lead: Seconds = Seconds(0.0)          # 句内领读（0=画面起就出声）
    shot_pad: Seconds = Seconds(0.0)      # 对白镜尾留白
    shot_min: Seconds = Seconds(0.0)      # 最短对白镜
    beat: Seconds = Seconds(0.0)          # 镜头起始静默（留给转场/特效）
    line_eq_dbfs: float = -5.5            # 逐句响度均衡目标（抹平引擎间电平差）
    limiter: float = 0.63                 # 逐句 alimiter 天花板（压爆破音）
    slow_cap: float = 0.85                # 慢放低于此倍速时提醒重新生成（配音窗口优先，不截断）
    stretch_video: bool = True            # 画面短于窗口→慢放填满（关=留黑/冻帧）

    def __post_init__(self) -> None:
        _req(3.0 <= self.cps <= 8.0,
             f'TtsPlan.cps={self.cps} 越界；实证 6.0 合适、6.5 已触发吞句（四轮实验实测）')
        _req(0.5 <= self.slow_cap < 1.0, 'slow_cap 要在 0.5-1.0（慢放提醒阈值）')


@dataclass
class AudioPlan:
    """成片混音。口播归一后与同期声、BGM 和音效混合，再做成片响度处理。

    用 BgmCue 安排音乐进出点，duck_on_fx 为指定特效压低背景音乐。
    已经混完整条音轨时可直接填 master。
    """
    # 响度口径：广告片一律「人声顶满」，这里的默认值就是拉满后的值，不需要人再调。
    # 收口走「推过真峰值 + alimiter 限幅」补齐，而不是被 TP 卡死的 linear 模式
    # （见 render/audio.py:loudnorm）。要保守口径的片子在画布里显式写 AudioPlan(loudnorm_i=…)。
    voice_target_dbfs: float = -10.0      # 口播轨 RMS 归一（人声主导，BGM/音效垫底）
    voice_gain_cap: float = 4.0           # ×4.0（≈+12dB）封顶，保证目标对偏轻的源可达
    loudnorm_i: float = -7.5              # 成片响度（音量炸弹口径：信息流广告按最响投放，峰值由链内限幅器兜住）
    loudnorm_tp: float = -0.3             # 真峰值上限（仍不削波；AAC 过冲余量在链内另外留 0.5dB）
    loudnorm_lra: float = 11.0            # 成片目标响度范围（LU）
    sfx_gain: float = 1.0                # 所有音效的全局增益倍率
    bgm: Sequence[BgmCue] = ()           # 音乐片段、进出点与音量
    duck_on_fx: Sequence[str] = ()        # 这些 fx kind 出现时 BGM 下沉
    duck_db: float = -3.0                # duck_on_fx 命中时音乐电平的变化（dB）
    amb: dict[str, str] = field(default_factory=dict)   # shot -> 环境音 wav（demucs no_vocals）
    # 素材同期声：不写（None）时按镜头类型判定——直引的外部实拍素材跟镜头自己的 mute 走
    # （mute=False 就保留原声），模型生成的无台词镜头静音。
    # 显式写 False：全片素材自带音轨一律不要（把对标/竞品素材当无声画面用时写它）；
    # 显式写 True：连生成画面的无台词段也收同期声（现场环境声、动作声）。
    # 素材本身永远原样入库（取回时不会动音轨），这只是渲染期的取舍。
    keep_source_audio: Optional[bool] = None  # None 按镜头决定，True 保留同期声，False 关闭同期声
    source_audio_dbfs: float = -22.0      # 同期声轨整体电平（按轨道 RMS 归一，不参与口播归一）
    # 整轨直通（legacy/GT 对齐）：预混好的最终音轨（人声+BGM+音效一体），原样进成片，
    # 跳过 voice/SFX/BGM/duck/loudnorm 全链路。路径相对项目 assets_root 或绝对。
    master: Optional[str] = None         # 已混好的整轨路径，直通成片

    def __post_init__(self) -> None:
        _req(-30 <= self.voice_target_dbfs <= -6, f'voice_target_dbfs={self.voice_target_dbfs} 越界')
        _req(-60 <= self.source_audio_dbfs <= -6,
             f'source_audio_dbfs={self.source_audio_dbfs} 越界（-60 到 -6 dBFS）')


# ── 标准视频画幅与比例校验（唯一真源）──
VIDEO_ASPECT_RATIOS: dict[str, tuple[int, int]] = {
    '21:9': (21, 9),
    '16:9': (16, 9),
    '4:3': (4, 3),
    '1:1': (1, 1),
    '3:4': (3, 4),
    '9:16': (9, 16),
}


def parse_aspect_ratio(aspect: str) -> tuple[int, int] | None:
    """标准画幅标签或 'W:H' → (w, h)；无法解析（如 'adaptive'）返回 None。"""
    if not isinstance(aspect, str):
        return None
    if aspect in VIDEO_ASPECT_RATIOS:
        return VIDEO_ASPECT_RATIOS[aspect]
    m = re.fullmatch(r'\s*(\d+)\s*:\s*(\d+)\s*', aspect)
    if not m:
        return None
    w, h = int(m.group(1)), int(m.group(2))
    return (w, h) if w > 0 and h > 0 else None


def aspect_mismatch_reason(dims: tuple[int, int], target_aspect: str, *,
                           shot_id: str, label: str = '首帧图') -> str | None:
    """检查图片像素尺寸与输出视频画幅是否一致（允许 ≤2px 取整误差且相对偏差 ≤2%）。"""
    target = parse_aspect_ratio(target_aspect)
    if target is None:
        return None
    w, h = int(dims[0]), int(dims[1])
    if w <= 0 or h <= 0:
        return f'镜头 {shot_id} 的{label}尺寸无效（{w}×{h}），无法匹配输出视频画幅 {target_aspect}。'
    tw, th = target
    target_ratio = tw / th
    img_ratio = w / h
    px_err = min(abs(w - h * target_ratio), abs(h - w / target_ratio))
    rel_err = abs(img_ratio - target_ratio) / target_ratio
    if px_err <= 2.0 and rel_err <= 0.02:
        return None
    g = math.gcd(w, h) or 1
    img_ar = f'{w // g}:{h // g}'
    return (f'镜头 {shot_id} 的{label}分辨率为 {w}×{h}（比例 {img_ar}），'
            f'与输出视频画幅 {target_aspect} 不一致；严格首帧模式要求参考/首帧图画幅比例必须与输出视频画幅一致，'
            f'请将输出画幅调整为与{label}一致，或先裁切{label}到 {target_aspect} 后再生成。')


# ── 分辨率白名单：竖屏/横屏 × 720p/1080p，量产口径统一 ──
# check 期 RENDER.resolution 拦设定值；渲完 OUT.resolution 拦真实产物。其余一律不出片。
ALLOWED_RESOLUTIONS = frozenset({(720, 1280), (1280, 720), (1080, 1920), (1920, 1080)})


@dataclass
class RenderPlan:
    width: int = 720
    height: int = 1280
    fps: int = 24
    crf: int = 23                         # 成片输出质量（默认 23；中间件一律 crf14 高质量过渡，不在此控制）
    preset: str = 'medium'
    workers: int = 0                      # 图形层并行；0=按容器配额自动（见 render/limits.py）
                                          # 实测 3 核下 3 个最快，12 个慢 2.6 倍且内存×3
    transition_frames: int = 8            # 转场默认时长（帧）；0.33s@24fps —— 转场是掩蔽手段不是主角
    fonts: dict[str, str] = field(default_factory=dict)   # family -> 字体文件
    background: str = '#060A13'

    def __post_init__(self) -> None:
        _req(self.fps in (24, 25, 30, 50, 60), f'fps={self.fps} 不常见；跨帧率 concat 必须逐段先转 CFR')
        _req(self.width % 2 == 0 and self.height % 2 == 0, 'yuv420p 要求宽高偶数')
        _req(2 <= self.transition_frames <= self.fps // 2,
             f'RenderPlan.transition_frames={self.transition_frames} 必须在 [2, fps//2={self.fps // 2}] —— '
             f'超半秒的转场在快节奏带货片里是拖沓（经验：转场是掩蔽手段，不是主角）')


@dataclass
class Project:
    """画布顶层配置。镜头按播放顺序排列，角色、素材、音轨和后期统一管理。"""
    title: str                            # 发布成片文件名 = V<时间戳>-<title净化>.mp4 必须 ≤255 字节
                                          #（slug ≤236 字节 ≈78 汉字；超长 vk check DELIVER.filename
                                          # 硬拦：发布 OSError 不写 manifest，前端卡「进行中」）
    shots: Sequence[Shot | dict]
    images: Sequence[ImageSpec] = ()      # 人设图/场景图/道具图（生成阶段先跑这些）
    fx: Sequence[Fx] = ()
    sfx: Sequence[Sfx] = ()
    # 仅接收旧画布输入，构造时展开到镜头；运行与序列化不保留片级声音模式。
    voice: InitVar[Optional[VoiceMode]] = None
    lang: str = 'zh'                      # 口播语种（LANGS 键）：决定台词标签 <d>[Language] 与 ASR 引擎
    voices: Sequence[Voice] = ()          # 音色表
    cast: Sequence[Cast] = ()             # 角色表（短剧必填，保人物一致性）
    tts: TtsPlan = field(default_factory=TtsPlan)
    gen: GenPlan = field(default_factory=GenPlan)
    edit: EditPlan = field(default_factory=EditPlan)
    subtitle: SubtitlePolicy = field(default_factory=SubtitlePolicy)
    audio: AudioPlan = field(default_factory=AudioPlan)
    render: RenderPlan = field(default_factory=RenderPlan)
    assets_root: str = ''                 # 素材根（相对仓库根）
    slug: str = ''                        # 展示文件命名 slug（空=从 title 净化；定名工单显式填；
                                          # 须保成片文件名 ≤255 字节，即 slug ≤236 字节）
    homophone_lut: dict[str, Sequence[tuple[str, str]]] = field(default_factory=dict)
    # shot -> [(asr原文, 目标写法)]；同音回写（字幕写回原字，）
    meta: dict[str, Any] = field(default_factory=dict)
    job: str = ''                         # 工单号（画布文件**不再填写**——

    def video_aspect(self) -> str:
        """视频生成画幅：GenPlan.aspect 显式指定优先；未指定（None）= 自动对齐成片
        RenderPlan width:height（取最近合法档）——竖屏短剧/横屏广告不写 aspect 不再出竖屏 take。"""
        if self.gen.aspect:
            return self.gen.aspect
        r = getattr(self, 'render', None)
        ratio = (r.width / r.height) if (r is not None and getattr(r, 'width', 0) and getattr(r, 'height', 0)) else 16 / 9
        want = math.log(ratio)
        return min(
            VIDEO_ASPECT_RATIOS,
            key=lambda k: abs(math.log(VIDEO_ASPECT_RATIOS[k][0] / VIDEO_ASPECT_RATIOS[k][1]) - want),
        )

    def __post_init__(self, voice: Optional[VoiceMode] = None) -> None:
        _req(self.lang in LANGS, f'Project.lang={self.lang!r} 不支持；可选 {sorted(LANGS)}')
        if self.lang != 'zh' and '[Chinese]' in self.gen.prompts.dialogue_tag:
            self.gen.prompts.dialogue_tag = self.gen.prompts.dialogue_tag.replace(
                '[Chinese]', f'[{LANGS[self.lang][0]}]')
        shots = []
        for i, value in enumerate(self.shots):
            if voice is not None:
                legacy = voice_name(voice)
                kind = value.get('kind', 'auto') if isinstance(value, dict) else value.kind
                explicit = value.get('voice') if isinstance(value, dict) else value.voice
                if explicit is None:
                    mode = ('silent' if kind == 'blank' or
                            (kind in ('broll', 'empty') and legacy != 'tts_broll') else legacy)
                    if isinstance(value, dict):
                        value = dict(value, voice=mode)
                    else:
                        value = copy.copy(value)
                        value.voice = mode
            if isinstance(value, dict):
                try:
                    value = Shot(**value)
                except (TypeError, ValueError) as ex:
                    raise DataError(f'Project.shots[{i}]: {ex}') from ex
            _req(isinstance(value, Shot), f'Project.shots[{i}] 应为 Shot 或字段字典')
            if getattr(value, '_kind_auto', False) and not value.text:
                if value.voice == 'tts_ref':
                    value.kind = 'talk'
                elif any(f.kind == 'broll' and f.data.get('shot') == value.id for f in self.fx):
                    value.kind = 'broll'
            shots.append(value)
        cast_by_key = self.cast_map
        for i, sh in enumerate(shots):
            if (sh.source or sh.kind != 'talk' or sh.prompt or sh.first_frame_mode == 'strict'
                    or self.voice_mode(sh) != 'native' or any(c.present is not None for c in sh.cuts)):
                continue
            speakers = [c.speaker for c in sh.cuts if c.text and not c.vo] if sh.cuts else [sh.speaker]
            refs = list(sh.refs)
            for key in dict.fromkeys(speakers):
                cast = cast_by_key.get(key)
                if cast and cast.look_ref and not any(r in refs for r in cast.look_ref_list()):
                    index = next((j for j, r in enumerate(refs) if r.startswith('scene:')), len(refs))
                    refs.insert(index, cast.look_ref)
            if refs != list(sh.refs):
                shots[i] = copy.copy(sh)
                shots[i].refs = tuple(refs)
        self.shots = tuple(shots)
        #：job 空=合法（load_project 派生自画布文件名 stem），只对显式填写强校验
        if self.job:
            _req(re.fullmatch(r'(?:J\d{2,4}(?:[.\-]\w+)?|vk-\d{6}-\d{4}-[0-9a-f]{4}(?:-v\d+)?)', self.job),
                 f'Project.job={self.job!r} 必须形如 J061 / J061.1 / J061-2 或 vk-yymmdd-hhmm-x4（-vN 重生成版，'
                 f'如 vk-2354-4284-v2）；一般**不用填**——从画布文件名 stem 自动派生')
        ids = [s.id for s in self.shots]
        dup = {i for i in ids if ids.count(i) > 1}
        _req(not dup, f'Shot.id 重复：{sorted(dup)}')
        _req(bool(self.shots), f'{self.job} 一个镜头都没有')
        fids = [f.id for f in self.fx]
        fdup = {i for i in fids if fids.count(i) > 1}
        _req(not fdup, f'Fx.id 重复：{sorted(fdup)}')
        sids = [s.id for s in self.sfx]
        sdup = {i for i in sids if sids.count(i) > 1}
        _req(not sdup, f'Sfx.id 重复：{sorted(sdup)}')
        inames = [i.name for i in self.images]
        idup = {i for i in inames if inames.count(i) > 1}
        _req(not idup, f'ImageSpec.name 重复：{sorted(idup)}')
        # 图引用（persona:/scene:/prop:）必须有定义 —— 早挡，别等提交时才发现参考图丢了
        img_names = set(inames)
        for sh in self.shots:
            for r in [*sh.refs, sh.first_frame, sh.last_frame]:
                if isinstance(r, str) and ':' in r and r.split(':', 1)[0] in ('persona', 'scene', 'prop'):
                    _req(r.split(':', 1)[1] in img_names,
                         f'Shot({sh.id}) 引用了未定义的图 {r!r}（在 images=[...] 里加 ImageSpec）')
        for im in self.images:
            for r in im.refs:
                if ':' in r and r.split(':', 1)[0] in ('persona', 'scene', 'prop'):
                    _req(r.split(':', 1)[1] in img_names,
                         f'ImageSpec({im.name}) 引用了未定义的图 {r!r}')
                    _req(r.split(':', 1)[1] != im.name,
                         f'ImageSpec({im.name}) 自己引用自己')
        # 参考视频（Ref2VA <Video N>）：每镜条数/帧锚互斥/后端通道
        for sh in self.shots:
            sh._validate_video_refs(self.gen.backend)
        # 严格首帧模式（H3 fl2va）：仅 h3 支持，不可混参考图/视频/音频；画幅一致性交由 vk check / Runner 校验
        for sh in self.shots:
            if sh.first_frame_mode != 'strict':
                continue
            _req(self.gen.backend == 'h3',
                 f'镜头 {sh.id} 开启了严格首帧模式，但当前视频模型 {self.gen.backend} 不支持严格首帧'
                 f'（仅 h3 支持）；请切换到 h3，或改为普通参考图连接。')
            _req(not sh.refs and not sh.video_refs,
                 f'镜头 {sh.id} 开启了严格首帧模式，不能同时绑定普通参考图或参考视频；'
                 f'请改为普通参考图连接，或移除额外参考素材。')
            _req(sh.audio_ref is None and self.gen.audio_ref is None
                 and self.voice_mode(sh) != 'tts_ref',
                 f'镜头 {sh.id} 开启了严格首帧模式，不能同时使用参考音频或配音对口型'
                 f'（audio_ref / voice="tts_ref"）；请改为普通参考图连接，或移除音频参考。')
        # 锚点引用的 shot 必须存在（早挡，别等渲染时 KeyError）
        known = set(ids)

        def _chk_anchor(fctx: str, nm: str, a) -> None:
            _req(a.shot in known, f'{fctx}.{nm} 锚到不存在的 shot {a.shot!r}')
            if isinstance(a, CutAnchor):
                sh = next((s for s in self.shots if s.id == a.shot), None)
                nc = len(sh.cuts) if sh and sh.cuts else 0
                _req(nc > a.cut, f'{fctx}.{nm} cut_at({a.shot!r}, {a.cut}) 但 {a.shot} '
                                 f'只有 {nc} 个机内切（cut 0 基）')

        for f in self.fx:
            for nm, a in [('start', f.start), ('end', f.end),
                          *[ (nm, a) for nm, a in f.beats.items()
                             if not isinstance(a, (int, float)) ]]:   # 静态相对帧节拍不参与 shot 校验
                if a is None:
                    continue
                _chk_anchor(f'Fx({f.id})', nm, a)
        for s in self.sfx:
            _chk_anchor(f'Sfx({s.id})', 'at', s.at)
        for cue in self.audio.bgm:
            for nm, a in [('start', cue.start), ('end', cue.end)]:
                if isinstance(a, str):
                    continue
                _chk_anchor(f'BgmCue({cue.asset})', nm, a)
        for sh, _ in self.edit.speed_per_shot.items():
            _req(sh in known, f'EditPlan.speed_per_shot 引用不存在的 shot {sh!r}')
        for sh, _ in self.edit.speed_target.items():
            _req(sh in known, f'EditPlan.speed_target 引用不存在的 shot {sh!r}')
        for sh, _, _ in self.edit.surgical_cuts:
            _req(sh in known, f'EditPlan.surgical_cuts 引用不存在的 shot {sh!r}')
        for sh in self.homophone_lut:
            _req(sh in known, f'homophone_lut 引用不存在的 shot {sh!r}')
        for sh in self.audio.amb:
            _req(sh in known, f'AudioPlan.amb 引用不存在的 shot {sh!r}')

        # ── 声音来源一致性（逐段可切 → 逐段校验）──
        vkeys = {v.key for v in self.voices}
        ckeys = {c.key for c in self.cast}
        tts_shots = [s for s in self.shots if self.voice_mode(s) in ('tts_broll', 'tts_ref')]
        native_shots = [s for s in self.shots if self.voice_mode(s) == 'native']

        # 空镜/B-roll 写了台词 = 旁白盖在画面上：必须是 tts_broll（否则这段既不出声又写台词）
        _bad_narr = [s.id for s in self.shots
                     if s.text and s.kind in ('broll', 'empty')
                     and self.voice_mode(s) != 'tts_broll']
        _req(not _bad_narr,
             f'镜头 {_bad_narr} 是 {[self.shot_map[i].kind for i in _bad_narr]} 且写了台词，'
             f'但这几段的 voice 不是 tts_broll —— 旁白写台词时必须写 voice="tts_broll"')

        if tts_shots:
            # 台词只有一个真源：Shot.text / Cut.text（native 段也是这么写的）。
            # 工具会把台词静默折成配音句，tts_ref 再把合成音频当 ref_audio 传给 H3。
            _narr = [s.id for s in tts_shots
                     if not s.text and not self.voice_mode(s) == 'tts_broll']
            _req(not _narr,
                 f'镜头 {_narr} 用 tts_broll/tts_ref 但没有台词——写在 Shot.text 里即可'
                 f'（工具会静默合成配音，tts_ref 再把配音当 ref_audio 传给 H3）')
            _req(bool(self.voices),
                 f'{self.job} 有 tts_broll/tts_ref 段必须给 voices=[Voice(...)]')
        for c in self.cast:
            _req(not c.voice or c.voice in vkeys,
                 f'Cast({c.key}).voice={c.voice!r} 不在 voices 里')
        for sh in self.shots:
            _req(not sh.speaker or sh.speaker in vkeys or sh.speaker in ckeys,
                 f'Shot({sh.id}).speaker={sh.speaker!r} 既不是 Voice.key 也不是 Cast.key')

        # ── 机内切说话人注册（Cut.speaker ↔ Cast.key；H3 多说话人归属硬闸）──
        for sh in self.shots:
            if not sh.cuts:
                continue
            present_on = all(c.present is not None for c in sh.cuts)
            on_screen = {c.key for c in self.cast
                         if any(r in sh.refs for r in c.look_ref_list())}
            for i, c in enumerate(sh.cuts):
                if not c.speaker:
                    continue
                _req(c.speaker in ckeys,
                     f'Shot({sh.id}) 第{i + 1}个 Cut.speaker={c.speaker!r} 未注册 —— '
                     f'必须在 Project.cast 里建 Cast(key={c.speaker!r} …)。'
                     f'说话人 id 与 <Subject N> 是两套编号：Subject 由参考图位次现算')
                m = next(mm for mm in self.cast if mm.key == c.speaker)
                # tts_broll 段的台词是旁白配音、不进视频模型，说话人不必出镜
                if (not c.vo and m.look_ref_list() and self.voice_mode(sh) != 'tts_broll'
                        and not any(r in sh.refs for r in m.look_ref_list())):
                    _req(False,
                         f'Shot({sh.id}) 第{i + 1}个 Cut.speaker={c.speaker!r} 的参考图 '
                         f'{m.look_ref_list()} 都不在本段 refs 里 —— 出镜对白请挂参考图；'
                         f'画外音请显式设 Cut(vo=True)')
            if any(c.present is not None for c in sh.cuts) and not present_on:
                _req(False, f'Shot({sh.id}) 的 Cut.present 必须段内全有或全无 '
                            f'（部分机位填了出镜表、部分没填 —— 统一逐 cut 填）')
            if present_on:
                seen_any: set = set()
                for i, c in enumerate(sh.cuts):
                    for k in c.present:
                        _req(k in ckeys,
                             f'Shot({sh.id}) 第{i + 1}个 Cut.present 含未注册角色 {k!r}')
                        mm = next(x for x in self.cast if x.key == k)
                        _req(any(r in sh.refs for r in mm.look_ref_list()),
                             f'Shot({sh.id}) 第{i + 1}个 Cut.present 含 {k!r}，但其参考图 '
                             f'{mm.look_ref_list()} 不在本段 refs —— 没挂参考图的人不能进画面'
                             f'（或把它加进 refs）')
                        seen_any.add(k)
                    if c.speaker and not c.vo:
                        _req(c.speaker in c.present,
                             f'Shot({sh.id}) 第{i + 1}个 Cut 说话人 {c.speaker!r} '
                             f'不在 present 出镜表 {tuple(c.present)} 里')
                missing = on_screen - seen_any
                _req(not missing, f'Shot({sh.id}) 角色 {sorted(missing)} 的参考图挂在本段 '
                                  f'refs 但所有 Cut.present 都没写他们 —— 参考图白挂=幽灵串脸，'
                                  f'要么写进出镜表要么从 refs 拿掉')

        # 台词真源唯一：Shot.text（有 cuts 时 = 各 cut.text 拼接）。native / tts_broll / tts_ref 同一种写法。
        for sh in self.shots:
            mode = self.voice_mode(sh)
            if mode in ('tts_broll', 'tts_ref'):
                _req(bool(sh.text),
                     f'Shot({sh.id}) voice={mode} 没有台词：写在 Shot.text 里即可'
                     f'（工具会静默合成配音；tts_ref 再把配音当 ref_audio 传给 H3）')
                _req(bool(self._speaker_of_shot(sh)),
                     f'Shot({sh.id}) voice={mode} 定不出说话人音色：写 Shot.speaker="…"'
                     f'（=Cast.key 或 Voice.key），或给这一镜写 Cut(speaker="…")；'
                     f'全片只有一个角色/音色时可以省略')
            elif mode == 'native' and sh.kind == 'talk':
                _req(bool(sh.text),
                     f'Shot({sh.id}) 是 native 原声口播段，必须有 text（口播原文）')

    # ── 便捷查询（pipeline 用）──
    @property
    def shot_map(self) -> dict[str, Shot]:
        return {s.id: s for s in self.shots}

    def talk_shots(self) -> list[Shot]:
        return [s for s in self.shots if s.kind == 'talk']

    def pending_shots(self) -> list[Shot]:
        """需要生成的段（没 source 且非 blank——blank 纯色保持编译期合成，不生成）。"""
        return [s for s in self.shots if not s.source and s.kind != 'blank']

    def timeline_shots(self) -> list[Shot]:
        """主轨镜头；被特效引用的 B-roll 只供叠窗，不占正片时长。"""
        overlays = {fx.data.get('shot') for fx in self.fx}
        return [sh for sh in self.shots
                if not (sh.kind == 'broll' and sh.id in overlays)]

    @property
    def image_map(self) -> dict[str, ImageSpec]:
        return {i.name: i for i in self.images}

    def voice_mode(self, shot: 'Shot | str') -> str:
        """声音来源只取镜头配置；未写时按镜头类型推断。"""
        sh = self.shot_map[shot] if isinstance(shot, str) else shot
        if sh.voice is not None:
            return voice_name(sh.voice)
        if sh.kind in ('broll', 'empty', 'blank'):
            return 'silent'
        return 'native'

    def audio_from_h3(self, shot: 'Shot | str') -> bool:
        """成片音轨是否就用 H3 返回的那条：native 与 tts_ref 都是。
        tts_broll 段的音轨是配音（画面静音生成），silent 段没有音轨。"""
        return self.voice_mode(shot) in ('native', 'tts_ref')

    @property
    def voice_map(self) -> dict[str, Voice]:
        return {v.key: v for v in self.voices}

    @property
    def cast_map(self) -> dict[str, Cast]:
        return {c.key: c for c in self.cast}

    def voice_of(self, speaker: str) -> Voice:
        """speaker（角色 key 或音色 key）→ 实际音色。"""
        vm = self.voice_map
        if speaker in vm:
            return vm[speaker]
        c = self.cast_map.get(speaker)
        if c and c.voice in vm:
            return vm[c.voice]
        raise DataError(f'找不到 speaker={speaker!r} 对应的音色')

    def _speaker_of_shot(self, sh: 'Shot') -> Optional[str]:
        """该段台词的说话人（用来定音色）。

        优先级：机内切里显式 speaker → Shot.speaker → 第一个机内切的出镜角色
        → 唯一带音色的 Cast → 只有一个 Cast → 只有一个 Voice（纯旁白片）。
        都定不出来就返回 None（由构造期断言报「定不出音色」）。
        """
        for c in sh.cuts:
            if c.speaker:
                return c.speaker
        if sh.speaker:
            return sh.speaker
        for c in sh.cuts:
            if c.present:
                return c.present[0]
        vm = self.voice_map
        voiced = [c.key for c in self.cast if c.voice and c.voice in vm]
        if len(voiced) == 1:
            return voiced[0]
        if len(self.cast) == 1:
            return self.cast[0].key
        if not self.cast and len(self.voices) == 1:
            return self.voices[0].key
        return None

    def beats_of(self, shot: 'Shot | str') -> list[VoiceBeat]:
        """该段的配音句：由 Shot.text / Cut.text 折出来（唯一来源）。

        有 cuts 就一个机内切一句（口播节奏按切点分），没有 cuts 整段一句；
        id 取段号（S01 → tts/S01.wav）；tts_ref 再拼成 S01.ref.wav 传给 H3 对口型。
        native 段不走配音，返回空表（它的音轨由 H3 自己出）。
        """
        sh = self.shot_map[shot] if isinstance(shot, str) else shot
        if sh is None or self.voice_mode(sh) not in ('tts_broll', 'tts_ref') or not sh.text:
            return []
        sp = self._speaker_of_shot(sh)
        if not sp:
            return []
        if sh.cuts:
            return [VoiceBeat(id=f'{sh.id}-{i + 1}', speaker=c.speaker or sp,
                              shot=sh.id, text=c.text)
                    for i, c in enumerate(sh.cuts) if c.text]
        return [VoiceBeat(id=sh.id, speaker=sp, shot=sh.id, text=sh.text)]

    def all_beats(self) -> list[VoiceBeat]:
        """全片实际要念的句子（按镜头顺序）。"""
        out: list[VoiceBeat] = []
        for sh in self.shots:
            out += self.beats_of(sh)
        return out

    @property
    def script_text(self) -> str:
        """全片口播文本（按镜头顺序拼，字幕/文案核对用）。"""
        return ''.join(self.text_of(sh) for sh in self.shots)

    def text_of(self, shot: 'Shot | str') -> str:
        """该段的口播文本（**字幕真源的唯一出口**）。

        native 段 → Shot.text；tts_broll/tts_ref 段 → 该段配音句拼接（由 Shot.text/Cut.text 折出）；
        silent → ''。
        为什么必须收口：字幕逐字回读要拿「这段应该说什么」跟字幕对表，
        若 guard 自己去读 Shot.text，tts_broll 段永远是空 → 报「字幕多字」的假警。
        """
        sh = self.shot_map[shot] if isinstance(shot, str) else shot
        mode = self.voice_mode(sh)
        if mode in ('tts_broll', 'tts_ref'):
            return ''.join(l.text for l in self.beats_of(sh))
        if mode == 'native':
            return sh.text or ''
        return ''

    def spoken_shots(self) -> list['Shot']:
        """有人声的段（native 原声 + tts/tts_ref 配音）——字幕/对齐的作用域。"""
        return [s for s in self.shots if self.text_of(s)]

    def tts_beats(self) -> list['VoiceBeat']:
        """需要合成 TTS 的句子（tts + tts_ref 段，由台词折出）。"""
        return self.all_beats()

    def mixed_voice(self) -> dict[str, list[str]]:
        """声音来源分布（doctor/报告用）。"""
        out: dict[str, list[str]] = {}
        for sh in self.shots:
            out.setdefault(self.voice_mode(sh), []).append(sh.id)
        return out

    def asdict(self) -> dict:
        return dataclasses.asdict(self)


def external_source(project: 'Project', shot: 'Shot | str') -> bool:
    """画面是不是直引的外部素材（写字面 source，不是模型生成的 take）。

    渲染前 `_inject_sources` 把 vault 的生成结果回填进 Shot.source，并把回填过的
    镜头记到 `meta['vk_gen_shots']`；所以「有 source 且不在这个名单里」= 人写进去的素材。
    """
    sh = project.shot_map[shot] if isinstance(shot, str) else shot
    if not sh.source:
        return False                       # 还没出片：这一镜由生成得来
    return sh.id not in set(project.meta.get('vk_gen_shots') or ())


def source_audio_reason(project: 'Project', shot: 'Shot | str', *, still: bool = False) -> str:
    """这一镜的**素材自带音轨**为什么不出声；该出声时返回空串（日志与检查共用一个真相）。"""
    sh = project.shot_map[shot] if isinstance(shot, str) else shot
    if still:
        return '板式静态帧不出声'
    if sh.mute:
        return '这一镜写了 mute=True'
    if project.audio_from_h3(sh):
        return ''                      # 口播那条音轨由人声轨负责，不走同期声
    keep = project.audio.keep_source_audio
    if keep is False:
        return '本片写了 AudioPlan(keep_source_audio=False)'
    if keep is True:
        return ''
    return '' if external_source(project, sh) else '模型生成的画面默认不收同期声'


def mix_source_audio(project: 'Project', shot: 'Shot | str', *, still: bool = False) -> bool:
    """这一镜的**素材自带音轨**要不要进成片（纯判定，渲染期照此取舍）。

    - 直引的外部实拍素材（URL / 本单视频）跟这一镜的 `mute` 走：不写就保留原声；
    - 模型生成的无台词段（空镜/B-roll）默认静音，要环境声写 `AudioPlan(keep_source_audio=True)`；
    - `keep_source_audio=False` 是显式全关：连外部素材的原声也不要；
    - `Shot.mute=True` 与板式静态帧永远不出声。
    """
    return not source_audio_reason(project, shot, still=still)


__all__ = [
    'Frames', 'Seconds', 'Layer', 'LAYER_ORDER', 'DataError', 'TRANSITIONS',
    'WordAnchor', 'ShotAnchor', 'CutAnchor', 'Anchor', 'word', 'shot_at', 'cut_at',
    'Shot', 'Cut', 'Fx', 'Sfx', 'BgmCue', 'EditPlan', 'SubtitlePolicy', 'parse_marks',
    'VideoRef', 'VIDEO_REF_MAX', 'VIDEO_REF_MIN_S', 'VIDEO_REF_MAX_S', 'VIDEO_REF_TOTAL_S',
    'AudioPlan', 'RenderPlan', 'Project', 'ALLOWED_RESOLUTIONS', 'mix_source_audio',
    'VIDEO_ASPECT_RATIOS', 'parse_aspect_ratio', 'aspect_mismatch_reason',
    'external_source', 'source_audio_reason',
    'ImageSpec', 'PromptBook', 'GenPlan',
    'Voice', 'Cast', 'TtsPlan', 'VoiceMode', 'asset_candidates',
    'is_url_source',
]
