// tkcaption.tsx —— CapCut/TikTok 自动字幕「逐词高亮」（海外口播/带货最普遍的字幕语法）。
//
// 出处：海外短视频素材（大写粗体白字黑描边，当前词紫色圆角底：
//       「QUÉ [DIFERENCIA] HAY PUES」「VIENE CON [ANTRO] Y DICE」），同类见美区黄/绿变色字幕。
// 数据：shot（推荐：compile 取该口播段词级 ASR 映射成 words）| words=[{t, s, e}]（秒，相对本事件起点）
//       | text（按字长均分窗口）。每组 ≤ per 个词且单行放得下（按字体估宽），遇句读提前断组——不折行、不落单词；
//       无空格的日中长句单组超宽时整组等比缩字号。
// 高亮：mode=box（当前词彩底，默认紫）| color（当前词变色，默认黄）| scale（变色+放大）| plain（不高亮）。
import React from 'react';
import {useCurrentFrame, useVideoConfig} from 'vk-fx';
import {useVScale} from './cardfonts';
import {TkFonts, estW, fam} from './tkfonts';
import {vkSpring} from './util';

type W = {t: string; s: number; e: number};

const HL_DEFAULT: Record<string, string> = {box: '#7C3AED', color: '#FFE600', scale: '#39E75F', plain: '#FFFFFF'};

export function captionWords(e: any, fps: number, dur: number): W[] {
  const raw: any[] = Array.isArray(e.words) && e.words.length
    ? e.words
    : String(e.text || '').split(/\s+/).filter(Boolean).map((t) => ({t}));
  const timed = raw.every((w) => typeof w.s === 'number');
  if (timed) {
    return raw.map((w, i) => ({
      t: String(w.t ?? w.text ?? ''),
      s: Math.round(w.s * fps),
      e: Math.round((typeof w.e === 'number' ? w.e : (raw[i + 1]?.s ?? dur / fps)) * fps),
    }));
  }
  const wt = raw.map((w) => String(w.t ?? w.text ?? '').length + 2);
  const sum = wt.reduce((a, b) => a + b, 0) || 1;
  let acc = 0;
  return raw.map((w, i) => {
    const s = Math.round((acc / sum) * dur);
    acc += wt[i];
    return {t: String(w.t ?? w.text ?? ''), s, e: Math.round((acc / sum) * dur)};
  });
}

/** 一组的单行宽（字号倍数）：词宽 + 每词左右内边距/间距 0.38。 */
export const chunkUnits = (c: W[], font: string, upper: boolean): number =>
  c.reduce((a, w) => a + estW(upper ? w.t.toLocaleUpperCase() : w.t, font) + 0.38, 0);

export function captionChunks(ws: W[], per: number, maxUnits = Infinity, font = 'mont', upper = true): W[][] {
  const out: W[][] = [];
  let cur: W[] = [];
  for (const w of ws) {
    if (cur.length && chunkUnits([...cur, w], font, upper) > maxUnits) {
      out.push(cur);
      cur = [];
    }
    cur.push(w);
    if (cur.length >= per || /[.!?,;:…。！？]$/.test(w.t)) {
      out.push(cur);
      cur = [];
    }
  }
  if (cur.length) out.push(cur);
  return out;
}

export const Tkcaption: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = useVScale();
  const dur = e.end - e.start;
  const mode = e.mode || 'box';
  const hl = e.hl || HL_DEFAULT[mode] || HL_DEFAULT.box;
  const fs0 = (e.size || 96) * s;
  const cy = (e.top != null ? e.top : 1180) * s;
  const upper = e.upper !== false;
  const font = e.font || 'mont';

  const avail = 940 * s;
  const chunks = captionChunks(captionWords(e, fps, dur), Math.max(1, e.per || 3), avail / fs0, font, upper);
  const ci = chunks.findIndex((c, i) => f >= c[0].s && (i === chunks.length - 1 || f < chunks[i + 1][0].s));
  if (ci < 0) return null;
  const chunk = chunks[ci];
  const last = chunk[chunk.length - 1];
  if (ci === chunks.length - 1 && f > last.e + Math.round(fps * 0.6)) return null;   // 末组说完 0.6s 收
  const fs = Math.min(fs0, avail / Math.max(1, chunkUnits(chunk, font, upper)));
  let ai = 0;
  chunk.forEach((w, i) => { if (f >= w.s) ai = i; });

  const p = vkSpring(f - chunk[0].s, {fps, damping: 15, stiffness: 320, mass: 0.5});
  const pop = 0.82 + 0.18 * p;
  const clean = (t: string) => {
    const x = t.replace(/[.,;:。，、]+$/, '');
    return upper ? x.toLocaleUpperCase() : x;
  };

  return (
    <div style={{
      position: 'absolute', left: 60 * s, right: 60 * s, top: cy,
      transform: `translateY(-50%) scale(${pop.toFixed(3)})`, transformOrigin: '50% 50%',
      display: 'flex', flexWrap: 'nowrap', justifyContent: 'center', alignItems: 'center',
      columnGap: fs * 0.14, rowGap: fs * 0.08, pointerEvents: 'none',
    }}>
      <TkFonts />
      {chunk.map((w, i) => {
        const on = mode !== 'plain' && i === ai;
        const boxOn = on && mode === 'box';
        return (
          <span key={i} style={{
            fontFamily: fam(font, 'mont'), fontWeight: 900, fontSize: fs, lineHeight: 1.12,
            color: on && mode !== 'box' ? hl : (e.color || '#FFFFFF'),
            background: boxOn ? hl : 'transparent',
            borderRadius: fs * 0.14, padding: `0 ${fs * 0.12}px`,
            WebkitTextStroke: `${(fs * (boxOn ? 0.06 : 0.12)).toFixed(1)}px ${e.stroke || '#000'}`,
            paintOrder: 'stroke fill',
            textShadow: `0 ${(fs * 0.06).toFixed(1)}px ${(fs * 0.08).toFixed(1)}px rgba(0,0,0,.6)`,
            transform: on && mode === 'scale' ? 'scale(1.14)' : undefined,
            display: 'inline-block', whiteSpace: 'nowrap',
          } as React.CSSProperties}>{clean(w.t)}</span>
        );
      })}
    </div>
  );
};
