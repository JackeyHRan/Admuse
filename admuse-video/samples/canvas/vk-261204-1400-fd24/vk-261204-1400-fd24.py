# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""remake50「极简时尚商品概览」· 代码页样本（1920×1080@24fps）。

画布使用页面（code/C01/page.html）渲染后的视频作为画面源。

改文案：改 code/C01/page.html，再 `vk render submit code/C01/page.html`，
产物覆盖 code/C01.mp4，画布不用动。
"""

# 页面读取的素材（仓库不含，需自备或生成后落盘；用下面的 PAGE_MEDIA 声明可自动落盘）：
#   code/C01/portrait_a.png
#   code/C01/portrait_b.png
#   code/C01/portrait_c.png
# PAGE_MEDIA = {'code/C01/bg.mp4': 'S01'}   # 键=页面路径，值=镜头号或图片槽名

from videokit.model import Project, RenderPlan, Shot, SubtitlePolicy, ImageSpec

A = 'assets'

SHOT = Shot(id='S01', kind='broll', source=f'{A}/code/C01.mp4',
            voice='silent', subs=False)

# 页面路径 → 画布对象：跑完 vk collect 后由 samples/tools/prepare_sample.py 落盘
PAGE_MEDIA = {
    'code/C01/portrait_a.png': 'PORTRAIT_A',
    'code/C01/portrait_b.png': 'PORTRAIT_B',
    'code/C01/portrait_c.png': 'PORTRAIT_C',
}

IMAGES = [
    ImageSpec(name='PORTRAIT_A', kind='persona', size='896x1184',
              prompt=('时尚人像：年轻东亚女性，长直黑发，穿米色高领针织衫，半身正面，纯净浅灰背景，柔和影棚光，真实皮肤质感，无文字无水印。'),
              note='为 code/C01/portrait_a.png 生成素材'),
    ImageSpec(name='PORTRAIT_B', kind='persona', size='896x1184',
              prompt=('时尚人像：年轻东亚男性，短黑发，穿白色衬衫，半身正面，纯净浅灰背景，柔和影棚光，真实皮肤质感，无文字无水印。'),
              note='为 code/C01/portrait_b.png 生成素材'),
    ImageSpec(name='PORTRAIT_C', kind='persona', size='896x1184',
              prompt=('时尚人像：年轻东亚女性，齐肩短发，穿黑色高领上衣，半身正面，纯净浅灰背景，柔和影棚光，真实皮肤质感，无文字无水印。'),
              note='为 code/C01/portrait_c.png 生成素材'),
]

PROJECT = Project(
    images=IMAGES,
    title='vk-261204-1400-fd24',
    shots=[SHOT],
    render=RenderPlan(width=1920, height=1080, fps=24),
    subtitle=SubtitlePolicy(enabled=False),
)
