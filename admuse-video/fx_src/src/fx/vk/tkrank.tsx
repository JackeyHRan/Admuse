// tkrank.tsx —— 榜单序号：超大空心描边「#N」甩入 + 品类胶囊 + 可选分段进度条（第 N/总数 段）。
//
// 出处：海外 demo「5 TikTok Shop finds」榜单片；同类 = Top 5 / 好物盘点 / 排行榜。
// of=总条数时在顶部画 of 段进度条：前 n-1 段满、第 n 段随事件时长走满（倒数排序时 order='desc'）。
import React from 'react';
import {useCurrentFrame, useVideoConfig} from 'vk-fx';
import {useVScale} from './cardfonts';
import {TkFonts, fam} from './tkfonts';
import {clamp} from './util';

const eo = (x: number) => 1 - Math.pow(1 - clamp(x), 3);

export const Tkrank: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = useVScale();
  const dur = Math.max(1, e.end - e.start);
  const k = f / fps;
  const ink = e.color || '#141414';
  const fs = (e.size || 330) * s;
  const n = Number(e.n);
  const of = e.of ? Number(e.of) : 0;
  const idx = e.order === 'desc' ? of - n : n - 1;          // 第几段（0 起）
  return (
    <div style={{position: 'absolute', inset: 0, pointerEvents: 'none'}}>
      <TkFonts />
      {of > 0 ? (
        <div style={{position: 'absolute', left: 60 * s, right: 60 * s, top: (e.bar_top != null ? e.bar_top : 70) * s,
                     display: 'flex', gap: 12 * s}}>
          {Array.from({length: of}).map((_, i) => (
            <div key={i} style={{flex: 1, height: 10 * s, borderRadius: 5 * s, overflow: 'hidden',
                                 background: e.bar_bg || 'rgba(20,20,20,.15)'}}>
              <div style={{height: '100%', background: ink,
                           width: `${i < idx ? 100 : i > idx ? 0 : (clamp(f / dur) * 100).toFixed(1)}%`}} />
            </div>
          ))}
        </div>
      ) : null}
      <div style={{position: 'absolute', left: (e.x != null ? e.x : 60) * s, top: (e.top != null ? e.top : 150) * s,
                   transform: `translateX(${((1 - eo((k - 0.05) / 0.35)) * -520 * s).toFixed(1)}px)`,
                   fontFamily: fam('anton'), fontSize: fs, lineHeight: 0.9, letterSpacing: -fs * 0.012,
                   color: 'transparent', WebkitTextStroke: `${(fs * 0.018).toFixed(1)}px ${ink}`} as React.CSSProperties}>
        <span style={{color: ink, WebkitTextStroke: 0} as React.CSSProperties}>#</span>{n}
      </div>
      {e.cat ? (
        <div style={{position: 'absolute', left: ((e.x != null ? e.x : 60) + 12) * s,
                     top: (e.top != null ? e.top : 150) * s + fs * 1.06, opacity: eo((k - 0.3) / 0.3),
                     padding: `${12 * s}px ${26 * s}px`, borderRadius: 40 * s, background: ink,
                     color: e.cat_color || '#FFFFFF', fontFamily: fam('tiktok'), fontWeight: 700, fontSize: 34 * s,
                     letterSpacing: 1 * s, whiteSpace: 'nowrap'}}>{e.cat}</div>
      ) : null}
    </div>
  );
};
