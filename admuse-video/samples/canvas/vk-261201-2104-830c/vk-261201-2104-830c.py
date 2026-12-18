# 首次使用请先 `vk submit` 按画布里的提示词生成，或把自有素材放到 assets/。
# -*- coding: utf-8 -*-
# flake8: noqa: E501
# pylint: disable=line-too-long

# 可按需求修改 PROD 和 MODEL 的参考图提示词。
# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）

"""原创 · 沉光 固发丰盈洗发露套装 9:16 奢侈品风产品广告（60s，纯 BGM+花字，无口播）

结构 = 奢侈品广告语法六幕（见 product-montage 的参考文档）：
  幕1 微距悬念 G1 (9s)  琥珀滴液→瓶身轮廓光→泵头剪影（产品以「认不出来」的状态出现）
  幕2 命名     G2 (9s)  瓶身渐变微距→琥珀液体旋涡→米粒落入（专属色名「琥珀光」标签）
  幕3 凝视     G3 (10s) monogram 金纹丝袍面无表情模特入场→绕台凝视→举瓶挡半脸（使用动作未发生）
  幕4 人格     G4 (10s) 按压泵头→液丝绸缎→甩发弧线（功能改说成人格，两句委婉语金句）
  幕5 使用+全貌 G5 (8s) 首次洗发动线（63% 处，延迟使用）→双瓶全貌首次亮相（后 1/3）
  幕6 终幕     G6 (8s) 发丝微距+米碗静物（淘米水故事的视觉委婉）→G7 (6s) 近黑场
生成 = 6 组 H3 ref2va（每组 ≤10s，组内机内切 Part N 硬切；speed_target 钉死段长）
+ G7 blank 黑场保持（不生成：编译期合成纯黑 PNG，杜绝 t2va 黑场尾段幻觉），总 60.0s。
参考图 = 使用画布中定义的商品与人物参考图；
场景/手部/模特全部文字描述锁死（SCENE_LOCKS / MODEL_DESC / HAND_DESC），无分镜图（默认档位）。
文案 = 奢侈品公式自造：金句（不是X而是Y / 真正的X从不Y）+ 专属色名「琥珀光」+
功能委婉语（固发丰盈→「留得住的，从不用力」「根扎得深，风就只是风」）+
存在主义 tagline；不提价格/性能/参数/促销。
后期 = job-local jsx 花字层（720x1280）：开场品牌主张条 / 专属颜色名标签 /
金句屏中央衬线大字（宋体金字系）/ 黑场 logo 卡 / 底部合规小字 / MUSE AI 标识。
声音 = 可加授权 BGM，保留逐镜场景声（滴液/泵头/水声/发丝），无口播。
"""
from videokit.model import (AudioPlan, BgmCue, EditPlan, Fx, GenPlan, ImageSpec,
                            Project, PromptBook, RenderPlan, Seconds, Shot, shot_at)

JOB = 'vk-261201-2104-830c'


# ══════════════════════════════════════════════════════════════════
# 设计令牌：色板 + 文案（组件纯渲染，换品只改 THEME/COPY）
# 奢侈品金字系：琥珀金 + 暖象牙白 + 深咖黑
# ══════════════════════════════════════════════════════════════════
THEME = {
    'gold': '#D9B36A',                     # 琥珀金（瓶身渐变同源）
    'gold_dim': 'rgba(217,179,106,0.65)',  # 弱化金（细线/辅助）
    'ivory': '#F2E8D8',                    # 暖象牙白（金句主色）
    'ivory_soft': 'rgba(245,238,226,0.9)',  # tagline
    'gold_pale': '#E9D6A6',                # wordmark 金
    'white': '#FFFFFF',
    'compliance': 'rgba(255,255,255,0.85)',
}
COPY = {
    'claim': '沉光 · 献给头发的奢侈品',
    'q_keep': ['洗发，不是洗去什么，', '而是留住什么。'],
    'color_name': '琥珀光',
    'color_cap': '时间的颜色',
    'q_gaze': ['凝视，比使用更早开始。'],
    'q_hold': ['留得住的，从不用力。'],
    'q_root': ['根扎得深，风就只是风。'],
    'q_dense': ['真正的浓密，从不声张。'],
    'logo_word': '沉光',
    'logo_sub': 'CHEN GUANG · AMBRA',
    'logo_tag': ['琥珀色的光，', '留给日常洗护的片刻。'],
    'logo_prod': '沉光｜固发丰盈洗发露套装',
    'compliance': '本品为化妆品，不能替代药物',
}

# ══════════════════════════════════════════════════════════════════
# 参考图 = 商品与人物按下方提示词生成
# 场景/手部/模特全部文字描述锁死；图内含电商促销版式 → PROD_CLAUSE 只取瓶体
# ══════════════════════════════════════════════════════════════════
IMAGES = [
    ImageSpec(name='PROD', kind='prop', size='1024x1024',
              prompt=('Product reference photo of a two-bottle shampoo set from a fictional neutral brand: tall '
                      'cylindrical bottles with a deep coffee-brown to amber-gold gradient finish, black pump '
                      'dispensers, a small gold hexagonal emblem on the front, the two bottles standing side by side '
                      'with one slightly in front, warm grey seamless background, sculptural side light from the '
                      'right with soft falloff, glossy highlight along the bottle edges, luxury cosmetics catalogue '
                      'style, no real brand text, no watermark.'),
              note='双瓶洗发露套装参考图'),
    ImageSpec(name='MODEL', kind='persona', size='896x1184',
              prompt=('An East Asian woman in her late twenties with long straight dark-brown hair falling past '
                      'her chest, a bare calm face with porcelain skin, wearing a deep-black silk gown with a '
                      'subtle tonal jacquard sheen; her expression stays serene and faintly detached, a composed '
                      'unreadable gaze. Front-facing half-body portrait, clean warm neutral background, soft '
                      'studio light, real skin texture, no text, no logo, no watermark.'),
              note='人物参考图按提示词生成，服装由镜头描述覆盖'),

]

# ══════════════════════════════════════════════════════════════════
# 角色：空（默认档位——手部/模特全靠文字描述锁死，逐段复用同一描述防漂移）
# ══════════════════════════════════════════════════════════════════
CAST = ()
HAND_DESC = ('a young East Asian woman\'s smooth fair hand and forearm, slender elegant fingers, '
             'neat natural nails, bright even skin tone, real skin texture with visible pores')
MODEL_DESC = ('an East Asian woman in her late twenties with long straight dark-brown hair falling '
              'past her chest, a bare calm face with porcelain skin, wearing a deep-black silk gown '
              'with a subtle tonal jacquard sheen; her expression stays serene and faintly detached, '
              'a composed unreadable gaze, a quiet indifference')

# ══════════════════════════════════════════════════════════════════
# 段体（per_kind=broll，全片静音；STYLE/RULES/场景锁/商品锚 逐段注入）
# ══════════════════════════════════════════════════════════════════
STYLE = ('Photorealistic vertical 9:16 Chinese luxury beauty commercial cinematography, 35mm film '
         'texture, a deep espresso-brown and near-black studio palette with one single warm golden '
         'key light, large areas of soft shadow, shallow depth of field, glossy liquid surfaces, '
         'crisp real material textures, slow elegant pacing. '
         'Nobody speaks. The bottles keep their authentic gold printed packaging exactly as in the '
         'product reference picture; every other caption and graphic gets added later in post-production.')

# RULES（机内切纪律+人设声明样板句）已从 per_kind prompt 移除：
# "whenever she appears" 类人设声明会把模特招进纯产品镜（G2 attempt=3 实证：Part 3 米粒落液整段被换成瓶+模特凝视）。
# 机内切节奏改由 action 内联的 "Part N (x.xs) ... Hard cut." 自承载。

PROD_CLAUSE = ('PRODUCT ANCHOR: every shampoo bottle in this shot is exactly the tall rounded-square '
               'pump bottle shown in {pic:PROD} - same tall rounded-square silhouette with a black '
               'pump dispenser, the same gradient body fading from deep espresso brown at the top '
               'into a glowing amber gold at the bottom, the same small gold hexagonal emblem and '
               'gold AMBRA lettering on the front. Take only the two bottles themselves, their '
               'gradient bodies and their gold printed faces, and place them in this studio scene. '
               'The gold printed word on the bottle is the only readable text in the frame; no other '
               'lettering, captions or signage may appear.')

SCENE_LOCKS = {
    'G1': ('THE EXACT SAME set in every frame: a dark product studio in deep espresso brown and '
           'near black, a single warm golden key light from above, large soft shadows, a dark '
           'stone surface at the bottom of frame, macro depth of field. Keep the scene, lighting '
           'and palette locked exactly the same in every frame.'),
    'G2': ('THE EXACT SAME set in every frame: the same dark espresso studio with a single warm '
           'golden key light, macro depth of field, dark stone surfaces. Keep the scene, lighting '
           'and palette locked exactly the same in every frame.'),
    'G3': ('THE EXACT SAME set in every frame: a minimal gallery-like studio in deep espresso '
           'black with a dark stone plinth at center lit by a single warm golden key light, a soft '
           'halo of warm light on the wall behind the plinth, the rest of the space falling into '
           'darkness. Keep the scene, lighting and palette locked exactly the same in every frame.'),
    'G4': ('THE EXACT SAME set in every frame: the same deep espresso-black studio with the single '
           'warm golden key light, macro depth of field for Parts 1-2, and the dark studio space '
           'with a soft warm rim light for Part 3. Keep lighting and palette locked exactly the '
           'same in every frame.'),
    'G5': ('THE EXACT SAME sets in every frame: Part 1 a dark shower-like space in deep espresso '
           'black with warm golden light, clear water falling from above; Part 2 the same minimal '
           'studio with the dark stone plinth, the single warm golden key light and its soft halo '
           'on the wall. Keep each scene, lighting and palette locked exactly the same in every '
           'frame of that part.'),
    'G6': ('THE EXACT SAME sets in every frame: the same deep espresso-black studio with the '
           'single warm golden key light, macro depth of field in Part 1, and the dark stone '
           'plinth still-life in Part 2. Keep lighting and palette locked exactly the same in '
           'every frame of that part.'),
}
# G7 = blank 纯色黑场保持（不生成，无场景锁）


PERSONA_CLAUSE = ('PERSON REFERENCE: whenever a woman appears in this shot, she is exactly the same woman as in the character reference {pic:MODEL} - same face, same hair, same skin and the same calm expression; the wardrobe described in the action overrides the clothing in the reference sheet.')

def f_broll(project, shot):
    parts = [STYLE, SCENE_LOCKS[shot.id], shot.action]
    if 'persona:MODEL' in shot.refs:
        parts.append(PERSONA_CLAUSE)
    if 'prop:PROD' in shot.refs:
        parts.append(PROD_CLAUSE)
    return '\n'.join(parts)


# ══════════════════════════════════════════════════════════════════
# 镜头组（6 组生成 + 1 blank 黑场；段内机内切 Part N (x.xs) 明示）
# 时间轴：G1 0-9 | G2 9-18 | G3 18-28 | G4 28-38 | G5 38-46 | G6 46-54 | G7 54-60（总 60.0s）
# 每段 refs = 仅商品主图（G7 = blank 黑场保持，不生成、无 refs）
# ══════════════════════════════════════════════════════════════════
SHOTS = [
    # ── 幕1 微距悬念（9.0s）滴液 → 瓶身轮廓光 → 泵头剪影 ──
    Shot(id='G1', kind='broll', voice='silent',
         soundscape='near-silent dark studio room tone, the faint silky hush of thick amber liquid moving in the dark, airy and solemn, close-miked',
         duration_hint=Seconds(9.0),
         refs=('prop:PROD',),
         action=('Part 1 (3.0s): extreme macro, fixed camera: in near darkness a single thick drop '
                 'of glowing amber liquid swells at the top of frame and releases, stretching into '
                 'a slow silky thread as it falls, a single warm golden light beam from above '
                 'carving it out of the deep espresso-black background, slow motion. Hard cut. '
                 'Part 2 (3.0s): extreme macro, fixed camera: the curved shoulder of a dark pump '
                 'bottle crosses the frame as a mysterious dark silhouette, one warm golden rim '
                 'light sliding slowly along its glossy edge, the deep brown-black background '
                 'swallowing every other detail, the object still unrecognizable. Hard cut. '
                 'Part 3 (3.0s): macro, very slow push-in: the black pump head of the bottle in '
                 'three-quarter silhouette on the dark stone surface, a soft pool of warm light '
                 'around its base, everything else resting in deep shadow.')),
    # ── 幕2 命名·琥珀光（9.0s）渐变微距 → 液体旋涡 → 米粒落入 ──
    Shot(id='G2', kind='broll', voice='silent',
         soundscape='quiet warm studio tone, the low swirl of thick amber liquid turning in a vessel, the soft trickle of rice grains falling into liquid, close-miked',
         duration_hint=Seconds(9.0),
         refs=('prop:PROD',),
         action=('Part 1 (3.0s): macro, slow lateral drift: the gradient body of the bottle fills '
                 'the frame, the glossy surface fading from deep espresso brown at the top into a '
                 'glowing amber gold at the bottom like dusk falling into lamplight, a warm light '
                 'sweeping slowly across it. Hard cut. Part 2 (3.0s): macro, fixed camera: thick '
                 'amber liquid turning in a slow spiral inside a clear glass vessel, glossy folds '
                 'catching the warm light like molten silk, deep dark background, slow motion. '
                 'Hard cut. Part 3 (3.0s): extreme macro, fixed camera: a few ivory rice grains '
                 'fall in slow motion into the amber liquid, tiny ripples spreading and a faint '
                 'golden shimmer rising, warm light, dark background.')),
    # ── 幕3 凝视（10.0s）模特入场 → 绕台凝视 → 举瓶挡半脸 ──
    Shot(id='G3', kind='broll', voice='silent',
         soundscape='hushed gallery air, soft unhurried footsteps on dark stone, the faint rustle of a silk gown, distant room tone, close-miked',
         duration_hint=Seconds(10.0),
         refs=('prop:PROD', 'persona:MODEL',),
         action=('Part 1 (3.5s): wide shot, fixed camera: the minimal gallery studio, the two pump '
                 'bottles standing on the dark stone plinth as dim silhouettes with only their '
                 'amber edges catching the light; ' + MODEL_DESC + ' walks slowly into the pool of '
                 'warm light from the darkness at frame left, unhurried, her silk gown faintly '
                 'catching gold glints. Hard cut. Part 2 (3.5s): medium shot, a slow subtle arc: '
                 'the woman circles the plinth halfway, her gaze resting on the bottles, expression '
                 'calm and faintly detached, her hands folded lightly behind her back. Hard cut. '
                 'Part 3 (3.0s): medium close-up, fixed camera: the woman raises one bottle beside '
                 'her cheek until its amber gradient body covers half of her face, only one calm '
                 'eye visible past the glowing edge of the bottle, warm golden light, she holds '
                 'perfectly still.')),
    # ── 幕4 人格（10.0s）按压泵头 → 液丝绸缎 → 甩发弧线 ──
    Shot(id='G4', kind='broll', voice='silent',
         soundscape='quiet studio tone, the soft squeak of a pump head pressing, thick liquid ribboning into a palm, a whispering whoosh of hair swinging, close-miked',
         duration_hint=Seconds(10.0),
         refs=('prop:PROD', 'persona:MODEL',),
         action=('Part 1 (3.5s): macro, fixed camera: the black pump head is pressed down slowly, '
                 'a thick ribbon of glowing amber liquid flowing into an open fair palm, warm '
                 'golden light, slow motion. Hard cut. Part 2 (3.0s): extreme macro, fixed camera: '
                 'the amber liquid folds and stretches between two palms like warm molten silk, '
                 'glossy highlights sliding across the surface, deep dark background, slow motion. '
                 'Hard cut. Part 3 (3.5s): slow motion, medium shot: ' + MODEL_DESC + ' sweeps her '
                 'long dark-brown hair over her shoulder with one hand, the strands swinging in a '
                 'slow glossy arc through the warm light against the dark studio, her eyes lowered, '
                 'face calm.')),
    # ── 幕5 使用+全貌（8.0s）首次洗发（63% 处）→ 双瓶全貌首次亮相（后 1/3）──
    Shot(id='G5', kind='broll', voice='silent',
         soundscape='water pouring over hair, the soft patter of rinsing, water dripping from long strands, quiet room tone, close-miked',
         duration_hint=Seconds(8.0),
         refs=('prop:PROD', 'persona:MODEL',),
         action=('Part 1 (4.0s): medium close-up, slow motion: clear water pours from above over '
                 'the dark-brown hair of ' + MODEL_DESC + ' as she tilts her head back with eyes '
                 'closed, her hand gliding slowly through the wet strands, warm light rimming the '
                 'falling water against the dark background. Hard cut. Part 2 (4.0s): product '
                 'hero, slow push-in: for the first time the full view - the two identical pump '
                 'bottles standing side by side on the dark stone plinth, front view, gradient '
                 'bodies glowing amber at the bottom under the single warm key light, a soft '
                 'golden halo on the wall behind them, everything else resting in deep shadow.')),
    # ── 幕6 余韵（8.0s）发丝微距 → 米碗静物（淘米水故事的视觉委婉）──
    Shot(id='G6', kind='broll', voice='silent',
         soundscape='quiet studio tone, the soft slide of strands between fingers, the faint clink of a porcelain bowl set down on stone, close-miked',
         duration_hint=Seconds(8.0),
         refs=('prop:PROD',),
         action=('Part 1 (4.0s): close-up, fixed camera: wet dark-brown hair strands slide slowly '
                 'between two fair fingers, smooth and glossy, a warm light streak traveling along '
                 'the hair, dark background, slow motion. Hard cut. Part 2 (4.0s): still-life, '
                 'locked-off camera holding nearly still: a single pump bottle stands on the dark '
                 'stone plinth beside a small white porcelain bowl filled with white rice, a thin '
                 'stream of warm light touching both, the rest of the frame in deep shadow, a '
                 'faint golden halo around the bottle.')),
    # ── 幕6 终·黑场（6.0s）blank 纯色保持（不生成：编译期合成纯黑 PNG，留给 logo 卡）──
    Shot(id='G7', kind='blank', voice='silent',
         duration_hint=Seconds(6.0), color='#000000'),
]

# ══════════════════════════════════════════════════════════════════
# 后期：花字层（job-local jsx，720x1280 画布坐标）
# 锚点 = shot_at + offset（段时长为设计钉死值，锚点确定性成立）
# ══════════════════════════════════════════════════════════════════
J = f'{JOB}_fx::'
T0 = shot_at('G1', 'start')
TEND = shot_at('G7', 'end')

FX = [
    # 开场品牌主张条（0.4-3.8s，金线框 + 衬线）
    Fx(id='claim', kind='jclaim', tsx=f'{J}ClaimBar',
       start=shot_at('G1', 'start', offset=0.4), end=shot_at('G1', 'start', offset=3.8),
       data={'text': COPY['claim'], 'fin': 0.5, 'fout': 0.4}),
    # 幕1 金句（5.6-9.0s，两行）
    Fx(id='q1', kind='jquote', tsx=f'{J}Quote',
       start=shot_at('G1', 'start', offset=5.6), end=shot_at('G1', 'end'),
       data={'lines': COPY['q_keep'], 'top': 760, 'fin': 0.5, 'fout': 0.45}),
    # 幕2 专属颜色名标签（G2 +0.8..+4.6，右侧竖排金字）
    Fx(id='colortag', kind='jcolortag', tsx=f'{J}ColorTag',
       start=shot_at('G2', 'start', offset=0.8), end=shot_at('G2', 'start', offset=4.6),
       data={'name': COPY['color_name'], 'caption': COPY['color_cap'], 'fin': 0.45, 'fout': 0.4}),
    # 幕3 金句（G3 +6.2..end，举瓶挡脸）
    Fx(id='qgaze', kind='jquote', tsx=f'{J}Quote',
       start=shot_at('G3', 'start', offset=6.2), end=shot_at('G3', 'end'),
       data={'lines': COPY['q_gaze'], 'top': 292, 'fontSize': 38, 'fin': 0.5, 'fout': 0.45}),
    # 幕4 人格金句×2（G4 +3.4..+6.8 / +7.0..end）
    Fx(id='qhold', kind='jquote', tsx=f'{J}Quote',
       start=shot_at('G4', 'start', offset=3.4), end=shot_at('G4', 'start', offset=6.8),
       data={'lines': COPY['q_hold'], 'top': 852, 'fontSize': 38, 'fin': 0.4, 'fout': 0.35}),
    Fx(id='qroot', kind='jquote', tsx=f'{J}Quote',
       start=shot_at('G4', 'start', offset=7.0), end=shot_at('G4', 'end'),
       data={'lines': COPY['q_root'], 'top': 852, 'fontSize': 38, 'fin': 0.4, 'fout': 0.45}),
    # 幕5 金句（G5 +4.6..end，双瓶全貌）
    Fx(id='qdense', kind='jquote', tsx=f'{J}Quote',
       start=shot_at('G5', 'start', offset=4.6), end=shot_at('G5', 'end'),
       data={'lines': COPY['q_dense'], 'top': 272, 'fontSize': 38, 'fin': 0.5, 'fout': 0.45}),
    # 终幕 logo 卡（0:54–1:00，黑场第一帧即起字、快速淡入，黑场衬线 wordmark + tagline + 产品名）
    Fx(id='logo', kind='jlogo', tsx=f'{J}LogoCard',
       start=shot_at('G7', 'start'), end=TEND,
       data={'wordmark': COPY['logo_word'], 'sub': COPY['logo_sub'],
             'tagline': COPY['logo_tag'], 'product': COPY['logo_prod'],
             'top': 430, 'fin': 0.2, 'fout': 0}),
    # 底部合规小字（全片）
    Fx(id='compliance', kind='jcompliance', tsx=f'{J}Compliance', start=T0, end=TEND,
       data={'text': COPY['compliance']}),
    # AIGC 标识（公共件；右下角，避开合规行）
    Fx(id='ai', kind='ai_banner_muse', start=T0, end=TEND,
       data={'top': 1244, 'right': 12, 'w': 84}),
]

# ══════════════════════════════════════════════════════════════════
# 声音：如需 BGM，可补充已获授权的配乐
# ══════════════════════════════════════════════════════════════════
AUDIO = AudioPlan(bgm=())   # 需要时可添加获准使用的配乐。

PROJECT = Project(
    job=JOB,
    title='沉光 固发丰盈洗发露套装 · 奢侈品风产品广告（琥珀光｜古法米粹）#洗发水 #固发丰盈',
    voice='silent',                       # 全片 broll 静音（纯 BGM+diegetic，无口播）
    cast=CAST,
    shots=SHOTS,
    images=IMAGES,
    gen=GenPlan(seed_base=261002, aspect='9:16',
                prompts=PromptBook(per_kind={'broll': f_broll},
                                   suffix='Each shot ends cleanly on the action described with a plain cut to the next shot.',
                                   music='non_diegetic_music: N/A; a music bed is mixed in post-production.')),
    fx=FX,
    audio=AUDIO,
    # 段时长钉死设计值（总 60.0s）；抽卡实测漂移由 speed_target 归一
    edit=EditPlan(trim_edges=False, trim_breath=False, tail_policy='source',
                  speed_target={'G1': 9.0, 'G2': 9.0, 'G3': 10.0, 'G4': 10.0,
                                'G5': 8.0, 'G6': 8.0, 'G7': 6.0}),
    render=RenderPlan(width=720, height=1280, fps=24, crf=16, workers=12,
                      fonts={'VKSans': 'runtime/fonts/SourceHanSansSC-Heavy.otf',
                             'HeiB': 'runtime/fonts/NotoSansSC-Bold.otf',
                             'SongB': 'runtime/fonts/SourceHanSerifSC-Bold.otf'}),
    # 商品关联：虚构中性品牌 → asset （沉光 固发丰盈/固发丰盈洗发露套装）
    meta={'product': {
        'name': '沉光 固发丰盈洗发露套装（虚构中性品牌复刻）',
        'brand': '沉光 AMBRA',
        'note': '虚构商品',
    }},
)
