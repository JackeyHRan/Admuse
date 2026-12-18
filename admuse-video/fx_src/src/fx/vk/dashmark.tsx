// src/fx/vk/dashmark.tsx —— 矢量标注（测评/穿搭片的「虚线勾形标注」语法 + S2「红色手绘椭圆圈选」）
//
// 出处：J231 无痕内衣拆解（对标 shot-030/031 白色虚线勾杯垫 W 软支撑），收编；
//      注册为公共 kind + 新增 ellipse 手绘形状（对标 S2 洗发皂拆解 shot-010
//       「红色手绘椭圆圈圈选成分栏，手绘描画式圈选后静止」）。
// 图形语法：一条路径直接画在视频画面上（SVG stroke-dasharray + mask 描画生长），
//   硬切入场 → 描画生长（帧号纯函数）→ 驻留 → 硬切/淡出离场；透明叠加不遮主体。
//   与 poolimg（实图贴片）的区别：dashmark 是**画出来的矢量标注**，不需要生成图。
// 数据：{shape, x, y, w, h, color, width, dash, draw, fade, label}
//   shape  W（双平滑谷软支撑轮廓，默认）| circle | ellipse（手绘椭圆，）| underline | box
//   x,y    标注中心点 px（默认 x=W*0.5, y=H*0.55）——几何全走数据，像素级对齐 = 改数据不改组件
//   w      标注宽 px（默认 420；W 高≈0.42w，circle 直径=w，box 高=0.75w，ellipse 高=h 或 w）
//   h      ellipse 高 px（默认 = w；仅 ellipse 用）
//   color  线色（默认 #FFFFFF；红圈装置传 #E53935）
//   width  线宽 px（默认 7）
//   dash   虚线段长 px（默认 26，间隔 0.62×段长；0=实线——ellipse 缺省即实线）
//   draw   描画生长帧数（默认 10；0=首帧即全形）
//   fade   尾部淡出帧数（默认 0=硬切）
//   label  可选文字标签（线右上角，如「W 软支撑」）
// 硬约束：确定性纯函数（帧号→画面），无 CSS animation（guards.determinism 口径）。
import React from 'react';
import {useCurrentFrame, useVideoConfig} from 'vk-fx';
import {clamp, hash} from './util';

/** 手绘椭圆路径：参数化采样 + sin hash 确定性摆动（半径 ±5% 双谐波），
 *  起点 ≈-70°（右上）±抖动，一笔画 381°（尾叠头 = 手绘圈选标志），整体 ±3° 微旋。
 *  采样 46 点折线（pathLength=100 归一化后 mask 描画生长 = strokeDashoffset 式画出）。 */
const handEllipse = (w: number, h: number, seed: number): string => {
  const jit = (i: number) => hash(seed * 1.37 + i * 7.13) - 0.5;   // -0.5..0.5
  const a1 = 0.03 + Math.abs(jit(0)) * 0.04;                       // 摆动幅 0.03..0.05
  const a2 = 0.02 + Math.abs(jit(1)) * 0.03;
  const p1 = jit(2) * 2.4, p2 = jit(3) * 2.4;
  const th0 = -1.22 + jit(4) * 0.35;
  const sweep = Math.PI * 2 * 1.058;                               // 381°
  const n = 46;
  const inset = 6;
  const pts: string[] = [];
  for (let i = 0; i <= n; i++) {
    const th = th0 + (sweep * i) / n;
    const wob = 1 + a1 * Math.sin(2 * th + p1) + a2 * Math.sin(3 * th + p2);
    const x = w / 2 + (w / 2 - inset) * wob * Math.cos(th);
    const y = h / 2 + (h / 2 - inset) * wob * Math.sin(th);
    pts.push(`${i ? 'L' : 'M'} ${x.toFixed(1)} ${y.toFixed(1)}`);
  }
  return pts.join(' ');
};

/** 形状 → SVG 路径 d（以标注盒左上角为原点，盒宽 w 高 h）。 */
const pathFor = (shape: string, w: number, h: number, seed: number): string => {
  if (shape === 'ellipse') return handEllipse(w, h, seed);
  if (shape === 'circle') {
    const r = w / 2;
    return `M ${r} 4 A ${r - 4} ${r - 4} 0 1 1 ${r - 0.01} 4`;
  }
  if (shape === 'underline') return `M 4 ${h - 10} L ${w - 4} ${h - 10}`;
  if (shape === 'box') return `M 6 6 L ${w - 6} 6 L ${w - 6} ${h - 6} L 6 ${h - 6} Z`;
  // 默认 W：顶-谷-峰-谷-顶 双平滑谷（对标杯垫软支撑轮廓）
  const top = 12, bot = h - 12;
  return `M 6 ${top} ` +
    `C ${w * 0.14} ${top}, ${w * 0.16} ${bot}, ${w * 0.25} ${bot} ` +
    `C ${w * 0.34} ${bot}, ${w * 0.36} ${top}, ${w * 0.50} ${top} ` +
    `C ${w * 0.64} ${top}, ${w * 0.66} ${bot}, ${w * 0.75} ${bot} ` +
    `C ${w * 0.84} ${bot}, ${w * 0.86} ${top}, ${w - 6} ${top}`;
};

export const Dashmark: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {width: W, height: H} = useVideoConfig();
  const dur = e.end - e.start;
  const shape = e.shape || 'W';
  const w = e.w || 420;
  const h = shape === 'ellipse' ? (typeof e.h === 'number' && e.h > 0 ? e.h : w)
    : shape === 'circle' ? w
    : shape === 'box' ? Math.round(w * 0.75)
    : shape === 'underline' ? 28
    : Math.round(w * 0.42);
  const cx = (e.x != null) ? e.x : Math.round(W * 0.5);
  const cy = (e.y != null) ? e.y : Math.round(H * 0.55);
  const color = e.color || '#FFFFFF';
  const sw = e.width || 7;
  // ellipse 缺省实线（手绘圈选 = 实笔触）；其余形状缺省虚线 26（J231 口径）
  const dash = (e.dash != null) ? e.dash : (shape === 'ellipse' ? 0 : 26);
  const drawN = (e.draw != null) ? e.draw : 10;
  const fadeN = e.fade || 0;
  const seed = (e.id || 'dm').split('').reduce((s, c) => s + c.charCodeAt(0), 0);

  const d = pathFor(shape, w, h, seed);
  // 描画进度（easeOutCubic，帧号纯函数）
  const prog = drawN > 0 ? 1 - Math.pow(1 - clamp(f / drawN), 3) : 1;
  const opacity = fadeN > 0 ? 1 - clamp((f - (dur - fadeN)) / fadeN) : 1;
  const mid = `dm-${e.id || 'x'}`;
  const rot = shape === 'ellipse' ? ((hash(seed + 91) - 0.5) * 6).toFixed(2) : '0';

  const label = e.label || '';
  return (
    <div style={{position: 'absolute', inset: 0, pointerEvents: 'none'}}>
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`}
        style={{position: 'absolute', inset: 0, opacity}}>
        <defs>
          {/* 坑（冒烟实锤）：maskUnits=userSpaceOnUse 的 mask 内容坐标在**引用元素的用户空间**
            （g 内 = 已变换空间）解释——mask 内容再带一遍同款 transform 会双重变换，白笔触移位把
            可见路径全遮没（整段不可见）。mask 内容 = 与可见路径同局部坐标、零 transform；
            region 留描边边距防边缘裁切。 */}
          <mask id={mid} maskUnits="userSpaceOnUse" x={-(sw + 8)} y={-(sw + 8)}
            width={W + 2 * (sw + 8)} height={H + 2 * (sw + 8)}>
            <path d={d}
              fill="none" stroke="#fff" strokeWidth={sw + 8} strokeLinecap="butt"
              pathLength={100} strokeDasharray={`${100 * prog} 100`} />
          </mask>
        </defs>
        <g transform={`translate(${cx - w / 2}, ${cy - h / 2}) rotate(${rot} ${w / 2} ${h / 2})`}>
          <path d={d} fill="none" stroke={color} strokeWidth={sw}
            strokeDasharray={dash > 0 ? `${dash} ${Math.round(dash * 0.62)}` : undefined}
            strokeLinecap="round" strokeLinejoin="round" mask={`url(#${mid})`} />
        </g>
      </svg>
      {label ? (
        <div style={{position: 'absolute', left: `${cx + w / 2 + 18}px`,
          top: `${cy - h / 2 - 12}px`, fontWeight: 800, fontSize: '40px', color,
          textShadow: '0 2px 12px rgba(0,0,0,0.45)'}}>{label}</div>
      ) : null}
    </div>
  );
};
