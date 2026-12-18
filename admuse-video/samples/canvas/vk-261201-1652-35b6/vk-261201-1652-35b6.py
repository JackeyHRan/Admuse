# 首次使用请先 `vk submit` 按画布里的提示词生成，或把自有素材放到 assets/。
# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）

"""vk-261201-1652-35b6 · 英国车内自拍 UGC 25s · 迷你保温杯
=============================================================================
跑：  submit_job(mode='full')（Studio 会话；画布文件与本工单同名）

【结构】两段固定同视点（12s+13s 设计，验收 23–28s）：
  S01 停车礼物钩子→介绍迷你保温杯→薄荷绿/旋盖/150ml 可见事实
  S02 304 不锈钢内胆→送给谁（同事/妈妈）→想细看就看商品详情
  两段共用同一组合首帧（I2VA）锁 演员/橄榄绿针织外套/车内/盖紧商品；段间自然跳剪。
【红线】车始终静止、不切车外；商品自首帧起下半画面稳定手持、盖紧原样、两段不离手；
  全片禁止打开/拧盖/旋转/拆包/使用；台词只讲可见事实（150ml、304 不锈钢内胆、旋盖、薄荷绿），
  不报价格折扣、不编功效与官方数字。
【一致性】FACE 定妆 + CUP 商品参考图（涉及商品的镜头均挂 refs）
  + FIRST 组合首帧（两段 first_frame）；同一 Cast/服装/发型/握持手/停车环境/声音。
【声音】Project.lang='en' + voice='native'（英国英语原声口播）；无 BGM 无音效；
  默认全文字幕关闭；顶部钩子用 job-local TopHook（白字黑描边、稳定、不逐词跳）。
"""
from videokit.model import (Cast, EditPlan, Fx, GenPlan, ImageSpec, Project, PromptBook,
                            RenderPlan, Seconds, Shot, SubtitlePolicy, shot_at)


# ── 身份/场景锚（全英文，<d> 外 0 容忍 CJK/全角）─────────────────────────
WHO = ('a 31-year-old British woman with an ordinary everyday face: oval face, straight '
       'light-brown hair falling just past her shoulders, light natural makeup with a soft '
       'nude lip, fair skin with natural texture, no model look, wearing an olive-green '
       'knitted cardigan over a plain white top and dark blue jeans')
CAR = ('the interior of a parked right-hand-drive British family car in bright daylight on '
       'an ordinary suburban street: she sits in the right-hand driver seat, filmed '
       'front-facing from a low mount on the dashboard, the corner of the steering wheel in '
       'the lower-left foreground, the rear bench seats visible above and behind her, an '
       'ordinary British suburban street with red-brick houses and parked cars visible '
       'through the windows, soft natural window light')
TAIL = 'non_diegetic_music: N/A'    # 无配乐必写 N/A（H3 指南 base-en §4.7）

# ── 参考图：FACE 定妆（生成）+ CUP prop 真图（直引）+ FIRST 组合首帧（生成）──
IMAGES = [
    ImageSpec(name='FACE', kind='persona',
              prompt=('Realistic smartphone portrait photo, head and shoulders, '
                      f'{WHO}. She faces the camera directly with a relaxed friendly '
                      'expression, plain bright indoor background, soft natural light, '
                      'casual everyday look, vertical 9:16 framing.')),
    ImageSpec(name='CUP', kind='prop',

              prompt='迷你保温杯参考图：淡薄荷绿哑光杯身，白色圆角空白标签，'
                     '旋拧杯盖保持盖紧，不添加文字、标志或外包装。'),
    ImageSpec(name='FIRST', kind='scene', refs=('persona:FACE', 'prop:CUP'),
              prompt=('Photo frame from a smartphone front camera fixed on a low dashboard '
                      'mount, vertical 9:16, realistic casual selfie-video look, full depth '
                      'of field. The exact same woman from the reference portrait: same face, '
                      'same straight light-brown shoulder-length hair, same olive-green '
                      'knitted cardigan over a plain white top. She sits in the right-hand '
                      'driver seat of a parked British family car in bright daylight, facing '
                      'the camera, lips slightly parted mid-sentence, a friendly excited '
                      'expression. In the lower part of the frame she holds the closed mint-'
                      'green mini thermos flask upright in her right hand near her lap, about '
                      '12 cm tall, the blank white rounded label facing the camera, the '
                      'twist lid screwed on tight, no other text or packaging anywhere. The '
                      'corner of the steering wheel sits in the lower-left foreground, the '
                      'rear bench seats visible above and behind her, an ordinary British '
                      'suburban street with red-brick houses and parked cars through the '
                      'windows, soft natural window light.')),
]

# ── 两段口播（英式英语自然口语送礼推荐；只讲可见事实）──────────
S01_TEXT = ("Quick one while I'm parked — if you're stuck for a little gift, this is a "
            "lovely little mini flask. Mint green, twist-on lid, and a dinky little 150ml "
            "for her handbag.")
S02_TEXT = ("It's stainless steel inside — 304, proper flask standard — and it makes a "
            "sweet little pressie for a mate at her desk, or your mum. Want a closer "
            "look? Check the product details and see if it's right for you.")


def f_talk(project, shot) -> str:
    """talk 共用头段：自拍镜头语气 + 场景锚 + 跨段一致性锚 + 商品锁定 + 无配乐。"""
    return ('Realistic smartphone front-camera vlog video, the phone fixed on a low '
            'dashboard mount, slight natural handheld breathing, full depth of field, '
            'casual everyday look. ' + CAR + '. Her face, hair, olive-green cardigan and '
            'the mint-green flask stay identical in every frame; the flask keeps its lid '
            'screwed on tight and its blank white label toward the camera, never opened, '
            'never twisted, never rotated. ' + TAIL)


SHOTS = [
    Shot(id='S01', kind='talk',
         text=S01_TEXT,
         action=('The low dashboard camera holds a fixed angle on her in the parked car; '
                 'she starts exactly from the reference first frame and keeps the closed '
                 'mint-green mini flask in the same hand at the bottom of the frame, its '
                 'blank white label facing the camera and its lid never opened or '
                 'twisted, talking to the camera with excited friendly gift energy: a '
                 'small wave with her free hand, an eager lean forward, bright raised '
                 'eyebrows, a warm open smile, one brief lift of the flask a few '
                 'centimetres to show the label and back to the low position, only tiny '
                 'posture changes, the car and the street behind her stay still.'),
         soundscape='a quiet parked car interior in bright daylight, faint distant street '
                    'sounds and a soft air-vent hum, muffled cabin air, close-miked vlog '
                    'room tone',
         refs=('persona:FACE', 'prop:CUP'),
         first_frame='scene:FIRST',
         duration=Seconds(12), duration_hint=Seconds(12)),
    Shot(id='S02', kind='talk',
         text=S02_TEXT,
         action=('The low dashboard camera holds the same fixed angle in the same parked '
                 'car; she starts exactly from the reference first frame with the closed '
                 'mint-green mini flask still in the same hand at the bottom of the frame, '
                 'its blank white label facing the camera and its lid never opened or '
                 'twisted, talking in a calm confident wrap-up tone: a small nod, a '
                 'friendly open-palm gesture with her free hand, steady eye contact, '
                 'ending with a small inviting point toward the camera and a soft '
                 'satisfied smile, only tiny posture changes, the car and the street '
                 'behind her stay still.'),
         soundscape='a quiet parked car interior in bright daylight, a distant car passing '
                    'slowly outside, muffled cabin air, close-miked vlog room tone',
         refs=('persona:FACE', 'prop:CUP'),
         first_frame='scene:FIRST',
         duration=Seconds(13), duration_hint=Seconds(13)),
]

# ── 后期特效层 ──────────────────────────────────────────────────────────
# 顶部两行英式英语白字黑描边钩子（job-local TopHook，同参考版式：右上两行、稳定、
# 不逐词跳；位于脸上方干净区，不压头脸、不与下半画面商品重叠）。
# 开头 ≥4.5s 连续可读，之后同顶区换两行允许的事实花字（无价格/无折扣/无功效）。
FX = [
    Fx(id='top-hook', kind='tophook', tsx='vk-261201-1652-35b6_fx::TopHook',
       start=shot_at('S01', 'start'), duration=Seconds(4.5),
       data={'line1': 'A little gift for her 🎁',
             'line2': 'Mini flask • mint green'}),
    Fx(id='top-facts', kind='tophook', tsx='vk-261201-1652-35b6_fx::TopHook',
       start=shot_at('S01', 'start', offset=4.7), end=shot_at('S02', 'end'),
       data={'line1': '150ml • twist-on lid',
             'line2': '304 stainless steel inside'}),
    # AI 广告标识（常驻左下 MUSE logo；警示语由工程后处理统一加，本单不重复加）
    Fx(id='ai-badge', kind='ai_banner_muse',
       start=shot_at('S01', 'start'), end=shot_at('S02', 'end'), data={}),
]

# ── Cast：单角色（素人英国女性）────────────────────────────────────────
CAST = (
    Cast(key='host', name='Poppy', name_en='poppy',
         identity_block=WHO,
         timbre='a warm relaxed young British female voice in her early thirties, soft '
                'southern British accent with clear everyday diction, friendly chatty '
                'vlog tone with a gentle smile in the voice, steady unhurried pace with '
                'natural little pauses, light upbeat emphasis on the gift words, '
                'close-miked intimate feel, no studio polish',
         look_ref='persona:FACE', look_refs=('scene:FIRST',)),
)

# ── 项目参数 ───────────────────────────────────────────────────────────
PROJECT = Project(
    title='英国车内自拍 UGC · 迷你保温杯',
    slug='uk-car-selfie-ugc-mini-flask-en',
    cast=CAST,
    voice='native',          # H3 原声口播：画面自带人声，说出台词
    lang='en',               # 英国英语：台词标签/ASR 引擎/字幕口径
    shots=SHOTS,
    images=IMAGES,
    gen=GenPlan(seed_base=612011, max_parallel=4,
                prompts=PromptBook(per_kind={'talk': f_talk})),
    fx=FX,
    subtitle=SubtitlePolicy(enabled=False),
    # 气口剪：H3 take 尾常说到尾部 → 阈值 0.8s（镜中长停顿仍保留）
    edit=EditPlan(trim_edges=True, trim_breath=True,
                  breath_min_silence=Seconds(0.8)),
    # 画幅 720×1280@24（H3 take 原生 768×1376/24fps，轻缩；fps 钉 24）
    render=RenderPlan(width=720, height=1280, fps=24, crf=18, workers=16),
    assets_root='',
    meta={'country': 'GB', 'language': 'en-GB',
          'product': '迷你保温杯（150ml、304 不锈钢内胆、旋盖、薄荷绿）'},
)
