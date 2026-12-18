"""特效类·标题/章节 —— 金立体字大标题、钩子卡、标题大字"""
from __future__ import annotations

from ..registry import FxSpec, _s, category, register

category('title', '标题/章节', '钩子卡、标题大字、金立体字大标题', group='text', tags=('标题',))

register(FxSpec('goldbevelhook', 'overlay', tsx='j048/overlays::HookTitle48',
                schema=_s(text=(str, True, '主标题大字（金 3D bevel）'),
                           small=(str, False, '副标小字')),
                doc='金 3D bevel 立体字大标题+可选副标（专属样式）：全屏压暗走舞台 FULL 机制'
                    '（人留 HookPip 小窗）；仅对标复刻就是这口样式时才用，开场钩子一律 popword/ephook'
                    '（开幕大标题全线弃用；由通用旧名 hooktitle 改名防误选，旧名留别名兼容）；'
                    '单行无多行字段，超长自动折 2 行 → 主标缩短/部分挪 small，要两行用 ephook/emphhook（FX.textwidth 拦）',
                expose='none'),   #入口下线（expose='none'）：保留以兼容旧画布
          'title')
register(FxSpec('chapter', 'full', tsx='j048/screens_ch1::ChapterCard',
                schema=_s(text=(str, True, '章标题大字'),
                           tag=(str, False, '顶部小 tag 词'),
                           en=(str, False, '英文副题小字'),
                           bg=(str, False, '章卡底图路径（静态映射走 meta.vkfx_static）')),
                doc='章卡：全屏章节过渡卡（顶部 tag+大字标题+可选英文副题/底图）',
                fullscreen=True,
                expose='none'),   #入口下线（expose='none'）：不上资产架/explain 索引； 复刻线在用且承担 progressrail 章节点位推导，旧工单仍可编译渲染
          'title')
register(FxSpec('headline', 'overlay', tsx='j048/overlays::HookTitle48',
                schema=_s(text=(str, True, '主字'),
                   small=(str, False, '侧边小字')),
                doc='黑底黄字 headline 条：开场提问/落款大字（与 goldbevelhook 同组件，text/small 同名直通）；'
                    '单行，超长自动折 2 行 → 缩短（FX.textwidth 拦）',
                expose='none'),   #入口下线（expose='none'）：保留以兼容旧画布
          'title')
register(FxSpec('progressrail', 'hud', tsx='j048/overlays::ProgressRail48',
                doc='章节进度轨 HUD：chaps 由舞台从 chapter 事件自动推导；本事件是 HUD 开关',
                expose='none'),   #入口下线（expose='none'）：同 chapter，与它成对（章节点位从章卡推导）； 旧工单仍可编译渲染
          'title')
register(FxSpec('ephook', 'overlay', tsx='fx/vk/ephook::EpHook',
                schema=_s(lines=(list, True, '钩子卡逐行文本（两行为宜；每行超长自动折行 → 显式拆多行，FX.textwidth 拦）')),
                doc='开场钩子卡：奶白米色粗黑描边宋体逐行卡（1080 基准几何随画布宽等比缩放，'
                    '每行容字 ≈11 字恒定）；字体 SourceHanSerifSC（VideoKit 包内字体，'
                    '声明随组件、渲染器有字体门兜底）'),
          'title')
register(FxSpec('emphhook', 'overlay', tsx='fx/vk/emphhook::Emphhook',
                schema=_s(text=(str, False, '大字内容（rows 给定时被覆盖）'),
                   rows=(list, False, '多行大字 rows=[{v, fill?, stroke?}]，给定时覆盖 text；字号按最长行倒推；fill=该行填充色、stroke=该行描边色'
                         '（不给=出厂逐行缺省：行1 白/玫红、行2+ 黄/黑；全局 fill/color 给了=所有行统一）'),
                   color=(str, False, '描边色 hex（不给=出厂逐行：行1 #F0507A 浅玫红、行2+ #111111；给了=所有行统一）'),
                   fill=(str, False, '填充色 hex（不给=出厂逐行：行1 #FFFFFF 白、行2+ #F9E536 黄；给了=所有行统一）'),
                   strokeW=(float, False, '描边宽=字号×系数（默认 0.14 出厂粗描边）'),
                   fontSize=(int, False, '显式字号 px（成片像素，不随画布缩放）；不给=按最长行自动适配'),
                   leading=(float, False, '行盒高度 em（默认 1.1 两行紧挨留缝；对标咬合 ≈0.95、旧宽松 1.45 显式给）'),
                   flat=(bool, False, '平面设计：无投影（默认 True 出厂平面风；False=旧 textShadow 双影+deco 影）'),
                   deco=(str, False, '装饰角标词'),
                   top=(int, False, '文字中心线距顶 px；不给=中央偏上 170px（近景大脸会压鼻口，避脸给 120–150）')),
                doc='中央彩描边大字卡（静态常驻）：rows 给定时为多行大字卡，可配 dashmark ellipse 圈选某行；'
                    '字体思源黑体 Heavy（SourceHanSansSC，VideoKit 包内字体，随组件挂载）；'
                    '出厂花字（起）=游艇带货对标样式转正：行1 白字浅玫红描边 #F0507A + '
                    '行2+ 黄字黑描边 #111111 + strokeW 0.14 + leading 1.1 + flat 无投影；'
                    '单行 nowrap，超长溢出左右缘 → 拆成 rows 显式多行（FX.textwidth 拦）；'
                    '由 pointcard 改名（旧名留 ALIASES 兼容）；'
                    '分类由「花字/强调」移入「标题/章节」（钩子/大字卡家族归位）'),
          'title')
# ──扩库：标题/版式两件（剪映级开幕条 + 教程片角标层级排版）──
register(FxSpec('barwipe', 'overlay', tsx='fx/vk/barwipe::Barwipe',
                schema=_s(text=(str, True, '标题文字（单行 nowrap，≤9 字为宜）'),
                          sub=(str, False, '副标小字（大字字号的 34%，带大字距）'),
                          size=(int, False, '主字基准字号 px @1080（默认 84；按字数自动收缩，下限 44）'),
                          c1=(str, False, '色块 A（默认 #E4272B 红）'),
                          c2=(str, False, '色块 B（默认 #14161C 墨）'),
                          textColor=(str, False, '文字色（默认 #FFFFFF）'),
                          top=(int, False, '条顶距顶 px @1080 基准（默认 760）'),
                          h=(int, False, '条总高 px @1080（默认 132）'),
                          dir=(str, False, "'horizontal'（默认，上下两条左右对冲）|'vertical'（左右两块上下对冲）"),
                          hold=(int, False, '驻留帧（缺省=窗长自推，进场/退场各 10 帧）')),
                doc='色块开幕标题：两条色块从画外对冲进场夹住标题，clip 揭示文字 → 驻留 → 色块分离退场；'
                    '比 chapter（全屏章卡遮画面）轻、比 headline（静态条）动感强——'
                    '用在开场 0-2s 与段落切换'),
          'title')
register(FxSpec('cornerstack', 'overlay', tsx='fx/vk/cornerstack::Cornerstack',
                schema=_s(num=(str, False, "大数字/序号（如 '01' 或 '01/'）"),
                          title=(str, False, '手写体小标题（马善政毛笔楷书）'),
                          note=((str, list), False, '说明小字（字符串或多行列表）'),
                          side=(str, False, "'left'（默认）|'right' 靠哪侧"),
                          top=(int, False, '距顶 px @1080 基准（默认 150）'),
                          color=(str, False, '数字/说明字色（默认 #FFFFFF）'),
                          accent=(str, False, '手写小标题色（默认 #FFD24D 金）'),
                          enter=(int, False, '逐层淡入帧（默认 8；0=首帧即全显）')),
                doc='角标层级排版：「01 / 手写小标题 / 说明小字」三层钉在画面一角逐层错峰淡入、整段常驻——'
                    '教程/测评/步骤类视频最高频版式（此前公共库零覆盖，agent 只能拿 epaside/floatcard 凑）；'
                    '出处=美妆教程类样本 shot-009~031 左上三层常驻'),
          'title')
register(FxSpec('epnext', 'overlay', group='screen', tsx='fx/vk/epnext::EpNext', fullscreen=True,
                schema=_s(text=(str, True, '下集卡文本')),
                doc='下集卡：纯黑底白宋体全屏件（ink 居中；组件自画黑底；'
                    '1080 基准几何随画布宽等比缩放）'),
          'title')
