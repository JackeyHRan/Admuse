// tkbadge.tsx —— 毛玻璃信息角标（大 emoji/国旗 + 两行标题）：市场/语种标签、品类标签、章节角标。
//
// 出处：海外 demo 合集每条样片左上的「🇺🇸 United States · English / Skincare · TikTok Shop UGC」角标。
// 动效：从左滑入 + 淡入，hold 秒后（缺省 = 驻留到事件结束）淡出；theme dark（默认，压视频）| light。
import React from 'react';
import {useCurrentFrame, useVideoConfig} from 'vk-fx';
import {useVScale} from './cardfonts';
import {TkFonts, fam} from './tkfonts';
import {clamp} from './util';

const eo = (x: number) => 1 - Math.pow(1 - clamp(x), 3);

export const Tkbadge: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = useVScale();
  const dur = e.end - e.start;
  const hold = e.hold != null ? Math.round(e.hold * fps) : dur;
  const inP = eo(f / Math.round(0.45 * fps));
  const outP = clamp((Math.min(hold, dur) - f) / Math.round(0.3 * fps));
  const light = e.theme === 'light';
  const fs = (e.size || 40) * s;
  return (
    <div style={{
      position: 'absolute', left: (e.x != null ? e.x : 36) * s, top: (e.top != null ? e.top : 110) * s,
      transform: `translateX(${((1 - inP) * -60 * s).toFixed(1)}px)`, opacity: Math.min(inP, outP),
      display: 'flex', alignItems: 'center', gap: fs * 0.45, pointerEvents: 'none',
      padding: `${fs * 0.42}px ${fs * 0.75}px ${fs * 0.42}px ${fs * 0.55}px`, borderRadius: fs * 0.65,
      background: light ? 'rgba(255,255,255,.86)' : 'rgba(10,10,16,.70)',
      border: `${2 * s}px solid ${light ? 'rgba(0,0,0,.08)' : 'rgba(255,255,255,.18)'}`,
      color: light ? '#141414' : '#fff', fontFamily: fam('tiktok'),
      boxShadow: '0 8px 24px rgba(0,0,0,.22)',
    }}>
      <TkFonts />
      {e.icon ? <div style={{fontSize: fs * 1.55, lineHeight: 1}}>{e.icon}</div> : null}
      <div>
        <div style={{fontWeight: 800, fontSize: fs, lineHeight: 1.15, whiteSpace: 'nowrap'}}>{e.title}</div>
        {e.sub ? <div style={{fontWeight: 500, fontSize: fs * 0.68, opacity: 0.82, marginTop: fs * 0.06,
                              whiteSpace: 'nowrap'}}>{e.sub}</div> : null}
      </div>
    </div>
  );
};
