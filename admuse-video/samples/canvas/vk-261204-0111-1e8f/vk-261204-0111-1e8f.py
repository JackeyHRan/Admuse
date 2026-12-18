# -*- coding: utf-8 -*-
# flake8: noqa
# pylint: disable=line-too-long
# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）

"""拆解复刻 c072「博物馆名画逃逸」→ 展厅叙事反转（原片驱动替换成片）

原片：assets/reference/source.mp4（10.07s，1280x720@30，无音轨）
成片：1920x1080@24，242 帧（10.083s），一条连续镜头，无人声、无配乐、无字幕
路由：S01 走 ref（原片驱动替换：人物 → NP000922，场景 → 深墨绿展厅与暗铜画框油画）
素材：assets/conformed/S01.mp4（h3 生成 11s → 按映射裁回原时长 → 归一 1080p@24）
"""
from videokit.model import AudioPlan, Project, RenderPlan, Shot, SubtitlePolicy

JOB = 'vk-261204-0111-1e8f'

# 交回记录：edit:S01 由 rea-remake-v3 ref 路由（ad-viral-replicate-v2）产出
#   assets/work/edit/S01/gen_v1.mp4（h3 ref2va，11s，1344x768@24）
#   → trim（edit/S01/map_align.json）→ 242 帧 10.083s
#   → execution.py conform → assets/conformed/S01.mp4（1920x1080@24，242 帧，静音）
PROJECT = Project(
    title='名画逃逸·展厅反转',
    shots=[
        Shot(action=('中景起，深墨绿展厅墙上一幅暗铜画框油画（画中年轻人坐姿、双手空着），镜头缓推；2 秒画中人活动、画布鼓起，3–4 秒画布撕开、人跨出画框；5 秒下摇跟随落地，他在石灰石地面上前爬起身；7.5 秒起朝镜头走来并从右侧擦过；9.4 秒后镜头落定在破洞画框与围观的观众'), 
            id='S01',
            
            voice='silent',
            subs=False,
        ),
    ],
    # 原片无音轨、无台词、无配乐：成片不加声音，只留画面
    subtitle=SubtitlePolicy(enabled=False),
    audio=AudioPlan(keep_source_audio=False),
    render=RenderPlan(width=1920, height=1080, fps=24),
)

# >>> regen (在 REGEN 中指定要重新生成的镜头)
# 重新生成使用镜头定义中的 cuts 提示词。
REGEN = set()   # 例：REGEN = {"S01"}; 空 = 整片沿用 assets 里已生成的成片，不重抽

GEN_SPECS = {
    'S01': dict(
        action=(
            'The target video is a photoreal museum scene in a restrained natural palette of deep forest green, warm limestone beige and dusty blue paint, shot on a 35mm lens at eye level with soft top light from gallery spots, a gentle falloff on the plaster and a warm sheen on the floor.'
            "[Shot 1] The take begins on the gallery room and its painting from the reference picture in the same framing as the reference video: the green wall fills the frame, the dark-bronze frame sits slightly left of centre with its portrait of the lean young East Asian man from the reference picture seated in three-quarter view, his hands folded in his lap, dusty blue drapery behind his shoulders. The camera pushes in with small amplitude at slow speed. For the first two seconds the painted figure holds completely still. At about two seconds his head in the portrait turns toward the room and one hand lifts from his lap, the painted surface rippling as he moves. At about three seconds the canvas behind him bulges and bursts into a jagged tear, curling linen fibres around the opening, and he leans forward over the lower edge of the frame. At about four and a half seconds his shoulders and then his whole body pass through the tear; the same young man as the lean young East Asian man from the reference picture is now a real body in the room, his black jacket and trousers catching the gallery light, his own hands reaching for the frame's lower edge. The camera tilts down with large amplitude at slow speed and follows him as he lowers himself onto the limestone floor at about five seconds, knees then palms touching the stone. From about six seconds he pushes up off the floor with one hand and comes to standing, brushing past the lower frame edge, the torn canvas flapping loosely behind him. From about seven and a half seconds he walks steadily toward the lens, filling more of the frame, his eyes on the camera, while black velvet rope and brass stanchions slide past at the lower edge. At about nine seconds his shoulder and cheek pass the right side of the lens in a soft blur and he clears the frame. The camera settles back into a wide view at about nine and a half seconds: the green wall with the dark-bronze frame now hanging empty around a ragged black hole, torn canvas edges catching the light, and a dozen anonymous visitors in plain winter clothes standing behind the velvet rope with their backs and profiles to the camera, faces small and unreadable, looking up at the ruined painting. The take ends on that wide view."
            ''
            'overall_soundscape:'
            'Quiet gallery room tone with a faint air hum, a soft linen rip as the canvas tears, and the scuff of shoes on limestone while the man crosses the floor.'
            ''
            'non_diegetic_music:'
            'N/A'
        ),
        duration=10.067,
        refs=('persona',),
        video_refs=(dict(asset='https://videomaker-30171.sz.gfp.tencent-cloud.com/aigc/studio/vk261207-samples-ref/V261204-014833-minghuataoyi-zhantingfanzhuan.mp4', start=0.0, end=10.084, role="edit_source", keep_audio=False),),
    ),
}

# 重新生成时使用的素材参考图。
REGEN_IMAGES = {
    'persona': ('assets/work/escapee_ref_sheet.png', 'persona'),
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
