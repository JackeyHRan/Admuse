# flake8: noqa
# 本单：c234「黑五商品目录幻灯片」结构复刻（橙黑斜向版式）
# 整片是一条纯代码页 C01（1920x1080 / 24fps / 603 帧 / 无音轨），画布只做组装。
# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render code/*/index.html -o assets/code/*.mp4 逐页渲底片 → ④ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）

from videokit.model import Project, RenderPlan, Shot, SubtitlePolicy, ImageSpec

A = 'assets'
FPS = 24
CONFORMED = {}      # 代码页不走生成，无需取段

SHOTS = [
    # 纯代码页整屏铺满全片，九个切点已在页面内实现，无声
    Shot(id='S01', kind='broll', voice='silent',
         source=f'{A}/code/C01.mp4', subs=False),
]

# 页面路径 → 画布对象：跑完 vk collect 后由 samples/tools/prepare_sample.py 落盘
PAGE_MEDIA = {
    'code/C01/product.png': 'PRODUCT',
}

IMAGES = [
    ImageSpec(name='PRODUCT', kind='prop', size='1024x1024',
              prompt=('商品棚拍图：黑色背景前的商品主图，主体清晰居中，柔和轮廓光勾边，商品表面有干净的高光，纯净深色背景，无文字无 logo，无水印。'),
              note='为 code/C01/product.png 生成素材'),
]

PROJECT = Project(
    images=IMAGES,
    title='年终焕新·智能腕表目录片',
    shots=SHOTS,
    render=RenderPlan(width=1920, height=1080, fps=24),
    subtitle=SubtitlePolicy(enabled=False),
)
