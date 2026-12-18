"""人设关键词检索：中英同义扩展 + 人群词转软条件 + 字段加权，档案量小，在内存里打分排序。

档案的 name/archetype/occupation/outfit 是中文，desc/scene 多为英文生图描述；Agent 用中文查
场景（厨房、街景、直播）时靠同义组命中英文场景。人群词（阿姨、大叔、中老年、男）不做字面匹配，
按性别与年龄给分，避免“中年男”这种词因档案里没有原文而落空。
"""
from __future__ import annotations

import re

TEXT_FIELDS = {'id': 3.0, 'name': 3.0, 'archetype': 3.0, 'occupation': 3.0, 'outfit': 2.0,
               'scene': 2.0, 'desc': 1.5, 'voice_desc': 0.5}
RANK_FIELDS = ('type', 'gender', 'age', 'age_band', *TEXT_FIELDS)

# 同组词互相扩展；中文查询能命中英文描述，英文查询也能命中中文标签。
SYNONYMS = (
    ('厨房', 'kitchen', '灶台'),
    ('客厅', 'living room', 'living-room', 'sofa', '沙发'),
    ('卧室', 'bedroom', 'bedside', '床头'),
    ('浴室', '卫生间', '洗手间', 'bathroom', 'washbasin'),
    ('书房', 'study', 'bookshelf', '书架'),
    ('餐厅', '餐桌', 'dining'),
    ('阳台', 'balcony'),
    ('居家', '家里', '家中', 'home', 'apartment'),
    ('街头', '街景', '街道', '街边', '路边', '人行道', '街采', '街访', 'street', 'sidewalk', 'crosswalk'),
    ('都市', '城市', 'city', 'urban'),
    ('直播', '直播间', '主播', 'live-stream', 'livestream', 'live stream', 'streaming', 'ring light'),
    ('办公室', '工位', 'office'),
    ('车里', '车内', '开车', 'car', 'driver'),
    ('公园', 'park'),
    ('户外', 'outdoor'),
    ('超市', 'supermarket'),
    ('商场', 'mall'),
    ('菜市场', '菜场', 'market'),
    ('门店', '小店', '店铺', 'shop', 'store', 'shopfront'),
    ('专柜', '柜台', 'counter'),
    ('药店', '药房', 'pharmacy'),
    ('仓库', 'warehouse'),
    ('工厂', '车间', 'factory', 'workshop'),
    ('农村', '乡村', '村里', '院子', '农家', 'village', 'courtyard', 'rural', 'farm'),
    ('医院', '诊室', 'clinic', 'hospital'),
    ('健身房', 'gym'),
    ('教室', '学校', 'classroom', 'school'),
    ('暖光', 'warm light', 'warm lamp', 'lamp glow'),
    ('晨光', '早晨', 'morning'),
    ('夜晚', '深夜', '晚上', 'night', 'evening'),
    ('眼镜', 'glasses'),
    ('白大褂', 'white coat', 'lab coat'),
    ('西装', 'suit', 'blazer'),
    ('针织', 'knit'),
    ('毛衣', 'sweater'),
    ('衬衫', 'shirt'),
    ('卫衣', 'hoodie'),
    ('围裙', 'apron'),
    ('睡衣', 'pajama', 'pyjama'),
    ('短发', 'short hair', 'bob'),
    ('长发', 'long hair'),
    ('卷发', 'curly', 'wavy'),
    ('马尾', 'ponytail'),
    ('盘发', 'bun'),
    ('白发', '花白', 'grey hair', 'gray hair', 'salt-and-pepper'),
    ('圆脸', 'round face'),
    ('微胖', '发福', 'plump', 'chubby'),
)
_EXPAND = {}
for _group in SYNONYMS:
    for _word in _group:
        _EXPAND.setdefault(_word.lower(), set()).update(w.lower() for w in _group)

# 人群词：(性别, 最小年龄, 最大年龄)；空表示不限。词内包含即生效，例如“中年男”=中年+男。
DEMOGRAPHIC = {
    '男': ('男', None, None), '女': ('女', None, None),
    '大叔': ('男', 40, 62), '大哥': ('男', 30, 55), '老哥': ('男', 30, 55), '大爷': ('男', 60, 85),
    '爷爷': ('男', 60, 90), '小伙': ('男', 18, 32), '爸爸': ('男', 28, 60), '丈夫': ('男', 25, 65),
    '阿姨': ('女', 45, 68), '大姐': ('女', 35, 58), '大妈': ('女', 50, 75), '奶奶': ('女', 60, 90),
    '婆婆': ('女', 50, 75), '妈妈': ('女', 25, 60), '宝妈': ('女', 24, 42), '儿媳': ('女', 22, 42),
    '媳妇': ('女', 22, 45), '姑娘': ('女', 18, 32), '女生': ('女', 18, 32), '小姐姐': ('女', 18, 32),
    '青年': ('', 18, 35), '年轻': ('', 18, 35), '中年': ('', 36, 59), '中老年': ('', 45, 72),
    '老年': ('', 60, 90), '老人': ('', 60, 90), '退休': ('', 55, 90),
}
_DEMO_KEYS = sorted(DEMOGRAPHIC, key=len, reverse=True)
_CJK = re.compile(r'[\u4e00-\u9fff]')


def _demographic(term: str):
    """取词里的人群条件；“中老年”优先于“老年”，性别与年龄各取一次。"""
    gender, low, high, rest = '', None, None, term
    for key in _DEMO_KEYS:
        if key in rest:
            g, lo, hi = DEMOGRAPHIC[key]
            gender = gender or g
            if lo is not None and low is None:
                low, high = lo, hi
            rest = rest.replace(key, ' ')
    return gender, low, high, rest.strip()


def _bigrams(text: str) -> set[str]:
    text = re.sub(r'[\W_]+', '', text)
    return {text[i:i + 2] for i in range(len(text) - 1)}


def _text_score(word: str, fields: dict[str, str]) -> float:
    """原文包含得满分；三字以上中文词按二字片段覆盖率给部分分（“热心大姐”可命中“热心肠的街坊大姐”）。"""
    best = 0.0
    grams = _bigrams(word) if len(word) >= 3 and _CJK.search(word) else set()
    for field, weight in TEXT_FIELDS.items():
        text = fields[field]
        if word in text:
            best = max(best, weight)
        elif grams:
            cover = len(grams & _bigrams(text)) / len(grams)
            if cover >= 0.5:
                best = max(best, weight * cover * 0.8)
    return best


def rank(terms, rows) -> list[tuple[float, int, dict]]:
    """返回 (得分, 命中词数, 档案) 按得分降序；没有任何词命中的档案不返回。"""
    queries = []
    for term in terms:
        term = term.strip().lower()
        if not term:
            continue
        gender, low, high, rest = _demographic(term)
        words = {term} | _EXPAND.get(term, set())
        if rest and rest != term:
            words |= {rest} | _EXPAND.get(rest, set())
        # 单字性别词只作条件；“婆婆”“中年”这类多字人群词同时按原文匹配角色设定。
        queries.append((words, gender, low, high, bool(rest) or len(term) >= 2))
    ranked = []
    for row in rows:
        fields = {f: str(row.get(f) or '').lower() for f in TEXT_FIELDS}
        age = row.get('age')
        score, hits = 0.0, 0
        for words, gender, low, high, literal in queries:
            text = max((_text_score(w, fields) for w in words), default=0.0) if literal else 0.0
            demo = 0.0
            if gender or low is not None:
                if gender and row.get('gender') and row['gender'] != gender:
                    demo = -2.0
                elif low is not None and age is not None and not low <= age <= high:
                    demo = -1.0
                else:
                    demo = 1.5
            if text > 0 or demo > 0:
                hits += 1
            score += text + demo
        if hits:
            ranked.append((score, hits, row))
    ranked.sort(key=lambda item: (-item[1], -item[0], item[2]['id']))
    return ranked
