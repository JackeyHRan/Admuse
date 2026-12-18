# flake8: noqa
# pylint: disable=line-too-long
# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）

"""c120 ·「豪车取货」拆解复刻（97 帧 / 4.0417 秒 / 24fps）

渲染用平台合法规格 1080x1920（引擎只支持 1080x1920），交付版按原片比例补到 1080x1922。

两个镜头都是 1:1 复刻（原片驱动替换）产出的已登记 source，画布不含生成段：
  S01  0–2.667 秒  舱内砸窗取包   assets/conformed/S01-v1920.mp4（64 帧）
  S02  2.667–4.042 秒  车外跟拍揭示  assets/conformed/S02-v1920.mp4（33 帧）
原片无台词、无人声、无配乐：全片静音、不开字幕、不垫 BGM、不加原片没有的音效。
"""
from videokit.model import AudioPlan, Project, RenderPlan, Shot, SubtitlePolicy

A = 'assets'
FPS = 24

PROJECT = Project(
    title='c120-豪车取货-焦糖手提包',
    render=RenderPlan(width=1080, height=1920, fps=FPS),
    subtitle=SubtitlePolicy(enabled=False),
    shots=[
        # 车内钩子：黑皮舱内、焦糖色手提包静置在后排座椅上，窗外的人砸窗、伸手把包拎走
        Shot(action=('舱内固定机位：黑色菱格真皮后排座椅占画面下半部，左侧座椅上平放着焦糖色皮质手提包，拱形提手立起；画面上方是后侧窗，窗外一名穿浅粉针织开衫的年轻女性双手举着石块；0.28 秒玻璃碎成白色碎屑喷进车内，0.9 秒她的右手从破洞伸进来，1.3–1.7 秒手落到包上，1.84 秒把包提出座位，2.3 秒起把包从窗口拉出去'), id='S01', kind='broll', voice='silent', subs=False, mute=True),
        # 车外揭示：同一位女性抱着同一只包迎面走来，完成「包是她的」
        Shot(action=('车外半身跟拍：穿浅粉针织开衫与浅蓝阔腿牛仔裤的年轻女性站在黑色豪华轿车旁，背景是旧城红砖墙；她先背对镜头，0.2 秒转向侧面，0.5 秒转正面朝镜头走来，双手把焦糖色皮质手提包抱到胸前，一路走近，镜头跟着后退'), id='S02', kind='broll', voice='silent', subs=False, mute=True),
    ],
    audio=AudioPlan(keep_source_audio=False, loudnorm_i=-23.2),
)

# >>> regen (在 REGEN 中指定要重新生成的镜头)
# 重新生成使用镜头定义中的 cuts 提示词。
REGEN = set()   # 例：REGEN = {"S01"}; 空 = 整片沿用 assets 里已生成的成片，不重抽

GEN_SPECS = {
    'S01': dict(
        action=(
            'Realistic phone-camera footage, vertical 9:16, soft overcast daylight, muted natural colour grade, fine grain, steady eye-level view from the opposite rear seat.'
            '[Shot 1] A quiet cabin under overcast daylight. the cabin setting fills the frame: the black quilted leather rear seat cushion with diamond stitching fills the lower half, the door panel with its walnut strip crosses the middle, and the tinted rear quarter window sits in the upper third with a red-brick wall visible outside. Resting flat on the left side of the cushion is the handbag, its body about half the frame width, the arched handle standing upright, the gold rectangular buckle facing camera, the leather matte-smooth with a soft sheen. Outside the window stands the woman, chest up, both arms lifted in front of her. At 00:00.280 her arms drive a heavy round stone into the window; the pane cracks and a cloud of white safety-glass shards sprays inward and settles over the leather and over the bag, leaving a jagged oval hole with bright crumb edges. At 00:00.900 her right hand pushes through the hole with fingers spread and the forearm follows into the cabin. At 00:01.350 the hand comes down onto the top edge of the bag and closes around it. At 00:01.840 the bag lifts clear of the cushion, tilting slightly as the handle takes the weight. At 00:02.300 she draws it up through the hole, the leather brushing the jagged rim, and by 00:02.600 the seat is empty, scattered with shards.'
            '[Shot 2] At 00:02.667, cut to the street beside the same black sedan, side view, half body: the woman stands with her back to camera in the pink cardigan and pale jeans, turns through a side profile, faces the camera at 00:03.170 and walks toward it, lifting the handbag to chest height with both hands at 00:03.500 while the camera tracks back with a small amplitude at a slow speed and keeps her half body in frame; the brick wall and the parked sedan slide past behind her.'
            'overall_soundscape:'
            'A stone thuds into glass, safety glass crackles and rains onto leather, a hand slides over smooth leather, then footsteps tap on quiet asphalt.'
            'non_diegetic_music:'
            'N/A'
        ),
        duration=2.667,
        refs=('persona', 'prop'),
        video_refs=(dict(asset='https://videomaker-30171.sz.gfp.tencent-cloud.com/aigc/studio/vk261207-samples-ref/V261204-063343-c120-haochequhuo-jiaotangshoutibao.mp4', start=0.0, end=2.667, role="edit_source", keep_audio=False),),
    ),
    'S02': dict(
        action=(
            'Realistic phone-camera footage, vertical 9:16, soft overcast daylight, muted natural colour grade, fine grain, steady eye-level view from the opposite rear seat.'
            '[Shot 1] A quiet cabin under overcast daylight. the cabin setting fills the frame: the black quilted leather rear seat cushion with diamond stitching fills the lower half, the door panel with its walnut strip crosses the middle, and the tinted rear quarter window sits in the upper third with a red-brick wall visible outside. Resting flat on the left side of the cushion is the handbag, its body about half the frame width, the arched handle standing upright, the gold rectangular buckle facing camera, the leather matte-smooth with a soft sheen. Outside the window stands the woman, chest up, both arms lifted in front of her. At 00:00.240 her arms drive a heavy round stone into the window; the pane cracks and a cloud of white safety-glass shards sprays inward and settles over the leather and over the bag, leaving a jagged oval hole with bright crumb edges. At 00:00.860 her right hand pushes through the hole with fingers spread and the forearm follows into the cabin. At 00:01.310 the hand comes down onto the top edge of the bag and closes around it. At 00:01.800 the bag lifts clear of the cushion, tilting slightly as the handle takes the weight. At 00:02.260 she draws it up through the hole, the leather brushing the jagged rim, and by 00:02.600 the seat is empty, scattered with shards.'
            '[Shot 2] At 00:02.625, cut to the street beside the same black sedan, side view, half body: the woman stands with her back to camera in the pink cardigan and pale jeans, turns through a side profile, faces the camera at 00:03.125 and walks toward it, lifting the handbag to chest height with both hands at 00:03.460 while the camera tracks back with a small amplitude at a slow speed and keeps her half body in frame; the brick wall and the parked sedan slide past behind her.'
            'overall_soundscape:'
            'A stone thuds into glass, safety glass crackles and rains onto leather, a hand slides over smooth leather, then footsteps tap on quiet asphalt.'
            'non_diegetic_music:'
            'N/A'
        ),
        duration=2.0,
        refs=('persona', 'prop'),
        video_refs=(dict(asset='https://videomaker-30171.sz.gfp.tencent-cloud.com/aigc/studio/vk261207-samples-ref/V261204-063343-c120-haochequhuo-jiaotangshoutibao.mp4', start=2.042, end=4.042, role="edit_source", keep_audio=False),),
    ),
}

# 重新生成时使用的素材参考图。
REGEN_IMAGES = {
    'persona': ('assets/persona/NP000341_ref.png', 'persona'),
    'prop': ('assets/product/handbag.png', 'prop'),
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
