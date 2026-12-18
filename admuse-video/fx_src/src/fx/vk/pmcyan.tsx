import React from 'react';
import {AbsoluteFill, useCurrentFrame, useVideoConfig, interpolate} from 'vk-fx';
import {adapt, shadowOf, lum, cr} from './pmcontrast';

// Cyan reference uses seconds, not fixed frame counts; zero fades are hard cuts.
function opacity(f, e, fps) {
  const t = f / fps, dur = Math.max(1, e.end-e.start) / fps;
  const clamp = {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'};
  const fin = e.fin ?? 0.18, fout = e.fout ?? 0.16;
  if (e.off != null && t >= e.off) return 0;
  return Math.min(fin > 0 ? interpolate(t, [0, fin], [0,1], clamp) : 1,
    fout > 0 ? interpolate(t, [dur-fout, dur], [1,0], clamp) : 1);
}

export function CyanText({e}) {
  const {fps} = useVideoConfig(), f = useCurrentFrame();
  const {color, halo} = adapt(e, e.color || '#F4F8F9', e.alt);
  const fragments = e.parts || [{text: e.text || '', color}];
  return <AbsoluteFill pointerEvents="none">
    <div data-vk-bg-probe="main" style={{position:'absolute', left:e.right == null ? (e.lx ?? 132) : undefined,
      right:e.right, top:e.top ?? 414, opacity:opacity(f,e,fps)}}>
      <div style={{position:'relative', fontFamily:e.font || 'VKSans', fontWeight:e.weight ?? 800,
        fontSize:e.fontSize ?? 44, letterSpacing:e.letterSpacing ?? 3, whiteSpace:'nowrap',
        color, textShadow:shadowOf(e.shadow ?? '0 1px 5px rgba(30,60,70,0.4)',halo)}}>
        {fragments.map((p,i) => <span key={i} style={{color:p.color ? adapt(e,p.color,e.alt).color : color}}>{p.text}</span>)}
      </div>
    </div>
  </AbsoluteFill>;
}

export function CyanBar({e}) {
  const {fps} = useVideoConfig(), f = useCurrentFrame();
  const fill = e.fill || '#7EB3B6', fg = e.color || '#F4F8F9';
  const sample = e.adaptive === false ? null : e._bgSamples?.main;
  // Keep the original teal and geometry; only increase translucency on conflict.
  const originalAlpha = e.alpha ?? 0.55;
  const conflict = sample && (sample.busy || cr(lum(fg), originalAlpha*lum(fill)+(1-originalAlpha)*sample.linear) < 3);
  const alpha = conflict ? Math.max(originalAlpha, sample.busy ? 0.85 : 0.75) : originalAlpha;
  const plateL = sample ? alpha*lum(fill)+(1-alpha)*sample.linear : null;
  const halo = sample && cr(lum(fg),plateL) < 4.5 ? {rgb:'10,12,14',a:0.35} : null;
  return <AbsoluteFill pointerEvents="none">
    <div data-vk-bg-probe="main" style={{position:'absolute',left:e.lx ?? 680,top:e.top ?? 136,
      width:e.w ?? 560,height:e.h ?? 58,opacity:opacity(f,e,fps)}}>
      <div data-vk-collision="background" style={{position:'absolute',inset:0,background:fill,opacity:alpha}}/>
      <div style={{position:'absolute',inset:0,display:'flex',alignItems:'center',justifyContent:'center',
        fontFamily:'VKSans',fontWeight:e.weight ?? 700,fontSize:e.fontSize ?? 36,
        color:fg,textShadow:sample ? shadowOf('',halo) : undefined,
        letterSpacing:e.letterSpacing ?? 4,whiteSpace:'nowrap'}}>{e.text || ''}</div>
    </div>
  </AbsoluteFill>;
}

export function CyanCard({e}) {
  const {fps,width} = useVideoConfig(), f = useCurrentFrame();
  const row = (text,i) => {
    const r = adapt(e,e.color || '#FFFFFF',e.alt,`row${i}`);
    return <div style={{position:'absolute',top:i ? (e.top2 ?? 374) : (e.top1 ?? 310),width,
      display:'flex',justifyContent:'center',opacity:opacity(f,e,fps)}}>
      <div data-vk-bg-probe={`row${i}`} style={{position:'relative'}}>
        <div style={{position:'relative',fontFamily:'VKSans',fontWeight:i ? 700 : 900,
          fontSize:i ? (e.fontSize2 ?? 38) : (e.fontSize1 ?? 62),color:r.color,
          letterSpacing:i ? (e.letterSpacing2 ?? 5) : (e.letterSpacing1 ?? 6),whiteSpace:'nowrap',
          textShadow:shadowOf('',r.halo)}}>{text}</div>
      </div>
    </div>;
  };
  return <AbsoluteFill pointerEvents="none">{row(e.line1 || '',0)}{row(e.line2 || '',1)}</AbsoluteFill>;
}

export function Intro({e}) {
  const {fps,width,height} = useVideoConfig(), f = useCurrentFrame();
  return <AbsoluteFill pointerEvents="none" style={{opacity:opacity(f,e,fps)}}>
    <img src={e.img} style={{width,height,objectFit:'cover',display:'block'}}/>
  </AbsoluteFill>;
}
