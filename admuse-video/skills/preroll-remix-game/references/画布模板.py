"""游戏前贴接原片：一段约10秒、四个cut，默认无参考图。
复制到宿主给出的画布路径，替换<>及全部结构占位台词/画面。
原片先切好；模型省略，使用默认模型。
只有用户指定图片或确需跨段一致性才引用其提供的必要参考。
"""
from videokit.model import (AudioPlan, BgmCue, Cast, Cut, EditPlan, Fx, Project,
                            RenderPlan, Seconds, Shot, SubtitlePolicy, shot_at)

TITLE = '<游戏名与本单作品名>'
SCENE = '<具体实体场景、陈设、光源和画风，英文>'
LEAD = '<主角年龄、脸型、发型、服装、体态，英文>'
OPP = '<对手年龄、脸型、发型、服装、体态，英文>'
L1 = '<障碍或代价，有依据才带数字，约14字>'
L2 = '<加码，约15字>'
L3 = '<已核实策略动作，约15字>'
L4 = '<交棒原片，不预告结果，约13字>'
BGM_ASSET = ''  # 可选：当前宿主实际可引用的纯器乐

CAST = (
    Cast(key='lead', name='主角', name_en='the lead', identity_block=LEAD,
         timbre='a low, urgent Mandarin voice with clear clipped words'),
    Cast(key='opp', name='对手', name_en='the opponent', identity_block=OPP,
         timbre='a loud impatient Mandarin voice, distinct from the lead'),
)
PREROLL = [
    Shot(id='S01', kind='talk', headcount='off',
         soundscape='<本场景环境声>',
         cuts=(
             Cut(text=L1, speaker='opp', cps=6.0, duration=Seconds(2.4),
                 action=f'In {SCENE}. The opponent, {OPP}, performs <可见障碍动作>; '
                        f'the lead, {LEAD}, reacts immediately in the same frame.'),
             Cut(text=L2, speaker='opp', cps=6.0, duration=Seconds(2.6),
                 action=f'In the same {SCENE}. Tighter two-shot: the same opponent '
                        'performs <加码动作>, the same lead responds visibly.'),
             Cut(text=L3, speaker='lead', cps=6.0, duration=Seconds(2.6),
                 action=f'In the same {SCENE}. Medium close-up of the same lead '
                        'performing <已核实的具体策略动作>.'),
             Cut(text=L4, speaker='lead', cps=6.0, duration=Seconds(2.2),
                 action=f'In the same {SCENE}. The same lead performs '
                        '<与后段首画面匹配的实体动作>, completing the visual handoff.'),
         )),
]
TAIL = [
    # 原片不剪辑时内容为整条原片
    Shot(id='A1', kind='talk', source='<实际后段素材引用>',
         voice='native', mute=False, subs=False, text='<选定范围的真实原文>'),
]
# 无人声后段改kind='broll', voice='silent'并删除text，保留mute=False。
AI_END = shot_at('S01', 'end')
FX = [
    Fx(id='drama', kind='jribbon', start=shot_at('S01', 'start'), end=AI_END,
       data={'text': '本片段为剧情演绎'}),
    Fx(id='ai', kind='ai_banner_muse', start=shot_at('S01', 'start'), end=AI_END, data={}),
]
BGM = [BgmCue(asset=BGM_ASSET, start='head', end=AI_END, level_dbfs=-26)] if BGM_ASSET else []
PROJECT = Project(
    title=TITLE, shots=[*PREROLL, *TAIL], images=[], cast=CAST, voice='native',
    fx=FX, sfx=[],
    audio=AudioPlan(keep_source_audio=True, bgm=BGM),
    edit=EditPlan(trim_breath=False, trim_edges=False, tail_policy='source'),
    subtitle=SubtitlePolicy(),
    render=RenderPlan(),
)
