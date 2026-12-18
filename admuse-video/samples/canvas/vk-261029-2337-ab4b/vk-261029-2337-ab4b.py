# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
"""双人讲解桥段样例：车内起钩子、室内接话，配工单级花字与贴纸。素材换成你获准使用的角色图。"""
from videokit.model import (Cast, EditPlan, Fx, ImageSpec, Project, RenderPlan, Seconds,
                           Shot, SubtitlePolicy, TtsPlan, Voice, shot_at)

JOB = 'vk-261029-2337-ab4b'

# ── ① 素材注册表 ──────────────────────────────────────────────────────
IMAGES = [
    ImageSpec(name='MAN', kind='persona',
              prompt=('a 58-year-old Chinese man, short black hair with grey at the temples, tan rectangular metal-rimmed glasses, clean-shaven, wearing a cream three-piece suit over a dark navy shirt with a champagne striped silk tie. Wearing 米白色三件套西装、深藏青衬衫、香槟色条纹领带、金棕色方框眼镜. Setting: sitting on the light grey leather rear seat of a black sedan, black leather armrest in the foreground, sunroof and side window showing green trees and a brick facade in daylight. Real photography, soft available light, clean composition, no text, no logo, no watermark.'),
              note='按提示词生成参考图'),
    ImageSpec(name='WOMAN', kind='persona',
              prompt=('a 68-year-old Chinese woman, short silver-grey wavy hair swept back from her face, thin gold-rimmed round glasses, warm smile, wearing a black tailored blazer over a royal blue top with a beige-and-blue printed silk scarf and small gold drop earrings. Wearing 黑色西装外套、宝蓝色内搭、米蓝印花丝巾、细金框眼镜. Setting: seated indoors in front of a warm wood-panelled wall with two warm wall lamps on either side, a table lamp and softly lit shelf behind her, warm evening ambience. Real photography, soft available light, clean composition, no text, no logo, no watermark.'),
              note='按提示词生成参考图'),
]

MAN_ID = ('a 58-year-old Chinese man with short black hair greying at the temples, tan '
          'rectangular metal-rimmed glasses, clean-shaven, wearing a cream three-piece suit '
          'over a dark navy shirt with a champagne striped silk tie')

WOMAN_ID = ('a 68-year-old Chinese woman with short silver-grey wavy hair swept back, thin '
            'gold-rimmed round glasses, small gold drop earrings, wearing a black tailored '
            'blazer over a royal blue top with a beige-and-blue printed silk scarf')

CAST = (
    Cast(key='man', name='中老年带货达人', name_en='Presenter',
         look_ref='persona:MAN', identity_block=MAN_ID),
    Cast(key='woman', name='中老年短视频主播', name_en='Presenter',
         look_ref='persona:WOMAN', identity_block=WOMAN_ID),
)

# ── ② 两个口播分镜：切点、台词照参考片 ─────────────────────────────────
SHOTS = [
    # 0.000–5.633 车内男主播（参考片第一分镜）
    Shot(id='S01', kind='talk', refs=('persona:MAN',), speaker='man',
         soundscape='quiet car interior room tone',
         text='家里人少，平时简单吃点我就选这种小包装，煮起来也方便。',
         duration=Seconds(6.5),
         action=f'Medium shot of {MAN_ID}, seated in the rear seat of a black sedan with his '
                f'body angled slightly toward the lens, both hands loosely clasped on his lap, '
                f'looking straight into the camera and speaking calmly and steadily to the '
                f'audience with natural head and shoulder movement. Light grey leather seat and '
                f'a black leather armrest in the foreground, an open sunroof above and the side '
                f'window behind him showing green trees and a brick wall in soft daylight. '
                f'Soft window daylight on his face, shallow depth of field, static locked-off '
                f'camera.'),
    # 5.633–8.933 客厅女主播（参考片第二分镜）
    Shot(id='S02', kind='talk', refs=('persona:WOMAN',), speaker='woman',
         soundscape='quiet warm interior room tone',
         text='你看这袋杂粮点心，蒸一下就能上桌，可以搭一碗热粥。',
         duration=Seconds(4.5),
         action=f'Medium close-up from the chest up of {WOMAN_ID}, seated indoors and facing '
                f'the lens, speaking warmly to the audience with a slight smile, small natural '
                f'head tilts and one relaxed hand gesture. Behind her a warm wood-panelled wall '
                f'with two lit wall lamps, a table lamp and a softly lit shelf of books and a '
                f'porcelain vase, all gently out of focus. Warm tungsten lighting, shallow '
                f'depth of field, frontal eye-level camera, static locked-off framing.'),
]

PROJECT = Project(
    title='双人讲解桥段样例',
    job=JOB,
    voice='native',
    lang='zh',
    assets_root='',
    images=IMAGES,
    shots=SHOTS,
    cast=CAST,
    edit=EditPlan(
        trim_edges=True,
        head_pad=Seconds(0.08),
        tail_policy='silence',
        tail_silence_pad=Seconds(0.25),
    ),
    # 字幕按标准组件（白字+黑描边）
    subtitle=SubtitlePolicy(style='stroke'),
    render=RenderPlan(width=720, height=1280, fps=24),
    # 后期包装：参考片两个分镜的花字/标题条/角标/贴纸，逐件按实测像素复刻
    fx=[
        # 第一分镜开头的两行黄字钩子：参考片 0 → 2.42s 消失
        Fx(id='hook', kind='yellowhook', tsx=f'{JOB}_fx::YellowHook',
           start=shot_at('S01', 'start'), duration=2.42, data={}),
        # 第二分镜顶部通栏黄底标题条：跟着分镜起落
        Fx(id='topbar', kind='topbar', tsx=f'{JOB}_fx::TopBar',
           start=shot_at('S02', 'start'), end=shot_at('S02', 'end'), data={}),
        # 左上热卖角标、右下三花贴纸：全片常驻
        Fx(id='ribbon', kind='hotribbon', tsx=f'{JOB}_fx::HotRibbon', layer='float',
           start=shot_at('S01', 'start'), end=shot_at('S02', 'end'), data={}),
        Fx(id='flowers', kind='flowerrow', tsx=f'{JOB}_fx::FlowerRow',
           start=shot_at('S01', 'start'), end=shot_at('S02', 'end'), data={}),
        # 右上两花：只在第一分镜（第二分镜被黄条盖住，参考片同样不可见）
        Fx(id='flowers-tr', kind='flowerduo', tsx=f'{JOB}_fx::FlowerDuo',
           start=shot_at('S01', 'start'), end=shot_at('S02', 'start'), data={}),
    ],
)
