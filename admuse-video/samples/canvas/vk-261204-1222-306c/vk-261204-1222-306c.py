# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""📦 POV视角双十一开箱时刻 · 10.042s 720×1280 竖屏。单镜头画布。

可以使用已有素材渲染，也可以按画布提示词生成镜头。
"""
from videokit.model import Project, RenderPlan, Seconds, Shot, SubtitlePolicy

SHOT = Shot(id='S01', kind='broll', voice='silent', subs=False)

PROJECT = Project(
    title='vk-261204-1222-306c',
    shots=[SHOT],
    render=RenderPlan(width=720, height=1280, fps=24),
    subtitle=SubtitlePolicy(enabled=False),
)

# >>> regen (REGEN 指定按提示词生成的镜头)
REGEN = {'S01'}

GEN_SPECS = {
    'S01': dict(
        action=(
        '一、大标题'
        ''
        '将画面中的大标题为：'
        ''
        '11.11 开箱时刻'
        ''
        '画面中不显示外围引号或括号。'
        ''
        '严格匹配已确认效果图中的标题样式：采用优雅、粗壮、醒目且具有视觉冲击力的现代展示字体，搭配温暖的玫瑰金色点缀。标题以轻微淡入配合小幅缩放的方式入场，位于画面下方三分之一区域，不遮挡美女的面部或 MUSE 面霜罐。'
        ''
        '任何位置都不得出现“1001种”“1001种心动生活”，或任何“1001”的变体。'
        ''
        '二、红色标签小字'
        ''
        '将红色标签内的小字准确替换为：'
        ''
        '双十一狂欢购'
        ''
        '红色标签的形状、尺寸和位置全部保持不变，仅更新文字内容。文字呈现与已确认的效果图一致。'
        ''
        '三、开箱视角与构图'
        ''
        '其余画面保持原视频不变：'
        ''
        '采用沉浸式第一人称 POV，从快递纸箱内部向上拍摄。全程保持倾斜的箱内仰拍，前景可见瓦楞纸箱内壁，营造身处箱内、向上观看开箱过程的空间感与纵深感。'
        ''
        '一位年轻美女从上方探头向箱内看，露出开心、惊喜的表情，眼睛明亮，笑容灿烂自然。'
        ''
        '四、商品拿取与展示'
        ''
        '美女从纸箱中拿出 MUSE 保湿面霜，随后将面霜稳稳地展示在镜头前。'
        ''
        '商品正面标签完整朝向镜头，文字清楚可读。她轻微转动面霜罐进行展示，同时确保正面标签清晰、醒目。展示时保持稳定，让观众看清商品，人物露出满意的笑容。'
        ''
        '五、光影与镜头质感'
        ''
        '保留柔和、温暖的漫射美妆光线与电影感浅景深。镜头运动流畅，带有轻微手持感和动态活力，全程维持倾斜构图。'
        ''
        '六、画幅与声音限制'
        ''
        '采用 9:16 竖屏构图。'
        ''
        '无水印；除指定的大标题 “11.11 开箱时刻” 和红色标签小字 “双十一狂欢购” 外，不添加其他字幕；不添加额外标志。'
        ''
        '无台词，无配乐。'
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
