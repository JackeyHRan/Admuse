# flake8: noqa
# pylint: disable=line-too-long
# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）

"""c189 · 商品微距：一镜到底的芝士汉堡微距（静音，无台词，无配乐）。

渲染规格用工程支持的 1080×1920：方形画面原尺寸居中放好，交付前按中心 1080×1080 裁回方形。

原片 5.37 秒方形，一镜到底；本单按 1:1 复刻路由以原片为驱动换成
本单芝士汉堡与暖木台面场景，成片只用已交回的 source。
"""
from videokit.model import AudioPlan, Project, RenderPlan, Shot, SubtitlePolicy

A = 'assets'
FPS = 24

SHOTS = [
    # 全片唯一镜头：极近微距沿汉堡分层横移，再连续后拉露出整颗汉堡，停在暖木台面上收口。
    Shot(action=('一镜到底商品微距：极近特写沿分层横移，再连续后拉到整颗汉堡居中停在暖木台面上'), id='S01', kind='broll', voice='silent', subs=False),
]

PROJECT = Project(
    title='商品微距-芝士汉堡',
    shots=SHOTS,
    audio=AudioPlan(keep_source_audio=False),
    subtitle=SubtitlePolicy(enabled=False),
    render=RenderPlan(width=1080, height=1920, fps=FPS),
)

# >>> regen (在 REGEN 中指定要重新生成的镜头)
# 重新生成使用镜头定义中的 cuts 提示词。
REGEN = set()   # 例：REGEN = {"S01"}; 空 = 整片沿用 assets 里已生成的成片，不重抽

GEN_SPECS = {
    'S01': dict(
        action=(
            '[Shot 1] Photorealistic macro food commercial, square 1:1 frame, soft warm key light from the front left, glossy specular highlights, shallow depth of field, rich high-saturation warm grade. The camera follows the reference video beat for beat. At the very start the frame is filled edge to edge by the layers of the single cheeseburger and only the middle band of the frame is in sharp focus; the camera trucks slowly from left to right with a small amplitude at slow speed, so the ruffled green lettuce, the thick red tomato slice, the melted cheddar and the coarse grilled beef patty drift through that sharp band one after another, while the top bun above and the bottom bun below stay soft. The macro truck keeps the frame this close for the first 2.7 seconds, and from 2.7 seconds the camera pulls back with a large amplitude at slow steady speed, and the single cheeseburger stays completely still on the wooden tabletop of the empty studio set; the whole cheeseburger comes into view, centred in the frame, its golden bottom bun resting on the warm honey-brown wood with a soft contact shadow, and the amber-brown gradient backdrop sits softly out of focus behind it. The pull-back keeps travelling until 4.0 seconds, then eases to a near stop and the frame holds on the whole cheeseburger, with just a whisper of continued pull-back, until the end at 5.37 seconds. the single cheeseburger keeps exactly the same stack from top to bottom in every frame of the take: smooth glossy golden-orange top bun, ruffled bright-green lettuce, thick red tomato slice, melted golden cheddar, char-grilled dark-brown beef patty, golden bottom bun, with the same silhouette, the same proportions, the same colours and the same glossy sheen, sitting motionless on the table for the whole shot. The lettuce edges stay crisp, the tomato stays juicy, the cheddar stays glossy and warm. Clean product-photography frame containing only the cheeseburger, the wooden tabletop and the warm gradient backdrop.'
            ''
            'overall_soundscape:'
            'Quiet studio room tone, close and dry, with soft faint detail from the set.'
            ''
            'non_diegetic_music:'
            'N/A'
        ),
        duration=5.367,
        refs=('prop', 'scene'),
        video_refs=(dict(asset='https://videomaker-30171.sz.gfp.tencent-cloud.com/aigc/studio/vk261207-samples-ref/V261204-120344-shangpinweiju-zhishihanbao.mp4', start=0.0, end=5.375, role="edit_source", keep_audio=False),),
    ),
}

# 重新生成时使用的素材参考图。
REGEN_IMAGES = {
    'prop': ('assets/product/burger.png', 'prop'),
    'scene': ('assets/scene/SCENE.png', 'scene'),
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
