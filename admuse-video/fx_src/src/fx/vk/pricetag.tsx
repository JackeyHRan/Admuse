// src/fx/vk/pricetag.tsx —— 价格爆炸签（带货「爆炸星形+到手价」语法）
//
// 出处：扩库。对标带货片的价格落点装置：爆炸星形底 + 大号价格数字 + 小字标签，
//   弹入时带一次过冲抖动，驻留轻微呼吸。
// ⚠️ 合规（平台红线，写数据前必读）：
//   · **禁虚构原价及价格对比** —— `was`（划线原价）只有在商详真实存在该原价时才可填，
//     否则一律不填（虚构原价 = 价格欺诈，硬红线）；
//   · 限时必须标截止时间、限量必须标具体数量（写进 note，如「截至 3/31」「限 500 件」）；
//   · 禁极限词（最低价/全网最便宜/史低）—— note/label 里不许出现；
//   · 口播与商详必须一致（提审前自查商详能兑现）。
// 数据：{price, unit, label, was, note, x, y, size, c1, c2}
// 硬约束：确定性纯函数（帧号→画面），无 CSS animation/随机。
import React from 'react';
import {useCurrentFrame, useVideoConfig} from 'vk-fx';
import {CardFonts, SANS, useVScale} from './cardfonts';
import {clamp, vkSpring} from './util';

/** 爆炸星形路径（2N 顶点交替内外半径，确定性）。 */
const starPath = (cx: number, cy: number, rOut: number, rIn: number, n: number): string => {
  const pts: string[] = [];
  for (let i = 0; i < n * 2; i++) {
    const r = i % 2 === 0 ? rOut : rIn;
    // 每个外顶点微调半径（爆炸签的手绘不规则感，确定性正弦）
    const rr = r * (i % 2 === 0 ? 1 + 0.06 * Math.sin(i * 2.7) : 1);
    const th = (Math.PI * i) / n - Math.PI / 2;
    pts.push(`${(cx + rr * Math.cos(th)).toFixed(1)},${(cy + rr * Math.sin(th)).toFixed(1)}`);
  }
  return pts.join(' ');
};

export const Pricetag: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps, width: W, height: H} = useVideoConfig();
  const s = useVScale();
  const size = e.size != null ? e.size : 380;       // 星形外径（1080 基准）
  const cx = e.x != null ? e.x : Math.round(W / s * 0.72);
  const cy = e.y != null ? e.y : Math.round(H / s * 0.34);
  const c1 = e.c1 || '#FF3B30';
  const c2 = e.c2 || '#FFD400';
  const price = e.price != null ? String(e.price) : '';
  const unit = e.unit || '￥';

  const p = vkSpring(f, {fps, damping: 11, stiffness: 260, mass: 0.5});
  // 驻留呼吸（弹入完成后 ±2.5%）
  const breathe = 1 + 0.025 * Math.sin((f / fps) * Math.PI * 2.2) * clamp((f - 10) / 6);
  const scale = (0.4 + 0.6 * p) * breathe;
  const rot = -10 * (1 - p);
  const box = size;

  return (
    <div style={{
      position: 'absolute',
      left: `${(cx - box / 2) * s}px`, top: `${(cy - box / 2) * s}px`,
      width: `${box * s}px`, height: `${box * s}px`,
      pointerEvents: 'none', opacity: clamp(p * 2),
      transform: `scale(${scale.toFixed(3)}) rotate(${rot.toFixed(2)}deg)`,
      transformOrigin: '50% 50%',
    }}>
      <CardFonts />
      <svg width={box * s} height={box * s} viewBox={`0 0 ${box} ${box}`}
        style={{position: 'absolute', inset: 0,
          filter: `drop-shadow(0 ${8}px ${18}px rgba(0,0,0,0.42))`}}>
        <polygon points={starPath(box / 2, box / 2, box / 2, box * 0.40, 14)} fill={c2} />
        <polygon points={starPath(box / 2, box / 2, box * 0.455, box * 0.365, 14)} fill={c1} />
      </svg>
      <div style={{
        position: 'absolute', inset: 0,
        display: 'flex', flexDirection: 'column',
        alignItems: 'center', justifyContent: 'center',
        color: '#FFFFFF', textAlign: 'center',
        fontFamily: SANS,
      }}>
        {e.label ? (
          <div style={{fontWeight: 800, fontSize: `${size * 0.09 * s}px`, letterSpacing: `${2 * s}px`,
            opacity: 0.95, lineHeight: 1.1}}>{e.label}</div>
        ) : null}
        <div style={{display: 'flex', alignItems: 'baseline', justifyContent: 'center',
          lineHeight: 1, marginTop: `${size * 0.015 * s}px`}}>
          <span style={{fontWeight: 900, fontSize: `${size * 0.13 * s}px`}}>{unit}</span>
          <span style={{fontWeight: 900, fontSize: `${size * 0.30 * s}px`,
            textShadow: `0 ${3 * s}px ${8 * s}px rgba(0,0,0,0.3)`}}>{price}</span>
        </div>
        {/* 划线原价：仅商详真实存在时才填（见文件头合规注） */}
        {e.was ? (
          <div style={{fontWeight: 700, fontSize: `${size * 0.085 * s}px`, opacity: 0.9,
            textDecoration: 'line-through', marginTop: `${size * 0.012 * s}px`}}>{e.was}</div>
        ) : null}
        {e.note ? (
          <div style={{fontWeight: 700, fontSize: `${size * 0.072 * s}px`, opacity: 0.95,
            marginTop: `${size * 0.03 * s}px`, padding: `0 ${size * 0.12 * s}px`,
            lineHeight: 1.25}}>{e.note}</div>
        ) : null}
      </div>
    </div>
  );
};
