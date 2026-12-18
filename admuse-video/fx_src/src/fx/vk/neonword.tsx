// src/fx/vk/neonword.tsx —— 霓虹发光花字（抖音「粉紫外发光+呼吸」语法）
//
// 出处：美妆教程类样本 shot-024-花字2「挚爱」（综艺圆体+粉色外发光+驻留呼吸）；
//      扩库。与 popword（黑描边荧光笔）/ kinetic（逐字砸）的区别：
//   neonword = **氛围向**发光大字，入场光晕炸开 → 驻留呼吸（发光半径正弦微动），
//   适合情绪峰值/产品名/心动时刻，暗底画面上尤其出挑。
// 动效：spring 弹入（scale 0.7→1）+ 光晕由大收束 → 驻留 sin 呼吸 → 尾淡出。
// 数据：{text, size, color, glow, stroke, top, breathe, fade}
// 硬约束：确定性纯函数（帧号→画面），无 CSS animation/随机。
import React from 'react';
import {useCurrentFrame, useVideoConfig} from 'vk-fx';
import {CardFonts, SANS, useVScale} from './cardfonts';
import {clamp, vkSpring} from './util';

export const Neonword: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = useVScale();
  const dur = e.end - e.start;
  const text: string = e.text || '';
  const n = Math.max(1, Array.from(text).length);
  const fs = Math.max(46, Math.min(e.size || 110, Math.floor((1080 * 0.9) / n)));
  const top = e.top != null ? e.top : 560;
  const color = e.color || '#FFFFFF';
  const glow = e.glow || '#FF4FA3';         // 粉霓虹（默认）
  const stroke = e.stroke || 'rgba(255,255,255,0.85)';
  const fadeN = e.fade != null ? e.fade : 6;

  const p = vkSpring(f, {fps, damping: 13, stiffness: 190, mass: 0.6});
  // 光晕：入场由 2.6× 收束到 1×，驻留正弦呼吸 ±12%
  const breathe = e.breathe === false ? 0 : 1;
  const wob = 1 + breathe * 0.12 * Math.sin((f / fps) * Math.PI * 1.6);
  const halo = (2.6 - 1.6 * p) * wob;
  const out = fadeN > 0 ? clamp((dur - f) / fadeN) : 1;
  const g = (r: number) => `0 0 ${Math.round(r * halo * s)}px ${glow}`;

  return (
    <div style={{
      position: 'absolute', left: 0, right: 0, top: `${top * s}px`,
      textAlign: 'center', pointerEvents: 'none',
      opacity: Math.min(clamp(p * 2), out),
    }}>
      <CardFonts />
      <span style={{
        display: 'inline-block',
        fontFamily: SANS, fontWeight: 900,
        fontSize: `${fs * s}px`, letterSpacing: `${Math.round(fs * 0.06 * s)}px`,
        color, whiteSpace: 'nowrap', lineHeight: 1.2,
        transform: `scale(${(0.7 + 0.3 * p).toFixed(3)})`,
        WebkitTextStroke: `${Math.max(1, Math.round(fs * 0.025 * s))}px ${stroke}`,
        paintOrder: 'stroke fill',
        textShadow: [g(10), g(24), g(46), g(78)].join(', '),
      }}>{text}</span>
    </div>
  );
};
