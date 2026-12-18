# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""vk-260924-0014-e021 · 示例眼膜 × P27 枝夏 · vlog 种草（第一人称日记感）
请在 assets/ 中放入获准使用的素材，并按需要调整商品文案。
===============================================================================
跑：  vk check → vk submit → vk collect --wait → vk render submit → vk render wait

【结构】口播 vlog 结构 × 护肤日记-眼霜口播样本结构
  （痛点大字+即时承诺钩子 → 低门槛用法+即时效果 → 价格锚点 → CTA；抄结构不抄台词）。
  8 talk 段（机内切 16 cuts）+ 4 broll 空镜（并行生成、叠加窗引用）；
  设计 ≈44.8s 口播 + 气口 ≈ 成片 ~46-47s；CPS=6；单 cut ≤4.5s；前 0-3s 强钩子。

【商品零入画纪律（商品推广单，总则）】
  口播段人物全程空手（action 只有指脸/按脸/数手指/伸懒腰等空手手势）；
  B-roll 不出商品及同类物（无眼膜/眼霜/罐体）、无屏幕（BR1 床头柜刻意不放手机）；
  商品只进后期卡层 = productbar（示例商品图+品名+机制+CTA，自 S07 点名句起常驻）。

【特效时序：同一时刻只使用一个强调装置】
  常驻层（豁免）：watermark 默认 AI 标识（左下 MUSE + 「AI 生成内容」）+ 字幕 +
  productbar 浮条（预期层关系）；
  一次性装置（ephook/popword/broll 窗）两两错时，最小间隔 ≥0.2s。

【红线落位】
  警示语 / 合规声明 / 品名条由工程链路后处理统一添加，画布内不再重复写（避免同屏叠字）；
  AI 标识=watermark 默认形态（不写 ai_banner/brand 即左下 MUSE + 「AI 生成内容」）；
  极限词/无来源数字/明星肖像=口播与卡层全部避开。

【口播表演】Cast.timbre 与 VOICE_ANCHOR 统一音色；每个分段用 action 和台词标点
  指定语气，soundscape 保持环境声连贯。短句和停顿为表演留出时间。
"""
from videokit.model import (AudioPlan, Cast, Cut, EditPlan, Fx, GenPlan, ImageSpec,
                            Project, PromptBook, RenderPlan, Seconds, Shot, Sfx, SubtitlePolicy,
                            shot_at, word)

# ── ① 参考图：全部直引，零生成 ─────────────────────────────────────────
# HOST       P27 大脸定妆（身份锚点：脸/发型/妆容）
# HOST_SCENE P27 gallery/vlog 夜客厅场景内图（着装+场景锚：奶白针织开衫+白背心+抓夹，
#            暖夜客厅=「熬夜居家」视觉本体；morning 镜由各 cut framing 显式写晨光场景）
IMAGES = [
    ImageSpec(name='HOST', kind='persona',
              prompt='P27 枝夏 大脸定妆（身份锚点，直引不生成）'),
    ImageSpec(name='HOST_SCENE', kind='persona',

              prompt='P27 枝夏 场景内参考（身份锚点，直引不生成）：暖夜客厅内，'
                     '黑发抓夹盘起+碎发，奶白针织开衫+白背心+金圈耳环，与 seed 大脸同一人'),
]

# ── ② 提示词共用段 ─────────────────────────────────────────────────────
# WHO：镜头语气+身份着装锚（全片唯一套服装：奶白开衫+白背心+抓夹；空手纪律正面写法）。
# ROOM：缺省场景锚（夜客厅）；每个 cut framing 以 'in a/an/the …' 显式写本 cut 实际场景。
# TAIL：H3 生成侧不带音乐（音乐全在 AudioPlan 后期铺）。
WHO = (
    'The woman is exactly the person in the reference portrait: same face, same dark '
    'brown hair in a loose claw-clip bun with wispy face-framing strands, same everyday '
    'light makeup with a muted rose lip and small gold hoop earrings. She wears a cream '
    'knit cardigan over a white scoop-neck tank top. '
    'Her hands stay empty. She never holds or shows any product.')
ROOM = ('a warm evening living room with a wooden bookshelf, a cream fabric sofa, soft '
        'warm lamp light and a window with dark night city lights outside')
TAIL = 'non_diegetic_music: N/A'    # 无配乐必写 N/A（H3 指南 base-en §4.7）


# VOICE_ANCHOR：音色一致+语气档位+底噪锚，拼在每个 talk 镜
# detailed_description 头段尾（与 Cast.timbre 一致）。
VOICE_ANCHOR = ('One consistent warm bright young Chinese female vlog voice from '
                'start to end with big expressive range, loud energetic projecting '
                'delivery with a big warm smile, quick bouncy pace with punchy '
                'emphases, large pitch swings from low conspiratorial moments to '
                'high excited peaks, audible gasps, excited laughs and giggle '
                'fragments where the acting demands it, quiet warm room tone '
                'underneath. No background music, no second voice.')


def f_talk(project, shot) -> str:
    """A-roll 共用头段（per_kind['talk']）：镜头语气 + 缺省场景 + 跨 cut 一致性锚 + 音色锚。
    每 cut framing 以 'in a/an/the …' 显式写场景（夜客厅→夜卧室→晨浴室→晨窗轮转），
    build_cuts 对 in 开头不加 'In the established setting' 包裹。"""
    return ('Realistic smartphone video, natural phone-held camera feel. '
            f'{ROOM}. Her face, hair and outfit stay identical across all cuts of this clip. '
            f'{VOICE_ANCHOR}')


def broll(scene: str) -> str:
    """空镜 prompt 头：场景全自包含；'the reference portrait' 自动绑定 seed 大脸。"""
    return (f'Realistic smartphone video, one continuous take, '
            f'natural phone-held camera feel. {scene}\n\n' + TAIL)


# ── ③ A-roll 合并镜头（cuts 机内切模式；每 cut 一句台词，逐 cut 自包含）─
SHOTS = [
    # ── S01 开场钩子（~5.0s，2 cuts：怼脸指眼下反问→正脸状态揭晓）〔夜客厅〕
    # 前 0-3s 强化：ephook 双行大字卡 0-2.3s + ding 音效峰值对位「姐妹」
    # S01：表演指令级 action（音色词泄进音频：H3 音画同 prompt
    # 生成，短剧线实证）+ soundscape 情绪化持续环境声（替代默认扁平行）+ 第二句句末
    # 「。」→「！」（H3 演绎跟标点；字数/词锚/字幕/FX 全不变）。空手纪律照旧（只指脸）。
    Shot(id='S01', kind='talk',
         soundscape='a cozy dark living room at night, soft warm lamp hum and faint '
                    'distant city sounds through the window, close-miked vlog room '
                    'tone, her bright energy filling the quiet room',
         cuts=[
             Cut(text='姐妹们！敢不敢看我眼下？！', speaker='host',
                 framing='in a warm evening living room with a wooden bookshelf and a '
                         'cream sofa, extreme close-up of her face',
                 action='She lunges toward the lens, jabs one index finger hard at her '
                        'under-eye area, eyebrows shot up, a wide excited grin, daring '
                        'the viewers out loud with a bouncy challenging voice that '
                        'pitches up, an excited little giggle escaping at the end, then '
                        'she pulls her hand back to her cheek.'),
             Cut(text='天呐！熬夜到凌晨一点，眼周居然还是这个状态！', speaker='host',
                 framing='in the same evening living room, closer frontal close-up of '
                         'her face',
                 action='Her eyes snap wide and she lets out a big audible gasp, '
                        'fingertips at her under-eyes, her voice jumping high and bright '
                        'in sparkling disbelief, then she beams at the camera with a big '
                        'proud excited smile, leaning in and sharing the secret with a '
                        'happy bubbling laugh.'),
         ],
         refs=('persona:HOST', 'persona:HOST_SCENE'), cps=5.5),
    # ── S02 痛点：遮瑕旧路（~4.5s，2 cuts：对镜点脸颊→挖手势）〔夜卧室·梳妆台〕
    # S02：情绪弧：自嘲回忆（声音发平+tsk）→ 崩溃快拍（音高爬升+句末 snort）
    # subs=False：本 take 画面自带字幕（260924 重抽后 OCR ratio=1.0）
    Shot(id='S02', kind='talk', subs=False,
         soundscape='a dim cozy bedroom at night, a quiet desk lamp hum, a small mirror '
                    'catching the light, close-miked vlog room tone, a slightly muffled '
                    'intimate feel',
         cuts=[
             Cut(text='以前我老想靠遮瑕糊住这些眼下纹路，', speaker='host',
                 framing='in a dim bedroom with a vanity table and a warm desk lamp, '
                         'medium close-up of her in a three-quarter view facing a small '
                         'mirror',
                 action='She pats her cheek near the eye with one fingertip as if '
                        'smudging makeup, a pained self-deprecating frown, her voice flat '
                        'and deflated in tired recollection with a little frustrated tsk '
                        'in the tone, then turns to the camera with a helpless shake of '
                        'her head.'),
             Cut(text='结果越遮越像挖沟！', speaker='host',
                 framing='in the same dim bedroom, close-up of her face turned to the '
                         'camera',
                 action='She makes a small digging gesture with her hand near her '
                        'under-eye, her voice climbing with exasperation and the final '
                        'word landing as a sharp annoyed snap, a grimace and a frustrated '
                        'head shake, a little helpless snort escaping at the end.'),
         ],
         refs=('persona:HOST', 'persona:HOST_SCENE'), cps=6.0),
    # ── S03 方案+体感（~6.7s，2 cuts：比划敷眼→闭眼后仰满足）〔夜客厅·沙发〕
    # BR1 窗词锚「方法」+0.2 / popword 词锚「十五」/ BR2 窗词锚「睡着了」（错时不叠）
    # subs=False：首抽 take 烧字（OCR ratio=1.00，文案逐字一致）→ 按 SOP 关后期字幕层
    # 避免同屏双字幕（broll 覆盖窗内引擎字幕照常复活）
    # subs：260924 重抽后 take 无烧字（OCR ratio=0.0）→ 恢复后期字幕（原 False 因首抽烧字）
    Shot(id='S03', kind='talk',
         soundscape='a warm dim living room at night, soft lamp glow, a faint city '
                    'murmur far outside the window, close-miked cozy vlog room tone, a '
                    'sleepy drowsy stillness settling in',
         cuts=[
             Cut(text='后来一个姐妹教我的方法，睡前敷个眼膜，', speaker='host',
                 framing='on the cream sofa in the warm evening living room, medium '
                         'shot of her sitting relaxed with her legs crossed',
                 action='She holds up one finger with a brightening face, a little beam '
                        'of best-friend excitement spreading, then mimes placing something '
                        'under her eyes with both fingertips, her voice lifting with '
                        'shared-discovery excitement and a knowing little laugh.'),
             Cut(text='敷上十五分钟就够了，上脸凉凉的，敷着就能睡着了。', speaker='host',
                 framing='in the same warm evening living room, medium close-up of her '
                         'on the sofa',
                 action='She closes her eyes and leans her head back with a slow relieved '
                        'sigh, her voice dropping into a drowsy cozy murmur as she '
                        'drifts, a soft satisfied smile, then she opens her eyes, leans '
                        'in and winks at the camera with a playful little giggle.'),
         ],
         refs=('persona:HOST', 'persona:HOST_SCENE'), cps=6.0),
    # ── S04 机制：补胶原（~4.8s，2 cuts：将信抬眉按脸→指腹点眼周）〔夜卧室·床上〕
    # 本镜只给 BR3 窗（指腹点眼周特写），不叠花字（260923 同刻单装置纪律）
    # subs=False：本 take 画面自带字幕（260924 重抽后 OCR ratio=1.0）
    Shot(id='S04', kind='talk', subs=False,
         soundscape='a dim cozy bedroom at night, a warm bedside lamp glow, close-miked '
                    'vlog room tone, the room utterly still around her',
         cuts=[
             Cut(text='我一开始还挺怀疑的，它不是普通补水，', speaker='host',
                 framing='in a dim cozy bedroom with a warm lamp by a low wooden '
                         'table, medium close-up of her sitting cross-legged on the bed',
                 action='She tilts her head with a skeptical raised eyebrow, her voice '
                        'carrying a doubtful rising tilt with a little snort of doubt, '
                        'then straightens up as the realization lands, pressing her palm '
                        'flat against her own cheek in a reassuring gesture.'),
             Cut(text='是直接给眼周补胶原！', speaker='host',
                 framing='in the same cozy bedroom, closer shot of her face and hand',
                 action='She gently pats around her eyes with both fingertips in a soft '
                        'patting motion, the line delivered as a firm confident verdict, '
                        'a satisfied little nod, her voice grounding into steady '
                        'conviction with a proud smile at the camera.'),
         ],
         refs=('persona:HOST', 'persona:HOST_SCENE'), cps=6.0),
    # ── S05 效果峰值：晨（~6.2s，2 cuts：洗脸后惊喜→眼周特写迎光）〔晨浴室〕
    # BR4 窗词锚「洗脸」/ popword 词锚「亮眼」（错时不叠）
    # subs=False：本 take 画面自带字幕（260924 重抽后 OCR ratio=1.0）
    # 【全片情绪峰值】首抽 σ=46 偏弱 → action 推满（大 gasp+高音 squeal+第二口气）再抽；
    # 选中 S05.4（34a1b437，σ=56/峰均 11.6dB）—— 本 take 无烧字（ocrscan 0.00）→ 后期字幕
    Shot(id='S05', kind='talk',
         soundscape='a bright airy bathroom in the morning, soft window daylight, the '
                    'faint drip of a tap settling, close-miked vlog room tone with a '
                    'fresh bright open feel, a quiet delighted held breath',
         cuts=[
             Cut(text='第二天早上起来洗脸，我真的被惊艳到了：', speaker='host',
                 framing='in a bright bathroom with a white sink and soft morning '
                         'window light, close-up of her face beside the sink',
                 action='She lifts one hand away from her face after washing, her eyes '
                        'snapping wide, a big audible gasp bursting out, her voice '
                        'jumping up in a bright shocked squeal on the reveal, then she '
                        'touches her under-eye, staring at the lens in sparkling happy '
                        'disbelief, a second little gasp escaping.'),
             Cut(text='眼周紧致又亮眼，倦容真的少了很多！', speaker='host',
                 framing='in the same bright bathroom, extreme close-up of her eye area',
                 action='She tilts her face toward the window light, eyes open wide and '
                        'bright, a beaming proud grin, the line shouted out with shining '
                        'delight, a big happy bubbling laugh, a little giggle at the '
                        'end.'),
         ],
         refs=('persona:HOST', 'persona:HOST_SCENE'), cps=6.0),
    # ── S06 算账（~4.2s，2 cuts：数手指算账→摆手不心疼）〔晨窗边〕
    Shot(id='S06', kind='talk',
         soundscape='a bright window-side living room in the morning, soft sunlight, '
                    'quiet city sounds far below, close-miked vlog room tone with a '
                    'light bouncy feel',
         cuts=[
             Cut(text='一整盒就是七十片，算下来一片才一块多，', speaker='host',
                 framing='by a bright living-room window with soft morning sunlight, '
                         'medium shot of her standing by the window',
                 action='She leans on the window frame with one arm, holds up fingers '
                        'counting with a playful bouncy rhythm, a mischievous money-savvy '
                        'smirk, her voice quick and playful with a little giggle on the '
                        'number.'),
             Cut(text='天天敷都不心疼，真的！', speaker='host',
                 framing='in the same bright window side, medium close-up of her',
                 action='She waves her hand dismissively with a light shrug, a light '
                        'snort-laugh escaping, the last word landing with a cheeky little '
                        'giggle and a raised eyebrow, as if it were nothing.'),
         ],
         refs=('persona:HOST', 'persona:HOST_SCENE'), cps=6.0),
    # ── S07 价格锚+机制+点名（~7.5s，2 cuts：嫌贵摆手→兴奋比 2 比 6 摊手）〔晨客厅〕
    # productbar 商品卡自「拍二」起常驻到片尾 + whoosh 音效 + popword「拍2到手6盒」
    Shot(id='S07', kind='talk',
         soundscape='a bright living room in daylight, close-miked vlog room tone, the '
                    'room brightening and opening up around her, a light excited hum in '
                    'the air',
         cuts=[
             Cut(text='平时一盒二百五十八，我都没舍得买，', speaker='host',
                 framing='in the bright living room by the cream sofa in daylight, '
                         'medium shot of her standing',
                 action='She winces and makes a too-pricey face, her voice dropping '
                        'with a sympathetic pout and a little tsk, shakes one hand side '
                        'to side, then steps closer to the camera, leaning in to drop '
                        'the news.'),
             Cut(text='现在示例品牌中秋宠粉大促，拍二到手六盒，一共四百三十二片！', speaker='host',
                 framing='in the same bright living room, medium close-up of her facing '
                         'the camera',
                 action='She counts on her fingers with quick rising excitement, her '
                        'voice climbing with deal-hype energy, the numbers landing crisp '
                        'and fast, holds up two fingers then six, then throws both hands '
                        'wide toward the camera, beaming with a big bright laugh.'),
         ],
         refs=('persona:HOST', 'persona:HOST_SCENE'), cps=6.0),
    # ── S08 CTA 收尾（~6.0s，2 cuts：指下示意链接+抚胸暖笑→指镜头捂嘴窃笑）〔晨客厅·窗光〕
    # 峰终：口头禅连击「买给自己，瞒着老公也要买」+ 暖笑定格；productbar 续常驻
    Shot(id='S08', kind='talk',
         soundscape='a bright window-lit living room, warm morning light, close-miked '
                    'vlog room tone, a soft private giggling energy filling the room',
         cuts=[
             Cut(text='点下面链接去囤，当中秋礼物也真的体面。', speaker='host',
                 framing='in the bright living room near the window light, medium '
                         'close-up of her',
                 action='She points down toward the bottom of the frame with one '
                        'finger as if indicating a link, a warm sincere smile, her voice '
                        'softening into a gentle earnest recommendation, then holds both '
                        'hands at her chest.'),
             Cut(text='姐妹们，买给自己，瞒着老公也要买！', speaker='host',
                 framing='in the same bright living room, frontal medium close-up of '
                         'her',
                 action='She points at the camera with one finger for the key line, '
                        'delivering it with playful emphasis and a mischievous grin, then '
                        'covers her mouth with a hand in a shared-secret giggle, a soft '
                        'bubbling laugh escaping, ending with a warm confident smile.'),
         ],
         refs=('persona:HOST', 'persona:HOST_SCENE'), cps=6.0),
    # ── broll 无声镜（并行生成、叠加窗引用、不占主时间轴）─────────────
    # 全部无商品/无同类物/无屏幕；BR1 无人脸，BR2-4 同脸（refs 挂 HOST）
    Shot(id='BR1', kind='broll', voice='silent',
         prompt=broll('A dim cozy bedroom at night, close-up of a woman\'s hand '
                             'placing a small glass of water on a wooden nightstand, '
                             'a warm table lamp glowing softly, sheer curtain and a '
                             'dark window with distant city lights behind, only her '
                             'hand in the frame'),
         duration_hint=Seconds(4.0)),
    Shot(id='BR2', kind='broll', voice='silent',
         prompt=broll('A young Chinese woman with the same face as the reference '
                             'portrait, dark brown hair in a loose claw-clip bun, '
                             'wearing a cream knit cardigan over a white tank top, '
                             'lying on her side on a cream sofa with eyes closed and a '
                             'relaxed soft smile, a cream blanket over her legs, dim '
                             'warm lamp light, a cozy evening living room with a '
                             'wooden bookshelf'),
         refs=('persona:HOST',), duration_hint=Seconds(4.0)),
    Shot(id='BR3', kind='broll', voice='silent',
         prompt=broll('Close-up in a bright bathroom, a young Chinese woman with the '
                             'same face as the reference portrait gently pats the skin '
                             'under her eyes with her fingertips, her eye area skin '
                             'looks fresh and glowing, a clean bright bathroom '
                             'counter beside her, soft bright window light'),
         refs=('persona:HOST',), duration_hint=Seconds(4.0)),
    Shot(id='BR4', kind='broll', voice='silent',
         prompt=broll('A young Chinese woman with the same face as the reference '
                             'portrait, dark brown hair in a loose claw-clip bun, '
                             'wearing a cream knit cardigan over a white tank top, '
                             'stands by a bright window in a sunlit living room, '
                             'stretches both arms up with a satisfied smile, her skin '
                             'looks fresh and radiant, soft morning light'),
         refs=('persona:HOST',), duration_hint=Seconds(4.0)),
]

# ── ④ 后期特效层 ───────────────────────────────────────────────────────
# 时刻表纪律：同一时刻只允许一个强调装置（常驻层 watermark/字幕/productbar 浮条豁免，
# ）；锚点全用 word()/shot_at()，词必须在对应镜台词里（见各 Fx 注释）。
FX = [
    # 【0-2.3s 开场钩子卡】双行大字（ephook 固定位业务卡，豁免人脸遮挡条款）
    Fx(id='fx-ephook', kind='ephook', start=shot_at('S01', 'start'),
       duration=Seconds(2.3),
       data={'lines': ['熬夜到凌晨一点', '眼周还是这个状态']}),
    # 【S02 痛点花字】词锚「挖沟」
    Fx(id='fx-pop-dig', kind='popword', start=word('S02', '挖沟', offset=-0.3),
       duration=Seconds(1.4), data={'text': '越遮越挖沟'}),
    # 【S03 方法段】BR1 窗（床头水杯，空手空镜）@「方法」+0.2；popword @「十五」；
    # BR2 窗（沙发闭眼）@「睡着了」——三事件沿台词错开，最小间隔 ≥0.4s
    Fx(id='br-1', kind='broll', start=word('S03', '方法', offset=0.2),
       duration=Seconds(1.6), data={'shot': 'BR1'}),
    Fx(id='fx-pop-15', kind='popword', start=word('S03', '十五'),
       duration=Seconds(1.5), data={'text': '15分钟就够'}),
    Fx(id='br-2', kind='broll', start=word('S03', '睡着了'),
       duration=Seconds(1.6), data={'shot': 'BR2'}),
    # 【S04 机制段】只给 BR3 窗（晨窗指腹点眼周），本镜不挂花字（单装置）
    Fx(id='br-3', kind='broll', start=word('S04', '胶原'),
       duration=Seconds(1.4), data={'shot': 'BR3'}),
    # 【S05 效果峰值】BR4 窗（晨窗伸懒腰）@「洗脸」；popword @「亮眼」（错时 ≥1.5s）
    Fx(id='br-4', kind='broll', start=word('S05', '洗脸'),
       duration=Seconds(1.8), data={'shot': 'BR4'}),
    Fx(id='fx-pop-tight', kind='popword', start=word('S05', '亮眼'),
       duration=Seconds(1.6), data={'text': '紧致亮眼'}),
    # 【S06 算账花字】词锚「一块多」
    Fx(id='fx-pop-cost', kind='popword', start=word('S06', '一块多'),
       duration=Seconds(1.5), data={'text': '一片一块多'}),
    # 【S07 机制花字】词锚「到手」（叠在常驻 productbar 上=预期层关系）
    Fx(id='fx-pop-deal', kind='popword', start=word('S07', '到手'),
       duration=Seconds(1.5), data={'text': '拍2到手6盒'}),
    # 【商品卡（全片唯一商品视觉层）】示例商品图 + 品名 + 机制 + CTA；
    # 自 S07 点名句「拍二」起常驻到片尾（260923 口径：品名句起常驻）；
    # bottom=200：条高≈154px（120 图+padding），落在字幕带（bottom=400，约 y 834–880）
    # 下方、工程链路底部警示行上方，互不压字；
    # 文案宽度核：组件文本块≈264px（720 画布，CTA「点链接囤」占 168px）→ 品名 7 字仍被截；
    # CTA 缩为「去囤」（108px，口播「点下面链接去囤」一致）→ 文本块≈324px，
    # 品名「示例眼膜」+ tagline「示例活动 拍2到手6盒」全显示
    Fx(id='fx-productbar', kind='productbar', start=word('S07', '拍二'),
       end=shot_at('S08', 'end'),
       data={'name': '示例眼膜', 'tagline': '示例活动 拍2到手6盒',
             'cta': '去囤',
             'bottom': 200}),   # 原 'image': 'assets/product/pack.png' 仓库不含该图，模板去掉商品小图
    # 【常驻 HUD】只留默认 AI 标识（左下 MUSE + 「AI 生成内容」）；
    # 警示语/合规声明由工程链路后处理统一添加，画布不重复写
    Fx(id='wm', kind='watermark', start=shot_at('S01', 'start'),
       end=shot_at('S08', 'end'), data={}),
]

# ── ⑤ 音效（峰值自动对位锚点，模板 v3 口径）────────────────────────────
SFX = [
    # 钩子卡入场清脆叮（峰值对位「姐妹」首字；通用拟音 8 条=低风险可用）
    # 商品条入场转场 whoosh（峰值对位「拍二」= productbar 起点；Mixkit Free License 可商用）
]

# ── ⑥ Cast：A-roll 人物双锚点（seed 大脸 + 夜客厅场景内图）─────────────
# Cast.timbre 定义口播音色：
# 引擎双注入 H3 prompt —— subject_definitions「Their voice: …」行 + 每 cut 说话句
# 「says in <timbre>, with lips moving in sync」（1431-f9e2 短剧单 / 1942-2d3e 单人单
# 单人口播同样适用）。
# 写法口径（persona P27 speech 节）：闺蜜式、小激动小急切、情绪起伏、语速中偏快。
CAST = (
    Cast(key='host', name='枝夏', name_en='zhixia',
         identity_block=WHO,
         timbre='a warm bright young Chinese female voice in her late twenties with a '
                'big warm smile voice, loud and energetic, projecting toward the '
                'camera like sharing the best news with her best friend face to face, '
                'quick bouncy pace with punchy emphases, the daring question shouted '
                'out as a playful challenge with a rising lilt and an excited giggle, '
                'a big audible gasp and a high sparkling pitch jump on the reveal, '
                'key words hit hard and fast, ending with a confident excited burst '
                'and a soft happy laugh',
         look_ref='persona:HOST', look_refs=('persona:HOST_SCENE',)),
)

# ── ⑦ 项目参数 ─────────────────────────────────────────────────────────
PROJECT = Project(
    job='vk-260924-0014-e021',
    cast=CAST,
    title='P27枝夏×示例眼膜·熬夜眼周vlog种草',
    slug='示例眼膜-P27-vlog种草',
    voice='native',          # 原声口播：H3 画面自带人声（音画天然同步，rule905 开头≤2s）
    shots=SHOTS,
    images=IMAGES,
    gen=GenPlan(seed_base=27041, max_parallel=12,
                prompts=PromptBook(per_kind={'talk': f_talk})),
    fx=FX,
    sfx=SFX,
    # 字幕规范（竖屏 720×1280）：bottom=400 / side_margin=46 / font_size=36 / 单行≤12 字；
    # line_pad=0（H3 take 尾无余量，末字说到 take 尾）；known_phrases=ASR 易错词白名单
    subtitle=SubtitlePolicy(style='stroke', max_chars=12, font_size=36, bottom=400,
                            side_margin=46,
                            known_phrases=('二百五十八', '四百三十二', '十五', '七十',
                                           '一块多', '胶原', '眼膜'),
                            suppress=(), line_pad=Seconds(0.0)),
    # 气口剪：阈值 0.8s（H3 尾字说到尾部，默认 0.52s 会剪掉尾字前气口——J235 实测口径）
    edit=EditPlan(trim_edges=True, trim_breath=True,
                  breath_min_silence=Seconds(0.8)),
    # 需要配乐时，用 AudioPlan(bgm=[...]) 接入获准使用的音乐。
    audio=AudioPlan(),
    # 画幅：720×1280@24（H3 take 原生 768/24fps 近原生轻缩；fps 钉 24 防 compile 丢帧）
    render=RenderPlan(width=720, height=1280, fps=24, crf=18, workers=16),
    assets_root='',
)
