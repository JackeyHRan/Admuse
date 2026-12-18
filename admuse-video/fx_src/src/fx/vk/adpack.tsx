// src/fx/vk/adpack.tsx —— 信息流口播广告包装件（1080×1920 设计坐标，按画幅宽等比缩放）
//
// 出处：口播素材复刻单（顶部黄条、黄字钩子、热卖角标）与
// 另一复刻单（蓝白竖排身份牌、右下商品卡），原 720 实测值 ×1.5。
//   Hotcorner  左上红色斜角标（「热卖」）
//   Yellowtop  顶部通栏黄条 + 黑字白描边双行
//   Hookline   口播钩子两行黄字黑描边（画面中部）
//   Idplate    蓝白竖排身份牌（栏目竖条 + 两字小牌 + 副标），贴在人物一侧
//   Prodcorner 右侧商品图卡（白底圆角，整图不裁切）
// 动效：入场 8 帧淡入（Hotcorner/Yellowtop 常驻无出场，其余末 6 帧淡出），确定性纯函数。
import React from 'react';
import {AbsoluteFill, interpolate, staticFile, useCurrentFrame} from 'vk-fx';
import {useVScale} from './cardfonts';

const HEAVY = "'AdpackHeavy', sans-serif";
const Fonts = () => (
  <style>{`@font-face{font-family:'AdpackHeavy';src:url('${staticFile('fonts/SourceHanSansSC-Heavy.otf')}')}`}</style>
);

const fade = (f: number, d: number, out = true) => Math.min(
  interpolate(f, [0, 8], [0, 1], {extrapolateRight: 'clamp'}),
  out ? interpolate(f, [Math.max(8, d - 6), d - 1], [1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}) : 1,
);

const strokeText = (stroke: string, w: number) => ({
  WebkitTextStroke: `${w}px ${stroke}`, paintOrder: 'stroke fill' as const,
});

export function Hotcorner({e}: any) {
  const s = useVScale();
  const o = fade(useCurrentFrame(), Math.max(1, e.end - e.start), false);
  const leg = 212 * s;
  const textX = 78 * s;
  const textY = 80 * s;
  return (
    <AbsoluteFill pointerEvents="none">
      <Fonts />
      <svg width={leg} height={leg} style={{position: 'absolute', left: 0, top: 0, opacity: o}}>
        <defs>
          <linearGradient id="adpackHot" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor={e.color || '#D80C0B'} />
            <stop offset="1" stopColor="#7A0307" />
          </linearGradient>
        </defs>
        <polygon points={`0,0 ${leg},0 0,${leg}`} fill="url(#adpackHot)" />
        <text x={textX} y={textY} transform={`rotate(-45 ${textX} ${textY})`} textAnchor="middle"
          dominantBaseline="central" fontFamily={HEAVY} fontSize={63 * s} letterSpacing={3 * s}
          fill="#FFFFFF">{e.t || '热卖'}</text>
      </svg>
    </AbsoluteFill>
  );
}

export function Yellowtop({e}: any) {
  const s = useVScale();
  const o = fade(useCurrentFrame(), Math.max(1, e.end - e.start), false);
  const h = (e.h ?? 276) * s;
  const size = (e.size ?? 82) * s;
  const lines = [e.l1, e.l2].filter(Boolean);
  return (
    <AbsoluteFill pointerEvents="none">
      <Fonts />
      <div style={{position: 'absolute', left: 0, top: 0, width: '100%', height: h, opacity: o,
        background: e.bg || '#F9EA09', display: 'flex', flexDirection: 'column',
        alignItems: 'center', justifyContent: 'center', paddingTop: 12 * s, boxSizing: 'border-box'}}>
        {lines.map((t: string, i: number) => (
          <div key={i} style={{fontFamily: HEAVY, fontSize: size, lineHeight: `${size * 1.08}px`,
            letterSpacing: 4 * s, color: i === 1 && e.c2 ? e.c2 : '#121212', whiteSpace: 'nowrap',
            ...strokeText('#FFFFFF', 10 * s)}}>{t}</div>
        ))}
      </div>
    </AbsoluteFill>
  );
}

export function Hookline({e}: any) {
  const s = useVScale();
  const f = useCurrentFrame();
  const o = fade(f, Math.max(1, e.end - e.start));
  const pop = interpolate(f, [0, 8], [1.08, 1], {extrapolateRight: 'clamp'});
  const size = (e.size ?? 99) * s;
  return (
    <AbsoluteFill pointerEvents="none">
      <Fonts />
      <div style={{position: 'absolute', left: 0, right: 0, top: (e.top ?? 850) * s, opacity: o,
        transform: `scale(${pop})`, transformOrigin: 'center top',
        display: 'flex', flexDirection: 'column', alignItems: 'center'}}>
        {[e.l1, e.l2].filter(Boolean).map((t: string, i: number) => (
          <div key={i} style={{fontFamily: HEAVY, fontSize: size, lineHeight: `${size * 1.08}px`,
            color: e.color || '#F5E819', whiteSpace: 'nowrap', ...strokeText('#101010', 11 * s)}}>{t}</div>
        ))}
      </div>
    </AbsoluteFill>
  );
}

export function Idplate({e}: any) {
  const s = useVScale();
  const o = fade(useCurrentFrame(), Math.max(1, e.end - e.start));
  const right = e.side !== 'left';
  const x = (e.x ?? (right ? 860 : 70)) * s;
  const y = (e.y ?? 300) * s;
  const label = Array.from(e.label || '');
  const h = Math.max(260, label.length * 31 + 60) * s;
  const lift = (e.lift ?? 60) * s;
  const col = {display: 'flex', flexDirection: 'column' as const, alignItems: 'center', justifyContent: 'center'};
  const chars = (t: string, fs: number, color: string, shadow: string) => Array.from(t || '').map((c, i) => (
    <span key={i} style={{fontSize: fs * s, lineHeight: 1.08, color, textShadow: shadow}}>{c}</span>
  ));
  return (
    <AbsoluteFill pointerEvents="none">
      <Fonts />
      <div style={{position: 'absolute', left: x, top: y, opacity: o, fontFamily: HEAVY}}>
        <div style={{...col, position: 'absolute', left: 0, top: 0, width: 74 * s, height: h,
          border: `${1.5 * s}px solid #7dbbe8`, boxSizing: 'border-box',
          background: 'linear-gradient(90deg,#fff,#e8f4ff 45%,#c6e4ff)'}}>
          {chars(e.label, 28, '#37a5da', '1px 1px 0 #fff')}
        </div>
        <div style={{...col, position: 'absolute', left: 77 * s, top: lift, width: 70 * s, height: 130 * s,
          borderRadius: 3 * s, border: `${1.5 * s}px solid #bdecff`, boxSizing: 'border-box',
          background: 'linear-gradient(#554bff,#02c8ed)', boxShadow: `${4 * s}px ${4 * s}px 0 #e9faff`}}>
          {chars(e.title, 39, '#fff', `${1.5 * s}px ${3 * s}px ${1.5 * s}px #007db9`)}
        </div>
        <div style={{...col, position: 'absolute', left: 84 * s, top: lift + 170 * s, width: 58 * s,
          background: 'linear-gradient(transparent 40%,#d4f5ff 80%,#218ddd)', padding: `${6 * s}px 0`}}>
          {chars(e.note, 25, '#fff', `${1.5 * s}px ${1.5 * s}px ${1.5 * s}px #468db7`)}
        </div>
      </div>
    </AbsoluteFill>
  );
}

export function Prodcorner({e}: any) {
  const s = useVScale();
  const f = useCurrentFrame();
  const o = fade(f, Math.max(1, e.end - e.start));
  const rise = interpolate(f, [0, 10], [39, 0], {extrapolateRight: 'clamp'}) * s;
  const w = e.w == null ? undefined : e.w * s;
  return (
    <AbsoluteFill pointerEvents="none">
      <div style={{position: 'absolute', right: (e.right ?? 45) * s, top: (e.top ?? 1340) * s, width: w ?? 'max-content',
        opacity: o, transform: `translateY(${rise}px)`, background: '#fff', borderRadius: 14 * s,
        padding: 8 * s, boxSizing: 'border-box', boxShadow: `0 ${6 * s}px ${20 * s}px rgba(0,0,0,0.33)`}}>
        <img src={e.img} alt="" style={{display: 'block', width: w == null ? 'auto' : '100%', height: 'auto',
          maxWidth: w == null ? 314 * s : undefined, maxHeight: w == null ? 314 * s : undefined,
          borderRadius: 9 * s}} />
      </div>
    </AbsoluteFill>
  );
}

export const SCHEMAS = {
  Hotcorner: {t: ['str', false, '角标字，默认 热卖'], color: ['str', false, '角标主色']},
  Yellowtop: {l1: ['str', true, '第一行'], l2: ['str', false, '第二行'], bg: ['str', false, '条底色'],
    c2: ['str', false, '第二行字色'], h: ['int', false, '条高'], size: ['int', false, '字号']},
  Hookline: {l1: ['str', true, '第一行'], l2: ['str', false, '第二行'], top: ['int', false, '顶 y'],
    size: ['int', false, '字号'], color: ['str', false, '字色']},
  Idplate: {label: ['str', true, '竖条栏目字'], title: ['str', true, '两字小牌'], note: ['str', false, '副标'],
    side: ['str', false, 'left|right'], x: ['int', false, '左 x'], y: ['int', false, '顶 y'], lift: ['int', false, '小牌偏移']},
  Prodcorner: {img: ['str', true, '商品图'], w: ['int', false, '卡宽'], right: ['int', false, '右边距'], top: ['int', false, '顶 y']},
};

export const META = {Hotcorner: {full: false}, Yellowtop: {full: false}, Hookline: {full: false},
  Idplate: {full: false}, Prodcorner: {full: false}};
