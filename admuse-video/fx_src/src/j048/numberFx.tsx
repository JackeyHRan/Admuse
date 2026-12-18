import React from 'react';
import {interpolate, useCurrentFrame} from 'vk-fx';

// J061 v7.3 数字滚动定格（长视频拆解 shot-037「¥8,000亿」语法：数字从模糊滚动 → 逐位左→右锁定 + 落定弹跳 + 金光）
// 作为可复用积累：<RollNumber at={锚点帧} value={1000} size={34}/> —— at=数字口播说出帧（滚动≈1.3s，末位锁定≈说出点+1s）
// 竖屏口径：金字=纯色+textShadow（Metal 口径，禁 background-clip）；tabular-nums 防位宽跳。
// J061 v7.5 美观度回炉：未锁定位加上下微浮（transform 不改布局基线，增强"滚轮"感）+ 落定金光改双层 textShadow 脉冲（更饱满）。props 签名不变（screens_ch5 阈值 pill 引用）。
export const RollNumber: React.FC<{at: number; value: number; size?: number; color?: string; frames?: number}> = ({at, value, size = 44, color = '#F3D789', frames = 30}) => {
  const f = useCurrentFrame();
  if (f < at) return null;
  const txt = value >= 1000 ? '1,000' : String(value);
  const chars = txt.split('');
  const lockBase = at + Math.round(frames * 0.45);
  // 落定瞬间金光脉冲（末位锁定后 12f 内衰减）
  const endLock = lockBase + chars.length * 3;
  const flash = f >= endLock ? Math.max(0, 1 - (f - endLock) / 12) : 0;
  return (
    <span style={{display: 'inline-flex', alignItems: 'baseline', fontVariantNumeric: 'tabular-nums',
      fontSize: size, fontWeight: 900, color,
      textShadow: `0 0 ${10 + 30 * flash}px rgba(243,215,137,${0.38 + 0.55 * flash}), 0 0 ${4 + 18 * flash}px rgba(243,215,137,${0.3 + 0.6 * flash})`}}>
      {chars.map((ch, i) => {
        const lockF = lockBase + i * 3; // 逐位左→右锁定
        const locked = f >= lockF || ch === ',' || ch === '.';
        const roll = Math.abs(f * 7 + i * 3 + ch.charCodeAt(0)) % 10;
        const d = locked ? ch : String(roll);
        const pop = locked ? interpolate(f, [lockF, lockF + 4], [1.16, 1], {extrapolateRight: 'clamp'}) : 1;
        const bob = Math.sin(f * 0.9 + i * 1.9) * (ch === ',' ? 1 : 2.5); // 未锁定=滚轮微浮
        return (
          <span key={i} style={{display: 'inline-block',
            transform: locked ? `scale(${pop})` : `translateY(${bob.toFixed(2)}px)`, transformOrigin: '50% 60%',
            minWidth: ch === ',' ? size * 0.3 : size * 0.52, textAlign: 'center',
            filter: locked ? undefined : 'blur(4px)', opacity: locked ? 1 : 0.85}}>{d}</span>
        );
      })}
    </span>
  );
};
