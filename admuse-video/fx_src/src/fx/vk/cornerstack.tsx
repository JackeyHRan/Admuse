// src/fx/vk/cornerstack.tsx —— 角标层级排版（教程/测评片「01 / 手写小标题 / 说明小字」语法）
//
// 出处：美妆教程类样本 shot-009~shot-031 几乎每镜常驻的左上三层排版
//   （粗黑体白色大数字"01" + 斜杠 + 手写体小标题 + 圆体说明小字，无底板无动效）；
//  扩库 —— 这是教程/步骤类视频最高频的版式，此前公共库零覆盖，
//   agent 只能拿 epaside/floatcard 凑，位置与气质都不对。
// 形态：三层文字块钉在画面一角（默认左上），逐层淡入错峰 12 帧，整段常驻不动。
//   num（大数字，可带斜杠）/ title（手写体中文小标题）/ note（说明小字，可多行）
// 数据：{num, title, note, side, top, color, accent, enter}
// 硬约束：确定性纯函数（帧号→画面），无 CSS animation/随机。
import React from 'react';
import {staticFile} from 'vk-fx';
import {useCurrentFrame} from 'vk-fx';
import {SANS, useVScale} from './cardfonts';
import {clamp} from './util';

/** 手写体（马善政毛笔楷书）—— 小标题层专用，与正文黑体拉开层次。 */
const HandFont = () => (
  <style>{`@font-face{font-family:'VKHand';src:url('${staticFile('fonts/MaShanZheng-Regular.ttf')}');}
@font-face{font-family:'NotoSansSC';src:url('${staticFile('fonts/NotoSansSC-Bold.otf')}');}`}</style>
);

export const Cornerstack: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const s = useVScale();
  const side = e.side === 'right' ? 'right' : 'left';
  const top = e.top != null ? e.top : 150;
  const color = e.color || '#FFFFFF';
  const accent = e.accent || '#FFD24D';
  const enterN = e.enter != null ? e.enter : 8;
  const notes: string[] = Array.isArray(e.note) ? e.note.map(String)
    : (e.note ? [String(e.note)] : []);

  // 逐层错峰淡入（层 i 延迟 i*4 帧）+ 轻微上移落定
  const layer = (i: number) => {
    const p = enterN > 0 ? clamp((f - i * 4) / enterN) : 1;
    return {opacity: p, transform: `translateY(${((1 - p) * 10 * s).toFixed(2)}px)`};
  };

  return (
    <div style={{
      position: 'absolute', top: `${top * s}px`,
      left: side === 'left' ? `${56 * s}px` : 'auto',
      right: side === 'right' ? `${56 * s}px` : 'auto',
      textAlign: side === 'left' ? 'left' : 'right',
      pointerEvents: 'none',
      textShadow: `0 ${Math.round(3 * s)}px ${Math.round(14 * s)}px rgba(0,0,0,0.5)`,
    }}>
      <HandFont />
      {e.num ? (
        <div style={{
          ...layer(0), fontFamily: SANS, fontWeight: 900,
          fontSize: `${96 * s}px`, lineHeight: 1, color,
          letterSpacing: `${2 * s}px`,
        }}>{e.num}</div>
      ) : null}
      {e.title ? (
        <div style={{
          ...layer(1), fontFamily: "'VKHand', serif",
          fontSize: `${52 * s}px`, lineHeight: 1.25, color: accent,
          marginTop: `${6 * s}px`,
        }}>{e.title}</div>
      ) : null}
      {notes.map((t, i) => (
        <div key={i} style={{
          ...layer(2 + i), fontFamily: SANS, fontWeight: 500,
          fontSize: `${34 * s}px`, lineHeight: 1.45, color,
          opacity: (layer(2 + i).opacity as number) * 0.9,
          marginTop: `${(i === 0 ? 10 : 2) * s}px`,
        }}>{t}</div>
      ))}
    </div>
  );
};
