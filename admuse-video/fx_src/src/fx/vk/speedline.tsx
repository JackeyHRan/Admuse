// src/fx/vk/speedline.tsx —— 漫画放射速度线（抖音「震惊/冲击」转场语法）
//
// 出处：扩库。对标剪映「集中线/速度线」预设：画面边缘向中心收束的放射线束，
//   入场瞬间最密最长 → 快速回缩淡出，给「震惊/重点/冲击」瞬间加压。
// 与 glitchflash（故障闪白，数字感）/ ringpulse（同心环，柔和扩散）的区别：
//   speedline = **漫画感爆发**，情绪最冲，配合 stampword/varietyword 砸字同帧用效果最好。
// 形态：N 条自边缘指向中心的锥形线（SVG polygon），角度确定性 hash 抖动，中心留空窗。
// 数据：{count, color, hole, len, seed, fade, blend}
// 硬约束：确定性纯函数（帧号→画面），无 CSS animation/随机（hash 伪随机）。
import React from 'react';
import {useCurrentFrame, useVideoConfig} from 'vk-fx';
import {clamp, hash} from './util';

export const Speedline: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {width: W, height: H} = useVideoConfig();
  const dur = e.end - e.start;
  const count = Math.max(8, Math.min(160, e.count != null ? e.count : 64));
  const color = e.color || '#FFFFFF';
  const seed = e.seed != null ? e.seed : 7;
  const fadeN = e.fade != null ? e.fade : 8;
  // 入场 3 帧内冲到最强 → 其后线长回缩（eased）
  const grow = clamp(f / 3);
  const shrink = 1 - clamp((f - 3) / Math.max(1, dur - 3)) * 0.55;
  const strength = grow * shrink;
  const holeR = (e.hole != null ? e.hole : 0.30) * Math.min(W, H);   // 中心空窗半径
  const reach = (e.len != null ? e.len : 1.0);
  const out = fadeN > 0 ? clamp((dur - f) / fadeN) : 1;
  const cx = W / 2, cy = H / 2;
  const R = Math.hypot(W, H) * 0.62;

  const polys: React.ReactNode[] = [];
  for (let i = 0; i < count; i++) {
    const jitter = (hash(seed + i * 3.1) - 0.5) * (Math.PI * 2 / count) * 1.4;
    const th = (Math.PI * 2 * i) / count + jitter;
    // 每条线独立的长度/粗细（确定性 hash）
    const lenK = (0.55 + hash(seed + i * 7.7) * 0.45) * reach;
    const wK = 0.004 + hash(seed + i * 11.3) * 0.016;
    const r0 = holeR * (0.92 + hash(seed + i * 5.5) * 0.35);
    const r1 = r0 + (R - r0) * lenK * strength;
    if (r1 <= r0) continue;
    const dth = wK;
    const p1 = [cx + r0 * Math.cos(th - dth * 0.5), cy + r0 * Math.sin(th - dth * 0.5)];
    const p2 = [cx + r0 * Math.cos(th + dth * 0.5), cy + r0 * Math.sin(th + dth * 0.5)];
    // 外端加宽（锥形：近中心细、边缘粗，符合集中线透视）
    const p3 = [cx + r1 * Math.cos(th + dth * 2.2), cy + r1 * Math.sin(th + dth * 2.2)];
    const p4 = [cx + r1 * Math.cos(th - dth * 2.2), cy + r1 * Math.sin(th - dth * 2.2)];
    polys.push(
      <polygon key={i}
        points={[p1, p2, p3, p4].map((p) => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(' ')}
        fill={color} opacity={0.5 + hash(seed + i * 13.9) * 0.5} />,
    );
  }

  return (
    <div style={{
      position: 'absolute', inset: 0, pointerEvents: 'none', opacity: out,
      mixBlendMode: (e.blend || 'normal') as any,
    }}>
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} style={{position: 'absolute', inset: 0}}>
        {polys}
      </svg>
    </div>
  );
};
