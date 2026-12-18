// shim.tsx —— 工单特效运行时垫片（videokit TSX 通道的 seek 桥）。
//
// 目的：让画布里的 TSX 组件在 CDP seek 流里运行，提供与组件源码一致的 API：
//   · interpolate / spring / Easing / measureSpring：确定性数值实现，来自
//     本目录 vk-fx-math.ts；bundle 只含 React 与本地数值实现，不引入外部动画包；
//   · Sequence：窗口、帧偏移与 absolute-fill 布局语义
//     （layout 默认 'absolute-fill' = 子级包一层 inset:0 容器；layout='none' = 裸渲染；
//      出窗 [from, from+duration) 不渲染；子级 useCurrentFrame 取窗内相对帧）；
//   · OffthreadVideo：帧精确 <video>（seek 时同步写 currentTime，CDP 流程等
//     window.__vkfxPending 归零）；截图门 =「seek 已解码」∪「已有当前帧数据」——
//     窗首帧新挂载 <video> 时 currentTime 初值 0，恰等目标 t=0，不触发 seek 也要等
//     loadeddata，否则 CDP 会抢在首帧数据到达前截图；VKFX_NO_VIDEO=1 时渲染透明占位；
//   · staticFile：window.VKFX_STATIC 名映射（数据层资产名 → file:// URI；已是 URI 的值直接放行）。
//
// 修改本文件后跑 bench/fx_psnr.py 复核现有基线。
import React, {createContext, useContext, useEffect, useRef} from 'react';
import {Easing, interpolate, measureSpring, spring} from './vk-fx-math';

export {Easing, interpolate, measureSpring, spring};

type CtxT = {frame: number; fps: number; width: number; height: number};
const Ctx = createContext<CtxT>({frame: 0, fps: 24, width: 768, height: 1344});

// 根提供者（boot 每帧 seek 时重建）：
export const FXRoot: React.FC<CtxT & {children?: React.ReactNode}> = ({frame, fps, width, height, children}) =>
  <Ctx.Provider value={{frame, fps, width, height}}>{children}</Ctx.Provider>;

export const useCurrentFrame = () => useContext(Ctx).frame;
export const useVideoConfig = () => {
  const c = useContext(Ctx);
  return {fps: c.fps, width: c.width, height: c.height, durationInFrames: Infinity};
};

export const Sequence: React.FC<{
  from?: number; durationInFrames?: number;
  layout?: 'absolute-fill' | 'none';
  name?: string; className?: string;
  style?: React.CSSProperties; width?: number; height?: number;
  children?: React.ReactNode;
}> = ({from = 0, durationInFrames = Infinity, layout = 'absolute-fill', name, style, width, height, children}) => {
  const outer = useContext(Ctx);
  const f = outer.frame - from;
  const inWin = durationInFrames > 0 && f >= 0 && f < durationInFrames;
  const content = inWin ? <Ctx.Provider value={{...outer, frame: f}}>{children}</Ctx.Provider> : null;
  if (layout === 'none') {
    return <>{content}</>;
  }
  const st: React.CSSProperties = {position: 'absolute', top: 0, left: 0, right: 0, bottom: 0};
  if (width != null) st.width = width;
  if (height != null) st.height = height;
  // Guards locate the event through its Sequence name without changing layout.
  return <div data-fx-id={name} style={{...st, ...(style || {})}}>{content}</div>;
};

export const AbsoluteFill: React.FC<{style?: React.CSSProperties; className?: string; children?: React.ReactNode}> =
  ({style, className, children}) => (
    <div className={className}
      style={{position: 'absolute', top: 0, left: 0, right: 0, bottom: 0, ...(style || {})}}>{children}</div>);

export const Img: React.FC<{src: string; style?: React.CSSProperties; alt?: string}> = ({src, style, alt}) => (
  <img src={src} alt={alt ?? ''} style={style} />);

export const staticFile = (n: string): string => {
  const w = window as any;
  if (w.VKFX_STATIC && w.VKFX_STATIC[n]) return w.VKFX_STATIC[n];
  return n;   // 已是 file:// URI（compile 侧 URI 化过）→ 直接放行
};

const NO_VIDEO = (): boolean => (window as any).VKFX_NO_VIDEO === 1;

export const OffthreadVideo: React.FC<{
  src: string; style?: React.CSSProperties; startFrom?: number;
  muted?: boolean; loop?: boolean; playbackRate?: number;
}> = ({src, style, startFrom = 0, muted = true}) => {
  const ref = useRef<HTMLVideoElement | null>(null);
  const {frame, fps} = useContext(Ctx);
  // Sequence 语义：窗内媒体随相对帧偏移（J061 组件全靠这个做段跟嘴型同步）；
  // startFrom 单位秒（J061 组件全部传 0）。
  const t = frame / fps + (startFrom || 0);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const needSeek = Math.abs(el.currentTime - t) > 1 / fps / 2;
    // 无需 seek 且已有当前帧数据（readyState≥2）→ 位置与数据都对，直接放行。
    if (!needSeek && el.readyState >= 2) return;
    // 截图门（J232 f20 黑帧，）：needSeek → 'seeked'（新位置帧已解码，含数据未到的情况）；
    // 无 seek 但无数据（新挂载、t=0 恰等初值）→ 'loadeddata'（首帧数据到达）。
    window.__vkfxPending = (window.__vkfxPending || 0) + 1;
    const done = () => { window.__vkfxPending = Math.max(0, (window.__vkfxPending || 0) - 1); };
    if (needSeek) {
      el.onseeked = done;
      el.currentTime = t;
    } else {
      el.onloadeddata = done;
    }
  });
  if (NO_VIDEO()) {
    return <div style={{width: '100%', height: '100%', ...(style || {})}} />;
  }
  return (
    <video ref={ref} src={staticFile(src)} muted={muted} playsInline preload="auto"
      style={{width: '100%', height: '100%', ...(style || {})}} />);
};

export const Audio: React.FC<{src?: string; volume?: number}> = () => null;
