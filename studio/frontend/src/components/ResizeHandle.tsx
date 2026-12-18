import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

type Limit = number | (() => number);
type Edge = "left" | "right" | "top" | "bottom";
interface ResizeHandleProps {
  edge: Edge;
  label: string;
  min: Limit;
  max: Limit;
  onResize: (size: number) => void;
  onResizeStart?: () => (() => void);
  onResizeEnd?: () => void;
  onReset?: () => void;
  className?: string;
  disabled?: boolean;
}

export function usePanelSize(key: string, fallback: number | null): [number | null, (size: number | null) => void] {
  const [size, setSize] = useState<number | null>(() => {
    try {
      const stored = localStorage.getItem(key);
      const value = stored === null ? NaN : Number(stored);
      return Number.isFinite(value) && value > 0 ? value : fallback;
    } catch { return fallback; }
  });
  useEffect(() => {
    try {
      if (size === null) localStorage.removeItem(key);
      else localStorage.setItem(key, String(size));
    } catch { /* 浏览器存储不可用时仍可拖动。 */ }
  }, [key, size]);
  return [size, setSize];
}

function limits(min: Limit, max: Limit) {
  const lower = typeof min === "function" ? min() : min;
  const upper = typeof max === "function" ? max() : max;
  return { lower, upper: Math.max(lower, upper) };
}
const clamp = (value: number, lower: number, upper: number) => Math.min(upper, Math.max(lower, value));

/** 热区覆盖已有边线，不参与布局；拖动期间遮住 iframe，避免丢失指针。 */
export function ResizeHandle(props: ResizeHandleProps) {
  const { edge, label, className = "", disabled = false, onReset } = props;
  const horizontal = edge === "left" || edge === "right";
  const cursor = horizontal ? "col-resize" : "row-resize";
  const handleRef = useRef<HTMLDivElement>(null);
  const propsRef = useRef(props);
  useLayoutEffect(() => { propsRef.current = props; });
  const [dragging, setDragging] = useState(false);
  const [size, setSize] = useState(0);
  const cleanupRef = useRef<(() => void) | null>(null);
  const keyboardSizeRef = useRef<number | null>(null);

  useEffect(() => {
    const parent = handleRef.current?.parentElement;
    if (!parent) return;
    const measure = () => setSize(horizontal ? parent.clientWidth : parent.clientHeight);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(parent);
    return () => observer.disconnect();
  }, [horizontal]);
  useEffect(() => () => { cleanupRef.current?.(); }, []);
  useEffect(() => { if (disabled) cleanupRef.current?.(); }, [disabled]);

  function start(event: React.PointerEvent<HTMLDivElement>) {
    if (disabled || event.button !== 0 || cleanupRef.current) return;
    const handle = event.currentTarget;
    const parent = handle.parentElement;
    if (!parent) return;
    event.preventDefault();
    event.stopPropagation();
    keyboardSizeRef.current = null;
    handle.focus({ preventScroll: true });
    const rect = parent.getBoundingClientRect();
    const initial = horizontal ? rect.width : rect.height;
    const origin = horizontal ? event.clientX : event.clientY;
    const direction = edge === "left" || edge === "top" ? -1 : 1;
    const { lower, upper } = limits(propsRef.current.min, propsRef.current.max);
    const pointerId = event.pointerId;
    const rollback = propsRef.current.onResizeStart?.();
    let pending = initial;
    let frame = 0;
    let moved = false;
    const body = document.body;
    const oldCursor = body.style.cursor;
    body.style.cursor = cursor;
    body.classList.add("panel-resizing");
    setDragging(true);

    const apply = () => {
      frame = 0;
      if (moved) propsRef.current.onResize(pending);
    };
    const move = (e: PointerEvent) => {
      if (e.pointerId !== pointerId) return;
      e.preventDefault();
      pending = clamp(initial + direction * ((horizontal ? e.clientX : e.clientY) - origin), lower, upper);
      moved = true;
      if (!frame) frame = requestAnimationFrame(apply);
    };
    const cleanup = () => {
      cleanupRef.current = null;
      if (frame) cancelAnimationFrame(frame);
      window.removeEventListener("pointermove", move, true);
      window.removeEventListener("pointerup", finish, true);
      window.removeEventListener("pointercancel", finish, true);
      window.removeEventListener("blur", finish);
      window.removeEventListener("keydown", key, true);
      handle.removeEventListener("lostpointercapture", finish);
      if (handle.hasPointerCapture(pointerId)) handle.releasePointerCapture(pointerId);
      body.classList.remove("panel-resizing");
      body.style.cursor = oldCursor;
      setDragging(false);
    };
    const finish = (event?: Event) => {
      if (!cleanupRef.current || (event instanceof PointerEvent && event.pointerId !== pointerId)) return;
      if (frame) cancelAnimationFrame(frame);
      apply();
      cleanup();
      propsRef.current.onResizeEnd?.();
    };
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      e.stopImmediatePropagation();
      if (moved) {
        if (rollback) rollback();
        else propsRef.current.onResize(initial);
      }
      cleanup();
    };
    cleanupRef.current = cleanup;
    window.addEventListener("pointermove", move, { capture: true, passive: false });
    window.addEventListener("pointerup", finish, true);
    window.addEventListener("pointercancel", finish, true);
    window.addEventListener("blur", finish);
    window.addEventListener("keydown", key, true);
    handle.addEventListener("lostpointercapture", finish);
    try { handle.setPointerCapture(pointerId); } catch { /* 窗口监听仍负责结束拖动。 */ }
  }

  const range = limits(props.min, props.max);
  return <>
    <div
      ref={handleRef}
      role="separator"
      aria-label={label}
      aria-orientation={horizontal ? "vertical" : "horizontal"}
      aria-valuemin={Math.round(range.lower)}
      aria-valuemax={Math.round(range.upper)}
      aria-valuenow={Math.round(size)}
      aria-disabled={disabled || undefined}
      tabIndex={disabled ? -1 : 0}
      title={`${label}：拖动调整${onReset ? "，双击恢复默认" : ""}`}
      className={`panel-resize-handle panel-resize-${edge} ${dragging ? "is-dragging" : ""} ${className}`}
      onPointerDown={start}
      onBlur={() => { keyboardSizeRef.current = null; }}
      onDoubleClick={() => { keyboardSizeRef.current = null; onReset?.(); }}
      onKeyDown={event => {
        if (disabled || dragging) return;
        const negative = horizontal ? "ArrowLeft" : "ArrowUp";
        const positive = horizontal ? "ArrowRight" : "ArrowDown";
        if (![negative, positive, "Home", "End"].includes(event.key)) return;
        event.preventDefault();
        event.stopPropagation();
        const parent = handleRef.current?.parentElement;
        if (!parent) return;
        // 保存未吸附的键盘尺寸，连续方向键才能越过折叠阈值。
        const current = keyboardSizeRef.current ?? (horizontal ? parent.offsetWidth : parent.offsetHeight);
        const { lower, upper } = limits(propsRef.current.min, propsRef.current.max);
        const direction = edge === "left" || edge === "top" ? -1 : 1;
        const next = event.key === "Home" ? lower : event.key === "End" ? upper
          : current + (event.key === negative ? -1 : 1) * direction * (event.shiftKey ? 64 : 16);
        keyboardSizeRef.current = clamp(next, lower, upper);
        propsRef.current.onResize(keyboardSizeRef.current);
        propsRef.current.onResizeEnd?.();
      }}
    />
    {dragging && createPortal(<div className="panel-resize-shield" style={{ cursor }} aria-hidden />, document.body)}
  </>;
}
