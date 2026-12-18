// src/fx/vk/taglabel.tsx —— 卖点标签（红底白字小药丸，左/右定位，中部偏下避脸带）
//
// 出处：keypoint.js::taglabel（VK-CH1 P2 C 类字节移植，逐式对位）。
// 动效口径：vkSpring 解析解弹入（scale .6→1）+ 尾 3 帧速隐；确定性纯函数。
// 数据：{text, side('left'|'right'，默认 left), top(标签中心线距顶 px，默认 900), bg(默认 #A6413E)}
import React from 'react';
import {useCurrentFrame, useVideoConfig} from 'vk-fx';
import {fadeOut, fit, vkSpring} from './util';

export const Taglabel: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const dur = e.end - e.start;
  const fs = fit(46, e.text, 300, 34);
  const pad = 13;
  const top = Math.max(0, (e.top != null ? e.top : 900) - Math.round(fs / 2) - pad);
  const p = vkSpring(f, {fps, damping: 14, stiffness: 200, mass: 0.5});
  const out = fadeOut(f, dur, 3);

  return (
    <div style={{
      position: 'absolute',
      left: e.side === 'right' ? 'auto' : '56px',
      right: e.side === 'right' ? '56px' : 'auto',
      top: `${top}px`,
      background: e.bg || '#A6413E',
      borderRadius: '10px',
      padding: `${pad}px 20px`,
      boxShadow: '0 6px 18px rgba(0,0,0,0.35)',
      opacity: String(out),
      transform: `scale(${(0.6 + 0.4 * p).toFixed(4)})`,
    }}>
      <span style={{
        fontSize: `${fs}px`, fontWeight: 900, color: '#FFFFFF',
        letterSpacing: '2px', whiteSpace: 'nowrap',
      }}>{e.text || ''}</span>
    </div>
  );
};
