export type PreviewSpec = { width: number; height: number; fps: number; duration: number };
export type PreviewMessage =
  | { type: "ready"; spec: PreviewSpec }
  | { type: "time"; time: number; playing: boolean; seq: number; refresh?: number }
  | { type: "error"; error: string };

/** Self-contained: this function is stringified into the opaque sandbox, never imported there. */
export function htmlPreviewBridge(scope?: Window & typeof globalThis, capabilityRoot = "") {
  const magic = "studio-html-preview";
  const version = 1;
  const epsilon = 1e-7; // Same end-frame tolerance as vk NativeSpec.frames.
  function parseSpec(value: unknown): PreviewSpec | null {
    if (!value || typeof value !== "object") return null;
    const { width, height, fps, duration } = value as PreviewSpec;
    if (![width, height, fps, duration].every(n => typeof n === "number" && Number.isFinite(n) && n > 0)
      || !Number.isSafeInteger(width) || !Number.isSafeInteger(height) || width % 2 || height % 2
      || !Number.isSafeInteger(fps) || !Number.isSafeInteger(Math.ceil(duration * fps))) return null;
    return { width, height, fps, duration };
  }
  function lastFrame(spec: PreviewSpec): number {
    return Math.max(0, Math.ceil(spec.duration * spec.fps - epsilon) - 1);
  }
  function frameIndex(time: number, spec: PreviewSpec): number {
    return Math.min(lastFrame(spec), Math.max(0, Math.floor(time * spec.fps + epsilon)));
  }
  function frameTime(time: number, spec: PreviewSpec): number {
    return frameIndex(time, spec) / spec.fps;
  }
  function validateMessage(value: unknown, spec?: PreviewSpec | null): PreviewMessage | null {
    if (!value || typeof value !== "object") return null;
    const v = value as any;
    if (v.type === "ready") {
      const parsed = parseSpec(v.spec);
      return parsed ? { type: "ready", spec: parsed } : null;
    }
    if (v.type === "error" && typeof v.error === "string" && v.error.trim() && v.error.length <= 1000)
      return { type: "error", error: v.error };
    if (v.type === "time" && spec && typeof v.time === "number" && Number.isFinite(v.time)
      && v.time >= 0 && v.time <= lastFrame(spec) / spec.fps && typeof v.playing === "boolean"
      && Number.isSafeInteger(v.seq) && v.seq >= 0
      && Math.abs(v.time * spec.fps - Math.round(v.time * spec.fps)) < 1e-6)
      return { type: "time", time: v.time, playing: v.playing, seq: v.seq };
    return null;
  }

  if (scope) {
    const w = scope;
    const d = w.document;
    const setTimer = w.setTimeout.bind(w);
    const clearTimer = w.clearTimeout.bind(w);
    const requestFrame = w.requestAnimationFrame.bind(w);
    const cancelFrame = w.cancelAnimationFrame.bind(w);
    const now = w.performance.now.bind(w.performance);
    const timers = new Set<number>();
    let port: MessagePort | null = null;
    let initialized = false;
    let stopped = false;
    let failed = false;
    let ready = false;
    let spec: PreviewSpec | null = null;
    let failure = "";
    let playing = false;
    let current = 0;
    let desired = 0;
    let rendered = -1;
    let busy = false;
    let requestSeq = 0;
    let refreshRevision = 0;
    let raf = 0;
    let clock = 0;
    let startTime = 0;
    let readinessDeadline = 0;
    const author = w as any;
    const localResource = (url: string) => !!capabilityRoot && url.startsWith(capabilityRoot);
    function pageError(event: ErrorEvent) {
      const target = event.target as HTMLElement & { src?: string; href?: string; rel?: string };
      if (target && target !== (w as any) && target !== (d as any)) {
        if (target.tagName === "LINK" && /(?:^|\s)(?:icon|manifest)(?:\s|$)/i.test(target.rel || "")) return;
        const url = target.src || target.href || "";
        if (target.tagName === "SCRIPT" || localResource(url)) fail(`HTML 必需资源加载失败：${url}`);
      } else if (event.message) fail(`HTML 页面脚本错误：${event.message}`);
    }
    const rejection = (event: PromiseRejectionEvent) => fail(`HTML 页面异步错误：${String(event.reason)}`);
    function policyViolation(event: SecurityPolicyViolationEvent) {
      const directive = event.effectiveDirective;
      if (directive.startsWith("script-src") || (localResource(event.blockedURI)
        && /^(?:img|media|font|style|connect)-src/.test(directive)))
        fail(`HTML 必需资源被安全策略阻止：${directive} ${event.blockedURI}`);
    }
    const timer = (fn: () => void, ms: number) => {
      const id = setTimer(() => { timers.delete(id); if (!stopped) fn(); }, ms);
      timers.add(id);
      return id;
    };
    const clear = (id: number) => { clearTimer(id); timers.delete(id); };
    const send = (message: PreviewMessage) => {
      if (!stopped && port) { try { port.postMessage(message); } catch { dispose(); } }
    };
    const reportTime = (renderComplete = false) => {
      // Pause/play must not acknowledge a pending seek with the previous rendered position.
      if (!ready || rendered !== desired || (busy && !renderComplete)) return;
      send({ type: "time", time: current, playing, seq: requestSeq, refresh: refreshRevision });
    };
    function mute() {
      for (const media of d.querySelectorAll<HTMLMediaElement>("audio,video")) {
        media.muted = true;
        media.defaultMuted = true;
      }
    }
    const muteEvent = () => mute();
    const observer = new w.MutationObserver(muteEvent);
    observer.observe(d, { subtree: true, childList: true });
    d.addEventListener("volumechange", muteEvent, true);
    d.addEventListener("play", muteEvent, true);
    function pause() {
      playing = false;
      if (raf) cancelFrame(raf);
      raf = 0;
    }
    function fail(error: unknown) {
      if (stopped || failed) return;
      failed = true;
      failure = String(error instanceof Error ? error.message : error).slice(0, 1000) || "HTML 预览失败";
      pause();
      for (const id of timers) clearTimer(id);
      timers.clear();
      send({ type: "error", error: failure });
    }
    function dispose() {
      if (stopped) return;
      stopped = true;
      pause();
      for (const id of timers) clearTimer(id);
      timers.clear();
      observer.disconnect();
      d.removeEventListener("volumechange", muteEvent, true);
      d.removeEventListener("play", muteEvent, true);
      w.removeEventListener("message", init);
      w.removeEventListener("pagehide", dispose);
      w.removeEventListener("unload", dispose);
      w.removeEventListener("error", pageError, true);
      w.removeEventListener("unhandledrejection", rejection);
      d.removeEventListener("securitypolicyviolation", policyViolation);
      if (port) { port.onmessage = null; port.close(); port = null; }
    }
    async function render(time: number) {
      mute();
      for (const animation of d.getAnimations()) { animation.pause(); animation.currentTime = time * 1000; }
      let timeout = 0;
      try {
        await Promise.race([
          Promise.resolve().then(() => author.renderAt(time)),
          new Promise((_, reject) => { timeout = timer(() => reject(new Error("renderAt 等待超过 30 秒，请检查页面素材后重新加载")), 30000); }),
        ]);
        if (author.__error) throw new Error(String(author.__error));
      } finally {
        clear(timeout);
        mute();
      }
    }
    // One render in flight. While awaiting it, only retain the newest target frame.
    async function pump() {
      if (busy || stopped || failed || !spec) return;
      busy = true;
      try {
        while (!stopped && !failed) {
          const target = desired;
          if (target === rendered) break;
          const time = target / spec.fps;
          const revision = refreshRevision;
          await render(time);
          if (stopped || failed) return;
          if (revision !== refreshRevision) continue;
          rendered = target;
          if (target !== desired) continue;
          current = time;
          if (!ready) {
            ready = true;
            clear(readinessDeadline);
            send({ type: "ready", spec });
          }
          if (playing && target === lastFrame(spec)) pause();
          reportTime(true);
        }
      } catch (error) { fail(error); }
      finally { busy = false; }
    }
    function seek(time: number) {
      if (!spec || stopped || failed) return;
      desired = frameIndex(time, spec);
      if (desired === rendered && !busy) { current = desired / spec.fps; reportTime(); }
      else void pump();
    }
    function tick(timestamp: number) {
      raf = 0;
      if (!playing || !spec || stopped || failed) return;
      const time = Math.min(lastFrame(spec) / spec.fps, startTime + Math.max(0, timestamp - clock) / 1000);
      seek(time);
      if (time < lastFrame(spec) / spec.fps) raf = requestFrame(tick);
      // At the end, pump acknowledges the last rendered frame and stops playback.
      else if (desired === rendered && !busy) { pause(); reportTime(); }
    }
    function play() {
      if (!ready || !spec || playing || failed || stopped) return;
      startTime = desired === lastFrame(spec) ? 0 : desired / spec.fps;
      clock = now();
      playing = true;
      seek(startTime);
      reportTime();
      raf = requestFrame(tick);
    }
    function command(event: MessageEvent) {
      const v = event.data;
      if (!v || typeof v !== "object") return;
      if (v.type === "dispose") { dispose(); return; }
      if (!ready || failed || stopped) return;
      if (v.type === "refresh") {
        refreshRevision++;
        rendered = -1;
        void pump();
        return;
      }
      if (!Number.isSafeInteger(v.seq) || v.seq <= requestSeq) return;
      if (v.type !== "pause" && v.type !== "play"
        && !(v.type === "seek" && typeof v.time === "number" && Number.isFinite(v.time))
        && !(v.type === "step" && (v.delta === -1 || v.delta === 1))) return;
      requestSeq = v.seq;
      if (v.type === "pause") { pause(); reportTime(); }
      else if (v.type === "play") { play(); reportTime(); }
      else if (v.type === "seek") { pause(); seek(v.time); }
      else if (v.type === "step" && spec) { pause(); seek((desired + v.delta) / spec.fps); }
    }
    function checkReady() {
      if (stopped || failed) return;
      if (author.__error) { fail(author.__error); return; }
      if (author.__ready === true) {
        spec = parseSpec(author.DEMO);
        if (!spec) { fail("DEMO 的宽高必须是正偶数整数，fps 必须是正整数，时长必须是正有限数"); return; }
        if (typeof author.renderAt !== "function") { fail("页面缺少 window.renderAt(t)，请检查 HTML 后重新加载"); return; }
        void pump();
        return;
      }
      timer(checkReady, 50);
    }
    function init(event: MessageEvent) {
      if (initialized || stopped || event.source !== w.parent || !event.data
        || event.data.magic !== magic || event.data.version !== version || event.data.type !== "init"
        || event.ports.length !== 1 || !event.ports[0]) return;
      initialized = true;
      port = event.ports[0];
      w.removeEventListener("message", init);
      port.onmessage = command;
      port.start();
      if (failed) send({ type: "error", error: failure });
      else if (ready && spec) { send({ type: "ready", spec }); reportTime(); }
    }
    w.addEventListener("message", init);
    w.addEventListener("pagehide", dispose);
    w.addEventListener("unload", dispose);
    w.addEventListener("error", pageError, true);
    w.addEventListener("unhandledrejection", rejection);
    d.addEventListener("securitypolicyviolation", policyViolation);
    readinessDeadline = timer(() => fail("HTML 页面 30 秒内未就绪，请检查 DEMO、renderAt、__ready 和素材后重新加载"), 30000);
    timer(checkReady, 0);
  }
  return { magic, version, parseSpec, lastFrame, frameIndex, frameTime, validateMessage };
}

export const previewRuntime = htmlPreviewBridge();

/** Runs only in the trusted outer sandbox. Author code receives the inner port, never parentPort. */
export function htmlPreviewWrapperBridge(w: Window & typeof globalThis, authorDocument: string) {
  const d = w.document;
  const magic = "studio-html-preview";
  let parentPort: MessagePort | null = null;
  let innerPort: MessagePort | null = null;
  let inner: HTMLIFrameElement | null = null;
  let initialized = false;
  let loaded = false;
  let connected = false;
  let stopped = false;
  let failure = "";
  let seq = 0;
  let pendingSpec: PreviewSpec | null = null;
  let parentReady = false;
  let timer = 0;
  const finitePositive = (v: unknown) => typeof v === "number" && Number.isFinite(v) && v > 0;
  function clearTimer() { if (timer) w.clearTimeout(timer); timer = 0; }
  function closeInner() {
    clearTimer();
    if (innerPort) {
      try { innerPort.postMessage({ type: "dispose" }); } catch { /* child gone */ }
      innerPort.onmessage = null; innerPort.onmessageerror = null; innerPort.close(); innerPort = null;
    }
  }
  function send(message: unknown) {
    if (!stopped && parentPort) { try { parentPort.postMessage(message); } catch { dispose(); } }
  }
  function fail(error: string) {
    if (stopped || failure) return;
    failure = error.slice(0, 1000);
    closeInner();
    send({ type: "error", error: failure });
  }
  function dispose() {
    if (stopped) return;
    stopped = true;
    closeInner();
    if (parentPort) { parentPort.onmessage = null; parentPort.onmessageerror = null; parentPort.close(); parentPort = null; }
    inner?.removeEventListener("load", childLoad);
    d.removeEventListener("DOMContentLoaded", createInner);
    w.removeEventListener("message", init);
    w.removeEventListener("pagehide", dispose);
    w.removeEventListener("unload", dispose);
  }
  function relay(event: MessageEvent) {
    if (stopped || failure) return;
    const v = event.data;
    if (!v || typeof v !== "object") return;
    if (v.type === "ready") {
      const s = v.spec;
      if (pendingSpec || parentReady || !inner || !innerPort || !s
        || ![s.width, s.height, s.fps, s.duration].every(finitePositive)
        || !Number.isSafeInteger(s.width) || !Number.isSafeInteger(s.height) || s.width % 2 || s.height % 2
        || !Number.isSafeInteger(s.fps) || !Number.isSafeInteger(Math.ceil(s.duration * s.fps))) return;
      pendingSpec = { width: s.width, height: s.height, fps: s.fps, duration: s.duration };
      inner.style.width = `${s.width}px`;
      inner.style.height = `${s.height}px`;
      try { innerPort.postMessage({ type: "refresh" }); }
      catch { fail("HTML 内层页面无法重绘，请重新加载"); }
    } else if (v.type === "time" && typeof v.time === "number" && Number.isFinite(v.time) && v.time >= 0
      && typeof v.playing === "boolean" && Number.isSafeInteger(v.seq) && v.seq >= 0 && v.seq <= seq) {
      if (!parentReady) {
        // The initial time receipt may already be queued before refresh; wait for its render revision.
        if (!pendingSpec || v.refresh !== 1) return;
        parentReady = true;
        clearTimer();
        send({ type: "ready", spec: pendingSpec });
        pendingSpec = null;
      }
      send({ type: "time", time: v.time, playing: v.playing, seq: v.seq });
    } else if (v.type === "error" && typeof v.error === "string" && v.error.trim()) fail(v.error);
  }
  function command(event: MessageEvent) {
    const v = event.data;
    if (!v || typeof v !== "object") return;
    if (v.type === "dispose") { dispose(); return; }
    if (stopped || failure || !parentReady || !innerPort || !Number.isSafeInteger(v.seq) || v.seq <= seq) return;
    let message: object;
    if (v.type === "play" || v.type === "pause") message = { type: v.type, seq: v.seq };
    else if (v.type === "seek" && typeof v.time === "number" && Number.isFinite(v.time)) message = { type: "seek", time: v.time, seq: v.seq };
    else if (v.type === "step" && (v.delta === -1 || v.delta === 1)) message = { type: "step", delta: v.delta, seq: v.seq };
    else return;
    seq = v.seq;
    try { innerPort.postMessage(message); } catch { fail("HTML 内层帧控制连接已关闭，请重新加载"); }
  }
  function connectInner() {
    if (stopped || failure || connected || !loaded || !parentPort || !inner?.contentWindow) return;
    connected = true;
    const channel = new w.MessageChannel();
    innerPort = channel.port1;
    innerPort.onmessage = relay;
    innerPort.onmessageerror = () => fail("HTML 内层帧控制消息无法读取，请重新加载");
    innerPort.start();
    try {
      inner.contentWindow.postMessage({ magic, version: 1, type: "init" }, "*", [channel.port2]);
    } catch {
      channel.port2.close(); fail("HTML 内层页面无法初始化，请重新加载");
    }
  }
  function childLoad() {
    if (stopped || failure) return;
    if (loaded) { fail("HTML 页面发生跳转，预览已停止，请重新加载"); return; }
    loaded = true;
    connectInner();
  }
  function init(event: MessageEvent) {
    const v = event.data;
    if (initialized || stopped || event.source !== w.parent || !v || v.magic !== magic
      || v.version !== 1 || v.type !== "init" || event.ports.length !== 1 || !event.ports[0]) return;
    initialized = true;
    parentPort = event.ports[0];
    w.removeEventListener("message", init);
    parentPort.onmessage = command;
    parentPort.onmessageerror = () => fail("HTML 外层帧控制消息无法读取，请重新加载");
    parentPort.start();
    if (failure) send({ type: "error", error: failure });
    else connectInner();
  }
  function createInner() {
    if (stopped || failure || inner) return;
    inner = d.createElement("iframe");
    inner.setAttribute("sandbox", "allow-scripts");
    inner.setAttribute("allow", "autoplay 'none'; microphone 'none'; camera 'none'; display-capture 'none'");
    inner.setAttribute("referrerpolicy", "no-referrer");
    inner.setAttribute("title", "HTML 作者页面静音帧预览");
    inner.style.cssText = "position:absolute;inset:0;width:100%;height:100%;border:0";
    inner.addEventListener("load", childLoad);
    inner.srcdoc = authorDocument;
    timer = w.setTimeout(() => fail("HTML 内层页面 30 秒内未就绪，请检查源码和素材后重新加载"), 30000);
    d.body.appendChild(inner);
  }
  w.addEventListener("message", init);
  w.addEventListener("pagehide", dispose);
  w.addEventListener("unload", dispose);
  if (d.readyState === "loading") d.addEventListener("DOMContentLoaded", createInner, { once: true });
  else createInner();
}
