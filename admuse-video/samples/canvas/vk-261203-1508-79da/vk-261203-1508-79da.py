# flake8: noqa
# pylint: disable=line-too-long
# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）

"""黑色乳胶风（c06）· 冷色棚环绕材质特写。

唯一镜头 S01 走 1:1 复刻路由（原片驱动替换）：原片提供一镜到底的环绕运镜、
时长与几乎静止的表演，人物换成本单东亚女模（人设 NP000106）、背景换成
深靛蓝到电青的渐变棚。全片无台词、无配乐，成片静默。
"""

from videokit.model import AudioPlan, Project, RenderPlan, Shot, SubtitlePolicy

A = 'assets'
FPS = 24
CONFORMED = {'S01': 121}

PROJECT = Project(
    title='黑色乳胶风 冷色棚环绕',
    shots=[
        # 整片唯一镜头：原片驱动的替换结果，121 帧（5.042 秒），静默
        Shot(action=('胸上近景：东亚女模特穿高光黑乳胶高领连体衣与乳胶头套、戴窄条镜面银墨镜，站在深靛蓝到电青的渐变棚背景前，几乎静止；镜头从她右前侧缓慢环绕到脑后。'), 
            id='S01',
            kind='broll',
            voice='silent',
            
            subs=False,
        ),
    ],
    audio=AudioPlan(keep_source_audio=False),
    subtitle=SubtitlePolicy(enabled=False),
    render=RenderPlan(width=1920, height=1080, fps=24),
)

# >>> regen (在 REGEN 中指定要重新生成的镜头)
# 重新生成使用镜头定义中的 cuts 提示词。
REGEN = set()   # 例：REGEN = {"S01"}; 空 = 整片沿用 assets 里已生成的成片，不重抽

GEN_SPECS = {
    'S01': dict(
        action=(
            'A photorealistic high-saturation fashion material close-up, shot on a 35mm lens with a soft frontal studio key light coming from slightly right of frame and deep shadow on the left side of her face; the palette is mirror-gloss black latex against a cool indigo-to-cyan gradient wall, with crisp white specular highlights and a slight 24 fps digital texture.'
            '[Shot 1] The frame holds a chest-up close shot of the adult East Asian woman model, her head filling about 45 percent of the frame height with roughly a quarter of the frame left clear above her hair. She stands still and faces three-quarters to the right of frame, her mouth closed, her expression calm and unsmiling, looking past the camera. She wears her styling: the black latex bodysuit hugs her neck and shoulders with a long bright highlight running down the collar and across the right shoulder, and the latex hood lies tight over her scalp so only the front oval of her face is left uncovered. The single-band silver visor sits low across her eyes and mirrors a soft gradient of cyan light with one small warm glint. Behind her is the studio backdrop, an empty seamless wall that is deep indigo-navy above and glows electric cyan low behind her shoulders, the corners sinking into dark navy, with her shoulders casting a soft darker halo onto it. Starting immediately at 0.00 seconds, the camera arcs smoothly around her, trucking to the left with large amplitude at slow speed: it begins on her front-right three-quarter view where the visor and the right side of her jaw catch the key light, travels past a straight side view around 00:02.500 where the collar highlight stretches into a long vertical stripe down her neck, and keeps going until, by about 00:04.500, it has reached directly behind her head, where the curved back of the latex hood fills the frame as a dark glossy dome edged by the cyan glow, with her neck and shoulder line rising as a clean silhouette. Her head angle only shifts a few degrees in response to the orbit, her shoulders stay square and her chin stays level, so the latex highlight slides continuously along her neck and shoulder throughout the move. The camera eases to a stop on that rear view at the end of the clip. The latex, the visor and the wall are all plain and unmarked, showing only their material and their light.'
            'overall_soundscape:'
            'A quiet studio room tone with a faint air movement; her breathing is soft and steady and she says nothing.'
            'non_diegetic_music:'
            'N/A'
        ),
        duration=5.042,
        refs=('persona', 'scene'),
        video_refs=(dict(asset='https://videomaker-30171.sz.gfp.tencent-cloud.com/aigc/studio/vk261207-samples-ref/V261203-152743-heiserujiaofeng-lengsepenghuanrao.mp4', start=0.0, end=5.042, role="edit_source", keep_audio=False),),
    ),
}

# 重新生成时使用的素材参考图。
REGEN_IMAGES = {
    'persona': ('assets/persona/NP000106_ref.png', 'persona'),
    'scene': ('assets/scene/studio_cyan.png', 'scene'),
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
