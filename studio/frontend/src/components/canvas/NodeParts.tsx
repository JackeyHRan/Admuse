import React, { useEffect, useRef, useState } from "react";
import { Handle, Position } from "@xyflow/react";
import { mediaUrl, posterUrl } from "@/lib/api";
import { Button, Icon, Spinner, StatusBadge, Tag } from "@/components/ui";
import { useCanvasActions, useVideoSlotMounted } from "./context";
import type {
  AspectRatio,
  CanvasNodeStatus,
  HydratedTake,
  NodeConflictState,
} from "./types";
import {
  aspectBoxStyle,
  DEFAULT_FPS,
  fmtTimecode,
  imageRoleMeta,
  roleSummaryLabel,
  stepVideoFrame,
  type RefThumbChip,
} from "./utils";

export function NodeStatusPill({
  status,
  progressText,
}: {
  status?: CanvasNodeStatus;
  progressText?: string;
}) {
  if (!status || status === "idle") return null;
  if (status === "waiting_agent") {
    return (
      <span
        title={progressText || "当前工单会话正在运行，修改已排队等待会话处理"}
        className="inline-flex items-center gap-1 rounded-full bg-violets px-2 py-px text-[11px] font-medium leading-[20px] text-violetd">
        <Spinner size={10} className="text-violetd" />
        <span>等待会话</span>
      </span>
    );
  }
  return (
    <span title={progressText || undefined} className="inline-flex items-center gap-1">
      <StatusBadge status={status} />
    </span>
  );
}

export function NodeStatusDot({ status }: { status?: CanvasNodeStatus }) {
  if (!status || status === "idle") {
    return <span className="h-2 w-2 shrink-0 rounded-full bg-line2" title="未生成" />;
  }
  if (status === "done") {
    return <span className="h-2 w-2 shrink-0 rounded-full bg-ok" title="已完成" />;
  }
  if (status === "failed") {
    return <span className="h-2 w-2 shrink-0 rounded-full bg-bad" title="失败" />;
  }
  if (status === "queued" || status === "waiting_agent") {
    return <span className="h-2 w-2 shrink-0 animate-pulse rounded-full bg-violet" title="排队中" />;
  }
  return <span className="h-2 w-2 shrink-0 animate-pulse rounded-full bg-warn" title="生成中" />;
}

export function NodeHeader({
  icon,
  title,
  fallbackTitle,
  badge,
  status,
  progressText,
  selected,
  pinned,
  onTogglePin,
  onSendToAgent,
  onRename,
  onDuplicate,
  onDelete,
}: {
  icon: string;
  title?: string;
  fallbackTitle: string;
  badge?: React.ReactNode;
  status?: CanvasNodeStatus;
  progressText?: string;
  selected?: boolean;
  pinned?: boolean;
  onTogglePin?: () => void;
  onSendToAgent?: () => void;
  onRename: (next: string) => void;
  onDuplicate: () => void;
  onDelete: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(title || "");
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (editing) {
      setDraft(title || fallbackTitle);
      requestAnimationFrame(() => {
        inputRef.current?.focus();
        inputRef.current?.select();
      });
    }
  }, [editing, title, fallbackTitle]);

  const commit = () => {
    setEditing(false);
    const trimmed = draft.trim();
    if (trimmed && trimmed !== title) onRename(trimmed);
  };

  return (
    <div className="group/hdr flex items-center gap-1.5 border-b border-line/70 px-2.5 py-2">
      <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-lg bg-raise text-ink2">
        <Icon name={icon} size={13.5} />
      </span>
      <div className="min-w-0 flex-1">
        {editing ? (
          <input
            ref={inputRef}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onBlur={commit}
            onKeyDown={(e) => {
              if (e.key === "Enter") commit();
              else if (e.key === "Escape") setEditing(false);
            }}
            className="nodrag h-6 w-full rounded-md border border-acc bg-card px-1.5 text-[16px] font-semibold text-ink outline-none md:text-[13px]"
          />
        ) : (
          <button
            type="button"
            onDoubleClick={(e) => {
              e.stopPropagation();
              setEditing(true);
            }}
            title="双击重命名节点"
            className="block max-w-full truncate text-left text-[13px] font-semibold tracking-[-0.01em] text-ink hover:text-accd">
            {title || fallbackTitle}
          </button>
        )}
      </div>
      {badge}
      <NodeStatusPill status={status} progressText={progressText} />
      <div className="nodrag flex shrink-0 items-center gap-0.5">
        {onSendToAgent && (
          <button
            type="button"
            title="发给 Agent 对话 (⌘L)"
            aria-label="发给 Agent"
            onClick={(e) => {
              e.stopPropagation();
              onSendToAgent();
            }}
            className={`flex h-6 items-center justify-center rounded-md text-ink4 transition hover:bg-accs hover:text-accd focus-visible:w-6 focus-visible:opacity-100 group-hover/hdr:w-6 group-hover/hdr:opacity-100 group-focus-within/hdr:w-6 group-focus-within/hdr:opacity-100 ${
              selected ? "w-6 opacity-100" : "w-0 overflow-hidden opacity-0"
            }`}>
            <Icon name="chat" size={12} />
          </button>
        )}
        {onTogglePin && (
          <button
            type="button"
            title={pinned ? "收起常驻编辑区" : "固定展开编辑区"}
            aria-label={pinned ? "收起常驻编辑区" : "固定展开编辑区"}
            onClick={(e) => {
              e.stopPropagation();
              onTogglePin();
            }}
            className={`flex h-6 w-6 items-center justify-center rounded-md transition ${
              pinned
                ? "bg-accs text-accd"
                : "text-ink4 opacity-60 hover:bg-raise hover:text-ink2 group-hover/hdr:opacity-100"
            }`}>
            <Icon name="pin" size={11.5} />
          </button>
        )}
        <button
          type="button"
          title="重命名"
          aria-label="重命名"
          onClick={(e) => {
            e.stopPropagation();
            setEditing(true);
          }}
          className="hidden h-6 w-6 items-center justify-center rounded-md text-ink4 transition hover:bg-raise hover:text-ink2 group-hover/hdr:flex">
          <Icon name="edit" size={12} />
        </button>
        <button
          type="button"
          title="复制节点 (⌘D)"
          aria-label="复制节点"
          onClick={(e) => {
            e.stopPropagation();
            onDuplicate();
          }}
          className="hidden h-6 w-6 items-center justify-center rounded-md text-ink4 transition hover:bg-raise hover:text-ink2 group-hover/hdr:flex">
          <Icon name="duplicate" size={12} />
        </button>
        <button
          type="button"
          title="删除节点"
          aria-label="删除节点"
          onClick={(e) => {
            e.stopPropagation();
            onDelete();
          }}
          className="hidden h-6 w-6 items-center justify-center rounded-md text-ink4 transition hover:bg-bads hover:text-bad group-hover/hdr:flex">
          <Icon name="trash" size={12} />
        </button>
      </div>
    </div>
  );
}

/** 右侧统一输出端口 + TapNow/Flora 风格悬浮 `+` 快捷串联按钮 */
export function QuickChainHandle({
  nodeId,
  top = 86,
  tone = "blue",
  label = "输出",
  title = "拖出连线，或点击 + 快捷串联下一步",
}: {
  nodeId: string;
  top?: number;
  tone?: "blue" | "green";
  label?: string;
  title?: string;
}) {
  const actions = useCanvasActions();
  const handleCls =
    tone === "green" ? "canvas-handle-audio" : "canvas-handle-connected";

  return (
    <div
      style={{ top }}
      className="group/out pointer-events-none absolute -right-[6px] z-10 flex items-center"
      title={title}>
      <Handle
        type="source"
        position={Position.Right}
        id="out"
        className={`canvas-handle ${handleCls} pointer-events-auto !static !transform-none`}
      />
      <span className="canvas-handle-label canvas-quick-label pointer-events-none absolute left-[18px] whitespace-nowrap rounded-full border border-line bg-card/95 px-1.5 py-0.5 text-[10px] font-medium leading-none text-ink4 shadow-xs">
        {label}
      </span>
      <button
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          actions.openQuickChainMenu(nodeId, e.currentTarget);
        }}
        title="点击快捷串联下一个节点"
        aria-label="快捷串联下一步"
        className="canvas-quick-plus nodrag pointer-events-auto absolute left-[16px] flex h-5 w-5 items-center justify-center rounded-full border border-line bg-card text-ink3 shadow-card transition duration-150 hover:scale-110 hover:border-acc hover:bg-acc hover:text-white active:scale-95">
        <Icon name="plus" size={11} />
      </button>
    </div>
  );
}

/** 上游已连线参考图缩略胶囊：点击直接向提示词插入 `@图N` 引用（TapNow 模式） */
export function PromptRefChips({
  chips,
  onInsert,
}: {
  chips: RefThumbChip[];
  onInsert: (token: string) => void;
}) {
  if (!chips || chips.length === 0) return null;
  return (
    <div className="nodrag flex flex-wrap items-center gap-1">
      {chips.map((chip) => {
        const meta = imageRoleMeta(chip.role);
        return (
          <button
            key={chip.edgeId}
            type="button"
            onClick={() => onInsert(`@图${chip.index}(${chip.title}) `)}
            title={`点击插入「@图${chip.index}(${chip.title})」到提示词`}
            className="inline-flex h-6 max-w-[144px] items-center gap-1 rounded-lg border border-line bg-raise/80 pl-1 pr-1.5 text-[10.5px] font-medium text-ink2 transition hover:border-acc/40 hover:bg-accs hover:text-accd">
            {chip.file ? (
              <img
                src={posterUrl(chip.file, 80)}
                alt=""
                loading="lazy"
                className="h-4 w-4 shrink-0 rounded object-cover"
              />
            ) : (
              <Icon name="image" size={10} className="shrink-0 text-ink4" />
            )}
            <span className="shrink-0 font-mono text-[10px] text-acc">@{chip.index}</span>
            <span className="truncate">{chip.title || meta.short}</span>
          </button>
        );
      })}
    </div>
  );
}

export function NodeConflictBar({
  conflict,
  busy,
  onAcceptLatest,
  onForceMine,
}: {
  conflict: NodeConflictState;
  busy?: boolean;
  onAcceptLatest: () => void;
  onForceMine: () => void;
}) {
  const [showLatest, setShowLatest] = useState(false);
  const latestPrompt =
    typeof conflict.currentValues?.prompt === "string" ? conflict.currentValues.prompt : null;

  return (
    <div className="nodrag space-y-2 rounded-xl border border-warn/30 bg-warns px-2.5 py-2 text-[11.5px] leading-4 text-ink">
      <div className="flex items-start gap-1.5">
        <Icon name="alert" size={13} className="mt-0.5 shrink-0 text-warnd" />
        <div className="min-w-0 flex-1">
          <div className="font-medium text-warnd">工单已被对话或其他标签页更新</div>
          <div className="mt-0.5 text-[11px] text-ink2">{conflict.detail}</div>
        </div>
      </div>
      {showLatest && conflict.currentValues && (
        <div className="select-text cursor-text rounded-lg border border-line bg-card/90 p-2 text-[11px] leading-4 text-ink2">
          {latestPrompt != null ? (
            <>
              <div className="mb-0.5 text-[10.5px] font-medium text-ink4">服务端最新提示词</div>
              <div className="nowheel max-h-24 overflow-auto whitespace-pre-wrap break-words">
                {latestPrompt || "（空）"}
              </div>
            </>
          ) : (
            <pre className="nowheel max-h-24 overflow-auto whitespace-pre-wrap break-all font-mono text-[10.5px]">
              {JSON.stringify(conflict.currentValues, null, 2)}
            </pre>
          )}
        </div>
      )}
      <div className="flex flex-wrap items-center gap-1.5">
        {conflict.currentValues && (
          <button
            type="button"
            onClick={() => setShowLatest((v) => !v)}
            className="rounded-md border border-line bg-card px-2 py-0.5 text-[11px] font-medium text-ink2 transition hover:border-acc/40 hover:text-accd">
            {showLatest ? "收起最新值" : "查看最新值"}
          </button>
        )}
        <button
          type="button"
          disabled={busy}
          onClick={onAcceptLatest}
          className="rounded-md border border-line bg-card px-2 py-0.5 text-[11px] font-medium text-ink2 transition hover:border-acc/40 hover:text-accd disabled:opacity-45">
          采用最新值
        </button>
        <button
          type="button"
          disabled={busy}
          onClick={onForceMine}
          className="rounded-md bg-acc px-2 py-0.5 text-[11px] font-medium text-white transition hover:bg-accd disabled:opacity-45">
          保留我的草稿重新应用
        </button>
      </div>
    </div>
  );
}

export function NodeErrorBar({
  error,
  onRetry,
  retrying,
}: {
  error: string;
  onRetry?: () => void;
  retrying?: boolean;
}) {
  return (
    <div className="nodrag flex items-start gap-2 rounded-xl border border-bad/25 bg-bads px-2.5 py-2 text-[11.5px] leading-4">
      <Icon name="alert" size={13} className="mt-0.5 shrink-0 text-bad" />
      <div className="min-w-0 flex-1 select-text cursor-text break-words text-badd">{error}</div>
      {onRetry && (
        <Button
          size="sm"
          variant="secondary"
          icon="replay"
          disabled={retrying}
          onClick={onRetry}
          className="shrink-0">
          {retrying ? "重试中" : "重试"}
        </Button>
      )}
    </div>
  );
}

export function NodeTakeStrip({
  takes,
  activeTakeId,
  busy,
  onPick,
}: {
  takes: HydratedTake[];
  activeTakeId?: string | null;
  busy?: boolean;
  onPick: (tid: string) => void;
}) {
  const [showPrompt, setShowPrompt] = useState(false);
  if (!takes || takes.length === 0) return null;

  const active =
    takes.find((t) => (activeTakeId ? t.tid === activeTakeId : t.active)) || takes[0];
  const roleLabel = roleSummaryLabel(active?.role_summary);

  return (
    <div className="nodrag space-y-1.5">
      <div className="flex flex-wrap items-center gap-1">
        <span className="mr-0.5 text-[10.5px] text-ink4">版本</span>
        {takes.map((t, idx) => {
          const isAct = active ? t.tid === active.tid : t.active;
          return (
            <button
              key={t.tid}
              type="button"
              disabled={busy}
              onClick={() => {
                if (!isAct) onPick(t.tid);
              }}
              title={t.prompt ? `T${idx + 1} · ${t.prompt.slice(0, 80)}` : `T${idx + 1}`}
              className={`h-6 min-w-[28px] rounded-md px-1.5 font-mono text-[11px] transition disabled:opacity-45 ${
                isAct
                  ? "bg-accs font-semibold text-accd ring-1 ring-inset ring-acc/30"
                  : "bg-raise text-ink3 hover:bg-press hover:text-ink"
              }`}>
              T{idx + 1}
            </button>
          );
        })}
        {roleLabel && (
          <Tag tone={roleLabel.includes("FL2VA") ? "violet" : "default"}>{roleLabel}</Tag>
        )}
        {active?.prompt && (
          <button
            type="button"
            onClick={() => setShowPrompt((v) => !v)}
            className="ml-auto inline-flex items-center gap-0.5 rounded-md px-1.5 py-0.5 text-[11px] text-ink3 transition hover:bg-raise hover:text-ink">
            <span>历史提示词</span>
            <Icon
              name="chevron"
              size={11}
              className={`transition-transform duration-150 ${showPrompt ? "rotate-180" : ""}`}
            />
          </button>
        )}
      </div>

      {showPrompt && active?.prompt && (
        <div className="select-text cursor-text rounded-xl border border-line bg-raise/70 px-2.5 py-2 text-[11.5px] leading-4 text-ink2">
          <div className="mb-1 flex items-center justify-between gap-2 text-[10.5px] text-ink4">
            <span>该结果实际生成提示词</span>
            {active.model && <span className="font-mono">{active.model}</span>}
          </div>
          <div className="nowheel max-h-24 overflow-auto whitespace-pre-wrap break-words">
            {active.prompt}
          </div>
        </div>
      )}
    </div>
  );
}

export function NodeFooterLinks({
  jobId,
  openingChat,
  onOpenChat,
  onOpenJob,
}: {
  jobId?: string;
  openingChat?: boolean;
  onOpenChat: () => void;
  onOpenJob: () => void;
}) {
  if (!jobId) return null;
  return (
    <div className="nodrag flex items-center justify-between gap-2 border-t border-line/70 px-2.5 py-1.5 text-[11px]">
      <span
        title={`工单 ${jobId}`}
        className="min-w-0 truncate select-text cursor-text font-mono text-ink4">
        {jobId}
      </span>
      <div className="flex shrink-0 items-center gap-1">
        <button
          type="button"
          disabled={openingChat}
          onClick={onOpenChat}
          title="在画布左侧 Agent 对话中精修此节点 (⌘L)"
          className="inline-flex h-6 items-center gap-1 rounded-md px-1.5 font-medium text-ink3 transition hover:bg-accs hover:text-accd disabled:opacity-45">
          {openingChat ? <Spinner size={10} /> : <Icon name="chat" size={11.5} />}
          <span>发给 Agent</span>
        </button>
        <button
          type="button"
          onClick={onOpenJob}
          className="inline-flex h-6 items-center gap-1 rounded-md px-1.5 font-medium text-ink3 transition hover:bg-raise hover:text-accd">
          <Icon name="external" size={11.5} />
          <span>打开工单</span>
        </button>
      </div>
    </div>
  );
}

/**
 * 全画布唯一 <video> 挂载组件（由 CanvasLiveStore 全局 LRU 解码池驱动）：
 * - 全画布同时最多挂载 2 个 <video>、最多 1 个播放；
 * - 节点离开视口、取消选中且暂停、缩放 < 0.45 或第 3 个视频播放时，干净卸载释放硬件解码器并记住 currentTime；
 * - 静息态展示极轻 posterUrl 缩略图，保障 50+ 节点 60fps 丝滑平移缩放。
 */
export function NodeVideoPlayer({
  nodeId,
  file,
  aspect,
  selected,
  compact = false,
  showFrameBar = true,
  fps = DEFAULT_FPS,
  extracting,
  onExtractFrame,
  onRegisterVideo,
}: {
  nodeId: string;
  file?: string | null;
  aspect: AspectRatio;
  selected: boolean;
  compact?: boolean;
  showFrameBar?: boolean;
  fps?: number;
  extracting?: boolean;
  onExtractFrame?: (timestampS: number, videoEl: HTMLVideoElement | null) => void;
  onRegisterVideo: (nodeId: string, el: HTMLVideoElement | null, fps?: number) => void;
}) {
  const { store } = useCanvasActions();
  const poolMounted = useVideoSlotMounted(nodeId);
  const [frameReady, setFrameReady] = useState(false);
  const [currentTime, setCurrentTime] = useState(() => store.getSavedVideoTime(nodeId));
  const [duration, setDuration] = useState(0);
  const [playing, setPlaying] = useState(false);
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);
  const prevFileRef = useRef(file);
  const mounted = Boolean(file && poolMounted);
  const rate = fps > 0 && Number.isFinite(fps) ? fps : DEFAULT_FPS;
  const box = aspectBoxStyle(aspect, undefined, undefined, compact);

  // 节点被选中且有片源时自动申请解码槽；取消选中且未在播由 store 自动释放
  useEffect(() => {
    if (file && selected) {
      store.requestVideoMount(nodeId, false);
    }
  }, [file, selected, nodeId, store]);

  // 仅在片源实际切换时复位时间，避免虚拟滚动重新挂载时擦除记忆的 currentTime
  useEffect(() => {
    if (prevFileRef.current === file) return;
    prevFileRef.current = file;
    setCurrentTime(0);
    setDuration(0);
    setPlaying(false);
    setFrameReady(false);
    store.saveVideoTime(nodeId, 0);
  }, [file, nodeId, store]);

  // 离开视口时释放暂停中的 <video> 解码器槽位
  useEffect(() => {
    const el = containerRef.current;
    if (!el || !mounted || typeof IntersectionObserver === "undefined") return;
    const io = new IntersectionObserver(
      (entries) => {
        const entry = entries[0];
        if (entry && !entry.isIntersecting) {
          const v = videoRef.current;
          if (!v || v.paused) {
            store.releaseVideoMount(nodeId);
          }
        }
      },
      { threshold: 0 },
    );
    io.observe(el);
    return () => io.disconnect();
  }, [mounted, nodeId, store]);

  // 注册到 store 与快捷键映射表（与销毁解耦，避免仅 rate 变动触发清空 src）
  useEffect(() => {
    const el = mounted ? videoRef.current : null;
    if (el && el.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA && el.videoWidth > 0) {
      setFrameReady(true);
    }
    store.registerVideoEl(nodeId, el, rate);
    onRegisterVideo(nodeId, el, rate);
    return () => {
      store.registerVideoEl(nodeId, null);
      onRegisterVideo(nodeId, null);
    };
  }, [nodeId, mounted, file, rate, store, onRegisterVideo]);

  // 独立销毁清理：配合 <video key={file}> 确保仅释放旧元素，绝不误清切换后新 take 的 src
  useEffect(() => {
    const el = mounted ? videoRef.current : null;
    return () => {
      if (el) {
        if (el.hasAttribute("src") && el.readyState > 0 && Number.isFinite(el.currentTime)) {
          store.saveVideoTime(nodeId, el.currentTime);
        }
        try {
          el.pause();
          el.removeAttribute("src");
          el.load();
        } catch {
          /* ignore */
        }
      }
    };
  }, [nodeId, mounted, file, store]);

  // 组件卸载（如虚拟视口裁剪或分区折叠）时释放 LRU 解码器槽位（排在 el 清理之后，避免 el.load() 先把 currentTime 归零）
  useEffect(() => {
    return () => {
      store.releaseVideoMount(nodeId);
    };
  }, [nodeId, store]);

  useEffect(() => {
    if (!mounted) {
      setFrameReady(false);
      setPlaying(false);
    }
  }, [mounted]);

  if (!file) {
    return (
      <div className="flex w-full justify-center rounded-xl bg-raise/70 p-2">
        <div
          style={{ aspectRatio: box.aspectRatio, maxHeight: box.maxHeight }}
          className="flex h-full max-w-full flex-col items-center justify-center rounded-lg border border-dashed border-line2/80 bg-bg/60 px-4 text-center">
          <Icon name="video" size={20} className="mb-1.5 text-ink4" />
          <span className="text-[11.5px] font-medium text-ink3">尚未生成视频</span>
          <span className="mt-0.5 font-mono text-[10.5px] text-ink4">{aspect}</span>
        </div>
      </div>
    );
  }

  const handleStep = (delta: -1 | 1) => {
    const el = videoRef.current;
    if (!el) {
      store.requestVideoMount(nodeId, false);
      return;
    }
    const nextT = stepVideoFrame(el, delta, rate);
    setCurrentTime(nextT);
    store.saveVideoTime(nodeId, nextT);
  };

  return (
    <div ref={containerRef} className="space-y-1.5">
      <div className="flex w-full justify-center overflow-hidden rounded-xl bg-stage">
        <div
          style={{ aspectRatio: box.aspectRatio, maxHeight: box.maxHeight }}
          className="relative flex w-full items-center justify-center overflow-hidden bg-stage">
          {mounted ? (
            <video
              key={file}
              ref={videoRef}
              src={mediaUrl(file)}
              poster={posterUrl(file, 640)}
              preload="metadata"
              playsInline
              controls
              onTimeUpdate={(e) => {
                const t = e.currentTarget.currentTime;
                setCurrentTime(t);
                store.saveVideoTime(nodeId, t);
              }}
              onLoadedMetadata={(e) => {
                const v = e.currentTarget;
                setDuration(v.duration || 0);
                const saved = store.getSavedVideoTime(nodeId);
                if (saved > 0.05 && v.duration > 0 && saved < v.duration - 0.05) {
                  try {
                    v.currentTime = saved;
                    setCurrentTime(saved);
                  } catch {
                    /* ignore */
                  }
                }
                if (store.consumeAutoPlay(nodeId)) {
                  void v.play().catch(() => {});
                }
              }}
              onLoadedData={(e) => {
                if (e.currentTarget.videoWidth > 0) setFrameReady(true);
              }}
              onSeeked={(e) => {
                if (e.currentTarget.videoWidth > 0) setFrameReady(true);
              }}
              onPlay={() => {
                setPlaying(true);
                store.notifyVideoPlay(nodeId);
              }}
              onPause={() => {
                setPlaying(false);
                store.notifyVideoPause(nodeId, selected);
              }}
              onEnded={() => {
                setPlaying(false);
                store.notifyVideoPause(nodeId, selected);
              }}
              className="nodrag h-full w-full bg-black object-contain"
            />
          ) : (
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                store.requestVideoMount(nodeId, true);
              }}
              title="点击播放视频"
              className="nodrag group relative flex h-full w-full items-center justify-center">
              <img
                src={posterUrl(file, 640)}
                alt="视频封面"
                loading="lazy"
                className="h-full w-full object-contain"
              />
              <span className="absolute flex h-9 w-9 items-center justify-center rounded-full bg-black/55 text-white shadow-card transition duration-150 group-hover:scale-105 group-hover:bg-black/75">
                <Icon name="play" size={15} className="ml-0.5" />
              </span>
              {currentTime > 0.05 && (
                <span className="pointer-events-none absolute bottom-1.5 left-1.5 rounded-full bg-black/60 px-1.5 py-0.5 font-mono text-[10px] text-white">
                  {fmtTimecode(currentTime)}
                </span>
              )}
            </button>
          )}
        </div>
      </div>

      {/* 帧级微调与派生工具栏（仅展开态展示，静息卡片保持视觉纯粹） */}
      {showFrameBar && onExtractFrame && (
        <div className="nodrag flex items-center gap-1 rounded-xl border border-line bg-raise/70 px-2 py-1.5">
          <span
            title={duration > 0 ? `总时长 ${fmtTimecode(duration)} · ${rate} fps` : `${rate} fps`}
            className="select-text cursor-text font-mono text-[11px] font-medium text-ink2">
            {fmtTimecode(currentTime)}
          </span>
          {mounted && (
            <div className="ml-0.5 flex items-center gap-0.5">
              <button
                type="button"
                title="后退 1 帧（, 或 [）"
                aria-label="后退 1 帧"
                onClick={() => handleStep(-1)}
                className="inline-flex h-6 items-center gap-0.5 rounded-md bg-card px-1.5 text-[10.5px] font-medium text-ink2 ring-1 ring-inset ring-line transition hover:border-acc/40 hover:text-accd">
                <Icon name="step-back" size={10} />
                <span>-1帧</span>
              </button>
              <button
                type="button"
                title="前进 1 帧（. 或 ]）"
                aria-label="前进 1 帧"
                onClick={() => handleStep(1)}
                className="inline-flex h-6 items-center gap-0.5 rounded-md bg-card px-1.5 text-[10.5px] font-medium text-ink2 ring-1 ring-inset ring-line transition hover:border-acc/40 hover:text-accd">
                <span>+1帧</span>
                <Icon name="step-forward" size={10} />
              </button>
            </div>
          )}
          <button
            type="button"
            disabled={extracting || !mounted || !frameReady}
            onClick={() => {
              const el = videoRef.current;
              if (!el || !frameReady) return;
              if (playing) el.pause();
              onExtractFrame(el.currentTime, el);
            }}
            title={
              !mounted
                ? "请先点击画面展开播放器并定位目标帧后再取帧"
                : !frameReady
                  ? "正在加载视频画面…"
                  : "截取当前画面并创建首帧派生视频节点"
            }
            className="ml-auto inline-flex h-6 shrink-0 items-center gap-1 rounded-lg bg-acc px-2 text-[11px] font-medium text-white shadow-xs transition hover:bg-accd active:scale-[0.97] disabled:pointer-events-none disabled:opacity-45">
            {extracting ? <Spinner size={10} className="text-white" /> : <Icon name="frame" size={11.5} />}
            <span>{extracting ? "取帧中…" : "用这一帧做新视频"}</span>
          </button>
        </div>
      )}
    </div>
  );
}
