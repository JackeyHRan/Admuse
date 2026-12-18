import React, { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../lib/api";
import { extractHtmlTitle } from "../lib/deliverables";
import { buildPreviewDocument, buildPreviewWrapper, createPreviewCursor, previewRuntime } from "../lib/htmlPreview";
import type { HtmlPreviewSource, PreviewSpec } from "../lib/htmlPreview";
import { Button, CopyButton, DelayedSpinner, Icon, Modal, SegmentedTabs, Spinner } from "./ui";

type Props = { job: string; refreshKey?: unknown; className?: string };
type RawSource = { path: string; content: string; baseUrl: string; generation: object };
type ViewMode = "timeline" | "static" | "source";
type Session = {
  generation: object;
  port: MessagePort | null;
  dispose: () => void;
  fail: (error: string) => void;
  spec: PreviewSpec | null;
  cursor: ReturnType<typeof createPreviewCursor>;
  initialized: boolean;
  timer: ReturnType<typeof setTimeout> | null;
};

function isStaticReportHtml(path: string, content: string): boolean {
  if (!/<script\b/i.test(content)) return true;
  const name = (path.split("/").pop() || "").toLowerCase();
  const isReportName = name === "report.html" || name === "报告.html" || name.endsWith("-report.html");
  const hasDemoApi = /\bDEMO\b|\brenderAt\b|__ready\b/.test(content);
  return isReportName && !hasDemoApi;
}

/** Fetches current source only on mount, job/refreshKey changes, or an explicit retry/reload. */
export function HtmlTimelinePreview({ job, refreshKey, className = "" }: Props) {
  const [reload, setReload] = useState(0);
  const [rawData, setRawData] = useState<RawSource | null>(null);
  const [fetchErr, setFetchErr] = useState("");
  const [fetching, setFetching] = useState(true);
  const [viewMode, setViewMode] = useState<ViewMode>("timeline");
  const [deviceVp, setDeviceVp] = useState<"desktop" | "mobile">("desktop");
  const [fullscreen, setFullscreen] = useState(false);

  const [srcdoc, setSrcdoc] = useState<string | null>(null);
  const [spec, setSpec] = useState<PreviewSpec | null>(null);
  const [cur, setCur] = useState(0);
  const [target, setTarget] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("正在读取当前 HTML 源码");
  const iframe = useRef<HTMLIFrameElement>(null);
  const session = useRef<Session | null>(null);
  const drag = useRef<{ pointer: number; resume: boolean } | null>(null);
  const host = useRef<HTMLDivElement>(null);
  const [viewport, setViewport] = useState({ width: 640, height: 480 });

  /* 读取当前工单顶层 HTML 源码；无脚本或 report.html（无 DEMO/renderAt）默认落静态安全预览 */
  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    const generation = {};
    setRawData(null);
    setFetchErr("");
    setFetching(true);
    setError("");
    setStatus("正在读取当前 HTML 源码");
    void (async () => {
      try {
        const data = await api<HtmlPreviewSource>(`/api/jobs/${encodeURIComponent(job)}/html-preview`, {
          signal: controller.signal, credentials: "same-origin", cache: "no-store",
        });
        if (!active) return;
        if (!data || typeof data.path !== "string" || !data.path || typeof data.content !== "string"
          || typeof data.base_url !== "string" || typeof data.expires !== "number" || !Number.isFinite(data.expires)) {
          throw new Error("HTML 预览响应无效，请重新加载");
        }
        const staticFirst = isStaticReportHtml(data.path, data.content);
        setRawData({ path: data.path, content: data.content, baseUrl: data.base_url, generation });
        setViewMode(staticFirst ? "static" : "timeline");
        setFetching(false);
      } catch (e) {
        if (active && !controller.signal.aborted) {
          setFetchErr(e instanceof Error ? e.message : String(e));
          setFetching(false);
          setStatus("");
        }
      }
    })();
    return () => { active = false; controller.abort(); };
  }, [job, refreshKey, reload]);

  /* 静态网页安全隔离 blob URL（脚本禁用，但保留本单签名静态素材与字体） */
  const [staticBlobUrl, setStaticBlobUrl] = useState("");
  useEffect(() => {
    if (!rawData) {
      setStaticBlobUrl("");
      return;
    }
    try {
      const doc = buildPreviewDocument(rawData.content, { baseUrl: rawData.baseUrl, mode: "static" });
      const u = URL.createObjectURL(new Blob([doc], { type: "text/html" }));
      setStaticBlobUrl(u);
      return () => URL.revokeObjectURL(u);
    } catch {
      setStaticBlobUrl("");
    }
  }, [rawData]);

  /* 监听当前激活时间轴容器尺寸（支持正常区与全屏 Modal 切换） */
  useEffect(() => {
    const element = host.current;
    if (!element || viewMode !== "timeline") return;
    const observer = new ResizeObserver(entries => {
      const rect = entries[0]?.contentRect;
      if (rect && rect.width > 0 && rect.height > 0) setViewport({ width: rect.width, height: rect.height });
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, [viewMode, fullscreen, rawData]);

  /* 仅在时间轴模式挂载双层 sandbox iframe 与 30s 就绪计时器 */
  useEffect(() => {
    drag.current = null;
    setSrcdoc(null);
    setSpec(null);
    setCur(0);
    setTarget(0);
    setPlaying(false);
    setError("");
    if (!rawData || viewMode !== "timeline") {
      setStatus("");
      return;
    }
    let active = true;
    const s: Session = {
      generation: rawData.generation, port: null, spec: null, cursor: createPreviewCursor(), initialized: false, timer: null,
      dispose() {
        if (s.timer) clearTimeout(s.timer);
        s.timer = null;
        if (s.port) {
          try { s.port.postMessage({ type: "dispose" }); } catch { /* frame already gone */ }
          s.port.onmessage = null; s.port.onmessageerror = null; s.port.close(); s.port = null;
        }
        s.cursor.playing = false;
      },
      fail(message) {
        if (!active) return;
        s.dispose(); s.spec = null; drag.current = null;
        setPlaying(false); setError(message); setStatus("");
      },
    };
    session.current = s;
    try {
      const authorDocument = buildPreviewDocument(rawData.content, { baseUrl: rawData.baseUrl, mode: "timeline" });
      const wrapped = buildPreviewWrapper(authorDocument, rawData.baseUrl);
      if (!active) return;
      setSrcdoc(wrapped);
      setStatus("正在准备 HTML 页面和首帧（最多 30 秒）");
      s.timer = setTimeout(() => s.fail("HTML 页面 30 秒内未就绪，请检查页面接口或切到静态网页预览"), 30000);
    } catch (e) {
      s.fail(e instanceof Error ? e.message : String(e));
    }
    return () => {
      active = false;
      s.dispose();
      drag.current = null;
      if (session.current === s) session.current = null;
    };
  }, [rawData, viewMode, fullscreen]);

  const connect = () => {
    const s = session.current;
    const frame = iframe.current?.contentWindow;
    if (!s || !frame || !rawData || s.generation !== rawData.generation) return;
    if (s.initialized) { s.fail("HTML 页面发生跳转，预览已停止，请重新加载"); return; }
    s.initialized = true;
    const channel = new MessageChannel();
    s.port = channel.port1;
    channel.port1.onmessage = event => {
      if (session.current !== s || !s.port) return;
      const message = previewRuntime.validateMessage(event.data, s.spec);
      if (!message) return;
      if (message.type === "ready") {
        if (s.spec) return;
        s.spec = message.spec;
        if (s.timer) clearTimeout(s.timer);
        s.timer = null;
        setSpec(message.spec); setStatus("");
      } else if (message.type === "time") {
        if (!s.cursor.accept(message)) return;
        setCur(s.cursor.cur); setPlaying(s.cursor.playing);
        if (!s.cursor.dragging) setTarget(s.cursor.target);
      } else s.fail(message.error);
    };
    channel.port1.onmessageerror = () => s.fail("HTML 帧控制消息无法读取，请重新加载");
    channel.port1.start();
    try {
      // The opaque outer wrapper owns this port; author code only receives a separate inner port.
      frame.postMessage({ magic: previewRuntime.magic, version: previewRuntime.version, type: "init" }, "*", [channel.port2]);
    } catch (e) {
      channel.port2.close(); s.fail(e instanceof Error ? e.message : String(e));
    }
  };
  const command = (message: { type: string; time?: number; delta?: number }) => {
    const s = session.current;
    if (!s?.spec || !s.port) return;
    try { s.port.postMessage({ ...message, seq: s.cursor.request() }); } catch { s.fail("HTML 帧控制连接已关闭，请重新加载"); }
  };
  const pause = () => {
    if (session.current) session.current.cursor.playing = false;
    setPlaying(false); command({ type: "pause" });
  };
  const toggle = () => {
    if (session.current?.cursor.playing) pause();
    else command({ type: "play" });
  };
  const step = (delta: number) => { pause(); command({ type: "step", delta }); };
  const seek = (time: number) => {
    const s = session.current;
    if (!spec || !s || !Number.isFinite(time)) return;
    const value = previewRuntime.frameTime(time, spec);
    s.cursor.target = value;
    setTarget(value); command({ type: "seek", time: value });
  };
  const finishDrag = (event: React.PointerEvent<HTMLInputElement>, cancelled = false) => {
    const previous = drag.current;
    if (!previous || previous.pointer !== event.pointerId) return;
    drag.current = null;
    const cursor = session.current?.cursor;
    if (!cursor) return;
    cursor.dragging = false;
    if (!cancelled) seek(cursor.target);
    if (previous.resume) command({ type: "play" });
  };
  const onKeyDown = (event: React.KeyboardEvent) => {
    if (viewMode !== "timeline") return;
    const t = event.target as HTMLElement;
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey
      || t.closest("input,textarea,select,button,a,[contenteditable]:not([contenteditable=false])") || !spec || error) return;
    if (event.code === "ArrowLeft") { event.preventDefault(); step(-1); }
    else if (event.code === "ArrowRight") { event.preventDefault(); step(1); }
    else if (event.code === "Space") { event.preventDefault(); if (!event.repeat) toggle(); }
  };

  const end = spec ? previewRuntime.lastFrame(spec) / spec.fps : 0;
  const scale = spec ? Math.min(viewport.width / spec.width, viewport.height / spec.height) : 1;
  const disabled = !spec || !!error;
  const htmlTitle = useMemo(() => (rawData ? extractHtmlTitle(rawData.content) : null), [rawData]);

  const renderTimelineStage = (stageCls: string) => (
    <>
      <div ref={host} className={`relative flex items-center justify-center overflow-hidden rounded-xl bg-black ${stageCls}`}>
        {srcdoc && !error && (
          <iframe
            ref={iframe}
            key={`${job}:${reload}:${fullscreen ? "full" : "inline"}`}
            title="HTML 静音帧预览"
            sandbox="allow-scripts"
            allow="autoplay 'none'; microphone 'none'; camera 'none'; display-capture 'none'"
            referrerPolicy="no-referrer"
            srcDoc={srcdoc}
            onLoad={connect}
            className="absolute border-0"
            style={{
              width: spec?.width ?? viewport.width,
              height: spec?.height ?? viewport.height,
              transform: `scale(${spec ? scale : 1})`,
              transformOrigin: "center",
              pointerEvents: "none",
              visibility: spec ? "visible" : "hidden",
            }}
          />
        )}
        {status && !error && (
          <div className="flex items-center gap-2 text-[13px] text-white" role="status"><Spinner />{status}</div>
        )}
      </div>
      {error && (
        <div className="mt-3 flex flex-wrap items-center gap-2 rounded-xl border border-bad/20 bg-bads p-3 text-[13px] text-bad" role="alert">
          <Icon name="alert" />
          <div className="min-w-0 flex-1 break-words">{error}</div>
          <Button size="sm" variant="primary" onClick={() => { setError(""); setViewMode("static"); }}>
            切到静态网页预览
          </Button>
          <Button size="sm" onClick={() => setReload(n => n + 1)}>重试</Button>
        </div>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button size="sm" variant="primary" disabled={disabled} title={disabled ? "页面就绪后可控制帧" : "Space 播放或暂停"} onClick={toggle}>
          {playing ? "暂停" : spec && cur >= end ? "重播" : "播放"}
        </Button>
        <Button size="sm" disabled={disabled} title="左方向键逐帧后退" onClick={() => step(-1)}>上一帧</Button>
        <Button size="sm" disabled={disabled} title="右方向键逐帧前进" onClick={() => step(1)}>下一帧</Button>
        <span className="ml-auto select-text font-mono text-[12px] text-ink3">
          {cur.toFixed(3)} / {spec?.duration.toFixed(3) ?? "—"} 秒{spec ? ` · ${spec.fps} fps` : ""}
        </span>
      </div>
      <label className="mt-3 block text-[12px] text-ink3">全片时间轴
        <input type="range" aria-label="HTML 全片帧时间轴" min={0} max={end} step={spec ? 1 / spec.fps : 1} value={target}
          disabled={disabled} title={disabled ? "页面就绪后可拖动时间轴" : "拖动时暂停，松开恢复此前播放状态"}
          className="mt-1 block w-full accent-acc disabled:cursor-not-allowed disabled:opacity-45"
          onPointerDown={event => {
            const cursor = session.current?.cursor;
            if (disabled || !cursor) return;
            cursor.dragging = true;
            drag.current = { pointer: event.pointerId, resume: cursor.playing };
            event.currentTarget.setPointerCapture(event.pointerId); pause();
          }}
          onChange={event => { if (!drag.current) pause(); seek(Number(event.currentTarget.value)); }}
          onPointerUp={event => finishDrag(event)} onPointerCancel={event => finishDrag(event, true)}
          onLostPointerCapture={event => finishDrag(event, true)} />
      </label>
      <p className="mt-3 text-[12px] text-ink3">预览静音。HTML 预览暂不播放独立混音，请切成片听音轨。</p>
      <p className="mt-1 text-[12px] text-ink3">资源加载和页面跳转受限；这不是完整网络沙箱，请仅预览可信来源的 HTML，不要在工单中存放敏感文件。缺图时，请将依赖保存到本单后重新加载。</p>
    </>
  );

  const renderStaticStage = (stageCls: string) => (
    <div className={`flex flex-col ${stageCls}`}>
      <div className={`relative min-h-0 flex-1 overflow-hidden rounded-xl border border-line ${
        deviceVp === "mobile" ? "flex items-start justify-center overflow-auto bg-raise p-3 sm:items-center sm:p-5" : "bg-white"
      }`}>
        {staticBlobUrl && (
          <iframe
            key={`${job}:${reload}:static:${deviceVp}`}
            src={staticBlobUrl}
            sandbox=""
            referrerPolicy="no-referrer"
            title={htmlTitle || rawData?.path || job}
            className={deviceVp === "mobile"
              ? "h-[min(844px,100%)] min-h-[420px] w-[390px] max-w-full shrink-0 rounded-[26px] border border-line bg-white shadow-pop"
              : "h-full w-full border-0 bg-white"}
          />
        )}
      </div>
      <p className="mt-2.5 text-[12px] text-ink4">
        静态安全预览（脚本已禁用，本单静态图片与字体已挂载）；若包含 `window.DEMO/renderAt` 动态动画，可切到上方「时间轴」。
      </p>
    </div>
  );

  const renderSourceStage = (stageCls: string) => (
    <div className={`flex flex-col overflow-hidden rounded-xl border border-line bg-bg/40 ${stageCls}`}>
      <div className="flex shrink-0 items-center justify-between border-b border-line/80 bg-card/80 px-3.5 py-2 text-[11.5px] text-ink4">
        <span>只读源码（{(rawData?.content.length || 0).toLocaleString("en-US")} 字符）</span>
        {rawData && <CopyButton text={rawData.content} label="复制源码" />}
      </div>
      <pre className="min-h-0 flex-1 select-text cursor-text overflow-auto whitespace-pre-wrap break-all px-4 py-3 font-mono text-[12px] leading-5 text-ink2">
        {rawData?.content || ""}
      </pre>
    </div>
  );

  return (
    <section className={`flex min-h-0 flex-col overflow-auto rounded-2xl border border-line bg-card p-4 shadow-card ${className}`}
      aria-label="当前 HTML 源码预览" tabIndex={0} onKeyDown={onKeyDown}>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="min-w-0">
          <div className="truncate text-[14px] font-semibold tracking-[-0.01em] text-ink">
            {htmlTitle || "HTML 当前源码预览"}
          </div>
          <p className="mt-0.5 text-[12px] font-normal text-ink3">当前源不是已发布版；点击重新加载读取最新源码。</p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {rawData && (
            <SegmentedTabs
              size="sm"
              tabs={[
                { key: "static", label: "静态预览", icon: "globe" },
                { key: "timeline", label: "时间轴", icon: "play" },
                { key: "source", label: "源码", icon: "code" },
              ] as const}
              value={viewMode}
              onChange={(m) => setViewMode(m)}
            />
          )}
          {rawData && viewMode === "static" && (
            <div className="inline-flex items-center rounded-[9px] bg-press p-[2px]" role="group" aria-label="静态预览视口">
              <button type="button" onClick={() => setDeviceVp("desktop")} title="桌面视口"
                aria-pressed={deviceVp === "desktop"}
                className={`flex h-6 w-6 items-center justify-center rounded-[7px] transition ${
                  deviceVp === "desktop" ? "bg-card text-ink shadow-xs" : "text-ink4 hover:text-ink"
                }`}>
                <Icon name="monitor" size={12.5} />
              </button>
              <button type="button" onClick={() => setDeviceVp("mobile")} title="手机视口（390×844）"
                aria-pressed={deviceVp === "mobile"}
                className={`flex h-6 w-6 items-center justify-center rounded-[7px] transition ${
                  deviceVp === "mobile" ? "bg-card text-ink shadow-xs" : "text-ink4 hover:text-ink"
                }`}>
                <Icon name="phone" size={12.5} />
              </button>
            </div>
          )}
          {rawData && (
            <Button size="sm" icon="expand" onClick={() => setFullscreen(true)}>全屏</Button>
          )}
          <Button size="sm" icon="replay" onClick={() => setReload(n => n + 1)}>重新加载</Button>
        </div>
      </div>

      <p className="mb-3 break-all text-[12px] text-ink3">来源：
        <span className="select-text font-mono">{rawData?.path || job}</span>
      </p>

      {fetching ? (
        <div className="flex min-h-[220px] flex-1 items-center justify-center gap-2 rounded-xl bg-bg/50 text-[13px] text-ink3">
          <DelayedSpinner size={16} />正在读取 HTML 源码…
        </div>
      ) : fetchErr ? (
        <div className="mt-1 flex items-start gap-2 rounded-xl border border-bad/20 bg-bads p-3 text-[13px] text-bad" role="alert">
          <Icon name="alert" />
          <div className="min-w-0 flex-1 break-words">{fetchErr}。请检查 HTML 和素材后重试。</div>
          <Button size="sm" onClick={() => setReload(n => n + 1)}>重试</Button>
        </div>
      ) : fullscreen ? (
        <div className="flex min-h-[220px] flex-1 items-center justify-center rounded-xl border border-dashed border-line2 bg-bg/40 text-[12.5px] text-ink4">
          正在全屏窗口中预览…
        </div>
      ) : viewMode === "static" ? (
        renderStaticStage("min-h-[300px] flex-1")
      ) : viewMode === "source" ? (
        renderSourceStage("min-h-[300px] flex-1")
      ) : (
        renderTimelineStage("min-h-[220px] flex-1")
      )}

      {fullscreen && rawData && (
        <Modal
          wide
          title={htmlTitle || rawData.path}
          subtitle={viewMode === "timeline" ? "动态 HTML 时间轴预览（静音）" : viewMode === "static" ? "安全静态网页预览（脚本已禁用）" : rawData.path}
          onClose={() => setFullscreen(false)}
        >
          <div className="flex flex-col gap-3" onKeyDown={onKeyDown}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <SegmentedTabs
                size="sm"
                tabs={[
                  { key: "static", label: "静态预览", icon: "globe" },
                  { key: "timeline", label: "时间轴", icon: "play" },
                  { key: "source", label: "源码", icon: "code" },
                ] as const}
                value={viewMode}
                onChange={(m) => setViewMode(m)}
              />
              {viewMode === "static" && (
                <div className="inline-flex items-center rounded-[9px] bg-press p-[2px]" role="group" aria-label="全屏静态预览视口">
                  <button type="button" onClick={() => setDeviceVp("desktop")} title="桌面视口"
                    aria-pressed={deviceVp === "desktop"}
                    className={`flex h-6 w-6 items-center justify-center rounded-[7px] transition ${
                      deviceVp === "desktop" ? "bg-card text-ink shadow-xs" : "text-ink4 hover:text-ink"
                    }`}>
                    <Icon name="monitor" size={12.5} />
                  </button>
                  <button type="button" onClick={() => setDeviceVp("mobile")} title="手机视口（390×844）"
                    aria-pressed={deviceVp === "mobile"}
                    className={`flex h-6 w-6 items-center justify-center rounded-[7px] transition ${
                      deviceVp === "mobile" ? "bg-card text-ink shadow-xs" : "text-ink4 hover:text-ink"
                    }`}>
                    <Icon name="phone" size={12.5} />
                  </button>
                </div>
              )}
            </div>
            {viewMode === "static" ? (
              renderStaticStage("h-[min(74vh,820px)]")
            ) : viewMode === "source" ? (
              renderSourceStage("h-[min(74vh,820px)]")
            ) : (
              renderTimelineStage("h-[min(60vh,680px)]")
            )}
          </div>
        </Modal>
      )}
    </section>
  );
}

export default HtmlTimelinePreview;
