// 外壳按「可用宽度能不能放下左侧导航 + 内容」判断，不看是不是触屏：
// 宽屏一律桌面布局；中等宽度只要高度够（排除手机横屏这种矮窗口）也走桌面；
// 再窄（或很矮）才用移动版底部页签。
export const DESKTOP_LAYOUT_QUERY =
  "(min-width: 960px) and (min-height: 520px), (min-width: 768px) and (pointer: fine)";

export function isDesktopLayout(): boolean {
  return typeof window !== "undefined" && window.matchMedia(DESKTOP_LAYOUT_QUERY).matches;
}
