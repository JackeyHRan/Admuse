import type React from "react";
import { flushSync } from "react-dom";
import { api } from "@/lib/api";

export type RouteSnap = {
  view: string;
  param?: string;
  sub?: string;
  sub2?: string;
};

type ViewTransitionDoc = Document & {
  startViewTransition?: (cb: () => void) => { finished: Promise<void> };
};

function shouldSkipRouteTransition(prev: RouteSnap, next: RouteSnap): boolean {
  if (prev.view === "chat" && next.view === "chat" && prev.sub === next.sub) return true;
  if (prev.view === "canvas" && next.view === "canvas") return true;
  if (prev.view === "personas" && next.view === "personas") return true;
  return false;
}

/**
 * 路由切换动效协调器：在浏览器支持且未开启「减少动态效果」时走原生 View Transitions，
 * 跳过同页内会话切换或已自带弹层动效的路由，避免流式输出或弹层关闭时整页闪烁。
 */
export function runRouteTransition(prev: RouteSnap, next: RouteSnap, apply: () => void): void {
  const doc = typeof document !== "undefined" ? (document as ViewTransitionDoc) : undefined;
  const reduced =
    typeof window !== "undefined" &&
    window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  if (!doc?.startViewTransition || doc.hidden || reduced || shouldSkipRouteTransition(prev, next)) {
    apply();
    return;
  }
  try {
    doc.startViewTransition(() => {
      flushSync(apply);
    });
  } catch {
    apply();
  }
}

let activeHeroKey = "";
let activeHeroEl: HTMLElement | null = null;

/** 同步为被点击卡片封面打上 viewTransitionName，让详情页切换与返回共享同一元素形变 */
export function primeHeroMedia(key: string, el?: HTMLElement | null): void {
  if (activeHeroEl && activeHeroEl !== el) {
    activeHeroEl.style.removeProperty("view-transition-name");
  }
  activeHeroKey = key;
  if (el) {
    el.style.setProperty("view-transition-name", "studio-hero-media");
    activeHeroEl = el;
  } else {
    activeHeroEl = null;
  }
}

export function heroMediaStyle(key: string): React.CSSProperties | undefined {
  if (!key || activeHeroKey !== key) return undefined;
  return { viewTransitionName: "studio-hero-media" } as React.CSSProperties;
}

type WarmEntry = {
  d: any;
  at: number;
};

const WARM_TTL_MS = 30_000;
const WARM_MAX = 24;
const warmMap = new Map<string, WarmEntry>();
const detailInFlight = new Map<string, Promise<any>>();

export function peekWarmJobDetail(job: string): WarmEntry | null {
  const hit = warmMap.get(job);
  if (!hit) return null;
  if (Date.now() - hit.at > WARM_TTL_MS) {
    warmMap.delete(job);
    return null;
  }
  return hit;
}

function storeWarmJobDetail(job: string, d: any): void {
  if (!d) return;
  // 慢到达的轻量请求不能降级已缓存的 full，也不延长 full 的有效期。
  const hit = peekWarmJobDetail(job);
  if (d.preview_only && hit && !hit.d.preview_only) return;
  if (warmMap.has(job)) warmMap.delete(job);
  warmMap.set(job, { d, at: Date.now() });
  while (warmMap.size > WARM_MAX) {
    const oldest = warmMap.keys().next().value;
    if (oldest == null) break;
    warmMap.delete(oldest);
  }
}

export function invalidateWarmJobDetail(job: string): void {
  warmMap.delete(job);
  // 写后同时隔离两种写前读取；旧请求完成时不能回填或删除新的在途请求。
  detailInFlight.delete(`full:${job}`);
  detailInFlight.delete(`preview:${job}`);
}

function fetchJobRead(job: string, kind: "full" | "preview"): Promise<any> {
  const key = `${kind}:${job}`;
  const pending = detailInFlight.get(key);
  if (pending) return pending;
  const request = api<any>(`/api/jobs/${encodeURIComponent(job)}${kind === "preview" ? "?preview_only=true" : ""}`)
    .then((d) => {
      if (detailInFlight.get(key) === request) storeWarmJobDetail(job, d);
      return d;
    })
    .finally(() => {
      if (detailInFlight.get(key) === request) detailInFlight.delete(key);
    });
  detailInFlight.set(key, request);
  return request;
}

/** full 契约不变，同类型读取单飞；warm 数据由详情页后台复核。 */
export function fetchJobDetail(job: string): Promise<any> {
  return fetchJobRead(job, "full");
}

/** 悬停与详情首屏共享轻量在途读取，不触发画布/vault/时间轴扫描。 */
export function fetchJobPreview(job: string): Promise<any> {
  return fetchJobRead(job, "preview");
}

/** 只预热轻量预览与页面 chunk；完整详情和生成信息留给详情页。 */
export function warmJobDetail(job: string): void {
  if (!job) return;
  void import("@/views/JobDetail").catch(() => {});
  if (peekWarmJobDetail(job) || detailInFlight.has(`full:${job}`)) return;
  void fetchJobPreview(job).catch(() => {});
}
