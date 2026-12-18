# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""🎮 街机接物游戏拼贴手作风 · 15.042s 720×1280 竖屏。单镜头画布。

可以使用已有素材渲染，也可以按画布提示词生成镜头。
"""
from videokit.model import Project, RenderPlan, Seconds, Shot, SubtitlePolicy

SHOT = Shot(id='S01', kind='broll', voice='silent', subs=False)

PROJECT = Project(
    title='vk-261204-1232-2fa5',
    shots=[SHOT],
    render=RenderPlan(width=720, height=1280, fps=24),
    subtitle=SubtitlePolicy(enabled=False),
)

# >>> regen (REGEN 指定按提示词生成的镜头)
REGEN = {'S01'}

GEN_SPECS = {
    'S01': dict(
        action=(
        '竖版（9:16）拼贴手作风动画，浅青蓝天空 + 蓬松白云铺底，云层缓慢横向漂移。'
        '【顶部固定文字｜全程不动】'
        '画面顶部正中央显示两行粉像素风文字：'
        '第一行 "JOY BUY"  小号、像素风、粉色'
        '第二行 "双十一·欢乐购"  大号、复古衬线 + 描边、亮粉'
        '文字始终固定在顶部，不随镜头或商品动。'
        '【核心机制｜街机接物游戏】'
        '画面中下部的粉色塑料购物篮（篮柄红色）像街机游戏的"接盘 paddle"，'
        '随时间沿水平方向左右平滑滑动，追踪即将落下的商品位置；'
        '商品从画面上方、且分散在不同的横向位置（左侧 / 中间 / 右侧）落下，'
        '篮主动滑到对应商品正下方"接住"它——形成 paddle 街机接金币的紧张感与节奏感。'
        '商品入篮瞬间有轻微的弹跳/缩放反馈，像游戏得分。'
        '【商品与画风】'
        '商品以客户提供的参考图为外观，复古剪贴画质感，边缘带白色不规则描边'
        '（像从杂志剪下来贴上去），逐个从天空落下落入篮中并堆叠。'
        '整体色调：柔和马卡龙（粉、薄荷、奶黄），叠轻微颗粒纹理，'
        '像 80s 清爽的微复古的电商海报 + 杂志拼贴的混合体。'
        '构图主体始终是篮与商品，背景云朵缓慢漂移做底层动态。'
        '不固化具体商品品牌文字与屏幕字样。'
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
