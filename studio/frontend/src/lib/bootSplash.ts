import { useEffect } from "react";

let dismissed = false;

const MIN_BOOT_STAGE_MS = 620;

/**
 * 保证冷启动光环舞台完整演绎至少 MIN_BOOT_STAGE_MS 后再以景深放大退场，
 * 并与工作台根容器联动过渡，避免本机或强缓存下眨眼一闪而过。
 */
export function dismissBootSplash(): void {
  if (dismissed || typeof document === "undefined") return;
  dismissed = true;
  const el = document.getElementById("studio-boot");
  const css = document.getElementById("studio-boot-css");
  if (!el) {
    css?.remove();
    return;
  }
  const reduced =
    typeof window !== "undefined" &&
    window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  const cleanup = () => {
    el.remove();
    css?.remove();
  };
  if (reduced) {
    cleanup();
    return;
  }
  const startedAt = typeof window !== "undefined" && typeof (window as any).__studioBootAt === "number"
    ? (window as any).__studioBootAt
    : performance.now();
  const wait = Math.max(0, MIN_BOOT_STAGE_MS - (performance.now() - startedAt));

  window.setTimeout(() => {
    requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        const root = document.getElementById("root");
        root?.classList.add("studio-root-entering");
        el.classList.add("is-leaving");
        window.setTimeout(cleanup, 340);
        window.setTimeout(() => root?.classList.remove("studio-root-entering"), 380);
      });
    });
  }, wait);
}

/** 挂在首屏 Suspense 内部：懒加载视图挂载完成后自动退场首屏启动页 */
export function BootReady(): null {
  useEffect(() => {
    dismissBootSplash();
  }, []);
  return null;
}
