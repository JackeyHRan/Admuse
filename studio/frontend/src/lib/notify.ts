import { useSyncExternalStore } from "react";
import {
  api,
  studioUser,
  studioUserChanged,
  type NotifyChannelConfig,
  type NotifySceneMap,
  type NotifySettings,
} from "./api";
import { toast } from "./assistantBus";
import { detectIos, detectStandalone } from "./pwa";

export type NotifyPermission = "default" | "granted" | "denied" | "unsupported";
export type NotifyChannelKey = "browser";
export type NotifySceneKey = "reply_done" | "video_done" | "turn_error";

export interface NotifyState {
  supported: boolean;
  secureContext: boolean;
  iosNeedsInstall: boolean;
  permission: NotifyPermission;
  browser: NotifyChannelConfig;
  /* 浏览器系统级桌面/锁屏弹窗是否已就绪 */
  osReady: boolean;
  /* 正在等待用户在浏览器地址栏权限框点「允许」 */
  requesting: boolean;
}

export interface TaskNotifyPayload {
  key: string;
  title: string;
  body: string;
  hash?: string;
  job?: string;
}

export interface OsNotifyResult {
  ok: boolean;
  via: "window" | "sw" | "none";
  error?: string;
}

const NOTIFY_PREF_KEY = "studio.notify.enabled";
const NOTIFY_LEGACY_V1_KEY = "studio.notify.settings.v1";
const NOTIFY_SETTINGS_KEY = "studio.notify.settings.v2";
const MAX_FIRED_KEYS = 200;
const JOB_DEDUP_MS = 60_000;
const WATCH_POLL_MS = 5_000;
const WATCH_MAX_AGE_MS = 4 * 3600_000;

const DEFAULT_BROWSER_SCENES: NotifySceneMap = {
  reply_done: true,
  video_done: true,
  turn_error: true,
};

let requestingPermission = false;

function normalizeScenes(raw: any, fallback: NotifySceneMap): NotifySceneMap {
  return {
    reply_done: typeof raw?.reply_done === "boolean" ? raw.reply_done : fallback.reply_done,
    video_done: typeof raw?.video_done === "boolean" ? raw.video_done : fallback.video_done,
    turn_error: typeof raw?.turn_error === "boolean" ? raw.turn_error : fallback.turn_error,
  };
}

function normalizeSettings(raw?: any): NotifySettings {
  if (raw && typeof raw.browser === "object") {
    return {
      browser: {
        enabled: Boolean(raw.browser?.enabled),
        scenes: normalizeScenes(raw.browser?.scenes, DEFAULT_BROWSER_SCENES),
      },
    };
  }
  return {
    browser: {
      enabled: Boolean(raw?.enabled),
      scenes: normalizeScenes(raw?.scenes, DEFAULT_BROWSER_SCENES),
    },
  };
}

function isSecureOrigin(): boolean {
  try {
    return typeof window !== "undefined" && Boolean(window.isSecureContext);
  } catch {
    return false;
  }
}

function readPrefSettings(): NotifySettings {
  try {
    const rawV2 = localStorage.getItem(NOTIFY_SETTINGS_KEY);
    if (rawV2) {
      return normalizeSettings(JSON.parse(rawV2));
    }
    const rawV1 = localStorage.getItem(NOTIFY_LEGACY_V1_KEY);
    if (rawV1) {
      return normalizeSettings(JSON.parse(rawV1));
    }
    if (localStorage.getItem(NOTIFY_PREF_KEY) === "1") {
      return normalizeSettings({ enabled: true });
    }
  } catch {
    /* 损坏忽略 */
  }
  return normalizeSettings(null);
}

function writePrefSettings(settings: NotifySettings): NotifySettings {
  const norm = normalizeSettings(settings);
  try {
    localStorage.setItem(NOTIFY_SETTINGS_KEY, JSON.stringify(norm));
    localStorage.setItem(NOTIFY_PREF_KEY, norm.browser.enabled ? "1" : "0");
  } catch {
    /* 隐私模式忽略 */
  }
  return norm;
}

function readPermission(): NotifyPermission {
  try {
    if (typeof window === "undefined" || !("Notification" in window)) return "unsupported";
    return Notification.permission;
  } catch {
    return "unsupported";
  }
}

function channelChanged(a: NotifyChannelConfig, b: NotifyChannelConfig): boolean {
  return (
    a.enabled !== b.enabled ||
    a.scenes.reply_done !== b.scenes.reply_done ||
    a.scenes.video_done !== b.scenes.video_done ||
    a.scenes.turn_error !== b.scenes.turn_error
  );
}

function computeState(): NotifyState {
  const permission = readPermission();
  const supported = permission !== "unsupported";
  const secureContext = isSecureOrigin();
  const iosNeedsInstall = !supported && detectIos() && !detectStandalone();
  const prefs = readPrefSettings();
  const osReady = prefs.browser.enabled && supported && secureContext && permission === "granted";
  return {
    supported,
    secureContext,
    iosNeedsInstall,
    permission,
    browser: prefs.browser,
    osReady,
    requesting: requestingPermission,
  };
}

let state: NotifyState = computeState();
const listeners = new Set<() => void>();

function syncState(): NotifyState {
  const next = computeState();
  if (
    next.supported !== state.supported ||
    next.secureContext !== state.secureContext ||
    next.iosNeedsInstall !== state.iosNeedsInstall ||
    next.permission !== state.permission ||
    channelChanged(next.browser, state.browser) ||
    next.osReady !== state.osReady ||
    next.requesting !== state.requesting
  ) {
    state = next;
    listeners.forEach((l) => l());
  }
  return state;
}

export function useTaskNotify(): NotifyState {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => state,
  );
}

/* 兼容 Promise 与旧式 callback 两种 Notification.requestPermission 签名 */
function invokeBrowserPermission(): Promise<NotificationPermission> {
  return new Promise((resolve) => {
    let settled = false;
    const finish = (p: NotificationPermission) => {
      if (settled) return;
      settled = true;
      resolve(p);
    };
    try {
      const maybePromise = Notification.requestPermission((p) => finish(p));
      if (maybePromise && typeof (maybePromise as Promise<NotificationPermission>).then === "function") {
        (maybePromise as Promise<NotificationPermission>)
          .then((p) => finish(p))
          .catch(() => finish(Notification.permission));
      }
    } catch {
      finish(Notification.permission);
    }
  });
}

let unreadCount = 0;
let titleBlinkTimer: number | null = null;
let savedBaseTitle = "";

function stopTitleAlert(): void {
  if (titleBlinkTimer !== null && typeof window !== "undefined") {
    window.clearInterval(titleBlinkTimer);
    titleBlinkTimer = null;
    if (savedBaseTitle) {
      document.title = savedBaseTitle;
    }
  }
}

function startTitleAlert(alertTitle: string): void {
  if (typeof window === "undefined") return;
  if (titleBlinkTimer === null) {
    savedBaseTitle = document.title.replace(/^🔔\s*/, "") || "admuse studio";
  } else {
    window.clearInterval(titleBlinkTimer);
  }
  const flashText = `🔔 ${alertTitle}`;
  let flip = true;
  document.title = flashText;
  titleBlinkTimer = window.setInterval(() => {
    if (!document.hidden && document.hasFocus()) {
      stopTitleAlert();
      return;
    }
    flip = !flip;
    document.title = flip ? flashText : savedBaseTitle;
  }, 1200);
}

export function clearUnreadBadge(): void {
  unreadCount = 0;
  stopTitleAlert();
  try {
    const nav = navigator as any;
    if (typeof nav.clearAppBadge === "function") {
      void Promise.resolve(nav.clearAppBadge()).catch(() => {});
    }
  } catch {
    /* ignore */
  }
}

function bumpUnreadBadge(): void {
  unreadCount += 1;
  try {
    const nav = navigator as any;
    if (typeof nav.setAppBadge === "function") {
      void Promise.resolve(nav.setAppBadge(unreadCount)).catch(() => {});
    }
  } catch {
    /* ignore */
  }
}

let audioCtx: AudioContext | null = null;

function ensureAudioContext(): AudioContext | null {
  try {
    if (typeof window === "undefined") return null;
    const Ctor = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!Ctor) return null;
    if (!audioCtx || audioCtx.state === "closed") {
      audioCtx = new Ctor();
    }
    return audioCtx;
  } catch {
    return null;
  }
}

/* 在用户点击或键盘手势中预先解锁 AudioContext，保证后台任务完结时提示音可播 */
export function primeNotifyAudio(): void {
  try {
    const ctx = ensureAudioContext();
    if (ctx && ctx.state === "suspended") {
      void ctx.resume().catch(() => {});
    }
  } catch {
    /* 静默忽略音频限制 */
  }
}

function playNotifyChime(): void {
  try {
    const ctx = ensureAudioContext();
    if (!ctx) return;
    if (ctx.state === "suspended") {
      void ctx.resume().catch(() => {});
    }
    const now = ctx.currentTime;
    const notes: [number, number, number][] = [
      [587.33, now, 0.16],        // D5
      [880.0, now + 0.09, 0.25],  // A5
    ];
    for (const [freq, startAt, dur] of notes) {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(freq, startAt);
      gain.gain.setValueAtTime(0.0001, startAt);
      gain.gain.exponentialRampToValueAtTime(0.07, startAt + 0.015);
      gain.gain.exponentialRampToValueAtTime(0.0001, startAt + dur);
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start(startAt);
      osc.stop(startAt + dur + 0.02);
    }
  } catch {
    /* 静默忽略音频错误 */
  }
}

function setBrowserEnabled(on: boolean): NotifySettings {
  const cur = readPrefSettings();
  const nextScenes =
    on && !Object.values(cur.browser.scenes).some(Boolean)
      ? { ...DEFAULT_BROWSER_SCENES }
      : cur.browser.scenes;
  return writePrefSettings({
    ...cur,
    browser: { enabled: on, scenes: nextScenes },
  });
}

export function toggleNotifyChannel(_channel: NotifyChannelKey = "browser"): void {
  const cur = readPrefSettings();
  primeNotifyAudio();
  const st = syncState();
  if (cur.browser.enabled) {
    setBrowserEnabled(false);
    requestingPermission = false;
    clearUnreadBadge();
    syncState();
    toast("已关闭浏览器通知");
    return;
  }

  setBrowserEnabled(true);

  if (!st.secureContext) {
    requestingPermission = false;
    syncState();
    toast("已开启浏览器提醒（HTTP 下启用提示音与标题闪烁）");
    return;
  }

  if (st.supported && Notification.permission === "default") {
    const permPromise = invokeBrowserPermission();
    requestingPermission = true;
    syncState();
    toast("已开启浏览器通知，请在浏览器左上角权限提示中点击「允许」");
    void permPromise.then((perm) => {
      requestingPermission = false;
      syncState();
      if (perm === "granted") {
        toast("系统桌面通知已授权");
      } else {
        toast("已开启提示音与标签页提醒（如需桌面弹窗，请在地址栏左侧允许通知）");
      }
    });
    return;
  }

  requestingPermission = false;
  syncState();
  if (st.supported && Notification.permission === "granted") {
    toast("已开启浏览器通知");
  } else if (st.iosNeedsInstall) {
    toast("已开启提示音与站内提醒；iOS 系统弹窗请先点 Safari 分享「添加到主屏幕」");
  } else if (st.permission === "denied") {
    toast("已开启提示音与标题提醒（如需桌面弹窗，请在地址栏左侧允许通知）");
  } else {
    toast("已开启浏览器通知");
  }
}

export function updateNotifyScene(channel: NotifyChannelKey, scene: NotifySceneKey, value: boolean): void {
  const cur = readPrefSettings();
  const next = writePrefSettings({
    ...cur,
    [channel]: {
      ...cur[channel],
      scenes: { ...cur[channel].scenes, [scene]: value },
    },
  });
  syncState();
}

/* 手动发送一条测试通知（支持 delayMs=0 立即同步触发，或 delayMs=3000 切后台体验真实唤起） */
export function sendTestNotification(delayMs = 0): void {
  primeNotifyAudio();
  const cur = syncState();

  if (!cur.secureContext) {
    if (!cur.browser.enabled) {
      setBrowserEnabled(true);
      syncState();
    }
    const triggerFallback = () => {
      playNotifyChime();
      startTitleAlert("admuse studio 任务完成提醒");
      toast("已播放提示音并闪烁标题（当前为 HTTP 地址，系统级桌面横幅需 HTTPS 或 localhost）");
    };
    if (delayMs > 0) {
      toast(`${Math.round(delayMs / 1000)} 秒后将播放提示音并闪烁标题…`);
      window.setTimeout(triggerFallback, delayMs);
    } else {
      triggerFallback();
    }
    return;
  }

  if (!cur.supported) {
    playNotifyChime();
    toast(cur.iosNeedsInstall ? "请先「添加到主屏幕」后再测试系统通知（已播放提示音）" : "当前浏览器不支持系统通知 API（已播放提示音）");
    return;
  }

  const fireDemo = () => {
    playNotifyChime();
    if (delayMs > 0 || document.hidden || !document.hasFocus()) {
      bumpUnreadBadge();
      startTitleAlert("admuse studio 系统通知已生效");
    }
    void showOsNotification({
      key: `studio-test-${Date.now()}`,
      title: "admuse studio 系统通知已生效",
      body: delayMs > 0
        ? "后台系统通知已送达！点击即可唤醒窗口直达工单"
        : "视频生成或批量跑片完成时，点击通知即可直达对应工单",
      hash: "#/jobs",
    }).then((res) => {
      if (res.ok) {
        toast(
          delayMs > 0
            ? "后台测试通知已发出，请查看系统右上角横幅（点击可唤回本页）"
            : "已发出系统测试通知与提示音（若当前窗口聚焦被系统折叠，可试「3秒后切后台」）",
        );
      } else {
        toast(`系统通知未送达（${res.error || "浏览器限制"}），已保留提示音与站内提醒`);
      }
    });
  };

  if (Notification.permission === "granted") {
    if (!cur.browser.enabled) {
      setBrowserEnabled(true);
      syncState();
    }
    if (delayMs > 0) {
      toast(`${Math.round(delayMs / 1000)} 秒后发送测试通知，请立即切到桌面或其他应用观察右上角横幅…`);
      window.setTimeout(fireDemo, delayMs);
    } else {
      fireDemo();
    }
    return;
  }

  if (Notification.permission === "default") {
    const permPromise = invokeBrowserPermission();
    requestingPermission = true;
    setBrowserEnabled(true);
    syncState();
    void permPromise.then((perm) => {
      requestingPermission = false;
      syncState();
      if (perm === "granted") {
        if (delayMs > 0) {
          toast(`${Math.round(delayMs / 1000)} 秒后发送测试通知，请切到后台观察横幅…`);
          window.setTimeout(fireDemo, delayMs);
        } else {
          fireDemo();
        }
      } else {
        toast("浏览器未弹出或未授予通知权限，请点击地址栏左侧图标允许「通知」");
      }
    });
    return;
  }

  toast("通知权限当前为「禁止」，请点击浏览器地址栏左侧图标将「通知」改为允许");
}

const firedKeys = new Set<string>();
const recentJobNotifiedAt = new Map<string, number>();

function rememberFiredKey(key: string): boolean {
  if (firedKeys.has(key)) return false;
  firedKeys.add(key);
  if (firedKeys.size > MAX_FIRED_KEYS) {
    const oldest = firedKeys.values().next().value;
    if (oldest !== undefined) firedKeys.delete(oldest);
  }
  return true;
}

function cleanJob(job?: string | null): string | undefined {
  if (!job || typeof job !== "string") return undefined;
  const trimmed = job.trim();
  if (!trimmed || trimmed.startsWith("sample-")) return undefined;
  return trimmed;
}

function compactText(text?: string | null, max = 72): string {
  if (!text) return "";
  const clean = text.replace(/\s+/g, " ").trim();
  return clean.length > max ? `${clean.slice(0, max - 1)}…` : clean;
}

function isAlreadyViewing(hash?: string, relatedJob?: string): boolean {
  if (!hash) return true;
  const norm = (h: string) => h.replace(/\/+$/, "");
  const cur = norm(window.location.hash || "#/jobs");
  const tgt = norm(hash);
  if (cur === tgt) return true;
  if (relatedJob && cur === `#/jobs/${encodeURIComponent(relatedJob)}`) return true;
  return false;
}

const MAX_ACTIVE_NOTIFICATIONS = 12;
const activeNotifications = new Set<Notification>();

function retainNotification(n: Notification): void {
  if (activeNotifications.size >= MAX_ACTIVE_NOTIFICATIONS) {
    const oldest = activeNotifications.values().next().value;
    if (oldest !== undefined) activeNotifications.delete(oldest);
  }
  activeNotifications.add(n);
}

function tryWindowNotification(
  payload: TaskNotifyPayload,
  opts: { icon?: string; withRichOpts: boolean; autoCloseMs: number; hash: string },
): Promise<OsNotifyResult | null> {
  if (typeof window === "undefined" || !("Notification" in window)) {
    return Promise.resolve(null);
  }
  let n: Notification;
  try {
    const initOpts: NotificationOptions & { renotify?: boolean } = opts.withRichOpts
      ? {
          body: payload.body,
          icon: opts.icon,
          tag: payload.key,
          renotify: true,
        }
      : { body: payload.body };
    n = new Notification(payload.title, initOpts);
  } catch (err) {
    console.warn("[studio-notify] window Notification threw:", err);
    return Promise.resolve(null);
  }

  retainNotification(n);
  n.onclick = () => {
    try { window.focus(); } catch { /* ignore */ }
    if (opts.hash) window.location.hash = opts.hash;
    clearUnreadBadge();
    try { n.close(); } catch { /* ignore */ }
  };
  n.onclose = () => {
    activeNotifications.delete(n);
  };
  if (opts.autoCloseMs > 0) {
    window.setTimeout(() => {
      try { n.close(); } catch { /* ignore */ }
    }, opts.autoCloseMs);
  }

  return new Promise<OsNotifyResult | null>((resolve) => {
    let settled = false;
    const timer = window.setTimeout(() => {
      if (settled) return;
      settled = true;
      resolve({ ok: true, via: "window" });
    }, 280);
    n.onshow = () => {
      if (settled) return;
      settled = true;
      window.clearTimeout(timer);
      resolve({ ok: true, via: "window" });
    };
    n.onerror = (ev) => {
      activeNotifications.delete(n);
      console.warn("[studio-notify] window Notification error:", ev);
      if (settled) return;
      settled = true;
      window.clearTimeout(timer);
      resolve(null);
    };
  });
}

async function showOsNotification(
  payload: TaskNotifyPayload,
  opts?: { autoCloseMs?: number },
): Promise<OsNotifyResult> {
  const baseUri = (typeof document !== "undefined" && document.baseURI) || window.location.href.split("#")[0];
  const icon = new URL("./pwa-192.png", baseUri).href;
  const badge = new URL("./favicon-32.png", baseUri).href;
  const hash = payload.hash || "#/jobs";
  const autoCloseMs = opts?.autoCloseMs ?? 0;
  let lastErr = "当前环境不可发送系统通知";

  /* 通道 1（桌面首选）：直接同步构造页面级 Notification，保留点击手势与主应用通知通道 */
  if (typeof window !== "undefined" && "Notification" in window && !detectIos()) {
    const rich = await tryWindowNotification(payload, { icon, withRichOpts: true, autoCloseMs, hash });
    if (rich) return rich;
    const minimal = await tryWindowNotification(payload, { withRichOpts: false, autoCloseMs, hash });
    if (minimal) return minimal;
    lastErr = "页面级 Notification 构造或展示失败";
  }

  /* 通道 2（兜底）：Service Worker 通道，面向 Android Chrome 与 iOS 主屏幕 PWA */
  try {
    if ("serviceWorker" in navigator) {
      const reg = await navigator.serviceWorker.getRegistration();
      if (reg && reg.active) {
        const swOpts = {
          body: payload.body,
          icon,
          badge,
          tag: payload.key,
          renotify: true,
          data: { hash },
        } as NotificationOptions;
        try {
          await reg.showNotification(payload.title, swOpts);
          return { ok: true, via: "sw" };
        } catch (swErr) {
          lastErr = String(swErr);
          reg.active.postMessage({ type: "STUDIO_SHOW_NOTIFICATION", title: payload.title, options: swOpts });
          return { ok: true, via: "sw" };
        }
      }
      lastErr = "Service Worker 未激活";
    }
  } catch (err) {
    lastErr = String(err);
  }

  console.warn("[studio-notify] all channels failed:", lastErr);
  return { ok: false, via: "none", error: lastErr };
}

export function notifyTaskEvent(payload: TaskNotifyPayload, opts?: { quietIfViewing?: boolean }): void {
  const cur = syncState();
  if (!cur.browser.enabled) return;
  if (!rememberFiredKey(payload.key)) return;

  const inBackground = document.hidden || !document.hasFocus();
  if (opts?.quietIfViewing && !inBackground && isAlreadyViewing(payload.hash, payload.job)) {
    return;
  }

  playNotifyChime();

  if (inBackground) {
    bumpUnreadBadge();
    startTitleAlert(payload.title);
  }

  if (cur.osReady) {
    void showOsNotification(payload, { autoCloseMs: inBackground ? 0 : 7000 });
  }

  if (!inBackground) {
    if (!isAlreadyViewing(payload.hash, payload.job)) {
      const msg = payload.body ? `${payload.title} · ${compactText(payload.body, 36)}` : payload.title;
      toast(
        msg,
        payload.hash
          ? { label: "查看", fn: () => { window.location.hash = payload.hash!; } }
          : undefined,
      );
    } else {
      toast(payload.title);
    }
  }
}

/* ── 当前标签页发起或正在跟进的任务追踪（跨页面切走也不丢完成提醒）── */

let seqSeed = 0;
const nextSeq = () => ++seqSeed;

export interface WatchSessionMeta {
  title?: string | null;
  job?: string | null;
  owner?: string | null;
  group?: string | null;
  initiatedByMe?: boolean;
}

interface WatchedSession {
  sid: string;
  turnSeq: number;
  startedAt: number;
  lastStreamAt: number;
  owner?: string;
  group?: string;
  initiatedByMe?: boolean;
  title?: string;
  job?: string;
  videoTitle?: string;
  hasVideo?: boolean;
  errorText?: string;
  replyText?: string;
  stopped?: boolean;
}

const watchedSessions = new Map<string, WatchedSession>();
let watchTimer: number | null = null;
let watchWorker: Worker | null = null;
let watchWorkerUrl: string | null = null;
let watchPolling = false;

function stopWatchTicker(): void {
  if (watchTimer !== null && typeof window !== "undefined") {
    window.clearInterval(watchTimer);
    watchTimer = null;
  }
  if (watchWorker) {
    try { watchWorker.terminate(); } catch { /* ignore */ }
    watchWorker = null;
  }
  if (watchWorkerUrl) {
    try { URL.revokeObjectURL(watchWorkerUrl); } catch { /* ignore */ }
    watchWorkerUrl = null;
  }
}

/* 优先用 Web Worker 定时驱动，绕过 Chrome 后台标签页 >5 分钟强节流 */
function startWatchTicker(cb: () => void, ms: number): void {
  if (watchWorker || watchTimer !== null || typeof window === "undefined") return;
  try {
    if (typeof Worker === "function" && typeof Blob === "function") {
      const code = `setInterval(() => postMessage(0), ${ms});`;
      const url = URL.createObjectURL(new Blob([code], { type: "application/javascript" }));
      const worker = new Worker(url);
      worker.onmessage = () => cb();
      worker.onerror = () => {
        stopWatchTicker();
        watchTimer = window.setInterval(cb, ms);
      };
      watchWorker = worker;
      watchWorkerUrl = url;
      return;
    }
  } catch {
    stopWatchTicker();
  }
  watchTimer = window.setInterval(cb, ms);
}

function ensureWatchLoop(): void {
  const hasAny = watchedSessions.size > 0;
  if (!hasAny) {
    stopWatchTicker();
    return;
  }
  startWatchTicker(() => {
    void pollWatched();
  }, WATCH_POLL_MS);
}

function canWatchDialog(meta?: WatchSessionMeta): boolean {
  const group = (meta?.group || "").trim();
  if (group && group !== "front") return false;
  if (meta?.initiatedByMe) return true;
  const me = studioUser().trim();
  const owner = (meta?.owner || "").trim();
  return Boolean(me) && owner === me;
}

export function watchSessionTurn(
  sid: string,
  meta?: WatchSessionMeta,
): void {
  if (!sid) return;
  const now = Date.now();
  const existing = watchedSessions.get(sid);
  const job = cleanJob(meta?.job) || existing?.job;
  const title = compactText(meta?.title) || existing?.title;
  const owner = (meta?.owner || "").trim() || existing?.owner;
  const group = (meta?.group || "").trim() || existing?.group;

  if (existing) {
    if (group && group !== "front") {
      watchedSessions.delete(sid);
      ensureWatchLoop();
      return;
    }
    if (!existing.initiatedByMe && !meta?.initiatedByMe && !canWatchDialog({ ...meta, owner, group })) {
      watchedSessions.delete(sid);
      ensureWatchLoop();
      return;
    }
    existing.lastStreamAt = now;
    if (title) existing.title = title;
    if (job) existing.job = job;
    if (owner) existing.owner = owner;
    if (group) existing.group = group;
    if (meta?.initiatedByMe) existing.initiatedByMe = true;
    ensureWatchLoop();
    return;
  }

  if (!canWatchDialog(meta)) return;

  watchedSessions.set(sid, {
    sid,
    turnSeq: nextSeq(),
    startedAt: now,
    lastStreamAt: now,
    owner: owner || studioUser().trim() || undefined,
    group: group || "front",
    initiatedByMe: Boolean(meta?.initiatedByMe),
    title: title || undefined,
    job,
  });
  ensureWatchLoop();
}

export function touchSessionStream(sid: string): void {
  const w = watchedSessions.get(sid);
  if (w) w.lastStreamAt = Date.now();
}

export function noteSessionOutput(
  sid: string,
  patch: {
    title?: string | null;
    job?: string | null;
    videoTitle?: string | null;
    hasVideo?: boolean;
    errorText?: string | null;
    replyText?: string | null;
    stopped?: boolean;
  },
): void {
  const w = watchedSessions.get(sid);
  if (!w) return;
  w.lastStreamAt = Date.now();
  const title = compactText(patch.title);
  const job = cleanJob(patch.job);
  const videoTitle = compactText(patch.videoTitle);
  const err = compactText(patch.errorText, 90);
  const reply = compactText(patch.replyText, 90);
  if (title) w.title = title;
  if (job) w.job = job;
  if (videoTitle) w.videoTitle = videoTitle;
  if (patch.hasVideo) w.hasVideo = true;
  if (err) w.errorText = err;
  if (reply) w.replyText = reply;
  if (patch.stopped) w.stopped = true;
}

export function unwatchSession(sid?: string | null): void {
  if (!sid) return;
  watchedSessions.delete(sid);
  ensureWatchLoop();
}

export function finishWatchedSession(
  sid: string,
  override?: { title?: string | null; job?: string | null },
): void {
  const w = watchedSessions.get(sid);
  if (!w) return;
  watchedSessions.delete(sid);
  ensureWatchLoop();
  if (w.stopped) return;

  const job = w.job || cleanJob(override?.job);
  const sessTitle = compactText(override?.title) || w.title;
  const hash = job
    ? `#/jobs/${encodeURIComponent(job)}`
    : `#/chat/${encodeURIComponent(sid)}`;
  const st = syncState();

  if (w.errorText && !w.hasVideo) {
    const errHash = `#/chat/${encodeURIComponent(sid)}`;
    if (st.browser.enabled && st.browser.scenes.turn_error) {
      notifyTaskEvent({
        key: `sess-err:${sid}:${w.turnSeq}`,
        title: "任务执行异常",
        body: w.errorText || sessTitle || "点击查看异常详情",
        hash: errHash,
        job,
      });
    }
    return;
  }

  if (w.hasVideo) {
    if (!st.browser.enabled || !st.browser.scenes.video_done) return;

    if (job) {
      const prevJobAt = recentJobNotifiedAt.get(job) || 0;
      if (Date.now() - prevJobAt < JOB_DEDUP_MS) return;
      recentJobNotifiedAt.set(job, Date.now());
    }

    const title = job ? `成片已就绪 · ${job}` : "成片已就绪";
    const body = w.videoTitle || sessTitle || "视频渲染完成，点击查看成片";

    notifyTaskEvent({
      key: `sess-ok:${sid}:${w.turnSeq}`,
      title,
      body,
      hash,
      job,
    });
    return;
  }

  if (!st.browser.enabled || !st.browser.scenes.reply_done) return;
  const title = sessTitle ? `回复已完成 · ${compactText(sessTitle, 24)}` : "消息回复已完成";
  const body = w.replyText || sessTitle || "点击查看最新回复";
  notifyTaskEvent(
    {
      key: `sess-reply:${sid}:${w.turnSeq}`,
      title,
      body,
      hash: `#/chat/${encodeURIComponent(sid)}`,
    },
    { quietIfViewing: true },
  );
}

async function hydrateFinishedSessionFromDetail(sid: string, w: WatchedSession): Promise<void> {
  if (w.hasVideo || w.errorText || w.replyText || w.stopped) return;
  try {
    const detail = await api<{ events?: any[] }>(`/api/sessions/${encodeURIComponent(sid)}`);
    const evs = Array.isArray(detail?.events) ? detail.events : [];
    let lastUserIdx = -1;
    for (let i = evs.length - 1; i >= 0; i -= 1) {
      if (evs[i]?.type === "user") {
        lastUserIdx = i;
        break;
      }
    }
    const turnEvs = lastUserIdx >= 0 ? evs.slice(lastUserIdx + 1) : evs;
    for (const ev of turnEvs) {
      if (!ev || typeof ev !== "object") continue;
      if (ev.type === "product") {
        if (ev.kind === "job") {
          noteSessionOutput(sid, { job: ev.job, title: ev.title || ev.text });
        } else {
          noteSessionOutput(sid, { job: ev.job, videoTitle: ev.title || ev.text, hasVideo: true });
        }
      } else if (ev.type === "error") {
        noteSessionOutput(sid, { errorText: ev.text || ev.error || "任务执行异常" });
      } else if (ev.type === "assistant") {
        if (ev.stop_reason === "stopped" || ev.stop_reason === "paused" || ev.text === "（已停止）") {
          noteSessionOutput(sid, { stopped: true });
        } else if (ev.stop_reason === "timeout") {
          noteSessionOutput(sid, { errorText: "会话等待超时" });
        } else if (ev.text) {
          noteSessionOutput(sid, { replyText: ev.text });
        }
      }
    }
  } catch {
    /* 拉取详情失败则沿用摘要字段收尾 */
  }
}

async function pollWatched(): Promise<void> {
  if (watchPolling) return;
  watchPolling = true;
  const now = Date.now();
  try {
    for (const [sid, w] of [...watchedSessions.entries()]) {
      if (now - w.startedAt > WATCH_MAX_AGE_MS) {
        watchedSessions.delete(sid);
        continue;
      }
      if (now - w.startedAt < 2500 || now - w.lastStreamAt < 5000) continue;
      try {
        const list = await api<{ items?: any[] }>(`/api/sessions?limit=1&group=front&include=${encodeURIComponent(sid)}`).then((d) => d.items || []);
        const row = list.find((x) => x.id === sid);
        if (!row) {
          if (now - w.startedAt >= 30_000) {
            watchedSessions.delete(sid);
          }
          continue;
        }
        if (row.group && row.group !== "front") {
          watchedSessions.delete(sid);
          continue;
        }
        if (!w.initiatedByMe) {
          const me = studioUser().trim();
          if (!me || (row.user || "").trim() !== me) {
            watchedSessions.delete(sid);
            continue;
          }
        }
        if (!row.live) {
          await hydrateFinishedSessionFromDetail(sid, w);
          const singleJob = Array.isArray(row.jobs) && row.jobs.length === 1 ? row.jobs[0] : undefined;
          finishWatchedSession(sid, {
            title: row.title,
            job: row.last_job || singleJob,
          });
        }
      } catch {
        /* 网络抖动下轮重试 */
      }
    }
  } finally {
    watchPolling = false;
    ensureWatchLoop();
  }
}

let notifyInitialized = false;

export function initNotify(): void {
  if (notifyInitialized || typeof window === "undefined") return;
  notifyInitialized = true;
  syncState();

  const onFocusOrVisible = () => {
    syncState();
    if (!document.hidden && document.hasFocus()) {
      clearUnreadBadge();
    }
    if (!document.hidden) {
      void pollWatched();
    }
  };

  window.addEventListener("focus", onFocusOrVisible);
  document.addEventListener("visibilitychange", onFocusOrVisible);
  window.addEventListener("pointerdown", primeNotifyAudio, { once: true, passive: true });
  window.addEventListener("keydown", primeNotifyAudio, { once: true, passive: true });
  studioUserChanged(() => {
    const me = studioUser().trim();
    for (const [sid, w] of [...watchedSessions.entries()]) {
      if (!me || (w.owner && w.owner !== me)) {
        watchedSessions.delete(sid);
      }
    }
    ensureWatchLoop();
  });

  try {
    if ("permissions" in navigator && typeof navigator.permissions?.query === "function") {
      void navigator.permissions
        .query({ name: "notifications" as PermissionName })
        .then((status) => {
          status.onchange = () => syncState();
        })
        .catch(() => {});
    }
  } catch {
    /* ignore */
  }

  try {
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.addEventListener("message", (event) => {
        const data = event.data;
        if (data && data.type === "STUDIO_NAVIGATE_HASH" && typeof data.hash === "string") {
          clearUnreadBadge();
          if (data.hash.startsWith("#/") && window.location.hash !== data.hash) {
            window.location.hash = data.hash;
          }
        }
      });
    }
  } catch {
    /* ignore */
  }
}
