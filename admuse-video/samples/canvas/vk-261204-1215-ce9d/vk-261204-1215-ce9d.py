# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""😄 手绘漫画风巴黎香水广告 · 7.042s 720×1280 竖屏。单镜头画布。

可以使用已有素材渲染，也可以按画布提示词生成镜头。
"""
from videokit.model import Project, RenderPlan, Seconds, Shot, SubtitlePolicy

SHOT = Shot(id='S01', kind='broll', voice='silent', subs=False)

PROJECT = Project(
    title='vk-261204-1215-ce9d',
    shots=[SHOT],
    render=RenderPlan(width=720, height=1280, fps=24),
    subtitle=SubtitlePolicy(enabled=False),
)

# >>> regen (REGEN 指定按提示词生成的镜头)
REGEN = {'S01'}

GEN_SPECS = {
    'S01': dict(
        action=(
        '7 秒竖屏 9:16 手绘漫画风巴黎香水广告，六个连续镜头，黑墨线稿、平涂柔彩、贯穿全片的粉色粉雾母题：'
        '阳光明亮的巴黎厨房全景，窗外可见埃菲尔铁塔，一位黑色挂脖及踝裙、黑色波波头、戴繁复黑颈饰的女性，'
        '端着深灰色烤盘，盘中立着{{商品}}，正把它送向打开的烤箱；镜头推近，她的手将烤盘推入烤箱架，'
        '暖橙色光晕泛起，随后关上炉门；接着她捧读一本黑色精装书《RICH LIFE / MIND SET》，'
        '一团粉色粉雾自她左肩后涌起、膨胀，她抬眼；转入微距——{{商品}}置于暖色木质台面、背后一张白纸，'
        '她的脸在画面上方睁大眼睛，浓密粉雾升腾充满画面，镜头缓推；切至空镜巴黎天际线，'
        '蓝天，地平线上是埃菲尔铁塔；最后一只巨大的{{商品}}悬浮于屋顶之上，女性坐在其黑色盖子上仰望，'
        '粉色颗粒上升，镜头拉远，最后 0.4 秒定格——参考视频决定全部时间点、构图、运镜、人物、服装、'
        '场景、光线、色调与剪辑节奏，瓶身严格遵循图 1（{{商品细节}}），画面中不得出现马赛克、灰色色块、'
        '像素化或模糊，音频仅保留环境底噪。'
    ),
        duration=7.042,
    ),
}

REGEN_BACKEND = 'h3'
REGEN_RESOLUTION = '720p'
REGEN_SECONDS = 7.042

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
