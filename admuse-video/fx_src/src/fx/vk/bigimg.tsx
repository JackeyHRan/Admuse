// src/fx/vk/bigimg.tsx —— 3:4 静态大图插入（「图片滑入+侧边覆盖」语法）
//
// 出处：对标拆解 染发教程类样本 S05 + J209 首单需求（VK-CH1 自 bigimg.js 移植，逐式对位）。
// 图形语法：一张 3:4 竖版大图（默认宽 ≈57% 画面），从 side 侧滑入（或 spring 弹入）
//   → 静止驻留（无 Ken Burns，对标口径）→ 窗尾滑出（或随窗硬切）。
//   与 poolimg（小方图硬切贴片）的区别：bigimg=大竖图+动效入场/离场，占画面近半。
// 数据：{img, w, h, x, y, side, enter, exit, rot, shadow}
//   img    图路径或 vault 图引用（'img:图名'，compile 转 file:// URI）
//   w,h    显示宽高 px（默认 440 × w*4/3，即 3:4；图本身建议 ImageSpec size=1008x1344）
//   x,y    图中心点 px（默认按 side 贴边：左 0.30W / 右 0.70W，y=0.42H）
//   side   贴边侧 left|right（决定默认位与滑入方向）
//   enter  slide（8f easeOut 侧滑入）| pop（spring 弹入）| cut（首帧即在位）
//   exit   slide（6f 滑出）| cut（随窗硬切，无离场动画）
// 硬约束：确定性纯函数（帧号→画面），无 CSS animation（guards.determinism 口径）。
import React from 'react';
import {useCurrentFrame, useVideoConfig} from 'vk-fx';
import {clamp, interp} from './util';

export const Bigimg: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {width: W, height: H} = useVideoConfig();
  const dur = e.end - e.start;
  const side = e.side === 'right' ? 1 : -1;            // -1 = 左侧
  const w = e.w || 440;
  const h = e.h || Math.round(w * 4 / 3);              // 3:4 契约
  const cx = (e.x != null) ? e.x : Math.round(W * (side === 1 ? 0.70 : 0.30));
  const cy = (e.y != null) ? e.y : Math.round(H * 0.42);
  const enter = e.enter || 'slide';
  const exit = e.exit || 'slide';

  // 入场偏移/缩放（纯帧号函数）
  let off = 0, scale = 1;
  if (enter === 'slide') {
    const en = 1 - Math.pow(1 - clamp(f / 8), 3);      // easeOutCubic 8f
    off = (1 - en) * (w + 60) * side;
  } else if (enter === 'pop') {
    // util.interp 只收两点式：写成三点会把 1.06 冲顶值当终值（overshoot 不回落，图永久放大 6%、右缘出血 9px，截断 guard 检出）
    scale = f <= 4 ? interp(f, [0, 4], [0.4, 1.06]) : interp(f, [4, 7], [1.06, 1.0]);   // 弹入 7f（polaroid 同款）
  }
  // 离场（窗尾 6f 滑出；cut=无）
  if (exit === 'slide' && dur > 8) {
    const t = clamp((f - (dur - 6)) / 6);
    if (t > 0) off += t * (w + 60) * side;
  }

  return (
    <div style={{position: 'absolute', inset: 0, pointerEvents: 'none', overflow: 'hidden'}}>
      <img alt='' src={e.img || ''}
        style={{
          position: 'absolute', display: 'block', objectFit: 'cover',
          borderRadius: '10px', border: '3px solid rgba(255,255,255,0.95)',
          boxShadow: e.shadow === false ? 'none' : '0 12px 34px rgba(0,0,0,0.5)',
          left: `${Math.round(cx - w / 2 + off)}px`,
          top: `${Math.round(cy - h / 2)}px`,
          width: `${w}px`, height: `${h}px`,
          transform: `scale(${scale.toFixed(4)}) rotate(${e.rot || 0}deg)`,
        }} />
    </div>
  );
};
