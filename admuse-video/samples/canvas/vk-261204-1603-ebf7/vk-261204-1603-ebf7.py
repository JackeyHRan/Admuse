# -*- coding: utf-8 -*-
# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render code/*/index.html -o assets/code/*.mp4 逐页渲底片 → ④ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）

"""AURA STUDIO · SS26 时尚画册（拆片复刻：16.13s / 640x360 → 1920x1080@24）

原片是无音轨的版式动效模板：5 个镜头，按 3 个整屏代码页逐帧复刻，按原片切点拼成一条。
0.000–5.875 图册首页｜5.875–10.542 横向内容条 + 空场｜11.417–16.125 户外人像收尾。
全片无人声、无音乐、无字幕；人物、文案、品牌均为本片自建（AURA STUDIO）。
"""

# 页面读取的素材（仓库不含，需自备或生成后落盘；用下面的 PAGE_MEDIA 声明可自动落盘）：
#   code/P1/model_a.mp4
#   code/P3/bg.mp4
# PAGE_MEDIA = {'code/C01/bg.mp4': 'S01'}   # 键=页面路径，值=镜头号或图片槽名

from videokit.model import (ImageSpec, Project, Shot, GenPlan, PromptBook, SubtitlePolicy,
                            AudioPlan, RenderPlan)

SHOTS = [
    Shot(
        id="S01",
        kind="broll",
        voice="silent",
        mute=True,
        subs=False,
        text="",
        source="code/P1.mp4",
        duration=5.875,
        note="图册首页：条带错位人像逐块亮起，标题/横线/点列/季节号/角框错峰入场，结尾方块擦除",
    ),
    Shot(
        id="S02",
        kind="broll",
        voice="silent",
        mute=True,
        subs=False,
        text="",
        source="code/P2.mp4",
        duration=5.541666666666667,
        note="黑字卡满屏后拉远成横向内容条，圆人像+编号+名字卡左移滚过三段，清场后只剩两点短记号",
    ),
    Shot(
        id="S03",
        kind="broll",
        voice="silent",
        mute=True,
        subs=False,
        text="",
        source="code/P3.mp4",
        duration=4.708333333333333,
        note="户外街道人像横条切片滑入，黑圆环徽章旋转落定，小件入场后缓慢推近收尾",
    ),
]

# 页面内部要用的两段底片：只出现在页面里（照片窗/整屏底图），不进成片时间线，
# 所以单独声明，由 samples/tools/prepare_sample.py 按提示词生成后落到页面读取的路径。
PAGE_CLIPS = {
    'code/P1/model_a.mp4': {
        'prompt': ('Cinematic fashion lookbook clip, 16:9, silent. A young East Asian female model '
                   'stands in a bright minimalist studio against a soft warm-grey seamless backdrop, '
                   'wearing a minimal oversized off-white knit top; she holds a calm editorial pose, '
                   'slowly turning her shoulders and looking just past the lens, natural blinking and '
                   'breathing, soft large-source side light with gentle falloff, shallow depth of field, '
                   'subtle film grain, camera locked off with an almost imperceptible push-in. '
                   'Frame clean and text-free, real skin texture.'),
        'seconds': 6.0,
        'aspect': '16:9',
    },
    'code/P3/bg.mp4': {
        'prompt': ('Cinematic outdoor street-style plate, 16:9, silent. In a quiet European side street '
                   'with pale stone facades and soft overcast daylight, a young East Asian woman in a '
                   'tailored light-grey coat walks slowly toward the camera, hands relaxed, coat moving '
                   'naturally; shallow depth of field, gentle handheld sway, muted film colour with '
                   'lifted blacks, calm unhurried motion. Frame clean and text-free, real skin texture.'),
        'seconds': 5.0,
        'aspect': '16:9',
    },
}

# P2 页面里的两个圆形人像（${who}.png，b/c），同样是页面内部素材
PAGE_MEDIA = {
    'code/P2/b.png': 'LOOK_B',
    'code/P2/c.png': 'LOOK_C',
}

IMAGES = [
    ImageSpec(name='LOOK_B', kind='persona', size='1024x1024',
              prompt=('Square studio portrait for a fashion lookbook, 1:1. A young East Asian female '
                      'model, long straight black hair parted in the middle, calm neutral expression, '
                      'wearing a minimal black sleeveless top; head and shoulders centered, soft warm-grey '
                      'seamless backdrop, large soft side light with gentle falloff, shallow depth of '
                      'field, real skin texture, film-like muted colour. Frame clean and text-free.'),
              note='按提示词生成参考图'),
    ImageSpec(name='LOOK_C', kind='persona', size='1024x1024',
              prompt=('Square studio portrait for a fashion lookbook, 1:1. A young East Asian male model, '
                      'short dark hair, quiet confident expression, wearing a minimal off-white knit '
                      'crew-neck top; head and shoulders centered, soft warm-grey seamless backdrop, large '
                      'soft side light with gentle falloff, shallow depth of field, real skin texture, '
                      'film-like muted colour. Frame clean and text-free.'),
              note='按提示词生成参考图'),
]

PROJECT = Project(
    title="AURA STUDIO SS26 时尚画册",
    shots=SHOTS,
    images=IMAGES,
    gen=GenPlan(aspect="16:9", prompts=PromptBook(declaration="off"), auto_asr=False, auto_board=False),
    subtitle=SubtitlePolicy(enabled=False),
    audio=AudioPlan(),
    render=RenderPlan(width=1920, height=1080, fps=24, crf=16,
                      fonts={"VKSans": "runtime/fonts/NotoSansSC-Bold.otf"}, background="#f8f1f9"),
)
