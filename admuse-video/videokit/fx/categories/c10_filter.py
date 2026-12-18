"""特效类·滤镜/叠层 —— 调色滤镜（烘色双件套的叠层端）+ 动态叠层风格"""
from __future__ import annotations

from ..registry import FxSpec, _s, category, register

category('filter', '滤镜/叠层',
         '调色滤镜叠层端（真调色配 assets/filters/apply_filter.py 烘色）+ 动态叠层风格',
         group='media', tags=('滤镜',))

register(FxSpec('filter', 'overlay', demo={'style': 'vhs', 'label': 'VHS'}, tsx='vkfilters::Overlay',
                schema=_s(label=(str, False, '可选：左上角白胶囊标注文字（demo/对账用）'),
                          style=(str, False, '叠层风格：vhs(磁头色散条+跟踪带+噪点闪烁)/crt(滚动扫描线+微闪)/'
                                             'glitch(横向切片闪烁)/lightleak(老电影漏光)/dust(尘埃划痕)/'
                                             'fog(柔雾)/vig(暗角)；与同族 preset 烘色组合使用'),
                          intensity=(float, False, '叠层强度 0~1（默认 1）'),
                          fade=(int, False, '首尾淡入淡出帧数（默认 0=硬切；跟镜切点建议 0）')),
                doc='滤镜叠层端：34 款免费调色滤镜（全自研，零版权）的叠层组件——'
                    '真调色用 assets/filters/apply_filter.py 烘进画面（preset 同名同语义：'
                    'clean/milk/peach/mintfresh/sakura/sunset/autumn/moonlight/caramel/matcha/'
                    'lagoon/lavender/porcelain/candy/cine/hkfilm/cyber/midnight/velvet/western/'
                    'filmfade/polaroid/oldphoto/oldfilm/technicolor/vhs/crt/noir/ink/duotone/'
                    'cyanotype/xray/thermal/glitch），vhs/crt/glitch/oldfilm 四款再叠本组件'
                    ' style 动态层效果完整；label=左上白胶囊标注',
                expose='none'),   #入口下线（expose='none'）：保留以兼容旧画布
          'filter')
