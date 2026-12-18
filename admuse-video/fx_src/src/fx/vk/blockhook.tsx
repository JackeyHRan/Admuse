// src/fx/vk/blockhook.tsx —— 色块钩子标题（顶部两行：色块横擦铺开 → 字逐个落下）
//
// 用途：开场钩子，把反常识结论压在画面顶部空白区（天空/墙面），不挡画中人、不撞字幕。
//   每行一块圆角色块：先从左横擦铺开，再逐字写出；第二行在第一行写完后接着出。
//   默认配色 = 赭红块白字 + 米白块赭红字，暖色画面通用；冷色画面改 bg1/bg2。
// 几何：@1080 设计基准 × useVScale；y = 两行整体中心。
// 硬约束：确定性纯函数（帧号→画面），无 CSS animation/随机。
import React from 'react';
import {staticFile, useCurrentFrame, useVideoConfig} from 'vk-fx';
import {useVScale} from './cardfonts';
import {clamp, fit} from './util';

const HEAVY = "'SourceHanSansHeavy', 'NotoSansSC', sans-serif";

const HookFonts = () => (
  <style>{`@font-face{font-family:'SourceHanSansHeavy';src:url('${staticFile('fonts/SourceHanSansSC-Heavy.otf')}');}`}</style>
);

export const Blockhook: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = useVScale();
  const dur = e.end - e.start;
  const per = 0.11 * fps;
  const texts = [String(e.l1 || ''), String(e.l2 || '')].filter(Boolean);
  const colors = [e.c1 || '#FFFFFF', e.c2 || '#C1582E'];
  const bgs = [e.bg1 || '#C1582E', e.bg2 || '#FBE8D3'];
  const size = e.size || 102;
  const out = clamp((dur - f) / 4);

  let at = Math.round(0.3 * fps);
  const rows = texts.map((t, i) => {
    const fs = fit(i ? (e.size2 || size) : size, t, 1000, 48);
    const row = {t, fs, at, color: colors[i], bg: bgs[i]};
    at += Array.from(t).length * per + Math.round(0.45 * fps);
    return row;
  });

  return (
    <div style={{position: 'absolute', left: 0, right: 0, top: (e.y ?? 375) * s,
      transform: 'translateY(-50%)', display: 'flex', flexDirection: 'column', alignItems: 'center',
      gap: 39 * s, pointerEvents: 'none', opacity: out}}>
      <HookFonts />
      {rows.map((r, i) => {
        const wipe = clamp((f - (r.at - 0.2 * fps)) / (0.26 * fps));
        const n = Math.max(0, Math.floor((f - r.at) / per) + 1);
        return (
          <div key={i} style={{position: 'relative', padding: `${27 * s}px ${45 * s}px`,
            fontFamily: HEAVY, fontSize: r.fs * s, lineHeight: 1, letterSpacing: '0.05em',
            color: r.color, whiteSpace: 'nowrap'}}>
            <div style={{position: 'absolute', left: 0, top: 0, bottom: 0, width: `${(wipe * 100).toFixed(2)}%`,
              background: r.bg, borderRadius: 15 * s, opacity: wipe > 0 ? 0.94 : 0}} />
            <span style={{position: 'relative'}}>
              {Array.from(r.t).map((ch, j) => (
                <span key={j} style={{opacity: j < n ? 1 : 0}}>{ch}</span>))}
            </span>
          </div>
        );
      })}
    </div>
  );
};
