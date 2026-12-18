// src/fx/vk/verttag.tsx —— 竖排红金双条背书签（品牌硬广/专家人设侧标，标准件）
//
// 形态：左金条（身份，黑字）+ 右红条（人设名，白字），书签 V 尾，条高随文字字数自适应
// （N 字 = N×字号 + (N-1)×字距 + 上下留白 + V 尾，3-8 字通用，长短句不再固定条高溢出/留空）。
// 出处：历史工单像素级复刻（原片 26-35s 竖排双条逐帧测量，
// 720×1280 源 ×1.5 → 1080×1920 设计坐标）：金条 x112 y652 w113 / 红条 x258 y562 w120，
// 5 字条高 413，V 尾 26，字号黑 900，金条深金渐变 / 红条深红渐变 + 轻投影。
// 动效口径：入场 pop（scale 1.08→1 / 8f）+ 出场淡出（末 6f），确定性纯函数。
// 几何口径（用户反馈「上 margin 不够」修正）：CJK 竖排 writingMode 的单行行盒
// ≈1.28em（字体度量），整段文本会溢出固定高条并被 clipPath 裁切（首字贴顶/末字啃 V 尾）——
// 一律**逐字定高块堆叠**（每字高=字号、行高 1），条高/首字上 margin 完全确定性，不依赖字体度量。
// 数据：{t_gold, t_red, x_gold?, top_gold?, w_gold?, x_red?, top_red?, w_red?, size?, gap?, pad?, notch?}
import React from 'react';
import {useCurrentFrame, interpolate, AbsoluteFill} from 'vk-fx';

const useS = () => (typeof window !== 'undefined' ? window.innerWidth / 1080 : 1);

export const Verttag: React.FC<{e: any}> = ({e}) => {
  const f = useCurrentFrame();
  const d = Math.max(1, e.end - e.start);
  const s = useS();
  const fs = (e.size ?? 76) * s;
  const gap = (e.gap ?? 1) * s;
  const pad = (e.pad ?? 14) * s;
  const notch = (e.notch ?? 24) * s;
  const o = Math.min(
    interpolate(f, [0, 8], [0, 1], {extrapolateRight: 'clamp'}),
    interpolate(f, [Math.max(8, d - 6), d - 1], [1, 0],
                {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'}),
  );
  const pop = interpolate(f, [0, 8], [1.08, 1], {extrapolateRight: 'clamp'});
  // 条高自适应：上下留白 + N×字号 + (N-1)×字距 + V 尾（逐字块定高，不随字体度量漂移）
  const charsOf = (text: string) => Array.from(text || '');
  const textH = (n: number) => Math.max(1, n) * fs + Math.max(0, n - 1) * gap;
  const bar = (left: number, top: number, w: number, bg: string,
               color: string, text: string) => {
    const chars = charsOf(text);
    const h = pad * 2 + textH(chars.length) + notch;
    return (
      <div style={{
        position: 'absolute', left: left * s, top: top * s, width: w * s, height: h,
        background: bg, opacity: o,
        transform: `scale(${pop.toFixed(4)})`, transformOrigin: 'center top',
        clipPath: `polygon(0 0, 100% 0, 100% calc(100% - ${notch}px), 50% 100%, 0 calc(100% - ${notch}px))`,
        boxShadow: '0 6px 18px rgba(0,0,0,0.3)',
      }}>
        <div style={{
          position: 'absolute', top: pad, left: 0, right: 0, height: textH(chars.length),
          display: 'flex', flexDirection: 'column', alignItems: 'center', gap,
        }}>
          {chars.map((ch, i) => (
            <div key={i} style={{
              height: fs, lineHeight: 1, fontSize: fs, fontWeight: 900, whiteSpace: 'nowrap',
              color, textShadow: '1px 1px 0 rgba(0,0,0,0.3)',
            }}>{ch}</div>
          ))}
        </div>
      </div>
    );
  };
  return (
    <AbsoluteFill pointerEvents="none">
      {bar(e.x_gold ?? 112, e.top_gold ?? 652, e.w_gold ?? 113,
           'linear-gradient(180deg,#e8b64c,#c9922e)', '#1a1a1a', e.t_gold)}
      {bar(e.x_red ?? 258, e.top_red ?? 562, e.w_red ?? 120,
           'linear-gradient(180deg,#e02020,#a81414)', '#fff', e.t_red)}
    </AbsoluteFill>
  );
};
