# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""🛍️ 双十一猫猫购物袋奇幻空间 · 15.042s 1280×720 横屏。单镜头画布。

可以使用已有素材渲染，也可以按画布提示词生成镜头。
"""
from videokit.model import Project, RenderPlan, Seconds, Shot, SubtitlePolicy

SHOT = Shot(id='S01', kind='broll', voice='silent', subs=False)

PROJECT = Project(
    title='vk-261204-1208-2b98',
    shots=[SHOT],
    render=RenderPlan(width=1280, height=720, fps=24),
    subtitle=SubtitlePolicy(enabled=False),
)

# >>> regen (REGEN 指定按提示词生成的镜头)
REGEN = {'S01'}

GEN_SPECS = {
    'S01': dict(
        action=(
        '15秒 — 双十一猫咪购物袋奇幻空间广告。'
        '0-3秒：纯净浅灰摄影棚背景，一只巨大的橙红色猫咪造型购物袋立在画面中央，猫脸有大眼睛与粉色耳朵，袋身印着「11.11」字样，红色提手。'
        '3-8秒：一位穿橙色棒球外套、黑色百褶短裙、白袜的女孩俯身探入购物袋袋口，身体逐渐没入袋中，动作俏皮。'
        '8-15秒：场景穿越到粉色系梦幻梳妆台空间——拱形化妆镜、桌面摆满香水瓶、护肤瓶罐、眼影盘与成排化妆刷，女孩的脸从镜子里探出，表情惊喜。'
        '色调：橙 + 粉 + 白，明快甜美。风格：电商大促奇幻广告，空间转换有想象力。'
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
