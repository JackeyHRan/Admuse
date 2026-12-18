// tkcart.tsx —— 收尾「全部加购」：商品图沿抛物线依次飞进购物车堆叠、车身随落入弹一下，随后 CTA 胶囊弹出。
//
// 出处：海外 demo「5 TikTok Shop finds」榜单片片尾；用于盘点/合集/套装收尾。
// imgs = 商品图列表（相对路径或 prop:图名；白底图按圆形羽化 + multiply 融进浅色底，深色视频底请给透明 PNG）。
import React from 'react';
import {useCurrentFrame, useVideoConfig} from 'vk-fx';
import {useVScale} from './cardfonts';
import {TkFonts, fam} from './tkfonts';
import {clamp} from './util';

const eo = (x: number) => 1 - Math.pow(1 - clamp(x), 3);
const back = (x: number) => { x = clamp(x); const c = 1.9; return 1 + (c + 1) * Math.pow(x - 1, 3) + c * Math.pow(x - 1, 2); };
const MASK = 'radial-gradient(closest-side,#000 62%,transparent 100%)';

export const Tkcart: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = useVScale();
  const k = f / fps;
  const imgs: string[] = Array.isArray(e.imgs) ? e.imgs : [];
  const ink = e.ink || '#141414';
  const cx = 540 * s, cy = (e.cart_y != null ? e.cart_y : 1060) * s;
  const cartW = 400 * s;
  const step = e.stagger != null ? e.stagger : 0.18;
  const fly = 0.6;
  const land = (i: number) => 0.35 + i * step + fly;
  const bump = Math.max(0, ...imgs.map((_, i) => { const d = k - land(i); return d > 0 && d < 0.25 ? Math.sin((d / 0.25) * Math.PI) : 0; }));
  const ctaAt = land(Math.max(0, imgs.length - 1)) + 0.2;
  const ck = (k - ctaAt) / 0.4;
  const blend = e.blend === false ? undefined : 'multiply';
  const starts: [number, number][] = [[-80, 700], [780, 700], [-80, 1250], [780, 1250], [350, 560], [-80, 980], [780, 980]];
  return (
    <div style={{position: 'absolute', inset: 0, pointerEvents: 'none'}}>
      <TkFonts />
      {e.title ? (
        <div style={{position: 'absolute', left: 0, right: 0, top: (e.title_top != null ? e.title_top : 250) * s,
                     textAlign: 'center', fontFamily: fam('anton'), fontSize: (e.title_size || 190) * s, lineHeight: 0.92,
                     color: ink, opacity: clamp(k / 0.25), whiteSpace: 'pre-line',
                     transform: `scale(${(1.6 - 0.6 * eo(k / 0.35)).toFixed(3)})`}}>
          {String(e.title).split(/(【[^】]*】)/).map((p, i) => p.startsWith('【')
            ? <span key={i} style={{color: e.color || '#FE2C55'}}>{p.slice(1, -1)}</span> : <span key={i}>{p}</span>)}
        </div>
      ) : null}
      <svg viewBox="0 0 100 100" style={{position: 'absolute', left: cx - cartW / 2, top: cy - cartW / 2, width: cartW, height: cartW,
           transform: `scale(${(eo(k / 0.4) * (1 + 0.12 * bump)).toFixed(3)})`}}>
        <path d="M8 18h14l10 46h48l10-34H28" fill="none" stroke={ink} strokeWidth={7} strokeLinecap="round" strokeLinejoin="round" />
        <circle cx={38} cy={80} r={7} fill={ink} /><circle cx={74} cy={80} r={7} fill={ink} />
      </svg>
      {imgs.map((src, i) => {
        const p = (k - 0.35 - i * step) / fly;
        const q = eo(p);
        const [sx, sy] = starts[i % starts.length];
        const tx = 300 + (i - (imgs.length - 1) / 2) * 48 + 96, ty = cy / s - 260 - (i % 2) * 45;
        const sz = (e.img_size || 300) * s;
        return (
          <img key={i} src={src} style={{
            position: 'absolute', width: sz, height: sz, objectFit: 'contain', mixBlendMode: blend as any,
            WebkitMaskImage: e.blend === false ? undefined : MASK, maskImage: e.blend === false ? undefined : MASK,
            left: (sx + (tx - sx) * q) * s, top: (sy + (ty - sy) * q - Math.sin(q * Math.PI) * 220) * s,
            opacity: p < 0 ? 0 : 1,
            transform: `scale(${(1 - 0.3 * q).toFixed(3)}) rotate(${(q * 18 * (i % 2 ? 1 : -1)).toFixed(1)}deg)`,
          } as React.CSSProperties} />
        );
      })}
      {e.text ? (
        <div style={{position: 'absolute', left: cx, top: (e.cta_y != null ? e.cta_y : 1500) * s, opacity: clamp(ck * 3),
                     transform: `translate(-50%,-50%) scale(${(ck < 0 ? 0 : back(ck) * (1 + 0.03 * Math.sin(k * 7))).toFixed(3)})`,
                     background: e.color || '#FE2C55', color: '#fff', fontFamily: fam('tiktok'), fontWeight: 800,
                     fontSize: 76 * s, padding: `${30 * s}px ${70 * s}px`, borderRadius: 70 * s, whiteSpace: 'nowrap',
                     boxShadow: '0 14px 34px rgba(254,44,85,.4)'}}>{e.text}</div>
      ) : null}
      {e.sub ? (
        <div style={{position: 'absolute', left: 0, right: 0, top: (e.cta_y != null ? e.cta_y + 160 : 1660) * s, textAlign: 'center',
                     fontFamily: fam('tiktok'), fontWeight: 600, fontSize: 36 * s, color: e.sub_color || '#666',
                     letterSpacing: 2 * s, opacity: eo((k - ctaAt - 0.5) / 0.5)}}>{e.sub}</div>
      ) : null}
    </div>
  );
};
