"""特效类·金句/氛围 —— 金句卡、章卡前故障闪光。"""
from __future__ import annotations

from ..registry import FxSpec, _s, category, register

category('golden', '金句/氛围', '金句卡、章卡前故障闪光', group='media', tags=('氛围',))

register(FxSpec('goldencard', 'full', group='screen', tags=('金句',), tsx='fx/vk/goldencard::Goldencard',
                schema=_s(lines=(list, True, '金句行 lines=[{text,c}]，c=yellow|white')),
                fullscreen=True,
                doc='金句卡：黑底 scrim+白/黄双色行（一句核心结论全屏定格时用）；'
                    '单行 nowrap，超长溢出左右缘 → 显式加行（FX.textwidth 拦）',
                expose='none'),   #入口下线（expose='none'）：保留以兼容旧画布
          'golden')
register(FxSpec('glitchflash', 'overlay', tags=('转场',), tsx='j048/overlays::GlitchFlash48',
                doc='故障闪光：0.3s RGB 分离+扫描撕裂（章卡/硬转场前的氛围件）'),
          'golden')

# ──扩库：漫画放射速度线（氛围类原只有 glitchflash 一件可选）──
register(FxSpec('speedline', 'overlay', tags=('转场',), tsx='fx/vk/speedline::Speedline',
                schema=_s(count=(int, False, '线条数（默认 64，范围 8-160；越多越密集）'),
                          color=(str, False, '线色（默认 #FFFFFF；黑线给 #000000，金给 #FFD24D）'),
                          hole=(float, False, '中心空窗半径占短边比（默认 0.30；调小=线逼近中心、调大=中心更干净）'),
                          len=(float, False, '线长系数（默认 1.0）'),
                          seed=(int, False, '随机种子（默认 7；换个数字=换一组线型，确定性可复现）'),
                          blend=(str, False, "混合模式（默认 'normal'；'screen'=只提亮不压暗画面）"),
                          fade=(int, False, '尾淡出帧（默认 8）')),
                doc='漫画放射速度线：边缘向中心收束的锥形线束，入场瞬间最密最长→快速回缩淡出——'
                    '「震惊/重点/冲击」瞬间加压；与 glitchflash（故障闪白，数字感）/ '
                    'ringpulse（同心环，柔和扩散）形态互补；配 stampword/varietyword 同帧砸字最冲'),
          'golden')
