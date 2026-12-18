// src/fx/vk/stickernote.tsx —— 便利贴/胶带贴纸（剪映「手账便签」语法）
//
// 出处：扩库。对标测评/教程片的「贴纸备注」装置：带轻微倾角的纸片 + 两端胶带，
//   手写体写一句提醒/吐槽/补充。比 floatcard（正式数据浮卡）随性，比 epaside（裸小字）有质感。
// 形态：纸片（米黄/粉/蓝可选）+ 顶部半透明胶带 + 纸面轻投影 + 轻微倾角；
//   入场 = 轻弹 + 倾角回正（像被"贴"上去）。
// 数据：{text, title, color, side, top, w, rot, font}
// 硬约束：确定性纯函数（帧号→画面），无 CSS animation/随机。
import React from 'react';
import {staticFile, useCurrentFrame, useVideoConfig} from 'vk-fx';
import {SANS, useVScale} from './cardfonts';
import {clamp, vkSpring} from './util';

const NoteFonts = () => (
  <style>{`@font-face{font-family:'VKHand';src:url('${staticFile('fonts/MaShanZheng-Regular.ttf')}');}
@font-face{font-family:'NotoSansSC';src:url('${staticFile('fonts/NotoSansSC-Bold.otf')}');}`}</style>
);

const PAPER: Record<string, {bg: string; ink: string}> = {
  yellow: {bg: '#FFF3B0', ink: '#3A2E12'},
  pink: {bg: '#FFD9E3', ink: '#4A1F2C'},
  blue: {bg: '#CFE8FF', ink: '#14304A'},
  green: {bg: '#D4F5D0', ink: '#1C3A1A'},
  white: {bg: '#FAFAF5', ink: '#23252A'},
};

export const Stickernote: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const {fps} = useVideoConfig();
  const s = useVScale();
  const pal = PAPER[e.color] || PAPER.yellow;
  const side = e.side === 'right' ? 'right' : e.side === 'center' ? 'center' : 'left';
  const top = e.top != null ? e.top : 640;
  const w = e.w != null ? e.w : 440;
  const rot = e.rot != null ? e.rot : -3.5;
  const useHand = e.font !== 'sans';

  const p = vkSpring(f, {fps, damping: 15, stiffness: 210, mass: 0.6});
  const scale = 0.82 + 0.18 * p;
  const curRot = rot * p + (rot - 9) * (1 - p);

  return (
    <div style={{
      position: 'absolute', top: `${top * s}px`,
      left: side === 'left' ? `${56 * s}px` : side === 'center' ? '50%' : 'auto',
      right: side === 'right' ? `${56 * s}px` : 'auto',
      marginLeft: side === 'center' ? `${-w * s / 2}px` : 0,
      width: `${w * s}px`, pointerEvents: 'none',
      opacity: clamp(p * 1.8),
      transform: `scale(${scale.toFixed(3)}) rotate(${curRot.toFixed(2)}deg)`,
      transformOrigin: '50% 0%',
    }}>
      <NoteFonts />
      <div style={{
        position: 'relative',
        background: pal.bg,
        padding: `${34 * s}px ${28 * s}px ${28 * s}px`,
        boxShadow: `0 ${14 * s}px ${34 * s}px rgba(0,0,0,0.34)`,
        borderRadius: `${3 * s}px`,
      }}>
        {/* 胶带（顶部居中，半透明白，轻微反向倾角） */}
        <div style={{
          position: 'absolute', left: '50%', top: `${-16 * s}px`,
          width: `${150 * s}px`, height: `${40 * s}px`,
          marginLeft: `${-75 * s}px`,
          background: 'linear-gradient(180deg, rgba(255,255,255,0.62), rgba(226,226,214,0.52))',
          borderLeft: '1px dashed rgba(0,0,0,0.12)',
          borderRight: '1px dashed rgba(0,0,0,0.12)',
          transform: `rotate(${(-rot * 1.6).toFixed(2)}deg)`,
          boxShadow: `0 ${2 * s}px ${6 * s}px rgba(0,0,0,0.14)`,
        }} />
        {e.title ? (
          <div style={{
            fontFamily: SANS, fontWeight: 900, fontSize: `${30 * s}px`,
            color: pal.ink, opacity: 0.72, letterSpacing: `${2 * s}px`,
            marginBottom: `${8 * s}px`, lineHeight: 1.2,
          }}>{e.title}</div>
        ) : null}
        <div style={{
          fontFamily: useHand ? "'VKHand', serif" : SANS,
          fontWeight: useHand ? 400 : 800,
          fontSize: `${(useHand ? 46 : 38) * s}px`,
          color: pal.ink, lineHeight: 1.42, wordBreak: 'break-word',
        }}>{e.text || ''}</div>
      </div>
    </div>
  );
};
