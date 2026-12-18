// src/fx/vk/barwipe.tsx —— 色块开幕标题（剪映「双色块对冲+文字揭示」语法）
//
// 出处：扩库。对标短视频标准开场/章节卡：上下（或左右）两条色块从画面外对冲进场，
//   夹住标题文字揭示 → 停留 → 色块分离退场。比 chapter（全屏章卡，遮挡画面）轻，
//   比 headline（黑底黄字条，静态）动感强 —— 用在开场 0-2s 与段落切换处。
// 形态：两条色带（默认品牌红/墨黑）+ 中间文字层（clip 揭示，逐字不拆）。
// 数据：{text, sub, c1, c2, textColor, top, dir, hold, h}
// 硬约束：确定性纯函数（帧号→画面），无 CSS animation/随机。
import React from 'react';
import {useCurrentFrame} from 'vk-fx';
import {CardFonts, SANS, useVScale} from './cardfonts';
import {clamp} from './util';

/** easeOutCubic / easeInCubic（确定性缓动）。 */
const outCubic = (t: number) => 1 - Math.pow(1 - clamp(t), 3);
const inCubic = (t: number) => Math.pow(clamp(t), 3);

export const Barwipe: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const s = useVScale();
  const dur = e.end - e.start;
  const text: string = e.text || '';
  const sub: string = e.sub || '';
  const c1 = e.c1 || '#E4272B';
  const c2 = e.c2 || '#14161C';
  const textColor = e.textColor || '#FFFFFF';
  const top = e.top != null ? e.top : 760;
  const barH = e.h != null ? e.h : 132;
  const horizontal = e.dir !== 'vertical';          // 默认左右对冲
  const enterN = 10;
  const exitN = 10;
  const holdEnd = Math.max(enterN + 1, dur - exitN);

  const inP = outCubic(f / enterN);
  const outP = f >= holdEnd ? inCubic((f - holdEnd) / Math.max(1, exitN)) : 0;
  // 色块位移：进场从两侧滑入，出场再滑出（百分比）
  const off1 = (-110 * (1 - inP)) + (-110 * outP);
  const off2 = (110 * (1 - inP)) + (110 * outP);
  // 文字揭示：色块落位后按 clip 宽度展开
  const reveal = outCubic((f - 6) / 12) * (1 - clamp((f - holdEnd) / Math.max(1, exitN)));
  const n = Math.max(1, Array.from(text).length);
  const fs = Math.max(44, Math.min(e.size || 84, Math.floor((1080 * 0.78) / n)));

  const bar = (c: string, off: number, extra: React.CSSProperties): React.CSSProperties => ({
    position: 'absolute', background: c,
    transform: horizontal ? `translateX(${off}%)` : `translateY(${off}%)`,
    ...extra,
  });

  return (
    <div style={{
      position: 'absolute', left: 0, right: 0, top: `${top * s}px`,
      height: `${barH * s}px`, pointerEvents: 'none', overflow: 'hidden',
    }}>
      <CardFonts />
      {/* 上/左 色块 */}
      <div style={bar(c1, off1, horizontal
        ? {left: 0, top: 0, width: '100%', height: `${barH * 0.5 * s}px`}
        : {left: 0, top: 0, width: '50%', height: '100%'})} />
      {/* 下/右 色块 */}
      <div style={bar(c2, off2, horizontal
        ? {left: 0, top: `${barH * 0.5 * s}px`, width: '100%', height: `${barH * 0.5 * s}px`}
        : {right: 0, top: 0, width: '50%', height: '100%'})} />
      {/* 文字层（clip 揭示） */}
      <div style={{
        position: 'absolute', inset: 0,
        display: 'flex', flexDirection: 'column',
        alignItems: 'center', justifyContent: 'center',
        clipPath: `inset(0 ${((1 - reveal) * 100).toFixed(1)}% 0 0)`,
      }}>
        <div style={{
          fontFamily: SANS, fontWeight: 900, fontSize: `${fs * s}px`,
          color: textColor, whiteSpace: 'nowrap', lineHeight: 1.1,
          letterSpacing: `${Math.round(fs * 0.05 * s)}px`,
          textShadow: `0 ${2 * s}px ${8 * s}px rgba(0,0,0,0.45)`,
        }}>{text}</div>
        {sub ? (
          <div style={{
            fontFamily: SANS, fontWeight: 700, fontSize: `${Math.round(fs * 0.34) * s}px`,
            color: textColor, opacity: 0.85, whiteSpace: 'nowrap',
            letterSpacing: `${Math.round(fs * 0.12 * s)}px`, marginTop: `${4 * s}px`,
          }}>{sub}</div>
        ) : null}
      </div>
    </div>
  );
};
