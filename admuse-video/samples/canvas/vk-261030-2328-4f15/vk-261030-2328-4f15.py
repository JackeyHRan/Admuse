# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""vk-261030-2328-4f15 · 科普表情包带货·零图版参考样本 · 示例 非变性II型胶原蛋白特殊膳食
请在 assets/ 中放入获准使用的素材，并按需要调整商品文案。
=======================================================================================
这条样本是一条结构完整的参考片（107s / 720x1280@24fps）；生成成片仍需配置供应商并跑 submit/collect。
它的结构要点只有一件：**整片不生成任何图片**。

【零图片生成怎么做到（这是本样本的全部要点）】
1. 人设走检索：真实项目里用 `vk lookup persona` 命中档案，再直引身份板与带景口播图；
   本示例的 assets/persona/ 需自备，替换成你自己的人设图即可。
2. 科普动画段直接文生视频：AN1-AN6 不使用插图首帧，画面动作直接写进 Shot.prompt（`anim()` 拼风格锚），
   `kind='broll', voice='tts_broll'`，不写 first_frame，按配音实测时长排窗。
3. 2D 动画 BR3 展示三螺旋的完整与拆散状态，使用 `Fx(kind='broll', data={'shot':'BR3'})`
   接在 S04 纸卡之后、讲"钢筋/结构"那句上，纸卡与动画不同屏。
4. 商品实拍盒与膝盖表情包全部直引；本示例的 assets/ 需自备。
5. 开场色块钩子与横线纸笔记卡是公共特效 blockhook / notecard；卡片时间只锚台词（word() / 镜头首尾，
   卡内分拍用 beats），不写「镜头开始后几秒」。
=> 全片只花视频的钱：6 段动画 + 3 段 B-roll + 7 段真人；图片 0 张。

【动画提示词】
- 六段共用同一句风格锚 `STYLE`（手绘粗轮廓 + 牛皮纸底 + 圆润形状 + 暖米/淡赭色），跨段画风才一致。
- 只写正向画面，结尾用 `pure painted shapes with clean empty margins` 保无字；不写 no text。
- 图解类：两个母题放进同一画面，"先上后下 / 镜头下摇"承接；**不写 split screen、分区、infographic、3D、
  medical illustration**，以保持二维手绘风格与连续构图。
  同时必须写出可见的受力动作（压块压下来、垫片被挤扁向两侧鼓出再弹回、网把垫子弹起），只写"一块垫子在上面"
  图解主体可能整个不出现。

【换商品要改的 7 处】grep「换商品」即可定位：
1 工单号（`JOB` 一行 + 画布与 _fx.jsx 两个文件名）与标题/slug；2 各 Shot.text（台词唯一真源，AN 旁白也写这里）；3 IMAGES 里的商品图与表情包（只换 file 路径，
不新增生成项）；4 FX 卡上的文案 data；5 BGM 与音效；6 科普选题与合规口径；7 讲解人物（人设编号 + Cast + 台词自称 + 声场）。
人设按新单受众用 `vk lookup persona` 重新检索，不继承本样本的老陈。

【本样本的科普选题】换商品⑥：共识：膝盖疼就补钙 -> 真实：疼的根在软骨垫磨薄，软骨主要成分是 II 型胶原（不是钙）；
商品关系：非变性 II 型胶原结构完整，作日常补充。特殊膳食：只讲成分与结构事实，不宣称治疗功效；
画布内不加警示语与品名条（工程链路统一后处理），AI 标识保留。
"""
from videokit.model import (AudioPlan, Cast, Cut, EditPlan, Fx, GenPlan, ImageSpec,
                            Project, RenderPlan, Seconds, Sfx, Shot, SubtitlePolicy,
                            TtsPlan, Voice, shot_at, word)

# 换商品①：工单号只改这一行，两个文件名（<工单号>.py / <工单号>_fx.jsx）跟着改
JOB = 'vk-261030-2328-4f15'

# ── ① 图片：全部直引，零生成 ─────────────────────────────────────────────
# 换商品③：只换 file 路径（商品实拍图、表情包按新单挑），不新增任何生成项；出现没 file 的 ImageSpec 就等于破零图红线
IMAGES = [
    # 示例人设（assets/ 需自备，替换成你自己的人设）：身份板 + 带景口播图，两图直引
    ImageSpec(name='HOST', kind='persona',
              prompt='示例人设身份板（直引，不生成）'),
    ImageSpec(name='HOST_SCENE', kind='persona',

              prompt='示例人设客厅带景口播图（直引，不生成）'),
    # 表情包 pack（原创膝盖贴纸，无字，直引零成本；卡上文字走 MemeCard jsx）
    ImageSpec(name='KNEE01', kind='prop',
              prompt='原创表情包·问号膝盖（直引）'),
    ImageSpec(name='KNEE02', kind='prop',
              prompt='原创表情包·膝盖对磨（直引）'),
    ImageSpec(name='KNEE03', kind='prop',
              prompt='原创表情包·软垫瘪了（直引）'),
    ImageSpec(name='KNEE04', kind='prop',
              prompt='原创表情包·钙片懵了（直引）'),
    ImageSpec(name='KNEE05', kind='prop',
              prompt='原创表情包·放大镜看膝盖（直引）'),
    # 商品实拍盒（直引）
    ImageSpec(name='BOX', kind='prop',
              prompt='示例 非变性II型胶原蛋白特殊膳食 实拍盒（直引）'),
]

# ── ② Part A：纯动画科普段（H3 文生视频，无首帧图）─────────────────────
# 换商品②：AN1-AN6 旁白与 S01-S07 台词都写在 Shot.text / Cut.text，是字幕唯一真源
# 六段共用同一句风格锚，保证不同抽卡之间画风一致；画面只写正向描述。
STYLE = ('Flat 2D Chinese animation, cute storybook style, thick soft dark outlines, '
         'matte gouache texture, warm beige and pale ochre color palette, simple '
         'rounded shapes, smooth cartoon motion. ')


def anim(scene: str) -> str:
    return STYLE + scene


def broll(scene: str) -> str:
    return ('Realistic smartphone video, one continuous take, natural phone-held camera '
            f'feel. {scene}\n\n' + TAIL)


TAIL = 'non_diegetic_music: N/A'


def spiral(scene: str) -> str:
    return anim(scene)


SHOTS = [
    # AN1 古人挑柴上山（剧情演绎：挑担健步如飞）
    Shot(id='AN1', kind='broll', voice='tts_broll', speaker='host',
         text='你有没有想过，为什么古人七十岁，还能上山砍柴？',
         prompt=anim(
             'A cheerful elderly Chinese man in simple light hanfu robes carries a bundle '
             'of firewood on his back and climbs a winding mountain path at sunrise, his '
             'robe and the pine branches sway in the cool morning wind, two small birds '
             'glide past him, the camera tracks slowly at his side, the warm golden '
             'sunrise glow deepens as he strides along, a pure painted scene with clean '
             'empty margins'),
         duration_hint=Seconds(6)),
    # AN2 今人爬楼（剧情演绎：扶膝吃力）
    Shot(id='AN2', kind='broll', voice='tts_broll', speaker='host',
         text='现在很多人五十岁，膝盖就先退休了，上下楼都费劲。',
         prompt=anim(
             'A tired middle-aged Chinese man in a modern short-sleeved polo shirt stands '
             'on a concrete apartment stairwell, one hand on the metal handrail and the '
             'other pressing his knee with a pained grimace, three small orange lightning '
             'spark doodles flicker around that knee, he lifts one foot and takes a slow '
             'heavy step up, the camera holds a medium shot slightly below him, a pure '
             'painted scene with clean empty margins'),
         duration_hint=Seconds(6)),
    # AN3 软骨垫（图解演绎：垫片被压薄）
    Shot(id='AN3', kind='broll', voice='tts_broll', speaker='host',
         text='其实膝盖疼的根，多半不在骨头，在中间那层软骨垫。',
         prompt=anim(
             'A cutaway view of a knee joint standing upright: a white lower leg bone and '
             'a white thigh bone above it, a thick squishy pale blue-white jelly cushion '
             'clearly squeezed in the flat gap between their facing ends, a heavy grey '
             'weight block rests on the thigh bone and presses it down, the jelly cushion '
             'beneath flattens, bulges out at the sides and springs back, small orange '
             'crack doodles creep across its edges, the camera holds steady on the joint, '
             'pure painted shapes with clean empty margins'),
         duration_hint=Seconds(6)),
    # AN4 磨损（剧情演绎：轮胎磨薄冒火花）
    Shot(id='AN4', kind='broll', voice='tts_broll', speaker='host',
         text='软骨就像轮胎，磨薄了，骨头磨骨头，你说疼不疼？',
         prompt=anim(
             'A cartoon car tire rolls along an asphalt road seen from a low side angle at '
             'road level, the middle band of the tread visibly worn down to a thin smooth '
             'strip while the shoulder blocks stay plump, tiny orange sparks spray out '
             'from the worn strip where rubber scrapes the road, the tire wobbles and slows '
             'as the camera tracks alongside it, a pure painted scene with clean empty '
             'margins'),
         duration_hint=Seconds(6)),
    # AN5 钙砖 vs 胶原网（图解演绎：砖硬、网弹）
    Shot(id='AN5', kind='broll', voice='tts_broll', speaker='host',
         text='钙是把骨头撑硬的砖头。可垫子的主要成分不是钙，是II型胶原蛋白，一张又韧又弹的网。',
         prompt=anim(
             'Two motifs in one continuous take on a warm beige background: in the upper '
             'part a short stack of grey rectangular bricks with hard sharp edges sits '
             'rigid and still, then the camera tilts down to the lower part where a golden '
             'woven fiber net is stretched taut between two small wooden pegs, a soft '
             'white cushion drops onto the net and the net bounces it back up, the golden '
             'fibers glimmer softly as they spring, pure painted shapes with clean empty '
             'margins'),
         duration_hint=Seconds(8)),
    # AN6 断崖（图解演绎：曲线爬升后陡落）
    Shot(id='AN6', kind='broll', voice='tts_broll', speaker='host',
         text='更麻烦的是，人一过五十，身体造胶原的速度一年不如一年，垫子越磨越薄。',
         prompt=anim(
             'A single bold hand-drawn curve line floating on a warm beige background: the '
             'line climbs steadily upward like a gentle hill from the left side and then '
             'tumbles down steeply at the right end like falling off a cliff, the falling '
             'segment painted warm orange and trembling as it drops, small rounded pebbles '
             'roll down the falling slope, the camera holds steady, the picture holds a '
             'pure painted shape with clean empty margins'),
         duration_hint=Seconds(7)),

    # ── B-roll 叠窗素材（同样只花视频生成，不出图）──
    # BR1 药店货架（真人段讲「补钙」时盖上来）
    Shot(id='BR1', kind='broll', voice='silent',
         prompt=broll('A pharmacy shelf stocked with neat rows of calcium supplement '
                      'jars and cartons of joint-care products, the camera drifts slowly '
                      'along the shelf at eye level, soft fluorescent store light, a '
                      'shopper hand reaching in and picking one container up'),
         refs=('prop:BOX',), duration_hint=Seconds(4)),
    # BR2 老人爬楼（讲「楼梯」时盖上来，真人实拍质感）
    Shot(id='BR2', kind='broll', voice='silent',
         prompt=broll('An elderly Chinese man climbing the outdoor concrete stairs of a '
                      'residential building, one hand holding the metal railing, the '
                      'other hand pressing his right knee, wincing slightly with effort, '
                      'soft morning light'),
         duration_hint=Seconds(4)),
    # BR3 三螺旋完整 vs 拆散（讲「螺旋」「结构」时盖上来，2D 动画与科普段同风格）
    Shot(id='BR3', kind='broll', voice='silent',
         prompt=spiral(
             'Two cartoon protein strands side by side: on the left an intact golden '
             'triple spiral rope glowing softly with tiny sparkles as it slowly twists, on '
             'the right a torn grey rope whose three strands are falling apart with frayed '
             'loose ends swaying, the camera holds steady, pure painted shapes with clean '
             'empty margins'),
         duration_hint=Seconds(5)),

    # ── Part B：真人推广段（native 原声，示例人设，家中客厅）──────
    Shot(id='S01', kind='talk',
         soundscape='a warm quiet home living room on a bright winter morning, faint '
                    'radiator tick and soft fabric rustle, close-miked room tone with a '
                    'steady grounded feel',
         cuts=[
             Cut(text='大家好，我也是刚过五十的人，这些年在吃喝上头，把功课做得足足的。', speaker='host',
                 framing='in a tidy home living room, medium frontal shot of him seated on '
                         'the sofa and waving in greeting',
                 action='He offers a single small friendly hello wave with a warm crinkly '
                        'smile, then lets his hand settle back down, a relaxed unhurried '
                        'cadence like a neighbor sharing notes.'),
             Cut(text='刚才说的软骨和胶原，就是这份功课里最要紧的一章。', speaker='host',
                 framing='in the same living room, closer frontal shot',
                 action='He leans in slightly, voice steady and plain like turning to the '
                        'key chapter of a well-worn notebook, a small reassuring nod at '
                        'the end.'),
         ],
         refs=('persona:HOST', 'persona:HOST_SCENE'), cps=5.5),
    Shot(id='S02', kind='talk',
         soundscape='the same living room, pale winter daylight on the pale curtain, '
                    'close-miked room tone with a matter-of-fact feel',
         cuts=[
             Cut(text='一提膝盖疼，全世界都跟你讲两个字，【补钙】。钙片、氨糖、软骨素，柜台摆得满满当当。',
                 speaker='host',
                 framing='in the same living room, medium shot from a slight side angle',
                 action='His eyebrows rise at the abundance as he lists the products, '
                        'head tilting slightly like glancing across a crowded shop '
                        'shelf, an amused knowing tone.'),
             Cut(text='谁都把自己那一套当金标准，好像膝盖的问题，一粒钙片全解决。', speaker='host',
                 framing='in the same living room, closer frontal shot',
                 action='He snorts a short skeptical laugh and shakes his head slowly, '
                        'voice dry and unhurried.'),
         ],
         refs=('persona:HOST', 'persona:HOST_SCENE'), cps=5.5),
    Shot(id='S03', kind='talk',
         soundscape='the same living room, a lull of quiet afternoon light, close-miked '
                    'room tone with a sympathetic feel',
         cuts=[
             Cut(text='可我身边太多老伙计，钙片吃了一年又一年，上下楼梯，膝盖照样咔咔响。', speaker='host',
                 framing='in the same living room, medium frontal shot, he leans forward '
                         'with elbows on his knees',
                 action='He sighs from the chest and gazes past the lens for a beat like '
                        'recalling old friends, a soft crease of worry between his brows.'),
             Cut(text='钱也花了，罪也没少受，到头来这到底是为什么呢？', speaker='host',
                 framing='in the same living room, closer shot, hands open on his lap',
                 action='His shoulders lift in a small genuine shrug, brows knitted, the '
                        'question hanging in the air with a warm helpless laugh at the '
                        'end, hands staying rested in his lap.'),
         ],
         refs=('persona:HOST', 'persona:HOST_SCENE'), cps=5.5),
    Shot(id='S04', kind='talk',
         soundscape='the same living room, brightening energy like morning light '
                    'returning, close-miked room tone with a confident feel',
         cuts=[
             Cut(text='所以懂行的人早就不只盯着钙了，他们看的是【非变性】II型胶原蛋白。', speaker='host',
                 framing='in the same living room, medium frontal shot',
                 action='He holds a steady gaze on the lens like making the real point at '
                        'last, a spark of confidence in the voice on the key term, then '
                        'nods once slowly.'),
             Cut(text='非变性四个字是关键：低温工艺，三螺旋结构完整，像没拆散的钢筋，结构在才好用。',
                 speaker='host',
                 framing='in the same living room, closer shot',
                 action='He sits tall and steady, voice firm like tapping the point home '
                        'with small deliberate pauses on the structure terms, a settled '
                        'nod at the end, hands calmly folded in his lap.'),
         ],
         refs=('persona:HOST', 'persona:HOST_SCENE'), cps=5.5),
    Shot(id='S05', kind='talk',
         soundscape='the same living room, a clean proud stillness, close-miked room tone '
                    'with a presentation feel',
         cuts=[
             Cut(text='就像这款非变性II型胶原蛋白特殊膳食，示例品牌出品，一瓶【两千七百毫克】，一片四十五毫克。',
                 speaker='host',
                 framing='in the same living room, medium frontal shot, posture upright',
                 action='He speaks the numbers slowly and clearly like reading off a spec '
                        'sheet, a quiet unmistakable respect for the brand name, posture '
                        'upright and still.'),
             Cut(text='一天一片别贪多，一瓶六十片，能吃上整整两个月。', speaker='host',
                 framing='in the same living room, closer shot',
                 action='He rounds off with a satisfied nod like checking off a list, '
                        'voice warm and matter-of-fact.'),
         ],
         refs=('persona:HOST', 'persona:HOST_SCENE'), cps=5.5),
    Shot(id='S06', kind='talk',
         soundscape='the same living room, a friendly advisory warmth, close-miked room '
                    'tone with a checklist feel',
         cuts=[
             Cut(text='挑这类产品记住三条：一看是不是非变性工艺，二看含量实不实，三看是不是正规大厂。', speaker='host',
                 framing='in the same living room, medium frontal shot',
                 action='His cadence is steady and teacherly, a small nod marking each of '
                        'the three items like checking items off a list, eyes on the '
                        'lens.'),
             Cut(text='三条都占再掏钱也不迟，给爸妈备的，更得挑仔细。', speaker='host',
                 framing='in the same living room, closer shot with a warm smile',
                 action='He softens into a warm family smile on the last phrase, giving '
                        'the camera a slow trusting nod.'),
         ],
         refs=('persona:HOST', 'persona:HOST_SCENE'), cps=5.5),
    Shot(id='S07', kind='talk',
         soundscape='the same living room at golden hour, soft warm light on the pale '
                    'curtain, close-miked room tone with a gentle closing feel',
         cuts=[
             Cut(text='家里爸妈上下楼已经开始扶栏杆了，别等疼急了才想起来。', speaker='host',
                 framing='in the same living room, medium frontal shot, hands folded',
                 action='A flicker of concern crosses his face like picturing the stairs, '
                        'then he looks back into the lens and gives one slow deliberate '
                        'head shake on the warning.'),
             Cut(text='点开下方链接，把这份功课带回家，让爸妈的膝盖也享几年福。', speaker='host',
                 framing='in the same living room, closer warm shot',
                 action='He looks into the lens with a soft genuine smile and presses both '
                        'hands together over his chest, voice warm like handing something '
                        'precious over.'),
         ],
         refs=('persona:HOST', 'persona:HOST_SCENE'), cps=5.5),
]


# TTS 旁白音色：TokenHub MiniMax 示例男声，atempo 1.15 ≈ 5.1 字/s 老年旁白语速
HOST_VOICE = Voice(key='host', engine='minimax', voice_type='male-qn-qingse',
                   speed=1.0, atempo=1.15, desc='示例沉稳男声；换成你的供应商音色')

# ── ③ 特效层 ──────────────────────────────────────────────────────────
# 换商品④：卡片文案在 data 里，卡位跟着台词锚词走（word('S02', ...)）
FX = [
    # 时间一律锚在台词上（word() 对 ASR/配音实测说出点，shot_at 只用镜头首尾），不写「镜头开始后几秒」：
    # 换台词、换配音后卡片自动跟着说出点走。
    # ── L1 开场钩子：公共特效 blockhook（色块横擦 → 逐字落下），压在 AN1 顶部天空区 ──
    Fx(id='l1-hook', kind='blockhook', start=shot_at('AN1', 'start'), end=shot_at('AN1', 'end'),
       data={'l1': '膝盖疼', 'l2': '真不是缺钙'}),

    # ── L2 纸卡：公共特效 notecard（横线纸手写逐字 + 荧光笔/圈线），每镜 1 处只标关键词 ──
    Fx(id='note-an2', kind='notecard', start=word('AN2', '现在'), end=word('AN2', '退休'),
       data={'title': '下楼膝盖最吃力', 'keyword': '最吃力', 'hlColor': 'pink', 'x': 450, 'y': 375}),
    Fx(id='note-an3', kind='notecard', start=word('AN3', '其实'), end=word('AN3', '软骨垫'),
       data={'title': '软骨垫磨薄了', 'keyword': '磨薄了', 'y': 300}),
    Fx(id='note-an4', kind='notecard', start=word('AN4', '软骨'), end=word('AN4', '骨头'),
       data={'title': '像轮胎越磨越薄', 'keyword': '越磨越薄', 'hl': False, 'y': 300}),
    # AN5 核心反转＝全片唯一记忆锚点：逐字写出 → 荧光高亮 → 圈线放大
    Fx(id='note-an5', kind='notecard', start=word('AN5', '垫子'), end=shot_at('AN5', 'end'),
       beats={'line2': word('AN5', '胶原蛋白')},
       data={'title': '主要成分', 'body': '= 二型胶原蛋白', 'keyword': '二型胶原蛋白',
             'mark': 'circle', 'bodySize': 96, 'y': 495}),
    Fx(id='note-an6', kind='notecard', start=word('AN6', '更麻烦'), end=word('AN6', '不如'),
       data={'title': '五十岁后胶原断崖', 'keyword': '断崖', 'hl': False, 'mark': 'line', 'y': 315}),

    # ── Part A 表情包卡：从梗词说出点盖到段尾（旁白继续）──
    Fx(id='meme1', kind='memecard', tsx=f'{JOB}_fx::MemeCard',
       start=word('AN2', '退休'), end=shot_at('AN2', 'end'),
       data={'img': 'img:KNEE01', 'caption': '膝盖：我先退休了', 'color': '#FFC53D',
             'bg': '#F7EEDB', 'paper': True, 'light': True, 'mark': True, 'imgH': 540,
             'fadeOut': 0}),
    Fx(id='meme2', kind='memecard', tsx=f'{JOB}_fx::MemeCard',
       start=word('AN4', '骨头'), end=shot_at('AN4', 'end'),
       data={'img': 'img:KNEE02', 'caption': '骨头磨骨头！', 'color': '#FFC53D', 'bg': '#F7EEDB',
             'paper': True, 'light': True, 'mark': True, 'zoom': 1.2, 'fadeOut': 0}),
    Fx(id='meme3', kind='memecard', tsx=f'{JOB}_fx::MemeCard',
       start=word('AN6', '不如'), end=shot_at('AN6', 'end'),
       data={'img': 'img:KNEE03', 'caption': '产量跟不上啦', 'color': '#8FB8FF', 'bg': '#F7EEDB',
             'paper': True, 'light': True, 'mark': True, 'zoom': 1.2, 'fadeOut': 0}),

    # ── Part B 真人段 ──
    Fx(id='br-shelf', kind='broll', start=word('S02', '补钙'), duration=Seconds(2.8),
       data={'shot': 'BR1'}),
    Fx(id='br-stairs', kind='broll', start=word('S03', '楼梯'), duration=Seconds(2.4),
       data={'shot': 'BR2'}),
    # meme4 → meme5 首尾相接：两张卡连成一段，中间不再闪出人物
    Fx(id='meme4', kind='memecard', tsx=f'{JOB}_fx::MemeCard',
       start=word('S03', '到头来'), end=shot_at('S03', 'end'),
       data={'img': 'img:KNEE04', 'caption': '钙片白吃了？', 'color': '#FF9A62', 'bg': '#F7EEDB',
             'paper': True, 'light': True, 'mark': True, 'zoom': 1.2, 'fadeOut': 0}),
    Fx(id='meme5', kind='memecard', tsx=f'{JOB}_fx::MemeCard',
       start=shot_at('S04', 'start'), end=word('S04', '他们'),
       data={'img': 'img:KNEE05', 'caption': '懂行的都看它', 'color': '#FFC53D', 'bg': '#F7EEDB',
             'paper': True, 'light': True, 'mark': True, 'zoom': 1.2, 'fadeIn': 0, 'hardCut': True}),
    # S04 纸卡放人物胸口（y≥1480 @1080），不遮脸；与后面的三螺旋图证不同屏
    Fx(id='note-s04', kind='notecard', start=word('S04', '非变性', occurrence=2), end=word('S04', '像没'),
       beats={'line2': word('S04', '三螺旋')},
       data={'title': '非变性＝低温', 'body': '三螺旋完整', 'keyword': '三螺旋完整', 'hl': False,
             'mark': 'wave', 'size': 90, 'bodySize': 90, 'y': 1478}),
    # BR3 三螺旋动画接在纸卡之后出，纸卡与动画不同屏
    Fx(id='br-spiral', kind='broll', start=word('S04', '像没'), end=shot_at('S04', 'end'),
       data={'shot': 'BR3'}),
    # 用药笔记：底部三格大数字逐条对上口播（2700mg → 45mg → 一天一片）
    Fx(id='box1', kind='mednote', tsx=f'{JOB}_fx::MedNote',
       start=word('S05', '特殊'), end=word('S05', '六十片'),
       beats={'c1': word('S05', '两千七百'), 'c2': word('S05', '四十五'), 'c3': word('S05', '一天一片')},
       data={'img': 'img:BOX', 'title': '爸妈的膝盖功课', 'titleSerif': False,
             'note': '非变性II型胶原蛋白|特殊膳食 · 低温工艺|三螺旋结构完整',
             'cells': ['2700mg|每瓶', '45mg|一片', '1片|一天']}),
    # S06 选购标准：纸卡清单逐条打勾，三条各自对上「工艺 / 含量 / 大厂」说出点
    Fx(id='note-s06', kind='notecard', start=word('S06', '三条'), end=word('S06', '给爸妈'),
       beats={'r1': word('S06', '工艺'), 'r2': word('S06', '含量'), 'r3': word('S06', '大厂')},
       data={'title': '挑它只看三条', 'rows': [{'v': '非变性工艺'}, {'v': '含量实不实'}, {'v': '正规大厂'}],
             'size': 87, 'bodySize': 69, 'tape': False, 'y': 1520}),
    # 「点开下方链接」做成盖章砸字（赭红底 + 米白字），落在商品卡纸下沿与 AI 标识之间；
    # 比商品卡晚一拍（「下方」）出，才会叠在商品卡上面
    Fx(id='cta-link', kind='stampword', start=word('S07', '下方'), end=shot_at('S07', 'end'),
       data={'text': '点开下方链接', 'top': 1520, 'size': 74, 'color': '#FFF6E4',
             'bg': '#B2452F', 'stroke': '#7A2418', 'shake': 8, 'ring': False}),
    Fx(id='box2', kind='boxnote', tsx=f'{JOB}_fx::BoxNote',
       start=word('S07', '点开'), end=word('S07', '让爸妈'),
       data={'img': 'img:BOX', 'title': '把这份功课带回家',
             'note': '非变性II型胶原蛋白 · 特殊膳食|一瓶 2700mg · 一片 45mg'}),
    # ── L3 收口金色花字（公共特效 neonword：金色外发光 + 驻留呼吸）──
    Fx(id='l3-cta', kind='neonword', start=word('S07', '让爸妈'), end=shot_at('S07', 'end'),
       data={'text': '非变性·大厂造', 'size': 132, 'color': '#FFF6DE',
             'glow': '#FFC24A', 'stroke': 'rgba(74,38,10,0.55)',
             'top': 1300, 'breathe': True, 'fade': 0}),

    # ── 常驻角标（左下 MUSE「AI生成」logo；画布内不加警示语）──
    Fx(id='wm', kind='watermark', start=shot_at('AN1', 'start'),
       end=shot_at('S07', 'end'), data={}),
]

# ── 音效：钩子卡 + 表情包卡 pop + B-roll 入场 ────────────────────────
# 换商品⑤：BGM 换成自己的授权曲，音效从 assets/sfx 取
SFX = [
]

# ── ④ Cast（示例人设，无职业身份）+ 音色表（Part A TTS）──────
# 换商品⑦：讲解人物按新单受众重新 `vk lookup persona` 检索，整组替换 编号/desc/scene/voice_desc、
# Cast 名字与 timbre、台词自称、framing 房间、soundscape 声场
WHO = (
    'The man is exactly the person in the reference portrait: same face, a 58-year-old '
    'Chinese man with short silver-flecked black hair combed back neatly, clean-shaven '
    'with a defined jaw, calm friendly eyes with slight smile lines. He wears a deep navy '
    'quilted lapel padded jacket over a light grey sweater. He sits with a calm settled '
    'posture and keeps gestures minimal, hands resting calmly folded in his lap while '
    'talking; the frame holds only him and the room.')
ROOM = ('Realistic smartphone video, natural phone-held camera feel, soft winter daylight '
        'from a large bright window with pale curtains, a tidy Chinese home living room '
        'with a dark fabric sofa and a wooden coat stand with a navy jacket hanging behind '
        'him. His face, hair and outfit stay identical across all cuts of this clip.')

CAST = (
    Cast(key='host', name='老陈', name_en='laochen',
         identity_block=WHO,
         timbre='a warm steady Mandarin male voice in his late fifties, mellow low pitch, '
                'plain-spoken and unhurried like a neighbor chatting before an evening '
                'walk, light emphatic weight on key points, a soft self-deprecating chuckle',
         look_ref='persona:HOST', look_refs=('persona:HOST_SCENE',)),
)

# ── ⑤ 项目参数 ────────────────────────────────────────────────────────
PROJECT = Project(
    cast=CAST,
    voices=(HOST_VOICE,),          # Part A TTS 旁白音色
    tts=TtsPlan(cps=5.2, lead=Seconds(0.12), line_eq_dbfs=-3.0, limiter=0.85),
    title='示例非变性II型胶原蛋白·动画科普+真人推广（零图片生成版）',   # 换商品①
    slug='科普表情包带货-示例胶原蛋白-零图',
    voice='native',                # Part B native；AN 段显式 voice='tts_broll'
    shots=SHOTS,
    images=IMAGES,
    gen=GenPlan(seed_base=26230, max_parallel=9),
    fx=FX,
    sfx=SFX,
    subtitle=SubtitlePolicy(style='stroke', max_chars=12, font_size=36, bottom=440,
                            side_margin=46,
                            known_phrases=('II型', '两千七百毫克', '四十五毫克', '钙片',
                                           '氨糖', '软骨素'),
                            suppress=('点开下方链接',), suppress_dup_flower=True,
                            line_pad=Seconds(0.0)),
    edit=EditPlan(trim_edges=False, trim_breath=True,
                  breath_min_silence=Seconds(0.8)),
    # 需要配乐时，用 AudioPlan(bgm=[...]) 接入获准使用的音乐。
    audio=AudioPlan(voice_target_dbfs=-10.0, loudnorm_i=-7.5, loudnorm_tp=-0.3),
    render=RenderPlan(width=720, height=1280, fps=24, crf=18, workers=16),
    assets_root='',
)
