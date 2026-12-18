"""特效类·花字/强调 —— 关键词花字、点题大字、能力 chips、氛围小特效。"""
from __future__ import annotations

from ..registry import FxSpec, _s, category, register

category('word', '花字/强调', '关键词花字、点题大字、标注装置、能力 chips、氛围小特效', group='text', tags=('花字',))

register(FxSpec('popword', 'overlay', tsx='j048/screens_ch6::WordPop48',
                schema=_s(text=(str, True, '花字内容（≤8 字为宜；word() 词锚对位台词重音）'),
                   strong=(bool, False, 'False=顶部轻划（默认）；True=下置重锤大划线')),
                doc='关键词强调花字：荧光笔划线样式（白字黑描边叠手绘黄 marker 划带），'
                    '弹入过冲→静止→硬切消失；与字幕行完全同文且盖住该行 >70% 时段时，'
                    '该行字幕 compile 自动不显示（SubtitlePolicy.suppress_dup_flower）。'
                    '旧名 wordpop 已下架，经 ALIASES 归一到这里（旧画布仍可编可渲）'),
          'word')
register(FxSpec('ringpulse', 'overlay', group='media', tags=('氛围',), tsx='j048/overlays::RingPulse48',
                schema=_s(x=(int, False, '环中心 x（源片像素，不给=居中）'),
                           y=(int, False, '环中心 y（源片像素，不给=居中）'),
                           color=(str, False, '环色 hex（不给=#E5B54B 暗金；红环给 #E53935）')),
                doc='同心环脉冲：关键句头侧扩散环，色可调（缺省=零漂移）',
                expose='none'),   #入口下线（expose='none'）：保留以兼容旧画布
          'word')
register(FxSpec('dashmark', 'overlay', group='media', tags=('标注',), tsx='fx/vk/dashmark::Dashmark',
                schema=_s(shape=(str, False, 'W（双平滑谷软支撑，默认）| circle | ellipse（手绘椭圆）| underline | box'),
                           x=(int, False, '标注中心 x px（不给=画面中）'),
                           y=(int, False, '标注中心 y px（不给=偏下 55%）'),
                           w=(int, False, '标注宽 px（默认 420；ellipse 高另走 h）'),
                           h=(int, False, 'ellipse 高 px（默认 = w；仅 ellipse 用）'),
                           color=(str, False, '线色（默认 #FFFFFF；红圈给 #E53935）'),
                           width=(int, False, '线宽 px（默认 7）'),
                           dash=(int, False, '虚线段长 px（默认 26；0=实线，ellipse 缺省即实线）'),
                           draw=(int, False, '描画生长帧数（默认 10；0=首帧即全形）'),
                           fade=(int, False, '尾部淡出帧数（默认 0=硬切）'),
                           label=(str, False, '线右上角文字标签（可选）')),
                doc='矢量标注：W/circle/ellipse/underline/box 五形（ellipse=手绘摆动+实线描画生长+尾叠头），'
                    '几何全走数据 → 像素级对齐改数据不改组件',
                expose='none'),   #入口下线（expose='none'）：保留以兼容旧画布
          'word')
register(FxSpec('checkcard', 'overlay', group='card', tsx='fx/vk/checkcard::Checkcard',
                schema=_s(title=(str, True, '卡标题'),
                           rows=(list, True, '打勾行 rows=[{v}]（每行=一条承诺，依次打勾）'),
                           top=(int, False, '卡顶距顶 px（不给=垂直居中）'),
                           w=(int, False, '卡宽 px（默认 560）'),
                           check=(str, False, '勾色 hex（默认 #2FA35C 绿）')),
                beats=('r1', 'r2', 'r3', 'r4', 'r5', 'r6'),
                doc='承诺逐项打勾卡：行依次出现+勾号 pop，克制；'
                    'beats r1..r6=各行打勾时机（词锚对位各承诺项说出点）'),
          'word')


def _check_notecard(d: dict) -> list[str]:
    errs = []
    if d.get('mark', '') not in ('', 'circle', 'wave', 'line'):
        errs.append(f"notecard 的 mark={d['mark']!r} 不认识：只能是 'circle'（笔圈）、'wave'（波浪线）、'line'（直线），不画就不写")
    if d.get('hlColor', 'yellow') not in ('yellow', 'pink'):
        errs.append(f"notecard 的 hlColor={d['hlColor']!r} 不认识：只能是 'yellow' 或 'pink'")
    if d.get('font', 'hand') not in ('hand', 'sans'):
        errs.append(f"notecard 的 font={d['font']!r} 不认识：只能是 'hand'（手写）或 'sans'（黑体）")
    if len(d.get('rows') or []) > 3:
        errs.append('notecard 的清单最多 3 条，多出来的不会显示；更长的清单改用 checkcard')
    kw = d.get('keyword')
    if kw and kw not in str(d.get('title', '')) + str(d.get('body', '')):
        errs.append(f'notecard 的 keyword={kw!r} 不在 title/body 里，荧光笔和圈线不会出现；'
                    '改成主行或副行里原样出现的词')
    return errs


register(FxSpec('notecard', 'overlay', group='card', tags=('标注', '纸感'), tsx='fx/vk/notecard::Notecard',
                schema=_s(title=(str, True, '主行（手写逐字写出，≤10 字为宜）'),
                          body=(str, False, '副行（写在主行下，节拍 line2 对位说出点；给了 rows 时不显示）'),
                          keyword=(str, False, '重点词：须原样出现在 body（优先）或 title 里，荧光笔与 mark 都画在它身上'),
                          mark=(str, False, "重点词上的手绘笔迹：'circle' 笔圈 | 'wave' 波浪线 | 'line' 直线（不写=不画）"),
                          hl=(bool, False, '荧光笔底色（默认 True）'),
                          hlColor=(str, False, "荧光笔色 'yellow'（默认）| 'pink'"),
                          rows=(list, False, '清单 rows=[{v}]，2–3 条，逐条打勾（节拍 r1/r2/r3 对位各条说出点）'),
                          size=(int, False, '主行字号 px @1080（默认 96；超宽自动收缩）'),
                          bodySize=(int, False, '副行/清单字号 px @1080（默认主行的 0.85）'),
                          font=(str, False, "'hand' 手写（默认）| 'sans' 黑体"),
                          tape=(bool, False, '纸顶胶带（默认 True）'),
                          x=(int, False, '纸心 x px @1080（默认 540 居中）'),
                          y=(int, False, '纸心 y px @1080（默认 330；口播镜头放胸口 ≥1480，别盖脸）')),
                beats=('line2', 'r1', 'r2', 'r3'),
                check=_check_notecard,
                doc='横线纸笔记卡：米白横线纸+胶带，手写体逐字写出，重点词荧光笔扫过再画圈/波浪线，'
                    '或 2–3 条清单逐条打勾——科普片关键词标注，一片可多次复用；'
                    '纸宽跟字走；beats line2/r1..r3 用 word() 对位口播'),
          'word')
register(FxSpec('blockhook', 'overlay', group='text', tags=('钩子',), tsx='fx/vk/blockhook::Blockhook',
                schema=_s(l1=(str, True, '第一行（≤6 字为宜）'),
                          l2=(str, False, '第二行（第一行写完接着出）'),
                          size=(int, False, '字号 px @1080（默认 102；超宽自动收缩）'),
                          size2=(int, False, '第二行字号（默认同 size）'),
                          c1=(str, False, '第一行字色（默认 #FFFFFF）'),
                          c2=(str, False, '第二行字色（默认 #C1582E）'),
                          bg1=(str, False, '第一行色块（默认 #C1582E 赭红）'),
                          bg2=(str, False, '第二行色块（默认 #FBE8D3 米白）'),
                          y=(int, False, '两行整体中心 y px @1080（默认 375，压画面顶部）')),
                doc='色块钩子标题：顶部两行，圆角色块先横擦铺开、字再逐个落下，第二行接第一行——'
                    '开场反常识结论，压在天空/墙面等空白区；配色跟画面主色走'),
          'word')
register(FxSpec('halochips', 'overlay', tsx='cards/DataHalo::HaloChips',
                schema=_s(label=(str, True, 'chips 行左侧标签'),
                           items=(list, True, 'chips 列表 items=[{t,icon,at}]，at=相对事件起的出现帧（静态数）')),
                doc='能力 chips 行：左侧标签+图标 chip 逐个出现',
                expose='none'),   #入口下线（expose='none'）：不上资产架/explain 索引，旧工单与样本仍可编译渲染
          'word')
register(FxSpec('epbanner', 'overlay', tsx='fx/vk/epbanner::EpBanner',
                schema=_s(text=(str, True, '横幅文本'),
                           dy=(int, False, '垂直偏移 px（画布绝对坐标；负=上移，默认 0；'
                                          '横幅默认位与字幕带重合时错开用）')),
                doc='时空横幅：黑色半透明圆角条（890×120 @1080 基准，随画布宽等比缩放），'
                    '暖白黑体 em51+字距 5；单行 nowrap（长文由 FX.textwidth 拦）；'
                    '+dy 偏移旋钮，花字压字幕 = FX.overlap ERROR'),
          'word')
register(FxSpec('epaside', 'overlay', tsx='fx/vk/epaside::EpAside',
                schema=_s(text=(str, True, '旁白文本')),
                doc='旁白小字：白字细黑描边单行（em44 @1080 基准，随画布宽等比缩放）'),
          'word')

register(FxSpec('kinetic', 'overlay', tags=('逐字',), tsx='fx/vk/kinetic::Kinetic',
                schema=_s(text=(str, True, '花字内容（逐字入场，≤10 字为宜）'),
                          size=(int, False, '基准字号 px @1080（默认 104；按字数自动收缩，下限 48）'),
                          color=(str, False, '字色（默认 #FFFFFF）'),
                          stroke=(str, False, '描边色（默认 #1A1410 墨黑）'),
                          top=(int, False, 'y 位 px @1080 基准（默认 620）'),
                          stagger=(int, False, '每字入场间隔帧（默认 3；1-2=急促，5+=慢条斯理）'),
                          rise=(int, False, '上抛高度 px（默认 46）'),
                          rot=(int, False, '落定旋转幅度 度（默认 8；0=不旋）'),
                          glow=(str, False, '外发光色 hex（可选，给了就带光晕）'),
                          fade=(int, False, '尾淡出帧（默认 4；0=硬切）')),
                doc='逐字蹦出花字：每字独立 spring 错峰入场（放大过冲+上抛落下+轻旋回正），'
                    '有节奏感——卡 BGM 鼓点/口播重音逐字砸；'
                    '与 popword（整句荧光笔划重点）形态互补，出处=美妆教程类样本「这4步」'),
          'word')
register(FxSpec('neonword', 'overlay', tsx='fx/vk/neonword::Neonword',
                schema=_s(text=(str, True, '花字内容（≤10 字为宜，单行 nowrap）'),
                          size=(int, False, '基准字号 px @1080（默认 110；按字数自动收缩，下限 46）'),
                          color=(str, False, '字面色（默认 #FFFFFF）'),
                          glow=(str, False, '霓虹光色（默认 #FF4FA3 粉；青给 #38E8FF，金给 #FFD24D）'),
                          stroke=(str, False, '细描边色（默认半透明白）'),
                          top=(int, False, 'y 位 px @1080 基准（默认 560）'),
                          breathe=(bool, False, 'True/缺省=驻留光晕呼吸；False=恒定光晕'),
                          fade=(int, False, '尾淡出帧（默认 6）')),
                doc='霓虹发光花字：弹入时光晕由大收束+驻留正弦呼吸，暗底画面上最出挑——'
                    '情绪峰值/产品名/心动时刻；出处=美妆教程类样本「挚爱」粉色外发光'),
          'word')
register(FxSpec('varietyword', 'overlay', tsx='fx/vk/varietyword::Varietyword',
                schema=_s(text=(str, True, '花字内容（≤8 字为宜，单行 nowrap）'),
                          size=(int, False, '基准字号 px @1080（默认 118；按字数自动收缩，下限 52）'),
                          c1=(str, False, '渐变上色（默认 #FFE9A8 浅金）'),
                          c2=(str, False, '渐变下色（默认 #FF8A1E 橙）'),
                          stroke=(str, False, '厚描边色（默认 #1B1206）'),
                          depth=(int, False, '立体延伸层数（默认 7；越大越厚重）'),
                          top=(int, False, 'y 位 px @1080 基准（默认 420）'),
                          side=(str, False, "'left'|'center'（默认）|'right' 横向对齐"),
                          tilt=(int, False, '驻留倾角 度（默认 -3）'),
                          fade=(int, False, '尾淡出帧（默认 0=硬切）')),
                doc='综艺体立体花字：渐变字面+厚黑描边+硬立体延伸块，弹入带大角度回正——'
                    '短视频「视觉锤」默认语法；与 goldbevelhook（暗调章节级金标题）气质用途都不同；'
                    '出处=美妆教程类样本「顶流」「这4步」'),
          'word')
register(FxSpec('stampword', 'overlay', tsx='fx/vk/stampword::Stampword',
                schema=_s(text=(str, True, '花字内容（≤8 字为宜，单行 nowrap）'),
                          size=(int, False, '基准字号 px @1080（默认 120；按字数自动收缩，下限 50）'),
                          color=(str, False, '字面色（默认 #FFFFFF）'),
                          stroke=(str, False, '描边色兼冲击环色（默认 #B3120F 暗红）'),
                          bg=(str, False, '字底板色（可选；给了就是色块盖章）'),
                          top=(int, False, 'y 位 px @1080 基准（默认 500）'),
                          impact=(int, False, '落定帧（默认 6）——词锚对齐时让 start 提前 impact 帧，'
                                              '砸中瞬间正好压重音'),
                          ring=(bool, False, 'True/缺省=落定放冲击环；False=只砸字'),
                          shake=(int, False, '余震幅度 px（默认 14；0=不抖）'),
                          fade=(int, False, '尾淡出帧（默认 4）')),
                doc='盖章砸字：巨大虚影自上砸下（scale 3→1+blur 收束）→ 落定余震衰减+冲击环扩散——'
                    '单点爆发，用在反转/揭晓/结论那一帧；配 speedline 同帧效果最冲'),
          'word')
register(FxSpec('promofire', 'overlay', tsx='fx/vk/promofire::Promofire',
                schema=_s(l1=(str, True, '火焰大字文本（单行，如：厂家直销 13.9元5斤包邮）'),
                           brand=(str, False, '左上品牌字（不给=不显示品牌行）'),
                           seal=(str, False, '品牌字右侧小方印字（默认 食；空串=隐藏）'),
                           y=(int, False, '大字顶 y（720 口径），默认 96'),
                           size=(int, False, '字号（720 口径），默认 56')),
                doc='火焰描边促销大字+左上品牌角标：深红外描+橙中描+黄芯三叠、微斜——'
                    '带货口播段后半的主打句卡（价格/规格一口吠）；'
                    '出处=带货口播长片 job-local 转正'),
          'word')
