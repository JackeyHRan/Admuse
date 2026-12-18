# 首次使用请先 `vk submit` 按画布里的提示词生成，或把自有素材放到 assets/。
# -*- coding: utf-8 -*-
# flake8: noqa: E501
# pylint: disable=line-too-long

# 可按需求修改 PROD 及人物参考图的提示词，也可指定获准使用的本地素材。
# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）

"""疯抢前贴 + 下沉硬广 · 不生图版 · 玻璃茶壶套装（一壶四杯）
前 11s 菜市场抢购现场 ＋ 硬切 54s 快手风纯硬广，全片约 65s，全 AI，不拼原片，全程不生成任何图片。

动笔前定的六件事（依据）：
  1) 目标人群：45–65 岁中老年家庭掌勺人（偏男），住老小区、小城镇集市街，天天喝茶，
     在家拿豁口缸子、老水壶对付，舍不得花几十块买一套像样的茶具。
  2) 三个使用场景（原片 ASR 无使用场景说法，按品类推理，每场景一个、画面里都有落点）：
     - A1 段后半个：货车司机车斗/驾驶室（车斗里一套、驾驶室里一套）
     - A2 段前半个：老小区厨房台面（台面一套、储物间一套）
     - C1 段后半个：公园树荫长椅（遛弯带一套，树底下一杯）
  3) 现场档次：新人价 1 分钱，下沉档 → 社区菜市场门口抢购堆头。
  4) 抢的是什么（全部核实过）：平台新人活动，上百样 1 分钱起、包邮到家、一个账号限一单
     （原片 ASR「上百种商品即可1分钱起购买，还能包邮到家」「一个账号只能薅一单」，营销卖点「1分钱」）。
  5) 谁在抢（4 位，人设库现成档案，外观互不撞）：
     - 摊位老周 NP000276（52 男，菜市场干货摊位，自来水泥点讲解收口+到货）
     - 货车司机 NP000759（42 男，夸张甲：车斗驾驶室）
     - 春兰阿姨 NP000647（55 女家庭主妇，夸张乙：厨房）
     - 晨练大爷 NP000694（62 男退休，长辈位：公园树荫）
  6) 卖点（翻成人话，出处=商品标题【1000ML一壶+四杯套装/带滤网/耐高温玻璃/京东物流】）：
     - 1000 毫升大壶一壶四杯，一家人杯正好够
     - 里头不锈钢滤网，茶叶在网里，杯里不漂渣
     - 玻璃的开水直接灌，不是塑料没塑料味
     - 一套杯都配齐，京东物流送到家

纪律：不拼客户原片（原片电陶炉款只读结构与机制）；商品只静态展示/稳定手持，画面不演开盖拧盖倒水；
两段硬切；BGM 只铺 A1–A4；横幅一段一条首尾相接；右侧竖排警示语全片常驻。
"""
from videokit.model import (AudioPlan, BgmCue, Cast, Cut, EditPlan, Fx, GenPlan, ImageSpec,
                            Project, PromptBook, RenderPlan, Seconds, Shot,
                            SubtitlePolicy, shot_at)

A = 'assets'

# ══════════════ 角色常量（人设库现成档案，本版不生图不补图）══════════════
MAIN_LOOK = ('the 52-year-old Chinese man who keeps a dry-goods stall in the community wet market, short black '
             'hair with heavy grey at the temples, a wide friendly face, thick eyebrows, weathered skin with faint '
             'stubble, deep smile lines, wearing an olive green padded vest over a grey knit crew-neck sweater')
MAIN_VOICE = ('a loud hearty Mandarin male voice around fifty, warm mid-low timbre, bursting out with big dad '
              'energy like boasting at the neighbourhood gate, punchy emphases, a big proud laugh at the end')
DRIVER_LOOK = ('the 42-year-old Chinese truck driver, short black hair, a long square face with a lean weathered '
               'look, faint stubble along the jaw, tanned skin, wearing a worn dark navy work jacket with brass '
               'buttons over a grey crew-neck T-shirt')
DRIVER_VOICE = ('a big-voiced Chinese male voice in his early forties, low and a little rough, talking fast with '
                'a laugh in it, like he is bragging to his mates on the road')
AUNTY_LOOK = ('the 55-year-old Chinese housewife, curly brown ear-length hair, a round open face, bright eyes, '
              'light everyday makeup, wearing a light blue collared linen shirt')
AUNTY_VOICE = ('a loud warm Chinese female voice in her mid fifties, quick and gregarious, sharing news with '
               'neighbours, punchy on every price')
ELDER_LOOK = ('the 62-year-old Chinese retired old man, short neat grey hair, a square face with deep lines, '
              'calm bright eyes, a navy blue zip-up jacket over a dark inner shirt')
ELDER_VOICE = ('a warm raspy Mandarin male voice around sixty, mid-low timbre, a single loud enthusiastic burst '
               'delivery, hearty and convincing')
CAM_VOICE = 'a young Chinese male off-camera voice in his late twenties, excited and amused, quick clipped phrases'

GOODS = ('the glass teapot set: a round clear borosilicate glass teapot filled with amber tea, a smooth black side '
         'handle on the right, a flat black lid on top and a stainless steel collar under the lid, plus four small '
         'clear glass cups each with a black handle and a black base; no tray in the scene, the lid always stays on '
         'and shut')

# ══════════════ 参考图（只挂现成图，不生图）══════════════
IMAGES = [
    ImageSpec(prompt=('a 52-year-old Chinese man with short black hair slightly greying at the temples, a broad honest face with light stubble and deep smile lines, wearing a dark olive-green padded vest over a grey knit sweater. Wearing 墨绿棉马甲配灰色毛衣. Setting: a neighbourhood street in winter soft daylight, bare plane trees and pale grey buildings softly blurred behind. Real photography, clean neutral background, soft even studio light, no text, no logo, no watermark.'), name='MAIN', kind='persona', size='896x1184',
              note='摊位老周的带景参考图'),
    ImageSpec(name='DRIVER', kind='persona', size='896x1184',
              prompt=('A 42-year-old Chinese truck driver, short black hair, a long square face with a lean '
                      'weathered look, faint stubble along the jaw, tanned skin, wearing a worn dark navy work '
                      'jacket with brass buttons over a grey crew-neck T-shirt. Front-facing half-body portrait, '
                      'clean neutral background, soft light, real skin texture, no text, no logo, no watermark.'),
              note='货车司机的带景参考图'),
    ImageSpec(name='AUNTY', kind='persona', size='896x1184',
              prompt=('A 55-year-old Chinese housewife, curly brown ear-length hair, a round open face, bright eyes, '
                      'light everyday makeup, wearing a light blue collared linen shirt. Front-facing half-body '
                      'portrait, clean neutral background, soft light, real skin texture, no text, no logo.'),
              note='春兰阿姨的带景参考图'),
    ImageSpec(name='ELDER', kind='persona', size='896x1184',
              prompt=('A 62-year-old Chinese retired man, short neat grey hair, a square face with deep lines, calm '
                      'bright eyes, a navy blue zip-up jacket over a dark inner shirt. Front-facing half-body '
                      'portrait, clean neutral background, soft light, real skin texture, no text, no logo.'),
              note='晨练大爷的带景参考图'),
    # 商品真图：人工上传拼图（最高优先级，锁商品外观），商品在画面里完整出现（一壶四杯+滤网）
    ImageSpec(name='PROD', kind='prop', size='1024x1024',
              prompt=('Product reference photo: a 1000 ml glass teapot set with four matching glass cups and a '
                      'stainless-steel infuser, clear borosilicate glass body with a black handle and black lid, the '
                      'four cups arranged beside the pot, no tray, clean white seamless background, soft even studio '
                      'light, gentle reflections on the glass, catalogue style, sharp focus, no readable text, '
                      'no logo, no watermark.'),
              note='商品参考：1000ML 玻璃茶壶一壶四杯套装；按提示词生成参考图'),
]
# 场景不生图：每镜 action 前两句就是场景描述，同一场景复用同一段描述。

SCENE_MARKET = ('the entrance of a small community wet market on a cold morning, an outdoor display table in the '
                'middle of the walkway heaped with brown cartons stacked to head height, one open carton on the near '
                'corner of the table showing the glass teapots with their black side handles and amber tea inside, '
                'the grey sky overhead with bare tree branches, a concrete ground with scattered plastic bags and a '
                'few empty crates, a dense crowd of padded-coat shoppers standing shoulder to shoulder, most of them '
                'with backs or profiles to the camera')
SCENE_STALL = ('inside the wet market in front of the uncle\'s small dry-goods stall, a wooden table piled with '
               'bags of dried goods and snack packages, a scale and a red plastic stool at the side, fluorescent '
               'tube lights overhead with grey daylight seeping in from the market entrance, other shoppers with '
               'backs to the camera passing by, concrete floor with scattered plastic bags')
SCENE_TRUCK = ('the side of a flatbed light truck parked in an open logistics yard, the cargo bed loaded with brown '
               'cartons strapped by rope, one full set of the glass teapot and four small black-handled cups resting '
               'on top of the cartons, dusty concrete ground, stacked shipping pallets and a low iron fence behind, '
               'a few other trucks blurred in the far background, overcast daylight')
SCENE_KITCHEN = ('a bright small kitchen in an old residential block, white tiled walls, a grey stone countertop '
                 'running along the window, one full set of the glass teapot with four small black-handled cups '
                 'standing on a wooden board at the left end of the counter, a rice cooker and a kettle at the far '
                 'end, warm daylight through the window, a few hanging kitchen utensils on the wall')
SCENE_DOOR = ('the entrance of an old residential block, a dark steel door and a small concrete stoop, a shoe rack '
              'with old shoes and a parcel at the side, a grey tiled wall, overcast daylight, the street with '
              'passing scooters blurred behind')
SCENE_PARK = ('under a big leafless tree at the entrance of a small community park in winter, a concrete bench, a '
              'small wooden board on the bench with four small black-handled glass cups standing on it, the grey '
              'park path, a few distant shoppers with backs to the camera strolling, overcast flat daylight')

SCENE_SOUND = ('a small community wet market entrance on a cold morning: dozens of shoppers and vendors calling out '
               'at once, plastic bags rustling, cartons dragged across concrete, boots scuffing, a muffled loudhailer '
               'announcement somewhere behind; the crowd noise runs unbroken from the first frame to the last, '
               'sitting about -22 dB under the voices, clearly lower than the talking, and it stays at the same low '
               'bed between lines and never drops to silence')

# ══════════════ 逐镜 action（场景前两句 + 商品从第一帧起 + 一个手部动作 + 不往下指）══════════════
S01_CUT1 = ('Handheld vertical phone footage, first-person view: the holder walks fast through '
            + SCENE_MARKET + ', the phone held at chest height and bouncing with each quick step, the display table '
            'rushing into the left of the frame with cartons stacked to head height, the open carton on the near '
            'corner already showing the glass teapots.')
S01_CUT2 = ('The holder cranes the phone up and sideways to look over and between the shoulders at '
            + SCENE_MARKET + ': a brief gap opens in the crowd and through it the display table is visible, heaped '
            'with cartons, one glass teapot with amber tea inside standing at the edge of the table; the gap closes '
            'again as two shoppers lean in and reach over each other, elbows and shoulders jostling right in front '
            'of the lens.')
S01_CUT3 = ('The phone is stuck behind the crowd at ' + SCENE_MARKET + ', bobbing as people press in: padded coat '
            'backs, a knitted scarf and raised arms fill the frame, one glass teapot held up in a fist near the top '
            'of the frame, cartons passing overhead, the ground crowded with shuffling boots, the pile glimpsed in '
            'slivers between the bodies.')
S02_ACT = ('New handheld angle, a hard cut, the phone at chest height among the crowd at ' + SCENE_MARKET + ': the '
           'uncle {sub:MAIN} shoulders his way out of the packed bodies toward the phone, body still twisted '
           'sideways, one ' + GOODS + ' already gripped in his raised fist by its black side handle from the first '
           'frame and stays inside his fingers the whole time, he plants his feet and swings his head to the lens, '
           'chin lifted, talking straight at the phone; at the price line he lifts the teapot up to chest height, '
           'tilted a little away from the lens, gets bumped from behind mid-sentence, hugs it closer and keeps '
           'talking to the lens. His hands never move into the lower part of the frame.')
A1_ACT = ('Static handheld selfie framing, the phone held slightly above eye level: the uncle {sub:MAIN} stands at '
          'his own dry-goods stall ' + SCENE_STALL + ', leaning in toward the lens and shouting his complaint right '
          'into it; one ' + GOODS + ' is already gripped in his raised fist by its black side handle from the first '
          'frame and stays inside his fingers the whole time, shaken once beside his face at the punchline, while '
          'his other hand stays open and still at chest height with nothing in it. He never opens the lid. Both '
          'hands stay in the upper half of the frame and never point down.')
A2_ACT = ('Handheld selfie framing at ' + SCENE_TRUCK + ': the truck driver {sub:DRIVER} stands by the cargo bed, '
          'the phone held low so he is seen from the chest up; one ' + GOODS + ' is already gripped in his raised '
          'fist by its black side handle at chest height from the first frame and stays inside his fingers the whole '
          'time, while his other hand gives one open-palmed sweep across the cartons in the bed at the last line; '
          'exactly one is in his fist and nothing else drifts through the air. He never opens the lid. Both hands '
          'stay in the upper half of the frame and never point down.')
A3_ACT = ('Handheld selfie framing at ' + SCENE_KITCHEN + ': the housewife {sub:AUNTY} stands at the counter, one '
          + GOODS + ' is already gripped in her raised fist by its black side handle at chest height from the first '
          'frame and rocks slightly as she talks, staying inside her fingers the whole time, while her other hand '
          'stays open and still beside it with nothing in it; exactly two sets exist in the scene and nothing else '
          'drifts through the air. She never opens the lid. Both hands stay in the upper half of the frame and never '
          'point down.')
A6_ACT = ('Handheld selfie framing at ' + SCENE_DOOR + ': the uncle {sub:MAIN} has a plain brown cardboard parcel '
          'clamped under his left armpit, sealed and unopened, held only by the pressed-down arm with no hand on it; '
          'his right hand holds one ' + GOODS + ' up beside his cheek by its black side handle and gives it one small '
          'shake at the last line, then he nods hard at the lens. He has exactly two hands in the frame and only the '
          'right one is doing anything. He never opens the parcel and never opens the teapot. Both hands stay in the '
          'upper half of the frame and never point down.')
C1_ACT = ('Handheld selfie framing back at his own dry-goods stall ' + SCENE_STALL + ', the phone held slightly '
          'above eye level: the uncle {sub:MAIN} leans toward the lens with one ' + GOODS + ' gripped in his raised '
          'fist by its black side handle, counting on the fingers of his other hand at each point, then sweeps his '
          'other arm across the stall behind him at the last line; the phone screen stays turned away from the '
          'camera. He never opens the lid. Both hands stay in the upper half of the frame and never point down.')
D1_ACT = ('Handheld selfie framing at ' + SCENE_PARK + ': the old man {sub:ELDER} sits on the concrete bench, one '
          + GOODS + ' is already gripped in his raised fist by its black side handle at chest height from the first '
          'frame and stays inside his fingers the whole time, he leans forward toward the lens and talks loudly, '
          'then taps the glass body twice with a fingernail at the last line; exactly one is in his fist and nothing '
          'else drifts through the air. He never opens the lid. Both hands stay in the upper half of the frame and '
          'never point down.')
B1_CUT1 = ('Handheld selfie framing at ' + SCENE_DOOR + ', the phone held slightly above eye level: the uncle '
           '{sub:MAIN} holds the teapot up beside his face by its black side handle in a closed fist and spreads his '
           'free palm flat beside the pot\'s body to show how big it is, grinning at the lens; it stays in that fist '
           'the whole time. He never opens the lid. Both hands stay in the upper half of the frame and never point '
           'down.')
B1_CUT2 = ('Quick lower hand-held angle a beat later at ' + SCENE_DOOR + ': the same one stays gripped in his fist '
           'from the first frame, held up beside his face by its black side handle tilted a little away from the '
           'lens, while his other hand throws a thumbs-up up beside his shoulder and holds it there; the steel door '
           'and shoe rack behind him. He never opens the lid. Both hands stay in the upper half of the frame and '
           'never point down.')
B2_CUT1 = ('Tighter hand-held framing pushed in on his upper body at ' + SCENE_DOOR + ': only the one teapot is in '
           'his hands, held up at chest height by its black side handle, and he flicks the side of the glass body '
           'twice with a fingernail so it rings, then taps the body again at the punchline; his other hand stays '
           'open beside it with nothing in it and he never touches the lid. Both hands stay in the upper half of the '
           'frame and never point down.')
B2_CUT2 = ('Wider hand-held framing, a beat later at ' + SCENE_DOOR + ': his fist stays closed around the black side '
           'handle and pins the teapot flat against his chest the whole time, so it travels with his hand and never '
           'hangs on its own, while his other hand taps his own chest beside it twice, eyebrows up, shouting the '
           'last line straight into the phone, the concrete stoop and grey wall behind him; both hands stay in the '
           'upper half of the frame. He never opens the lid.')
A4_CUT1 = ('Same stall, tighter handheld framing pushed in on his face ' + SCENE_STALL + ': the uncle {sub:MAIN} '
           'holds the teapot up at chest height by its black side handle in a closed fist and leans even closer to '
           'the lens, eyebrows up, shouting the price at the phone like he cannot believe it himself; the snack-bag '
           'table and red stool behind him. He never opens the lid. Both hands stay in the upper half of the frame '
           'and never point down.')
A4_CUT2 = ('Quick new handheld angle from a lower position, a beat later ' + SCENE_STALL + ': he lifts it high '
           'beside his face in that same closed fist, gives it one small shake, then nods hard at the lens with his '
           'mouth wide open on the last shout, the stall and snack bags behind him; both hands stay up in the upper '
           'half of the frame the whole time. He never opens the lid.')

SHOTS = [
    Shot(id='S01',
         cuts=(
             Cut(action=S01_CUT1, text='嘿哟，这么多人！', speaker='CAM', vo=True, present=(), duration=Seconds(1.5)),
             Cut(action=S01_CUT2, text='挤都挤不进去！', speaker='CAM', vo=True, present=(), duration=Seconds(1.9)),
             Cut(action=S01_CUT3, text='这都抢啥呢？', speaker='CAM', vo=True, present=(), duration=Seconds(1.8)),
         ),
         refs=('prop:PROD',),
         headcount='off',
         soundscape=(SCENE_SOUND + ', a young off-camera male voice tossing excited remarks'),
         cps=4.6),
    Shot(id='S02',
         text='抢这个玻璃茶壶呢！我也刚抢了一套，一壶四杯，1分钱还包邮到家，一家人的杯都够！',
         action=S02_ACT,
         refs=('persona:MAIN', 'prop:PROD'),
         headcount='off',
         soundscape=('the same packed market entrance around him, shoppers and vendors, plastic bags rustling, '
                     'cartons dragged on concrete, the bed holding at about -22 dB and never covering him'),
         cps=5.4),
    Shot(id='A1',
         cuts=(
             Cut(action=A1_ACT, text='家人们，别再用豁口缸子喝茶了，茶叶子杯里飘，难受得很，赶紧套像样的！',
                 speaker='MAIN', present=('MAIN',), duration=Seconds(4.8)),
             Cut(action=A2_ACT, text='你看我这车，车斗里一套，驾驶室里一套，跑运输的哥们儿车斗里都有！',
                 speaker='DRIVER', present=('DRIVER',), duration=Seconds(4.5)),
         ),
         refs=('persona:MAIN', 'persona:DRIVER', 'prop:PROD'),
         headcount='off',
         soundscape=('inside a wet market, vendors calling out prices, plastic bags rustling, a scale beeping; on '
                     'the cut to the logistics yard the wind picks up over the open yard with a distant diesel engine '
                     'and crates knocking; one steady bed about -22 dB under both voices'),
         cps=5.8),
    Shot(id='A2',
         cuts=(
             Cut(action=A3_ACT, text='厨房台上一套，储物间里还有一套，来客人了我拿一套出来，都不心疼！',
                 speaker='AUNTY', present=('AUNTY',), duration=Seconds(4.7)),
             Cut(action=A6_ACT, text='我一开始也怕是假的，结果真给我送来了，还包邮到家，才一分钱，都没磕坏！',
                 speaker='MAIN', present=('MAIN',), duration=Seconds(5.3)),
         ),
         refs=('persona:AUNTY', 'persona:MAIN', 'prop:PROD'),
         headcount='off',
         soundscape=('a small kitchen, a kettle tickling and a fridge humming low, a neighbour\'s television muffled '
                     'through the wall; on the cut to the block entrance a scooter ticking as it cools and a door '
                     'clicking shut; one steady bed about -22 dB under both voices'),
         cps=5.8),
    Shot(id='B1',
         cuts=(
             Cut(action=B1_CUT1, text='你们看，这壶整整1000毫升，一壶四杯，一家人的杯正好够！',
                 speaker='MAIN', present=('MAIN',), duration=Seconds(4.3)),
             Cut(action=B1_CUT2, text='一套下来杯都配齐了，来客人了也不寒碜，京东物流直接送到家！',
                 speaker='MAIN', present=('MAIN',), duration=Seconds(4.2)),
         ),
         refs=('persona:MAIN', 'prop:PROD'),
         headcount='off',
         soundscape=('the entrance of an old residential block, feet on concrete upstairs, a door clicking shut, a '
                     'scooter ticking outside, a low steady bed about -22 dB under his shouting voice'),
         cps=5.8),
    Shot(id='B2',
         cuts=(
             Cut(action=B2_CUT1, text='里头是个不锈钢滤网，茶叶在网里，杯里不漂茶渣！',
                 speaker='MAIN', present=('MAIN',), duration=Seconds(4.2)),
             Cut(action=B2_CUT2, text='玻璃的开水直接灌，不是塑料的，没塑料味！',
                 speaker='MAIN', present=('MAIN',), duration=Seconds(4.0)),
         ),
         refs=('persona:MAIN', 'prop:PROD'),
         headcount='off',
         soundscape=('the same block entrance, a bare bulb humming overhead, distant tiled echoes of neighbours '
                     'talking, a low steady bed about -22 dB under his voice'),
         cps=5.8),
    Shot(id='C1',
         cuts=(
             Cut(action=C1_ACT, text='新人活动上百样东西1分钱起，不拼单不砍价，茶具也能抢！',
                 speaker='MAIN', present=('MAIN',), duration=Seconds(4.5)),
             Cut(action=D1_ACT, text='我家老头子出门遛弯也带一套，树底下泡一杯，一下午耗那儿，都不回家！',
                 speaker='ELDER', present=('ELDER',), duration=Seconds(5.2)),
         ),
         refs=('persona:MAIN', 'persona:ELDER', 'prop:PROD'),
         headcount='off',
         soundscape=('inside the wet market, vendors calling prices, plastic bags rustling; on the cut to the park '
                     'the wind in the bare branches, footsteps on the gravel path, a distant loudspeaker; one steady '
                     'bed about -22 dB under both voices'),
         cps=5.8),
    Shot(id='A4',
         cuts=(
             Cut(action=A4_CUT1, text='这种茶壶套装搁店里怎么也得几十块，现在新人1分钱包邮！',
                 speaker='MAIN', present=('MAIN',), duration=Seconds(4.5)),
             Cut(action=A4_CUT2, text='一个账号只能领一单，点下方链接，赶紧去抢！',
                 speaker='MAIN', present=('MAIN',), duration=Seconds(4.5)),
         ),
         refs=('persona:MAIN', 'prop:PROD'),
         headcount='off',
         soundscape=('inside the wet market behind him, vendors calling prices, a steady street bed of voices and '
                     'scooters, sitting at about -22 dB under his shouting voice and holding steady between his two '
                     'lines'),
         cps=5.8),
]

FX = [
    Fx(id='wm', kind='watermark', start=shot_at('S01', 'start'), end=shot_at('A4', 'end'), data={}),
    # 合规：右侧竖排「AI剧情演绎 均属虚构」，字号与位置用默认（不要挪）
    Fx(id='jribbon', kind='jribbon', start=shot_at('S01', 'start'), end=shot_at('A4', 'end'),
       data={'text': 'AI剧情演绎 均属虚构'}),
    # 前贴横幅（卖点 + 机制，红底）
    Fx(id='bar-pre', kind='pmbanner', start=shot_at('S01', 'start'), end=shot_at('S02', 'end'),
       data={'text': '新人1分钱包邮 一个账号一单', 'bg': '#D8261C', 'color': '#FFFFFF',
             'adaptive': False, 'top': 96, 'fontSize': 36, 'w': 660, 'h': 72, 'lx': 30}),
    # 硬广横幅：一段一条，首尾相接不重叠
    Fx(id='bar-ad', kind='pmbanner', start=shot_at('A1', 'start'), end=shot_at('A1', 'end'),
       data={'text': '别用豁口缸子了 抢一套像样的茶具', 'bg': '#FFC400', 'color': '#111111',
             'adaptive': False, 'top': 96, 'fontSize': 36, 'w': 660, 'h': 72, 'lx': 30}),
    Fx(id='bar-arrive', kind='pmbanner', start=shot_at('A2', 'start'), end=shot_at('A2', 'end'),
       data={'text': '真包邮到家 一分钱没磕坏', 'bg': '#D8261C', 'color': '#FFFFFF',
             'adaptive': False, 'top': 96, 'fontSize': 36, 'w': 660, 'h': 72, 'lx': 30}),
    Fx(id='bar-sell', kind='pmbanner', start=shot_at('B1', 'start'), end=shot_at('B2', 'end'),
       data={'text': '1000ml大壶一壶四杯 · 带滤网不漂渣', 'bg': '#D8261C', 'color': '#FFFFFF',
             'adaptive': False, 'top': 96, 'fontSize': 36, 'w': 660, 'h': 72, 'lx': 30}),
    Fx(id='bar-act', kind='pmbanner', start=shot_at('C1', 'start'), end=shot_at('C1', 'end'),
       data={'text': '上百样1分钱起 老人也能抢', 'bg': '#FFC400', 'color': '#111111',
             'adaptive': False, 'top': 96, 'fontSize': 36, 'w': 660, 'h': 72, 'lx': 30}),
    Fx(id='bar-ad2', kind='pmbanner', start=shot_at('A4', 'start'), end=shot_at('A4', 'end'),
       data={'text': '新人1分钱包邮！一个账号一单', 'bg': '#FFC400', 'color': '#111111',
             'adaptive': False, 'top': 96, 'fontSize': 36, 'w': 660, 'h': 72, 'lx': 30}),
    # 价格砸点（按核实的机制写）
    Fx(id='pop-price', kind='rushpop', start=shot_at('A4', 'start'), end=shot_at('A4', 'end'),
       data={'t': '1分钱', 'n': 3, 'color': '#FF3B00'}),
]

PROJECT = Project(
    title='菜市场门口被围死了！一壶四杯玻璃茶具新人1分钱包邮 #京东新人 #1分钱',
    slug='疯抢前贴接硬广-玻璃茶具套装',
    shots=SHOTS,
    images=IMAGES,
    cast=(
        Cast(key='MAIN', name='摊位老周（自来水+痛点+讲解+收口+到货）', look_ref='persona:MAIN',
             identity_block=MAIN_LOOK, timbre=MAIN_VOICE),
        Cast(key='DRIVER', name='货车司机（夸张甲：车斗/驾驶室）', look_ref='persona:DRIVER',
             identity_block=DRIVER_LOOK, timbre=DRIVER_VOICE),
        Cast(key='AUNTY', name='春兰阿姨（夸张乙：厨房）', look_ref='persona:AUNTY',
             identity_block=AUNTY_LOOK, timbre=AUNTY_VOICE),
        Cast(key='ELDER', name='晨练大爷（长辈位：公园树荫）', look_ref='persona:ELDER',
             identity_block=ELDER_LOOK, timbre=ELDER_VOICE),
        Cast(key='CAM', name='拍摄者（画外）',
             identity_block='an unseen off-camera voice, the young Chinese man holding the phone camera'),
    ),
    voice='native',
    fx=FX,
    subtitle=SubtitlePolicy(style='stroke',
                            known_phrases=('茶具', '1分钱', '包邮', '一个账号一单', '滤网', '京东物流', '1000毫升')),
    # 前贴不铺 BGM；硬广段一条明快放克，-26 dB，只盖 A1–A4
    # 需要配乐时，在 bgm= 中指定获准使用的本地文件。
    audio=AudioPlan(voice_target_dbfs=-12.0, bgm=()),
    gen=GenPlan(
        prompts=PromptBook(
            suffix=('Raw handheld smartphone footage aesthetic: shot on a phone held by the person in the frame, '
                    'slight natural camera shake with small constant framing corrections, honest on-the-spot '
                    'documentary texture, real skin pores and true-to-life colors, no cinematic color grading, no slow '
                    'motion, no tripod.'),
            music='N/A'),
    ),
    edit=EditPlan(trim_edges=False, trim_breath=False, tail_policy='source'),
    render=RenderPlan(width=720, height=1280, fps=24),
)
