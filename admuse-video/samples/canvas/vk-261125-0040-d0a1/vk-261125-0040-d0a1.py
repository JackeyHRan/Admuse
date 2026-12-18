
# 本单还没定商品：请先问用户「这条要推什么商品」（品名/卖点/要不要出现品牌字），
# 拿到后把 images 里 PROD 槽的 file= 换成 prompt= 生成商品图。
# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）

"""参考形象讲解接商品旁白的样例。商品与促销文案为虚构演示。"""
from videokit.model import (Cast, Cut, EditPlan, Fx, ImageSpec, Project, RenderPlan,
                            Shot, SubtitlePolicy, Voice, shot_at)

PROD_IMAGE = 'assets/product.jpg'
DH_LOOK = ('a 68-year-old Chinese woman, short silver-grey wavy hair swept back from her face, thin gold-rimmed '
           'round glasses, warm smile, wearing a black tailored blazer over a royal blue top with a beige-and-blue '
           'printed silk scarf and small gold drop earrings')
DH_ROOM = ('a warm wood-panelled wall with two lit wall lamps, a table lamp and a softly lit shelf behind her, '
           'warm tungsten light, shallow depth of field, frontal eye-level static camera')

PROJECT = Project(
    title='讲解人接商品旁白', job='vk-261125-0040-d0a1', voice='native', lang='zh', assets_root='',
    images=(
        # 人像：按原角色的气质重写一段外观描述，不用原图
        ImageSpec(name='DH', kind='persona', size='896x1184',
                  prompt=('A 68-year-old Chinese woman, short silver-grey wavy hair swept back from her face, '
                          'thin gold-rimmed round glasses, warm smile, wearing a black tailored blazer over a '
                          'royal blue top with a beige-and-blue printed silk scarf and small gold drop earrings. '
                          'Front-facing half-body portrait, clean warm neutral background, soft studio light, '
                          'real skin texture, no text, no logo, no watermark.'),
                  note='按提示词生成参考图'),
        # 商品：用户指定「保健食品（中老年钙片）」，按提示词生成商品图
        ImageSpec(name='PROD', kind='prop', size='1024x1024',
                  prompt=('Product reference photo: a calcium supplement bottle for middle-aged and elderly users, '
                          'white opaque plastic bottle with a smooth matte finish, a navy-blue label band with a thin '
                          'silver foil stripe, a white screw cap, standing upright on a clean light-grey seamless '
                          'background, soft even studio light from the upper left, a faint contact shadow, front view, '
                          'catalogue style, sharp focus, the label kept plain without readable text or logo, '
                          'no watermark.'),
                  note='商品参考：保健食品（中老年钙片）；按提示词生成参考图'),
    ),
    cast=(Cast(key='dh', name='讲解阿姨', name_en='Presenter', look_ref='persona:DH',
               identity_block=DH_LOOK),
          Cast(key='narr', name='旁白', name_en='Narrator',
               identity_block='a warm middle-aged Mandarin female voice speaking off-screen, never on screen')),
    shots=(
        Shot(id='S01', kind='talk', voice='native', speaker='dh', refs=('persona:DH',),
             soundscape='quiet warm interior room tone',
             cuts=(Cut(speaker='dh', cps=5.6, text='家里老人腿脚没劲的，听我一句，别再去外面乱买那些贵的保健品了。',
                       action=f'Medium close-up from the chest up of {DH_LOOK}, seated and facing the lens, speaking warmly '
                              f'to the audience with small natural head nods and one relaxed hand gesture. {DH_ROOM}.'),)),
        Shot(id='S02', voice='native', speaker='narr', refs=('prop:PROD',), cuts=(
            Cut(speaker='narr', text='中老年钙片，一瓶一百片够吃三个月。',
                action='Three bottles exactly like {pic:PROD} lined up on a wooden kitchen counter, slow push-in, bright natural daylight, handheld smartphone footage.'),
            Cut(speaker='narr', text='一天两片，就着温水咽了，不费劲。',
                action='A hand holds one bottle exactly like {pic:PROD} steady beside a glass of warm water on a wooden counter, soft morning daylight, handheld smartphone footage.'),
        )),
    ),
    fx=(
        Fx(id='TOP', kind='yellowtop', start=shot_at('S01', 'start'), end=shot_at('S02', 'end'),
           data={'l1': '中老年钙片', 'l2': '一瓶一百片', 'c2': '#E23B2E'}),
        Fx(id='HOT', kind='hotcorner', start=shot_at('S01', 'start'), end=shot_at('S02', 'end'), data={}),
        Fx(id='HOOK', kind='hookline', start=shot_at('S01', 'start'), duration=2.6,
           data={'l1': '老人腿脚没劲的', 'l2': '听我一句'}),
        Fx(id='ID', kind='idplate', start=shot_at('S01', 'start', 0.3), end=shot_at('S01', 'end'),
           data={'label': '中老年补钙选购参考', 'title': '讲解', 'note': '选购'}),
        # 原 CARD 商品角标特效依赖 assets/product.jpg（仓库不含），模板去掉
        Fx(id='AI', kind='ai_banner_muse', start=shot_at('S01', 'start'), end=shot_at('S02', 'end'), data={}),
    ),
    subtitle=SubtitlePolicy(suppress_dup_flower=True),
    edit=EditPlan(trim_breath=True),
    render=RenderPlan(width=720, height=1280, fps=24, crf=18),
)
