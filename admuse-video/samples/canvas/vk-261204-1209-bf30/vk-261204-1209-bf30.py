# flake8: noqa
# pylint: disable=line-too-long
# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）

"""拆解复刻 c196「球队吉祥物」——一镜到底的巨型大头吉祥物模版。

本单只有一个原片镜头（0.00–5.88 秒，零剪辑），走原片驱动替换（ref）：
原片提供动作链、后拉运镜与节奏，人物换成 NP000960 的吉祥物形象、场景换成室内篮球馆，
映射裁回后的结果已作为 S01 的 source 采用。全片无人声、无配乐（原片没有音轨）。

规格：平台渲染只出 1080×1920，画面按原片 0.73:1 居中、上下各留 220px；
交付前把留边裁掉即回到 1080×1480（原片比例）。
"""

from videokit.model import AudioPlan, Project, RenderPlan, Shot, SubtitlePolicy
from videokit.model import Seconds

A = 'assets'
FPS = 24

# 单元 id → 采用帧数：141 帧 = 5.875 秒 @24fps，与原片逐帧对齐
CONFORMED = {'S01': 141}

PROJECT = Project(
    title='球队吉祥物·室内篮球馆版',
    shots=[
        Shot(action=('紧头肩近景的大头吉祥物抱胸不动 → 连续拉远到全身张臂欢呼 → 放下手臂微晃 → 举臂摇摆 → 原地转身 → 背对镜头走入球场深处的大全景'), 
            id='S01',
            
            voice='silent',
            subs=False,
            duration=Seconds(5.875),
        ),
    ],
    audio=AudioPlan(keep_source_audio=False),
    subtitle=SubtitlePolicy(enabled=False),
    render=RenderPlan(width=1080, height=1920, fps=24),
)

# >>> regen (在 REGEN 中指定要重新生成的镜头)
# 重新生成使用镜头定义中的 cuts 提示词。
REGEN = set()   # 例：REGEN = {"S01"}; 空 = 整片沿用 assets 里已生成的成片，不重抽

GEN_SPECS = {
    'S01': dict(
        action=(
            'The target video is photorealistic mascot-performer footage shot on a long lens at eye level, with real cloth and plush texture, a slightly low camera height, natural shallow depth of field and clean arena lighting.'
            '[Shot 1] The shot is one continuous take, edited from the reference video. It opens on a tight head-and-shoulders close-up of the mascot performer, the giant-headed mascot, whose oversized head fills the upper half of the frame with the face and short twist-top fade of the man in the reference picture; its arms are folded tightly across the chest, its mouth is closed and its expression is deadpan, and behind it the blur of the arena environment sits in warm pools of light above the pale maple floor. Within the same shot the mascot opens its mouth wide in a cheer and unfolds its arms outward, and from that instant the camera keeps pulling back smoothly and steadily until the whole mascot, the cream centre circle under its feet and three tiers of packed dark stands are visible in a full-length wide shot, where it holds both arms spread wide beside its chest. Still without any cut, the arms drop to its sides and the oversized head bobs with a small bounce; then both arms rise overhead and it rocks side to side with a light bounce on the balls of its feet, the head lagging a beat behind each swing; then it turns in place, presenting its face, then a profile, then a full back view, so that the back of the oversized head and the cream shorts fill the frame. From there it strides away from the camera toward the far court in back view, the huge head bobbing with each step, and finally it angles slightly while still walking away, the camera holding a static wide shot of the receding mascot, the teal court lines and the packed stands until the final frame. The jersey chest stays a plain solid teal panel through the whole shot, and the single continuous camera move runs from the tight close-up to the wide shot with the same timing as the reference video.'
            ''
            'overall_soundscape:'
            'Faint arena room tone with a distant crowd murmur continuing through the whole video.'
            ''
            'non_diegetic_music:'
            'N/A'
        ),
        duration=5.875,
        refs=('persona', 'scene'),
        video_refs=(dict(asset='https://videomaker-30171.sz.gfp.tencent-cloud.com/aigc/studio/vk261207-samples-ref/V261204-122423-qiuduijixiangwu-shineilanqiuguanban.mp4', start=0.0, end=5.875, role="edit_source", keep_audio=False),),
    ),
}

# 重新生成时使用的素材参考图。
REGEN_IMAGES = {
    'persona': ('assets/persona/NP000960_ref_sheet.png', 'persona'),
    'scene': ('assets/scene/ARENA.png', 'scene'),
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
