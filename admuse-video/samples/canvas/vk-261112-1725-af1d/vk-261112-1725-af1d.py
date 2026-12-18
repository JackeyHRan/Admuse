# 跑法：① vk submit/collect 生成素材 → ② python3 admuse-video/samples/tools/prepare_sample.py 本画布 → ③ vk render 本画布（跑法见 admuse-video/samples/HOWTO.md）
from videokit.model import (AudioPlan, BgmCue, Cast, Cut, EditPlan, Fx, GenPlan, Project,
                            PromptBook, RenderPlan, Seconds, Shot, SubtitlePolicy, shot_at)

JOB = ''
TITLE = '快乐消消乐-洗碗赌局'

SCENE = ('one fixed corner of a bright living room, hard afternoon sunlight coming in from the window '
         'behind the grey fabric sofa on the right, a plain white wall, a light marble-top coffee table '
         'between the two of them, the clear plastic grid tray in the middle of the table filled with '
         'candy blocks in six colours (red, yellow, green, blue, purple, orange) occupying most of the '
         'grid cells, a small glass bowl beside the tray, realistic photography, handheld feel')

LEAD = ('an East Asian woman in her mid twenties, long dark hair in a high ponytail, a fitted white '
        'short-sleeve tee and light grey joggers, sitting on the floor at the table, sharp confident '
        'expression')

OPP = ('an East Asian man in his late twenties, short black hair, a black short-sleeve shirt, sitting '
       'across the table from her, cocky grin')

L1 = '谁先消掉一整排，输的洗碗。'
L2 = '我先把这颗换走，你先看着。'
L3 = '偷换的糖不算，我放回来。'
L4 = '一划，整排没了，洗碗吧你。'

ACTIONS = [
    ('Across the table, a medium handheld shot at one fixed camera angle: the woman, ' + LEAD + ', slaps '
     'both palms on the marble tabletop and shoves the filled clear grid tray toward him, chin up; the '
     'man, ' + OPP + ', leans back and laughs. The tray between them holds candy blocks in six colours '
     'filling most of its grid. Camera pushes in fast with a small shake.'),
    ('The same living room corner, the same hard sunlight from the window on the right, the same white '
     'wall and grey sofa behind, the same two people in the same clothes, the same camera angle across '
     'the table: the same man in the black short-sleeve shirt darts his hand in, pinches one '
     'lemon-yellow candy block out of the full tray and hides it in his fist while his other hand opens '
     'flat with a cocky grin. Camera whips quickly to him.'),
    ('The same living room corner, the same sunlight, the same two people, a fast close-up over the '
     'tray: the same woman grabs his wrist, pries his fingers open, picks that lemon-yellow candy block '
     'out of his palm and drops it back into the tray, and four lemon-yellow candy blocks snap together '
     'into one straight line in the middle of the full multicoloured tray. Camera jolts in and holds.'),
    ('The same living room corner and sunlight, a close-up from just above the tray: her flat palm '
     'sweeps hard along that yellow line, the four yellow candy blocks fly off the tray into the glass '
     'bowl beside it and four empty square cells appear in the middle of the tray while every other '
     'coloured block stays in place; she jabs a finger at him. Camera snaps down and holds.'),
]

CAST = [
    Cast(key='lead', name='女生', name_en='the woman in the cream sweater', identity_block=LEAD,
         timbre='a light curious young Mandarin voice'),
    Cast(key='opp', name='男生', name_en='the man in the white sweatshirt', identity_block=OPP,
         timbre='a warm playful young Mandarin voice'),
]

PREROLL = Shot(
    id='S01', kind='talk', voice='native', headcount='off',
    soundscape=('Quiet sunny living room: a soft breeze outside, small plastic candy blocks clicking '
                'and sliding in a tray, a fingertip tapping the table, a short bright pop and rattle of '
                'blocks as one row bursts out of the tray, then soft laughter.'),
    cuts=tuple(Cut(text=text, speaker=speaker, action=action, cps=6.0, duration=Seconds(seconds))
               for text, speaker, action, seconds in zip(
                   [L1, L2, L3, L4], ['lead', 'opp', 'lead', 'opp'],
                   ACTIONS, [2.4, 2.6, 2.6, 2.2])),
)

TAIL = Shot(action=('Same bright living room corner with hard afternoon sunlight through the window, the same two people at the marble-top coffee table: the woman slides one finger across the clear grid tray and a whole row of candy blocks bursts out with a short bright pop, the tray rattles on the tabletop, both lean in over the board, fixed handheld medium angle, soft laughter at the end'), id='A1', kind='broll', 
            voice='silent', mute=False, subs=False)

AI_END = shot_at('S01', 'end')
FX = [Fx(id='drama', kind='jribbon', start=shot_at('S01', 'start'), end=AI_END,
         data={'text': '本片段为剧情演绎'}),
      Fx(id='ai', kind='ai_banner_muse', start=shot_at('S01', 'start'), end=AI_END, data={})]

PROJECT = Project(
    title=TITLE, assets_root=JOB, lang='zh', images=[], cast=CAST, voice='native',
    gen=GenPlan(prompts=PromptBook(soundscape=PREROLL.soundscape, music='N/A')),
    shots=[PREROLL, TAIL], fx=FX, sfx=[],
    audio=AudioPlan(keep_source_audio=True, bgm=(
        BgmCue(asset='bgm_mysql_992b3a53-92c8-4c8d-8204-8ae02ec611b7',
               start='head', end=AI_END, level_dbfs=-28, fade_in=0.15, fade_out=0.25),)),
    edit=EditPlan(trim_breath=False, trim_edges=False, tail_policy='source'),
    subtitle=SubtitlePolicy(style='stroke_hard', max_chars=12, font_size=42, bottom=400),
    render=RenderPlan(width=720, height=1280, fps=24),
)
