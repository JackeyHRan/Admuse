# -*- coding: utf-8 -*-
# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render code/*/index.html -o assets/code/*.mp4 逐页渲底片 → ④ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）

"""拆解复刻 · 社媒促销模板演示（20.18s / 360x360@23.98 / 无音轨）→ 中文原创版 1080x1080@24

原片 6 个切点、4 段结构：航拍空镜 → 满幅色带文字卡 → 暗调双人（换字形）→ 明亮室内单人（挪位置）
→ 虚焦街景（徽章位）。原片自带英文模板文案与模板标识，本单全部换成中文原创短句与中性徽章，
画面人物/场景/街景全部重做，原片画面与原声都不进成片。

路由（rea/routes.json，路由表 rea/route-plan.md，排版见 rea/orchestration.json）：
  S01+S02 0.00-5.05 金色时分河口水域航拍（同一底片，一次生成，2 个 Cut）
  S03+S04 5.05-10.09 暗调室内双人（同一底片，一次生成，2 个 Cut）
  S05     10.09-15.14 白砖墙室内男子抱绿植
  S06     15.14-20.18 极浅景深傍晚街景
  主画面 4 段全部 replica；文字/徽章 4 页 code 叠层：C01(S02) C02(S03+S04) C03(S05) C04(S06)
人物：NP000342（左侧女生）/ NP001012（右侧女生）/ NP000960（抱绿植男子），两图取自人设库。
声音：全片无人声、无配乐、无音效（原片本身没有音轨）。
"""

# 页面读取的素材（仓库不含，需自备或生成后落盘；用下面的 PAGE_MEDIA 声明可自动落盘）：
#   code/C01/bg.mp4
#   code/C02/bg.mp4
#   code/C03/bg.mp4
#   code/C04/bg.mp4
# PAGE_MEDIA = {'code/C01/bg.mp4': 'S01'}   # 键=页面路径，值=镜头号或图片槽名

# flake8: noqa
# pylint: disable=line-too-long
from videokit.model import (Cast, Cut, EditPlan, Fx, GenPlan, ImageSpec, Project, PromptBook,
                            RenderPlan, Seconds, Shot, SubtitlePolicy, cut_at, shot_at)

A = 'assets'
FPS = 24
SUBTITLE = SubtitlePolicy(enabled=False)   # 全片无人声，不开默认字幕
CONFORMED = {'S01': 121, 'S03': 121, 'S05': 121, 'S06': 121}

# ── 参考图：人设两图直引（不生成）；场景按 grammar 段落各生成一张静帧当底片参考 ──
IMAGES = [
    ImageSpec(name="LEFT_W", kind="persona", size="896x1184",
        prompt=("32 岁非裔女性，金棕色蓬松长卷发、金色圆耳环，穿黑色露肩上衣；原片左侧仰头女生的对标角色"),
        note="按提示词生成参考图"),
    ImageSpec(name="RIGHT_W", kind="persona", size="896x1184",
        prompt=("24 岁非裔女性，自然卷深色头发低盘、奶白短卫衣外搭浅蓝牛仔外套；原片右侧直视镜头的女生对标角色"),
        note="按提示词生成参考图"),
    ImageSpec(name="MAN", kind="persona", size="896x1184",
        prompt=("26 岁非裔男性，短扭辫、青绿与米白拼色衬衫夹克内搭深灰 T 恤；原片抱植物男子的对标角色"),
        note="按提示词生成参考图"),
    ImageSpec(name='COAST', kind='scene', size='1024x1024', quality='high',
              prompt=('Photorealistic aerial drone still, square framing. A wide calm river estuary at golden hour seen '
                      'from a high angle looking down at the water: deep teal water with fine wind ripples fills the '
                      'lower two thirds, a warm sun glare sits in the upper right corner, a low green headland of dense '
                      'shrubs and pale rocky shore runs along the top of the frame on the horizon, soft hazy warm sky '
                      'above it. One tiny wooden boat with a thin white wake crosses the middle of the water. Clean '
                      'untouched nature, warm cinematic grade.')),
    ImageSpec(name='DARKROOM', kind='scene', size='1024x1024', quality='high',
              prompt=('Photorealistic interior still, square framing, dim and moody. A dark timber roof structure with '
                      'exposed beams overhead, the background falling into near-black shadow, one hard warm light '
                      'raking in from the upper left. Empty set with deep soft shadows, warm rim of light on the '
                      'beams, cool darkness in the corners. Cinematic low-key grade, grain visible.')),
    ImageSpec(name='BRIGHTROOM', kind='scene', size='1024x1024', quality='high',
              prompt=('Photorealistic interior still, square framing, bright daylight. A white painted brick wall '
                      'behind, a large window with soft morning daylight on the left, a pale concrete floor, gentle '
                      'bounce light filling the shadows, a few soft shadows of window frames on the wall. Empty room, '
                      'clean and airy, natural colour.')),
    ImageSpec(name='STREET', kind='scene', size='1024x1024', quality='high',
              prompt=('Photorealistic evening street still, square framing, extremely shallow depth of field. Soft '
                      'dark silhouettes of pedestrians walking past in the foreground fully out of focus, a parked '
                      'dark car soft at the right edge, warm round street lamps bloomed into bokeh behind them, cool '
                      'grey-blue ambient tone, gentle film grain. Nothing in focus anywhere, only bokeh.')),
]

SHOTS = []

# ── 角色：key 与 Cut.present 对应；identity_block 每镜复用，锁住发型服装 ──
CAST = (
    Cast(key='LEFT_W', name='左侧女生', name_en='LeftWoman',
         identity_block=('The woman with voluminous honey-brown curly hair falling past her shoulders, warm brown '
                         'skin, gold hoop earrings, wearing a black off-shoulder long-sleeve top: exactly the person of '
                         'the reference photos, same face, same hair, same outfit.'),
         look_ref='persona:LEFT_W'),
    Cast(key='RIGHT_W', name='右侧女生', name_en='RightWoman',
         identity_block=('The young woman with dark natural curls gathered into a low bun, warm brown skin, small '
                         'gold hoop earrings, wearing a pale blue denim jacket over a cream hoodie: exactly the person '
                         'of the reference photos, same face, same hair, same outfit.'),
         look_ref='persona:RIGHT_W'),
    Cast(key='MAN', name='抱绿植男子', name_en='PlantMan',
         identity_block=('The young man with short twists in his hair, deep brown skin, wearing a teal-and-cream '
                         'geometric patterned overshirt jacket over a charcoal tee: exactly the person of the reference '
                         'photos, same face, same hair, same outfit.'),
         look_ref='persona:MAN'),
)
# >>> rea:shots (generated by rea-remake-v3/scripts/canvas_gen.py; do not edit)
SHOTS = [
    # 开场空镜：用安静的黄金时刻水面把情绪铺出来，给文字卡留出干净的底
    Shot(id="S01", kind="broll", voice="silent", refs=("scene:COAST",),
         cuts=(Cut(action="Photorealistic live-action footage, square 1:1 framing, natural skin and fabric texture, true-to-life colour, shallow depth of field where the shot calls for it, clean unmarked surfaces and blank props.\nAn aerial drone view over a wide calm river estuary at golden hour: deep teal water with fine ripples and a warm sun glare in the upper right, a low green headland of dense shrubs and pale rocky shore along the top of the frame sitting on the horizon, soft hazy sky above it.\nTHE WHOLE FRAME shows the wide calm estuary water surface with fine ripples and warm sun glare in the upper right.\nFRAME LAYOUT: the top 30% of the frame is the low green headland of dense shrubs and pale rocky shore sitting on the horizon line; the center 40% of the frame is one small wooden boat with a thin white wake trailing behind it.\nAt about 0.1 seconds one small wooden boat with a thin white wake trailing behind it moves slowly to the right edge of the frame, trailing a thin white wake behind it.\nThroughout the shot the wide calm estuary water surface with fine ripples and warm sun glare in the upper right, the low green headland of dense shrubs and pale rocky shore sitting on the horizon line and the one small wooden boat with a thin white wake trailing behind it stay in frame, unchanged and fully visible.\nON-SCREEN TEXT: none. All surfaces stay clean and unmarked.\nPure aerial scenery from a high drone position over the water: the whole beat is the wide estuary, the green shoreline along the top and one small wooden boat with a thin white wake crossing the water, and the camera glides sideways over the water the entire time.\nCamera: truck right with small amplitude at slow speed, aerial wide, high angle looking down at the water.\nKeep each person's face, hairstyle and outfit identical in every frame.\nEvery surface in the plate stays clean and unmarked, and all props stay blank.\nCut only on the marked beats; inside a beat the camera keeps one continuous move.", duration=Seconds(0.667), present=()),
               Cut(action="Photorealistic live-action footage, square 1:1 framing, natural skin and fabric texture, true-to-life colour, shallow depth of field where the shot calls for it, clean unmarked surfaces and blank props.\nAn aerial drone view over a wide calm river estuary at golden hour: deep teal water with fine ripples and a warm sun glare in the upper right, a low green headland of dense shrubs and pale rocky shore along the top of the frame sitting on the horizon, soft hazy sky above it.\nTHE WHOLE FRAME shows the wide calm estuary water surface with fine ripples and warm sun glare in the upper right.\nFRAME LAYOUT: the top 30% of the frame is the low green headland of dense shrubs and pale rocky shore sitting on the horizon line; the center 40% of the frame is one small wooden boat with a thin white wake trailing behind it.\nAt about 0.2 seconds one small wooden boat with a thin white wake trailing behind it moves slowly to the right edge of the frame, trailing a thin white wake behind it.\nThroughout the shot the wide calm estuary water surface with fine ripples and warm sun glare in the upper right, the low green headland of dense shrubs and pale rocky shore sitting on the horizon line and the one small wooden boat with a thin white wake trailing behind it stay in frame, unchanged and fully visible.\nON-SCREEN TEXT: none. All surfaces stay clean and unmarked.\nThe same aerial drift carries on in one direction as the headland slides out of the right side of the frame and the boat wake keeps pushing right.\nCamera: truck right with small amplitude at slow speed, aerial wide, high angle looking down at the water.\nKeep each person's face, hairstyle and outfit identical in every frame.\nEvery surface in the plate stays clean and unmarked, and all props stay blank.\nCut only on the marked beats; inside a beat the camera keeps one continuous move.", duration=Seconds(4.375), present=()),)),
    # 暗调双人：用两位女生的姿态和暖轮廓光接住文字卡的「字形有性格」
    Shot(id="S03", kind="broll", voice="silent", refs=("persona:LEFT_W", "persona:RIGHT_W", "scene:DARKROOM",),
         cuts=(Cut(action="Photorealistic live-action footage, square 1:1 framing, natural skin and fabric texture, true-to-life colour, shallow depth of field where the shot calls for it, clean unmarked surfaces and blank props.\nA dim interior with a dark timber roof structure overhead, the background falling into near-black shadow, one hard warm light raking in from the upper left and rimming hair and shoulders, deep soft shadows everywhere else.\nTHE WHOLE FRAME shows the dim interior with the dark timber roof structure overhead and deep shadow behind them.\nFRAME LAYOUT: the center 78% of the frame is the two women standing shoulder to shoulder in the middle of the tall frame: on the left the woman with voluminous honey-brown curls falling past her shoulders in the black off-shoulder top, head tipped back, eyes half closed, one hand lifted beside her hair, her bare shoulder toward the lens; on the right the woman with dark natural curls in a low bun, pale blue denim jacket over a cream hoodie, chin lifted, gaze straight into the lens, a thin gold chain at her neck.\nAt about 0.8 seconds the two women standing shoulder to shoulder in the middle of the tall frame: on the left the woman with voluminous honey-brown curls falling past her shoulders in the black off-shoulder top, head tipped back, eyes half closed, one hand lifted beside her hair, her bare shoulder toward the lens; on the right the woman with dark natural curls in a low bun, pale blue denim jacket over a cream hoodie, chin lifted, gaze straight into the lens, a thin gold chain at her neck moves a touch closer to the lens as the chin of the woman on the right lifts.\nThroughout the shot the dim interior with the dark timber roof structure overhead and deep shadow behind them and the two women standing shoulder to shoulder in the middle of the tall frame: on the left the woman with voluminous honey-brown curls falling past her shoulders in the black off-shoulder top stay in frame, unchanged and fully visible.\nON-SCREEN TEXT: none. All surfaces stay clean and unmarked.\nBoth women hold still with only a slow tilt of their heads as the woman on the right lifts her chin toward the lens and the camera begins a very slow push in.\nCamera: push in with small amplitude at slow speed, medium close-up two-shot, eye level, slightly low angle.\nKeep each person's face, hairstyle and outfit identical in every frame.\nEvery surface in the plate stays clean and unmarked, and all props stay blank.\nCut only on the marked beats; inside a beat the camera keeps one continuous move.", duration=Seconds(1.625), present=("LEFT_W", "RIGHT_W",)),
               Cut(action="Photorealistic live-action footage, square 1:1 framing, natural skin and fabric texture, true-to-life colour, shallow depth of field where the shot calls for it, clean unmarked surfaces and blank props.\nA dim interior with a dark timber roof structure overhead, the background falling into near-black shadow, one hard warm light raking in from the upper left and rimming hair and shoulders, deep soft shadows everywhere else.\nTHE WHOLE FRAME shows the dim interior with the dark timber roof structure overhead and deep shadow behind them.\nFRAME LAYOUT: the center 78% of the frame is the two women standing shoulder to shoulder in the middle of the tall frame: on the left the woman with voluminous honey-brown curls falling past her shoulders in the black off-shoulder top, head tipped back, eyes half closed, one hand lifted beside her hair, her bare shoulder toward the lens; on the right the woman with dark natural curls in a low bun, pale blue denim jacket over a cream hoodie, chin lifted, gaze straight into the lens, a thin gold chain at her neck.\nAt about 0.9 seconds the two women standing shoulder to shoulder in the middle of the tall frame: on the left the woman with voluminous honey-brown curls falling past her shoulders in the black off-shoulder top, head tipped back, eyes half closed, one hand lifted beside her hair, her bare shoulder toward the lens; on the right the woman with dark natural curls in a low bun, pale blue denim jacket over a cream hoodie, chin lifted, gaze straight into the lens, a thin gold chain at her neck moves settled a little lower in the frame as the woman on the left brings her hand down to her chest.\nThroughout the shot the dim interior with the dark timber roof structure overhead and deep shadow behind them and the two women standing shoulder to shoulder in the middle of the tall frame: on the left the woman with voluminous honey-brown curls falling past her shoulders in the black off-shoulder top stay in frame, unchanged and fully visible.\nON-SCREEN TEXT: none. All surfaces stay clean and unmarked.\nThe woman on the left lowers her arm to her chest and settles while the woman on the right keeps her gaze on the lens and the camera eases in further.\nCamera: push in with small amplitude at slow speed, medium close-up two-shot, eye level, slightly low angle.\nKeep each person's face, hairstyle and outfit identical in every frame.\nEvery surface in the plate stays clean and unmarked, and all props stay blank.\nCut only on the marked beats; inside a beat the camera keeps one continuous move.", duration=Seconds(3.417), present=("LEFT_W", "RIGHT_W",)),)),
    # 单人镜：把「文字位置也能挪」放到一个有生气的明亮室内人物身上
    Shot(id="S05", kind="broll", voice="silent", refs=("persona:MAN", "scene:BRIGHTROOM",),
         cuts=(Cut(action="Photorealistic live-action footage, square 1:1 framing, natural skin and fabric texture, true-to-life colour, shallow depth of field where the shot calls for it, clean unmarked surfaces and blank props.\nA bright daylight interior: a white painted brick wall behind, a large window with soft daylight on the left, a pale floor, gentle bounce light filling the shadows.\nTHE WHOLE FRAME shows the bright daylight interior with the white painted brick wall behind him and soft window light from the left.\nFRAME LAYOUT: the center 62% of the frame is the young man with short twists in the teal-and-cream patterned overshirt over a charcoal tee, standing chest up in the middle of the tall frame, holding a leafy potted plant against his chest so the green leaves fill the right side of his chest.\nAt about 0.6 seconds the young man with short twists in the teal-and-cream patterned overshirt over a charcoal tee, standing chest up in the middle of the tall frame, holding a leafy potted plant against his chest so the green leaves fill the right side of his chest moves a little closer to the lens as he lifts the plant toward his chest.\nThroughout the shot the bright daylight interior with the white painted brick wall behind him and soft window light from the left and the young man with short twists in the teal-and-cream patterned overshirt over a charcoal tee stay in frame, unchanged and fully visible.\nON-SCREEN TEXT: none. All surfaces stay clean and unmarked.\nHe stands in the daylight holding the potted plant, lifting it a little closer to his chest while the camera eases in.\nCamera: push in with small amplitude at slow speed, medium close-up, eye level, slightly low angle.\nKeep each person's face, hairstyle and outfit identical in every frame.\nEvery surface in the plate stays clean and unmarked, and all props stay blank.\nCut only on the marked beats; inside a beat the camera keeps one continuous move.", duration=Seconds(5.042), present=("MAN",)),)),
    # 收尾镜：用极虚的街景当底，把徽章式标识位与小字条压上去收口
    Shot(id="S06", kind="broll", voice="silent", refs=("scene:STREET",),
         cuts=(Cut(action="Photorealistic live-action footage, square 1:1 framing, natural skin and fabric texture, true-to-life colour, shallow depth of field where the shot calls for it, clean unmarked surfaces and blank props.\nAn evening city pavement filmed with an extremely shallow depth of field: soft dark silhouettes of pedestrians walking past with bags, a parked dark car at the right, warm round lamp lights blurred into bokeh behind them, cool grey-blue ambient tone.\nTHE WHOLE FRAME shows the evening pavement softened into bokeh: pedestrians floating past as dark out-of-focus shapes, warm lamp lights bloomed into big soft circles behind them and a parked dark car soft at the right edge.\nFRAME LAYOUT: the center 60% of the frame is two or three dark figures drifting across the middle of the frame, softened into soft silhouettes with the faces turned away from the lens.\nAt about 0.4 seconds two or three dark figures drifting across the middle of the frame, softened into soft silhouettes with the faces turned away from the lens moves further across the frame as they keep walking past.\nThroughout the shot the evening pavement softened into bokeh: pedestrians floating past as dark out-of-focus shapes and the two or three dark figures drifting across the middle of the frame stay in frame, unchanged and fully visible.\nON-SCREEN TEXT: none. All surfaces stay clean and unmarked.\nThe camera holds perfectly still while everything in the frame stays thrown far out of focus: pedestrians drift past as soft dark silhouettes, their faces and coats melted into the blur, and the warm bokeh lights behind them shimmer.\nCamera: static, medium shot with extreme background bokeh, eye level.\nKeep each person's face, hairstyle and outfit identical in every frame.\nEvery surface in the plate stays clean and unmarked, and all props stay blank.\nCut only on the marked beats; inside a beat the camera keeps one continuous move.", duration=Seconds(5.042), present=()),)),
]
# <<< rea:shots

# >>> rea:conform (generated by rea-remake-v3/scripts/canvas_gen.py; do not edit)
_CUT_SECONDS = {
    "S01": (0.667, 4.375,),
    "S03": (1.625, 3.417,),
    "S05": (5.042,),
    "S06": (5.042,),
}

for _s in SHOTS:
    _frames = CONFORMED.get(_s.id)
    if not _frames:
        continue
    # 模板默认：够长的镜头交给生成（渲染时用生成结果）；短于视频模型下限的镜头仍需现成素材
    _dur = round(_frames / FPS, 4)
    _s.source = None  # 模板不拼原片：这一镜按提示词生成
    _s.duration = Seconds(_dur)
    if _s.cuts:
        _base = _CUT_SECONDS.get(_s.id) or ()
        _total = sum(_base) or 1.0
        for _c, _b in zip(_s.cuts, _base):
            _c.duration = Seconds(round(_dur * _b / _total, 3))
# <<< rea:conform

# 代码页：每页一段 121 帧静音 mp4（已含本镜底片），按完整 Shot 边界整段放回
FX = [
    Fx(id='C01', kind='broll', start=shot_at('S01', 'start'), end=shot_at('S01', 'end'),
       data={'src': f'{A}/code/C01.mp4'}),
    Fx(id='C02', kind='broll', start=shot_at('S03', 'start'), end=shot_at('S03', 'end'),
       data={'src': f'{A}/code/C02.mp4'}),
    Fx(id='C03', kind='broll', start=shot_at('S05', 'start'), end=shot_at('S05', 'end'),
       data={'src': f'{A}/code/C03.mp4'}),
    Fx(id='C04', kind='broll', start=shot_at('S06', 'start'), end=shot_at('S06', 'end'),
       data={'src': f'{A}/code/C04.mp4'}),
]

# 页面底片：每个页面盖在它自己那段生成镜头（镜头自带提示词，跑之前先 vk submit/collect）
# 跑完 vk collect 后用 samples/tools/prepare_sample.py 把镜头成片落到页面读取的路径
PAGE_MEDIA = {
    'code/C01/bg.mp4': 'S01',
    'code/C02/bg.mp4': 'S03',
    'code/C03/bg.mp4': 'S05',
    'code/C04/bg.mp4': 'S06',
}

PROJECT = Project(
    title='促销模板演示 方图复刻 261204',
    slug='promo-slideshow-square-remake',
    lang='zh',
    shots=SHOTS,
    images=IMAGES,
    cast=CAST,
    fx=FX,
    subtitle=SUBTITLE,
    gen=GenPlan(seed_base=261204, aspect='9:16',
                prompts=PromptBook(suffix='non_diegetic_music: N/A')),
    edit=EditPlan(trim_edges=False, trim_breath=False, tail_policy='source'),
    render=RenderPlan(width=1080, height=1920, fps=24, crf=16),
    assets_root='',
    meta={
        'replica_of': '社媒促销模板演示（c220 / 221，360x360 20.18s 无声）',
        'source_video': 'assets/reference/source.mp4',
        'routes': 'rea/routes.json',
        'route_plan': 'rea/route-plan.md',
        'orchestration': 'rea/orchestration.json',
        'execution': 'rea/execution.json',
        'format_note': '原片 1:1 无声；平台成片只支持四档尺寸，按 1080x1920@24 竖屏交付，结构与切点仍按原片时间轴；四段主画面 replica，四条文字/徽章叠层为代码页',
    },
)
