# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""🌍 地球oline旅行者手帐 · 15.042s 1280×720 横屏。单镜头画布。

可以使用已有素材渲染，也可以按画布提示词生成镜头。
"""
from videokit.model import Project, RenderPlan, Seconds, Shot, SubtitlePolicy

SHOT = Shot(id='S01', kind='broll', voice='silent', subs=False)

PROJECT = Project(
    title='vk-261204-1245-db3c',
    shots=[SHOT],
    render=RenderPlan(width=1280, height=720, fps=24),
    subtitle=SubtitlePolicy(enabled=False),
)

# >>> regen (REGEN 指定按提示词生成的镜头)
REGEN = {'S01'}

GEN_SPECS = {
    'S01': dict(
        action=(
        '一条连续运镜的旅行短片，依次穿越四个场景：格鲁吉亚雪山→泰国甲米→西西里→爪哇，每场景约3秒。'
        '每段内部：镜头缓慢推近并轻微横移，人物先从画面一侧轻盈跃入落地，随后环境完全展开；左上角当地特色装饰字先轻轻浮入并带呼吸感，人物落定后右侧手帐UI面板像翻开旅行手帐一样滑入展开，纸张轻微摆动。'
        '场景之间：人物从当前场景边缘跳出、下一瞬从下一个场景边缘落入，环境、左上角装饰字与UI面板随之无缝翻转替换，过渡在同一支镜头内自然完成（不要硬切黑场）。'
        '全程电影感运镜，布料头发随风微动，富士胶片质感，广角大景，人物跨场景始终同一张脸；画面干净，只有环境声。'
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
