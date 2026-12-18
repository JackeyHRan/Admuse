"""videokit.timeline.subtitle —— 字幕分块（需求 1 的核心：代码固定，数据只给整句）"""
from __future__ import annotations

import logging
import difflib
import re
from dataclasses import dataclass, field

from ..asr.pinyin import WORD_CHARS
from ..model import SubtitlePolicy
from .. import substyles

# jieba 惰性加载：只在真的遇到超长块时才初始化（首次 ~0.6s，别拖累每次 CLI）。
_JIEBA = None


def _jieba_cut(s: str) -> list[str]:
    global _JIEBA
    if _JIEBA is None:
        try:
            import jieba
            jieba.setLogLevel(logging.ERROR)
            _JIEBA = jieba
        except ImportError:                       # 降级：无分词器，退回原子边界
            _JIEBA = False
    if _JIEBA is False:
        return list(s)
    return _JIEBA.lcut(s)

PUNCT = '，。？！；、：,.?!;:…'   # 「…」() 省略号也是停顿切分点（软界，可跨合并）
# 句末硬界：过短孤字块合并不许跨（跨了 = 把下一句的字带上来 / 把上一句的字带下去）
HARD_PUNCT = '。！？!?'
# 配对括号：不进 PUNCT 切分表（括号不结句），只做行首/行尾禁则（split_text 第四步）
OPEN_BRACKET = '「『（《〈“‘'
CLOSE_BRACKET = '」』）》〉”’'
_DASH = '——'
_KEEP = re.compile(f'[^{WORD_CHARS}]')


def norm(s: str) -> str:
    return _KEEP.sub('', s or '')


def remove_chunk(exp: str, frag: str) -> str:
    """从原文（含标点）里删掉第一个与 frag（字幕行文本）逐字对应的原文片段"""
    if not exp or not frag:
        return exp
    n = len(exp)
    i = 0
    while i < n:
        if _NON_WORD.match(exp[i]):
            i += 1
            continue
        j = i
        for ch in frag:
            while j < n and _NON_WORD.match(exp[j]):
                j += 1
            if j >= n or exp[j] != ch:
                break
            j += 1
        else:
            return exp[:i] + exp[j:]
        i += 1
    return exp


@dataclass
class SubLine:
    """一行字幕（输出帧域）。"""
    text: str
    start: int            # 输出帧
    end: int              # 输出帧（半开）
    shot: str
    font_size: int = 42
    hl: list = field(default_factory=list)   # 高亮跨度 [[a, b), …]（行文本字符偏移；台词 【】 标记）
    full: bool = False                       # 整行高亮（行内全部文字都在 【】 里）：整行高亮色+放大
    chars: list = field(default_factory=list)  # 行内每个字符开始说出的输出帧（逐字点亮与强调音效用）
    words: list = field(default_factory=list)  # 词跨度 [[a, b), …]（行文本字符偏移；逐字点亮按词走）
    region: tuple[float, float, float, float] | None = None  # 单镜原位区域，归一化边界

    @property
    def frames(self) -> int:
        return self.end - self.start


_LATIN_RUN = re.compile(r'[A-Za-z0-9][A-Za-z0-9\-.%+/]*')

# 期望值剔除/跨度对位用：原文里的非文字字符（标点/空白），对位时跳过
_NON_WORD = re.compile(f'[^{WORD_CHARS}]')

# ── 字幕高亮（台词内联 【】 语法，解析见 model.parse_marks）─────────────
HL_FULL_SCALE = 1.08     # 整行高亮放大倍率（字号仍按可用宽封顶，不出画面、不折行）
HL_KEEP_MAX = 6.0        # ≤6 有效字且不含标点的高亮词当 KNOWN 原子保整（不被拆到两行）；
                         # 更长的（整句）不保整——长原子会逼出 1-2 字孤行（_mid_split 只能在原子界切）


def norm_spans(text: str, spans) -> list[tuple[int, int]]:
    """干净文本字符偏移的高亮跨度 → norm() 串偏移（字幕行定位都在 norm 域）。"""
    if not spans:
        return []
    idx, k = [], 0
    for ch in text:
        idx.append(k)
        if not _NON_WORD.match(ch):
            k += 1
    idx.append(k)
    return [(idx[a], idx[b]) for a, b in spans if idx[b] > idx[a]]


def hl_known(text: str, spans) -> tuple[str, ...]:
    """短高亮词（≤HL_KEEP_MAX、无切分标点）→ 追加给 split_text 的 KNOWN（保整不拆行）。"""
    out = []
    for a, b in spans or ():
        w = text[a:b].strip()
        if w and not any(c in PUNCT for c in w) and _eff_len(w) <= HL_KEEP_MAX:
            out.append(w)
    return tuple(out)


def line_marks(line_text: str, pos: int, nspans, words=()) -> tuple[list[list[int]], bool]:
    """一行字幕的高亮：(行文本字符偏移跨度 [[a, b], …], 整行高亮?)"""
    if not nspans:
        return [], False
    flags: list[bool | None] = []
    k = pos
    for ch in line_text:
        if _NON_WORD.match(ch):
            flags.append(None)
        else:
            flags.append(any(a <= k < b for a, b in nspans))
            k += 1
    kept = [f for f in flags if f is not None]
    if not any(kept):
        return [], False
    full = all(kept)
    if not full:
        w = next((w for w in words if w and w in line_text), None)
        if w:
            i = line_text.find(w)
            while i >= 0:
                for j in range(i, i + len(w)):
                    if flags[j] is not None:
                        flags[j] = True
                i = line_text.find(w, i + len(w))
    # 非文字字符：前后最近的文字字符都亮才亮
    res = [bool(f) for f in flags]
    for i, f in enumerate(flags):
        if f is None:
            prv = next((flags[j] for j in range(i - 1, -1, -1) if flags[j] is not None), False)
            nxt = next((flags[j] for j in range(i + 1, len(flags)) if flags[j] is not None), False)
            res[i] = bool(prv and nxt)
    runs: list[list[int]] = []
    for i, f in enumerate(res):
        if not f:
            continue
        if runs and runs[-1][1] == i:
            runs[-1][1] = i + 1
        else:
            runs.append([i, i + 1])
    return runs, full


def _eff_len(s: str) -> float:
    """有效字数：全宽 1.0 / 半宽 0.5（英文专名不应占满一个汉字位）。"""
    n = 0.0
    for c in s:
        if c in PUNCT:
            continue
        n += 1.0 if re.match(r'[\u2e80-\u9fff\uff00-\uffef]', c) else 0.5
    return n


def _atoms(plain: str, known: tuple[str, ...]) -> list[str]:
    """先把文本切成「原子」：KNOWN 短语 / 连续拉丁数字串 = 一个原子（不可切），其余逐字"""
    ks = sorted({k for k in known if k}, key=len, reverse=True)
    out: list[str] = []
    i = 0
    while i < len(plain):
        hit = next((k for k in ks if plain.startswith(k, i)), None)
        if hit:
            out.append(hit)
            i += len(hit)
            continue
        m = _LATIN_RUN.match(plain, i)
        if m and len(m.group()) > 1:
            out.append(m.group())
            i = m.end()
            continue
        out.append(plain[i])
        i += 1
    return out


def _word_ends(text: str) -> set[int]:
    """jieba 词边界（词尾 offset 集合）。「不能拆到词语中间」的依据。"""
    ends: set[int] = set()
    off = 0
    for w in _jieba_cut(text):
        off += len(w)
        ends.add(off)
    return ends


def _mid_split(atoms: list[str], max_chars: float) -> list[str]:
    """超长块递归对半拆：切点必须在「jieba 词界 ∩ 原子边界」上，不许拆进词语/KNOWN/英文串中间"""
    if len(atoms) < 2:
        return [''.join(atoms)] if atoms else []
    text = ''.join(atoms)
    atom_ends: set[int] = set()
    off = 0
    for a in atoms[:-1]:
        off += len(a)
        atom_ends.add(off)
    allowed = atom_ends & _word_ends(text) or atom_ends
    eff = [_eff_len(a) for a in atoms]

    def rec(lo: int, hi: int) -> list[str]:
        if lo >= hi:
            return []
        seg = ''.join(atoms[lo:hi])
        if hi - lo == 1 or sum(eff[lo:hi]) <= max_chars:
            return [seg]
        seg_total = sum(eff[lo:hi])
        cut_off = sum(len(a) for a in atoms[:lo])
        best_i, best_score = None, None
        for i in range(lo, hi - 1):
            cut_off += len(atoms[i])
            if cut_off not in allowed:
                continue
            left = sum(eff[lo:i + 1])
            right = seg_total - left
            # 两半都 ≤ max_chars 的切点优先，其次取离中线最近的
            score = abs(left - right) + (0 if left <= max_chars and right <= max_chars else 1e9)
            if best_score is None or score < best_score:
                best_i, best_score = i, score
        if best_i is None:                      # 理论不可达（多原子段必有原子界）
            best_i = (lo + hi) // 2
        return rec(lo, best_i + 1) + rec(best_i + 1, hi)

    return rec(0, len(atoms))


def split_text(line_text: str, *, max_chars: int = 12, known: tuple[str, ...] = (),
               min_chars: float = 2.0) -> list[str]:
    """纯文本分块：先按标点拆，仍 > max_chars 再从中间、词边界处拆"""
    plain = line_text.replace(_DASH, '')

    # 第一步：按标点断块 —— 标点丢弃，不进字幕文本；seps[i] = chunks[i] 之前的界标点串
    # （= 上一块之后的标点；seps[0] 为行首标点，通常 ''）——合并方向判定用，见第二步
    chunks: list[str] = []
    seps: list[str] = []
    cur = ''
    sep = ''
    for atom in _atoms(plain, known):
        if atom in PUNCT:
            if cur:
                chunks.append(cur)
                seps.append(sep)   # 当前块之前的界（即上一块之后的标点）
                sep = atom         # 本标点开启「当前块之后」的新界
                cur = ''
            else:
                sep += atom        # 行首/连续标点，挂到下一块之前
            continue
        if not atom.strip():
            if cur:
                cur += atom      # 空格跟前一个原子，不开新块（防行首空格）
            continue
        cur += atom
    if cur:
        chunks.append(cur)
        seps.append(sep)

    tol = max_chars + min_chars
    n = len(chunks)
    merged: list[str] = []
    i = 0
    while i < n:
        ck = chunks[i]
        if _eff_len(ck) < min_chars:
            prev_sep = seps[i]    # 本块之前的界标点
            next_sep = seps[i + 1] if i + 1 < n else ''
            prev_hard = i == 0 or any(c in HARD_PUNCT for c in prev_sep)
            next_hard = any(c in HARD_PUNCT for c in next_sep)
            fwd = (i + 1 < n and _eff_len(ck) + _eff_len(chunks[i + 1]) <= tol)
            bwd = (merged and _eff_len(merged[-1]) + _eff_len(ck) <= tol)
            if prev_hard:                      # 句首孤字 → 向后并（后界须软）
                if next_sep and not next_hard and fwd:
                    merged.append(ck + chunks[i + 1])
                    i += 2
                    continue
            elif next_hard:                    # 后接句末标点：默认是句尾孤字 → 向前并；
                # 但「！/？」后还有下文 = 下一句的呼语/惊叹开头（「吹干了，妈！您来看」）→ 向后并
                if next_sep and any(c in '！!？?' for c in next_sep) and fwd:
                    merged.append(ck + chunks[i + 1])
                    i += 2
                    continue
                if bwd:
                    merged[-1] += ck
                    i += 1
                    continue
            elif not next_sep:                 # 文末孤字 → 向前并
                if bwd:
                    merged[-1] += ck
                    i += 1
                    continue
            else:                              # 两侧软界：按句首语气词对待，先向后
                if fwd:
                    merged.append(ck + chunks[i + 1])
                    i += 2
                    continue
                if bwd:
                    merged[-1] += ck
                    i += 1
                    continue
        merged.append(ck)
        i += 1

    # 第三步：仍 > max_chars 的块，从中间、词边界处递归拆开
    out: list[str] = []
    for ck in merged:
        ck = ck.strip()
        if not ck:
            continue
        if _eff_len(ck) <= max_chars:
            out.append(ck)
        else:
            out.extend(t.strip() for t in _mid_split(_atoms(ck, known), max_chars) if t.strip())

    final: list[str] = []
    carry_open = ''      # 从上一行行尾让位下来的开括号（挂到本行行首输出）
    for t in out:
        t = t.strip()
        if not t:
            continue
        if carry_open:
            t = carry_open + t
            carry_open = ''
        while final and t and t[0] in CLOSE_BRACKET:
            prev = final[-1]
            if prev and prev[-1] in OPEN_BRACKET:   # 退化：…「 | 」… 互让
                t = prev[-1] + t
                final[-1] = prev[:-1]
                if not final[-1]:
                    final.pop()
                continue
            final[-1] += t[0]
            t = t[1:]
        if not t:
            continue
        pending = ''
        while t and t[-1] in OPEN_BRACKET:
            pending = t[-1] + pending
            t = t[:-1]
        carry_open = pending
        if t:
            final.append(t)
    if carry_open:          # 文末悬空开括号（残缺原文兜底）：原样收尾
        final.append(carry_open)
    return final


# 字幕预设的排版参数（强调字放大倍率、是否逐字点亮）来自样式文件的元信息，
# 视觉定义在 fx_src/src/subtitle/substyles/<id>.ts —— 一处定义，Python 直读，见 videokit.substyles。
def preset_of(policy) -> dict:
    style = getattr(policy, 'style', '') or 'stroke_shadow'
    substyles.check(style)
    return substyles.params(style)


def fit_font_size(text: str, policy: SubtitlePolicy, avail_px: int, *, scale: float = 1.0,
                  hl=()) -> int:
    """字号倒推：最长行 × 字号 ≤ 可用宽（预设会放大强调字时按放大后的宽度计）"""
    cap = int(round(policy.font_size * scale))
    big = set()
    pop = preset_of(policy)['pop']
    for a, b in hl or ():
        big.update(range(a, b))
    eff = 0.0
    for i, ch in enumerate(text):
        w = 1.0 if re.match(r'[\u2e80-\u9fff\uff00-\uffef]', ch) else 0.56
        eff += w * (pop if i in big else 1.0)
    if eff <= 0:
        return cap
    return max(policy.font_size_min, min(cap, int(avail_px / eff)))


def line_words(text: str) -> list[list[int]]:
    """行内词跨度（jieba 分词；标点自成一段，不参与点亮节奏）。"""
    out, off = [], 0
    for w in _jieba_cut(text):
        if w and not all(_NON_WORD.match(c) for c in w):
            out.append([off, off + len(w)])
        off += len(w)
    return out


def char_frames(text: str, pos: int, frame_of_norm) -> list[int]:
    """行文本每个字符的开始帧：文字字符取对齐时间，标点沿用前一个字的帧。"""
    out, k, last = [], pos, None
    for ch in text:
        if _NON_WORD.match(ch):
            out.append(last)
            continue
        last = frame_of_norm(k)
        out.append(last)
        k += 1
    first = next((f for f in out if f is not None), 0)
    return [first if f is None else f for f in out]


def chunk_script(script_text: str, *, max_chars: int = 12, known: tuple[str, ...] = (),
                  cut_ends: tuple[int, ...] = ()) -> list[str]:
    """口播文案 → 字幕块（**唯一分块入口**）。

    ``cut_ends`` = 各 Cut.text 在 script_text 里的累计字符偏移；有它就不许跨 cut 合并
    （复刻口径：一句台词一行字幕）。build_lines 出字幕、render.ocr 判「画面自带字幕」
    都用这一个函数，否则两边的「一行」不是一个东西——ocr 会把跨 cut 的两句粘成一行，
    永远盖不住画面上一行一句的烧录字，整镜被判成没有自带字幕（S01 双层字幕事故）。
    """
    if not cut_ends:
        return split_text(script_text, max_chars=max_chars, known=known)
    chunks: list[str] = []
    prev = 0
    for end in list(cut_ends) + [len(script_text)]:
        seg = script_text[prev:end]
        if seg.strip():
            chunks.extend(split_text(seg, max_chars=max_chars, known=known))
        prev = end
    return chunks


def build_lines(
    *,
    shot: str,
    script_text: str,
    align,                       # videokit.asr.words.Alignment
    framemap,                    # videokit.timeline.framemap.FrameMap
    shot_start: int,
    fps: int,
    policy: SubtitlePolicy,
    canvas_width: int,
    hl_spans=(),                 # Shot.hl_spans（台词 【】 高亮，干净文本偏移）
    cut_ends: tuple[int, ...] = (),  # 机内切台词边界（script_text 内各 Cut.text 的累计字符偏移）：
                                     # 字幕分块不许跨 cut 合并（复刻口径：一句台词一行字幕）
) -> list[SubLine]:
    """一个 shot 的文案 → 字幕行（输出帧域）。

    时间来源严格是「块首字的 ASR 字帧」→ 过 FrameMap LUT → 加段偏移。
    """
    if not policy.enabled or not script_text.strip():
        return []
    known = tuple(policy.known_phrases) + hl_known(script_text, hl_spans)
    chunks = chunk_script(script_text, max_chars=policy.max_chars, known=known,
                          cut_ends=cut_ends)
    nspans = norm_spans(script_text, hl_spans)
    avail = canvas_width - 2 * policy.side_margin
    out: list[SubLine] = []
    cursor = 0        # 文案 norm 串里的游标（保证块时间单调）
    script_norm = norm(script_text)
    for ck in chunks:
        bare = norm(ck)
        if not bare:
            continue
        pos = script_norm.find(bare, cursor)
        if pos < 0:
            pos = cursor
        cursor = pos + len(bare)
        t0, _ = align.time_of_char(pos)
        _, t1 = align.time_of_char(pos + len(bare) - 1)
        f0 = shot_start + framemap.map_time(t0, fps)
        f1 = shot_start + framemap.map_time(t1 + float(policy.line_pad), fps)
        # 行时长下限
        min_f = max(int(round(float(policy.min_line_dur) * fps)),
                    int(round(len(bare) * float(policy.per_char_dur) * fps)))
        f1 = max(f1, f0 + min_f)
        hl, full = line_marks(ck, pos, nspans, tuple(policy.highlight))
        chars = char_frames(
            ck, pos,
            lambda k: shot_start + framemap.map_time(align.time_of_char(k)[0], fps))
        out.append(SubLine(text=ck, start=f0, end=f1, shot=shot,
                           font_size=fit_font_size(ck, policy, avail,
                                                   scale=HL_FULL_SCALE if full else 1.0,
                                                   hl=() if full else hl),
                           hl=hl, full=full, chars=chars, words=line_words(ck)))
    return out


def emphasis_frames(lines: list[SubLine], *, fps: int, min_gap_s: float = 1.2) -> list[tuple[int, str]]:
    """强调词开始说出的帧（每个 【】 跨度取首字；整行强调取行首），相邻两次至少隔 min_gap_s。"""
    hits: list[tuple[int, str]] = []
    for ln in lines:
        spans = [[0, len(ln.text)]] if ln.full else (ln.hl or [])
        for a, b in spans:
            f = ln.chars[a] if ln.chars and a < len(ln.chars) else ln.start
            hits.append((max(ln.start, f), ln.text[a:b]))
    hits.sort()
    out: list[tuple[int, str]] = []
    for f, t in hits:
        if not out or f - out[-1][0] >= min_gap_s * fps:
            out.append((f, t))
    return out


def finalize(lines: list[SubLine], *, total_frames: int, policy: SubtitlePolicy) -> list[SubLine]:
    """全局排序 + 钳制 + 补缝（排序后钳制；连续覆盖不留缝）。"""
    if not lines:
        return []
    lines = sorted(lines, key=lambda x: (x.start, x.end))
    # 1) 单调化：后一行起点不得早于前一行起点
    for i in range(1, len(lines)):
        if lines[i].start < lines[i - 1].start:
            lines[i].start = lines[i - 1].start
    # 2) 不重叠：前一行终点钳到后一行起点
    for i in range(len(lines) - 1):
        nxt = lines[i + 1].start
        if lines[i].end > nxt:
            lines[i].end = max(lines[i].start + 1, nxt)
    # 3) 补缝：同 shot 相邻行之间的空隙补给前一行
    if policy.fill_gaps:
        for i in range(len(lines) - 1):
            if lines[i + 1].shot == lines[i].shot and lines[i].end < lines[i + 1].start:
                lines[i].end = lines[i + 1].start
    # 4) 钳到片长
    out = []
    for ln in lines:
        ln.start = max(0, min(ln.start, total_frames - 1))
        ln.end = max(ln.start + 1, min(ln.end, total_frames))
        out.append(ln)
    return out


def edit_iou(a: str, b: str) -> float:
    """编辑距离 IoU（0-1）＝ 1 − levenshtein(a,b) / max(len(a),len(b))"""
    a, b = a or '', b or ''
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return 1.0 - prev[-1] / max(len(a), len(b))


def iou_frames(a0: int, a1: int, b0: int, b1: int) -> float:
    """两个帧区间 [a0,a1)×[b0,b1) 的交并比（IoU，0-1；不相交=0）。"""
    inter = min(a1, b1) - max(a0, b0)
    if inter <= 0:
        return 0.0
    union = (a1 - a0) + (b1 - b0) - inter
    return inter / union if union > 0 else 0.0


def dedup_flower_subs(
    subs: list[SubLine],
    flower_windows: list[tuple[int, int, str]],
    *,
    cover_thr: float = 0.7,
    text_thr: float = 0.7,
) -> tuple[list[SubLine], list[SubLine]]:
    """花字同屏去重：花字文本与字幕行**同文/近同文**且花字窗口"""
    keep: list[SubLine] = []
    dropped: list[SubLine] = []
    windows = [(f0, f1, norm(t)) for f0, f1, t in flower_windows if norm(t)]
    for ln in subs:
        t = norm(ln.text)
        dur = ln.end - ln.start
        dup = bool(t) and dur > 0 and any(
            (t == ft or edit_iou(t, ft) > text_thr)
            and (min(ln.end, f1) - max(ln.start, f0)) / dur > cover_thr
            for f0, f1, ft in windows)
        (dropped if dup else keep).append(ln)
    return keep, dropped


def verbatim_check(script_by_shot: dict[str, str], lines: list[SubLine]) -> list[str]:
    """逐字回读：每个 shot 的字幕拼接（去标点）必须 == 口播原文（去标点）"""
    bad: list[str] = []
    by_shot: dict[str, list[SubLine]] = {}
    for ln in lines:
        by_shot.setdefault(ln.shot, []).append(ln)
    for shot, text in script_by_shot.items():
        want = norm(text)
        if not want:
            continue
        got = norm(''.join(l.text for l in sorted(by_shot.get(shot, []), key=lambda x: x.start)))
        if want == got:
            continue
        ops = [op for op in difflib.SequenceMatcher(None, want, got).get_opcodes() if op[0] != 'equal']
        ins_runs = [got[j1:j2] for tag, i1, i2, j1, j2 in ops if tag == 'insert']
        tolerant = (
            all(tag == 'insert' for tag, *_ in ops)          # 无吞字/换字/错序
            and all(len(r) <= 3 for r in ins_runs)           # 单处 ≤3 字
            and sum(len(r) for r in ins_runs) <= 6)          # 累计 ≤6 字
        if tolerant:
            continue
        _op = {'replace': '换字', 'delete': '漏字', 'insert': '多字'}
        diff = [f'{_op.get(t, t)}「{want[a:b]}」→「{got[c:d]}」'
                for t, a, b, c, d in ops]
        bad.append(f'镜头 {shot} 的字幕和文案对不上：{"；".join(diff[:4])}')
    return bad


__all__ = ['SubLine', 'split_text', 'build_lines', 'finalize', 'verbatim_check', 'fit_font_size', 'norm',
           'iou_frames', 'edit_iou', 'dedup_flower_subs', 'remove_chunk',
           'HL_FULL_SCALE', 'norm_spans', 'hl_known', 'line_marks', 'line_words', 'char_frames',
           'preset_of', 'emphasis_frames']
