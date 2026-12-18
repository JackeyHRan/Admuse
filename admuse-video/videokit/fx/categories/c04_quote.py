"""特效类·引用/文档屏 —— 论文/原文引用类全屏（英文原句+中文展开）。"""
from __future__ import annotations

from ..registry import FxSpec, _s, category, register

category('quote', '引用/文档屏', '论文/原文引用类全屏（英文原句+中文展开）', group='screen', tags=('引用', '知识'))

register(FxSpec('doc', 'full', tsx='cards/DocCard::DocCard',
                schema=_s(en=(str, True, '英文原句大字'),
                           zh=(str, True, '中文翻译（说到时展开）'),
                           label=(str, True, '顶部来源小字'),
                           bgSrc=(str, True, '虚化实拍背景图'),
                           pageSrc=(str, True, '论文页截图'),
                           noPip=(bool, False, 'True=不挂左下活脸方框')),
                beats=('hlAt', 'zhAt'),
                doc='论文文档屏：英文大字常驻+中文说到展开+荧光 wipe+左下段跟活脸方框'
                    '（引用论文/文献原句时用）',
                fullscreen=True, expose='none'),   #入口下线（expose='none'）：近 30 天仅 复刻样例在用（2 单，25 天前）
          'quote')
register(FxSpec('quote', 'full', tsx='cards/QuoteCard::QuoteCard',
                schema=_s(bgSrc=(str, False, '实拍底图'),
                           enLines=(list, True, '英文原句显式分行（list[str]，约 4 行）'),
                           zh=(str, True, '中文翻译'),
                           byline=(str, True, '来源行（论文出处）'),
                           bandSrc=(str, True, 'PDF 截取带图'),
                           png=(str, False, '引用页截图'),
                           noPip=(bool, False, 'True=不挂左下活脸方框')),
                beats=('hlAt', 'zhAt'),
                doc='文章式引用屏：实拍底+英文原句 wipe+中文展开+段跟活脸方框'
                    '（引用文章/报道原句时用）',
                fullscreen=True, expose='none'),   #入口下线（expose='none'）：近 30 天仅 复刻样例在用（2 单，25 天前）
          'quote')
register(FxSpec('docscroll', 'full', tsx='cards/DocScroll::DocScroll',
                schema=_s(docLines=(list, True, '缓慢上滚的原文行（list[str]）'),
                   quoteEn=(str, False, '白卡英文引用'),
                   quoteZh=(str, False, '白卡中文展开'),
                   keyLine=(str, False, '金色金句竖条句'),
                   srcLabel=(str, False, '来源行（出处/链接）'),
                   scrollPx=(float, False, '滚动速度 px/帧（默认内置）'),
                   noPip=(bool, False, 'True=不挂左下活脸方框')),
                doc='文档滚动屏：真实原文缓慢上滚+白底引用卡（含金色金句竖条+来源行）'
                    '（长段原文节选展示时用）',
                fullscreen=True, expose='none'),   #入口下线（expose='none'）：近 30 天仅 复刻样例在用（2 单，25 天前）
          'quote')
