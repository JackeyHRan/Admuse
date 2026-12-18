/* 主题偏好：跟随系统（默认）/ 浅色 / 深色。
   用户选择只存 localStorage，生效值是「系统外观」或「用户指定」，写到 <html data-theme>，
   由 index.css 的深色令牌接管；首帧的同一判断在 index.html 的内联脚本里重复一次，
   避免深色用户看到一次白底闪屏——两处共用的只有 key 与两个取值，改动时一起改。 */
import { useSyncExternalStore } from "react";

export type ThemeMode = "system" | "light" | "dark";
export type ThemeName = "light" | "dark";

export const THEME_KEY = "studio.theme";
const DARK_QUERY = "(prefers-color-scheme: dark)";

/** 地址栏 / 状态栏取色，与 index.css 的 --color-bg 一致 */
const BAR_COLOR: Record<ThemeName, string> = { light: "#f5f5f7", dark: "#17171a" };

export const THEME_OPTIONS: { mode: ThemeMode; label: string; icon: string }[] = [
  { mode: "system", label: "跟随系统", icon: "monitor" },
  { mode: "light", label: "浅色", icon: "sun" },
  { mode: "dark", label: "深色", icon: "moon" },
];

function readMode(): ThemeMode {
  try {
    const v = localStorage.getItem(THEME_KEY);
    if (v === "light" || v === "dark") return v;
  } catch { /* 隐私模式忽略 */ }
  return "system";
}

const darkQuery = typeof window === "undefined" ? null : window.matchMedia(DARK_QUERY);

function resolve(mode: ThemeMode): ThemeName {
  if (mode === "light" || mode === "dark") return mode;
  return darkQuery?.matches ? "dark" : "light";
}

/* useSyncExternalStore 要求快照引用稳定：值不变就复用同一个对象 */
let snapshot: { mode: ThemeMode; theme: ThemeName } = { mode: readMode(), theme: "light" };
snapshot = { mode: snapshot.mode, theme: resolve(snapshot.mode) };
const listeners = new Set<() => void>();

/** 把当前偏好同步到 DOM；值有变化才通知订阅者 */
function commit(nextMode: ThemeMode) {
  const nextTheme = resolve(nextMode);
  const changed = nextMode !== snapshot.mode || nextTheme !== snapshot.theme;
  snapshot = { mode: nextMode, theme: nextTheme };
  const root = document.documentElement;
  root.dataset.theme = nextTheme;
  root.style.colorScheme = nextTheme;
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", BAR_COLOR[nextTheme]);
  if (changed) listeners.forEach((l) => l());
}

if (typeof window !== "undefined") {
  commit(snapshot.mode);
  /* 系统外观变化只在「跟随系统」时生效 */
  darkQuery?.addEventListener("change", () => { if (snapshot.mode === "system") commit("system"); });
  /* 多标签页同步用户选择 */
  window.addEventListener("storage", (e) => { if (e.key === THEME_KEY) commit(readMode()); });
}

export function setThemeMode(next: ThemeMode) {
  try {
    if (next === "system") localStorage.removeItem(THEME_KEY);
    else localStorage.setItem(THEME_KEY, next);
  } catch { /* 隐私模式忽略 */ }
  commit(next);
}

export function useTheme(): { mode: ThemeMode; theme: ThemeName } {
  return useSyncExternalStore(
    (l) => { listeners.add(l); return () => listeners.delete(l); },
    () => snapshot,
  );
}
