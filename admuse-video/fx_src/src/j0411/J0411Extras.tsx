import React from 'react';
import {AbsoluteFill, interpolate, spring, useCurrentFrame, useVideoConfig} from 'vk-fx';

// J038-1 专用扩展卡：quote（引用卡）/ split（左右分屏对比）/ stack（症状卡堆叠拆解）
export const J0411C = {
  paper: '#F3EFE4', ink: '#16110D', yellow: '#FFD24D', red: '#DA563F',
  green: '#2E8B72', gray: '#8FA6A0', dim: '#5A5048',
};
const FONT = 'NotoSansSC';
const FONT_BIG = 'J0411Big';
const clamp = {extrapolateLeft: 'clamp' as const, extrapolateRight: 'clamp' as const};
const useLocal = (a: number, b: number) => {
  const frame = useCurrentFrame(); const {fps} = useVideoConfig();
  return {frame, fps, local: frame - a * fps, durF: Math.max(1, Math.round((b - a) * fps)),
          active: frame >= a * fps && frame <= b * fps};
};
const pop = (local: number, fps: number, stiffness = 200) =>
  spring({frame: local, fps, config: {damping: 14, stiffness, mass: 0.55}});

// ── quote：顶部引用条 +「广告原话」角标（第一帧即可出现，不挡脸）──
export const QuoteCard: React.FC<{text: string; tag?: string; g_start: number; g_end: number}> = ({text, tag, g_start, g_end}) => {
  const {fps, local, durF, active} = useLocal(g_start, g_end);
  const {width: W} = useVideoConfig();
  if (!active) return null;
  const p = pop(local, fps, 240);
  const out = interpolate(local, [durF - 4, durF], [1, 0], clamp);
  // 按「可容两行」预算字号，避免最后一个字孤字换行；上限 38 保证 15-16 字也排得开
  const fs = Math.max(28, Math.min(38, Math.floor((W * 0.80 * 2) / Math.max(1, text.length))));
  return (
    <AbsoluteFill style={{justifyContent: 'flex-start', alignItems: 'center', pointerEvents: 'none'}}>
      <div style={{
        position: 'relative',
        marginTop: 196, width: '92%', transform: `translateY(${(1 - p) * -40}px)`, opacity: out,
        background: 'rgba(18,13,10,0.88)', border: `3px solid ${J0411C.red}`, borderRadius: 10,
        padding: '16px 22px 18px', boxShadow: '0 8px 26px rgba(0,0,0,0.5)',
      }}>
        <div style={{
          position: 'absolute', top: -22, left: 16, background: J0411C.red, color: '#fff',
          fontFamily: FONT, fontSize: 24, fontWeight: 800, padding: '3px 14px', borderRadius: 5, letterSpacing: 2,
        }}>{tag ?? '长辈的说法'}</div>
        <div style={{fontFamily: FONT, fontSize: fs, fontWeight: 700, color: '#F2E7D5', lineHeight: 1.35, textAlign: 'center'}}>
          {text}
        </div>
      </div>
    </AbsoluteFill>
  );
};

// ── split：左右分屏价签（货架方案 ¥??? / 你嘴里 ¥0）──
export const SplitCard: React.FC<{left: string[]; right: string[]; sub?: string; g_start: number; g_end: number}> = ({left, right, sub, g_start, g_end}) => {
  const {fps, local, durF, active} = useLocal(g_start, g_end);
  if (!active) return null;
  const p = pop(local, fps, 180);
  const out = interpolate(local, [durF - 4, durF], [1, 0], clamp);
  const leftX = interpolate(p, [0, 1], [-420, 0]);
  const rightX = interpolate(p, [0, 1], [420, 0]);
  const panel = (side: 'L' | 'R') => {
    const [label, price] = side === 'L' ? left : right;
    const hot = side === 'R';
    return (
      <div style={{
        flex: 1, margin: '0 10px', padding: '28px 12px 34px', borderRadius: 16,
        background: hot ? 'rgba(46,139,114,0.92)' : 'rgba(24,18,14,0.9)',
        border: `4px solid ${hot ? J0411C.yellow : J0411C.dim}`, textAlign: 'center',
        boxShadow: '0 10px 30px rgba(0,0,0,0.5)', transform: `translateX(${side === 'L' ? leftX : rightX}px)`, opacity: out,
      }}>
        <div style={{fontFamily: FONT, fontSize: 34, fontWeight: 700, color: hot ? '#EAF6F1' : '#C9BFB2'}}>{label}</div>
        <div style={{fontFamily: FONT_BIG, fontSize: hot ? 96 : 78, fontWeight: 900, color: hot ? J0411C.yellow : '#E0553A', marginTop: 6, textShadow: '0 4px 14px rgba(0,0,0,0.5)'}}>{price}</div>
      </div>
    );
  };
  return (
    <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center', pointerEvents: 'none'}}>
      <div style={{width: '94%', display: 'flex', alignItems: 'stretch', opacity: p}}>
        {panel('L')}{panel('R')}
      </div>
      <div style={{fontFamily: FONT, fontSize: 30, color: '#EFE3D2', marginTop: 22, fontWeight: 700, textShadow: '0 2px 8px #000', opacity: out}}>
        {sub ?? ''}
      </div>
    </AbsoluteFill>
  );
};

// ── stack：三张阶梯卡依次砸入 → 整组变灰打红叉 → 结论 ──
export const StackCard: React.FC<{items: string[]; text?: string; at?: number[]; g_start: number; g_end: number}> = ({items, text, at, g_start, g_end}) => {
  const {fps, local, durF, active} = useLocal(g_start, g_end);
  if (!active) return null;
  const step = Math.max(8, Math.round(fps * 0.42));
  // v7：at = 逐条目口播 ASR 帧（局部），条目在对应口播词出现帧才入场，不剧透后面的文字
  const allIn = at ? at[at.length - 1] : step * items.length;
  const grey = interpolate(local, [allIn + 4, allIn + 12], [0, 1], clamp);
  const xOn = interpolate(local, [allIn + 10, allIn + 20], [0, 1], clamp);
  const out = interpolate(local, [durF - 4, durF], [1, 0], clamp);
  const verdict = interpolate(local, [allIn + 22, allIn + 34], [0, 1], clamp);
  return (
    <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center', pointerEvents: 'none', opacity: out}}>
      <div style={{position: 'relative'}}>
        {items.map((it, i) => {
          const lp = local - (at ? at[i] : i * step);
          const p = pop(Math.max(-6, lp), fps, 320);
          const sc = interpolate(p, [0, 1], [1.5, 1]);
          return (
            <div key={i} style={{
              transform: `scale(${sc})`, margin: '0 0 16px', textAlign: 'center',
              filter: `grayscale(${grey})`, opacity: interpolate(p, [0, 1], [0, 1], clamp),
            }}>
              <span style={{
                display: 'inline-block', fontFamily: FONT, fontSize: 56, fontWeight: 800,
                color: '#F6EEDF', background: 'rgba(20,15,11,0.86)', border: `3px solid ${J0411C.dim}`,
                borderRadius: 10, padding: '10px 26px', transform: `rotate(${i % 2 ? 1.2 : -1.2}deg)`,
                WebkitTextStroke: '1px rgba(0,0,0,0.5)', paintOrder: 'stroke fill',
              }}>{it}</span>
            </div>
          );
        })}
        {xOn > 0 && (
          <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center', opacity: xOn}}>
            <svg width="300" height="300" viewBox="0 0 100 100">
              <line x1="14" y1="14" x2="86" y2="86" stroke={J0411C.red} strokeWidth="9" strokeLinecap="round"/>
              <line x1="86" y1="14" x2="14" y2="86" stroke={J0411C.red} strokeWidth="9" strokeLinecap="round"/>
            </svg>
          </AbsoluteFill>
        )}
      </div>
      {text && verdict > 0 && (
        <div style={{
          marginTop: 12, fontFamily: FONT_BIG, fontSize: 62, fontWeight: 900, color: J0411C.yellow,
          WebkitTextStroke: '4px #1A120C', paintOrder: 'stroke fill', opacity: verdict,
          transform: `scale(${interpolate(verdict, [0, 1], [0.8, 1])})`,
        }}>{text}</div>
      )}
    </AbsoluteFill>
  );
};

// ── 左侧竖排常驻标识 ──
export const SideMark: React.FC<{text: string}> = ({text}) => {
  const {height: H} = useVideoConfig();
  return (
    <div style={{
      position: 'absolute', left: 26, top: H * 0.30, fontFamily: FONT, fontSize: 25,
      fontWeight: 700, color: 'rgba(255,255,255,0.94)', letterSpacing: 3,
      writingMode: 'vertical-rl', textShadow: '0 2px 8px rgba(0,0,0,0.8)',
      borderLeft: `4px solid ${J0411C.yellow}`, paddingLeft: 12,
    }}>{text}</div>
  );
};
