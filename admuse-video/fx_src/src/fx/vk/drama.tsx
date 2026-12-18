// drama.tsx —— 短剧包装族（片名卡 / 人物定格介绍 / 时间地点卡 / 下集预告 / 物件标注 / 剧名角标）
//
// 出处：write-story-ads 系列成片复盘（2610-28 批）：剧名、人物条、下集卡此前从硬广/带货件借用
//   （barwipe 红黑色块、taglabel 红底价签、timecard 白卡、epnext 纯黑屏），观感是「广告贴字」不是短剧。
//   本族按竖屏短剧（抖音/快手/视频号/红果）通行版式重做，六件共用五套风格：
//     ink  墨韵   毛笔片名 + 朱红印章 + 墨晕入场            —— 古偶/穿越/年代/武侠
//     gold 鎏金   宋体金字 + 细金线 + 光扫                  —— 熟龄正剧/豪门/家族恩怨
//     bold 爆款   超粗黑体白字黑描边 + 红黄强调 + 冲击缩放   —— 打脸逆袭/爽剧/高冲突
//     film 电影感 宽字距黑体 + 细线 + 遮幅/打字机             —— 都市/悬疑/恋综/职场
//     warm 烟火   圆润暖字 + 米白橙调 + 手绘下划线           —— 家长里短/生活流/温情
//   同一条片子全族用同一 style，保证字体与配色统一。
// 几何：1080×1920 设计基准，全部 ×useVScale（任意 9:16 画幅等比）；文字按字数倒推字号，单行不溢出。
// 版位：避开字幕区（720 口径下边线距底 400 → 1080 基准 y 1140–1320）与底部保留带（y>1626）。
// 硬约束：确定性纯函数（帧号→画面），无 CSS animation / transition / 随机。
import React from 'react';
import {useCurrentFrame} from 'vk-fx';
import {useVScale} from './cardfonts';
import {clamp, effLen, vkSpring} from './util';

// ── 字体：只给真源里存在的文件挂 @font-face（缺文件退回族链下一个，不卡渲染器字体门）──
const FONT_FILES: Record<string, string> = {
  DRBrush: 'MaShanZheng-Regular.ttf',
  DRSerif: 'SourceHanSerifSC-Bold.otf',
  DRHeavy: 'SourceHanSansSC-Heavy.otf',
  DRSans: 'NotoSansSC-Bold.otf',
  DRWarm: 'ZCOOLXiaoWei-Regular.ttf',
};
const DrFonts = () => {
  const st = (window as any).VKFX_STATIC || {};
  const css = Object.entries(FONT_FILES)
    .filter(([, f]) => st[`fonts/${f}`])
    .map(([fam, f]) => `@font-face{font-family:'${fam}';src:url('${st[`fonts/${f}`]}');}`)
    .join('');
  return css ? <style>{css}</style> : null;
};
const TAIL = "'VKSans',sans-serif";
const F = {
  brush: `'DRBrush','DRSerif',${TAIL}`,
  serif: `'DRSerif',${TAIL}`,
  heavy: `'DRHeavy','DRSans',${TAIL}`,
  sans: `'DRSans',${TAIL}`,
  warm: `'DRWarm','DRSerif',${TAIL}`,
};

type Theme = {
  title: string; body: string; fg: string; sub: string; accent: string; accentFg: string;
  line: string; shadow: string; stroke?: string; gold?: boolean;
};
export const THEMES: Record<string, Theme> = {
  ink: {title: F.brush, body: F.serif, fg: '#F7F1E3', sub: '#E8DCC2', accent: '#B5302A', accentFg: '#FBEFD9',
        line: 'rgba(247,241,227,0.85)',
        shadow: '0 0 22px rgba(0,0,0,0.55), 0 3px 8px rgba(0,0,0,0.65)'},
  gold: {title: F.serif, body: F.serif, fg: '#F6E2A8', sub: '#F3EBD6', accent: '#C9973F', accentFg: '#1B140A',
         line: 'rgba(226,190,112,0.95)', gold: true,
         shadow: '0 2px 10px rgba(0,0,0,0.6)'},
  bold: {title: F.heavy, body: F.heavy, fg: '#FFFFFF', sub: '#FFE14D', accent: '#E8262B', accentFg: '#FFFFFF',
         line: '#FFE14D', stroke: '#111111',
         shadow: '0 4px 0 rgba(0,0,0,0.35)'},
  film: {title: F.sans, body: F.sans, fg: '#FFFFFF', sub: 'rgba(255,255,255,0.82)', accent: '#FFFFFF',
         accentFg: '#111111', line: 'rgba(255,255,255,0.8)',
         shadow: '0 2px 12px rgba(0,0,0,0.65)'},
  warm: {title: F.warm, body: F.warm, fg: '#FFF4DA', sub: '#FBE6C2', accent: '#E8843A', accentFg: '#FFFFFF',
         line: '#F2A35E',
         shadow: '0 2px 10px rgba(60,30,0,0.55), 0 0 2px rgba(60,30,0,0.6)'},
};
const themeOf = (e: any): Theme => THEMES[e.style] || THEMES.gold;
export const DR_STYLES = Object.keys(THEMES);

/** 字号倒推：有效字数 × (字号 + 字距) ≤ 可用宽。 */
const fitFs = (text: string, base: number, avail: number, ls = 0, min = 28): number => {
  const n = Math.max(1, effLen(text));
  return Math.max(min, Math.min(base, Math.floor(avail / (n * (1 + ls)))));
};
const outCubic = (t: number) => 1 - Math.pow(1 - clamp(t), 3);
/** 入/出场包络：入场 inN 帧、出场末 outN 帧淡出。 */
const env = (f: number, len: number, inN = 10, outN = 8) => ({
  p: outCubic(f / inN),
  o: clamp(f / Math.max(1, inN * 0.6)) * clamp((len - 1 - f) / Math.max(1, outN)),
});

/** 文字着色：金字=渐变裁切+光扫；爆款=粗描边；其余=纯色+投影。 */
const ink = (t: Theme, fs: number, s: number, sweep = -1): React.CSSProperties => {
  if (t.gold) {
    const pos = sweep < 0 ? 0 : -40 + sweep * 180;   // 光扫：高光带从左扫到右
    return {
      backgroundImage: `linear-gradient(100deg, #E9C77A 0%, #FFF3C8 ${pos}%, #F8E3A6 ${pos + 12}%, #C7943B 100%)`,
      WebkitBackgroundClip: 'text', backgroundClip: 'text', color: 'transparent',
      filter: `drop-shadow(0 ${2 * s}px ${5 * s}px rgba(0,0,0,0.7))`,
    } as React.CSSProperties;
  }
  if (t.stroke) {
    return {color: t.fg, WebkitTextStroke: `${Math.max(2, fs * 0.11)}px ${t.stroke}`,
            paintOrder: 'stroke fill', textShadow: `0 ${fs * 0.06}px 0 rgba(0,0,0,0.35)`} as React.CSSProperties;
  }
  return {color: t.fg, textShadow: t.shadow};
};

const Root: React.FC<{children: React.ReactNode; o?: number}> = ({children, o = 1}) => (
  <div style={{position: 'absolute', inset: 0, pointerEvents: 'none', opacity: o}}>
    <DrFonts />
    {children}
  </div>
);

// ══ drtitle 片名卡 ═════════════════════════════════════════════════════════
export const DrTitle: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const s = useVScale();
  const t = themeOf(e);
  const st = e.style || 'gold';
  const len = e.end - e.start;
  const {p, o} = env(f, len, 14, 10);
  const title: string = e.title || '';
  const ep: string = e.ep || '';
  const tagline: string = e.tagline || '';
  const cy = (e.y != null ? e.y : 960) * s;
  const ls = st === 'film' ? 0.32 - 0.14 * p : st === 'gold' ? 0.12 : st === 'bold' ? 0.02 : 0.06;
  const base = st === 'ink' ? 200 : st === 'bold' ? 176 : st === 'film' ? 116 : 156;
  const fs = fitFs(title, base, 1080 * 0.86, ls) * s;
  let scale = 1, blur = 0;
  if (st === 'ink') { scale = 1.12 - 0.12 * p; blur = 14 * (1 - p); }
  if (st === 'bold') { scale = 1.45 - 0.45 * vkSpring(f, {fps: 24, damping: 11, stiffness: 220, mass: 0.6}); }
  if (st === 'warm') { scale = 0.94 + 0.06 * p; }
  const sweep = st === 'gold' ? clamp((f - 10) / 26) : -1;
  const exitBlur = st === 'ink' ? 10 * (1 - clamp((len - 1 - f) / 8)) : 0;
  const titleEl = (
    <div style={{fontFamily: t.title, fontWeight: 700, fontSize: fs, lineHeight: 1.12,
                 letterSpacing: `${ls}em`, whiteSpace: 'nowrap', marginRight: `-${ls}em`,
                 ...ink(t, fs, s, sweep)}}>{title}</div>
  );
  const lineW = 1080 * 0.62 * s * outCubic((f - 4) / 14);
  const sub = (txt: string, size: number, color: string, extra: React.CSSProperties = {}) => (
    <div style={{fontFamily: t.body, fontWeight: 700, fontSize: size * s, color, whiteSpace: 'nowrap',
                 textShadow: t.stroke ? undefined : t.shadow, ...extra}}>{txt}</div>
  );
  const tagEl = tagline ? sub(tagline, st === 'film' ? 34 : 40, t.sub, {
    marginTop: 18 * s, letterSpacing: st === 'film' ? '0.3em' : '0.12em',
    opacity: clamp((f - 12) / 10),
    ...(t.stroke ? {WebkitTextStroke: `${6 * s}px #111`, paintOrder: 'stroke fill'} : {}),
  }) : null;

  let epEl: React.ReactNode = null;
  if (ep) {
    const ap = clamp((f - 10) / 8);
    if (st === 'ink') {
      // 朱红印章：竖排集数，盖章式落下
      const k = 1.6 - 0.6 * outCubic((f - 12) / 6);
      epEl = (
        <div style={{position: 'absolute', right: -fs * 0.15, bottom: -fs * 0.42, background: t.accent,
                     color: t.accentFg, fontFamily: F.serif, fontWeight: 700, fontSize: 30 * s,
                     lineHeight: 1.05, padding: `${8 * s}px ${7 * s}px`, borderRadius: 4 * s,
                     writingMode: 'vertical-rl', letterSpacing: '0.05em', opacity: f >= 12 ? 1 : 0,
                     transform: `rotate(-6deg) scale(${k})`, boxShadow: 'inset 0 0 0 2px rgba(255,235,210,0.35)'}}>
          {ep}
        </div>
      );
    } else {
      epEl = sub(st === 'film' ? `— ${ep} —` : `· ${ep} ·`, st === 'film' ? 34 : 40,
                 st === 'gold' ? '#EED79C' : t.sub,
                 {marginTop: 14 * s, letterSpacing: '0.3em', marginRight: '-0.3em', opacity: ap,
                  ...(t.stroke ? {color: '#fff', WebkitTextStroke: `${5 * s}px #111`, paintOrder: 'stroke fill'} : {})});
    }
  }

  const lines = st === 'gold' ? (
    (y: number) => <div data-vk-collision="background" style={{height: 2 * s, width: lineW, background:
      'linear-gradient(90deg, rgba(226,190,112,0), rgba(226,190,112,0.95) 20%, rgba(226,190,112,0.95) 80%, rgba(226,190,112,0))',
      margin: `${y * s}px auto`}} />
  ) : null;

  // 电影感：上下遮幅条
  const bars = st === 'film' ? (
    <>
      <div data-vk-collision="background" style={{position: 'absolute', left: 0, right: 0, top: 0,
        height: 210 * s * p, background: '#000', opacity: 0.92}} />
      <div data-vk-collision="background" style={{position: 'absolute', left: 0, right: 0, bottom: 0,
        height: 210 * s * p, background: '#000', opacity: 0.92}} />
    </>
  ) : null;
  // 暖调：手绘下划线
  const underline = st === 'warm' ? (
    <svg width={fs * effLen(title) * 1.02} height={22 * s} style={{display: 'block', margin: `${-4 * s}px auto 0`}}
         viewBox="0 0 100 10" preserveAspectRatio="none">
      <path d="M2 6 Q 25 2, 50 5 T 98 4" stroke={t.line} strokeWidth="3.2" fill="none" strokeLinecap="round"
            pathLength={1} strokeDasharray="1" strokeDashoffset={1 - outCubic((f - 8) / 14)} />
    </svg>
  ) : null;

  return (
    <Root o={o}>
      {bars}
      <div style={{position: 'absolute', left: 0, right: 0, top: cy, transform: 'translateY(-50%)',
                   display: 'flex', flexDirection: 'column', alignItems: 'center',
                   filter: blur + exitBlur > 0.2 ? `blur(${(blur + exitBlur) * s}px)` : undefined}}>
        {lines && lines(12)}
        <div style={{position: 'relative', transform: `scale(${scale})`}}>
          {titleEl}
          {st === 'ink' && epEl}
        </div>
        {underline}
        {st !== 'ink' && epEl}
        {lines && lines(12)}
        {tagEl}
      </div>
    </Root>
  );
};

// ══ drname 人物出场字卡 ═══════════════════════════════════════════════════
// 默认竖排（dir='v'）：真实在投短剧通行版式——人物首个特写旁竖排书法人名 + 细竖线 + 竖排小字身份，
// 直接压在画面上，无底色、无压暗（对标「角色名 / 角色母亲」「角色名 / 高一新生」）。
// dir='h' 保留横排（姓名 + 细线 + 身份），同样无色块。
const vcol = (extra: React.CSSProperties = {}): React.CSSProperties => ({
  writingMode: 'vertical-rl', textOrientation: 'upright', whiteSpace: 'nowrap', lineHeight: 1, ...extra});

/** 逐字显现：每字晚 lag 帧，ink 带墨晕模糊，其余淡入+轻微位移。 */
const Chars: React.FC<{text: string; f: number; lag: number; st: string; s: number; style: React.CSSProperties;
                       vertical?: boolean}> = ({text, f, lag, st, s, style, vertical}) => (
  <>
    {Array.from(text).map((ch, i) => {
      const k = outCubic((f - i * lag) / 9);
      const blur = st === 'ink' ? 10 * (1 - k) : 0;
      const off = (1 - k) * 18 * s;
      return (
        <span key={i} style={{...style, display: 'inline-block', opacity: k,
          transform: vertical ? `translateY(${-off}px)` : `translateX(${-off}px)`,
          filter: blur > 0.3 ? `blur(${blur * s}px)` : (style as any).filter}}>{ch}</span>
      );
    })}
  </>
);

export const DrName: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const s = useVScale();
  const t = themeOf(e);
  const st = e.style || 'gold';
  const len = e.end - e.start;
  const o = clamp((len - 1 - f) / 8);
  const right = e.side === 'right';
  const name: string = e.name || '';
  const role: string = e.role || '';
  const note: string = e.note || '';
  const vertical = e.dir !== 'h';
  const titleFont = st === 'gold' ? F.serif : t.title;
  const nameStyle = (fs: number): React.CSSProperties => ({fontFamily: titleFont, fontWeight: 700, fontSize: fs,
    ...ink(t, fs, s, st === 'gold' ? clamp((f - 6) / 22) : -1)});
  const subStyle = (fs: number): React.CSSProperties => ({fontFamily: t.body, fontWeight: 700, fontSize: fs,
    color: t.sub, letterSpacing: '0.18em', textShadow: t.stroke ? undefined : t.shadow,
    ...(t.stroke ? {WebkitTextStroke: `${Math.max(2, fs * 0.12)}px #111`, paintOrder: 'stroke fill', color: '#fff'} : {})});
  const lineCol = st === 'ink' ? 'rgba(247,241,227,0.9)' : st === 'bold' ? '#fff' : t.line;
  const nameIn = Array.from(name).length * 3 + 6;

  if (vertical) {
    const role = (e.role || '').replace(/\s+/g, '');   // 竖排里空格会占整格，去掉
    const nfs = fitFs(name, st === 'ink' ? 150 : st === 'bold' ? 128 : 124, 600, 0.1, 64) * s;
    const rfs = fitFs(role, 42, 560, 0.18, 26) * s;
    const top = (e.y != null ? e.y : 300) * s;
    const nH = nfs * Array.from(name).length * 1.1;
    const lineH = Math.max(nH * 0.92, (Array.from(role).length * 1.18 + 1) * rfs) * outCubic((f - 4) / 12);
    const roleIn = outCubic((f - nameIn) / 10);
    const cols: React.ReactNode[] = [
      <div key="n" style={vcol({letterSpacing: '0.1em'})}>
        <Chars text={name} f={f} lag={3} st={st} s={s} vertical style={nameStyle(nfs)} />
      </div>,
      <div key="l" data-vk-collision="background" style={{width: 2 * s, height: lineH, background: lineCol,
        margin: `${nfs * 0.5}px ${16 * s}px 0`, boxShadow: '0 0 6px rgba(0,0,0,0.5)'}} />,
    ];
    if (role) cols.push(
      <div key="r" style={{...vcol(), ...subStyle(rfs), marginTop: nfs * 0.62, opacity: roleIn,
                           transform: `translateY(${-14 * s * (1 - roleIn)}px)`, display: 'flex', alignItems: 'center'}}>
        {role}
        {st === 'ink' ? <span data-vk-collision="background" style={{display: 'inline-block', width: rfs * 0.62,
          height: rfs * 0.62, background: t.accent, marginTop: rfs * 0.4, borderRadius: 2 * s}} /> : null}
      </div>);
    if (note) cols.push(
      <div key="t" style={{...vcol(), ...subStyle(rfs * 0.78), letterSpacing: '0.12em', marginTop: nfs * 0.62 + rfs * 1.2,
                           marginLeft: 10 * s, marginRight: 10 * s, opacity: 0.85 * outCubic((f - nameIn - 6) / 10)}}>{note}</div>);
    return (
      <Root o={o}>
        <div style={{position: 'absolute', top, [right ? 'right' : 'left']: (e.x != null ? e.x : 96) * s,
                     display: 'flex', flexDirection: right ? 'row' : 'row', alignItems: 'flex-start'}}>
          {right ? cols.slice().reverse() : cols}
        </div>
      </Root>
    );
  }

  // 横排：姓名 + 细线 + 身份（无色块）
  const ls = st === 'film' ? 0.18 : 0.06;
  const nfs = fitFs(name, st === 'ink' ? 128 : st === 'bold' ? 112 : 100, 1080 * 0.6, ls) * s;
  const rfs = fitFs(role, 40, 1080 * 0.6, 0.08, 24) * s;
  const top = (e.y != null ? e.y : 860) * s;
  const align = right ? 'flex-end' : 'flex-start';
  const p2 = outCubic((f - nameIn) / 10);
  return (
    <Root o={o}>
      <div style={{position: 'absolute', top, [right ? 'right' : 'left']: (e.x != null ? e.x : 72) * s,
                   display: 'flex', flexDirection: 'column', alignItems: align}}>
        <div style={{whiteSpace: 'nowrap', lineHeight: 1.1, letterSpacing: `${ls}em`}}>
          <Chars text={name} f={f} lag={3} st={st} s={s} style={nameStyle(nfs)} />
        </div>
        <div data-vk-collision="background" style={{height: 2 * s, background: lineCol, marginTop: 10 * s,
          width: Math.max(nfs * effLen(name) * 1.05, 260 * s) * outCubic((f - 4) / 12)}} />
        {role ? <div style={{...subStyle(rfs), whiteSpace: 'nowrap', marginTop: 10 * s, opacity: p2}}>{role}</div> : null}
        {note ? <div style={{...subStyle(rfs * 0.8), letterSpacing: '0.08em', whiteSpace: 'nowrap', marginTop: 6 * s,
                             opacity: 0.85 * outCubic((f - nameIn - 6) / 10)}}>{note}</div> : null}
      </div>
    </Root>
  );
};

// ══ drtime 时间/地点卡 ═══════════════════════════════════════════════════
export const DrTime: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const s = useVScale();
  const t = themeOf(e);
  const st = e.style || 'gold';
  const len = e.end - e.start;
  const {p, o} = env(f, len, 8, 7);
  const text: string = e.text || '';
  const sub: string = e.sub || '';
  const center = e.pos === 'center';
  const chars = Array.from(text);
  // film：打字机逐字；其余：整体淡入
  const shown = st === 'film' ? chars.slice(0, Math.ceil(chars.length * clamp(f / Math.max(6, chars.length * 2.2)))).join('') : text;
  const fs = fitFs(text, center ? 76 : 60, 1080 * 0.7, 0.1) * s;
  const tStyle: React.CSSProperties = {fontFamily: st === 'ink' ? F.brush : t.body, fontWeight: 700, fontSize: fs,
    whiteSpace: 'nowrap', letterSpacing: '0.1em', lineHeight: 1.2, ...ink(t, fs, s)};
  const subEl = sub ? (
    <div style={{fontFamily: t.body, fontWeight: 700, fontSize: fs * 0.55, color: t.sub, whiteSpace: 'nowrap',
                 letterSpacing: '0.16em', marginTop: 6 * s, opacity: clamp((f - 6) / 8),
                 textShadow: t.stroke ? undefined : t.shadow,
                 ...(t.stroke ? {WebkitTextStroke: `${4 * s}px #111`, paintOrder: 'stroke fill', color: '#fff'} : {})}}>{sub}</div>
  ) : null;
  // 打字机：占位用完整文本撑宽（透明），可见层叠在上面，避免逐字时盒子抖动
  const textEl = st === 'film' ? (
    <div style={{position: 'relative'}}>
      <div style={{...tStyle, visibility: 'hidden'}}>{text}</div>
      <div style={{...tStyle, position: 'absolute', left: 0, top: 0}}>{shown}</div>
    </div>
  ) : <div style={tStyle}>{text}</div>;

  if (center) {
    const lw = 90 * s * p;
    const rule = <div data-vk-collision="background" style={{width: lw, height: 2 * s, background: t.line, margin: `0 ${18 * s}px`}} />;
    return (
      <Root o={o}>
        <div style={{position: 'absolute', left: 0, right: 0, top: (e.y != null ? e.y : 620) * s,
                     display: 'flex', flexDirection: 'column', alignItems: 'center',
                     transform: `translateY(${-50 + 0}%) scale(${0.96 + 0.04 * p})`}}>
          <div style={{display: 'flex', alignItems: 'center'}}>{rule}{textEl}{rule}</div>
          {subEl}
        </div>
      </Root>
    );
  }
  const accentBar = <div data-vk-collision="background" style={{width: 3 * s,
    background: st === 'ink' ? t.accent : st === 'bold' ? '#fff' : t.line, marginRight: 18 * s,
    height: (fs + (sub ? fs * 0.7 : 0)) * p}} />;
  return (
    <Root o={o}>
      <div style={{position: 'absolute', left: 64 * s, top: (e.y != null ? e.y : 250) * s, display: 'flex',
                   transform: `translateX(${-24 * s * (1 - p)}px)`}}>
        {accentBar}
        <div style={{display: 'flex', flexDirection: 'column'}}>{textEl}{subEl}</div>
      </div>
    </Root>
  );
};

// ══ drnext 未完待续 / 下集预告 ══════════════════════════════════════════════
// 默认竖排（dir='v'）：竖排书法「未完待续」压在最后一镜一侧，带柔光，不压暗不黑屏（对标真实短剧集尾）；
// 给 text 时在内侧加 1–3 列竖排悬念小字。dir='h' 为居中横排（标签 + 悬念句 + 尾字），同样无色块。
export const DrNext: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const s = useVScale();
  const t = themeOf(e);
  const st = e.style || 'gold';
  const len = e.end - e.start;
  const o = clamp((len - 1 - f) / 4);          // 收尾只淡最后几帧（片尾不留空）
  const tail: string = e.tail != null ? e.tail : '未完待续';
  const label: string = e.label != null ? e.label : '';
  const lines: string[] = String(e.text || '').split(/\r?\n/).map(x => x.trim()).filter(Boolean);
  const glow = st === 'bold' ? undefined
    : `0 0 ${28 * s}px rgba(255,226,170,0.55), 0 0 ${6 * s}px rgba(0,0,0,0.6)`;
  const tailFont = st === 'ink' || st === 'gold' ? (st === 'ink' ? F.brush : F.serif) : t.title;
  const tailStyle = (fs: number): React.CSSProperties => ({fontFamily: tailFont, fontWeight: 700, fontSize: fs,
    ...ink(t, fs, s, st === 'gold' ? clamp((f - 6) / 24) : -1),
    ...(glow && !t.gold ? {textShadow: glow} : {})});
  const lineStyle = (fs: number): React.CSSProperties => ({fontFamily: st === 'ink' ? F.serif : t.body, fontWeight: 700,
    fontSize: fs, color: t.sub, letterSpacing: '0.14em', textShadow: t.stroke ? undefined : t.shadow,
    ...(t.stroke ? {WebkitTextStroke: `${Math.max(2, fs * 0.12)}px #111`, paintOrder: 'stroke fill', color: '#fff'} : {})});
  const dim = e.dim === true;
  const veil = dim ? (
    <div data-vk-collision="background" style={{position: 'absolute', inset: 0, opacity: outCubic(f / 12),
      background: 'radial-gradient(ellipse at 50% 45%, rgba(0,0,0,0) 40%, rgba(0,0,0,0.5) 100%)'}} />
  ) : null;

  if (e.dir !== 'h') {
    const right = e.side !== 'left';
    const tfs = fitFs(tail || '未完待续', st === 'ink' ? 150 : 132, 640, 0.12, 72) * s;
    const top = (e.y != null ? e.y : 380) * s;
    const lfs = Math.min(...lines.map(l => fitFs(l, 50, 640, 0.14, 30)), 50) * s;
    const tailIn = Array.from(tail).length * 4 + 6;
    const cols: React.ReactNode[] = [];
    if (tail) cols.push(
      <div key="tail" style={vcol({letterSpacing: '0.12em'})}>
        <Chars text={tail} f={f} lag={4} st={st === 'ink' ? 'ink' : st} s={s} vertical style={tailStyle(tfs)} />
      </div>);
    lines.forEach((l, i) => {
      const k = outCubic((f - (tail ? tailIn : 0) - i * 6) / 10);
      cols.push(<div key={`l${i}`} style={{...vcol(), ...lineStyle(lfs), marginTop: tfs * (0.5 + i * 0.35),
        marginLeft: 14 * s, marginRight: 14 * s, opacity: k, transform: `translateY(${-14 * s * (1 - k)}px)`}}>{l}</div>);
    });
    // 右侧：尾字在最外（右），悬念列向内；左侧镜像
    return (
      <Root o={o}>
        {veil}
        <div style={{position: 'absolute', top, [right ? 'right' : 'left']: (e.x != null ? e.x : 90) * s,
                     display: 'flex', flexDirection: right ? 'row-reverse' : 'row', alignItems: 'flex-start'}}>
          {cols}
        </div>
      </Root>
    );
  }

  // 横排居中：标签（细线夹字）→ 悬念句逐行 → 尾字；无色块
  const p = outCubic(f / 12);
  const cy = (e.y != null ? e.y : 760) * s;
  const lfs = Math.min(...lines.map(l => fitFs(l, 66, 1080 * 0.84, 0.04)), 66) * s;
  const lineIn = (i: number) => outCubic((f - 8 - i * 5) / 10);
  const rule = (side: 'l' | 'r') => <div data-vk-collision="background" style={{width: 80 * s * p, height: 2 * s,
    background: st === 'bold' ? '#fff' : t.line, [side === 'l' ? 'marginRight' : 'marginLeft']: 18 * s}} />;
  return (
    <Root o={o}>
      {veil}
      <div style={{position: 'absolute', left: 0, right: 0, top: cy, transform: 'translateY(-50%)',
                   display: 'flex', flexDirection: 'column', alignItems: 'center'}}>
        {label ? (
          <div style={{display: 'flex', alignItems: 'center', opacity: p}}>
            {rule('l')}
            <div style={{...lineStyle(44 * s), letterSpacing: '0.3em', marginRight: '-0.3em', whiteSpace: 'nowrap'}}>{label}</div>
            {rule('r')}
          </div>
        ) : null}
        <div style={{marginTop: 22 * s, display: 'flex', flexDirection: 'column', alignItems: 'center'}}>
          {lines.map((l, i) => (
            <div key={i} style={{...tailStyle(lfs), lineHeight: 1.3, whiteSpace: 'nowrap', letterSpacing: '0.04em',
              opacity: lineIn(i), transform: `translateY(${16 * s * (1 - lineIn(i))}px)`}}>{l}</div>
          ))}
        </div>
        {tail ? (
          <div style={{...lineStyle(40 * s), marginTop: 22 * s, letterSpacing: '0.5em', marginRight: '-0.5em',
            whiteSpace: 'nowrap', opacity: clamp((f - 18 - lines.length * 5) / 10)}}>{tail}</div>
        ) : null}
      </div>
    </Root>
  );
};

// ══ drmark 物件标注（产品段：细线指向商品 + 简短卖点原文）═══════════════════
export const DrMark: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const s = useVScale();
  const t = themeOf(e);
  const st = e.style || 'gold';
  const len = e.end - e.start;
  const o = clamp((len - 1 - f) / 6);
  const ax = (e.x != null ? e.x : 540) * s;
  const ay = (e.y != null ? e.y : 980) * s;
  const right = e.side !== 'left';
  const text: string = e.text || '';
  const sub: string = e.sub || '';
  const fs = fitFs(text, 64, 1080 * 0.5, 0.06) * s;
  const col = st === 'bold' ? '#FFE14D' : st === 'warm' ? '#FFFFFF' : t.line;
  const dLine = outCubic((f - 3) / 10);
  const dot = outCubic(f / 6);
  const rise = 70 * s, run = 120 * s;
  const ex = ax + (right ? 1 : -1) * (rise + run);
  const ey = ay - rise;
  const ring = (f % 24) / 24;
  const textIn = outCubic((f - 10) / 8);
  return (
    <Root o={o}>
      <svg data-vk-collision="background" width="100%" height="100%" style={{position: 'absolute', inset: 0}}>
        <circle cx={ax} cy={ay} r={9 * s * dot} fill={col} />
        <circle cx={ax} cy={ay} r={(10 + 22 * ring) * s} fill="none" stroke={col} strokeWidth={2 * s} opacity={(1 - ring) * dot} />
        <polyline points={`${ax},${ay} ${ax + (right ? 1 : -1) * rise},${ey} ${ex},${ey}`} fill="none" stroke={col}
                  strokeWidth={3 * s} pathLength={1} strokeDasharray="1" strokeDashoffset={1 - dLine}
                  strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <div style={{position: 'absolute', top: ey - fs * 1.32, [right ? 'left' : 'right']: right ? ex - run : (1080 * s - ex - run),
                   opacity: textIn, transform: `translateY(${10 * s * (1 - textIn)}px)`,
                   display: 'flex', flexDirection: 'column', alignItems: right ? 'flex-start' : 'flex-end'}}>
        <div style={{fontFamily: st === 'ink' ? F.serif : t.title, fontWeight: 700, fontSize: fs, whiteSpace: 'nowrap',
                     letterSpacing: '0.06em', lineHeight: 1.2, ...ink(t, fs, s)}}>{text}</div>
      </div>
      {sub ? (
        <div style={{position: 'absolute', top: ey + 10 * s, [right ? 'left' : 'right']: right ? ex - run : (1080 * s - ex - run),
                     fontFamily: t.body, fontWeight: 700, fontSize: fs * 0.58, color: t.sub, whiteSpace: 'nowrap',
                     opacity: outCubic((f - 14) / 8), textShadow: t.stroke ? undefined : t.shadow,
                     ...(t.stroke ? {WebkitTextStroke: `${4 * s}px #111`, paintOrder: 'stroke fill', color: '#fff'} : {})}}>{sub}</div>
      ) : null}
    </Root>
  );
};

// ══ drcorner 常驻剧名角标（左上小号「剧名 · 第X集」）═══════════════════════
export const DrCorner: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const s = useVScale();
  const t = themeOf(e);
  const st = e.style || 'gold';
  const len = e.end - e.start;
  const o = clamp(f / 12) * clamp((len - 1 - f) / 8) * (e.opacity != null ? e.opacity : 0.9);
  const title: string = e.title || '';
  const ep: string = e.ep || '';
  const fs = fitFs(title, 40, 1080 * 0.42, 0.06) * s;
  const top = (e.y != null ? e.y : 92) * s;
  return (
    <Root o={o}>
      <div style={{position: 'absolute', left: 48 * s, top, display: 'flex', alignItems: 'center'}}>
        {st === 'ink' ? (
          <div data-vk-collision="background" style={{width: 14 * s, height: 14 * s, background: t.accent,
            transform: 'rotate(45deg)', marginRight: 14 * s}} />
        ) : null}
        <div style={{fontFamily: st === 'ink' ? F.brush : t.title, fontWeight: 700, fontSize: fs * (st === 'ink' ? 1.15 : 1),
                     whiteSpace: 'nowrap', letterSpacing: '0.06em', ...ink(t, fs * 0.6, s)}}>{title}</div>
        {ep ? (
          <div style={{marginLeft: 12 * s, fontFamily: t.body, fontWeight: 700, fontSize: fs * 0.72, whiteSpace: 'nowrap',
                       ...(t.stroke ? {color: '#fff', WebkitTextStroke: `${4 * s}px #111`, paintOrder: 'stroke fill'}
                         : {color: t.sub, textShadow: t.shadow})}}>{ep}</div>
        ) : null}
      </div>
    </Root>
  );
};
