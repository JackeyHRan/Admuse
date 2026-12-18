# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""🎙️ TV新闻播报小广告 · 15.042s 1280×720 横屏。单镜头画布。

可以使用已有素材渲染，也可以按画布提示词生成镜头。
"""
from videokit.model import Project, RenderPlan, Seconds, Shot, SubtitlePolicy

SHOT = Shot(id='S01', kind='broll', voice='silent', subs=False)

PROJECT = Project(
    title='vk-261204-1304-0a72',
    shots=[SHOT],
    render=RenderPlan(width=1280, height=720, fps=24),
    subtitle=SubtitlePolicy(enabled=False),
)

# >>> regen (REGEN 指定按提示词生成的镜头)
REGEN = {'S01'}

GEN_SPECS = {
    'S01': dict(
        action=(
        '参考图对应：图1=S1 主播开场镜，图2=S2/S3 松鼠咬饼干镜，图3=S4 产品包装镜，图4=S5 客厅反打近景镜。'
        ''
        '一支16:9、约15秒的3D卡通渲染短片。整体圆润毛绒质感、柔和暖光。'
        '全片角色保持一致：卡通小熊主持人——浅黄色圆润身形、红鼻子、脸颊红晕、'
        '双耳各系红色蝴蝶结、红白主播服、手持话筒；松鼠弟弟——棕橙毛发、'
        '圆眼小脸、尖耳朵、大蓬尾、蓝色背带短裤配浅色内搭。'
        '画面是一台圆角、微微凸出的复古矩形电视机，屏幕带VCR录像质感（PLAY、SP、'
        '时间码）、扫描线），屏幕左上角是 TV 台标、左下有「要闻」红标、底部新闻条'
        '写着「某区域出现不明物体」。'
        ''
        'S1（0-3s，镜头固定）：小熊主持人持话筒、表情严肃地播报：'
        '「这里是 TV 的小熊主持人今日播报，近日，某区域出现巨型的不明物体，」'
        '它身后VCR小窗里是森林中由饼干砌成、蜿蜒起伏的城墙远景。'
        ''
        'S2（3-7s）：电视机外框保持不动，仅VCR小窗内部画面推近放大。一只松鼠游客'
        '被糖霜和黄油香味吸引，站在巨型饼干城墙上，扶着一块比自己大约10倍的饼干，'
        '只咬了一小口，露出惊喜表情。旁白：「这个神奇的不明建筑招来了大家的好奇」'
        ''
        'S3（7-10s）：镜头小幅横移，接二连三有更多小松鼠、小老鼠游客爬上饼干城墙，'
        '纷纷品尝，画面越来越热闹。旁白：「游客们发现这竟然是由一种可食用的物质组成」'
        ''
        'S4（10-12s，硬切）：VCR小窗内容切换为一款饼干礼盒的产品包装盒，封面使用'
        '饼干城墙元素；小熊主持人侧头看向产品。旁白：「目前商家受到启发已经研发了'
        '这样一款甜点···」'
        ''
        'S5（12-15s）：镜头反打到电视机外的夜晚温馨客厅，以电视视角拍沙发上松鼠弟弟'
        '的正脸，它捧着黄蓝配色的饼干盒，津津有味地吃饼干；镜头缓缓推近，最后定格在'
        '它手中饼干的特写。'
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
