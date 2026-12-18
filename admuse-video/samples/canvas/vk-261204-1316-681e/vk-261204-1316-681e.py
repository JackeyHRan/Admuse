# 首次使用请先 `vk submit` 按画布里的提示词生成，或把自有素材放到 assets/。
# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）

"""vk-261204-1316-681e · 科普表情包带货（science-meme-ad）· 柔软家居服三件套（带杯）
=======================================================================================
片型：动画科普先行（AN1-AN6 动画旁白 ≈33s → S01-S07 真人推广 ≈73s，全片 ≈105s，720x1280@24fps）。

【知识链】
- 常见认知：家居服「软和就完了」，睡觉穿不穿内衣、厚不厚都无所谓。
- 真实知识点：入睡需要核心体温下降（生理机制）；睡衣太厚不透气会把体热闷在衣服里，
  身体整晚加班散热，反而更难入睡；紧勒的内衣带/腰头让人一整晚无法真正放松。
  「厚了热薄了冷」的换季期（约 15-24℃）用「吊带+可拆开衫」的叠穿结构应对最稳。
- 与商品的关系：本品 = 带杯吊带（承托不紧）+ 薄开衫（随穿随脱）+ 阔腿长裤（松腰头），
  三件套叠穿正好对应上述知识点；「带杯」是商品形态事实，不宣称疗效。
- 科普是生理/穿着事实，穿后感受是剧情演绎，不偷换成功率。

【受众与选角】
- 受众：22-35 岁都市年轻女性，加班晚归、回家就想放松，价格带 399 元中高家居服。
- 选角：人设库 NP001009「林小满」，27 岁，「周末宅家的年轻都市女性，居家慵懒又自在」，
  场景=卧室角落奶油沙发+晨光，默认服装=浅粉色蕾丝边吊带+同色薄开衫+同色阔腿长裤，
  与本品形态一致；同类成年消费者视角，无职业/单位背书。

【梗点】吐槽两句误区：「厚了热 薄了冷」「穿内衣睡觉才对」；不攻击品牌与人群。
  动画段 3 张（闷住/压一整晚/都解决）+ 真人段 3 张（一团棉花/穿内衣睡觉才对/带杯吊带），
  每张从梗词说出点盖到段尾。

【合规】家居服：不宣称治疗功效；科普=生理与穿着事实，感受=剧情演绎；
  画布内不加警示语与品名条（工程链路统一后处理），AI 标识与演绎标识保留。
  商品只出现参考图里有的形态（成套穿着/商品图静态展示），无内包装、无旋转打开等交互。
"""
from videokit.model import (AudioPlan, BgmCue, Cast, Cut, EditPlan, Fx, GenPlan, ImageSpec,
                            Project, PromptBook, RenderPlan, Seconds, Sfx, Shot, SubtitlePolicy,
                            TtsPlan, Voice, shot_at, word)

# ── ① 参考图：人设直引 + 动画首帧（2D 国漫无字插图）+ 表情包 + 商品图 ──
IMAGES = [
    # 讲解人物：NP001009 林小满（人设库带景图直引，卧室沙发场景）
    ImageSpec(name='HOST', kind='persona', prompt='本单选角：27 岁都市女性 林小满（直引不生成），软心形脸、深棕长卷发，'
                     '浅粉蕾丝边吊带+同色薄开衫+阔腿长裤，卧室角落奶油沙发晨光场景'),
    # ── Part A 动画首帧（2D 国漫无字插图，i2va 微动演绎）──
    ImageSpec(name='ILL1', kind='scene',
              prompt='Flat 2D Chinese animation style illustration, a cartoon young woman '
                     'lying in a big bed at night bundled in an oversized thick puffy '
                     'pajama, small red heat wavy lines rising around her and sweat drops '
                     'beside her head, a wall clock with spinning hands behind, dark blue '
                     'cozy bedroom with warm lamp glow, storybook color palette, vertical '
                     'composition, a pure painted scene with clean empty margins'),
    ImageSpec(name='ILL2', kind='scene',
              prompt='Flat 2D Chinese animation style infographic illustration, a cute '
                     'cartoon thermometer with a sliding mercury line and a round sleeping '
                     'face with closed eyes drifting down gently, tiny zzz puffs floating '
                     'up, soft sparkle dust, cute storybook style on a warm beige '
                     'background, vertical composition, pure painted shapes with clean '
                     'empty margins'),
    ImageSpec(name='ILL3', kind='scene',
              prompt='Flat 2D Chinese animation style infographic illustration, a cartoon '
                     'figure wrapped inside a puffy thick cloud-like blanket layer, red '
                     'steam swirls trapped and bouncing inside the layers, small spiral '
                     'stuck marks around the edges, cute storybook style on a warm beige '
                     'background, vertical composition, pure painted shapes with clean '
                     'empty margins'),
    ImageSpec(name='ILL4', kind='scene',
              prompt='Flat 2D Chinese animation style infographic illustration, a cartoon '
                     'woman lying in bed wearing a bra with a red pressure ring squeezing '
                     'under her arm and a tight waistband leaving a red mark line on her '
                     'waist, small squiggle tension marks, pained cute expression, cute '
                     'storybook style on a warm beige background, vertical composition, '
                     'pure painted shapes with clean empty margins'),
    ImageSpec(name='ILL5', kind='scene',
              prompt='Flat 2D Chinese animation style infographic illustration, on the '
                     'left a cartoon figure trapped in a puffy thick blanket with red heat '
                     'swirls, a big friendly arrow swinging from left to right, on the '
                     'right the same figure in a light camisole with a thin open cardigan '
                     'draped over her shoulders and cool blue breeze swirls flowing out, '
                     'sparkles, cute storybook style on a warm beige background, vertical '
                     'composition, pure painted shapes with clean empty margins'),
    ImageSpec(name='ILL6', kind='scene',
              prompt='Flat 2D Chinese animation style infographic illustration, three cute '
                     'cartoon garments floating in a row: a camisole with two soft '
                     'built-in cup pads, a thin open cardigan, and wide-leg pants with a '
                     'lace hem, golden sparkle stars twinkling around, a small soft breeze '
                     'swirl, cute storybook style on a warm beige background, vertical '
                     'composition, pure painted shapes with clean empty margins'),
    # ── 表情包 pack（原创无字猫，直引零成本；卡上文字走 MemeCard jsx）──
    ImageSpec(name='MEME01', kind='prop', prompt='原创表情包·问号猫（直引）'),
    ImageSpec(name='MEME03', kind='prop', prompt='原创表情包·点赞猫（直引）'),
    ImageSpec(name='MEME04', kind='prop', prompt='原创表情包·委屈猫（直引）'),
    ImageSpec(name='MEME05', kind='prop', prompt='原创表情包·担心猫（直引）'),
    ImageSpec(name='MEME06', kind='prop', prompt='原创表情包·墨镜猫（直引）'),
    ImageSpec(name='MEME07', kind='prop', prompt='原创表情包·惊讶猫（直引）'),
    # ── 商品参考图 ──
    ImageSpec(name='PROD_MAIN', kind='prop',
              prompt='柔软家居服三件套（带杯）商品主图，模特穿着吊带、开衫和阔腿长裤，不出现品牌标志'),
    ImageSpec(name='PROD_PLAIN', kind='prop',
              prompt='柔软家居服三件套（带杯）商品图，模特全身穿着三件套，不出现品牌标志'),
]

# ── ② Part A：纯动画科普段（独立生成，无人出镜，TTS 旁白）──────────────
def anim(scene: str) -> str:
    return ('Flat 2D Chinese animation, cute storybook style, smooth cartoon motion, '
            'warm beige color palette. ' + scene)


TAIL = 'non_diegetic_music: N/A'


def broll(scene: str) -> str:
    return (f'Realistic smartphone video, one continuous take, natural phone-held '
            f'camera feel. {scene}\n\n' + TAIL)


# ── ③ B-roll 叠窗素材（shots 内生成，特效按 shot 引用，不手填结果路径）──
SHOTS = [
    # AN1 厚睡衣睡不着（剧情演绎：裹厚睡衣翻来覆去）
    Shot(id='AN1', kind='broll', voice='tts_broll', speaker='host',
         text='你有没有想过，为什么睡觉穿得厚，反而老是翻来覆去？',
         first_frame='scene:ILL1',
         prompt=anim('a cartoon young woman lying in a big bed at night bundled in an '
                     'oversized thick puffy pajama, small red heat wavy lines rising '
                     'around her, sweat drops popping beside her head, she tosses and '
                     'turns side to side, a wall clock with its hands spinning fast, '
                     'dark blue cozy bedroom with warm lamp glow'),
         duration_hint=Seconds(5)),
    # AN2 身体先降温（图解演绎：温度计下滑+睡脸下坠）
    Shot(id='AN2', kind='broll', voice='tts_broll', speaker='host',
         cuts=[
             Cut(text='其实睡觉这件事，身体要先降温。'),
             Cut(text='核心体温降下来，人才容易睡着。'),
         ],
         first_frame='scene:ILL2',
         prompt=anim('a cute cartoon thermometer with the mercury line sliding smoothly '
                     'downward, a round sleeping face with closed eyes drifting down '
                     'gently, tiny zzz puffs floating up, soft sparkle dust, clean warm '
                     'beige infographic background'),
         duration_hint=Seconds(6)),
    # AN3 闷住散热（图解演绎：热气被厚层闷住乱撞）
    Shot(id='AN3', kind='broll', voice='tts_broll', speaker='host',
         cuts=[
             Cut(text='睡衣太厚又不透气，'),
             Cut(text='热气全被闷住，散不出去，身体整晚加班散热。'),
         ],
         first_frame='scene:ILL3',
         prompt=anim('a cartoon figure wrapped inside a puffy thick cloud-like blanket '
                     'layer, red steam swirls trapped and bouncing inside the layers '
                     'trying to escape, small spiral stuck marks wobbling around the '
                     'edges, the figure squirming, warm beige background'),
         duration_hint=Seconds(6)),
    # AN4 勒（图解演绎：内衣带/腰头红压圈）
    Shot(id='AN4', kind='broll', voice='tts_broll', speaker='host',
         cuts=[
             Cut(text='更要命的是勒。'),
             Cut(text='内衣带和紧腰头，压你一整晚，人根本松不下来。'),
         ],
         first_frame='scene:ILL4',
         prompt=anim('a cartoon woman lying in bed wearing a bra with a red pressure '
                     'ring squeezing under her arm, a tight waistband leaving a red mark '
                     'line on her waist, small squiggle tension marks vibrating, she '
                     'pokes at the band with one finger, pained cute expression, warm '
                     'beige background'),
         duration_hint=Seconds(6)),
    # AN5 聪明睡衣（图解演绎：厚层→轻吊带+开衫，凉风 swirl）
    Shot(id='AN5', kind='broll', voice='tts_broll', speaker='host',
         cuts=[
             Cut(text='所以懂行的人，睡衣换得聪明，'),
             Cut(text='透气不贴身，开衫还能随穿随脱。'),
         ],
         first_frame='scene:ILL5',
         prompt=anim('on the left a cartoon figure trapped in a puffy thick blanket '
                     'with red heat swirls, a big friendly arrow swinging from left to '
                     'right, on the right the same figure now in a light camisole with a '
                     'tiny cardigan draped over her shoulders, cool blue breeze swirls '
                     'flowing out, sparkles, warm beige background'),
         duration_hint=Seconds(6)),
    # AN6 三件套叠穿（图解演绎：三件卡通衣物悬浮+星光）
    Shot(id='AN6', kind='broll', voice='tts_broll', speaker='host',
         cuts=[
             Cut(text='带杯吊带温柔承托，不紧不勒。'),
             Cut(text='三件套叠穿，'),
             Cut(text='厚了热薄了冷，全都解决了。'),
         ],
         first_frame='scene:ILL6',
         prompt=anim('three cute cartoon garments floating in a row like a magic '
                     'flatlay: a camisole with two soft built-in cup pads, a thin open '
                     'cardigan, and wide-leg pants with a lace hem, gentle up-down '
                     'bobbing motion, golden sparkle stars twinkling around, a small '
                     'soft breeze swirl, warm beige background'),
         duration_hint=Seconds(7)),

    # ── Part B：真人推广段（native 原声，27 岁同类消费者，卧室沙发）──────
    Shot(id='S01', kind='talk',
         soundscape='a cozy warm bedroom corner at late afternoon, faint city hum far '
                    'away and soft curtain rustle, close-miked room tone with a relaxed '
                    'lazy feel',
         cuts=[
             Cut(text='大家好，我是小满，二十七岁的打工人，下班就想瘫成一团棉花。', speaker='host',
                 framing='in the cozy bedroom corner, medium frontal shot of her sitting '
                         'on the cream linen sofa, waving in greeting',
                 action='She offers a small friendly hello wave with a soft relaxed '
                        'smile, then lets her hand settle on her lap, a lazy unhurried '
                        'cadence like talking to a close friend.'),
             Cut(text='每天回家往沙发上一窝，家居服就是我靠得最紧的那一套。', speaker='host',
                 framing='in the same bedroom corner, closer frontal shot',
                 action='She tilts her head slightly with a small amused shrug, eyes '
                        'drifting down for a beat like picturing herself flopping onto '
                        'the sofa, then a soft smile.'),
         ],
         refs=('persona:HOST',), cps=5.5),
    Shot(id='S02', kind='talk',
         soundscape='the same bedroom corner, warm light shifting, close-miked room tone '
                    'with a matter-of-fact sharing feel',
         cuts=[
             Cut(text='我以前总觉得，家居服软和就完了，睡觉还穿内衣。', speaker='host',
                 framing='in the same bedroom corner, medium shot from a slight side angle',
                 action='She raises one eyebrow with a self-deprecating half smile, '
                        'making a tiny air-quotes gesture as she admits the old habit, '
                        'head tilting slightly.'),
             Cut(text='穿了一阵才发现，勒腰、压肩，一整晚翻来覆去睡不踏实。', speaker='host',
                 framing='in the same bedroom corner, closer frontal shot',
                 action='She winces lightly and presses one hand to her waist as if '
                        'remembering the mark, a dry knowing laugh at the end.'),
         ],
         refs=('persona:HOST',), cps=5.5),
    Shot(id='S03', kind='talk',
         soundscape='the same bedroom corner, evening lamplight, close-miked room tone '
                    'with a soft reflective feel',
         cuts=[
             Cut(text='后来我才想明白，睡不好别急着怪床，可能是睡衣没穿对。', speaker='host',
                 framing='in the same bedroom corner, medium frontal shot, she leans '
                         'back on the sofa',
                 action='She leans back with a slow thoughtful nod, one finger tapping '
                        'her chin lightly, voice lowering like a realization landing.'),
             Cut(text='换对之后差别真的大，一整晚身上不压，人松下来，入睡都快了。', speaker='host',
                 framing='in the same bedroom corner, closer shot, hands open on her lap',
                 action='Her eyes brighten with a satisfied exhale, a soft genuine '
                        'smile like drifting off for a second, hands resting calmly.'),
         ],
         refs=('persona:HOST',), cps=5.5),
    Shot(id='S04', kind='talk',
         soundscape='the same bedroom corner, brightening energy, close-miked room tone '
                    'with a bright pleased feel',
         cuts=[
             Cut(text='我现在就穿带杯吊带，晚上不用穿内衣，配一件薄开衫，', speaker='host',
                 framing='in the same bedroom corner, medium frontal shot, she lifts the '
                         'cardigan hem slightly to show the set',
                 action='She gestures down to her own outfit with a soft proud smile, '
                        'small deliberate movement, eyes on the lens making the point.'),
             Cut(text='热了脱了，冷了穿上，半夜再也不用摸黑找衣服。', speaker='host',
                 framing='in the same bedroom corner, closer shot',
                 action='She mimes zipping a cardigan closed with one hand in a playful '
                        'little motion, a light giggle at the end.'),
         ],
         refs=('persona:HOST',), cps=5.5),
    Shot(id='S05', kind='talk',
         soundscape='the same bedroom corner, soft daylight, close-miked room tone with '
                    'a presentation feel',
         cuts=[
             Cut(text='这款柔软家居服是三件套，', speaker='host',
                 framing='in the same bedroom corner, medium frontal shot, posture relaxed',
                 action='She introduces the set with a calm clear tone, one small '
                        'steady nod, hands resting calmly on her lap.'),
             Cut(text='带杯吊带、薄开衫、阔腿长裤，一套全齐。', speaker='host',
                 framing='in the same bedroom corner, closer shot',
                 action='Her cadence is steady, a small finger-point marking each item '
                        'like counting, eyes on the lens.'),
             Cut(text='摸上去软软糯糯，边边上还有蕾丝，居家穿着就是舒服。', speaker='host',
                 framing='in the same bedroom corner, closer warm shot',
                 action='She runs one hand across the soft fabric on her thigh with a '
                        'content closed-eye smile, then looks back at the lens.'),
         ],
         refs=('persona:HOST',), cps=5.5),
    Shot(id='S06', kind='talk',
         soundscape='the same bedroom corner, warm afternoon light, close-miked room tone '
                    'with a checklist advisory feel',
         cuts=[
             Cut(text='挑家居服我建议看两条，一看面料透不透气，二看内搭勒不勒。', speaker='host',
                 framing='in the same bedroom corner, medium frontal shot',
                 action='Her cadence is steady and friendly, a small finger-point '
                        'marking each of the two items like counting on her fingers, '
                        'eyes on the lens.'),
             Cut(text='这套两条都占，三百九十九三件，算下来单件很划算。', speaker='host',
                 framing='in the same bedroom corner, closer shot with a warm smile',
                 action='She does a satisfied little thumbs-up and softens into a warm '
                        'smile, voice bright like closing a good deal.'),
         ],
         refs=('persona:HOST',), cps=5.5),
    Shot(id='S07', kind='talk',
         soundscape='the same bedroom corner at golden hour, soft warm light on the sheer '
                    'curtain, close-miked room tone with a gentle closing feel',
         cuts=[
             Cut(text='如果你也是那种，回家就想瘫的人，别将就了。', speaker='host',
                 framing='in the same bedroom corner, medium frontal shot, hands folded',
                 action='A soft understanding nod, like recognizing herself in the '
                        'viewer, a gentle inviting look into the lens.'),
             Cut(text='点开下方链接，把这套软绵绵三件套带回家，今晚开始睡聪明。', speaker='host',
                 framing='in the same bedroom corner, closer warm shot',
                 action='She presses both hands together over her chest with a soft '
                        'genuine smile, voice warm like handing something cozy over.'),
         ],
         refs=('persona:HOST',), cps=5.5),

    # ── B-roll 叠窗（shots 内生成，特效按 shot 引用）──
    Shot(id='BR1', kind='broll', voice='silent',
         prompt=broll('A young woman tossing and turning in bed at night, dim warm '
                      'bedside lamp, she turns over under a light duvet, pats the '
                      'pillow and sighs softly, quiet intimate bedroom atmosphere'),
         duration_hint=Seconds(4)),
    Shot(id='BR2', kind='broll', voice='silent',
         prompt=broll('A dim bedroom at night, a young woman sitting up in bed reaching '
                      'for a light cardigan on the bed edge, faint phone screen glow on '
                      'the wall, soft warm lamp light, quiet intimate moment'),
         duration_hint=Seconds(4)),
    Shot(id='BR3', kind='broll', voice='silent',
         prompt=broll("Close-up of a young woman's hand gently stroking a soft pale "
                      'pink knit fabric draped over her lap, warm window light, shallow '
                      'depth of field, cozy home atmosphere'),
         duration_hint=Seconds(4)),
    Shot(id='BR4', kind='broll', voice='silent',
         prompt=broll('A young woman in cozy loungewear sitting cross-legged on a cream '
                      'linen sofa in a warm sunlit bedroom corner, hugging a soft '
                      'cushion, relaxing with a soft smile, sheer curtain glowing'),
         duration_hint=Seconds(4)),
]

# TTS 旁白音色：火山擎苍（沉稳男声），atempo 1.15 ≈ 5.1 字/s 科普旁白语速
HOST_VOICE = Voice(key='host', engine='volcano', voice_type='BV701_streaming',
                   speed=1.0, atempo=1.15)

# ── ④ 特效层（时间一律锚在台词上）────────────────────────────────────
FX = [
    # ── L1 开场钩子：公共特效 blockhook（色块横擦 → 逐字落下），压在 AN1 顶部 ──
    Fx(id='l1-hook', kind='blockhook', start=shot_at('AN1', 'start'), end=shot_at('AN1', 'end'),
       data={'l1': '睡觉穿得厚', 'l2': '反而睡不着？'}),

    # ── L2 纸卡：公共特效 notecard（横线纸手写逐字 + 荧光笔/圈线）──
    Fx(id='note-an2', kind='notecard', start=word('AN2', '其实'), end=word('AN2', '容易'),
       data={'title': '身体先降温', 'keyword': '降温', 'hlColor': 'pink', 'y': 300}),
    # AN5 核心反转＝全片记忆锚点：逐字写出 → 圈线
    Fx(id='note-an5', kind='notecard', start=word('AN5', '懂行'), end=shot_at('AN5', 'end'),
       beats={'line2': word('AN5', '随穿')},
       data={'title': '聪明睡衣', 'body': '= 带杯+随穿随脱', 'keyword': '随穿随脱',
             'mark': 'circle', 'bodySize': 80, 'y': 480}),

    # ── Part A 表情包卡：从梗词说出点盖到段尾（旁白继续）──
    Fx(id='meme1', kind='memecard', tsx='vk-261204-1316-681e_fx::MemeCard',
       start=word('AN3', '闷住'), end=shot_at('AN3', 'end'),
       data={'img': 'img:MEME05', 'caption': '厚了热 薄了冷', 'color': '#FF9A62',
             'bg': '#F7EEDB', 'paper': True, 'light': True, 'mark': True, 'imgH': 540,
             'fadeOut': 0}),
    Fx(id='meme2', kind='memecard', tsx='vk-261204-1316-681e_fx::MemeCard',
       start=word('AN4', '勒'), end=shot_at('AN4', 'end'),
       data={'img': 'img:MEME04', 'caption': '压了一整晚', 'color': '#FF9A62',
             'bg': '#F7EEDB', 'paper': True, 'light': True, 'mark': True, 'zoom': 1.2,
             'fadeOut': 0}),
    Fx(id='meme3', kind='memecard', tsx='vk-261204-1316-681e_fx::MemeCard',
       start=word('AN6', '都解决'), end=shot_at('AN6', 'end'),
       data={'img': 'img:MEME06', 'caption': '聪明睡衣 就这个', 'color': '#8FB8FF',
             'bg': '#F7EEDB', 'paper': True, 'light': True, 'mark': True, 'zoom': 1.2,
             'fadeOut': 0}),

    # ── Part B 真人段 ──
    Fx(id='meme6', kind='memecard', tsx='vk-261204-1316-681e_fx::MemeCard',
       start=word('S01', '一团棉花'), end=shot_at('S01', 'end'),
       data={'img': 'img:MEME07', 'caption': '我：一团棉花', 'color': '#FFC53D',
             'bg': '#F7EEDB', 'paper': True, 'light': True, 'mark': True, 'zoom': 1.2,
             'fadeOut': 0}),
    Fx(id='meme4', kind='memecard', tsx='vk-261204-1316-681e_fx::MemeCard',
       start=word('S02', '穿内衣'), end=word('S02', '勒腰'),
       data={'img': 'img:MEME01', 'caption': '穿内衣睡觉才对？', 'color': '#FFC53D',
             'bg': '#F7EEDB', 'paper': True, 'light': True, 'mark': True, 'zoom': 1.2,
             'fadeOut': 0}),
    Fx(id='br-toss', kind='broll', start=word('S02', '翻来覆去'), duration=Seconds(2.4),
       data={'shot': 'BR1'}),
    Fx(id='meme5', kind='memecard', tsx='vk-261204-1316-681e_fx::MemeCard',
       start=word('S04', '带杯'), end=word('S04', '内衣'),
       data={'img': 'img:MEME03', 'caption': '带杯吊带 不压了', 'color': '#8FB8FF',
             'bg': '#F7EEDB', 'paper': True, 'light': True, 'mark': True, 'zoom': 1.2,
             'fadeOut': 0}),
    Fx(id='br-midnight', kind='broll', start=word('S04', '半夜'), duration=Seconds(2.4),
       data={'shot': 'BR2'}),
    # 商品形态卡：静态展示商品图（只出现参考图里有的形态）
    Fx(id='ill5', kind='infocard', tsx='vk-261204-1316-681e_fx::InfoCard',
       start=word('S05', '三件套'), end=word('S05', '全齐'),
       data={'img': 'img:PROD_MAIN', 'title': '柔软家居服三件套',
             'sub': '带杯吊带 · 薄开衫 · 阔腿长裤',
             'paper': True, 'paste': False, 'fit': 'contain', 'imgH': 620}),
    Fx(id='br-fabric', kind='broll', start=word('S05', '软软'), duration=Seconds(2.6),
       data={'shot': 'BR3'}),
    # 选购笔记：底部两格数字逐条对上口播（399 → 3件）
    Fx(id='box1', kind='mednote', tsx='vk-261204-1316-681e_fx::MedNote',
       start=word('S06', '两条'), end=word('S06', '划算'),
       beats={'c1': word('S06', '三百九十九'), 'c2': word('S06', '三件')},
       data={'img': 'img:PROD_MAIN', 'title': '挑家居服看两条', 'titleSerif': False,
             'note': '一看面料透不透气|二看内搭勒不勒',
             'cells': ['399|元一套', '3|件', '0|勒痕']}),
    Fx(id='br-flop', kind='broll', start=word('S07', '瘫'), duration=Seconds(2.4),
       data={'shot': 'BR4'}),
    # 「点开下方链接」做成盖章砸字，落在商品卡纸下沿与 AI 标识之间
    Fx(id='cta-link', kind='stampword', start=word('S07', '下方'), end=shot_at('S07', 'end'),
       data={'text': '点开下方链接', 'top': 1520, 'size': 74, 'color': '#FFF6E4',
             'bg': '#B2452F', 'stroke': '#7A2418', 'shake': 8, 'ring': False}),
    Fx(id='box2', kind='boxnote', tsx='vk-261204-1316-681e_fx::BoxNote',
       start=word('S07', '把'), end=word('S07', '睡聪明'),
       data={'img': 'img:PROD_PLAIN', 'title': '把软绵绵带回家',
             'note': '柔软家居服三件套（带杯）|399元 · 吊带开衫长裤齐活'}),
    # ── L3 收口金色花字（公共特效 neonword：金色外发光 + 驻留呼吸）──
    Fx(id='l3-cta', kind='neonword', start=word('S07', '睡聪明'), end=shot_at('S07', 'end'),
       data={'text': '软绵绵·不勒痕', 'size': 132, 'color': '#FFF6DE',
             'glow': '#FFC24A', 'stroke': 'rgba(74,38,10,0.55)',
             'top': 1300, 'breathe': True, 'fade': 0}),

    # ── 常驻角标（默认左下 MUSE「AI生成」logo；画布内不加警示语）──
    Fx(id='wm', kind='watermark', layer='float',
       start=shot_at('AN1', 'start'), end=shot_at('S07', 'end'), data={}),
]

# ── 音效：钩子卡 + 表情包卡 pop ───────────────────────────────────────
SFX = [
]

# ── ⑤ Cast（Part B 真人，同类消费者，无职业身份）+ 音色表（Part A TTS）─
WHO = (
    'The woman is exactly the person in the reference portrait: same face, a 27-year-old '
    'Chinese woman with a soft heart-shaped face, warm brown eyes, long dark brown hair '
    'falling loose past the shoulders with a slight natural wave, light natural makeup, '
    'gentle relaxed smile, fair smooth skin. She wears a pale pink lace-trim camisole '
    'under a matching thin pink cardigan, with pale pink wide-leg pants. She sits with a '
    'relaxed lounging posture and keeps gestures small and soft, hands resting on her lap '
    'while talking; the frame holds only her and the room.')
ROOM = ('Realistic smartphone video, natural phone-held camera feel, soft warm window '
        'light, a cozy bedroom corner with a cream linen sofa, pale pink and cream tones, '
        'a soft sheer curtain glowing behind her, a small side table with a vase of pink '
        'flowers softly blurred. Her face, hair and outfit stay identical across all cuts '
        'of this clip.')

CAST = (
    Cast(key='host', name='小满', name_en='xiaoman',
         identity_block=WHO,
         timbre='a warm soft 27-year-old Mandarin female voice, bright and relaxed, like '
                'a young office worker chatting with a close friend after work, unhurried '
                'with small amused laughs, key words delivered with a soft firm emphasis, '
                'gentle rising curiosity on questions',
         look_ref='persona:HOST', look_refs=()),
)

# ── ⑥ 项目参数 ────────────────────────────────────────────────────────
PROJECT = Project(
    cast=CAST,
    voices=(HOST_VOICE,),          # Part A TTS 旁白音色
    tts=TtsPlan(cps=5.2, lead=Seconds(0.12), line_eq_dbfs=-3.0, limiter=0.85),
    title='柔软家居服三件套（带杯）· 动画科普与口播',
    slug='科普表情包带货-柔软家居服三件套',
    voice='native',                # Part B 默认 native；AN 段显式 voice='tts_broll'
    shots=SHOTS,
    images=IMAGES,
    gen=GenPlan(seed_base=26120, max_parallel=9),
    fx=FX,
    sfx=SFX,
    subtitle=SubtitlePolicy(style='stroke', max_chars=12, font_size=36, bottom=440,
                            side_margin=46,
                            known_phrases=('家居服', '软绵绵', '三件套', '带杯',
                                           '三百九十九', '蕾丝', '阔腿', '打工人'),
                            suppress=('点开下方链接',), suppress_dup_flower=True,
                            line_pad=Seconds(0.0)),
    edit=EditPlan(trim_edges=False, trim_breath=True,
                  breath_min_silence=Seconds(0.8)),
    audio=AudioPlan(bgm=[]),   # 需要时可添加获准使用的配乐。
    render=RenderPlan(width=720, height=1280, fps=24, crf=18, workers=16),
    assets_root='',
)
