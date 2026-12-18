import { useEffect, useMemo, useRef, useState } from "react";
import { useSubPermission } from "@/lib/memberScope";
import { api, mediaUrl } from "@/lib/api";
import { buildPreviewDocument } from "@/lib/htmlPreview";
import { previewKind, type PreviewKind } from "@/lib/filelink";
import { probeFile } from "@/lib/fileExist";
import { classifyUrl, extractHtmlTitle, extractJobFromHtmlPath, loadLocalHtmlSource } from "@/lib/deliverables";
import Markdown from "@/components/Markdown";
import Video from "@/components/Video";
import { CopyButton, DelayedSpinner, ErrorBox, Icon, SegmentedTabs, Tag } from "@/components/ui";

export type PreviewLayout = "normal" | "wide" | "fullscreen";

const baseName = (p: string) => p.split("/").pop() || p;
const KIND_ICON: Record<PreviewKind, string> = {
  md: "doc", html: "globe", pdf: "doc", image: "image", video: "video", audio: "music", text: "doc",
};
const KIND_LABEL: Record<PreviewKind, string> = {
  md: "Markdown", html: "HTML", pdf: "PDF", image: "图片", video: "视频", audio: "音频", text: "文本",
};
const TEXT_LIMIT = 1_000_000; /* 文本类 >1MB 不拉全文（csv 可能很大），提示下载 */

const iconBtn =
  "flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-ink4 transition hover:bg-raise hover:text-ink disabled:pointer-events-none disabled:opacity-35";

function DeviceStage({ viewport, children }: { viewport: "desktop" | "mobile"; children: React.ReactNode }) {
  if (viewport === "desktop") {
    return <div className="relative min-h-0 flex-1 overflow-hidden bg-white">{children}</div>;
  }
  return (
    <div className="relative flex min-h-0 flex-1 items-start justify-center overflow-auto bg-raise p-4 sm:items-center sm:p-6">
      <div className="relative h-[min(844px,100%)] min-h-[480px] w-[390px] max-w-full shrink-0 overflow-hidden rounded-[28px] border border-line bg-white shadow-pop ring-1 ring-white/80">
        {children}
      </div>
    </div>
  );
}

export default function FilePreviewPanel({
  path,
  url,
  initialTitle,
  jobBases,
  layout = "normal",
  onLayoutChange,
  onOpenJob,
  onClose,
  onOpenFile,
  onOpenUrl,
}: {
  path?: string;
  url?: string;
  initialTitle?: string;
  jobBases?: string[];
  layout?: PreviewLayout;
  onLayoutChange?: (next: PreviewLayout) => void;
  onOpenJob?: (job: string) => void;
  onClose: () => void;
  /** md 正文里再出现的文件路径链接 → 切换预览（递归同口径） */
  onOpenFile?: (file: string) => void;
  onOpenUrl?: (url: string, title?: string) => void;
}) {
  const panelRef = useRef<HTMLDivElement>(null);
  const urlDesc = useMemo(() => (url ? classifyUrl(url) : null), [url]);
  const isUrlMode = !!urlDesc;
  const rawEffectivePath = urlDesc?.kind === "studio-media" ? (urlDesc.mediaFile || "") : (path || "");
  const basesKey = (jobBases || []).join("\0");
  const needsProbe = !isUrlMode && !!rawEffectivePath && !!jobBases?.length
    && !rawEffectivePath.startsWith("/")
    && !/^(?:production|samples|learning|assets|data|\.muse|docs)\//.test(rawEffectivePath);
  const [probed, setProbed] = useState<{ raw: string; resolved: string; pending: boolean }>({
    raw: rawEffectivePath, resolved: rawEffectivePath, pending: needsProbe,
  });
  useEffect(() => {
    if (!needsProbe) {
      setProbed({ raw: rawEffectivePath, resolved: rawEffectivePath, pending: false });
      return;
    }
    let alive = true;
    setProbed({ raw: rawEffectivePath, resolved: rawEffectivePath, pending: true });
    probeFile(rawEffectivePath, jobBases || []).then((hit) => {
      if (alive) setProbed({ raw: rawEffectivePath, resolved: hit || rawEffectivePath, pending: false });
    });
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [needsProbe, rawEffectivePath, basesKey]);
  const resolvingPath = needsProbe && (probed.raw !== rawEffectivePath || probed.pending);
  const effectivePath = !isUrlMode && probed.raw === rawEffectivePath ? probed.resolved : rawEffectivePath;
  const kind: PreviewKind | null = urlDesc
    ? (urlDesc.kind === "studio-media" || urlDesc.kind === "direct-media" ? (urlDesc.mediaKind ?? null) : null)
    : (effectivePath ? previewKind(effectivePath) : null);

  const hasReadableSource = urlDesc?.kind === "studio-media" || (!urlDesc && !!effectivePath);
  const needText = !resolvingPath && (kind === "md" || kind === "html" || kind === "text") && hasReadableSource;
  const needPdfBlob = !resolvingPath && kind === "pdf" && urlDesc?.kind !== "direct-media" && hasReadableSource;
  const isExternalWeb = isUrlMode && (urlDesc!.kind === "published-web" || urlDesc!.kind === "external-web");

  const [text, setText] = useState<string | null>(null);
  const [pdfBlobUrl, setPdfBlobUrl] = useState("");
  const [err, setErr] = useState("");
  const [nonce, setNonce] = useState(0); /* 刷新/重试计数 */
  const [htmlBase, setHtmlBase] = useState<string | undefined>();
  const [mtime, setMtime] = useState<number | null>(null);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const [editErr, setEditErr] = useState("");
  const [htmlView, setHtmlView] = useState<"preview" | "source">("preview");
  const [viewport, setViewport] = useState<"desktop" | "mobile">("desktop");
  const [frameLoaded, setFrameLoaded] = useState(false);

  /* 切换目标时重置局部交互态 */
  useEffect(() => {
    setHtmlView("preview");
    setViewport("desktop");
    setEditing(false);
    setEditErr("");
  }, [path, url]);

  /* 外部网页 iframe 加载指示 + 2.2s 自动收敛，避免部分慢子资源长期阻塞状态提示 */
  useEffect(() => {
    if (!isExternalWeb || !urlDesc?.embeddable || urlDesc.mixedContentBlocked) {
      setFrameLoaded(true);
      return;
    }
    setFrameLoaded(false);
    const tm = window.setTimeout(() => setFrameLoaded(true), 2200);
    return () => window.clearTimeout(tm);
  }, [isExternalWeb, urlDesc?.url, urlDesc?.embeddable, urlDesc?.mixedContentBlocked, nonce]);

  /* 读取文本类文件（md / html / text）或本地 PDF 二进制 */
  useEffect(() => {
    setText(null);
    setPdfBlobUrl("");
    setErr("");
    setHtmlBase(undefined);
    setMtime(null);
    setEditing(false);
    setEditErr("");
    if (!needText && !needPdfBlob) return;

    let alive = true;
    let createdPdf = "";
    const controller = new AbortController();
    void (async () => {
      try {
        if (kind === "html" && effectivePath) {
          const loaded = await loadLocalHtmlSource({
            filePath: effectivePath,
            directUrl: urlDesc?.kind === "studio-media" ? urlDesc.url : undefined,
            signal: controller.signal,
          });
          if (alive) {
            setHtmlBase(loaded.baseUrl);
            setText(loaded.content);
            setMtime(loaded.mtime);
          }
          return;
        }
        const targetUrl = urlDesc?.kind === "studio-media"
          ? urlDesc.url
          : mediaUrl(effectivePath, String(Date.now()));
        const response = await fetch(targetUrl, { cache: "no-store", signal: controller.signal });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        if (needPdfBlob) {
          const buf = await response.arrayBuffer();
          if (!alive) return;
          createdPdf = URL.createObjectURL(new Blob([buf], { type: "application/pdf" }));
          setPdfBlobUrl(createdPdf);
          return;
        }
        const content = await response.text();
        const lastModified = Date.parse(response.headers.get("last-modified") || "");
        if (alive) {
          setText(content);
          setMtime(Number.isFinite(lastModified) ? Math.floor(lastModified / 1000) : null);
        }
      } catch (e: any) {
        if (alive && !controller.signal.aborted) setErr(e?.message || String(e));
      }
    })();

    return () => {
      alive = false;
      controller.abort();
      if (createdPdf) URL.revokeObjectURL(createdPdf);
    };
  }, [effectivePath, urlDesc?.kind, urlDesc?.url, kind, needText, needPdfBlob, nonce]);

  /* 本地 html → 静态安全隔离 blob URL（脚本禁用，挂载 <iframe sandbox="" />） */
  const [htmlBlobUrl, setHtmlBlobUrl] = useState("");
  useEffect(() => {
    if (kind !== "html" || text == null) {
      setHtmlBlobUrl("");
      return;
    }
    const body = buildPreviewDocument(text, { baseUrl: htmlBase, mode: "static" });
    const u = URL.createObjectURL(new Blob([body], { type: "text/html" }));
    setHtmlBlobUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [kind, text, htmlBase]);

  const cancelEdit = () => { setEditing(false); setEditErr(""); };

  /* 分层 Esc 监听：有更高优先级顶层弹层时不截断；其余优先退出编辑/全屏，再关闭预览抽屉 */
  const escRef = useRef<() => void>(() => {});
  escRef.current = () => {
    if (editing) { cancelEdit(); return; }
    if (layout === "fullscreen" && onLayoutChange) { onLayoutChange("wide"); return; }
    onClose();
  };
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      const hostEl = panelRef.current;
      const myZ = layout === "fullscreen" ? 75 : 70;
      const modals = Array.from(document.querySelectorAll<HTMLElement>('[role="dialog"][aria-modal="true"], [role="alertdialog"][aria-modal="true"]'));
      const blockedByHigher = modals.some((el) => {
        if (hostEl && (hostEl === el || el.contains(hostEl) || hostEl.contains(el))) return false;
        const z = Number.parseInt(window.getComputedStyle(el).zIndex || "0", 10) || 0;
        if (z > myZ) return true;
        if (z === myZ && hostEl && (hostEl.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING)) return true;
        return false;
      });
      if (blockedByHigher) return;
      e.preventDefault();
      e.stopImmediatePropagation();
      escRef.current();
    };
    window.addEventListener("keydown", h, true);
    return () => window.removeEventListener("keydown", h, true);
  }, [layout]);

  const loading = resolvingPath || (needText && text == null && !err) || (needPdfBlob && !pdfBlobUrl && !err);
  const tooBig = kind === "text" && text != null && text.length > TEXT_LIMIT;
  /* 文本类可编辑：仅通过本地 path 打开时允许编辑，服务端按可写白名单与工单编辑子权限校验 */
  const memberReadOnly = !useSubPermission("jobs", true);
  const canEdit = !memberReadOnly && !isUrlMode && !!effectivePath && (kind === "md" || kind === "text" || kind === "html") && text != null && !tooBig && !err;

  const startEdit = () => { setDraft(text ?? ""); setEditErr(""); setEditing(true); };
  const saveEdit = async () => {
    if (saving || !effectivePath) return;
    setSaving(true); setEditErr("");
    try {
      await api("/api/file", { method: "PUT", body: JSON.stringify({ file: effectivePath, content: draft, mtime }) });
      setText(draft);
      setEditing(false);
      setNonce((n) => n + 1);
    } catch (e: any) {
      setEditErr(e?.message || String(e));
    } finally {
      setSaving(false);
    }
  };

  const dirty = editing && draft !== (text ?? "");
  const jobId = useMemo(() => (kind === "html" && effectivePath ? extractJobFromHtmlPath(effectivePath) : null), [kind, effectivePath]);
  const htmlDocTitle = useMemo(() => (kind === "html" && text ? extractHtmlTitle(text) : null), [kind, text]);

  const headerIcon = urlDesc
    ? urlDesc.icon
    : (kind ? KIND_ICON[kind] : "box");
  const cleanInitialTitle = initialTitle && !/^https?:\/\//i.test(initialTitle.trim()) ? initialTitle.trim() : "";
  const displayTitle = htmlDocTitle || cleanInitialTitle || (effectivePath ? baseName(effectivePath) : urlDesc?.titleHint || "预览");
  const subPath = urlDesc ? (urlDesc.kind === "studio-media" && urlDesc.mediaFile ? urlDesc.mediaFile : urlDesc.url) : effectivePath;
  const copyValue = urlDesc ? urlDesc.url : effectivePath;

  const showViewportToggle = !editing && (
    (kind === "html" && htmlView === "preview" && !!htmlBlobUrl && !err && !loading) ||
    (isExternalWeb && !!urlDesc?.embeddable && !urlDesc.mixedContentBlocked)
  );
  const canRefresh = isExternalWeb || hasReadableSource;
  const downloadHref = !isUrlMode && effectivePath
    ? mediaUrl(effectivePath)
    : urlDesc?.kind === "studio-media"
      ? urlDesc.url
      : "";
  /* 本地 .html 经 /media 服务端强制返回 attachment，不应误导为「新标签预览」 */
  const externalOpenHref = isUrlMode
    ? (urlDesc!.kind === "studio-media" && urlDesc!.mediaKind === "html" ? "" : urlDesc!.url)
    : (kind !== "html" && effectivePath ? mediaUrl(effectivePath) : "");

  return (
    <div ref={panelRef} className="flex h-full min-h-0 flex-col bg-card">
      {/* 顶栏：图标 + 标题/标签/路径 + 工具栏（模式/视口/刷新/打开/下载/宽屏全屏/关闭） */}
      <div className="glass-bar flex shrink-0 flex-wrap items-center gap-x-2 gap-y-1.5 border-b border-line px-3 py-2">
        <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-accs text-accd">
          <Icon name={headerIcon} size={14} />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5">
            <span className="min-w-0 truncate text-[13px] font-semibold tracking-[-0.01em] text-ink" title={displayTitle}>
              {displayTitle}
            </span>
            {dirty && <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-warn" title="有未保存的修改" />}
            {urlDesc ? (
              <Tag tone={urlDesc.badgeTone}>{urlDesc.badgeLabel}</Tag>
            ) : kind ? (
              <Tag tone={kind === "html" ? "info" : "default"}>{KIND_LABEL[kind]}</Tag>
            ) : null}
          </div>
          {subPath && (
            <div className="select-text cursor-text truncate font-mono text-[10.5px] leading-4 text-ink4" title={subPath}>
              {subPath}
            </div>
          )}
        </div>

        {/* HTML 预览 / 源码切换 */}
        {!editing && kind === "html" && text != null && !err && (
          <SegmentedTabs
            size="sm"
            tabs={[
              { key: "preview", label: "预览" },
              { key: "source", label: "源码" },
            ] as const}
            value={htmlView}
            onChange={(v) => setHtmlView(v)}
          />
        )}

        {/* 桌面 / 手机 视口切换 */}
        {showViewportToggle && (
          <div className="inline-flex shrink-0 items-center rounded-[9px] bg-press p-[2px]" role="group" aria-label="预览视口">
            <button type="button" onClick={() => setViewport("desktop")} title="桌面视口"
              aria-pressed={viewport === "desktop"}
              className={`flex h-6 w-6 items-center justify-center rounded-[7px] transition ${
                viewport === "desktop" ? "bg-card text-ink shadow-xs" : "text-ink4 hover:text-ink"
              }`}>
              <Icon name="monitor" size={12.5} />
            </button>
            <button type="button" onClick={() => setViewport("mobile")} title="手机视口（390×844）"
              aria-pressed={viewport === "mobile"}
              className={`flex h-6 w-6 items-center justify-center rounded-[7px] transition ${
                viewport === "mobile" ? "bg-card text-ink shadow-xs" : "text-ink4 hover:text-ink"
              }`}>
              <Icon name="phone" size={12.5} />
            </button>
          </div>
        )}

        <div className="flex shrink-0 items-center gap-1">
          {copyValue && <CopyButton text={copyValue} label={isUrlMode ? "复制链接" : "复制路径"} />}

          {canEdit && (
            <button type="button" onClick={startEdit} title="编辑并保存（Ctrl+S）" className={iconBtn} aria-label="编辑文件">
              <Icon name="edit" size={13} />
            </button>
          )}

          {canRefresh && !editing && (
            <button type="button" onClick={() => setNonce((n) => n + 1)} title="重新加载" aria-label="重新加载" className={iconBtn}>
              <Icon name="replay" size={13} />
            </button>
          )}

          {jobId && onOpenJob && (
            <button type="button" onClick={() => onOpenJob(jobId)}
              title={`打开工单 ${jobId}（支持播放动态 HTML 时间轴）`}
              className="inline-flex h-7 shrink-0 items-center gap-1 rounded-lg bg-accs px-2 text-[11.5px] font-medium text-accd transition hover:bg-acc hover:text-white">
              <Icon name="film" size={12} /><span>工单预览</span>
            </button>
          )}

          {externalOpenHref && (
            <a href={externalOpenHref} target="_blank" rel="noreferrer" title="在新标签页打开"
              className={isExternalWeb
                ? "inline-flex h-7 shrink-0 items-center gap-1 rounded-lg bg-accs px-2 text-[11.5px] font-medium text-accd transition hover:bg-acc hover:text-white"
                : iconBtn}>
              <Icon name="external" size={12.5} />
              {isExternalWeb && <span>新标签打开</span>}
            </a>
          )}

          {downloadHref && (
            <a href={downloadHref} download title={kind === "html" ? "下载 HTML 文件" : "下载文件"} className={iconBtn}>
              <Icon name="download" size={13} />
            </a>
          )}

          {onLayoutChange && layout !== "fullscreen" && (
            <button type="button" onClick={() => onLayoutChange(layout === "wide" ? "normal" : "wide")}
              title={layout === "wide" ? "恢复侧栏宽度" : "加宽预览区"}
              aria-label={layout === "wide" ? "恢复侧栏宽度" : "加宽预览区"}
              className={`hidden md:flex ${iconBtn}`}>
              <Icon name="panel" size={13.5} className={layout === "wide" ? "text-acc" : ""} />
            </button>
          )}

          {onLayoutChange && (
            <button type="button"
              onClick={() => onLayoutChange(layout === "fullscreen" ? "wide" : "fullscreen")}
              title={layout === "fullscreen" ? "退出全屏（Esc）" : "全屏沉浸预览"}
              aria-label={layout === "fullscreen" ? "退出全屏" : "全屏预览"}
              className={iconBtn}>
              <Icon name={layout === "fullscreen" ? "shrink" : "expand"} size={13} />
            </button>
          )}

          <button type="button" onClick={onClose} title="关闭（Esc）" aria-label="关闭预览" className={iconBtn}>
            <Icon name="close" size={14} />
          </button>
        </div>
      </div>

      {/* 内容区 */}
      <div key={`${url || effectivePath}:${editing ? "edit" : kind || urlDesc?.kind || "raw"}`}
        className={editing || kind === "html" || isExternalWeb || kind === "pdf"
          ? "panel-breathe flex min-h-0 flex-1 flex-col"
          : "panel-breathe min-h-0 flex-1 overflow-auto"}>
        {editing ? (
          <div className="flex min-h-0 flex-1 flex-col">
            <textarea value={draft} onChange={(e) => setDraft(e.target.value)} spellCheck={false} autoFocus
              aria-label={`编辑 ${displayTitle}`}
              onKeyDown={(e) => {
                if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") { e.preventDefault(); void saveEdit(); }
                if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); cancelEdit(); }
              }}
              className="min-h-0 w-full flex-1 resize-none bg-card px-4 py-3.5 font-mono text-[12px] leading-5 text-ink2 outline-none" />
            <div className="flex shrink-0 items-center gap-2 border-t border-line px-3 py-2">
              <span className="min-w-0 flex-1 truncate text-[11px] text-ink4">
                {editErr ? <span className="text-bad">{editErr}</span> : "Ctrl+S 保存 · Esc 取消"}
              </span>
              <button type="button" onClick={cancelEdit} className="rounded-md px-2.5 py-1 text-[12px] text-ink3 transition hover:bg-raise hover:text-ink">取消</button>
              <button type="button" onClick={() => void saveEdit()} disabled={saving}
                className="rounded-md bg-acc px-3 py-1 text-[12px] font-medium text-white transition hover:opacity-90 disabled:opacity-50">
                {saving ? "保存中…" : "保存"}
              </button>
            </div>
          </div>
        ) : (<>
          {err && (
            <div className="p-4">
              <ErrorBox text={`预览加载失败：${err}（文件可能已移动或链接已失效）`} onRetry={() => setNonce((n) => n + 1)} />
            </div>
          )}

          {!err && loading && (
            <div className="flex items-center gap-2 px-4 py-8 text-[12px] text-ink4">
              <DelayedSpinner size={14} />正在载入 {displayTitle}…
            </div>
          )}

          {/* Markdown */}
          {!err && !loading && kind === "md" && text != null && (
            <div className="px-4 py-3.5">
              <Markdown text={text} onOpenFile={onOpenFile} onOpenUrl={onOpenUrl} jobBases={jobBases} />
            </div>
          )}

          {/* 纯文本 / JSON / 代码 */}
          {!err && !loading && kind === "text" && text != null && !tooBig && (
            <pre className="select-text cursor-text whitespace-pre-wrap break-all px-4 py-3.5 font-mono text-[12px] leading-5 text-ink2">
              {/\.json$/i.test(effectivePath) ? (() => { try { return JSON.stringify(JSON.parse(text), null, 2); } catch { return text; } })() : text}
            </pre>
          )}

          {!err && !loading && tooBig && (
            <div className="px-4 py-6 text-[12px] leading-6 text-ink3">
              文件较大（{(text!.length / 1048576).toFixed(1)} MB），未拉全文——<br />
              点右上角「下载」看完整内容。
            </div>
          )}

          {/* 本地 HTML（安全静态隔离预览 + 源码切换 + 多视口） */}
          {!err && !loading && kind === "html" && text != null && (
            htmlView === "source" ? (
              <div className="flex min-h-0 flex-1 flex-col bg-bg/35">
                <div className="flex shrink-0 items-center justify-between border-b border-line/80 bg-card/80 px-4 py-1.5 text-[11px] text-ink4">
                  <span>只读源码（{text.length.toLocaleString("en-US")} 字符）</span>
                  <CopyButton text={text} label="复制源码" />
                </div>
                <pre className="min-h-0 flex-1 select-text cursor-text overflow-auto whitespace-pre-wrap break-all px-4 py-3.5 font-mono text-[12px] leading-5 text-ink2">
                  {text}
                </pre>
              </div>
            ) : htmlBlobUrl ? (
              <div className="flex min-h-0 flex-1 flex-col">
                <DeviceStage viewport={viewport}>
                  <iframe
                    key={`${effectivePath}:${nonce}:${viewport}`}
                    src={htmlBlobUrl}
                    sandbox=""
                    referrerPolicy="no-referrer"
                    title={displayTitle}
                    className="h-full w-full border-0 bg-white"
                  />
                </DeviceStage>
                <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-t border-line bg-sidebar/70 px-3 py-1.5 text-[11px] text-ink4">
                  <span>
                    安全静态预览（脚本已禁用）· {htmlBase ? "本单静态素材已挂载" : "未匹配工单入口，仅展示内联资源"}
                  </span>
                  {jobId && onOpenJob && (
                    <button type="button" onClick={() => onOpenJob(jobId)}
                      className="font-medium text-accd hover:underline">
                      在工单页开动态帧预览 →
                    </button>
                  )}
                </div>
              </div>
            ) : null
          )}

          {/* PDF（站内 /media 转二进制 blob；跨站 direct-media URL） */}
          {!err && !loading && kind === "pdf" && (
            urlDesc?.kind === "direct-media" ? (
              urlDesc.mixedContentBlocked ? (
                <BlockedWebFallback desc={urlDesc} title={displayTitle} />
              ) : (
                <iframe key={`${urlDesc.url}:${nonce}`} src={urlDesc.url} referrerPolicy="no-referrer"
                  title={displayTitle} className="min-h-0 w-full flex-1 border-0 bg-white" />
              )
            ) : pdfBlobUrl ? (
              <iframe src={pdfBlobUrl} referrerPolicy="no-referrer"
                title={displayTitle} className="min-h-0 w-full flex-1 border-0 bg-white" />
            ) : null
          )}

          {/* 外部网页 / 已发布网页 URL 预览 */}
          {!err && !loading && isExternalWeb && urlDesc && (
            !urlDesc.embeddable || urlDesc.mixedContentBlocked ? (
              <BlockedWebFallback desc={urlDesc} title={displayTitle} />
            ) : (
              <div className="flex min-h-0 flex-1 flex-col">
                <DeviceStage viewport={viewport}>
                  {!frameLoaded && (
                    <div className="pointer-events-none absolute inset-x-0 top-0 z-10 flex items-center gap-2 border-b border-line bg-card/90 px-3 py-1.5 text-[11.5px] text-ink3 backdrop-blur-sm">
                      <DelayedSpinner size={12} />正在连接 {urlDesc.host}…
                    </div>
                  )}
                  <iframe
                    key={`${urlDesc.url}:${nonce}:${viewport}`}
                    src={urlDesc.url}
                    sandbox="allow-scripts allow-same-origin allow-forms allow-modals allow-downloads allow-popups allow-popups-to-escape-sandbox"
                    referrerPolicy="strict-origin-when-cross-origin"
                    allow="fullscreen; clipboard-write"
                    onLoad={() => setFrameLoaded(true)}
                    title={displayTitle}
                    className="h-full w-full border-0 bg-white"
                  />
                </DeviceStage>
                <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-t border-line bg-sidebar/70 px-3 py-1.5 text-[11px] text-ink4">
                  <span>跨站隔离预览 · 如遇白屏或目标站点禁止内嵌，请点右上角「新标签打开」</span>
                  <a href={urlDesc.url} target="_blank" rel="noreferrer" className="font-medium text-accd hover:underline">
                    新标签打开 ↗
                  </a>
                </div>
              </div>
            )
          )}

          {/* 图片（本地路径 / studio-media / 跨站 direct-media） */}
          {!err && !loading && kind === "image" && (
            <div className="flex min-h-full items-center justify-center bg-bg/60 p-4">
              <img
                src={urlDesc ? urlDesc.url : mediaUrl(effectivePath)}
                alt={displayTitle}
                className="max-h-full max-w-full rounded-xl object-contain shadow-card"
              />
            </div>
          )}

          {/* 视频 */}
          {!err && !loading && kind === "video" && (
            <div className="flex h-full overflow-hidden bg-black">
              <Video
                src={urlDesc ? urlDesc.url : mediaUrl(effectivePath)}
                controls
                className="h-full w-full object-contain"
              />
            </div>
          )}

          {/* 音频 */}
          {!err && !loading && kind === "audio" && (
            <div className="flex min-h-full flex-col items-center justify-center gap-4 p-6">
              <div className="flex h-16 w-16 items-center justify-center rounded-2xl bg-raise text-ink3">
                <Icon name="music" size={32} />
              </div>
              <div className="text-[13px] font-medium text-ink2">{displayTitle}</div>
              <audio src={urlDesc ? urlDesc.url : mediaUrl(effectivePath)} controls className="w-full max-w-[380px]" />
            </div>
          )}

          {!err && !loading && !kind && !isExternalWeb && (
            <div className="px-4 py-6 text-[12px] leading-6 text-ink3">
              这个格式浏览器不能直接预览——请点右上角「下载」或「新标签打开」。
            </div>
          )}
        </>)}
      </div>
    </div>
  );
}

function BlockedWebFallback({ desc, title }: { desc: ReturnType<typeof classifyUrl>; title: string }) {
  const isMixed = desc.mixedContentBlocked;
  return (
    <div className="flex flex-1 items-center justify-center bg-bg/50 p-6">
      <div className="w-full max-w-[440px] rounded-2xl border border-line bg-card p-6 text-center shadow-card">
        <div className="mx-auto mb-3.5 flex h-12 w-12 items-center justify-center rounded-2xl bg-accs text-accd">
          <Icon name={isMixed ? "alert" : desc.icon} size={22} />
        </div>
        <div className="truncate text-[15px] font-semibold tracking-[-0.015em] text-ink" title={title}>{title}</div>
        <p className="mt-2 text-[12.5px] leading-6 text-ink3">
          {isMixed
            ? "当前工作台运行在 HTTPS 下，浏览器禁止内嵌 HTTP 明文页面。点击下方按钮在新标签页打开，或复制链接访问。"
            : `${desc.badgeLabel} 站点限制在工作台内嵌显示（X-Frame-Options / 跨站策略），建议直接在新标签页打开查看。`}
        </p>
        <div className="mt-3 rounded-xl border border-line bg-bg/70 px-3 py-2 font-mono text-[11px] leading-5 text-ink3 select-text cursor-text break-all">
          {desc.url}
        </div>
        <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
          <a href={desc.url} target="_blank" rel="noreferrer"
            className="inline-flex h-9 items-center gap-1.5 rounded-[10px] bg-acc px-4 text-[13px] font-medium text-white transition hover:bg-accd active:scale-[0.97]">
            <Icon name="external" size={14} />
            <span>在新标签页打开</span>
          </a>
          <CopyButton text={desc.url} label="复制链接" className="!h-9 !rounded-[10px] !border !border-line2 !bg-card !px-3 !text-[12.5px] !text-ink2 hover:!bg-raise" />
        </div>
      </div>
    </div>
  );
}
