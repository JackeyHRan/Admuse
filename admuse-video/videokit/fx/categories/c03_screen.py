"""特效类·全屏数据屏 —— 骨架先行+逐行对位说出点的数据/机制/对比/等级屏"""
from __future__ import annotations

from ..registry import FxSpec, _s, category, register

category('screen', '全屏数据屏', '骨架先行+逐行对位说出点的数据/机制/对比/等级屏', group='screen',
         tags=('数据', '知识'))

register(FxSpec('infoscreen', 'full', tsx='fx/vk/infoscreen::Infoscreen',
                schema=_s(preset=(str, True, '版式名（screen_ch1..8 对应的预设名，决定骨架与消费哪个行字段）'),
                   title=(str, False, '标题'),
                   en=(str, False, '英文小字'),
                   bg=(str, False, '底图'),
                   rows=(list, False, '内容行（preset 决定结构；行内元素必须是对象，禁裸字符串）'),
                   footer=(str, False, '脚注'),
                   nodes=(list, False, '节点类 preset 用'),
                   cols=(list, False, '列类 preset 用'),
                   steps=(list, False, '步骤类 preset 用'),
                   affine=(bool, False, '仿射伪 3D+慢推（家规 044：只给全屏数据屏；浮卡/chip/字幕一律平面）'),
                   angle=(int, False, '仿射角度（配 affine）'),
                   tilt=(float, False, '仿射倾角（配 affine）'),
                   drift=(bool, False, '2D 缓慢漂移（有 bg 图时效果最明显）'),
                   footer_bottom=(int, False, '脚注底距 px，默认 180（会撞字幕 bottom 170 时抬高）')),
                beats=('r1', 'r2', 'r3', 'r4', 'r5', 'r6', 'hit', 'one', 'model', 'capcut',
                       'seed', 'chip', 'done', 'c1', 'c2', 'c3', 'c4', 'p1', 'p2', 'p3', 'fuel'),
                doc='通用信息屏：骨架先行+逐行对位说出点（preset 决定骨架与行字段，一段话讲机制/数据时用）',
                fullscreen=True, needs_assets=('bg',),
                expose='none'),   #入口下线（expose='none'）：保留以兼容旧画布
          'screen')
register(FxSpec('cameraman', 'full', tsx='j048/screens_ch2::CameramanCard',
                schema=_s(pos=(str, False, '双栏布局位（默认内置）'),
                           eyebrow=(str, True, '眉标 EN 小字'),
                           title=(str, True, '卡标题'),
                           box1Label=(str, True, '上盒（灰）标签'),
                           box1r1=(str, True, '上盒行 1'),
                           box1r2=(str, True, '上盒行 2'),
                           box2Label=(str, True, '金盒标签'),
                           box2Rows=(list, True, '金盒三行 box2Rows=[str,str,str]'),
                           box2Foot=(str, True, '金盒收尾句')),
                beats=('at2', 'r1', 'r2', 'c1', 'c2', 'c3', 'c4'),
                doc='双栏对照屏（灰盒 vs 金盒）：上盒两行+金盒三行逐张落位；'
                    'r1/r2=左栏两行说出点，at2/c1..c4=右栏三卡+第二栏说出点',
                fullscreen=True, expose='none'),   #入口下线（expose='none'）：近 30 天仅 复刻样例在用（2 单，25 天前）
          'screen')
register(FxSpec('catalog', 'full', tsx='cards/CatalogCards::CatalogCards',
                schema=_s(rows=(list, True, '堆叠卡 rows=[{t,sub,at}]，at=相对帧；items 类字段必须是对象（裸字符串渲成空框）'),
                           top=(int, False, '卡区距顶 px')),
                doc='策略目录堆叠屏：堆叠卡逐张落位（一段话列多条策略/条目时用）',
                fullscreen=True, expose='none'),   #入口下线（expose='none'）：近 30 天仅 复刻样例在用（2 单，25 天前）
          'screen')
register(FxSpec('exec', 'full', tsx='j048/screens_ch4::ExecPipeline',
                schema=_s(title=(str, True, '屏大标题'),
                           eyebrow=(str, True, '眉标 EN 小字'),
                           bg=(str, True, '虚化背景图'),
                           s1=(str, True, '段1 名'), s1sub=(str, True, '段1 副行'),
                           s2=(str, True, '段2 名'), s2sub=(str, True, '段2 副行'), s2chip=(str, True, '段2 芯片（模型名）'),
                           s3=(str, True, '段3 名'), s3sub=(str, True, '段3 副行'), s3chip=(str, True, '段3 芯片（工具名）'),
                           s4=(str, True, '段4 名'), s4sub=(str, True, '段4 副行'),
                           foot=(str, True, '尾判定句')),
                beats=('modelAt', 'capcutAt', 'seedAt', 'chipAt', 'doneAt'),
                doc='执行层流水线屏：四段卡+金箭头+尾判定，逐段对位说出点（讲「分几步做」的流程时用）',
                fullscreen=True, expose='none'),   #入口下线（expose='none'）：近 30 天仅 复刻样例在用（2 单，25 天前）
          'screen')
register(FxSpec('dualreward', 'full', tsx='j048/screens_ch5::DualReward',
                schema=_s(title=(str, True, '屏大标题'),
                           eyebrow=(str, True, '眉标 EN 小字'),
                           bg=(str, True, '虚化背景图'),
                           upLabel=(str, True, '上卡（蓝）标签'),
                           upRows=(list, True, '上卡三行 upRows=[str,str,str]'),
                           downLabel=(str, True, '下卡（橙）标签'),
                           downBig=(str, True, '下卡大字'),
                           downSub=(list, True, '下卡两行 downSub=[str,str]'),
                           mergeTitle=(str, True, '合流句'),
                           mergeSub=(str, True, '合流副句')),
                beats=('left', 'right'),
                doc='双奖励合流屏：蓝/金双轨+合流箭头，两轨各跟自己的说出点（讲「两路收益并成一路」时用）',
                fullscreen=True, expose='none'),   #入口下线（expose='none'）：近 30 天仅 复刻样例在用（2 单，25 天前）
          'screen')
register(FxSpec('balanced', 'full', tsx='j048/screens_ch5::BalancedExposure',
                schema=_s(img=(str, False, '配图（JS 通道用）'),
                           bg=(str, True, '虚化背景图（TSX 通道）'),
                           title=(str, True, '屏大标题'),
                           eyebrow=(str, True, '眉标 EN 小字'),
                           b1Label=(str, True, '上块标签'),
                           pyrTop=(str, True, '金字塔顶层句'),
                           pyrMid=(str, True, '金字塔中层句'),
                           pyrBase=(str, True, '金字塔底层句'),
                           b2Label=(str, True, '下块标签'),
                           thrValue=(int, True, '阈值数字（RollNumber 滚动定格）'),
                           thrLabel=(str, True, '阈值尾句')),
                beats=('pyrAt', 'pool', 'thr'),
                doc='均衡曝光屏：金字塔三层→N 格均等+阈值数字滚动弹字（讲「分配/均摊机制」时用）',
                fullscreen=True, expose='none'),   #入口下线（expose='none'）：近 30 天仅 复刻样例在用（2 单，25 天前）
          'screen')
register(FxSpec('abtable', 'full', tsx='j048/screens_ch7::ABTable',
                schema=_s(title=(str, True, '屏大标题'),
                           eyebrow=(str, True, '眉标 EN 小字'),
                           bg=(str, True, '虚化背景图'),
                           thead=(list, True, '表头 thead=[{k,zh?,focus?}] 4 列，focus=金聚焦列'),
                           tableRows=(list, True, '两行 tableRows=[{name,tag,vals[3]}]（行说出点走 beats row1/row2）'),
                           foot=(str, True, '两行之间的总结句'),
                           formulaK=(str, True, '公式徽章左词'),
                           formulaExpr=(str, True, '公式徽章中表达式'),
                           formulaNote=(str, True, '公式徽章右注')),
                beats=('row1', 'row2', 'advv'),
                doc='A/B 数据表屏：骨架先行+数字按行说出点弹+金聚焦列（两方案对比时用）',
                fullscreen=True, expose='none'),   #入口下线（expose='none'）：近 30 天仅 复刻样例在用（2 单，25 天前）
          'screen')
register(FxSpec('takeaways', 'full', tsx='j048/screens_ch7::Takeaways3',
                schema=_s(title=(str, True, '屏大标题'),
                           eyebrow=(str, True, '眉标 EN 小字'),
                           bg=(str, True, '虚化背景图'),
                           cards=(list, True, '三卡 cards=[{n?,ik,t,ds[2]}]，n 缺省自动 01/02/03；说出点走 beats c1/c2/c3')),
                beats=('c1', 'c2', 'c3'),
                doc='启示卡：三条启示逐条对位说出点（总结收束「三点带走」时用）',
                fullscreen=True, expose='none'),   #入口下线（expose='none'）：近 30 天仅 复刻样例在用（2 单，25 天前）
          'screen')
register(FxSpec('loop', 'full', tsx='cards/LoopCard48::LoopCard48',
                schema=_s(bgSrc=(str, False, '屏底视频/图（同主题 b-roll，禁纯渐变断档）'),
                           nodes=(list, True, '环图节点 nodes=[{cn,en,icon,at}]，at=节点说出点'),
                           footer=(str, True, '底部脚注'),
                           title=(str, True, '环心标题'),
                           titleEn=(str, True, '环心 EN 小字'),
                           badge=(str, True, '冻结徽章句（frozenAt 处弹出）')),
                beats=('frozenAt',),
                doc='闭环环图卡：四节点顺时针环图+巡走光点+冻结徽章（讲「闭环/循环机制」时用）',
                fullscreen=True, expose='none'),   #入口下线（expose='none'）：近 30 天仅 复刻样例在用（2 单，25 天前）
          'screen')
register(FxSpec('pathcards', 'full', tsx='j048/PathCards::PathCards',
                schema=_s(items=(list, True, '双卡 items=[{tag,cn,en,sub,color}]，讲「A 先 B 后」机制'),
                           foot=(str, False, '底部脚注'),
                           title=(str, False, '标题'),
                           sub=(str, False, '副题')),
                beats=('at1', 'at2', 'arrowAt'),
                doc='双卡弧形箭头：两卡+弧形箭头衔接（讲「两步先后/递进机制」时用）',
                fullscreen=True, expose='none'),   #入口下线（expose='none'）：近 30 天仅 复刻样例在用（2 单，25 天前）
          'screen')
register(FxSpec('datahalo', 'full', tsx='cards/DataHalo::DataHalo',
                schema=_s(value=(str, False, 'hero 单数字/关键词'),
                   cn=(str, False, '中文说明'),
                   en=(str, False, '英文小字'),
                   bgSrc=(str, False, '底图'),
                   badge1=(str, False, '徽章 1'),
                   badge2=(str, False, '徽章 2（beat badge2At 处弹出）')),
                beats=('popAt', 'badge2At'),
                doc='数据光环卡：hero 单数字/关键词+屏底媒体+双徽章（数字章节收束句用）',
                fullscreen=True, expose='none'),   #入口下线（expose='none'）：近 30 天 3 单（2 单来自 样例），最近 17 天前
          'screen')
register(FxSpec('tierlist', 'full', tsx='fx/vk/tierlist::Tierlist',
                schema=_s(rows=(list, True, '等级栏 rows=[{label,color}]（自上而下=从好到差；五级缺省配色：'
                                         '夯爆 #D94F5E / 顶级 #E9B84A / 人上人 #F1EE57 / NPC #EFECE4 / 拉完了 #F0F0F0）'),
                   rail=(int, False, '左栏宽 px，默认 250'),
                   railFontSize=(int, False, '等级名字号 px，默认 74（居中+5px 白描边）'),
                   drops=(list, False, '定级落位 drops=[{label, img?, row}]，row=行号从 0 起或行名；'
                                       'img=对象图（public/ 相对键或 file:// URI）→ 图漂入格（登场弹跳→'
                                       '快给分晃 2.2s→等级词跳进格子常驻）；不给 img=白字卡硬切落位（兜底）')),
                beats=tuple(f'd{i}' for i in range(1, 10)) + tuple(f'i{i}' for i in range(1, 10)),
                doc='等级栏板：无标题条、N 行等高色栏满屏+2px 白行分隔+居中白描边等级名+主区 #f0f0f0 网格；'
                    'd1..d9 锚在等级词「说出点」（tts 段词锚，见 compile 4.5），i1..i9=对象图出现时刻（缺省 d-7.2s）',
                fullscreen=True, expose='none'),   #入口下线（expose='none'）：近 30 天零使用（登记后无工单采用）
          'screen')
