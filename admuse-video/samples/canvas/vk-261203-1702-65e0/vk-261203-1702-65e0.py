# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render code/*/index.html -o assets/code/*.mp4 逐页渲底片 → ④ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""C01 · 多图展示快拍（白底照片卡版式）复刻。

参考片 c11（动效模板，10.04s、360x640、24fps、无音轨）只借结构与节奏：
白纸面浮出竖版照片卡 → 标题与按钮先后淡入 → 两次换卡（旧卡反向倾斜左移、
新卡带倾斜从右缘滑入交叉淡化回正、身后留错位窄边）→ 整屏淡出到白。
整屏是代码页产出的真实视频（code/C01.mp4），商品为本单米色纯棉T恤，
人物为人设库 NP000490，文案为中文；原片画面与音轨均不进成片。

正式规格：1080×1920，24fps，241 帧，静音。
"""

# 页面读取的素材（仓库不含，需自备或生成后落盘；用下面的 PAGE_MEDIA 声明可自动落盘）：
#   code/C01/media/card_a.png
#   code/C01/media/card_b.png
#   code/C01/media/card_c.png
# PAGE_MEDIA = {'code/C01/bg.mp4': 'S01'}   # 键=页面路径，值=镜头号或图片槽名

from videokit.model import Project, Shot, AudioPlan, EditPlan, RenderPlan, SubtitlePolicy, ImageSpec

# 页面路径 → 画布对象：跑完 vk collect 后由 samples/tools/prepare_sample.py 落盘
PAGE_MEDIA = {
    'code/C01/media/card_a.png': 'CARD_A',
    'code/C01/media/card_b.png': 'CARD_B',
    'code/C01/media/card_c.png': 'CARD_C',
}

IMAGES = [
    ImageSpec(name='CARD_A', kind='photo', size='896x1184',
              prompt=('竖版生活方式照片：清晨窗边的一杯手冲咖啡与翻开的杂志，浅色木质桌面，柔和侧逆光，画面干净构图简洁，白色主调，无人物，无文字无水印。'),
              note='为 code/C01/media/card_a.png 生成素材'),
    ImageSpec(name='CARD_B', kind='photo', size='896x1184',
              prompt=('竖版生活方式照片：浅色亚麻沙发一角，抱枕与毛毯，绿植入镜，柔和自然光，极简家居氛围，无人物，无文字无水印。'),
              note='为 code/C01/media/card_b.png 生成素材'),
    ImageSpec(name='CARD_C', kind='photo', size='896x1184',
              prompt=('竖版生活方式照片：白色浴室的洗手台细节，陶瓷皂盒与毛巾卷，墙面浅色瓷砖，柔光，干净极简，无人物，无文字无水印。'),
              note='为 code/C01/media/card_c.png 生成素材'),
]

PROJECT = Project(
    images=IMAGES,
    title="多图展示快拍·纯棉本色",
    shots=[
        Shot(
            id="S01",
            source="code/C01.mp4",
            voice="silent",
            text="",
            mute=True,
            subs=False,
            transition_out="",
            note="单一完整代码页：三张同人设照片卡的白底快拍版式，含两次换卡与片尾淡出；不用原片画面或音轨。",
        ),
    ],
    subtitle=SubtitlePolicy(enabled=False),
    audio=AudioPlan(keep_source_audio=False, bgm=[]),
    edit=EditPlan(
        trim_breath=False,
        trim_edges=False,
        tail_policy="source",
        tail_silence_pad=0,
        speed=1.0,
        broll_snap=0,
    ),
    render=RenderPlan(
        width=1080,
        height=1920,
        fps=24,
        crf=18,
        transition_frames=2,
        background="#ffffff",
    ),
)
