import React from 'react';
import {AbsoluteFill, interpolate, spring, useCurrentFrame} from 'vk-fx';
import {clamp, Metal, Blurred} from './ui';

// J061 v7.3 双卡弧形箭头（长视频拆解 shot-091「港股退市→A股上市」语法，横版左右双卡+白弧箭头 → 竖屏上下结构）
// 作为可复用积累：items 两块状态卡（左色条+阶段 tag+CN 大字+EN 小字+副行）+ 中间弧形箭头（strokeDash 画出+箭头）；
// 时序契约：at1/at2=两张卡的口播说出帧（spring 入场），arrowAt=箭头开始画（通常=第二卡前 ~0.25s）。
// 字号铁律：CN 44 / 副行 21 / tag 17；block 宽 600 居中；底边 ≤1072。
// J061 v7.5 美观度回炉：①蓝/红明度与饱和度对齐（同辉光 alpha，不再一个亮一个闷）
// ②卡内 tag/CN/sub 垂直居中（消除原底部 51px 死白）③弧箭头加粗 4px+底层辉光描边、
// DASH 按真实弧长采样归一（画完帧=1，线性画弧）、箭头放大且随末段笔画淡入（不再 >0.96 硬 pop）。
const COLORS: Record<string, {line: string; bg: string; glow: string}> = {
  blue: {line: '#5EA9EF', bg: 'rgba(10,18,30,0.95)', glow: 'rgba(94,169,239,0.4)'},
  red: {line: '#FF7E61', bg: 'rgba(28,12,10,0.95)', glow: 'rgba(255,126,97,0.4)'},
  gold: {line: '#FFD24D', bg: 'rgba(22,20,14,0.95)', glow: 'rgba(229,181,75,0.35)'},
};

// 弧：上卡底(384,582)→下卡顶(384,752)，右侧鼓起单弧；DASH 用二次贝塞尔弧长采样归一
const P0: [number, number] = [384, 2];
const P1: [number, number] = [585, 88];
const P2: [number, number] = [384, 172];
const ARC_D = `M${P0[0]} ${P0[1]} Q ${P1[0]} ${P1[1]} ${P2[0]} ${P2[1]}`;
const quadLen = () => {
  let L = 0, px = P0[0], py = P0[1];
  for (let i = 1; i <= 48; i++) {
    const t = i / 48;
    const x = (1 - t) * (1 - t) * P0[0] + 2 * (1 - t) * t * P1[0] + t * t * P2[0];
    const y = (1 - t) * (1 - t) * P0[1] + 2 * (1 - t) * t * P1[1] + t * t * P2[1];
    L += Math.hypot(x - px, y - py);
    px = x;
    py = y;
  }
  return L;
};
const DASH = quadLen();
// 末端切线角：切线 = P2-P1；箭头本体朝 +y（90°），rotate = 切线角 - 90°（SVG 顺时针）
const ARC_ROT = Math.round((Math.atan2(P2[1] - P1[1], P2[0] - P1[0]) - Math.PI / 2) * (180 / Math.PI));

export const PathCards: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const dur = e.end - e.start;
  const out = interpolate(f, [dur - 5, dur], [1, 0], clamp);
  const titleIn = interpolate(f, [4, 14], [0, 1], clamp);
  const a1 = e.at1 ?? 10, a2 = e.at2 ?? 34, ar = e.arrowAt ?? 28;
  const C1 = Math.max(0, spring({frame: f - a1, fps: 24, config: {damping: 15, stiffness: 140}}));
  const C2 = Math.max(0, spring({frame: f - a2, fps: 24, config: {damping: 15, stiffness: 140}}));
  const arW = interpolate(f, [ar, ar + 16], [0, 1], clamp);
  const items: any[] = e.items ?? [];

  // 卡内文字垂直居中：tag(17)+12+CN 行(48)+16+sub(29)=122 → 上下留白各 39
  const card = (it: any, i: number) => {
    const c = COLORS[it.color] ?? COLORS.blue;   // 未知色名退蓝，不让整屏崩
    const p = i === 0 ? C1 : C2;
    const top = i === 0 ? 380 : 756;
    return (
      <div key={i} style={{position: 'absolute', top, left: 84, width: 600, height: 200, opacity: p,
        transform: `translateY(${(1 - p) * 18}px) scale(${0.96 + 0.04 * p})`}}>
        <div style={{width: '100%', height: '100%', boxSizing: 'border-box', borderRadius: 16, position: 'relative', overflow: 'hidden',
          background: `linear-gradient(163deg,${c.bg},rgba(6,10,18,0.96))`,
          border: `2.5px solid ${c.line}`, boxShadow: `0 0 26px ${c.glow}, 0 20px 40px rgba(0,0,0,0.55)`}}>
          <div style={{position: 'absolute', left: 0, top: 0, bottom: 0, width: 8, background: c.line}} />
          <div style={{position: 'absolute', top: 39, left: 34, fontSize: 17, fontWeight: 900, letterSpacing: 4, color: '#E5B54B'}}>{it.tag}</div>
          <div style={{position: 'absolute', left: 34, top: 68, display: 'flex', alignItems: 'baseline', gap: 14}}>
            <span style={{fontSize: 44, fontWeight: 900, letterSpacing: 3, color: c.line, lineHeight: 1.1}}>{it.cn}</span>
            {it.en && <span style={{fontSize: 13, letterSpacing: 2.5, color: 'rgba(199,210,228,0.75)', fontWeight: 700}}>{it.en}</span>}
          </div>
          <div style={{position: 'absolute', left: 34, top: 132, right: 24, fontSize: 21, fontWeight: 700, letterSpacing: 1, color: '#C7D2E4', lineHeight: 1.4}}>{it.sub}</div>
        </div>
      </div>
    );
  };

  return (
    <AbsoluteFill style={{opacity: out, background: '#060A13'}}>
      <Blurred src="j048/poster_神经.jpg" dim={0.62} />
      <div style={{position: 'absolute', top: 246, left: 0, right: 0, textAlign: 'center', opacity: titleIn}}>
        <Metal t={e.title ?? '训练顺序'} size={64} ls={10} />
        <div style={{fontSize: 13, letterSpacing: 6, color: '#C7D2E4', fontWeight: 700, marginTop: 8}}>{e.sub ?? '先方向 · 后细节 · 不能反'}</div>
      </div>
      {items[0] && card(items[0], 0)}
      <svg width="768" height="176" viewBox="0 0 768 176" style={{position: 'absolute', top: 580, left: 0, overflow: 'visible'}}>
        {/* 底层辉光描边（同 dash 动画）→ 弧线不再"细白线" */}
        <path d={ARC_D} fill="none" stroke="rgba(240,233,216,0.20)" strokeWidth="11" strokeLinecap="round"
          strokeDasharray={DASH} strokeDashoffset={DASH * (1 - arW)} />
        <path d={ARC_D} fill="none" stroke="rgba(245,238,222,0.95)" strokeWidth="4" strokeLinecap="round"
          strokeDasharray={DASH} strokeDashoffset={DASH * (1 - arW)} />
        {arW > 0.82 && (
          <g transform={`translate(${P2[0]},${P2[1]}) rotate(${ARC_ROT})`}
            opacity={interpolate(arW, [0.82, 1], [0, 1], clamp)}>
            <polygon points="0,14 -11,-8 11,-8" fill="rgba(245,238,222,0.95)" />
          </g>
        )}
      </svg>
      {items[1] && card(items[1], 1)}
      <div style={{position: 'absolute', top: 1000, left: 0, right: 0, textAlign: 'center', fontSize: 24, letterSpacing: 4, color: '#C7D2E4',
        opacity: interpolate(f, [a2 + 16, a2 + 24], [0, 1], clamp)}}>{e.foot ?? '方向错了，细节越抠越歪'}</div>
    </AbsoluteFill>
  );
};
