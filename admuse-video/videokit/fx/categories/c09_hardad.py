"""特效类·硬广大字卡后期套 —— 美妆硬广线标准件"""
from __future__ import annotations

from ..registry import FxSpec, _s, category, register

category('hardad', '硬广大字卡后期套',
         '硬广后期标准件：顶部大字卡/竖排标签/商品横幅/抢购弹出/品名条/免责小字（默认色=样例原色）',
         group='card', tags=('硬广', '带货'))

# ── montage 套（参考片实测）────────────────────────────────────
register(FxSpec('topcard', 'overlay', group='text', tsx='fx/vk/hardadkit::Topcard',
                schema=_s(rows=(list, True,
                                '行列表（1080×1920 设计坐标）；每行必带 t 字段（chips 行 t 留空、chip 文字在 items）：'
                                'chips 行 {t:"", kind:chips, y, h, items:[{t,bg,fg}]} / '
                                'bar 行 {t, kind:bar, bg, fg, y, h, emph?:{t,bg,fg}} / '
                                'text 行 {t, kind:text, fg, y, h, stroke?}')),
                doc='顶部大字卡（痛点 chips 行 / 强调 bar 行 / 描边 text 行，逐行错峰 pop）：位置/字号/颜色全在 rows 数据里'
                    '（行级 bg/fg/emph 即定制入口，默认配色=样例原色）'),
          'hardad')
register(FxSpec('vertlabel', 'overlay', group='text', tsx='fx/vk/hardadkit::Vertlabel',
                schema=_s(t=(str, True, '竖排文字（如「路人采访」）'),
                           x=(int, False, '列中心 x @1080（默认 1010=样例右缘位）'),
                           y0=(int, False, '首字顶 y @1080（默认 701）'),
                           dy=(int, False, '字距 @1080（默认 62）'),
                           size=(int, False, '字号 @1080（默认 35）')),
                doc='竖排白字标签（右缘「路人采访」，白字黑影）：实测版式，位置/字号可配'),
          'hardad')
register(FxSpec('banner', 'overlay', tsx='fx/vk/hardadkit::Banner',
                schema=_s(rows=(list, True, '两行 [{v: 品名}, {v: 痛点串}]（白 32 / 黄 26，黑半透明圆角面板；每行必带 v 字段）'),
                           y=(int, False, '横幅顶 y @1080（默认 1650）')),
                doc='底部商品横幅（品名 + 痛点行，黑半透明面板白字+黄字）：实测版式'),
          'hardad')
register(FxSpec('rushpop', 'overlay', tsx='fx/vk/hardadkit::Rushpop',
                schema=_s(t=(str, True, '弹出文字（如「抢到啦」）'),
                           n=(int, False, '弹出个数（默认 3）'),
                           color=(str, False, '弹出颜色（默认 #ff7a1a，可定制）'),
                           pos=(list, False, '自定义位置 [{x,y}]（画幅比例 0–1，按序取用、超出个数循环；'
                                             '不给=J102 三位 0.18/0.42、0.55/0.55、0.32/0.68）')),
                doc='抢购弹出（×N 位置 150ms 错峰 pop，价格机制砸点）：J102 150ms stagger 实测；'
                    'pos 可把弹字摆进指定文字区（竖版花字区 y≈0.444–0.569）'),
          'hardad')
register(FxSpec('tinysub', 'overlay', group='caption', tags=('合规',), tsx='fx/vk/hardadkit::Tinysub',
                schema=_s(text=(str, True, '小字内容（如「使用效果因人而异」/数据宣称来源小字）'),
                           size=(int, False, '字号 @1080（默认 24；数据宣称来源小字 20）'),
                           y=(int, False, '文字顶 y @1080（默认 1580；1580 以内才在底部保留区之上）'),
                           align=(str, False, "'center'（默认）| 'right'（street 套右对齐，用 right）"),
                           right=(int, False, '右对齐时距右缘 @1080（默认 90）')),
                doc='免责小字（常驻/逐窗「使用效果因人而异」+ 数据宣称来源小字）：白字轻透明，center/right 两版合并'),
          'hardad')
register(FxSpec('timecard', 'overlay', group='text', tsx='fx/vk/hardadkit::Timecard',
                schema=_s(t=(str, True, '卡面文字'),
                           x=(int, False, '卡面中心 x @1080（默认 660）'),
                           y=(int, False, '卡面中心 y @1080（默认 1130）'),
                           size=(int, False, '字号 @1080（默认 84）')),
                doc='时间卡贴字（白卡=实拍道具、卡面零字；贴字=后期大字黑字）：留库件，终版未绑定仍可取用'),
          'hardad')
register(FxSpec('pipface', 'overlay', group='media', tsx='fx/vk/hardadkit::Pipface',
                schema=_s(src=(str, True, '脸图（vault 图 img:NAME 或相对路径）'),
                           x=(int, False, '窗左上 x @1080（默认 565）'),
                           y=(int, False, '窗左上 y @1080（默认 85）'),
                           size=(int, False, '圆窗直径 @1080（默认 490）'),
                           zoom=(float, False, '脸部放大倍数（默认 1=整图 cover；>1 启用聚焦）'),
                           fx=(float, False, '聚焦点 x（位图分数 0-1，默认 0.5）'),
                           fy=(float, False, '聚焦点 y（位图分数 0-1，默认 0.35）'),
                           ar=(float, False, '位图宽高比 w/h（默认 0.5625=9:16）'),
                           breath=(float, False, '呼吸最大缩放（默认 1.03）'),
                           border=(str, False, '圈环颜色（默认 #fff，可定制）'),
                           border_w=(int, False, '圈环粗 px @1080（默认 5）')),
                doc='PiP 脸窗（img URI + 呼吸缩放 + 白圈环）：25.0-29.3 大髻阿姨脸实测位',
                needs_assets=('src',)),
          'hardad')

# ── street 套（原片 0012-890ddda6 逐帧实测；竖排红金双条已另转正为 verttag）──
register(FxSpec('topclaim', 'overlay', group='text', tsx='fx/vk/hardadkit::Topclaim',
                schema=_s(l1=(str, True, '第一行（黄字黑描）'),
                           l2=(str, True, '第二行（白字红描）'),
                           size1=(int, False, '第一行字号 @1080（默认 84；原片实测 56@720）'),
                           size2=(int, False, '第二行字号 @1080（默认 104；原片实测 69@720）')),
                doc='顶部双行花字（对赌宣称句：黄字黑描 + 白字红描）：原片 26-35s 实测位，双行色固定（原片版式）'),
          'hardad')
register(FxSpec('nameplate', 'overlay', tsx='fx/vk/hardadkit::Nameplate',
                schema=_s(t=(str, True, '名牌文字（如「福建刘女士」）'),
                           y=(int, False, '卡顶 y @1080（默认 1088）'),
                           size=(int, False, '字号 @1080（默认 75）')),
                doc='街采白底黑字名牌（贴左缘，pop 入场）：原片 40-42.5s 实测版式'),
          'hardad')
register(FxSpec('yellowbar', 'overlay', group='text', tsx='fx/vk/hardadkit::Yellowbar',
                schema=_s(t=(str, True, '黄条大字（超画幅自动右裁切）'),
                           y=(int, False, '条顶 y @1080（默认 1233）'),
                           h=(int, False, '条高 @1080（默认 197）'),
                           size=(int, False, '字号 @1080（默认 107）')),
                doc='满幅黄条黑 900 溢出大字（原片屏上字装置，台词超画幅右裁切）：原片 40-42.5s 实测'),
          'hardad')
register(FxSpec('yellowsun', 'overlay', group='caption', tags=('字幕',), tsx='fx/vk/hardadkit::Yellowsun',
                schema=_s(t=(str, True, '黄字字幕文本（逐句）'),
                           y=(int, False, '字顶 y @1080（默认 1358）'),
                           size=(int, False, '字号 @1080（默认 72）')),
                doc='黄字黑描边底部字幕（原 VO 段逐句）：常规单已 vk SubtitlePolicy 接管，像素级复刻留用'),
          'hardad')
register(FxSpec('whitepill', 'overlay', group='caption', tags=('字幕',), tsx='fx/vk/hardadkit::Whitepill',
                schema=_s(t=(str, True, '胶囊文字'),
                           y=(int, False, '胶囊顶 y @1080（默认 1745）'),
                           size=(int, False, '字号封顶 @1080（默认 96；长句自动缩小防溢出）'),
                           bg=(str, False, '胶囊底色（默认 #fff；可定制，街采黄卡用 #ffd23e）'),
                           fg=(str, False, '文字色（默认 #111；可定制）')),
                doc='白胶囊黑字（原奶奶段逐句切换，字号逐句自适应）：常规单已 vk 字幕接管，像素级复刻留用；'
                    'bg/fg 换色可当街采金句卡（黄底黑字，y≈1350、size≈48）'),
          'hardad')
register(FxSpec('softpatch', 'overlay', group='media', tsx='fx/vk/hardadkit::Softpatch',
                schema=_s(x=(int, False, '补丁左上 x @1080（默认 0）'),
                           y=(int, False, '补丁左上 y @1080（默认 1196）'),
                           w=(int, False, '补丁宽 @1080（默认 905）'),
                           h=(int, False, '补丁高 @1080（默认 311）'),
                           blur=(int, False, '模糊半径 px @1080（默认 17）')),
                doc='软模糊补丁（backdropFilter 软焦带盖卡内烧字，径向 mask 羽化）：AI 重演烧字残留的兜底件',
                expose='none'),   #入口下线（expose='none'）：近 30 天零使用
          'hardad')
register(FxSpec('prodbanner', 'overlay', tsx='fx/vk/hardadkit::Prodbanner',
                schema=_s(l1=(str, True, '品名行'),
                           l2=(str, True, '备案号行'),
                           y=(int, False, '横幅顶 y @1080（默认 1708）'),
                           size1=(int, False, '品名字号 @1080（默认 71）'),
                           size2=(int, False, '备案号字号 @1080（默认 59）')),
                doc='底部品名+备案号横幅（深红渐变流光，全片常驻）：原片全程实测版式，色固定（原片版式）'),
          'hardad')

register(FxSpec('jtext', 'overlay', group='text', tags=('短剧',), tsx='fx/vk/hardadkit::Jtext',
                schema=_s(st=(str, True, '形态：topband|center|banner|nametag|toplabel|ts'),
                           text=(str, False, '主文字（center/banner/nametag/ts/toplabel；topband 可不给 l1/l2，按 text 首空格分两行）'),
                           l1=(str, False, 'topband 行1（黑字）'),
                           l2=(str, False, 'topband 行2（红字）'),
                           y=(int, False, '文字顶 y @1080（缺省按形态：center 1095 / banner 165 / topband 75 / toplabel 134）'),
                           size=(int, False, '字号 @1080（缺省按形态：center/banner 66 / nametag 54）'),
                           fill=(str, False, '填充色（默认 #FFE23A；banner line=1 默认白；可定制）'),
                           stroke=(str, False, '描边色（默认 #000；banner line=1 默认红 #E8262A；可定制）'),
                           line=(int, False, '仅 banner：1 = 白字红描形态（原片 line-1 版式）'),
                           align=(str, False, "仅 banner：'center'（默认）| 'left'")),
                doc='逐镜花字层（短剧段逐镜大字）：topband 顶部黄底通栏两行 / center 中央描边大字 / banner 描边横幅 / '
                    'nametag 人物身份牌（「N岁 …」=年龄+青胶囊身份条，否则蓝渐变人名牌）/ toplabel 左上小字 / ts 时间戳；'
                    '硬切无出入淡（原 job-local 口径）；fill/stroke 可定制，默认=样例原色'),
          'hardad')
register(FxSpec('jbar', 'overlay', tags=('短剧',), tsx='fx/vk/hardadkit::Jbar',
                schema=_s(line1=(str, True, '品名行（金字红双描边）'),
                           line2=(str, True, '副行（红字金双描边 + 红圆角框，框按文字自适应）'),
                           barTop=(int, False, '条顶 y @1080（默认 1738）'),
                           y1=(int, False, '品名行顶 y @1080（默认 1754）'),
                           size1=(int, False, '品名字号 @1080（默认 64）'),
                           y2=(int, False, '副行顶 y @1080（默认 1844）'),
                           size2=(int, False, '副行字号 @1080（默认 48）')),
                doc='底部品名条（全片常驻：白底 + 金字红双描边 + 红框副行按字自适应）：扮老妇原片实测，色固定（原片版式）',
                expose='none'),   # 下架：底部品名条与警示语位置重合，按生产默认要求不生成
          'hardad')
register(FxSpec('jribbon', 'overlay', group='caption', tags=('短剧', '合规'), tsx='fx/vk/hardadkit::Jribbon',
                schema=_s(text=(str, True, '警示文字（空格=断行，如「剧情演绎 效果因人而异」）'),
                           x=(int, False, '列中心 x @1080（默认 1035=样例右缘位）'),
                           y0=(int, False, '首字顶 y @1080（默认 470）'),
                           size=(float, False, '字号 @1080（默认 28.5；批次变体 16.5-28.5）'),
                           lh=(float, False, '行高 @1080（默认 37.5；批次变体 18.75-37.5）')),
                doc='右侧竖排「剧情演绎」警示语（短剧段窗口，合规必挂）：白字轻描边，逐字块堆叠'),
          'hardad')
register(FxSpec('jdisc', 'overlay', group='caption', tags=('合规',), tsx='fx/vk/hardadkit::Jdisc',
                schema=_s(text=(str, True, '声明小字（如「使用效果因人而异」）'),
                           y=(int, False, '文字顶 y @1080（默认 1580；1580 以内才在底部保留区之上）'),
                           size=(int, False, '字号 @1080（默认 30）'),
                           ai=(str, False, 'AIGC 声明小字（给了才渲染，左下）'),
                           aiX=(int, False, 'AIGC 文字左 x @1080（默认 24）'),
                           aiY=(int, False, 'AIGC 文字顶 y @1080（默认 1709）'),
                           aiSize=(int, False, 'AIGC 字号 @1080（默认 24）')),
                doc='常驻声明小字（「使用效果因人而异」居中 + 可选 AIGC 声明左下）：常规单 AI 标识优先 ai_banner_muse'),
          'hardad')

# ── 信息流口播广告包装件（adpack.tsx；1080×1920 设计坐标，按画幅宽缩放）──────
register(FxSpec('hotcorner', 'overlay', tsx='fx/vk/adpack::Hotcorner',
                schema=_s(t=(str, False, '角标字（默认「热卖」，≤2 字）'),
                          color=(str, False, '角标主色（默认 #D80C0B）')),
                doc='左上红色斜角标（「热卖」）：全片常驻，与 yellowtop 同挂时压在黄条左上'),
          'hardad')
register(FxSpec('yellowtop', 'overlay', group='text', tsx='fx/vk/adpack::Yellowtop',
                schema=_s(l1=(str, True, '第一行（品名或人群钩子）'),
                          l2=(str, False, '第二行（优惠/卖点）'),
                          bg=(str, False, '条底色（默认 #F9EA09 黄）'),
                          c2=(str, False, '第二行字色（默认黑，强调价格可给 #E23B2E）'),
                          h=(int, False, '条高 @1080（默认 276）'),
                          size=(int, False, '字号 @1080（默认 82）')),
                doc='顶部通栏黄条+黑字白描边双行：口播信息流常驻标题，替代 topcard 的另一种版式'),
          'hardad')
register(FxSpec('hookline', 'overlay', group='text', tsx='fx/vk/adpack::Hookline',
                schema=_s(l1=(str, True, '第一行（≤8 字）'),
                          l2=(str, False, '第二行（≤8 字）'),
                          top=(int, False, '顶 y @1080（默认 850，人物胸口）'),
                          size=(int, False, '字号 @1080（默认 99）'),
                          color=(str, False, '字色（默认 #F5E819）')),
                doc='口播钩子两行黄字黑描边：开场 2-3 秒压在人物胸口，写钩子原句'),
          'hardad')
register(FxSpec('idplate', 'float', tsx='fx/vk/adpack::Idplate',
                schema=_s(label=(str, True, '竖条栏目字（如「产品包装与规格介绍」，≤10 字）'),
                          title=(str, True, '两字小牌（如「讲解」「推荐」）'),
                          note=(str, False, '副标（≤4 字）'),
                          side=(str, False, 'left|right（默认 right，贴人物空侧）'),
                          x=(int, False, '左 x @1080'), y=(int, False, '顶 y @1080（默认 300）'),
                          lift=(int, False, '小牌相对竖条的顶偏移（默认 60）')),
                doc='蓝白竖排身份牌：讲解人出镜时贴在一侧，只写中性栏目，不写真实姓名、代言或职务'),
          'hardad')
register(FxSpec('prodcorner', 'overlay', group='media', tsx='fx/vk/adpack::Prodcorner',
                schema=_s(img=(str, True, '商品图路径'),
                          w=(int, False, '卡宽 @1080（默认按原图等比缩小，卡片最长边 330）'),
                          right=(int, False, '右边距 @1080（默认 45）'),
                          top=(int, False, '顶 y @1080（默认 1340，在字幕下方）')),
                doc='右侧白底商品图卡（整图不裁切）：口播人物镜头里常驻展示本品',
                needs_assets=('img',)),
          'hardad')

# ── 信息流素材花字（feedkit.tsx；广告素材逐帧实测，1080×1920 设计坐标）──────
_FEED_ROW_STYLES = ('redwhite', 'yellowred', 'redblock', 'greencard', 'redplain', 'bluegold')


def _check_feedtitle(d: dict) -> list[str]:
    out = []
    for i, r in enumerate(d.get('rows') or [], 1):
        if not isinstance(r, dict):
            out.append(f'第 {i} 行要写成 {{t, style}}')
            continue
        for key in ('style', 'style2'):
            st = r.get(key)
            if st is not None and st not in _FEED_ROW_STYLES:
                out.append(f'第 {i} 行的 {key}={st!r} 不存在，只能用 {"、".join(_FEED_ROW_STYLES)}')
    return out


register(FxSpec('feedtitle', 'overlay', group='text', tsx='fx/vk/feedkit::Feedtitle',
                schema=_s(rows=(list, True, '1-2 行 [{t, style, size?, fire?}]；style: redwhite 红字白描边 / '
                                            'yellowred 黄字红描边（fire=True 加火焰）/ redblock 红底金字 / '
                                            'greencard 白卡绿字 / redplain 红字白描边无底 / bluegold 黄字蓝描边；'
                                            '一行两段不同样式再加 t2 与 style2（如前半 bluegold 人群、后半 redwhite 福利）'),
                          top=(int, False, '顶 y @1080（默认 70）'),
                          gap=(int, False, '行距 @1080（默认 14）'),
                          keep=(bool, False, '常驻不淡出（全片标题用）')),
                doc='信息流顶部大标题（广告素材实测六种行样式）：品名/人群/优惠一两行，全片常驻或前几秒',
                check=_check_feedtitle),
          'hardad')
register(FxSpec('feedpill', 'overlay', group='text', tsx='fx/vk/feedkit::Feedpill',
                schema=_s(t=(str, True, '一句钩子（≤11 字）'), top=(int, False, '顶 y @1080（默认 40）'),
                          size=(int, False, '字号 @1080（默认 100）'), bg=(str, False, '胶囊底色（默认 #FE0506）'),
                          keep=(bool, False, '常驻不淡出')),
                doc='通栏红胶囊黄字黑描边（「看看自家墙上是不是空的」实测）：顶部钩子句'),
          'hardad')
register(FxSpec('feedtape', 'overlay', group='text', tsx='fx/vk/feedkit::Feedtape',
                schema=_s(t=(str, True, '一句标题（≤10 字）'), top=(int, False, '顶 y @1080（默认 110）'),
                          size=(int, False, '字号 @1080（默认 108）'), bg=(str, False, '胶带色（默认 #EEDF47）'),
                          keep=(bool, False, '常驻不淡出')),
                doc='黄色撕纸胶带白字黑描边（如「日常牙膏怎么选」）：讲解类标题，常与 feedbeads 上下搭配'),
          'hardad')
register(FxSpec('feedbeads', 'overlay', group='text', tsx='fx/vk/feedkit::Feedbeads',
                schema=_s(t=(str, True, '一句副标题（≤10 字）'), top=(int, False, '顶 y @1080（默认 280）'),
                          size=(int, False, '字号 @1080（默认 92）'), keep=(bool, False, '常驻不淡出')),
                doc='每字一颗红圆底米白字（讲解类副标题实测）：讲解类副标题'),
          'hardad')
register(FxSpec('feedpanel', 'overlay', group='text', tsx='fx/vk/feedkit::Feedpanel',
                schema=_s(lines=(list, True, '2-4 行字符串；第一行白字，其余黄字'),
                          top=(int, False, '顶 y @1080（默认 520）'), size=(int, False, '字号 @1080（默认 92）'),
                          keep=(bool, False, '常驻不淡出')),
                doc='半透明灰底板多行白/黄字黑描边（「大家别睡了/起来抢…」实测）：开场 2-4 秒的大段钩子'),
          'hardad')
register(FxSpec('feedbadge', 'overlay', group='text', tsx='fx/vk/feedkit::Feedbadge',
                schema=_s(t=(str, True, '一个短卖点或服务（≤8 字，如「到手6大袋」）'),
                          top=(int, False, '顶 y @1080（默认 300）'), size=(int, False, '字号 @1080（默认 78）'),
                          keep=(bool, False, '常驻不淡出')),
                doc='红渐变白边胶囊「· 文字 ·」（「· 30天正装试用 ·」实测）：标题下方的权益短句'),
          'hardad')
