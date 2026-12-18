// boldword.tsx —— 超粗爆款大字（环球爆款「视觉锤」，拉丁/日/韩通用）。
//
// 出处：参考素材 JP「1円」「全品1円！」「バスタオル」（超粗字+白/彩双层描边+硬投影）、
//       MX 西语价格钩子大字、美区 YouTube Shorts/TikTok 价格钩子大字；通用于 ES/PT/EN/JA/KO。
// 字体：anton（窄体超粗，默认）| lucky（卡通圆粗）| mont（Montserrat Black）| tiktok | dela（日）| han（韩）；
//       任一字体缺字自动落到 Black Han Sans / Dela Gothic One / VKSans，同行混排多语种不出豆腐块。
// 排版：text 里 \n 分行，【】包住的词用 hl 色；stack=True（默认）逐行按行宽自适应字号 = 堆叠标题观感。
// 描边：stroke 内描边 + 可选 stroke2 外层第二描边（日区テロップ「白内描+彩外描」）；shadow 硬投影。
// 动效：pop（默认）| slam（巨大砸入+余震）| shake（弹入后持续抖）| none；多行按 stagger 帧错峰。
import React from 'react';
import {useCurrentFrame, useVideoConfig} from 'vk-fx';
import {useVScale} from './cardfonts';
import {TkFonts, estW, fam, hlSegs, stripHl} from './tkfonts';
import {clamp, hash, vkSpring} from './util';

export function boldwordSizes(text: string, size: number, font: string, stack: boolean, upper: boolean,
                              avail = 960): number[] {
  const lines = String(text || '').split('\n').map((l) => stripHl(upper ? l.toLocaleUpperCase() : l));
  const fit = lines.map((l) => Math.max(36, Math.min(size, Math.floor(avail / Math.max(1, estW(l, font))))));
  if (stack) return fit;
  const m = Math.min(...fit);
  return fit.map(() => m);
}

export const Boldword: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = useVScale();
  const dur = e.end - e.start;
  const font = e.font || 'anton';
  const upper = e.upper !== false;
  const text: string = e.text || '';
  const lines = text.split('\n');
  const sizes = boldwordSizes(text, e.size || 170, font, e.stack !== false, upper);
  const color = e.color || '#FFFFFF';
  const hl = e.hl || '#FFE600';
  const stroke = e.stroke || '#000000';
  const sw = e.sw != null ? e.sw : 0.1;
  const tilt = e.tilt != null ? e.tilt : -3;
  const enter = e.enter || 'pop';
  const stagger = e.stagger != null ? e.stagger : 3;
  const fadeN = e.fade != null ? e.fade : 0;
  const out = fadeN > 0 ? clamp((dur - f) / fadeN) : 1;
  const cx = (e.x != null ? e.x : 540) * s;
  const cy = (e.top != null ? e.top : 700) * s;

  const lineTf = (i: number): {t: string; o: number} => {
    const lf = f - i * stagger;
    if (lf < 0) return {t: 'scale(0)', o: 0};
    if (enter === 'slam') {
      const k = clamp(lf / 6);
      const sc = 2.4 - 1.4 * (1 - Math.pow(1 - k, 3));
      const amp = lf >= 6 ? 12 * s * Math.exp(-(lf - 6) / 3) : 0;
      const dx = amp * (hash(lf, i) - 0.5) * 2, dy = amp * (hash(i, lf) - 0.5) * 2;
      return {t: `translate(${dx.toFixed(1)}px,${dy.toFixed(1)}px) scale(${sc.toFixed(3)})`, o: clamp(k * 3)};
    }
    if (enter === 'none') return {t: 'none', o: 1};
    const p = vkSpring(lf, {fps, damping: 11, stiffness: 300, mass: 0.5});
    let t = `scale(${(0.3 + 0.7 * p).toFixed(3)}) rotate(${((1 - p) * -10).toFixed(2)}deg)`;
    if (enter === 'shake') {
      const j = 4 * s;
      t = `translate(${((hash(f, i + 1) - 0.5) * j).toFixed(1)}px,${((hash(i + 3, f) - 0.5) * j).toFixed(1)}px) ${t}`;
    }
    return {t, o: clamp(p * 2.5)};
  };

  const seg = (ln: string) => hlSegs(ln).map((g, k) => (
    <span key={k} style={{color: g.hl ? hl : color}}>{upper ? g.t.toLocaleUpperCase() : g.t}</span>));

  return (
    <div style={{
      position: 'absolute', left: cx - 500 * s, width: 1000 * s, top: cy,
      transform: `translateY(-50%) rotate(${tilt}deg)`, transformOrigin: '50% 50%',
      display: 'flex', flexDirection: 'column', alignItems: 'center',
      opacity: out, pointerEvents: 'none',
    }}>
      <TkFonts />
      {lines.map((ln, i) => {
        const fs = sizes[i] * s;
        const {t, o} = lineTf(i);
        const base: React.CSSProperties = {
          fontFamily: fam(font, 'anton'), fontWeight: 900, fontSize: fs, lineHeight: 1.04,
          whiteSpace: 'nowrap', letterSpacing: font === 'anton' ? fs * 0.01 : 0,
        };
        return (
          <div key={i} style={{position: 'relative', transform: t, opacity: o, transformOrigin: '50% 60%'}}>
            {e.stroke2 ? (
              <span data-vk-overlap-group="boldword-outline" aria-hidden style={{
                ...base, position: 'absolute', left: 0, top: 0, color: e.stroke2,
                WebkitTextStroke: `${(fs * sw * 2.6).toFixed(1)}px ${e.stroke2}`,
                textShadow: e.shadow === false ? undefined : `0 ${(fs * 0.08).toFixed(1)}px ${(fs * 0.1).toFixed(1)}px rgba(0,0,0,.45)`,
              }}>{upper ? stripHl(ln).toLocaleUpperCase() : stripHl(ln)}</span>
            ) : null}
            <span data-vk-overlap-group="boldword-outline" style={{
              ...base, position: 'relative',
              WebkitTextStroke: `${(fs * sw).toFixed(1)}px ${stroke}`, paintOrder: 'stroke fill',
              textShadow: e.shadow === false || e.stroke2 ? undefined
                : `0 ${(fs * 0.07).toFixed(1)}px 0 ${stroke}, 0 ${(fs * 0.11).toFixed(1)}px ${(fs * 0.12).toFixed(1)}px rgba(0,0,0,.45)`,
            } as React.CSSProperties}>{seg(ln)}</span>
          </div>
        );
      })}
    </div>
  );
};
