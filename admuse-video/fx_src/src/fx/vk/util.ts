// src/fx/vk/util.ts —— JS 通道 runtime 00_core.js 的 TSX 移植（VK-CH1 单通道收敛）。
//
// **位级对位移植**：公式逐字照抄 00_core.js，禁「顺手换成其他等价式」——
// VK.spring 是解析解（欠阻尼衰减振荡），与数值积分 spring 输出**不同**；
// VK.interp 是 clamp 线性插值，与标准 interpolate 语义等价但为免边缘差异也原样保留。
// 数据层口径互引：行取值 itemText 与 videokit/fx/registry.py::_check_rows 同构字段组。
//
// 硬约束（htmlfx 契约，guards.determinism 口径）：一切动画 = 帧号 f 的纯函数；
// 禁 CSS animation/transition、rAF、Date.now、Math.random。随机一律 hash()。

export const clamp = (v: number, a = 0, b = 1): number => Math.min(b, Math.max(a, v));
export const lerp = (a: number, b: number, t: number): number => a + (b - a) * t;

/** 线性插值 + clamp（= 00_core.js VK.interp 逐字移植）。 */
export const interp = (x: number, xs: [number, number], ys: [number, number]): number => {
  const [x0, x1] = xs, [y0, y1] = ys;
  if (x1 === x0) return x <= x0 ? y0 : y1;
  return lerp(y0, y1, clamp((x - x0) / (x1 - x0)));
};

/** spring 的解析解（= 00_core.js VK.spring 逐字移植；非数值积分）。 */
export const vkSpring = (
  frames: number,
  {fps = 24, damping = 13, stiffness = 170, mass = 0.6} =
  {fps: 24, damping: 13, stiffness: 170, mass: 0.6},
): number => {
  const t = frames / fps;
  if (t <= 0) return 0;
  const w0 = Math.sqrt(stiffness / mass);
  const z = damping / (2 * Math.sqrt(stiffness * mass));
  if (z >= 1) return 1 - Math.exp(-w0 * t) * (1 + w0 * t);
  const wd = w0 * Math.sqrt(1 - z * z);
  return 1 - Math.exp(-z * w0 * t) * (Math.cos(wd * t) + ((z * w0) / wd) * Math.sin(wd * t));
};

/** 常用：入场弹（= VK.pop）。 */
export const pop = (f: number, stiffness = 260, fps = 24): number =>
  vkSpring(f, {fps, damping: 14, stiffness, mass: 0.55});

export const fadeOut = (f: number, dur: number, n = 10): number => clamp((dur - f) / n);
export const fadeIn = (f: number, n = 10): number => clamp(f / n);

/** 确定性伪随机（= VK.hash；替代 Math.random，同 seed 同结果跨机复现）。 */
export const hash = (x: number, y = 0): number => {
  const h = Math.sin(x * 12.9898 + y * 78.233) * 43758.5453;
  return h - Math.floor(h);
};

export const px = (n: number | string): string => `${n}px`;

/** 有效字数：全宽 1.0 / 半宽 0.56（= VK.effLen；与 timeline.subtitle 同口径）。 */
export const effLen = (s: string | null | undefined): number => {
  let n = 0;
  for (const c of s || '') n += /[\u2e80-\u9fff\uff00-\uffef]/.test(c) ? 1 : 0.56;
  return n;
};

/** 行/条目对象文本取值唯一口径（= VK.itemText）。
 *  与 videokit/fx/registry.py::_check_rows 同构字段组（{title}/{text}/{v}/{cn}/{label}/{k,v}）；
 *  两侧必须同步改 —— 数据层放行而渲染层取不到 = [object Object]（J061 v7 首渲实锤）。 */
export const itemText = (it: any): string => {
  if (it == null) return '';
  if (typeof it === 'string') return it;
  if (typeof it === 'number') return String(it);
  return it.title || it.text || it.v || it.cn || it.label ||
    (it.k ? `${it.k} ${it.v ?? ''}`.trim() : '');
};

/** 字号倒推：有效字数 × 字号 ≤ 可用宽（keypoint.js _fit，多组件共用）。 */
export const fit = (base: number, text: string | null | undefined, avail: number, min?: number): number =>
  Math.max(min || 30, Math.min(base, Math.floor(avail / Math.max(1, effLen(text || '') + 0.5))));
