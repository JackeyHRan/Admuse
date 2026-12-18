// tkcta.tsx —— TikTok Shop 风格购物引导贴（「CLIQUE AQUI / PARA COMPRAR」橙色胶囊 + 弹跳指针）。
//
// 出处：海外带货片素材（橙胶囊白字+下方小三角，指向购物车/小黄车）。
// 默认放在下 1/3（y=1330）；arrow 指针方向 down/up/none，bounce 驻留上下弹跳。
import React from 'react';
import {useCurrentFrame, useVideoConfig} from 'vk-fx';
import {useVScale} from './cardfonts';
import {TkFonts, estW, fam} from './tkfonts';
import {clamp, vkSpring} from './util';

export const Tkcta: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = useVScale();
  const dur = e.end - e.start;
  const text = String(e.text || '').toLocaleUpperCase();
  const fs = Math.min(e.size || 84, Math.floor(860 / Math.max(1, estW(text, 'tiktok') + 1.2))) * s;
  const bg = e.color || '#FF6A00';
  const cx = (e.x != null ? e.x : 540) * s;
  const cy = (e.y != null ? e.y : 1330) * s;
  const arrow = e.arrow || 'down';
  const p = vkSpring(f, {fps, damping: 12, stiffness: 300, mass: 0.5});
  const bob = e.bounce === false ? 0 : Math.sin((f / fps) * Math.PI * 2 * 1.6) * 9 * s * clamp(p);
  const fadeN = e.fade != null ? e.fade : 0;
  const out = fadeN > 0 ? clamp((dur - f) / fadeN) : 1;
  const tri = 30 * s;
  const triEl = (dir: string) => (
    <svg width={tri * 1.4} height={tri} viewBox="0 0 28 20" style={{display: 'block', margin: '0 auto'}}>
      <path d={dir === 'down' ? 'M0 0 H28 L14 20 Z' : 'M0 20 H28 L14 0 Z'} fill={bg} />
    </svg>
  );

  return (
    <div style={{
      position: 'absolute', left: cx, top: cy,
      transform: `translate(-50%,-50%) translateY(${bob.toFixed(1)}px) scale(${(0.5 + 0.5 * p).toFixed(3)})`,
      opacity: Math.min(clamp(p * 2.5), out), pointerEvents: 'none', textAlign: 'center',
    }}>
      <TkFonts />
      {arrow === 'up' ? triEl('up') : null}
      <div style={{
        background: bg, borderRadius: fs * 0.42, padding: `${fs * 0.22}px ${fs * 0.6}px ${fs * (e.sub ? 0.16 : 0.22)}px`,
        boxShadow: '0 6px 18px rgba(0,0,0,.28)', whiteSpace: 'nowrap',
      }}>
        <div style={{fontFamily: fam('tiktok'), fontWeight: 850, fontSize: fs, color: '#FFFFFF', lineHeight: 1.08}}>{text}</div>
        {e.sub ? (
          <div style={{fontFamily: fam('tiktok'), fontWeight: 700, fontSize: Math.max(fs * 0.46, 34 * s), color: 'rgba(255,255,255,.95)', letterSpacing: fs * 0.02,
                       lineHeight: 1.2, marginTop: fs * 0.04}}>{e.sub}</div>
        ) : null}
      </div>
      {arrow === 'down' ? triEl('down') : null}
    </div>
  );
};
