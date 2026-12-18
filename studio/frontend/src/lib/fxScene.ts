/* 成片图形层的元素拾取客户端。
 *
 * 服务端按"这一版成片当时渲染的场景页"重建出一张透明图形层（fxscene.py），挂在沙箱
 * iframe 里；这里只做三件事：按帧取元素方框、把指针位置换算成"点中了哪几层"、
 * 把结果说成人话（花字/字幕/镜头）。
 *
 * 坐标一律用场景页自身的像素（= 成片画幅像素），调用方除以宽高换成百分比，
 * 与截图里的框选区域同一套坐标，所以元素框和手画框可以混用。
 */
import { apiUrl } from "./api";

const CACHE_FRAMES = 240;
const REQUEST_TIMEOUT = 90000;

export type FxBox = {
  e: string; t: "text" | "media" | "panel" | "group";
  x: number; y: number; w: number; h: number;
  s: string; z: number; full: boolean;
};
export type FxEventMeta = {
  id: string; kind: string; label: string; layer: string; layerCn: string;
  start: number; end: number; text: string;
};
export type FxShotMeta = { id: string; kind: string; start: number; end: number };
export type FxSubMeta = { text: string; start: number; end: number };
export type FxLayerMeta = {
  ok: boolean;
  reason?: string;
  job?: string; run?: string;
  width?: number; height?: number; fps?: number;
  total_frames?: number; seconds?: number;
  /** true=场景与成片同源可精确点选；false=这一版成片由旧版特效渲染，位置对不上；null/缺省=没有渲染记账可查 */
  aligned?: boolean | null;
  events?: FxEventMeta[]; shots?: FxShotMeta[]; subs?: FxSubMeta[];
  warnings?: string[];
};

export type FxRect = { x: number; y: number; w: number; h: number };
/** 一层的命中结果：element = 具体元素，group = 同一元素的整体框，shot = 整个镜头 */
export type FxHit = {
  role: "element" | "group" | "shot";
  box: FxRect;
  title: string;
  detail: string;
  meta: string;
  eventId?: string;
  kind?: string;
  text: string;
  start: number;
  end: number;
};

const clamp01 = (v: number) => Math.min(1, Math.max(0, v));

/** 工单页 → 服务端：这一版成片有哪些可拾取的元素 */
export async function fetchFxLayers(job: string, run?: string): Promise<FxLayerMeta> {
  const qs = new URLSearchParams();
  if (run) qs.set("run", run);
  try {
    const r = await fetch(apiUrl(`/api/jobs/${encodeURIComponent(job)}/fx-layers${qs.size ? `?${qs}` : ""}`));
    if (!r.ok) return { ok: false, reason: "这一版暂时无法解析画面元素" };
    return (await r.json()) as FxLayerMeta;
  } catch {
    return { ok: false, reason: "无法连接服务，元素拾取暂不可用" };
  }
}

/** 元素方框由服务端 headless Chrome 量（场景页从磁盘打开，没有跨域这回事），这里只做取件与换算。 */
export class FxSceneClient {
  readonly meta: FxLayerMeta;
  private cache = new Map<number, FxBox[]>();
  private inflight = new Map<number, Promise<FxBox[]>>();
  private chain: Promise<unknown> = Promise.resolve();
  private failure = "";
  private noteListeners = new Set<() => void>();
  private closed = false;

  constructor(meta: FxLayerMeta) {
    this.meta = meta;
    this.failure = (meta.warnings || []).find((w) => w.includes("未跑起来") || w.includes("旧版")) || "";
  }

  get frameCount(): number { return this.meta.total_frames || 0; }
  get fps(): number { return this.meta.fps || 24; }
  get width(): number { return this.meta.width || 1080; }
  get height(): number { return this.meta.height || 1920; }
  /** 这一层特效没定位成功时的原因（其它元素照常可点） */
  get error(): string { return this.failure; }

  dispose() {
    this.closed = true;
    this.cache.clear();
    this.inflight.clear();
  }

  /** 某一层没定位成功（页面报错 / 取不到）时通知宿主刷新提示 */
  onNote(fn: () => void): () => void {
    this.noteListeners.add(fn);
    return () => { this.noteListeners.delete(fn); };
  }

  private fail(message: string) {
    if (!message || this.failure === message) return;
    this.failure = message;
    for (const fn of this.noteListeners) { try { fn(); } catch { /* 单个订阅者失败不影响其它 */ } }
  }

  /** 某一帧的元素方框（帧号自动夹到成片范围内；同一帧只取一次） */
  boxesAt(frame: number): Promise<FxBox[]> {
    const f = Math.max(0, Math.min(Math.max(0, this.frameCount - 1), Math.round(frame || 0)));
    const cached = this.cache.get(f);
    if (cached) return Promise.resolve(cached);
    const pending = this.inflight.get(f);
    if (pending) return pending;
    const run = this.chain.then(() => {
      const again = this.cache.get(f);
      if (again) return again;
      return this.request(f);
    });
    this.chain = run.catch(() => {});
    return run;
  }

  private request(frame: number): Promise<FxBox[]> {
    if (this.closed) return Promise.reject(new Error("已关闭"));
    const qs = new URLSearchParams({ frames: String(frame) });
    if (this.meta.run) qs.set("run", this.meta.run);
    const job = this.meta.job || "";
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), REQUEST_TIMEOUT);
    const task = fetch(apiUrl(`/api/jobs/${encodeURIComponent(job)}/fx-boxes?${qs}`), { signal: controller.signal })
      .then(async (r) => {
        const data = await r.json().catch(() => ({} as any));
        if (!r.ok || !data?.ok) throw new Error(String(data?.detail || "画面元素取不到"));
        if (data.warning) this.fail(String(data.warning));
        const boxes = (data.frames?.[String(frame)] || []) as FxBox[];
        this.remember(frame, boxes);
        return boxes;
      })
      .catch((error) => {
        const message = error?.name === "AbortError"
          ? "这一帧的画面元素读取超时（服务端正在准备这一版的画面，稍等再点一次）"
          : String(error?.message || error);
        // 超时是一次性的，不当成"这层坏了"挂住提示
        if (error?.name !== "AbortError") this.fail(message);
        throw new Error(message);
      })
      .finally(() => {
        window.clearTimeout(timer);
        this.inflight.delete(frame);
      });
    this.inflight.set(frame, task);
    return task;
  }

  private remember(frame: number, boxes: FxBox[]) {
    this.cache.set(frame, boxes);
    while (this.cache.size > CACHE_FRAMES) {
      const oldest = this.cache.keys().next();
      if (oldest.done) break;
      this.cache.delete(oldest.value);
    }
  }

  /** 帧号 → 该帧在轴上的镜头 */
  shotAt(frame: number): FxShotMeta | null {
    const t = frame / this.fps;
    const shots = this.meta.shots || [];
    for (const s of shots) {
      if (t >= s.start - 0.001 && t < s.end) return s;
      // 末帧落在最后一镜的收尾点上
    }
    const last = shots[shots.length - 1];
    return last && t >= last.end - 0.05 ? last : null;
  }

  eventOf(id: string): FxEventMeta | undefined {
    return (this.meta.events || []).find((e) => e.id === id);
  }

  subAt(frame: number, text: string): FxSubMeta | null {
    const t = frame / this.fps;
    const subs = this.meta.subs || [];
    const same = subs.find((s) => s.text === text && t >= s.start - 0.12 && t < s.end + 0.12);
    return same || subs.find((s) => t >= s.start - 0.02 && t < s.end) || null;
  }

  /** 指针位置（0..1）命中的层级，从最里面一层到整个镜头 */
  hitsAt(frame: number, nx: number, ny: number): Promise<FxHit[]> {
    return this.boxesAt(frame).then((boxes) => this.hits(boxes, frame, nx, ny));
  }

  hits(boxes: FxBox[], frame: number, nx: number, ny: number): FxHit[] {
    const W = this.width, H = this.height;
    const px = clamp01(nx) * W, py = clamp01(ny) * H;
    const hit = (b: FxBox) => px >= b.x && px <= b.x + b.w && py >= b.y && py <= b.y + b.h;
    // 指针落在哪些元素上（一个元素可能由文字块 + 底板多个盒子组成，任一块命中即算）
    const events = new Set<string>();
    for (const b of boxes) {
      if (b.full || b.t === "group") continue;
      if (hit(b)) events.add(b.e);
    }
    const list: FxHit[] = [];
    for (const eid of events) {
      const own = boxes.filter((b) => b.e === eid && !b.full);
      const text = own.map((b) => b.s).filter(Boolean).sort((a, b) => b.length - a.length)[0] || "";
      const name = this.elementName(frame, eid, text);
      list.push({ role: "element", box: unionOf(own), ...name, eventId: eid, kind: this.eventOf(eid)?.kind || "" });
    }
    list.sort((a, b) => a.box.w * a.box.h - b.box.w * b.box.h);
    const shot = this.shotAt(frame);
    if (shot) {
      list.push({
        role: "shot",
        box: { x: 0, y: 0, w: W, h: H },
        title: `整个镜头 ${shot.id}`,
        detail: "画面里的人物、商品、背景没有独立元素，只能整镜反馈",
        meta: `${shot.start.toFixed(2)}s–${shot.end.toFixed(2)}s · 镜头 ${shot.id}`,
        text: "",
        start: Math.round(shot.start * this.fps),
        end: Math.max(Math.round(shot.end * this.fps), Math.round(shot.start * this.fps) + 1),
      });
    }
    return list;
  }

  private elementName(frame: number, eid: string, text: string): Pick<FxHit, "title" | "detail" | "meta" | "text" | "start" | "end"> {
    const event = this.eventOf(eid);
    const fps = this.fps;
    if (eid === "subtitle") {
      const sub = this.subAt(frame, text);
      return {
        title: text ? `字幕「${text}」` : "字幕",
        detail: "逐行字幕：点中哪一行就只改这一句",
        meta: sub ? `${sub.start.toFixed(2)}s–${sub.end.toFixed(2)}s · 字幕` : "字幕",
        text,
        start: sub ? Math.round(sub.start * fps) : frame,
        end: sub ? Math.max(Math.round(sub.end * fps), Math.round(sub.start * fps) + 1) : frame + 1,
      };
    }
    if (event) {
      const label = event.label || event.kind;
      const layer = event.layerCn ? `${event.layerCn} · ` : "";
      return {
        title: event.text ? `${label}「${event.text}」` : label,
        detail: `${layer}${event.kind}`.trim(),
        meta: `${event.start.toFixed(2)}s–${event.end.toFixed(2)}s · ${layer}${event.kind || "元素"}`,
        text: event.text || text,
        start: Math.round(event.start * fps),
        end: Math.max(Math.round(event.end * fps), Math.round(event.start * fps) + 1),
      };
    }
    return {
      title: text || eid || "画面元素",
      detail: eid ? `元素 ${eid}` : "画面元素",
      meta: `${(frame / fps).toFixed(2)}s`,
      text,
      start: frame,
      end: frame + 1,
    };
  }
}

function unionOf(boxes: FxBox[]): FxRect {
  let x1 = Infinity, y1 = Infinity, x2 = -Infinity, y2 = -Infinity;
  for (const b of boxes) {
    x1 = Math.min(x1, b.x); y1 = Math.min(y1, b.y);
    x2 = Math.max(x2, b.x + b.w); y2 = Math.max(y2, b.y + b.h);
  }
  return { x: x1, y: y1, w: Math.max(0, x2 - x1), h: Math.max(0, y2 - y1) };
}

/** 方框（场景像素）→ 画面百分比 */
export function boxToRegion(box: FxRect, width: number, height: number) {
  return {
    left: clamp01(box.x / width),
    top: clamp01(box.y / height),
    width: clamp01(box.w / width),
    height: clamp01(box.h / height),
  };
}

/** 点中的元素带给反馈弹窗的信息（文案、时间窗、位置） */
export type FxElementRef = {
  role: "element" | "shot";
  title: string;
  detail: string;
  text: string;
  kind?: string;
  /** 帧 */
  start: number;
  end: number;
  /** 秒 */
  startSec: number;
  endSec: number;
  region?: { left: number; top: number; width: number; height: number };
  /** 这一版成片由旧版特效渲染，元素框只能当参考 */
  stale?: boolean;
};

export function elementRefOf(
  hit: FxHit, width: number, height: number, fps: number, stale = false,
): FxElementRef {
  return {
    stale,
    role: hit.role === "shot" ? "shot" : "element",
    title: hit.title,
    detail: hit.detail,
    text: hit.text,
    kind: hit.kind,
    start: hit.start,
    end: hit.end,
    startSec: hit.start / fps,
    endSec: hit.end / fps,
    region: hit.role === "shot" ? undefined : boxToRegion(hit.box, width, height),
  };
}

/** 拖出来的框吸附到附近元素的边上（8px 内） */
export function snapRegion(
  region: FxRect01,
  boxes: FxBox[], width: number, height: number,
  viewWidth = width, viewHeight = height,
): FxRect01 {
  /* 容差按"屏幕上的 8px"算：viewWidth/viewHeight 是画面在页面上的实际大小 */
  const tolX = 8 / Math.max(1, viewWidth), tolY = 8 / Math.max(1, viewHeight);
  const xs: number[] = [], ys: number[] = [];
  for (const b of boxes) {
    if (b.full) continue;
    xs.push(b.x / width, (b.x + b.w) / width);
    ys.push(b.y / height, (b.y + b.h) / height);
  }
  const snap = (v: number, pool: number[], tol: number) => {
    let best = v, delta = tol;
    for (const p of pool) {
      const d = Math.abs(p - v);
      if (d <= delta) { delta = d; best = p; }
    }
    return best;
  };
  if (!xs.length) return region;
  const l = snap(region.left, xs, tolX);
  const r = snap(region.left + region.width, xs, tolX);
  const t = snap(region.top, ys, tolY);
  const b = snap(region.top + region.height, ys, tolY);
  const left = Math.min(l, r), w = Math.abs(r - l);
  const top = Math.min(t, b), h = Math.abs(b - t);
  if (w < 0.008 || h < 0.008) return region;
  return { left, top, width: w, height: h };
}

type FxRect01 = { left: number; top: number; width: number; height: number };
