# flake8: noqa
# pylint: disable=line-too-long
# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）

"""拆解复刻 c081：定格动画式「贴地爬进来 → 衣服自己把她穿好 → 站直 → 扑倒滑走」。

整片只有一个执行单元 S01，走 1:1 复刻（原片驱动替换，人物换成 NP000214、场景换成极简玄关走廊、
服装换成驼色长大衣+白T+浅灰阔腿裤+黑帆布包），交回结果已归一为 1080x1920@24fps、169 帧。
原片没有音轨，成片同样无人声、无配乐、无音效，不留编辑结果的音轨。
"""

from videokit.model import AudioPlan, Project, RenderPlan, Shot, SubtitlePolicy

A = 'assets'

SHOTS = [
    Shot(action=('固定机位的超广角鱼眼空过道：前景地板平摊着驼色长大衣（袖子向两侧摊开、像有人平躺）、白T盖在胸口、黑帆布包放在右侧；女孩从走廊远端贴地滑行接近（逐帧跳变），伏到衣服上，大衣在她身上立起穿好，她站直面对镜头、包挎在肩，随后向前扑倒贴地滑走，画面回到空镜。'), id='S01', subs=False),
]

PROJECT = Project(
    title='c081-puppet-dressing',
    shots=SHOTS,
    audio=AudioPlan(keep_source_audio=False),
    render=RenderPlan(width=1080, height=1920, fps=24),
    subtitle=SubtitlePolicy(enabled=False),
)

# >>> regen (在 REGEN 中指定要重新生成的镜头)
# 重新生成使用镜头定义中的 cuts 提示词。
REGEN = set()   # 例：REGEN = {"S01"}; 空 = 整片沿用 assets 里已生成的成片，不重抽

GEN_SPECS = {
    'S01': dict(
        action=(
            'Photorealistic vertical 9:16 footage shot on an ultra-wide fisheye lens from a support set just above the floor, looking straight down a narrow apartment hallway; the ceiling curves across the top of the frame, the oak floor fills the lower half, soft neutral daylight comes from the frosted glass at the far end and a warm soft fill light from the upper right brightens the foreground floor. Natural low-contrast colour, real skin and wool texture, sharp focus from the foreground to the far door.'
            ''
            '[Shot 1] A single fixed camera, one continuous take at normal speed. In the foreground the camel wool coat of the camel wool wrap coat lies completely open and flat on the oak floor, hem toward the camera, both sleeves spread out to the sides so the coat reads as the outline of a person lying face up; a plain white crew-neck t-shirt lies flat across the chest area of the coat, and a small black canvas shoulder bag stands on the floor to the right of the coat, its strap looped above it. Around 00:00.5 the woman of the young East Asian woman taken from the reference picture, barefoot, in a light-grey ribbed tank top and pale beige lounge shorts, appears at the far end of the hallway and travels toward the camera while lying flat against the floor, in stepped stop-motion poses: both arms stretched forward and legs trailing, then a low kneeling push-up on the fingertips, then one hip rolled to the side with an arm reaching along the floor, then a flat sideways stretch, each pose held for a fraction of a second while her body advances a large step along the hallway. From 00:03.3 she reaches the flat coat and kneels over it, her hair falling forward over the collar, then presses her torso down into the open coat. From 00:04.3 the camel coat lifts off the floor and closes around her: the sleeves fill with her arms, the white t-shirt settles onto her chest, light grey wide-leg trousers appear over her legs, black leather ankle boots close over her feet and the black canvas bag rises so its strap sits on her right shoulder while her right hand holds the strap at chest height. From 00:04.9 she stands upright and close to the lens, facing the camera square on, both feet on the rug, chin slightly tipped down, calm neutral expression, and holds that stance with small stepped micro-movements of shoulders and hands. From 00:06.0 she tips forward and dives away down the hallway, her body flattening onto the floor as it slides away from the lens in the same stepped rhythm, shrinking past the runner rug until she disappears out of sight at the left of the far doorway. The final frames hold the empty hallway with the bare oak floor and the cream rug, the console table, the shoe bench and the palm by the frosted door exactly as in the opening.'
            ''
            'The hallway walls, floor, rug and furniture stay identical in every frame, the camera holds perfectly still, and the coat, t-shirt, trousers and bag keep the same camel, white, light grey and black colours when worn as when lying on the floor.'
            ''
            'overall_soundscape:'
            'Quiet indoor room tone of the empty hallway, a soft fabric rustle as the coat drapes and lifts, light barefoot and sock scuffs on the wooden floor, the muffled slide of clothing across the floorboards.'
            ''
            'non_diegetic_music:'
            'N/A'
        ),
        duration=7.042,
        refs=('scene',),
        video_refs=(dict(asset='https://videomaker-30171.sz.gfp.tencent-cloud.com/aigc/studio/vk261207-samples-ref/V261204-022627-c081-puppet-dressing.mp4', start=0.0, end=7.042, role="edit_source", keep_audio=False),),
    ),
}

# 重新生成时使用的素材参考图。
REGEN_IMAGES = {
    'scene': ('assets/scene/PLATE.png', 'scene'),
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
