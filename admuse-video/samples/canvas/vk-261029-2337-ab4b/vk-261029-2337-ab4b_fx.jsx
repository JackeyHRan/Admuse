import React from 'react';
import {AbsoluteFill, staticFile} from 'vk-fx';

// 原片后期包装复刻（720×1280 同画幅 1:1，不缩放）。数值全部按原片实测：
//   黄字钩子 两行 ink y574–705 / x129–588，字号≈66、行高 71、黑描边 7
//   顶部黄底条 y0–184 通栏 #F9EA09，黑字白描边，两行 ink y38–87 / y96–147，字号≈55、行高 59
//   左上热卖红角 x0–141 / y0–141，白字 45° 斜排
//   左下三花（黄/粉/蓝）+ 黄心 + 粉闪；右上两花（粉/白）
// 唯一的有意改动：原片三花在左下角，但本链路 AI 标识也压在左下角，故整组镜像到右下角。

const FONT_CSS = `
  @font-face { font-family: 'VKHeavy'; src: url('${staticFile('fonts/SourceHanSansSC-Heavy.otf')}'); }
`;
const Fonts = () => <style>{FONT_CSS}</style>;
const W = 720;
const H = 1280;

// ── ① 口播两行黄字（黑描边）────────────────────────────────────────────
const HOOK_DEF = {
  lines: ['越来越多的老人', '流行这样的想法'],
  top: 567,          // 文字盒顶（ink 顶落 574）
  size: 66, lineHeight: 71, letterSpacing: 0,
  fill: '#F5E819', stroke: '7px #101010',
};
export function YellowHook({e}) {
  const d = Object.assign({}, HOOK_DEF, e || {});
  const lines = d.lines || HOOK_DEF.lines;
  return (
    <AbsoluteFill style={{pointerEvents: 'none'}}>
      <Fonts />
      <div style={{position: 'absolute', left: 0, top: d.top, width: W,
        display: 'flex', flexDirection: 'column', alignItems: 'center'}}>
        {lines.map((text, i) => (
          <div key={i} style={{fontFamily: 'VKHeavy', fontSize: d.size,
            lineHeight: `${d.lineHeight}px`, letterSpacing: `${d.letterSpacing}px`,
            color: d.fill, WebkitTextStroke: d.stroke, paintOrder: 'stroke fill',
            whiteSpace: 'nowrap', textAlign: 'center'}}>{text}</div>
        ))}
      </div>
    </AbsoluteFill>
  );
}

// ── ② 顶部通栏黄底标题条（黑字白描边，两行）────────────────────────────
const BAR_DEF = {
  lines: ['50岁之后啊', '为什么要多吃高粱糍粑呢'],
  height: 184, top: 0, textTop: 28.5, barFill: '#F9EA09',
  size: 55, lineHeight: 59, letterSpacing: 3,
  color: '#121212', stroke: '7px #FFFFFF',
};
export function TopBar({e}) {
  const d = Object.assign({}, BAR_DEF, e || {});
  const lines = d.lines || BAR_DEF.lines;
  return (
    <AbsoluteFill style={{pointerEvents: 'none'}}>
      <Fonts />
      <div style={{position: 'absolute', left: 0, top: d.top, width: W,
        height: d.height, background: d.barFill}} />
      <div style={{position: 'absolute', left: 0, top: d.textTop, width: W,
        display: 'flex', flexDirection: 'column', alignItems: 'center'}}>
        {lines.map((text, i) => (
          <div key={i} style={{fontFamily: 'VKHeavy', fontSize: d.size,
            lineHeight: `${d.lineHeight}px`, letterSpacing: `${d.letterSpacing}px`,
            color: d.color, WebkitTextStroke: d.stroke, paintOrder: 'stroke fill',
            whiteSpace: 'nowrap', textAlign: 'center'}}
            data-vk-overlap-group="ribbon-over-bar">{text}</div>
        ))}
      </div>
    </AbsoluteFill>
  );
}

// ── ③ 左上角「热卖」红角标 ─────────────────────────────────────────────
export function HotRibbon({e}) {
  const d = Object.assign({text: '热卖', size: 42, color: '#D10A05', leg: 141}, e || {});
  const leg = d.leg;
  return (
    <AbsoluteFill style={{pointerEvents: 'none'}}>
      <Fonts />
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`}
        style={{position: 'absolute', left: 0, top: 0}}>
        <defs>
          <linearGradient id="vkRibbonGloss" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0%" stopColor="#FFFFFF" stopOpacity="0.22" />
            <stop offset="45%" stopColor="#FFFFFF" stopOpacity="0.05" />
            <stop offset="100%" stopColor="#FFFFFF" stopOpacity="0.14" />
          </linearGradient>
        </defs>
        <polygon points={`0,0 ${leg},0 0,${leg}`} fill={d.color} />
        <polygon points={`0,0 ${leg},0 0,${leg}`} fill="url(#vkRibbonGloss)" />
        <polygon points={`0,0 ${(leg * 0.42).toFixed(1)},0 0,${(leg * 0.42).toFixed(1)}`}
          fill="#000000" opacity="0.22" />
        {/* 原片这枚角标本来就压在黄条左缘上，与 TopBar 文案属有意叠放 */}
        <text x={52} y={62} transform="rotate(-45 52 62)" textAnchor="middle"
          dominantBaseline="central" fontFamily="VKHeavy" fontSize={d.size}
          letterSpacing="2" fill="#FFFFFF"
          data-vk-overlap-group="ribbon-over-bar">{d.text}</text>
      </svg>
    </AbsoluteFill>
  );
}

// ── ④⑤ 小花贴纸 ───────────────────────────────────────────────────────
function Flower({cx, cy, r, fill, outline, strokeW = 0, centerFill = '#FFFFFF', petal = 5}) {
  const petals = [];
  for (let i = 0; i < petal; i += 1) {
    const a = (360 / petal) * i - 90;
    const rad = (a * Math.PI) / 180;
    const px = cx + Math.cos(rad) * r * 0.5;
    const py = cy + Math.sin(rad) * r * 0.5;
    petals.push(
      <ellipse key={i} cx={px} cy={py} rx={r * 0.56} ry={r * 0.5}
        transform={`rotate(${a + 90} ${px} ${py})`} fill={fill}
        stroke={outline} strokeWidth={strokeW} />,
    );
  }
  return (
    <g>
      {petals}
      <circle cx={cx} cy={cy} r={r * 0.25} fill={centerFill} />
    </g>
  );
}

function Star({cx, cy, r, fill}) {
  const pts = [];
  for (let i = 0; i < 10; i += 1) {
    const a = (Math.PI / 5) * i - Math.PI / 2;
    const rr = i % 2 === 0 ? r : r * 0.42;
    pts.push(`${(cx + Math.cos(a) * rr).toFixed(2)},${(cy + Math.sin(a) * rr).toFixed(2)}`);
  }
  return <polygon points={pts.join(' ')} fill={fill} />;
}

function Stalk({cx, top, color}) {
  return (
    <g>
      <rect x={cx - 3.5} y={top} width={7} height={H - top} fill={color} />
      <ellipse cx={cx - 19} cy={top + 24} rx={14} ry={9}
        transform={`rotate(-30 ${cx - 19} ${top + 24})`} fill={color} />
      <ellipse cx={cx + 19} cy={top + 24} rx={14} ry={9}
        transform={`rotate(30 ${cx + 19} ${top + 24})`} fill={color} />
    </g>
  );
}

const GREEN = '#63C93C';

// 右下三花（原片左下三花整组左右镜像：x' = 720 - x）
export function FlowerRow({e}) {
  void e;
  const heads = [
    {cx: 507.5, cy: 1205, fill: '#7CCBEF'},
    {cx: 579.0, cy: 1205, fill: '#F27CA6'},
    {cx: 657.5, cy: 1205, fill: '#F2CE1F'},
  ];
  return (
    <AbsoluteFill style={{pointerEvents: 'none'}}>
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`}
        style={{position: 'absolute', left: 0, top: 0}}>
        {heads.slice().reverse().map((h, i) => (
          <Stalk key={`s${i}`} cx={h.cx} top={h.cy + 16} color={GREEN} />
        ))}
        {heads.map((h, i) => (
          <Flower key={`f${i}`} cx={h.cx} cy={h.cy} r={28} fill={h.fill} outline={h.fill} />
        ))}
        {/* 黄心 + 粉色闪光 */}
        <path d="M470 1174 c-6 -8 -16 -4 -14 5 c1 6 8 10 14 15 c6 -5 13 -9 14 -15 c2 -9 -8 -13 -14 -5 z"
          fill="#F5DE1B" />
        <Star cx={700} cy={1232} r={11} fill="#F0168A" />
      </svg>
    </AbsoluteFill>
  );
}

// 右上两花（粉色带深洋红描边 + 白色带浅蓝描边）
export function FlowerDuo({e}) {
  void e;
  return (
    <AbsoluteFill style={{pointerEvents: 'none'}}>
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`}
        style={{position: 'absolute', left: 0, top: 0}}>
        <Flower cx={617} cy={54} r={37} fill="#F03CA6" outline="#8E0263" strokeW={5} petal={5} />
        <Star cx={617} cy={54} r={11} fill="#F7E017" />
        <Flower cx={681} cy={100} r={33} fill="#FFFFFF" outline="#BFE0F2" strokeW={5} petal={5} />
        <Star cx={681} cy={100} r={10} fill="#F7E017" />
        <Star cx={570} cy={22} r={7} fill="#FFFFFF" />
      </svg>
    </AbsoluteFill>
  );
}

export const SCHEMAS = {
  YellowHook: {
    lines: ['list', false, '两行文案'],
    top: ['float', false, '文字盒顶 y（默认 563）'],
    size: ['float', false, '字号（默认 66）'],
  },
  TopBar: {
    lines: ['list', false, '两行文案'],
    height: ['float', false, '黄条高度（默认 184）'],
    barFill: ['str', false, '黄条底色'],
  },
  HotRibbon: {
    text: ['str', false, '角标文案（默认 热卖）'],
    size: ['float', false, '字号（默认 44）'],
  },
  FlowerRow: {},
  FlowerDuo: {},
};

export const META = {
  YellowHook: {full: false},
  TopBar: {full: false},
  HotRibbon: {full: false},
  FlowerRow: {full: false},
  FlowerDuo: {full: false},
};
