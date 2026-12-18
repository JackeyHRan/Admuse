"""videokit.asr.pinyin —— 拼音注音 + 同音字判定（需求 7）"""
from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass, field
from itertools import groupby
from typing import Iterable, Literal

from pypinyin import Style, lazy_pinyin

from .cn2an import an2cn, normalize_with_offsets, numeric_separator

Verdict = Literal['same_exact', 'same_toneless', 'near', 'diff', 'erhua']

# 音近等价类（中文方言常见混淆；武汉/南方口音尤甚 —— P04-1 是武汉人设）
_NEAR_INITIALS = [{'z', 'zh'}, {'c', 'ch'}, {'s', 'sh'}, {'n', 'l'}, {'f', 'h'}, {'r', 'l'}]
_NEAR_FINALS = [{'an', 'ang'}, {'en', 'eng'}, {'in', 'ing'}, {'ian', 'iang'},
                {'uan', 'uang'}, {'un', 'ong'}, {'ai', 'ei'}, {'ie', 'ue'}]

_HAN = re.compile(r'[\u4e00-\u9fff]')
# 有效字：汉字 + 日文假名 + 韩文 + 拉丁（含西/葡/法等带重音字母）+ 数字；海外口播的词锚/对位/字幕同口径
WORD_CHARS = ('\u3400-\u4dbf\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af'
              'A-Za-z\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u024f0-9')
_KEEP = re.compile(f'[^{WORD_CHARS}]')


def norm(s: str) -> str:
    """规范化：只留汉字/字母/数字（与 build_timeline 的 norm 同口径）。"""
    return _KEEP.sub('', s or '')


def annotate(text: str, *, tone: bool = True) -> list[str]:
    """逐字注音"""
    out: list[str] = []
    for ch in text:
        if _HAN.match(ch):
            style = Style.TONE if tone else Style.NORMAL
            py = lazy_pinyin(ch, style=style, errors='default')
            out.append(py[0] if py else ch)
        else:
            out.append(ch.lower())
    return out


def _split(syl: str) -> tuple[str, str]:
    """拼音音节 → (声母, 韵母)。零声母返回 ('', 韵母)。"""
    for ini in ('zh', 'ch', 'sh', 'b', 'p', 'm', 'f', 'd', 't', 'n', 'l',
                'g', 'k', 'h', 'j', 'q', 'x', 'r', 'z', 'c', 's', 'y', 'w'):
        if syl.startswith(ini):
            return ini, syl[len(ini):]
    return '', syl


def _near(a: str, b: str, classes: list[set[str]]) -> bool:
    return any(a in c and b in c for c in classes)


def compare_syllable(a: str, b: str) -> Verdict:
    """单音节比较（入参可以是汉字或拼音音节）。"""
    if _HAN.match(a):
        a = annotate(a)[0]
    if _HAN.match(b):
        b = annotate(b)[0]
    if a == b:
        return 'same_exact'
    na, nb = _toneless(a), _toneless(b)
    if na == nb:
        return 'same_toneless'
    ia, fa = _split(na)
    ib, fb = _split(nb)
    if (ia == ib and _near(fa, fb, _NEAR_FINALS)) or (fa == fb and _near(ia, ib, _NEAR_INITIALS)):
        return 'near'
    return 'diff'


_TONE_MAP = str.maketrans(
    'āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜüńňǹ',
    'aaaaeeeeiiiioooouuuuvvvvvnnn')


def _toneless(syl: str) -> str:
    return syl.translate(_TONE_MAP)


def _literal_key(text: str) -> str:
    """忽略口播普通标点，保留小数、百分比、符号及相邻数字间的分隔。"""
    text = unicodedata.normalize('NFKC', text or '').replace('−', '-').lower()
    return ''.join(char for i, char in enumerate(text)
                   if norm(char) or char in '%+-/~¥'
                   or char == '.' and numeric_separator(text, i)
                   or not char.isalnum() and i and text[i - 1].isdigit()
                   and text[i + 1:i + 2].isdigit())


_NUMERIC_PREFIX = re.compile(r'[+\-]?[0-9]+(?:\.[0-9]+|/[0-9]+)?(?:~[+\-]?[0-9]+(?:\.[0-9]+|/[0-9]+)?)?')


def _spoken_keys(tokens: list[tuple[str, int, int]]) -> list[tuple[str, str]]:
    """数值仍精确比较，计量单位/量词沿用无声调拼音比较。"""
    keys = []
    for value, _, _ in tokens:
        normalized = normalize_with_offsets(value)[0]
        number = _NUMERIC_PREFIX.match(normalized)
        if number:
            keys.append(('number', number.group()))
            keys.extend(('syllable', syllable) for syllable in annotate(normalized[number.end():], tone=False))
        else:
            keys.extend(('syllable', syllable) for syllable in annotate(value, tone=False))
    return keys


def _comparison_tokens(text: str) -> list[tuple[str, int, int]]:
    """数字/数量按完整词对齐；普通文字保持逐字及原文位置。"""
    normalized, offsets = normalize_with_offsets(text or '')
    tokens = []
    for (start, end), group in groupby(zip(normalized, offsets), key=lambda item: item[1]):
        value = ''.join(char for char, _ in group)
        if start and text[start - 1].isascii() and text[start - 1].isalpha():
            # 口播中的 B1/B一、D3/D三按数字读法比较。
            value = normalize_with_offsets(value)[0]
        if any(char.isdigit() for char in value):
            tokens.append((value, start, end))
        else:
            tokens.extend((char, i, i + 1) for i in range(start, end)
                          for char in norm(text[i]))
    return tokens


def _code_keys(text: str, tokens: list[tuple[str, int, int]]) -> set[str]:
    """数字标识可逐位或按数词读，邻接文案仍须一致。"""
    raw = text[tokens[0][1]:tokens[-1][2]] if tokens else ''
    keys = {_literal_key(raw)}
    start = tokens[0][1] if tokens else 0
    number = re.match(r'[0-9]+', raw)
    if number and start and text[start - 1].isascii() and text[start - 1].isalpha():
        digits, tail = number.group(), raw[number.end():]
        keys.add(_literal_key(''.join('零一二三四五六七八九'[int(c)] for c in digits) + tail))
        if len(digits) <= 16 and (len(digits) == 1 or not digits.startswith('0')):
            keys.add(_literal_key(an2cn(digits) + tail))
    return keys


def _compare_tokens(a: str, b: str, ta, tb) -> Verdict:
    pa, pb = [t[0] for t in ta], [t[0] for t in tb]
    sa = a[ta[0][1]:ta[-1][2]] if ta else ''
    sb = b[tb[0][1]:tb[-1][2]] if tb else ''
    if _literal_key(sa) == _literal_key(sb):
        return 'same_exact'
    if (any(char.isdigit() for token in pa + pb for char in token)
            and (_spoken_keys(ta) == _spoken_keys(tb) or _code_keys(a, ta) & _code_keys(b, tb))):
        return 'same_toneless'
    if len(pa) != len(pb):
        if any(char.isdigit() for token in pa + pb for char in token):
            return 'diff'
        if ''.join(_toneless(x) for x in annotate(''.join(pa))) == ''.join(
                _toneless(x) for x in annotate(''.join(pb))):
            return 'same_toneless'
        return 'diff'
    worst: Verdict = 'same_exact'
    rank = {'same_exact': 0, 'same_toneless': 1, 'near': 2, 'diff': 3}
    for (x, i1, i2), (y, j1, j2) in zip(ta, tb):
        nx, ny = any(char.isdigit() for char in x), any(char.isdigit() for char in y)
        if nx or ny:
            if x == y:
                v = 'same_exact' if a[i1:i2] == b[j1:j2] else 'same_toneless'
            elif nx and ny:
                v = 'diff'
            else:
                sa, sb = a[i1:i2], b[j1:j2]
                v = 'diff'
                if len(sa) == len(sb) == 1 and _HAN.match(sa) and _HAN.match(sb):
                    v = compare_syllable(sa, sb)
        else:
            v = compare_syllable(x, y)
        if rank[v] > rank[worst]:
            worst = v
    return worst


def compare_words(a: str, b: str) -> Verdict:
    """词/短语比较：数字等值写法可回写，其余逐字取最差档。"""
    return _compare_tokens(a, b, _comparison_tokens(a), _comparison_tokens(b))


def is_homophone(a: str, b: str, *, strict: bool = False) -> bool:
    """是不是同音字（需求 7 的一句话入口）。strict=True 时要求声调也同。"""
    v = compare_words(a, b)
    return v == 'same_exact' if strict else v in ('same_exact', 'same_toneless')


def _all_readings(ch: str) -> set[str]:
    """一个字的全部读音（toneless）。多音字返回多个；非汉字原样。"""
    if not _HAN.match(ch):
        return {ch.lower()}
    from pypinyin import pinyin as _py
    res = _py(ch, style=Style.NORMAL, heteronym=True, errors='default')
    return {x.translate(_TONE_MAP) for x in res[0]}


def is_homophone_any_reading(a: str, b: str) -> bool:
    """多音字宽松同音：数字完整等值，其余逐字存在任一同音读音。"""
    ta, tb = _comparison_tokens(a), _comparison_tokens(b)
    if ta and tb and _compare_tokens(a, b, ta, tb) in ('same_exact', 'same_toneless'):
        return True
    if not ta or len(ta) != len(tb):
        return False
    for (x, i1, i2), (y, j1, j2) in zip(ta, tb):
        nx, ny = any(char.isdigit() for char in x), any(char.isdigit() for char in y)
        if nx or ny:
            if x == y:
                continue
            if nx and ny:
                return False
            x, y = a[i1:i2], b[j1:j2]
            if len(x) != 1 or len(y) != 1 or not _HAN.match(x) or not _HAN.match(y):
                return False
        if _HAN.match(x) and _HAN.match(y):
            if not (_all_readings(x) & _all_readings(y)):
                return False
        elif x.lower() != y.lower():
            return False
    return True


# ══════════════════════════════════════════════════════════════════════════
@dataclass
class Divergence:
    """文案 vs ASR 的一处差异。"""
    shot: str
    script: str            # 文案原文（字幕应该显示的）
    asr: str               # ASR 听到的
    verdict: Verdict
    script_pinyin: list[str] = field(default_factory=list)
    asr_pinyin: list[str] = field(default_factory=list)
    pos: int = 0           # 在文案 norm 串里的位置

    @property
    def description(self) -> str:
        if not self.script:
            where = f'文案第 {self.pos} 个字后' if self.pos else '文案开头'
            return f'ASR 转写在{where}多了「{self.asr}」'
        if not self.asr:
            return f'ASR 转写缺少文案里的「{self.script}」'
        return f'ASR 转写「{self.asr}」，文案写的是「{self.script}」'

    @property
    def action(self) -> str:
        if (self.verdict == 'same_toneless'
                and any(char.isdigit() for char in normalize_with_offsets(self.script)[0])
                and normalize_with_offsets(self.script)[0] == normalize_with_offsets(self.asr)[0]):
            return '数字写法不同但数值及单位一致，字幕会自动写回文案原写法，无需重新生成'
        return {
            'same_exact': '同音字，字幕会自动写回文案原字，无需重新生成',
            'same_toneless': '同音字，字幕会自动写回文案原字，无需重新生成',
            'near': '读音相近',
            'diff': '需要判断',
            'erhua': '儿化音，读音正常，忽略即可',
        }[self.verdict]

    accept_near: bool = False   # 由 analyze(near_writeback=) 注入

    @property
    def auto_writeback(self) -> bool:
        if self.verdict == 'near':
            return self.accept_near
        # erhua 进 LUT 只是空串对（apply_lut 跳过空侧），不会误改字幕
        return self.verdict in ('same_exact', 'same_toneless', 'erhua')


@dataclass
class HomophoneReport:
    shot: str
    script_text: str
    asr_text: str
    divergences: list[Divergence] = field(default_factory=list)

    @property
    def needs_attention(self) -> list[Divergence]:
        return [d for d in self.divergences if not d.auto_writeback]

    @property
    def lut(self) -> list[tuple[str, str]]:
        """可自动回写的 (asr原文, 目标写法) 对 —— 直接喂给字幕回写。"""
        return [(d.asr, d.script) for d in self.divergences if d.auto_writeback]

    def summary(self) -> str:
        if not self.divergences:
            return f'{self.shot}: ASR 与文案逐字一致'
        bits = [f'{d.asr}→{d.script}[{d.verdict}]' for d in self.divergences]
        return f'{self.shot}: {len(self.divergences)} 处差异 ' + ' '.join(bits)


def analyze(shot: str, script_text: str, asr_text: str, *, near_writeback: bool = False) -> HomophoneReport:
    """文案 vs ASR 对齐：完整数字归一化，差异仍引用原文。"""
    a, b = _comparison_tokens(script_text), _comparison_tokens(asr_text)
    rep = HomophoneReport(shot=shot, script_text=script_text, asr_text=asr_text)
    if _literal_key(script_text) == _literal_key(asr_text):
        return rep

    def append(i1: int, i2: int, j1: int, j2: int, verdict: Verdict) -> None:
        if (verdict in ('same_exact', 'same_toneless')
                and any(char.isdigit() for token, _, _ in a[i1:i2] + b[j1:j2] for char in token)):
            # 数字标识回写带上字母，避免把别处的「三」替换成 D3 的 3。
            while (i1 and j1 and a[i1 - 1][0].isascii() and a[i1 - 1][0].isalpha()
                   and a[i1 - 1][0].lower() == b[j1 - 1][0].lower()
                   and a[i1 - 1][2] == a[i1][1] and b[j1 - 1][2] == b[j1][1]):
                i1 -= 1
                j1 -= 1
        start = a[i1][1] if i1 < len(a) else len(script_text)
        end = a[i2 - 1][2] if i2 > i1 else start
        asr_start = b[j1][1] if j1 < len(b) else len(asr_text)
        asr_end = b[j2 - 1][2] if j2 > j1 else asr_start
        sa, sb = script_text[start:end], asr_text[asr_start:asr_end]
        if _literal_key(sa) == _literal_key(sb):
            return
        rep.divergences.append(Divergence(
            shot=shot, script=sa, asr=sb, verdict=verdict,
            script_pinyin=annotate(sa), asr_pinyin=annotate(sb), pos=len(norm(script_text[:start])),
            accept_near=near_writeback))

    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
            None, [t[0] for t in a], [t[0] for t in b], autojunk=False).get_opcodes():
        if tag == 'equal':
            for i, j in zip(range(i1, i2), range(j1, j2)):
                if (any(char.isdigit() for char in a[i][0])
                        and script_text[a[i][1]:a[i][2]] != asr_text[b[j][1]:b[j][2]]):
                    append(i, i + 1, j, j + 1, 'same_toneless')
            continue
        if tag == 'replace':
            v = _compare_tokens(script_text, asr_text, a[i1:i2], b[j1:j2])
        elif tag == 'insert' and [t[0] for t in b[j1:j2]] == ['儿']:
            v = 'erhua'
        elif tag == 'delete' and [t[0] for t in a[i1:i2]] == ['儿']:
            v = 'erhua'
        else:
            v = 'diff'
        append(i1, i2, j1, j2, v)
    return rep


def analyze_many(pairs: Iterable[tuple[str, str, str]], *, near_writeback: bool = False) -> list[HomophoneReport]:
    """[(shot, script, asr)] → 报告列表。"""
    return [analyze(s, sc, asr, near_writeback=near_writeback) for s, sc, asr in pairs]


__all__ = ['annotate', 'compare_words', 'compare_syllable', 'is_homophone',
           'is_homophone_any_reading', 'norm',
           'Divergence', 'HomophoneReport', 'analyze', 'analyze_many', 'Verdict']
