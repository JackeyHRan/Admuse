// vk-261204-1332-16b2_fx.jsx —— mv pipeline 通用后期层（歌词卡 / CTA 砸卡 / 收尾板）
import React from 'react';
import {AbsoluteFill, useCurrentFrame, interpolate} from 'vk-fx';

const HEAVY = 'SourceHanSansSC';
const BOLD = 'NotoSansSC';
const INK = '#111111';
const CREAM = '#F1EBDD';
const RED = '#C51F2D';
const GOLD = '#C9A86A';

function clampOpt(f, a, b, from, to) {
  return interpolate(f, [a, b], [from, to], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
}

// 歌词卡：底部撕纸条 + 胶带，pop-in；accent=红条反白
export function Lyric({e}) {
  const f = useCurrentFrame();
  const W = Math.max(8, (e.end || 0) - (e.start || 0));
  const o = clampOpt(f, 0, 5, 0, 1) * (1 - clampOpt(f, W - 4, W - 1, 0, 1));
  const s = clampOpt(f, 0, 7, 0.86, 1);
  const rot = clampOpt(f, 0, 7, -2.6, -1.1);
  const accent = !!e.accent;
  return (
    <AbsoluteFill pointerEvents="none">
      <div style={{
        position: 'absolute', left: '50%', bottom: 92,
        transform: `translateX(-50%) rotate(${rot}deg) scale(${s})`,
        opacity: o,
        background: accent ? RED : CREAM,
        color: accent ? CREAM : INK,
        border: `3px solid ${INK}`,
        boxShadow: '6px 6px 0 rgba(17,17,17,0.85)',
        padding: '12px 34px',
        fontFamily: HEAVY, fontWeight: 900, fontSize: 54, letterSpacing: 3,
        whiteSpace: 'nowrap', lineHeight: 1.15,
        clipPath: 'polygon(0% 8%, 2% 0%, 98% 3%, 100% 12%, 99% 88%, 100% 100%, 3% 97%, 0% 90%)',
      }}>
        {e.text}
        <div style={{position: 'absolute', left: -26, top: -12, width: 58, height: 22,
                     background: 'rgba(232,217,168,0.85)', transform: 'rotate(-8deg)'}}/>
        <div style={{position: 'absolute', right: -24, bottom: -10, width: 52, height: 20,
                     background: 'rgba(232,217,168,0.85)', transform: 'rotate(7deg)'}}/>
      </div>
    </AbsoluteFill>
  );
}

// CTA 砸卡：上部弹跳，价格行 + 引导语行（文字全由画布 data 传入）
export function CtaCard({e}) {
  const f = useCurrentFrame();
  const W = Math.max(8, (e.end || 0) - (e.start || 0));
  const o = clampOpt(f, 0, 5, 0, 1) * (1 - clampOpt(f, W - 4, W - 1, 0, 1));
  const pop = clampOpt(f, 0, 8, 0.7, 1);
  const bounce = 1 + 0.028 * Math.sin(f / 3.2);
  return (
    <AbsoluteFill pointerEvents="none">
      <div style={{
        position: 'absolute', left: '50%', top: 108,
        transform: `translateX(-50%) rotate(-1.4deg) scale(${pop * bounce})`, opacity: o,
        textAlign: 'center',
      }}>
        <div style={{
          display: 'inline-block', background: RED, color: CREAM,
          border: `3px solid ${INK}`, boxShadow: '7px 7px 0 rgba(17,17,17,0.85)',
          padding: '14px 36px', fontFamily: HEAVY, fontWeight: 900,
          fontSize: 62, letterSpacing: 2, whiteSpace: 'nowrap',
          clipPath: 'polygon(0% 10%, 2% 0%, 98% 4%, 100% 14%, 99% 86%, 100% 100%, 2% 96%, 0% 88%)',
        }}>{e.l1}</div>
        <div style={{
          display: 'inline-block', marginTop: 16, background: CREAM, color: INK,
          border: `3px solid ${INK}`, boxShadow: '5px 5px 0 rgba(17,17,17,0.85)',
          padding: '8px 26px', fontFamily: HEAVY, fontWeight: 900,
          fontSize: 38, letterSpacing: 3, whiteSpace: 'nowrap',
          transform: 'rotate(1.6deg)',
        }}>{e.l2}</div>
      </div>
    </AbsoluteFill>
  );
}

// 收尾板：末拍全屏墨底金字
export function EndBoard({e}) {
  const f = useCurrentFrame();
  const o = clampOpt(f, 0, 9, 0, 1);
  const rise = clampOpt(f, 0, 12, 26, 0);
  return (
    <AbsoluteFill pointerEvents="none" style={{backgroundColor: INK, opacity: o}}>
      <div style={{
        position: 'absolute', left: '50%', top: '44%',
        transform: `translate(-50%, -50%) translateY(${rise}px)`,
        textAlign: 'center', width: '100%',
      }}>
        <div style={{fontFamily: HEAVY, fontWeight: 900, fontSize: 100, letterSpacing: 16,
                     color: GOLD, lineHeight: 1}}>{e.brand}</div>
        <div style={{fontFamily: HEAVY, fontWeight: 900, fontSize: 58, letterSpacing: 8,
                     color: CREAM, marginTop: 18}}>{e.name}</div>
        <div style={{width: 320, height: 3, background: GOLD, margin: '26px auto', opacity: 0.9}}/>
        <div style={{
          display: 'inline-block', background: RED, color: CREAM,
          padding: '10px 30px', fontFamily: HEAVY, fontWeight: 900,
          fontSize: 44, letterSpacing: 6,
          clipPath: 'polygon(0% 10%, 2% 0%, 98% 4%, 100% 14%, 99% 86%, 100% 100%, 2% 96%, 0% 88%)',
        }}>{e.tag}</div>
        <div style={{fontFamily: BOLD, fontWeight: 700, fontSize: 22, letterSpacing: 3,
                     color: 'rgba(241,235,221,0.66)', marginTop: 24}}>{e.sub}</div>
      </div>
    </AbsoluteFill>
  );
}

export const SCHEMAS = {
  Lyric: {text: ['str', true, '歌词行文本'], accent: ['bool', false, '红条反白']},
  CtaCard: {l1: ['str', true, '价格/机制行'], l2: ['str', true, '引导语']},
  EndBoard: {brand: ['str', true, '品牌词'], name: ['str', true, '品名'],
             tag: ['str', true, '标语'], sub: ['str', false, '副行']},
};

export const META = {EndBoard: {full: true}};
