// src/fx/vk/chatbubble.tsx —— 网友评论气泡（抖音「弹幕式评论上浮」语法）
//
// 出处：扩库。对标短视频高频装置：开场/转折处弹出「网友评论」气泡，
//   用第三方口吻制造社会认同（心智模型：social proof），比旁白更软、更像真实互动。
// 形态：圆形头像（纯色首字）+ 白色圆角气泡（带小尾巴），逐条错峰上浮弹入、整体左对齐堆叠。
// 合规：气泡文案属「用户评价」口吻，**不得写销量/功效/极限词**（红线：数据宣称需来源、
//   功效宣称需资质）——写主观体验（"我也想要""这个颜色绝了"）而非疗效/销量断言。
// 数据：{items:[{name,text}], top, side, w, stagger, avatarColors}
// 硬约束：确定性纯函数（帧号→画面），无 CSS animation/随机。
import React from 'react';
import {useCurrentFrame, useVideoConfig} from 'vk-fx';
import {CardFonts, SANS, useVScale} from './cardfonts';
import {clamp, itemText, vkSpring} from './util';

const PALETTE = ['#FF6B8A', '#4FA3FF', '#FFB74D', '#66BB6A', '#AB7DF6', '#26C6DA'];

export const Chatbubble: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = useVScale();
  const items: any[] = Array.isArray(e.items) ? e.items : [];
  const top = e.top != null ? e.top : 700;
  const side = e.side === 'right' ? 'right' : 'left';
  const w = e.w != null ? e.w : 620;
  const stagger = e.stagger != null ? e.stagger : 8;
  const colors: string[] = Array.isArray(e.avatarColors) && e.avatarColors.length
    ? e.avatarColors : PALETTE;

  return (
    <div style={{
      position: 'absolute', top: `${top * s}px`,
      left: side === 'left' ? `${48 * s}px` : 'auto',
      right: side === 'right' ? `${48 * s}px` : 'auto',
      width: `${w * s}px`, pointerEvents: 'none',
    }}>
      <CardFonts />
      {items.map((it, i) => {
        const lf = f - i * stagger;
        const p = lf <= 0 ? 0 : vkSpring(lf, {fps, damping: 14, stiffness: 200, mass: 0.6});
        const name = (it && it.name) ? String(it.name) : '';
        const text = itemText(it) || (it && it.text ? String(it.text) : '');
        const av = colors[i % colors.length];
        return (
          <div key={i} style={{
            display: 'flex', alignItems: 'flex-start', gap: `${14 * s}px`,
            marginBottom: `${16 * s}px`,
            opacity: clamp(p * 1.6),
            transform: `translateY(${((1 - p) * 26 * s).toFixed(2)}px) scale(${(0.86 + 0.14 * p).toFixed(3)})`,
            transformOrigin: side === 'left' ? '0% 50%' : '100% 50%',
            flexDirection: side === 'left' ? 'row' : 'row-reverse',
          }}>
            <div style={{
              flex: '0 0 auto',
              width: `${56 * s}px`, height: `${56 * s}px`, borderRadius: '50%',
              background: av, color: '#FFFFFF',
              fontFamily: SANS, fontWeight: 900, fontSize: `${28 * s}px`,
              display: 'flex', alignItems: 'center', justifyContent: 'center',
              boxShadow: `0 ${4 * s}px ${12 * s}px rgba(0,0,0,0.3)`,
            }}>{name ? Array.from(name)[0] : '匿'}</div>
            <div style={{
              position: 'relative',
              background: 'rgba(255,255,255,0.96)', borderRadius: `${18 * s}px`,
              padding: `${12 * s}px ${20 * s}px`,
              boxShadow: `0 ${6 * s}px ${18 * s}px rgba(0,0,0,0.28)`,
              maxWidth: `${(w - 90) * s}px`,
            }}>
              {name ? (
                <div style={{
                  fontFamily: SANS, fontWeight: 700, fontSize: `${24 * s}px`,
                  color: '#8A8F99', marginBottom: `${3 * s}px`, lineHeight: 1.2,
                }}>{name}</div>
              ) : null}
              <div style={{
                fontFamily: SANS, fontWeight: 700, fontSize: `${32 * s}px`,
                color: '#17181A', lineHeight: 1.35, wordBreak: 'break-word',
              }}>{text}</div>
            </div>
          </div>
        );
      })}
    </div>
  );
};
