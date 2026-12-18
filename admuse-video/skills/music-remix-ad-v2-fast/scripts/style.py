#!/usr/bin/env python3
"""曲风池：19 种曲风 + 人群/品类对应表。先判人群：中老年走 DJ 与喜庆国风，其余随机挑一个 id 写进 recipe.style_id。

  python3 $S/style.py list                                      # 全部曲风 + 品类对应表
  python3 $S/style.py pick <品类> <商品信息或歌词>              # 按人群给推荐（非中老年就随机）

每个曲风的鼓都写软、写低，人声是全场最响的那一层，不做 drop、不做加花；避免项统一在 NEGATIVE。
"""
import random
NEGATIVE = ("rap, trap, EDM drop, 808, heavy drums, loud drums, drum fills, distorted guitar, rock, metal, screamo, "
            "loud percussion, festival drum barrage, gong hits, snare rolls, aggressive drums, sidechain pumping, "
            "shouting, slow sad ballad, dragging, long held notes, spoken word, vocalized instrumental breaks, humming in breaks")

# 舞曲类：要一条稳稳的四拍，允许鼓实体、干净；仍然禁止 trap/808/失真吉他/喊叫/鼓花。
DANCE_NEGATIVE = ("rap, trap, 808 sub bass, sidechain pumping EDM drop, distorted guitar, rock, metal, screamo, "
                  "screaming, shouting, aggressive drums, drum fills, chaotic drums, gong hits, snare rolls, "
                  "slow sad ballad, dragging, long held notes, spoken word, vocalized instrumental breaks, "
                  "humming in breaks")

# 土嗨舞曲：要 heavy bass drums、副歌大 drop、唢呐钩子这类下沉市场的听感，鼓和低频都比普通舞曲更重；
# 仍然禁失真吉他/摇滚/嘶吼，也不允许把主唱压到伴奏下面。
TUHAI_NEGATIVE = ("distorted guitar, rock, metal, screamo, screaming, slow sad ballad, dragging, long held notes, "
                  "spoken word, vocalized instrumental breaks, humming in breaks, trap hi-hat rolls, jazz chords, "
                  "acoustic-only folk")

# ── 曲风池 ────────────────────────────────────────────────────────────────
# 每个曲风的 style 文本都要自带「鼓软、鼓低」的写法，不许写重鼓、trap、失真吉他。
STYLES = [
    {"id": "jingle", "name": "轻快广告", "bpm": 104,
     "style": "Upbeat Mandarin Chinese lyrical pop, 104 BPM, bright, sweet and warm, catchy commercial "
              "jingle feel like a feel-good TV ad song. Very short 2-second intro of bright piano. Bright "
              "piano chords, strummed acoustic guitar, soft claps, soft kick, light snare and shaker, warm "
              "bass."},
    {"id": "bubblegum", "name": "甜妹洗脑", "bpm": 118,
     "style": "Bubblegum Mandarin pop, 118 BPM, super catchy earworm with a repetitive sing-along hook, "
              "cute and sweet, playful. Very short 2-second intro. Bouncy plucked synth melody, "
              "glockenspiel, hand claps and finger snaps on the backbeat, soft kick, rubbery warm bass, "
              "cute sweet girl vocal."},
    {"id": "guofeng", "name": "国风小调", "bpm": 100,
     "style": "Modern Chinese-style guofeng pop, 100 BPM, elegant and catchy, pentatonic melody that is "
              "easy to hum. Very short 2-second intro of guzheng. Guzheng and bamboo flute hooks, pipa "
              "plucks, soft piano, gentle frame drum and soft kick, warm bass, airy strings."},
    {"id": "citypop", "name": "港风城市流行", "bpm": 112,
     "style": "Retro 80s Hong Kong city pop, 112 BPM, groovy, warm and stylish, nostalgic yet fresh, catchy "
              "chorus. Very short 2-second intro. Funky slap-lite bass line, clean funk guitar chops, "
              "Rhodes electric piano, soft brass stabs, light disco hi-hat and soft kick."},
    {"id": "folk", "name": "俏皮民谣", "bpm": 110,
     "style": "Playful acoustic folk pop with a southwest China folk tune flavor, 110 BPM, cheerful, cozy "
              "and quirky, whistle-able hook. Very short 2-second intro of ukulele. Ukulele and acoustic "
              "guitar strums, whistling melody, accordion touches, light cajon, tambourine and soft kick, "
              "upright bass."},
    {"id": "kpop", "name": "K-pop", "bpm": 120,
     "style": "K-pop style bright girl-group pop in Mandarin, 120 BPM, sleek, sweet and addictive, catchy "
              "chant-like hook, clean harmonies. No intro. Glossy synth chords, plucky synth lead, finger "
              "snaps, soft handclaps, light hi-hats, soft punchy kick kept low, smooth synth bass."},
    {"id": "ballad_up", "name": "快抒情", "bpm": 100,
     "style": "Mid-tempo Mandarin lyrical pop ballad with forward momentum, 100 BPM, warm, tender and "
              "uplifting, easy-to-remember melody. 2s piano intro. Eighth-note piano arpeggios, "
              "fingerpicked acoustic guitar, warm string pads swelling in chorus, brushed snare, gentle "
              "kick, round bass. Never dragging."},
    {"id": "sunnyfolk", "name": "阳光民谣", "bpm": 124,
     "style": "Sunny Mandarin acoustic pop, 124 BPM, bright, breezy and juicy, handclap sing-along feel. 2s "
              "ukulele intro. Ukulele and strummed acoustic guitar, light whistling hook, shaker and soft "
              "handclaps, brushed soft kick kept low, warm round bass. No heavy drums, no snare backbeat."},
    {"id": "gentle", "name": "温柔软流行", "bpm": 112,
     "style": "Warm gentle Mandarin soft pop, 112 BPM, tender and soothing with a light bouncy swing, "
              "singable lullaby-soft tone. 2s piano intro. Soft electric piano, music-box bells, airy pad, "
              "brushed snare kept very low, soft rounded kick, mellow bass. Drums sit far behind the vocal."},
    {"id": "glowpop", "name": "光感电音", "bpm": 118,
     "style": "Glossy Mandarin electro-pop, 118 BPM, sleek, premium and luminous, easy sing-along hook. 2s "
              "intro. Filtered plucked synths, glassy bell arpeggio, warm synth bass, finger snaps and "
              "light shaker, rounded soft kick kept low. No drop, no sidechain pump, no heavy drums."},
    {"id": "funkpop", "name": "放克律动流行", "bpm": 122,
     "style": "Playful Mandarin funk-pop, 122 BPM, bouncy, clean and cheeky, catchy sing-along hook. 2s "
              "intro. Slap-lite bass groove, clean funk guitar chops, soft brass stabs, light crisp hi-hat "
              "and soft handclaps, soft kick low in the mix. No drum fills, no heavy backbeat."},
    {"id": "warmguitar", "name": "暖调吉他流行", "bpm": 120,
     "style": "Warm Mandarin guitar pop, 120 BPM, cozy, cheerful and hand-played, friendly band feel that "
              "stays gentle. 2s clean guitar intro. Clean warm electric guitar arpeggios (no distortion), "
              "acoustic strums, soft glockenspiel accents, light tambourine and soft kick kept low, warm "
              "bass."},
    {"id": "cozy", "name": "暖冬绒感", "bpm": 120,
     "style": "Cozy Mandarin winter pop, 120 BPM, warm and hugging, intimate blanket feel with a singable "
              "hook. 2s warm electric piano intro. Wurli electric piano, soft vintage pad, muted soft drums "
              "with light brushed snare, soft round kick, mellow bass, tiny bells. Never loud or driving."},
    {"id": "festive", "name": "喜庆国风", "bpm": 122,
     "style": "Royal-luck Mandarin guofeng pop, 122 BPM, festive and lucky without bombast, big easy chant "
              "hook. 2s pipa intro. Bright pipa and dizi licks, warm yangqin, soft wooden-block and "
              "small-gong accents, light frame drum, soft kick kept low. Festive only in melody, never a "
              "drum barrage."},
    {"id": "drivepop", "name": "硬朗律动流行", "bpm": 128,
     "style": "Confident Mandarin pop, driving modern groove, 128 BPM, punchy, upbeat and clean, singable "
              "hook. 2s clean electric guitar and claps intro. Steady dance-pop groove, soft punchy kick "
              "under the vocal, tight soft claps and shaker, muted clean bass riff, bright synth stabs. No "
              "trap hats, no 808, no drum fills."},
    {"id": "dj_national", "name": "民族流行DJ", "bpm": 124, "negative": DANCE_NEGATIVE,
     "style": "Mandarin Chinese ethnic-pop club remix, 124 BPM, huge bright unison sing-along chorus, "
              "pentatonic folk melody with a soaring female lead answered by a warm male voice, festive and "
              "uplifting. Steady even four-on-the-floor kick, tight punchy electronic claps, plucked guzheng "
              "and erhu hook, bright synth brass stabs, round warm bass, vocal mixed on top. Drums locked and "
              "even, no fills, no drop."},
    {"id": "ethnic_electro", "name": "民族流行电音", "bpm": 122, "negative": DANCE_NEGATIVE,
     "style": "Mandarin ethnic electro-pop, 122 BPM, modern club production under a pentatonic folk melody, "
              "airy sweet female lead with a chanted group hook, dizi and guzheng licks over glassy synth "
              "arpeggios. Soft four-on-the-floor kick, crisp hand claps and shaker, warm analog bass, bright "
              "plucks, shiny and uplifting, vocal in front, no drop."},
    {"id": "ethnic_dj_anthem", "name": "民族风DJ土嗨", "bpm": 128, "tempo_mult": 1.0, "negative": TUHAI_NEGATIVE,
     "style": "Chinese folk-pop EDM, square-dance DJ dance track, 128 BPM four-on-the-floor, male or female "
              "lead vocal (either is fine), heavy bass drums, punchy synth lead, suona-style hook, big drop "
              "chorus with a crowd chant, bright pentatonic folk melody, festive, energetic, catchy, "
              "unapologetically downmarket, Mandarin, lead vocal stays on top of the mix."},
    {"id": "square_dance", "name": "广场舞DJ", "bpm": 126, "negative": DANCE_NEGATIVE,
     "style": "Mandarin square-dance club pop, 126 BPM, simple hugely singable chorus made for group "
              "dancing, cheerful and communal, bright lead synth, plucked folk-instrument hook, steady "
              "four-on-the-floor kick, snappy claps and shaker, warm round bass, clean and energetic, vocal "
              "in front, no drum fills."},
]

# ── 品类 → 曲风（按顺序优先；第一个就是该品类首选）──────────────────────────────
# 匹配方式是「别名出现在品类文本里」，所以别名写短些，避免被别的品类先命中。
CATEGORY_MAP = [
    (("食品饮料", "休闲食品", "食品", "零食", "饮料", "粮油", "调味", "乳品", "烘焙", "糖果"),
     ("bubblegum", "jingle", "folk")),
    (("生鲜", "水果", "蔬菜", "水产", "肉类", "禽蛋", "海鲜"),
     ("sunnyfolk", "folk", "jingle")),
    (("美妆护肤", "美妆", "护肤", "彩妆", "香水"),
     ("glowpop", "kpop", "citypop")),
    (("个护清洁", "个护", "清洁", "洗护", "家清", "日化", "口腔"),
     ("funkpop", "jingle", "kpop")),
    (("母婴用品", "母婴", "奶粉", "辅食", "孕产", "玩具"),
     ("gentle", "ballad_up", "jingle")),
    (("服饰鞋包", "服饰", "女装", "男装", "内衣", "鞋", "箱包", "配饰", "服装"),
     ("warmguitar", "citypop", "kpop")),
    (("运动户外", "运动", "户外", "健身", "骑行", "球类"),
     ("drivepop", "kpop", "citypop")),
    (("家纺", "床上用品", "日用百货", "家居日用", "百货", "家居", "厨房"),
     ("cozy", "folk", "jingle")),
    (("图书", "图书文娱", "文教", "文具", "音像"),
     ("guofeng", "ballad_up", "folk")),
    (("汽车用品", "汽车", "车载", "车品"),
     ("drivepop", "jingle", "festive")),
    (("珠宝文玩", "文玩", "饰品", "收藏", "工艺"),
     ("festive", "guofeng", "jingle")),
    (("3C数码", "数码", "手机", "电脑", "办公"),
     ("kpop", "glowpop", "jingle")),
    (("家电",),
     ("jingle", "kpop", "citypop")),
    (("宠物", "宠物用品"),
     ("folk", "jingle", "kpop")),
]

BY_ID = {s["id"]: s for s in STYLES}

# ── 人群 → 曲风 ───────────────────────────────────────────────────────────
# 先看广告面向谁，再看品类：中老年人群听得惯的是四拍舞曲与喜庆民乐，不是甜妹流行。
ELDERLY_STYLES = ("ethnic_dj_anthem", "dj_national", "square_dance", "festive", "ethnic_electro")

# 商品名、类目、事实、歌词里出现这些词，基本就是冲着中老年/长辈去的。
ELDERLY_HINTS = (
    "中老年", "老年", "老人", "长辈", "爸妈", "父母", "孝敬", "孝心", "送妈妈", "送爸爸", "爷爷奶奶",
    "姥姥", "姥爷", "广场舞", "养生", "滋补", "药膳", "保健", "营养", "补钙", "补气血", "抗老", "抗衰",
    "抗皱", "淡纹", "紧致", "关节", "腰椎", "颈椎", "三高", "血糖", "血压", "助眠", "失眠",
    "染发", "假发", "助行", "拐杖", "放大镜", "老年机", "泡脚", "艾灸", "足浴", "按摩仪",
)

# 中老年人群内部的细分偏好（按商品文本命中，先命中先用；都不命中走 ELDERLY_STYLES 首位）。
ELDERLY_ROUTES = (
    (("护肤", "面霜", "精华", "抗老", "抗皱", "淡纹", "紧致", "美容", "养颜"), "ethnic_dj_anthem"),
    (("送礼", "礼盒", "节庆", "节日", "喜事", "婚庆", "寿宴", "年货", "过年", "拜年"), "festive"),
    (("广场舞", "跳舞", "户外", "散步", "登山", "护膝", "健步鞋"), "square_dance"),
)


def audience_from(text):
    """从商品信息与歌词里判断是不是中老年人群；命中返回 'elderly'，否则 None（按品类默认走）。"""
    t = str(text)
    return "elderly" if any(h in t for h in ELDERLY_HINTS) else None


def category_style(category):
    """按品类取首选曲风；没命中任何品类返回 None。"""
    c = str(category)
    for aliases, ids in CATEGORY_MAP:
        if any(a in c for a in aliases):
            return ids[0]
    return None


def suggest_style(category, text, seed=None):
    """选曲风：先判人群；不是中老年（或判断不了）就从全池随机，不按品类套。

    中老年 → 喜庆国风 / 广场舞 DJ / 土嗨 DJ 这条线（先看文本细分，再看默认优先级）；
    其他人群或不确定 → 随机曲风。返回 (style_id, 依据)。
    seed 只在复现同一单时传，平时不传就是真随机。
    """
    if audience_from(f'{category} {text}') == "elderly":
        t = str(text)
        for words, sid in ELDERLY_ROUTES:
            if any(w in t for w in words):
                return sid, "中老年人群：" + "/".join(words) + " 命中"
        return ELDERLY_STYLES[0], "中老年人群：走土嗨 DJ 默认档"
    rng = random.Random(seed) if seed is not None else random
    return rng.choice([s["id"] for s in STYLES]), "非中老年人群/不确定：随机曲风"


def negative_for(style_id):
    """曲风的避免项：舞曲类用自己的避免项（四拍可以实），其余用统一 NEGATIVE。"""
    return (BY_ID.get(style_id) or {}).get("negative") or NEGATIVE


def check_audience(recipe):
    """中老年人群的广告不能配甜妹洗脑这类曲风；返回错误说明，没问题返回 None。

    人群从商品名 + 类目 + 歌词 + 事实文本一起判断；recipe 里显式写 audience: general 表示
    Agent 已确认不是中老年人群，以显式判断为准。
    """
    aud = (recipe.get("audience") or "").strip()
    if aud and aud not in ("elderly", "general"):
        return f'audience 只能写 elderly / general，现在是 {aud}'
    if aud == "general":
        return None
    text = " ".join([str(recipe.get("product", "")), str(recipe.get("category", ""))] +
                    [x.get("text", "") for x in recipe.get("lyrics", [])] +
                    [f.get("text", "") for f in (recipe.get("facts") or {}).values()])
    if audience_from(text) != "elderly":
        return None
    sid = recipe.get("style_id")
    if sid in ELDERLY_STYLES:
        return None
    rec = suggest_style(recipe.get("category", ""), text)[0]
    return (f'歌词/商品信息看着是奔中老年人群去的，曲风 {sid} 不对味：'
            f'中老年要用 DJ 舞曲或喜庆国风（{" / ".join(ELDERLY_STYLES)}），建议 {rec}；'
            f'确实不是中老年人群就给 recipe 写 audience: general')


def cmd_list(argv):
    print('曲风池（人声在最前；舞曲类鼓实体但均匀，其余鼓压低）：')
    for s in STYLES:
        print(f'  {s["id"]:10s} {s["name"]:6s} {s["bpm"]:>3} BPM')
    print('\n品类 → 曲风（第一个为首选，同类商品沿用同一种）：')
    for aliases, ids in CATEGORY_MAP:
        print(f'  {aliases[0]:8s} → ' + ' > '.join(f'{BY_ID[i]["name"]}({i})' for i in ids))


def cmd_pick(argv):
    """python3 style.py pick <品类> <商品信息/歌词>：按人群与品类给推荐曲风。"""
    if len(argv) < 2:
        print(__doc__)
        return
    sid, why = suggest_style(argv[0], " ".join(argv[1:]))
    print(f'{BY_ID[sid]["name"]}({sid})  {BY_ID[sid]["bpm"]} BPM  ← {why}')


if __name__ == '__main__':
    import sys
    (cmd_pick if len(sys.argv) > 1 and sys.argv[1] == 'pick' else cmd_list)(sys.argv[2:] if len(sys.argv) > 1 else [])
