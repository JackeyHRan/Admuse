import { useCallback, useEffect, useRef, useState } from "react";
import type { PointerEvent } from "react";

export type FeedbackRegion = { left: number; top: number; width: number; height: number };
type DragSelection = { bounds: FeedbackRegion; region: FeedbackRegion };
type DragAnchor = {
  id: number;
  x: number;
  y: number;
  target: Element;
  bounds: FeedbackRegion;
  started: boolean;
};

const DRAG_DISTANCE = 3;
const fraction = (value: number, length: number) => Math.max(0, Math.min(1, value / length));

/* 拖完浏览器还会补发一个 click。松手点落在弹窗遮罩上时，这个 click 会立刻把
   刚弹出来的窗关掉，用户看到的就是「框画出来了，松手什么都没有」。 */
function swallowNextClick() {
  const swallow = (event: MouseEvent) => { event.preventDefault(); event.stopPropagation(); };
  window.addEventListener("click", swallow, { capture: true, once: true });
  window.setTimeout(() => window.removeEventListener("click", swallow, true), 400);
}

export function useFeedbackDrag({ horizontal = false, getBounds, onDragStart, onSelect }: {
  horizontal?: boolean;
  getBounds?: (event: PointerEvent<HTMLDivElement>) => FeedbackRegion | null;
  onDragStart?: () => void;
  onSelect: (region: FeedbackRegion) => void;
}) {
  const anchor = useRef<DragAnchor | null>(null);
  const suppressClick = useRef(false);
  const drawn = useRef<FeedbackRegion | null>(null);   // 拖动过程中最后画出来的框
  const [selection, setSelection] = useState<DragSelection | null>(null);

  const reset = useCallback(() => {
    const drag = anchor.current;
    anchor.current = null;
    drawn.current = null;
    if (drag?.target.hasPointerCapture(drag.id)) drag.target.releasePointerCapture(drag.id);
    setSelection(null);
  }, []);

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key !== "Escape" || event.defaultPrevented || !anchor.current) return;
      event.preventDefault();
      suppressClick.current = true;
      reset();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [reset]);

  function selectedRegion(drag: DragAnchor, event: PointerEvent<HTMLDivElement>): FeedbackRegion | null {
    const { x, y, bounds } = drag;
    const dx = Math.abs(event.clientX - x);
    const dy = Math.abs(event.clientY - y);
    // 任一方向超过阈值就算拖拽：快速斜着甩一下常常只有一轴够，两轴都要就会白做。
    if (Math.max(dx, dy) < DRAG_DISTANCE) return null;
    if (horizontal && event.pointerType === "touch" && dx <= dy) return null;
    const x1 = fraction(x - bounds.left, bounds.width);
    const x2 = fraction(event.clientX - bounds.left, bounds.width);
    const y1 = fraction(y - bounds.top, bounds.height);
    const y2 = fraction(event.clientY - bounds.top, bounds.height);
    if (x1 === x2 || (!horizontal && y1 === y2)) return null;
    return { left: Math.min(x1, x2), top: Math.min(y1, y2), width: Math.abs(x1 - x2), height: Math.abs(y1 - y2) };
  }

  function update(event: PointerEvent<HTMLDivElement>, finished: boolean) {
    const drag = anchor.current;
    if (!drag || drag.id !== event.pointerId) return;
    // 直接用松手事件的坐标。浏览器可以合并移动事件，React 也可能尚未绘制选框。
    // 松手坐标偶尔会贴回按下点（快速拖动时最后一帧被吞），所以画过的框就是用户的选择。
    const region = selectedRegion(drag, event) || drawn.current;
    if (Math.max(Math.abs(event.clientX - drag.x), Math.abs(event.clientY - drag.y)) >= DRAG_DISTANCE) {
      suppressClick.current = true;
    }
    if (region || drag.started) {
      event.preventDefault();
      const textSelection = window.getSelection();
      if (textSelection?.anchorNode && event.currentTarget.contains(textSelection.anchorNode)) textSelection.removeAllRanges();
      if (!drag.started) {
        drag.started = true;
        onDragStart?.();
      }
    }
    if (finished) {
      reset();
      if (region) {
        swallowNextClick();
        onSelect(region);
      }
    } else {
      drawn.current = region;
      setSelection(region ? { bounds: drag.bounds, region } : null);
    }
  }

  return {
    selection,
    reset,
    handlers: {
      onPointerDown(event: PointerEvent<HTMLDivElement>) {
        if (event.button !== 0 || !event.isPrimary || anchor.current) return;
        suppressClick.current = false;
        if (event.shiftKey || !(event.target instanceof Element) ||
            event.target.closest("button, input, select, textarea, a, [contenteditable]")) return;
        const bounds = getBounds ? getBounds(event) : event.currentTarget.getBoundingClientRect();
        if (!bounds?.width || !bounds.height) return;
        // 由原始命中元素捕获。原地单击仍可定位镜头或使用原生播放器。
        event.target.setPointerCapture(event.pointerId);
        anchor.current = { id: event.pointerId, x: event.clientX, y: event.clientY, target: event.target, bounds, started: false };
      },
      onPointerMove: (event: PointerEvent<HTMLDivElement>) => update(event, false),
      onPointerUp: (event: PointerEvent<HTMLDivElement>) => update(event, true),
      onPointerCancel(event: PointerEvent<HTMLDivElement>) {
        if (anchor.current?.id === event.pointerId) reset();
      },
      onLostPointerCapture(event: PointerEvent<HTMLDivElement>) {
        if (anchor.current?.id === event.pointerId) reset();
      },
      onClickCapture(event: React.MouseEvent<HTMLDivElement>) {
        if (!suppressClick.current || event.detail === 0) return;
        suppressClick.current = false;
        event.preventDefault();
        event.stopPropagation();
      },
    },
  };
}
