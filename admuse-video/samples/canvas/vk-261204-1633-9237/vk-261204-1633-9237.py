# flake8: noqa
# pylint: disable=line-too-long
# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）

"""极简滑动文字视频 —— 拆解复刻（结构/节奏借用，画面与文案全部重做）。

原片为 360x360、无音轨的纯版式动画，成片按 1080x1080@24 重建，静音交付。
"""

# 页面读取的素材（仓库不含，需自备或生成后落盘；用下面的 PAGE_MEDIA 声明可自动落盘）：
#   code/C01/../../assets/plate/plate_a.png
#   code/C01/../../assets/plate/plate_b.png
#   code/C01/../../assets/plate/plate_c.png
#   code/C01/../../assets/plate/plate_d.png
# PAGE_MEDIA = {'code/C01/bg.mp4': 'S01'}   # 键=页面路径，值=镜头号或图片槽名


from videokit.model import AudioPlan, Project, RenderPlan, Shot, ImageSpec

# 页面路径 → 画布对象：跑完 vk collect 后由 samples/tools/prepare_sample.py 落盘
PAGE_MEDIA = {
    'assets/plate/plate_a.png': 'PLATE_A',
    'assets/plate/plate_b.png': 'PLATE_B',
    'assets/plate/plate_c.png': 'PLATE_C',
    'assets/plate/plate_d.png': 'PLATE_D',
}

IMAGES = [
    ImageSpec(name='PLATE_A', kind='scene', size='1024x1024',
              prompt=('极简空景板：浅灰色墙面与柔和光影的抽象背景，没有主体与文字，干净极简，适合压字排版。'),
              note='为 assets/plate/plate_a.png 生成素材'),
    ImageSpec(name='PLATE_B', kind='scene', size='1024x1024',
              prompt=('极简空景板：米色织物纹理的抽象背景，柔和渐变光，没有主体与文字，干净极简，适合压字排版。'),
              note='为 assets/plate/plate_b.png 生成素材'),
    ImageSpec(name='PLATE_C', kind='scene', size='1024x1024',
              prompt=('极简空景板：深灰色混凝土墙面纹理背景，细腻质感，柔和侧光，没有主体与文字，适合压字排版。'),
              note='为 assets/plate/plate_c.png 生成素材'),
    ImageSpec(name='PLATE_D', kind='scene', size='1024x1024',
              prompt=('极简空景板：浅蓝灰渐变的天空薄云背景，极简构图，没有主体与文字，适合压字排版。'),
              note='为 assets/plate/plate_d.png 生成素材'),
]

PROJECT = Project(
    images=IMAGES,
    title='黑白之间-动态排版练习',
    shots=[
        Shot(
            id='S01',
            action='纯版式动画：石材底图上的黑色面板滑过画面、面板内文字反白，字距被边缘推开后回位；'
                   '随后横条与竖条划过，压扁转场切到下一张底图，圆形徽章黑白反相并缩成一点，末帧压扁留白。',
            source='code/C01.mp4',
            duration=10.0,
        ),
    ],
    # 原片无音轨：不加口播、配乐与音效
    audio=AudioPlan(keep_source_audio=False),
    render=RenderPlan(width=720, height=1280, fps=24, crf=18),
)
