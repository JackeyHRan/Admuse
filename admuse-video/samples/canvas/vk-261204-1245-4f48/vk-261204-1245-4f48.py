# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""💨 线稿变实物 · 15.042s 720×1280 竖屏。单镜头画布。

可以使用已有素材渲染，也可以按画布提示词生成镜头。
"""
from videokit.model import Project, RenderPlan, Seconds, Shot, SubtitlePolicy

SHOT = Shot(id='S01', kind='broll', voice='silent', subs=False)

PROJECT = Project(
    title='vk-261204-1245-4f48',
    shots=[SHOT],
    render=RenderPlan(width=720, height=1280, fps=24),
    subtitle=SubtitlePolicy(enabled=False),
)

# >>> regen (REGEN 指定按提示词生成的镜头)
REGEN = {'S01'}

GEN_SPECS = {
    'S01': dict(
        action=(
        '一支创意产品广告短片，竖屏 9:16，固定机位带轻微手持呼吸感，实拍质感：'
        '一面粗糙的灰色混凝土墙，右上角斜射阳光投下硬朗窗影，自然光。'
        ''
        '0-4秒：墙面用白色粉笔画出【商品】的极简轮廓线稿，仅描边无填充，'
        '带手绘粗糙颗粒感，画面几乎静止。'
        ''
        '4-10秒：一只手从画面右侧入画，手持【主色】喷漆罐对线稿喷涂，'
        '【主色】液态颜料从底部向上涌入填满轮廓内部，颜料逐渐变成'
        '【主材质，如：透明绿玻璃】的真实质感，出现反光与高光，'
        '粉笔线稿边缘被真实质感吸收替代。'
        ''
        '10-13秒：【副部件，如：瓶盖】从透明线稿'
        '凝结成【副材质，如：磨砂白塑料】，雾气缓缓消散。'
        ''
        '13-16秒：手撤出画面，定格为真实产品摄影——完整的【商品】立体呈现在'
        '混凝土墙上，材质反光细腻，自然光影，商业广告级画质，微微推近收尾。'
    ),
        duration=15.0,
    ),
}

REGEN_BACKEND = 'h3'
REGEN_RESOLUTION = '720p'
REGEN_SECONDS = 15.0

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
