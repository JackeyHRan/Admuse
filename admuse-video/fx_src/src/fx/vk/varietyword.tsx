// src/fx/vk/varietyword.tsx —— 综艺体立体花字（剪映「橙金渐变+厚黑描边+立体投影」语法）
//
// 出处：美妆教程类样本 shot-001-花字2「顶流」（综艺体3D立体金字+大字号占屏1/3）、
//       shot-002-花字5「这4步」（橙金渐变+黑粗描边+立体投影，作为视觉锤弹入）；扩库。
// 与 goldbevelhook（J048 金 3D bevel 标题，暗调高级感、整屏标题位）的区别：
//   varietyword = **综艺花字**，渐变字面 + 厚描边 + 硬立体延伸块，暖俗艳、贴画面任意位置，
//   是短视频「视觉锤」的默认语法；goldbevelhook 是章节级大标题，气质与用途都不同。
// 动效：spring 弹入（scale 1.5→1 + 轻旋回正）→ 静止驻留 → 尾硬切（默认）。
// 数据：{text, size, c1, c2, stroke, depth, top, side, tilt, fade}
// 硬约束：确定性纯函数（帧号→画面），无 CSS animation/随机。
import React from 'react';
import {useCurrentFrame, useVideoConfig} from 'vk-fx';
import {CardFonts, SANS, useVScale} from './cardfonts';
import {clamp, vkSpring} from './util';

export const Varietyword: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = useVScale();
  const dur = e.end - e.start;
  const text: string = e.text || '';
  const n = Math.max(1, Array.from(text).length);
  const fs = Math.max(52, Math.min(e.size || 118, Math.floor((1080 * 0.88) / n)));
  const top = e.top != null ? e.top : 420;
  const c1 = e.c1 || '#FFE9A8';           // 渐变上（浅金）
  const c2 = e.c2 || '#FF8A1E';           // 渐变下（橙）
  const stroke = e.stroke || '#1B1206';
  const depth = e.depth != null ? e.depth : 7;   // 立体延伸层数
  const tilt = e.tilt != null ? e.tilt : -3;     // 驻留倾角
  const fadeN = e.fade != null ? e.fade : 0;

  const p = vkSpring(f, {fps, damping: 13, stiffness: 250, mass: 0.5});
  const scale = 1.5 - 0.5 * p;
  const rot = tilt * p + (-14) * (1 - p);        // 入场大角度 → 回正到设计倾角
  const out = fadeN > 0 ? clamp((dur - f) / fadeN) : 1;
  // 立体延伸：逐层向右下偏移的深色副本（硬投影，非模糊）
  const layers: string[] = [];
  for (let i = 1; i <= depth; i++) {
    const t = i / depth;
    const lc = t < 0.5 ? '#C2621A' : '#7A3A08';
    layers.push(`${(i * 0.9 * s).toFixed(1)}px ${(i * 1.05 * s).toFixed(1)}px 0 ${lc}`);
  }
  layers.push(`0 ${(depth * 1.6 * s).toFixed(1)}px ${(20 * s).toFixed(1)}px rgba(0,0,0,0.5)`);

  const align = e.side === 'left' ? 'flex-start' : e.side === 'right' ? 'flex-end' : 'center';
  const padX = 64 * s;

  return (
    <div style={{
      position: 'absolute', left: 0, right: 0, top: `${top * s}px`,
      display: 'flex', justifyContent: align, padding: `0 ${padX}px`,
      pointerEvents: 'none', opacity: Math.min(clamp(p * 2.5), out),
    }}>
      <CardFonts />
      <div style={{
        position: 'relative', display: 'inline-block', lineHeight: 1.1,
        transform: `scale(${scale.toFixed(3)}) rotate(${rot.toFixed(2)}deg)`,
        transformOrigin: '50% 70%',
      }}>
        {/* 底层：厚描边 + 立体延伸（承重层） */}
        <span style={{
          fontFamily: SANS, fontWeight: 900, fontSize: `${fs * s}px`,
          letterSpacing: `${Math.round(fs * 0.03 * s)}px`, whiteSpace: 'nowrap',
          color: c2,
          WebkitTextStroke: `${Math.max(3, Math.round(fs * 0.12 * s))}px ${stroke}`,
          paintOrder: 'stroke fill',
          textShadow: layers.join(', '),
        }}>{text}</span>
        {/* 面层：渐变字面（绝对覆盖同位，产生「金属渐变字芯」） */}
        <span style={{
          position: 'absolute', left: 0, top: 0,
          fontFamily: SANS, fontWeight: 900, fontSize: `${fs * s}px`,
          letterSpacing: `${Math.round(fs * 0.03 * s)}px`, whiteSpace: 'nowrap',
          background: `linear-gradient(180deg, ${c1} 0%, ${c1} 38%, ${c2} 72%, ${c2} 100%)`,
          WebkitBackgroundClip: 'text', backgroundClip: 'text',
          WebkitTextFillColor: 'transparent', color: 'transparent',
        }}>{text}</span>
      </div>
    </div>
  );
};
