// stage.tsx —— videokit TSX 通道：通用「口播 + 特效层」舞台（框架级，跨工单复用）。
//
// 组合级策略从 J061FullEdit 原样抽出并参数化（full 压暗 / broll 底色 / 非 full 氛围渐变 /
// 浮卡最后渲染 / HUD / 尾淡 / 章卡淡入）。每个特效 = assets[kind] 组件（原版 TSX 资产，
// 由 videokit fx/registry.py 登记），事件按 start 排序、Sequence 开窗（与原版渲染同构）。
// 契约：e 组件收到**扁平事件对象** {...data, id, kind, start, end}（原版组件直接读 e.xxx，
// data 字段 = compile 内联的 beats 相对帧 + 数据字段，与原版 timeline 事件同形）。
import React from 'react';
import {AbsoluteFill, Sequence, interpolate, useCurrentFrame} from 'vk-fx';

export type StageOpts = {
  fullKinds: Set<string>;                       // 全屏遮挡 kind 集合（互斥排期由 guards 断言）
  fullBg?: string;                              // 非 broll 全屏压暗色
  brollBg?: string;                             // broll 全屏底色
  ambient?: string | null;                      // 非 full 帧的氛围渐变（background 值）
  chapterFadeIn?: number;                       // 章卡淡入帧数（J061 = 8）
  tail?: {frames: number; opacity: number; bg: string};
  fontNode?: React.ReactNode;                   // @font-face（原版 Font 组件）
  rootStyle?: React.CSSProperties;              // 根字体族/颜色（原版 J0411/#F0E9D8）
};

const clampO = (x: number) => Math.min(1, Math.max(0, x));

const FadeIn: React.FC<{frames: number; children?: React.ReactNode}> = ({frames, children}) => {
  const f = useCurrentFrame();
  if (!frames) return <>{children}</>;
  return <div style={{position: 'absolute', inset: 0, opacity: clampO(f / frames)}}>{children}</div>;
};

export const FXStage: React.FC<{
  tl: any;
  assets: Record<string, React.ComponentType<any>>;
  opts: StageOpts;
  extra?: Record<string, (e: any, tl: any) => React.ReactNode>;      // 事件内合成（Sequence 局部帧域）
  extraFull?: Record<string, (e: any, tl: any) => React.ReactNode>;  // 全屏级合成（Sequence 局部帧域）
  hud?: {progressrail?: React.ComponentType<{chaps: any[]}>;
         watermark?: React.ComponentType<{tl?: any}>;
         subtitle?: React.ComponentType<any>};
}> = ({tl, assets, opts, extra, extraFull, hud}) => {
  const f = useCurrentFrame();
  const evs: any[] = tl.events;
  // HUD 类（progressrail/watermark/subtitle）走 hud 槽位渲染、不参与 full 判定 ——
  // 同原版 J061FullEdit：它们是根级常驻层，不在 TL.events 里。（GT 对齐实锤：
  // rail 事件从 0 起会被 find 永远选中，full 压暗/extraFull 全片失效）
  // ai_banner_muse同为常驻角标件：走 assets 表事件渲染，但排除出 full 判定，
  // 避免全片窗口从 0 起被永远首中、压暗失效（J061 rail 同类实锤）。
  const HUD_KINDS = new Set(['progressrail', 'watermark', 'subtitle', 'ai_banner_muse']);
  // 与原版 J061FullEdit 同一口径：active = start 序第一个命中事件（full 判定跟随它）
  const byStart = evs.filter((e: any) => !HUD_KINDS.has(e.kind)).sort((a: any, b: any) => a.start - b.start);
  const active = byStart.find((e: any) => f >= e.start && f < e.end);
  const full = !!active && opts.fullKinds.has(active.kind);
  const chaps = evs.filter((e: any) => e.kind === 'chapter')
    .map((e: any) => ({f0: e.start, id: e.id, label: e.data?.label ?? e.data?.text ?? e.text}));
  // 字幕事件的 data 是字幕的唯一真源（分块行/字号/点位/样式都在里面）——
  // classic 舞台以前只往 CaptionTrack 传了旧 ms 形 subs，style/bottom/margin/font_size 全丢，
  // 组件回退成 plate 样式（半透明深底板）+ 兜底字号，画布的 SubtitlePolicy 白写。
  const subEv: any = evs.find((e: any) => e.kind === 'subtitle');
  const subData: any = subEv?.data || {};
  const subLines = Array.isArray(subData.lines) && subData.lines.length ? subData.lines : undefined;

  const renderEv = (e: any) => {
    const Comp = assets[e.kind];
    // 两种事件形同构兼容：原版 manifest 扁平字段（扁平事件）/ VK scene 嵌套 data（shim 通道）
    const flat = {...e, ...(e.data || {})};
    let node: React.ReactNode = null;
    if (Comp) node = <Comp e={flat} />;
    if (extra && extra[e.kind]) node = <>{node}{extra[e.kind](e, tl)}</>;
    if (opts.chapterFadeIn && e.kind === 'chapter') {
      node = <FadeIn frames={opts.chapterFadeIn}>{node}</FadeIn>;
    }
    return (
      <Sequence key={e.id} from={e.start} durationInFrames={e.end - e.start} name={e.id}>
        {node}
      </Sequence>);
  };

  return (
    <AbsoluteFill style={{background: 'transparent', ...(opts.rootStyle || {})}}>
      {opts.fontNode}
      {full && active.kind !== 'broll' && <AbsoluteFill style={{background: opts.fullBg || '#060A13'}} />}
      {full && active.kind === 'broll' && <AbsoluteFill style={{background: opts.brollBg || '#0B0907'}} />}
      {!full && opts.ambient && <AbsoluteFill style={{background: opts.ambient as any}} />}
      {evs.filter((e: any) => e.kind !== 'float').map(renderEv)}
      {evs.filter((e: any) => e.kind === 'float').map(renderEv)}
      {extraFull && active && extraFull[active.kind] && extraFull[active.kind](active, tl)}
      {hud?.progressrail && <hud.progressrail chaps={chaps} />}
      {hud?.watermark && <hud.watermark tl={tl} />}
      {hud?.subtitle && <div data-fx-id="subtitle" style={{display: 'contents'}}>
        <hud.subtitle subs={tl.subs || []} lines={subLines}
          bottom={subData.bottom} margin={subData.margin} vkStyle={subData.style}
          highlight={subData.highlight || (tl as any).highlight || []}
          hideIn={(tl as any).hideIn} />
      </div>}
      {opts.tail && (
        <AbsoluteFill style={{background: opts.tail.bg, pointerEvents: 'none',
          opacity: interpolate(f, [tl.total_frames - opts.tail.frames, tl.total_frames - 1],
            [0, opts.tail.opacity], {extrapolateLeft: 'clamp', extrapolateRight: 'clamp'})}} />)}
    </AbsoluteFill>);
};
