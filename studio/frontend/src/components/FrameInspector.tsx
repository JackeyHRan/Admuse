/* 成片画面上的元素拾取层（Chrome 检查器那种手感）。
 *
 * 覆盖在视频画面上：悬停吸附到最里面那一层（花字 / 字幕 / 角标 / 贴片），指针旁跟着
 * 一条深色小气泡说明这是谁；同一处叠了好几层时滚轮由内往外切；点一下就把这一层交给
 * 反馈弹窗；按住拖动仍然是框选（松手贴到附近元素的边上）。
 * 人物、商品、背景不是元素，指到那里最外层就是"整个镜头"。
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { Icon } from "@/components/ui";
import { boxToRegion, snapRegion, type FxHit, type FxSceneClient } from "@/lib/fxScene";
import type { FeedbackRegion } from "@/lib/useFeedbackDrag";

const DRAG_DISTANCE = 3;
const TIP_WIDTH = 224;

type Point = { x: number; y: number };

export default function FrameInspector({ scene, frame, onPick, onExit }: {
  scene: FxSceneClient;
  /** 当前播放头帧（悬停量的是这一帧的画面） */
  frame: number;
  onPick: (hit: FxHit | null, region: FeedbackRegion | null) => void;
  onExit: () => void;
}) {
  const host = useRef<HTMLDivElement>(null);
  const anchor = useRef<{ id: number; x: number; y: number; target: Element } | null>(null);
  const dragging = useRef(false);
  const token = useRef(0);
  const lastQuery = useRef("");
  const [hits, setHits] = useState<FxHit[]>([]);
  const [index, setIndex] = useState(0);
  const [point, setPoint] = useState<Point | null>(null);
  const [dragRect, setDragRect] = useState<FRect | null>(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");

  const size = useCallback(() => {
    const box = host.current?.getBoundingClientRect();
    return box && box.width > 0 && box.height > 0 ? box : null;
  }, []);

  const query = useCallback(async (event: { clientX: number; clientY: number }) => {
    const box = size();
    if (!box) return;
    lastPoint.current = { clientX: event.clientX, clientY: event.clientY };
    const nx = Math.min(1, Math.max(0, (event.clientX - box.left) / box.width));
    const ny = Math.min(1, Math.max(0, (event.clientY - box.top) / box.height));
    const key = `${frame}:${nx.toFixed(4)}:${ny.toFixed(4)}`;
    if (key === lastQuery.current) return;
    lastQuery.current = key;
    const mine = ++token.current;
    setPoint({ x: event.clientX - box.left, y: event.clientY - box.top });
    try {
      const found = await scene.hitsAt(frame, nx, ny);
      if (mine !== token.current) return;
      setHits(found);
      setIndex(0);
      setNote("");
    } catch (error) {
      if (mine !== token.current) return;
      setHits([]);
      setNote(error instanceof Error ? error.message : "这一帧的图形层读不出来");
    }
  }, [frame, scene, size]);

  // 换帧后原来那一组命中已经过期：清掉，等指针再动时重新量
  useEffect(() => {
    lastQuery.current = "";
    setHits([]);
    setIndex(0);
  }, [frame]);

  const lastPoint = useRef<{ clientX: number; clientY: number } | null>(null);
  const queryRef = useRef(query);
  queryRef.current = query;
  // 服务端量的时候某一层特效没跑起来：把原因说出来，别让人以为点不到是自己手抖
  const [, setTick] = useState(0);
  useEffect(() => scene.onNote(() => setTick((v) => v + 1)), [scene]);

  const pointOf = useCallback((event: { clientX: number; clientY: number }) => {
    const box = size();
    if (!box) return null;
    return {
      box,
      nx: Math.min(1, Math.max(0, (event.clientX - box.left) / box.width)),
      ny: Math.min(1, Math.max(0, (event.clientY - box.top) / box.height)),
    };
  }, [size]);

  function onPointerDown(event: React.PointerEvent<HTMLDivElement>) {
    if (event.button !== 0 || !event.isPrimary) return;
    anchor.current = { id: event.pointerId, x: event.clientX, y: event.clientY, target: event.currentTarget };
    dragging.current = false;
    event.currentTarget.setPointerCapture(event.pointerId);
  }

  function onPointerMove(event: React.PointerEvent<HTMLDivElement>) {
    const start = anchor.current;
    if (!start || start.id !== event.pointerId) {
      void query(event);
      return;
    }
    if (!dragging.current
      && Math.max(Math.abs(event.clientX - start.x), Math.abs(event.clientY - start.y)) < DRAG_DISTANCE) return;
    if (!dragging.current) {
      dragging.current = true;
      setHits([]);
    }
    const p = pointOf(event);
    if (!p) return;
    setDragRect({
      left: (Math.min(start.x, event.clientX) - p.box.left) / p.box.width,
      top: (Math.min(start.y, event.clientY) - p.box.top) / p.box.height,
      width: Math.abs(event.clientX - start.x) / p.box.width,
      height: Math.abs(event.clientY - start.y) / p.box.height,
    });
  }

  async function onPointerUp(event: React.PointerEvent<HTMLDivElement>) {
    const start = anchor.current;
    anchor.current = null;
    if (start?.target.hasPointerCapture?.(start.id)) start.target.releasePointerCapture(start.id);
    const wasDrag = dragging.current;
    dragging.current = false;
    const rect = dragRect;
    setDragRect(null);
    if (wasDrag && rect) {
      if (rect.width < 0.004 || rect.height < 0.004) return;
      try {
        const boxes = await scene.boxesAt(frame);
        const view = size();
        onPick(null, snapRegion(rect, boxes, scene.width, scene.height, view?.width, view?.height));
      } catch {
        onPick(null, rect);
      }
      return;
    }
    const p = pointOf(event);
    if (!p) return;
    setBusy(true);
    try {
      const found = await scene.hitsAt(frame, p.nx, p.ny);
      const chosen = found[Math.min(index, Math.max(0, found.length - 1))] || null;
      setHits(found);
      setIndex(0);
      if (chosen) onPick(chosen, null);
    } catch (error) {
      setNote(error instanceof Error ? error.message : "这一帧的图形层读不出来");
    } finally {
      setBusy(false);
    }
  }

  /* 点选期间滚轮只用来换层：让它滚页面，画面就从指针底下跑掉了 */
  function onWheel(event: React.WheelEvent<HTMLDivElement>) {
    event.preventDefault();
    event.stopPropagation();
    if (hits.length < 2) return;
    setIndex((i) => (i + (event.deltaY > 0 ? 1 : -1) + hits.length) % hits.length);
  }

  const active = hits[Math.min(index, Math.max(0, hits.length - 1))] || null;
  const outline = active ? boxToRegion(active.box, scene.width, scene.height) : null;
  const stageW = host.current?.clientWidth || 0;
  const stageH = host.current?.clientHeight || 0;
  const tipX = point ? Math.min(Math.max(8, point.x + 14), Math.max(8, stageW - TIP_WIDTH - 8)) : 0;
  const tipY = point ? Math.min(point.y + 18, Math.max(6, stageH - 84)) : 0;

  return <div
    ref={host}
    role="application"
    aria-label="画面元素拾取"
    tabIndex={-1}
    className="absolute inset-0 z-[3] cursor-crosshair touch-none select-none outline-none"
    onPointerDown={onPointerDown}
    onPointerMove={onPointerMove}
    onPointerUp={(event) => void onPointerUp(event)}
    onPointerCancel={() => { anchor.current = null; dragging.current = false; setDragRect(null); }}
    onWheel={onWheel}
    onPointerLeave={() => { if (!anchor.current) { setPoint(null); setHits([]); setIndex(0); } }}
  >
    {outline && !dragRect && <div aria-hidden className="pointer-events-none absolute rounded-[3px] border border-acc bg-acc/12 transition-[left,top,width,height] duration-75"
      style={{ left: `${outline.left * 100}%`, top: `${outline.top * 100}%`, width: `${outline.width * 100}%`, height: `${outline.height * 100}%` }} />}
    {dragRect && <div aria-hidden className="pointer-events-none absolute rounded-[3px] border-2 border-acc bg-acc/15 ring-1 ring-white"
      style={{ left: `${dragRect.left * 100}%`, top: `${dragRect.top * 100}%`, width: `${dragRect.width * 100}%`, height: `${dragRect.height * 100}%` }} />}
    {active && point && !dragRect && (
      <div aria-live="polite" className="pointer-events-none absolute z-[1] max-w-[224px] rounded-lg bg-[#1f2329]/92 px-2 py-1.5 text-[11px] leading-4 text-white shadow-lg backdrop-blur-sm"
        style={{ left: tipX, top: tipY, width: TIP_WIDTH }}>
        <div className="flex items-center gap-1 font-medium">
          <Icon name={active.role === "shot" ? "film" : "layers"} size={11} className="shrink-0 opacity-80" />
          <span className="min-w-0 truncate">{active.title}</span>
          {hits.length > 1 && <span className="ml-auto shrink-0 rounded bg-white/18 px-1 font-mono text-[10px] tabular-nums">{index + 1}/{hits.length}</span>}
        </div>
        <div className="mt-0.5 truncate font-mono text-[10px] text-white/70">{active.meta}</div>
        {scene.meta.aligned === false && (
          <div className="mt-0.5 text-[10px] text-warn">旧版特效渲染，框只能当参考</div>
        )}
        <div className="mt-1 flex items-center gap-1 border-t border-white/12 pt-1 text-[10px] text-white/65">
          <span>点击选中</span>
          {hits.length > 1 && <span>· 滚轮换层</span>}
          <span className="ml-auto">拖拽仍可框选</span>
        </div>
      </div>
    )}
    {!active && point && !dragRect && !note && (
      <div className="pointer-events-none absolute rounded-md bg-[#1f2329]/85 px-2 py-1 text-[11px] text-white/85"
        style={{ left: tipX, top: tipY }}>{busy ? "正在取这一帧…" : "指到画面上的字、贴片、角标或字幕行上"}</div>
    )}
    {note && !scene.error && <div role="alert" className="pointer-events-none absolute bottom-2 left-2 right-2 rounded-md bg-[#1f2329]/90 px-2 py-1 text-[11px] text-white/85">
      {note}
      <button type="button" className="pointer-events-auto ml-2 underline decoration-white/40" onClick={onExit}>退出拾取</button>
    </div>}
    {scene.error && <div role="status" aria-live="polite" className="pointer-events-none absolute bottom-2 left-2 right-2 max-h-32 overflow-auto whitespace-pre-wrap break-all rounded-md bg-[#1f2329]/90 px-2 py-1 text-[11px] leading-4 text-white/85">
      有一层特效没跑起来，这层点不到（其它元素照常）：{scene.error}
    </div>}
  </div>;
}

type FRect = { left: number; top: number; width: number; height: number };
