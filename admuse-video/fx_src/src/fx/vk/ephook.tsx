// ephook.tsx —— 开场钩子卡：奶白米色粗黑描边宋体两行（vk-J252 复刻原片实测：
// em91/行距135/填充 rgb251,231,202/描边 13px #1D1206/ink top≈352，1080 基准标定；
// 几何随画布宽等比缩放 useVScale——不同分辨率居中根治，见 cardfonts.useVScale）。
// 数据契约见 fx/registry。
import React from 'react';
import {AbsoluteFill, useCurrentFrame} from 'vk-fx';
import {CardFonts, fade, useVScale, SERIF} from './cardfonts';

export function EpHook({e}: {e: any}) {
  const f = useCurrentFrame();
  const len = e.end - e.start;
  const s = useVScale();
  return (
    <AbsoluteFill style={{pointerEvents: 'none', opacity: fade(f, len)}}>
      <CardFonts />
      <div style={{
        width: '100%', marginTop: 323 * s, textAlign: 'center', fontFamily: SERIF, fontWeight: 700,
        fontSize: 91 * s, lineHeight: `${135 * s}px`, color: '#FBE7CA',
        paintOrder: 'stroke fill', WebkitTextStroke: `${13 * s}px #1D1206`,
        textShadow: `0 ${5 * s}px ${20 * s}px rgba(0,0,0,0.5)`,
      }}>
        {(e.lines || []).map((l: string, i: number) => <div key={i}>{l}</div>)}
      </div>
    </AbsoluteFill>
  );
}
