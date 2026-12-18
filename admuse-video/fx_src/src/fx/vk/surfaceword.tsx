import React from 'react';
import {AbsoluteFill, useCurrentFrame, useVideoConfig, interpolate, spring, Easing} from 'vk-fx';

/* ============================================================
   surfaceword · 复印拼贴字报（素面底片后期印字）
   来源：vk-261015-blanktest（留白构图 + 动画印字闭环验证）
   设计语言对齐 cool-music-video-hybrid §2.3 Typography 语法：
   Layer A hero word（4 类排版）+ echo 错版 + 胶带/撕边/grain 质感；
   动效 = spring 摔入 → hit 突压+echo 爆发 → 上抛离场（一镜一读）。
   约定：底片画面已按留白条款把字报区让空（素面无字），
   本组件把字报印进该区（锚点=逐镜实测帧对位）。
   ============================================================ */

// 确定性伪随机（fxlayer 垫片无 random 导出；同 seed 恒定）
const rand = (seed: string): number => {
  let h = 2166136261;
  for (let i = 0; i < seed.length; i++) {
    h ^= seed.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return ((h >>> 0) % 100000) / 100000;
};

const CREAM = '#F2EAD8';
const INK = '#191512';
const RED = '#C8321E';
const GOLD = '#B8912F';

const tornClip = (seed: string, n = 12): string => {
  const pts: string[] = [];
  for (let i = 0; i <= n; i++) {
    const x = (i / n) * 100;
    const yT = rand(`${seed}t${i}`) * 4.5;
    const yB = 100 - rand(`${seed}b${i}`) * 4.5;
    pts.push(`${x}% ${yT}%`);
    pts.unshift(`${x}% ${yB}%`);
  }
  return `polygon(${pts.join(', ')})`;
};

const GRAIN_URI =
  'data:image/svg+xml;utf8,' +
  encodeURIComponent(
    `<svg xmlns='http://www.w3.org/2000/svg' width='240' height='240'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='2'/><feColorMatrix type='saturate' values='0'/></filter><rect width='240' height='240' filter='url(%23n)' opacity='0.55'/></svg>`,
  );

const HALFTONE = `radial-gradient(circle, ${RED} 1.1px, transparent 1.4px) 0 0 / 7px 7px, radial-gradient(circle, ${RED} 0.9px, transparent 1.2px) 3px 3px / 9px 9px`;

// 排版变体（对齐 TYPE_SYS：ink-cream 大字卡 / stamp 盖章条 / tag 小纸条 / cue 钩子问句）
const STYLE_OF: Record<string, {pad: number; echo: 'gold' | 'red' | 'none'; scale: number; rot?: number}> = {
  big: {pad: 0.22, echo: 'gold', scale: 1.0},
  stamp: {pad: 0.16, echo: 'red', scale: 0.82, rot: -2},
  tag: {pad: 0.1, echo: 'none', scale: 0.55, rot: 2.5},
  cue: {pad: 0.18, echo: 'gold', scale: 0.9, rot: -1.5},
};

export const SurfaceWord: React.FC<{e: any}> = ({e}) => {
  const frame = useCurrentFrame();
  const {fps, width, height} = useVideoConfig();

  const st = STYLE_OF[e.kind] || STYLE_OF.big;
  const durF = Math.max(2, Math.round((e.dur || (e.end - e.start) / 24) * 24));
  if (frame < 0 || frame > durF + 8) return null;

  // 派生（e.id 作 seed：撕边/微转恒定；改 id = 换卡）
  const R = (k: string) => rand(`${e.id}:${k}`);
  const rot = (st.rot ?? 0) + (R('rot') - 0.5) * 4;
  const rows = String(e.word || 'WORD').split(' ');
  const toneInk = e.tone !== 'cream'; // ink=深字米纸；cream=米字墨纸（暗区用）
  const mainColor = toneInk ? INK : CREAM;
  const plateBg = toneInk ? CREAM : INK;

  // gate weave 全层微晃
  const weave = {x: Math.sin(frame / 7.3) * 0.8, y: Math.cos(frame / 9.1) * 0.7, r: Math.sin(frame / 11.7) * 0.15};
  // enter: spring 摔入
  const sIn = spring({frame, fps, config: {damping: 11, mass: 0.55}});
  const inScale = interpolate(sIn, [0, 1], [1.16, 1]);
  const inOp = interpolate(frame, [0, 2], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  // exit: 上抛离场
  const outT = interpolate(frame, [durF, durF + 8], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.in(Easing.cubic)});
  // hit: 突压 + echo 爆发（≈ prompt 里 deform on hits 的代码化）
  const hitAt = st.echo !== 'none' ? Math.round(durF * 0.45) : -1;
  let hitScaleY = 1;
  if (hitAt >= 0 && frame >= hitAt && frame < hitAt + 5) {
    hitScaleY = interpolate(frame, [hitAt, hitAt + 1.2, hitAt + 5], [1, 0.9, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp', easing: Easing.out(Easing.cubic)});
  }
  let boost = 0.35;
  if (hitAt >= 0) {
    const dt = frame - hitAt;
    if (dt >= 0 && dt < 16) {
      const s = spring({frame: dt, fps, config: {damping: 8, mass: 0.5}});
      boost = Math.max(boost, interpolate(s, [0, 1], [0.35, 1]));
    }
  }

  const fontSize = (e.w || 0.4) * width * 0.16 * st.scale;
  const lineH = fontSize * 1.06;
  const cx = (e.x ?? 0.5) * width;
  const cy = (e.y ?? 0.5) * height;

  return (
    <AbsoluteFill style={{pointerEvents: 'none'}}>
      <div
        style={{
          position: 'absolute',
          left: cx,
          top: cy,
          transform: `translate(-50%, -50%) translate(${weave.x}px, ${weave.y}px) rotate(${rot + weave.r}deg) scale(${inScale}) scaleY(${hitScaleY}) translateY(${outT * -40}px)`,
          opacity: inOp * (1 - outT),
          transformOrigin: 'center',
        }}
      >
        <div style={{position: 'relative', width: 'max-content'}}>
          {/* 纸底（撕边 + grain） */}
          <div style={{position: 'absolute', inset: `${-st.pad * 100}% ${-st.pad * 55}%`, background: plateBg, clipPath: tornClip(String(e.id)), boxShadow: '0 9px 24px rgba(15,10,6,0.4)'}} />
          <div style={{position: 'absolute', inset: `${-st.pad * 100}% ${-st.pad * 55}%`, clipPath: tornClip(String(e.id)), backgroundImage: `url(${GRAIN_URI})`, opacity: 0.15, mixBlendMode: toneInk ? 'multiply' : 'screen', backgroundSize: '180px'}} />
          {/* 胶带两条 */}
          {[0, 1].map((i) => (
            <div key={i} style={{position: 'absolute', top: i === 0 ? '-9%' : 'auto', bottom: i === 1 ? '-9%' : 'auto', left: i === 0 ? '14%' : '60%', width: '24%', height: '14%', background: 'rgba(238,228,200,0.5)', border: '1px solid rgba(255,255,255,0.35)', transform: `rotate(${i === 0 ? -7 : 6}deg)`}} />
          ))}
          {/* 字（多词折行堆叠，condensed 压缩模拟 ultra-black caps） */}
          <div style={{position: 'relative', display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 2}}>
            {rows.map((rw, i) => (
              <div key={i} style={{position: 'relative', fontFamily: '"Arial Black", Inter, sans-serif', fontWeight: 900, fontSize: lineH * (rows.length > 1 ? 0.92 : 1), lineHeight: 1.04, letterSpacing: '-0.01em', transform: 'scaleX(0.82)', whiteSpace: 'nowrap'}}>
                {st.echo === 'gold' && <span style={{position: 'absolute', left: -5, top: -3, color: GOLD, opacity: 0.75 * boost, mixBlendMode: toneInk ? 'multiply' : 'screen'}}>{rw}</span>}
                {st.echo === 'red' && <span style={{position: 'absolute', left: 3.5, top: 5, backgroundImage: HALFTONE, WebkitBackgroundClip: 'text', color: 'transparent', opacity: boost}}>{rw}</span>}
                <span style={{position: 'relative', color: mainColor}}>{rw}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </AbsoluteFill>
  );
};
