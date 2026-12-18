// epaside.tsx —— 旁白小字：白字细黑描边单行（vk-原片实测：em44，
// ink x[195,884] y[214,256]，1080 基准标定；几何随画布宽等比缩放 useVScale）。
import React from 'react';
import {AbsoluteFill, useCurrentFrame} from 'vk-fx';
import {CardFonts, fade, useVScale, SANS} from './cardfonts';

export function EpAside({e}: {e: any}) {
  const f = useCurrentFrame();
  const len = e.end - e.start;
  const s = useVScale();
  return (
    <AbsoluteFill style={{pointerEvents: 'none', opacity: fade(f, len)}}>
      <CardFonts />
      <div style={{
        width: '100%', marginTop: 200 * s, textAlign: 'center', fontFamily: SANS, fontWeight: 700,
        fontSize: 44 * s, color: '#FFFFFF',
        paintOrder: 'stroke fill', WebkitTextStroke: `${3 * s}px rgba(0,0,0,0.85)`,
        textShadow: `0 ${3 * s}px ${12 * s}px rgba(0,0,0,0.55), 0 0 ${8 * s}px rgba(0,0,0,0.35)`,
        whiteSpace: 'nowrap',
      }}>
        {e.text}
      </div>
    </AbsoluteFill>
  );
}
