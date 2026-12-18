import React from 'react';
import {AbsoluteFill, OffthreadVideo, Sequence, interpolate, spring, staticFile, useCurrentFrame} from 'vk-fx';
import {clamp} from '../j048/ui';
// J061 v7.1 原文引用屏（长视频拆解「新闻文章式」样式，用户参考图：实拍 b-roll 底 + 顶部文章块）：
// 用户反馈：「我们是第一个把广告视频生成形式化为…」这里用原文做 b-roll 替换 Figure 1 卡，样式按参考图。
// 语法（对照参考图）：
//   ① 实拍 b-roll 全屏底（bgSrc，brightness 0.5 压暗，上下渐隐保文字/字幕可读）
//   ② 顶部文章块：英文原句 headline（30px 4 行，显式分行）→ 黑底引用盒 wipe 在关键词“框架”说出点恰好完成（hlAt 契约）
//   ③ 中文翻译（26px，说到“形式化”时展开，zhAt）
//   ④ byline 来源小字 + 分隔线（论文出处）
//   ⑤ 真实 PDF 截取带（paper_quote.png 1496×240，P.2 贡献声明原文，实物证据）
//   ⑥ 左下段跟活体人脸框（同 DocCard 公式，嘴型与 mix 同步）
// 契约：{start,end,hlAt,zhAt,bgSrc,enLines[4],zh,byline,bandSrc}，hlAt/zhAt=相对帧，其余内容必填（去硬编码）
export const QuoteCard: React.FC<{e: any}> = ({e}) => {
  const TL: any = (typeof window !== 'undefined' && (window as any).VKFX_TL) || {segments: []};
  const f = useCurrentFrame();
  const dur = e.end - e.start;
  const hlAt = e.hlAt ?? 60;
  const zhAt = e.zhAt ?? Math.max(10, hlAt - 30);
  const out = interpolate(f, [dur - 5, dur], [1, 0], clamp);

  const txtIn = interpolate(f, [0, 10], [0, 1], clamp);
  const boxWipe = interpolate(f, [hlAt - 44, hlAt], [0, 1], clamp);
  const zhIn = interpolate(f, [zhAt, zhAt + 22], [0, 1], clamp);
  const byIn = interpolate(f, [8, 18], [0, 1], clamp);
  const bandIn = interpolate(f, [10, 26], [0, 1], clamp);
  const faceIn = spring({frame: f - 10, fps: 24, config: {damping: 200, stiffness: 200}});

  // 真实 PDF 截取带（1496×240）
  const BW = 656, BH = Math.round(BW * 240 / 1496); // 656×105

  // 英文原句（显式分行 30px，黑底引用盒盖 4 行）——内容必填，数据驱动
  const lines: string[] = e.enLines;
  const ZH = e.zh;

  // 段跟活体人脸（同 DocCard 公式）
  const winSegs = (TL as any).segments.filter((s: any) => s.start < e.end && s.end > e.start);
  const D0 = 170, D1 = 240;

  return (
    <AbsoluteFill style={{opacity: out}}>
      {/* 实拍 b-roll 底（压暗） */}
      {e.bgSrc && (
        <AbsoluteFill>
          <OffthreadVideo src={staticFile(e.bgSrc)} startFrom={0} muted
            style={{width: '100%', height: '100%', objectFit: 'cover', filter: 'brightness(0.5) saturate(0.85)'}} />
        </AbsoluteFill>
      )}
      <AbsoluteFill style={{background: 'linear-gradient(180deg, rgba(4,8,15,0.78) 0%, rgba(4,8,15,0.42) 30%, rgba(4,8,15,0.2) 46%, rgba(4,8,15,0.1) 62%, rgba(4,8,15,0.66) 100%)'}} />

      {/* 英文原句 headline + 黑底引用盒（wipe 在“框架”说出点完成） */}
      <div style={{position: 'absolute', left: 46, top: 172, width: 676, height: 190, opacity: txtIn}}>
        <div style={{position: 'absolute', inset: 0, background: 'rgba(3,5,9,0.88)', borderRadius: 10, transform: `scaleX(${boxWipe})`, transformOrigin: '0 50%'}} />
        <div style={{position: 'relative', padding: '11px 20px', boxSizing: 'border-box'}}>
          {lines.map((line, i) => (
            <div key={i} style={{fontSize: 30, lineHeight: 1.4, fontWeight: 900, color: '#F5F7FA', textAlign: 'left', letterSpacing: 0.5}}>{line}</div>
          ))}
        </div>
      </div>

      {/* 中文翻译（说到“形式化”时展开） */}
      <div style={{position: 'absolute', left: 56, top: 382, width: 656, opacity: zhIn, transform: `translateY(${(1 - zhIn) * 10}px)`}}>
        <div style={{fontSize: 26, lineHeight: 1.45, fontWeight: 800, color: '#FFFFFF', textAlign: 'left', textShadow: '0 2px 8px rgba(0,0,0,0.7)'}}>{ZH}</div>
      </div>

      {/* byline 来源 + 分隔线（层级弱于正文：蓝灰小字；下移避开中文翻译第 2 行） */}
      <div style={{position: 'absolute', left: 56, top: 478, width: 656, opacity: byIn}}>
        <div style={{fontSize: 16, fontWeight: 500, letterSpacing: 0.5, color: 'rgba(176,194,222,0.62)', textShadow: '0 1px 4px rgba(0,0,0,0.55)'}}>
          {e.byline}
        </div>
        <div style={{height: 1, background: 'rgba(255,255,255,0.18)', marginTop: 10}} />
      </div>

      {/* 真实 PDF 截取带（P.2 贡献声明原文，实物证据；边框+阴影吊离亮墙背景） */}
      <div style={{position: 'absolute', left: 56, top: 518, width: BW, height: BH, opacity: bandIn, filter: 'drop-shadow(0 18px 36px rgba(0,0,0,0.65))'}}>
        <img src={staticFile(e.bandSrc)} style={{width: BW, height: BH, display: 'block', borderRadius: 4, border: '1px solid rgba(9,12,18,0.5)'}} alt="" />
      </div>

      {/* 段跟活体人脸框 */}
      <div style={{position: 'absolute', left: 36, top: 800, width: D0, height: D1, borderRadius: 12, overflow: 'hidden', outline: '3px solid #FFD24D', boxShadow: '0 14px 30px rgba(0,0,0,0.55)', background: e.noPip ? 'linear-gradient(160deg,#16233c 0%,#0e1930 50%,#0b1322 100%)' : '#0B0907', opacity: faceIn, transform: `translateY(${(1 - faceIn) * 14}px)`}}>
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
