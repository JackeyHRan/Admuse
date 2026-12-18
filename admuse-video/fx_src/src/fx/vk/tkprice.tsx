// tkprice.tsx —— 电商价格块：原价划线 → 现价砸入 → 折扣圆贴旋入 → 星级逐颗点亮 → 销量滚数。
//
// 出处：海外 demo「5 TikTok Shop finds under $25」榜单片 的单品价格区；
//       同类见各电商平台好物盘点片。各元素可选：缺 old 不划线、缺 off 不贴、缺 rating 不出星。
// 时序（秒，相对事件起点）：old 0.0 / 划线 0.35 / now 0.75 / off 1.15 / 星 1.5 / 销量 1.5-2.9；speed 整体缩放。
import React from 'react';
import {useCurrentFrame, useVideoConfig} from 'vk-fx';
import {useVScale} from './cardfonts';
import {TkFonts, fam} from './tkfonts';
import {clamp} from './util';

const eo = (x: number) => 1 - Math.pow(1 - clamp(x), 3);
const back = (x: number) => { x = clamp(x); const c = 1.9; return 1 + (c + 1) * Math.pow(x - 1, 3) + c * Math.pow(x - 1, 2); };
export const fmtCount = (n: number): string =>
  n >= 1e6 ? (n / 1e6).toFixed(1) + 'M' : n >= 1000 ? (n / 1000).toFixed(1) + 'K' : String(Math.round(n));

export const Tkprice: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = useVScale();
  const k = (f / fps) * (e.speed || 1);
  const dark = e.theme === 'dark';
  const ink = dark ? '#FFFFFF' : '#141414';
  const accent = e.color || '#FE2C55';
  const fs = (e.size || 170) * s;
  const x = (e.x != null ? e.x : 72) * s;
  const top = (e.top != null ? e.top : 1460) * s;
  const nk = (k - 0.75) / 0.3;
  const ok = (k - 1.15) / 0.35;
  const shadow = dark ? '0 4px 14px rgba(0,0,0,.55)' : undefined;
  return (
    <div style={{position: 'absolute', left: x, top, pointerEvents: 'none', fontFamily: fam('tiktok'), color: ink}}>
      <TkFonts />
      <div style={{display: 'flex', alignItems: 'flex-end', gap: fs * 0.16}}>
        <div style={{fontFamily: fam('anton'), fontSize: fs, lineHeight: 0.95, color: accent, textShadow: shadow,
                     opacity: clamp(nk * 4), transformOrigin: '0 100%',
                     transform: `scale(${(nk < 0 ? 0 : 2.4 - 1.4 * eo(nk)).toFixed(3)})`}}>{e.now}</div>
        {e.old ? (
          <div style={{position: 'relative', fontWeight: 600, fontSize: fs * 0.32, color: dark ? 'rgba(255,255,255,.75)' : '#8a8a8a',
                       marginBottom: fs * 0.1, opacity: clamp(k / 0.2), textShadow: shadow}}>
            {e.old}
            <div style={{position: 'absolute', left: -fs * 0.03, top: '52%', height: fs * 0.036, borderRadius: fs * 0.02,
                         background: accent, width: `${(clamp((k - 0.35) / 0.3) * 112).toFixed(1)}%`}} />
          </div>
        ) : null}
      </div>
      {e.rating != null || e.sold != null ? (
        <div style={{display: 'flex', gap: fs * 0.18, alignItems: 'center', marginTop: fs * 0.14,
                     fontWeight: 700, fontSize: fs * 0.24, opacity: eo((k - 1.4) / 0.3), textShadow: shadow}}>
          {e.rating != null ? (
            <>
              <div style={{letterSpacing: fs * 0.01}}>{[0, 1, 2, 3, 4].map((i) => (
                <span key={i} style={{color: k > 1.5 + i * 0.12 && i < Math.round(e.rating) ? '#FFB800'
                                      : (dark ? 'rgba(255,255,255,.35)' : '#d8d2c8')}}>★</span>))}</div>
              <div>{Number(e.rating).toFixed(1)}</div>
            </>
          ) : null}
          {e.sold != null ? (
            <div style={{padding: `${fs * 0.05}px ${fs * 0.13}px`, borderRadius: fs * 0.2,
                         background: dark ? 'rgba(0,0,0,.45)' : '#fff', border: `${3 * s}px solid ${ink}`}}>
              🔥 {fmtCount(e.sold * eo((k - 1.5) / 1.4))} {e.sold_label || 'sold'}
            </div>
          ) : null}
        </div>
      ) : null}
      {e.off ? (
        <div style={{position: 'absolute', left: (e.off_x != null ? e.off_x : 720) * s - x, top: -fs * 0.05,
                     width: fs * 1.18, height: fs * 1.18, borderRadius: '50%', background: e.off_color || '#FFE600',
                     display: 'flex', alignItems: 'center', justifyContent: 'center', color: '#141414',
                     fontFamily: fam('anton'), fontSize: fs * 0.36, boxShadow: `0 ${fs * 0.06}px 0 #141414`,
                     transform: `rotate(${(12 - clamp(ok) * 24).toFixed(1)}deg) scale(${(ok < 0 ? 0 : back(ok)).toFixed(3)})`}}>
          {e.off}
        </div>
      ) : null}
    </div>
  );
};
