# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""🎨 印象派艺术广告 · 10.042s 720×1280 竖屏。单镜头画布。

可以使用已有素材渲染，也可以按画布提示词生成镜头。
"""
from videokit.model import Project, RenderPlan, Seconds, Shot, SubtitlePolicy

SHOT = Shot(id='S01', kind='broll', voice='silent', subs=False)

PROJECT = Project(
    title='vk-261204-1241-2f65',
    shots=[SHOT],
    render=RenderPlan(width=720, height=1280, fps=24),
    subtitle=SubtitlePolicy(enabled=False),
)

# >>> regen (REGEN 指定按提示词生成的镜头)
REGEN = {'S01'}

GEN_SPECS = {
    'S01': dict(
        action=(
        '[图片]一支【品牌】产品的印象派艺术广告，竖屏 9:16：'
        '【产品】以莫奈风格被置于莫奈风格的梦幻花园中，紫色鸢尾与玫瑰环绕，'
        '厚涂油画笔触在画面中流动变形，柔和的漫射光与金色光斑在【材质】表面游走，'
        '镜头缓缓推进、莫奈风格的产品变成真实的产品、环绕、拉远，最后定格为唯美产品照，'
        '色彩以【主色调】为主，梦幻、优雅、诗意，纯音乐氛围，商业广告级画质'
    ),
        duration=10.042,
    ),
}

REGEN_BACKEND = 'h3'
REGEN_RESOLUTION = '720p'
REGEN_SECONDS = 10.042

if REGEN:
    from videokit.model import GenPlan as _GenPlan
    from videokit.model import Seconds as _Seconds
    PROJECT.gen = _GenPlan(backend=REGEN_BACKEND, resolution=REGEN_RESOLUTION,
                           duration_default=_Seconds(REGEN_SECONDS))
    _shots = []
    for _s in PROJECT.shots:
        if _s.id in REGEN:
            _sp = GEN_SPECS.get(_s.id, {})
            if _sp.get('action'):
                _s.action = _sp['action']
            if _sp.get('duration'):
                _s.duration = _Seconds(_sp['duration'])
            _s.source = None
        _shots.append(_s)
    PROJECT.shots = tuple(_shots)
# <<< regen
