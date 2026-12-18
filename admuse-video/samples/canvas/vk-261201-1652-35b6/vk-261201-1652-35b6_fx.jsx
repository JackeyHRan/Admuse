import React from 'react';
import {useCurrentFrame, interpolate, AbsoluteFill} from 'vk-fx';

// TopHook — 顶部两行白字黑描边钩子（借参考单版式：右上两行、稳定、不逐词跳）
// 坐标：720×1280 画幅。位于脸上方干净区（top 58 起两行 ≈58–150px），
// 不压头脸、不碰下半画面商品。淡入 6 帧后全程稳定；不逐词弹跳。
export function TopHook({e}) {
  const f = useCurrentFrame();
  const len = Math.max(1, e.end - e.start);
  const o = interpolate(f, [0, Math.min(6, len / 3), len - 1], [0, 1, 1],
                        {extrapolateRight: 'clamp'});
  const line = (txt) => (
    <div style={{
      fontSize: 33,
      lineHeight: '45px',
      fontWeight: 800,
      color: '#ffffff',
      WebkitTextStroke: '5px #000000',
      paintOrder: 'stroke fill',
      textShadow: '0 2px 8px rgba(0,0,0,0.40)',
      letterSpacing: '0.2px',
    }}>{txt}</div>
  );
  return (
    <AbsoluteFill pointerEvents="none" style={{opacity: o}}>
      <div style={{
        position: 'absolute',
        top: 58,
        right: 20,
        maxWidth: 640,
        textAlign: 'right',
        fontFamily: '"Arial", "Helvetica Neue", "DejaVu Sans", "Noto Color Emoji", sans-serif',
      }}>
        {line(e.line1)}
        {e.line2 ? line(e.line2) : null}
      </div>
    </AbsoluteFill>
  );
}

export const SCHEMAS = {
  TopHook: {
    line1: ['str', true, '顶部第一行（目标语，可含 emoji）'],
    line2: ['str', false, '顶部第二行（空=单行）'],
  },
};
