# -*- coding: utf-8 -*-
# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）

"""头戴式降噪耳机三维动画（42.17s，1280×720@24fps）。

19 个镜头展示石墨灰和沙白两种耳机：圆形耳罩、金属滑轨头梁、可折叠平放。
全片无品牌字样、人物、口播或字幕。
"""
from videokit.model import (AudioPlan, Cut, EditPlan, GenPlan, ImageSpec,
                            Project, RenderPlan, Seconds, Shot, SubtitlePolicy)

JOB = 'vk-261201-1729-8a95'
A = 'assets'

# 逐镜帧预算（合计 1012 帧 = 42.167s）
FRAMES = {'S01': 50, 'S02': 40, 'S03': 49, 'S04': 163, 'S05': 112, 'S06': 72,
          'S07': 48, 'S08': 22, 'S09': 54, 'S10': 41, 'S11': 44, 'S12': 28,
          'S13': 31, 'S14': 37, 'S15': 39, 'S16': 52, 'S17': 48, 'S18': 16,
          'S19': 66}
# 生成下单时长（素材长度，收货后按帧预算选段）
GEN = {'S01': 4, 'S02': 4, 'S03': 4, 'S04': 8, 'S05': 6, 'S06': 4, 'S07': 4,
       'S08': 4, 'S09': 4, 'S10': 4, 'S11': 4, 'S12': 4, 'S13': 4, 'S14': 4,
       'S15': 4, 'S16': 4, 'S17': 4, 'S18': 4, 'S19': 4}

# 选段起帧（收货时按实际输出逐镜核对后写入；先取各镜动作段起点）
START = {k: 0 for k in FRAMES}

# ══════════════════════════════════════════════════════════════════
# 商品参考图（无标识的头戴式主动降噪耳机）
# ══════════════════════════════════════════════════════════════════
IMAGES = [
    ImageSpec(
        name='HP_GREY', kind='prop', size='1024x1024',
        prompt=('Product packshot reference, single hero object centered: one over-ear '
                'active-noise-cancelling headphone in graphite grey. Two circular earcups '
                'about 70 mm across with softly padded dark grey ear cushions, a plain '
                'unbranded outer earcup disc carrying a subtle machined concentric ring and a '
                'narrow polished bevel, brushed gunmetal sliding rails on both sides of a '
                'padded grey headband with stitched seam lines. Every surface is plain and '
                'unbranded, entirely free of printed markings or logos. Three-quarter front '
                'view on a pale neutral grey seamless background, soft even studio softbox '
                'light with a clean edge highlight, razor sharp product photography, true '
                'material detail.'),
        note='目标商品：石墨灰头戴式主动降噪耳机（圆形耳罩 + 金属滑轨头梁，无品牌字）；全片商品形态唯一真源'),
    ImageSpec(
        name='HP_GREY_FOLDED', kind='prop', size='1024x1024',
        prompt=('Product packshot reference, single hero object centered: the same graphite '
                'grey over-ear headphone folded flat for storage, both circular earcups '
                'rotated so they lie flat against the padded headband, the brushed gunmetal '
                'sliding rails collapsed, the whole unit lying on a matte dark graphite '
                'acrylic surface, one narrow hard strip of light raking across the brushed '
                'metal rail. Every surface is plain and unbranded, entirely free of printed '
                'markings or logos. Slight high three-quarter view on a near-black background, '
                'razor sharp product photography, true material detail.'),
        note='目标商品：石墨灰头戴耳机折叠平放态（无品牌字），用于开场暗场与收尾同框'),
    ImageSpec(
        name='HP_SAND', kind='prop', size='1024x1024',
        prompt=('Product packshot reference, single hero object centered: the same over-ear '
                'active-noise-cancelling headphone in warm sand white: off-white earcup shells '
                'about 70 mm across with softly padded sand-beige ear cushions, a plain '
                'unbranded outer earcup disc carrying a subtle machined concentric ring and a '
                'narrow polished bevel, brushed light-grey sliding rails on both sides of a '
                'sand-white padded headband with stitched seam lines. Every surface is plain '
                'and unbranded, entirely free of printed markings or logos. Three-quarter '
                'front view on a pale neutral grey seamless background, soft even studio '
                'softbox light, razor sharp product photography, true material detail.'),
        note='目标商品：沙白（暖象牙白）头戴式耳机（无品牌字），形态与石墨灰一致'),
    ImageSpec(
        name='HP_SAND_DETAIL', kind='prop', size='1024x1024',
        prompt=('Product packshot reference, single hero object centered: extreme close-up of '
                'the lower edge of a sand-white over-ear headphone earcup, showing one USB-C '
                'port recessed in the rim with bare metal contacts, a small plain round '
                'indicator dot beside it glowing a clean green, the moulded parting line '
                'running across the matte shell and the brushed metal slider fork entering the '
                'top of the frame. Every surface is plain and unbranded, entirely free of '
                'printed markings or logos. Oblique side view on a dark graphite background, '
                'one hard strip light from the upper left, razor sharp macro product '
                'photography.'),
        note='目标商品：沙白耳罩侧面细节（USB-C 接口 + 绿色指示灯 + 金属滑轨叉，无品牌字）'),
]

# ══════════════════════════════════════════════════════════════════
# 提示词
# ══════════════════════════════════════════════════════════════════
STYLE = ('Photorealistic CGI product-film cinematography, horizontal 16:9 frame, '
         'high-end commercial studio quality, matte soft-touch surfaces, precise machined '
         'seams, cool low-saturation grade, ultra sharp macro detail, physically plausible '
         'light falloff. The frame stays completely clean of any on-screen text, title, '
         'subtitle or graphic.')

ANCHOR = {
    'HP_GREY': ('PRODUCT ANCHOR: the headphone in this shot is exactly the product shown in '
                '{pic:HP_GREY}, same circular earcups with padded cushions, same plain '
                'unbranded outer disc with its machined concentric ring, same brushed '
                'gunmetal sliding rails and padded headband, same graphite grey finish.'),
    'HP_GREY_FOLDED': ('PRODUCT ANCHOR: the folded headphone is exactly the product shown in '
                       '{pic:HP_GREY_FOLDED}, same circular earcups rotated flat against the '
                       'headband, same brushed gunmetal rails, same graphite grey finish, '
                       'plain unbranded surfaces.'),
    'HP_SAND': ('PRODUCT ANCHOR: the headphone in this shot is exactly the product shown in '
                '{pic:HP_SAND}, same circular earcups with sand-beige cushions, same plain '
                'unbranded outer disc, same brushed light-grey sliding rails, same warm sand '
                'white finish, plain unbranded surfaces.'),
    'HP_SAND_DETAIL': ('PRODUCT ANCHOR: the sand-white earcup and its fittings are exactly the '
                       'product shown in {pic:HP_SAND_DETAIL}, same USB-C port recess with bare '
                       'metal contacts, same small plain round indicator dot, same brushed '
                       'metal slider fork, plain unbranded surfaces.'),
}


def mk(sid, action, refs=(), use_conformed=False, start=None):
    parts = [STYLE, action]
    for ref in refs:
        key = ref.split(':', 1)[-1]
        if key in ANCHOR:
            parts.append(ANCHOR[key])
    prompt = '\n'.join(parts)
    if use_conformed:
        dur = Seconds(FRAMES[sid] / 24.0)
        return Shot(id=sid, kind='broll', voice='silent', mute=True, subs=False,
                    
                    prompt=prompt, refs=tuple(refs),
                    cuts=(Cut(duration=dur, action=action),))
    return Shot(id=sid, kind='broll', voice='silent', mute=True, subs=False,
                prompt=prompt, refs=tuple(refs),
                cuts=(Cut(duration=Seconds(GEN[sid]), action=action),))


ACTIONS = {
    'S01': ('A single razor-thin reveal of a folded headphone in near-blackness. A graphite '
            'grey over-ear headphone lies folded flat on a matte dark graphite acrylic slab, '
            'both circular earcups rotated flat against the padded headband; the background is '
            'almost black with the faintest haze, one narrow hard strip of light from the upper '
            'right rakes across the top surface. The product stays perfectly still while a '
            'single thin bright highlight travels slowly along the brushed metal sliding rail '
            'and a soft specular bloom slides across the rounded earcup rim. Camera creeps in '
            'extremely slowly with a slight low upward angle; the product occupies the right '
            'two thirds of the frame, the left third stays black.'),
    'S02': ('Pale warm-grey seamless studio with a large top softbox and a soft floor '
            'reflection under the product. A graphite grey over-ear headphone rests folded '
            'flat, then within the first moment it unfolds: the padded headband arches up out '
            'of the folded earcups along its brushed metal rails, the two circular earcups '
            'swing open and stand proud, and the whole headphone lifts off the surface and '
            'floats upward, turning slowly about half a turn before hovering still in the '
            'upper middle of the frame. Static camera, medium shot, eye level with a slight '
            'downward tilt.'),
    'S03': ('Same pale warm-grey studio, extreme close-up of one graphite grey earcup: the '
            'circular outer disc fills the frame, showing the plain unbranded matte inset '
            'panel with its machined concentric ring, a fine microphone mesh pinhole and the '
            'precise seam lines of the shell. The earcup turns very slowly on its own axis '
            'until the inset panel faces the camera dead-on, then holds; in the final half '
            'second the image fades down to full black. Static macro camera with an extremely '
            'slow push.'),
    'S04': ('Continuous energy transition in a graphite ink space, no cuts. First: near-black '
            'void, one graphite grey headphone outlined by a single cool-white rim light, '
            'slowly rotating and flashing its matte surfaces. Then: dense dark graphite ink and '
            'silk-like fluid swirls in from all four edges toward the centre, wrapping the '
            'headphone while the camera pushes in fast; the product keeps spinning at the eye '
            'of the vortex. Finally: the swirl bursts open into a tunnel of cool blue-white '
            'radial light streaks, the headphone reduced to a clean silhouette dead centre '
            'while the camera makes a violent radial zoom and whip; every surface in the vortex '
            'stays plain and unbranded.'),
    'S05': ('Pale warm-grey seamless studio, high-key soft light. One graphite grey headphone '
            'floats in mid-air, slowly turning; the camera pushes toward its earcup and then '
            'the product separates along a horizontal axis into an exploded view: brushed metal '
            'sliding rail and fork, padded headband core, outer earcup shell, foam ear cushion, '
            'driver unit and a transparent cover disc drift apart with even spacing, all parts '
            'plain and unbranded. The parts begin to converge again and in the final half '
            'second the frame falls to darkness. Slow push, eye level with a slight downward '
            'tilt.'),
    'S06': ('Inside-the-device darkness. The matte graphite shell seam first fills the frame, '
            'then the camera bores through it and the interior is revealed: a square silicon '
            'chip with a cool blue glow sitting on a dense dark PCB with fine copper traces, '
            'the blue light pulsing slowly and rhythmically like a heartbeat. Continuous steady '
            'push-in, chip slightly left of centre, traces filling the rest of the frame.'),
    'S07': ('Abstract macro of pure material: two stacked stacks of thin concentric corrugated '
            'diaphragm rings, cool blue-grey, one above and one below, separated by a narrow '
            'horizontal band of bright self-luminous light. The corrugations ripple slowly and '
            'the band of light breathes brighter and dimmer. Frontal camera, extremely slow '
            'push, perfectly symmetric composition with the light band across the centre.'),
    'S08': ('Full-frame abstract: translucent white and pale blue ribbons of fabric-like fluid '
            'sweep across the frame at speed, edges fraying into fine threads, high key '
            'backlit through the material. Virtual lateral tracking move, fast.'),
    'S09': ('The same pale blue fluid space: a square dark PCB chip block floats in the middle, '
            'its top face glowing cool blue, while translucent white-blue ribbons flow past and '
            'through its edges. The chip turns slowly and the blue glow pulses. Top-down camera '
            'with a slow lateral drift, chip centred, fluid flowing across the whole frame.'),
    'S10': ('A pure water study filling the whole frame against a pale warm-grey seamless '
            'studio backdrop: dozens of clear water droplets of different sizes hang freely in '
            'mid-air at different depths, some crisply focused, some softly blurred behind, '
            'each holding a bright specular highlight, thin light mist drifting between them. '
            'The droplets drift slowly up and down and cross each other. Extremely slow lateral '
            'camera drift; the frame holds droplets, mist and the pale backdrop.'),
    'S11': ('Macro of the graphite grey headphone earcup in extreme close-up: the padded '
            'cushion edge, the shell rim and the microphone mesh window crossing the frame '
            'diagonally. A thick bead of water presses against the matte shell and slides along '
            'it, the surface tension stretching its leading edge into a crescent meniscus, then '
            'the water slides out of frame leaving the matte surface dry. Slight oblique '
            'top-down camera with a slow push, the mesh window at the left.'),
    'S12': ('Macro: one large clear water droplet floats in air beside the matte graphite earcup '
            'shell, refracting the pale studio around it. A second smaller droplet drifts down '
            'and merges into the big one; the droplet and the shell edge ease toward each other '
            'but never wet the surface. Eye-level camera with a slow lateral drift, droplet '
            'upper left, shell lower right.'),
    'S13': ('Macro: a huge pale liquid sphere holding a few tiny bubbles inside floats right up '
            'against the matte graphite earcup shell, touching it tangentially without wetting '
            'it, the bubbles drifting slowly upward inside the sphere. Extremely slow push, the '
            'sphere taking the upper left two thirds of the frame, the shell at the lower right.'),
    'S14': ('Pale warm-grey studio: the graphite grey headphone hangs in mid-air and a burst of '
            'water detonates against its earcup, throwing a spray of droplets outward in all '
            'directions while the product barely moves, the matte shell staying dry-looking '
            'under the sheen. Slow orbiting camera, product centred, spray radiating outward.'),
    'S15': ('Pale warm-grey studio, close-up of the earcup outer disc: the plain unbranded matte '
            'inset panel with its machined concentric ring and a subtle polished bevel. The '
            'product turns slowly on its axis until the panel faces camera dead-on, then stops, '
            'a slim highlight gliding along the bevel edge. Fixed camera, product slightly left '
            'of centre.'),
    'S16': ('Warm sand-grey studio: the sand white headphone stands with its two circular '
            'earcups proud on the brushed metal rails, then the camera arcs around the product '
            'and dips down toward it, the earcups fold flat against the headband, and the camera '
            'continues around to the back of the padded headband where a single clean stitched '
            'seam runs across the plain surface; the background darkens to a deep grey as it '
            'turns. Medium shot to close-up during the orbit.'),
    'S17': ('Dark graphite studio with a hard strip light from the upper left, three hard cuts '
            'inside one continuous move. First: close-up of the empty USB-C port on the lower '
            'edge of the sand white earcup, bare metal contacts visible. Second: extreme macro '
            'of a black USB-C plug connector, its metal tongue catching the light as it turns. '
            'Third: the plug slides into the port and seats home. Slow pushes, port and plug '
            'centred, plain unbranded surfaces.'),
    'S18': ('A single frame split into two equal halves by a clean vertical edge, both halves '
            'static hard-surface close-ups against dark graphite. Left half: oblique top-down '
            'view of the plugged-in cable seated in the lower edge of the sand white earcup. '
            'Right half: frontal close-up of the small plain round indicator dot on the earcup '
            'shell, lighting up a clean green and breathing brighter and dimmer. No other '
            'movement.'),
    'S19': ('Warm sand-grey studio, four linked framings in one slow orbit. First: close-up of '
            'the sand white earcup with its padded cushion and driver behind a transparent '
            'cover disc, the small indicator dot glowing green. Then: looking down at the '
            'headphone folded flat, both earcups lying against the padded headband. Then: the '
            'headphone hovers just above the surface, turning slowly. Finally: a folded '
            'graphite grey sibling slides into the right of frame and both colourways rest side '
            'by side, almost still, the camera easing to a stop on the pair.'),
}

REFS = {
    'S01': ('prop:HP_GREY_FOLDED',),
    'S02': ('prop:HP_GREY_FOLDED', 'prop:HP_GREY'),
    'S03': ('prop:HP_GREY',),
    'S04': ('prop:HP_GREY',),
    'S05': ('prop:HP_GREY',),
    'S06': ('prop:HP_GREY',),
    'S07': (),
    'S08': (),
    'S09': (),
    'S10': (),
    'S11': ('prop:HP_GREY',),
    'S12': ('prop:HP_GREY',),
    'S13': ('prop:HP_GREY',),
    'S14': ('prop:HP_GREY',),
    'S15': ('prop:HP_GREY',),
    'S16': ('prop:HP_SAND', 'prop:HP_GREY'),
    'S17': ('prop:HP_SAND_DETAIL',),
    'S18': ('prop:HP_SAND_DETAIL',),
    'S19': ('prop:HP_SAND', 'prop:HP_SAND_DETAIL', 'prop:HP_GREY_FOLDED'),
}

USE_CONFORMED = False  # 设为 True 时读取已裁至目标帧数的素材。
# 收货选段起帧（逐镜看图填，见 rea/conform.json）
START = {'S01': 0, 'S02': 30, 'S03': 12, 'S04': 12, 'S05': 12, 'S06': 24, 'S07': 0,
         'S08': 30, 'S09': 12, 'S10': 24, 'S11': 0, 'S12': 16, 'S13': 30, 'S14': 24,
         'S15': 0, 'S16': 36, 'S17': 30, 'S18': 48, 'S19': 24}

SHOTS = [mk(sid, ACTIONS[sid], REFS[sid], USE_CONFORMED) for sid in sorted(FRAMES)]

# 需要配乐时，可在 AudioPlan 中添加获准使用的音乐。
AUDIO = AudioPlan(loudnorm_i=-10.9)

PROJECT = Project(
    job=JOB,
    title='头戴式降噪耳机 · 产品三维动画',
    shots=SHOTS,
    images=IMAGES,
    gen=GenPlan(seed_base=261201, aspect='16:9'),
    audio=AUDIO,
    subtitle=SubtitlePolicy(enabled=False),
    edit=EditPlan(trim_edges=False, trim_breath=False, tail_policy='source'),
    render=RenderPlan(width=1280, height=720, fps=24, crf=16, workers=12),
    meta={'product': '头戴式主动降噪耳机（石墨灰/沙白，圆形耳罩与金属滑轨头梁）'},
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
