import { useSyncExternalStore } from "react";
import { toast } from "./assistantBus";

export interface ConnectivityState {
  offline: boolean;
  checking: boolean;
  fromCache: boolean;
}

const PROBE_TIMEOUT_MS = 2200;
const RETRY_INTERVAL_MS = 5000;
const RECOVERY_TOAST_COOLDOWN_MS = 6000;

let state: ConnectivityState = {
  offline: typeof navigator !== "undefined" ? !navigator.onLine : false,
  checking: false,
  fromCache: false,
};

const listeners = new Set<() => void>();
let initialized = false;
let probeInFlight: Promise<boolean> | null = null;
let retryTimer: number | null = null;
let lastRecoveryToastAt = 0;

function emit() {
  listeners.forEach((l) => l());
}

function patch(next: Partial<ConnectivityState>) {
  const changed =
    (next.offline !== undefined && next.offline !== state.offline) ||
    (next.checking !== undefined && next.checking !== state.checking) ||
    (next.fromCache !== undefined && next.fromCache !== state.fromCache);
  if (!changed) return;
  state = { ...state, ...next };
  syncRetryLoop();
  emit();
}

function notifySw(online: boolean) {
  try {
    navigator.serviceWorker?.controller?.postMessage({
      type: "STUDIO_INTRANET_STATE",
      online,
    });
  } catch {
    /* ignore */
  }
}

function getProbeUrl(): string {
  const base = ((import.meta as any).env?.BASE_URL || "/").replace(/\/$/, "");
  return `${base}/api/me`;
}

export function isIntranetOffline(): boolean {
  return state.offline;
}

export function markIntranetOnline(): void {
  if (typeof navigator !== "undefined" && !navigator.onLine) return;
  const wasOffline = state.offline;
  patch({ offline: false, checking: false, fromCache: false });
  notifySw(true);
  if (wasOffline && typeof window !== "undefined") {
    const now = Date.now();
    if (now - lastRecoveryToastAt > RECOVERY_TOAST_COOLDOWN_MS) {
      lastRecoveryToastAt = now;
      toast("已重新连接 studio 服务");
    }
    window.dispatchEvent(new Event("studio-intranet-online"));
  }
}

export function noteApiLiveSuccess(): void {
  if (state.offline) {
    void probeIntranet(true);
  }
}

export function markIntranetOffline(fromCache = state.fromCache): void {
  patch({ offline: true, checking: false, fromCache });
  notifySw(false);
}

export function markServedFromCache(): void {
  if (typeof navigator !== "undefined" && !navigator.onLine) {
    markIntranetOffline(true);
    return;
  }
  patch({ fromCache: true });
  if (!state.offline) {
    void probeIntranet(true);
  }
}

export function noteApiNetworkFailure(): void {
  if (typeof navigator !== "undefined" && !navigator.onLine) {
    markIntranetOffline();
    return;
  }
  if (!state.offline) {
    void probeIntranet(true);
  }
}

export async function probeIntranet(silent = false): Promise<boolean> {
  if (typeof window === "undefined") return true;
  if (!navigator.onLine) {
    markIntranetOffline();
    return false;
  }
  if (probeInFlight) return probeInFlight;
  if (!silent) patch({ checking: true });

  probeInFlight = (async () => {
    const ctrl = new AbortController();
    const timer = window.setTimeout(() => ctrl.abort(), PROBE_TIMEOUT_MS);
    try {
      const resp = await fetch(getProbeUrl(), {
        method: "GET",
        cache: "no-store",
        signal: ctrl.signal,
      });
      if (resp.status < 500) {
        markIntranetOnline();
        return true;
      }
      markIntranetOffline();
      return false;
    } catch {
      markIntranetOffline();
      return false;
    } finally {
      window.clearTimeout(timer);
      probeInFlight = null;
      if (state.checking) patch({ checking: false });
    }
  })();

  return probeInFlight;
}

function syncRetryLoop() {
  if (typeof window === "undefined") return;
  if (state.offline && retryTimer === null) {
    retryTimer = window.setInterval(() => {
      if (!document.hidden) void probeIntranet(true);
    }, RETRY_INTERVAL_MS);
  } else if (!state.offline && retryTimer !== null) {
    window.clearInterval(retryTimer);
    retryTimer = null;
  }
}

export function initConnectivity(): void {
  if (initialized || typeof window === "undefined") return;
  initialized = true;

  window.addEventListener("offline", () => markIntranetOffline());
  window.addEventListener("online", () => { void probeIntranet(false); });
  // 窗口重新获得焦点时立刻自动探活重连
  window.addEventListener("focus", () => {
    if (state.offline) void probeIntranet(true);
  });
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && state.offline) void probeIntranet(true);
  });
}

export function useConnectivity(): ConnectivityState {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => state,
  );
}
