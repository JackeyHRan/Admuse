# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""🥔 超逼真的电影级3D商业广告 · 15.042s 1280×720 横屏。单镜头画布。

可以使用已有素材渲染，也可以按画布提示词生成镜头。
"""
from videokit.model import Project, RenderPlan, Seconds, Shot, SubtitlePolicy

SHOT = Shot(id='S01', kind='broll', voice='silent', subs=False)

PROJECT = Project(
    title='vk-261204-1253-9bdd',
    shots=[SHOT],
    render=RenderPlan(width=1280, height=720, fps=24),
    subtitle=SubtitlePolicy(enabled=False),
)

# >>> regen (REGEN 指定按提示词生成的镜头)
REGEN = {'S01'}

GEN_SPECS = {
    'S01': dict(
        action='超逼真的电影级3D商业广告，15秒，超精细食品广告，动态变速，微距摄影，戏剧化的影棚灯光，超快转场，运动模糊，浅景深，逼真的物理效果，清晰的纹理，高端广告品质，16:9。场景：一个新鲜完整的土豆在现代厨房台面上方以惊人的速度旋转。一把锋利的厨刀静止不动，随着旋转的土豆，皮瞬间被削去，化作优雅的螺旋丝带飞散。完美削皮的土豆在空中垂直定格，然后毫不费力地切成数十片超薄、厚度均匀的薯片，短暂地悬浮在空中。薯片一片片滑入沸腾的热油中，激起壮观的油花和闪闪发光的金黄色气泡。几秒钟之内，薯片变得金黄酥脆。它们以慢动作从油中爆裂而出，落在质朴的木桌上，周围弥漫着浓郁的调味料。一台自动化包装机迅速将一袋光滑亮泽的Crunch Valley薯片装入包装袋，注入氮气保鲜，然后热封。包装袋采用醒目的红色，白色字体搭配金色点缀，印有醒目的现代Crunch Valley标志，尽显高端品牌形象、逼真的印刷细节和奢华的商业设计。最终的特写镜头：完美密封的Crunch Valley薯片袋摆放在桌子中央，镜头快速推进，穿过漂浮的调味颗粒，在温暖的电影灯光下，呈现出超逼真的反射效果、清晰锐利的焦点、高端食品广告的美学理念，最后定格画面，带来极致的视觉冲击。',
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
