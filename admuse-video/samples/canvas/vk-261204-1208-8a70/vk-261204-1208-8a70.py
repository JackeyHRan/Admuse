# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""📷 相机快速 zoom in 城市漫游 · 15.042s 720×1280 竖屏。单镜头画布。

可以使用已有素材渲染，也可以按画布提示词生成镜头。
"""
from videokit.model import Project, RenderPlan, Seconds, Shot, SubtitlePolicy

SHOT = Shot(id='S01', kind='broll', voice='silent', subs=False)

PROJECT = Project(
    title='vk-261204-1208-8a70',
    shots=[SHOT],
    render=RenderPlan(width=720, height=1280, fps=24),
    subtitle=SubtitlePolicy(enabled=False),
)

# >>> regen (REGEN 指定按提示词生成的镜头)
REGEN = {'S01'}

GEN_SPECS = {
    'S01': dict(
        action=(
        '15秒 竖屏 — 手持折叠屏手机相机快速 zoom in 转场城市漫游短片。'
        '0-3秒：年轻女性面部近景特写，自然光，背景虚化的城市绿化，她微笑直视镜头。'
        '3-6秒：一个干脆利落的快速 zoom in / 拉镜转场，画面切入一双手横向握持折叠屏手机，屏幕显示相机拍摄界面，取景框内是中式牌楼与远处摩天大楼同框的城市街景，界面可见人像/拍照模式图标。'
        '6-12秒：镜头从取景框平滑漫游出去，展现完整街道——石桥栏杆、行道树、现代玻璃幕墙建筑与古建交错，天气晴朗。'
        '12-15秒：场景收尾于一家临街店铺橱窗前，一位白发老人牵着柴犬走过，橱窗内陈列手袋与成衣，画面定格为温暖的生活化产品收尾。'
        '运镜：快速 zoom in 转场 + 平滑城市漫游 + 缓慢收尾。色调自然通透，真实城市质感。'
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
