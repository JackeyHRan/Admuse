import React, { useCallback, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";


/* ── 线性图标（1.5px stroke，currentColor）────────────────────────── */
const PATHS: Record<string, React.ReactNode> = {
  chat: <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />,
  film: <><rect x="2" y="4" width="20" height="16" rx="2" /><path d="M7 4v16M17 4v16M2 9h5M2 15h5M17 9h5M17 15h5" /></>,
  book: <><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" /><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" /></>,
  box: <><path d="M21 8l-9-5-9 5v8l9 5 9-5z" /><path d="M3 8l9 5 9-5M12 13v8" /></>,
  plus: <path d="M12 5v14M5 12h14" />,
  search: <><circle cx="11" cy="11" r="7" /><path d="M21 21l-4.3-4.3" /></>,
  send: <path d="M22 2L11 13M22 2l-7 20-4-9-9-4z" />,
  clip: <path d="M21.4 11.05l-9.19 9.19a6 6 0 0 1-8.49-8.49l9.19-9.19a4 4 0 0 1 5.66 5.66l-9.2 9.19a2 2 0 0 1-2.83-2.83l8.49-8.48" />,
  close: <path d="M18 6L6 18M6 6l12 12" />,
  check: <path d="M20 6L9 17l-5-5" />,
  clock: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 3" /></>,
  alert: <><circle cx="12" cy="12" r="9" /><path d="M12 8v4M12 16h.01" /></>,
  back: <path d="M15 18l-6-6 6-6" />,
  forward: <path d="M9 18l6-6-6-6" />,
  download: <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3" />,
  upload: <path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 9l5-5 5 5M12 15V3" />,
  edit: <path d="M12 20h9M16.5 3.5a2.12 2.12 0 0 1 3 3L7 19l-4 1 1-4z" />,
  crop: <path d="M6 3v13a2 2 0 0 0 2 2h13M3 6h13a2 2 0 0 1 2 2v13" />,
  range: <path d="M3 6h3v12H3M21 6h-3v12h3M9 12h6" />,
  undo: <><path d="M3 7v6h6" /><path d="M21 17a9 9 0 0 0-15-6.7L3 13" /></>,
  replay: <><path d="M23 4v6h-6" /><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10" /></>,
  doc: <><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" /><path d="M14 2v6h6" /></>,
  image: <><rect x="3" y="3" width="18" height="18" rx="2" /><circle cx="8.5" cy="8.5" r="1.5" /><path d="M21 15l-5-5L5 21" /></>,
  video: <><rect x="1" y="5" width="15" height="14" rx="2" /><path d="M23 7l-7 5 7 5z" /></>,
  music: <><path d="M9 18V5l12-2v13" /><circle cx="6" cy="18" r="3" /><circle cx="18" cy="16" r="3" /></>,
  mic: <><rect x="9" y="2" width="6" height="11" rx="3" /><path d="M5 10a7 7 0 0 0 14 0M12 17v5M8 22h8" /></>,
  user: <><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2" /><circle cx="12" cy="7" r="4" /></>,
  sparkle: <path d="M12 3l1.9 5.8L20 12l-6.1 3.2L12 21l-1.9-5.8L4 12l6.1-3.2z" />,
  inbox: <><path d="M22 12h-6l-2 3h-4l-2-3H2" /><path d="M5.45 5.11L2 12v6a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-6l-3.45-6.89A2 2 0 0 0 16.76 4H7.24a2 2 0 0 0-1.79 1.11z" /></>,
  menu: <path d="M4 6h16M4 12h16M4 18h16" />,
  layers: <path d="M12 2L2 7l10 5 10-5zM2 17l10 5 10-5M2 12l10 5 10-5" />,
  speaker: <><path d="M11 5L6 9H2v6h4l5 4z" /><path d="M15.5 8.5a5 5 0 0 1 0 7M19 5a9 9 0 0 1 0 14" /></>,
  trash: <path d="M3 6h18M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" />,
  at: <><circle cx="12" cy="12" r="4" /><path d="M16 8v5a3 3 0 0 0 6 0v-1a10 10 0 1 0-4 8" /></>,
  /* 图钉（会话置顶）：针头 + 针身 + 尖端 */
  pin: <><path d="M9 10.8a2 2 0 0 1-1.1 1.8l-1.8.9A2 2 0 0 0 5 15.2V16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1v-.8a2 2 0 0 0-1.1-1.7l-1.8-.9A2 2 0 0 1 15 10.8V7h1a2 2 0 0 0 0-4H8a2 2 0 0 0 0 4h1z" /><path d="M12 17v5" /></>,
  copy: <><rect x="9" y="9" width="13" height="13" rx="2" /><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" /></>,
  play: <path d="M8 5l11 7-11 7z" />,
  pause: <><rect x="6" y="4" width="4" height="16" rx="1" /><rect x="14" y="4" width="4" height="16" rx="1" /></>,
  stop: <rect x="6" y="6" width="12" height="12" rx="2" />,
  /* 引导插队（右向注入箭头）与后续排队（上箭头入列） */
  steer: <><path d="M5 12h14" /><path d="M13 6l6 6-6 6" /></>,
  queue: <><path d="M12 16V4" /><path d="M7 9l5-5 5 5" /><path d="M5 20h14" /></>,
  /* ⊘ 禁行标志：沙箱拒绝的命令专用（区别于失败 alert / 成功 check） */
  block: <><circle cx="12" cy="12" r="9" /><path d="M5.6 5.6l12.8 12.8" /></>,
  chevron: <path d="M6 9l6 6 6-6" />,
  /* ↓ 下箭头（带箭头杆，区别于 chevron 的 V 形）：同步到输入框按钮用 */
  "arrow-down": <><path d="M12 5v14" /><path d="M5 12l7 7 7-7" /></>,
  /* ↑ 上箭头：对话发送主按钮 */
  "arrow-up": <><path d="M12 19V5" /><path d="M5 12l7-7 7 7" /></>,
  /* 代码括号：画布文件编辑器 tab */
  code: <path d="M8 7l-5 5 5 5M16 7l5 5-5 5" />,
  panel: <><rect x="3" y="4" width="18" height="16" rx="2" /><path d="M15 4v16" /></>,
  /* 竖屏手机（样本库画幅标记）：竖长机身 + 屏幕线 */
  phone: <><rect x="7" y="2" width="10" height="20" rx="2" /><path d="M11 18h2" /></>,
  /* 桌面显示器（桌面端 PWA 独立应用安装与运行标识） */
  monitor: <><rect x="2" y="3" width="20" height="14" rx="2" /><path d="M8 21h8M12 17v4" /></>,
  /* 压缩/收拢（上下文压缩按钮与分隔线）：四角向内的箭头 */
  shrink: <path d="M8 3v3a2 2 0 0 1-2 2H3M16 3v3a2 2 0 0 0 2 2h3M8 21v-3a2 2 0 0 0-2-2H3M16 21v-3a2 2 0 0 1 2-2h3" />,
  /* 火焰（热点库）：外焰 + 内焰双层 */
  flame: <><path d="M12 22c4.4 0 7-2.9 7-6.8 0-3.1-1.8-5.6-3.5-7.6-.5-.6-1.4-.3-1.5.5-.1.9-.5 1.9-1.5 2.4 0-2.5-.8-5.6-3.3-8-.5-.5-1.4-.1-1.4.6 0 2.6-1.1 4.2-2.3 5.8C4.3 10.5 3 12.6 3 15.2 3 19.1 7.6 22 12 22z" /><path d="M12 22c1.9 0 3.2-1.4 3.2-3.2 0-1.7-1.2-2.9-2.3-4-.3-.3-.8-.2-.9.2-.2.7-.6 1.3-1.2 1.6" /></>,
  /* 靶心（策略）：三环同心圆 */
  target: <><circle cx="12" cy="12" r="9" /><circle cx="12" cy="12" r="4.5" /><circle cx="12" cy="12" r="0.5" /></>,
  /* 上升折线（趋势库）：折线 + 右上箭头 */
  trend: <><path d="M3 17l6-6 4 4 7-7" /><path d="M14 7h6v6" /></>,
  /* 雷达（创作雷达）：同心弧 + 扫描线 + 中心点 */
  /* 分享（iOS Safari 添加到主屏幕指引） */
  share: <><path d="M4 12v8a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8" /><polyline points="16 6 12 2 8 6" /><line x1="12" y1="2" x2="12" y2="15" /></>,
  /* 铃铛（任务完成系统通知开关） */
  bell: <><path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9" /><path d="M13.73 21a2 2 0 0 1-3.46 0" /></>,
  /* 偏好设置滑杆 */
  sliders: <><line x1="4" y1="21" x2="4" y2="14" /><line x1="4" y1="10" x2="4" y2="3" /><line x1="12" y1="21" x2="12" y2="12" /><line x1="12" y1="8" x2="12" y2="3" /><line x1="20" y1="21" x2="20" y2="16" /><line x1="20" y1="12" x2="20" y2="3" /><line x1="1" y1="14" x2="7" y2="14" /><line x1="9" y1="8" x2="15" y2="8" /><line x1="17" y1="16" x2="23" y2="16" /></>,
  /* 技能图标：sparkles / clapperboard / package / wand / zap / users */
  sparkles: <><path d="M12 3l1.6 4.4L18 9l-4.4 1.6L12 15l-1.6-4.4L6 9l4.4-1.6z" /><path d="M19 15l.9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9z" /><path d="M5 17l.6 1.4L7 19l-1.4.6L5 21l-.6-1.4L3 19l1.4-.6z" /></>,
  clapperboard: <><path d="M4 11v8a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8H4z" /><path d="M3 11l1.2-4.6A2 2 0 0 1 6.1 5l13.2-2.6a1 1 0 0 1 1.2.8l.5 2.5L4 11z" /><path d="M8 5l2.5 5M14 3.8L16.5 9" /></>,
  package: <><path d="M16.5 9.4l-9-5.2" /><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z" /><polyline points="3.27 6.96 12 12.01 20.73 6.96" /><line x1="12" y1="22.08" x2="12" y2="12" /></>,
  wand: <><path d="M15 4V2M15 16v-2M8 9h2M20 9h2M17.8 11.8L19 13M17.8 6.2L19 5M3 21l9-9M12.2 6.2L11 5" /></>,
  zap: <polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2" />,
  users: <><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2" /><circle cx="9" cy="7" r="4" /><path d="M23 21v-2a4 4 0 0 0-3-3.87" /><path d="M16 3.13a4 4 0 0 1 0 7.75" /></>,
  /* 网页 / 链接 / 外链 / 展开全屏 */
  globe: <><circle cx="12" cy="12" r="9" /><path d="M3 12h18" /><path d="M12 3a13.5 13.5 0 0 1 0 18a13.5 13.5 0 0 1 0-18z" /></>,
  link: <><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71" /><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71" /></>,
  external: <><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" /><polyline points="15 3 21 3 21 9" /><line x1="10" y1="14" x2="21" y2="3" /></>,
  expand: <><polyline points="15 3 21 3 21 9" /><polyline points="9 21 3 21 3 15" /><line x1="21" y1="3" x2="14" y2="10" /><line x1="3" y1="21" x2="10" y2="14" /></>,
  /* 磁铁（导轨吸附开关）：内外两道 U 形，两个极头开口朝上 */
  magnet: <><path d="M4 4v6a8 8 0 0 0 16 0V4" /><path d="M8 4v6a4 4 0 0 0 8 0V4" /></>,
  /* 适应全片（导轨一键看全）：左右边框 + 双向箭头 */
  fit: <><path d="M3 5v14M21 5v14" /><path d="M7 12h10" /><path d="M9 9l-3 3 3 3M15 9l3 3-3 3" /></>,
  sun: <><circle cx="12" cy="12" r="4.2" /><path d="M12 2v2.2M12 19.8V22M2 12h2.2M19.8 12H22M4.9 4.9l1.6 1.6M17.5 17.5l1.6 1.6M19.1 4.9l-1.6 1.6M6.5 17.5l-1.6 1.6" /></>,
  moon: <path d="M20.5 14.4A8.6 8.6 0 0 1 9.6 3.5a8.6 8.6 0 1 0 10.9 10.9z" />,
  /* 节点画布与微调控制 */
  canvas: <><rect x="3" y="4" width="7" height="7" rx="1.6" /><rect x="14" y="13" width="7" height="7" rx="1.6" /><path d="M10 7.5h2a2 2 0 0 1 2 2v7" /></>,
  redo: <><path d="M21 7v6h-6" /><path d="M3 17a9 9 0 0 1 15-6.7L21 13" /></>,
  frame: <><path d="M4 8V6a2 2 0 0 1 2-2h2M16 4h2a2 2 0 0 1 2 2v2M20 16v2a2 2 0 0 1-2 2h-2M8 20H6a2 2 0 0 1-2-2v-2" /><circle cx="12" cy="12" r="2.5" /></>,
  "step-back": <><path d="M6 6v12" /><path d="M18 6l-8 6 8 6z" /></>,
  "step-forward": <><path d="M18 6v12" /><path d="M6 6l8 6-8 6z" /></>,
  lock: <><rect x="5" y="11" width="14" height="10" rx="2" /><path d="M8 11V7a4 4 0 0 1 8 0v4" /></>,
  shield: <><path d="M12 2.5l7.5 3.2v5.8c0 4.9-3.2 8.7-7.5 10-4.3-1.3-7.5-5.1-7.5-10V5.7L12 2.5z" /><path d="M9.2 12.2l2 2 3.8-4" /></>,
  duplicate: <><rect x="8" y="8" width="12" height="12" rx="2" /><path d="M16 8V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v8a2 2 0 0 0 2 2h2" /></>,
  more: <><circle cx="5" cy="12" r="1.2" /><circle cx="12" cy="12" r="1.2" /><circle cx="19" cy="12" r="1.2" /></>,
  branch: <><circle cx="6" cy="6" r="2.5" /><circle cx="18" cy="18" r="2.5" /><path d="M8.5 6H13a3 3 0 0 1 3 3v6.5" /></>,
};

export function Icon({ name, size = 16, className }: { name: string; size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden>
      {PATHS[name] || PATHS.box}
    </svg>
  );
}

const SPINNER_SPOKES = Array.from({ length: 12 }, (_, i) => ({
  angle: i * 30,
  opacity: i === 0 ? 1 : +(0.15 + ((i - 1) / 10) * 0.73).toFixed(2),
}));

export function Spinner({ size = 16, className }: { size?: number; className?: string }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      className={`apple-spinner inline-block shrink-0 align-[-2px] text-ink3 ${className || ""}`}
      role="img"
      aria-label="加载中"
    >
      {SPINNER_SPOKES.map(({ angle, opacity }) => (
        <line
          key={angle}
          x1="12"
          y1="2.6"
          x2="12"
          y2="6.6"
          stroke="currentColor"
          strokeWidth="2.2"
          strokeLinecap="round"
          opacity={opacity}
          transform={`rotate(${angle} 12 12)`}
        />
      ))}
    </svg>
  );
}

/** 延迟 120ms 再淡入的加载指示器：极短切换不闪烁，较慢加载时柔顺过渡 */
export function DelayedSpinner({ size = 16, className = "" }: { size?: number; className?: string }) {
  return (
    <span className={`delayed-fade-in inline-flex items-center justify-center ${className}`}>
      <Spinner size={size} />
    </span>
  );
}

/** 缓存感知渐显图片：命中内存/磁盘缓存时 首帧零延迟直显，网络加载完成时顺滑淡入微缩 */
export function FadeImage({ className = "", onLoad, src, ...rest }: React.ImgHTMLAttributes<HTMLImageElement>) {
  const imgRef = useRef<HTMLImageElement | null>(null);
  const [instantSrc, setInstantSrc] = useState<string | undefined>();
  const [readySrc, setReadySrc] = useState<string | undefined>();

  useLayoutEffect(() => {
    const el = imgRef.current;
    if (el && el.complete && el.naturalWidth > 0) {
      setInstantSrc(src);
      setReadySrc(src);
    } else {
      setInstantSrc(undefined);
      setReadySrc(undefined);
    }
  }, [src]);

  const instant = !!src && instantSrc === src;
  const ready = !!src && readySrc === src;
  const revealCls = instant
    ? "opacity-100"
    : `transition-[opacity,transform] duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] ${
        ready ? "opacity-100 scale-100" : "opacity-0 scale-[1.02]"
      }`;

  return (
    <img
      ref={imgRef}
      src={src}
      onLoad={(e) => {
        setReadySrc(src);
        onLoad?.(e);
      }}
      className={`${revealCls} ${className}`}
      {...rest}
    />
  );
}

/* ── Button：cta(品牌渐变·主 CTA) / primary(链路蓝·主要操作) / danger(破坏性操作) / secondary / ghost ── */
export function Button({
  variant = "secondary", size = "md", icon, children, className, ...rest
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "cta" | "primary" | "danger" | "secondary" | "ghost"; size?: "md" | "sm"; icon?: string;
}) {
  const v = {
    // border-0 而非 border-transparent：1px 透明描边 + 渐变底 + 亚像素定位会在 Chromium 下
    // 让左侧描边带采样到渐变远端色（紫色 1px 细线，左下角呈小钩）。border-box 下去掉描边外框尺寸不变。
    cta: "grad-cta text-white border-0",
    primary: "bg-acc text-white border-transparent shadow-[0_1px_2px_rgba(0,122,255,0.22),inset_0_1px_0_rgba(255,255,255,0.18)] hover:bg-accd",
    danger: "bg-bad text-white border-transparent shadow-[0_1px_2px_rgba(255,59,48,0.22),inset_0_1px_0_rgba(255,255,255,0.18)] hover:bg-badd",
    secondary: "bg-card text-ink2 border-line shadow-[0_1px_2px_rgba(0,0,0,0.03)] hover:border-line2 hover:bg-raise/80",
    ghost: "bg-transparent text-ink3 border-transparent hover:bg-raise hover:text-ink",
  }[variant];
  const s = size === "md"
    ? "h-9 gap-1.5 rounded-[10px] px-4 text-[13.5px]"
    : "h-7 gap-1 rounded-[8px] px-2.5 text-[12px]";
  return (
    <button
      {...rest}
      className={`inline-flex select-none items-center justify-center border font-medium tracking-[-0.01em] transition duration-150 ease-out active:scale-[0.97] disabled:pointer-events-none disabled:opacity-45 ${v} ${s} ${className || ""}`}
    >
      {icon && <Icon name={icon} size={size === "md" ? 15 : 13} />}
      {children}
    </button>
  );
}

/* 图标按钮（方形 ghost 语义） */
export function IconButton({ icon, label, size = 16, className, ...rest }:
  React.ButtonHTMLAttributes<HTMLButtonElement> & { icon: string; label: string; size?: number }) {
  return (
    <button {...rest} title={label} aria-label={label}
      className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-[10px] text-ink3 transition duration-150 hover:bg-press hover:text-ink active:scale-[0.95] disabled:pointer-events-none disabled:opacity-45 ${className || ""}`}>
      <Icon name={icon} size={size} />
    </button>
  );
}

/* ── 复制到剪贴板（studio 常跑 http 非安全上下文，navigator.clipboard 可能不可用，带兜底）── */
export async function copyText(t: string): Promise<boolean> {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(t);
      return true;
    }
  } catch { /* fall through */ }
  try {
    const ta = document.createElement("textarea");
    ta.value = t;
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    const ok = document.execCommand("copy");
    ta.remove();
    return ok;
  } catch {
    return false;
  }
}

/* 「刚拖选了文字」判定：可点击卡片里的数据文字允许选中复制（select-text），
   但选中结束那次 click 不应再触发卡片动作（跳转/seek/setVer），否则一复制就误触 */
export function isSelecting(): boolean {
  try { return !!window.getSelection()?.toString(); } catch { return false; }
}


export function hashPath(v: string, p?: string): string {
  if (!p) return `#/${v}`;
  return `#/${v}/${p.split("/").map(encodeURIComponent).join("/")}`;
}

/* 这次点击是否带「新标签/新窗口」意图：Ctrl/Cmd/Shift/Alt+click 或中键（button=1）。
   非导航型 onClick 想区分时用（导航型直接交给 Link，不需要自己判断） */
export function isNativeNav(e: React.MouseEvent): boolean {
  return !!(e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button === 1);
}

export function Link({ to, className, children, onClick, ...rest }: {
  to: [string, string?];
  className?: string; children?: React.ReactNode;
  onClick?: React.MouseEventHandler<HTMLAnchorElement>;
} & Omit<React.AnchorHTMLAttributes<HTMLAnchorElement>, "href" | "onClick" | "className" | "children">) {
  return (
    <a href={hashPath(to[0], to[1])} className={className} onClick={onClick} {...rest}>
      {children}
    </a>
  );
}

/* 小复制按钮：点后图标弹性打勾，1.5s 后回显 */
export function CopyButton({ text, label = "复制", className }: { text: string; label?: string; className?: string }) {
  const [ok, setOk] = useState(false);
  return (
    <button
      title={label}
      aria-label={label}
      onClick={async (e) => {
        e.stopPropagation();
        if (await copyText(text)) {
          setOk(true);
          setTimeout(() => setOk(false), 1500);
        }
      }}
      className={`inline-flex h-6 shrink-0 items-center gap-1 rounded-md px-1.5 text-[11px] leading-none transition active:scale-[0.95] ${
        ok ? "bg-oks/70 text-okd" : "text-ink4 hover:bg-raise hover:text-ink2"
      } ${className || ""}`}>
      <Icon name={ok ? "check" : "copy"} size={12} className={ok ? "copy-check-pop text-ok" : undefined} />
      <span>{ok ? "已复制" : "复制"}</span>
    </button>
  );
}

/* ── Tag：全圆角胶囊标签（无描边，仅用于状态与分类）────────────────────── */
export function Tag({ children, tone = "default", title }: {
  children: React.ReactNode; tone?: "default" | "info" | "ok" | "bad" | "warn" | "violet"; title?: string;
}) {
  const map = {
    default: "bg-raise text-ink3",
    info: "bg-accs text-accd",
    ok: "bg-oks text-okd",
    bad: "bg-bads text-badd",
    warn: "bg-warns text-warnd",
    violet: "bg-violets text-violetd",
  }[tone];
  return (
    <span title={title} className={`inline-flex shrink-0 items-center rounded-full px-2 py-px text-[11px] font-medium leading-[18px] ${map}`}>
      {children}
    </span>
  );
}

/* ── 任务四态徽章（T-04：排队/生成中/成功/失败 一眼可分）──────────────── */
export function StatusBadge({ status }: { status?: string }) {
  if (status === "done") {
    return <span className="inline-flex items-center gap-1 rounded-full bg-oks px-2 py-px text-[11px] font-medium leading-[20px] text-okd"><Icon name="check" size={11} />已完成</span>;
  }
  if (status === "failed") {
    return <span className="inline-flex items-center gap-1 rounded-full bg-bads px-2 py-px text-[11px] font-medium leading-[20px] text-badd"><Icon name="alert" size={11} />失败</span>;
  }
  if (status === "queued") {
    return <span className="inline-flex items-center gap-1 rounded-full bg-violets px-2 py-px text-[11px] font-medium leading-[20px] text-violetd"><Icon name="clock" size={11} className="animate-pulse" />排队中</span>;
  }
  return <span className="inline-flex items-center gap-1 rounded-full bg-warns px-2 py-px text-[11px] font-medium leading-[20px] text-warnd"><Spinner size={10} className="text-warnd" /><span className="ai-shimmer-warn">生成中</span></span>;
}

function useExitClose() {
  const [closing, setClosing] = useState(false);
  const timerRef = useRef<number | null>(null);
  useEffect(() => () => { if (timerRef.current != null) clearTimeout(timerRef.current); }, []);
  const requestClose = useCallback((cb: () => void) => {
    if (closing) return;
    const reduced = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduced) { cb(); return; }
    setClosing(true);
    timerRef.current = window.setTimeout(() => { timerRef.current = null; cb(); }, 155);
  }, [closing]);
  return { closing, requestClose };
}

/* ── Modal：20px 圆角 / 毛玻璃遮罩 / 对称弹性进出 / Esc + 点遮罩可关 ─────── */
export function Modal({ title, subtitle, onClose, children, footer, wide, closeImmediately }: {
  title: string; subtitle?: string; onClose: () => void;
  children: React.ReactNode; footer?: React.ReactNode; wide?: boolean; closeImmediately?: boolean;
}) {
  const { closing, requestClose } = useExitClose();
  const dismiss = closeImmediately ? onClose : () => requestClose(onClose);
  const closeRef = useRef(dismiss);
  const dialog = useRef<HTMLDivElement>(null);
  closeRef.current = dismiss;

  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      const top = Array.from(document.querySelectorAll('[role="dialog"][aria-modal="true"]')).at(-1);
      if (e.key === "Escape" && !e.defaultPrevented && top === dialog.current) {
        e.preventDefault(); closeRef.current();
      }
    };
    const previousOverflow = document.body.style.overflow;
    window.addEventListener("keydown", h);
    document.body.style.overflow = "hidden";
    return () => { window.removeEventListener("keydown", h); document.body.style.overflow = previousOverflow; };
  }, []);
  return createPortal(
    <div ref={dialog} className={`fixed inset-0 z-50 flex items-center justify-center bg-black/28 backdrop-blur-[5px] px-3 pt-[max(12px,env(safe-area-inset-top))] pb-[max(12px,env(safe-area-inset-bottom))] md:p-6 ${closing ? "backdrop-out" : "backdrop-in"}`}
      onClick={() => closeRef.current()} role="dialog" aria-modal="true" aria-label={title}>
      <div className={`flex max-h-[min(90vh,calc(100dvh-24px))] w-full flex-col overflow-hidden rounded-[20px] border border-line bg-card shadow-pop ${closing ? "modal-out" : "modal-in"} ${wide ? "max-w-[1080px]" : "max-w-[640px]"}`}
        onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start justify-between gap-4 border-b border-line/80 px-4 py-3.5 sm:px-5">
          <div className="min-w-0">
            <div className="truncate text-[16px] font-semibold tracking-[-0.015em] leading-6 text-ink" title={title}>{title}</div>
            {subtitle && <div className="mt-0.5 truncate text-[12px] leading-4 text-ink4">{subtitle}</div>}
          </div>
          <IconButton icon="close" label="关闭" onClick={() => closeRef.current()} className="-mr-2 -mt-1" />
        </div>
        <div className="min-h-0 flex-1 overflow-auto p-4 sm:p-5">{children}</div>
        {footer && <div className="flex flex-wrap items-center justify-end gap-2 border-t border-line/80 bg-bg/50 px-4 py-3 sm:px-5 [&>button]:shrink-0">{footer}</div>}
      </div>
    </div>, document.body
  );
}

/* ── Empty：图标 + 原因 + 下一步动作（I-03）────────────────────────────── */
export function Empty({ icon = "inbox", title, desc, action }: {
  icon?: string; title: string; desc?: string;
  action?: { label: string; icon?: string; onClick: () => void };
}) {
  return (
    <div className="flex flex-col items-center justify-center px-6 py-14 text-center">
      <div className="mb-3.5 flex h-12 w-12 items-center justify-center rounded-2xl bg-raise text-ink4 ring-1 ring-inset ring-line">
        <Icon name={icon} size={22} />
      </div>
      <div className="text-[14px] font-semibold tracking-[-0.01em] text-ink2">{title}</div>
      {desc && <div className="mt-1 max-w-[340px] text-[12px] leading-5 text-ink4">{desc}</div>}
      {action && (
        <Button variant="secondary" size="sm" icon={action.icon || "forward"} className="mt-4" onClick={action.onClick}>
          {action.label}
        </Button>
      )}
    </div>
  );
}

/* ── ErrorBox：原因 + 恢复路径（I-04）─────────────────────────────────── */
export function ErrorBox({ text, onRetry, retrying, className }: {
  text: string; onRetry?: () => void; retrying?: boolean; className?: string;
}) {
  return (
    <div className={`flex items-start gap-2.5 rounded-xl border border-bad/20 bg-bads px-3.5 py-2.5 ${className || ""}`}>
      <Icon name="alert" size={15} className="mt-0.5 shrink-0 text-bad" />
      <div className="min-w-0 flex-1 whitespace-pre-wrap break-words text-[12px] leading-5 text-badd">{text}</div>
      {onRetry && (
        <Button variant="secondary" size="sm" icon="replay" onClick={onRetry} disabled={retrying}>
          {retrying ? "重试中" : "重试"}
        </Button>
      )}
    </div>
  );
}

/* ── Skeleton：加载占位（I-02 / F-04）────────────────────────────────── */
export function Skeleton({ className }: { className?: string }) {
  return <div className={`skel ${className || ""}`} />;
}

export function SkeletonCards({ count = 6, media = true, mediaClass = "aspect-video w-full rounded-none", minCol = "230px", gridClass, body }: {
  count?: number; media?: boolean; mediaClass?: string; minCol?: string;
  /** 传了就用跟真实卡片同一套栅格（列宽/间距一致，避免加载完卡片跳一下） */
  gridClass?: string;
  /** 传了就替换默认的三行占位正文，用来对齐真实卡片的内容高度 */
  body?: React.ReactNode;
}) {
  return (
    <div className={gridClass ? `grid ${gridClass}` : "grid gap-4"}
      style={gridClass ? undefined : { gridTemplateColumns: `repeat(auto-fill,minmax(${minCol},1fr))` }}>
      {Array.from({ length: count }).map((_, i) => (
        <div key={i} className="overflow-hidden rounded-2xl border border-line bg-card shadow-card">
          {media && <Skeleton className={mediaClass} />}
          {body ?? <div className="space-y-2 p-3.5">
            <Skeleton className="h-3.5 w-1/3" />
            <Skeleton className="h-3.5 w-full" />
            <Skeleton className="h-3 w-1/2" />
          </div>}
        </div>
      ))}
    </div>
  );
}

/* ── Tabs：下划线滑轨式（GPU translate3d 滑动，首挂不乱飞，hover 轻胶囊底）────── */
export function Tabs<T extends string>({ tabs, value, onChange, counts }: {
  tabs: readonly { key: T; label: string; icon?: string }[];
  value: T; onChange: (v: T) => void; counts?: Partial<Record<T, number>>;
}) {
  const listRef = useRef<HTMLDivElement | null>(null);
  const [ink, setInk] = useState<{ x: number; w: number; ready: boolean }>({ x: 0, w: 0, ready: false });

  const measure = useCallback((animate: boolean) => {
    const list = listRef.current;
    if (!list) return;
    const btn = list.querySelector<HTMLElement>('[role="tab"][aria-selected="true"]');
    if (!btn) { setInk((s) => (s.w === 0 ? s : { x: 0, w: 0, ready: false })); return; }
    const x = btn.offsetLeft + 8;
    const w = Math.max(12, btn.offsetWidth - 16);
    setInk((prev) => ({ x, w, ready: animate && prev.w > 0 }));
    if (btn.offsetLeft < list.scrollLeft) {
      list.scrollTo({ left: Math.max(0, btn.offsetLeft - 8), behavior: animate ? "smooth" : "auto" });
    } else if (btn.offsetLeft + btn.offsetWidth > list.scrollLeft + list.clientWidth) {
      list.scrollTo({ left: btn.offsetLeft + btn.offsetWidth - list.clientWidth + 8, behavior: animate ? "smooth" : "auto" });
    }
  }, []);

  useLayoutEffect(() => {
    measure(ink.w > 0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value, tabs.length, counts]);

  useEffect(() => {
    const el = listRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => measure(false));
    ro.observe(el);
    return () => ro.disconnect();
  }, [measure]);

  return (
    <div ref={listRef} className="relative flex shrink-0 gap-1 overflow-x-auto border-b border-line/80 max-md:[scrollbar-width:none] max-md:[&::-webkit-scrollbar]:hidden" role="tablist">
      {tabs.map((t) => {
        const active = t.key === value;
        const n = counts?.[t.key];
        return (
          <button key={t.key} role="tab" aria-selected={active} onClick={() => onChange(t.key)}
            className={`relative flex shrink-0 items-center gap-1.5 rounded-t-lg px-2.5 pb-2.5 pt-2 text-[13px] transition-colors duration-150 ${
              active ? "font-semibold text-ink" : "text-ink3 hover:bg-raise hover:text-ink"
            }`}>
            {t.icon && <Icon name={t.icon} size={14} className={active ? "text-acc transition-colors" : "text-ink4 transition-colors"} />}
            {t.label}
            {n != null && n > 0 && (
              <span className={`rounded-full px-1.5 text-[10.5px] leading-4 transition-colors ${active ? "bg-accs font-semibold text-accd" : "bg-raise text-ink4"}`}>
                {n}
              </span>
            )}
          </button>
        );
      })}
      {ink.w > 0 && (
        <span
          aria-hidden
          className="pointer-events-none absolute bottom-0 left-0 h-[2.5px] rounded-full bg-acc"
          style={{
            width: ink.w,
            transform: `translate3d(${ink.x}px, 0, 0)`,
            transition: ink.ready
              ? "transform 260ms cubic-bezier(0.32, 0.72, 0, 1), width 260ms cubic-bezier(0.32, 0.72, 0, 1)"
              : "none",
          }}
        />
      )}
    </div>
  );
}

/* ── SegmentedTabs：Apple 滑动白药丸分段控制器（GPU translate3d，首挂不乱飞）──── */
export function SegmentedTabs<T extends string>({ tabs, value, onChange, counts, size = "md", className = "" }: {
  tabs: readonly { key: T; label: string; icon?: string; dot?: boolean }[];
  value: T; onChange: (v: T) => void; counts?: Partial<Record<T, number>>;
  size?: "sm" | "md"; className?: string;
}) {
  const listRef = useRef<HTMLDivElement | null>(null);
  const [pill, setPill] = useState<{ x: number; w: number; ready: boolean }>({ x: 0, w: 0, ready: false });

  const measure = useCallback((animate: boolean) => {
    const list = listRef.current;
    if (!list) return;
    const btn = list.querySelector<HTMLElement>('[role="tab"][aria-selected="true"]');
    if (!btn) { setPill((s) => (s.w === 0 ? s : { x: 0, w: 0, ready: false })); return; }
    const x = btn.offsetLeft;
    const w = btn.offsetWidth;
    setPill((prev) => ({ x, w, ready: animate && prev.w > 0 }));
    if (btn.offsetLeft < list.scrollLeft + 4) {
      list.scrollTo({ left: Math.max(0, btn.offsetLeft - 4), behavior: animate ? "smooth" : "auto" });
    } else if (btn.offsetLeft + btn.offsetWidth > list.scrollLeft + list.clientWidth - 4) {
      list.scrollTo({ left: btn.offsetLeft + btn.offsetWidth - list.clientWidth + 4, behavior: animate ? "smooth" : "auto" });
    }
  }, []);

  useLayoutEffect(() => {
    measure(pill.w > 0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value, tabs.length, counts, size]);

  useEffect(() => {
    const el = listRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => measure(false));
    ro.observe(el);
    return () => ro.disconnect();
  }, [measure]);

  const itemCls = size === "sm"
    ? "h-[26px] gap-1 px-2.5 text-[12px]"
    : "h-[30px] gap-1.5 px-3 text-[12.5px] sm:h-[28px]";

  return (
    <div ref={listRef} role="tablist"
      className={`relative inline-flex max-w-full items-center overflow-x-auto rounded-[11px] bg-press p-[3px] [scrollbar-width:none] [&::-webkit-scrollbar]:hidden ${className}`}>
      {pill.w > 0 && (
        <span
          aria-hidden
          className="pointer-events-none absolute bottom-[3px] left-0 top-[3px] rounded-[8.5px] bg-card shadow-[0_1px_3px_rgba(0,0,0,0.08),0_1px_1px_rgba(0,0,0,0.04)] ring-1 ring-line"
          style={{
            width: pill.w,
            transform: `translate3d(${pill.x}px, 0, 0)`,
            transition: pill.ready
              ? "transform 250ms cubic-bezier(0.32, 0.72, 0, 1), width 250ms cubic-bezier(0.32, 0.72, 0, 1)"
              : "none",
          }}
        />
      )}
      {tabs.map((t) => {
        const active = t.key === value;
        const n = counts?.[t.key];
        return (
          <button key={t.key} type="button" role="tab" aria-selected={active} onClick={() => onChange(t.key)}
            className={`relative z-[1] inline-flex shrink-0 cursor-pointer select-none items-center rounded-[8.5px] transition-colors duration-150 ${itemCls} ${
              active ? "font-semibold text-ink" : "font-medium text-ink3 hover:text-ink"
            }`}>
            {t.icon && <Icon name={t.icon} size={size === "sm" ? 12.5 : 13.5} className={active ? "text-acc" : "text-ink4"} />}
            <span>{t.label}</span>
            {t.dot && <span className="h-1.5 w-1.5 rounded-full bg-ok" />}
            {n != null && n > 0 && (
              <span className={`rounded-full px-1.5 font-mono text-[10px] leading-4 ${
                active ? "bg-accs text-accd" : "bg-press text-ink3"
              }`}>{n}</span>
            )}
          </button>
        );
      })}
    </div>
  );
}

/* ── SearchInput：Spotlight 式内凹搜索框（聚焦展开白底+柔光蓝环）────────── */
export function SearchInput({ value, onChange, placeholder, className }: {
  value: string; onChange: (v: string) => void; placeholder?: string; className?: string;
}) {
  return (
    <div className={`relative ${className || ""}`}>
      <Icon name="search" size={14} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-ink4" />
      <input value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder}
        className="h-9 w-full rounded-[10px] border border-transparent bg-raise pl-8 pr-8 text-[16px] text-ink outline-none transition duration-150 placeholder:text-ink4 hover:bg-press focus:border-acc/50 focus:bg-card focus:shadow-[0_0_0_3px_rgba(0,122,255,0.12)] sm:h-8 sm:text-[13px]" />
      {value && (
        <button aria-label="清除搜索" onClick={() => onChange("")}
          className="absolute right-1.5 top-1/2 flex h-6 w-6 -translate-y-1/2 items-center justify-center rounded-full text-ink4 transition hover:bg-press hover:text-ink2">
          <Icon name="close" size={12} />
        </button>
      )}
    </div>
  );
}

/* ── Select：与 SearchInput 同质感的 Apple HIG 内凹下拉选择器 ──────────── */
export const SELECT_CLS =
  "h-9 appearance-none cursor-pointer rounded-[10px] border border-transparent bg-raise pl-3 pr-7 text-[16px] font-medium text-ink2 outline-none transition duration-150 hover:bg-press focus:border-acc/50 focus:bg-card focus:shadow-[0_0_0_3px_rgba(0,122,255,0.12)] sm:h-8 sm:text-[13px]";

export function Select({ className, children, ...rest }: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select {...rest} className={`${SELECT_CLS} ${className || ""}`}>
      {children}
    </select>
  );
}

/* ── MobileBackLink：移动端二级子页统一返回胶囊（桌面走侧栏自动隐藏）────── */
export function MobileBackLink({ to = ["assets"], label = "资产库" }: { to?: [string, string?]; label?: string }) {
  return (
    <Link to={to}
      className="-ml-1 mb-0.5 inline-flex select-none items-center gap-0.5 rounded-lg px-1.5 py-0.5 text-[12.5px] font-medium text-acc transition hover:bg-accs md:hidden">
      <Icon name="back" size={14} />{label}
    </Link>
  );
}

/* ── ImageLightbox：全站统一大图预览灯箱（毛玻璃暗底 / Esc 关闭 / 对称弹性缩放）── */
export function ImageLightbox({ src, alt, onClose }: { src: string; alt?: string; onClose: () => void }) {
  const { closing, requestClose } = useExitClose();
  const closeRef = useRef(() => requestClose(onClose));
  closeRef.current = () => requestClose(onClose);

  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.stopImmediatePropagation(); closeRef.current(); }
    };
    window.addEventListener("keydown", h, true);
    return () => window.removeEventListener("keydown", h, true);
  }, []);
  return (
    <div className={`fixed inset-0 z-[75] flex flex-col items-center justify-center bg-black/72 p-4 backdrop-blur-md md:p-8 ${closing ? "backdrop-out" : "backdrop-in"}`}
      onClick={() => closeRef.current()} role="dialog" aria-modal="true" aria-label={alt || "图片预览"}>
      <button type="button" aria-label="关闭预览" onClick={() => closeRef.current()}
        className="absolute right-4 top-[max(16px,env(safe-area-inset-top))] flex h-9 w-9 items-center justify-center rounded-full bg-white/14 text-white transition hover:bg-white/24 active:scale-95">
        <Icon name="close" size={18} />
      </button>
      <img src={src} alt={alt || ""} onClick={(e) => e.stopPropagation()}
        className={`${closing ? "modal-out" : "modal-in"} max-h-[84dvh] max-w-full rounded-2xl object-contain shadow-pop`} />
      {alt && <div className="mt-3 max-w-[80vw] truncate text-[12.5px] text-white/80">{alt}</div>}
    </div>
  );
}

/* ── ConfirmDialog：替代浏览器原生 window.confirm 的轻量确认弹层（含对称退出动效）── */
export function ConfirmDialog({ title, desc, confirmText = "确认", cancelText = "取消", danger, onConfirm, onCancel }: {
  title: string; desc?: string; confirmText?: string; cancelText?: string;
  danger?: boolean; onConfirm: () => void; onCancel: () => void;
}) {
  const { closing, requestClose } = useExitClose();
  const cancelRef = useRef(() => requestClose(onCancel));
  cancelRef.current = () => requestClose(onCancel);
  const confirmRef = useRef(() => requestClose(onConfirm));
  confirmRef.current = () => requestClose(onConfirm);

  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !e.isComposing) {
        e.preventDefault();
        e.stopImmediatePropagation();
        cancelRef.current();
      }
    };
    window.addEventListener("keydown", h, true);
    return () => window.removeEventListener("keydown", h, true);
  }, []);
  return (
    <div className={`fixed inset-0 z-[90] flex items-center justify-center bg-black/32 px-4 backdrop-blur-[5px] ${closing ? "backdrop-out" : "backdrop-in"}`}
      onClick={() => cancelRef.current()} role="alertdialog" aria-modal="true" aria-label={title}>
      <div className={`${closing ? "modal-out" : "modal-in"} w-full max-w-[400px] overflow-hidden rounded-[20px] border border-line bg-card p-5 shadow-pop`}
        onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start gap-3">
          <span className={`mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl ${danger ? "bg-bads text-bad" : "bg-accs text-acc"}`}>
            <Icon name={danger ? "alert" : "check"} size={18} />
          </span>
          <div className="min-w-0 flex-1">
            <div className="text-[15.5px] font-semibold tracking-[-0.015em] leading-6 text-ink">{title}</div>
            {desc && <div className="mt-1 whitespace-pre-line text-[13px] leading-5 text-ink3">{desc}</div>}
          </div>
        </div>
        <div className="mt-5 flex items-center justify-end gap-2">
          <Button type="button" variant="secondary" autoFocus={!!danger} onClick={() => cancelRef.current()}>{cancelText}</Button>
          <Button type="button" variant={danger ? "danger" : "primary"} autoFocus={!danger} onClick={() => confirmRef.current()}>{confirmText}</Button>
        </div>
      </div>
    </div>
  );
}


export function PageHeader({ title, desc, children, back, titleWide }: {
  title: string; desc?: string; children?: React.ReactNode;
  /* back.to 给了就是真锚点：Ctrl/Cmd+click、中键可开新标签；onClick 仍可做副作用 */
  back?: { label: string; to?: [string, string?]; onClick?: () => void }; titleWide?: boolean;
}) {
  return (
    <div className="flex min-h-[40px] flex-col gap-1.5 py-1 sm:flex-row sm:items-center sm:gap-3 sm:py-0">
      <div className="flex min-w-0 flex-1 items-center gap-2.5">
        {back && (back.to ? (
          <Link to={back.to} onClick={back.onClick ? () => back.onClick!() : undefined}
            className="-ml-1 inline-flex shrink-0 items-center gap-0.5 rounded-lg px-1.5 py-0.5 text-[12.5px] font-medium text-acc transition hover:bg-accs">
            <Icon name="back" size={14} />{back.label}
          </Link>
        ) : (
          <button onClick={back.onClick}
            className="-ml-1 inline-flex shrink-0 items-center gap-0.5 rounded-lg px-1.5 py-0.5 text-[12.5px] font-medium text-acc transition hover:bg-accs">
            <Icon name="back" size={14} />{back.label}
          </button>
        ))}
        {/* titleWide：标题吃满剩余宽（只留 truncate 兜底），长标题页用 */}
        <h1 className={titleWide
          ? "min-w-0 flex-1 truncate text-[21px] font-semibold tracking-[-0.022em] leading-7 text-ink"
          : "shrink-0 max-w-[65vw] truncate text-[21px] font-semibold tracking-[-0.022em] leading-7 text-ink sm:max-w-[360px]"}>{title}</h1>
        {desc && (
          <span className="hidden min-w-0 flex-1 truncate text-[12px] leading-4 text-ink4 md:inline" title={desc}>· {desc}</span>
        )}
      </div>
      {children && <div className="flex min-w-0 flex-wrap items-center justify-end gap-2">{children}</div>}
    </div>
  );
}


export function Chip({ ref_: r, onRemove, onInsert }: {
  ref_: { label: string; meta?: string; thumb?: string; t0?: number; t1?: number; text: string };
  onRemove: () => void; onInsert?: () => void;
}) {
  return (
    <span className="chip-pop inline-flex max-w-full items-center gap-1.5 rounded-lg border border-acc/25 bg-accs py-1 pl-1.5 pr-1">
      {r.thumb ? (
        <img src={r.thumb} alt="" className="h-5 w-[18px] shrink-0 rounded object-cover" />
      ) : (
        <span className="flex h-5 w-[18px] shrink-0 items-center justify-center rounded bg-acc/15 text-accd">
          <Icon name="at" size={11} />
        </span>
      )}
      <button onClick={onInsert} title="把引用文本插进输入框"
        className="min-w-0 truncate font-mono text-[11px] font-medium text-accd hover:underline">
        {r.label}
      </button>
      <span className="truncate text-[11px] text-ink3">
        {r.meta}{r.t0 != null && r.t1 != null ? ` · ${Math.floor(r.t0 / 60)}:${String(Math.round(r.t0 % 60)).padStart(2, "0")}–${Math.floor(r.t1 / 60)}:${String(Math.round(r.t1 % 60)).padStart(2, "0")}` : ""}
      </span>
      <button onClick={onRemove} aria-label={`移除引用 ${r.label}`}
        className="-mr-0.5 -my-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-ink4 transition hover:bg-acc/15 hover:text-ink">
        <Icon name="close" size={11} />
      </button>
    </span>
  );
}

/* ── Apple 阻尼折叠容器：保证展开有首帧 0fr→1fr 过渡、收起立即 inert + 焦点归还，播完动画后再卸载重 DOM ── */
export function SmoothCollapse({
  id,
  open,
  className = "",
  unmountOnClose = true,
  children,
}: {
  id?: string;
  open: boolean;
  className?: string;
  unmountOnClose?: boolean;
  children: React.ReactNode;
}) {
  const autoId = useId();
  const effectiveId = id || autoId;
  const [mounted, setMounted] = useState(open);
  const [expanded, setExpanded] = useState(open);
  const containerRef = useRef<HTMLDivElement | null>(null);

  useLayoutEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    if (!open) {
      const active = document.activeElement;
      if (active instanceof HTMLElement && el.contains(active)) {
        const escapedId =
          typeof CSS !== "undefined" && typeof CSS.escape === "function"
            ? CSS.escape(effectiveId)
            : effectiveId;
        let trigger: HTMLElement | null = document.querySelector<HTMLElement>(
          `[aria-controls="${escapedId}"]`,
        );
        if (!trigger || trigger.offsetParent === null || el.contains(trigger)) {
          trigger = null;
          const prev = el.previousElementSibling;
          if (prev instanceof HTMLElement) {
            const cand = prev.matches("button, [role='button'], [aria-expanded]")
              ? prev
              : prev.querySelector<HTMLElement>("button[aria-expanded], [role='button'][aria-expanded]");
            if (cand && cand.offsetParent !== null && !el.contains(cand)) {
              trigger = cand;
            }
          }
        }
        if (!trigger && el.parentElement) {
          const cand = el.parentElement.querySelector<HTMLElement>("[aria-expanded]");
          if (cand && cand.offsetParent !== null && !el.contains(cand)) {
            trigger = cand;
          }
        }
        if (trigger) {
          trigger.focus({ preventScroll: true });
        } else {
          active.blur();
        }
      }
      el.inert = true;
    } else {
      el.inert = false;
    }
  }, [open, mounted, effectiveId]);

  useEffect(() => {
    const reduced =
      typeof window !== "undefined" &&
      !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (open) {
      setMounted(true);
      if (reduced) {
        setExpanded(true);
        return;
      }
      let raf2 = 0;
      const raf1 = requestAnimationFrame(() => {
        raf2 = requestAnimationFrame(() => setExpanded(true));
      });
      return () => {
        cancelAnimationFrame(raf1);
        if (raf2) cancelAnimationFrame(raf2);
      };
    }
    setExpanded(false);
    if (!unmountOnClose) return;
    if (reduced) {
      setMounted(false);
      return;
    }
    const timer = window.setTimeout(() => setMounted(false), 190);
    return () => window.clearTimeout(timer);
  }, [open, unmountOnClose]);

  if (unmountOnClose && !mounted) return null;

  return (
    <div
      ref={containerRef}
      id={effectiveId}
      aria-hidden={!open}
      className={`grid transition-[grid-template-rows,opacity] duration-[180ms] ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none ${
        expanded ? "grid-rows-[1fr] opacity-100" : "pointer-events-none grid-rows-[0fr] opacity-0"
      } ${className}`}
    >
      <div className="min-h-0 overflow-hidden">{children}</div>
    </div>
  );
}
