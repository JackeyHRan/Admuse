# coding: utf-8
# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）

"""《弃妃她只想跑路》第1集 · 古风穿越种草短剧 × 示例水润焕亮洗颜霜（100g×2 双支装）
请在 assets/ 中放入获准使用的素材，并按需要调整商品文案。
===============================================================================
画布结构（15 镜 / 35 cut / 设计总长 ≈176.9s，9:16 · 720x1280 · H3 原声）：
  G1-G2（22.7s）穿越开场+跑路宣言+嬷嬷宣判（无商品出镜；来源交代=G1C1 OS 超市抢的买一送一）
  G3-G4（27.7s）夜探书房撞破油光脸危机+对峙自荐（债1：三日后寿宴=顶罪死线）
  G5（13.0s）晨起澡豆烂脸+王爷半个时辰后验看（债2：验看死线；对照组=不保湿紧绷）
  G6（10.0s）决断掏货，双支装并排亮相（★商品首次出镜；拼板图 ref2va）
  G7-G9（38.5s）献宝+古人懵圈（妖物误读）+卖点三连击演示+王爷试用破防（……不绷）
  G10（12.0s）拆台+交易成立（治脸换和离书，试用期三日电）
  G11（7.5s）三日后蒙太奇（洗脸熟练→油光褪去→收管出门；timecard「三日后」+whoosh×2）
  G12-G13（27.5s）寿宴打脸传闻（债1偿还）+回府和离书反转（本妃承包了/随她）
  G14-G15（18.0s）备用支开店回收+嬷嬷排队赊货+太后宣旨下集钩（epnext 压尾）
合规：卖点只用确认五条（洗卸合一/绵密泡沫/深层清洁/温和保湿不紧绷/双支装）；
  无价格无促销无购买引导；生成期零文字（钩子卡/花字/时间卡/下集卡全后期）；
  独立 AI 标识（默认左下 MUSE logo）+ 右侧「剧情演绎」小字全片常驻；不使用 watermark 特效。
"""
from videokit.model import (AudioPlan, Cast, Cut, EditPlan, Fx, GenPlan, ImageSpec,
                            Project, PromptBook, RenderPlan, Sfx, Seconds, Shot,
                            SubtitlePolicy, cut_at, shot_at, word)

# ── 参考图：3 定妆卡（生成）+ 6 场景空镜（生成）+ 1 商品拼板（直引）──────────
IMAGES = [
    # 定妆卡（3:2 双联板：左=极端大脸、右=大半身；真人剧服化道口径，放松基线）
    ImageSpec(name='SUX_CARD', kind='persona', size='1264x832', quality='high', prompt=(
        'Live-action Chinese costume-drama costume fitting photo, two views of the exact same real actress '
        'side by side on a plain white paper backdrop, shot by a set photographer on a full-frame camera with '
        'an 85mm lens under one large softbox, finished with the gentle poster retouching of an official drama '
        'still set that evens skin tone while keeping real pores. Left panel: frontal head close-up filling '
        'about ninety percent of the panel. A real 22-year-old Chinese actress with a sweet lively leading-lady '
        'face: small rounded oval face with a short chin, big round apricot eyes of natural human size with '
        'faint aegyo sal and clear lower lashes, one soft catchlight from the key light, a small delicate nose '
        'tip, soft M-shaped lip peaks in a thin wash of peach lip tint, high-placed peach-pink blush under the '
        'eyes; long black hair half-tied with airy wispy bangs and loose strands at the temples, a pale pink '
        'silk flower pin with tiny pearl tassels. Real skin under professional makeup with fine pores on nose '
        'and cheeks, faint vellus hair, slight natural asymmetry between the two eyes. Relaxed bright baseline: '
        'brows at ease, eyes sparkling just past the lens, lips closed in a barely held smile. Right panel: the '
        'same actress from the thighs up, the sole subject on the same white backdrop, wearing a layered pale '
        'goose-yellow and moonlight-white silk gauze hanfu with real weave texture and natural folds, standing '
        'springy on her toes with hands clasped in front, chin slightly up, a huckster\'s bright welcoming '
        'energy. Photorealistic live-action photograph in natural color, shot on a full-frame camera with '
        'true human skin texture throughout.')),
    ImageSpec(name='XIAO_CARD', kind='persona', size='1264x832', quality='high', prompt=(
        'Live-action Chinese costume-drama costume fitting photo, two views of the exact same real actor side '
        'by side on a plain white paper backdrop, shot by a set photographer on a full-frame camera with an '
        '85mm lens under one large softbox, finished with gentle poster retouching that keeps real pores. Left '
        'panel: frontal head close-up filling about ninety percent of the panel. A real 26-year-old strikingly '
        'handsome Chinese actor, the refined leading man cast as a cold-faced prince in a top costume drama: '
        'narrow elongated face, clean slender jawline, brow bone slightly high with straight brows resting '
        'relaxed above long narrow phoenix eyes with clear whites and a soft catchlight, the faintest wash of '
        'rose at the outer eye corners, high narrow nose bridge, well-defined thin lips in a natural rosy tone; '
        'long black hair half-tied and smooth with two thin loose strands at the brow, an openwork dark-gold '
        'crown. Real skin under light makeup with fine pores and natural tone variation over a clean shaved '
        'jaw. Calm aloof '
        'baseline: brows relaxed, upper lids slightly lowered, gaze cool and steady just past the lens, lips '
        'closed and neutral, not frowning. Right panel: the same actor from the thighs up, the sole subject on '
        'the same white backdrop, wearing a black-and-dark-gold cloud-embroidered silk robe with a closed high '
        'collar, real embroidery thread texture and natural folds, standing tall with cold composure, hands '
        'folded behind his back. Photorealistic live-action photograph in natural color, shot on a full-frame '
        'camera with true human skin texture throughout.')),
    ImageSpec(name='LIU_CARD', kind='persona', size='1264x832', quality='high', prompt=(
        'Live-action Chinese costume-drama costume fitting photo, two views of the exact same real character '
        'actress side by side on a plain white paper backdrop, shot by a set photographer on a full-frame camera '
        'with an 85mm lens under one large softbox, finished with gentle poster retouching that keeps her '
        'genuine mature skin. Left panel: frontal head close-up filling about ninety percent of the panel. A '
        'real 48-year-old Chinese character actress with a round face, natural smile lines and crow\'s feet, '
        'faint nasolabial folds, slightly hooded sharp eyes, thin pressed lips, salt-and-pepper hair pulled into '
        'a neat low bun with a plain silver hairpin. Real mature skin with visible pores, wrinkles and natural '
        'pigment variation, left genuinely unretouched. Shrewd appraising baseline: brows level, eyes narrowed a '
        'touch just past the lens, lips pressed flat. Right panel: the same actress from the thighs up, the sole '
        'subject on the same white backdrop, wearing a deep umber sleeveless vest over an earthy-yellow ruqun '
        'with a plain grey half-apron, real coarse fabric weave, hands folded in front, spine straight, a '
        'housekeeper\'s brisk authoritative stance. Photorealistic live-action photograph in natural color, '
        'shot on a full-frame camera with true human skin texture throughout.')),
    # 场景空镜（无人；统一古偶朦胧滤镜块；留出人物站位）
    ImageSpec(name='ROOM_NIGHT', kind='scene', size='768x1376', quality='high', prompt=(
        'Empty film set plate for a live-action Chinese costume drama, vertical 9:16 composition, an unoccupied '
        'empty set: night interior of a shabby side-courtyard chamber in an ancient prince\'s residence. A worn '
        'rosewood vanity table with a round bronze mirror on a wooden stand, two brass candlesticks with small '
        'lit candles, a low wooden couch draped with half-old pale gauze bed curtains, a small wooden chest at '
        'the foot of the couch, a lattice window with deep-blue night outside, worn wood floor with clear open '
        'space in the center where the actress will later stand. Key light from the vanity candles, warm and '
        'low, falling off into soft darkness at the corners. Look: the signature look of top Chinese '
        'costume-drama cinematography, shot through a strong Black Pro-Mist 1/2 diffusion filter on a fast '
        'portrait lens nearly wide open: highlights bloom into a soft milky halation, candlelight wraps '
        'surfaces in a warm golden rim glow, low contrast with lifted creamy shadows, warm honey-gold grade, a '
        'faint haze in the air. Photorealistic, natural color, a completely still unoccupied set.')),
    ImageSpec(name='STUDY_NIGHT', kind='scene', size='768x1376', quality='high', prompt=(
        'Empty film set plate for a live-action Chinese costume drama, vertical 9:16 composition, an unoccupied '
        'empty set: night interior of a prince\'s study. Tall dark rosewood bookshelves filled with thread-bound '
        'volumes, a long rosewood desk with scattered papers and a small celadon jar, a tall bronze standing '
        'mirror on a carved wooden frame beside the desk, a folding paper screen near the door, brass '
        'candlesticks with lit candles, warm candlelight pooling on the desk and mirror, deep soft shadows '
        'elsewhere, worn wood floor with clear open space at center. Same soft-glow costume-drama look: Black '
        'Pro-Mist halation, golden rim glow, lifted creamy shadows, honey-gold grade, faint haze. '
        'Photorealistic, natural color, a completely still unoccupied set.')),
    ImageSpec(name='ROOM_DAY', kind='scene', size='768x1376', quality='high', prompt=(
        'Empty film set plate for a live-action Chinese costume drama, vertical 9:16 composition, an unoccupied '
        'empty set: the same shabby side-courtyard chamber in bright morning light. The worn rosewood vanity with '
        'the round bronze mirror on its stand, a copper wash basin full of water on a wooden stand beside the '
        'vanity, the low couch with pale gauze curtains, the small wooden chest, soft morning light pouring '
        'through the lattice window paper, dust motes in the light beam, clear open floor at center. Same '
        'soft-glow costume-drama look: milky halation on the light beam, golden rim glow, lifted creamy shadows, '
        'warm pastel grade, faint haze. Photorealistic, natural color, a completely still unoccupied set.')),
    ImageSpec(name='STUDY_DAY', kind='scene', size='768x1376', quality='high', prompt=(
        'Empty film set plate for a live-action Chinese costume drama, vertical 9:16 composition, an unoccupied '
        'empty set: the same prince\'s study in bright morning light. The long rosewood desk cleared with a '
        'folded square of cloth and the small celadon jar, the tall bronze standing mirror on its carved frame '
        'catching the morning light, tall bookshelves behind, soft daylight through the lattice window, clear '
        'open floor at center. Same soft-glow costume-drama look: milky halation, golden rim glow, lifted creamy '
        'shadows, warm pastel grade, faint haze. Photorealistic, natural color, a completely still unoccupied '
        'set.')),
    ImageSpec(name='PALACE_DAY', kind='scene', size='768x1376', quality='high', prompt=(
        'Empty film set plate for a live-action Chinese costume drama, vertical 9:16 composition, an unoccupied '
        'empty set: a grand palace gallery prepared for an empress dowager\'s birthday feast in bright daylight. '
        'Vermilion lacquered pillars, golden silk drapery swaying slightly, long tables with stacked gift boxes '
        'and plates of peach-shaped birthday buns, red lanterns hanging in rows, tall lattice windows flooding '
        'the hall with warm daylight, polished stone floor with clear open space at center where guests will '
        'later stand. Same soft-glow costume-drama look: milky halation on the light, golden rim glow, lifted '
        'creamy shadows, warm festive grade, faint incense haze. Photorealistic, natural color, a completely '
        'still unoccupied set.')),
    ImageSpec(name='CORRIDOR_DAY', kind='scene', size='768x1376', quality='high', prompt=(
        'Empty film set plate for a live-action Chinese costume drama, vertical 9:16 composition, an unoccupied '
        'empty set: a vermilion-lacquered covered corridor of an ancient prince\'s residence in bright morning '
        'light. Red lanterns hanging from the beams, wooden railings and stone steps leading down to a courtyard '
        'with a blooming pink begonia tree, soft daylight washing the worn flagstones, clear open walkway at '
        'center where two people will later stand. Same soft-glow costume-drama look: milky halation, golden rim '
        'glow, lifted creamy shadows, warm pastel grade, faint haze. Photorealistic, natural color, a '
        'completely still unoccupied set.')),
    # 商品拼板图（直引零生成；{pic:PROD} 唯一真源）
    ImageSpec(name='PROD', kind='prop',

              prompt='示例水润焕亮洗颜霜 白底多角度拼板参考图（直引不生成）：浅蓝软管+白盖，管身标签以图为准'),
]

# ── 共用段：风格头 + 商品锚 + 逐镜场景锁定 ─────────────────────────────────
STYLE = ('Live-action Chinese costume-drama cinematography, vertical 9:16, shot on a cinema camera behind '
         'a strong Black Pro-Mist 1/2 diffusion filter: highlights bloom into a soft milky halation, backlight '
         'wraps hair and silk in a glowing golden rim, low contrast with lifted creamy shadows, warm honey-gold '
         'and pastel grade, a faint haze catching the light; inside the glow the eyes, lashes and lips stay '
         'crisp; real skin texture, individual hair strands, real silk weave; period-accurate hanfu, hair and '
         'props in every frame. All dialogue is spoken audio only.')

PROD_CLAUSE = ('PRODUCT ANCHOR: the cleansing cream tube in this shot is exactly the product shown in '
               '{pic:PROD} - the same pale sky-blue soft tube, the same white cap and the same label design as '
               'the reference picture; the label on the tube is the only readable text in the frame.')

SCENE = {
    'G1': ('THE EXACT SAME shabby side-courtyard chamber at night in every frame: the worn rosewood vanity with '
           'the round bronze mirror, two brass candlesticks with lit candles, the low couch with half-old pale '
           'gauze curtains, the small wooden chest, the lattice window with deep-blue night outside, exactly as '
           'shown in {pic:ROOM_NIGHT}. Keep the room layout, props and candlelight locked exactly as in the '
           'scene reference picture in every frame.'),
    'G2': ('THE EXACT SAME shabby side-courtyard chamber at night in every frame: the worn rosewood vanity with '
           'the round bronze mirror, two brass candlesticks with lit candles, the low couch with half-old pale '
           'gauze curtains, the small wooden chest, the lattice window with deep-blue night outside, exactly as '
           'shown in {pic:ROOM_NIGHT}. Keep the room layout, props and candlelight locked exactly as in the '
           'scene reference picture in every frame.'),
    'G3': ('THE EXACT SAME prince\'s study at night in every frame: tall rosewood bookshelves with thread-bound '
           'volumes, the long desk with papers and the celadon jar, the tall bronze standing mirror, the folding '
           'screen near the door, candlelight pooling on the desk, exactly as shown in {pic:STUDY_NIGHT}. Keep '
           'the room layout, props and candlelight locked exactly as in the scene reference picture in every '
           'frame.'),
    'G4': ('THE EXACT SAME prince\'s study at night in every frame: tall rosewood bookshelves with thread-bound '
           'volumes, the long desk with papers and the celadon jar, the tall bronze standing mirror, the folding '
           'screen near the door, candlelight pooling on the desk, exactly as shown in {pic:STUDY_NIGHT}. Keep '
           'the room layout, props and candlelight locked exactly as in the scene reference picture in every '
           'frame.'),
    'G5': ('THE EXACT SAME side-courtyard chamber in bright morning light in every frame: the worn rosewood '
           'vanity with the bronze mirror, the copper wash basin full of water on its wooden stand, the low '
           'couch with pale gauze curtains, soft morning light through the window paper, exactly as shown in '
           '{pic:ROOM_DAY}. Keep the room layout, props and daylight locked exactly as in the scene reference '
           'picture in every frame.'),
    'G6': ('THE EXACT SAME side-courtyard chamber in bright morning light in every frame: the worn rosewood '
           'vanity with the bronze mirror, the copper wash basin full of water on its wooden stand, the low '
           'couch with pale gauze curtains, soft morning light through the window paper, exactly as shown in '
           '{pic:ROOM_DAY}. Keep the room layout, props and daylight locked exactly as in the scene reference '
           'picture in every frame.'),
    'G7': ('THE EXACT SAME side-courtyard chamber in bright morning light in every frame: the worn rosewood '
           'vanity with the bronze mirror, the copper wash basin full of water on its wooden stand, the low '
           'couch with pale gauze curtains, soft morning light through the window paper, exactly as shown in '
           '{pic:ROOM_DAY}. Keep the room layout, props and daylight locked exactly as in the scene reference '
           'picture in every frame.'),
    'G8': ('THE EXACT SAME side-courtyard chamber in bright morning light in every frame: the worn rosewood '
           'vanity with the bronze mirror, the copper wash basin full of water on its wooden stand, the low '
           'couch with pale gauze curtains, soft morning light through the window paper, exactly as shown in '
           '{pic:ROOM_DAY}. Keep the room layout, props and daylight locked exactly as in the scene reference '
           'picture in every frame.'),
    'G9': ('THE EXACT SAME side-courtyard chamber in bright morning light in every frame: the worn rosewood '
           'vanity with the bronze mirror, the copper wash basin full of water on its wooden stand, the low '
           'couch with pale gauze curtains, soft morning light through the window paper, exactly as shown in '
           '{pic:ROOM_DAY}. Keep the room layout, props and daylight locked exactly as in the scene reference '
           'picture in every frame.'),
    'G10': ('THE EXACT SAME side-courtyard chamber in bright morning light in every frame: the worn rosewood '
            'vanity with the bronze mirror, the copper wash basin full of water on its wooden stand, the low '
            'couch with pale gauze curtains, soft morning light through the window paper, exactly as shown in '
            '{pic:ROOM_DAY}. Keep the room layout, props and daylight locked exactly as in the scene reference '
            'picture in every frame.'),
    'G11': ('THE EXACT SAME prince\'s study in bright morning light in every frame: the long cleared desk, the '
            'tall bronze standing mirror catching the light, tall bookshelves behind, soft daylight through the '
            'lattice window, exactly as shown in {pic:STUDY_DAY}. Keep the room layout and daylight locked '
            'exactly as in the scene reference picture in every frame.'),
    'G12': ('THE EXACT SAME grand palace gallery in daylight in every frame: vermilion pillars, golden silk '
            'drapery, long tables with gift boxes and peach-shaped birthday buns, rows of red lanterns, tall '
            'lattice windows, polished stone floor, exactly as shown in {pic:PALACE_DAY}. Keep the layout and '
            'daylight locked exactly as in the scene reference picture in every frame.'),
    'G13': ('THE EXACT SAME vermilion corridor in morning light in every frame: red lanterns on the beams, '
            'wooden railings, stone steps down to the courtyard with the blooming begonia tree, exactly as shown '
            'in {pic:CORRIDOR_DAY}. Keep the layout and daylight locked exactly as in the scene reference '
            'picture in every frame.'),
    'G14': ('THE EXACT SAME side-courtyard chamber in bright afternoon light in every frame: the worn rosewood '
            'vanity with the bronze mirror, the copper wash basin on its wooden stand, the low couch with pale '
            'gauze curtains, warm afternoon light through the window paper, exactly as shown in {pic:ROOM_DAY}. '
            'Keep the room layout, props and daylight locked exactly as in the scene reference picture in every '
            'frame.'),
    'G15': ('THE EXACT SAME side-courtyard chamber in bright afternoon light in every frame: the worn rosewood '
            'vanity with the bronze mirror, the copper wash basin on its wooden stand, the low couch with pale '
            'gauze curtains, warm afternoon light through the window paper, exactly as shown in {pic:ROOM_DAY}. '
            'Keep the room layout, props and daylight locked exactly as in the scene reference picture in every '
            'frame.'),
}


def f_talk(project, shot) -> str:
    """A-roll 共用头：风格 + 逐镜场景锁定（+ 商品镜追加 PROD 锚）。"""
    parts = [STYLE, SCENE[shot.id]]
    if 'prop:PROD' in (shot.refs or ()):
        parts.append(PROD_CLAUSE)
    return '\n'.join(parts)


# ── 说话人注册表（H3 原声；音色=投射型短剧方向）────────────────────────────
CAST = (
    Cast(key='su', name='苏杳杳', name_en='Su Yaoyao', look_ref='persona:SUX_CARD',
         identity_block=('Keep her exact identity: a 22-year-old Chinese actress with a small rounded oval face, '
                         'short chin, big round apricot eyes with faint aegyo sal, a small delicate nose tip, soft '
                         'M-shaped lip peaks in a peach lip tint, high-placed peach-pink blush under the eyes; long '
                         'black hair half-tied with airy wispy bangs, loose strands at the temples and a pale pink '
                         'silk flower pin with tiny pearl tassels. She wears a layered pale goose-yellow and '
                         'moonlight-white silk gauze hanfu. The same face, hairstyle and outfit in every shot.'),
         timbre=('a bright sweet quick-tongued 22-year-old Chinese female voice with a huckster patter energy, '
                 'words tumbling fast when she pitches a sale, a smug little lilt when she scores a win, dropping '
                 'to a meek kitten-soft murmur the moment she is caught, modern slang slipping into her lines')),
    Cast(key='xiao', name='萧决', name_en='Xiao Jue', look_ref='persona:XIAO_CARD',
         identity_block=('Keep his exact identity: a 26-year-old strikingly handsome Chinese actor with a narrow '
                         'elongated face, clean slender jawline, straight brows above long narrow phoenix eyes with '
                         'a faint wash of rose at the outer corners, high narrow nose bridge, well-defined thin '
                         'lips; long black hair half-tied smooth with two thin loose strands at the brow, an '
                         'openwork dark-gold crown. He wears a black-and-dark-gold cloud-embroidered silk robe with '
                         'a closed high collar. The same face, hairstyle and outfit in every shot.'),
         timbre=('a low cold measured 26-year-old Chinese male voice, few words and long pauses, each syllable '
                 'pressed flat like ice, a barely-there impatience under the surface, an almost inaudible warmth '
                 'cracking through on the rare soft line')),
    Cast(key='liu', name='刘嬷嬷', name_en='Nanny Liu', look_ref='persona:LIU_CARD',
         identity_block=('Keep her exact identity: a 48-year-old Chinese character actress with a round face, '
                         'natural smile lines and crow\'s feet, faint nasolabial folds, slightly hooded sharp eyes, '
                         'thin pressed lips, salt-and-pepper hair pulled into a neat low bun with a plain silver '
                         'hairpin. She wears a deep umber sleeveless vest over an earthy-yellow ruqun with a plain '
                         'grey half-apron. The same face, hairstyle and outfit in every shot.'),
         timbre=('a sharp thin 48-year-old Chinese female housekeeper voice, brisk and petty, enjoying nagging, '
                 'turning oily and quick when currying favor, pitching up to a squawk when startled')),
)

# ── 镜头组（15 镜 35 cut；同场景同说话人合并机内切，人声不断）────────────────
SHOTS = [
    # ── G1（10.5s）钩子·跑路宣言｜厢房·夜｜苏（OS 闭口表演）──
    Shot(id='G1', kind='talk', headcount='off',
         soundscape=('a shabby side-chamber at night, copper coins clinking as they are counted, wind rattling '
                     'the lattice window, close-miked room tone with a giddy scheming energy'),
         cuts=(
             Cut(vo=True, speaker='su', text='本来在超市抢了套买一送一的洗颜霜，一睁眼——穿成了冲喜弃妃。',
                 duration=Seconds(4.8), present=('su',),
                 action=('Vertical 9:16, the candlelit side-chamber at night exactly as shown in {pic:ROOM_NIGHT}, '
                         'medium shot from the couch side. {sub:su} kneels by the low couch stuffing copper coins '
                         'into a small cloth pouch, her lips pressed shut and slightly pursed as she counts '
                         'silently, her eyes flicking to the door and back to the pouch, a giddy scheming gleam '
                         'growing in them.')),
             Cut(vo=True, speaker='su', text='人生目标很简单：三天，卷款，跑路！',
                 duration=Seconds(3.0), present=('su',),
                 action=('Same candlelit chamber, camera a step closer. {sub:su} ties the pouch to her waist sash '
                         'and counts on her fingers one by one, the corner of her mouth twitching upward, eyes '
                         'shining with a runaway plan, lips firmly closed.')),
             Cut(duration=Seconds(2.7), present=('su',),
                 action=('Same chamber, camera at the door side. {sub:su} tiptoes to the door and leans her ear '
                         'against it; a warm lantern glow sweeps across the door seam from the corridor outside and '
                         'she flinches, scrambles back and flops onto the couch, dragging the gauze curtain half '
                         'over herself, frozen with wide eyes. Nobody speaks, only the wind rattling the lattice '
                         'window.')),
         ),
         refs=('persona:SUX_CARD', 'scene:ROOM_NIGHT')),
    # ── G2（12.2s）规则·嬷嬷宣判｜厢房·夜｜嬷+苏（180° 轴线基准：嬷右苏左）──
    Shot(id='G2', kind='talk', headcount='off',
         soundscape=('the side-chamber at night, a candle flame fluttering as the door swings open, the rustle of '
                     'a heavy skirt, close-miked room tone with a petty nagging edge'),
         cuts=(
             Cut(text='别装了。三日后太后寿宴，王爷要带你这冲喜的王妃一起进宫。', speaker='liu',
                 duration=Seconds(4.5), present=('liu', 'su'),
                 action=('Vertical 9:16, the candlelit chamber at night exactly as shown in {pic:ROOM_NIGHT}, '
                         'medium two-shot from the vanity side, fixed camera: the old housekeeper {sub:liu} '
                         'standing just inside the door at frame right holding a brass candlestick, chin high; on '
                         'the couch at frame left {sub:su} lies stiffly under the gauze curtain with her eyes '
                         'squeezed shut, faking sleep. Only these two people in frame.')),
             Cut(text='王爷的脸要是好不了，冲喜失败，头一个拿去顶罪的就是你。', speaker='liu',
                 duration=Seconds(4.5), present=('liu', 'su'),
                 action=('Same two-shot, camera drifting a touch toward the couch. {sub:liu} leans the candlestick '
                         'forward and points a finger at {sub:su}, her voice dropping to a petty threat; {sub:su} '
                         'opens her eyes and bolts upright, clutching the quilt.')),
             Cut(vo=True, speaker='su', text='进宫观礼？跑路的门，这不就来了嘛！',
                 duration=Seconds(3.2), present=('su',),
                 action=('Close-up of {sub:su} sitting up on the couch, her lips pressed into an obedient line '
                         'while her eyes dart sideways and sparkle as she does the math, one eyebrow arching in '
                         'silent calculation.')),
         ),
         refs=('persona:LIU_CARD', 'persona:SUX_CARD', 'scene:ROOM_NIGHT')),
    # ── G3（13.0s）夜探书房·撞破｜书房·夜｜苏→王+苏 ──
    Shot(id='G3', kind='talk', headcount='off',
         soundscape=('the study at night, floor boards creaking under soft steps, a paper screen rustling, '
                     'close-miked room tone with a held-breath sneaking tension'),
         cuts=(
             Cut(duration=Seconds(2.8), present=('su',),
                 action=('Vertical 9:16, the candlelit study at night exactly as shown in {pic:STUDY_NIGHT}, '
                         'medium shot from the desk side. {sub:su} sneaks in crouched low behind the folding '
                         'screen, one hand lifting the screen edge a sliver, her eyes sweeping the desk for silver '
                         'notes and land deeds. Nobody speaks, only the floor boards creaking under her soft '
                         'steps.')),
             Cut(vo=True, speaker='su', text='银票没找着，先找着人了。',
                 duration=Seconds(3.2), present=('su',),
                 action=('Close-up of {sub:su} peeking from behind the screen, lips pressed shut, her pupils '
                         'widening as she spots something ahead.')),
             Cut(text='太医院的澡豆，也配叫方子。', speaker='xiao', duration=Seconds(4.8),
                 present=('xiao', 'su'),
                 action=('Medium shot across the desk: the prince {sub:xiao} stands at the bronze standing mirror '
                         'in his black-gold robe, wiping his forehead with a folded square of cloth and frowning at '
                         'the shiny oily sheen on his reflection; he sets a small celadon dish down on the desk with '
                         'a dull knock, voice low and cold. Behind the screen at the frame edge {sub:su} freezes '
                         'mid-crouch, only her eyes visible above the screen rim. Only these two people in frame.')),
             Cut(vo=True, speaker='su', text='完了，正主在，撤！',
                 duration=Seconds(2.2), present=('su',),
                 action=('Close-up of {sub:su} retreating backward behind the screen, shoulders hunched, lips '
                         'clamped, one hand patting the air behind her for the screen edge.')),
         ),
         refs=('persona:SUX_CARD', 'persona:XIAO_CARD', 'scene:STUDY_NIGHT')),
    # ── G4（14.7s）对峙·毛遂自荐｜书房·夜｜王+苏 ──
    Shot(id='G4', kind='talk', headcount='off',
         soundscape=('the study at night, a candle flame shivering, a chess box knocked over on the desk, '
                     'close-miked room tone with a cold confrontational pressure'),
         cuts=(
             Cut(text='谁。', speaker='xiao', duration=Seconds(2.2), present=('xiao',),
                 action=('Vertical 9:16, the candlelit study at night exactly as shown in {pic:STUDY_NIGHT}, '
                         'close-up: the candle flame shivers as {sub:xiao} turns his head toward the screen, his '
                         'eyes going cold.')),
             Cut(text='王爷！妾身给王爷送个晚安！', speaker='su', duration=Seconds(3.5),
                 present=('su', 'xiao'),
                 action=('Medium two-shot, fixed camera: {sub:su} rises from behind the screen at frame left with '
                         'both hands raised above her head, a sheepish grin spreading as her eyes dart toward the '
                         'door; {sub:xiao} stands at the desk at frame right, half turned toward her, unmoving. '
                         'Only these two people in frame.')),
             Cut(text='深更半夜，翻本王的书房。', speaker='xiao', duration=Seconds(4.2),
                 present=('xiao', 'su'),
                 action=('Close-up over {sub:su}\'s blurred shoulder at the left edge of frame: {sub:xiao}\'s gaze '
                         'slides from the overturned chess pieces on the desk up to her face, his brow tightening.')),
             Cut(text='妾身家乡三代净面行当，王爷这脸的病根，一眼就看出！', speaker='su',
                 duration=Seconds(4.8), present=('su',),
                 action=('Close-up of {sub:su}, hands still half-raised, her eyes lighting up mid-panic as an idea '
                         'lands; she leans slightly forward, words tumbling out fast like a street hawker\'s '
                         'pitch.')),
         ),
         refs=('persona:XIAO_CARD', 'persona:SUX_CARD', 'scene:STUDY_NIGHT')),
    # ── G5（13.0s）晨起净面·澡豆危机｜厢房·晨｜嬷+苏（债2：验看死线）──
    Shot(id='G5', kind='talk', headcount='off',
         soundscape=('the side-chamber in bright morning, water sloshing in a copper basin, grainy powder '
                     'scrubbing on skin, close-miked room tone with an anxious morning rush'),
         cuts=(
             Cut(text='王妃，该净面了。王爷半个时辰后来验看。', speaker='liu', duration=Seconds(4.0),
                 present=('liu', 'su'),
                 action=('Vertical 9:16, the side-chamber in bright morning light exactly as shown in '
                         '{pic:ROOM_DAY}, medium two-shot at the vanity, fixed camera: the old housekeeper {sub:liu} '
                         'sets a small dish of dark grainy powder on the vanity at frame right; {sub:su} sits '
                         'slumped at the vanity at frame left, rubbing her eyes. Only these two people in frame.')),
             Cut(vo=True, speaker='su', text='这澡豆是拿去刷锅吗！我的脸都绷成鼓面了！',
                 duration=Seconds(4.5), present=('su',),
                 action=('Close-up on {sub:su} at the bronze mirror: she has just scrubbed her face with the grainy '
                         'powder, cheeks pulled tight and patched with dry white flakes; she pulls a stiff smile '
                         'and her cheeks barely move, lips pressed shut.')),
             Cut(text='一会儿王爷验看，您这张脸再病恹恹的，老奴可帮不上。', speaker='liu',
                 duration=Seconds(4.5), present=('liu', 'su'),
                 action=('Over {sub:su}\'s shoulder at the vanity: {sub:liu} wrings her hands behind her at frame '
                         'right, the tight flaky face filling the bronze mirror. Only these two people in frame.')),
         ),
         refs=('persona:LIU_CARD', 'persona:SUX_CARD', 'scene:ROOM_DAY')),
    # ── G6（10.0s）决断·双支装亮相｜厢房·晨｜苏（★商品首次出镜）──
    Shot(id='G6', kind='talk', headcount='off',
         soundscape=('the morning chamber, a cloth bundle dragged over the floor, two tubes clicking onto the '
                     'vanity table, close-miked room tone bursting with a jackpot excitement'),
         cuts=(
             Cut(text='对啊，我这不是有货吗！', speaker='su', duration=Seconds(2.5), present=('su',),
                 action=('Vertical 9:16, the morning chamber exactly as shown in {pic:ROOM_DAY}, medium shot at the '
                         'vanity. {sub:su} stares at her tight flaky face in the bronze mirror, then her eyes light '
                         'up and she smacks the vanity with her palm, speaking toward the mirror.')),
             Cut(duration=Seconds(3.0), present=('su',),
                 action=('Same chamber, camera tilting down to the vanity. {sub:su} drags a cloth bundle from under '
                         'the couch, digs out a pale sky-blue soft tube of cleansing cream, then pulls out a second '
                         'identical tube and sets the two side by side on the vanity, tube labels facing the '
                         'camera. Nobody speaks.')),
             Cut(vo=True, speaker='su', text='买一送一囤的双支装！穿越大礼包，可算开出来了！',
                 duration=Seconds(4.5), present=('su',),
                 action=('Close-up: {sub:su} cradles one tube in both hands like a gold ingot, rocking it proudly, '
                         'eyes shining, lips pressed shut.')),
         ),
         refs=('persona:SUX_CARD', 'prop:PROD', 'scene:ROOM_DAY')),
    # ── G7（12.0s）献宝·古人反应｜厢房·晨｜王+苏+嬷 ──
    Shot(id='G7', kind='talk', headcount='off',
         soundscape=('the morning chamber, a door swinging open, a tube passed between hands, a stifled old-woman '
                     'gasp, close-miked room tone with a comedic mutual suspicion'),
         cuts=(
             Cut(text='说。病根在哪。', speaker='xiao', duration=Seconds(3.0), present=('xiao', 'su'),
                 action=('Vertical 9:16, the morning chamber exactly as shown in {pic:ROOM_DAY}, medium two-shot '
                         'from the vanity side, fixed camera: the prince {sub:xiao} strides in through the door at '
                         'frame right and stops, his black-gold robe sweeping; {sub:su} springs up from the vanity '
                         'at frame left holding the sky-blue tube with both hands, presenting it forward. Only '
                         'these two people in frame.')),
             Cut(text='王爷请看——示例品牌洗颜霜，洗脸界的行家！', speaker='su', duration=Seconds(3.5),
                 present=('su', 'xiao'),
                 action=('Mid-shot: {sub:su} holds the tube out on both open palms, chin up with merchant '
                         'confidence; {sub:xiao} looks down at it, one brow lifting.')),
             Cut(text='此为何物？', speaker='xiao', duration=Seconds(3.0), present=('xiao',),
                 action=('Close-up: {sub:xiao} turns the tube over in his long fingers, squinting at the label, his '
                         'frown deepening.')),
             Cut(text='妖……妖物？！', speaker='liu', duration=Seconds(2.5), present=('liu',),
                 action=('Close-up of {sub:liu} at the door edge clapping a hand over her own mouth, backing half a '
                         'step, eyes bulging.')),
         ),
         refs=('persona:XIAO_CARD', 'persona:SUX_CARD', 'persona:LIU_CARD', 'prop:PROD', 'scene:ROOM_DAY')),
    # ── G8（13.0s）卖点连击·演示｜厢房·晨｜苏+王（★纯卖点段：泡沫/洗卸/不绷）──
    Shot(id='G8', kind='talk', headcount='off',
         soundscape=('the morning chamber, water flicked into a palm, dense foam whipping up, close-miked room '
                     'tone with a pitch-bright sales excitement'),
         cuts=(
             Cut(text='王爷你看这泡，绵得像云，毛孔里的脏东西，一拽就出来！', speaker='su',
                 duration=Seconds(4.5), present=('su', 'xiao'),
                 action=('Vertical 9:16, the morning chamber exactly as shown in {pic:ROOM_DAY}, close-up on '
                         '{sub:su}\'s hands over the basin: she squeezes a soybean-sized dab of cream onto her '
                         'palm, flicks in a splash of water and whips it into a dense cloud of fine foam piling '
                         'between her hands; she tilts the foam toward {sub:xiao} at frame right, her grin '
                         'stretching wide. Only these two people in frame.')),
             Cut(text='洗卸合一，脂粉水粉一搓就化，不用拿皂角死搓！', speaker='su', duration=Seconds(4.0),
                 present=('su', 'xiao'),
                 action=('Mid-shot: {sub:su} points at her own tightened flaky cheek, then at the foam in her palm, '
                         'demonstrating eagerly; {sub:xiao} in the foreground right looks down at the foam, jaw '
                         'set.')),
             Cut(text='洗完脸是软的，不绷——您自个儿试试？', speaker='su', duration=Seconds(4.5),
                 present=('su', 'xiao'),
                 action=('Two-shot: {sub:su} presses the tube into {sub:xiao}\'s hand, nudging it toward him with '
                         'curved crescent eyes; {sub:xiao} stares at the tube in his palm, hesitating, then glances '
                         'up at her.')),
         ),
         refs=('persona:SUX_CARD', 'persona:XIAO_CARD', 'prop:PROD', 'scene:ROOM_DAY')),
    # ── G9（13.5s）王爷试用·破防｜厢房·晨｜王+苏（……不绷）──
    Shot(id='G9', kind='talk', headcount='off',
         soundscape=('the morning chamber, water splashing in the copper basin, droplets dripping from a jaw, '
                     'close-miked room tone with a stunned quiet awe'),
         cuts=(
             Cut(duration=Seconds(3.0), present=('xiao', 'su'),
                 action=('Vertical 9:16, the morning chamber exactly as shown in {pic:ROOM_DAY}, medium shot at the '
                         'copper basin: {sub:xiao} bends over the basin working up a dense lather and washing his '
                         'face with stiff awkward strokes, water dripping from his jaw; {sub:su} tiptoes closer '
                         'behind him at frame left, leaning in to peek. Nobody speaks, only water splashing in the '
                         'basin. Only these two people in frame.')),
             Cut(text='……不绷。', speaker='xiao', duration=Seconds(4.0), present=('xiao',),
                 action=('Close-up: {sub:xiao} straightens up, water sliding down his jaw, and stares at his clean '
                         'clear reflection in the bronze mirror; his hand slowly rises to touch his own cheek, the '
                         'corner of his mouth twitching upward before he presses it flat.')),
             Cut(text='怎么样？滑得能溜蛐蛐吧！', speaker='su', duration=Seconds(3.0), present=('su', 'xiao'),
                 action=('Two-shot at the mirror: {sub:su} pops up beside the bronze mirror, waggling her brows at '
                         'his reflection; {sub:xiao} side-eyes her, water beading on his jawline.')),
             Cut(text='……尚可。', speaker='xiao', duration=Seconds(3.5), present=('xiao',),
                 action=('Close-up: {sub:xiao} turns his eyes away, forcing his face flat, though the corner of his '
                         'mouth twitches upward again and he presses it back down.')),
         ),
         refs=('persona:XIAO_CARD', 'persona:SUX_CARD', 'prop:PROD', 'scene:ROOM_DAY')),
    # ── G10（12.0s）拆台·交易成立｜厢房·晨｜苏+王 ──
    Shot(id='G10', kind='talk', headcount='off',
         soundscape=('the morning chamber, a sleeve wiped across wet hands, close-miked room tone turning to a '
                     'cool transactional stillness'),
         cuts=(
             Cut(text='治好王爷这张脸，换妾身一纸和离书，三日为期！', speaker='su', duration=Seconds(4.5),
                 present=('su', 'xiao'),
                 action=('Vertical 9:16, the morning chamber exactly as shown in {pic:ROOM_DAY}, two-shot at the '
                         'vanity: {sub:su} plants a hand on her hip and raises three fingers like closing a deal, '
                         'chin high; {sub:xiao} at frame right wipes his hands on the folded cloth, watching her. '
                         'Only these two people in frame.')),
             Cut(text='先治满三日。寿宴上本王的脸要是好着，和离书再谈。', speaker='xiao',
                 duration=Seconds(4.5), present=('xiao', 'su'),
                 action=('Mid-shot: {sub:xiao} folds the cloth over his arm, eyes level and unhurried as he sets '
                         'the term; {sub:su}\'s grin freezes half a beat, then snaps back.')),
             Cut(vo=True, speaker='su', text='试用期？我一个洗脸的，还带试用考核？',
                 duration=Seconds(3.0), present=('su',),
                 action=('Close-up of {sub:su}: her smile stays pinned on while her eyes have gone flat, lips still '
                         'curved, one small shoulder twitching.')),
         ),
         refs=('persona:SUX_CARD', 'persona:XIAO_CARD', 'scene:ROOM_DAY')),
    # ── G11（7.5s）三日后蒙太奇｜书房·晨｜王（broll 正片段：占主轴静音插片；timecard+whoosh×2）──
    Shot(id='G11', kind='broll', mute=True,
         soundscape=('a bright study in morning light, soft water splashes and fabric rustles, close-miked room '
                     'tone with a brisk fresh energy'),
         cuts=(
             Cut(duration=Seconds(3.0), present=('xiao',),
                 action=('Vertical 9:16, the bright study in morning light exactly as shown in {pic:STUDY_DAY}, '
                         'medium shot at the bronze standing mirror: {sub:xiao} whips up dense foam between his '
                         'palms and washes his face, his strokes brisk and practiced now. Nobody speaks, only water '
                         'splashing softly.')),
             Cut(duration=Seconds(2.5), present=('xiao',),
                 action=('Close-up: {sub:xiao} lifts his face to the bronze mirror - clean, fresh and matte, the '
                         'oily sheen gone - and runs two fingertips down his own jaw, giving a small approving '
                         'nod.')),
             Cut(duration=Seconds(2.0), present=('xiao',),
                 action=('Medium shot: {sub:xiao} slips the sky-blue tube into his sleeve, straightens his collar '
                         'and strides out of the study, robe hem snapping. Nobody speaks.')),
         ),
         refs=('persona:XIAO_CARD', 'prop:PROD', 'scene:STUDY_DAY')),
    # ── G12（13.5s）寿宴·打脸｜宫殿·日｜嬷+王+苏（债1 偿还）──
    Shot(id='G12', kind='talk', headcount='off',
         soundscape=('a grand palace gallery, silk drapes swaying, a crowd hushing mid-whisper, close-miked room '
                     'tone with a stunned ceremonial awe'),
         cuts=(
             Cut(text='都传王爷毁容，今日一看，这脸比谁都干净！', speaker='liu', duration=Seconds(3.5),
                 present=('liu', 'su'),
                 action=('Vertical 9:16, the grand palace gallery in daylight exactly as shown in {pic:PALACE_DAY}, '
                         'medium two-shot among the feast, fixed camera: the old housekeeper {sub:liu} leans close '
                         'to {sub:su}\'s ear at frame left, whispering fast behind a raised sleeve, eyes flicking '
                         'sideways; {sub:su} hides a smile behind her fan. Blurred guests and vermilion pillars '
                         'behind. Only these two people sharp in frame.')),
             Cut(text='本王这张脸，好不好，诸位不是都看见了。', speaker='xiao', duration=Seconds(5.5),
                 present=('xiao', 'su'),
                 action=('Medium shot: the prince {sub:xiao} stands at frame right with {sub:su} at frame left, '
                         'scanning the hushed gallery with a level unhurried gaze, his voice carrying flat and '
                         'clear; a beat of dead silence, blurred guests frozen mid-whisper in the background. Only '
                         'these two people sharp in frame.')),
             Cut(text='听见没？我家王爷的脸，本妃承包了。', speaker='su', duration=Seconds(4.5),
                 present=('su', 'xiao'),
                 action=('Close two-shot: {sub:su} loops her arm through {sub:xiao}\'s and leans in with a grin '
                         'splitting her face, whispering up at him; {sub:xiao} looks straight ahead, the tip of his '
                         'ear turning red. Only these two people in frame.')),
         ),
         refs=('persona:LIU_CARD', 'persona:XIAO_CARD', 'persona:SUX_CARD', 'scene:PALACE_DAY')),
    # ── G13（14.0s）回府·和离书反转｜回廊·日｜苏+王 ──
    Shot(id='G13', kind='talk', headcount='off',
         soundscape=('the vermilion corridor in daylight, lanterns swaying in the breeze, quick skirts brushing '
                     'stone steps, close-miked room tone with a giddy runaway energy'),
         cuts=(
             Cut(text='王爷，三日已满。和离书，拿来吧！', speaker='su', duration=Seconds(4.0),
                 present=('su', 'xiao'),
                 action=('Vertical 9:16, the vermilion corridor in morning light exactly as shown in '
                         '{pic:CORRIDOR_DAY}, medium two-shot on the walkway, fixed camera: {sub:su} at frame left '
                         'plants her palm out flat in front of {sub:xiao}, chin high, her other hand hidden behind '
                         'her back with fingers crossed; {sub:xiao} at frame right looks down at her open palm. Only '
                         'these two people in frame.')),
             Cut(text='拿去。', speaker='xiao', duration=Seconds(3.5), present=('xiao', 'su'),
                 action=('Mid-shot: {sub:xiao} draws a folded paper from his sleeve and places it on her palm; '
                         '{sub:su} snatches it open, her eyes going wide and bright.')),
             Cut(text='慢着，王府几十口人的脸，还等着本妃的铺子开张呢。', speaker='su',
                 duration=Seconds(4.0), present=('su', 'xiao'),
                 action=('Two-shot: {sub:su} spins on her heel, tucks the paper into her own sleeve and struts off '
                         'down the corridor at frame left, skirt swishing; {sub:xiao} watches her go, one brow '
                         'slowly arching.')),
             Cut(text='随她。', speaker='xiao', duration=Seconds(2.5), present=('xiao',),
                 action=('Close-up: {sub:xiao} lowers his head, a short quiet laugh rolling out of his chest, the '
                         'tip of his ear red as he turns to follow her.')),
         ),
         refs=('persona:SUX_CARD', 'persona:XIAO_CARD', 'scene:CORRIDOR_DAY')),
    # ── G14（11.0s）回收·排队赊货｜厢房·日｜嬷+苏（备用支=开店本钱）──
    Shot(id='G14', kind='talk', headcount='off',
         soundscape=('the side-chamber in afternoon light, abacus beads clicking fast, a small queue shuffling at '
                     'the door, close-miked room tone with a busy shop energy'),
         cuts=(
             Cut(text='王妃……老奴想赊一支，行吗？', speaker='liu', duration=Seconds(4.5),
                 present=('liu', 'su'),
                 action=('Vertical 9:16, the side-chamber in afternoon light exactly as shown in {pic:ROOM_DAY}, '
                         'medium shot from the vanity side, fixed camera: the old housekeeper {sub:liu} stands at '
                         'the doorway at frame right clutching a small money pouch, shuffling forward with an oily '
                         'ingratiating smile; behind her the doorway blurs with a small queue of maids each '
                         'holding a string of copper coins. {sub:su} sits at the vanity at frame left. Only these '
                         'two people sharp in frame.')),
             Cut(text='赊账免谈，铜钱现结——排队，叫号。', speaker='su', duration=Seconds(4.0),
                 present=('su', 'liu'),
                 action=('Mid-shot: {sub:su} lounges at the vanity, one brow up, flicking the abacus beads with her '
                         'eyes on the counting frame; the sky-blue tube sits dead center on the vanity like the '
                         'shop\'s crown jewel. {sub:liu} deflates at the doorway.')),
             Cut(vo=True, speaker='su', text='跑什么路啊，这儿就是我的金山！',
                 duration=Seconds(2.5), present=('su',),
                 action=('Close-up: {sub:su} flips the last abacus bead, her grin breaking loose, lips pressed shut '
                         'as her shoulders shake with a silent laugh.')),
         ),
         refs=('persona:LIU_CARD', 'persona:SUX_CARD', 'prop:PROD', 'scene:ROOM_DAY')),
    # ── G15（7.0s）下集钩·僵住｜厢房·日｜嬷+苏（record-scratch+epnext 压尾）──
    Shot(id='G15', kind='talk', headcount='off',
         soundscape=('the side-chamber, abacus beads slipping, a body stumbling in the doorway, close-miked room '
                     'tone with a sudden comedic freeze'),
         cuts=(
             Cut(text='王妃！宫里来人了——太后娘娘宣您进宫讲养脸之道！', speaker='liu',
                 duration=Seconds(4.0), present=('liu', 'su'),
                 action=('Vertical 9:16, the side-chamber in afternoon light exactly as shown in {pic:ROOM_DAY}, '
                         'medium two-shot, fixed camera: the old housekeeper {sub:liu} stumbles in through the '
                         'doorway at frame right, face drained white, both hands flailing; {sub:su} freezes '
                         'mid-flick at the vanity at frame left, one abacus bead slipping from her fingers. Only '
                         'these two people in frame.')),
             Cut(vo=True, speaker='su', text='进宫带货，这可是掉脑袋的买卖啊！',
                 duration=Seconds(3.0), present=('su',),
                 action=('Close-up: {sub:su} keeps her merchant grin while it slowly melts, her eyes drifting to '
                         'the doorway, the caught abacus bead rolling to a stop on the vanity.')),
         ),
         refs=('persona:LIU_CARD', 'persona:SUX_CARD', 'scene:ROOM_DAY')),
]

# ── FX：四个工单级自定义组件（全部源码在同目录 _fx.tsx）──
FX = [
    # 开场片名卡：雅致双行标题
    Fx(id='hook', kind='gufeng', tsx='vk-261012-1909-3efc_fx::GufengTitleCustom',
       start=shot_at('G1', 'start'), duration=Seconds(4.0),
       data={'text': '穿成冲喜弃妃第一夜', 'text2': '三天之内，卷款跑路！',
             'fontSize': 64, 'lineGap': 26, 'x': 360, 'y': 210, 'w': 555}),
    # 产品段标注×2：金属品名 + 逐字卖点块
    Fx(id='pop1', kind='metal', tsx='vk-261012-1909-3efc_fx::MetalNameCustom',
       start=word('G6', '双支装'), duration=Seconds(2.4),
       data={'text': '示例品牌·双支装', 'fontSize': 80, 'x': 405, 'y': 176, 'w': 524}),
    Fx(id='pop2', kind='sellpoint', tsx='vk-261012-1909-3efc_fx::BlockSellpointCustom',
       start=word('G8', '洗卸合一'), end=cut_at('G8', 2),
       data={'text': '洗卸合一', 'fontSize': 104, 'x': 368, 'y': 240, 'w': 385}),
    # 剧情内时间卡 + 结尾下集卡：印章卡片框
    Fx(id='tc', kind='seal', tsx='vk-261012-1909-3efc_fx::SealCardCustom',
       start=shot_at('G11', 'start'), duration=Seconds(1.8),
       data={'text': '三日后', 'sealText': '本集', 'showSeal': True,
             'fontSize': 104, 'x': 360, 'y': 202, 'w': 300}),
    Fx(id='epnext', kind='seal', tsx='vk-261012-1909-3efc_fx::SealCardCustom',
       start=shot_at('G15', 'start', Seconds(5.5)), end=shot_at('G15', 'end'),
       data={'text': '《弃妃她只想跑路》第1集\n下集：太后娘娘宣她\n进宫讲养脸之道',
             'sealText': '下集', 'showSeal': True,
             'fontSize': 46, 'x': 360, 'y': 236, 'w': 600}),
    # 去掉全片 watermark；必要的 AI 与剧情演绎标识用独立组件保留
    Fx(id='ai', kind='ai_banner_muse', start=shot_at('G1', 'start'), end=shot_at('G15', 'end'),
       data={}),
    Fx(id='drama-label', kind='jribbon', start=shot_at('G1', 'start'), end=shot_at('G15', 'end'),
       data={'text': '剧情演绎'}),
]

# ── 音效：峰值对齐锚点（vk lookup sfx 选库内件）────────────────────────────
SFX = [
]

# ── 项目参数 ──────────────────────────────────────────────────────────────
PROJECT = Project(
    cast=CAST,
    title='穿成冲喜弃妃，我用一支洗颜霜把冷面王爷拿捏了 #古风短剧 #洗颜霜 #剧情演绎',
    slug='弃妃洗颜霜-ep01',
    voice='native',                    # 短剧原声：对白 H3 逐镜原声，OS=vo 画外音
    shots=SHOTS,
    images=IMAGES,
    gen=GenPlan(seed_base=26101219, max_parallel=12,
                prompts=PromptBook(per_kind={'talk': f_talk},
                                   suffix='Each shot ends cleanly on the action described with a plain cut to the next shot.',
                                   music='non_diegetic_music: N/A')),
    fx=FX,
    sfx=SFX,
    # 字幕：全片底部白字黑描边；known_phrases=专名防 ASR 错
    subtitle=SubtitlePolicy(style='stroke', known_phrases=('示例品牌', '洗颜霜', '和离书', '太后寿宴', '冲喜',
                                           '双支装', '洗卸合一', '妖物'),
                            bottom=250,
                            line_pad=Seconds(0.12), min_line_dur=Seconds(0.5),
                            per_char_dur=Seconds(0.12)),
    # B 线口径：源片全长保留（不剪气口不加速），段尾圣域不剪
    edit=EditPlan(trim_edges=False, trim_breath=False),
    # 需要配乐时，用 AudioPlan(bgm=[...]) 接入获准使用的音乐。
    audio=AudioPlan(),
    render=RenderPlan(width=720, height=1280, fps=24, crf=16, workers=12),
    # 自定义特效的字体走 staticFile；assets/ 不随仓库分发，缺失时退回系统字体
    # 原自定义字体 assets/linhai-lishu.ttf 不在仓库里：去掉静态素材声明，特效会自动退回系统字体
    assets_root='',
)
