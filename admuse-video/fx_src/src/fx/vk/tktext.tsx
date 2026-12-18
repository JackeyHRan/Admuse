// tktext.tsx —— TikTok 原生文字贴纸（App 内「Aa」文字工具的四种底样式）。
//
// 出处：assets/trends TikTok 热门带货片（ES/MX/BR/GB 逐帧对照）：
//   classic  白字+柔阴影（「Te dan vergüenza tus pies?」「Joggers for work」——最常见，常驻钩子句）
//   outline  白字黑描边（「Drenaje Linfático」）
//   box      白底黑字逐行圆角底（如「Línea de cuidado facial」「Two models compared」）
//   boxdark  黑底白字（「LOJA OFICIAL」）；color = 自定义彩底（bg/color）
// 多行：text 里 \n 显式换行，超宽在 w 内自动折行；box 底逐行包裹（box-decoration-break: clone）。
// 动效：pop（默认，轻弹入）| type（打字机逐字出）| fade | none；尾淡出 fade 帧。
import React from 'react';
import {useCurrentFrame, useVideoConfig} from 'vk-fx';
import {useVScale} from './cardfonts';
import {TkFonts, estW, fam} from './tkfonts';
import {clamp, vkSpring} from './util';

const STYLES: Record<string, {color: string; bg: string; stroke?: number; shadow?: string}> = {
  classic: {color: '#FFFFFF', bg: 'transparent', shadow: '0 0 2px rgba(0,0,0,.7), 0 0 8px rgba(0,0,0,.45), 0 3px 14px rgba(0,0,0,.4)'},
  outline: {color: '#FFFFFF', bg: 'transparent', stroke: 0.1},
  box: {color: '#111111', bg: '#FFFFFF'},
  boxdark: {color: '#FFFFFF', bg: 'rgba(0,0,0,0.82)'},
  color: {color: '#FFFFFF', bg: '#FE2C55'},
};

export const Tktext: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = useVScale();
  const dur = e.end - e.start;
  const st = STYLES[e.style || 'classic'] || STYLES.classic;
  const fs0 = (e.size || 72) * s;          // TikTok「Aa」默认字号约占屏宽 6.5%
  const w = (e.w || 900) * s;
  // 略超宽（≥78%）的行整块等比缩字号保持一行，免「た🥹」「fruta」这类单字/单词孤行；更长才折行
  const need = Math.max(...String(e.text || '').split('\n').map((l) => estW(l, 'tiktok') + 0.6));
  const fit = w / (need * fs0);
  const fs = fit < 1 && fit >= 0.78 ? fs0 * fit : fs0;
  const cx = (e.x != null ? e.x : 540) * s;
  const cy = (e.top != null ? e.top : 720) * s;
  const enter = e.enter || 'pop';
  const fadeN = e.fade != null ? e.fade : 0;
  const color = e.color || st.color;
  const bg = e.bg || st.bg;
  const boxed = bg !== 'transparent';

  const full: string = e.text || '';
  const total = Array.from(full).length;
  const shown = enter === 'type' ? Math.min(total, Math.floor(f * (e.cpf || 1.5)) + 1) : total;
  // 打字机：未出现的字以 visibility:hidden 占位，排版与终态一致（块不随字数跳动）
  let left = shown;
  const lines = full.split('\n').map((ln) => {
    const cs = Array.from(ln);
    const k = Math.max(0, Math.min(cs.length, left));
    left -= cs.length;
    return {vis: cs.slice(0, k).join(''), rest: cs.slice(k).join('')};
  });

  const p = enter === 'pop' ? vkSpring(f, {fps, damping: 14, stiffness: 260, mass: 0.55}) : 1;
  const scale = enter === 'pop' ? 0.72 + 0.28 * p : 1;
  const fin = enter === 'fade' ? clamp(f / 6) : enter === 'pop' ? clamp(p * 2) : 1;
  const out = fadeN > 0 ? clamp((dur - f) / fadeN) : 1;
  const align = e.align === 'left' ? 'left' : 'center';

  return (
    <div style={{
      position: 'absolute', left: cx - w / 2, width: w, top: cy,
      transform: `translateY(-50%) scale(${scale.toFixed(3)})`, transformOrigin: '50% 50%',
      textAlign: align as any, opacity: Math.min(fin, out), pointerEvents: 'none',
    }}>
      <TkFonts />
      {lines.map((ln, i) => (
        <div key={i} style={{lineHeight: boxed ? 1.38 : 1.22, marginTop: boxed && i > 0 ? -fs * 0.06 : 0}}>
          {[ln.vis, ln.rest].map((part, j) => part ? (
            <span key={j} style={{
              visibility: j ? 'hidden' : 'visible',
              fontFamily: fam('tiktok'), fontWeight: e.weight || 700, fontSize: fs,
              color, background: bg, wordBreak: 'break-word',
              padding: boxed && !j ? `${fs * 0.1}px ${fs * 0.26}px` : 0,   // 占位段不加内边距，行宽 = 终态
              borderRadius: boxed ? fs * 0.22 : 0,
              WebkitBoxDecorationBreak: 'clone', boxDecorationBreak: 'clone',
              WebkitTextStroke: st.stroke ? `${(fs * st.stroke).toFixed(1)}px ${e.stroke || '#000'}` : undefined,
              paintOrder: 'stroke fill',
              textShadow: st.shadow,
            } as React.CSSProperties}>{part}</span>
          ) : null)}
          {!ln.vis && !ln.rest ? <span>&nbsp;</span> : null}
        </div>
      ))}
    </div>
  );
};
