"""特效类·浮卡/标签 —— 侧边浮卡、卖点标签、底部产品条。"""
from __future__ import annotations

from ..registry import FxSpec, _s, category, register

category('float', '浮卡/标签', '侧边浮卡、卖点标签、便利贴/背书签', group='card', tags=('标签',))

register(FxSpec('float', 'float', tsx='cards/FloatCard::FloatCard',
                schema=_s(label=(str, True, '浮卡头部标签'),
                           arrow=(bool, False, 'True=带指向箭头'),
                           ik=(bool, False, 'True=带图标位'),
                           rows=(list, True, '内容行 rows=[{t,at,sub?,arrow?}]，at=行文本说出点，arrow=行尾箭头文字（e.arrow 开启时渲染）'),
                           top=(int, False, '卡距顶 px'),
                           w=(int, False, '卡宽 px'),
                           title=(str, False, '卡标题'),
                           foot=(str, False, '底部脚注（beat footAt 处出）'),
                           gold=(bool, False, 'True=金色强调版式'),
                           rowH=(int, False, '行高 px')),
                beats=('footAt',),
                doc='右侧浮卡：头部标签+内容行按说出点逐行出（叠层挂，配 b-roll 画面用）',
                expose='none'),   #入口下线（expose='none'）：保留以兼容旧画布
          'float')
register(FxSpec('floatcard', 'float', tsx='cards/FloatCard::FloatCard',
                schema=_s(tag=(str, False, '头部 tag 词（→ FloatCard label）'),
                   title=(str, True, '卡标题'),
                   en=(str, False, '英文小字'),
                   rows=(list, False, '内容行 rows=[{k,v}]（→ FloatCard rows=[{ik,t}]，k=图标名 v=文本；行 beats r1..r5）'),
                   footer=(str, False, '底部脚注（→ foot）'),
                   side=(str, False, 'left|right 浮卡侧（默认 right）'),
                   top=(int, False, '卡距顶 px'),
                   width=(int, False, '卡宽 px（→ w）')),
                beats=('r1', 'r2', 'r3', 'r4', 'r5'),
                doc='通用浮卡（与 float 同组件，数据映射在 VKStage：tag→label/k,v→ik,t/footer→foot/width→w）；'
                    '容器整体跟元素说出点（容器早现内容晚到=空框）'),
          'float')
register(FxSpec('taglabel', 'float', tsx='fx/vk/taglabel::Taglabel',
                schema=_s(text=(str, True, '标签文案（卖点词，短！）'),
                   side=(str, False, 'left|right 左右位（默认 left；双标并列时一左一右）'),
                   top=(int, False, '标签中心线距顶 px，默认 900（中部偏下避脸带）'),
                   bg=(str, False, '标签底色，默认红底白字')),
                doc='红底白字卖点标签：短卖点词贴标（标签=卖点/字幕=口播两套文字系统，不混排）'),
          'float')
register(FxSpec('productbar', 'float', tsx='fx/vk/productbar::Productbar',
                schema=_s(name=(str, True, '品名'),
                   image=(str, False, '商品图路径'),
                   tagline=(str, False, '副文案'),
                   cta=(str, False, 'CTA 胶囊文字（如「点击带走」）'),
                   bottom=(int, False, '底距 px，默认 74（会撞字幕带时抬高，如 240）')),
                doc='底部产品横条：商品图+名+tagline+CTA 胶囊，底部上浮',
                needs_assets=('image',),
                expose='none'),   #入口下线（expose='none'）：不上资产架/explain 索引，旧工单与样本仍可编译渲染
          'float')

# ──扩库：贴纸/价格两件（手账便签 + 带货价格落点）──
register(FxSpec('stickernote', 'float', tsx='fx/vk/stickernote::Stickernote',
                schema=_s(text=(str, True, '便签正文（卡内自动折行，一两句为宜）'),
                          title=(str, False, '便签小标题（黑体小字，如「提醒」「重点」）'),
                          color=(str, False, "纸色：'yellow'（默认）|'pink'|'blue'|'green'|'white'"),
                          side=(str, False, "'left'（默认）|'center'|'right'"),
                          top=(int, False, '距顶 px @1080 基准（默认 640）'),
                          w=(int, False, '纸片宽 px @1080（默认 440）'),
                          rot=(float, False, '驻留倾角 度（默认 -3.5；胶带反向倾斜）'),
                          font=(str, False, "'hand'（默认手写毛笔）|'sans'（黑体）")),
                doc='便利贴/胶带贴纸：纸片+顶部半透明胶带+轻投影+倾角，弹入时倾角回正（像被「贴」上去）——'
                    '写提醒/吐槽/补充；比 floatcard（正式数据浮卡）随性，比 epaside（裸小字）有质感'),
          'float')
register(FxSpec('pricetag', 'float', tsx='fx/vk/pricetag::Pricetag',
                schema=_s(price=((str, int, float), True, '价格数字（如 129 / 29.9）'),
                          unit=(str, False, "货币符（默认 '￥'）"),
                          label=(str, False, '顶部小标（如「到手价」「下单立减后」；禁极限词）'),
                          was=(str, False, '划线原价——⚠ 仅当商详真实存在该原价时才可填（禁虚构原价及价格对比，硬红线）'),
                          note=(str, False, '底部小字：限时必标截止时间、限量必标具体数量（如「截至 3/31」「限 500 件」）'),
                          x=(int, False, '星形中心 x px @1080 基准（不给=画面 72% 处）'),
                          y=(int, False, '星形中心 y px @1080 基准（不给=画面 34% 处）'),
                          size=(int, False, '星形外径 px @1080（默认 380）'),
                          c1=(str, False, '内星色（默认 #FF3B30 红）'),
                          c2=(str, False, '外星色（默认 #FFD400 黄）')),
                doc='价格爆炸签：爆炸星形底+大号价格+小字标签，弹入过冲+驻留呼吸；'
                    '⚠ 合规：禁虚构原价/价格对比（was 只在商详真实存在时填）、限时标截止时间、'
                    '限量标具体数量、禁极限词（最低价/全网最便宜/史低）、口播与商详必须一致',
                expose='none'),   #入口下线（expose='none'）：不上资产架/explain 索引，旧工单与样本仍可编译渲染
          'float')

# ──标准件：竖排红金双条背书签（条高随字数自适应）──
register(FxSpec('verttag', 'float', tsx='fx/vk/verttag::Verttag',
                schema=_s(t_gold=(str, True, '金条竖排文字（身份，如「品牌推荐官」）'),
                   t_red=(str, True, '红条竖排文字（人设名，如「达人代言」）'),
                   x_gold=(int, False, '金条左 x px @1080（默认 112）'),
                   top_gold=(int, False, '金条顶 y px @1080（默认 652）'),
                   w_gold=(int, False, '金条宽 px @1080（默认 113）'),
                   x_red=(int, False, '红条左 x px @1080（默认 258）'),
                   top_red=(int, False, '红条顶 y px @1080（默认 562）'),
                   w_red=(int, False, '红条宽 px @1080（默认 120）'),
                   size=(int, False, '字号 px @1080（默认 76；逐字定高块，条高=N×字号+(N-1)×字距+2×留白+V尾）'),
                   gap=(int, False, '字距 px（默认 1）'),
                   pad=(int, False, '条内上下留白 px（默认 14；首字上 margin）'),
                   notch=(int, False, '书签 V 尾高 px（默认 24）')),
                doc='竖排红金双条背书签（左金身份+右红人设名，书签 V 尾）：条高随文字字数自适应'
                    '（3-8 字通用），位置/宽度/字距可配；像素真源 = 历史工单原片实测'),
          'float')
