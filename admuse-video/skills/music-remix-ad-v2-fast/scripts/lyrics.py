#!/usr/bin/env python3
"""歌词校验：照爆款口播逐句改写、每句有事实、价格活动与证据一致、数字不编、能唱。

  python3 lyrics.py check <工单目录>      # 与出歌前的 recipe 校验同一套规则，可单独跑

读 recipe.json 的 lyrics（每行 {section,text,fact,role,hl}）、offer（可选价格/活动）、
facts，以及 assets/ref/structure.json（参考结构）与 assets/ref/candidates.json（竞品词来源）。

规则：
1 结构：第一行是 hook/ask，hook 在前三行；hook、benefit/proof、cta 必须有；参考里有的 pain/ask/turn/price
  在歌词里同样有对应行时顺序不能乱。
2 段落：Verse 1 只放 hook/ask/pain，Pre-Chorus 放 turn，Verse 2 放 benefit/proof，Hook 放 core/benefit/price/cta。
3 可唱：18–28 行、整首 150–195 字、每行 5–10 字；末行是一句自然的行动号召（见 CTA_ACTIONS）。
4 复刻：hook/ask/pain/turn 行必须贴着参考原句写（同一句式、同口气，只换商品与利益点），
  与对应作用里最像的参考句字面重合度低于 0.10 直接拦；benefit/proof 低于 0.20 只提示。
5 准确：每行 fact 必须在 facts 里；交易类词（价/元/送/减/券/包邮/折…）必须来自 offer，
  行内数字必须出现在该 offer 的证据原文里；任何一行的数字都必须能在本行事实原文或 offer 证据里逐字找到；
  歌词里不得出现参考里的商品名、品牌名。
6 押韵：句尾韵母至少 50% 落在两组里，不达标只提示不阻断。
"""
import json, re, sys
from pathlib import Path

ROLE_SECTIONS = {'Verse 1 - Female Vocal - Ask': {'hook', 'ask'}, 'Verse 1 - Female Vocal': {'hook', 'pain'},
                 'Pre-Chorus - Female Vocal': {'turn'}, 'Verse 2 - Male Vocal': {'benefit', 'proof'},
                 'Hook - Female and Male': {'core', 'benefit', 'price', 'cta'}}
TRADE = ('价', '元', '块', '钱', '买', '送', '减', '券', '包邮', '折', '到手', '优惠', '活动', '囤', '限时', '福利', '秒杀')
# 末句的行动号召：写成本句歌里能唱的一句话，不固定成同一句，但必须带导流或行动词。
CTA_ACTIONS = ('点击', '下方', '链接', '小黄车', '购物车', '冲', '囤', '下单', '拍', '抢', '入手', '带走', '领',
               '赶紧', '别错过', '拿走', '带回家', '来一单')
# 口语号召池：按这一版的韵脚和节奏挑一句，别每条都写成同一句。
CTA_POOL = ('想要的家人们赶紧冲', '手慢就没了赶紧囤', '链接在下面自己拿', '今天就冲这一单',
            '喜欢的赶紧下单', '这波福利别错过', '趁现在赶紧囤两罐')
# 「点击下方链接」是上一版用滥的写法：需要明确指路时才用，平时用池里的口语号召。
CTA_GENERIC = '点击下方链接'
# 60–90 秒成片：按 1.2 倍密度写，行数与整首字数约为一分钟版的 1.9 倍。
LINES, CHARS, LINE_MIN, LINE_MAX = (18, 28), (150, 195), 5, 10
NUM = re.compile(r'\d+(?:\.\d+)?|[一二三四五六七八九十百千万亿两半]+')
DIGITS = re.compile(r'\d+(?:\.\d+)?')
# 带单位的汉字数字才是「事实主张」（两罐、三斤），「一天比一天」这类修辞不算。
CN_QTY = re.compile(r'[一二三四五六七八九十百千万亿两半]+(?=[元块克斤升毫升片包罐袋瓶盒件折个月天年])')
# 复刻力度：这几种作用必须贴着参考原句的句式和口气写。
COPY_ROLES = ('hook', 'ask', 'pain', 'turn')
SOFT_COPY_ROLES = ('benefit', 'proof')
COPY_MIN = 0.10
COPY_WARN = 0.20
# 十三辍：押韵看辍口，不是看单个韵母（an/ian/uan/üan 同属言前辍）。
ZHE = {}
for _zhe, _finals in {'发花': ('a', 'ia', 'ua'), '梭波': ('o', 'e', 'uo'), '乜斜': ('ie', 've', 'üe'),
                      '姑苏': ('u',), '一七': ('i', 'v', 'ü', 'er'), '怀来': ('ai', 'uai'),
                      '灰堆': ('ei', 'ui', 'uei'), '遥条': ('ao', 'iao'), '由求': ('ou', 'iu', 'iou'),
                      '言前': ('an', 'ian', 'uan', 'van', 'üan'), '人辰': ('en', 'in', 'un', 'vn', 'ün'),
                      '江阳': ('ang', 'iang', 'uang'), '中东': ('eng', 'ing', 'ong', 'iong')}.items():
    for _f in _finals:
        ZHE[_f] = _zhe


def load(p):
    return json.loads(Path(p).read_text())


def han(text):
    return len(re.findall(r'[\u4e00-\u9fff0-9A-Za-z]', str(text or '')))


def is_cta(text):
    """末句行动号召：可以是「点击下方链接」，也可以是「想要的家人们赶紧冲」这类口语号召。"""
    return any(w in str(text or '') for w in CTA_ACTIONS)


def numbers(text):
    return {n for n in NUM.findall(str(text or '')) if n}


def digits(text):
    """阿拉伯数字（价、克数、件数）：这些一个都不许编，必须能在事实或活动证据里找到。"""
    return {n for n in DIGITS.findall(str(text or '')) if n}


def cn_qty(text):
    """带单位的汉字数量词；不带单位的「一天比一天」不算事实主张。"""
    return {'%s%s' % (n, u) for n, u in re.findall(r'([一二三四五六七八九十百千万亿两半]+)([元块克斤升毫升片包罐袋瓶盒件折个月天年])',
                                                    str(text or ''))}


def grams(text, n=2):
    s = ''.join(re.findall(r'[\u4e00-\u9fffA-Za-z0-9]', str(text or '')))
    return {s[i:i + n] for i in range(len(s) - n + 1)} if len(s) >= n else ({s} if s else set())


def dice(a, b):
    """两句话的字面重合度（2-gram Dice）：0=完全不同，1=逐字相同。"""
    ga, gb = grams(a), grams(b)
    return 2 * len(ga & gb) / (len(ga) + len(gb)) if ga and gb else 0.0


def core_words(name):
    """商品名/广告主名里够长的连续中文片段，用来拦竞品词渗进歌词。"""
    core = re.sub(r'[^\u4e00-\u9fffA-Za-z0-9]', '', re.sub(r'【[^】]*】', '', str(name or '')))
    return {core[i:i + 4] for i in range(0, max(0, len(core) - 3))}


def finals(text):
    try:
        from pypinyin import Style, lazy_pinyin
    except ImportError:
        return None
    letters = re.findall(r'[\u4e00-\u9fff]', str(text or ''))
    return lazy_pinyin(''.join(letters), style=Style.FINALS, errors='ignore')[-1:] or []


def rhyme_note(lines):
    groups = {}
    for x in lines:
        f = finals(x['text'])
        if f:
            zhe = ZHE.get(f[0], f[0])
            groups[zhe] = groups.get(zhe, 0) + 1
    if not groups:
        return ''
    best = max(groups.values())
    share = best / len(lines)
    if share < 0.5:
        return (f'句尾押韵只盖住 {share:.0%}（最多的是{max(groups, key=groups.get)}辍）：'
                '把至少一半句子的尾字改到同一个辍上（如言前辍：选/山/看/鲜）')
    return ''


def check(job):
    """返回警告；硬问题直接抛 AssertionError（报错里写清怎么改）。"""
    job = Path(job); a = job / 'assets'
    r = load(a / 'recipe.json')
    lyrics = r['lyrics']; facts = r['facts']; offer = r.get('offer') or {}
    warn = []
    # 1 参考结构
    sf = a / 'ref/structure.json'
    assert sf.exists(), '还没抽参考结构：先跑 refpick.py 看 candidates.md，选一条写 assets/ref/structure.json（逐句标作用）'
    st = load(sf)
    beats = st.get('beats') or []
    assert beats, 'structure.json 的 beats 为空：把参考的逐句作用按顺序标出来（role + ref 原句）'
    ref_roles = [b.get('role') for b in beats if b.get('role')]
    assert 'hook' in ref_roles and 'cta' in ref_roles, '参考结构里 hook 与 cta 必须标出来'
    for role in ('hook', 'benefit', 'proof', 'cta'):
        assert role in ref_roles or role == 'hook', f'参考结构缺 {role}：先把参考的句子作用标全再写词'
    # 2 逐行
    roles = [x.get('role') for x in lyrics]
    assert roles[0] in ('hook', 'ask'), f'第一句要是 hook 或 ask（现在是 {roles[0]}）：开口就要抛钩子，别先报品名'
    assert 'hook' in roles[:3], '前三句里要有一句 hook：把最常见的那句反问/价格反差放到开头'
    last_role, last_text = roles[-1], lyrics[-1]['text']
    assert last_role == 'cta', f'末行要是行动号召（现在作用 {last_role}）'
    assert is_cta(last_text), f'末行「{last_text}」不像行动号召：带一个导流或行动词（{"、".join(CTA_ACTIONS)}），如「想要的家人们赶紧冲」'
    for i, x in enumerate(lyrics, 1):
        sec = x.get('section')
        assert sec in ROLE_SECTIONS, f'第{i}行 section 不认识：{sec}'
        assert x.get('role') in ROLE_SECTIONS[sec], f'第{i}行「{x["text"]}」作用 {x.get("role")} 不能放在 {sec}'
        assert x.get('fact') in facts or x.get('role') == 'cta', f'第{i}行缺事实：每句都要挂一个已核验事实'
        n = han(x['text'])
        assert LINE_MIN <= n <= LINE_MAX, f'第{i}行「{x["text"]}」{n} 字：每行 5–10 字，长句拆短，别让歌手赶字'
    total = sum(han(x['text']) for x in lyrics)
    assert LINES[0] <= len(lyrics) <= LINES[1], f'{len(lyrics)} 行：60–90 秒成片按 1.2 倍密度要 18–28 行'
    assert CHARS[0] <= total <= CHARS[1], f'整首 {total} 字：60–90 秒要 150–195 字'
    assert roles.count('cta') == 1, '行动号召只在最后一行出现一次'
    # 3 结构顺序（参考里有、歌词里也有的作用，先后不能乱）
    seen = [r_ for r_ in dict.fromkeys(roles) if r_ in ref_roles]
    order = [r_ for r_ in dict.fromkeys(ref_roles) if r_ in roles]
    assert seen == order, f'句子作用顺序与参考不一致：参考 {order}，歌词 {seen}'
    # 4 复刻：hook/ask/pain/turn 必须贴着参考原句写（同一句式、同口气），只换商品与利益点
    refs = {}
    for b in beats:
        if b.get('role') and b.get('ref'):
            refs.setdefault(b['role'], []).append(str(b['ref']))
    pinned = []                      # lyric 行可以写 ref=beats 序号，直接钉住它照抄的那一句
    for i, x in enumerate(lyrics, 1):
        if 'ref' not in x:
            continue
        idx = x['ref']
        assert isinstance(idx, int) and 0 <= idx < len(beats), \
            f'第{i}行 ref 要写 structure.json 里 beats 的序号（0–{len(beats) - 1}）'
        b = beats[idx]
        assert not b.get('role') or not x.get('role') or b['role'] == x['role'], \
            f'第{i}行作用 {x.get("role")} 与参考第 {idx} 句的作用 {b.get("role")} 不一致：要钉住同作用的那一句'
        pinned.append((i, idx))
    seq = [idx for _, idx in pinned]
    assert seq == sorted(seq), '歌词的 ref 序号要跟着参考口播的顺序往后走，不能跳回前面：逐句照抄参考的顺序'

    def ref_candidates(x):
        if 'ref' in x and beats[x['ref']].get('ref'):
            return [str(beats[x['ref']]['ref'])]
        return refs.get(x.get('role')) or []

    for i, x in enumerate(lyrics, 1):
        role = x.get('role')
        pool_refs = ref_candidates(x)
        if role not in COPY_ROLES or not pool_refs:
            continue
        best = max(((dice(x['text'], t), t) for t in pool_refs), key=lambda p: p[0])
        assert best[0] >= COPY_MIN, (
            f'第{i}行「{x["text"]}」和参考原句「{best[1]}」只有 {best[0]:.0%} 重合：'
            '这一句要照抄爆款的句式和口气（关键词、问法、否定、感叹都保留），只把商品名和利益点换成本品的')
    for i, x in enumerate(lyrics, 1):
        role = x.get('role')
        pool_refs = ref_candidates(x)
        if role not in SOFT_COPY_ROLES or not pool_refs:
            continue
        best = max(dice(x['text'], t) for t in pool_refs)
        if best < COPY_WARN:
            warn.append(f'第{i}行「{x["text"]}」与参考 {role} 句只有 {best:.0%} 重合：'
                        '利益点换了事实可以改字，但句式顺序、口气和连接词尽量照抄')
    # 5 准确性：每行 fact 有证据；数字必须能在本行事实原文或 offer 证据里逐字找到
    offer_text = ' '.join(str(offer.get(k) or '') for k in ('text', 'evidence_text', 'amount'))
    offer_nums = numbers(offer_text)
    for i, x in enumerate(lyrics, 1):
        if not any(w in x['text'] for w in TRADE):
            continue
        assert offer, f'第{i}行「{x["text"]}」讲价格/活动，但 recipe 没有 offer：查到当前活动就写 offer 与证据，查不到就删掉这句'
        extra = numbers(x['text']) - offer_nums
        assert not extra, f'第{i}行「{x["text"]}」里的 {sorted(extra)} 不在活动证据里：只写 offer 证据原文里的数字'
    for i, x in enumerate(lyrics, 1):
        if x.get('role') == 'cta':
            continue
        f = facts.get(x.get('fact')) or {}
        assert f.get('evidence'), f'第{i}行「{x["text"]}」挂的事实 {x.get("fact")} 没有证据：事实必须能回到原片'
        allowed = str(f.get('text') or '') + ' ' + offer_text
        extra = digits(x['text']) - digits(allowed)
        assert not extra, (f'第{i}行「{x["text"]}」里的数字 {sorted(extra)} 在事实原文和活动证据里都找不到：'
                           '数字只能来自已核验事实，查不到就不能写')
        extra_cn = [n for n in cn_qty(x['text']) if n not in allowed]
        if extra_cn:
            warn.append(f'第{i}行「{x["text"]}」里的数量词 {extra_cn} 不在事实原文里：确认它确实是本品的规格/活动，否则删掉')
        if x.get('role') in ('benefit', 'proof') and len(str(f.get('text') or '')) >= 2 and not dice(x['text'], f.get('text')):
            warn.append(f'第{i}行「{x["text"]}」看不出对应事实 {x.get("fact")}：利益点只能用已核验事实改写成能唱的一句')
    own_words = set(core_words(r['product'])) | set(core_words(r.get('brand') or ''))
    cands = load(a / 'ref/candidates.json').get('candidates') or []
    picked = [c for c in cands if c.get('md5') == st.get('md5')] or cands[:1]
    foe = set()
    for c in picked:
        foe |= (core_words(c.get('asset_name')) | core_words(c.get('advertiser_name'))) - own_words
    for i, x in enumerate(lyrics, 1):
        hits = [w for w in foe if w in x['text']]
        assert not hits, f'第{i}行「{x["text"]}」带进了参考的商品名/品牌词 {hits}：换成本品事实'
    # 6 押韵与号召写法（提示）
    note = rhyme_note(lyrics)
    if note:
        warn.append(note)
    if last_text.strip('，。！!') == CTA_GENERIC:
        warn.append('末句又是「点击下方链接」：换成口语号召（' + '／'.join(CTA_POOL[:3]) + ' 这样），'
                    '只在必须明确指路时才用这句')
    return warn


def main():
    if len(sys.argv) != 3 or sys.argv[1] != 'check':
        sys.exit(__doc__)
    warn = check(sys.argv[2])
    for w in warn:
        print('提示：' + w)
    print('歌词检查通过')


if __name__ == '__main__':
    main()
