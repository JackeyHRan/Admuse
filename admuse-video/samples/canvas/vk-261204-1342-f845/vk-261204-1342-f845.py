# flake8: noqa
# pylint: disable=line-too-long
# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render code/*/index.html -o assets/code/*.mp4 逐页渲底片 → ④ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）

"""野径漫游 · 周末徒步集合通知（社媒推广快拍模板复刻）。

整条片是一个矢量代码页：斜切照片窗、斜条纹角块、金色虚线内框、圆牌、折线换场与同心六边形收尾。
页面真源 code/C01/page.html，渲染产物 code/C01.mp4（1080x1920 / 24fps / 无声）。
原片无音轨，本片全片静音：无台词、无配乐、无音效、无字幕。
"""

# 页面读取的素材（仓库不含，需自备或生成后落盘；用下面的 PAGE_MEDIA 声明可自动落盘）：
#   code/C01/assets/generated.mp4
#   code/C01/photoA_raw.png
#   code/C01/photoB_raw.png
# PAGE_MEDIA = {'code/C01/bg.mp4': 'S01'}   # 键=页面路径，值=镜头号或图片槽名


from videokit.model import Project, RenderPlan, Shot, ImageSpec

A = 'assets'
FPS = 24

SHOTS = [
    Shot(id='S01', kind='broll', voice='silent',
         source='code/C01.mp4'),
]

# 页面路径 → 画布对象：跑完 vk collect 后由 samples/tools/prepare_sample.py 落盘
PAGE_MEDIA = {
    'code/C01/photoA_raw.png': 'PHOTO_A',
    'code/C01/photoB_raw.png': 'PHOTO_B',
}

IMAGES = [
    ImageSpec(name='PHOTO_A', kind='photo', size='896x1184',
              prompt=('竖版生活方式照片：清晨山路上徒步者的背影，背双肩包，雾中松林，低饱和自然光，纪实感，画面里没有文字没有水印。'),
              note='为 code/C01/photoA_raw.png 生成素材'),
    ImageSpec(name='PHOTO_B', kind='photo', size='896x1184',
              prompt=('竖版生活方式照片：山顶岩石上放着的水壶与登山杖特写，远处云海，柔和晨光，纪实感，画面里没有文字没有水印。'),
              note='为 code/C01/photoB_raw.png 生成素材'),
]

PROJECT = Project(
    images=IMAGES,
    title='野径漫游快拍',
    shots=SHOTS,
    render=RenderPlan(width=1080, height=1920, fps=24),
)
