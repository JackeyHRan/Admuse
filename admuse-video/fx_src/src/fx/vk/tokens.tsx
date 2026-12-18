// src/fx/vk/tokens.tsx —— 设计 token（JS 通道 runtime 10_style.js 的 TSX 移植，VK-CH1）。
//
// 出处：长视频拆解档案 + J048/J061 二轮逐镜研究回填。
// **色值/参数一个不改**（行为零变化铁律）；所有 vk 组件只从这里取色/取样式，
// 禁硬编码色值散落各处。
import React from 'react';

export const C = {
  gold: '#E5B54B',
  goldLite: '#F3D789',
  goldBright: '#FFD24D',
  goldPale: '#F9ECC0',
  ink: '#060A13',
  inkSoft: '#0B0F1A',
  paper: '#F3EFE4',
  text: '#F0E9D8',
  textDim: '#C7D2E4',
  steel: '#8FA3C8',
  steelDim: '#66758F',
  green: '#7FD8A0',
  red: '#E8B4B4',
  redHot: '#FF7B7B',
};

/** 金属质感文字（v5 口径：纯色 + textShadow 发光＝确定性渲染）。 */
export const metalStyle = (size: number, ls = 4, gold = false): React.CSSProperties => ({
  fontSize: `${size}px`,
  fontWeight: '900',
  letterSpacing: `${ls}px`,
  lineHeight: '1.12',
  color: gold ? '#F2CE6E' : '#E9EFF8',
  textShadow: gold
    ? '0 2px 5px rgba(0,0,0,0.55), 0 0 20px rgba(229,181,75,0.3)'
    : '0 2px 5px rgba(0,0,0,0.55)',
});

/** 3D bevel 金（钩子大标题用）。 */
export const bevelGold: React.CSSProperties = {
  color: '#F5D87A',
  textShadow:
    '0 1px 0 #C89B3C,0 2px 0 #A87E28,0 3px 0 #8A651D,0 4px 0 #6E4E14,0 5px 0 #52390E,' +
    '0 10px 26px rgba(0,0,0,0.72),0 0 44px rgba(229,181,75,0.40)',
};

/** 卡壳：3D 微倾斜 + 分层阴影（长视频拆解 shot-081 立体卡语法）。 */
export const tilt = (dir = 1): React.CSSProperties => ({
  transform: `perspective(900px) rotateY(${dir * -5}deg)`,
  transformStyle: 'preserve-3d',
  boxShadow: '0 26px 50px rgba(0,0,0,0.6), 0 8px 18px rgba(0,0,0,0.4)',
});

export const cardShell: React.CSSProperties = {
  border: '2px solid rgba(150,170,205,0.4)',
  borderRadius: '16px',
  overflow: 'hidden',
  background: 'linear-gradient(163deg,#121826 0%,#0A0E17 60%,#070A11 100%)',
  boxShadow: '0 22px 48px rgba(0,0,0,0.62)',
};

export const goldBox: React.CSSProperties = {
  border: '3px solid #E5B54B',
  borderRadius: '12px',
  background: 'rgba(229,181,75,0.07)',
  boxShadow: '0 0 22px rgba(229,181,75,0.16)',
};

// ── 仿射伪3D 舞台（收编自 J041-3.1 `Screen affine` / J063 v5，家规 044）────────
// 口径：perspective 1500 / perspectiveOrigin 50% 45% / rotateY(-9°) rotateX(1.5°)
//      / 窗内慢推 ≤2.5%（不抢眼）。
// **家规 044（J063 v5）**：仿射只给**全屏数据屏**（full 层的 infoscreen/abtable/
//   versus/...）；浮卡、chip、落版、字幕一律平面。
// 用法：<AffineStage><div style={{transform: affinePush(f, dur, d.angle, d.tilt)}}>…</div></AffineStage>
//      （底图/渐变底留在 AffineStage 外，仿射只包内容层）
import {clamp} from './util';

export const AffineStage: React.FC<{children?: React.ReactNode}> = ({children}) => (
  <div style={{position: 'absolute', inset: 0, perspective: '1500px', perspectiveOrigin: '50% 45%'}}>
    <div style={{position: 'absolute', inset: 0, transformStyle: 'preserve-3d'}}>{children}</div>
  </div>
);

/** 仿射慢推：窗内线性 1→1.025（J041-3.1 口径 ≤2.5%；= VK.affinePush 逐字移植）。 */
export const affinePush = (f: number, dur: number, angle = -9, tiltDeg = 1.5): string => {
  const z = 1 + 0.025 * clamp(dur > 0 ? f / dur : 1);
  return `scale(${z.toFixed(4)}) rotateY(${angle}deg) rotateX(${tiltDeg}deg)`;
};

/** 2D 缓慢漂移（收编自 J063 Screen drift；= VK.drift 逐字移植）。
 *  给全屏底图/底视频「活着」的感觉：缩放 1→1.045 + 平移 + 微旋，全窗线性。
 *  注：chapter 的 Ken-Burns 背景（scale 1→1.045）是同族的另一口径，勿重复叠加。 */
export const drift = (f: number, dur: number): React.CSSProperties => {
  const dt = clamp(dur > 0 ? f / dur : 1);
  return {
    transformOrigin: '50% 45%',
    transform:
      `scale(${(1 + 0.045 * dt).toFixed(4)}) ` +
      `translate(${(-8 * dt).toFixed(2)}px,${(-5 * dt).toFixed(2)}px) rotate(${(-0.35 * dt).toFixed(3)}deg)`,
  };
};
