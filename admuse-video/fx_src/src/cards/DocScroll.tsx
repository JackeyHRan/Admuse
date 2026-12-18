import React from 'react';
import {AbsoluteFill, OffthreadVideo, Sequence, interpolate, spring, staticFile, useCurrentFrame} from 'vk-fx';
import {clamp} from '../j048/ui';
// J061 v7.2 文档滚动屏（长视频拆解样式，用户参考图②：仿射变换 + 缓慢滚动，横版右侧文档区 → 竖屏全文档列）
// 语法（对照参考图）：
//   ① 黑底 + 居中 656 宽文档列：论文真实段落（20px 低亮度白字），全窗口缓慢上滚（scrollPx/帧）
//   ② 白底引用卡（rotate -4° 仿射 + 投影）固定屏中央：英文原文（22px）+ 中文翻译（24px 黑字）+ 金色金句（26px）+ 来源小字
//   ③ 左下段跟活体人脸框（同 DocCard 公式，嘴型与 mix 同步）
// 复用积累：props 全参数化（docLines/quoteEn/quoteZh/keyLine/srcLabel/scrollPx），后续工单论文段落可直接换内容。
// 契约：{start,end,docLines:string[],quoteEn,quoteZh,keyLine,srcLabel,scrollPx?}
export const DocScroll: React.FC<{e: any}> = ({e}) => {
  const TL: any = (typeof window !== 'undefined' && (window as any).VKFX_TL) || {segments: []};
  const f = useCurrentFrame();
  const dur = e.end - e.start;
  const out = interpolate(f, [dur - 8, dur], [1, 0], clamp);
  const cardIn = spring({frame: f - 6, fps: 24, config: {damping: 18, stiffness: 130}});
  const scroll = f * (e.scrollPx ?? 0.9); // 缓慢滚动

  const docLines: string[] = e.docLines ?? [];
  const winSegs = (TL as any).segments.filter((s: any) => s.start < e.end && s.end > e.start);
  const D0 = 170, D1 = 240;

  return (
    <AbsoluteFill style={{opacity: out, background: '#060A13'}}>
      <AbsoluteFill style={{background: 'radial-gradient(120% 80% at 50% 40%, rgba(13,24,48,0.5) 0%, rgba(5,9,16,0.85) 70%)'}} />

      {/* 文档列（真实论文段落，缓慢上滚；overflow 裁切；上下渐隐——背景层让位引用卡） */}
      <div style={{position: 'absolute', left: 56, top: 130, width: 656, height: 930, overflow: 'hidden',
        WebkitMaskImage: 'linear-gradient(to bottom, transparent 0px, black 120px, black 810px, transparent 930px)',
        maskImage: 'linear-gradient(to bottom, transparent 0px, black 120px, black 810px, transparent 930px)'}}>
        <div style={{transform: `translateY(${-scroll}px)`, padding: '20px 8px',
          fontSize: 20, lineHeight: 1.68, letterSpacing: 0.3, color: 'rgba(233,239,248,0.34)',
          textShadow: '0 1px 4px rgba(0,0,0,0.5)'}}>
          {docLines.map((ln, i) => (
            <p key={i} style={{margin: '0 0 22px'}}>{ln}</p>
          ))}
        </div>
      </div>

      {/* 白底引用卡（仿射 -4° + 投影，固定屏中央：英文原文 + 中文翻译 + 金句 + 来源） */}
      <div style={{position: 'absolute', left: 96, top: 372, width: 576, opacity: cardIn,
        transform: `scale(${0.92 + 0.08 * cardIn}) rotate(-4deg)`, transformOrigin: '50% 50%',
        background: '#F7F5F0', borderRadius: 6, padding: '28px 32px', boxSizing: 'border-box',
        boxShadow: '0 30px 64px rgba(0,0,0,0.72), 0 6px 18px rgba(0,0,0,0.45)'}}>
        <div style={{fontSize: 21, lineHeight: 1.52, fontWeight: 600, color: '#232B3A'}}>{e.quoteEn}</div>
        <div style={{height: 1, background: 'rgba(35,43,58,0.18)', margin: '16px 0 14px'}} />
        <div style={{fontSize: 24, lineHeight: 1.5, fontWeight: 800, color: '#11151D'}}>{e.quoteZh}</div>
        {/* 金句=正在讲的核心信息：金色竖条做结构强调（金=关键信息点缀） */}
        <div style={{fontSize: 26, lineHeight: 1.4, fontWeight: 900, letterSpacing: 1, color: '#B07E1F', marginTop: 14,
          borderLeft: '4px solid #E5B54B', paddingLeft: 14}}>{e.keyLine}</div>
        <div style={{fontSize: 15, fontWeight: 600, letterSpacing: 1, color: 'rgba(35,43,58,0.6)', marginTop: 16}}>{e.srcLabel}</div>
      </div>

      {/* 段跟活体人脸框（左下，压文档列左缘） */}
      <div style={{position: 'absolute', left: 36, top: 820, width: D0, height: D1, borderRadius: 12, overflow: 'hidden', outline: '3px solid #FFD24D', boxShadow: '0 14px 30px rgba(0,0,0,0.55)', background: e.noPip ? 'linear-gradient(160deg,#16233c 0%,#0e1930 50%,#0b1322 100%)' : '#0B0907'}}>
        {winSegs.map((s: any) => {
          if (e.noPip) return null;
          const A = s.start - e.start;
          const b = Math.min(dur, s.end - e.start);
          if (b <= Math.max(0, A)) return null;
          const face = s.face;
          const scale = Math.min((D0 * 0.66) / face.h, (D1 * 0.72) / face.w);
          const tx = Math.min(0, Math.max(D0 - 768 * scale, D0 / 2 - face.cx * scale));
          const ty = Math.min(0, Math.max(D1 - 1344 * scale, D1 * 0.42 - face.cy * scale));
          return (
            <Sequence key={s.id} from={A} durationInFrames={b - A} layout="none">
              <OffthreadVideo src={staticFile(s.src)} startFrom={0} muted
                style={{position: 'absolute', left: 0, top: 0, width: 768, height: 1344, transformOrigin: '0 0', transform: `translate(${tx}px,${ty}px) scale(${scale})`}} />
            </Sequence>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};
