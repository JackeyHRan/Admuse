# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""🖥️ 大屏模特商品交互 · 4.042s 720×1280 竖屏。单镜头画布。

可以使用已有素材渲染，也可以按画布提示词生成镜头。
"""
from videokit.model import Project, RenderPlan, Seconds, Shot, SubtitlePolicy

SHOT = Shot(id='S01', kind='broll', voice='silent', subs=False)

PROJECT = Project(
    title='vk-261204-1215-069d',
    shots=[SHOT],
    render=RenderPlan(width=720, height=1280, fps=24),
    subtitle=SubtitlePolicy(enabled=False),
)

# >>> regen (REGEN 指定按提示词生成的镜头)
REGEN = {'S01'}

GEN_SPECS = {
    'S01': dict(
        action=(
        '图片：竖版 9:16 构图，真实手机街头随手拍摄影质感，自然中性色调，白天多云柔和光线。正面平视机位，镜头与建筑立面完全垂直，画面中所有垂直线条（建筑立柱、门窗边缘、屏幕边框）与画面左右边缘平行，所有水平线条与画面上下边缘平行，构图端正无倾斜无透视变形。画面主体是临街古典石砌建筑正立面上安装的一块超大型平整矩形 LED 广告屏，屏幕占据画面中央大部分，屏幕为纯白背景，屏中是一位年轻亚洲女模特的巨幅美妆广告画面：深棕色自然长卷发，精致淡妆，健康真实肤质与毛孔细节，面带温柔微笑，身穿金色亮片细肩带礼服，右手优雅地举起一瓶粉色香水瓶靠近肩侧，香水瓶外观必须与参考图完全一致：粉色渐变玻璃方形瓶身、粉色水晶切割多面体瓶盖、金色金属瓶环、瓶身正面金色衬线字体大写商标字样，瓶身文字清晰正向可读无扭曲无拼写错误。屏幕边框水平垂直、四角为直角，屏幕下方是临街商铺橱窗、黑色路灯与招牌，街道上有零星真实行人走动背影，前景是人行道石板路面。纪实街拍，轻微手持自然感，无广角畸变，画面干净。'
        'Negative（在原基础上追加）\u200b'
        '弧形屏幕，曲面转角，三角形楼体，楔形建筑，倾斜构图，透视变形，仰视畸变，鱼眼效果，楼体歪斜，桶形畸变，卡通，插画，CG感，塑料感，过曝，扭曲文字，拼写错误，多余手指，畸形手部'
        '视频：'
        '固定机位，镜头一动不动，真实街拍质感，实时速度 1 倍速播放，无任何慢动作和升格。时间轴：第 0 到 0.6 秒，大屏中的亚洲女模特手腕一抖，把粉色香水瓶快速抛出，出手动作干脆利落；第 0.6 到 1.5 秒，香水瓶以正常重力速度飞越屏幕黑色边框，划出一道自然的抛物线进入真实的街道上空，飞行速度快、带轻微运动模糊；第 1.5 到 2.5 秒，模特五指张开、掌心向前摊空并挥手微笑；第 2.5 到 4 秒，前景一只手从画面底部快速伸入，稳稳接住这瓶粉色香水并握在画面中央正对镜头。全程 4 秒，一镜到底，街道行人正常走动，自然光。'
        'Negative（追加这几条）\u200b'
        '慢动作，慢放，升格，时间拉伸，子弹时间，英雄镜头，定格，动作拖沓，镜头推拉摇移，变焦，转场特效，瓶子静止悬空，手部畸形，六指，瓶身文字扭曲'
    ),
        duration=4.042,
    ),
}

REGEN_BACKEND = 'h3'
REGEN_RESOLUTION = '720p'
REGEN_SECONDS = 4.042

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
