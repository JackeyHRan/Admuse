import React from 'react';
import {AbsoluteFill, interpolate, spring, useCurrentFrame} from 'vk-fx';

// J061 竖屏底部浮卡 v2（J061 v5 重设计）：
// - 位置契约不变：底部居中，底边 1072（字幕区之上）
// - 深实底盖口播视频：rgba(9,12,20,0.95) + 金边 + 双阴影
// - 字号：label 16 / title 32 / 行 t 28 / sub 20 / 徽章 36(数字18) / arrow 26
// - 行入场 4 帧淡入 + 10px 上移（旧 8 帧偏慢被点名）；rowH 60（内含 14px 行距）
// - J061 v7.5（A13 视觉回炉）：①无 title 时头部 64→44px，去掉 label 与首行间的死空白
//   ②label 14→16px、色 #8FA3C8→#A9B9D6（眉信息在亮 b-roll 叠压时仍可读）
//   ③卡底 0.93→0.95、金边 0.55→0.6（亮背景 b-roll 上更实、可读性余量更大）
// e: {label, title?, rows:[{t,at,sub?}], w?, ik?, arrow?, gold?, foot?, footAt?}
export const FloatCard: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const dur = e.end - e.start;
  const rows: {ik?: string; t: string; at: number; sub?: string}[] = e.rows ?? [];
  const rowH = e.rowH ?? 60;
  // +4 = 上下 2px 描边（border-box）：不算上它内容区恒比内容矮 4px，底行/底边被裁（截断 guard 检出）
  const h = (e.title ? 96 : 44) + rows.length * rowH + (e.foot ? 50 : 0) + 4;
  const w = e.w ?? 640;
  // J061 v6：e.top 覆盖（中屏位，避开 b-roll 左下 PiP）；默认仍底部居中 1072 底边
  const topY = typeof e.top === 'number' ? e.top : 1072 - h;
  const ap = spring({frame: f, fps: 24, config: {damping: 16, stiffness: 250, mass: 0.55}});
  const out = interpolate(f, [dur - 5, dur], [1, 0], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
  return (
    <AbsoluteFill>
      <div style={{position: 'absolute', left: (768 - w) / 2, top: topY, width: w, height: h,
        boxSizing: 'border-box',
        opacity: Math.min(ap, out), transform: `translateY(${(1 - ap) * 12}px)`, transformOrigin: '50% 100%',
        border: '2px solid rgba(229,181,75,0.6)', borderRadius: 16, overflow: 'hidden',
        background: 'rgba(9,12,20,0.95)',
        boxShadow: '0 0 30px rgba(229,181,75,0.16), 0 22px 48px rgba(0,0,0,0.66)'}}>
        <div style={{height: e.title ? 96 : 44, boxSizing: 'border-box', padding: e.title ? '18px 26px 0' : '15px 26px 0'}}>
          <div style={{fontSize: 16, fontWeight: 700, letterSpacing: 2.5, color: '#A9B9D6', lineHeight: 1.2}}>{e.label}</div>
          {e.title && (
            <div style={{fontSize: 32, fontWeight: 900, letterSpacing: 4, color: '#F2CE6E', lineHeight: 1.12, marginTop: 8}}>{e.title}</div>
          )}
        </div>
        <div style={{padding: '0 26px'}}>
          {rows.map((r, i) => {
            const on = f >= r.at;
            const p = interpolate(f, [r.at, r.at + 4], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'});
            return (
              <div key={i} style={{height: rowH, boxSizing: 'border-box', opacity: p,
                // 未入场（opacity 0）时不预置下偏移：底行预置 10px 会被卡 overflow 裁出稳定 10px 裁量（截断 guard 检出）；
                // 入场首帧 p 从 0 起、不可见，零视觉变化
                transform: p > 0 ? `translateY(${(1 - p) * 10}px)` : 'none',
                borderBottom: i < rows.length - 1 ? '1px solid rgba(199,210,228,0.12)' : 'none'}}>
                <div style={{height: r.sub ? 55 : rowH - 14, display: 'flex', alignItems: 'center', gap: 14}}>
                  {e.ik && (
                    <div style={{width: 36, height: 36, borderRadius: 10, boxSizing: 'border-box', flexShrink: 0,
                      background: 'rgba(229,181,75,0.14)', border: '2px solid rgba(229,181,75,0.55)',
                      display: 'flex', alignItems: 'center', justifyContent: 'center'}}>
                      <span style={{fontSize: 18, fontWeight: 900, color: '#FFD24D', lineHeight: 1}}>{i + 1}</span>
                    </div>
                  )}
                  <div style={{display: 'flex', flexDirection: 'column', minWidth: 0}}>
                    <span style={{fontSize: 28, fontWeight: 900, letterSpacing: 2, lineHeight: 1.08,
                      color: on && e.gold ? '#FFD24D' : '#F5F7FA'}}>{r.t}</span>
                    {r.sub && (
                      <span style={{fontSize: 20, fontWeight: 600, letterSpacing: 1, lineHeight: 1.05, marginTop: 3, color: '#8FA3C8'}}>{r.sub}</span>
                    )}
                  </div>
                  {e.arrow && r.arrow && (
                    <div style={{marginLeft: 'auto', flexShrink: 0, fontSize: 26, fontWeight: 900, letterSpacing: 1,
                      color: i === 0 ? '#7FD8A0' : '#E0705A'}}>
                      {r.arrow}
                    </div>
                  )}
                </div>
              </div>
            );
          })}
        </div>
        {e.foot && (
          <div style={{position: 'absolute', left: 26, right: 26, bottom: 12, fontSize: 18, fontWeight: 700, letterSpacing: 2,
            color: '#8FA3C8', textAlign: 'center',
            opacity: interpolate(f, [e.footAt ?? dur - 24, (e.footAt ?? dur - 24) + 8], [0, 1], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'})}}>
            {e.foot}
          </div>
        )}
      </div>
    </AbsoluteFill>
  );
};
