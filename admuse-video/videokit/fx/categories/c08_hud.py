"""特效类·常驻 HUD -- 字幕轨、人设角标+AI 标识(全片常驻,compile 直接管)。"""
from __future__ import annotations

from ..registry import FxSpec, _s, category, register

category('hud', '常驻 HUD', '字幕轨、人设角标+AI 标识(全片常驻,compile 直接管)', group='caption', tags=('常驻',))

register(FxSpec('subtitle', 'hud', tags=('字幕',), tsx='subtitle/CaptionTrack::CaptionTrack',
                doc='字幕轨 HUD:分块/抑制窗口由 compile 生成(timeline.subtitle 强制,'
                    '标点只当切点不进文本),数据经 tl.subs / tl.highlight 注入;本事件是 HUD 开关'),
          'hud')
register(FxSpec('watermark', 'hud', tags=('合规',), tsx='j048/Hud48::Watermark48',
                schema=_s(brand=(str, False, '右上角人设/品牌角标文字;不给=无角标'),
                           brand_top=(int, False, '角标距顶 px,默认 62'),
                           brand_right=(int, False, '角标距右 px,默认 52'),
                           studio=(str, False, '左下角标第一行(出品方);不给且无 ai_label=整个左下角标不出'),
                           ai_label=(str, False, '左下角标第二行小字,默认「AI 生成内容」'),
                           ai_banner=(str, False, '已下线：底部通栏文字（AiBanner48Legacy），不要写；'
                                                  'AI 标识/警示语由工程链路后处理统一添加，画布再给会与警示行叠字。'
                                                  '不写本字段=默认左下 MUSE「AI生成」logo，即所需形态')),
                doc='人设角标+AI 生成标识常驻牌(默认 AI 标识=左下 MUSE logo;组件字段以 overlays.js watermark 为准)',
                hidden_fields=('ai_banner',)),
          'hud')
register(FxSpec('ai_banner_muse', 'hud', tags=('合规',), tsx='j048/Hud48::AiBannerMuse48',
                schema=_s(w=(int, False, 'logo 渲染宽 px,默认 112(高按 29/92 比例自动跟 ≈35px)'),
                           left=(int, False, '距左 px,默认 26(缺省定位=左下角)'),
                           bottom=(int, False, '距底 px,默认 40(缺省定位=左下角)'),
                           top=(int, False, '距顶 px;显式给 top/right=旧右上定位(缺省 62)'),
                           right=(int, False, '距右 px;显式给 top/right=旧右上定位(缺省 52)'),
                           opacity=(float, False, '整体不透明度微调,默认 1(SVG 本体白 30%+轻阴影,已是水印质感)')),
                doc='左下 MUSE「AI生成」logo(默认 left 26 / bottom 40、宽 112;显式 top/right=旧右上 62/52;'
                    'SVG 内联 92×29,白 30%+轻阴影;可充当全片 AIGC 标识'),
          'hud')
