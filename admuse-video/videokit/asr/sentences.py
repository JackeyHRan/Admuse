"""句子级分句：把标点全文对回词级时间轴，产出「几秒到几秒是哪句话」。

原始响应里其实已经有句子级数据，但两种用途都不够：

  · `sentence_list[].start_time/end_time` 是绝对时间，却把句中大段静音算进整句
    （实测：词 9.5–11.1s 念完，服务句是 5.7–25.8s）；
  · 一句里可能并了多个标点分句（"下午好，有什么可以帮您？我可以试一下吗？"）；
  · `word_list[].start_time` 是**相对句首**的偏移（详见 tencent._sentence_words）。

所以这里按词序把带标点的全文对回词上，再按标点 + 停顿切句，时间取该句覆盖的
首词起点与末词终点——切出来的每句都与真实发声对齐，服务原句另存 service_sentences。

句子文本按原串切片复原（不是词块裸拼）：中文没有空格不受影响，英文靠原文里的
空格分词，否则会拼成 SoIwantedtoshow…。
"""
from __future__ import annotations

import re

STRONG = '。？！!?…；;'          # 强断句：无条件断
SOFT = '，,、：:'                 # 软断句：后面停顿够久才断
SOFT_GAP = 0.35                  # 软标点后停顿（秒）
HARD_GAP = 0.8                   # 无标点时停顿（秒）


def _squash(text: str) -> str:
    return re.sub(r'\s+', '', text or '')


def _indexed(text: str) -> tuple[str, list[int]]:
    """去掉空白得到比对串，同时留下每个字符在原串里的下标。

    比对必须忽略空白（服务端词和全文的空格位置不一定一致），但**输出要还原原样的
    空格**：英文词之间只有空格分隔，压掉再裸拼就会变成 SoIwantedto。
    """
    kept = [(i, ch) for i, ch in enumerate(text or '') if not ch.isspace()]
    return ''.join(ch for _, ch in kept), [i for i, _ in kept]


def _find(plain: str, of: str, cursor: int) -> int:
    """在比对串里定位词：先精确匹配，退一步大小写不敏感（英文词与全文大小写可能不一致）。"""
    at = plain.find(of, cursor)
    if at >= 0:
        return at
    low, lo = plain.lower(), of.lower()
    if len(low) == len(plain) and len(lo) == len(of):     # 特殊字符降大小写会变长，那就别换
        return low.find(lo, cursor)
    return -1


def from_words(text: str, words) -> list[dict] | None:
    """标点全文 + 词级时间 → [{start, end, text}]；词与全文对不齐时返回 None 交调用方回落。"""
    plain, spots = _indexed(text)
    items = [{'text': _squash(w.get('text') or ''), 'start': float(w['start']), 'end': float(w['end'])}
             for w in words]
    items = [w for w in items if w['text']]
    if not plain or not items:
        return None
    items.sort(key=lambda w: (w['start'], w['end']))

    pieces = []
    cursor = 0
    for word in items:
        of = word['text']
        at = _find(plain, of, cursor)
        if at < 0:
            return None                                   # 数字/英文改写等对不齐：整体回落
        if pieces:
            # 原串切片：词后标点归前一词，词间空格（英文）一并带上
            pieces[-1]['trail'] = text[spots[cursor - 1] + 1:spots[at]]
        # 词本身也取原串切片，保住词内空格与原有大小写
        pieces.append({**word, 'text': text[spots[at]:spots[at + len(of) - 1] + 1], 'trail': ''})
        cursor = at + len(of)
    pieces[-1]['trail'] = text[spots[cursor - 1] + 1:]

    out: list[dict] = []
    run: list[dict] = []
    for index, piece in enumerate(pieces):
        run.append(piece)
        nxt = pieces[index + 1] if index + 1 < len(pieces) else None
        gap = (nxt['start'] - piece['end']) if nxt else HARD_GAP
        trail = piece['trail']
        if (any(c in STRONG for c in trail) or _dot_break(piece, nxt, trail) or gap >= HARD_GAP
                or (any(c in SOFT for c in trail) and gap >= SOFT_GAP)):
            _flush(out, run)
            run = []
    _flush(out, run)
    return out


def _dot_break(piece: dict, nxt: dict | None, trail: str) -> bool:
    """英文句号也算断句，但小数点不算（'2.0' 不会被切成 '2.' + '0'）。"""
    if '.' not in trail:
        return False
    if nxt is None:
        return True
    left, right = (piece['text'] + trail).rstrip('.'), nxt['text']
    return not (left[-1:].isdigit() and right[:1].isdigit())


def _flush(out: list[dict], run: list[dict]) -> None:
    if not run:
        return
    text = re.sub(r'\s+', ' ', ''.join(p['text'] + p['trail'] for p in run)).strip()
    if text:
        out.append({'start': round(run[0]['start'], 3), 'end': round(run[-1]['end'], 3), 'text': text})
