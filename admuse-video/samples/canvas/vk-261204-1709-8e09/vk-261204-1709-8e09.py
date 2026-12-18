# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render code/*/index.html -o assets/code/*.mp4 逐页渲底片 → ④ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""remake50「悬浮旋转手机样机」· 代码页样本（1920×1080@24fps）。

画布使用页面（code/C01/index.html）渲染后的视频作为画面源。

改文案：改 code/C01/index.html，再 `vk render submit code/C01/index.html`，
产物覆盖 code/C01.mp4，画布不用动。
"""
from videokit.model import Project, RenderPlan, Shot, SubtitlePolicy

A = 'assets'

SHOT = Shot(id='S01', kind='broll', source=f'{A}/code/C01.mp4',
            voice='silent', subs=False)

PROJECT = Project(
    title='vk-261204-1709-8e09',
    shots=[SHOT],
    render=RenderPlan(width=1920, height=1080, fps=24),
    subtitle=SubtitlePolicy(enabled=False),
)
