// src/fx/vk/notecard.tsx —— 横线纸笔记卡（手写逐字写出 + 荧光笔 + 手绘圈线/下划线 + 清单打勾）
//
// 用途：科普/口播片里「关键词标注」的纸感小卡，一片里可多次复用。
//   纸：米白横线纸 + 顶部一截胶带，落纸轻回弹；纸宽跟着字走（短标注就是一张小纸条）。
//   字：手写体（马善政）逐字写出，字位固定不抖；第二行 body 在 line2 节拍写出。
//   重点：keyword 落在 body（找不到则 title）里——荧光笔从左扫过垫在字下，再按 mark 画圈/波浪/直线。
//   清单：rows 给 2–3 条时切成清单，各条在 r1/r2/r3 节拍落位并打勾。
// 节拍（beats，词锚对位说出点；缺省按字数自动排）：line2=第二行写出，r1/r2/r3=清单各条。
// 几何：@1080 设计基准 × useVScale；x/y = 纸心坐标。
// 硬约束：确定性纯函数（帧号→画面），无 CSS animation/随机。
import React from 'react';
import {staticFile, useCurrentFrame, useVideoConfig} from 'vk-fx';
import {useVScale} from './cardfonts';
import {clamp, effLen, fit, itemText} from './util';

const PAPER = '#FDFBF2';
const EDGE = '#E3D8BE';
const RULE = 'rgba(201,216,232,0.55)';
const INK = '#211C16';
const PEN = '#E0392B';
const HL: Record<string, string> = {yellow: 'rgba(253,255,167,0.92)', pink: 'rgba(255,198,214,0.92)'};
const MAX_PAPER = 888;
const PAD_X = 54;

const HAND = "'VKHand', 'NotoSansSC', sans-serif";
const SANS_B = "'NotoSansSC', sans-serif";

const NoteFonts = () => (
  <style>{`@font-face{font-family:'VKHand';src:url('${staticFile('fonts/MaShanZheng-Regular.ttf')}');}
@font-face{font-family:'NotoSansSC';src:url('${staticFile('fonts/NotoSansSC-Bold.otf')}');}`}</style>
);

const easeOut = (t: number) => 1 - Math.pow(1 - clamp(t), 3);

/** 逐字写出：未写到的字透明占位（字位不动）。 */
const Reveal: React.FC<{text: string; n: number}> = ({text, n}) => (
  <>{Array.from(text).map((ch, i) => (
    <span key={i} style={{opacity: i < n ? 1 : 0}}>{ch}</span>))}</>
);

/** 手绘笔圈：起笔一点钟方向、多划 7% 压住起笔，微抖动 + 轻倾斜（归一化 0..100 坐标）。 */
const circlePath = (() => {
  const a0 = Math.PI * 1.12, sweep = Math.PI * 2.14, tilt = -0.075, seg = 96;
  const pts: string[] = [];
  for (let i = 0; i <= seg; i++) {
    const th = a0 + sweep * (i / seg);
    const wob = 1 + 0.026 * Math.sin(th * 3 + 0.7) + 0.015 * Math.sin(th * 7 + 2.1);
    const ex = Math.cos(th) * 47 * wob, ey = Math.sin(th) * 46 * wob;
    const x = 50 + ex * Math.cos(tilt) - ey * Math.sin(tilt);
    const y = 50 + ex * Math.sin(tilt) + ey * Math.cos(tilt);
    pts.push(`${i ? 'L' : 'M'}${x.toFixed(2)} ${y.toFixed(2)}`);
  }
  return pts.join(' ');
})();

const underlinePath = (wave: boolean, periods: number): string => {
  const seg = 72, pts: string[] = [];
  for (let i = 0; i <= seg; i++) {
    const q = i / seg;
    const y = wave ? 50 + Math.sin(q * periods * Math.PI * 2) * 38 : 50 + Math.sin(q * 9) * 7;
    pts.push(`${i ? 'L' : 'M'}${(q * 100).toFixed(2)} ${y.toFixed(2)}`);
  }
  return pts.join(' ');
};

type Line = {text: string; fs: number; at: number; per: number};

export const Notecard: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = useVScale();
  const dur = e.end - e.start;
  const sec = (v: number) => Math.round(v * fps);

  const family = e.font === 'sans' ? SANS_B : HAND;
  const title = String(e.title || '');
  const body = String(e.body || '');
  const keyword = String(e.keyword || '');
  const rowsRaw: any[] = Array.isArray(e.rows) ? e.rows : String(e.rows || '').split('|');
  const rows = rowsRaw.map(itemText).map((r) => r.trim()).filter(Boolean).slice(0, 3);
  const mark: string = e.mark || '';
  const showHl = e.hl !== false;
  const hlColor = HL[e.hlColor] || HL.yellow;
  const avail = MAX_PAPER - PAD_X * 2 - 30;

  const size = e.size || 96;
  const fsT = fit(size, title, avail, 40);
  const fsB = fit(e.bodySize || Math.round(size * 0.85), body, avail, 36);
  const fsR = Math.min(e.bodySize || Math.round(size * 0.8), 84);
  const perT = 0.1 * fps, perB = 0.09 * fps;
  const tAt = sec(0.22);
  const tEnd = tAt + Array.from(title).length * perT;
  const bAt = typeof e.line2 === 'number' ? e.line2 : tEnd + sec(0.16);
  const rowAt = (i: number) => {
    const v = e[`r${i + 1}`];
    return typeof v === 'number' ? v : tEnd + sec(0.3) + i * sec(0.9);
  };
  const lines: Line[] = [{text: title, fs: fsT, at: tAt, per: perT}];
  if (body && !rows.length) lines.push({text: body, fs: fsB, at: bAt, per: perB});

  // 荧光笔/圈线落在哪一行：优先第二行
  let hot = -1;
  for (let i = lines.length - 1; i >= 0; i--) {
    if (keyword && lines[i].text.includes(keyword)) { hot = i; break; }
  }

  const k = easeOut(f / sec(0.26));
  const out = clamp((dur - f) / 3);
  const padT = Math.round(fsT * 0.5), padB = Math.round(fsT * 0.45), gap = Math.round(fsT * 0.25);
  const rowH = Math.round(fsR * 1.3);
  const ls = '0.04em';

  const renderLine = (ln: Line, idx: number) => {
    const n = Math.max(0, Math.min(Array.from(ln.text).length, Math.floor((f - ln.at) / ln.per) + 1));
    if (idx !== hot) {
      return <Reveal text={ln.text} n={n} />;
    }
    const pre = ln.text.slice(0, ln.text.indexOf(keyword));
    const post = ln.text.slice(pre.length + keyword.length);
    const i0 = Array.from(pre).length, kn = Array.from(keyword).length;
    const hlAt = ln.at + (i0 + kn) * ln.per + sec(0.08);
    const penAt = hlAt + sec(0.34);
    const hp = showHl ? clamp((f - hlAt) / sec(0.3)) : 0;
    const cp = mark === 'circle' ? clamp((f - penAt) / sec(0.44)) : 0;
    const up = mark === 'wave' || mark === 'line' ? clamp((f - penAt) / sec(0.38)) : 0;
    const popK = 1 + 0.05 * easeOut((f - (penAt + sec(0.36))) / sec(0.3));
    const kwEm = effLen(keyword) * 1.04;
    return (
      <>
        <Reveal text={pre} n={n} />
        <span style={{position: 'relative', display: 'inline-block'}}>
          {hp > 0 ? (
            <span style={{position: 'absolute', left: '-0.03em', top: '0.2em', height: '0.84em',
              width: `calc((100% + 0.09em) * ${hp.toFixed(3)})`, background: hlColor,
              borderRadius: '0.12em'}} />
          ) : null}
          <span style={{position: 'relative'}}><Reveal text={keyword} n={n - i0} /></span>
          {cp > 0 ? (
            <svg viewBox="0 0 100 100" preserveAspectRatio="none" style={{position: 'absolute',
              left: '-0.22em', top: '0.04em', width: 'calc(100% + 0.44em)', height: '1.1em',
              overflow: 'visible', transform: `scale(${popK.toFixed(3)})`}}>
              <path d={circlePath} fill="none" stroke={PEN} strokeWidth={8 * s} strokeLinecap="round"
                vectorEffect="non-scaling-stroke" pathLength={100} strokeDasharray={`${(100 * cp).toFixed(2)} 100`} />
            </svg>
          ) : null}
          {up > 0 ? (
            <svg viewBox="0 0 100 100" preserveAspectRatio="none" style={{position: 'absolute',
              left: '-0.04em', top: '1.02em', width: 'calc(100% + 0.12em)', height: '0.2em', overflow: 'visible'}}>
              <path d={underlinePath(mark === 'wave', Math.max(1, kwEm / 0.95))} fill="none" stroke={PEN}
                strokeWidth={0.115 * ln.fs * s} strokeLinecap="round" vectorEffect="non-scaling-stroke"
                pathLength={100} strokeDasharray={`${(100 * up).toFixed(2)} 100`} />
            </svg>
          ) : null}
        </span>
        <Reveal text={post} n={n - i0 - kn} />
      </>
    );
  };

  const ruleStep = 84 * s;
  return (
    <div style={{position: 'absolute', inset: 0, pointerEvents: 'none', opacity: out}}>
      <NoteFonts />
      <div style={{position: 'absolute', left: (e.x ?? 540) * s, top: (e.y ?? 330) * s,
        transform: `translate(-50%, -50%) scale(${(1.04 - 0.04 * k).toFixed(4)})`, opacity: k}}>
        <div style={{position: 'relative', boxSizing: 'border-box', minWidth: 360 * s, maxWidth: MAX_PAPER * s,
          padding: `${padT * s}px ${PAD_X * s}px ${padB * s}px`, background: PAPER,
          border: `${2.5 * s}px solid ${EDGE}`, whiteSpace: 'nowrap',
          backgroundImage: `repeating-linear-gradient(180deg, transparent 0 ${ruleStep - 2 * s}px, ${RULE} ${ruleStep - 2 * s}px ${ruleStep}px)`,
          backgroundPosition: `0 ${60 * s - ruleStep}px`,
          fontFamily: family, color: INK, letterSpacing: ls}}>
          {e.tape !== false ? (
            <div style={{position: 'absolute', left: '50%', top: -20 * s, width: 174 * s, height: 39 * s,
              marginLeft: -87 * s, background: 'rgba(255,245,196,0.82)', borderRadius: 6 * s,
              border: `${1.5 * s}px solid rgba(232,217,154,0.7)`}} />
          ) : null}
          {lines.map((ln, i) => (
            <div key={i} style={{fontSize: ln.fs * s, lineHeight: 1.2, textAlign: 'center',
              marginTop: i ? gap * s : 0}}>{renderLine(ln, i)}</div>
          ))}
          {rows.length ? (
            <div style={{marginTop: gap * s}}>
              {rows.map((r, i) => {
                const a = rowAt(i);
                const rk = easeOut((f - a) / sec(0.24));
                const tick = clamp((f - a - sec(0.12)) / sec(0.26));
                return (
                  <div key={i} style={{height: rowH * s, display: 'flex', alignItems: 'center',
                    gap: 30 * s, fontSize: fsR * s}}>
                    <svg width={42 * s} height={42 * s} viewBox="0 0 42 42" style={{flexShrink: 0, overflow: 'visible'}}>
                      <rect x="3" y="3" width="36" height="36" rx="6" fill="none" stroke={INK}
                        strokeWidth="3.4" opacity={0.55 * rk} />
                      {tick > 0 ? (
                        <path d="M9 22 L19 32 L37 9" fill="none" stroke={PEN} strokeWidth="6.4"
                          strokeLinecap="round" strokeLinejoin="round" pathLength={100}
                          strokeDasharray={`${(100 * tick).toFixed(2)} 100`} />
                      ) : null}
                    </svg>
                    <span style={{opacity: rk, transform: `translateY(${((1 - rk) * 14 * s).toFixed(2)}px)`,
                      lineHeight: 1.2}}>{r}</span>
                  </div>
                );
              })}
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
};
