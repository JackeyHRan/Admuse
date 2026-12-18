// src/fx/vk/checkcard.tsx —— 承诺逐项打勾卡（行依次出现 + 勾号 pop，克制）
//
// 出处：洗护类「无添加承诺逐项对」装置（原工单级方案资产化而来）。
// 语法：白底卡 + 标题 + N 行承诺；行 i 在帧 e.r{i+1} 入场（beats r1..r6 词锚对位说出点，
//   缺省 6+i*14 静态错峰）：行 4 帧淡入 + 8px 上移（克制，非弹跳）+ 勾徽 scale .6→1 轻 pop
//   （欠阻尼微过冲）+ ✓ 笔画描画 4 帧（pathLength 归一化，strokeDashoffset 式画出）。
//   卡入场 6 帧淡入 + scale .97→1；尾 5 帧淡出。勾色缺省绿 #2FA35C。
// 几何全走数据（x 轴居中，top/w 可给）——圈/勾对位 = 改数据不改组件。
// 硬约束：确定性纯函数（帧号→画面），无 CSS animation（guards.determinism 口径）。
// data: {title, rows:[{v}], top?, w?, check?}
import React from 'react';
import {useCurrentFrame, useVideoConfig} from 'vk-fx';
import {clamp, fit, itemText, vkSpring} from './util';

const ROW_H = 66;

const _rgbCache: Record<string, string> = {};
const hex2rgb = (hex: string): string => {
  const h = hex.replace('#', '');
  if (!/^[0-9a-fA-F]{6}$/.test(h)) return '47,163,92';
  return _rgbCache[h] ??=`${parseInt(h.slice(0, 2), 16)},${parseInt(h.slice(2, 4), 16)},${parseInt(h.slice(4, 6), 16)}`;
};

export const Checkcard: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {width: W, height: H} = useVideoConfig();
  const dur = e.end - e.start;
  const rows: string[] = (e.rows || []).map(itemText);
  const title: string = e.title || '';
  const check = e.check || '#2FA35C';
  const rgb = hex2rgb(check);
  const w = e.w || 560;
  const headH = 76;
  const h = headH + rows.length * ROW_H + 18;
  const topY = typeof e.top === 'number' ? e.top : Math.round((H - h) / 2);
  // 卡入场：6 帧淡入 + scale .97→1（克制）
  const cin = clamp(f / 6);
  const csc = 0.97 + 0.03 * cin;
  const out = clamp((dur - f) / 5);
  const atOf = (i: number): number => {
    const v = e[`r${i + 1}`];   // beats r1..r6（compile 写窗内相对帧）
    return typeof v === 'number' ? v : 6 + i * 14;
  };
  return (
    <div style={{position: 'absolute', inset: 0, pointerEvents: 'none'}}>
      <div style={{position: 'absolute', left: Math.round((W - w) / 2), top: topY, width: w,
        opacity: Math.min(cin, out), transform: `scale(${csc.toFixed(4)})`, transformOrigin: '50% 40%',
        background: 'rgba(255,255,255,0.96)', borderRadius: 22, boxSizing: 'border-box',
        boxShadow: '0 18px 48px rgba(0,0,0,0.42), 0 0 0 1px rgba(0,0,0,0.06)'}}>
        <div style={{padding: '20px 30px 0'}}>
          <div style={{fontSize: `${fit(30, title, w - 60, 22)}px`, fontWeight: 900, letterSpacing: 3,
            color: '#232733', lineHeight: 1.15}}>{title}</div>
          <div style={{height: 3, width: 56, background: check, borderRadius: 2, marginTop: 10, opacity: 0.85}} />
        </div>
        <div style={{padding: '4px 30px 0'}}>
          {rows.map((t, i) => {
            const a = atOf(i);
            const p = clamp((f - a) / 4);                       // 行 4 帧淡入 + 8px 上移
            const pop = f >= a ? vkSpring(f - a, {fps: 24, damping: 13, stiffness: 260, mass: 0.5}) : 0;
            const tick = clamp((f - a) / 4);                    // ✓ 笔画描画 4 帧
            const fs = fit(30, t, w - 150, 20);
            return (
              <div key={i} style={{height: ROW_H, boxSizing: 'border-box', display: 'flex', alignItems: 'center', gap: 16,
                opacity: p, transform: p > 0 ? `translateY(${(1 - p) * 8}px)` : 'none',
                borderBottom: i < rows.length - 1 ? '1px solid rgba(35,39,51,0.08)' : 'none'}}>
                <div style={{width: 42, height: 42, borderRadius: '50%', flexShrink: 0, boxSizing: 'border-box',
                  background: `rgba(${rgb},0.12)`, border: `2.5px solid ${check}`,
                  display: 'flex', alignItems: 'center', justifyContent: 'center',
                  transform: `scale(${(0.6 + 0.4 * pop).toFixed(4)})`}}>
                  <svg width="26" height="26" viewBox="0 0 26 26">
                    <path d="M5 13.5 L10.5 19 L21 7.5" fill="none" stroke={check} strokeWidth="3.4"
                      strokeLinecap="round" strokeLinejoin="round" pathLength={100}
                      strokeDasharray={`${100 * tick} 100`} />
                  </svg>
                </div>
                <div style={{fontSize: `${fs}px`, fontWeight: 800, letterSpacing: 2, color: '#2A2F3A'}}>{t}</div>
              </div>);
          })}
        </div>
      </div>
    </div>
  );
};
