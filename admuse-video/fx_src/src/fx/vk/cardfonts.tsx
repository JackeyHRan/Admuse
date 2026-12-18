// cardfonts.tsx —— vk 卡片族共享字体声明与出入淡（ephook/epbanner/epaside/epnext 四卡共用）。
// 包内字体由引擎注入（查询 vk lookup font，引用约定见 vk doc fonts）：
// serif=SourceHanSerifSC-Bold（hook/下集卡大字），
// sans=NotoSansSC-Bold（banner/aside）。
// @font-face 随卡挂载（Sequence 窗内才上 DOM）——晚加载由渲染器兜底：
// chrome.shoot_bytes 每帧截图前有字体门（unloaded face 显式 load() 并等完），
// 窗首帧文字不会透明晚弹（vk-hook 卡 1.2s 晚弹实锤后的框架修复）。
import React from 'react';
import {interpolate, staticFile, useVideoConfig} from 'vk-fx';

export const SERIF = "'SourceHanSerifSC', serif";
export const SANS = "'NotoSansSC', sans-serif";

export const CardFonts = () => (
  <style>{`
    @font-face { font-family: 'SourceHanSerifSC'; src: url('${staticFile('fonts/SourceHanSerifSC-Bold.otf')}'); }
    @font-face { font-family: 'NotoSansSC'; src: url('${staticFile('fonts/NotoSansSC-Bold.otf')}'); }
  `}</style>
);

export function fade(f: number, len: number, fin = 5, fout = 6): number {
  return interpolate(f, [0, fin, Math.max(fin + 1, len - fout), len - 1], [0, 1, 1, 0],
    {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
}

/** 设计基准画布宽（四卡几何值全部按 1080×1920 原片实测标定）。 */
export const DESIGN_W = 1080;

/**
 * 分辨率缩放 = 画布宽 / 1080（9:16 竖屏基准：540×960 / 768×1344 / 1080×1920 等比同 s）。
 * 花字卡「不同分辨率不居中/被裁」的根治（vk-2354-4284）：四卡几何原本
 * 硬编码 width:1080 + 固定 px，画布≠1080 时文本盒不居中且字号不成比例——768 右裁、
 * 更宽画布左偏。四卡全部几何 ×s：1080 时 s=1 与原标定位级一致；任意宽度等比缩放，
 * 每行可容字数恒定（= 1080 设计值），中心线恒在画布中线。新写卡族组件一律走此 hook。
 */
export const useVScale = (): number => useVideoConfig().width / DESIGN_W;
