# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""🫙 爱丽丝梦游仙境大小特效 · 15.042s 1280×720 横屏。单镜头画布。

可以使用已有素材渲染，也可以按画布提示词生成镜头。
"""
from videokit.model import Project, RenderPlan, Seconds, Shot, SubtitlePolicy

SHOT = Shot(id='S01', kind='broll', voice='silent', subs=False)

PROJECT = Project(
    title='vk-261204-1202-b4e6',
    shots=[SHOT],
    render=RenderPlan(width=1280, height=720, fps=24),
    subtitle=SubtitlePolicy(enabled=False),
)

# >>> regen (REGEN 指定按提示词生成的镜头)
REGEN = {'S01'}

GEN_SPECS = {
    'S01': dict(
        action=(
        '15秒 — 爱丽丝梦游仙境风格的大小反差特效短片。'
        '0-4秒：粉色系梦幻房间，奶油色墙板、百叶窗、棋盘格地板、水晶吊灯，一位穿灰紫色开衫、白色短裤与运动鞋的长发女孩推开房门走进来，表情好奇。'
        '4-9秒：镜头揭示她面前是一个比人高数倍的巨大银色饮料罐，罐身印着「pick」字样，贴着一张写着「drink me」的黄色便签，周围散落着数枚比人还大的蜜桃。女孩走到罐子跟前，攀上罐口边缘。'
        '9-12秒：特写罐顶打开的拉环开口，像一个大洞，女孩俯身探向洞口，视角仿佛要被吸入。'
        '12-15秒：场景切换到户外奇幻世界，女孩头朝下倒栽进画面，背景是阳光洒满的花环拱门与开满白花的草地，疯帽匠与白兔围坐在茶桌旁，仿佛坠入爱丽丝的疯狂茶会。'
        '风格：暖粉色童话质感、超现实比例、爱丽丝梦游仙境式大小反差与场景穿越。色调柔和明亮。'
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
