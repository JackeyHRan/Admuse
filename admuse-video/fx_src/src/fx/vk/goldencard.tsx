// src/fx/vk/goldencard.tsx —— 结尾金句大字卡（黑幕压暗 + 白/黄两色金句，spring 弹入）
//
// 出处：keypoint.js::goldencard（VK-CH1 P2 字节移植，逐式对位，行为零变化）。
// 图形语法：全屏黑 scrim（透明度随 spring 起到 0.72 封顶）+ 居中纵排金句行
//   （整组 scale 0.55→1 弹入），窗尾 4 帧速隐。字号按最长行有效字数倒推，封顶 [40,62]。
// 数据：{lines:[{text,c}]，c=yellow|white（默认白）}
// 硬约束：确定性纯函数（帧号→画面），无 CSS animation（guards.determinism 口径）。
import React from 'react';
import {useCurrentFrame, useVideoConfig} from 'vk-fx';
import {effLen, fadeOut, px, vkSpring} from './util';

export const Goldencard: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const dur = e.end - e.start;
  const W = 768;
  const lines = e.lines || [];
  const maxEff = Math.max(1, ...lines.map((it: any) => effLen(it && it.text)));
  const fs = Math.max(40, Math.min(62, Math.floor((W * 0.86) / maxEff) - 6));
  const p = vkSpring(f, {fps, damping: 14, stiffness: 140, mass: 0.55});
  const out = fadeOut(f, dur, 4);

  return (
    <>
      <div style={{
        position: 'absolute', inset: 0, background: '#000',
        opacity: String(0.72 * p * out),
      }} />
      <div style={{
        position: 'absolute', inset: 0, display: 'flex', flexDirection: 'column',
        alignItems: 'center', justifyContent: 'center', padding: '0 40px',
        opacity: String(out),
        transform: `scale(${(0.55 + 0.45 * p).toFixed(4)})`,
      }}>
        {lines.map((it: any, i: number) => (
          <div key={i} style={{
            fontSize: px(fs), lineHeight: '1.5', whiteSpace: 'nowrap', fontWeight: 900,
            color: it && it.c === 'yellow' ? '#FFD24D' : '#FFFFFF',
            WebkitTextStroke: '1.4px rgba(0,0,0,0.8)', paintOrder: 'stroke fill',
            letterSpacing: px(Math.round(fs * 0.04)),
          }}>{(it && it.text) || ''}</div>
        ))}
      </div>
    </>
  );
};
