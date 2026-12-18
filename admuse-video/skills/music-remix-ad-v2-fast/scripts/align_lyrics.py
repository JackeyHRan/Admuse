#!/usr/bin/env python3
"""把自己写的歌词逐行对到歌曲的演唱时间上（歌词卡、切镜都按它排）。

  python3 align_lyrics.py <lyrics.txt> <songplan.json> -o <lines.json>

- lyrics.txt：出曲用的那份歌词。[段落标签] 行决定这一段谁唱：标签里含 Female → 女声，Male → 男声，
  两个都含 → 合唱；只有括号的行（如 (嘿 嘿)）是衬词，不出歌词卡。
- songplan.json：由 song_build.py 将歌曲的 ASR `segments` 整理为 `{duration,lines:[{words:[{text,start,end}]}]}`，时间单位为秒。
- 识别会把连唱的几句连成一大句、写错同音字，所以不用识别文字，只借它的时间：歌词和识别结果都转成无声调拼音，
  两串拼音做保序全局对齐（拼音相同优先，声母相同次之，兼容唱糊的字和重复段落），每个歌词字拿到对应识别字的时间；
  没对上的字按前后已对上的字插值。

输出 lines.json：[{i, text, part, section, t0, t1, match}]（section = 所在段落标签，如 Verse 1 - Female Vocal），t0/t1 是这一行第一个字起唱、最后一个字唱完的秒数，
match 是这一行对上的字数比例。任何一行 match < 0.5 时退出码 1：需要复核对齐，不证明实际错唱。
"""
import argparse
import json
import re
import sys
from pathlib import Path

from pypinyin import Style, lazy_pinyin

HAN = re.compile(r'[\u4e00-\u9fff0-9A-Za-z]')


def parse_lyrics(path):
    lines, part, section = [], 'female', ''
    for raw in Path(path).read_text(encoding='utf-8').splitlines():
        s = raw.strip()
        if not s:
            continue
        if s.startswith('['):
            tag = s.lower()
            section = s.strip('[]').strip()
            f, m = 'female' in tag, 'male' in tag.replace('female', '')
            if f and m:
                part = 'both'
            elif m:
                part = 'male'
            elif f:
                part = 'female'
            continue
        if re.fullmatch(r'[（(].*[)）]', s):
            continue
        lines.append({'text': s, 'part': part, 'section': section})
    return lines


def align(lyr, sung):
    """歌词字序列和识别字序列做保序全局对齐（动态规划），返回对上的 (歌词下标, 识别下标)。
    拼音相同记 3 分、声母相同记 1 分（唱糊的字）、都不同扣 2 分；跳过识别字（衬词、口水音）扣 0.3，
    跳过歌词字（没唱到）扣 1。保序 + 全局最优，重复的段落（两遍 Hook）会按先后各自对上，不会被贪心配到后一遍。"""
    pl, ps = lazy_pinyin(lyr), lazy_pinyin(sung)
    il, is_ = initials(lyr), initials(sung)
    n, m = len(lyr), len(sung)
    GS, GL = -0.3, -1.0
    import numpy as np
    S = np.zeros((n + 1, m + 1), dtype=np.float32)
    P = np.zeros((n + 1, m + 1), dtype=np.int8)   # 0 对角 1 跳歌词 2 跳识别
    S[1:, 0] = GL * np.arange(1, n + 1)
    P[1:, 0] = 1
    S[0, 1:] = GS * np.arange(1, m + 1)
    P[0, 1:] = 2
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            sc = 3.0 if pl[i - 1] == ps[j - 1] else (1.0 if il[i - 1] == is_[j - 1] else -2.0)
            d, u, l = S[i - 1, j - 1] + sc, S[i - 1, j] + GL, S[i, j - 1] + GS
            if d >= u and d >= l:
                S[i, j], P[i, j] = d, 0
            elif u >= l:
                S[i, j], P[i, j] = u, 1
            else:
                S[i, j], P[i, j] = l, 2
    out, i, j = [], n, m
    while i > 0 or j > 0:
        k = P[i, j]
        if k == 0:
            if pl[i - 1] == ps[j - 1] or il[i - 1] == is_[j - 1]:
                out.append((i - 1, j - 1))
            i, j = i - 1, j - 1
        elif k == 1:
            i -= 1
        else:
            j -= 1
    return out[::-1]


def initials(chars):
    """每个字的声母（零声母取韵母首字母），平翘舌、n/l 不分。"""
    out = []
    for c in chars:
        i = lazy_pinyin(c, style=Style.INITIALS, strict=False)[0] or lazy_pinyin(c)[0][:1]
        i = {'zh': 'z', 'ch': 'c', 'sh': 's', 'n': 'l'}.get(i, i)
        out.append(i)
    return out


MAX_SYL = 1.2      # 一个字最长合理时长：超过就是识别把前奏/静音并进了这个词


def asr_chars(plan):
    """逐词时间轴里每个字一个区间。
    识别（尤其第一句）会把前奏整段摊到第一个字上，出现「一个『在』字占 6.6 秒」这种跨度；
    这种词的结尾是准的、开头是假的，按正常语速从结尾往前推，否则整首歌会被判成「0 秒就起唱」。"""
    words = []
    for ln in plan['lines']:
        for w in ln['words']:
            cs = [c for c in w['text'] if HAN.match(c)]
            if cs:
                words.append((w['start'], w['end'], cs))
    sample = sorted((e - s) / len(cs) for s, e, cs in words if 0.05 <= (e - s) / len(cs) <= .8)
    typical = sample[len(sample) // 2] if sample else .25
    out, seen = [], set()
    for s, e, cs in words:
        if (s, e, ''.join(cs)) in seen:
            continue
        seen.add((s, e, ''.join(cs)))
        d = (e - s) / len(cs)
        if e - s > MAX_SYL * len(cs) + .2:          # 明显被前奏撑长：保留结尾，起点按语速倒推
            s = e - max(.25, typical * len(cs))
            d = (e - s) / len(cs)
        for k, c in enumerate(cs):
            out.append((c, s + k * d, s + (k + 1) * d))
    out.sort(key=lambda x: x[1])
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('lyrics')
    ap.add_argument('songplan')
    ap.add_argument('-o', required=True)
    a = ap.parse_args()

    lines = parse_lyrics(a.lyrics)
    plan = json.loads(Path(a.songplan).read_text(encoding='utf-8'))
    sung = asr_chars(plan)

    lyr = []   # (行号, 字)
    for i, ln in enumerate(lines):
        for c in ln['text']:
            if HAN.match(c):
                lyr.append((i, c))
    pairs = align([c for _, c in lyr], [c for c, _, _ in sung])
    t = [None] * len(lyr)
    for i, j in pairs:
        _, s0, s1 = sung[j]
        t[i] = (s0, s1)
    hit = [x is not None for x in t]
    # 没对上的字：按前后已对上的字线性插值
    known = [k for k, x in enumerate(t) if x]
    if not known:
        sys.exit('一个字都没对上：确认 songplan.json 是这首歌的、歌词文件是出曲用的那份')
    for k in range(len(t)):
        if t[k]:
            continue
        prev = max([j for j in known if j < k], default=None)
        nxt = min([j for j in known if j > k], default=None)
        if prev is None:
            t[k] = (t[nxt][0], t[nxt][0])
        elif nxt is None:
            t[k] = (t[prev][1], t[prev][1])
        else:
            r = (k - prev) / (nxt - prev)
            v = t[prev][1] + r * (t[nxt][0] - t[prev][1])
            t[k] = (v, v)

    out, bad = [], 0
    for i, ln in enumerate(lines):
        ks = [k for k, (li, _) in enumerate(lyr) if li == i]
        m = sum(hit[k] for k in ks) / len(ks)
        mk = [k for k in ks if hit[k]]
        # 一行里对上的字按时间断成几簇（相邻两字的间隔远超字数差允许的就断开）：只留字最多的一簇。
        # 其余多半是配到了别处的同音字（间奏前的「了」）或识别没给准时间的字（被记在 0 秒），改按语速外推
        groups = []
        for k in mk:
            if groups and t[k][0] - t[groups[-1][-1]][1] <= 1.0 + (k - groups[-1][-1]) * 0.4:
                groups[-1].append(k)
            else:
                groups.append([k])
        keep = max(groups, key=len) if groups else []
        for k in mk:
            if k not in keep:
                hit[k] = False
        mk = keep
        m = len(mk) / len(ks)
        # 行首/行尾没对上的字不用跨行插值（会被上一行或间奏拖长），按本行对上字的语速外推
        per = sorted(t[k][1] - t[k][0] for k in mk)[len(mk) // 2] if mk else 0.25
        per = min(max(per, 0.12), 0.4)
        if mk:
            t0 = t[mk[0]][0] - (mk[0] - ks[0]) * per
            t1 = t[mk[-1]][1] + (ks[-1] - mk[-1]) * per
        else:
            t0, t1 = t[ks[0]][0], t[ks[-1]][1]
        row = {'i': i, 'text': ln['text'], 'part': ln['part'], 'section': ln['section'],
               't0': round(t0, 3), 't1': round(t1, 3), 'match': round(m, 2)}
        out.append(row)
        flag = '✓' if m >= 0.5 else '✗'
        bad += m < 0.5
        print(f'{flag} {i:02d} {row["t0"]:6.2f}–{row["t1"]:6.2f}  {m:4.0%}  [{ln["part"]}] {ln["text"]}')
    for a_, b_ in zip(out, out[1:]):
        if b_['t0'] < a_['t0']:
            print(f'✗ 第 {b_["i"]} 行起点早于上一行：对齐错位，换另一版歌')
            bad += 1
    Path(a.o).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'→ {a.o}  {len(out)} 行；歌长 {plan["duration"]}s')
    sys.exit(1 if bad else 0)


if __name__ == '__main__':
    main()
