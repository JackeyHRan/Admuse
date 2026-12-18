import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { DelayedSpinner, Icon, IconButton } from "@/components/ui";
import { useBus } from "@/lib/assistantBus";

const ChatView = lazy(() => import("@/views/ChatView"));

type Mode = "closed" | "open";

export default function MobileAssistant({ navigate, onOpenJob }: {
  navigate: (v: string, p?: string) => void;
  onOpenJob: (job: string) => void;
}) {
  const busState = useBus();
  const [mode, setMode] = useState<Mode>("closed");
  const [dragY, setDragY] = useState(0);
  const [dragging, setDragging] = useState(false);
  const dragRef = useRef<{ startX: number; startY: number; pointerId: number } | null>(null);
  const sheetRef = useRef<HTMLDivElement>(null);
  const fabRef = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(false);
  const closed = mode === "closed";

  const closeSheet = useCallback(() => {
    const active = document.activeElement;
    if (active instanceof HTMLElement && sheetRef.current?.contains(active)) active.blur();
    dragRef.current = null;
    setDragging(false);
    setDragY(0);
    setMode("closed");
  }, []);

  /* 元素发送/直发/新草稿（assistantBus.openSeq）：抽屉从收起弹起近全屏，chip 落位可见。
     用 ref 记已消费的 seq：挂载时不消费历史信号（桌面步骤的 openSeq 不应在移动端首挂时弹抽屉） */
  const lastOpenSeq = useRef(busState.openSeq);
  useEffect(() => {
    if (busState.openSeq !== lastOpenSeq.current) {
      lastOpenSeq.current = busState.openSeq;
      setMode((m) => (m === "closed" ? "open" : m));
    }
  }, [busState.openSeq]);

  /* 只约束最上层抽屉的焦点，不抢上层弹窗的 Esc / Tab。 */
  useEffect(() => {
    if (closed) return;
    const root = document.getElementById("root");
    const previousInert = root?.inert ?? false;
    if (root) root.inert = true;
    const sheet = sheetRef.current;
    const isTopmost = () => Array.from(document.querySelectorAll('[role="dialog"][aria-modal="true"]')).at(-1) === sheet;
    if (sheet && isTopmost() && !sheet.contains(document.activeElement)) sheet.focus({ preventScroll: true });
    const h = (e: KeyboardEvent) => {
      if (e.defaultPrevented || !isTopmost()) return;
      if (e.key === "Escape") {
        e.preventDefault();
        closeSheet();
      } else if (e.key === "Tab" && sheet) {
        const focusable = Array.from(sheet.querySelectorAll<HTMLElement>(
          'a[href], button, input, select, textarea, [tabindex], [contenteditable="true"]',
        )).filter(el => el.tabIndex >= 0 && !el.matches(":disabled") && !el.closest("[inert]")
          && el.getClientRects().length > 0 && getComputedStyle(el).visibility !== "hidden");
        const first = focusable[0], last = focusable.at(-1);
        const active = document.activeElement;
        if (!first || !focusable.includes(active as HTMLElement)
          || (e.shiftKey ? active === first : active === last)) {
          e.preventDefault();
          (e.shiftKey ? last ?? sheet : first ?? sheet).focus({ preventScroll: true });
        }
      }
    };
    window.addEventListener("keydown", h);
    return () => {
      window.removeEventListener("keydown", h);
      if (root) root.inert = previousInert;
    };
  }, [closed, closeSheet]);

  useEffect(() => {
    if (closed && wasOpen.current) fabRef.current?.focus({ preventScroll: true });
    wasOpen.current = !closed;
  }, [closed]);

  /* 跟随可见视口的高度和纵向偏移，底边始终落在键盘上方。 */
  const [viewport, setViewport] = useState(() => ({
    height: window.visualViewport?.height ?? window.innerHeight,
    offsetTop: window.visualViewport?.offsetTop ?? 0,
    innerHeight: window.innerHeight,
  }));
  useEffect(() => {
    const vv = window.visualViewport;
    const update = () => setViewport({
      height: vv?.height ?? window.innerHeight,
      offsetTop: vv?.offsetTop ?? 0,
      innerHeight: window.innerHeight,
    });
    update();
    vv?.addEventListener("resize", update);
    vv?.addEventListener("scroll", update);
    window.addEventListener("resize", update);
    return () => {
      vv?.removeEventListener("resize", update);
      vv?.removeEventListener("scroll", update);
      window.removeEventListener("resize", update);
    };
  }, []);
  const kbInset = Math.max(0, viewport.innerHeight - viewport.height - viewport.offsetTop);

  /* 下滑超过 40px 或轻点收起，其余移动松手归位。 */
  function onPointerDown(e: React.PointerEvent<HTMLDivElement>) {
    if (!e.isPrimary || e.button !== 0 || closed) return;
    dragRef.current = { startX: e.clientX, startY: e.clientY, pointerId: e.pointerId };
    setDragging(true);
    e.currentTarget.setPointerCapture(e.pointerId);
  }
  function onPointerMove(e: React.PointerEvent<HTMLDivElement>) {
    const d = dragRef.current;
    if (!d || d.pointerId !== e.pointerId) return;
    setDragY(Math.max(0, e.clientY - d.startY));
  }
  function onPointerUp(e: React.PointerEvent<HTMLDivElement>) {
    const d = dragRef.current;
    if (!d || d.pointerId !== e.pointerId) return;
    onPointerCancel();
    if (e.currentTarget.hasPointerCapture(e.pointerId)) e.currentTarget.releasePointerCapture(e.pointerId);
    const dy = e.clientY - d.startY;
    if (dy > 40 || Math.hypot(e.clientX - d.startX, dy) < 5) closeSheet();
  }
  function onPointerCancel() {
    dragRef.current = null;
    setDragging(false);
    setDragY(0);
  }

  const sheetStyle: React.CSSProperties = {
    top: `calc(${viewport.offsetTop + viewport.height * 0.08}px + env(safe-area-inset-top))`,
    height: `calc(${viewport.height * 0.92}px - env(safe-area-inset-top))`,
    transform: closed ? "translateY(105%)" : `translateY(${dragY}px)`,
  };

  return createPortal(
    <>
      {/* 遮罩（点击收起） */}
      <div
        className={`fixed inset-0 z-40 bg-black/28 backdrop-blur-[3px] transition-opacity duration-200 ${
          closed ? "pointer-events-none opacity-0" : "opacity-100"}`}
        onClick={closeSheet}
        aria-hidden />
      {/* 抽屉 */}
      <div
        ref={sheetRef} id="mobile-assistant-dialog" tabIndex={-1}
        className={`fixed inset-x-0 z-50 flex flex-col overflow-hidden rounded-t-[24px] border-t border-line bg-card shadow-[0_-12px_40px_rgba(0,0,0,0.14)] ${
          dragging ? "" : "transition-transform duration-300 ease-[cubic-bezier(0.32,0.72,0,1)]"
        }`}
        style={sheetStyle}
        role="dialog" aria-label="助手对话" aria-modal={!closed} aria-hidden={closed} inert={closed}
      >
        <div className="flex shrink-0 items-center bg-card px-2">
          <div
            onPointerDown={onPointerDown} onPointerMove={onPointerMove} onPointerUp={onPointerUp}
            onPointerCancel={onPointerCancel} onLostPointerCapture={onPointerCancel}
            className="flex h-11 flex-1 cursor-grab touch-none items-center justify-center active:cursor-grabbing"
            aria-hidden>
            <span className="h-[5px] w-9 rounded-full bg-press" />
          </div>
          <IconButton type="button" icon="close" label="关闭助手对话" className="h-11 w-11" onClick={closeSheet} />
        </div>
        <div className="min-h-0 flex-1 overflow-hidden">
          <Suspense fallback={<div className="flex h-full items-center justify-center text-ink4"><DelayedSpinner size={20} /></div>}>
            <ChatView
              key={busState.ctxCanvas ? `canvas:${busState.ctxCanvas.cid}` : "mobile-dock"}
              navigate={navigate}
              onOpenJob={onOpenJob}
              visible={!closed}
              safeBottom={kbInset === 0}
            />
          </Suspense>
        </div>
      </div>
      {/* FAB：收起态才显示 */}
      {(() => {
        const canvasBusy = Boolean(
          busState.ctxCanvas &&
          busState.canvasAgentBusy?.cid === busState.ctxCanvas.cid &&
          busState.canvasAgentBusy.busy,
        );
        const isLive = busState.live || canvasBusy;
        const canvasSelCount =
          busState.ctxCanvas && busState.canvasSelection.cid === busState.ctxCanvas.cid
            ? busState.canvasSelection.items.length
            : 0;
        const badgeCount = busState.ctxCanvas ? canvasSelCount : busState.running;
        return (
      <button
        ref={fabRef} type="button" tabIndex={closed ? 0 : -1} inert={!closed} aria-hidden={!closed}
        onClick={() => setMode("open")}
        aria-label={busState.ctxCanvas ? "打开画布 Agent 对话" : "打开助手对话"}
        aria-expanded={!closed} aria-controls="mobile-assistant-dialog"
        className={`fixed right-4 z-40 h-[52px] w-[52px] transition duration-200 active:scale-[0.94] ${
          closed ? "" : "pointer-events-none scale-90 opacity-0"}`}
        style={{ bottom: "calc(50px + env(safe-area-inset-bottom) + 14px)" }}>
        <span className="absolute inset-0 rounded-full grad-cta ring-1 ring-inset ring-white/35 shadow-pop" />
        <span className="absolute inset-0 flex items-center justify-center text-white">
          <Icon name={busState.ctxCanvas ? "sparkles" : "chat"} size={22} />
        </span>
        {isLive && (
          <span className="fab-dot absolute -right-0.5 -top-0.5 h-3.5 w-3.5 rounded-full border-2 border-white bg-acc" />
        )}
        {badgeCount > 0 && !isLive && (
          <span className="absolute -right-0.5 -top-0.5 flex h-5 min-w-[20px] items-center justify-center rounded-full border-2 border-white bg-acc px-1 font-mono text-[10px] font-semibold text-white">
            {badgeCount}
          </span>
        )}
      </button>
        );
      })()}
    </>, document.body
  );
}
