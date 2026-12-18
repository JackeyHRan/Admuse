import React from 'react';
import {AbsoluteFill, useCurrentFrame, useVideoConfig, interpolate} from 'vk-fx';
import {adapt, adaptStack, strokeFix, edgeRing, shadowOf, lum, cr} from './pmcontrast';
const F_HEAVY = 'VKSans', F_BOLD = 'HeiB';
const CL = {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'};
function winOf(e) { return Math.max(1, e.end - e.start); }
function fade(f, win) { return interpolate(f, [0, 5, Math.max(6, win-4), Math.max(7, win-1)], [0,1,1,0], CL); }
function charO(f, i) { return interpolate(f, [i*2, i*2+5], [0,1], CL); }
export function TopBanner({e}) {
  const f = useCurrentFrame();
  const {width: W, height: H} = useVideoConfig();
  const o = fade(f, winOf(e));
  const lx = e.lx ?? (W < H ? 80 : 420), top = e.top ?? (W < H ? 128 : 76), w = e.w ?? (W < H ? 560 : 440), h = e.h ?? (W < H ? 64 : 52);
  const bg = e.bg || '#576F46';
  const ring = edgeRing(e, bg);
  let fg = e.color || '#FFFFFF';
  if (e.adaptive !== false && e._bgSamples && cr(lum(fg), lum(bg)) < 3) fg = lum(bg) > 0.3 ? '#16181C' : '#FFFFFF';
  return (
    <AbsoluteFill pointerEvents="none">
      <div data-vk-bg-probe="main" data-vk-collision="background" style={{position: 'absolute', left: lx, top, width: w, height: h, borderRadius: 6,
                   backgroundColor: bg, opacity: o,
                   boxShadow: '0 2px 6px rgba(0,0,0,0.12)' + (ring ? `, 0 0 0 2px ${ring}` : '')}}/>
      <div style={{position: 'absolute', left: lx, top, width: w, height: h,
                   display: 'flex', alignItems: 'center', justifyContent: 'center',
                   fontFamily: e.font || F_BOLD, fontWeight: 700, fontSize: e.fontSize ?? (W < H ? 36 : 29),
                   color: fg, letterSpacing: e.letterSpacing ?? (W < H ? 4 : 3), opacity: o, whiteSpace: 'nowrap'}}>
        {e.text || ''}
      </div>
    </AbsoluteFill>
  );
}

export function GrabBand({e}) {
  const f = useCurrentFrame();
  const {width: W, height: H} = useVideoConfig();
  const win = winOf(e);
  const o = fade(f, win);
  const lx = e.lx ?? (W < H ? 150 : 858), top = e.top ?? (W < H ? 340 : 386);
  const dx = interpolate(f, [0, 5, Math.max(6, win - 1)], [26, 0, 0], CL);
  const fill = e.fill || '#799E62';
  const ring = edgeRing(e, fill);
  let fg = e.color || '#FFFFFF';
  if (e.adaptive !== false && e._bgSamples && cr(lum(fg), lum(fill)) < 3) fg = lum(fill) > 0.3 ? '#16181C' : '#FFFFFF';
  return (
    <AbsoluteFill pointerEvents="none">
      <div data-vk-bg-probe="main" style={{position: 'absolute', left: lx + dx, top, opacity: o}}>
        <svg width="420" height="100" viewBox="0 0 420 100" data-vk-collision="background">
          <path d="M16,58 C28,28 84,14 164,11 C254,7 344,10 394,30 C412,38 416,54 404,67
                   C378,88 298,97 208,95 C128,93 52,89 24,75 C11,68 9,66 16,58 Z"
                fill={fill} opacity="0.95" stroke={ring || 'none'} strokeWidth={ring ? 2.5 : 0}/>
        </svg>
        <div style={{position: 'absolute', left: 0, top: 0, width: 420, height: 100,
                     display: 'flex', alignItems: 'center', justifyContent: 'center',
                     fontFamily: e.font || F_BOLD, fontWeight: 700, fontSize: e.fontSize ?? (W < H ? 40 : 38),
                     color: fg, letterSpacing: e.letterSpacing ?? 2, whiteSpace: 'nowrap',
                     textShadow: '0 1px 3px rgba(40,60,30,0.35)'}}>
          {e.text || ''}
        </div>
      </div>
    </AbsoluteFill>
  );
}

export function LeftLabel({e}) {
  const f = useCurrentFrame();
  const {width: W, height: H} = useVideoConfig();
  const win = winOf(e);
  const white = e.style === 'white';
  const base = white ? (e.color || '#FFFFFF') : (e.color || '#0A5A38');
  const {color, halo} = adapt(e, base, e.alt);
  const isLight = halo ? lum(color) >= 0.18 : (white || lum(color) >= 0.6);
  // 白字压浅背景：两层暖棕柔影托住轮廓（用户指定全片白字+投影口径）
  const orig = isLight ? '0 2px 9px rgba(70,52,22,0.55), 0 0 3px rgba(70,52,22,0.30)'
                       : '0 1px 3px rgba(255,255,255,0.4)';
  const lx = e.lx ?? (W < H ? 44 : 56), top = e.top ?? (W < H ? 470 : 190);
  const fs = e.fontSize ?? 34, ls = e.letterSpacing ?? (W < H ? 8 : 10);
  const chars = Array.from(e.text || '');
  const wavyW = Math.max(80, chars.length * (fs + ls));
  const oAll = fade(f, win);
  const oWavy = interpolate(f, [3, 10], [0, 1], CL) * oAll;
  const wavyC = strokeFix(e, e.wavyColor || '#A6DC2E');
  return (
    <AbsoluteFill pointerEvents="none">
      <div data-vk-bg-probe="main" style={{position: 'absolute', left: lx, top}}>
        <div style={{position: 'relative', display: 'inline-block'}}>
          {e.backing ? (
            <div style={{position: 'absolute', left: -16, right: -16, top: -9, bottom: -9,
                         background: e.backing === true
                           ? 'linear-gradient(90deg, rgba(247,242,232,0.92) 0%, rgba(247,242,232,0.62) 52%, rgba(247,242,232,0.04) 100%)'
                           : String(e.backing),
                         borderRadius: 12, opacity: oAll,
                         boxShadow: '0 2px 10px rgba(70,55,30,0.10)'}}/>
          ) : null}
          <div style={{position: 'relative', fontFamily: e.font || F_BOLD, fontWeight: 700, fontSize: fs,
                       color, letterSpacing: ls, whiteSpace: 'nowrap',
                       textShadow: shadowOf(orig, halo)}}>
            {chars.map((ch, i) => <span key={i} style={{opacity: charO(f, i) * oAll}}>{ch}</span>)}
          </div>
        </div>
        {e.underline ? (
          <div style={{position: 'absolute', left: 0, right: 0, top: fs + 12,
                       height: e.underlineHeight ?? 4,
                       background: e.underlineColor || 'rgba(255,255,255,0.92)',
                       borderRadius: 2, opacity: oWavy}}/>
        ) : null}
        {e.wavy ? (
          <div style={{position: 'absolute', left: 0, top: fs + 8, opacity: oWavy}}>
            <svg width={wavyW} height={30} viewBox="0 0 320 30" preserveAspectRatio="none">
              <path d="M6,15 C 50,28 95,5 150,15 S 245,28 275,10 S 305,18 314,12"
                    fill="none" stroke={wavyC} strokeWidth={isLight ? 4 : 3.2} strokeLinecap="round"/>
            </svg>
          </div>
        ) : null}
      </div>
    </AbsoluteFill>
  );
}

export function Stack({e}) {
  const f = useCurrentFrame();
  const {width: W, height: H} = useVideoConfig();
  const win = winOf(e);
  const o = fade(f, win);
  const lines = (e.lines && e.lines.length) ? e.lines : ['滋 养', '补 水', '保 湿'];
  const lx = e.lx ?? (W < H ? 64 : 287), top = e.top ?? (W < H ? 560 : 264);
  const gap = e.gap ?? (W < H ? 78 : 81), indent = e.indent ?? (W < H ? 44 : 46), fs = e.fontSize ?? (W < H ? 54 : 56);
  const {color, halo} = adaptStack(e, e.color || '#0A5A38', e.alt);
  return (
    <AbsoluteFill pointerEvents="none">
      {lines.map((t, i) => {
        const oo = interpolate(f, [i * 4, i * 4 + 4, Math.max(i * 4 + 5, win - 1)], [0, 1, 1], CL);
        return (
          <div key={i} data-vk-bg-probe={`row${i}`} style={{position: 'absolute', left: lx + i * indent, top: top + i * gap,
                               opacity: oo * o}}>
            <div style={{position: 'relative', fontFamily: e.font || F_BOLD, fontWeight: 700, fontSize: fs,
                         color, letterSpacing: e.letterSpacing ?? 8, whiteSpace: 'nowrap',
                         textShadow: shadowOf('0 0 0 rgba(0,0,0,0)', halo)}}>
              {t}
            </div>
          </div>
        );
      })}
    </AbsoluteFill>
  );
}

export function EndTitle({e}) {
  const f = useCurrentFrame();
  const {width: W, height: H} = useVideoConfig();
  const o = fade(f, winOf(e));
  const r1 = adapt(e, e.color1 || '#151515', e.alt1, 'row0');
  const r2 = adapt(e, e.color2 || '#448574', e.alt2, 'row1');
  const row = (slot, text, r, top, fs, ls, font, weight) => (
    <div style={{position: 'absolute', left: 0, top, width: W, display: 'flex',
                 justifyContent: 'center', opacity: o}}>
      <div data-vk-bg-probe={slot} style={{position: 'relative'}}>
        <div style={{position: 'relative', fontFamily: font, fontWeight: weight, fontSize: fs,
                     color: r.color, letterSpacing: ls, whiteSpace: 'nowrap',
                     textShadow: shadowOf(lum(r.color) >= 0.6
                       ? '0 2px 8px rgba(70,52,22,0.5)' : '0 0 0 rgba(0,0,0,0)', r.halo)}}>
          {text}
        </div>
      </div>
    </div>
  );
  return (
    <AbsoluteFill pointerEvents="none">
      {e.line1 ? row('row0', e.line1, r1, e.top1 ?? (W < H ? 470 : 22), e.fontSize1 ?? 56, e.letterSpacing1 ?? 3, e.font1 || F_HEAVY, 900) : null}
      {e.line2 ? row('row1', e.line2, r2, e.top2 ?? (W < H ? 550 : 92), e.fontSize2 ?? 44, e.letterSpacing2 ?? 12, e.font2 || F_BOLD, 700) : null}
    </AbsoluteFill>
  );
}

export function PName({e}) {
  const f = useCurrentFrame();
  const {width: W, height: H} = useVideoConfig();
  const o = fade(f, winOf(e));
  const {color, halo} = adapt(e, e.color || '#5E9E8C', e.alt);
  return (
    <AbsoluteFill pointerEvents="none">
      <div style={{position: 'absolute', left: 0, top: e.top ?? (W < H ? 1000 : 30), width: W, display: 'flex',
                   justifyContent: 'center', opacity: o}}>
        <div data-vk-bg-probe="main" style={{position: 'relative'}}>
          <div style={{position: 'relative', fontFamily: e.font || F_BOLD, fontWeight: 700,
                       fontSize: e.fontSize ?? 44, color, letterSpacing: e.letterSpacing ?? 3,
                       whiteSpace: 'nowrap',
                       textShadow: shadowOf('0 1px 4px rgba(255,255,255,0.7)', halo)}}>
            {e.text || ''}
          </div>
        </div>
      </div>
    </AbsoluteFill>
  );
}

// ── 毛玻璃底块（真实背景模糊 backdropFilter；商业质感促销条/信息条）──
function rgbaOf(hex, a) {
  const n = parseInt(String(hex || '#FFFFFF').replace('#', ''), 16);
  return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
}

export function GlassPanel({e}) {
  const f = useCurrentFrame();
  const {width: W, height: H} = useVideoConfig();
  const win = winOf(e);
  const o = fade(f, win);
  const dx = interpolate(f, [0, 5, Math.max(6, win - 1)], [18, 0, 0], CL);
  const lx = e.lx ?? (W < H ? 150 : 846), top = e.top ?? (W < H ? 340 : 382);
  const w = e.w ?? (W < H ? 520 : 400), h = e.h ?? (W < H ? 96 : 86);
  const blur = e.blur ?? 16;
  return (
    <AbsoluteFill pointerEvents="none">
      <div data-vk-bg-probe="main" data-vk-collision="background" style={{position: 'absolute', left: lx + dx, top, width: w, height: h,
                   borderRadius: e.radius ?? 20,
                   background: rgbaOf(e.tint || '#FFF9F0', e.alpha ?? 0.55),
                   backdropFilter: `blur(${blur}px) saturate(1.25) brightness(1.04)`,
                   WebkitBackdropFilter: `blur(${blur}px) saturate(1.25) brightness(1.04)`,
                   border: `1.5px solid ${e.borderColor || 'rgba(255,255,255,0.5)'}`,
                   boxShadow: '0 10px 28px rgba(40,56,44,0.20), inset 0 1px 0 rgba(255,255,255,0.35)',
                   opacity: o, display: 'flex', alignItems: 'center', justifyContent: 'center'}}>
        <div style={{fontFamily: e.font || F_BOLD, fontWeight: 700, fontSize: e.fontSize ?? (W < H ? 38 : 36),
                     color: e.color || '#2E5C4A', letterSpacing: e.letterSpacing ?? 2, whiteSpace: 'nowrap',
                     textShadow: '0 1px 2px rgba(255,255,255,0.4)'}}>
          {e.text || ''}
        </div>
      </div>
    </AbsoluteFill>
  );
}

