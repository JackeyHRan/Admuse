// epbanner.tsx —— 时空横幅：黑色半透明圆角条（vk-原片实测：x[95,985] y[1280,1400]
// 定宽 890 高 120，1080 基准标定，几何随画布宽等比缩放 useVScale），暖白黑体 em51+字距 5。
//（花字×字幕重合直接报错）：+ dy 垂直偏移旋钮（画布绝对 px，负=上移，
// 默认 0 零漂移）——横幅默认位与字幕带相碰的工单用它错开；重合拦截见 guards/timeline.py
// check_fx_overlap（epbanner 已挂内容盒，花字压字幕 = ERROR）。
import React from 'react';
import {AbsoluteFill, useCurrentFrame} from 'vk-fx';
import {CardFonts, fade, useVScale, SANS} from './cardfonts';

export function EpBanner({e}: {e: any}) {
  const f = useCurrentFrame();
  const len = e.end - e.start;
  const s = useVScale();
  const dy = typeof e.dy === 'number' ? e.dy : 0;   // 垂直偏移旋钮（画布绝对 px）
  return (
    <AbsoluteFill style={{pointerEvents: 'none', opacity: fade(f, len)}}>
      <CardFonts />
      <div style={{
        width: 890 * s, marginLeft: 'auto', marginRight: 'auto', marginTop: 1280 * s + dy,
        height: 120 * s, display: 'flex', alignItems: 'center', justifyContent: 'center',
        background: 'rgba(0,0,0,0.55)', borderRadius: 8 * s,
      }}>
        <span style={{fontFamily: SANS, fontWeight: 700, fontSize: 51 * s, color: '#FBE7CA',
                      letterSpacing: 5 * s, whiteSpace: 'nowrap'}}>
          {e.text}
        </span>
      </div>
    </AbsoluteFill>
  );
}
