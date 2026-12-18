/* 发布新版后，旧标签里的路由 chunk 已经不在：动态 import 失败会让整页空白，
   用户只看到「什么都没有」。这里把这类失败变成一次自动刷新；刷过一次还失败就交给
   ErrorBoundary 给出提示，避免无限刷新。 */
import { isIntranetOffline } from "./connectivity";

const KEY = "studio.stale-chunk-reload";
const WINDOW_MS = 60_000;

const PATTERN = /Failed to fetch dynamically imported module|Importing a module script failed|error loading dynamically imported module|Failed to load module script/i;

export function isChunkLoadError(err: unknown): boolean {
  const msg = err instanceof Error ? err.message : String(err ?? "");
  return PATTERN.test(msg);
}

/** 刷新一次并返回 true；短时间内已经刷过（或当前服务不可达/断网）返回 false */
export function reloadOnce(): boolean {
  if ((typeof navigator !== "undefined" && !navigator.onLine) || isIntranetOffline()) {
    return false;
  }
  try {
    const last = Number(sessionStorage.getItem(KEY) || 0);
    if (Date.now() - last < WINDOW_MS) return false;
    sessionStorage.setItem(KEY, String(Date.now()));
  } catch { /* 隐私模式没有 sessionStorage：直接刷 */ }
  window.location.reload();
  return true;
}

export function installStaleChunkReload(): void {
  window.addEventListener("vite:preloadError", () => { reloadOnce(); });
  window.addEventListener("unhandledrejection", (e) => {
    if (isChunkLoadError((e as PromiseRejectionEvent).reason)) reloadOnce();
  });
}
