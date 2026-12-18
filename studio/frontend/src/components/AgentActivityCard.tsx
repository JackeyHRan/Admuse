import React, { useCallback, useEffect, useId, useMemo, useRef, useState } from "react";
import { api, mediaUrl } from "@/lib/api";
import {
  focusCanvasNode,
  getCanvasNodeIndexSnapshot,
  getCtxCanvasSnapshot,
  useCanvasNodeMeta,
} from "@/lib/assistantBus";
import {
  hasClosedBashDescription,
  isPendingReceivingTool,
  partialToolArgs,
} from "@/lib/partialToolArgs";
import {
  buildPhaseSummaries,
  buildSettledProcessSummary,
  extractCanvasToolNodeIds,
  fmtDurShort,
  fmtWaitCompact,
  inspectToolEvent,
  isPlanToolName,
  isSilentPlanToolEvent,
  parseSubmitProgress,
  planStepKey,
  resolvePlanState,
  SLOW_TOOL_MS,
  summarizeNotePreview,
  summarizePlan,
  translateToolCall,
  type ExecPhaseKey,
  type PhaseSummary,
  type PlanState,
  type PlanStep,
  type ToolExecStatus,
  type ToolLikeEvent,
  type ShellTaskInfo,
  type ToolReadableInfo,
  type TurnOutcome,
} from "@/lib/toolReadable";
import { CopyButton, hashPath, Icon, isSelecting, Link, SmoothCollapse, Spinner, Tag } from "@/components/ui";
import PlanChecklist, { type PlanLiveAction } from "@/components/PlanChecklist";
import ToolDetailPanel from "@/components/ToolDetailPanel";
import { Logo } from "@/components/Logo";
import Markdown from "@/components/Markdown";
import Video from "@/components/Video";

export interface ActivityMediaRef {
  kind: "image" | "video";
  path: string;
  v?: string;
}

export type ActivityTimelineItem =
  | { kind: "tool"; key: string; event: ToolLikeEvent; isLiveNew?: boolean; planStepId?: string }
  | {
      kind: "note";
      key: string;
      text: string;
      thinking?: string;
      thinkChannel?: string;
      planStepId?: string;
    }
  | {
      kind: "thinking";
      key: string;
      text: string;
      channel?: string;
      planStepId?: string;
    };

export interface LiveToolRun {
  id: string;
  name?: string;
  args?: any;
  out: string;
  startTs?: number;
  media?: ActivityMediaRef;
}

export interface ActivityLiveState {
  thinking: string;
  toolRaw: string;
  toolRawName?: string;
  toolName?: string;
  toolArgs?: any;
  toolOut: string;
  toolStartTs?: number;
  toolOrphan?: boolean;
  tools?: LiveToolRun[];
  toolMedia?: ActivityMediaRef;
  textStreaming?: boolean;
  compactNote?: string;
  retryNote?: string;
  gateNote?: string;
  gateAborted?: boolean;
  plan?: PlanState;
}

/* ── 实时秒表：startTs 从有变无时同步重置备用起点，避免工具切回思考时往回跳 ── */
function useLiveSeconds(active: boolean, startTs?: number): number | undefined {
  const fallbackStartRef = useRef<number | null>(null);
  const prevStartTsRef = useRef<number | undefined>(undefined);
  const [, setTick] = useState(0);

  if (!active) {
    fallbackStartRef.current = null;
    prevStartTsRef.current = undefined;
  } else if (startTs != null) {
    fallbackStartRef.current = null;
    prevStartTsRef.current = startTs;
  } else {
    if (prevStartTsRef.current != null || fallbackStartRef.current == null) {
      fallbackStartRef.current = Date.now() / 1000;
    }
    prevStartTsRef.current = undefined;
  }

  useEffect(() => {
    if (!active) return;
    const timer = window.setInterval(() => setTick((n) => (n + 1) % 1e9), 1000);
    return () => window.clearInterval(timer);
  }, [active, startTs]);

  if (!active) return undefined;
  const origin = startTs ?? fallbackStartRef.current;
  if (origin == null) return undefined;
  return Math.max(0, Math.floor(Date.now() / 1000 - origin));
}

/* ── O(末行长度) 提取实时输出最后一条非空行，避免对数 MB 日志做全量 split ── */
function lastNonEmptyLine(src: string): string {
  let end = src.length;
  while (end > 0) {
    while (end > 0) {
      const c = src.charCodeAt(end - 1);
      if (c === 10 || c === 13 || c === 32 || c === 9) end--;
      else break;
    }
    if (end === 0) return "";
    const nl = src.lastIndexOf("\n", end - 1);
    const line = src.slice(nl + 1, end).trim();
    if (line) return line;
    end = nl;
  }
  return "";
}

/* ── 思考过程折叠块（Apple 阻尼开合 + 柔雾滚动预览 + 拖选防误触 + 复制）── */
export function ThinkingPanel({
  text,
  live,
  channel,
  defaultOpen = false,
  className = "mb-2",
}: {
  text: string;
  live: boolean;
  channel?: string;
  defaultOpen?: boolean;
  className?: string;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const panelId = useId();

  useEffect(() => {
    if (defaultOpen) setOpen(true);
  }, [defaultOpen]);

  if (!text) return null;
  const label = channel === "summary" ? "思考摘要" : "思考过程";
  return (
    <div className={`min-w-0 max-w-full ${className} ${live ? "chat-step-breathe" : ""}`.trim()}>
      <button
        type="button"
        onClick={() => {
          if (isSelecting()) return;
          setOpen((o) => !o);
        }}
        className="flex w-full min-w-0 cursor-pointer items-center gap-1.5 rounded-lg px-1.5 py-0.5 text-[11.5px] text-ink4 transition duration-150 hover:bg-raise/75 hover:text-ink2 active:scale-[0.995] motion-reduce:transition-none motion-reduce:active:scale-100"
        aria-expanded={open}
        aria-controls={panelId}
        title={
          channel === "summary"
            ? "模型服务返回的可读思考摘要（原始思考为加密块）"
            : "点击展开或收起思考过程"
        }
      >
        <Icon
          name="sparkle"
          size={12}
          className={`shrink-0 transition-colors ${
            live ? "animate-pulse text-acc motion-reduce:animate-none" : "text-ink4"
          }`}
        />
        <span className={`shrink-0 ${live ? "ai-shimmer-text font-medium" : "font-medium text-ink3"}`}>
          {live ? "正在思考" : label}
        </span>
        {!open && (
          <span className="ai-thinking-preview-mask min-w-0 flex-1 truncate text-left text-ink4/90">
            {text.slice(-160)}
          </span>
        )}
        <span className="ml-auto hidden shrink-0 font-mono text-[11px] tabular-nums text-ink4/80 sm:inline">
          {text.length > 0 ? `${text.length} 字` : ""}
        </span>
        <Icon
          name="chevron"
          size={12}
          className={`shrink-0 text-ink4 transition-transform duration-[180ms] ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none ${
            open ? "rotate-180" : ""
          }`}
        />
      </button>
      <SmoothCollapse id={panelId} open={open} className="grid-cols-1 min-w-0">
        <div className="min-w-0 pt-1.5">
          <div className="relative min-w-0 overflow-hidden rounded-xl border border-line/70 bg-card">
            <div className="flex min-w-0 items-center justify-between gap-2 border-b border-line/50 bg-raise/35 px-2.5 py-1 text-[11px] text-ink4 sm:px-3">
              <span className="truncate">{label}</span>
              <CopyButton text={text} label="复制思考内容" />
            </div>
            <div className="max-h-60 min-w-0 select-text overflow-auto whitespace-pre-wrap break-words px-2.5 py-2 text-[12px] leading-5 text-ink3 sm:max-h-72 sm:px-3.5 sm:py-2.5 sm:leading-5.5">
              {text}
            </div>
          </div>
        </div>
      </SmoothCollapse>
    </div>
  );
}

/* ── read 读取的媒体缩略图（展开时间线即直接可见，无需二次点击）── */
export function ActivityMediaChip({
  media,
  compact = false,
  onEnlarge,
}: {
  media: ActivityMediaRef;
  compact?: boolean;
  onEnlarge?: (m: ActivityMediaRef) => void;
}) {
  const name = media.path.split("/").pop() || media.path;
  if (compact) {
    return (
      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          onEnlarge?.(media);
        }}
        title={`${name}（点击查看大图/视频）`}
        className="group/m inline-flex max-w-full min-w-0 cursor-pointer items-center gap-1.5 rounded-xl border border-line/80 bg-bg/75 p-1 pr-2 text-left transition duration-150 hover:border-acc/45 hover:bg-card active:scale-[0.985] motion-reduce:transition-none motion-reduce:active:scale-100"
      >
        {media.kind === "image" ? (
          <img
            src={mediaUrl(media.path, media.v)}
            alt={name}
            loading="lazy"
            className="h-7 w-7 shrink-0 rounded-lg border border-line/60 bg-raise object-cover transition duration-[180ms] group-hover/m:scale-[1.04] motion-reduce:transition-none motion-reduce:group-hover/m:scale-100"
          />
        ) : (
          <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-stage text-white">
            <Icon name="video" size={12} />
          </span>
        )}
        <span className="block min-w-0 flex-1">
          <span className="block text-[10.5px] leading-3.5 text-ink4">
            已查看{media.kind === "image" ? "图片" : "视频"}
          </span>
          <span className="block max-w-[160px] truncate text-[11.5px] font-medium leading-4 text-ink2 transition-colors group-hover/m:text-acc sm:max-w-[200px]">
            {name}
          </span>
        </span>
        <Icon name="expand" size={11} className="shrink-0 text-ink4/70 transition group-hover/m:text-acc" />
      </button>
    );
  }

  if (media.kind === "image") {
    return (
      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          onEnlarge?.(media);
        }}
        className="group/img block max-w-full min-w-0 cursor-pointer overflow-hidden rounded-xl border border-line bg-raise/50 transition duration-150 hover:border-acc/50 active:scale-[0.99] motion-reduce:transition-none motion-reduce:active:scale-100"
        title={`${name}（点击查看大图）`}
      >
        <img
          src={mediaUrl(media.path, media.v)}
          alt={name}
          loading="lazy"
          className="max-h-36 w-auto max-w-full object-contain transition duration-[180ms] group-hover/img:scale-[1.02] motion-reduce:transition-none motion-reduce:group-hover/img:scale-100"
        />
      </button>
    );
  }

  return (
    <div className="flex max-w-full min-w-0 flex-wrap items-start gap-2">
      <Video
        src={mediaUrl(media.path, media.v)}
        controls
        className="max-h-36 min-w-0 max-w-full rounded-xl border border-line bg-black"
      />
      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          onEnlarge?.(media);
        }}
        title="放大播放"
        className="inline-flex h-7 shrink-0 cursor-pointer items-center gap-1 rounded-lg border border-line bg-card px-2 text-[11px] font-medium text-ink3 transition duration-150 hover:bg-raise hover:text-ink active:scale-[0.96] motion-reduce:transition-none motion-reduce:active:scale-100"
      >
        <Icon name="expand" size={11} />
        <span>放大</span>
      </button>
    </div>
  );
}

function canvasTypeIconForPill(type?: string): string {
  switch (type) {
    case "image": return "image";
    case "video": return "video";
    case "imported_film": return "film";
    case "audio": return "music";
    case "smart_film": return "clapperboard";
    case "section": return "layers";
    default: return "canvas";
  }
}

function CanvasNodePill({ id, canvasCid }: { id: string; canvasCid?: string | null }) {
  const entry = useCanvasNodeMeta(id, canvasCid);
  const label = entry?.title || `@节点:${id}`;
  return (
    <button
      type="button"
      onClick={(e) => {
        e.stopPropagation();
        const activeCtx = getCtxCanvasSnapshot();
        if (canvasCid && activeCtx?.cid !== canvasCid) {
          window.location.hash = hashPath("canvas", canvasCid);
          return;
        }
        if (activeCtx) {
          focusCanvasNode(id);
        }
      }}
      title={
        canvasCid && getCtxCanvasSnapshot()?.cid !== canvasCid
          ? `打开所属画布（${canvasCid}）查看节点 ${id}`
          : entry?.title
            ? `点击定位画布节点：${entry.title} (${id})`
            : `点击定位画布节点 ${id}`
      }
      className="inline-flex max-w-[168px] cursor-pointer items-center gap-1 rounded-full bg-accs px-2 py-0.5 text-[11px] font-medium leading-4 text-accd ring-1 ring-inset ring-acc/20 transition hover:bg-acc hover:text-white active:scale-[0.97]"
    >
      <Icon name={canvasTypeIconForPill(entry?.type)} size={10} className="shrink-0" />
      <span className="truncate">{label}</span>
    </button>
  );
}

function CanvasNodePillRow({
  ids,
  maxVisible = 6,
  className = "",
  canvasCid,
}: {
  ids: string[];
  maxVisible?: number;
  className?: string;
  canvasCid?: string | null;
}) {
  if (!ids || ids.length === 0) return null;
  const visible = ids.slice(0, maxVisible);
  const overflow = ids.length - visible.length;
  const snapIndex = overflow > 0 ? getCanvasNodeIndexSnapshot(canvasCid) : undefined;
  return (
    <div className={`flex flex-wrap items-center gap-1 ${className}`}>
      {visible.map((id) => (
        <CanvasNodePill key={id} id={id} canvasCid={canvasCid} />
      ))}
      {overflow > 0 && (
        <span
          title={ids.slice(maxVisible).map((id) => snapIndex?.[id]?.title || id).join("、")}
          className="inline-flex items-center rounded-full bg-raise px-1.5 py-0.5 font-mono text-[10.5px] text-ink4"
        >
          +{overflow}
        </span>
      )}
    </div>
  );
}

/* ── 单条工具微卡片（带时间线节点 + 阻尼展开 + 拖选保护 + 批量展开联动）── */
const ToolStepCard = React.memo(function ToolStepCard({
  stepKey,
  index,
  name,
  args,
  rawArgs,
  out,
  status,
  shellTask,
  timedOut,
  preInfo,
  durMs,
  startTs,
  orphan,
  receiving,
  mediaKind,
  mediaPath,
  mediaV,
  thinking,
  thinkChannel,
  open: controlledOpen,
  isLiveNew = false,
  onToggleStep,
  onMedia,
  onOpenFile,
  onOpenJob,
  onOpenCommand,
  canvasCid,
}: {
  stepKey: string;
  index?: number;
  name?: string;
  args?: any;
  rawArgs?: string;
  out?: string;
  status: ToolExecStatus;
  shellTask?: ShellTaskInfo;
  timedOut?: boolean;
  preInfo?: ToolReadableInfo;
  durMs?: number;
  startTs?: number;
  orphan?: boolean;
  receiving?: boolean;
  mediaKind?: "image" | "video";
  mediaPath?: string;
  mediaV?: string;
  thinking?: string;
  thinkChannel?: string;
  open: boolean;
  isLiveNew?: boolean;
  onToggleStep: (key: string, nextOpen: boolean) => void;
  onMedia?: (m: ActivityMediaRef) => void;
  onOpenFile?: (path: string) => void;
  onOpenJob?: (job: string) => void;
  onOpenCommand?: (task: ShellTaskInfo, anchor: HTMLElement) => void;
  canvasCid?: string | null;
}) {
  const outRef = useRef<HTMLDivElement>(null);
  const detailId = useId();
  const media = useMemo<ActivityMediaRef | undefined>(
    () => (mediaKind && mediaPath ? { kind: mediaKind, path: mediaPath, v: mediaV } : undefined),
    [mediaKind, mediaPath, mediaV],
  );

  useEffect(() => {
    if (status === "running" && controlledOpen && outRef.current) {
      outRef.current.scrollTop = outRef.current.scrollHeight;
    }
  }, [status, controlledOpen, out]);

  const [shellError, setShellError] = useState("");
  const running = status === "running";
  const liveSec = useLiveSeconds(running || status === "background", startTs ?? shellTask?.started_at ?? undefined);
  const rawSlice = rawArgs ? (controlledOpen ? rawArgs : rawArgs.slice(0, 2000)) : "";
  const resolvedArgs = useMemo(
    () => args ?? (rawSlice ? partialToolArgs(name, rawSlice) : undefined),
    [args, name, rawSlice],
  );
  const pendingReceiving = isPendingReceivingTool(name, resolvedArgs, Boolean(receiving));
  const info = useMemo(
    () =>
      preInfo ??
      (pendingReceiving
        ? translateToolCall(undefined, undefined, { orphan, receiving: true })
        : translateToolCall(name, resolvedArgs, { orphan, receiving })),
    [preInfo, pendingReceiving, name, resolvedArgs, orphan, receiving],
  );
  const progress = useMemo(
    () => (running && name === "submit_job" ? parseSubmitProgress(out || "") : null),
    [running, name, out],
  );
  const isSlow = (durMs ?? 0) >= SLOW_TOOL_MS || (liveSec ?? 0) * 1000 >= SLOW_TOOL_MS;
  const isWarnStatus =
    status === "stopped" || status === "restarted" || status === "blocked" || status === "partial";

  // 单步没走通不改整卡底色：失败多半是中途可自愈的探测，整卡保持中性，
  // 只在右侧留一枚小黄叹号；暖黄只留给整轮最终失败的收口摘要。
  const cardTone = running
    ? "border-acc/40 bg-card shadow-card ring-1 ring-inset ring-acc/20"
    : "border-line/80 bg-card hover:border-line2";

  const nodeDotTone = running
    ? "bg-acc live-ring-breathe"
    : status === "failed"
      ? "bg-warnd ring-2 ring-warns"
      : isWarnStatus
        ? "bg-warn ring-2 ring-warns"
        : "bg-ok/85";

  return (
    <div className={`relative min-w-0 pl-5 ${isLiveNew ? "chat-step-breathe" : ""}`}>
      {/* 左侧时间线节点 */}
      <span
        aria-hidden
        className={`absolute left-[5px] top-[16px] z-[1] h-[7px] w-[7px] rounded-full transition-colors ${nodeDotTone}`}
      />

      {/* 只有密文、没有明文的轮次不单独留一行：密文对用户没有任何可读信息 */}
      {thinking ? (
        <ThinkingPanel text={thinking} live={false} channel={thinkChannel} className="mb-1.5" />
      ) : null}

      <div className={`min-w-0 overflow-hidden rounded-xl border transition-colors duration-150 motion-reduce:transition-none ${cardTone}`}>
        <button
          type="button"
          aria-expanded={controlledOpen}
          aria-controls={detailId}
          onClick={() => {
            if (isSelecting()) return;
            onToggleStep(stepKey, !controlledOpen);
          }}
          className="flex min-h-[32px] w-full min-w-0 cursor-pointer items-center gap-1.5 px-2 py-1.5 text-left transition duration-150 hover:bg-raise/45 active:scale-[0.996] motion-reduce:transition-none motion-reduce:active:scale-100 sm:gap-2 sm:px-2.5"
        >
          {/* 语义图标 */}
          <span className="flex h-[18px] w-[18px] shrink-0 items-center justify-center rounded-full bg-raise/80">
            {running ? (
              <Spinner size={11} className="text-acc" />
            ) : status === "failed" || status === "partial" ? (
              <Icon name="alert" size={11} className="text-warnd" />
            ) : isWarnStatus ? (
              <Icon name="clock" size={11} className="text-warnd" />
            ) : (
              <Icon name={info.icon} size={11} className="text-ink3" />
            )}
          </span>

          {/* 可读中文标题 + 对象 */}
          <span className="flex min-w-0 flex-1 items-center gap-1 sm:gap-1.5">
            {index != null && (
              <span className="shrink-0 font-mono text-[11px] tabular-nums text-ink4">
                {String(index).padStart(2, "0")}
              </span>
            )}
            <span
              className={`min-w-0 truncate text-[12.5px] font-medium leading-5 ${
                running ? "ai-shimmer-text" : "text-ink"
              }`}
              title={progress?.stage || info.title}
            >
              {progress?.stage || info.action}
            </span>
            {info.target && (
              <span
                className={`min-w-0 truncate text-[11.5px] text-ink3 ${progress?.stage ? "hidden sm:inline" : ""}`}
                title={info.target}
              >
                {info.target}
              </span>
            )}
            {info.tags.slice(0, 2).map((t) => (
              <span
                key={t}
                className="hidden shrink-0 rounded-full bg-raise px-1.5 py-px text-[11px] text-ink3 sm:inline-block"
              >
                {t}
              </span>
            ))}
          </span>

          {/* 右侧：进度 / 耗时 / 状态 */}
          <span className="flex shrink-0 items-center gap-1 sm:gap-1.5">
            {running && progress?.percent != null && (
              <span className="flex shrink-0 items-center gap-1.5">
                <span className="hidden h-1.5 w-14 overflow-hidden rounded-full bg-ink4/20 sm:block">
                  <span
                    className="progress-shimmer block h-full rounded-full bg-acc transition-[width] duration-[180ms] ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none"
                    style={{ width: `${progress.percent}%` }}
                  />
                </span>
                <span className="font-mono text-[11px] font-semibold tabular-nums text-accd">
                  {progress.percent}%
                </span>
              </span>
            )}
            {running && receiving && !name && (
              <span className="hidden text-[11px] text-ink4 sm:inline">正在生成调用参数</span>
            )}
            {(running || status === "background") && liveSec != null && (
              <span
                className={`inline-flex shrink-0 items-center gap-1 font-mono text-[11px] tabular-nums ${
                  isSlow ? "text-warnd" : "text-ink3"
                }`}
              >
                {isSlow && <Icon name="clock" size={11} />}
                <span>{fmtWaitCompact(liveSec)}</span>
              </span>
            )}
            {!running && durMs != null && (
              <span
                className={`inline-flex shrink-0 items-center gap-1 font-mono text-[11px] tabular-nums ${
                  isSlow ? "rounded-full bg-warns/70 px-1.5 py-px text-warnd" : "text-ink4"
                }`}
                title={isSlow ? `该步骤耗时较长（${fmtDurShort(durMs)}）` : `耗时 ${fmtDurShort(durMs)}`}
              >
                {isSlow && <Icon name="clock" size={11} />}
                <span>{fmtDurShort(durMs)}</span>
              </span>
            )}
            {status === "failed" && (
              <span
                className="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-warns/80"
                title="这一步没走通，点开可看详情"
                aria-label="这一步没走通"
              >
                <Icon name="alert" size={10} className="text-warnd" />
              </span>
            )}
            {status === "stopped" && <Tag tone="warn">已停</Tag>}
            {status === "restarted" && <Tag tone="warn">已接续</Tag>}
            {status === "blocked" && <Tag tone="warn">需确认</Tag>}
            {status === "background" && <Tag tone="info">{shellTask?.status === "queued" ? "后台排队中" : "后台运行中"}</Tag>}
            {(timedOut || shellTask?.timed_out) && <Tag tone="warn">运行超时</Tag>}
            {status === "denied" && <Tag tone="warn">策略拦截</Tag>}
            {status === "partial" && <Tag tone="warn">部分失败</Tag>}
            <Icon
              name="chevron"
              size={12}
              className={`shrink-0 text-ink4 transition-transform duration-[180ms] ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none ${
                controlledOpen ? "rotate-180" : ""
              }`}
            />
          </span>
        </button>

        {/* canvas_* 工具涉及的画布节点可点击胶囊（上限 6 枚 + +N 溢出） */}
        {(() => {
          const nodeIds = extractCanvasToolNodeIds(name, resolvedArgs ?? rawArgs, out);
          if (nodeIds.length === 0) return null;
          return <CanvasNodePillRow ids={nodeIds} canvasCid={canvasCid} className="px-2 pb-1.5 pt-0 sm:px-2.5 sm:pb-2" />;
        })()}

        {/* read 读取到的参考图/视频：收起态直接露出紧凑缩略胶囊 */}
        {media && !controlledOpen && (
          <div className="min-w-0 max-w-full px-2 pb-1.5 pt-0 sm:px-2.5 sm:pb-2">
            <ActivityMediaChip media={media} compact onEnlarge={onMedia} />
          </div>
        )}

        {/* 单步详情阻尼折叠 */}
        <SmoothCollapse id={detailId} open={controlledOpen} className="grid-cols-1 min-w-0">
          <ToolDetailPanel
            name={name}
            args={resolvedArgs ?? rawArgs}
            out={out}
            status={status}
            durMs={durMs}
            liveSec={liveSec}
            outputRef={outRef}
            onOpenFile={onOpenFile}
            onOpenJob={onOpenJob}
          />
          {shellTask && (
            <div className="flex flex-wrap items-center gap-2 px-3 pb-2 text-[12px] text-ink3">
              {shellTask.exit_code != null && <span>退出码 {shellTask.exit_code}</span>}
              {shellTask.kind === "agent" && (
                <Link to={["chat", `${shellTask.sid}/agents/${shellTask.id}`]}
                  className="inline-flex items-center gap-1 rounded-md border border-line px-2 py-1 text-acc hover:bg-raise">
                  打开子 Agent 对话
                  <Icon name="forward" size={11} />
                </Link>
              )}
              {shellTask.kind === "shell" && shellTask.handoff && onOpenCommand && (
                <button type="button" aria-haspopup="dialog"
                  onClick={(event) => onOpenCommand(shellTask, event.currentTarget)}
                  className="rounded-md border border-line px-2 py-1 text-acc hover:bg-raise">
                  查看命令输入与输出
                </button>
              )}
              {shellError && <span role="alert">{shellError}</span>}
            </div>
          )}
          {media && (
            <div className="min-w-0 overflow-hidden border-t border-line/60 bg-bg/45 px-2.5 py-2 sm:px-3">
              <ActivityMediaChip media={media} onEnlarge={onMedia} />
            </div>
          )}
        </SmoothCollapse>
      </div>
    </div>
  );
});

/* ── 抽屉内动作类型筛选标签（无方向箭头、无脉冲点、无虚假 ✓，仅客观统计与点击筛选）── */
function CategoryFilterChips({
  phases,
  totalCount,
  selected,
  onSelect,
  showIssues = false,
}: {
  phases: PhaseSummary[];
  totalCount: number;
  selected: ExecPhaseKey | null;
  onSelect: (key: ExecPhaseKey | null) => void;
  showIssues?: boolean;
}) {
  if (phases.length < 2) return null;
  const isAll = selected === null;
  return (
    <div className="flex min-w-0 max-w-full flex-wrap items-center gap-1 text-[11px]" role="group" aria-label="按操作类型筛选">
      <button
        type="button"
        aria-pressed={isAll}
        onClick={(e) => {
          e.stopPropagation();
          onSelect(null);
        }}
        title="查看全部操作记录"
        className={`inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-full px-1.5 py-0.5 font-medium leading-4 transition duration-150 active:scale-[0.96] motion-reduce:transition-none motion-reduce:active:scale-100 sm:px-2 ${
          isAll
            ? "bg-acc text-white ring-1 ring-acc/30"
            : "bg-raise/90 text-ink3 hover:bg-press/80 hover:text-ink"
        }`}
      >
        <span>全部</span>
        <span className="font-mono text-[11px] tabular-nums opacity-80">{totalCount}</span>
      </button>
      {phases.map((p) => {
        const isSel = selected === p.key;
        const hasIssue = showIssues && p.failed > 0;
        const baseCls = isSel
          ? "bg-acc text-white ring-1 ring-acc/30"
          : hasIssue
            ? "bg-warns/70 text-warnd hover:bg-warns"
            : "bg-raise/90 text-ink3 hover:bg-press/80 hover:text-ink";
        const failHint = hasIssue ? `（含 ${p.failed} 步未走通）` : "";

        return (
          <button
            key={p.key}
            type="button"
            aria-pressed={isSel}
            onClick={(e) => {
              e.stopPropagation();
              onSelect(isSel ? null : p.key);
            }}
            title={isSel ? "点击恢复查看全部操作" : `筛选「${p.label}」类操作${failHint}`}
            className={`inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-full px-1.5 py-0.5 font-medium leading-4 transition duration-150 active:scale-[0.96] motion-reduce:transition-none motion-reduce:active:scale-100 sm:px-2 ${baseCls}`}
          >
            {hasIssue && (
              <span
                aria-hidden="true"
                className={`h-1.5 w-1.5 shrink-0 rounded-full ${isSel ? "bg-white/90" : "bg-warn"}`}
              />
            )}
            <span>{p.shortLabel}</span>
            <span className="font-mono text-[11px] tabular-nums opacity-80">{p.count}</span>
          </button>
        );
      })}
    </div>
  );
}

interface PlanStepGroup {
  key: string;
  title: string;
  step?: PlanStep;
  stepNum?: number;
  items: ActivityTimelineItem[];
  hasLive: boolean;
  /** 本步骤当前正处于执行中的 in_progress 态（不随工具间隙的毫秒级清空而闪烁） */
  isActiveStep: boolean;
  toolCount: number;
  failedCount: number;
  totalDurMs: number;
}

/* ── 主组件：执行中 = Apple 呼吸工作卡；完成后 = 轻量可读摘要胶囊；展开 = 平滑时间线详情 ── */
function AgentActivityCard({
  foldKey,
  items,
  plan,
  hideInlinePlan = false,
  live,
  isActive,
  turnOutcome,
  showAvatar = false,
  open,
  onToggle,
  onMedia,
  onOpenFile,
  onOpenUrl,
  onOpenJob,
  onOpenCommand,
  jobBases,
  canvasCid,
}: {
  foldKey: string;
  items: ActivityTimelineItem[];
  plan?: PlanState | null;
  hideInlinePlan?: boolean;
  live?: ActivityLiveState | null;
  isActive: boolean;
  turnOutcome?: TurnOutcome;
  showAvatar?: boolean;
  open: boolean;
  onToggle: (foldKey: string) => void;
  onMedia?: (m: ActivityMediaRef) => void;
  onOpenFile?: (path: string) => void;
  onOpenUrl?: (url: string, title?: string) => void;
  onOpenJob?: (job: string) => void;
  onOpenCommand?: (task: ShellTaskInfo, anchor: HTMLElement) => void;
  jobBases?: string[];
  canvasCid?: string | null;
}) {
  const [selectedPhase, setSelectedPhase] = useState<ExecPhaseKey | null>(null);
  const [followLiveLog, setFollowLiveLog] = useState(false);
  const [openSteps, setOpenSteps] = useState<Record<string, boolean>>({});
  const [openPlanGroups, setOpenPlanGroups] = useState<Record<string, boolean>>({});
  const [focusedPlanStep, setFocusedPlanStep] = useState<string | null>(null);
  const planGroupRefs = useRef<Record<string, HTMLDivElement | null>>({});
  const [focusLiveThink, setFocusLiveThink] = useState(false);
  const [thinkSeg, setThinkSeg] = useState(0);
  const drawerId = useId();

  const handleToggleCard = useCallback(() => onToggle(foldKey), [onToggle, foldKey]);

  const toolItems = useMemo(
    () =>
      items.filter(
        (it): it is Extract<ActivityTimelineItem, { kind: "tool" }> =>
          it.kind === "tool" && !isSilentPlanToolEvent(it.event),
      ),
    [items],
  );
  const toolEvents = useMemo(() => toolItems.map((it) => it.event), [toolItems]);
  const stepNumberMap = useMemo(() => {
    const map = new Map<string, number>();
    toolItems.forEach((it, idx) => map.set(it.key, idx + 1));
    return map;
  }, [toolItems]);

  const noteCount = useMemo(() => items.filter((it) => it.kind === "note").length, [items]);
  const latestNote = useMemo(() => {
    for (let i = items.length - 1; i >= 0; i--) {
      const it = items[i];
      if (it.kind === "note" && it.text.trim()) return it;
    }
    return null;
  }, [items]);
  const latestNotePreview = useMemo(
    () => (latestNote ? summarizeNotePreview(latestNote.text) : ""),
    [latestNote],
  );
  const hasThinking = useMemo(
    () => items.some((it) => it.kind === "thinking" || (it.kind === "tool" && !!it.event.thinking)),
    [items],
  );

  const rawLiveName = live?.toolName || live?.toolRawName;
  const hasLiveTool = !!(live && !isPlanToolName(rawLiveName) && (live.toolRaw || live.toolName || live.toolOrphan));
  const liveName = hasLiveTool ? rawLiveName : undefined;
  const liveReceiving = !!(hasLiveTool && live && live.toolRaw && !live.toolName);
  const liveRawSlice = hasLiveTool && live?.toolRaw ? live.toolRaw.slice(0, 2000) : "";
  const liveArgs = useMemo(
    () => (hasLiveTool ? live?.toolArgs ?? (liveRawSlice ? partialToolArgs(liveName, liveRawSlice) : undefined) : undefined),
    [hasLiveTool, live?.toolArgs, liveRawSlice, liveName],
  );
  const isWaitingToolHeader = Boolean(
    hasLiveTool && isPendingReceivingTool(liveName, liveArgs, liveReceiving),
  );
  const liveInfo = useMemo(
    () =>
      hasLiveTool && !isWaitingToolHeader
        ? translateToolCall(liveName, liveArgs, {
            orphan: live?.toolOrphan && !liveName,
            receiving: liveReceiving,
          })
        : null,
    [hasLiveTool, isWaitingToolHeader, liveName, liveArgs, live?.toolOrphan, liveReceiving],
  );
  const liveProgress = useMemo(
    () => (hasLiveTool && liveName === "submit_job" ? parseSubmitProgress(live?.toolOut || "") : null),
    [hasLiveTool, liveName, live?.toolOut],
  );
  const liveOutTail = useMemo(
    () => (!liveProgress && hasLiveTool && live?.toolOut ? lastNonEmptyLine(live.toolOut) : ""),
    [liveProgress, hasLiveTool, live?.toolOut],
  );

  // 解耦「收起态是否行内重复渲染清单」与「抽屉内完整计划及按计划项分组」：
  // 即使底部 FloatingPlanDock 正在显示（hideInlinePlan=true），点开抽屉仍完整保留计划与按步骤分组明细
  const settledSummary = useMemo(
    () =>
      buildSettledProcessSummary({
        tools: toolEvents,
        noteCount,
        hasThinking,
        turnOutcome,
        plan,
      }),
    [toolEvents, noteCount, hasThinking, turnOutcome, plan],
  );
  const resolvedPlan = useMemo(() => {
    if (!plan || !plan.steps.length) return null;
    if (isActive) return plan;
    return resolvePlanState(plan, {
      isActive: false,
      normalSettled: settledSummary.normalSettled,
    });
  }, [plan, isActive, settledSummary.normalSettled]);
  const hasPlan = !!(resolvedPlan && resolvedPlan.steps.length > 0);
  const showInlinePlan = hasPlan && !hideInlinePlan;
  const planStats = useMemo(
    () => (resolvedPlan ? summarizePlan(resolvedPlan.steps) : null),
    [resolvedPlan],
  );
  const activePlanStep = useMemo(() => {
    if (!resolvedPlan) return null;
    const inProg = resolvedPlan.steps.filter((s) => s.status === "in_progress");
    return inProg.length === 1 ? inProg[0] : null;
  }, [resolvedPlan]);
  const firstInProgressStep = useMemo(
    () => resolvedPlan?.steps.find((s) => s.status === "in_progress") ?? null,
    [resolvedPlan],
  );
  const hasLiveThinking = Boolean(live?.thinking);
  const isTextStreaming = Boolean(live?.textStreaming);
  const activePhase: ExecPhaseKey | null =
    isActive && hasLiveTool && !isWaitingToolHeader ? liveInfo?.phase ?? "other" : null;
  const drawerPhases = useMemo(
    () => (activePhase ? buildPhaseSummaries(toolEvents, activePhase) : settledSummary.phases),
    [toolEvents, activePhase, settledSummary.phases],
  );

  // 展开抽屉按计划项分组：只要至少有 1 个计划步骤命中归属工具即启用分组与点击聚焦，否则平滑退化为常规时间线
  const planGrouping = useMemo(() => {
    if (!resolvedPlan || !resolvedPlan.steps.length) {
      return {
        usePlanGroups: false,
        groups: [] as PlanStepGroup[],
        trailingThinking: [] as ActivityTimelineItem[],
        stepToolCounts: {} as Record<string, number>,
        liveGroupKey: null as string | null,
      };
    }

    const liveTurnRunning = isActive && !isTextStreaming;
    const stepBuckets = resolvedPlan.steps.map((step, idx) => ({
      key: planStepKey(step),
      title: step.title,
      step,
      stepNum: idx + 1,
      items: [] as ActivityTimelineItem[],
      hasLive: false,
      isActiveStep: liveTurnRunning && step.status === "in_progress",
      toolCount: 0,
      failedCount: 0,
      totalDurMs: 0,
    }));
    const indexByKey = new Map<string, number>();
    stepBuckets.forEach((b, idx) => indexByKey.set(b.key, idx));

    const preItems: ActivityTimelineItem[] = [];
    const otherItems: ActivityTimelineItem[] = [];
    const trailingThinking: ActivityTimelineItem[] = [];
    let sawMatched = false;

    for (const it of items) {
      const bucketIdx = it.planStepId != null ? indexByKey.get(it.planStepId) : undefined;
      if (bucketIdx != null) {
        sawMatched = true;
        stepBuckets[bucketIdx].items.push(it);
      } else if (it.kind === "thinking" && !it.planStepId) {
        trailingThinking.push(it);
      } else if (!sawMatched) {
        preItems.push(it);
      } else {
        otherItems.push(it);
      }
    }

    // 活跃计划组锚定到正在执行的 in_progress 步骤本身，不依赖瞬态 hasLiveTool/hasLiveThinking，
    // 彻底避免每次工具完成 clearStream() 间隙把已展开分组猛地合上再弹开
    let liveGroupKey: string | null = null;
    if (liveTurnRunning && activePlanStep) {
      const k = planStepKey(activePlanStep);
      const idx = indexByKey.get(k);
      if (idx != null) {
        stepBuckets[idx].isActiveStep = true;
        stepBuckets[idx].hasLive = hasLiveTool || hasLiveThinking;
        liveGroupKey = k;
      }
    }

    const computeMetrics = (groupItems: ActivityTimelineItem[], hasLive: boolean) => {
      let toolCount = hasLive && hasLiveTool ? 1 : 0;
      let failedCount = 0;
      let totalDurMs = 0;
      for (const it of groupItems) {
        if (it.kind !== "tool") continue;
        // 计划节点只表明「这一步在制定/调整计划」，不计入操作步数（与卡片顶部步数口径一致）
        if (isPlanToolName(it.event.name)) continue;
        toolCount += 1;
        if (inspectToolEvent(it.event).status === "failed") failedCount += 1;
        if (typeof it.event.dur_ms === "number" && it.event.dur_ms > 0) totalDurMs += it.event.dur_ms;
      }
      return { toolCount, failedCount, totalDurMs };
    };

    const stepToolCounts: Record<string, number> = {};
    let matchedStepWithTools = 0;
    const groups: PlanStepGroup[] = [];

    if (preItems.length > 0) {
      const m = computeMetrics(preItems, false);
      groups.push({
        key: "__pre__",
        title: "前期调研与准备",
        items: preItems,
        hasLive: false,
        isActiveStep: false,
        ...m,
      });
    }

    for (const b of stepBuckets) {
      const m = computeMetrics(b.items, b.hasLive);
      stepToolCounts[b.key] = m.toolCount;
      if (m.toolCount > 0) matchedStepWithTools += 1;
      // 计划项全部渲染（哪怕本阶段这一轮没有命中归属的操作），避免阶段行整行消失
      // 让人误以为「调用被吞了」：空阶段显示为一行说明，明细仍在「前期调研与准备 / 其他操作」里
      groups.push({
        ...b,
        ...m,
        totalDurMs: m.totalDurMs > 0 ? m.totalDurMs : b.step.dur_ms ?? 0,
      });
    }

    if (otherItems.length > 0) {
      const m = computeMetrics(otherItems, false);
      groups.push({
        key: "__other__",
        title: "其他操作",
        items: otherItems,
        hasLive: false,
        isActiveStep: false,
        ...m,
      });
    }

    return {
      usePlanGroups: matchedStepWithTools >= 1,
      groups,
      trailingThinking,
      stepToolCounts,
      liveGroupKey,
    };
  }, [resolvedPlan, items, isActive, isTextStreaming, hasLiveTool, hasLiveThinking, activePlanStep]);

  // 当前活动步稳定 key（不因 tool_raw → running 或 toolStartTs 到达而重建）；落盘时自动迁移展开态
  const latestCall = live?.tools?.at(-1);
  const liveStepKey = latestCall ? `live-call-${latestCall.id}` : hasLiveTool ? `live-step-${toolItems.length}` : "";
  const prevToolCountRef = useRef(toolItems.length);
  const prevLiveKeyRef = useRef<string | null>(null);

  useEffect(() => {
    const prevCount = prevToolCountRef.current;
    const prevKey = prevLiveKeyRef.current;
    if (toolItems.length > prevCount && prevKey) {
      const landed = toolItems[prevCount];
      if (landed) {
        setOpenSteps((cur) => {
          if (!(prevKey in cur)) return cur;
          const next = { ...cur };
          const wasOpen = next[prevKey];
          delete next[prevKey];
          if (wasOpen) next[landed.key] = true;
          return next;
        });
      }
    }
    prevToolCountRef.current = toolItems.length;
    if (hasLiveTool) {
      prevLiveKeyRef.current = liveStepKey;
    } else if (toolItems.length > prevCount || !isActive) {
      prevLiveKeyRef.current = null;
    }
  }, [toolItems, hasLiveTool, liveStepKey, isActive]);

  // 直播思考分段 key 与 focusLiveThink 自动复位（抽屉收起或思考清空即复位）
  const hasLiveThink = isActive && hasLiveThinking;
  const prevHasLiveThinkRef = useRef(hasLiveThink);
  useEffect(() => {
    if (hasLiveThink && !prevHasLiveThinkRef.current) {
      setThinkSeg((n) => n + 1);
    }
    if (!hasLiveThink && focusLiveThink) {
      setFocusLiveThink(false);
    }
    prevHasLiveThinkRef.current = hasLiveThink;
  }, [hasLiveThink, focusLiveThink]);

  useEffect(() => {
    if (!open && focusLiveThink) setFocusLiveThink(false);
  }, [open, focusLiveThink]);

  // 切入计划模式时立刻清除类别筛选；无计划时类别失效自动重置，防止隐藏筛选栏后旧过滤仍生效
  const effectiveSelectedPhase = hasPlan ? null : selectedPhase;
  useEffect(() => {
    if (hasPlan) {
      if (selectedPhase !== null) setSelectedPhase(null);
      return;
    }
    if (selectedPhase && !drawerPhases.some((p) => p.key === selectedPhase)) {
      setSelectedPhase(null);
    }
  }, [hasPlan, drawerPhases, selectedPhase]);

  useEffect(() => {
    if (!isActive && followLiveLog) setFollowLiveLog(false);
  }, [isActive, followLiveLog]);

  const liveSec = useLiveSeconds(isActive && !live?.textStreaming, hasLiveTool ? live?.toolStartTs : undefined);
  const liveSlow = (liveSec ?? 0) * 1000 >= SLOW_TOOL_MS;

  const latestMedia = useMemo<ActivityMediaRef | undefined>(() => {
    if (live?.toolMedia) return live.toolMedia;
    for (let i = toolEvents.length - 1; i >= 0; i--) {
      const ev = toolEvents[i];
      if (ev.image) return { kind: "image", path: ev.image, v: ev.image_v };
      if (ev.video) return { kind: "video", path: ev.video, v: ev.video_v };
    }
    return undefined;
  }, [live?.toolMedia, toolEvents]);

  const statusNote = isActive && !live?.textStreaming ? live?.retryNote || live?.gateNote || live?.compactNote : undefined;
  const isModelThinking =
    isActive && !hasLiveTool && !live?.textStreaming && !live?.compactNote && !live?.retryNote && !live?.gateNote;
  const isThinkingAnimation = isActive && (isModelThinking || liveReceiving || !!live?.textStreaming);

  const idleThinkingHeadline = toolEvents.length > 0 ? "正在思考下一步" : "正在思考";

  const liveHeadline = useMemo(() => {
    if (!isActive) return settledSummary.headline;
    if (live?.retryNote) return "等待重试模型连接";
    if (live?.gateNote) return live.gateAborted ? "排队中已停止" : "会话额度已满，排队等待中";
    if (live?.compactNote) return "正在整理对话上下文";
    if (live?.textStreaming) {
      if (showInlinePlan && planStats) {
        return `已完成 ${planStats.done}/${planStats.total} 项计划 · 正在整理回复`;
      }
      return toolEvents.length > 0 ? `已完成 ${toolEvents.length} 步操作 · 正在整理回复` : "正在整理回复";
    }
    if (showInlinePlan && firstInProgressStep) {
      return firstInProgressStep.title;
    }
    if (hasLiveTool) {
      if (liveProgress?.stage) return liveProgress.stage;
      if (liveReceiving) {
        if (isWaitingToolHeader) return idleThinkingHeadline;
        if (liveName === "bash") return liveInfo?.title || idleThinkingHeadline;
        if (liveInfo) return `正在准备：${liveInfo.action}`;
        return idleThinkingHeadline;
      }
      return liveInfo?.title || "正在执行操作";
    }
    if (showInlinePlan && planStats) {
      if (planStats.done === planStats.total) {
        return `已完成 ${planStats.done}/${planStats.total} 项计划`;
      }
      return resolvedPlan?.title || "正在推进执行计划";
    }
    return idleThinkingHeadline;
  }, [
    isActive,
    settledSummary.headline,
    live?.retryNote,
    live?.gateNote,
    live?.gateAborted,
    live?.compactNote,
    live?.textStreaming,
    showInlinePlan,
    planStats,
    firstInProgressStep,
    resolvedPlan?.title,
    toolEvents.length,
    idleThinkingHeadline,
    hasLiveTool,
    liveProgress?.stage,
    liveReceiving,
    isWaitingToolHeader,
    liveName,
    liveInfo,
  ]);

  // 手机窄屏只留主句（步数/状态），阶段串在宽屏才展开，避免长标题被截成半句
  const [headlineMain, headlineDigest] = useMemo(() => {
    const cut = liveHeadline.indexOf(" · ");
    return cut < 0 ? [liveHeadline, ""] : [liveHeadline.slice(0, cut), liveHeadline.slice(cut + 3)];
  }, [liveHeadline]);

  const visibleDrawerItems = useMemo(() => {
    return items.filter((it) => {
      if (effectiveSelectedPhase) {
        if (it.kind !== "tool") return false;
        return inspectToolEvent(it.event).info.phase === effectiveSelectedPhase;
      }
      return true;
    });
  }, [items, effectiveSelectedPhase]);

  const visibleToolKeys = useMemo(
    () => visibleDrawerItems.filter((it) => it.kind === "tool").map((it) => it.key),
    [visibleDrawerItems],
  );
  const allStepsOpen =
    visibleToolKeys.length > 0 && visibleToolKeys.every((k) => !!openSteps[k]);

  const toggleAllSteps = useCallback(() => {
    setOpenSteps((cur) => {
      const next = { ...cur };
      const target = !allStepsOpen;
      for (const k of visibleToolKeys) next[k] = target;
      return next;
    });
  }, [allStepsOpen, visibleToolKeys]);

  const toggleStep = useCallback((key: string, nextOpen?: boolean) => {
    setOpenSteps((cur) => ({ ...cur, [key]: nextOpen ?? !cur[key] }));
  }, []);

  const totalStepDisplay = toolEvents.length + (hasLiveTool ? 1 : 0);
  const headerStepDisplay = toolEvents.length + (hasLiveTool && !isWaitingToolHeader ? 1 : 0);
  const liveStepOpen = liveStepKey ? (openSteps[liveStepKey] ?? followLiveLog) : false;

  const isPlanGroupOpen = useCallback(
    (g: PlanStepGroup) => (g.key in openPlanGroups ? openPlanGroups[g.key] : g.isActiveStep || g.hasLive),
    [openPlanGroups],
  );
  // 若用户正展开抽屉阅读当前进行中分组，轮次结束（或进入整理回复）时不突然把正在看的分组猛地合上
  const prevLiveGroupKeyRef = useRef<string | null>(planGrouping.liveGroupKey);
  useEffect(() => {
    const prevKey = prevLiveGroupKeyRef.current;
    const nextKey = planGrouping.liveGroupKey;
    if (open && prevKey && !nextKey) {
      setOpenPlanGroups((cur) => (prevKey in cur ? cur : { ...cur, [prevKey]: true }));
    }
    prevLiveGroupKeyRef.current = nextKey;
  }, [open, planGrouping.liveGroupKey]);
  const allPlanGroupsOpen =
    planGrouping.groups.length > 0 && planGrouping.groups.every((g) => isPlanGroupOpen(g));
  const toggleAllPlanGroups = useCallback(() => {
    const target = !allPlanGroupsOpen;
    setOpenPlanGroups(() => {
      const next: Record<string, boolean> = {};
      for (const g of planGrouping.groups) next[g.key] = target;
      return next;
    });
  }, [allPlanGroupsOpen, planGrouping.groups]);

  const handleSelectPlanStep = useCallback(
    (stepKey: string) => {
      setFocusedPlanStep((cur) => {
        const nextFocus = cur === stepKey ? null : stepKey;
        if (nextFocus) {
          setOpenPlanGroups((prev) => ({ ...prev, [stepKey]: true }));
          requestAnimationFrame(() => {
            planGroupRefs.current[stepKey]?.scrollIntoView({ behavior: "smooth", block: "nearest" });
          });
        }
        return nextFocus;
      });
    },
    [],
  );

  // 点「看日志 / 实时输出」仅展开当前步详情，不粘滞开启整轮跟随模式
  const openLiveStepLog = useCallback(
    (e: React.MouseEvent) => {
      e.stopPropagation();
      setSelectedPhase(null);
      if (planGrouping.usePlanGroups && planGrouping.liveGroupKey) {
        setOpenPlanGroups((cur) => ({ ...cur, [planGrouping.liveGroupKey!]: true }));
      }
      if (liveStepKey) {
        setOpenSteps((cur) => ({ ...cur, [liveStepKey]: true }));
      }
      if (!open) handleToggleCard();
    },
    [liveStepKey, open, handleToggleCard, planGrouping.usePlanGroups, planGrouping.liveGroupKey],
  );

  const openToLiveThinking = useCallback(() => {
    setSelectedPhase(null);
    if (planGrouping.usePlanGroups && planGrouping.liveGroupKey) {
      setOpenPlanGroups((cur) => ({ ...cur, [planGrouping.liveGroupKey!]: true }));
    }
    setFocusLiveThink(true);
    if (!open) handleToggleCard();
  }, [open, handleToggleCard, planGrouping.usePlanGroups, planGrouping.liveGroupKey]);

  const openToLatestNote = useCallback(
    (e: React.MouseEvent) => {
      e.stopPropagation();
      if (isSelecting()) return;
      setSelectedPhase(null);
      if (planGrouping.usePlanGroups && latestNote) {
        const grp = planGrouping.groups.find((g) => g.items.some((it) => it.key === latestNote.key));
        const targetKey = grp?.key || latestNote.planStepId;
        if (targetKey) {
          setOpenPlanGroups((cur) => ({ ...cur, [targetKey]: true }));
        }
      }
      if (!open) handleToggleCard();
    },
    [open, handleToggleCard, planGrouping.usePlanGroups, planGrouping.groups, latestNote],
  );

  const hasLiveTelemetryLine = Boolean(
    liveProgress ||
      (!liveProgress && live?.thinking && (!hasLiveTool || isWaitingToolHeader)) ||
      liveOutTail,
  );
  const hasMiddleSlot = Boolean(
    showInlinePlan || statusNote || latestNotePreview || hasLiveTelemetryLine || latestMedia,
  );
  const showMiddleSlot = isActive && !open && !live?.textStreaming && hasMiddleSlot;

  const planLiveAction = useMemo<PlanLiveAction | null>(() => {
    if (!isActive || live?.textStreaming) return null;
    const bashDescClosed = liveName === "bash" && hasClosedBashDescription(liveArgs);
    const toolTitle = isWaitingToolHeader
      ? undefined
      : liveReceiving && liveName !== "bash"
        ? liveInfo?.action
        : liveInfo?.title;
    return {
      hasLiveTool: hasLiveTool && !isWaitingToolHeader,
      toolName: liveName,
      toolTitle,
      receiving: liveReceiving,
      bashDescClosed,
      progress: liveProgress,
      outTail: liveOutTail,
      thinking: !hasLiveTool || isWaitingToolHeader ? live?.thinking : undefined,
      onOpenLiveLog: openLiveStepLog,
      onOpenLiveThinking: openToLiveThinking,
    };
  }, [
    isActive,
    live?.textStreaming,
    live?.thinking,
    hasLiveTool,
    isWaitingToolHeader,
    liveName,
    liveArgs,
    liveInfo?.action,
    liveInfo?.title,
    liveReceiving,
    liveProgress,
    liveOutTail,
    openLiveStepLog,
    openToLiveThinking,
  ]);

  const isSettledWarn =
    !isActive && (settledSummary.outcome === "warn" || settledSummary.outcome === "bad");
  const cardSurface =
    isActive && !live?.textStreaming
      ? "ai-live-tool-card rounded-2xl border bg-card shadow-card"
      : isSettledWarn
        ? "rounded-2xl border border-warn/30 bg-warns/20 shadow-card hover:border-warn/45 hover:bg-warns/30"
        : "rounded-2xl border border-line/85 bg-card/90 shadow-card hover:border-line2 hover:bg-card";

  const showLiveTimelineNodes = !effectiveSelectedPhase || effectiveSelectedPhase === activePhase;

  const latestNoteBlock = latestNotePreview ? (
    <button
      type="button"
      onClick={openToLatestNote}
      title={
        noteCount > 1
          ? `点击展开查看全部 ${noteCount} 条阶段说明`
          : "点击展开查看完整阶段说明"
      }
      className="group/note flex w-full min-w-0 cursor-pointer items-start gap-1.5 rounded-xl bg-raise/55 px-2 py-1.5 text-left transition duration-150 hover:bg-raise/85 active:scale-[0.996] motion-reduce:transition-none motion-reduce:active:scale-100 sm:gap-2 sm:px-2.5"
    >
      <Icon
        name="chat"
        size={12}
        className="mt-[3px] shrink-0 text-ink4 transition-colors group-hover/note:text-acc"
      />
      <span className="line-clamp-2 min-w-0 flex-1 break-words text-[12px] leading-[18px] text-ink2 sm:line-clamp-3 sm:text-[12.5px] sm:leading-[19px]">
        {latestNotePreview}
      </span>
      {noteCount > 1 && (
        <span
          className="mt-[2px] shrink-0 rounded-full bg-card/85 px-1.5 py-px font-mono text-[10.5px] leading-4 tabular-nums text-ink4 ring-1 ring-inset ring-line/60"
          title={`本轮已累计 ${noteCount} 条阶段说明`}
        >
          {noteCount}
        </span>
      )}
    </button>
  ) : null;

  const cardBody = (
    <div
      className={`min-w-0 max-w-full overflow-hidden transition-[border-color,box-shadow,background-color] duration-[180ms] ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none ${cardSurface}`}
    >
      {/* 仅在步骤/阶段标题变化时向读屏播报，不跟随 60fps 文本流 */}
      <span className="sr-only" role="status" aria-live="polite" aria-atomic="true">
        {isActive ? liveHeadline : ""}
      </span>

      {/* ── 头部主状态栏（平级布局，不嵌套 <button>，主按钮唯一承载 aria-expanded + aria-controls）── */}
      <div className="flex min-h-[36px] min-w-0 items-center gap-1 pr-1.5 transition-colors duration-150 hover:bg-raise/30 motion-reduce:transition-none">
        <button
          type="button"
          aria-expanded={open}
          aria-controls={drawerId}
          onClick={() => {
            if (isSelecting()) return;
            handleToggleCard();
          }}
          className="flex min-h-[36px] min-w-0 flex-1 cursor-pointer items-center gap-1.5 py-1.5 pl-2.5 pr-1 text-left active:scale-[0.996] motion-reduce:active:scale-100 sm:gap-2 sm:pl-3"
        >
          {/* 左侧生命力 / 终态语义图标（中间步骤没走通不在外层露出，异常只在展开后的步骤列表里提示） */}
          <span className="flex h-[18px] w-[18px] shrink-0 items-center justify-center">
            {isActive && !live?.textStreaming ? (
              live?.retryNote ? (
                <Icon name="alert" size={13} className="animate-pulse text-warnd motion-reduce:animate-none" />
              ) : live?.gateNote ? (
                <Icon name="clock" size={13} className="animate-pulse text-warnd motion-reduce:animate-none" />
              ) : live?.compactNote ? (
                <Icon name="shrink" size={13} className="animate-pulse text-acc motion-reduce:animate-none" />
              ) : isModelThinking || isWaitingToolHeader ? (
                <Icon name="sparkle" size={13} className="animate-pulse text-acc motion-reduce:animate-none" />
              ) : (
                <Spinner size={13} className="text-acc" />
              )
            ) : isActive && live?.textStreaming ? (
              <Icon name="check" size={13} className="text-ok" />
            ) : settledSummary.outcome === "warn" ? (
              planStats && planStats.failed > 0 ? (
                <Icon name="alert" size={13} className="text-warnd" />
              ) : (
                <Icon name="clock" size={13} className="text-warnd" />
              )
            ) : settledSummary.outcome === "bad" ? (
              <Icon name="alert" size={13} className="text-warnd" />
            ) : (
              <Icon name="check" size={13} className="text-ok" />
            )}
          </span>

          {/* 中间可读主标题（原位平滑更新文本，不重挂载跳动；阶段串窄屏不显示）*/}
          <span className="block min-w-0 flex-1">
            <span className="flex min-w-0 items-center gap-1.5">
              <span
                className={`min-w-0 truncate text-[13px] font-medium leading-5 ${
                  isActive && !live?.textStreaming
                    ? "ai-shimmer-text"
                    : isSettledWarn
                      ? "text-warnd"
                      : "text-ink2"
                }`}
                title={liveHeadline}
              >
                {headlineMain}
                {headlineDigest && <span className="hidden text-ink4 sm:inline"> · {headlineDigest}</span>}
              </span>
              {isActive &&
                hasLiveTool &&
                !liveReceiving &&
                liveInfo?.tags.slice(0, 1).map((tag) => (
                  <span
                    key={tag}
                    className="hidden shrink-0 rounded-full bg-accs px-2 py-px text-[11px] font-medium text-accd sm:inline-block"
                  >
                    {tag}
                  </span>
                ))}
            </span>
          </span>

          {/* 计划进度 / 步数 / 计时（手机端紧凑展示，为主标题留足宽度） */}
          <span className="flex shrink-0 items-center gap-1 sm:gap-1.5">
            {showInlinePlan && planStats && isActive && !live?.textStreaming && (
              <span
                className="inline-flex shrink-0 items-center rounded-full bg-accs px-1.5 py-0.5 font-mono text-[11px] font-medium tabular-nums text-accd sm:px-2"
                title={`已完成 ${planStats.done} / 共 ${planStats.total} 项计划`}
              >
                <span className="hidden sm:inline">计划&nbsp;</span>
                {planStats.done}/{planStats.total}
              </span>
            )}

            {!showInlinePlan && isActive && headerStepDisplay > 0 && (
              <span className="hidden shrink-0 font-mono text-[11px] tabular-nums text-ink4 sm:inline">
                第 {headerStepDisplay} 步
              </span>
            )}

            {isActive && !live?.textStreaming && liveSec != null && (
              <span
                className={`inline-flex shrink-0 items-center gap-0.5 rounded-full px-1.5 py-0.5 font-mono text-[11px] tabular-nums transition-colors duration-150 motion-reduce:transition-none sm:gap-1 sm:px-2 ${
                  liveSlow ? "bg-warns/80 text-warnd" : "bg-raise/85 text-ink3"
                }`}
                title={hasLiveTool ? "当前步骤已执行时长" : "当前阶段已等待时长"}
              >
                <Icon name="clock" size={11} className="shrink-0" />
                <span>{fmtWaitCompact(liveSec)}</span>
              </span>
            )}

            {!isActive && settledSummary.totalDurMs > 0 && (
              <span
                className={`inline-flex shrink-0 items-center gap-1 font-mono text-[11px] tabular-nums ${
                  settledSummary.slowCount > 0 ? "text-ink3" : "text-ink4"
                }`}
                title={
                  settledSummary.slowCount > 0
                    ? `累计耗时 ${fmtDurShort(settledSummary.totalDurMs)}（含 ${settledSummary.slowCount} 步耗时 ≥ 30 秒）`
                    : `累计工具耗时 ${fmtDurShort(settledSummary.totalDurMs)}`
                }
              >
                {settledSummary.slowCount > 0 && <Icon name="clock" size={11} className="shrink-0 text-warnd" />}
                <span>{fmtDurShort(settledSummary.totalDurMs)}</span>
              </span>
            )}
          </span>
        </button>

        {/* 右侧装饰箭头（保留鼠标热区，键盘由主按钮统一承载展开语义，避免重复 Tab 停靠） */}
        <button
          type="button"
          tabIndex={-1}
          aria-hidden="true"
          onClick={handleToggleCard}
          className="flex h-6 w-6 shrink-0 cursor-pointer items-center justify-center rounded-lg text-ink4 transition duration-150 hover:bg-raise hover:text-ink2 active:scale-[0.94] motion-reduce:transition-none motion-reduce:active:scale-100"
        >
          <Icon
            name="chevron"
            size={12}
            className={`transition-transform duration-[180ms] ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none ${
              open ? "rotate-180" : ""
            }`}
          />
        </button>
      </div>

      {/* 收起且已落定：若本轮涉及画布工具操作，直接提供最多 6 枚可点击画布节点定位胶囊 */}
      {!open && !isActive && (() => {
        const agg: string[] = [];
        for (const te of toolEvents) {
          for (const nid of extractCanvasToolNodeIds(te.name, te.args, te.result)) {
            if (!agg.includes(nid)) agg.push(nid);
          }
        }
        if (agg.length === 0) return null;
        return (
          <CanvasNodePillRow
            ids={agg}
            maxVisible={6}
            canvasCid={canvasCid}
            className="border-t border-line/60 px-2.5 py-1.5 sm:px-3"
          />
        );
      })()}

      {/* ── 执行中收起态：阻尼折叠的呼吸信息槽（内嵌最新阶段播报 + 实时状态/进度/思考预览）── */}
      <SmoothCollapse open={showMiddleSlot} className="grid-cols-1 min-w-0">
        <div className="min-w-0 space-y-1.5 border-t border-line/60 px-2.5 py-2 sm:px-3 sm:py-2.5">
          {showInlinePlan && resolvedPlan ? (
            <>
              {statusNote && (
                <div
                  className={`flex min-h-[24px] min-w-0 items-center gap-1.5 rounded-xl px-2 py-1 text-[11.5px] leading-4 sm:px-2.5 sm:text-[12px] sm:leading-5 ${
                    live?.retryNote || live?.gateNote
                      ? "bg-warns/40 text-warnd"
                      : "bg-raise/70 text-ink3"
                  }`}
                >
                  <span className="min-w-0 flex-1 truncate" title={statusNote}>
                    {statusNote}
                  </span>
                </div>
              )}

              {latestNoteBlock}

              <PlanChecklist
                plan={resolvedPlan}
                mode="live"
                isActive={isActive && !live?.textStreaming}
                liveAction={planLiveAction}
              />

              {/* 若当前无进行中计划行但有实时工具进度（如收尾阶段），仍兜底可见 */}
              {!firstInProgressStep && liveProgress && (
                <div className="flex min-h-[24px] min-w-0 items-center gap-2 px-1 sm:gap-2.5">
                  <div
                    className={`h-1.5 flex-1 overflow-hidden rounded-full bg-raise ${
                      liveProgress.percent == null ? "progress-indeterminate" : ""
                    }`}
                  >
                    {liveProgress.percent != null && (
                      <div
                        className="progress-shimmer h-full rounded-full bg-acc transition-[width] duration-[180ms] ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none"
                        style={{ width: `${liveProgress.percent}%` }}
                      />
                    )}
                  </div>
                  {liveProgress.percent != null && (
                    <span className="shrink-0 font-mono text-[11px] font-semibold tabular-nums text-accd">
                      {liveProgress.percent}%
                    </span>
                  )}
                  <button
                    type="button"
                    onClick={openLiveStepLog}
                    className="shrink-0 cursor-pointer rounded-md bg-accs px-2 py-0.5 text-[11px] font-medium text-accd transition duration-150 hover:bg-acc hover:text-white active:scale-[0.96] motion-reduce:transition-none motion-reduce:active:scale-100"
                  >
                    看日志
                  </button>
                </div>
              )}

              {/* 最近读到的图片/视频缩略胶囊 */}
              {latestMedia && (
                <div className="min-w-0 max-w-full pt-0.5">
                  <ActivityMediaChip media={latestMedia} compact onEnlarge={onMedia} />
                </div>
              )}
            </>
          ) : (
            <>
              {statusNote && (
                <div
                  className={`flex min-h-[24px] min-w-0 items-center gap-1.5 rounded-xl px-2 py-1 text-[11.5px] leading-4 sm:px-2.5 sm:text-[12px] sm:leading-5 ${
                    live?.retryNote || live?.gateNote
                      ? "bg-warns/40 text-warnd"
                      : "bg-raise/70 text-ink3"
                  }`}
                >
                  <span className="min-w-0 flex-1 line-clamp-2 break-words sm:line-clamp-none sm:truncate" title={statusNote}>
                    {statusNote}
                  </span>
                </div>
              )}

              {/* 最新阶段播报（原位平滑更新文本，控高 2–3 行防手机撑屏，点击可看全部历史说明） */}
              {latestNoteBlock}

              {/* 主动态单行槽：固定最小高度 24px，减少工具 ↔ 思考 ↔ 实时输出切换时的垂直抖动 */}
              {hasLiveTelemetryLine && !statusNote && (
                <div className="flex min-h-[24px] min-w-0 flex-col justify-center">
                  {liveProgress ? (
                    <div className="min-w-0 space-y-1.5">
                      <div className="flex min-h-[24px] min-w-0 items-center gap-2 sm:gap-2.5">
                        <div
                          className={`h-1.5 flex-1 overflow-hidden rounded-full bg-raise ${
                            liveProgress.percent == null ? "progress-indeterminate" : ""
                          }`}
                        >
                          {liveProgress.percent != null && (
                            <div
                              className="progress-shimmer h-full rounded-full bg-acc transition-[width] duration-[180ms] ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none"
                              style={{ width: `${liveProgress.percent}%` }}
                            />
                          )}
                        </div>
                        {liveProgress.percent != null && (
                          <span className="shrink-0 font-mono text-[12px] font-semibold tabular-nums text-accd">
                            {liveProgress.percent}%
                          </span>
                        )}
                        <button
                          type="button"
                          onClick={openLiveStepLog}
                          className="shrink-0 cursor-pointer rounded-md bg-accs px-2 py-0.5 text-[11px] font-medium text-accd transition duration-150 hover:bg-acc hover:text-white active:scale-[0.96] motion-reduce:transition-none motion-reduce:active:scale-100"
                        >
                          看日志
                        </button>
                      </div>
                      {liveProgress.detail && (
                        <div className="min-w-0 truncate font-mono text-[11px] text-ink3" title={liveProgress.detail}>
                          {liveProgress.detail}
                        </div>
                      )}
                    </div>
                  ) : live?.thinking && (!hasLiveTool || isWaitingToolHeader) ? (
                    <button
                      type="button"
                      onClick={openToLiveThinking}
                      title="点击展开完整思考过程"
                      className="flex min-h-[24px] w-full min-w-0 cursor-pointer items-center gap-1.5 rounded-lg px-1.5 py-0.5 text-left text-[12px] text-ink4 transition duration-150 hover:bg-raise/60 hover:text-ink2 motion-reduce:transition-none sm:gap-2"
                    >
                      <span className="ai-thinking-preview-mask min-w-0 flex-1 truncate">
                        {live.thinking.slice(-140)}
                      </span>
                      <span className="shrink-0 text-[11px] text-accd">展开</span>
                    </button>
                  ) : liveOutTail ? (
                    <div className="flex min-h-[24px] min-w-0 items-center gap-1.5 text-[11px] text-ink3 sm:gap-2">
                      <span className="min-w-0 flex-1 truncate font-mono text-ink4" title={liveOutTail}>
                        {liveOutTail}
                      </span>
                      <button
                        type="button"
                        onClick={openLiveStepLog}
                        className="shrink-0 cursor-pointer rounded-md px-1.5 py-0.5 text-[11px] font-medium text-accd transition duration-150 hover:bg-accs active:scale-[0.96] motion-reduce:transition-none motion-reduce:active:scale-100"
                      >
                        实时输出
                      </button>
                    </div>
                  ) : null}
                </div>
              )}

              {/* 最近读到的图片/视频缩略胶囊 */}
              {latestMedia && (
                <div className="min-w-0 max-w-full pt-0.5">
                  <ActivityMediaChip media={latestMedia} compact onEnlarge={onMedia} />
                </div>
              )}
            </>
          )}
        </div>
      </SmoothCollapse>

      {/* ── 展开明细抽屉（完整 Apple 阻尼展开与收起；有 Plan 时顶部完整清单 + 下方按计划项分组或平铺操作明细）── */}
      <SmoothCollapse id={drawerId} open={open} className="grid-cols-1 min-w-0">
        <div className="min-w-0 space-y-2 border-t border-line/75 bg-bg/50 px-2.5 py-2 sm:space-y-2.5 sm:px-3 sm:py-2.5">
          {hasPlan && resolvedPlan && (
            <div className="min-w-0 space-y-1.5">
              <div className="flex min-w-0 items-center justify-between gap-2 px-0.5 text-[11px] font-medium text-ink4">
                <span className="inline-flex shrink-0 items-center gap-1.5">
                  <Icon name="layers" size={12} className="shrink-0 text-ink4" />
                  <span>执行计划</span>
                </span>
                {resolvedPlan.title ? (
                  <span className="min-w-0 truncate text-ink4/85" title={resolvedPlan.title}>
                    {resolvedPlan.title}
                  </span>
                ) : planGrouping.usePlanGroups ? (
                  <span className="hidden text-ink4/80 sm:inline">点击步骤可定位对应操作</span>
                ) : null}
              </div>
              <div className="min-w-0 rounded-xl border border-line/80 bg-card p-2 shadow-card sm:p-2.5">
                <PlanChecklist
                  plan={resolvedPlan}
                  mode="full"
                  isActive={isActive && !live?.textStreaming}
                  stepToolCounts={planGrouping.usePlanGroups ? planGrouping.stepToolCounts : undefined}
                  selectedStepKey={planGrouping.usePlanGroups ? focusedPlanStep : undefined}
                  onSelectStep={planGrouping.usePlanGroups ? handleSelectPlanStep : undefined}
                />
              </div>
            </div>
          )}

          {(items.length > 0 || (isActive && (hasLiveTool || !!live?.thinking || !!planGrouping.liveGroupKey))) && (() => {
            const renderTimelineItem = (it: ActivityTimelineItem) => {
              if (it.kind === "thinking") {
                // 只有密文的思考块没有可读内容，不占一行（也不说「已加密」，那对用户没意义）
                if (!it.text) return null;
                return (
                  <div key={it.key} className="relative min-w-0 pl-5">
                    <span aria-hidden className="absolute left-[5px] top-[10px] h-[7px] w-[7px] rounded-full bg-line2" />
                    <ThinkingPanel text={it.text} live={false} channel={it.channel} className="" />
                  </div>
                );
              }

              if (it.kind === "note") {
                return (
                  <div key={it.key} className="relative min-w-0 pl-5">
                    <span
                      aria-hidden
                      className="absolute left-[5px] top-[12px] z-[1] h-[7px] w-[7px] rounded-full bg-acc/60 ring-2 ring-accs"
                    />
                    <div className="min-w-0 overflow-hidden rounded-xl border border-line/75 bg-card/90 px-2.5 py-2 text-[12.5px] leading-5 text-ink2 sm:px-3">
                      <div className="mb-1 flex min-w-0 items-center justify-between gap-2 text-[11px] font-medium text-ink4">
                        <span className="inline-flex min-w-0 items-center gap-1.5">
                          <Icon name="chat" size={11} className="shrink-0" />
                          <span className="truncate">阶段规划与说明</span>
                        </span>
                        <CopyButton text={it.text} label="复制阶段说明" />
                      </div>
                      {it.thinking ? (
                        <ThinkingPanel text={it.thinking} live={false} channel={it.thinkChannel} className="mb-1.5" />
                      ) : null}
                      <Markdown text={it.text} onOpenFile={onOpenFile} onOpenUrl={onOpenUrl} jobBases={jobBases} canvasCid={canvasCid} />
                    </div>
                  </div>
                );
              }

              const ev = it.event;
              const evaluated = inspectToolEvent(ev);
              const stepIdx = stepNumberMap.get(it.key);
              const mediaKind: "image" | "video" | undefined = ev.image ? "image" : ev.video ? "video" : undefined;
              const mediaPath = ev.image || ev.video;
              const mediaV = ev.image ? ev.image_v : ev.video ? ev.video_v : undefined;
              return (
                <ToolStepCard
                  key={it.key}
                  stepKey={it.key}
                  index={stepIdx}
                  name={ev.name}
                  args={ev.args}
                  out={ev.result}
                  status={evaluated.status}
                  shellTask={ev.shell_task}
                  timedOut={ev.tool_timed_out}
                  preInfo={evaluated.info}
                  durMs={ev.shell_task?.duration_ms ?? ev.dur_ms}
                  mediaKind={mediaKind}
                  mediaPath={mediaPath}
                  mediaV={mediaV}
                  thinking={ev.thinking}
                  thinkChannel={ev.think_channel}
                  open={!!openSteps[it.key]}
                  isLiveNew={it.isLiveNew}
                  onToggleStep={toggleStep}
                  onMedia={onMedia}
                  onOpenFile={onOpenFile}
                  onOpenJob={onOpenJob}
                  onOpenCommand={onOpenCommand}
                  canvasCid={canvasCid}
                />
              );
            };

            const renderLiveNodes = () => (
              <>
                {isActive && live?.thinking && (
                  <div className="relative min-w-0 pl-5">
                    <span
                      aria-hidden
                      className="live-ring-breathe absolute left-[5px] top-[10px] z-[1] h-[7px] w-[7px] rounded-full bg-acc"
                    />
                    <ThinkingPanel
                      key={`live-think-${thinkSeg}`}
                      text={live.thinking}
                      live={!hasLiveTool && !live.textStreaming}
                      defaultOpen={focusLiveThink}
                      className=""
                    />
                  </div>
                )}

                {isActive && !!live?.tools?.length && live.tools.map((run, offset) => {
                  const key = `live-call-${run.id}`;
                  return <ToolStepCard key={key} stepKey={key} index={toolItems.length + offset + 1}
                    name={run.name} args={run.args} out={run.out} status="running" startTs={run.startTs}
                    mediaKind={run.media?.kind} mediaPath={run.media?.path} mediaV={run.media?.v}
                    open={key === liveStepKey ? liveStepOpen : !!openSteps[key]}
                    isLiveNew onToggleStep={toggleStep} onMedia={onMedia} onOpenFile={onOpenFile} onOpenJob={onOpenJob} />;
                })}
                {isActive && !live?.tools?.length && hasLiveTool && liveStepKey && (
                  <ToolStepCard
                    key={liveStepKey}
                    stepKey={liveStepKey}
                    index={toolItems.length + 1}
                    name={liveName}
                    args={live?.toolArgs}
                    rawArgs={live?.toolRaw}
                    out={live?.toolOut}
                    status="running"
                    startTs={live?.toolStartTs}
                    orphan={!!live?.toolOrphan && !liveName}
                    receiving={liveReceiving}
                    mediaKind={live?.toolMedia?.kind}
                    mediaPath={live?.toolMedia?.path}
                    mediaV={live?.toolMedia?.v}
                    open={liveStepOpen}
                    isLiveNew
                    onToggleStep={toggleStep}
                    onMedia={onMedia}
                    onOpenFile={onOpenFile}
                    onOpenJob={onOpenJob}
                    canvasCid={canvasCid}
                  />
                )}
              </>
            );

            return (
              <div className={hasPlan ? "min-w-0 space-y-2 border-t border-line/65 pt-2" : "min-w-0 space-y-2"}>
                {/* 抽屉工具栏：有 Plan 时以轻分割标题「操作明细」区隔；无 Plan 时提供无箭头动作类型筛选标签 */}
                {(hasPlan || drawerPhases.length >= 2 || isActive || visibleToolKeys.length >= 2) && (
                  <div className="flex min-w-0 flex-wrap items-center justify-between gap-1.5">
                    {hasPlan ? (
                      <span className="inline-flex min-w-0 items-center gap-1.5 px-0.5 text-[11px] font-medium text-ink4">
                        <Icon name="code" size={12} className="shrink-0 text-ink4" />
                        <span className="shrink-0">操作明细</span>
                        {totalStepDisplay > 0 && (
                          <span className="shrink-0 font-mono tabular-nums text-ink4/80">· {totalStepDisplay} 步</span>
                        )}
                      </span>
                    ) : (
                      <CategoryFilterChips
                        phases={drawerPhases}
                        totalCount={totalStepDisplay}
                        selected={effectiveSelectedPhase}
                        showIssues
                        onSelect={setSelectedPhase}
                      />
                    )}
                    <div className="ml-auto flex shrink-0 flex-wrap items-center gap-1">
                      {planGrouping.usePlanGroups ? (
                        <button
                          type="button"
                          onClick={toggleAllPlanGroups}
                          className="inline-flex h-5 shrink-0 cursor-pointer items-center gap-1 rounded-full bg-raise px-1.5 text-[11px] font-medium text-ink3 transition duration-150 hover:bg-press hover:text-ink active:scale-[0.96] motion-reduce:transition-none motion-reduce:active:scale-100"
                        >
                          <span>{allPlanGroupsOpen ? "收起全部分组" : "展开全部分组"}</span>
                        </button>
                      ) : (
                        visibleToolKeys.length >= 2 && (
                          <button
                            type="button"
                            onClick={toggleAllSteps}
                            className="inline-flex h-5 shrink-0 cursor-pointer items-center gap-1 rounded-full bg-raise px-1.5 text-[11px] font-medium text-ink3 transition duration-150 hover:bg-press hover:text-ink active:scale-[0.96] motion-reduce:transition-none motion-reduce:active:scale-100"
                          >
                            <span>{allStepsOpen ? "全部收起" : "全部展开"}</span>
                          </button>
                        )
                      )}
                      {isActive && (
                        <button
                          type="button"
                          aria-pressed={followLiveLog}
                          onClick={() => {
                            const next = !followLiveLog;
                            setFollowLiveLog(next);
                            if (next && liveStepKey) {
                              if (planGrouping.usePlanGroups && planGrouping.liveGroupKey) {
                                setOpenPlanGroups((cur) => ({ ...cur, [planGrouping.liveGroupKey!]: true }));
                              }
                              setOpenSteps((cur) => ({ ...cur, [liveStepKey]: true }));
                            }
                          }}
                          className={`inline-flex h-5 shrink-0 cursor-pointer items-center gap-1 rounded-full px-1.5 text-[11px] font-medium transition duration-150 active:scale-[0.96] motion-reduce:transition-none motion-reduce:active:scale-100 ${
                            followLiveLog ? "bg-acc text-white" : "bg-raise text-ink3 hover:text-ink"
                          }`}
                          title="开启后切换新工具时自动展开实时参数与输出"
                        >
                          <Icon name="code" size={11} />
                          <span>{followLiveLog ? "跟随输出：开" : "跟随输出"}</span>
                        </button>
                      )}
                    </div>
                  </div>
                )}

                {planGrouping.usePlanGroups ? (
                  <div className="min-w-0 space-y-1.5">
                    {planGrouping.groups.map((g, gIdx) => {
                      const groupOpen = isPlanGroupOpen(g);
                      const groupPanelId = `${drawerId}-grp-${gIdx}`;
                      const isFocused = focusedPlanStep === g.key;
                      const stepStatus = g.step?.status;
                      const groupRunning = stepStatus === "in_progress" && isActive;
                      const groupFailed = stepStatus === "failed";
                      const groupDone = stepStatus === "done";
                      const hasLine = g.items.length > 1 || ((g.hasLive || g.isActiveStep) && g.items.length > 0);
                      return (
                        <div
                          key={g.key}
                          ref={(el) => {
                            planGroupRefs.current[g.key] = el;
                          }}
                          className={`min-w-0 overflow-hidden rounded-xl border transition-colors duration-150 motion-reduce:transition-none ${
                            isFocused
                              ? "border-acc/45 bg-card ring-1 ring-inset ring-acc/20"
                              : groupRunning
                                ? "border-acc/30 bg-card/95"
                                : "border-line/75 bg-card/80 hover:border-line2"
                          }`}
                        >
                          <button
                            type="button"
                            aria-expanded={groupOpen}
                            aria-controls={groupPanelId}
                            onClick={() => {
                              if (isSelecting()) return;
                              setOpenPlanGroups((cur) => ({ ...cur, [g.key]: !groupOpen }));
                              if (focusedPlanStep === g.key && groupOpen) setFocusedPlanStep(null);
                            }}
                            className="flex min-h-[32px] w-full min-w-0 cursor-pointer items-center gap-1.5 px-2 py-1.5 text-left transition duration-150 hover:bg-raise/45 active:scale-[0.996] motion-reduce:transition-none motion-reduce:active:scale-100 sm:gap-2 sm:px-2.5"
                          >
                            <span className="flex h-4 w-4 shrink-0 items-center justify-center" aria-hidden="true">
                              {groupRunning ? (
                                <span className="live-ring-breathe h-2 w-2 rounded-full bg-acc" />
                              ) : groupDone ? (
                                <Icon name="check" size={11} className="text-ok" />
                              ) : groupFailed ? (
                                <Icon name="alert" size={11} className="text-warnd" />
                              ) : (
                                <span className="h-1.5 w-1.5 rounded-full bg-ink4/65" />
                              )}
                            </span>
                            <span className="flex min-w-0 flex-1 items-center gap-1 sm:gap-1.5">
                              {g.stepNum != null && (
                                <span className="shrink-0 font-mono text-[11px] tabular-nums text-ink4">
                                  {g.stepNum}.
                                </span>
                              )}
                              <span
                                className={`min-w-0 flex-1 truncate text-[12.5px] font-medium leading-5 ${
                                  groupRunning ? "ai-shimmer-text" : groupFailed ? "text-warnd" : "text-ink"
                                }`}
                                title={g.title}
                              >
                                {g.title}
                              </span>
                            </span>
                            <span className="flex shrink-0 items-center gap-1 sm:gap-1.5">
                              {g.failedCount > 0 && (
                                <span
                                  className="inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-warns/80"
                                  title={`本项中有 ${g.failedCount} 步未走通`}
                                  aria-label={`本项中有 ${g.failedCount} 步未走通`}
                                >
                                  <Icon name="alert" size={10} className="text-warnd" />
                                </span>
                              )}
                              {g.toolCount > 0 && (
                                <span className="shrink-0 rounded-full bg-raise px-1.5 py-px font-mono text-[11px] tabular-nums text-ink3">
                                  {g.toolCount} 步
                                </span>
                              )}
                              {g.totalDurMs > 0 && !groupRunning && (
                                <span className="hidden shrink-0 font-mono text-[11px] tabular-nums text-ink4 sm:inline">
                                  {fmtDurShort(g.totalDurMs)}
                                </span>
                              )}
                              <Icon
                                name="chevron"
                                size={12}
                                className={`shrink-0 text-ink4 transition-transform duration-[180ms] ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none ${
                                  groupOpen ? "rotate-180" : ""
                                }`}
                              />
                            </span>
                          </button>

                          <SmoothCollapse id={groupPanelId} open={groupOpen} className="grid-cols-1 min-w-0">
                            <div className="min-w-0 border-t border-line/60 bg-bg/45 px-1.5 py-1.5 sm:px-2 sm:py-2">
                              <div className="relative min-w-0 space-y-1.5">
                                {hasLine && (
                                  <span
                                    aria-hidden
                                    className="pointer-events-none absolute bottom-4 left-[8px] top-4 w-px bg-line/85"
                                  />
                                )}
                                {g.items.length === 0 && !g.hasLive && !(g.isActiveStep && planGrouping.liveGroupKey === g.key) ? (
                                  <div className="px-1.5 py-0.5 text-[11.5px] leading-5 text-ink4">
                                    这一轮没有落在本阶段的调用
                                  </div>
                                ) : (
                                  g.items.map(renderTimelineItem)
                                )}
                                {g.hasLive ? (
                                  renderLiveNodes()
                                ) : g.isActiveStep && planGrouping.liveGroupKey === g.key ? (
                                  <div className="relative flex min-h-[28px] min-w-0 items-center gap-1.5 pl-5 text-[11.5px] text-ink4">
                                    <span
                                      aria-hidden
                                      className="live-ring-breathe absolute left-[5px] top-[10px] z-[1] h-[7px] w-[7px] rounded-full bg-acc"
                                    />
                                    <Icon name="sparkle" size={11} className="shrink-0 animate-pulse text-acc motion-reduce:animate-none" />
                                    <span className="truncate">{idleThinkingHeadline}</span>
                                  </div>
                                ) : null}
                              </div>
                            </div>
                          </SmoothCollapse>
                        </div>
                      );
                    })}

                    {/* 不属于任何计划项且发生在分组之后的独立思考（如最终答复前的总结）按普通时间线节点排在最下面 */}
                    {planGrouping.trailingThinking.length > 0 && (
                      <div className="min-w-0 space-y-1 pt-0.5">
                        {planGrouping.trailingThinking.map(renderTimelineItem)}
                      </div>
                    )}

                    {/* 若正在执行但未命中任何计划步骤分组，仍在底部兜底展示实时节点 */}
                    {isActive && (hasLiveTool || !!live?.thinking) && !planGrouping.liveGroupKey && (
                      <div className="relative min-w-0 space-y-1.5 pt-1">{renderLiveNodes()}</div>
                    )}
                  </div>
                ) : (
                  /* 常规垂直时间线列表（左侧 1px 细轨串联所有节点，空间层次清晰）*/
                  <div className="relative min-w-0 space-y-1.5">
                    {(visibleDrawerItems.length > 1 || (isActive && hasLiveTool && visibleDrawerItems.length > 0)) && (
                      <span
                        aria-hidden
                        className="pointer-events-none absolute bottom-4 left-[8px] top-4 w-px bg-line/85"
                      />
                    )}
                    {visibleDrawerItems.map(renderTimelineItem)}
                    {showLiveTimelineNodes && renderLiveNodes()}
                  </div>
                )}
              </div>
            );
          })()}
        </div>
      </SmoothCollapse>
    </div>
  );

  if (showAvatar) {
    return (
      <div className="chat-bubble-in flex min-w-0 max-w-full items-start gap-2.5">
        <Logo className="mt-0.5 h-7 w-7 shrink-0 rounded-full" thinking={isThinkingAnimation} />
        <div className="min-w-0 flex-1">{cardBody}</div>
      </div>
    );
  }

  return <div className="min-w-0 max-w-full pl-[38px]">{cardBody}</div>;
}

export default React.memo(AgentActivityCard);
