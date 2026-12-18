// src/fx/vk/stampword.tsx —— 盖章砸字（抖音「重锤落定+冲击环+余震」语法）
//
// 出处：扩库（花字类缺「强冲击」形态）。对标剪映「文字冲击/盖章」预设：
//   巨大虚影自上方砸下 → 落定瞬间画面余震（整块微抖）+ 冲击环向外扩 → 静止驻留。
// 与 kinetic（逐字蹦，节奏向）/ neonword（发光，氛围向）/ varietyword（综艺锤，装饰向）的区别：
//   stampword = **单点爆发**，一句话砸一次，用在反转/揭晓/价格/结论的那一帧。
// 动效：impact 帧前 = 大虚影下落（scale 3→1，blur 收束）；impact 后 = 余震衰减正弦 + 冲击环扩散。
// 数据：{text, size, color, stroke, bg, top, impact, ring, shake, fade}
// 硬约束：确定性纯函数（帧号→画面），无 CSS animation/随机。
import React from 'react';
import {useCurrentFrame} from 'vk-fx';
import {CardFonts, SANS, useVScale} from './cardfonts';
import {clamp} from './util';

export const Stampword: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const s = useVScale();
  const dur = e.end - e.start;
  const text: string = e.text || '';
  const n = Math.max(1, Array.from(text).length);
  const fs = Math.max(50, Math.min(e.size || 120, Math.floor((1080 * 0.86) / n)));
  const top = e.top != null ? e.top : 500;
  const color = e.color || '#FFFFFF';
  const stroke = e.stroke || '#B3120F';
  const impact = e.impact != null ? e.impact : 6;      // 落定帧（砸中的那一帧）
  const shakeAmp = e.shake != null ? e.shake : 14;
  const fadeN = e.fade != null ? e.fade : 4;

  // 下落段：easeInQuad（越接近落定越快）；落定后 = 余震
  const fall = clamp(f / Math.max(1, impact));
  const eased = fall * fall;
  const scale = 3.0 - 2.0 * eased;
  const blur = (1 - eased) * 16;
  const after = Math.max(0, f - impact);
  // 余震：衰减正弦（12 帧内衰减到 0）
  const decay = Math.exp(-after / 4);
  const shake = f >= impact ? Math.sin(after * 1.9) * shakeAmp * decay : 0;
  const out = fadeN > 0 ? clamp((dur - f) / fadeN) : 1;
  // 冲击环：落定帧起向外扩 + 淡出
  const rt = clamp(after / 14);
  const ringR = 120 + 520 * rt;
  const ringOp = (e.ring === false ? 0 : 1) * (1 - rt) * (f >= impact ? 1 : 0);

  return (
    <div style={{
      position: 'absolute', left: 0, right: 0, top: `${top * s}px`,
      textAlign: 'center', pointerEvents: 'none',
      opacity: Math.min(clamp(f / 2 + 0.2), out),
    }}>
      <CardFonts />
      <div style={{position: 'relative', display: 'inline-block'}}>
        {/* 冲击环（落定瞬间从字心扩散） */}
        {ringOp > 0.01 ? (
          <div style={{
            position: 'absolute', left: '50%', top: '50%',
            width: `${ringR * s}px`, height: `${ringR * s}px`,
            marginLeft: `${-ringR * s / 2}px`, marginTop: `${-ringR * s / 2}px`,
            borderRadius: '50%',
            border: `${Math.max(2, Math.round(7 * s * (1 - rt)))}px solid ${e.stroke || '#FF3B30'}`,
            opacity: ringOp,
          }} />
        ) : null}
        <span style={{
          display: 'inline-block',
          fontFamily: SANS, fontWeight: 900, fontSize: `${fs * s}px`,
          letterSpacing: `${Math.round(fs * 0.04 * s)}px`,
          color, whiteSpace: 'nowrap', lineHeight: 1.15,
          padding: e.bg ? `${10 * s}px ${26 * s}px` : 0,
          background: e.bg || 'transparent',
          borderRadius: e.bg ? `${12 * s}px` : 0,
          transform: `translateX(${shake.toFixed(2)}px) scale(${scale.toFixed(3)})`,
          filter: blur > 0.3 ? `blur(${blur.toFixed(2)}px)` : undefined,
          WebkitTextStroke: `${Math.max(2, Math.round(fs * 0.09 * s))}px ${stroke}`,
          paintOrder: 'stroke fill',
          textShadow: `0 ${Math.round(8 * s)}px ${Math.round(24 * s)}px rgba(0,0,0,0.55)`,
        }}>{text}</span>
      </div>
    </div>
  );
};
