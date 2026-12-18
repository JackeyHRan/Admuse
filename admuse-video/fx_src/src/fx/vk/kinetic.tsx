// src/fx/vk/kinetic.tsx —— 逐字蹦出花字（剪映/抖音「卡点逐字弹」标准语法）
//
// 出处：美妆教程类样本 shot-002「这4步」/ shot-024「你怎么知道」逐字蹦出实测；
//      扩库（popword 一家独大 33/49，花字类缺「按节奏出字」的动态件）。
// 与 popword（WordPop48 荧光笔划带，整句一次弹）的区别：
//   kinetic = **逐字**错峰入场，每个字独立 spring + 落定微回弹 —— 有「节奏感」，
//   适合卡 BGM 鼓点/口播重音逐字砸；popword 是整句划重点，两者形态互补不可替代。
// 动效：每字延迟 stagger 帧入场 → spring 放大过冲（1.6→1）+ 上抛落下 + 轻微旋转，
//       全字落定后整体静止驻留 → 尾部硬切/淡出。
// 数据：{text, size, color, stroke, top, stagger, rise, rot, glow, fade}
// 硬约束：确定性纯函数（帧号→画面），无 CSS animation/随机（guards.determinism 口径）。
import React from 'react';
import {useCurrentFrame, useVideoConfig} from 'vk-fx';
import {CardFonts, SANS, useVScale} from './cardfonts';
import {clamp, vkSpring} from './util';

export const Kinetic: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = useVScale();
  const dur = e.end - e.start;
  const text: string = e.text || '';
  const chars = Array.from(text);
  // 字号：设计基准 1080 宽；按字数自适应收缩（留 8% 边距），下限 48
  const base = e.size || 104;
  const fs = Math.max(48, Math.min(base, Math.floor((1080 * 0.92) / Math.max(1, chars.length))));
  const stagger = e.stagger != null ? e.stagger : 3;      // 每字入场间隔帧
  const rise = e.rise != null ? e.rise : 46;              // 上抛高度 px（1080 基准）
  const rotAmp = e.rot != null ? e.rot : 8;               // 落定旋转幅度（度）
  const top = e.top != null ? e.top : 620;                // 1080 基准 y
  const color = e.color || '#FFFFFF';
  const stroke = e.stroke || '#1A1410';
  const fadeN = e.fade != null ? e.fade : 4;
  const out = fadeN > 0 ? clamp((dur - f) / fadeN) : 1;

  return (
    <div style={{
      position: 'absolute', left: 0, right: 0, top: `${top * s}px`,
      textAlign: 'center', pointerEvents: 'none', opacity: out,
    }}>
      <CardFonts />
      <div style={{display: 'inline-flex', alignItems: 'flex-end', justifyContent: 'center',
        gap: `${Math.round(fs * 0.04 * s)}px`, lineHeight: 1}}>
        {chars.map((c, i) => {
          const lf = f - i * stagger;                       // 该字的局部帧
          const p = lf <= 0 ? 0 : vkSpring(lf, {fps, damping: 12, stiffness: 240, mass: 0.5});
          // 入场：放大过冲 1.6→1 / 上抛落下 / 旋转回正（全部 p 的纯函数）
          const scale = 1.6 - 0.6 * p;
          const dy = rise * (1 - p) * s;
          const rot = rotAmp * (1 - p) * (i % 2 ? -1 : 1);
          return (
            <span key={i} style={{
              display: 'inline-block',
              fontFamily: SANS, fontWeight: 900,
              fontSize: `${fs * s}px`,
              color,
              opacity: clamp(p * 2.2),
              transform: `translateY(${dy.toFixed(2)}px) scale(${scale.toFixed(3)}) rotate(${rot.toFixed(2)}deg)`,
              transformOrigin: '50% 70%',
              WebkitTextStroke: `${Math.max(2, Math.round(fs * 0.085 * s))}px ${stroke}`,
              paintOrder: 'stroke fill',
              textShadow: e.glow
                ? `0 0 ${Math.round(22 * s)}px ${e.glow}, 0 ${Math.round(6 * s)}px ${Math.round(16 * s)}px rgba(0,0,0,0.45)`
                : `0 ${Math.round(6 * s)}px ${Math.round(16 * s)}px rgba(0,0,0,0.45)`,
              whiteSpace: 'pre',
            }}>{c === ' ' ? '\u00A0' : c}</span>
          );
        })}
      </div>
    </div>
  );
};
