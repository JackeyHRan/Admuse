// src/fx/vk/feedkit.tsx —— 信息流在投素材常见花字（1080×1920 设计坐标，按画幅宽等比缩放）
//
// 出处：信息流广告素材逐帧实测（2026-11），颜色取帧内主色、尺寸取文字墨迹高度：
//   Feedtitle  顶部 1-2 行大标题，行样式：
//     redwhite   红字 #E81117 + 白粗描边 + 蓝细影          「××重磅福利」（骨胶原/叶黄素）
//     yellowred  黄字 #FCF224 + 红粗描边 + 白外描，可带火焰  「骨胶原拍一发三」
//     redblock   红底块 #E00000 + 金渐变字                 「叶黄素 拍一发三」
//     greencard  白底圆角卡 + 深绿字 #14795D                「品牌牛羊肉水饺」
//     redplain   红字 #E3393D + 白描边、无底                 「炖牛羊肉料包」
//     bluegold   黄字 #FFE01A + 深蓝描边                     「品牌名」前半段
//   Feedpill   通栏红胶囊 #FE0506 + 黑边 + 黄字黑描边         「看看自家墙上是不是空的」
//   Feedtape   黄色撕纸胶带 #EEDF47 + 白字黑描边              「日常牙膏怎么选」
//   Feedbeads  每字一颗红圆底 #CC0F13 + 米白字                「来听老师分析一下」
//   Feedpanel  半透明灰底板 + 多行白/黄字黑描边              「大家别睡了 / 起来抢…」
//   Feedbadge  红渐变胶囊 + 白边 + 白字（两端圆点）          「· 30天正装试用 ·」
// 动效：入场 6 帧 scale 1.06→1 + 淡入，出场末 4 帧淡出；确定性纯函数。
import React from 'react';
import {AbsoluteFill, interpolate, staticFile, useCurrentFrame} from 'vk-fx';
import {useVScale} from './cardfonts';

const HEAVY = "'FeedHeavy', sans-serif";
const Fonts = () => (
  <style>{`@font-face{font-family:'FeedHeavy';src:url('${staticFile('fonts/SourceHanSansSC-Heavy.otf')}')}`}</style>
);

const env = (f: number, d: number, keep = false) => ({
  o: Math.min(interpolate(f, [0, 6], [0, 1], {extrapolateRight: 'clamp'}),
    keep ? 1 : interpolate(f, [Math.max(6, d - 4), d - 1], [1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'})),
  pop: interpolate(f, [0, 6], [1.06, 1], {extrapolateRight: 'clamp'}),
});

// 多层描边字：layers 从外到内 [颜色, 描边宽]，最后一层为填充（可渐变）
function Stack({text, size, layers, fill, shadow, s}: any) {
  const base = {fontFamily: HEAVY, fontSize: size, lineHeight: 1.12, whiteSpace: 'pre' as const,
    letterSpacing: 0.02 * size};
  return (
    <div style={{position: 'relative', display: 'inline-block'}}>
      <div style={{...base, visibility: 'hidden'}}>{text}</div>
      {layers.map(([c, w]: [string, number], i: number) => (
        <div key={i} style={{...base, position: 'absolute', left: 0, top: 0,
          WebkitTextStroke: `${w * 2 * s}px ${c}`, color: c,
          filter: i === 0 && shadow ? `drop-shadow(${shadow})` : undefined}}>{text}</div>
      ))}
      <div style={{...base, position: 'absolute', left: 0, top: 0,
        ...(fill.startsWith('linear') ? {backgroundImage: fill, WebkitBackgroundClip: 'text', color: 'transparent'}
          : {color: fill})}}>{text}</div>
    </div>
  );
}

const ROW_STYLES: Record<string, any> = {
  redwhite: {fill: '#E81117', layers: [['#FFFFFF', 9]], shadow: '0 3px 0 #254BC7'},
  yellowred: {fill: '#FCF224', layers: [['#FFFFFF', 15], ['#EC0000', 9]]},
  redblock: {fill: 'linear-gradient(180deg,#FFF6C8 0%,#FBE07A 45%,#E8A93A 100%)', layers: [], block: '#E00000'},
  greencard: {fill: '#14795D', layers: [], card: '#FFFFFF'},
  redplain: {fill: '#E3393D', layers: [['#FFFFFF', 6]]},
  bluegold: {fill: '#FFE01A', layers: [['#FFFFFF', 13], ['#1F3FB8', 8]]},
};

// 火焰：确定性帧函数，排在文字后面
function Flames({w, h, s, f}: any) {
  const n = 9;
  return (
    <svg width={w} height={h} style={{position: 'absolute', left: 0, bottom: -h * 0.18}} viewBox={`0 0 ${w} ${h}`}>
      <defs><linearGradient id="feedFire" x1="0" y1="1" x2="0" y2="0">
        <stop offset="0" stopColor="#E3170A"/><stop offset=".55" stopColor="#FF7A00"/><stop offset="1" stopColor="#FFD23A"/>
      </linearGradient></defs>
      {Array.from({length: n}, (_, i) => {
        const cx = (i + 0.5) * w / n;
        const fh = h * (0.95 + 0.08 * Math.sin(f * 0.5 + i * 1.7));
        const fw = w / n * 0.62;
        return <path key={i} fill="url(#feedFire)" stroke="#B50000" strokeWidth={2 * s}
          d={`M${cx - fw} ${h} Q${cx - fw * 1.05} ${h - fh * 0.55} ${cx - fw * 0.2} ${h - fh * 0.78}
              Q${cx - fw * 0.1} ${h - fh * 0.45} ${cx + fw * 0.15} ${h - fh}
              Q${cx + fw * 1.1} ${h - fh * 0.5} ${cx + fw} ${h} Z`}/>;
      })}
    </svg>
  );
}

function Row({row, s, f}: any) {
  const size = (row.size ?? 108) * s;
  const parts = [{t: row.t, style: row.style || 'redwhite'}, ...(row.t2 ? [{t: row.t2, style: row.style2 || row.style || 'redwhite'}] : [])];
  return (
    <div style={{display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 18 * s, position: 'relative'}}>
      {parts.map((p: any, i: number) => {
        const st = ROW_STYLES[p.style] || ROW_STYLES.redwhite;
        const body = <Stack text={p.t} size={size} layers={st.layers} fill={st.fill} shadow={st.shadow} s={s}/>;
        if (st.block) {
          return <div key={i} style={{background: st.block, padding: `${4 * s}px ${16 * s}px`}}>{body}</div>;
        }
        if (st.card) {
          return <div key={i} style={{background: st.card, borderRadius: 34 * s, padding: `${8 * s}px ${40 * s}px`,
            boxShadow: `0 0 ${18 * s}px rgba(255,255,255,.9)`}}>{body}</div>;
        }
        if (row.fire && p.style === 'yellowred') {
          return <div key={i} style={{position: 'relative', padding: `0 ${30 * s}px`}}>
            <Flames w={(Array.from(p.t).length * size * 1.02) + 60 * s} h={size * 0.9} s={s} f={f}/>
            <div style={{position: 'relative'}}>{body}</div>
          </div>;
        }
        return <div key={i}>{body}</div>;
      })}
    </div>
  );
}

export function Feedtitle({e}: any) {
  const s = useVScale();
  const f = useCurrentFrame();
  const {o, pop} = env(f, Math.max(1, e.end - e.start), !!e.keep);
  const rows = e.rows || [];
  return (
    <AbsoluteFill pointerEvents="none">
      <Fonts/>
      <div style={{position: 'absolute', left: 0, right: 0, top: (e.top ?? 70) * s, opacity: o,
        transform: `scale(${pop})`, transformOrigin: 'center top', display: 'flex', flexDirection: 'column',
        alignItems: 'center', gap: (e.gap ?? 14) * s}}>
        {rows.map((r: any, i: number) => <Row key={i} row={r} s={s} f={f}/>)}
      </div>
    </AbsoluteFill>
  );
}

export function Feedpill({e}: any) {
  const s = useVScale();
  const f = useCurrentFrame();
  const {o, pop} = env(f, Math.max(1, e.end - e.start), !!e.keep);
  const size = (e.size ?? 100) * s;
  return (
    <AbsoluteFill pointerEvents="none">
      <Fonts/>
      <div style={{position: 'absolute', left: 8 * s, right: 8 * s, top: (e.top ?? 40) * s, opacity: o,
        transform: `scale(${pop})`, transformOrigin: 'center top', background: e.bg || '#FE0506',
        border: `${5 * s}px solid #1A0000`, borderRadius: 90 * s, padding: `${14 * s}px ${20 * s}px`,
        display: 'flex', justifyContent: 'center', boxShadow: `0 ${4 * s}px 0 #FFFFFF`}}>
        <Stack text={e.t} size={size} layers={[['#FFFFFF', 7], ['#111111', 4]]} fill="#FDB923" s={s}/>
      </div>
    </AbsoluteFill>
  );
}

// 撕纸边：确定性锯齿多边形
const torn = (n: number, seed: number) => {
  const pts: string[] = [];
  const r = (i: number) => (Math.abs(Math.sin(i * 12.9898 + seed) * 43758.5453) % 1);
  for (let i = 0; i <= n; i++) pts.push(`${(i / n * 100).toFixed(2)}% ${(r(i) * 9).toFixed(1)}%`);
  for (let i = n; i >= 0; i--) pts.push(`${(i / n * 100).toFixed(2)}% ${(100 - r(i + 99) * 9).toFixed(1)}%`);
  return `polygon(${pts.join(',')})`;
};

export function Feedtape({e}: any) {
  const s = useVScale();
  const f = useCurrentFrame();
  const {o, pop} = env(f, Math.max(1, e.end - e.start), !!e.keep);
  const size = (e.size ?? 108) * s;
  return (
    <AbsoluteFill pointerEvents="none">
      <Fonts/>
      <div style={{position: 'absolute', left: 0, right: 0, top: (e.top ?? 110) * s, opacity: o,
        transform: `scale(${pop})`, transformOrigin: 'center top', display: 'flex', justifyContent: 'center'}}>
        <div style={{position: 'relative', padding: `${10 * s}px ${30 * s}px`}}>
          <div style={{position: 'absolute', inset: 0, background: e.bg || '#EEDF47', clipPath: torn(40, 3.1)}}/>
          <div style={{position: 'relative'}}>
            <Stack text={e.t} size={size} layers={[['#14120C', 5]]} fill="#FFFFFF" s={s}/>
          </div>
        </div>
      </div>
    </AbsoluteFill>
  );
}

export function Feedbeads({e}: any) {
  const s = useVScale();
  const f = useCurrentFrame();
  const {o, pop} = env(f, Math.max(1, e.end - e.start), !!e.keep);
  const size = (e.size ?? 92) * s;
  const chars = Array.from(e.t || '');
  return (
    <AbsoluteFill pointerEvents="none">
      <Fonts/>
      <div style={{position: 'absolute', left: 0, right: 0, top: (e.top ?? 280) * s, opacity: o,
        transform: `scale(${pop})`, transformOrigin: 'center top', display: 'flex', justifyContent: 'center'}}>
        {chars.map((c, i) => (
          <div key={i} style={{position: 'relative', width: size * 1.16, height: size * 1.2,
            display: 'flex', alignItems: 'center', justifyContent: 'center'}}>
            <div style={{position: 'absolute', left: '50%', top: '50%', width: size * 1.08, height: size * 1.08,
              marginLeft: -size * 0.54, marginTop: -size * 0.54, borderRadius: '50%',
              background: 'radial-gradient(circle at 40% 35%,#E8262B,#C00B0C 70%)',
              boxShadow: `0 0 0 ${3 * s}px #FBF2C3`}}/>
            <div style={{position: 'relative'}}>
              <Stack text={c} size={size} layers={[['#8A0006', 4]]} fill="#FBF2C3" s={s}/>
            </div>
          </div>
        ))}
      </div>
    </AbsoluteFill>
  );
}

export function Feedpanel({e}: any) {
  const s = useVScale();
  const f = useCurrentFrame();
  const {o, pop} = env(f, Math.max(1, e.end - e.start), !!e.keep);
  const size = (e.size ?? 92) * s;
  const lines: string[] = e.lines || [];
  return (
    <AbsoluteFill pointerEvents="none">
      <Fonts/>
      <div style={{position: 'absolute', left: 45 * s, right: 45 * s, top: (e.top ?? 520) * s, opacity: o,
        transform: `scale(${pop})`, transformOrigin: 'center top', background: 'rgba(70,72,76,0.62)',
        padding: `${26 * s}px ${20 * s}px`, display: 'flex', flexDirection: 'column', alignItems: 'center',
        gap: 10 * s}}>
        {lines.map((t, i) => (
          <Stack key={i} text={t} size={size} layers={[['#020001', 6]]} fill={i === 0 ? '#FFFFFF' : '#FEDD00'} s={s}/>
        ))}
      </div>
    </AbsoluteFill>
  );
}

export function Feedbadge({e}: any) {
  const s = useVScale();
  const f = useCurrentFrame();
  const {o, pop} = env(f, Math.max(1, e.end - e.start), !!e.keep);
  const size = (e.size ?? 78) * s;
  return (
    <AbsoluteFill pointerEvents="none">
      <Fonts/>
      <div style={{position: 'absolute', left: 0, right: 0, top: (e.top ?? 300) * s, opacity: o,
        transform: `scale(${pop})`, transformOrigin: 'center top', display: 'flex', justifyContent: 'center'}}>
        <div style={{background: 'linear-gradient(180deg,#F4343A 0%,#D3121B 60%,#B30A12 100%)',
          border: `${6 * s}px solid #FFFFFF`, borderRadius: 80 * s, padding: `${8 * s}px ${60 * s}px`,
          boxShadow: `0 ${6 * s}px ${16 * s}px rgba(120,0,0,.35)`, fontFamily: HEAVY, fontSize: size,
          lineHeight: 1.2, color: '#FFFFFF', whiteSpace: 'pre', letterSpacing: 0.04 * size}}>
          {`·  ${e.t}  ·`}
        </div>
      </div>
    </AbsoluteFill>
  );
}

export const SCHEMAS = {
  Feedtitle: {rows: ['list', true, '行 [{t, style, t2?, style2?, size?, fire?}]'], top: ['int', false, '顶 y'],
    gap: ['int', false, '行距'], keep: ['bool', false, '常驻不淡出']},
  Feedpill: {t: ['str', true, '文字'], top: ['int', false, '顶 y'], size: ['int', false, '字号'], bg: ['str', false, '底色'], keep: ['bool', false, '常驻']},
  Feedtape: {t: ['str', true, '文字'], top: ['int', false, '顶 y'], size: ['int', false, '字号'], bg: ['str', false, '胶带色'], keep: ['bool', false, '常驻']},
  Feedbeads: {t: ['str', true, '文字'], top: ['int', false, '顶 y'], size: ['int', false, '字号'], keep: ['bool', false, '常驻']},
  Feedpanel: {lines: ['list', true, '行'], top: ['int', false, '顶 y'], size: ['int', false, '字号'], keep: ['bool', false, '常驻']},
  Feedbadge: {t: ['str', true, '文字'], top: ['int', false, '顶 y'], size: ['int', false, '字号'], keep: ['bool', false, '常驻']},
};
export const META = {Feedtitle: {full: false}, Feedpill: {full: false}, Feedtape: {full: false},
  Feedbeads: {full: false}, Feedpanel: {full: false}, Feedbadge: {full: false}};
