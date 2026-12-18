# -*- coding: utf-8 -*-
# flake8: noqa: E501
# pylint: disable=line-too-long

# 本单还没定商品：请先问用户「这条要推什么商品」（品名/卖点/要不要出现品牌字），
# 拿到后把 PROD 槽的 file= 换成 prompt= 生成商品图。
# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）

"""疯抢前贴 + 下沉硬广 · 不生图版模板（前 11s 抢购现场 ＋ 硬切 50–58s 快手风纯硬广（全片 60–70s），全 AI，不拼原片）

本版不生图：IMAGES 只保留商品真图和授权人物参考图（file= 直引），没有任何生图项；镜头 refs 里没有 scene:*，
场景、光线、背景人群、地面杂物全部写进每镜 action 前两句。生图版见技能 crowd-frenzy-preroll-hardad-v1-image。
用法：复制到工单目录改名 <工单号>.py，把 ═══ TODO ═══ 全部按本单商品换掉。
**这是骨架不是成品**：台词、场景、人设、夸张点、价格机制都跟商品走，不要照抄这里的词。

动笔前先答清楚六件事，写进本注释（第一件人群、第二件使用场景，后面全靠它们长）：
  1) 目标人群：年龄 + 性别 + 职业身份 + 每天待的地方 + 那件让他难受的事（SKILL「一·五 第一步」）
  2) 三个使用场景（口播里的）：有用户参考片先读其 ASR/caption，没参考片按品类推
     —— A1 段后半个 / A2 段前半个 / C1 段后半个各一个，都要能在画面里落地，不抄「揣兜 / 车筐」模板句
  3) 现场档次：客单 × 人群 → 社区集市堆头 / 菜市场门口 / 批发档口（本技能只做下沉档）
  4) 抢的是什么：平台新人价 / 包邮 / 限一单 / 赠品——只用核实过的机制
  5) 谁在抢：按人群挑 4 位外观不撞的人，不套默认套餐
  6) 一句话卖点：翻成人话（「里头是钢的不生锈」而不是「SUS304 不锈钢内胆」）

结构（硬广每段都是「一段两人」：两个人各一句十来字，cuts 机内切拼进同一次生成，段总 4–15 秒）：
  S01 ≈5.2s 第一视角快步进场（商品已在画面里）→ 探身从人缝看到货堆 → 顶在人墙上
            拍摄者画外三句：感叹人多 / 挤不进去 / 这都抢啥呢（顺序不可反）
  S02 ≈6s   硬切另一机位，刚抢到货的路人挤出来怼镜头：俗称 + 我也刚抢 + 优惠
  A1 ≈9.3s  ① 同一个街坊换到自家摊位/楼下，开口就是痛点吼
            ② 机内切到人群里最极端的那位 + 使用场景一（示例写法：工装裤一个兜揣一个）
  A2 ≈10s   ① 机内切与甲不同性别/年龄的人 + 使用场景二（示例写法：电动车筐里塞仨）
            ② 再切回街坊到货：抱着没拆的纸箱「我一开始也怕假的，结果真送来了还包邮」
  B1 ≈8.5s  楼道口两机位，卖点讲解一：巴掌大、塞兜就走、不用拎包
  B2 ≈8.2s  楼道口另两机位：里头是钢的、装热水没塑料味、自己用自己的干净
  C1 ≈9.7s  ① 摊位旁讲平台活动：上百样全一分钱，不拼单不砍价
            ② 机内切楼下长椅上的 62 岁街坊：自家老头遛弯也揣一个（拉老年受众）
  A4 ≈9s    街坊两机位收口：福利价机制 + 账号限一单 + 上百样都是这个价、点链接

时长只有下限：全片至少 60 秒；硬广五段都做成两人段，不靠放慢语速凑时长。

纪律：
  · 不拼客户原片：原片只用来读结构、核卖点与机制，不进成片，也不从原片截商品图
  · 商品只静态展示或稳定手持；画面里绝不演开盖/拧盖/倒水/喝水/拆包装/旋转展示/摔打
  · 两段硬切，不用 first_frame 尾帧接帧
  · 人设图用用户提供的授权照片，并写清每人的 look 与 voice
  · 商品图用用户提供的同款清晰实物图。素材不完整时报告缺项。
  · 所有人声标准普通话、不带方言腔：音色开头锚定 + suffix 带普通话句 + 台词不用方言词
  · 前贴不铺 BGM（嘈杂全靠 soundscape 描述）；硬广段 BGM 从 A1 起到 A4 结束，-26 dB
  · 横幅写卖点 + 核实的机制；给 w 就要给 lx=(720-w)/2
  · 每一单先推人群再选人：头部注释第一句写本次人群画像，出镜人 4 位外观不撞、场景跟人群换（SKILL「一·五」）
  · 下面的 SHOPPER / BRO / MOM / AUNT 只是「保温杯」那一次的阵容，换商品整套换
  · 本版不生图：IMAGES 只有授权人物参考图（file=）和商品真图（file=），场景一律用 action 文字写
  · 右侧竖排警示语全片挂一条：Fx(kind='jribbon', data={'text': 'AI剧情演绎 均属虚构'})，字号位置用默认
"""
from videokit.model import (AudioPlan, Cast, Cut, EditPlan, Fx, GenPlan, ImageSpec,
                            Project, PromptBook, RenderPlan, Seconds, Shot,
                            SubtitlePolicy, shot_at)

A = 'assets'
MANDARIN = 'speaking clear standard Mandarin Putonghua with no regional accent, every syllable articulated cleanly, '

# ══════════════ 角色常量 ══════════════
# ═══ TODO 0：先写本次人群画像，再排角色位（SKILL「一·五」），然后才去查人设
#      角色位：自来水兼 A1 段前半个 / S02 / A4（常兼讲解）/ 夸张甲 A1 段后半个 / 夸张乙 A2 段前半个 /
#              到货 A2 段后半个 / 活动 C1 段前半个 / 长辈 C1 段后半个
#      · 一单至少 4 个不同的人，年龄段 / 性别 / 职业至少三处不同
#      · 不许默认拿「街坊大姐 + 工地大哥 + 接娃宝妈」凑数：人群是男工就多上男的，人群是年轻女生就别上工地的
#      · 本文件里的常量只是示例阵容，按本次人群改名、换 look 与 voice，别整段照搬
# ═══ TODO 1：自来水（前贴安利 + 硬广 A1/A4 收口）——使用本单授权参考图，改这里的 look 与 voice
SHOPPER_LOOK = ('the 50-year-old Chinese woman from the neighbourhood, shoulder-length curly black hair, rounded '
                'friendly face, light natural makeup, wearing a navy blue knit cardigan over a white top, a pair of '
                'worn cotton gloves tucked into her sleeve, no uniform, no apron, no badge')
SHOPPER_VOICE = (MANDARIN + 'a loud warm Chinese female voice around fifty, an ordinary neighbour shouting across a noisy '
                 'street market, audibly out of breath from pushing through the crowd, delighted with what she got, '
                 'short punchy phrases, getting louder on every point, nothing smooth or broadcast-like')
CAM_VOICE = (MANDARIN + 'a young Chinese male off-camera voice in his late twenties, excited and amused, riding on top of '
             'the market noise, quick clipped phrases thrown out while he walks and gets squeezed, audibly jostled')
# ═══ TODO 2：夸张场景甲（工地/仓库/跑腿这类力气活的男人）
BRO_LOOK = ('the 42-year-old Chinese man who works on a building site, short buzz-cut black hair with a few grey '
            'strands, a wide square face, thick eyebrows, weathered tanned skin, faint stubble, a faint smile line '
            'at the eye corners, wearing a dusty navy padded work vest over a grey knit sweater and dark work '
            'trousers, a hard hat pushed back on his head')
BRO_VOICE = (MANDARIN + 'a hoarse big-voiced Chinese male voice around forty, shouting over the noise of a building '
             'site like he is bragging to his mates on a video call, heavy stresses, rough and cheerful, fast')
# ═══ TODO 3：夸张场景乙（接娃宝妈/通勤妈妈这类）
MOM_LOOK = ('the 33-year-old Chinese woman who drives her kid to school every day, round friendly face, '
            'shoulder-length black hair tucked behind her ears, clean bare skin with light everyday makeup, '
            'wearing a plain grey cotton sweatshirt and a thin quilted jacket over her arm')
MOM_VOICE = (MANDARIN + 'a quick bright Chinese female voice in her early thirties, an ordinary mum ranting to a close '
             'friend, loud and a little impatient, punchy emphases, fast pace, laughing at her own complaint')

# ═══ TODO：长辈人设（把老年受众拉进来）
AUNT_LOOK = ('the 62-year-old Chinese woman from the neighbourhood, rounded-square face, thick level brows, deep '
             'smile lines, bright lively eyes, short permed ear-length hair with scattered grey strands, wearing a '
             'brick-red knitted cardigan over a dark floral blouse')
AUNT_VOICE = (MANDARIN + 'a brisk proud Chinese female voice in her early sixties, an ordinary retired neighbour '
              'bragging about her family on the street corner, blunt and cheerful, cutting over the traffic, quick')

# ══════════════ 参考图（只挂现成图，不生图）══════════════
# ═══ TODO 4：把用户提供的授权人物图放在 assets/，换商品时按人群换角色
IMAGES = [
    # 四个人像：按原角色的气质重写外观描述，不用原图
    ImageSpec(name='SHOPPER', kind='persona', size='896x1184',
              prompt=('A 50-year-old Chinese woman from the neighbourhood, shoulder-length curly black hair, '
                      'rounded friendly face, light natural makeup, wearing a navy blue knit cardigan over a white '
                      'top, worn cotton gloves. Front-facing half-body portrait, clean neutral background, soft '
                      'light, real skin texture, no text, no logo, no watermark.'),
              note='顾客参考图'),
    ImageSpec(name='BRO', kind='persona', size='896x1184',
              prompt=('A 42-year-old Chinese man who works on a building site, short buzz-cut black hair with a few '
                      'grey strands, wide square face, thick eyebrows, weathered tanned skin, faint stubble, a dusty '
                      'navy padded work vest over a grey knit sweater, a hard hat pushed back on his head. '
                      'Front-facing half-body portrait, clean neutral background, soft light, real skin texture, '
                      'no text, no logo, no watermark.'),
              note='夸张场景甲的人物参考图'),
    ImageSpec(name='MOM', kind='persona', size='896x1184',
              prompt=('A 33-year-old Chinese woman who drives her kid to school every day, round friendly face, '
                      'shoulder-length black hair tucked behind her ears, clean bare skin with light everyday '
                      'makeup, wearing a plain grey cotton sweatshirt and a thin quilted jacket over her arm. '
                      'Front-facing half-body portrait, clean neutral background, soft light, real skin texture, '
                      'no text, no logo, no watermark.'),
              note='夸张场景乙的人物参考图'),
    ImageSpec(name='AUNT', kind='persona', size='896x1184',
              prompt=('A 62-year-old Chinese woman from the neighbourhood, rounded-square face, thick level brows, '
                      'deep laugh lines, short permed grey-black hair, wearing a floral cotton shirt with a knit '
                      'cardigan. Front-facing half-body portrait, clean neutral background, soft light, real skin '
                      'texture, no text, no logo, no watermark.'),
              note='长辈街坊参考图'),
    # ═══ TODO 5：商品真图——本版出视频唯一的新参考图。判据只看「商品在画面里是否完整出现」；
    #      大片促销字的图只挂 refs；商品图由用户直接提供。
    # 商品：用户指定「刚需囤货（抽纸）」→ 取便携小包抽纸（巴掌大、能揣兜，和台词与画面动作一致）
    ImageSpec(name='PROD', kind='prop', size='1024x1024',
              prompt=('Product reference photo: a pack of portable pocket tissue, a slim rectangular soft plastic '
                      'pack holding about ten 3-ply sheets, light blue and white wrap design, one pack standing '
                      'upright in front of three identical packs stacked behind it, clean white seamless background, '
                      'soft even studio light, catalogue style, sharp focus, the wrap kept plain without readable '
                      'text or logo, no watermark.'),
              note='商品参考：刚需囤货（便携小包抽纸）；按提示词生成参考图'),
]
# 场景不生图：下面每镜 action 前两句就是场景描述。同一场景的几镜复用同一段描述，保证前后一致。

# ══════════════ 逐镜 ══════════════
S01_CUT1 = ('Handheld vertical phone footage, first-person: the holder walks fast across the cracked concrete apron '
            'in front of a wet market, the phone held at chest height and bouncing with each quick step, cardboard '
            'cartons stacked to head height rushing past on both sides of the frame, and ahead of him the walkway is '
            'choked solid with padded-coat shoppers standing shoulder to shoulder, their backs a dark wall closing '
            'the end of the walkway, a first glimpse of the boxed goods already visible on the near table, winter '
            'morning haze overhead.')
S01_CUT2 = ('The holder cranes the phone up and sideways to look over and between the shoulders: a brief gap opens in '
            'the crowd and through it the folding table is visible, heaped with the boxed goods and open cartons '
            'spilling beside it, stacks rising chest-high under the grey daylight; the gap closes again as two '
            'shoppers lean in and reach over each other, elbows and shoulders jostling right in front of the lens.')
S01_CUT3 = ('The phone is stuck behind the crowd now, bobbing as people press in: padded coat backs, a knitted '
            'scarf and raised arms fill the frame, one box held up in a fist near the top of the frame, cartons '
            'passing overhead, the ground crowded with shuffling boots, the pile glimpsed in slivers between the '
            'bodies.')
S02_ACT = ('New handheld angle, a hard cut a beat later, the phone at chest height among the crowd: the shopper '
           '{sub:SHOPPER} shoulders her way out of the packed bodies toward the phone, body still twisted sideways, '
           'one box clamped under her arm, steps clear of the crowd, plants her feet and swings her head to the lens, '
           'chin lifted, talking straight at the phone; at the selling-point line she shifts the box up to chest '
           'height, tilted a little away from the lens with her thumb over the printed side, gets bumped from behind '
           'mid-sentence, hugs it back and keeps talking to the lens.')
SCENE_SOUND = ('a wet market entrance on a cold morning: dozens of shoppers and vendors calling out at once, plastic '
               'bags rustling, cartons dragged across concrete, boots scuffing, a muffled loudhailer announcement '
               'somewhere behind, the whole din picked up close and slightly muffled by the phone mic; the crowd noise '
               'runs unbroken from the first frame to the last, sitting about -22 dB under the voices, clearly lower '
               'than the talking, and it stays at the same low bed between lines and never drops to silence')

# ═══ TODO 6：硬广四镜的表演。商品动作只能是「攥在手里 / 举在手上 / 揣在兜里」，不开盖不倒水。
# ⚠️ 铁律：不许写「掏出来 / 拎出来 / 丢回去 / 放桌上」——物体一旦离开手就会悬空飞；
#        一镜只安排一个手部动作，其余手写「安静地举着、什么都没拿」；不许用否定句（「没有提手」会把提手召来）。
A1_ACT = ('Static handheld selfie framing, the phone held slightly above eye level: the shopper {sub:SHOPPER} '
          'stands at the corner of her own vegetable stall outside the market gate, leaning in toward the lens and '
          'shouting her complaint right into it; one {pic:PROD} is already gripped in her raised fist from the first '
          'frame and stays shut inside her fingers the whole time, shaken once beside her face at the punchline, '
          'while her other hand stays open and still at chest height with nothing in it. She never opens it.')
A2_ACT = ('Handheld selfie framing at a half-finished building site: the man {sub:BRO} stands in front of stacked '
          'cement bags, hard hat pushed back, the phone held low so he is seen from the chest up; one {pic:PROD} is '
          'already gripped in his raised fist at chest height from the first frame and stays shut inside his fingers '
          'the whole time, while his other hand gives the side pocket of his work trousers one quick pat, where the '
          'rounded top of a second one pokes out of the cloth, and comes straight back up. Exactly those two exist in '
          'the scene and nothing else drifts through the air; he never opens or twists either of them.')
A3_ACT = ('Handheld selfie framing in the dim ground-floor doorway of an old residential block, a row of electric '
          'scooters parked behind her: one {pic:PROD} is already gripped in her raised fist at chest height from the '
          'first frame and rocks slightly as she talks, staying shut inside her fingers the whole time, while her '
          'other hand keeps a small flat open-palmed gesture at chest height beside it; exactly one is in the scene '
          'and it never leaves her grip. She never opens it.')
A6_ACT = ('Handheld selfie framing in the ground-floor doorway of the old residential block: the shopper '
          '{sub:SHOPPER} has a plain brown cardboard parcel clamped under her left armpit, sealed and unopened, held '
          'only by the pressed-down arm with no hand on it; her right hand holds one {pic:PROD} up beside her cheek at '
          'chest height and gives it one small shake at the last line, then she nods hard at the lens. She has '
          'exactly two hands in the frame and only the right one is doing anything. She never opens the parcel and '
          'never opens the item.')
C1_ACT = ('Handheld selfie framing at the corner of the stall, the phone held slightly above eye level: she leans '
          'toward the lens with the item in her raised hand, counting on the fingers of the other hand at each point, '
          'then sweeps her arm across the stalls behind her at the last line; the phone screen stays turned away from '
          'the camera.')
D1_ACT = ('Handheld selfie framing outdoors on a residential pavement: the woman {sub:AUNT} sits on a concrete bench '
          'with her shopping bag beside her, leans forward toward the lens and talks loudly, then lifts the item up '
          'beside her cheek and taps its body twice with a fingernail at the last line. She never opens it.')
A4_CUT3 = ('Handheld framing pulled back a step, a beat later: she holds the item up in one closed fist and sweeps '
           'her other arm wide across the stalls behind her, then throws a thumbs-up up beside her shoulder and holds '
           'it there, grinning wide at the lens; her hands never move into the lower part of the frame.')
B1_CUT1 = ('Handheld selfie framing at a stairwell doorway of an old residential block, the phone held slightly '
           'above eye level: the shopper {sub:SHOPPER} holds the item up right beside her cheek in a closed fist and '
           'spreads her free thumb and forefinger to show how small it is, then lowers that same fist to press it flat '
           'against the mouth of her coat pocket and pats it there once, grinning at the lens; it stays in that fist '
           'the whole time. She never opens it.')
B1_CUT2 = ('Quick lower hand-held angle a beat later: the same one stays gripped in her fist from the first frame, '
           'held up at chest height tilted a little away from the lens with her thumb over the printed side, while her '
           'other hand gives one flat open-palmed pat at her own empty shoulder to show she is carrying no bag; the '
           'stairwell door and stacked cartons behind her. She never opens it.')
B2_CUT1 = ('Tighter hand-held framing pushed in on her upper body at the same stairwell doorway: only the one is in '
           'her hands, held up at chest height, and she flicks the side of its body twice with a fingernail so it '
           'rings, then taps the body again at the punchline; her other hand stays open beside it with nothing in it '
           'and she never touches any lid or cap.')
B2_CUT2 = ('Wider hand-held framing, a beat later: her fist stays closed around it and pins it flat against her chest '
           'the whole time, so it travels with her hand and never hangs on its own, while her other hand taps her own '
           'chest beside it twice, eyebrows up, shouting the last line straight into the phone, the concrete steps and '
           'steel door behind her; both hands stay in the upper half of the frame. She never opens it.')
A4_CUT1 = ('Same stall, tighter handheld framing pushed in on her face: the shopper {sub:SHOPPER} holds it up at '
           'chest height in a closed fist, thumb over the printed side, and leans even closer to the lens, eyebrows up, '
           'shouting the price at the phone like she cannot believe it herself.')
A4_CUT2 = ('Quick new handheld angle from a lower position, a beat later: she lifts it high beside her face in that '
           'same closed fist, gives it one small shake, then nods hard at the lens with her mouth wide open on the last '
           'shout, the vegetable stall and cartons behind her; both hands stay up in the upper half of the frame the '
           'whole time.')

SHOTS = [
    Shot(id='S01',
         cuts=(
             # ═══ TODO 7：三句台词按顺序（人多 → 挤不进去 → 抢啥呢），每单现写，字数 ÷ 4.6 ≈ 时长
             Cut(action=S01_CUT1, text='嘿哟，这么多人！', speaker='CAM', vo=True, present=(), duration=Seconds(1.5)),
             Cut(action=S01_CUT2, text='鞋都要被踩掉了！', speaker='CAM', vo=True, present=(), duration=Seconds(1.9)),
             Cut(action=S01_CUT3, text='这到底抢啥呢？', speaker='CAM', vo=True, present=(), duration=Seconds(1.8)),
         ),
         refs=('prop:PROD',),
         headcount='off',
         soundscape=(SCENE_SOUND + ', a younger off-camera male voice tossing excited remarks over the din, loud enough '
                                    'to carry through it'),
         cps=4.6),
    Shot(id='S02',
         # ═══ TODO 8：路人接话 = 品类俗称 + 我也刚抢到 + 一个优惠；26–34 字
         text='抢这个呢！我也刚抢俩，一分钱还包邮到家，揣兜里就能走！',
         action=S02_ACT,
         refs=('persona:SHOPPER', 'prop:PROD'),
         headcount='off',
         soundscape=('the same packed market entrance around her, a steady loud wall of shoppers and vendors, plastic '
                     'bags rustling, cartons dragged on concrete, the phone mic close on her raised shouting voice with '
                     'the din wrapping around it, the bed holding at about -22 dB and never covering her'),
         cps=5.4),
    Shot(id='A1',
         # ═══ TODO 9：硬广前半段是「一段两人」：痛点吼（街坊）+ 夸张场景甲（力气活那类人），机内切
         #      每个人只说十来字到二十来字；一段生成里放 2 个人，段总时长 4–15 秒
         cuts=(
             Cut(action=A1_ACT, text='家人们，出门千万别用外面的纸巾了，真不卫生，自己揣一包多干净！',
                 speaker='SHOPPER', present=('SHOPPER',), duration=Seconds(4.8)),
             Cut(action=A2_ACT, text='你看我这工装裤，一个兜揣一包，干一整天活，抽一张擦手正合适！',
                 speaker='BRO', present=('BRO',), duration=Seconds(4.5)),
         ),
         refs=('persona:SHOPPER', 'persona:BRO', 'prop:PROD'),
         headcount='off',
         soundscape=('the mouth of a wet market behind her, vendors calling out prices, crates scraping, a scooter '
                     'idling at the kerb; on the cut to the building site the wind picks up in the safety netting with '
                     'a distant angle grinder and rebar clinking; one steady bed about -22 dB under both voices'),
         cps=5.8),
    Shot(id='A2',
         # ═══ TODO 10：硬广第二段也是「一段两人」：夸张场景乙（宝妈）+ 到货拆箱
         cuts=(
             Cut(action=A3_ACT, text='接孩子堵在路上一半天，我这包纸一早揣的，到现在还是干爽的！',
                 speaker='MOM', present=('MOM',), duration=Seconds(4.7)),
             Cut(action=A6_ACT, text='我一开始也怕是假的，结果真给我送来了，还包邮到家，一分钱没多花！',
                 speaker='SHOPPER', present=('SHOPPER',), duration=Seconds(5.3)),
         ),
         refs=('persona:MOM', 'persona:SHOPPER', 'prop:PROD'),
         headcount='off',
         soundscape=('the dim ground floor of an old residential block, scooters ticking as they cool, a kid calling '
                     'out upstairs; on the cut to the doorway a cardboard parcel is handled and tapped; one steady bed '
                     'about -22 dB under both voices'),
         cps=5.8),
    Shot(id='B1',
         cuts=(
             # ═══ TODO：卖点讲解一（尺寸 + 便携），一句一个手上动作
             Cut(action=B1_CUT1, text='你们看就十二公分高，巴掌这么大，外套口袋一塞，出门不用拎包！',
                 speaker='SHOPPER', present=('SHOPPER',), duration=Seconds(4.3)),
             Cut(action=B1_CUT2, text='我兜里揣一包，包都懒得带，随手掏出来就能用！',
                 speaker='SHOPPER', present=('SHOPPER',), duration=Seconds(4.2)),
         ),
         refs=('persona:SHOPPER', 'prop:PROD'),
         headcount='off',
         soundscape=('a stairwell doorway of an old residential block, feet on concrete upstairs, a door clicking '
                     'shut, a scooter ticking outside, a low steady bed about -22 dB under her shouting voice'),
         cps=5.8),
    Shot(id='B2',
         cuts=(
             # ═══ TODO：卖点讲解二（材质/内胆 + 卫生）；材质只用有实据的词，保温不写具体小时数
             Cut(action=B2_CUT1, text='里头是原生木浆的，纯的，擦嘴擦脸不掉纸屑！',
                 speaker='SHOPPER', present=('SHOPPER',), duration=Seconds(4.2)),
             Cut(action=B2_CUT2, text='自己用自己的最干净，搁桌上谁也不混着用！',
                 speaker='SHOPPER', present=('SHOPPER',), duration=Seconds(4.0)),
         ),
         refs=('persona:SHOPPER', 'prop:PROD'),
         headcount='off',
         soundscape=('the same stairwell doorway, a bare bulb humming overhead, distant tiled echoes of neighbours '
                     'talking, a low steady bed about -22 dB under her voice'),
         cps=5.8),
    Shot(id='C1',
         # ═══ TODO 11：硬广第三段照样「一段两人」：平台活动（街坊）+ 长辈补一条人群
         cuts=(
             Cut(action=C1_ACT, text='新人活动上百样东西全一分钱，还不拼单不砍价，挑啥都行！',
                 speaker='SHOPPER', present=('SHOPPER',), duration=Seconds(4.5)),
             Cut(action=D1_ACT, text='我家老头子出门遛弯也揣一包，回来还是干净的，比买的那个强多了！',
                 speaker='AUNT', present=('AUNT',), duration=Seconds(5.2)),
         ),
         refs=('persona:SHOPPER', 'persona:AUNT', 'prop:PROD'),
         headcount='off',
         soundscape=('the mouth of the market behind her, vendors calling prices, crates scraping; on the cut to the '
                     'pavement a bus hisses past, footsteps on concrete, a compound gate rolling; one steady street bed '
                     'about -22 dB under both voices'),
         cps=5.8),
    Shot(id='A4',
         cuts=(
             # ═══ TODO 12：收口两机位 = 卖点压一句 + 福利价机制 + 点链接（只用核实过的机制，查不到说「福利价」）
             Cut(action=A4_CUT1, text='这东西搁店里得多少钱？现在新人一分钱包邮！',
                 speaker='SHOPPER', present=('SHOPPER',), duration=Seconds(4.5)),
             Cut(action=A4_CUT2, text='一个账号只能领一单，点下面链接赶紧去抢！',
                 speaker='SHOPPER', present=('SHOPPER',), duration=Seconds(4.5)),
         ),
         refs=('persona:SHOPPER', 'prop:PROD'),
         headcount='off',
         soundscape=('the mouth of the wet market behind her, a steady street bed of voices and scooters, sitting at '
                     'about -22 dB under her shouting voice and holding steady between her two lines'),
         cps=5.8),
]

# 后期：AI 标识全片；右侧竖排警示语全片常驻；横幅各段首尾相接；价格句砸抢购弹字
FX = [
    Fx(id='wm', kind='watermark', start=shot_at('S01', 'start'), end=shot_at('A4', 'end'), data={}),
    # 合规：右侧竖排「AI剧情演绎 均属虚构」，字号与位置用默认（不要挪）
    Fx(id='jribbon', kind='jribbon', start=shot_at('S01', 'start'), end=shot_at('A4', 'end'),
       data={'text': 'AI剧情演绎 均属虚构'}),
    # ═══ TODO 13：前贴横幅（卖点 + 机制）
    Fx(id='bar-pre', kind='pmbanner', start=shot_at('S01', 'start'), end=shot_at('S02', 'end'),
       data={'text': '新人一分钱包邮 一个账号一单', 'bg': '#D8261C', 'color': '#FFFFFF',
             'adaptive': False, 'top': 96, 'fontSize': 36, 'w': 660, 'h': 72, 'lx': 30}),
    # ═══ TODO 14：硬广横幅（黄底黑字，快手味）；一段一条，首尾相接不重叠
    Fx(id='bar-ad', kind='pmbanner', start=shot_at('A1', 'start'), end=shot_at('A1', 'end'),
       data={'text': '一个账号只能领一单！', 'bg': '#FFC400', 'color': '#111111',
             'adaptive': False, 'top': 96, 'fontSize': 36, 'w': 660, 'h': 72, 'lx': 30}),
    Fx(id='bar-arrive', kind='pmbanner', start=shot_at('A2', 'start'), end=shot_at('A2', 'end'),
       data={'text': '真送到了！一分钱包邮到家', 'bg': '#D8261C', 'color': '#FFFFFF',
             'adaptive': False, 'top': 96, 'fontSize': 36, 'w': 660, 'h': 72, 'lx': 30}),
    # ═══ TODO：讲解段横幅，把三个卖点压成一行（红底白字）
    Fx(id='bar-sell', kind='pmbanner', start=shot_at('B1', 'start'), end=shot_at('B2', 'end'),
       data={'text': '巴掌大 揣兜就走 · 原生木浆', 'bg': '#D8261C', 'color': '#FFFFFF',
             'adaptive': False, 'top': 96, 'fontSize': 36, 'w': 660, 'h': 72, 'lx': 30}),
    # ═══ TODO：活动 + 长辈一段，横幅一句把两件事都带上
    Fx(id='bar-act', kind='pmbanner', start=shot_at('C1', 'start'), end=shot_at('C1', 'end'),
       data={'text': '上百样全一分钱 老人也能用', 'bg': '#FFC400', 'color': '#111111',
             'adaptive': False, 'top': 96, 'fontSize': 36, 'w': 660, 'h': 72, 'lx': 30}),
    Fx(id='bar-ad2', kind='pmbanner', start=shot_at('A4', 'start'), end=shot_at('A4', 'end'),
       data={'text': '新人一分钱包邮！一个账号一单', 'bg': '#FFC400', 'color': '#111111',
             'adaptive': False, 'top': 96, 'fontSize': 36, 'w': 660, 'h': 72, 'lx': 30}),
    # ═══ TODO 15：价格砸点（t 用核实的机制词）
    Fx(id='pop-price', kind='rushpop', start=shot_at('A4', 'start'),
       end=shot_at('A4', 'end'), data={'t': '一分钱', 'n': 3, 'color': '#FF3B00'}),
]

PROJECT = Project(
    job='vk-261202-1010-f001', assets_root='',
    # ═══ TODO 16：标题 = 现场感 + 卖点 + 2 个话题标签
    title='菜市场被围死了！这东西新人一分钱包邮 #好物 #省钱',
    slug='疯抢前贴接硬广-<商品简称>',
    shots=SHOTS,
    images=IMAGES,
    cast=(
        Cast(key='SHOPPER', name='抢到货的街坊（自来水 + 硬广收口）', look_ref='persona:SHOPPER',
             identity_block=SHOPPER_LOOK, timbre=SHOPPER_VOICE),
        Cast(key='BRO', name='工地大哥', look_ref='persona:BRO',
             identity_block=BRO_LOOK, timbre=BRO_VOICE),
        Cast(key='MOM', name='接娃宝妈', look_ref='persona:MOM',
             identity_block=MOM_LOOK, timbre=MOM_VOICE),
        Cast(key='AUNT', name='62 岁街坊', look_ref='persona:AUNT',
             identity_block=AUNT_LOOK, timbre=AUNT_VOICE),
        Cast(key='CAM', name='拍摄者（画外）',
             identity_block='an unseen off-camera voice, the young Chinese man holding the phone camera'),
    ),
    voice='native',
    fx=FX,
    subtitle=SubtitlePolicy(style='stroke',
                            known_phrases=('一分钱', '包邮', '一个账号一单', '干净的')),  # ═══ TODO 17
    audio=AudioPlan(voice_target_dbfs=-12.0),
    gen=GenPlan(
        prompts=PromptBook(
            suffix=('Raw handheld smartphone footage aesthetic: shot on a phone held by the person in the frame, '
                    'slight natural camera shake with small constant framing corrections, honest on-the-spot '
                    'documentary texture, real skin pores and true-to-life colors, no cinematic color grading, no slow '
                    'motion, no tripod. '
                    'All dialogue in clear standard Mandarin, no dialect, no regional accent, every syllable '
                    'articulated cleanly.'),
            music='N/A'),
    ),
    edit=EditPlan(trim_edges=False, trim_breath=False, tail_policy='source'),
    render=RenderPlan(width=720, height=1280, fps=24),
)
