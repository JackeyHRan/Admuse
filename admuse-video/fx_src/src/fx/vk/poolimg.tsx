// src/fx/vk/poolimg.tsx —— 右侧方图池贴片（『从夯到拉』锐评系列的梗图/产品图语法）
//
// 出处：J067/系列模板规格.md §4 + J068 ep02.json images 事件收编（VK-CH1 自 poolimg.js 移植，逐式对位）。
// 图形语法：一张近似方形的图放进主区（右中或水平居中，宽 ≈ 主区 40-45%），
//   **硬切入场、静止停留、硬切离场** —— 无淡入、无 Ken Burns、无缩放位移（对标口径）。
//   与 bigimg（大竖图动效入场/离场）的区别：poolimg=小方图硬切贴片。
// 数据：{img(文件路径，compile 转 file:// URI), w, x, y}
//   w    图宽 px（默认 320 ≈ 主区 40%）
//   x,y  图中心点 px（默认主区右中：x=W*0.655, y=H*0.46）
// 硬约束：确定性纯函数（帧号→画面），无 CSS animation（guards.determinism 口径）。
//   JS 的 build 里 display:'none' 只是为避免 src 置上前闪空框；draw 首帧即置 src+block，
//   对渲染帧而言等价于恒 display:block，这里直接以 block 渲染。
import React from 'react';
import {useVideoConfig} from 'vk-fx';
import {px} from './util';

export const Poolimg: React.FC<{e: any}> = ({e}) => {
  const {width: W, height: H} = useVideoConfig();
  const w = e.w || 320;
  const x = (e.x != null) ? e.x : Math.round(W * 0.655);
  const y = (e.y != null) ? e.y : Math.round(H * 0.46);
  return (
    <img alt='' src={e.img || ''}
      style={{
        position: 'absolute', objectFit: 'cover', display: 'block',
        left: px(Math.round(x - w / 2)),
        top: px(Math.round(y - w / 2)),
        width: px(w), height: px(w),
      }} />
  );
};
