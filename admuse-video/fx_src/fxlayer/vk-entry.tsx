// vk-entry.tsx —— videokit scene.html 的 bundle 入口（esbuild --bundle 打 IIFE）。
// 时序（scene 装配）：window.VK_TL / VKFX_STATIC / VKFX_NO_VIDEO 先内联 → 本 bundle 执行 boot。
import React from 'react';
import {bootVK} from './boot';
import {ClassicFX} from './classic';
import {VKStage} from '../src/fx/vk/VKStage';
// 工单级自定义特效入口（esbuild --alias:vk-job-fx → work/vk_jobfx_entry.tsx，
// videokit 每次构建生成；无工单级件 = 空映射，bundle 形状恒定）。
import {JOB_FX} from 'vk-job-fx';

const tl = (window as any).VK_TL;
(window as any).VKFX_TL = tl;   // 原版组件（DocCard 等）段跟数据源
window.__vkfxPending = 0;
// 双引擎派发（VK-CH1 单通道收敛）：
//   engine==='vk' → VKStage（JS 通道语义舞台，20_stage.js 移植；src/fx/vk/ 组件族）
//   缺省          → ClassicFX（J048/J061 原版组件舞台，FULL 压暗/HUD/尾淡组合级语义）
// 工单级件（JOB_FX）两引擎都合并进组件表（stage_engine 已把工单级 kind 判为 vk 兼容）。
const jobFull: string[] = (tl && tl.jobFull) || [];
bootVK((_t, _frame) => (tl && tl.engine === 'vk'
  ? <VKStage tl={tl} jobFx={JOB_FX} />
  : <ClassicFX tl={tl} jobFx={JOB_FX} jobFull={jobFull} />), tl);
