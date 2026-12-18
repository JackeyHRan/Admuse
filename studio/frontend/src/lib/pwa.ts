import { useSyncExternalStore } from "react";
import { toast } from "./assistantBus";

interface BeforeInstallPromptEvent extends Event {
  readonly platforms: string[];
  readonly userChoice: Promise<{ outcome: "accepted" | "dismissed"; platform: string }>;
  prompt(): Promise<void>;
}

export type DesktopBrowser = "safari" | "edge" | "chrome" | "firefox" | "other";

export interface PwaState {
  isStandalone: boolean;
  canInstall: boolean;
  isIos: boolean;
  updateReady: boolean;
  dismissed: boolean;
  desktopBrowser: DesktopBrowser;
  secureContext: boolean;
}

const DISMISS_KEY = "studio.pwa.dismissed";

export function detectStandalone(): boolean {
  try {
    return (
      window.matchMedia("(display-mode: standalone)").matches ||
      window.matchMedia("(display-mode: window-controls-overlay)").matches ||
      window.matchMedia("(display-mode: minimal-ui)").matches ||
      window.matchMedia("(display-mode: fullscreen)").matches ||
      (navigator as any).standalone === true
    );
  } catch {
    return false;
  }
}

export function detectIos(): boolean {
  try {
    const ua = navigator.userAgent || "";
    const iDevice = /iPad|iPhone|iPod/.test(ua);
    const iPadOs = navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1;
    return iDevice || iPadOs;
  } catch {
    return false;
  }
}

export function detectDesktopBrowser(): DesktopBrowser {
  try {
    const ua = navigator.userAgent || "";
    if (/Edg\//.test(ua)) return "edge";
    if (/Firefox\//.test(ua)) return "firefox";
    if (/(Chrome|CriOS|Chromium)\//.test(ua)) return "chrome";
    if (/Safari\//.test(ua) && !/Android/.test(ua)) return "safari";
    return "other";
  } catch {
    return "other";
  }
}

function detectSecureContext(): boolean {
  try {
    return typeof window !== "undefined" && Boolean(window.isSecureContext);
  } catch {
    return false;
  }
}

function readDismissed(): boolean {
  try {
    return localStorage.getItem(DISMISS_KEY) === "1";
  } catch {
    return false;
  }
}

let deferredPrompt: BeforeInstallPromptEvent | null = null;
let waitingWorker: ServiceWorker | null = null;
let reloadingForSw = false;

let state: PwaState = {
  isStandalone: detectStandalone(),
  canInstall: false,
  isIos: detectIos(),
  updateReady: false,
  dismissed: readDismissed(),
  desktopBrowser: detectDesktopBrowser(),
  secureContext: detectSecureContext(),
};

const listeners = new Set<() => void>();

function patch(next: Partial<PwaState>) {
  state = { ...state, ...next };
  listeners.forEach((l) => l());
}

export function usePwa(): PwaState {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => state,
  );
}

export async function promptPwaInstall(): Promise<boolean> {
  if (!deferredPrompt) return false;
  const promptEvent = deferredPrompt;
  deferredPrompt = null;
  patch({ canInstall: false });
  try {
    await promptEvent.prompt();
    const { outcome } = await promptEvent.userChoice;
    if (outcome === "accepted") {
      toast("已发起安装，可从桌面或主屏幕直接打开");
      return true;
    }
  } catch {
    /* 用户取消或浏览器拒绝 */
  }
  return false;
}

export function dismissPwaBanner(): void {
  try {
    localStorage.setItem(DISMISS_KEY, "1");
  } catch {
    /* ignore */
  }
  patch({ dismissed: true });
}

export function applyPwaUpdate(): void {
  if (!waitingWorker) {
    window.location.reload();
    return;
  }
  waitingWorker.postMessage({ type: "SKIP_WAITING" });
}

function exposeWaitingWorker(worker: ServiceWorker | null, hadController: boolean) {
  if (!worker) return;
  waitingWorker = worker;
  patch({ updateReady: true });
  if (hadController) {
    toast("admuse studio 有新版本可用", { label: "立即刷新", fn: applyPwaUpdate });
  }
}

let initialized = false;

export function initPwa(): void {
  if (initialized || typeof window === "undefined") return;
  initialized = true;

  try {
    const mm = window.matchMedia("(display-mode: standalone)");
    mm.addEventListener("change", () => patch({ isStandalone: detectStandalone() }));
  } catch {
    /* ignore */
  }

  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault();
    deferredPrompt = e as BeforeInstallPromptEvent;
    patch({ canInstall: true });
  });

  window.addEventListener("appinstalled", () => {
    deferredPrompt = null;
    patch({ canInstall: false, isStandalone: true });
  });

  if (!("serviceWorker" in navigator) || !window.isSecureContext) return;

  navigator.serviceWorker.addEventListener("controllerchange", () => {
    if (reloadingForSw) return;
    if (waitingWorker) {
      reloadingForSw = true;
      window.location.reload();
    }
  });

  const register = () => {
    const hadController = !!navigator.serviceWorker.controller;
    navigator.serviceWorker
      .register("./sw.js", { scope: "./" })
      .then((reg) => {
        if (reg.waiting) {
          exposeWaitingWorker(reg.waiting, hadController);
        }
        reg.addEventListener("updatefound", () => {
          const installing = reg.installing;
          if (!installing) return;
          installing.addEventListener("statechange", () => {
            if (installing.state === "installed" && navigator.serviceWorker.controller) {
              exposeWaitingWorker(installing, true);
            }
          });
        });

        let lastCheck = Date.now();
        document.addEventListener("visibilitychange", () => {
          if (!document.hidden && Date.now() - lastCheck > 10 * 60 * 1000) {
            lastCheck = Date.now();
            void reg.update().catch(() => {});
          }
        });
      })
      .catch(() => {
        /* 非支持环境静默降级 */
      });
  };

  if (document.readyState === "complete") register();
  else window.addEventListener("load", register, { once: true });
}
