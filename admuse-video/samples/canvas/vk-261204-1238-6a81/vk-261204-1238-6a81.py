# flake8: noqa
# pylint: disable=line-too-long
# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）

"""拆解复刻 c203 ·「文艺复兴油画」（Higgsfield · 201，热门特效模版）
原片 600x438@30，5.37s，单镜不剪、无音轨 → 成片 1480x1080@24，5.375s。

结构（只借结构与节奏，内容全换）：美术馆里一排观众背对镜头站在一幅大幅文艺复兴油画前，
先双手背后静静仰望，约 1.9 秒起陆续举起手机拍画，到 4.4 秒几乎人人举机；镜头整段极缓推近。
本单替换：人物 → 人设库 6 位参观者（NP000044 / NP000090 / NP000024 / NP000508 / NP000593 / NP000615）；
场景 → 深酒红墙 + 深橡木墙裙 + 蜜色拼花地板的美术馆展厅（原片是深青绿墙）；
油画 → 原创的文艺复兴风格〈坐姿贵妇与书〉，与原片那幅男子肖像不同内容、同画风；
无商品、无品牌、无烧字、无人声、无配乐。

路由：S01 主画面 拆解复刻（replica）——原片固定机位 + 常规缓推、人物站着抬手，四种 ref 信号都不命中，
按目标脚本整镜重写；叠层、字幕组、配乐均无。
生成：H3 ref2va，唯一参考图 = 场景底板 GALLERY（本该底板由人设图 i2i 合成，人物身份来自人设库）。
"""
from videokit.model import (AudioPlan, Cut, GenPlan, ImageSpec, Project, PromptBook, RenderPlan,
                            Seconds, Shot, SubtitlePolicy)

A = 'assets'
FPS = 24
CONFORMED = {'S01': 129}

SUBTITLE = SubtitlePolicy(enabled=False)   # 全片无人声、无台词字幕

# ── 参考图 ───────────────────────────────────────────────────────────
# 人设图直接引用人设库实际图片（一人一档两图里的角色参考，含正/侧/背三视，便于生成背对镜头的人群）
PERSONAS = [
    ImageSpec(name="NP000044", kind="persona", size="896x1184",
        prompt=("中年东亚女性，短黑发，深蓝色拉链夹克、深色牛仔裤"),
        note="按提示词生成参考图"),
    ImageSpec(name="NP000090", kind="persona", size="896x1184",
        prompt=("老年东亚女性，银白色卷发、圆框眼镜，黑色西装外套配蓝白花纹丝巾"),
        note="按提示词生成参考图"),
    ImageSpec(name="NP000024", kind="persona", size="896x1184",
        prompt=("中年东亚男性，灰白短发，橄榄绿夹克、深色牛仔裤"),
        note="按提示词生成参考图"),
    ImageSpec(name="NP000508", kind="persona", size="896x1184",
        prompt=("青年东亚女性，黑色长发，驼色长风衣"),
        note="按提示词生成参考图"),
    ImageSpec(name="NP000593", kind="persona", size="896x1184",
        prompt=("青年东亚女性，黑色齐肩短发，深色牛仔外套"),
        note="按提示词生成参考图"),
    ImageSpec(name="NP000615", kind="persona", size="896x1184",
        prompt=("中年东亚男性，深色短发，酒红色针织衫"),
        note="按提示词生成参考图"),
]

IMAGES = PERSONAS + [
    # 场景底板：整帧构图（展厅 + 中央油画 + 一排背对镜头的参观者）。人由人设图 i2i 进来。
    ImageSpec(name='GALLERY', kind='scene', size='1376x768', quality='high',
              refs=('persona:NP000044', 'persona:NP000090', 'persona:NP000024',
                    'persona:NP000508', 'persona:NP000593', 'persona:NP000615'),
              prompt=("Photorealistic wide interior photograph of a classical art museum gallery, horizontal 16:9 frame, "
                      "eye level, shot from about 1.3 metres height with a wide 28mm lens from the far side of the room. Deep oxblood-red painted wall fills "
                      "the frame above a dark oak wainscot, and a honey-toned herringbone parquet floor runs across the "
                      "bottom. At the centre of the wall hangs one large oil painting in a heavy gilded carved frame, "
                      "about one third of the frame width and just under half the frame height: a Renaissance portrait of "
                      "a seated noblewoman in a deep green velvet gown with gold embroidery, a fine white lace collar and a "
                      "small book held in her lap, painted half-length on a dark olive background with a pale blue landscape "
                      "seen through a window at her left, lit warmer and brighter than the wall around it. Two small dark "
                      "old-master paintings hang far apart on the side walls, one at each outer edge. Soft even ceiling spots "
                      "wash the wall. Small brass plaques beside the side paintings stay plain and unmarked. In front of the painting, standing well back across the lower third of the frame and spanning nearly the whole frame width, stands one loose row of "
                      "six museum visitors seen from behind, small in the frame at roughly half the height they would fill in a closer shot, with generous empty parquet floor in front of them, spaced apart with a little air between them, facing the painting, all perfectly "
                      "still with both hands clasped behind their backs: from left to right a middle-aged woman with short "
                      "black hair in a dark navy zip jacket and dark jeans, an elderly woman with silver curly hair and "
                      "round glasses in a black blazer with a blue-and-cream floral silk scarf, a middle-aged man with "
                      "grey-streaked short hair in an olive field jacket, a young woman with long straight black hair in a "
                      "long camel trench coat, a young woman with a dark bob in a dark denim jacket, and a middle-aged man "
                      "in a wine-red knit sweater. The visitors read as dark silhouettes against the lit wall, their coat shoulders and "
                      "hair catching a soft rim of ceiling light. Their heads reach just below the lower edge of the painting, and the whole scene sits inside the central three quarters "
                      "of the frame width, with clear wall and floor on the far left and far right. Low-saturation dark museum grade, warm gilt against cool "
                      "shadow, real photographic texture with fine grain, natural true-to-life colour.")),
]

PROMPTS = PromptBook(
    soundscape='Quiet museum room tone: faint footsteps and coat rustle on parquet far behind, one soft echo of '
               'the empty hall, a couple of light camera shutter clicks.')

# >>> rea:shots (generated by rea-remake-v3/scripts/canvas_gen.py; do not edit)
SHOTS = [
    # 整条片只有这一镜：用「一屋子人背对镜头集体举手机拍那幅画」把注意力按到墙上的油画上，前半段安静仰望建立「这幅画值得看」，后半段分批举机把这种价值感转成从众反应；镜头极缓推近，最后停在全员举机、画面被手臂分割的最近处。本单不需要口播，全部靠画面与时间差表达。
    Shot(id="S01", kind="broll", voice="silent", refs=("scene:GALLERY",),
         cuts=(Cut(action="Photorealistic museum interior photograph, classical old-master gallery: deep oxblood-red lacquered wall above a dark oak wainscot, honey-toned herringbone parquet floor, soft warm ceiling spots grazing the wall, low-saturation dark museum grade with warm gilt against cool shadow, fine photographic grain, natural true-to-life colour. One continuous unbroken take at eye level from about 1.3 metres height behind the row of visitors, wide framing, 35 to 40mm lens, everything inside one quiet room.\nThe centre of the wall carries one large oil painting in a heavy gilded carved frame: a Renaissance portrait of a seated noblewoman in a deep green velvet gown with gold embroidery and a fine white lace collar, a small leather-bound book in her lap, dark olive background with a pale blue landscape through a window at her left, the canvas warmer and brighter than the wall around it. Two small dark old-master paintings hang far apart near the two outer edges of the frame. Across the lower third, six museum visitors in dark winter coats stand in one loose row with their backs to the camera, facing the painting, their shoulders and hair catching a thin rim of ceiling light.\nTHE WHOLE FRAME shows the gallery wall itself, dark red paint over the oak wainscot, with the parquet floor along the bottom edge and soft ceiling spots grazing the surface, the same wall from the first frame to the last.\nFRAME LAYOUT: the center 36% of the frame is the large oil painting in a heavy gilded carved frame, a Renaissance portrait of a seated noblewoman in a deep green velvet gown with gold embroidery and a fine white lace collar, a small book in her lap, dark olive background with a pale blue landscape through a window at her left, the brightest warm-lit area of the frame; the bottom 34% of the frame is six museum visitors seen from behind in one loose row, a middle-aged woman in a dark navy zip jacket, an elderly woman with silver curly hair and round glasses in a black blazer with a floral silk scarf, a middle-aged man in an olive field jacket, a young woman with long straight black hair in a long camel trench coat, a young woman with a dark bob in a dark denim jacket and a middle-aged man in a wine-red knit sweater, every head level with the lower edge of the painting, both hands clasped behind their backs.\nAt about 1.9 seconds the front row changes.\nAt about 4.4 seconds the whole row changes.\nThroughout the shot the gallery wall and the framed portrait stay in frame, unchanged and fully visible.\nON-SCREEN TEXT: none. All surfaces stay clean and unmarked.\nThe six visitors stand perfectly still with their hands behind their backs, every head turned to the painting and every back toward the camera, with only the faintest shift of weight, and their whole row stays fully inside the frame from head to shoes with bare parquet floor in front of their feet. From about 1.9 seconds the front row starts to lift phones up to head height with the screens toward the painting, one person after another in a staggered wave, the back row joining a beat later, forearms rising out of the dark coats while each body stays rooted on the parquet. From about 4.4 seconds on, nearly every visitor holds a phone up at head height and keeps it there, a few tilting the screen a little, so the lower half of the frame breaks into dark vertical lines of raised arms and lit phone screens. Throughout the shot the camera pushes in slowly and steadily from the same fixed position, ending about one tenth closer than it began, in one unbroken take.\nCamera: push in with small amplitude at slow speed, wide medium shot, eye level, horizontal, straight on to the wall.\nThe whole shot stays in this one room from this one position: the camera sits still behind the row of visitors and pushes forward slowly and steadily.\nEvery visitor keeps the back of the head toward the camera and the face toward the painting throughout the shot.\nEach phone is held up in a hand with its screen turned toward the painting and its back toward the camera.\nThe whole row stays inside the frame from head to shoes, with parquet floor in front of their feet.", duration=Seconds(5.375), present=()),)),
]
# <<< rea:shots

# >>> rea:conform (generated by rea-remake-v3/scripts/canvas_gen.py; do not edit)
_CUT_SECONDS = {
    "S01": (5.375,),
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

for _s in SHOTS:            # 全片无人声、无台词字幕：逐镜显式关字幕
    _s.subs = SUBTITLE.enabled

PROJECT = Project(
    title='c203-gallery-remake',
    shots=SHOTS,
    images=IMAGES,
    gen=GenPlan(prompts=PROMPTS),
    audio=AudioPlan(),
    render=RenderPlan(width=1920, height=1080, fps=24),   # 成片按 16:9 渲染，交付时居中裁成 1480x1080（同高不缩放）
    subtitle=SUBTITLE,
)

# >>> regen (在 REGEN 中指定要重新生成的镜头)
# 重新生成使用镜头定义中的 cuts 提示词。
REGEN = set()   # 例：REGEN = {"S01"}; 空 = 整片沿用 assets 里已生成的成片，不重抽

GEN_SPECS = {
}

# 重新生成时使用的素材参考图。
REGEN_IMAGES = {
}

if REGEN:
    from videokit.model import ImageSpec as _ImageSpec
    from videokit.model import Seconds as _Seconds
    from videokit.model import VideoRef as _VideoRef
    _specs = {}
    for _k, _v in GEN_SPECS.items():
        _v = dict(_v)
        if 'duration' in _v:
            _v['duration'] = _Seconds(_v['duration'])
        if 'video_refs' in _v:
            _v['video_refs'] = tuple(_VideoRef(**vv) for vv in _v['video_refs'])
        _specs[_k] = _v
    PROJECT.images = tuple(PROJECT.images) + tuple(
        _ImageSpec(name=_k.upper(), kind=_kind, file=_path)
        for _k, (_path, _kind) in REGEN_IMAGES.items())
    _shots = []
    for _s in PROJECT.shots:
        if _s.id in REGEN:
            _sp = _specs.get(_s.id, {})
            if _sp.get('action'):
                _s.action = _sp['action']
                _s.cuts = ()
            if _sp.get('refs'):
                _s.refs = tuple(f'{_r}:{_r.upper()}' for _r in _sp['refs'])
            if _sp.get('video_refs'):
                _s.video_refs = _sp['video_refs']
            if _sp.get('duration'):
                _s.duration = _sp['duration']
            elif _s.cuts:
                _s.duration = _Seconds(round(sum(float(_c.duration or 0) for _c in _s.cuts), 3))
            # 视频模型最短 4 秒：短镜头按比例拉长到 4 秒再生成，落盘时由 samples/tools/prepare_sample.py
            # 按 CONFORMED 的帧数裁回原长（相当于「拼长再裁」）
            if float(_s.duration) < 4.0:
                _k = 4.0 / max(float(_s.duration), 0.1)
                _s.duration = _Seconds(4.0)
                for _c in (_s.cuts or ()):            # 各段按比例拉长，生成后再裁回原长
                    _c.duration = _Seconds(round(float(_c.duration or 0) * _k, 3))
            _s.source = None
        _shots.append(_s)
    PROJECT.shots = tuple(_shots)
# <<< regen
