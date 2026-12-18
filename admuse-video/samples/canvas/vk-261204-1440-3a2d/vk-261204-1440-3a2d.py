# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render code/*/index.html -o assets/code/*.mp4 逐页渲底片 → ④ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""深夜电台现场 · 音乐活动预告快拍（1080×1920）

一条 10 秒、无人开口的海报快拍：黑场起手 → 酸性绿黄底块带 -30° 斜边从左下扫满全屏 →
中央海报卡片从 0.6 倍弹到满尺寸（黑白人物肖像 + 斜排两行人名 + 日期/时间/城市）→
定格约七秒 → 按钮先淡出 → 三条同向黑斜带扫成黑场。

整屏由代码页 C01 渲染，镜头 S01 使用该页面视频；不加配乐与音效。
"""

# 页面读取生成的人物肖像。
from videokit.model import (Project, Shot, AudioPlan, RenderPlan, SubtitlePolicy, ImageSpec)

# 页面路径 → 画布对象：跑完 vk collect 后由 samples/tools/prepare_sample.py 落盘
PAGE_MEDIA = {
    'code/C01/img/portrait.png': 'PORTRAIT',
}

IMAGES = [
    ImageSpec(name='PORTRAIT', kind='persona', size='896x1184',
              prompt=('音乐演出海报用的人物肖像：25 岁上下的东亚男性音乐人，短寸深色头发，清瘦，神情冷静直视镜头，'
                      '穿黑色圆领上衣，肩部以上到胸口构图，纯净深灰背景，一侧硬光打亮半张脸，其余落入阴影，'
                      '真实皮肤质感，画面里没有文字、没有 logo、没有水印。'),
              note='页面会将肖像转成黑白并斜切，素材只需包含人像与深色背景'),
]

PROJECT = Project(
    title='深夜电台现场·音乐活动预告快拍',
    shots=[
        Shot(
            id='S01',
            source='code/C01.mp4',
            voice='silent',
            subs=False,
            action='整屏代码版式：纯黑起手，酸性绿黄底块带 -30° 斜边从左下扫满全屏；中央海报卡片从约 0.6 倍'
                   '缓出放大到满尺寸、透明度升到 1，卡内上半是黑白人物肖像，一条同角度黄带压过照片下半，'
                   '带上斜排「陆鸣 / LU MING」，卡片下半三行黑字「9月12日」「19:30 – 22:30」「杭州 · 运河码头」，'
                   '卡片下方一枚黑色胶囊按钮「立即抢票」；1.9 秒后整版定格到 8.92 秒，按钮两帧淡出，'
                   '8.95 秒起三条平行 -30° 黑斜带依次压过，9.72 秒全黑收尾。',
        ),
    ],
    images=IMAGES,
    subtitle=SubtitlePolicy(enabled=False),
    audio=AudioPlan(),
    render=RenderPlan(width=1080, height=1920, fps=24),
)
