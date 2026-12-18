# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render code/*/index.html -o assets/code/*.mp4 逐页渲底片 → ④ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）

"""手持ちスマホでキッチンクロスのセールを紹介する 21.8 秒の縦型広告（日本录屏促销 复刻）。

画面は全て code/C01.mp4（原生页面渲染的 App 界面动画）覆盖，
两个 Shot 只是承载旁白的生成段（画面 100% 被页面盖住）。
旁白使用 tts_broll，字幕由页面渲染，画布不另加字幕。
"""

# 页面读取的素材（仓库不含，需自备或生成后落盘；用下面的 PAGE_MEDIA 声明可自动落盘）：
#   code/C01/../../assets/plate/plate.png
#   code/C01/../../assets/product/accent.png
#   code/C01/../../assets/product/hero.png
#   code/C01/../../assets/product/life.png
# PAGE_MEDIA = {'code/C01/bg.mp4': 'S01'}   # 键=页面路径，值=镜头号或图片槽名


from videokit.model import (AudioPlan, Cast, Cut, Fx, ImageSpec, Project, RenderPlan,
                            Seconds, Shot, SubtitlePolicy, TtsPlan, Voice, shot_at)

JOB = ''


PLATE = (
    'First-person handheld view of a right hand gripping a black smartphone held up '
    'towards the camera: the phone fills most of the frame, tilted a few degrees, its '
    'screen a plain empty pale-grey blank surface; behind '
    'it a light warm-grey linen tablecloth and a soft daylight highlight from the upper '
    'left; the hand and the phone drift a little as if being held, everything else stays '
    'still. '
)

L1 = 'セールの商品、見つけました。'
L2 = 'まず左下の黄色いボタンをタップして、クーポンを確認してください。'
L3 = 'まさかの二千九百八十円が、五百円で買えちゃうお得セールです。'
L4 = 'さらに送料無料。'
L5 = '吸水速乾で使いやすくて、肌触りもいいキッチンクロスが、まさかの価格。'
L6 = '在庫限り、お急ぎください。'

GEN_S01 = f'assets/gen/S01.mp4'
GEN_S03 = f'assets/gen/S03.mp4'

# 页面路径 → 画布对象：跑完 vk collect 后由 samples/tools/prepare_sample.py 落盘
PAGE_MEDIA = {
    'assets/plate/plate.png': 'PLATE',
    'assets/product/hero.png': 'HERO',
    'assets/product/life.png': 'LIFE',
    'assets/product/accent.png': 'ACCENT',
}

IMAGES = [
    ImageSpec(name='PLATE', kind='scene', size='1376x768',
              prompt=('浅木色厨房台面的空景背景板：干净的木纹台面，后景是模糊的浅色墙面与窗户自然光，画面里没有商品和人物，柔和日光，无文字无水印。'),
              note='为 assets/plate/plate.png 生成素材'),
    ImageSpec(name='HERO', kind='prop', size='1024x1024',
              prompt=('商品白底主图：一块日式厨房用的棉质擦布，浅米色带细格纹，四边锁边，平铺正面完整展示，纯净白底，柔和均匀棚拍光，无文字无 logo。'),
              note='为 assets/product/hero.png 生成素材'),
    ImageSpec(name='LIFE', kind='scene', size='1376x768',
              prompt=('商品使用场景图：同款浅米色细格纹厨房擦布铺在浅木台面上，旁边有水龙头与一只白色瓷杯，自然日光，生活感，画面里没有人物，无文字无水印。'),
              note='为 assets/product/life.png 生成素材'),
    ImageSpec(name='ACCENT', kind='prop', size='1024x1024',
              prompt=('商品细节特写：浅米色棉质厨房擦布的织物纹理与锁边针脚微距特写，浅景深，柔和侧光，无文字无水印。'),
              note='为 assets/product/accent.png 生成素材'),
]

PROJECT = Project(
    images=IMAGES,
    title='手持ちスマホでキッチンクロスセール紹介',
    lang='ja',
    render=RenderPlan(width=1080, height=1920, fps=24),
    voices=[Voice(key='NARRATOR', engine='minimax', voice_type='female-shaonv',
                  desc='young female, bright high timbre, fast salesy Japanese')],
    tts=TtsPlan(beat=Seconds(0.2), shot_pad=Seconds(0.8)),
    cast=[Cast(key='NARRATOR', name='ナレーター', name_en='NARRATOR', voice='NARRATOR',
               identity_block='',
               timbre='young female, bright high timbre, quick salesy delivery')],
    subtitle=SubtitlePolicy(enabled=False),
    shots=[
        Shot(id='S01', kind='broll', voice='tts_broll', prompt=PLATE,
             duration=Seconds(12.5), subs=False,
             cuts=[Cut(speaker='NARRATOR', vo=True, text=L1),
                   Cut(speaker='NARRATOR', vo=True, text=L2),
                   Cut(speaker='NARRATOR', vo=True, text=L3)]),
        Shot(id='S03', kind='broll', voice='tts_broll', prompt=PLATE,
             duration=Seconds(9.5), subs=False,
             cuts=[Cut(speaker='NARRATOR', vo=True, text=L4),
                   Cut(speaker='NARRATOR', vo=True, text=L5),
                   Cut(speaker='NARRATOR', vo=True, text=L6)]),
    ],
    fx=[Fx(id='C01', kind='broll', start=shot_at('S01', 'start'), end=shot_at('S03', 'end'),
           data={'src': f'code/C01.mp4',
                 'note': '原生页面：手持手机 + 购物 App 界面 + 促销卡 + 逐词字幕'})],
    audio=AudioPlan(loudnorm_i=-14.0, keep_source_audio=False),
)
