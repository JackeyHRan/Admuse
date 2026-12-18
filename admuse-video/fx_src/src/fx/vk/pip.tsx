// src/fx/vk/pip.tsx —— 活体小窗（人脸居中）（VK-CH1 自 pip.js 字节移植，逐式对位）
//
// 经验 058（用户两连抓「音画不同步，包括后面」的根因与解法）：
//   ① 活体小窗必须**段跟**：播「当前绝对帧所属 shot 的原片」，不是预裁的固定循环视频
//   ② 段跟公式：源 768×1344 → D0×D1 窗口
//        scale = min(D0*.66/face.h, D1*.72/face.w)
//        tx    = min(0, max(D0-768*scale, D0/2 - cx*scale))
//        ty    = min(0, max(D1-1344*scale, D1*.42 - cy*scale))
//
// 本组件**不解码视频**：视频帧由 ffmpeg 抠好贴进来（render/video 的 pip insert），
// 这里只画边框/金角/晕光/遮罩 —— 所以不可能出现小窗与音轨错位。
// 几何参数由 Python 侧按上述公式算好写进 data.geom（一段一条），渲染层不读（仅供 guard 对表）。
// 数据：{shape:'circle'|'rounded', size, h, x, y, radius, corners, breathe}
import React from 'react';
import {useCurrentFrame} from 'vk-fx';
import {C} from './tokens';
import {interp, px} from './util';

export const Pip: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const D = e.size ?? 300;
  const DH = e.h ?? D;                 // 矩形窗（J061 doc 屏 170×240）；缺省正方
  const breathe = e.breathe !== false;
  const glowOn = e.glow !== false;     // J030 样例：纯纸环无金晕 → glow:false
  const fadeOn = e.fade !== false;     // J030 样例：硬切入场无淡入 → fade:false

  // draw 逐帧（f 的纯函数）：入场淡入 0→1（10..26f）+ 呼吸缩放 + 金晕呼吸
  const p = fadeOn ? interp(f, [10, 26], [0, 1]) : 1;
  const br = breathe ? 1 + 0.025 * Math.sin(f * 0.05) : 1;
  const glow = (0.26 + 0.15 * Math.sin(f * 0.07)).toFixed(3);
  // 圈环/阴影可数据驱动（默认 = 原 VK 取景器风；J030 口径 = 5px 纸色环 + 软黑影）
  const shadow = e.shadow ?? (glowOn
    ? `0 16px 44px rgba(0,0,0,0.65), 0 0 42px rgba(229,181,75,${glow})`
    : '0 16px 44px rgba(0,0,0,0.65)');

  // 取景器式金角（30×5 金条，距边 16px）
  const bars: React.ReactNode[] = [];
  if (e.corners !== false) {
    const LB = 30, TK = 5, OF = 16;
    const H: Array<[number, number]> =
      [[OF, OF], [D - OF - LB, OF], [OF, DH - OF - TK], [D - OF - LB, DH - OF - TK]];
    const V: Array<[number, number]> =
      [[OF, OF], [D - OF - TK, OF], [OF, DH - OF - LB], [D - OF - TK, DH - OF - LB]];
    const barStyle: React.CSSProperties = {
      position: 'absolute', background: C.goldBright, borderRadius: '2.5px',
      boxShadow: '0 0 8px rgba(255,210,77,0.5), 0 1px 4px rgba(0,0,0,0.6)',
    };
    H.forEach(([x, y], i) => bars.push(
      <div key={`h${i}`} style={{...barStyle, left: px(x), top: px(y), width: px(LB), height: px(TK)}} />));
    V.forEach(([x, y], i) => bars.push(
      <div key={`v${i}`} style={{...barStyle, left: px(x), top: px(y), width: px(TK), height: px(LB)}} />));
  }

  return (
    <div
      style={{
        position: 'absolute',
        left: px(e.x ?? (384 - D / 2)),
        top: px(e.y ?? 540),
        width: px(D),
        height: px(DH),
        borderRadius: e.shape === 'circle' ? '50%' : px(e.radius ?? 26),
        outline: `${e.outline_px ?? 4}px solid ${e.outline_color ?? 'rgba(243,236,221,0.88)'}`,
        boxShadow: shadow,
        overflow: 'hidden',
        transformOrigin: '50% 50%',
        opacity: String(p),
        transform: `scale(${(0.92 + 0.08 * p) * br})`,
      }}
    >
      {/* 内晕：轻压四角，把脸往前推（v7.5 A13；J030 纸环口径 glow:false 时不画） */}
      {glowOn && (
      <div style={{
        position: 'absolute', inset: '0',
        background: 'radial-gradient(135% 135% at 50% 42%, rgba(0,0,0,0) 52%, rgba(0,0,0,0.34) 100%)',
      }} />
      )}
      {bars}
    </div>
  );
};
