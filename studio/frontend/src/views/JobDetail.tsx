import { lazy, memo, Suspense, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { api, mediaUrl, posterUrl, fmtDur } from "@/lib/api";
import * as bus from "@/lib/assistantBus";
import { shotRef, jobRef } from "@/lib/assistantBus";
import { Button, CopyButton, Empty, ErrorBox, FadeImage, Icon, IconButton, Link, SegmentedTabs, Skeleton, Spinner, StatusBadge, Tag, Tabs, copyText, isNativeNav, isSelecting } from "@/components/ui";
import JobFeedback, { captureFeedbackFrame, drawFeedbackFrame, feedbackRange, FrameRegionOutline, rangeLabel, videoPictureBounds, type FeedbackRange, type FeedbackTarget, type FeedbackTrack, type FrameFeedbackTarget } from "@/components/JobFeedback";
import { useFeedbackDrag, type FeedbackRegion } from "@/lib/useFeedbackDrag";
import { elementRefOf, fetchFxLayers, FxSceneClient, type FxHit } from "@/lib/fxScene";
import FrameInspector from "@/components/FrameInspector";
import type { CompareControls } from "@/lib/videoCompare";

/* 返回工单列表：真锚点（Ctrl/Cmd+click、中键开新标签）；普通点击仍优先
   history.back()（保持旧交互），无历史才跳列表 */
function BackJobs({ navigate, sample }: { navigate: (v: string, p?: string) => void; sample?: boolean }) {
  const list = sample ? "samples" : "jobs";
  return (
    <Link to={[list]} title="返回上一级"
      onClick={(e) => {
        if (isNativeNav(e)) return;   // 新标签/新窗口交给浏览器
        e.preventDefault();
        if (history.length > 1) history.back(); else navigate(list);
      }}
      className="inline-flex h-7 select-none items-center justify-center gap-1 rounded-lg bg-raise px-2 text-[12.5px] font-medium text-ink2 transition hover:bg-press hover:text-ink active:scale-[0.96]">
      <Icon name="back" size={14} />
    </Link>
  );
}
const Markdown = lazy(() => import("@/components/Markdown"));
import { useSubPermission } from "@/lib/memberScope";

/* 普通成员看样本页只读：不采纳、不改画布、不改文件、不删工单；服务端同样拒绝这些写接口 */
const MEMBER_READONLY_REASON = "样本对普通账号只读：画布、文件、采纳都不开放；要改就让助手在你自己的对话里做";
import RefThumbs, { mediaRefsOf } from "@/components/RefThumbs";
/* 画布文件编辑器（Monaco，~5MB chunk 懒加载：只打开「画布」tab 才拉） */
const CanvasEditor = lazy(() => import("@/components/CanvasEditor"));
const HtmlTimelinePreview = lazy(() => import("@/components/HtmlTimelinePreview"));
const VideoCompare = lazy(() => import("@/components/VideoCompare"));
import { classifyGenError, classifyBlocked } from "@/lib/genError";
import { usePageTitle } from "@/components/PageTitle";
import { jobDirBases } from "@/lib/filelink";
import Video from "@/components/Video";
import SessionMedia from "@/components/SessionMedia";
import { FxThumbBox, FxMasonry, RATIO_MIN, RATIO_MAX } from "@/components/FxPreview";
import { jobPreview } from "@/lib/jobPreview";
import { ResizeHandle, usePanelSize } from "@/components/ResizeHandle";
import { isDesktopLayout } from "@/lib/layout";
import { ctxRefText, sampleIdOf } from "@/lib/sample";
import { fetchJobDetail, fetchJobPreview, heroMediaStyle, invalidateWarmJobDetail, peekWarmJobDetail } from "@/lib/viewTransition";

/* 样本页 = 工单页（工单名 sample-<id>）：展示和渲染的都是 git 跟踪的样本源码。
   不提供删除/核验；面板的会话上下文（新会话预填 @样本、会话归属）由路由统一设置，见 App。 */
function sampleContextOf(job: string) {
  return { sampleId: sampleIdOf(job) };
}

function SampleHeaderBar({ code, loading = false }: { code?: string; loading?: boolean }) {
  return (
    <div className="border-b border-line bg-card px-3 py-1.5 lg:px-5">
      <div className="flex items-center gap-1 truncate font-mono text-[11px] text-ink4" title={code}>
        样本源码 {loading ? <Skeleton className="h-3 w-48" /> : code || "—"}
      </div>
    </div>
  );
}

/* 删除工单：后端不物理删，整目录 mv 到 production/jobs/.Trash，
   手动挪回即恢复。成品页与进行中页头共用 */
function useDeleteJob(job: string, navigate: (v: string, p?: string) => void) {
  const [deleting, setDeleting] = useState(false);
  const del = useCallback(async () => {
    if (deleting) return;
    if (!(await bus.askConfirm({
      title: `删除工单 ${job}？`,
      desc: "工单目录将移入 production/jobs/.Trash，需要时可手动恢复。",
      confirmText: "移入回收站",
      danger: true,
    }))) return;
    setDeleting(true);
    try {
      await api(`/api/jobs/${job}`, { method: "DELETE" });
      invalidateWarmJobDetail(job);
      bus.toast(`工单 ${job} 已移入 .Trash`);
      navigate("jobs");
    } catch (e) {
      bus.toast(`删除失败：${String(e)}`);
      setDeleting(false);
    }
  }, [job, deleting, navigate]);
  return { deleting, del };
}

interface Shot { id: string; text: string; clip?: string; duration_s?: number; ar?: string | null; kind?: string }
/* 镜头 kind 标签：broll 叙事镜=B-roll；empty 旁白镜（动画科普段，TTS 台词不在
   Shot.cuts，后端 _manifest_shots_plus_empty 补进分镜）=动画；其余=A-roll */
const shotKindTag = (k?: string) => (k === "broll" ? "B-roll" : k === "empty" ? "动画" : "A-roll");
/* 采用卡下单体快照里的生成后端（模型 + per-request LoRA）：核对出片实际跑的是哪个版本 */
const shortLora = (p: string) => {
  const base = String(p).split(/[\\/]/).filter(Boolean).pop() || String(p);
  return base.replace(/\.(safetensors|ckpt|pt|pth|bin)$/i, "");
};
function takeModelLine(t: any, withScale = false): string {
  if (!t) return "";
  const parts: string[] = [];
  if (t.model) parts.push(String(t.model));
  const loras: string[] = t.lora || [];
  if (loras.length) {
    let s = `LoRA ${loras.map(shortLora).join(" + ")}`;
    const scale = Number(t.lora_scale);
    if (withScale && t.lora_scale != null && scale !== 1) s += ` ×${scale}`;
    parts.push(s);
  } else if (t.lora_state === "disabled") {
    parts.push("未使用 LoRA");
  }
  return parts.join(" · ");
}

/* 页头汇总：模型 + LoRA 状态。没用 LoRA 也要明说，否则看起来像字段漏显示 */
function genSummaryLine(gens: any[]): string {
  const models = new Set<string>();
  const loras = new Set<string>();
  let noLora = 0;
  for (const g of gens) {
    if (!g?.model) continue;
    models.add(String(g.model));
    const ls: string[] = g.lora || [];
    if (ls.length) for (const l of ls) loras.add(shortLora(l));
    else if (g.lora_state === "disabled") noLora += 1;
  }
  const loraPart = loras.size
    ? `LoRA ${[...loras].join("、")}${noLora ? "、部分未使用" : ""}`
    : noLora ? "未使用 LoRA" : "";
  return [models.size ? `生成模型 ${[...models].join("、")}` : "", loraPart]
    .filter(Boolean).join(" · ");
}

/* 生成信息（画布直出的提示词+参考图）的取用状态：none=工单没画布文件，failed=请求失败 */
type GenState = "loading" | "ok" | "none" | "failed";
/* B-roll 插片（后端 bshots：manifest shots 只收口播段，B 段单独补） */
interface BShot {
  id: string; kind: string; action?: string; clip?: string | null; slot?: string | null;
  duration_s?: number | null; overlay?: { start: number; end: number } | null; ar?: string | null;
}

const mmss = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
const mmssTenths = (s: number) => {
  const safe = Math.max(0, Number.isFinite(s) ? s : 0);
  const m = Math.floor(safe / 60);
  const sec = Math.floor(safe % 60);
  const d = Math.floor((safe - Math.floor(safe)) * 10);
  return `${m}:${String(sec).padStart(2, "0")}.${d}`;
};


const shotLandscape = (ar: string | null | undefined, fallback: boolean) => {
  if (!ar) return fallback;
  const [w, h] = ar.split(":").map(Number);
  return !!(w && h && w > h);
};
// 试听互斥：播放任一 audio 时暂停其它 audio（不含主视频 <video>）
function pauseOthers(e: React.SyntheticEvent<HTMLAudioElement>) {
  const el = e.currentTarget;
  document.querySelectorAll("audio").forEach((a) => { if (a !== el) (a as HTMLAudioElement).pause(); });
}

/* 页面实测宽度（Ref 挂在页根）：桌面端侧栏 172px + 助手面板 392px 常驻，main 常远窄于
   视口——预览/分栏按容器实测宽度分档，不依赖视口 lg:/xl: 断点；<660px 才上下堆叠。 */
function usePageLayout(el: HTMLElement | null): { narrow: boolean; desktop: boolean; tier: "md" | "lg" | "xl" } {
  const calc = (w: number) => ({
    narrow: !isDesktopLayout() || (w > 0 && w < 660),
    desktop: isDesktopLayout(),
    tier: (w >= 1180 ? "xl" : w >= 920 ? "lg" : "md") as "md" | "lg" | "xl",
  });
  const [layout, setLayout] = useState(() => calc(typeof window === "undefined" ? 960 : window.innerWidth - 564));
  useLayoutEffect(() => {
    if (!el) return;
    const read = () => {
      if (el.clientWidth > 0) {
        const next = calc(el.clientWidth);
        setLayout((prev) => prev.narrow === next.narrow && prev.desktop === next.desktop && prev.tier === next.tier ? prev : next);
      }
    };
    read();
    const ro = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(read);
    ro?.observe(el);
    window.addEventListener("resize", read);
    return () => { ro?.disconnect(); window.removeEventListener("resize", read); };
  }, [el]);
  return layout;
}

const TIMELINE_BODY_HEIGHT = 230;
const TIMELINE_COLLAPSED_HEIGHT = 41;
const TIMELINE_TRACKS = {
  fx: { label: "特效", sub: "花字 / 贴纸", icon: "sparkle", barCls: "bg-violet", rowH: 30 },
  b: { label: "B-roll", sub: "叠窗插片", icon: "layers", barCls: "bg-warn", rowH: 32 },
  a: { label: "主序列", sub: "口播主轨", icon: "clapperboard", barCls: "bg-acc", rowH: 48 },
  sub: { label: "字幕", sub: "口播词条", icon: "doc", barCls: "bg-ink4", rowH: 28 },
  sfx: { label: "音效", sub: "SFX 触发", icon: "zap", barCls: "bg-warn", rowH: 28 },
  bgm: { label: "BGM", sub: "背景音乐", icon: "music", barCls: "bg-ok", rowH: 34 },
};

export default function JobDetail({ job, navigate }: { job: string; navigate: (v: string, p?: string) => void }) {
  const memberReadOnly = !useSubPermission("jobs", true);
  const [d, setD] = useState<any>(() => peekWarmJobDetail(job)?.d ?? null);
  // preview_only 是详情尚未补齐，不是历史输出，也不是完整的 pending 工单。
  const isPreviewDetail = d?.preview_only === true;
  const loadingDetail = !d || isPreviewDetail;
  const [gen, setGen] = useState<any>(null);              // 生成信息（提示词+参考图，画布文件直出）
  /* 生成信息的取用状态：浮卡「参考图」为空时要能说清是没取到还是画布没写 */
  const [genState, setGenState] = useState<GenState>("loading");
  const [err, setErr] = useState("");
  const sample = sampleContextOf(job);
  const sampleCode = sample.sampleId && d?.data_file ? String(d.data_file).slice(Math.max(0, String(d.data_file).indexOf("samples/"))) : "";


  const viewKey = `studio.jobview.${job}`;
  const viewInit = useMemo(() => {
    try { return JSON.parse(sessionStorage.getItem(viewKey) || "null"); } catch { return null; }
  }, [viewKey]);
  const [ver, setVer] = useState<string>(viewInit?.ver || "");           // 当前播放版本 key
  const [rtab, setRtab] = useState<"shots" | "images" | "script" | "canvas" | "assets" | "versions" | "design">(viewInit?.rtab || "shots"); // 右列：分镜（含抽卡）/图片/口播稿/画布(全屏浮层)/资产/版本/设计稿
  /* 画布全屏浮层打开时 Esc 返回工单页（Monaco 内部弹层——查找/补全/命令面板——开着时
     Esc 先归它，不关全屏） */
  useEffect(() => {
    if (rtab !== "canvas") return;
    const h = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (document.querySelector(".monaco-editor .find-widget:not(.hidden), .monaco-editor .suggest-widget, .monaco-editor .quick-input-widget, .monaco-editor .context-view")) return;
      setRtab("shots");
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [rtab]);
  const [expandedShot, setExpandedShot] = useState<string | null>(null); // 右列展开的镜头（提示词+候选卡）
  const [compareOpen, setCompareOpen] = useState(false);
  const [openingCanvas, setOpeningCanvas] = useState(false);
  const openInNodeCanvas = useCallback(async () => {
    if (openingCanvas) return;
    setOpeningCanvas(true);
    let createdCid = "";
    try {
      const proj = await api<{ id: string; rev: number }>("/api/canvas", {
        method: "POST",
        body: JSON.stringify({ name: (d?.title || job || "画布").slice(0, 48) }),
      });
      createdCid = proj.id;
      await api(`/api/canvas/${encodeURIComponent(proj.id)}/expand-job`, {
        method: "POST",
        body: JSON.stringify({ ref: job, base_rev: proj.rev || 1 }),
      });
      navigate("canvas", proj.id);
    } catch (e) {
      if (createdCid) {
        await api(`/api/canvas/${encodeURIComponent(createdCid)}`, { method: "DELETE" }).catch(
          () => {},
        );
      }
      bus.toast(e instanceof Error ? `在画布中展开失败：${e.message}` : "在画布中展开失败");
    } finally {
      setOpeningCanvas(false);
    }
  }, [openingCanvas, d?.title, job, navigate]);
  const [tlOpen, setTlOpen] = useState(viewInit?.tlOpen ?? isDesktopLayout());                          // 底部时间轴面板开合（VSCode 式折叠）
  useEffect(() => {
    try { sessionStorage.setItem(viewKey, JSON.stringify({ ver, rtab, tlOpen })); } catch { /* 忽略 */ }
  }, [ver, rtab, tlOpen, viewKey]);
  const videoRef = useRef<HTMLVideoElement>(null);
  const [mainVideo, setMainVideo] = useState<HTMLVideoElement | null>(null);
  const bindMainVideo = useCallback((video: HTMLVideoElement | null) => {
    videoRef.current = video; setMainVideo(video);
  }, []);
  const compareControls = useRef<CompareControls | null>(null);
  const videoStageRef = useRef<HTMLDivElement>(null);
  const [previewMode, setPreviewMode] = useState<"movie" | "html">("movie");
  const [pageEl, setPageEl] = useState<HTMLDivElement | null>(null);
  const [workingRowEl, setWorkingRowEl] = useState<HTMLDivElement | null>(null);
  /* 页根实测宽度：宽屏左右分栏（含助手打开的 716px 桌面），仅 <660px 窄屏上下堆叠 */
  const { narrow, desktop, tier: layoutTier } = usePageLayout(pageEl);
  const [previewWidth, setPreviewWidth] = usePanelSize("studio.layout.preview.width", null);
  const [timelineHeight, setTimelineHeight] = usePanelSize("studio.layout.timeline.height", null);
  const [tlBodyMounted, setTlBodyMounted] = useState(!!tlOpen);
  useEffect(() => { if (tlOpen) setTlBodyMounted(true); }, [tlOpen]);
  const readPanelBounds = useCallback(() => {
    if (!pageEl || !workingRowEl || workingRowEl.clientWidth === 0) return null;
    const chromeHeight = Math.max(0, workingRowEl.getBoundingClientRect().top - pageEl.getBoundingClientRect().top);
    return {
      previewMax: Math.max(200, workingRowEl.clientWidth - 280),
      timelineMax: Math.max(TIMELINE_COLLAPSED_HEIGHT, pageEl.clientHeight - chromeHeight - 240),
    };
  }, [pageEl, workingRowEl]);
  const [panelBounds, setPanelBounds] = useState<ReturnType<typeof readPanelBounds>>(null);
  useLayoutEffect(() => {
    const read = () => {
      const next = readPanelBounds();
      setPanelBounds((prev) => prev?.previewMax === next?.previewMax && prev?.timelineMax === next?.timelineMax ? prev : next);
    };
    read();
    const ro = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(read);
    if (pageEl) ro?.observe(pageEl);
    if (workingRowEl) ro?.observe(workingRowEl);
    window.addEventListener("resize", read);
    return () => { ro?.disconnect(); window.removeEventListener("resize", read); };
  }, [pageEl, workingRowEl, readPanelBounds]);
  const canResizeTimeline = desktop && !narrow;
  // 只约束显示值；窗口缩小不覆盖用户保存的展开尺寸。
  const displayedPreviewWidth = !narrow && previewWidth !== null && panelBounds
    ? Math.min(panelBounds.previewMax, Math.max(200, previewWidth)) : null;
  const defaultTimelineHeight = TIMELINE_COLLAPSED_HEIGHT + TIMELINE_BODY_HEIGHT;
  const displayedTimelineHeight = canResizeTimeline
    ? tlOpen
      ? Math.min(panelBounds?.timelineMax ?? Infinity, Math.max(120, timelineHeight ?? defaultTimelineHeight))
      : TIMELINE_COLLAPSED_HEIGHT
    : null;
  const resizeTimeline = (size: number) => {
    if (!canResizeTimeline) return;
    if (size <= 72) { setTlOpen(false); return; }
    setTlOpen(true);
    setTimelineHeight(Math.min(readPanelBounds()?.timelineMax ?? size, Math.max(120, size)));
  };
  const [cur, setCur] = useState(0);
  const [isPlaying, setIsPlaying] = useState(false);
  const [tlZoom, setTlZoom] = useState<number>(1);          /* 导轨当前倍率（连续值，由导轨本体回报） */
  const [tlZoomReq, setTlZoomReq] = useState({ z: 1, n: 0 });/* 预设档位/适应全片指令（n 递增强制生效） */
  const [tlSnap, setTlSnap] = useState(true);                /* 吸附开关（N 键切换） */
  const requestTlZoom = useCallback((z: number) => setTlZoomReq((r) => ({ z, n: r.n + 1 })), []);
  const [tlHideEmpty, setTlHideEmpty] = useState(false);
  /* 时间段反馈用的标注截图：展开时才拍，且不随反馈发出 */
  const [feedback, setFeedback] = useState<{ version: string; target: FeedbackTarget; shot?: FrameFeedbackTarget | null } | null>(null);
  /* 元素拾取：按这一版渲染时的场景页量出画面元素，点中花字/字幕/贴片直接针对它反馈 */
  const [inspect, setInspect] = useState(false);
  const [inspectLoading, setInspectLoading] = useState(false);
  const [inspectNote, setInspectNote] = useState("");
  const [fxScene, setFxScene] = useState<FxSceneClient | null>(null);
  const [inspectRect, setInspectRect] = useState<{ left: number; top: number; width: number; height: number } | null>(null);
  const inspectSeq = useRef(0);
  const [shotAt, setShotAt] = useState<number>(-1);     // 当前播放到的口播镜 index
  const [activeId, setActiveId] = useState<string | null>(null); // 播放头所在的在轴镜头 id（帧级，含 B-roll 叙事镜）

  const preview = jobPreview(d?.versions_norm || [], d?.latest_version?.key || "", ver);
  const activeKey = preview.version?.key || "";
  const previewOnly = preview.historical;
  // 已发布分镜卡只用详情；图片规格和镜头弹层才需要当前画布的生成信息。
  const needsGen = !!d && !isPreviewDetail && (d.pending || (!previewOnly && (rtab === "images" || (rtab === "shots" && !!expandedShot))));
  const [genRevision, setGenRevision] = useState(0);
  const genLoading = useRef(false);
  const genLoadedRevision = useRef(-1);
  const loadSeq = useRef(0);
  const previewSeq = useRef(0);
  const mounted = useRef(false);
  const detailLoading = useRef(false);
  const detailRefreshQueued = useRef(false);
  const reload = useCallback((refresh = true): void => {
    if (refresh) {
      invalidateWarmJobDetail(job);
      previewSeq.current++;
      setGenRevision((v) => v + 1);
    }
    if (detailLoading.current) {
      // 轮询跳过重叠读取；写后刷新合并为一次尾随读取，旧结果不得回写。
      if (refresh) {
        loadSeq.current++;
        detailRefreshQueued.current = true;
      }
      return;
    }
    detailLoading.current = true;
    void (async () => {
      do {
        detailRefreshQueued.current = false;
        const seq = ++loadSeq.current;
        setErr("");
        try {
          const value = await fetchJobDetail(job);
          if (mounted.current && seq === loadSeq.current) {
            setD((prev: any) => mounted.current && seq === loadSeq.current ? value : prev);
            if (!refresh && !genLoading.current) setGenRevision((v) => v + 1);
          }
        } catch (e) {
          if (mounted.current && seq === loadSeq.current) setErr(`工单 ${job} 加载失败：${String(e)}`);
        }
      } while (mounted.current && detailRefreshQueued.current);
    })().finally(() => { detailLoading.current = false; });
  }, [job]);
  useEffect(() => {
    mounted.current = true;
    let disposed = false;
    const seq = previewSeq.current;
    // warm full 直接显示并复核；其余首挂先发快请求，full 独立启动，绝不等 preview。
    if (!d || d.preview_only) {
      void fetchJobPreview(job).then((value) => {
        if (disposed || !mounted.current || seq !== previewSeq.current) return;
        // full 先到时不降级；写后/卸载后的 preview 也不能复活页面数据。
        setD((prev: any) => disposed || seq !== previewSeq.current || (prev && !prev.preview_only) ? prev : value);
      }).catch(() => { /* 快请求失败不覆盖 full 错误，也不阻断 full 兜底。 */ });
    }
    reload(false);
    return () => { disposed = true; mounted.current = false; detailRefreshQueued.current = false; };
    // d 只用于首挂决策；升级/轮询不再次请求 preview（路由按 job key 重挂）。
  }, [job, reload]);
  useEffect(() => {
    if (!needsGen || genLoadedRevision.current === genRevision) return;
    const controller = new AbortController();
    genLoading.current = true;
    setGenState((s) => (s === "ok" ? s : "loading"));
    api(`/api/jobs/${encodeURIComponent(job)}/geninfo`, { signal: controller.signal }).then((value) => {
      if (controller.signal.aborted) return;
      genLoadedRevision.current = genRevision;
      setGen(value);
      setGenState("ok");
    }).catch((e) => {
      if (controller.signal.aborted) return;
      // API 的 Error.message 带 HTTP 状态前缀；404 为无画布，其余失败保留已有数据。
      const message = e instanceof Error ? e.message : String(e);
      if (/^404\b/.test(message)) {
        genLoadedRevision.current = genRevision;
        setGen(null);
        setGenState("none");
      } else {
        setGenState((s) => (s === "ok" ? s : "failed"));
      }
    }).finally(() => {
      if (!controller.signal.aborted) genLoading.current = false;
    });
    return () => { controller.abort(); genLoading.current = false; };
  }, [job, needsGen, genRevision]);
  /* 标签页标题：工单的视频名（未发布前用设计稿标题，都没有则退回工单号） */
  usePageTitle(d?.title || job);

  /* pending 发布后切成品页；重抽完成后停轮询。两种状态共用一个不重叠的读取。 */
  useEffect(() => {
    if (isPreviewDetail || (!d?.pending && !d?.redraw)) return;
    const t = setInterval(() => reload(false), 3000);
    return () => clearInterval(t);
  }, [isPreviewDetail, d?.pending, d?.redraw, reload]);

  /* 任务表不在这页轮询：本页的刷新口是 pending / redraw 共用的 3s 轮询（状态本就派生自任务表，
     且产物先落盘、任务状态后翻转）+ 助手面板 submit_job 收口事件。
     /api/tasks 只在「切换会话」下拉打开时查一次（ChatView），用于标任务在跑的会话。 */

  /* 重抽中镜数（页头提示）：生成中的逻辑镜个数（queued 已并入 running） */
  const redrawActive = useMemo(() => {
    const m = d?.redraw?.shots || {};
    return Object.values(m).filter((s: any) => s === "running" || s === "blocked").length;
  }, [d?.redraw]);


  const refreshSeq = bus.useJobRefresh(job);
  const seenRefreshSeq = useRef(refreshSeq);
  useEffect(() => {
    if (seenRefreshSeq.current === refreshSeq) return;
    seenRefreshSeq.current = refreshSeq;
    reload();
  }, [refreshSeq, reload]);

  const shots: Shot[] = useMemo(() => d?.shots || [], [d]);
  const bshots: BShot[] = useMemo(() => d?.bshots || [], [d]);
  /* 画幅（横屏适配）：manifest.size 宽>高 = 横屏主片（兼作无逐镜 ar 记录的回退口径）。
     竖屏是存量口径（9:16 盒子/列数）；横屏主片 16:9 卡，逐镜真实画幅优先（见 shotLandscape） */
  const landscape = (d?.size?.width || 0) > (d?.size?.height || 0);
  /* 抽卡 vault：slot 名（S01/B1…）→ 候选卡列表（含提示词）；分镜页按镜头号直查 */
  const takesBySlot = useMemo(() => {
    const m: Record<string, any> = {};
    for (const s of d?.takes || []) m[s.slot] = s;
    return m;
  }, [d?.takes]);
  /* 出片实际用的生成后端：各镜「采用卡」下单快照里的模型与 LoRA（页头灰色小字） */
  const takeGenSummary = useMemo(() => {
    const picks: any[] = [];
    for (const s of d?.takes || []) {
      if (s.kind === "image") continue;
      const t = (s.takes || []).find((x: any) => x.active);
      if (t) picks.push(t);
    }
    return genSummaryLine(picks);
  }, [d?.takes]);
  /* 展开某镜头的抽卡详情（提示词+候选卡）：分镜页点击 / 时间轴点 A/B/特效 块共用 */
  const expandShot = useCallback((id: string | null) => {
    setExpandedShot(id);
    if (id) setRtab("shots");
  }, []);
  const htmlMode = previewMode === "html" && !!d?.html_source && !previewOnly;
  const canvasOpen = !isPreviewDetail && !previewOnly && rtab === "canvas";
  const [previewRevealed, setPreviewRevealed] = useState(rtab !== "canvas");
  useEffect(() => { if (!canvasOpen) setPreviewRevealed(true); }, [canvasOpen]);
  useEffect(() => { setPreviewMode("movie"); }, [job, activeKey]);
  /* 渲染时间轴（帧级精确，每版本一份）：数据源 .vk/<JOB>/runs/<run>/timeline.json（vk render 落盘） */
  const selectedTimeline = d?.timelines?.[activeKey];
  const tl: any | null = !isPreviewDetail && !previewOnly && selectedTimeline
    && (!preview.version?.run || selectedTimeline.run === preview.version.run) ? selectedTimeline : null;
  // 轻量响应即使无 run 也不能进入存量「时长近似」；空分镜不能用于定位。
  const canLocate = !isPreviewDetail && !previewOnly && (!!tl || (!preview.version?.run && shots.length > 0));
  const fps = Number(tl?.fps) || 0;
  useEffect(() => {
    setFeedback(null);
  }, [activeKey, htmlMode, canvasOpen]);
  /* 截图要“先解码再画”：视频没播过时直接 drawImage 只能得到黑帧，所以弹窗开着
     一直等，等不到就说明这版成片截不了图（不是用户操作没生效）。
     帧反馈存在 target，时间段反馈的标注截图存在 shot，两条走同一套等待链路 */
  useEffect(() => {
    const video = videoRef.current;
    if (!video || !feedback || feedback.version !== activeKey) return;
    const frameTarget = feedback.target.kind === "frame" ? feedback.target : null;
    const pending = frameTarget?.waiting
      ? { slot: "target" as const, target: frameTarget }
      : feedback.shot?.waiting ? { slot: "shot" as const, target: feedback.shot } : null;
    if (!pending) return;
    const { slot, target } = pending;
    let done = false;
    const finish = (next: FrameFeedbackTarget) => {
      if (done) return;
      done = true;
      setFeedback((current) => {
        if (!current) return current;
        if (slot === "target") return { ...current, target: next };
        if (current.shot !== target) return current;
        return { ...current, shot: next };
      });
    };
    const draw = () => finish(drawFeedbackFrame(video, target));
    const unavailable = () => finish({
      ...target, waiting: false, frame: null, error: "当前画面暂时截取不到。仍可填写时间与区域反馈。",
    });
    video.addEventListener("seeked", draw);
    video.addEventListener("error", unavailable);
    const timeout = window.setTimeout(unavailable, 2500);
    // 原地往外捅 0.1ms：落在同一帧上，只为让浏览器解码出这一帧并触发 seeked。
    const duration = Number.isFinite(video.duration) ? video.duration : 0;
    let seekTo = target.time + 0.0001;
    if (duration > 0 && seekTo > duration) seekTo = Math.max(0, duration - 0.05);
    if (Math.abs(seekTo - video.currentTime) < 1e-6) seekTo = Math.max(0, seekTo - 0.0002);
    try {
      video.currentTime = seekTo;
    } catch {
      unavailable();
    }
    return () => {
      window.clearTimeout(timeout);
      video.removeEventListener("seeked", draw);
      video.removeEventListener("error", unavailable);
    };
  }, [activeKey, feedback]);


  const brollTl = useMemo(() => {
    const m: Record<string, { start: number; end: number }> = {};
    if (tl) for (const s of tl.shots || [])
      if (s.kind === "broll" && s.on_timeline) m[s.id] = { start: s.start, end: s.end };
    return m;
  }, [tl]);
  /* 镜头起点时间：有渲染时间轴用帧级 start（与 manifest 同源，值一致）；否则按 duration_s 累计 */
  const shotStarts = useMemo(() => {
    if (isPreviewDetail) return [];
    if (tl) {
      const m: Record<string, number> = {};
      for (const s of tl.shots || []) if (s.on_timeline) m[s.id] = s.start;
      if (shots.length && shots.every((s) => m[s.id] != null)) {
        return shots.map((s) => m[s.id]);
      }
    }
    const starts: number[] = [];
    let t = 0;
    for (const s of shots) { starts.push(t); t += s.duration_s || 0; }
    return starts;
  }, [isPreviewDetail, tl, shots]);
  const versionSeconds = Number((preview.version as any)?.seconds) || 0;
  const total = useMemo(
    () => (tl && tl.total ? tl.total
      : shotStarts.length ? shotStarts[shotStarts.length - 1] + (shots[shots.length - 1].duration_s || 0) : versionSeconds),
    [tl, shotStarts, shots, versionSeconds]);


  /* 点选时量的是播放头这一帧的图形层（点选模式会先暂停） */
  const inspectFrame = Math.max(0, Math.floor(cur * (fxScene?.fps || fps || 24) + 1e-4));

  const masterUrl = useMemo(() => {
    return preview.version?.master ? mediaUrl(preview.version.master) : "";
  }, [preview.version]);
  const masterPosterUrl = useMemo(() => {
    return preview.version?.master ? posterUrl(preview.version.master, 640) : "";
  }, [preview.version]);
  const leftColWidthCls = narrow
    ? "w-full border-b border-line"
    : landscape
      ? layoutTier === "xl" ? "w-[450px] border-r border-line"
        : layoutTier === "lg" ? "w-[380px] border-r border-line"
        : "w-[288px] border-r border-line"
      : layoutTier === "xl" ? "w-[360px] border-r border-line"
        : layoutTier === "lg" ? "w-[300px] border-r border-line"
        : "w-[248px] border-r border-line";


  useEffect(() => { setCur(0); setShotAt(-1); setActiveId(null); setExpandedShot(null); setIsPlaying(false); }, [activeKey]);

  const seekTo = useCallback((t: number, play = true) => {
    if (!canLocate) return;
    if (compareOpen && compareControls.current) { compareControls.current.seek(t, play); return; }
    const el = videoRef.current;
    if (!el) return;
    el.currentTime = t;
    setCur(t);
    if (play) el.play().catch(() => {});
  }, [canLocate, compareOpen]);

  const togglePlay = useCallback(() => {
    if (compareOpen && compareControls.current) { compareControls.current.toggle(); return; }
    const el = videoRef.current;
    if (!el) return;
    if (el.paused) el.play().catch(() => {});
    else el.pause();
  }, [compareOpen]);

  const stepShot = useCallback((dir: -1 | 1) => {
    if (!canLocate) return;
    const pts = tl
      ? (tl.shots || []).filter((s: any) => s.on_timeline).map((s: any) => Number(s.start) || 0)
      : shotStarts;
    const cuts = Array.from(new Set([0, ...pts])).sort((a, b) => a - b);
    if (!cuts.length) return;
    const now = videoRef.current?.currentTime ?? cur;
    if (dir < 0) {
      let target = 0;
      for (const c of cuts) if (c < now - 0.35) target = c;
      seekTo(target, false);
    } else {
      const next = cuts.find((c) => c > now + 0.15);
      seekTo(next != null ? next : cuts[cuts.length - 1], false);
    }
  }, [canLocate, tl, shotStarts, cur, seekTo]);

  const hasEmptyOptionalTrack = ((tl ? tl.broll : bshots)?.length || 0) === 0
    || ((tl ? tl.sfx : d?.sfx_events)?.length || 0) === 0
    || ((tl ? tl.bgm : d?.bgm)?.length || 0) === 0;

  const deleteJob = useDeleteJob(job, navigate);


  const overlayForB = useCallback((b: BShot): { start: number; end: number } | null => {
    if (tl) {
      const e = (tl.broll || []).find((x: any) => x.shot === b.id || (!x.shot && x.id === b.id));
      return e ? { start: e.start, end: e.end } : null;
    }
    const f = (d?.fx || []).find((x: any) => x.kind === "broll" && (x.shot === b.id || (!x.shot && x.id === b.id)));
    return f ? { start: f.start, end: f.end } : (b.overlay || null);
  }, [tl, d]);
  const needsTimelineItems = canLocate && !d?.pending && (tlOpen || tlBodyMounted || !!feedback);
  const items = useMemo(() => needsTimelineItems ? timelineItems({
    tl, shots, bshots, fx: d?.fx || [], sfxEvents: d?.sfx_events || [], bgm: d?.bgm || [], total, job, overlayForB,
  }) : null, [needsTimelineItems, tl, shots, bshots, d, total, job, overlayForB]);

  function openFrameFeedback(region?: FeedbackRegion) {
    if (compareOpen) compareControls.current?.pause();
    const video = videoRef.current;
    if (!video) return;
    setFeedback({ version: activeKey, target: captureFeedbackFrame(video, region) });
  }
  function openRangeFeedback(range: FeedbackRange) {
    if (compareOpen) compareControls.current?.pause();
    videoRef.current?.pause();
    setFeedback({ version: activeKey, target: { kind: "range", range }, shot: null });
  }
  const closeInspect = useCallback(() => {
    setInspect(false);
    setInspectLoading(false);
    setInspectRect(null);
    setFxScene((client) => { client?.dispose(); return null; });
  }, []);

  /* 进入点选：先要这一版的场景（只在这一版有渲染记录时可用），再挂一张透明图形层 */
  async function openInspect() {
    const video = videoRef.current;
    if (!video) return;
    if (inspect) { closeInspect(); return; }
    video.pause();
    setCur(video.currentTime);
    const version = (preview.version || {}) as any;
    const seq = ++inspectSeq.current;
    setInspectLoading(true);
    setInspectNote("");
    try {
      const meta = await fetchFxLayers(job, version.run || "");
      if (seq !== inspectSeq.current) return;
      if (!meta.ok) { setInspectNote(meta.reason || "这一版解析不了画面元素，改用拖动框选"); return; }
      // 这一版成片用的特效组件和现在能重建的不一致（或某层没同步到本机）：框只能当参考
      const warnings = meta.warnings || [];
      setInspectNote(warnings.join("；"));
      if (version.frames && meta.total_frames && Number(version.frames) !== meta.total_frames) {
        setInspectNote("这一版成片和渲染记录对不上（帧数不同），元素位置无法保证");
        return;
      }
      const client = new FxSceneClient(meta);
      setFxScene(client);
      setInspect(true);
      // 先量当前这一帧：服务端要拉起浏览器并等场景页就绪，提前热身，第一次悬停就不用等
      client.boxesAt(Math.round(video.currentTime * client.fps)).catch(() => {});
    } catch {
      if (seq === inspectSeq.current) setInspectNote("点选没启动起来，改用拖动框选");
    } finally {
      if (seq === inspectSeq.current) setInspectLoading(false);
    }
  }

  /* 点中元素 → 直接带着元素开反馈弹窗；只画了框（没点中）→ 走原来的框选反馈 */
  function pickElement(hit: FxHit | null, region: FeedbackRegion | null) {
    const video = videoRef.current;
    if (!video) return;
    video.pause();
    if (!hit) { if (region) openFrameFeedback(region); return; }
    const element = elementRefOf(hit, fxScene?.width || 0, fxScene?.height || 0, fxScene?.fps || fps || 24,
      fxScene?.meta.aligned === false);
    setFeedback({ version: activeKey, target: { ...captureFeedbackFrame(video, element.region), element } });
  }

  /* 时间段弹窗里展开「截图标注」时才拍一张：播放头在区间内就用播放头，否则用区间开头 */
  function grabRangeShot() {
    const video = videoRef.current;
    if (!video) return;
    setFeedback((current) => {
      if (!current || current.target.kind !== "range") return current;
      const { start, end } = current.target.range;
      const duration = Number.isFinite(video.duration) && video.duration > 0 ? video.duration : total;
      const at = cur >= start && cur < end ? cur : start;
      const time = Math.min(Math.max(at, 0), Math.max(0, (duration || total) - 0.001));
      return { ...current, shot: captureFeedbackFrame(video, undefined, time) };
    });
  }

  const frameDrag = useFeedbackDrag({
    getBounds: (event) => {
      const video = videoRef.current;
      if (!masterUrl || !video || event.target !== video || document.fullscreenElement === video) return null;
      const player = video.getBoundingClientRect();
      // 原生播放器控件的指针事件也可能以 video 为目标。
      if (video.controls && event.clientY >= player.bottom - 44) return null;
      const bounds = videoPictureBounds(video, player);
      return event.clientX >= bounds.left && event.clientX <= bounds.left + bounds.width
        && event.clientY >= bounds.top && event.clientY <= bounds.top + bounds.height ? bounds : null;
    },
    onDragStart: () => { if (compareOpen) compareControls.current?.pause(); videoRef.current?.pause(); },
    onSelect: openFrameFeedback,
  });
  const resetFrameDrag = frameDrag.reset;
  useEffect(resetFrameDrag, [activeKey, htmlMode, canvasOpen, compareOpen, resetFrameDrag]);
  const frameStageBounds = frameDrag.selection && videoStageRef.current?.getBoundingClientRect();

  /* 点选层贴着视频画面（不是视频元素）：object-contain 留黑边时，元素框只画在画面里 */
  useEffect(() => {
    if (!inspect) { setInspectRect(null); return; }
    const measure = () => {
      const video = videoRef.current, stage = videoStageRef.current;
      if (!video || !stage) return;
      const picture = videoPictureBounds(video);
      const box = stage.getBoundingClientRect();
      setInspectRect({ left: picture.left - box.left, top: picture.top - box.top, width: picture.width, height: picture.height });
    };
    measure();
    const observer = new ResizeObserver(measure);
    for (const el of [videoRef.current, videoStageRef.current]) if (el) observer.observe(el);
    window.addEventListener("resize", measure);
    return () => { observer.disconnect(); window.removeEventListener("resize", measure); };
  }, [inspect]);

  /* 换版本/切通道/进画布都退出点选：场景是绑在某一次渲染上的 */
  useEffect(() => { closeInspect(); }, [activeKey, htmlMode, canvasOpen, compareOpen, closeInspect]);
  useEffect(() => {
    if (!inspect) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented) return;
      event.preventDefault();
      closeInspect();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [inspect, closeInspect]);

  function onTimeUpdate() {
    const el = videoRef.current;
    if (!el) return;
    setCur(el.currentTime);
    if (!canLocate) { setShotAt(-1); setActiveId(null); return; }
    let idx = -1;
    for (let i = 0; i < shotStarts.length; i++) if (el.currentTime >= shotStarts[i] - 0.25) idx = i;
    setShotAt(idx);
    /* B-roll 叙事镜也在轴上：播放头落在哪个在轴镜头就高亮哪个（口播镜另走 shotAt index） */
    let aid: string | null = null;
    let aKind = "";
    if (tl) for (const s of tl.shots || [])
      if (s.on_timeline && el.currentTime >= s.start - 0.05 && el.currentTime < s.end) { aid = s.id; aKind = s.kind; break; }
    setActiveId(aid);
    if (aKind === "broll") setShotAt(-1); // 叙事镜段内不残留高亮上一个口播镜
  }

  // full 失败但已有成片时只在右侧报错，保留同一个播放器与播放进度。
  if (err && !masterUrl) {
    return (
      <div className="flex h-full flex-col">
        <div className="flex items-center gap-3 border-b border-line bg-card px-5 py-3">
          <BackJobs navigate={navigate} sample={!!sample.sampleId} />
          <span className="font-mono text-[13px] text-ink4">{job}</span>
        </div>
        <div className="mx-auto mt-16 w-full max-w-[480px] px-4">
          <ErrorBox text={err} onRetry={reload} />
        </div>
      </div>
    );
  }

  /* 进行中工单：成片未发布（无 manifest）——视频空版占位 + 生成中 + 逐镜四态 */
  if (d?.pending && !isPreviewDetail) {
    return <PendingJob d={d} job={job} navigate={navigate} gen={gen} genState={genState} reload={reload}
      sample={sample} sampleCode={sampleCode} />;
  }

  const timelineLoading = loadingDetail && !err;
  const timelineNode = !canvasOpen && !htmlMode && (!previewOnly ? <section
    aria-label="工单时间轴"
    className="panel-resizable relative flex min-h-0 shrink-0 flex-col border-t border-line bg-card shadow-[0_-6px_24px_rgba(0,0,0,0.025)]"
    style={displayedTimelineHeight === null ? undefined : { height: displayedTimelineHeight }}>
    <ResizeHandle edge="top" label="调整时间轴高度" min={TIMELINE_COLLAPSED_HEIGHT}
      max={() => readPanelBounds()?.timelineMax ?? TIMELINE_COLLAPSED_HEIGHT}
      disabled={!canResizeTimeline} className={canResizeTimeline ? undefined : "hidden"}
      onResizeStart={() => () => { setTimelineHeight(timelineHeight); setTlOpen(tlOpen); }}
      onResize={resizeTimeline}
      onReset={() => { setTimelineHeight(null); setTlOpen(true); }} />
    <div className={`glass-bar flex w-full shrink-0 items-center gap-2 border-b border-line px-3 lg:px-4 ${desktop && !narrow ? "h-10" : "min-h-11 flex-wrap py-2"}`}>
      <button
        type="button"
        onClick={() => setTlOpen((o) => !o)}
        aria-expanded={tlOpen}
        title={tlOpen ? "折叠时间轴" : "展开时间轴"}
        className={`flex min-w-0 items-center gap-2 rounded-lg py-1 pr-2 text-left transition hover:bg-raise ${desktop ? "" : "min-h-8"} ${!desktop && !tlOpen ? "flex-1" : ""}`}
      >
        <Icon name="chevron" size={13} className={`shrink-0 text-ink3 transition-transform duration-200 ${tlOpen ? "" : "-rotate-90"}`} />
        <span className="shrink-0 text-[13px] font-semibold tracking-[-0.012em] text-ink">时间轴</span>
        <span className={`w-14 shrink-0 rounded-md py-0.5 text-center text-[10px] font-medium ${tl ? "bg-accs text-accd" : "bg-raise text-ink4"}`}>
          {loadingDetail ? (err ? "读取失败" : "加载中") : tl ? "帧级精确" : canLocate ? "时长近似" : "暂无轨道"}
        </span>
        {(activeId || (shotAt >= 0 && shots[shotAt]?.id)) && (
          <span className={`shrink-0 rounded-md bg-raise px-1.5 py-0.5 font-mono text-[10px] font-medium text-ink2 ${narrow ? "hidden" : ""}`}>
            {activeId || shots[shotAt]?.id}
          </span>
        )}
        {!desktop && !tlOpen && <span className="ml-auto text-[11px] font-normal text-ink4">点此展开</span>}
      </button>

      {/* 中央走带控制 + 暗色嵌入式时间码 LCD */}
      <div className={`mx-auto shrink-0 items-center gap-2 ${!desktop && !tlOpen ? "hidden" : "flex"}`}>
        <div className="inline-flex items-center gap-0.5 rounded-lg border border-line bg-raise p-0.5">
          <button type="button" disabled={!canLocate} onClick={() => stepShot(-1)} title="上一镜头起点" aria-label="上一镜头起点"
            className="flex h-6 w-6 items-center justify-center rounded-md text-ink3 transition hover:bg-card hover:text-ink hover:shadow-2xs disabled:pointer-events-none disabled:opacity-45">
            <Icon name="back" size={12} />
          </button>
          <button type="button" disabled={!masterUrl} onClick={togglePlay} title={isPlaying ? "暂停" : "播放"} aria-label={isPlaying ? "暂停" : "播放"}
            className={`flex h-6 w-7 items-center justify-center rounded-md transition disabled:pointer-events-none disabled:opacity-45 ${
              isPlaying ? "bg-acc text-white shadow-2xs" : "text-ink2 hover:bg-card hover:text-ink hover:shadow-2xs"
            }`}>
            <Icon name={isPlaying ? "pause" : "play"} size={12} />
          </button>
          <button type="button" disabled={!canLocate} onClick={() => stepShot(1)} title="下一镜头起点" aria-label="下一镜头起点"
            className="flex h-6 w-6 items-center justify-center rounded-md text-ink3 transition hover:bg-card hover:text-ink hover:shadow-2xs disabled:pointer-events-none disabled:opacity-45">
            <Icon name="forward" size={12} />
          </button>
        </div>
        <div className="inline-flex h-6 min-w-[116px] items-center gap-1.5 rounded-lg bg-stage px-2.5 font-mono text-[11px] font-medium tabular-nums text-white shadow-[inset_0_1px_1px_rgba(0,0,0,0.35)]">
          <span className={`h-1.5 w-1.5 rounded-full ${isPlaying ? "bg-ok animate-pulse" : "bg-acc"}`} />
          <span>{mmssTenths(cur)}</span>
          <span className="text-white/35">/</span>
          <span className="text-white/65">{total > 0 ? mmssTenths(total) : "–:––.–"}</span>
        </div>
      </div>

      {/* 右侧：精简空轨 + 缩放比例 */}
      {tlOpen ? (
        <div className="flex shrink-0 items-center gap-1.5">
          <Button variant="ghost" size="sm" icon="range" disabled={!canLocate || total <= 0}
            className="shrink-0 whitespace-nowrap"
            title="也可在标尺或轨道上直接拖选"
            onClick={() => {
              const start = Math.min(videoRef.current?.currentTime ?? cur, Math.max(0, total - 1));
              openRangeFeedback(feedbackRange(start, start + 1, total, fps));
            }}>
            按时间反馈
          </Button>
          <button type="button" disabled={!canLocate || !hasEmptyOptionalTrack} onClick={() => setTlHideEmpty((v) => !v)}
            title="隐藏当前无内容的空轨"
            className={`hidden h-6 items-center rounded-lg border px-2 text-[11px] font-medium transition disabled:pointer-events-none disabled:opacity-45 sm:inline-flex ${
              tlHideEmpty
                ? "border-acc/30 bg-accs text-accd"
                : "border-transparent bg-raise text-ink3 hover:bg-press hover:text-ink2"
            }`}>
            精简空轨
          </button>
          <button type="button" disabled={!canLocate || total <= 0} onClick={() => setTlSnap((v) => !v)}
            aria-pressed={tlSnap} aria-label="吸附开关"
            title={`吸附：${tlSnap ? "开 · 拖动时按住 Alt 临时豁免（N 切换）" : "关 · 边缘不再自动对齐（N 切换）"}`}
            className={`hidden h-6 w-6 items-center justify-center rounded-lg transition disabled:pointer-events-none disabled:opacity-45 sm:inline-flex ${
              tlSnap ? "text-acc hover:bg-card" : "text-ink4 hover:bg-card hover:text-ink2"
            }`}>
            <Icon name="magnet" size={13} />
          </button>
          <div className="inline-flex items-center rounded-lg bg-raise p-0.5" role="group" aria-label="时间轴缩放">
            {([1, 2, 4] as const).map((z) => {
              const active = Math.abs(tlZoom - z) < 0.06;
              return (
                <button key={z} type="button" disabled={!canLocate || total <= 0} onClick={() => requestTlZoom(z)}
                  title={z === 1 ? "适应全片（Shift+Z）：整条片缩进一屏" : `缩放到 ${z}×（Ctrl/⌘ + 滚轮可继续微调）`}
                  className={`h-5 rounded-md px-1.5 font-mono text-[10.5px] font-medium transition disabled:pointer-events-none disabled:opacity-45 ${
                    active ? "bg-card text-ink shadow-2xs" : "text-ink4 hover:text-ink2"
                  }`}>
                  {z}×
                </button>
              );
            })}
            {!([1, 2, 4] as const).some((p) => Math.abs(tlZoom - p) < 0.06) && (
              <span className="px-1.5 font-mono text-[10.5px] tabular-nums text-ink3" title="当前缩放（Ctrl/⌘ + 滚轮微调）">
                {tlZoom.toFixed(1)}×
              </span>
            )}
          </div>
        </div>
      ) : desktop && (
        <span className="hidden shrink-0 text-[11px] text-ink4 md:inline">点击展开多轨工作台</span>
      )}
    </div>
    <div aria-hidden={!tlOpen} className={displayedTimelineHeight !== null
      ? tlOpen ? "flex min-h-0 flex-1 flex-col" : "hidden"
      : `panel-resizable grid transition-[grid-template-rows] duration-200 ease-out ${tlOpen ? "grid-rows-[1fr]" : "invisible grid-rows-[0fr]"}`}>
      <div className={`min-h-0 overflow-hidden ${displayedTimelineHeight !== null ? "flex flex-1 flex-col" : ""}`}>
        {(tlOpen || tlBodyMounted) && <div className={`overflow-auto bg-sidebar ${displayedTimelineHeight !== null ? "min-h-0 flex-1" : ""}`}
          style={displayedTimelineHeight === null ? { height: `min(30dvh, ${TIMELINE_BODY_HEIGHT}px)` } : undefined}>
          {timelineLoading ? <TimelineLoading /> : items ? <TimelinePanel key={activeKey}
            tl={tl} items={items}
            total={total} cur={cur} job={job}
            zoom={tlZoom} zoomRequest={tlZoomReq} onZoomChange={setTlZoom}
            snap={tlSnap} onToggleSnap={() => setTlSnap((v) => !v)} hideEmpty={tlHideEmpty}
            open={tlOpen} onRangeSelected={openRangeFeedback}
            /* 点轨道/块只定位，不自动播放 */
            onSeek={(t) => seekTo(t, false)}
            onShotExpand={expandShot} /> : (
            <p className="px-4 py-3 text-[12px] text-ink4" role="status">
              {loadingDetail ? "时间轴详情读取失败，可在制作详情中重试。" : "此输出没有对应的时间轴。"}
            </p>
          )}
        </div>}
      </div>
    </div>
  </section> : (
    <div className="shrink-0 border-t border-line bg-card px-4 py-2 text-[12px] text-ink4">
      历史输出独立播放，不关联当前制作时间轴
    </div>
  ));

  return (
    <div ref={setPageEl} className={`flex h-full flex-col bg-bg ${narrow ? "overflow-y-auto" : ""}`}>
      {/* 页头：返回 + 工单号胶囊 + 标题 + 核验/镜数/删除 */}
      <div className="glass-bar sticky top-0 z-10 flex shrink-0 flex-wrap items-center gap-x-2.5 gap-y-1.5 border-b border-line px-3 py-2 lg:px-5">
        <BackJobs navigate={navigate} sample={!!sample.sampleId} />
        {sample.sampleId && <Tag tone="info">样本</Tag>}
        {memberReadOnly && <Tag tone="warn">只读</Tag>}
        <span title={d?.job || job} className={`min-w-0 cursor-text select-text truncate rounded-md bg-raise px-1.5 py-0.5 font-mono text-[11px] font-medium text-ink3 ${desktop ? "max-w-[220px] shrink-0" : "flex-1"}`}>{d?.job || job}</span>
        <div className={`flex flex-col justify-center ${desktop ? "min-w-[100px] flex-1" : "order-last w-full min-w-0"}`}>
          {d ? <h1 title={d.title} className="h-6 truncate text-[15px] font-semibold leading-6 tracking-[-0.018em] text-ink">{d.title}</h1>
            : <div className="flex h-6 items-center"><Skeleton className="h-4 w-40" /></div>}
          <div className="h-4 truncate text-[11px] leading-4 text-ink4"
            title={takeGenSummary ? `各镜采用卡下单时实际用的生成模型与 LoRA：${takeGenSummary}` : undefined}>
            {loadingDetail ? <Skeleton className="mt-0.5 h-3 w-40" /> : takeGenSummary}
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          {!sample.sampleId && !memberReadOnly && (
            <Button
              size="sm"
              variant="secondary"
              icon={openingCanvas ? undefined : "canvas"}
              disabled={loadingDetail || openingCanvas}
              title="将本工单的分镜、参考图、BGM 与成片拆解展开到无限画布继续编排"
              onClick={() => void openInNodeCanvas()}>
              {openingCanvas && <Spinner size={11} />}
              在画布中展开
            </Button>
          )}
          {!sample.sampleId && <Button size="sm" variant={compareOpen ? "primary" : "secondary"} icon="film" disabled={!masterUrl}
            aria-expanded={compareOpen} onClick={() => {
              videoRef.current?.pause();
              if (!compareOpen) { setPreviewMode("movie"); if (rtab === "canvas") setRtab("shots"); }
              setCompareOpen(!compareOpen);
            }}>视频对比</Button>}
          {loadingDetail ? <Skeleton className="h-6 w-12" /> : <Tag tone="info">{shots.length + bshots.length} 镜</Tag>}
          {redrawActive > 0 && (
            <span title={`重抽任务 ${d.redraw?.task || ""}：${d.redraw?.stage || ""}`}>
              <Tag tone="warn">
                <span className="inline-flex items-center gap-1"><Spinner size={10} />{redrawActive} 镜重抽中</span>
              </Tag>
            </span>
          )}
          {!sample.sampleId && !memberReadOnly && (
            <IconButton icon="trash" size={15}
              label="删除工单（目录移到 production/jobs/.Trash，可手动恢复）"
              onClick={() => void deleteJob.del()}
              disabled={deleteJob.deleting}
              className="text-ink4 hover:bg-bads hover:text-badd" />
          )}
        </div>
      </div>
      {sample.sampleId && <SampleHeaderBar code={sampleCode} loading={loadingDetail} />}
      {memberReadOnly && sample.sampleId && (
        <div className="shrink-0 border-b border-line bg-accs px-3 py-1.5 text-[11.5px] leading-5 text-accd lg:px-5" role="note">
          样本只读，这里改不了。想做一条类似的：回「对话」开一个新会话，说「参考样本 {sample.sampleId} 做一条……」。
        </div>
      )}
      {d?.recycled && (
        <div className="border-b border-line bg-raise px-4 py-1.5 text-[12px] text-ink3" role="note">
          中间素材已于 {String(d.recycled.at || "").replace("T", " ")} 回收：画布源码{d.recycled.films === false ? "" : "、成片"}和小文件都在，
          候选镜头、片段与配音{d.recycled.films === false ? "和成片" : ""}已删除{d.recycled.archived ? "，工单已归档" : ""}；再次渲染会重新生成这些镜头。
        </div>
      )}

      {/* 直达全屏画布不加载背后的预览；已显示过的播放器保留，切画布不丢播放状态。 */}
      {(!canvasOpen || previewRevealed) && <div ref={setWorkingRowEl} className={`flex min-h-0 ${narrow ? "flex-none flex-col" : "flex-1 flex-row"}`}>
        {/* 左：Cinema 演播台预览播放器 + 版本监看条 */}
        <div className={`relative flex min-h-0 min-w-0 shrink-0 flex-col bg-sidebar/55 ${leftColWidthCls}`}
          style={displayedPreviewWidth === null ? undefined : { width: displayedPreviewWidth, maxWidth: "calc(100% - 280px)" }}>
          <ResizeHandle edge="right" label="调整预览宽度" min={200}
            max={() => readPanelBounds()?.previewMax ?? 200}
            disabled={narrow} className={narrow ? "hidden" : undefined}
            onResizeStart={() => () => setPreviewWidth(previewWidth)}
            onResize={(size) => { if (!narrow) setPreviewWidth(size); }}
            onReset={() => setPreviewWidth(null)} />
          {d?.html_source && !previewOnly && !compareOpen && (
            <div className="flex items-center justify-center border-b border-line px-3 py-2">
              <SegmentedTabs
                size="sm"
                tabs={[
                  { key: "movie", label: "播放成片", icon: "play" },
                  { key: "html", label: "预览 HTML", icon: "code" },
                ] as const}
                value={previewMode}
                onChange={(m) => setPreviewMode(m)}
              />
            </div>
          )}
          {htmlMode ? (
            <Suspense fallback={<PreviewLoading />}>
              <HtmlTimelinePreview job={job} className="m-3 min-h-[300px] flex-1 overflow-hidden rounded-2xl border border-line shadow-card" />
            </Suspense>
          ) : (
            <div ref={videoStageRef} {...(inspect ? {} : frameDrag.handlers)}
              className={`relative m-3 mb-2 flex items-center justify-center overflow-hidden rounded-2xl bg-stage shadow-card ring-1 ring-line ${!desktop ? "h-[min(36dvh,300px)]" : narrow ? "h-[min(42vh,340px)]" : displayedTimelineHeight === null ? "min-h-[220px] flex-1" : "min-h-0 flex-1"}`}
              style={heroMediaStyle(job)}>
              {masterPosterUrl && (
                <img src={masterPosterUrl} alt="" aria-hidden decoding="async"
                  className="pointer-events-none absolute inset-0 h-full w-full scale-125 object-cover opacity-42 blur-2xl saturate-150" />
              )}
              <div aria-hidden className="pointer-events-none absolute inset-0 bg-black/22" />
              {/* 两阶段使用同一 activeKey 和规范化路径；full 升级不换 DOM、不加 src 版本令牌。 */}
              {loadingDetail && !masterUrl ? <Skeleton className="absolute inset-0 rounded-none" /> : <video key={activeKey} ref={bindMainVideo} src={masterUrl || undefined}
                poster={masterPosterUrl || undefined}
                controls={!compareOpen} playsInline preload="metadata" draggable={false}
                onTimeUpdate={onTimeUpdate}
                aria-label="当前成片"
                onPlay={() => {
                  /* 点选量的是"这一帧"，画面跑起来就量不准：自动停住 */
                  if (inspect) { videoRef.current?.pause(); return; }
                  if (!compareOpen) setIsPlaying(true);
                }}
                onPause={() => { if (!compareOpen) setIsPlaying(false); }}
                onEnded={() => { if (!compareOpen) setIsPlaying(false); }}
                className={`peer/frame relative z-[1] max-h-full max-w-full object-contain ${masterUrl ? "cursor-crosshair touch-none" : ""} ${landscape ? "aspect-video" : "aspect-[9/16]"}`} />}
              {masterUrl && !frameDrag.selection && !inspect && (
                <span aria-hidden className="pointer-events-none absolute right-2 top-2 z-[2] hidden items-center gap-1 rounded-md bg-stage/80 px-2 py-1 text-[11px] text-white peer-hover/frame:flex">
                  <Icon name="crop" size={12} />拖动画面截图
                </span>
              )}
              {inspect && fxScene && inspectRect && (
                <div className="absolute z-[3]" style={{ left: inspectRect.left, top: inspectRect.top, width: inspectRect.width, height: inspectRect.height }}>
                  <FrameInspector scene={fxScene} frame={inspectFrame} onPick={pickElement} onExit={closeInspect} />
                </div>
              )}
              {inspect && (
                <span className="pointer-events-none absolute left-2 top-2 z-[4] inline-flex items-center gap-1 rounded-md bg-acc/92 px-2 py-1 text-[11px] font-medium text-white shadow-sm">
                  <Icon name="target" size={12} />点选元素<kbd className="ml-0.5 rounded bg-white/20 px-1 font-mono text-[10px]">Esc</kbd>
                </span>
              )}
              {frameDrag.selection && frameStageBounds && (
                <div className="pointer-events-none absolute z-[2]" style={{
                  left: frameDrag.selection.bounds.left - frameStageBounds.left,
                  top: frameDrag.selection.bounds.top - frameStageBounds.top,
                  width: frameDrag.selection.bounds.width,
                  height: frameDrag.selection.bounds.height,
                }}>
                  <FrameRegionOutline region={frameDrag.selection.region} />
                </div>
              )}
            </div>
          )}
          {!htmlMode && (
            <div className="mx-3 mb-3 flex min-w-0 flex-col gap-1.5 rounded-xl border border-line bg-card px-3 py-2 text-[11.5px] shadow-card">
              <div className="flex min-w-0 items-center gap-2">
                <span className="flex min-w-0 flex-1 items-center gap-1.5 font-mono font-medium text-ink2">
                  <span className={`h-1.5 w-1.5 shrink-0 rounded-full ${activeKey ? "bg-ok" : "bg-ink4"}`} />
                  <span className="min-w-0 truncate" title={activeKey ? `版本 ${activeKey}\n${preview.version?.master || ""}` : undefined}>
                    {activeKey ? `版本 ${activeKey}` : "待输出"}
                  </span>
                </span>
                {total > 0 && <span className="shrink-0 font-mono text-[11px] tabular-nums text-ink4">
                  {mmss(cur)} / {mmss(total)}
                </span>}
              </div>
              {(masterUrl || loadingDetail) && !memberReadOnly && <div className="flex flex-wrap items-start gap-1.5">
                <Button variant="secondary" size="sm" icon="crop" disabled={!masterUrl}
                  title="截取当前帧，也可直接在画面上拖出选框"
                  onClick={() => openFrameFeedback()}>
                  截图反馈
                </Button>
                <Button variant={inspect ? "primary" : "secondary"} size="sm" icon="target"
                  disabled={!masterUrl || inspectLoading} aria-pressed={inspect}
                  title="点选画面上的花字、字幕、贴片、角标，直接针对那个元素提反馈"
                  onClick={() => void openInspect()}>
                  {inspectLoading ? "读取画面…" : inspect ? "退出点选" : "点选元素"}
                </Button>
              </div>}
              {inspectNote && <p role="status" className="text-[11.5px] leading-4 text-ink3">{inspectNote}</p>}
              {!previewOnly && (d?.versions_norm?.length || 0) > 1 && (
                <div className="grid min-w-0 gap-1" style={{ gridTemplateColumns: `repeat(${Math.min(3, d.versions_norm.length)}, minmax(0, 1fr))` }}>
                  {d.versions_norm.slice(-3).map((v: any) => (
                    <button key={v.key} type="button" onClick={() => setVer(v.key)}
                      title={`${v.key}\n${v.master || ""}`} aria-label={`播放版本 ${v.key}`}
                      className={`min-w-0 truncate rounded-md px-1.5 py-1 text-left font-mono text-[10px] leading-4 transition ${
                        v.key === activeKey
                          ? "bg-accs font-semibold text-accd"
                          : "bg-raise text-ink4 hover:bg-press hover:text-ink2"
                      }`}>
                      {v.key}
                    </button>
                  ))}
                </div>
              )}
              {previewOnly && <button type="button" onClick={() => setVer("")}
                className="self-start rounded-md bg-accs px-2 py-0.5 text-[11px] font-medium text-accd transition hover:opacity-85">
                回到最新版
              </button>}
            </div>
          )}
        </div>

        {narrow && timelineNode}

        {/* 对比扩展区复用左侧成片，不新建第二份成片播放器。 */}
        {compareOpen ? <Suspense fallback={<div className="flex min-h-[260px] min-w-0 flex-1 items-center justify-center bg-card text-[12px] text-ink4"><Spinner size={14} className="mr-2" />加载视频对比…</div>}>
          <VideoCompare key={job} job={job} mainVideo={mainVideo} controls={compareControls} onPlaybackChange={setIsPlaying}
            onClose={() => setCompareOpen(false)} />
        </Suspense> : <div className={`flex min-w-0 flex-col bg-card ${desktop ? "flex-1" : "shrink-0"}`}>
          <div className="border-b border-line px-4 pt-1">
            <Tabs
              tabs={[
                { key: "shots", label: "分镜", icon: "film" },
                { key: "images", label: "图片", icon: "image" },
                { key: "script", label: "口播稿", icon: "doc" },
                { key: "canvas", label: "画布", icon: "code" },
                { key: "design", label: "设计稿", icon: "doc" },
                { key: "assets", label: "资产", icon: "music" },
                { key: "versions", label: "版本" },
              ] as const}
              value={rtab} onChange={(v) => setRtab(v)}
              counts={{ shots: loadingDetail ? undefined : shots.length + bshots.length, images: gen?.images?.length, versions: d?.versions_norm?.length }}
            />
          </div>
          <div className={`min-h-0 flex-1 overflow-auto bg-bg/70 p-4 max-md:pb-20 ${narrow ? "" : "lg:p-5"}`}>
            {err && <ErrorBox text={err} onRetry={reload} className="mb-4" />}
            {loadingDetail ? (
              !err && <div role="status" aria-label="正在读取工单完整详情" className="space-y-3">
                <div className="flex items-center gap-2 text-[12px] text-ink4"><Spinner size={12} />正在读取分镜、核验和制作详情…</div>
                <Skeleton className="h-5 w-32" />
                {Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-20 w-full" />)}
              </div>
            ) : previewOnly && rtab !== "versions" ? (
              <Empty icon="film" title="正在独立预览历史输出"
                desc="分镜、素材与画布属于当前制作状态，不与此历史视频混合展示。可在版本页切回最新版本查看。" />
            ) : rtab === "canvas" ? (
              /* 画布编辑器走全屏浮层（下方），这里只留占位（被浮层盖住） */
              <Empty icon="code" title="画布编辑器已全屏打开" desc="点「退出全屏」或按 Esc 返回工单页" />
            ) : rtab === "shots" ? (
              (shots.length || bshots.length) ? (
                <StoryboardPanel
                  shots={shots} bshots={bshots} shotStarts={shotStarts} shotAt={shotAt}
                  takesBySlot={takesBySlot} expanded={expandedShot} setExpanded={expandShot}
                  onSeek={seekTo} overlayForB={overlayForB}
                  brollTl={brollTl} activeId={activeId}
                  job={job} reload={reload} gen={gen} genState={genState} redraw={d.redraw} landscape={landscape} />
              ) : (
                <Empty icon={d.html_source ? "code" : "film"} title={d.html_source ? "这是原生 HTML 作品" : "口播分镜还没写"}
                  desc={d.html_source ? "点击左侧「预览 HTML」播放或拖动源码时间轴；页面内部动画不自动拆成分镜。" : "生成完成后，逐镜分镜和片段会出现在这里"} />
              )
            ) : rtab === "images" ? (
              !gen && genState === "loading" ? (
                <div role="status" aria-label="正在读取图片规格" className="space-y-3">
                  <Skeleton className="h-5 w-32" /><Skeleton className="h-48 w-full" />
                </div>
              ) : !gen && genState === "failed" ? (
                <ErrorBox text="图片规格读取失败，请重新读取。" onRetry={() => setGenRevision((v) => v + 1)} />
              ) : genState === "none" ? (
                <Empty icon="code" title="工单没有可读的画布文件" desc="无法读取图片规格；写入画布后重新读取即可查看。" />
              ) : <ImagesPanel images={gen?.images || []} />
            ) : rtab === "script" ? (
              <ScriptPanel shots={shots} shotStarts={shotStarts} shotAt={shotAt} onSeek={seekTo} />
            ) : rtab === "design" ? (
              <DesignPanel d={d} job={job} />
            ) : rtab === "assets" ? (
              <AssetsTab fx={d.fx || []} sfx={d.sfx || []} bgm={d.bgm || []} onSeek={seekTo} job={job} master={masterUrl} />
            ) : (
              d.versions_norm?.length ? (
                <div className="space-y-2">
                  {d.versions_norm.slice().reverse().map((v: any) => (
                    <div key={v.key}
                      onClick={() => { if (isSelecting()) return; setVer(v.key); }}
                      role="button" tabIndex={0}
                      onKeyDown={(e) => { if (e.key === "Enter") { if (!isSelecting()) setVer(v.key); } }}
                      title={`切到此版本播放：${v.key}\n${v.master || ""}`}
                      className={`group/ver flex w-full cursor-pointer items-center gap-3 rounded-xl border px-3.5 py-2.5 text-left shadow-card transition ${
                        v.key === activeKey ? "border-acc bg-accs/75 ring-1 ring-acc/15" : "border-line bg-card hover:border-line2 hover:bg-raise/40"
                      }`}>
                      <span className={`flex h-4 w-4 shrink-0 items-center justify-center rounded-full border-2 ${
                        v.key === activeKey ? "border-acc" : "border-line2"
                      }`}>
                        {v.key === activeKey && <span className="h-1.5 w-1.5 rounded-full bg-acc" />}
                      </span>
                      <span className="min-w-0 flex-1 cursor-text select-text">
                        <span className="flex min-w-0 items-center gap-2">
                          <span title={v.key} className="min-w-0 truncate font-mono text-[13px] text-ink">{v.key}</span>
                          {v.key === activeKey && <Tag tone="info">播放中</Tag>}
                        </span>
                        <span title={v.run || undefined} className="mt-0.5 block truncate text-[11px] leading-4 text-ink4">
                          {((v.size_bytes || 0) / 1e6).toFixed(1)} MB{v.run ? ` · run ${v.run}` : ""}
                        </span>
                      </span>

                      <button
                        onClick={(e) => {
                          e.stopPropagation();
                          bus.insertRef({
                            type: "version", job, id: v.key, label: `版本 ${v.key}`,
                            text: `${ctxRefText(job)} 版本 ${v.key}`,
                            thumb: v.master ? mediaUrl(v.master) : undefined,
                          });
                        }}
                        title="把这个版本作为引用发送到助手对话"
                        className="inline-flex shrink-0 items-center gap-1 rounded-md border border-line bg-raise px-2 py-1 text-[11px] leading-none text-ink3 transition hover:border-acc/50 hover:text-acc">
                        <Icon name="chat" size={11} />发送
                      </button>
                    </div>
                  ))}
                </div>
              ) : <Empty icon="film" title="还没有版本" desc="渲染完成后，成片版本会出现在这里" />
            )}
          </div>
        </div>}
      </div>}

      {/* 底部：Apple Pro NLE 多轨时间轴坞（VSCode 式折叠 + 精控走带 + 标尺缩放） */}
      {!narrow && timelineNode}
      {feedback && feedback.version === activeKey && !canvasOpen && !htmlMode && <JobFeedback
        job={job} version={activeKey} target={feedback.target} tracks={items ? feedbackTracks(items) : []}
        precision={tl ? "exact" : items ? "approximate" : "unavailable"} total={total} fps={fps}
        onClose={() => setFeedback(null)}
        shot={feedback.shot ?? null} onRequestShot={grabRangeShot}
        onDraft={(text, image) => {
          setFeedback(null);
          bus.addJobFeedbackDraft({ job, text, image });
        }} />}

      {/* 画布编辑器全屏浮层（点「画布」tab 调出全屏编辑，
          Esc / 退出全屏 按钮返回工单页；盖住整个工单视图含 tab 栏） */}
      {canvasOpen && (
        <div className="fixed inset-0 z-50 flex flex-col bg-card pb-[env(safe-area-inset-bottom)] pt-[env(safe-area-inset-top)]">
          <Suspense fallback={<div className="flex flex-1 items-center justify-center text-[13px] text-ink4"><Spinner size={14} className="mr-2" />加载画布编辑器…</div>}>
            <CanvasEditor job={job} onSaved={reload} onClose={() => setRtab("shots")}
              readOnly={memberReadOnly ? MEMBER_READONLY_REASON : undefined} />
          </Suspense>
        </div>
      )}
    </div>
  );
}


function PreviewLoading() {
  return <div className="flex min-h-[180px] items-center justify-center gap-2 text-[13px] text-ink3"><Spinner size={14} />正在加载 HTML 预览…</div>;
}

const PENDING_SHOT_ST: Record<string, { label: string; cls: string }> = {
  done: { label: "已完成", cls: "text-okd" },
  running: { label: "生成中", cls: "text-warnd" },
  blocked: { label: "等待依赖", cls: "text-ink4" },
  failed: { label: "失败", cls: "text-badd" },
  pending: { label: "待提交", cls: "text-ink4" },
};

/* 状态窄条（替代 9:16 成片占位框）：阶段/进度/错误一行收口，不占大版面 */
function PendingStatus({ d, job }: { d: any; job: string }) {
  const st = d.stage as string;
  const failed = st === "generate_failed" || st === "render_failed";
  const showPct = (st === "generate" || st === "render") && d.progress > 5;
  const label =
    failed ? (st === "render_failed" ? "渲染失败" : "生成失败")
    : st === "ready" ? "生成完成，等待渲染"
    : st === "design" ? "设计稿阶段"
    : st === "render" ? "渲染中"
    : st === "prepare" ? "准备中"
    : "生成中";
  const hint =
    failed ? `对话里 Agent 会重试 ${job}`
    : st === "ready" ? `镜头全部收货，可在对话里直接说「渲染 ${job}」`
    : st === "design" ? "确认方案后 Agent 会写画布文件提交生成（设计稿在右侧）"
    : st === "prepare" ? "工单已建，Agent 即将提交生成"
    : d.task?.stage ? String(d.task.stage)
    : "";
  const errMsg = failed && d.task?.error ? String(d.task.error).split("\n").slice(0, 2).join(" ").slice(0, 120) : "";
  return (
    <div className={`rounded-lg border px-3 py-2 ${failed ? "border-bad/30 bg-bads" : "border-line bg-card"}`}>
      <div className="flex items-center gap-2.5">
        {failed ? <Icon name="alert" size={16} className="shrink-0 text-bad" />
          : st === "ready" ? <Icon name="check" size={16} className="shrink-0 text-ok" />
          : st === "design" ? <Icon name="doc" size={16} className="shrink-0 text-violet" />
          : showPct ? <span className="shrink-0 font-mono text-[15px] font-medium text-ink">{Math.round(d.progress)}%</span>
          : <Spinner size={15} className="shrink-0" />}
        <span className={`shrink-0 text-[13px] font-medium ${failed ? "text-badd" : "text-ink2"}`}>{label}</span>
        {showPct && (
          <div className="h-1 w-24 shrink-0 overflow-hidden rounded-full bg-line">
            <div className="h-full rounded-full bg-acc transition-[width] duration-500" style={{ width: `${Math.min(100, d.progress)}%` }} />
          </div>
        )}
        {hint && <span className="min-w-0 truncate text-[11px] text-ink4" title={hint}>{hint}</span>}
      </div>
      {errMsg && <div className="mt-1 line-clamp-2 text-[11px] leading-4 text-ink4" title={errMsg}>{errMsg}</div>}
    </div>
  );
}

/* 逐镜计数汇总：生成中/等依赖/完成/失败 一眼可分
   （实例忙的「排队中」并入生成中，单列无信息量；等依赖 = 图落库后自动开跑） */
function PendingCounts({ d }: { d: any }) {
  const c = d.counts || {};
  const n = (v?: number) => v || 0;
  return (
    <div className="flex flex-wrap items-center gap-x-3.5 gap-y-1.5 text-[12px]">
      <span className="inline-flex items-center gap-1.5 text-warnd">
        <Spinner size={11} />生成中 <span className="font-mono font-medium">{n(c.running)}</span>
      </span>
      {n(c.blocked) > 0 && (
        <span className="inline-flex items-center gap-1.5 text-ink4" title="依赖的图还在生成，就绪后自动开跑；依赖失败的会显依赖失败">
          <Icon name="clock" size={12} />等待依赖 <span className="font-mono font-medium">{n(c.blocked)}</span>
        </span>
      )}
      <span className="inline-flex items-center gap-1.5 text-okd">
        <Icon name="check" size={12} />已完成 <span className="font-mono font-medium">{n(c.done)}</span>
      </span>
      {n(c.failed) > 0 && (
        <span className="inline-flex items-center gap-1.5 text-badd">
          <Icon name="alert" size={12} />失败 <span className="font-mono font-medium">{n(c.failed)}</span>
        </span>
      )}
      {n(c.pending) > 0 && (
        <span className="inline-flex items-center gap-1.5 text-ink4">
          <Icon name="film" size={12} />待提交 <span className="font-mono font-medium">{n(c.pending)}</span>
        </span>
      )}
      <span className="ml-auto font-mono text-[11px] text-ink4" title="总进度（后端报了 >5% 才显示数字）">
        {d.progress > 5 ? `总进度 ${Math.round(d.progress)}%` : "进行中"}
      </span>
    </div>
  );
}

function PendingShotCell({ s, gen, landscape, onOpen }: { s: any; gen?: any; landscape?: boolean; onOpen: () => void }) {
  const st = PENDING_SHOT_ST[s.status] || PENDING_SHOT_ST.pending;
  /* 错误分类：审核拒绝/资源繁忙等常见错误拦成人话 + 下一步提示；
     blocked + 根因（依赖失败/未计划）也是问题态，同分类展示 */
  const err = s.status === "failed"
    ? classifyGenError(s.error)
    : s.status === "blocked" && s.error ? classifyBlocked(s.error) : null;
  const failedLike = s.status === "failed" || (s.status === "blocked" && !!err);
  return (
    <button onClick={onOpen} title="点开浮卡：视频/提示词/参考图（没生也能看）"
      className={`block w-full overflow-hidden rounded-[14px] border bg-card text-left shadow-card transition-all duration-200 hover:-translate-y-0.5 hover:border-acc/50 hover:shadow-lift ${
      failedLike ? "border-bad/35" : s.status === "running" ? "border-warn/45" : "border-line"}`}>
      <div className={`relative w-full overflow-hidden bg-stage ${landscape ? "aspect-video" : "aspect-[9/16]"}`}>
        {s.status === "done" && s.video ? (
          /* 生成完的镜头：视频立即可播（不用封面图，直接显示视频首帧） */
          <Video src={mediaUrl(s.video)} poster={posterUrl(s.video, 320)}
            controls className="h-full w-full object-contain" />
        ) : s.status === "running" ? (
          <div className="flex h-full w-full flex-col items-center justify-center gap-2 bg-black/90">
            <Spinner size={18} />
            <span className="text-[11px] text-white/70">生成中</span>
          </div>
        ) : (
          <div className="flex h-full w-full flex-col items-center justify-center gap-1.5 bg-raise/90 text-ink4">
            <Icon name={failedLike ? "alert" : st.label === "等待依赖" ? "clock" : "film"} size={20}
              className={failedLike ? "text-bad" : st.label === "等待依赖" ? "text-violet" : ""} />
            <span className="text-[11px]">{failedLike && s.status === "blocked" ? "依赖失败" : st.label}</span>
            {st.label === "等待依赖" && <span className="text-[10px] text-ink4/70">依赖图就绪后自动开跑</span>}
          </div>
        )}
      </div>
      <div className="h-[104px] overflow-hidden p-2">
        <div className="flex items-center gap-1.5 font-mono text-[11px] text-ink4">
          <span className="text-ink2">{s.id}</span>
          <span className={`ml-auto ${failedLike ? "text-badd" : st.cls}`}>{failedLike && s.status === "blocked" ? "依赖失败" : st.label}</span>
        </div>
        {/* 固定占位：文案/错误各限两行，行数不足也占位 —— 卡片全网格等高，不随文案长短伸缩 */}
        <div className="mt-1 line-clamp-2 text-[11px] leading-4 text-ink4" title={s.text || undefined}>{s.text}</div>
        <div className="mt-1 text-[10px] leading-4 text-badd" title={failedLike && s.error ? s.error : undefined}>
          {failedLike && s.error && (err && err.kind !== "generic"
            ? <>
                <span className="font-medium">{err.label}</span>
                <div className="line-clamp-2 text-ink4">{err.hint}{s.status === "failed" ? `（${s.error.slice(0, 60)}…）` : ""}</div>
              </>
            : <span className="line-clamp-2">{s.error.slice(0, 80)}</span>)}
        </div>
      </div>
    </button>
  );
}

function PendingJob({ d, job, navigate, gen, genState, reload, sample, sampleCode }: {
  d: any; job: string; navigate: (v: string, p?: string) => void; gen?: any;
  genState?: GenState;
  sample: ReturnType<typeof sampleContextOf>; sampleCode?: string;
  /** 画布文件保存后回调（父页 reload，逐镜状态即时跟上新画布） */
  reload?: () => void;
}) {
  const memberReadOnly = !useSubPermission("jobs", true);
  /* 浮卡：点任意镜（含未生成的）看 提示词+参考图 */
  const [openId, setOpenId] = useState<string | null>(null);
  const deleteJob = useDeleteJob(job, navigate);


  const hasShots = !!d.shots?.length;
  const hasHtml = !!d.html_source;
  const [ptab, setPtab] = useState<"shots" | "design" | "canvas" | "html">(() => (hasHtml ? "html" : hasShots ? "shots" : "design"));
  useEffect(() => { setPtab(hasHtml ? "html" : hasShots ? "shots" : "design"); }, [job, hasShots, hasHtml]);
  /* 画布全屏浮层 Esc 返回（Monaco 弹层开着时 Esc 先归它） */
  useEffect(() => {
    if (ptab !== "canvas") return;
    const h = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (document.querySelector(".monaco-editor .find-widget:not(.hidden), .monaco-editor .suggest-widget, .monaco-editor .quick-input-widget, .monaco-editor .context-view")) return;
      setPtab(hasShots ? "shots" : "design");
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [ptab, hasShots]);
  const openShot = d.shots?.find((x: any) => x.id === openId);
  const openGen = gen?.shots?.find((x: any) => x.id === openId);
  /* 在跑的生成后端：逐镜台账最近一次下单快照（模型 + LoRA），页头灰字 */
  const genLine = useMemo(() => genSummaryLine(d.shots || []), [d.shots]);
  /* 画幅：进行中单没有 manifest.size，靠画布文件 RenderPlan（geninfo.render）判断 */
  const landscape = (gen?.render?.width || 0) > (gen?.render?.height || 0);
  /* 图片格状态（后端 images_status：生成中/等依赖/失败/收货+成图），按 name 对位图片规格 */
  const imgStatusMap: Record<string, any> = {};
  for (const im of d.images_status || []) imgStatusMap[im.name] = im;
  const pendingTabs = [
    ...(hasHtml ? [{ key: "html", label: "预览 HTML", icon: "code" }] : []),
    { key: "shots", label: "逐镜生成状态", icon: "film" },
    { key: "design", label: "设计稿", icon: "doc", dot: !!d.design_md_content },
    { key: "canvas", label: "画布文件", icon: "code" },
  ] as readonly { key: "shots" | "design" | "canvas" | "html"; label: string; icon?: string; dot?: boolean }[];
  return (
    <div className="flex h-full flex-col bg-bg max-lg:overflow-y-auto">
      {/* 页头：返回 + 工单号胶囊 + 标题 + 核验/删除 */}
      <div className="glass-bar sticky top-0 z-10 flex flex-wrap items-center gap-x-2.5 gap-y-1.5 border-b border-line px-3 py-2 lg:px-5">
        <BackJobs navigate={navigate} sample={!!sample.sampleId} />
        {sample.sampleId && <Tag tone="info">样本</Tag>}
        {memberReadOnly && <Tag tone="warn">只读</Tag>}
        <span className="shrink-0 cursor-text select-text rounded-md bg-raise px-1.5 py-0.5 font-mono text-[11px] font-medium text-ink3">{d.job}</span>
        <div className="flex min-w-0 flex-1 flex-col justify-center">
          <h1 className="truncate text-[15px] font-semibold tracking-[-0.018em] text-ink">{d.title || (sample.sampleId ? "样本（本环境尚未渲染）" : "进行中工单")}</h1>
          {genLine && (
            <div className="truncate text-[11px] leading-4 text-ink4"
              title={`逐镜台账最近一次下单实际用的生成模型与 LoRA：${genLine}`}>
              {genLine}
            </div>
          )}
        </div>
        {/* 页头不显示阶段/项数两个 Tag（左侧状态窄条已有阶段+逐镜计数，重复） */}
        {!sample.sampleId && <div className="flex shrink-0 items-center gap-1.5">
          <IconButton icon="trash" size={15}
            label="删除工单（目录移到 production/jobs/.Trash，可手动恢复）"
            onClick={() => void deleteJob.del()}
            disabled={deleteJob.deleting}
            className="text-ink4 hover:bg-bads hover:text-badd" />
        </div>}
      </div>
      {sample.sampleId && <SampleHeaderBar code={sampleCode} />}

      {/* 单列全宽：状态条+逐镜计数收在顶部全宽区，图片/逐镜矩阵吃满宽度 */}
      <div className="min-h-0 flex-1 overflow-auto max-lg:max-h-none max-md:pb-20">
        <div className="px-3 pt-3 lg:px-5">
          {hasHtml && !hasShots && !d.task ? (
            <div className="rounded-2xl border border-line bg-card px-4 py-3 text-[13px] text-ink2 shadow-card">HTML 已写入，可以先预览；成片将在渲染完成后显示。</div>
          ) : (
            <div className="rounded-2xl border border-line bg-card p-3.5 shadow-card">
              <PendingStatus d={d} job={job} />
              <div className="mt-2.5"><PendingCounts d={d} /></div>
            </div>
          )}
          {d.task_stale && (
            <div className="mt-2 flex items-start gap-1.5 rounded-xl border border-warn/30 bg-warns px-3 py-2 text-[11.5px] leading-4 text-warnd">
              <Icon name="alert" size={12} className="mt-0.5 shrink-0" />
              <span>任务长时间未更新（可能随后端重启中断了）——进度会停在这里；可在对话里让 Agent 重试 {job}</span>
            </div>
          )}
        </div>
        {/* 逐镜生成矩阵 / 设计稿（一镜生成完，它的视频马上出现） */}
        <div className="p-4 pt-3 lg:p-5 lg:pt-4">
          <div className="mb-3.5">
            <SegmentedTabs
              size="sm"
              tabs={pendingTabs}
              value={ptab}
              onChange={(k) => setPtab(k)}
              counts={{ shots: d.shots?.length || 0 }}
            />
          </div>
          {ptab === "canvas" && (
            <Empty icon="code" title="画布编辑器已全屏打开" desc="点「退出全屏」或按 Esc 返回" />
          )}
          {ptab === "html" && <Suspense fallback={<PreviewLoading />}><HtmlTimelinePreview job={job} className="h-[min(72vh,800px)] min-h-[380px]" /></Suspense>}
          {ptab === "design" && <DesignPanel d={d} job={job} />}
          {ptab === "shots" && (<>

          {!gen && genState === "loading" && (
            <div role="status" className="mb-3 flex items-center gap-2 text-[12px] text-ink3"><Spinner size={12} />正在读取图片规格与镜头参考信息…</div>
          )}
          {!gen && genState === "failed" && (
            <div className="mb-3"><ErrorBox text="图片规格与镜头参考信息读取失败，逐镜进度仍可查看。" onRetry={reload} /></div>
          )}
          {gen?.images?.length > 0 && (
            <div className="mb-5">
              <div className="mb-1.5 flex items-center gap-2">
                <Icon name="image" size={15} className="text-ink4" />
                <span className="text-[14px] font-medium text-ink">图片规格</span>
                <span className="rounded bg-raise px-1.5 font-mono text-[10px] text-ink4">
                  {(d.images_status || []).filter((x: any) => x.status === "done").length}/{gen.images.length}
                </span>
                <span className="text-[11px] text-ink4">先图后段：点开看生图提示词/参考图</span>
              </div>
              <ImagesPanel images={gen.images} status={imgStatusMap} />
            </div>
          )}
          {d.shots?.length ? (
            /* 横屏单：16:9 卡在 150px 列里只剩 84px 高，看不清——列宽按画幅放大。
               手机竖屏一列只放得下 2 张太占屏（要滑很久），窄屏收到 88px 一行 3-4 张，sm 以上恢复原列宽 */
            <div className={`grid gap-2.5 ${d.shots.some((s: any) => shotLandscape(s.ar, landscape))
              ? "grid-cols-[repeat(auto-fill,minmax(200px,1fr))] sm:grid-cols-[repeat(auto-fill,minmax(300px,1fr))]"
              : "grid-cols-[repeat(auto-fill,minmax(88px,1fr))] sm:grid-cols-[repeat(auto-fill,minmax(150px,1fr))]"}`}>
              {d.shots.map((s: any) => (
                <div key={s.id} className="group/shot relative">
                  <PendingShotCell s={s} gen={gen} landscape={shotLandscape(s.ar, landscape)} onOpen={() => setOpenId(s.id)} />
                  <ShotActions job={job} id={s.id} kind={s.kind === "broll" ? "B-roll" : "A-roll"}
                    stillUrl={s.video ? mediaUrl(s.video) : undefined} />
                </div>
              ))}
            </div>
          ) : (
            <Empty icon="film" title="还没有镜头清单"
              desc="Agent 写好工单画布文件后，逐镜生成状态会出现在这里" />
          )}
          </>)}
        </div>
      </div>
      {/* 镜头浮卡（pending 版）：没生成也有提示词+参考图；已生的带视频 */}
      {openShot && (() => (
        <ShotModal
          id={openShot.id} tag={openShot.kind === "broll" ? "B-roll" : "A-roll"}
          tagTone={openShot.kind === "broll" ? "warn" : "info"}
          text={openShot.text}
          dur={openShot.seconds != null ? fmtDur(openShot.seconds) : undefined}
          error={openShot.status === "failed" ? openShot.error || undefined : undefined}
          stillUrl={openShot.video ? mediaUrl(openShot.video) : undefined}
          rawClip={openShot.video || undefined}
          gen={openGen || {}}
          genState={genState}
          landscape={shotLandscape(openShot.ar, landscape)}
          modelLine={takeModelLine(openShot, true)}
          onClose={() => setOpenId(null)} />
      ))()}
      {/* 画布编辑器全屏浮层（与成品页同口径） */}
      {ptab === "canvas" && (
        <div className="fixed inset-0 z-50 flex flex-col bg-card pb-[env(safe-area-inset-bottom)] pt-[env(safe-area-inset-top)]">
          <Suspense fallback={<div className="flex flex-1 items-center justify-center text-[13px] text-ink4"><Spinner size={14} className="mr-2" />加载画布编辑器…</div>}>
            <CanvasEditor job={job} onSaved={reload} onClose={() => setPtab(hasShots ? "shots" : "design")}
              readOnly={memberReadOnly ? MEMBER_READONLY_REASON : undefined} />
          </Suspense>
        </div>
      )}
    </div>
  );
}


function ImageModal({ im, onClose }: { im: any; onClose: () => void }) {
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [onClose]);
  const kindLabel = { persona: "人设", scene: "场景", prop: "道具" }[im.kind as string] || im.kind;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 px-3 pb-[max(12px,env(safe-area-inset-bottom))] pt-[max(12px,env(safe-area-inset-top))] sm:p-4" onClick={onClose}>
      <div className="max-h-[calc(100dvh-24px)] w-[min(860px,100%)] overflow-auto rounded-xl border border-line bg-card shadow-card sm:max-h-full xl:w-[min(1240px,94vw)]"
        onClick={(e) => e.stopPropagation()}>
        <div className="sticky top-0 z-10 flex items-center gap-2 border-b border-line bg-card px-4 py-3">
          <span className="font-mono text-[14px] font-medium text-ink">{im.name}</span>
          <Tag tone="info">{kindLabel}</Tag>
          {im.file ? <span className="text-[11px] text-ink4">已入库</span>
            : <span className="rounded bg-raise px-1.5 py-px text-[11px] text-ink4">未生成</span>}
          <IconButton icon="close" label="关闭" onClick={onClose} className="ml-auto" />
        </div>
        <div className="space-y-4 p-4">
          <div className="flex gap-4 max-md:flex-col">
            {im.file ? (
              <img src={mediaUrl(im.file)} alt={im.name}
                className="w-[240px] xl:w-[300px] shrink-0 rounded-lg bg-raise/60 object-contain max-md:w-full" />
            ) : (
              <div className="flex aspect-[9/16] w-[240px] xl:w-[300px] shrink-0 items-center justify-center rounded-lg bg-raise/60 text-[12px] text-ink4 max-md:w-full">
                <div className="flex flex-col items-center gap-2">
                  <Icon name="image" size={22} />
                  <span>还没生成（入库后这里显成图）</span>
                </div>
              </div>
            )}
            <div className="min-w-0 flex-1 space-y-3">
              <div>
                <div className="mb-1.5 flex items-center gap-2">
                  <span className="text-[12px] font-medium text-ink3">生图提示词</span>
                  {im.prompt && <CopyButton text={im.prompt} label="复制提示词" className="ml-auto" />}
                </div>
                {im.prompt ? (
                  <pre className="max-h-48 xl:max-h-[420px] overflow-auto whitespace-pre-wrap rounded-lg border border-line bg-raise/50 p-2.5 font-mono text-[11px] leading-4.5 text-ink3">{im.prompt}</pre>
                ) : (
                  <div className="rounded-lg border border-dashed border-line2 px-3 py-2 text-[12px] text-ink4">无提示词（资产直引图）</div>
                )}
              </div>
              <RefThumbs refs={im.refs} emptyHint="该图在画布文件里没有参考图（直引上传资产）" />
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

function ImagesPanel({ images, status }: { images: any[]; status?: Record<string, any> }) {
  const [open, setOpen] = useState<string | null>(null);
  if (!images.length) {
    return <Empty icon="image" title="没有图片规格" desc="画布文件 images=[...] 里的人设/场景/道具图会出现在这里" />;
  }
  const cur = images.find((x) => x.name === open);
  const kindLabel = (k: string) => ({ persona: "人设", scene: "场景", prop: "道具" }[k] || k);


  const ST: Record<string, { label: string; cls: string }> = {
    done: { label: "已生成", cls: "text-okd" },
    running: { label: "生成中", cls: "text-warnd" },
    blocked: { label: "等待依赖", cls: "text-ink4" },
    failed: { label: "失败", cls: "text-badd" },
    pending: { label: "未生成", cls: "text-ink4" },
  };
  return (
    <div>
      <div className="grid grid-cols-[repeat(auto-fill,minmax(92px,1fr))] gap-2.5 sm:grid-cols-[repeat(auto-fill,minmax(160px,1fr))]">
        {images.map((im) => {
          const st = status?.[im.name];
          const s = st?.status || (im.file ? "done" : "pending");
          const file = im.file || st?.file || null;
          const meta = ST[s] || ST.pending;
          /* 错误分类：审核拒绝等常见错误拦成人话 + 下一步提示 */
          const err = s === "failed" ? classifyGenError(st?.error)
            : s === "blocked" && st?.error ? classifyBlocked(st.error) : null;
          const failedLike = s === "failed" || (s === "blocked" && !!err);
          const label = failedLike && s === "blocked" ? "依赖失败" : meta.label;
          return (
          <button key={im.name} onClick={() => setOpen(im.name)}
            title="点开浮卡：大图 + 生图提示词 + 参考图"
            className={`group block w-full overflow-hidden rounded-[14px] border bg-card text-left shadow-card transition-all duration-200 hover:-translate-y-0.5 hover:border-acc/50 hover:shadow-lift ${
              failedLike ? "border-bad/35" : s === "running" ? "border-warn/45" : "border-line"}`}>
            <div className="relative aspect-[9/16] w-full overflow-hidden bg-stage">
              {file ? (
                <FadeImage src={mediaUrl(file)} alt={im.name} loading="lazy" decoding="async"
                  className="h-full w-full object-cover transition-transform duration-500 ease-[cubic-bezier(0.22,1,0.36,1)] group-hover:scale-[1.03]" />
              ) : s === "running" ? (
                <div className="flex h-full w-full flex-col items-center justify-center gap-2 bg-raise/90 text-ink4">
                  <Spinner size={20} />
                  <span className="text-[11px]">{meta.label}</span>
                </div>
              ) : (
                <div className="flex h-full w-full flex-col items-center justify-center gap-2 bg-raise/90 text-ink4">
                  <Icon name={failedLike ? "alert" : s === "blocked" ? "clock" : "image"} size={20}
                    className={failedLike ? "text-bad" : s === "blocked" ? "text-violet" : ""} />
                  <span className="text-[11px]">{label}</span>
                  {s === "blocked" && !err && <span className="text-[10px] text-ink4/70">依赖图就绪后自动开跑</span>}
                </div>
              )}
              <span className="absolute left-1.5 top-1.5 flex max-w-[calc(100%-12px)] items-center gap-1">
                <span className="min-w-0 truncate rounded-md bg-black/52 px-1.5 py-px font-mono text-[10px] font-medium text-white ring-1 ring-inset ring-white/15 backdrop-blur-md">{im.name}</span>
                <span className="hidden shrink-0 sm:inline"><Tag tone="info">{kindLabel(im.kind)}</Tag></span>
              </span>
              {status && s !== "pending" && (
                <span className={`absolute bottom-1.5 right-1.5 rounded-md bg-black/58 px-1.5 py-px text-[10px] font-medium backdrop-blur-md ${failedLike ? "text-badd" : meta.cls}`}>{label}</span>
              )}
            </div>
            {/* 固定占位：提示词/错误各限两行，全网格等高 */}
            <div className="h-[84px] overflow-hidden">
              <div className="line-clamp-2 px-2 pt-1.5 text-[11px] leading-4 text-ink3" title={im.prompt || undefined}>{im.prompt}</div>
              <div className="mt-0.5 px-2 text-[10px] leading-4 text-badd" title={failedLike && st?.error ? st.error : undefined}>
                {failedLike && st?.error && (err && err.kind !== "generic"
                  ? <>
                      <span className="font-medium">{err.label}</span>
                      <div className="line-clamp-2 text-ink4">{err.hint}</div>
                    </>
                  : <span className="line-clamp-2">{st.error.slice(0, 80)}</span>)}
              </div>
            </div>
          </button>
          );
        })}
      </div>
      {cur && <ImageModal im={cur} onClose={() => setOpen(null)} />}
    </div>
  );
}


function TakeCard({ t, picking, onPick, lg, landscape }: { t: any; picking: string; onPick?: () => void; lg?: boolean; landscape?: boolean }) {
  const key = `${t.slot || ""}/${t.tid}`;
  const takePoster = t.file ? posterUrl(t.file, 360) : undefined;

  const h = lg ? "h-64 max-md:h-40" : "h-40";            // 拼版/视频统一高度（浮卡内用大号；手机缩小）
  const vw = lg ? "w-[144px] max-md:w-[90px]" : "w-[90px]"; // 右侧视频宽度（9:16）
  const boardH = landscape ? "h-24 max-md:h-16" : h;    // 横屏卡的拼版顶条高度
  const badges = (
    <>
      {t.active && <span className="absolute left-1.5 top-1.5 rounded-md bg-ok/92 px-1.5 py-0.5 text-[9.5px] font-semibold text-white shadow-xs backdrop-blur-xs">已采用</span>}
      {t.seed != null && (
        <span className="absolute right-1.5 top-1.5 rounded-md bg-black/52 px-1.5 py-0.5 font-mono text-[9.5px] text-white/90 ring-1 ring-inset ring-white/15 backdrop-blur-md" title={`seed ${t.seed}`}>
          {t.seed}
        </span>
      )}
    </>
  );
  const boardBox = (fill: string) => (
    <div className={`relative flex ${boardH} min-w-0 items-center justify-center overflow-hidden rounded-lg bg-raise/40 ${fill}`}>
      {t.board ? (
        <img src={mediaUrl(t.board)} alt={`候选 ${t.tid}`} className="max-h-full max-w-full rounded bg-raise/60 object-contain" />
      ) : (
        <div className="flex h-full w-full items-center justify-center rounded bg-raise/60 text-[10px] text-ink4">无预览</div>
      )}
      {badges}
    </div>
  );
  const renderTakeVideo = (cls: string) =>
    lg ? (
      <video src={mediaUrl(t.file)} poster={takePoster} controls playsInline preload="metadata" className={cls} />
    ) : (
      <Video src={mediaUrl(t.file)} poster={takePoster} controls className={cls} />
    );
  return (
    <div className={`w-fit max-md:w-full xl:w-full overflow-hidden rounded-xl border transition-all ${t.active ? "border-ok/55 bg-oks/20 shadow-card ring-1 ring-ok/15" : "border-line bg-card shadow-card hover:border-line2"}`}>
      {landscape ? (
        /* 横屏（16:9 素材）：拼版通栏顶条 + 全宽 16:9 视频 */
        <div className="flex flex-col gap-1.5 p-1.5">
          {boardBox("w-full")}
          {t.file ? (
            renderTakeVideo("aspect-video w-full rounded-lg bg-stage")
          ) : (
            <div className="flex aspect-video w-full items-center justify-center rounded-lg bg-raise/60 text-[10px] text-ink4">无视频</div>
          )}
        </div>
      ) : (
        <div className="flex items-start gap-2 p-1.5 pb-0">
          {boardBox("flex-1")}
          {t.file ? (
            renderTakeVideo(`${h} ${vw} shrink-0 rounded-lg bg-stage`)
          ) : (
            <div className={`flex ${h} ${vw} shrink-0 items-center justify-center rounded-lg bg-raise/60 text-[10px] text-ink4`}>无视频</div>
          )}
        </div>
      )}
      {/* 下排：tid + 采纳；再下一行灰字是这张卡实际下单的模型与 LoRA */}
      <div className="flex items-center justify-between gap-1 px-2 pt-2">
        <span className="truncate font-mono text-[10px] text-ink4" title={t.tid}>{String(t.tid).slice(0, 10)}</span>
        {!t.active && onPick && (
          <Button variant="primary" size="sm" className="h-6 shrink-0 px-2 text-[11px]" disabled={!!picking} onClick={onPick}>
            {picking === key ? "采纳中" : "采纳"}
          </Button>
        )}
      </div>
      {takeModelLine(t, true) && (
        <div className="truncate px-2 pb-1.5 pt-0.5 text-[10px] leading-4 text-ink4" title="这张卡下单时实际用的生成模型与 LoRA（快照，不随画布改动）">
          {takeModelLine(t, true)}
        </div>
      )}
    </div>
  );
}

function ShotCard({ id, dur, text, rawClip, stillUrl, playing, takes, genState, landscape, onOpen }: {
  id: string; dur?: string; text?: string; rawClip?: string;
  stillUrl?: string; playing?: boolean; takes?: any; genState?: string; landscape?: boolean; onOpen: () => void;
}) {
  const activeTake = takes?.takes?.find((t: any) => t.active);
  /* 卡面缩略：优先服务端并发抽帧首帧图（零视频 Range 排队）；抽帧失败或缺失时再退回视频首帧 */
  const thumbRel = activeTake?.file || rawClip || "";
  const thumbSrc = activeTake?.file ? mediaUrl(activeTake.file) : stillUrl;
  const posterSrc = thumbRel ? posterUrl(thumbRel, 320) : "";
  const [noPoster, setNoPoster] = useState(false);
  useEffect(() => { setNoPoster(false); }, [thumbRel]);

  const gen = genState === "running" || genState === "blocked" || genState === "failed";

  return (
    <button onClick={onOpen} title={gen ? "该镜正在重抽：卡面视频为上一版，点开看进度/候选卡" : "点开浮卡：大图播放 + 提示词 + 候选卡"}
      className={`group/sc block w-full overflow-hidden rounded-[14px] border bg-card text-left shadow-card transition-all duration-200 hover:-translate-y-0.5 hover:shadow-lift ${
        genState === "failed" ? "border-bad/40"
          : genState === "running" || genState === "blocked" ? "border-warn/50"
          : playing ? "border-acc ring-2 ring-acc/20" : "border-line hover:border-acc/45"}`}>
      <div className={`relative w-full overflow-hidden bg-stage ${landscape ? "aspect-video" : "aspect-[9/16]"}`}>
        {posterSrc && !noPoster ? (
          <>
            <img src={posterSrc} alt="" aria-hidden loading="lazy" decoding="async"
              className="pointer-events-none absolute inset-0 h-full w-full scale-125 object-cover opacity-45 blur-lg saturate-150" />
            <FadeImage src={posterSrc} alt="" loading="lazy" decoding="async"
              onError={() => setNoPoster(true)}
              className={`relative z-[1] h-full w-full object-contain transition-transform duration-500 ease-[cubic-bezier(0.22,1,0.36,1)] group-hover/sc:scale-[1.03] ${gen ? "opacity-35" : ""}`} />
          </>
        ) : thumbSrc ? (
          <Video src={thumbSrc} muted
            className={`relative z-[1] h-full w-full object-contain ${gen ? "opacity-35" : ""}`} />
        ) : (
          <div className="flex h-full flex-col items-center justify-center gap-1.5 bg-raise/90 text-ink4">
            <Icon name="film" size={18} className="opacity-50" />
            <span className="text-[11px]">无片段</span>
          </div>
        )}
        <span aria-hidden className="pointer-events-none absolute inset-x-0 top-0 z-[2] h-9 bg-gradient-to-b from-black/28 to-transparent" />
        <span aria-hidden className="pointer-events-none absolute inset-x-0 bottom-0 z-[2] h-10 bg-gradient-to-t from-black/38 to-transparent" />
        {gen && (
          <div className="absolute inset-0 z-[4] flex flex-col items-center justify-center gap-1.5 bg-black/72 backdrop-blur-xs">
            {genState === "failed" ? <Icon name="alert" size={18} className="text-bad" />
              : genState === "blocked" ? <Icon name="clock" size={18} className="text-violet" />
              : <Spinner size={18} />}
            <span className={`text-[11px] ${genState === "failed" ? "text-badd" : "text-white/85"}`}>
              {genState === "failed" ? "重抽失败" : genState === "blocked" ? "等待依赖" : "生成中"}
            </span>
          </div>
        )}
        <span className="absolute left-1.5 top-1.5 z-[3] rounded-md bg-black/48 px-1.5 py-px font-mono text-[10px] font-medium leading-4 text-white ring-1 ring-inset ring-white/15 backdrop-blur-md">{id}</span>
        {dur && <span className="absolute right-1.5 top-1.5 z-[3] rounded-md bg-black/48 px-1.5 py-px font-mono text-[10px] leading-4 text-white/92 ring-1 ring-inset ring-white/15 backdrop-blur-md">{dur}</span>}
        {takes?.takes?.length > 1 && (
          <span className="absolute bottom-1.5 right-1.5 z-[3] rounded-md bg-black/52 px-1.5 py-px font-mono text-[10px] leading-4 text-white/95 ring-1 ring-inset ring-white/15 backdrop-blur-md">{takes.takes.length} 候选</span>
        )}
        {playing && <span className="absolute inset-x-0 bottom-0 z-[4] bg-acc/92 py-0.5 text-center text-[9.5px] font-semibold leading-4 text-white backdrop-blur-xs">播放中</span>}
      </div>
      {text && <div className="line-clamp-2 px-2.5 py-2 text-[11.5px] leading-[1.45] text-ink2" title={text}>{text}</div>}
    </button>
  );
}


function ShotModal({ id, tag, tagTone, dur, text, stillUrl, rawClip, locate, locateTitle,
                    takes, gen, genState, picking, onPick, onLocate, onClose, redraw, landscape, error, modelLine }: {
  id: string; tag: string; tagTone: "info" | "warn"; dur?: string; text?: string;
  stillUrl?: string; rawClip?: string; locate?: string; locateTitle?: string;
  takes?: any; gen?: any; genState?: GenState; picking?: string; onPick?: (slot: string, tid: string) => void;
  onLocate?: () => void; onClose: () => void; redraw?: string; landscape?: boolean; error?: string;
  /** 没有采纳卡（进行中工单）时，台账最近一次下单的模型/LoRA */
  modelLine?: string;
}) {
  const activeTake = takes?.takes?.find((t: any) => t.active);
  const takePrompt: string = activeTake?.prompt || takes?.takes?.[0]?.prompt || "";
  const prompt: string = takePrompt || gen?.full_prompt || gen?.prompt || gen?.action || "";
  const promptHint = genState === "loading" ? "正在读取该镜头的画布提示词…"
    : genState === "failed" ? "画布提示词读取失败，刷新页面重试"
      : genState === "none" ? "工单没有可读的画布文件，查不到该镜头的提示词"
        : "该镜头没有抽卡记录，画布文件里也没有提示词";
  /* 参考图一条都没有时给原因：本块为空会整段不渲染，不说清就成了「参考图莫名不见了」 */
  const refHint = genState === "failed" ? "参考图没取到：生成信息加载失败，刷新页面重试"
    : genState === "none" ? "工单没有可读的画布文件，查不到这镜的参考图"
      : genState === "loading" ? "参考图加载中…"
        : "该镜头在画布文件里没有参考图";
  /* 主播放器：优先采纳卡片段（不用拼版当预览图，让视频自己出首帧） */
  const mainSrc = activeTake?.file ? mediaUrl(activeTake.file) : stillUrl;
  const mainRel = activeTake?.file || rawClip || "";
  const mainPoster = mainRel ? posterUrl(mainRel, 640) : undefined;
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [onClose]);
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/48 px-3 pb-[max(12px,env(safe-area-inset-bottom))] pt-[max(12px,env(safe-area-inset-top))] backdrop-blur-sm sm:p-4" onClick={onClose}>
      {/* 横屏适配：宽屏把浮卡拉宽用满横向空间——视频加大、提示词不内滚、
          候选卡多列排布（见 TakeCard），竖屏/手机保持原 920 单列口径 */}
      <div className="pop-in max-h-[calc(100dvh-24px)] w-[min(920px,100%)] overflow-auto rounded-2xl border border-line bg-card shadow-pop sm:max-h-[90dvh] xl:w-[min(1360px,94vw)] 2xl:w-[min(1720px,96vw)]"
        onClick={(e) => e.stopPropagation()}>
        {/* 头：镜头号 + 元信息 + 关闭 */}
        <div className="glass-bar sticky top-0 z-10 flex items-center gap-2 border-b border-line px-4 py-3">
          <span className="font-mono text-[14px] font-medium text-ink">{id}</span>
          <Tag tone={tagTone}>{tag}</Tag>
          {redraw === "running" && <Tag tone="warn">重抽中 · 以下为上一版</Tag>}
          {redraw === "blocked" && <Tag tone="warn">等待依赖 · 以下为上一版</Tag>}
          {redraw === "failed" && <Tag tone="bad">重抽失败 · 以下为上一版</Tag>}
          {dur && <span className="font-mono text-[11px] text-ink4">{dur}</span>}
          {activeTake && <span className="font-mono text-[11px] text-ink4" title="已采用卡">采用 {String(activeTake.tid).slice(0, 8)}</span>}
          {activeTake && takeModelLine(activeTake, true) && (
            <span className="hidden min-w-0 truncate text-[11px] text-ink4 sm:inline"
              title={`采用卡下单时实际用的生成模型与 LoRA：${takeModelLine(activeTake, true)}`}>
              {takeModelLine(activeTake, true)}
            </span>
          )}
          {!activeTake && modelLine && (
            <span className="hidden min-w-0 truncate text-[11px] text-ink4 sm:inline"
              title={`最近一次下单实际用的生成模型与 LoRA：${modelLine}`}>
              {modelLine}
            </span>
          )}
          {takes?.takes?.length > 1 && (
            <span className="rounded bg-raise px-1 font-mono text-[10px] text-ink4">{takes.takes.length} 候选</span>
          )}
          <IconButton icon="close" label="关闭" onClick={onClose} className="ml-auto" />
        </div>
        <div className="space-y-4 p-4">
          {/* 大图播放器 + 信息 */}
          <div className="flex gap-4 max-md:flex-col">
            {mainSrc ? (
              <video src={mainSrc} poster={mainPoster} controls playsInline preload="metadata"
                className={
                  (landscape
                    ? "aspect-video w-[420px] xl:w-[560px] 2xl:w-[640px]"
                    : "aspect-[9/16] w-[240px] xl:w-[300px] 2xl:w-[340px]")
                  + " self-start shrink-0 rounded-xl bg-stage shadow-card ring-1 ring-line max-md:mx-auto max-md:w-auto max-md:max-h-[36vh] max-md:max-w-full"} />
            ) : (
              <div className={`flex ${landscape ? "aspect-video w-[420px] xl:w-[560px] 2xl:w-[640px]" : "aspect-[9/16] w-[240px] xl:w-[300px] 2xl:w-[340px]"} self-start shrink-0 items-center justify-center rounded-xl bg-raise/60 text-[12px] text-ink4 max-md:mx-auto max-md:w-auto max-md:max-h-[36vh] max-md:max-w-full`}>无片段</div>
            )}
            <div className="min-w-0 flex-1 space-y-3">
              {text && <p className="text-[13px] leading-5.5 text-ink2">{text}</p>}
              {error && (() => {
                const e = classifyGenError(error);
                return (
                  <div className="rounded-lg border border-bad/30 bg-bads px-3 py-2" title={error}>
                    <div className="flex items-center gap-1.5 text-[12px] font-medium text-badd">
                      <Icon name="alert" size={13} />{e.label}
                    </div>
                    {e.hint && <div className="mt-0.5 text-[11px] leading-4 text-ink3">{e.hint}</div>}
                    <div className="mt-1 line-clamp-4 break-all font-mono text-[10px] leading-4 text-ink4">{error}</div>
                  </div>
                );
              })()}
              <div>
                <div className="mb-1.5 flex items-center gap-2">
                  <span className="text-[12px] font-medium text-ink3">提示词</span>
                  <span className="text-[11px] text-ink4">{activeTake ? `采用卡 ${String(activeTake.tid).slice(0, 8)}` : "生成时将使用（画布文件现算）"}</span>
                  {prompt && <CopyButton text={prompt} label="复制提示词" className="ml-auto" />}
                </div>
                {prompt ? (
                  <pre className="max-h-48 xl:max-h-[420px] overflow-auto whitespace-pre-wrap rounded-xl border border-line bg-raise/55 p-3 font-mono text-[11.5px] leading-5 text-ink2">{prompt}</pre>
                ) : (
                  <div className="rounded-lg border border-dashed border-line2 px-3 py-2 text-[12px] text-ink4">{promptHint}</div>
                )}
              </div>
              {activeTake?.video_refs != null && activeTake.video_refs.length > 0 && (
                <div className="text-[11px] text-ink4">视频引用来自采用卡的下单记录</div>
              )}
              {activeTake && activeTake.video_refs == null && gen?.video_refs?.length > 0 && (
                <div className="text-[11px] text-ink4">视频引用来自当前画布；该卡没有保存引用窗口快照</div>
              )}
              <RefThumbs refs={mediaRefsOf(gen, activeTake?.video_refs)} emptyHint={refHint} />
              <div className="flex flex-wrap gap-2">
                {onLocate && locate && (
                  <Button variant="secondary" size="sm" icon="clock" onClick={onLocate} title={locateTitle}>{locate}</Button>
                )}
              </div>
            </div>
          </div>
          {/* 候选卡（大号；点「采纳」换采用卡） */}
          {takes && takes.takes.length > 0 && (
            <div>
              <div className="mb-1.5 flex items-center gap-2">
                <span className="text-[12px] font-medium text-ink3">候选卡</span>
                {onPick && <span className="text-[11px] text-ink4">点「采纳」更换采用卡（需重新渲染后生效）</span>}
              </div>
              {/* 宽屏下候选卡改网格多列，用满浮卡宽度、砍纵向滚动 */}
              <div className="flex flex-wrap gap-2 xl:grid xl:grid-cols-2 xl:gap-3 2xl:grid-cols-3">
                {takes.takes.map((t: any) => (
                  <TakeCard key={t.tid} t={t} lg landscape={shotLandscape(t.ar, landscape)} picking={picking || ""} onPick={() => onPick?.(takes.slot, t.tid)} />
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}


function ShotActions({ job, id, kind, t0, t1, stillUrl }: {
  job: string; id: string; kind: "A-roll" | "B-roll" | "动画";
  t0?: number; t1?: number; stillUrl?: string;
}) {
  const mobile = !isDesktopLayout();
  const ref = () => shotRef(job, id, kind,
    t0 != null ? t0 : undefined, (t1 != null && t1 > (t0 ?? 0)) ? t1 : undefined, stillUrl);
  return (
    <div className="pointer-events-none absolute inset-0 z-10">
      {/* 移动端：发送常驻 */}
      <button
        onClick={(e) => { e.stopPropagation(); bus.insertRef(ref()); }}
        className={`pointer-events-auto absolute right-1 top-1 h-8 w-8 items-center justify-center rounded-full bg-black/60 text-[11px] font-medium text-white transition active:scale-95 ${mobile ? "flex" : "hidden"}`}
        aria-label={`引用镜头 ${id} 到助手对话`}
        title="发送到助手对话（引用文本插入输入框）">
        <Icon name="chat" size={12} />
      </button>
      {/* 桌面：hover 出「引用」 */}
      <div className={`pointer-events-auto absolute inset-x-1.5 bottom-1.5 opacity-0 transition-opacity duration-150 group-hover/shot:opacity-100 ${mobile ? "hidden" : "block"}`}>
        <button
          onClick={(e) => { e.stopPropagation(); bus.insertRef(ref()); }}
          className="h-6 w-full truncate rounded-lg bg-black/58 text-center text-[10.5px] font-medium leading-none text-white ring-1 ring-inset ring-white/20 backdrop-blur-md transition hover:bg-acc"
          title="把该镜头作为引用文本插入助手对话输入框">
          引用
        </button>
      </div>
    </div>
  );
}

function StoryboardPanel({ shots, bshots, shotStarts, shotAt, takesBySlot, expanded, setExpanded,
                          onSeek, overlayForB, brollTl, activeId, job, reload, gen, genState, redraw, landscape }: {
  shots: Shot[]; bshots: BShot[]; shotStarts: number[]; shotAt: number;
  takesBySlot: Record<string, any>; expanded: string | null; setExpanded: (id: string | null) => void;
  onSeek: (t: number) => void;
  overlayForB: (b: BShot) => { start: number; end: number } | null;
  brollTl: Record<string, { start: number; end: number }>; activeId: string | null;
  job: string; reload: () => void; gen?: any; genState?: GenState; redraw?: any; landscape?: boolean;
}) {
  const memberReadOnly = !useSubPermission("jobs", true);
  const [picking, setPicking] = useState<string>("");
  const rowRefs = useRef<Record<string, HTMLDivElement | null>>({});
  /* 重抽卡：镜头 id → 最新 attempt 状态（后端 redraw.shots），卡面叠生成中样式 */
  const redrawShots: Record<string, string> = redraw?.shots || {};
  /* 播放到某镜头 → 行自动滚入视野（nearest，不打断用户手动滚动） */
  useEffect(() => {
    if (!isDesktopLayout() || shotAt < 0 || !shots[shotAt]) return;
    rowRefs.current[shots[shotAt].id]?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [shotAt, shots]);

  async function pick(slot: string, tid: string) {
    if (memberReadOnly) { bus.toast(MEMBER_READONLY_REASON); return; }
    setPicking(`${slot}/${tid}`);
    try {
      await api("/api/pick", { method: "POST", body: JSON.stringify({ job, slot, tid }) });
      reload();

      bus.toast(`已采纳 ${slot} 新卡（需重新渲染后生效）`, {
        label: "发送渲染",
        fn: () => bus.sendNow({ text: `${ctxRefText(job)} 重新渲染成片（${slot} 已更换采用卡，渲染后新卡生效）。` }),
      });
    }
    finally { setPicking(""); }
  }
  const toggle = (id: string) => setExpanded(expanded === id ? null : id);

  return (
    <div className="space-y-4">
      {shots.length > 0 && (
        <div>
          <div className="mb-1.5 flex items-center gap-2">
            <span className="text-[12px] font-medium text-ink3">
              {shots.some((s) => s.kind === "empty") ? "主时间轴镜头" : "A-roll 口播"}
            </span>
            <span className="rounded bg-raise px-1.5 font-mono text-[10px] text-ink4">{shots.length}</span>
          </div>
          {/* 卡片减半：列数按容器宽度自适应（auto-fill），宽时约 8 列；
              横屏单：16:9 卡更扁，最小列宽加大（最多 4 列）避免 160×90 看不清；
              手机竖屏收到 84px，一行 3-4 张（sm 以上恢复原列宽） */}
          <div className={`grid gap-2 ${landscape
            ? "grid-cols-[repeat(auto-fill,minmax(180px,1fr))] sm:grid-cols-[repeat(auto-fill,minmax(260px,1fr))]"
            : "grid-cols-[repeat(auto-fill,minmax(84px,1fr))] sm:grid-cols-[repeat(auto-fill,minmax(130px,1fr))]"}`}>
            {shots.map((s, i) => (
              <div key={s.id} ref={(el) => { rowRefs.current[s.id] = el; }}
                className="group/shot relative">
                <ShotCard
                  id={s.id}
                  dur={s.duration_s ? `${s.duration_s.toFixed(1)}s` : undefined}
                  text={s.text}
                  rawClip={s.clip || undefined}
                  stillUrl={s.clip ? mediaUrl(s.clip) : undefined}
                  playing={i === shotAt}
                  takes={takesBySlot[s.id]}
                  genState={redrawShots[s.id]}
                  landscape={shotLandscape(s.ar, landscape)}
                  onOpen={() => toggle(s.id)} />
                <ShotActions job={job} id={s.id} kind={shotKindTag(s.kind)}
                  t0={shotStarts[i]}
                  t1={s.duration_s ? shotStarts[i] + s.duration_s : undefined}
                  stillUrl={s.clip ? mediaUrl(s.clip) : undefined} />
              </div>
            ))}
          </div>
        </div>
      )}

      {bshots.length > 0 && (
        <div>
          <div className="mb-1.5 flex items-center gap-2">
            <span className="text-[12px] font-medium text-ink3">B-roll 插片</span>
            <span className="rounded bg-raise px-1.5 font-mono text-[10px] text-ink4">{bshots.length}</span>
            <span className="text-[11px] text-ink4">
              {Object.keys(brollTl).length > 0
                ? <>其中 {Object.keys(brollTl).length} 镜为叙事镜，<b className="text-ink3">占主时间轴</b>（无对白，不是叠窗）
                  {Object.keys(brollTl).length < bshots.length && <> · 其余 {bshots.length - Object.keys(brollTl).length} 镜以叠窗出现在口播上</>}</>
                : "不占主时间轴 · 以叠窗出现在口播上"}
            </span>
          </div>
          <div className={`grid gap-2 ${landscape
            ? "grid-cols-[repeat(auto-fill,minmax(180px,1fr))] sm:grid-cols-[repeat(auto-fill,minmax(260px,1fr))]"
            : "grid-cols-[repeat(auto-fill,minmax(84px,1fr))] sm:grid-cols-[repeat(auto-fill,minmax(130px,1fr))]"}`}>
            {bshots.map((b) => {
              const ov = overlayForB(b);
              const bt = brollTl[b.id];
              /* 抽卡/换卡链路挂 vault slot 名（纯叠窗写法事件 id ≠ slot 名） */
              const slot = b.slot || b.id;
              return (
                <div key={b.id} className="group/shot relative">
                  <ShotCard
                    id={b.id}
                    dur={b.duration_s ? `${b.duration_s.toFixed(1)}s` : undefined}
                    text={b.action}
                    rawClip={b.clip || undefined}
                    stillUrl={b.clip ? mediaUrl(b.clip) : undefined}
                    takes={takesBySlot[slot]}
                    playing={activeId === b.id}
                    genState={redrawShots[slot]}
                    landscape={shotLandscape(b.ar, landscape)}
                    onOpen={() => toggle(b.id)} />
                  <ShotActions job={job} id={slot} kind="B-roll"
                    t0={ov?.start ?? bt?.start} t1={ov ? ov.end : bt?.end}
                    stillUrl={b.clip ? mediaUrl(b.clip) : undefined} />
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* 镜头浮卡：点分镜卡 / 时间轴 A/B 块弹出（expanded 即当前选中的镜头号） */}
      {expanded && (() => {
        const s = shots.find((x) => x.id === expanded);
        const b = bshots.find((x) => x.id === expanded);
        const item: any = s || b;
        if (!item) return null;
        const ov = b ? overlayForB(b) : null;
        const bt = b ? brollTl[b.id] : undefined;
        const idx = s ? shots.indexOf(s) : -1;
        /* 定位优先级：口播镜（shotStarts）> 叠窗（overlay）> 叙事镜（占主时间轴） */
        const locate = s
          ? `成片 ${mmss(shotStarts[idx])}`
          : ov ? `叠片 ${mmss(ov!.start)}–${mmss(ov!.end)}`
            : bt ? `成片 ${mmss(bt.start)}–${mmss(bt.end)}` : "未叠入成片";
        const locateTitle = s ? "跳到成片中该镜头处"
          : ov ? "定位到成片中该叠片出现处"
            : bt ? "定位到成片中该叙事镜所在段" : "当前版本时间轴里没有该镜头";
        return (
          <ShotModal
            id={item.id} tag={s ? shotKindTag(s.kind) : "B-roll"} tagTone={s ? "info" : "warn"}
            text={s ? s.text : b!.action}
            stillUrl={item.clip ? mediaUrl(item.clip) : undefined}
            rawClip={item.clip || undefined}
            locate={locate} locateTitle={locateTitle}
            takes={takesBySlot[b?.slot || item.id]} gen={gen?.shots?.find((x: any) => x.id === (b?.slot || item.id))}
            genState={genState}
            picking={picking} onPick={memberReadOnly ? undefined : pick}
            onLocate={s ? () => onSeek(shotStarts[idx]) : (ov ? () => onSeek(ov!.start) : bt ? () => onSeek(bt.start) : undefined)}
            redraw={redrawShots[b?.slot || item.id]}
            landscape={shotLandscape(item.ar, landscape)}
            onClose={() => setExpanded(null)} />
        );
      })()}
    </div>
  );
}

/* ── 资产（FX / 音效 / BGM + 资产时间轴）────────────────────────────── */
// 组件身份稳定（模块级）：父组件每次 timeupdate 重渲染时 audio DOM 原样复用，

function AudioRow({ name, meta, file, at, onSeek, job, kind }: {
  name: string; meta?: string; file: string; at?: number | null; onSeek: (t: number) => void;
  job?: string; kind?: "sfx" | "bgm";
}) {
  return (
    <div className="mb-1.5 flex items-center gap-2.5 rounded-lg border border-line bg-card px-3 py-2 transition hover:border-line2">
      <Icon name="music" size={14} className="shrink-0 text-ink4" />
      <span className="min-w-0 flex-1 truncate text-[13px] text-ink" title={name}>{name}</span>
      {meta && <Tag>{meta}</Tag>}
      {typeof at === "number" && (
        <button onClick={() => onSeek(at)} title={`跳到 ${fmtDur(at)} 处播放`}
          className="flex h-6 shrink-0 items-center gap-1 rounded-md border border-line bg-raise px-2 font-mono text-[11px] text-ink3 transition hover:border-acc/50 hover:text-acc">
          <Icon name="clock" size={11} />{fmtDur(at)}
        </button>
      )}
      {job && (
        <button
          onClick={() => bus.insertRef({
            type: kind === "bgm" ? "bgm" : "sfx", job, id: name, label: name,
            meta: meta || (typeof at === "number" ? `@${mmss(at)}` : undefined),
            text: kind === "bgm"
              ? `${ctxRefText(job)} BGM ${name}${meta ? `（${meta}）` : ""}`
              : `${ctxRefText(job)} 音效 ${name}${typeof at === "number" ? `（${mmss(at)} 处）` : ""}`,
          })}
          title="插入到助手对话输入框"
          className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md text-ink4 transition hover:bg-raise hover:text-acc">
          <Icon name="chat" size={13} />
        </button>
      )}
      <audio src={mediaUrl(file)} preload="none" controls onPlay={pauseOthers} className="h-8 w-44 max-sm:w-32" />
    </div>
  );
}

/* 特效库条目（缩略图 / 示例参数 / 是否有预览）：资产列表给每行加预览用。
   组件源码一改，服务端 bundle 哈希就变 → /api/fx 里的 thumb.v 变 → 静图与 iframe 一起换新；
   跟着工单刷新信号重拉（与画布实时刷新同一路），3 秒内密集刷新合并成一次。 */
function useFxLibrary(job: string): Record<string, any> {
  const [map, setMap] = useState<Record<string, any>>({});
  const seq = bus.useJobRefresh(job);
  const last = useRef(0);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => {
    let alive = true;
    const load = () => {
      last.current = Date.now();
      api<any[]>("/api/fx").then((rows) => {
        if (!alive) return;
        const m: Record<string, any> = {};
        for (const r of rows || []) if (r && r.kind) m[r.kind] = r;
        setMap(m);
      }).catch(() => { /* 预览拿不到不影响列表 */ });
    };
    window.clearTimeout(timer.current);
    const wait = Math.max(0, 3000 - (Date.now() - last.current));
    if (wait === 0) load();
    else timer.current = window.setTimeout(load, wait);
    return () => { alive = false; window.clearTimeout(timer.current); };
  }, [job, seq]);
  return map;
}

/* 卡片缩略区比例：与特效库一致（按缩略图裁切框，钳制在 9:16~2.2:1）；无缩略图的件按竖屏 9:16 */
const assetFxRatio = (lib: any): number => {
  const t = lib?.thumb;
  return t ? Math.min(RATIO_MAX, Math.max(RATIO_MIN, t.w / t.h)) : RATIO_MIN;
};

/* 特效卡片：与特效库同一套瀑布流卡片（缩略图 + 悬停播组件本体 + 两行文字），
   库里没登记示例的自定义件退回成片里该处画面。点卡片跳到该特效出现处播放。 */
function FxAssetCard({ fx, lib, bust, master, job, onSeek }: {
  fx: any; lib?: any; bust?: number; master?: string; job?: string; onSeek: (t: number) => void;
}) {
  const hasLibPreview = !!(lib?.preview || lib?.thumb);
  return (
    <div className="group relative mb-3">
      <button onClick={() => { if (isSelecting()) return; onSeek(fx.start); }} title="跳到该特效出现处播放"
        className="card-lift block w-full overflow-hidden rounded-xl border border-line bg-card text-left shadow-card">
        {hasLibPreview ? <FxThumbBox f={lib} bust={bust} /> : master ? (
          <div className="relative w-full overflow-hidden bg-black" style={{ aspectRatio: String(RATIO_MIN) }}>
            <video src={`${master}#t=${Math.max(0, fx.start).toFixed(2)}`} preload="metadata" muted playsInline
              className="absolute inset-0 h-full w-full object-cover" />
          </div>
        ) : (
          <div className="flex w-full items-center justify-center bg-raise text-ink4" style={{ aspectRatio: String(RATIO_MIN) }}>
            <Icon name="sparkle" size={18} />
          </div>
        )}
        <div className="px-3 pb-2.5 pt-2">
          <div className="truncate text-[13px] font-medium leading-5 text-ink">{fx.text || fx.kind}</div>
          <div className="mt-1 flex min-w-0 items-center gap-1.5">
            {fx.text && <span className="shrink-0 font-mono text-[11px] text-ink4">{fx.kind}</span>}
            <span className="ml-auto shrink-0 font-mono text-[11px] text-ink4">{fmtDur(fx.start)}–{fmtDur(fx.end)}</span>
          </div>
        </div>
      </button>
      {job && (
        <button
          onClick={() => bus.insertRef({
            type: "fx", job, id: fx.kind, label: fx.text ? `${fx.kind}「${fx.text}」` : fx.kind,
            t0: fx.start, t1: fx.end,
            text: `${ctxRefText(job)} ${fx.kind}${fx.text ? `「${fx.text}」` : ""}（特效花字，成片 ${mmss(fx.start)}–${mmss(fx.end)}）`,
          })}
          title="插入到助手对话输入框"
          aria-label="发送该特效到对话"
          className="absolute right-1.5 top-1.5 flex h-7 w-7 items-center justify-center rounded-md bg-black/60 text-white transition hover:bg-black/80 md:hidden md:group-hover:flex">
          <Icon name="chat" size={13} />
        </button>
      )}
    </div>
  );
}

const SectionHead = ({ title, count }: { title: string; count: number }) => (
  <div className="mb-1.5 flex items-center gap-2">
    <span className="text-[12px] font-medium text-ink3">{title}</span>
    {count > 0 && <span className="rounded bg-raise px-1.5 font-mono text-[10px] text-ink4">{count}</span>}
  </div>
);

const EmptyLine = ({ text }: { text: string }) => (
  <div className="rounded-lg border border-dashed border-line2 px-3 py-2.5 text-[12px] text-ink4">{text}</div>
);

// 资产列表：memo 化，props 稳定 → 不随播放进度重渲染（音频控件不抖）
const AssetLists = memo(function AssetLists({ fx, sfx, bgm, onSeek, job, master }: {
  fx: any[]; sfx: any[]; bgm: any[]; onSeek: (t: number) => void; job: string; master?: string;
}) {
  const lib = useFxLibrary(job);
  const bust = bus.useJobRefresh(job);
  if (!fx.length && !sfx.length && !bgm.length) {
    return <Empty icon="music" title="该工单没有关联音乐 / 特效资产" desc="如果用了 BGM、音效或特效花字，它们会出现在这里" />;
  }
  return (
    <div className="space-y-4">
      <div>
        <SectionHead title="特效花字" count={fx.length} />
        {fx.length === 0 ? <EmptyLine text="没有使用特效花字" /> : (
          <FxMasonry items={fx} keyOf={(f) => String(f.id)} ratioOf={(f) => assetFxRatio(lib[f.kind])}
            renderCard={(f) => <FxAssetCard fx={f} lib={lib[f.kind]} bust={bust} master={master} job={job} onSeek={onSeek} />} />
        )}
      </div>
      <div>
        <SectionHead title="音效" count={sfx.length} />
        {sfx.length === 0 ? <EmptyLine text="没有使用音效" /> : sfx.map((s) => <AudioRow key={s.file} name={s.name} file={s.file} at={s.at} onSeek={onSeek} job={job} kind="sfx" />)}
      </div>
      <div>
        <SectionHead title="BGM" count={bgm.length} />
        {bgm.length === 0 ? <EmptyLine text="没有使用 BGM" /> : bgm.map((b) => <AudioRow key={b.file} name={b.name} meta={b.mood} file={b.file} onSeek={onSeek} job={job} kind="bgm" />)}
      </div>
    </div>
  );
});

function AssetsTab({ fx, sfx, bgm, onSeek, job, master }: {
  fx: any[]; sfx: any[]; bgm: any[]; onSeek: (t: number) => void; job: string; master?: string;
}) {
  return <div className="space-y-4">
    <AssetLists fx={fx} sfx={sfx} bgm={bgm} onSeek={onSeek} job={job} master={master} />
    {!sampleIdOf(job) && <SessionMedia key={job} job={job} />}
  </div>;
}


const FX_KIND_LABEL: Record<string, string> = {
  popword: "花字", floatcard: "浮卡", taglabel: "标签", pointcard: "大字",
  halochips: "chips", infoscreen: "信息屏", watermark: "水印", broll: "B-roll",
};

/* 导轨缩放与吸附的硬口径 */
const MIN_ZOOM = 1;      /* 1 = 整条片刚好铺满可视宽度（适应全片） */
const SNAP_PX = 8;       /* 吸附判定按屏幕像素算，不按时间：缩小时不疯狂被吸 */
const FRAME_PX = 36;     /* 放大上限：一帧占 36px */

function tickStep(span: number): number {
  if (span <= 0.7) return 0.1;   /* 放大到帧级时退到 0.1 秒一格 */
  if (span <= 1.4) return 0.25;
  if (span <= 8) return 0.5;
  if (span <= 16) return 1;
  if (span <= 34) return 2;
  if (span <= 90) return 5;
  return 10;
}

const fmtTick = (t: number, step: number) =>
  step < 1 && Math.abs(t - Math.round(t)) > 0.05 ? mmssTenths(t) : mmss(t);

/* 多 lane 布局（剪映/FCP 式自动堆叠）：不重叠的片进同一 lane，重叠的进下一 lane */
function packLanes(items: { start: number; end: number }[]): { laneOf: number[]; laneN: number } {
  const order = items.map((it, i) => ({ it, i }))
    .filter((x) => x.it.end > x.it.start)
    .sort((a, b) => a.it.start - b.it.start || a.it.end - b.it.end);
  const laneEnd: number[] = [];
  const laneOf = new Array(items.length).fill(0);
  for (const { it, i } of order) {
    let lane = laneEnd.findIndex((e) => e <= it.start + 1e-3);
    if (lane === -1) { lane = laneEnd.length; laneEnd.push(it.end); }
    else laneEnd[lane] = it.end;
    laneOf[i] = lane;
  }
  return { laneOf, laneN: Math.max(1, laneEnd.length) };
}


type AItem = { start: number; end: number; id: string; text: string; isB: boolean; kind?: string; title: string; chat: string };
type BItem = { start: number; end: number; id: string; action: string; title: string; chat: string; unplaced?: boolean };
type FxItem = { start: number; end: number; id?: string; kindLabel: string; text: string; title: string; shotId?: string; chat: string };
type SubItem = { start: number; end: number; text: string; shotId?: string; title: string; chat: string };
type SfxItem = { at: number; id?: string; name: string; gain?: number; title: string; chat: string };
type BgmItem = { start: number; end: number; name: string; meta: string; fadeIn: number; fadeOut: number; title: string; chat: string };

function timelineItems({ tl, shots, bshots, fx, sfxEvents, bgm, total, job, overlayForB }: {
  tl: any; shots: Shot[]; bshots: BShot[]; fx: any[]; sfxEvents: any[]; bgm: any[];
  total: number; job: string; overlayForB: (b: BShot) => { start: number; end: number } | null;
}) {
  /* A 轨：主磁吸故事线（含占主轴的 B-roll 叙事镜） */
  let nextShotStart = 0;
  const aItems: AItem[] = tl
    ? (tl.shots || []).filter((s: any) => s.on_timeline).map((s: any): AItem => {
        const isB = s.kind === "broll";
        const shot = shots.find((x) => x.id === s.id);
        const text = shot?.text || "";
        return {
          start: s.start,
          end: s.end,
          id: s.id,
          text,
          isB,
          kind: s.kind,
          title: isB
            ? `${s.id} · B-roll 叙事镜（主轴 ${mmss(s.start)}–${mmss(s.end)}）`
            : `${s.id}${text ? ` · ${text}` : ""}（${mmss(s.start)}–${mmss(s.end)}）`,
          chat: isB
            ? `${ctxRefText(job)} 的 ${s.id}（B-roll 叙事镜，主时间轴 ${mmss(s.start)}–${mmss(s.end)}） `
            : `${ctxRefText(job)} 的 ${s.id}（A-roll 口播，成片 ${mmss(s.start)}–${mmss(s.end)}） `,
        };
      })
    : shots.map((s): AItem => {
        const start = nextShotStart;
        nextShotStart += s.duration_s || 0;
        return {
          start,
          end: nextShotStart,
          id: s.id,
          text: s.text || "",
          isB: s.kind === "broll",
          kind: s.kind,
          title: `${s.id} · ${s.text}`,
          chat: `${ctxRefText(job)} 的 ${s.id}（A-roll 口播） `,
        };
      });

  /* B 轨：叠窗插片 */
  const bItems: BItem[] = tl
    ? (tl.broll || []).map((e: any): BItem => {
        const id = e.shot || e.id;
        const b = bshots.find((x) => x.id === id);
        return {
          start: e.start,
          end: e.end,
          id,
          action: b?.action || "B-roll 叠片",
          title: `${id} · ${b?.action || "B-roll 叠片"}（${mmss(e.start)}–${mmss(e.end)}）`,
          chat: `${ctxRefText(job)} 的 ${id}（B-roll 插片，成片叠窗 ${mmss(e.start)}–${mmss(e.end)}） `,
        };
      })
    : bshots.map((b): BItem => {
        const ov = overlayForB(b);
        return ov
          ? {
              start: ov.start,
              end: ov.end,
              id: b.id,
              action: b.action || "B-roll 叠片",
              title: `${b.id} · ${b.action || "B-roll 叠片"}`,
              chat: `${ctxRefText(job)} 的 ${b.id}（B-roll 插片，成片叠窗 ${mmss(ov.start)}–${mmss(ov.end)}） `,
            }
          : {
              start: 0,
              end: 0,
              id: b.id,
              action: b.action || "未叠入",
              title: "未叠入成片（无时间轴信息）",
              unplaced: true,
              chat: `${ctxRefText(job)} 的 ${b.id}（B-roll 插片，未叠入成片） `,
            };
      });

  /* 特效轨：将创意花字/浮卡与全片常驻水印拆层，避免水印挤占主视觉通道 */
  const rawFx = (tl ? (tl.fx || []) : (fx || []).filter((e: any) => e.kind !== "broll"));
  const creativeFx: FxItem[] = rawFx
    .filter((e: any) => e.kind !== "watermark")
    .map((e: any): FxItem => {
      const kindLabel = FX_KIND_LABEL[e.kind] || e.kind;
      return {
        start: e.start,
        end: e.end,
        id: e.id,
        kindLabel,
        text: e.text || "",
        title: `${kindLabel}${e.text ? ` · 「${e.text}」` : ""} · ${mmss(e.start)}–${mmss(e.end)}`,
        shotId: e.shot || undefined,
        chat: `${ctxRefText(job)} 的 ${kindLabel}${e.text ? `「${e.text}」` : ""}（${mmss(e.start)}–${mmss(e.end)}） `,
      };
    });
  const watermarks: FxItem[] = rawFx
    .filter((e: any) => e.kind === "watermark")
    .map((e: any): FxItem => ({
      start: e.start,
      end: e.end,
      id: e.id,
      kindLabel: "水印",
      text: e.text || "全片常驻",
      title: `水印${e.text ? ` · ${e.text}` : ""} · ${mmss(e.start)}–${mmss(e.end)}`,
      shotId: e.shot || undefined,
      chat: `${ctxRefText(job)} 的水印（${mmss(e.start)}–${mmss(e.end)}） `,
    }));

  /* 字幕轨 */
  const subItems: SubItem[] = tl
    ? (tl.subs || []).map((s: any): SubItem => ({
        start: s.start,
        end: s.end,
        text: s.text || "",
        shotId: s.shot,
        title: `${mmss(s.start)}–${mmss(s.end)} · ${s.text}`,
        chat: `${ctxRefText(job)} 字幕「${s.text}」（${mmss(s.start)}–${mmss(s.end)}） `,
      }))
    : [];

  /* 音效轨 */
  const sfxItems: SfxItem[] = (tl ? (tl.sfx || []) : (sfxEvents || [])).map((s: any): SfxItem => ({
    at: Number(s.at) || 0,
    id: s.id,
    name: s.name || "SFX",
    gain: s.gain,
    title: `音效 ${s.name}${s.gain != null ? ` · ${s.gain}dB` : ""} · ${mmssTenths(Number(s.at) || 0)}`,
    chat: `${ctxRefText(job)} 音效 ${s.name}（${mmss(Number(s.at) || 0)} 处） `,
  }));

  /* BGM 轨 */
  const bgmItems: BgmItem[] = (tl
    ? (tl.bgm || []).map((b: any) => {
        const fadeIn = Number(b.fade_in || 0);
        const fadeOut = Number(b.fade_out || 0);
        const fade = [fadeIn ? `渐强 ${fadeIn}s` : null, fadeOut ? `渐弱 ${fadeOut}s` : null].filter(Boolean).join(" · ");
        const meta = [b.level_dbfs != null ? `${b.level_dbfs}dBFS` : null, fade].filter(Boolean).join(" · ");
        return {
          start: Number(b.start || 0),
          end: Number(b.end || total),
          name: b.name || "BGM",
          meta,
          fadeIn,
          fadeOut,
          title: `${b.name}${meta ? ` · ${meta}` : ""}`,
          chat: `${ctxRefText(job)} BGM ${b.name}${meta ? `（${meta}）` : ""} `,
        };
      })
    : (bgm || []).map((b: any) => ({
        start: 0,
        end: total,
        name: b.name || "BGM",
        meta: b.mood || "",
        fadeIn: 0,
        fadeOut: 0,
        title: b.name || "BGM",
        chat: `${ctxRefText(job)} BGM ${b.name} `,
      }))
  );

  return { aItems, bItems, creativeFx, watermarks, subItems, sfxItems, bgmItems };
}

function feedbackTracks(items: ReturnType<typeof timelineItems>): FeedbackTrack[] {
  const { aItems, bItems, creativeFx, watermarks, subItems, sfxItems, bgmItems } = items;
  return [
    { label: "主序列", items: aItems.map(({ id, text, kind, start, end }) => ({
      name: `${id} ${shotKindTag(kind)}${text ? `「${text}」` : ""}`, start, end,
    })) },
    { label: "B-roll", items: bItems.filter((item) => !item.unplaced).map(({ id, action, start, end }) => ({
      name: `${id} ${action}`, start, end,
    })) },
    { label: "特效", items: [...creativeFx, ...watermarks].map(({ id, kindLabel, text, shotId, start, end }) => ({
      name: [kindLabel + (text ? `「${text}」` : ""), id, shotId].filter(Boolean).join(" · "), start, end,
    })) },
    { label: "字幕", items: subItems.map(({ text, shotId, start, end }) => ({
      name: [`「${text}」`, shotId].filter(Boolean).join(" · "), start, end,
    })) },
    { label: "音效", items: sfxItems.map(({ id, name, at }) => ({
      name: [name, id].filter(Boolean).join(" · "), start: at,
    })) },
    { label: "BGM", items: bgmItems.map(({ name, meta, start, end }) => ({
      name: [name, meta].filter(Boolean).join(" · "), start, end,
    })) },
  ];
}
function TimelineLoading() {
  return (
    <div role="status" aria-label="正在读取时间轴详情">
      <div aria-hidden>
        <div className="flex h-7 items-center border-b border-line bg-card">
          <span className="flex h-full w-[116px] shrink-0 items-center justify-between border-r border-line px-2.5 text-[9.5px] font-medium tracking-wider text-ink4 max-sm:w-[86px]">
            轨道 <span className="font-mono">TC</span>
          </span>
          <div className="flex min-w-0 flex-1 justify-between gap-3 px-3">
            {[0, 1, 2, 3, 4].map((tick) => <Skeleton key={tick} className="h-1.5 w-5" />)}
          </div>
        </div>
        {Object.entries(TIMELINE_TRACKS).map(([key, track], index) => (
          <div key={key} className="flex items-center border-b border-line" style={{ height: track.rowH }}>
            <div className="flex h-full w-[116px] shrink-0 items-center gap-2 border-r border-line px-2.5 text-[11.5px] font-medium text-ink3 max-sm:w-[86px]">
              <span className={`h-3.5 w-[3px] shrink-0 rounded-full opacity-35 ${track.barCls}`} />
              <Icon name={track.icon} size={12} className="shrink-0" />
              {track.label}
            </div>
            <div className="flex min-w-0 flex-1 items-center gap-2 px-2">
              <Skeleton className={`h-3 ${index % 2 === 0 ? "w-1/4" : "w-2/5"}`} />
              {key !== "bgm" && <Skeleton className="h-3 w-1/5" />}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function TimelinePanel({ tl, items, total, cur, job, open, onRangeSelected,
                         zoom = 1, zoomRequest, onZoomChange, snap = true, onToggleSnap, hideEmpty = false, onSeek, onShotExpand }: {
  tl: any | null; items: ReturnType<typeof timelineItems>;
  total: number; cur: number; job: string; open: boolean;
  onRangeSelected: (range: FeedbackRange) => void;
  zoom?: number;
  zoomRequest?: { z: number; n: number };
  onZoomChange?: (z: number) => void;
  snap?: boolean;
  onToggleSnap?: () => void;
  hideEmpty?: boolean;
  onSeek: (t: number) => void;
  onShotExpand?: (id: string) => void;
}) {
  const stageRef = useRef<HTMLDivElement | null>(null);
  const rootRef = useRef<HTMLDivElement | null>(null);
  const [hoverT, setHoverT] = useState<number | null>(null);
  const [altHeld, setAltHeld] = useState(false);
  const fps = Number(tl?.fps) || 0;
  /* 缩放是连续倍率，滚轮/捏合/键盘都改它；只重渲染导轨本体，不动整页 */
  const [z, setZ] = useState(() => Math.max(MIN_ZOOM, zoom));
  const zRef = useRef(z); zRef.current = z;
  const curRef = useRef(cur); curRef.current = cur;
  const totalRef = useRef(total); totalRef.current = total;
  const onSeekRef = useRef(onSeek); onSeekRef.current = onSeek;
  const onToggleSnapRef = useRef(onToggleSnap); onToggleSnapRef.current = onToggleSnap;
  const frameSecRef = useRef(1 / 30); frameSecRef.current = fps > 0 ? 1 / fps : 1 / 30;
  const snapOnRef = useRef(snap); snapOnRef.current = !!snap && !altHeld;
  const snapPointsRef = useRef<number[]>([]);
  const anchorRef = useRef<{ t: number; clientX: number } | null>(null);
  const applyZoomRef = useRef<(next: number, anchor: { t: number; clientX: number } | null) => void>(() => {});

  /* 导轨被工单页的 overflow-auto 包着，滚轮语义要挂在最近的滚动容器上 */
  const scrollerEl = () => {
    let el: HTMLElement | null = rootRef.current;
    while (el && el !== document.body) {
      const style = window.getComputedStyle(el);
      if (/(auto|scroll)/.test(style.overflowX) || /(auto|scroll)/.test(style.overflowY)) return el;
      el = el.parentElement;
    }
    return null;
  };
  const stagePxPerSec = () => {
    const stage = stageRef.current;
    const width = stage?.getBoundingClientRect().width || 0;
    return width > 0 && total > 0 ? width / total : 0;
  };
  /* 放大上限：一帧占 36px，再放大对逐帧对齐没意义 */
  const maxZoom = () => {
    const stage = stageRef.current;
    if (!stage || total <= 0) return MIN_ZOOM;
    const avail = Math.max(120, stage.getBoundingClientRect().width / Math.max(MIN_ZOOM, zRef.current));
    return Math.max(MIN_ZOOM, Math.min(400, (FRAME_PX * (fps || 30) * total) / avail));
  };
  applyZoomRef.current = (next, anchor) => {
    const clamped = Math.min(maxZoom(), Math.max(MIN_ZOOM, next));
    if (Math.abs(clamped - zRef.current) < 0.0005) return;
    anchorRef.current = anchor;
    setZ(clamped);
  };

  /* 吸附：阈值按屏幕像素（8px）算——缩得越小对应的时间越大，和剪映一致 */
  const snapTime = (t: number) => {
    const pps = stagePxPerSec();
    if (!pps) return t;
    let best = t;
    let bestGap = SNAP_PX / pps + 1e-9;
    for (const point of snapPointsRef.current) {
      const gap = Math.abs(point - t);
      if (gap <= bestGap) { bestGap = gap; best = point; }
    }
    return best;
  };
  const rangeFromRegion = ({ left, width }: FeedbackRegion, allowSnap = false) => {
    let start = left * total;
    let end = (left + width) * total;
    if (allowSnap) { start = snapTime(start); end = snapTime(end); }
    return feedbackRange(Math.min(start, end), Math.max(start, end), total, fps);
  };
  const drag = useFeedbackDrag({
    horizontal: true,
    onSelect: (region) => onRangeSelected(rangeFromRegion(region, snapOnRef.current)),
  });
  const resetDrag = drag.reset;
  useEffect(() => { if (!open) resetDrag(); }, [open, resetDrag]);
  const highlightedRange = drag.selection ? rangeFromRegion(drag.selection.region, snapOnRef.current) : null;

  /* 预设档位 / 适应全片：回到该倍率，并从时间线起点开始看 */
  const zoomReqN = zoomRequest?.n ?? 0;
  useEffect(() => {
    if (!zoomRequest) return;
    anchorRef.current = null;
    setZ(Math.max(MIN_ZOOM, zoomRequest.z));
    const scroller = scrollerEl();
    if (scroller) scroller.scrollLeft = 0;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [zoomReqN]);

  /* 缩放锚点落在光标下的那个时间点：换完宽度再把滚动位置补回去，视线不跳 */
  useLayoutEffect(() => {
    const anchor = anchorRef.current;
    anchorRef.current = null;
    if (!anchor) return;
    const scroller = scrollerEl();
    const stage = stageRef.current;
    if (!scroller || !stage) return;
    const scrollerRect = scroller.getBoundingClientRect();
    const stageRect = stage.getBoundingClientRect();
    if (!stageRect.width) return;
    const stageStart = stageRect.left - scrollerRect.left + scroller.scrollLeft;
    scroller.scrollLeft = stageStart + (anchor.t / Math.max(total, 1e-6)) * stageRect.width - (anchor.clientX - scrollerRect.left);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [z, total]);

  /* 倍率回报给页头（防抖：滚轮连发时不让整页跟着重渲染） */
  useEffect(() => {
    if (!onZoomChange) return;
    const timer = window.setTimeout(() => onZoomChange(z), 180);
    return () => window.clearTimeout(timer);
  }, [z, onZoomChange]);

  /* Alt = 吸附豁免：拖动过程中按下/松开都要即时生效 */
  useEffect(() => {
    const down = (e: KeyboardEvent) => { if (e.key === "Alt") setAltHeld(true); };
    const up = (e: KeyboardEvent) => { if (e.key === "Alt") setAltHeld(false); };
    const blur = () => setAltHeld(false);
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    window.addEventListener("blur", blur);
    return () => {
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
      window.removeEventListener("blur", blur);
    };
  }, []);

  /* 滚轮三义：滚轮 = 滚轨道（交回外层原生滚动）、Ctrl/⌘ + 滚轮 = 缩放（触控板捏合也走这条）、
     Alt + 滚轮 = 沿时间线左右走；触控板横向双指同样左右走。非 passive 才能拦下浏览器自己的缩放。 */
  useEffect(() => {
    const root = rootRef.current;
    if (!root) return;
    const onWheel = (event: WheelEvent) => {
      const scroller = scrollerEl();
      if (!scroller) return;
      const lineScale = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? 320 : 1;
      if (event.ctrlKey || event.metaKey) {
        event.preventDefault();
        const stageRect = stageRef.current?.getBoundingClientRect();
        const time = stageRect && stageRect.width > 0
          ? Math.min(Math.max(((event.clientX - stageRect.left) / stageRect.width) * totalRef.current, 0), totalRef.current)
          : totalRef.current / 2;
        const factor = Math.exp(-event.deltaY * lineScale * 0.0022);
        applyZoomRef.current(zRef.current * factor, { t: time, clientX: event.clientX });
        return;
      }
      if (event.altKey) {
        event.preventDefault();
        const delta = Math.abs(event.deltaY) >= Math.abs(event.deltaX) ? event.deltaY : event.deltaX;
        scroller.scrollLeft += delta * lineScale;
        return;
      }
      if (Math.abs(event.deltaX) > Math.abs(event.deltaY) * 1.15) {
        event.preventDefault();
        scroller.scrollLeft += event.deltaX * lineScale;
      }
    };
    root.addEventListener("wheel", onWheel, { passive: false });
    return () => root.removeEventListener("wheel", onWheel);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  /* 键盘（指针在导轨上或导轨有焦点时）：Shift+Z 适应全片、Ctrl/⌘ +/- 缩放、
     ←/→ 逐帧（Shift 逐秒）、N 切换吸附 */
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.defaultPrevented) return;
      const target = event.target as HTMLElement | null;
      if (target?.closest?.("input, textarea, select, [contenteditable='true']")) return;
      const root = rootRef.current;
      if (!root) return;
      if (!(root.contains(document.activeElement) || root.matches(":hover"))) return;
      const mod = event.ctrlKey || event.metaKey;
      const zoomIn = mod && (event.key === "=" || event.key === "+" || event.code === "Equal" || event.code === "NumpadAdd");
      const zoomOut = mod && (event.key === "-" || event.code === "Minus" || event.code === "NumpadSubtract");
      const fit = event.shiftKey && !mod && (event.key === "Z" || event.key === "z");
      if (fit) {
        event.preventDefault();
        applyZoomRef.current(MIN_ZOOM, null);
        const scroller = scrollerEl();
        if (scroller) scroller.scrollLeft = 0;
        return;
      }
      if (zoomIn || zoomOut) {
        event.preventDefault();
        const scroller = scrollerEl();
        const stageRect = stageRef.current?.getBoundingClientRect();
        const scrollerRect = scroller?.getBoundingClientRect();
        let clientX = scrollerRect ? scrollerRect.left + scrollerRect.width / 2 : 0;
        let time = totalRef.current / 2;
        if (scrollerRect && stageRect && stageRect.width > 0) {
          /* 键盘缩放以播放头为锚点；播放头不在视野里就退到可视区中点 */
          const playheadX = stageRect.left + (curRef.current / Math.max(totalRef.current, 1e-6)) * stageRect.width;
          clientX = Math.min(Math.max(playheadX, scrollerRect.left + 24), scrollerRect.right - 24);
          time = Math.min(Math.max(((clientX - stageRect.left) / stageRect.width) * totalRef.current, 0), totalRef.current);
        }
        applyZoomRef.current(zRef.current * (zoomIn ? 1.6 : 1 / 1.6), { t: time, clientX });
        return;
      }
      if (event.key === "n" || event.key === "N") {
        event.preventDefault();
        onToggleSnapRef.current?.();
        return;
      }
      if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
        event.preventDefault();
        const dir = event.key === "ArrowLeft" ? -1 : 1;
        const step = event.shiftKey ? 1 : frameSecRef.current;
        onSeekRef.current(Math.min(Math.max(curRef.current + dir * step, 0), totalRef.current));
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  if (total <= 0) {
    return (
      <div className="p-4">
        <Empty icon="layers" title="时间轴为空" desc="manifest 还没有镜头时长数据" />
      </div>
    );
  }

  const { aItems, bItems, creativeFx, watermarks, subItems, sfxItems, bgmItems } = items;
  const FX_LANE_H = 24;
  const B_LANE_H = 24;
  const fxPacked = packLanes(creativeFx);
  const bPacked = packLanes(bItems);

  const fxH = Math.max(TIMELINE_TRACKS.fx.rowH, (creativeFx.length ? fxPacked.laneN * FX_LANE_H : 0) + (watermarks.length ? 18 : 0) + 8);
  const bH = Math.max(TIMELINE_TRACKS.b.rowH, bPacked.laneN * B_LANE_H + 8);
  const aHasBroll = (tl?.shots || []).some((s: any) => s.on_timeline && s.kind === "broll");

  type TrackDef = {
    key: keyof typeof TIMELINE_TRACKS;
    label: string;
    sub: string;
    icon: string;
    barCls: string;
    count: number;
    rowH: number;
    primary?: boolean;
  };

  const allTracks: TrackDef[] = [
    { ...TIMELINE_TRACKS.fx, key: "fx", count: creativeFx.length + watermarks.length, rowH: fxH },
    { ...TIMELINE_TRACKS.b, key: "b", count: bItems.length, rowH: bH },
    { ...TIMELINE_TRACKS.a, key: "a", sub: aHasBroll ? "口播+叙事" : TIMELINE_TRACKS.a.sub, count: aItems.length, primary: true },
    ...(subItems.length ? [{ ...TIMELINE_TRACKS.sub, key: "sub" as const, count: subItems.length }] : []),
    { ...TIMELINE_TRACKS.sfx, key: "sfx", count: sfxItems.length },
    { ...TIMELINE_TRACKS.bgm, key: "bgm", count: bgmItems.length },
  ];

  const tracks = hideEmpty
    ? allTracks.filter((tr) => tr.primary || tr.key === "fx" || tr.count > 0)
    : allTracks;

  /* 吸附点：各轨片段首尾 + 播放头 + 0 与全片末尾；跨轨收集，任意一边贴上就吸 */
  const snapPoints = (() => {
    const points = new Set<number>([0, total, cur]);
    const add = (t: number) => {
      if (Number.isFinite(t) && t >= 0 && t <= total) points.add(Number(t.toFixed(3)));
    };
    const groups: Array<Array<{ start?: number; end?: number }>> = [aItems, creativeFx, watermarks, bItems, subItems, bgmItems];
    for (const group of groups) {
      for (const item of group) { add(Number(item.start)); add(Number(item.end)); }
    }
    for (const item of sfxItems as Array<{ at?: number }>) add(Number(item.at));
    return Array.from(points).sort((x, y) => x - y);
  })();
  snapPointsRef.current = snapPoints;

  const visibleSpan = total / Math.max(MIN_ZOOM, z);
  const step = Math.max(tickStep(visibleSpan), total / 400);   /* 上限 400 根主刻度，放大后不爆 DOM */
  const ticks: number[] = [];
  for (let t = 0; t <= total + 1e-6; t += step) ticks.push(Number(t.toFixed(3)));
  const subStep = step / 4;
  const subTicks: number[] = [];
  if (total / subStep <= 2400) {
    for (let i = 0; i * subStep <= total + 1e-6; i++) {
      if (i % 4 !== 0) subTicks.push(Number((i * subStep).toFixed(3)));
    }
  }

  const pct = (t: number) => `${Math.max(0, Math.min(100, (t / total) * 100)).toFixed(4)}%`;
  const frac = Math.max(0, Math.min(1, cur / total));

  const timeFromClientX = (clientX: number) => {
    const el = stageRef.current;
    if (!el) return cur;
    const r = el.getBoundingClientRect();
    if (r.width <= 0) return cur;
    return Math.max(0, Math.min(total, ((clientX - r.left) / r.width) * total));
  };

  const seekAtStage = (e: React.MouseEvent<HTMLDivElement>) => {
    if (isSelecting()) return;
    onSeek(timeFromClientX(e.clientX));
  };

  /* 轨道块的默认点击＝把这块引用到助手输入框；按住 Alt / Shift 点击仍是原来的定位语义 */
  const clipClick = (e: React.MouseEvent, clip: {
    type: bus.RefItem["type"]; id?: string; label: string;
    t0?: number; t1?: number; chat: string; locate?: () => void;
  }) => {
    e.stopPropagation();
    if (isSelecting()) return;
    if (e.altKey || e.shiftKey) { clip.locate?.(); return; }
    bus.insertRef({
      type: clip.type, job, id: clip.id, label: clip.label,
      t0: clip.t0, t1: clip.t1, text: clip.chat.trim(),
    });
  };
  const clipHint = (title: string) => `${title} · 点击引用到对话，Alt 点击定位`;

  const hoverFrac = !highlightedRange && hoverT != null ? Math.max(0, Math.min(1, hoverT / total)) : null;

  return (
    <div ref={rootRef} tabIndex={-1} className="outline-none">
      <div
        className="flex min-w-full"
        style={z > MIN_ZOOM + 1e-3 ? { width: `${(z * 100).toFixed(3)}%` } : undefined}
      >
        {/* 左列：Sticky 轨道头 */}
        <div className="sticky left-0 z-30 w-[116px] shrink-0 select-none border-r border-line bg-sidebar/95 backdrop-blur-md max-sm:w-[86px]">
          <div className="sticky top-0 z-10 flex h-7 items-center justify-between border-b border-line bg-card/92 px-2.5 text-[9.5px] font-medium uppercase tracking-wider text-ink4 backdrop-blur-md">
            <span>轨道</span>
            <span className="font-mono">TC</span>
          </div>
          {tracks.map((tr) => (
            <div
              key={tr.key}
              style={{ height: tr.rowH }}
              className={`flex items-center gap-2 border-b border-line px-2.5 last:border-b-0 ${
                tr.primary ? "bg-accs/35" : ""
              }`}
            >
              <span className={`h-3.5 w-[3px] shrink-0 rounded-full ${tr.barCls} ${tr.count === 0 ? "opacity-30" : ""}`} />
              <Icon name={tr.icon} size={12} className={`shrink-0 ${tr.primary ? "text-accd" : "text-ink3"}`} />
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-1">
                  <span className={`truncate text-[11.5px] leading-4 ${tr.primary ? "font-semibold text-ink" : "font-medium text-ink2"}`}>
                    {tr.label}
                  </span>
                  {tr.count > 0 && (
                    <span className="shrink-0 font-mono text-[9.5px] text-ink4">{tr.count}</span>
                  )}
                </div>
                <div className="truncate text-[9.5px] leading-3 text-ink4 max-sm:hidden">{tr.sub}</div>
              </div>
            </div>
          ))}
        </div>

        {/* 右列：统一标尺 + 多轨画布 + 悬停预览线 + 贯穿播放头 */}
        <div
          ref={stageRef}
          {...drag.handlers}
          className="relative min-w-0 flex-1 cursor-crosshair touch-pan-y select-none"
          onMouseMove={(e) => setHoverT(timeFromClientX(e.clientX))}
          onMouseLeave={() => setHoverT(null)}
        >
          {/* 纵向时间网格细线 */}
          <div className="pointer-events-none absolute inset-0 z-0">
            {ticks.slice(1).map((t) => (
              <div key={t} className="absolute inset-y-0 w-px bg-raise" style={{ left: pct(t) }} />
            ))}
          </div>

          {/* 标尺单击定位，拖动选择反馈区间。 */}
          <div
            role="slider"
            aria-label="时间轴进度标尺"
            aria-valuenow={Math.round(cur)}
            aria-valuemax={Math.round(total)}
            aria-valuemin={0}
            onClick={seekAtStage}
            title="拖选时间段反馈（按住 Alt 临时不吸附），单击定位播放头 · 滚轮滚轨道，Alt+滚轮走时间，Ctrl/⌘+滚轮缩放"
            className="sticky top-0 z-20 h-7 border-b border-line bg-card/92 backdrop-blur-md"
          >
            {subTicks.map((t, idx) => (
              <span
                key={`sub_${t}`}
                className={`pointer-events-none absolute bottom-0 w-px bg-press ${idx % 3 === 1 ? "h-1.5" : "h-1"}`}
                style={{ left: pct(t) }}
              />
            ))}
            {ticks.map((t) => {
              const isStart = t === 0;
              const isEnd = total - t < step * 0.35;
              const atRightEdge = Math.abs(total - t) < 1e-3;
              return (
                <div
                  key={t}
                  className="pointer-events-none absolute bottom-0"
                  style={{ left: pct(t) }}
                >
                  <span className={`absolute bottom-0 left-0 h-2.5 w-px bg-ink4 ${atRightEdge ? "-translate-x-full" : ""}`} />
                  <span
                    className={`absolute bottom-2.5 whitespace-nowrap font-mono text-[9.5px] leading-none tabular-nums text-ink3 ${
                      isStart ? "left-1" : isEnd ? "right-1" : "-translate-x-1/2"
                    }`}
                  >
                    {fmtTick(t, step)}
                  </span>
                </div>
              );
            })}
            {/* 悬停指针时间戳微标签 */}
            {hoverFrac != null && hoverT != null && Math.abs(hoverFrac - frac) > 0.018 && (
              <span
                className="pointer-events-none absolute top-0.5 -translate-x-1/2 rounded bg-stage/75 px-1 py-px font-mono text-[9px] leading-none tabular-nums text-white backdrop-blur-xs"
                style={{ left: `${(hoverFrac * 100).toFixed(3)}%` }}
              >
                {mmssTenths(hoverT)}
              </span>
            )}
          </div>

          {/* 各轨道正文行 */}
          <div className="relative z-10">
            {tracks.map((tr) => (
              <div
                key={tr.key}
                style={{ height: tr.rowH }}
                onClick={seekAtStage}
                title="拖选时间段反馈（按住 Alt 临时不吸附），单击定位"
                className={`relative border-b border-line last:border-b-0 ${
                  tr.primary ? "bg-raise" : "bg-transparent"
                }`}
              >
                {tr.key === "fx" && (
                  <>
                    {creativeFx.map((it, i) => {
                      const lane = fxPacked.laneOf[i] || 0;
                      return (
                        <div
                          key={`fx_${i}`}
                          title={clipHint(it.title)}
                          onClick={(e) => clipClick(e, {
                            type: "fx", id: it.shotId, label: it.kindLabel, t0: it.start, t1: it.end, chat: it.chat,
                            locate: () => { onSeek(it.start); if (it.shotId) onShotExpand?.(it.shotId); },
                          })}
                          className="group/clip absolute flex cursor-pointer items-center gap-1 overflow-hidden rounded-[6px] border border-violet/35 bg-gradient-to-b from-violet/[0.15] to-violet/[0.07] px-1.5 text-[10px] leading-none text-violetd shadow-[inset_0_1px_0_rgba(255,255,255,0.7)] transition hover:z-10 hover:border-violet/65 hover:brightness-97"
                          style={{
                            left: pct(it.start),
                            width: `max(24px, calc(${pct(it.end - it.start)} - 2px))`,
                            top: 4 + lane * FX_LANE_H,
                            height: FX_LANE_H - 4,
                          }}
                        >
                          <span className="shrink-0 rounded bg-violet/18 px-1 py-px text-[9px] font-semibold text-violetd">
                            {it.kindLabel}
                          </span>
                          {it.text && (
                            <span className="min-w-0 truncate select-text text-[10px] text-ink2">
                              {it.text}
                            </span>
                          )}
                        </div>
                      );
                    })}
                    {watermarks.map((wm, i) => (
                      <div
                        key={`wm_${i}`}
                        title={clipHint(wm.title)}
                        onClick={(e) => clipClick(e, {
                          type: "fx", label: "水印", t0: wm.start, t1: wm.end, chat: wm.chat,
                          locate: () => onSeek(wm.start),
                        })}
                        style={{
                          left: pct(wm.start),
                          width: `calc(${pct(wm.end - wm.start)} - 2px)`,
                          top: 4 + (creativeFx.length ? fxPacked.laneN * FX_LANE_H : 0),
                          height: 15,
                        }}
                        className="group/clip absolute flex cursor-pointer items-center gap-1.5 overflow-hidden rounded-[5px] border border-dashed border-line2 bg-raise px-1.5 text-[9.5px] text-ink4 transition hover:z-10 hover:border-line2 hover:text-ink3"
                      >
                        <span className="shrink-0 font-medium">水印</span>
                        <span className="truncate select-text">{wm.text}</span>
                      </div>
                    ))}
                  </>
                )}

                {tr.key === "b" && bItems.map((it, i) => (
                  it.end > it.start ? (
                    <div
                      key={`b_${i}`}
                      title={clipHint(it.title)}
                      onClick={(e) => clipClick(e, {
                        type: "bshot", id: it.id, label: it.id, t0: it.start, t1: it.end, chat: it.chat,
                        locate: () => { onSeek(it.start); onShotExpand?.(it.id); },
                      })}
                      className="group/clip absolute flex cursor-pointer items-center gap-1.5 overflow-hidden rounded-[6px] border border-warn/45 bg-gradient-to-b from-warn/[0.18] to-warn/[0.08] px-1.5 text-[10px] leading-none text-warnd shadow-[inset_0_1px_0_rgba(255,255,255,0.7)] transition hover:z-10 hover:border-warn/70 hover:brightness-97"
                      style={{
                        left: pct(it.start),
                        width: `max(24px, calc(${pct(it.end - it.start)} - 2px))`,
                        top: 4 + (bPacked.laneOf[i] || 0) * B_LANE_H,
                        height: B_LANE_H - 4,
                      }}
                    >
                      <span className="shrink-0 rounded bg-warn/20 px-1 py-px font-mono text-[9px] font-semibold text-warnd">
                        {it.id}
                      </span>
                      <span className="min-w-0 truncate select-text text-ink2">{it.action}</span>
                      <span className="ml-auto shrink-0 font-mono text-[9px] tabular-nums opacity-75">
                        {(it.end - it.start).toFixed(1)}s
                      </span>
                    </div>
                  ) : (
                    <span
                      key={`b_unplaced_${i}`}
                      title={clipHint(it.title)}
                      onClick={(e) => clipClick(e, {
                        type: "bshot", id: it.id, label: it.id, chat: it.chat,
                        locate: () => onShotExpand?.(it.id),
                      })}
                      className="absolute top-1/2 h-2 w-2 -translate-y-1/2 cursor-pointer rounded-full bg-warn"
                      style={{ left: pct(it.start) }}
                    />
                  )
                ))}

                {tr.key === "a" && aItems.map((it, i) => {
                  const isActive = cur >= it.start - 0.02 && cur < it.end;
                  const durLabel = `${(it.end - it.start).toFixed(1)}s`;
                  return (
                    <div
                      key={`a_${it.id}_${i}`}
                      title={clipHint(it.title)}
                      onClick={(e) => clipClick(e, {
                        type: "shot", id: it.id, label: it.id, t0: it.start, t1: it.end, chat: it.chat,
                        locate: () => { onSeek(it.start); onShotExpand?.(it.id); },
                      })}
                      className={`group/clip absolute top-[5px] flex h-[38px] cursor-pointer flex-col justify-between overflow-hidden rounded-[8px] border px-2 py-1 shadow-[inset_0_1px_0_rgba(255,255,255,0.22),0_1px_2px_rgba(0,0,0,0.06)] transition ${
                        it.isB
                          ? `border-warn/45 bg-gradient-to-b from-warns to-warns/60 text-warnd ${isActive ? "ring-2 ring-warn/45 border-warn z-10" : "hover:border-warn/70 hover:z-10"}`
                          : `border-acc/38 bg-gradient-to-b from-accs to-accs/60 text-accd ${isActive ? "ring-2 ring-acc/40 border-acc z-10" : "hover:border-acc/65 hover:z-10"}`
                      }`}
                      style={{
                        left: pct(it.start),
                        width: `max(22px, calc(${pct(it.end - it.start)} - 2px))`,
                      }}
                    >
                      <div className="flex items-center gap-1 leading-none">
                        <span className={`shrink-0 select-text rounded px-1 py-px font-mono text-[9px] font-semibold leading-none text-white ${
                          it.isB ? "bg-warn" : "bg-acc"
                        }`}>
                          {it.id}
                        </span>
                        {it.isB && <span className="truncate text-[9px] font-medium opacity-80">叙事镜</span>}
                        <span className="ml-auto shrink-0 font-mono text-[9px] tabular-nums opacity-75">
                          {durLabel}
                        </span>
                      </div>
                      {it.text && (
                        <div className="truncate select-text text-[10px] leading-3.5 text-ink2/90">
                          {it.text}
                        </div>
                      )}
                    </div>
                  );
                })}

                {tr.key === "sub" && subItems.map((it, i) => (
                  <div
                    key={`sub_${i}`}
                    title={clipHint(it.title)}
                    onClick={(e) => clipClick(e, {
                      type: "sub", label: "字幕", t0: it.start, t1: it.end, chat: it.chat,
                      locate: () => onSeek(it.start),
                    })}
                    className="group/clip absolute top-1/2 flex h-[19px] -translate-y-1/2 cursor-pointer items-center overflow-hidden rounded-[5px] border border-line bg-card/95 px-1.5 text-[10px] leading-none text-ink2 shadow-2xs transition hover:z-10 hover:border-line2"
                    style={{
                      left: pct(it.start),
                      width: `max(16px, calc(${pct(it.end - it.start)} - 2px))`,
                    }}
                  >
                    <span className="truncate select-text">{it.text}</span>
                  </div>
                ))}

                {tr.key === "sfx" && sfxItems.map((it, i) => {
                  const flipLeft = it.at / total > 0.82;
                  return (
                    <div
                      key={`sfx_${i}`}
                      title={clipHint(it.title)}
                      onClick={(e) => clipClick(e, {
                        type: "sfx", id: it.id, label: it.name, t0: it.at, chat: it.chat,
                        locate: () => onSeek(it.at),
                      })}
                      className="group/clip absolute inset-y-0 z-10 cursor-pointer"
                      style={{ left: pct(it.at) }}
                    >
                      <span className="absolute top-1 bottom-1 left-0 w-[1.5px] bg-warn" />
                      <span className="absolute bottom-1 left-[-2px] h-1.5 w-1.5 rounded-full bg-warn" />
                      <span
                        className={`absolute top-1 flex h-[18px] max-w-[144px] items-center gap-1 rounded-md border border-warn/40 bg-warns/95 px-1.5 text-[9.5px] font-medium leading-none text-warnd shadow-2xs transition group-hover/clip:border-warn ${
                          flipLeft ? "-translate-x-full -ml-1" : "ml-1.5"
                        }`}
                      >
                        <Icon name="zap" size={9} className="shrink-0" />
                        <span className="truncate">{it.name}</span>
                      </span>
                    </div>
                  );
                })}

                {tr.key === "bgm" && bgmItems.map((it, i) => {
                  const dur = Math.max(0.05, it.end - it.start);
                  const rawFi = Math.max(0, (it.fadeIn / dur) * 100);
                  const rawFo = Math.max(0, (it.fadeOut / dur) * 100);
                  const fadeScale = rawFi + rawFo > 100 ? 100 / (rawFi + rawFo) : 1;
                  const fiPct = rawFi * fadeScale;
                  const foPct = rawFo * fadeScale;
                  const hasNextBgm = i < bgmItems.length - 1;
                  const fiEnd = Number(fiPct.toFixed(4));
                  const foStart = Number((100 - foPct).toFixed(4));
                  const fiCtrl = Number((fiPct * 0.42).toFixed(4));
                  const foCtrl = Number((100 - foPct * 0.42).toFixed(4));
                  return (
                    <div
                      key={`bgm_${i}`}
                      title={clipHint(it.title)}
                      onClick={(e) => clipClick(e, {
                        type: "bgm", label: it.name, t0: it.start, t1: it.end, chat: it.chat,
                        locate: () => onSeek(it.start),
                      })}
                      className="group/clip absolute top-1/2 flex h-6 -translate-y-1/2 cursor-pointer items-center gap-1.5 overflow-hidden rounded-[4px] border border-ok/35 bg-gradient-to-b from-ok/[0.15] to-ok/[0.07] px-2 text-[10px] leading-none text-okd shadow-[inset_0_1px_0_rgba(255,255,255,0.75)] transition hover:z-10 hover:border-ok/60"
                      style={{
                        left: pct(it.start),
                        width: `max(36px, ${hasNextBgm ? `calc(${pct(it.end - it.start)} - 2px)` : pct(it.end - it.start)})`,
                      }}
                    >
                      {/* 微波纹纹理示意底 */}
                      <span
                        aria-hidden
                        className="pointer-events-none absolute inset-x-0 bottom-0 h-2.5 opacity-60"
                        style={{
                          backgroundImage: "repeating-linear-gradient(90deg, rgba(14,138,76,0.22) 0px, rgba(14,138,76,0.22) 1.5px, transparent 1.5px, transparent 4px)",
                        }}
                      />
                      {/* 1px 非缩放淡入 / 稳态 / 淡出音频包络线与外侧衰减遮罩 */}
                      {(fiPct > 0 || foPct > 0) && (
                        <>
                          <svg aria-hidden viewBox="0 0 100 100" preserveAspectRatio="none" className="pointer-events-none absolute inset-0 h-full w-full">
                            {fiPct > 0 && (
                              <path
                                d={`M 0 0 L ${fiEnd} 0 L ${fiEnd} 16 Q ${fiCtrl} 16, 0 100 Z`}
                                fill="rgba(255,255,255,0.46)"
                              />
                            )}
                            {foPct > 0 && (
                              <path
                                d={`M ${foStart} 0 L 100 0 L 100 100 Q ${foCtrl} 16, ${foStart} 16 Z`}
                                fill="rgba(255,255,255,0.46)"
                              />
                            )}
                            {fiPct > 0 && (
                              <path
                                d={`M 0 100 Q ${fiCtrl} 16, ${fiEnd} 16`}
                                fill="none"
                                stroke="rgba(14,138,76,0.62)"
                                strokeWidth="1"
                                vectorEffect="non-scaling-stroke"
                              />
                            )}
                            {foStart > fiEnd && (
                              <line
                                x1={fiEnd}
                                y1="16"
                                x2={foStart}
                                y2="16"
                                stroke="rgba(14,138,76,0.24)"
                                strokeWidth="1"
                                vectorEffect="non-scaling-stroke"
                              />
                            )}
                            {foPct > 0 && (
                              <path
                                d={`M ${foStart} 16 Q ${foCtrl} 16, 100 100`}
                                fill="none"
                                stroke="rgba(14,138,76,0.62)"
                                strokeWidth="1"
                                vectorEffect="non-scaling-stroke"
                              />
                            )}
                          </svg>
                          {fiPct > 0 && (
                            <span
                              aria-hidden
                              className="pointer-events-none absolute z-[1] h-[3.5px] w-[3.5px] -translate-x-1/2 -translate-y-1/2 rounded-full bg-ok ring-1 ring-white"
                              style={{ left: `${fiEnd}%`, top: "16%" }}
                            />
                          )}
                          {foPct > 0 && (
                            <span
                              aria-hidden
                              className="pointer-events-none absolute z-[1] h-[3.5px] w-[3.5px] -translate-x-1/2 -translate-y-1/2 rounded-full bg-ok ring-1 ring-white"
                              style={{ left: `${foStart}%`, top: "16%" }}
                            />
                          )}
                        </>
                      )}
                      <Icon name="music" size={10} className="relative z-[1] shrink-0" />
                      <span className="relative z-[1] shrink-0 select-text font-medium">{it.name}</span>
                      {it.meta && (
                        <span className="relative z-[1] min-w-0 truncate font-mono text-[9.5px] opacity-75">
                          · {it.meta}
                        </span>
                      )}
                    </div>
                  );
                })}
              </div>
            ))}
          </div>

          {/* 悬停预览引导细线 */}
          {hoverFrac != null && Math.abs(hoverFrac - frac) > 0.018 && (
            <div
              className="pointer-events-none absolute top-7 bottom-0 z-20 w-px bg-ink/20"
              style={{ left: `${(hoverFrac * 100).toFixed(3)}%` }}
            />
          )}

          {/* 连续贯穿播放头：标尺指示帽 + 全轨道光柱 */}
          <div
            className="pointer-events-none absolute inset-y-0 z-25"
            style={{ left: `${(frac * 100).toFixed(3)}%` }}
          >
            <div
              className={`absolute top-0.5 flex flex-col ${
                frac < 0.03 ? "left-0 translate-x-0 items-start" : frac > 0.97 ? "right-0 translate-x-0 items-end" : "-translate-x-1/2 items-center"
              }`}
            >
              <span className="rounded-[5px] bg-acc px-1.5 py-[2px] font-mono text-[9px] font-semibold leading-none tabular-nums text-white shadow-[0_2px_8px_rgba(0,122,255,0.42)]">
                {mmssTenths(cur)}
              </span>
            </div>
            <span className="absolute top-[15px] -translate-x-1/2 h-0 w-0 border-x-[4px] border-t-[4px] border-x-transparent border-t-acc" />
            <div className="absolute top-[18px] bottom-0 -translate-x-1/2 w-[1.5px] bg-acc shadow-[0_0_8px_rgba(0,122,255,0.48)]" />
          </div>
          {highlightedRange && <div className="pointer-events-none absolute inset-y-0 z-[28] border-x-2 border-acc bg-acc/15"
            style={{ left: pct(highlightedRange.start), width: pct(highlightedRange.end - highlightedRange.start) }}>
            <span className="sticky top-0.5 inline-block w-max rounded bg-acc px-1.5 py-1 font-mono text-[10px] leading-none text-white">
              {rangeLabel(highlightedRange)}
            </span>
          </div>}
        </div>
      </div>

      {!tl && (
        <div className="border-t border-line bg-card px-3 py-1.5 text-[11px] leading-4 text-ink4">
          该版本没有帧级时间轴（旧版本未落 timeline.json）——A 段按镜头时长累计、特效/sfx/ BGM 按画布文件轴点近似，精度低于帧级。
        </div>
      )}
    </div>
  );
}


function DesignPanel({ d, job }: { d: any; job: string }) {
  const content: string | null = d?.design_md_content || null;
  return (
    <div>
      <div className="mb-3 flex items-center gap-2">
        <Icon name="doc" size={15} className="text-ink4" />
        <span className="text-[14px] font-medium text-ink">设计稿</span>
        {content ? (
          <>
            <span className="truncate font-mono text-[11px] text-ink4" title={d.design_md}>
              {(d.design_md || "DESIGN.md").split("/").pop()}
            </span>
            <span className="ml-auto shrink-0"><CopyButton text={content} label="复制设计稿全文" /></span>
          </>
        ) : (
          <span className="text-[11px] text-ink4">Agent 定稿后写入，这里实时出现（本页自动刷新）</span>
        )}
      </div>
      {content ? (
        <div className="rounded-xl border border-line bg-card p-4 md:p-5">
          <Suspense fallback={<div role="status" className="space-y-2"><Skeleton className="h-4 w-2/3" /><Skeleton className="h-4 w-full" /></div>}>
            <Markdown text={content} jobBases={jobDirBases(job)} />
          </Suspense>
        </div>
      ) : (
        <Empty icon="doc" title="设计稿还没写"
          desc={`该工单还没有 DESIGN.md —— Agent 写完八维定稿/结构映射后会出现在这里（工单 ${job} 进行中时本页每 3 秒自动刷新）`} />
      )}
    </div>
  );
}

/* ── 口播稿（收进右列 tab）──────── */
function ScriptPanel({ shots, shotStarts, shotAt, onSeek }: {
  shots: Shot[]; shotStarts: number[]; shotAt: number; onSeek: (t: number) => void;
}) {
  return (
    <div>
      <div className="mb-3 flex items-center gap-2">
        <Icon name="doc" size={15} className="text-ink4" />
        <span className="text-[14px] font-medium text-ink">口播分镜稿</span>
        <span className="text-[11px] text-ink4">点击任意镜头跳转播放 · 逐段画面见「分镜」tab</span>
        {shots.length > 0 && (
          <span className="ml-auto shrink-0">
            <CopyButton text={shots.map((s) => `${s.id} ${s.text}`).join("\n")}
              label="复制全稿（含镜头号与时长，方便 reference）" />
          </span>
        )}
      </div>
      {shots.length === 0 ? (
        <Empty icon="doc" title="口播稿为空" desc="该工单还没有分镜文案" />
      ) : (
        <div className="space-y-2">
          {shots.map((s, i) => (
            <button key={s.id} onClick={() => { if (isSelecting()) return; onSeek(shotStarts[i]); }}
              className={`flex w-full items-start gap-3 rounded-xl border px-3.5 py-2.5 text-left shadow-card transition ${
                i === shotAt
                  ? "border-acc bg-accs/75 ring-1 ring-acc/15"
                  : "border-line bg-card hover:border-line2 hover:bg-raise/40"
              }`}>
              <span className={`mt-0.5 shrink-0 cursor-text select-text rounded-md px-1.5 py-0.5 font-mono text-[10.5px] font-medium ${
                i === shotAt ? "bg-acc text-white" : "bg-raise text-ink3"
              }`}>{s.id}</span>
              <span className="mt-1 shrink-0 font-mono text-[10.5px] tabular-nums text-ink4">{mmss(shotStarts[i] || 0)}</span>
              <span className="cursor-text select-text text-[13px] leading-5 text-ink">{s.text}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
