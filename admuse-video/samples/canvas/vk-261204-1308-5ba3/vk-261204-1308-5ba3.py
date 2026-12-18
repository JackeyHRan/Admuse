# flake8: noqa
# pylint: disable=line-too-long
# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render code/*/index.html -o assets/code/*.mp4 逐页渲底片 → ④ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）

"""动态字卡 · 第一束光：整条片子是一页程序化动效（code/C01），逐帧按时间函数计算。"""

from videokit.model import Project, RenderPlan, Shot, SubtitlePolicy, AudioPlan

A = 'assets'
FPS = 24
CONFORMED = {'S01': 363}

PROJECT = Project(
    title='动态字卡 第一束光',
    render=RenderPlan(width=1920, height=1080, fps=24),
    subtitle=SubtitlePolicy(enabled=False),
    audio=AudioPlan(keep_source_audio=False),
    shots=[
        Shot(id='S01', kind='broll', voice='silent', subs=False,
             source=f'{A}/code/C01.mp4'),
    ],
)
