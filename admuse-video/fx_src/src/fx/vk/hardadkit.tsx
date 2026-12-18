// src/fx/vk/hardadkit.tsx —— 硬广大字卡后期套（美妆硬广线标准件，18 件）
//
// 出处：硬广样例画布/批次 job-local jsx 标准化转正（261004）：
//   · montage 套（J102 参考片实测，硬广样例 hardad-montage_fx.jsx 直迁）：
//     Topcard 顶部大字卡 / Vertlabel 竖排白字标签 / Banner 底部商品横幅 /
//     Rushpop 抢购弹出 / Tinysub 免责小字 / Timecard 时间卡贴字 / Pipface PiP 脸窗
//   · street 套（原片 0012-890ddda6 逐帧实测，hardad-street_fx.jsx 直迁）：
//     Topclaim 顶部双行花字 / Nameplate 街采名牌 / Yellowbar 满幅黄条 /
//     Yellowsun 黄字黑描字幕 / Whitepill 白胶囊 / Softpatch 软模糊补丁 /
//     Prodbanner 底部品名+备案号横幅
//   · drama 套（扮老妇原片实测、数据驱动收敛版 = vk-261003-1836/2147 批次形态，
//     hardad-drama_fx.jsx 直迁）：Jtext 逐镜花字层 / Jbar 底部品名条 /
//     Jribbon 竖排「剧情演绎」警示 / Jdisc 常驻声明小字
//
// 坐标口径：720×1280 源实测 ×1.5 → 1080×1920 设计坐标，几何一律 ×useVScale
//   （任意画布宽等比缩放，1080 时 s=1 与设计位一致）。
// 颜色口径：**默认色 = 样例原色**（不传颜色字段即保持原样片版式）；
//   字段说明里标「可定制」的才是颜色/位置入口——要定制时逐事件传值，默认别动。
// 字体口径：SANS = NotoSansSC-Bold（旧 job-local HeiB 同文件）；
//   HEAVY = VKSans（画布 RenderPlan.fonts 可注册 SourceHanSansSC-Heavy，旧 VKSans 同位；
//   未注册时 compile 兜底中文字体）。
// 动效口径：入场 pop（scale 1.08→1 / 8f）+ 出场淡出（末 6f），确定性纯函数
//   （Tinysub/SoftPatch/ProdBanner = 常驻无出入淡，同旧版）。
// 数据契约见 videokit/fx/categories/c09_hardad.py。
import React from 'react';
import {useCurrentFrame, useVideoConfig, interpolate, AbsoluteFill} from 'vk-fx';
import {CardFonts, useVScale, SANS} from './cardfonts';

const HEAVY = 'VKSans, sans-serif';

const clamp01 = (v: number) => Math.min(1, Math.max(0, v));

// 入场 pop（scale 1.08→1 / 8f）+ 出场淡出（末 6f）
const env = (f: number, d: number) => ({
  o: Math.min(
    interpolate(f, [0, 8], [0, 1], {extrapolateRight: 'clamp'}),
    interpolate(f, [Math.max(8, d - 6), d - 1], [1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}),
  ),
  pop: interpolate(f, [0, 8], [1.08, 1], {extrapolateRight: 'clamp'}),
});

// 8 向描边（w = 描边半宽）
const stroke8 = (c: string, w: number) =>
  `${w}px 0 0 ${c}, ${-w}px 0 0 ${c}, 0 ${w}px 0 ${c}, 0 ${-w}px 0 ${c}, ` +
  `${w}px ${w}px 0 ${c}, ${-w}px ${-w}px 0 ${c}, ${w}px ${-w}px 0 ${c}, ${-w}px ${w}px 0 ${c}`;

// 双层描边文字：后层纯描边加粗、前层纯填充 → 粗轮廓综艺字效果（Jtext 用）
function StrokeText({text, fill, stroke, sw, style, abs = true}: any) {
  const base = {
    position: abs ? 'absolute' as const : 'relative' as const,
    fontFamily: SANS,
    fontWeight: 900,
    lineHeight: 1.15,
    ...style,
  };
  return (
    <div style={base}>
      <div style={{WebkitTextStroke: `${sw}px ${stroke}`, color: 'transparent', whiteSpace: 'pre'}}>{text}</div>
      <div style={{position: 'absolute', left: 0, right: 0, top: 0, whiteSpace: 'pre', color: fill || '#fff'}}>{text}</div>
    </div>
  );
}

// ── Topcard 顶部大字卡（chips 行 / bar 行带 emph 强调块 / text 行描边大字）──
// 位置/字号/颜色全在 rows 数据里（1080 设计坐标）；行级 bg/fg/emph 即定制入口。
export function Topcard({e}: any) {
  const s = useVScale();
  const f = useCurrentFrame();
  const d = Math.max(1, e.end - e.start);
  return (
    <AbsoluteFill pointerEvents="none">
      {(e.rows || []).map((row: any, i: number) => {
        const delay = i * 4;
        const oi = clamp01(interpolate(f - delay, [0, 8], [0, 1]));
        const out = interpolate(f, [Math.max(8, d - 6), d - 1], [1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
        const o = Math.min(oi, out);
        if (row.kind === 'chips') {
          return (
            <div key={i} style={{position: 'absolute', top: row.y * s, left: 0, right: 0, display: 'flex', justifyContent: 'center', gap: 13.5 * s, opacity: o, transform: `scale(${interpolate(f - delay, [0, 8], [1.08, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'})})`, transformOrigin: 'center top'}}>
              {(row.items || []).map((c: any, j: number) => (
                <div key={j} style={{background: c.bg, color: c.fg, borderRadius: 12 * s, padding: `${row.h * 0.16 * s}px ${18 * s}px`, fontSize: row.h * 0.52 * s, fontWeight: 900, lineHeight: 1.2}}>
                  {c.t}
                </div>
              ))}
            </div>
          );
        }
        if (row.kind === 'text') {
          const st = row.stroke || '#111';
          return (
            <div key={i} style={{position: 'absolute', top: row.y * s, left: 0, right: 0, textAlign: 'center', opacity: o, transform: `scale(${interpolate(f - delay, [0, 8], [1.08, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'})})`, transformOrigin: 'center top', color: row.fg, fontSize: row.h * 0.62 * s, fontWeight: 900, lineHeight: 1.25,
              textShadow: stroke8(st, 4.5 * s)}}>
              {row.t}
            </div>
          );
        }
        // bar（带可选 emph 强调块）
        const parts: {text: string; emph: boolean}[] = [];
        const em = row.emph ? row.emph.t : null;
        if (em) {
          const idx = row.t.indexOf(em);
          if (idx >= 0) {
            if (row.t.slice(0, idx)) parts.push({text: row.t.slice(0, idx), emph: false});
            parts.push({text: em, emph: true});
            if (row.t.slice(idx + em.length)) parts.push({text: row.t.slice(idx + em.length), emph: false});
          }
        }
        if (!parts.length) parts.push({text: row.t, emph: false});
        return (
          <div key={i} style={{position: 'absolute', top: row.y * s, left: 0, right: 0, display: 'flex', justifyContent: 'center', opacity: o, transform: `scale(${interpolate(f - delay, [0, 8], [1.08, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'})})`, transformOrigin: 'center top'}}>
            <div style={{background: row.bg, color: row.fg, padding: `${row.h * 0.14 * s}px ${26 * s}px`, fontSize: row.h * 0.55 * s, fontWeight: 900, lineHeight: 1.2, display: 'inline-flex', alignItems: 'center'}}>
              {parts.map((p, j) => (
                p.emph
                  ? <span key={j} style={{background: row.emph.bg, color: row.emph.fg, padding: `${2 * s}px ${11 * s}px`, borderRadius: 5 * s}}>{p.text}</span>
                  : <span key={j}>{p.text}</span>
              ))}
            </div>
          </div>
        );
      })}
    </AbsoluteFill>
  );
}

// ── Vertlabel 竖排白字标签（右缘「路人采访」）────────────────────────
export function Vertlabel({e}: any) {
  const s = useVScale();
  const x = (e.x ?? 1010) * s;
  const y0 = (e.y0 ?? 701) * s;
  const dy = (e.dy ?? 62) * s;
  const size = (e.size ?? 35) * s;
  return (
    <AbsoluteFill pointerEvents="none">
      <div style={{position: 'absolute', top: y0, left: x - size / 2, display: 'flex', flexDirection: 'column', alignItems: 'center', gap: dy - size}}>
        {[...String(e.t)].map((ch, i) => (
          <div key={i} style={{color: '#fff', fontSize: size, fontWeight: 700, lineHeight: 1, textShadow: `${3 * s}px ${3 * s}px 0 rgba(0,0,0,0.6)`}}>{ch}</div>
        ))}
      </div>
    </AbsoluteFill>
  );
}

// ── Banner 底部商品横幅（品名 + 痛点行）──────────────────────────────
export function Banner({e}: any) {
  const f = useCurrentFrame();
  const s = useVScale();
  const d = Math.max(1, e.end - e.start);
  const {o} = env(f, d);
  const y = (e.y ?? 1650) * s;
  const rows = (e.rows || []).map((r: any) => (typeof r === 'string' ? r : (r?.v ?? r?.text ?? '')));
  return (
    <AbsoluteFill pointerEvents="none">
      <div style={{position: 'absolute', top: y, left: 0, right: 0, display: 'flex', justifyContent: 'center', opacity: o}}>
        <div style={{background: 'rgba(0,0,0,0.55)', borderRadius: 12 * s, padding: `${11 * s}px ${24 * s}px`, textAlign: 'center'}}>
          <div style={{color: '#fff', fontSize: 32 * s, fontWeight: 900, letterSpacing: 1.5 * s}}>{rows[0]}</div>
          <div style={{color: '#ffd23e', fontSize: 26 * s, fontWeight: 700, marginTop: 4.5 * s}}>{rows[1]}</div>
        </div>
      </div>
    </AbsoluteFill>
  );
}

// ── Rushpop 抢购弹出（×N 位置 150ms 错峰 pop，J102 150ms stagger）────
//    pos 可定制：[{x,y}] 画幅比例 0–1（按序取用、超出个数循环）；不给=J102 三位
const POP_POS = [{x: 0.18, y: 0.42}, {x: 0.55, y: 0.55}, {x: 0.32, y: 0.68}];
export function Rushpop({e}: any) {
  const f = useCurrentFrame();
  const s = useVScale();
  const d = Math.max(1, e.end - e.start);
  const n = e.n ?? 3;
  // pos 两种写法都收：[{x,y}] 或 [[x,y]]（画幅比例 0–1）
  const pos: {x: number; y: number}[] = Array.isArray(e.pos) && e.pos.length
    ? e.pos.map((p: any) => (Array.isArray(p) ? {x: Number(p[0]), y: Number(p[1])} : p))
    : POP_POS;
  const stagger = 5;
  return (
    <AbsoluteFill pointerEvents="none">
      {Array.from({length: n}, (_, i) => {
        const p = pos[i % pos.length];
        const f0 = i * stagger;
        const life = Math.min(24, d - f0);
        const o = interpolate(f - f0, [0, 4, life - 6, life], [0, 1, 1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
        const sc = interpolate(f - f0, [0, 5, life], [0.4, 1.35, 1.05], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
        return (
          <div key={i} style={{position: 'absolute', left: `${p.x * 100}%`, top: `${p.y * 100}%`, opacity: o, transform: `scale(${sc})`, color: e.color || '#ff7a1a', fontSize: 56 * s, fontWeight: 900, textShadow: `4.5px 4.5px 0 rgba(0,0,0,0.55)`, whiteSpace: 'nowrap'}}>
            {e.t}
          </div>
        );
      })}
    </AbsoluteFill>
  );
}

// ── Tinysub 免责小字（「使用效果因人而异」/ 数据宣称来源小字）────────
// align='center'（默认，montage 套）| 'right'（street 套右对齐，距右 edge=right）
export function Tinysub({e}: any) {
  const s = useVScale();
  const right = e.align === 'right';
  return (
    <AbsoluteFill pointerEvents="none">
      <div style={{position: 'absolute', top: (e.y ?? 1580) * s, left: 0, right: right ? (e.right ?? 90) * s : 0,
        textAlign: right ? 'right' : 'center', color: 'rgba(255,255,255,0.92)', fontSize: (e.size ?? 24) * s, fontWeight: 400,
        textShadow: `1.5px 1.5px ${3 * s}px rgba(0,0,0,0.85)`}}>
        {e.text}
      </div>
    </AbsoluteFill>
  );
}

// ── Timecard 时间卡贴字（白卡=实拍道具，卡面零字；贴字=后期大字黑字）──
export function Timecard({e}: any) {
  const f = useCurrentFrame();
  const s = useVScale();
  const d = Math.max(1, e.end - e.start);
  const {o, pop} = env(f, d);
  return (
    <AbsoluteFill pointerEvents="none">
      <div style={{position: 'absolute', top: (e.y ?? 1130) * s, left: (e.x ?? 660) * s, transform: `translate(-50%,-50%) scale(${pop})`, opacity: o, color: '#111', fontSize: (e.size ?? 84) * s, fontWeight: 900, whiteSpace: 'nowrap'}}>
        {e.t}
      </div>
    </AbsoluteFill>
  );
}

// ── Pipface PiP 脸窗（img URI + 呼吸 + 白圈环；J102 cx=540 cy=220 d=327）
export function Pipface({e}: any) {
  const f = useCurrentFrame();
  const s = useVScale();
  const d = Math.max(1, e.end - e.start);
  const o = interpolate(f, [0, 8, Math.max(8, d - 8), d - 1], [0, 1, 1, 0], {extrapolateRight: 'clamp'});
  const breath = 1 + ((e.breath ?? 1.03) - 1) * Math.abs(Math.sin(f / 18));
  const size = (e.size ?? 490) * s;
  const z = e.zoom ?? 1;
  let imgStyle: React.CSSProperties = {width: '100%', height: '100%', objectFit: 'cover'};
  if (z > 1.001) {
    const ar = e.ar ?? 0.5625;
    const bx0 = (e.fx ?? 0.5) - 1 / (2 * z);
    const by0 = (e.fy ?? 0.35) - ar / (2 * z);
    imgStyle = {
      position: 'absolute', objectFit: 'fill', maxWidth: 'none',
      width: `${(z * 100).toFixed(3)}%`, height: `${(z / ar * 100).toFixed(3)}%`,
      left: `${(-bx0 * z * 100).toFixed(3)}%`, top: `${(-by0 * z / ar * 100).toFixed(3)}%`,
    };
  }
  return (
    <AbsoluteFill pointerEvents="none">
      <div style={{position: 'absolute', left: (e.x ?? 565) * s, top: (e.y ?? 85) * s, width: size, height: size, borderRadius: '50%', overflow: 'hidden', border: `${(e.border_w ?? 5) * s}px solid ${e.border || '#fff'}`, boxShadow: `0 ${12 * s}px ${36 * s}px rgba(0,0,0,0.35)`, opacity: o, transform: `scale(${breath})`, transformOrigin: 'center'}}>
        <img src={e.src} style={imgStyle} />
      </div>
    </AbsoluteFill>
  );
}

// ── Topclaim 顶部双行花字（line1 黄字黑描 / line2 白字红描）──────────
export function Topclaim({e}: any) {
  const f = useCurrentFrame();
  const s = useVScale();
  const d = Math.max(1, e.end - e.start);
  const {o, pop} = env(f, d);
  const line = (top: number, fs: number, text: string, fg: string, sc: string, key: string) => (
    <div key={key} style={{position: 'absolute', top: top * s, left: 0, right: 0, textAlign: 'center',
      opacity: o, transform: `scale(${pop})`, transformOrigin: 'center top', color: fg, fontSize: fs * s,
      fontWeight: 900, lineHeight: 1.3, textShadow: stroke8(sc, 5 * s), whiteSpace: 'nowrap'}}>
      {text}
    </div>
  );
  return (
    <AbsoluteFill pointerEvents="none">
      {line(108, e.size1 ?? 84, e.l1, '#ffe01a', '#111', 'l1')}
      {line(200, e.size2 ?? 104, e.l2, '#ffffff', '#e8232a', 'l2')}
    </AbsoluteFill>
  );
}

// ── Nameplate 白底黑字名牌（街采身份牌，贴左缘）──────────────────────
export function Nameplate({e}: any) {
  const f = useCurrentFrame();
  const s = useVScale();
  const d = Math.max(1, e.end - e.start);
  const {o, pop} = env(f, d);
  return (
    <AbsoluteFill pointerEvents="none">
      <div style={{position: 'absolute', left: 0, top: (e.y ?? 1088) * s, opacity: o, transform: `scale(${pop})`, transformOrigin: 'left center'}}>
        <div style={{background: '#fff', color: '#111', borderRadius: 11 * s, padding: `${30 * s}px ${90 * s}px`, fontSize: (e.size ?? 75) * s, fontWeight: 900, whiteSpace: 'nowrap', boxShadow: `0 ${6 * s}px ${18 * s}px rgba(0,0,0,0.28)`}}>
          {e.t}
        </div>
      </div>
    </AbsoluteFill>
  );
}

// ── Yellowbar 满幅黄条黑 900 溢出大字（原片台词超画幅、右裁切）──────
export function Yellowbar({e}: any) {
  const f = useCurrentFrame();
  const s = useVScale();
  const d = Math.max(1, e.end - e.start);
  const {o, pop} = env(f, d);
  const h = (e.h ?? 197) * s;
  return (
    <AbsoluteFill pointerEvents="none">
      <div style={{position: 'absolute', left: 0, right: 0, top: (e.y ?? 1233) * s, height: h,
        background: '#ffd400', opacity: o, transform: `scale(${pop})`, transformOrigin: 'center top', overflow: 'hidden'}}>
        <div style={{height: '100%', display: 'flex', alignItems: 'center'}}>
          <div style={{color: '#111', fontSize: (e.size ?? 107) * s, fontWeight: 900, whiteSpace: 'nowrap', paddingLeft: 60 * s, lineHeight: 1}}>
            {e.t}
          </div>
        </div>
      </div>
    </AbsoluteFill>
  );
}

// ── Yellowsun 黄字黑描边底部字幕（原 VO 段逐句；常规单已 vk 字幕接管，复刻留用）
export function Yellowsun({e}: any) {
  const f = useCurrentFrame();
  const s = useVScale();
  const d = Math.max(1, e.end - e.start);
  const {o, pop} = env(f, d);
  return (
    <AbsoluteFill pointerEvents="none">
      <div style={{position: 'absolute', top: (e.y ?? 1358) * s, left: 0, right: 0, textAlign: 'center',
        opacity: o, transform: `scale(${pop})`, transformOrigin: 'center top',
        color: '#ffd400', fontSize: (e.size ?? 72) * s, fontWeight: 900, whiteSpace: 'nowrap', lineHeight: 1.1,
        textShadow: `${stroke8('#000', 6 * s)}, 0 ${7.5 * s}px ${15 * s}px rgba(0,0,0,0.45)`}}>
        {e.t}
      </div>
    </AbsoluteFill>
  );
}

// ── Whitepill 白胶囊黑字（原奶奶段逐句切换；常规单已 vk 字幕接管，复刻留用）
//    bg/fg 可定制：黄底黑字 = 街采金句黄卡（bg '#ffd23e'，y≈1350，size≈48）
export function Whitepill({e}: any) {
  const f = useCurrentFrame();
  const s = useVScale();
  const d = Math.max(1, e.end - e.start);
  const {o, pop} = env(f, d);
  // 原片胶囊字号逐句自适应（长句缩小防溢出，短句封顶 size）
  const fs = Math.min((e.size ?? 96) * s, Math.floor(920 * s / Math.max(1, String(e.t || '').length)));
  return (
    <AbsoluteFill pointerEvents="none">
      <div style={{position: 'absolute', left: 0, right: 0, top: (e.y ?? 1745) * s, display: 'flex', justifyContent: 'center', opacity: o, transform: `scale(${pop})`, transformOrigin: 'center top'}}>
        <div style={{background: e.bg || '#fff', color: e.fg || '#111', borderRadius: 1499 * s, padding: `${20 * s}px ${44 * s}px`,
          fontSize: fs, fontWeight: 900, whiteSpace: 'nowrap', lineHeight: 1.15,
          boxShadow: `0 ${9 * s}px ${27 * s}px rgba(0,0,0,0.28)`}}>
          {e.t}
        </div>
      </div>
    </AbsoluteFill>
  );
}

// ── Softpatch 软模糊补丁（盖卡内烧字/预模糊残留，backdropFilter 软焦带）──
export function Softpatch({e}: any) {
  const s = useVScale();
  const x = (e.x ?? 0) * s, y = (e.y ?? 1196) * s;
  const w = (e.w ?? 905) * s, h = (e.h ?? 311) * s;
  const blur = (e.blur ?? 17) * s;
  const mask = 'radial-gradient(ellipse closest-side at 50% 50%, rgba(0,0,0,1) 55%, rgba(0,0,0,0) 100%)';
  return (
    <AbsoluteFill pointerEvents="none">
      <div style={{position: 'absolute', left: x, top: y, width: w, height: h,
        borderRadius: 60 * s,
        backdropFilter: `blur(${blur}px)`, WebkitBackdropFilter: `blur(${blur}px)`,
        maskImage: mask, WebkitMaskImage: mask}} />
    </AbsoluteFill>
  );
}

// ── Prodbanner 底部商品横幅（品名 + 备案号，深红渐变流光）────────────
export function Prodbanner({e}: any) {
  const s = useVScale();
  const y = (e.y ?? 1708) * s;
  return (
    <AbsoluteFill pointerEvents="none">
      <div style={{position: 'absolute', left: 0, right: 0, top: y, bottom: 0,
        background: 'radial-gradient(55% 90% at 72% 30%, rgba(255,190,90,0.4), rgba(255,150,50,0.12) 55%, rgba(0,0,0,0) 75%), linear-gradient(180deg,#9c161d,#c4242c 55%,#8a121a)'}}>
        <div style={{position: 'absolute', top: 35 * s, left: 0, right: 0, textAlign: 'center',
          color: '#fff', fontSize: (e.size1 ?? 71) * s, lineHeight: 1.15, fontWeight: 900, whiteSpace: 'nowrap',
          textShadow: `${stroke8('#000', 3 * s)}, 0 ${6 * s}px ${15 * s}px rgba(0,0,0,0.5)`}}>
          {e.l1}
        </div>
        {/* l2 行顶随 size1 行高自适应（原固定 101：71px 品名行会压住备案行，预览实锤） */}
        <div style={{position: 'absolute', top: (35 + (e.size1 ?? 71) * 1.18) * s, left: 0, right: 0, textAlign: 'center',
          color: '#fff', fontSize: (e.size2 ?? 59) * s, lineHeight: 1.15, fontWeight: 900, whiteSpace: 'nowrap',
          textShadow: `${stroke8('#000', 2.5 * s)}, 0 ${4.5 * s}px ${12 * s}px rgba(0,0,0,0.5)`}}>
          {e.l2}
        </div>
      </div>
    </AbsoluteFill>
  );
}

// ── Jtext 逐镜花字层（数据驱动：st=topband|center|banner|nametag|toplabel|ts）
// topband 顶部黄底通栏两行大字（l1 黑字 / l2 红字；l1/l2 缺省时 text 按首空格分两行）
// center  中央描边大字（text, y, size, fill, stroke）
// banner  描边横幅单行（text, y, size, fill, stroke, line=1 → 白字红描，align=left 贴左）
// nametag 人物身份牌（text 含「N岁 …」→ 大号年龄+青胶囊身份条；否则蓝渐变人名牌）
// toplabel 左上角白色描边小字；ts 右下时间戳（复刻线留用）
// 动效口径：原 job-local 版无出入淡（硬切），标准件保持同口径（同窗内常驻）。
export function Jtext({e}: any) {
  const s = useVScale();
  const {width: W} = useVideoConfig();
  const st = e.st;
  let node: React.ReactNode = null;
  if (st === 'topband') {
    const y = (e.y ?? 75) * s;
    let l1: string, l2: string;
    if (e.l1 != null || e.l2 != null) {
      l1 = e.l1 ?? ''; l2 = e.l2 ?? '';
    } else {
      const parts = String(e.text || '').split(' ');
      l1 = parts[0]; l2 = parts.slice(1).join(' ');
    }
    node = (
      <>
        <div style={{position: 'absolute', left: 0, top: y, width: W, height: 258 * s, backgroundColor: '#FFE23A'}} />
        <div style={{position: 'absolute', left: 0, top: y + 30 * s, width: W, textAlign: 'center',
          fontSize: 66 * s, lineHeight: 1.2, fontFamily: HEAVY, fontWeight: 900, color: '#111111'}}>{l1}</div>
        {/* l2 行顶 112（原 72）：66px 大字行距 42px 必叠字（预览实锤）；显式 lineHeight 脱离字体度量 */}
        <div style={{position: 'absolute', left: 0, top: y + 112 * s, width: W, textAlign: 'center',
          fontSize: 66 * s, lineHeight: 1.2, fontFamily: HEAVY, fontWeight: 900, color: '#E02020'}}>{l2}</div>
      </>
    );
  } else if (st === 'center') {
    const size = ((e.size ?? 66) * s);
    node = (
      <StrokeText text={e.text} fill={e.fill || '#FFE23A'} stroke={e.stroke || '#000000'} sw={Math.round(size * 0.1)}
                  style={{left: 0, top: (e.y ?? 1095) * s, width: W, textAlign: 'center', fontSize: size,
                          textShadow: `0 ${3 * s}px ${8 * s}px rgba(0,0,0,0.45)`}}/>
    );
  } else if (st === 'banner') {
    const size = ((e.size ?? 66) * s);
    const line1 = e.line === 1;
    const fill = e.fill || (line1 ? '#FFFFFF' : '#FFE23A');
    const stroke = e.stroke || (line1 ? '#E8262A' : '#000000');
    const align = e.align === 'left'
      ? {left: 41 * s}
      : {left: 0, width: W, textAlign: 'center' as const};
    node = (
      <StrokeText text={e.text} fill={fill} stroke={stroke}
                  sw={Math.round(size * 0.11)}
                  style={{top: (e.y ?? 165) * s, ...align, fontSize: size,
                          textShadow: `0 ${3 * s}px ${11 * s}px rgba(0,0,0,0.4)`}}/>
    );
  } else if (st === 'nametag') {
    const m = String(e.text || '').match(/^(\d+岁)\s*(.*)$/);
    if (m) {
      // 「58岁 三年使用者」→ 大号年龄 + 青色胶囊身份条
      node = (
        <>
          <div style={{position: 'absolute', left: 389 * s, top: 1250 * s, width: 116 * s, height: 3 * s,
                       backgroundColor: '#7FD4E0'}} />
          <div style={{position: 'absolute', left: 596 * s, top: 1172 * s, fontSize: 30 * s, fontFamily: SANS,
                       color: '#FFFFFF', WebkitTextStroke: `${1.5 * s}px #17405A`}}>{m[1]}</div>
          <div style={{position: 'absolute', left: 500 * s, top: 1223 * s, width: 380 * s, height: 59 * s,
                       backgroundColor: '#0E5E66', borderRadius: 8 * s, display: 'flex',
                       alignItems: 'center', justifyContent: 'center',
                       color: '#FFFFFF', fontSize: 35 * s, fontFamily: SANS}}>{m[2]}</div>
        </>
      );
    } else {
      // 人名名牌（蓝渐变白字，左缘）
      node = (
        <div style={{position: 'absolute', left: 8 * s, top: 1181 * s, width: 380 * s, height: 86 * s,
                     background: 'linear-gradient(90deg,#1E6FD9,#4FC3F7)',
                     borderRadius: 11 * s, display: 'flex', alignItems: 'center',
                     justifyContent: 'center', color: '#FFFFFF', fontSize: ((e.size ?? 54) * s),
                     fontFamily: HEAVY, fontWeight: 900}}>{e.text}</div>
      );
    }
  } else if (st === 'toplabel') {
    node = (
      <StrokeText text={e.text} fill="#FFFFFF" stroke="#17405A" sw={Math.round(3 * s)}
                  style={{left: 24 * s, top: (e.y ?? 134) * s, fontSize: 36 * s,
                          textShadow: `0 ${2 * s}px ${4 * s}px rgba(0,0,0,0.45)`}}/>
    );
  } else if (st === 'ts') {
    node = (
      <div style={{position: 'absolute', right: 14 * s, top: 1877 * s, fontSize: 26 * s,
                   fontFamily: SANS, color: '#C05A2E'}}>{e.text}</div>
    );
  }
  return (
    <AbsoluteFill>
      <CardFonts />
      {node}
    </AbsoluteFill>
  );
}

// ── Jbar 底部品名条（全片常驻：白底 + 金字红双描边 + 红框副行按字自适应）
function BarText({text, top, size, fill, inner, outer, innerW = 4.95, outerW = 7.95, rel = false}: any) {
  const box = rel
    ? {position: 'relative' as const, width: 'max-content'}
    : {position: 'absolute' as const, left: 0, top, width: '100%'};
  return (
    <div style={{...box, textAlign: 'center',
                 fontFamily: HEAVY, fontWeight: 900, fontSize: size, lineHeight: 1.1}}>
      <div style={{WebkitTextStroke: `${outerW}px ${outer}`, color: 'transparent'}}>{text}</div>
      <div style={{position: 'absolute', left: 0, right: 0, top: 0,
                   WebkitTextStroke: `${innerW}px ${inner}`, color: 'transparent'}}>{text}</div>
      <div style={{position: 'absolute', left: 0, right: 0, top: 0, color: fill}}>{text}</div>
    </div>
  );
}

export function Jbar({e}: any) {
  const s = useVScale();
  const {width: W, height: H} = useVideoConfig();
  const barTop = (e.barTop ?? 1738) * s;
  return (
    <AbsoluteFill>
      <div style={{position: 'absolute', left: 0, top: barTop, width: W, height: H - barTop,
                   backgroundColor: '#FFFFFF'}}/>
      <BarText text={e.line1} top={(e.y1 ?? 1754) * s} size={(e.size1 ?? 64) * s}
               fill="#F5C242" inner="#D0392B" outer="#FFFFFF" innerW={4.95 * s} outerW={7.95 * s}/>
      {/* 红框副行：框按文字自适应（hug+左右 24px 余量），水平居中 */}
      <div style={{position: 'absolute', left: 0, right: 0, top: (e.y2 ?? 1844) * s - 11 * s,
                   display: 'flex', justifyContent: 'center'}}>
        <div style={{display: 'inline-flex', alignItems: 'center',
                     border: `${4.5 * s}px solid #E03020`, borderRadius: 14 * s,
                     background: 'rgba(255,255,255,0.45)', padding: `${6 * s}px ${24 * s}px`}}>
          <BarText rel text={e.line2} size={(e.size2 ?? 48) * s}
                   fill="#D02020" inner="#F5C242" outer="#FFFFFF" innerW={4.5 * s} outerW={7.05 * s}/>
        </div>
      </div>
    </AbsoluteFill>
  );
}

// ── Jribbon 右侧竖排「剧情演绎」警示语（短剧段窗口）──────────────────
export function Jribbon({e}: any) {
  const s = useVScale();
  const out: React.ReactNode[] = [];
  let y = (e.y0 ?? 470) * s;
  const size = (e.size ?? 28.5) * s;
  const lh = (e.lh ?? 37.5) * s;
  String(e.text || '').split('').forEach((ch, i) => {
    if (ch === ' ' || ch === '\u3000') {
      y += 8 * s;
      return;
    }
    out.push(
      <div key={i} style={{position: 'absolute', left: (e.x ?? 1035) * s, top: y, width: lh,
                           textAlign: 'center', fontSize: size, fontFamily: SANS, color: '#FFFFFF',
                           WebkitTextStroke: `${0.6 * s}px rgba(0,0,0,0.55)`,
                           textShadow: `0 ${1.5 * s}px ${3 * s}px rgba(0,0,0,0.55)`, lineHeight: 1}}>
        {ch}
      </div>
    );
    y += lh;
  });
  return (
    <AbsoluteFill>
      <CardFonts />
      {out}
    </AbsoluteFill>
  );
}

// ── Jdisc 常驻声明：「使用效果因人而异」居中 + 可选 AIGC 声明（左下）──
export function Jdisc({e}: any) {
  const s = useVScale();
  const {width: W} = useVideoConfig();
  return (
    <AbsoluteFill>
      <CardFonts />
      <div style={{position: 'absolute', left: 0, top: (e.y ?? 1580) * s, width: W, textAlign: 'center',
                   fontSize: (e.size ?? 30) * s, fontFamily: SANS, color: '#FFFFFF',
                   textShadow: `0 ${1.5 * s}px ${4.5 * s}px rgba(0,0,0,0.75)`}}>
        {e.text}
      </div>
      {e.ai ? (
        <div style={{position: 'absolute', left: (e.aiX ?? 24) * s, top: (e.aiY ?? 1709) * s,
                     fontSize: (e.aiSize ?? 24) * s, fontFamily: SANS, color: '#9AA0A6',
                     textShadow: `0 ${1.5 * s}px ${3 * s}px rgba(0,0,0,0.4)`}}>
          {e.ai}
        </div>
      ) : null}
    </AbsoluteFill>
  );
}
