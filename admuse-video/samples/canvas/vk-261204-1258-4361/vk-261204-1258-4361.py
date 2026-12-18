# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""🎑 「中秋怎么过」传送带循环转场广告 · 10.042s 720×1280 竖屏。单镜头画布。

可以使用已有素材渲染，也可以按画布提示词生成镜头。
"""
from videokit.model import Project, RenderPlan, Seconds, Shot, SubtitlePolicy

SHOT = Shot(id='S01', kind='broll', voice='silent', subs=False)

PROJECT = Project(
    title='vk-261204-1258-4361',
    shots=[SHOT],
    render=RenderPlan(width=720, height=1280, fps=24),
    subtitle=SubtitlePolicy(enabled=False),
)

# >>> regen (REGEN 指定按提示词生成的镜头)
REGEN = {'S01'}

GEN_SPECS = {
    'S01': dict(
        action=(
        '镜头：固定机位，禁止镜头移动/推拉/旋转，构图始终居中对称。'
        '运动：托盘以固定等间距从画面底部向顶部匀速移动，滚轴同步上滚；托盘出画顶部→新托盘从底部进入，循环；托盘间距恒定。'
        '节奏：每个托盘到画面正中→短暂停顿展示→继续上移。停顿时仅主体轻微动：'
        '  1 报纸女生眨眼/歪头，问号轻飘'
        '  2 手机里父母点头/挥手，其余静止'
        '  3 螃蟹玩偶随启停Q弹晃动、钳子轻摆，饮品气泡上升'
        '  4 猫咀嚼月饼、耳朵胡须轻动、尾巴轻摆'
        '非主体物品全程静止。'
        '文字：托盘到中心时，顶部金色标题像春联卷轴向下弹性展开并回弹，按4句文案依次刷新；「One Seventh」常驻。'
        '结尾：第4个托盘到中心后传送带减速至完全停止，猫与标题定住。'
        '质感：运动平滑，物品位置与物理逻辑自然，不穿帮、不漂浮、不变形。'
        '音频：金属滚轴机械运转音 + 中秋氛围卡点BGM，停顿与文字展开卡节拍。'
        '时长：建议12–16秒，每个托盘约3–4秒（含停顿）。'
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
