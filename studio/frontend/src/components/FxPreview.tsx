import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { apiUrl } from "@/lib/api";
import { FadeImage, Icon } from "@/components/ui";

/* 公共特效的浏览器预览与卡片网格（特效库 / 工单资产 tab 共用）：
   静图 = 服务端按 bundle 哈希生成的定格裁切缩略图；悬停才挂 iframe 实时播放同一裁切框。
   iframe 是组件本体的即时渲染（不依赖成片），所以改完源码刷新一下预览就是新的。 */
export const FX_W = 768, FX_H = 1344;
export const FX_BG: Record<string, string> = { dark: "#2b2f36", light: "#f2f0eb" };
export type FxThumb = { v: string; crop: [number, number, number, number]; bg: "dark" | "light"; w: number; h: number };
export const RATIO_MIN = 9 / 16, RATIO_MAX = 2.2;   // 缩略区宽高比钳制：最高 9:16，最扁 2.2:1

/* 预览区比裁切框更扁/更高时，把裁切框沿短边对称扩到同比例（不越出画布），iframe 才不露邻区错位 */
export function fitCrop([x, y, w, h]: FxThumb["crop"], ratio: number): FxThumb["crop"] {
  if (w / h < ratio) {
    const nw = Math.min(FX_W, h * ratio);
    x = Math.max(0, Math.min(FX_W - nw, x - (nw - w) / 2)); w = nw;
  } else if (w / h > ratio) {
    const nh = Math.min(FX_H, w / ratio);
    y = Math.max(0, Math.min(FX_H - nh, y - (nh - h) / 2)); h = nh;
  }
  return [Math.round(x), Math.round(y), Math.round(w), Math.round(h)];
}

export const fxRatio = (f: any): number => {
  const t: FxThumb | null = f?.thumb;
  return t ? Math.min(RATIO_MAX, Math.max(RATIO_MIN, t.w / t.h)) : f?.preview ? RATIO_MIN : 16 / 9;
};

/* 瀑布流：按缩略图比例逐个放进当前最矮的列——阅读顺序仍是从左到右、从上到下（CSS columns 是逐列竖排）。
   ratioOf 决定列高估算，默认按特效缩略图裁切框比例。 */
export function FxMasonry<T>({ items, renderCard, keyOf, ratioOf = (it: T) => fxRatio(it), minWidth = 212 }: {
  items: T[]; renderCard: (it: T) => ReactNode; keyOf: (it: T) => string;
  ratioOf?: (it: T) => number; minWidth?: number;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [cols, setCols] = useState(4);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setCols(Math.max(2, Math.floor((e.contentRect.width + 12) / minWidth))));
    ro.observe(el);
    return () => ro.disconnect();
  }, [minWidth]);
  const lanes = useMemo(() => {
    const hs = Array(cols).fill(0);
    const out: T[][] = Array.from({ length: cols }, () => []);
    for (const it of items) {
      const i = hs.indexOf(Math.min(...hs));
      out[i].push(it);
      hs[i] += 1 / ratioOf(it) + 0.3;      // 卡片高 ≈ 宽/比例 + 文字区（约 0.3 个宽）
    }
    return out;
  }, [items, cols, ratioOf]);
  return (
    <div ref={ref} className="flex items-start gap-3">
      {lanes.map((lane, i) => (
        <div key={i} className="min-w-0 flex-1">
          {lane.map((it) => <div key={keyOf(it)}>{renderCard(it)}</div>)}
        </div>
      ))}
    </div>
  );
}

export function FxLive({ kind, bg, crop, onReady, replay = 0, bust }: {
  kind: string; bg: string; crop?: FxThumb["crop"]; onReady?: () => void; replay?: number;
  /** 缓存穿透令牌：组件源码改动后换值 → iframe 换 URL 重载（bundle 已重建） */
  bust?: string | number;
}) {
  const q = new URLSearchParams({ bg, ...(crop ? { crop: crop.join(",") } : {}) });
  if (bust != null && bust !== "") q.set("v", String(bust));
  const ref = useRef<HTMLIFrameElement>(null);
  const cb = useRef(onReady);
  cb.current = onReady;
  /* 页面预热完素材（字体/示例图）才开播，并由它把 __vkfxReady 置真：等这个标志再换成活体，
     静图常驻到底 → 不会先露一帧空白，也不会边播边补素材地卡。 */
  useEffect(() => {
    const t0 = Date.now();
    let timer: number | undefined;
    const tick = () => {
      let ready = false;
      try {
        const w = ref.current?.contentWindow as any;
        const d = w?.document as Document | undefined;
        /* 正常页一定有 <script>（bundle/页内脚本）；没有它又已加载完 = 后端返回的错误页，直接揭出来 */
        ready = w?.__vkfxReady === true || !!(d && d.readyState === "complete" && !d.querySelector("script"));
      }
      catch { ready = true; }                    // 跨域读不到 → 当已就绪，不能永远停在静图
      if (ready || Date.now() - t0 > 15000) { cb.current?.(); return; }
      timer = window.setTimeout(tick, 80);
    };
    tick();
    return () => window.clearTimeout(timer);
  }, []);
  /* 重播 = 让页内时间轴从第 0 帧重起（素材已在内存，不重载页面/不重新预热） */
  useEffect(() => {
    if (replay) (ref.current?.contentWindow as any)?.postMessage({ type: "vkfx-play" }, "*");
  }, [replay]);
  return (
    <iframe ref={ref} src={apiUrl(`/api/fx-preview/${kind}?${q}`)} title={`${kind} 预览`} scrolling="no"
      className="pointer-events-none absolute inset-0 h-full w-full border-0 bg-transparent" />
  );
}

/* 缩略区：静图常驻，悬停 180ms 后挂 iframe；iframe 预热完素材（__vkfxReady）才淡入活体，
   移开即卸载，一屏内同时最多一个活体。ratio 可覆盖（资产列表的小方框用固定比例）。 */
export function FxThumbBox({ f, ratio: ratioProp, bust, fallbackText = "暂无预览" }: {
  f: any; ratio?: number; bust?: string | number; fallbackText?: string;
}) {
  const t: FxThumb | null = f?.thumb || null;
  const [hover, setHover] = useState(false);
  const [live, setLive] = useState(false);
  const timer = useRef<number | undefined>(undefined);
  const ratio = ratioProp ?? fxRatio(f);
  const bg = FX_BG[t?.bg || "dark"];
  const enter = () => { if (!f?.preview) return; timer.current = window.setTimeout(() => setHover(true), 180); };
  const leave = () => { window.clearTimeout(timer.current); setHover(false); setLive(false); };
  return (
    <div className="relative w-full overflow-hidden" style={{ aspectRatio: String(ratio), background: bg }}
      onMouseEnter={enter} onMouseLeave={leave}>
      {t ? (
        <FadeImage src={apiUrl(`/api/fx-thumb/${f.kind}?v=${t.v}`)} alt={f.title || f.kind} loading="lazy" decoding="async"
          className={`absolute inset-0 h-full w-full object-contain transition-opacity duration-150 ${live ? "opacity-0" : ""}`} />
      ) : f?.preview ? (
        <div className="absolute inset-0 flex items-center justify-center text-center text-[11px] leading-4 text-white/45">预览生成中<br />悬停播放</div>
      ) : (
        <div className="absolute inset-0 flex flex-col items-center justify-center gap-1 text-white/55">
          <Icon name="sparkle" size={16} /><span className="text-[11px]">{fallbackText}</span>
        </div>
      )}
      {hover && (
        <div className={`absolute inset-0 transition-opacity duration-150 ${live ? "opacity-100" : "opacity-0"}`}>
          <FxLive kind={f.kind} bg="none" crop={t ? fitCrop(t.crop, ratio) : undefined}
            bust={bust ?? t?.v} onReady={() => setLive(true)} />
        </div>
      )}
      {f?.preview && !hover && (
        <span className="pointer-events-none absolute bottom-2 right-2 flex h-6 w-6 items-center justify-center rounded-full bg-black/45 text-white/90 opacity-0 backdrop-blur-md transition group-hover:opacity-100">
          <svg viewBox="0 0 24 24" width={9} height={9} className="ml-px"><path d="M8 5v14l11-7z" fill="currentColor" /></svg>
        </span>
      )}
    </div>
  );
}
