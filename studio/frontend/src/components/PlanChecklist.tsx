import React, { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  computeDockSheetMaxHeight,
  computeMonotonicDockBarPct,
  fmtDurShort,
  planStepKey,
  resolvePlanStepStatusLabel,
  summarizePlan,
  type MonotonicProgressState,
  type PlanState,
  type PlanStep,
  type SubmitProgressInfo,
} from "@/lib/toolReadable";
import { Icon, isSelecting, SmoothCollapse, Spinner, Tag } from "@/components/ui";

export interface PlanLiveAction {
  hasLiveTool: boolean;
  toolName?: string;
  toolTitle?: string;
  receiving?: boolean;
  bashDescClosed?: boolean;
  progress?: SubmitProgressInfo | null;
  outTail?: string;
  thinking?: string;
  onOpenLiveLog?: (e: React.MouseEvent) => void;
  onOpenLiveThinking?: () => void;
}

/** 统一校验实时子动作文案：receiving 且为未闭合描述的 bash 或未知工具名时绝不闪现半截参数或命令猜测 */
export function resolvePlanLiveToolLabel(liveAction?: PlanLiveAction | null): {
  rowLabel: string;
  dockLabel: string;
} | null {
  if (!liveAction?.hasLiveTool) return null;
  const title = liveAction.toolTitle?.trim() || "";
  if (!title) return null;
  if (liveAction.receiving) {
    if (!liveAction.toolName || (liveAction.toolName === "bash" && !liveAction.bashDescClosed)) {
      return null;
    }
    if (liveAction.toolName === "bash") {
      return { rowLabel: title, dockLabel: title };
    }
    return { rowLabel: `正在准备：${title}`, dockLabel: title };
  }
  return { rowLabel: title, dockLabel: title };
}

const MOBILE_FOCUS_ROWS = 3;
const DESKTOP_FOCUS_ROWS = 6;

/* ── 聚焦优先级排序（单一确定性序列表）：移动端取前 3 项、桌面端取前 6 项，数学保证 移动端窗口 ⊆ 桌面端窗口 ── */
function computeFocusPriorityOrder(steps: PlanStep[]): number[] {
  const n = steps.length;
  if (n === 0) return [];

  let anchorIdx = steps.findIndex((s) => s.status === "in_progress");
  if (anchorIdx < 0) {
    for (let i = n - 1; i >= 0; i--) {
      if (steps[i].status === "failed") {
        anchorIdx = i;
        break;
      }
    }
  }
  if (anchorIdx < 0) {
    for (let i = n - 1; i >= 0; i--) {
      if (steps[i].status === "done") {
        anchorIdx = i;
        break;
      }
    }
  }
  if (anchorIdx < 0) anchorIdx = 0;

  const order: number[] = [];
  const seen = new Set<number>();
  const push = (idx: number) => {
    if (idx >= 0 && idx < n && !seen.has(idx)) {
      seen.add(idx);
      order.push(idx);
    }
  };

  // 1. 当前进行中（或最近受阻/已完成/首个待办）
  push(anchorIdx);

  // 2. 前 1 项已完成（若紧邻前一项为受阻步，优先保留该受阻步）
  if (anchorIdx - 1 >= 0 && steps[anchorIdx - 1].status === "failed") {
    push(anchorIdx - 1);
  } else {
    for (let i = anchorIdx - 1; i >= 0; i--) {
      if (steps[i].status === "done") {
        push(i);
        break;
      }
    }
  }

  // 3. 后 1 项待办
  for (let i = anchorIdx + 1; i < n; i++) {
    if (steps[i].status === "pending") {
      push(i);
      break;
    }
  }

  // 4. 锚点附近最近的失败项
  for (let i = anchorIdx; i >= 0; i--) {
    if (steps[i].status === "failed" && !seen.has(i)) {
      push(i);
      break;
    }
  }
  for (let i = anchorIdx + 1; i < n; i++) {
    if (steps[i].status === "failed" && !seen.has(i)) {
      push(i);
      break;
    }
  }

  // 5. 其他进行中项（若有）
  for (let i = 0; i < n; i++) {
    if (steps[i].status === "in_progress") push(i);
  }

  // 6. 由近及远补齐相邻步骤
  for (let offset = 1; offset < n && order.length < n; offset++) {
    push(anchorIdx - offset);
    push(anchorIdx + offset);
  }

  return order;
}

function PlanStepRow({
  step,
  mode,
  isActive,
  isCcPlan,
  showLiveSubAction,
  liveAction,
  stepToolCount,
  isSelected = false,
  onSelectStep,
}: {
  step: PlanStep;
  mode: "live" | "full";
  isActive: boolean;
  isCcPlan: boolean;
  showLiveSubAction: boolean;
  liveAction?: PlanLiveAction | null;
  stepToolCount?: number;
  isSelected?: boolean;
  onSelectStep?: (stepKey: string) => void;
}) {
  const isRunning = step.status === "in_progress" && isActive;
  const isIdleInProgress = step.status === "in_progress" && !isActive;
  const isFailed = step.status === "failed";
  const isDone = step.status === "done";
  const isSkipped = step.status === "skipped";
  const stepKey = planStepKey(step);
  const canFocusGroup = Boolean(onSelectStep && (stepToolCount ?? 0) > 0);
  const isLiveMode = mode === "live";

  const rowSurface = isSelected
    ? "bg-accs/55 py-1 ring-1 ring-inset ring-acc/25 sm:py-1.5"
    : isRunning
      ? "bg-accs/45 py-1 ring-1 ring-inset ring-acc/15 sm:py-2"
      : isFailed
        ? "bg-warns/40 py-1 ring-1 ring-inset ring-warn/20 sm:py-1.5"
        : isIdleInProgress
          ? `py-1 sm:py-1.5 ${isCcPlan ? "bg-accs/35" : "bg-warns/35"}`
          : canFocusGroup
            ? "py-0.5 hover:bg-raise/65 sm:py-1"
            : "py-0.5 sm:py-1";

  const idleProgressTone = isCcPlan ? "text-accd" : "text-warnd";
  const titleTone = isRunning
    ? "ai-shimmer-text font-medium"
    : isFailed
      ? "font-medium text-warnd"
      : isIdleInProgress
        ? `font-medium ${idleProgressTone}`
        : isSelected
          ? "font-medium text-ink"
          : isDone
            ? "text-ink3"
            : isSkipped
              ? "text-ink4 line-through"
              : "text-ink4";

  const subTool = showLiveSubAction && isRunning ? resolvePlanLiveToolLabel(liveAction) : null;
  const hasSubProgress = Boolean(showLiveSubAction && isRunning && liveAction?.progress);
  const hasSubTool = Boolean(!hasSubProgress && subTool);
  const hasSubThink = Boolean(
    showLiveSubAction && isRunning && !hasSubProgress && !hasSubTool && liveAction?.thinking,
  );

  const hasMobileMeta = Boolean(step.added || isFailed || isIdleInProgress || canFocusGroup);
  const hasDur = step.dur_ms != null && step.dur_ms > 0 && !isRunning;

  const showNoteOnMobile = !isLiveMode || isRunning || isFailed || isIdleInProgress;

  const statusSrLabel = resolvePlanStepStatusLabel(step.status, isActive || isCcPlan);

  const handleRowClick = () => {
    if (!canFocusGroup || isSelecting()) return;
    onSelectStep?.(stepKey);
  };

  return (
    <div
      onClick={canFocusGroup ? handleRowClick : undefined}
      className={`min-w-0 rounded-lg px-2 transition-colors duration-150 motion-reduce:transition-none sm:rounded-xl sm:px-2.5 ${rowSurface} ${
        canFocusGroup ? "cursor-pointer" : ""
      } ${step.added ? "chat-step-breathe" : ""}`}
    >
      <div className="flex min-w-0 items-start gap-1.5 sm:gap-2">
        {/* 左侧状态指示（含读屏状态朗读） */}
        <span className="sr-only">{statusSrLabel}</span>
        <span
          className="mt-[1px] flex h-4 w-4 shrink-0 items-center justify-center sm:mt-[2px]"
          aria-hidden="true"
        >
          {isDone ? (
            <Icon name="check" size={12} className="text-ok" />
          ) : isRunning ? (
            <span className="live-ring-breathe h-2 w-2 rounded-full bg-acc" />
          ) : isIdleInProgress ? (
            <Icon name="clock" size={12} className={idleProgressTone} />
          ) : isFailed ? (
            <Icon name="alert" size={12} className="text-warnd" />
          ) : isSkipped ? (
            <span className="h-[1.5px] w-2.5 rounded-full bg-ink4/65" />
          ) : (
            <span className="h-3 w-3 rounded-full border border-line2" />
          )}
        </span>

        {/* 计划步骤标题：live 态移动端单行截断不折行，full 态允许安全折行 */}
        <span
          className={`min-w-0 flex-1 select-text text-[12.5px] leading-[18px] sm:text-[13px] sm:leading-5 ${
            isLiveMode
              ? "truncate sm:overflow-visible sm:whitespace-normal sm:break-words"
              : "break-words"
          } ${titleTone}`}
          title={step.title}
        >
          {step.title}
        </span>

        {/* 右侧元信息：动态新增 / 受阻 / 未完成 / 关联步数 / 耗时（耗时移动端隐藏，且仅耗时时不占空隙） */}
        {(hasMobileMeta || hasDur) && (
          <span
            className={`${
              hasMobileMeta ? "flex" : "hidden sm:flex"
            } shrink-0 items-center gap-1 pt-[1px] sm:gap-1.5`}
          >
            {step.added && (
              <Tag tone="info" title="执行过程中根据实际检查结果动态插入的步骤">
                新增
              </Tag>
            )}
            {isFailed && <Tag tone="warn">未走通</Tag>}
            {isIdleInProgress && <Tag tone={isCcPlan ? "info" : "warn"}>{statusSrLabel}</Tag>}
            {canFocusGroup && (
              <button
                type="button"
                aria-pressed={isSelected}
                aria-label={`查看「${step.title}」的 ${stepToolCount} 步操作`}
                onClick={(e) => {
                  e.stopPropagation();
                  onSelectStep?.(stepKey);
                }}
                title={isSelected ? "点击取消聚焦该步骤的操作明细" : `展开并定位该步骤下的 ${stepToolCount} 步操作`}
                className={`inline-flex h-5 shrink-0 cursor-pointer items-center gap-0.5 rounded-full px-1.5 font-mono text-[11px] tabular-nums transition duration-150 active:scale-[0.96] motion-reduce:transition-none motion-reduce:active:scale-100 ${
                  isSelected
                    ? "bg-acc text-white"
                    : "bg-raise/90 text-ink3 hover:bg-accs hover:text-accd"
                }`}
              >
                <span>{stepToolCount} 步</span>
              </button>
            )}
            {hasDur && (
              <span className="hidden shrink-0 font-mono text-[11px] tabular-nums text-ink4 sm:inline">
                {fmtDurShort(step.dur_ms)}
              </span>
            )}
          </span>
        )}
      </div>

      {/* 当前进行中步骤下方直接嵌套 1 行实时子动作（移动端紧凑单行 px-2 py-1 + truncate） */}
      {hasSubProgress && liveAction?.progress && (
        <div className="ml-5 mt-1 flex min-w-0 items-center gap-1.5 rounded-lg bg-card/75 px-2 py-1 sm:ml-6 sm:mt-1.5 sm:gap-2 sm:bg-transparent sm:px-0 sm:py-0">
          <span
            className="min-w-0 flex-1 truncate text-[11.5px] leading-4 text-ink2 sm:text-[12px]"
            title={liveAction.progress.detail || liveAction.progress.stage}
          >
            {liveAction.progress.stage}
          </span>
          <div
            className={`h-1.5 w-12 shrink-0 overflow-hidden rounded-full bg-raise/90 ring-1 ring-inset ring-line/70 sm:w-24 sm:bg-card/90 ${
              liveAction.progress.percent == null ? "progress-indeterminate" : ""
            }`}
          >
            {liveAction.progress.percent != null && (
              <div
                className="progress-shimmer h-full rounded-full bg-acc transition-[width] duration-[180ms] ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none"
                style={{ width: `${liveAction.progress.percent}%` }}
              />
            )}
          </div>
          {liveAction.progress.percent != null && (
            <span className="shrink-0 font-mono text-[11px] font-semibold tabular-nums text-accd">
              {liveAction.progress.percent}%
            </span>
          )}
          {liveAction.onOpenLiveLog && (
            <button
              type="button"
              onClick={liveAction.onOpenLiveLog}
              className="shrink-0 cursor-pointer rounded-md bg-card px-1.5 py-0.5 text-[11px] font-medium text-accd ring-1 ring-inset ring-acc/25 transition duration-150 hover:bg-acc hover:text-white active:scale-[0.96] motion-reduce:transition-none motion-reduce:active:scale-100"
            >
              看日志
            </button>
          )}
        </div>
      )}

      {hasSubTool && subTool && (
        <div className="ml-5 mt-1 flex min-w-0 items-center gap-1.5 rounded-lg bg-card/75 px-2 py-1 text-[11.5px] leading-4 text-ink3 sm:ml-6 sm:bg-transparent sm:px-0 sm:py-0 sm:text-[12px]">
          <Spinner size={11} className="shrink-0 text-acc" />
          <span className="min-w-0 flex-1 truncate text-ink2" title={subTool.rowLabel}>
            {subTool.rowLabel}
          </span>
          {liveAction?.outTail && liveAction?.onOpenLiveLog && (
            <button
              type="button"
              onClick={liveAction.onOpenLiveLog}
              className="shrink-0 cursor-pointer rounded-md px-1.5 py-0.5 text-[11px] font-medium text-accd transition duration-150 hover:bg-card/85 active:scale-[0.96] motion-reduce:transition-none motion-reduce:active:scale-100"
            >
              实时输出
            </button>
          )}
        </div>
      )}

      {hasSubThink && liveAction?.thinking && (
        <div className="ml-5 mt-1 flex min-w-0 items-center gap-1.5 rounded-lg bg-card/75 px-2 py-1 sm:ml-6 sm:bg-transparent sm:px-0 sm:py-0">
          <Icon
            name="sparkle"
            size={11}
            className="shrink-0 animate-pulse text-acc motion-reduce:animate-none"
          />
          {liveAction.onOpenLiveThinking ? (
            <button
              type="button"
              onClick={liveAction.onOpenLiveThinking}
              title="点击展开完整思考过程"
              className="flex min-w-0 flex-1 cursor-pointer items-center gap-1.5 text-left text-[11.5px] leading-4 text-ink3 transition duration-150 hover:text-ink motion-reduce:transition-none sm:text-[12px]"
            >
              <span className="ai-thinking-preview-mask min-w-0 flex-1 truncate">
                {liveAction.thinking.slice(-120)}
              </span>
              <span className="shrink-0 text-[11px] text-accd">展开</span>
            </button>
          ) : (
            <span className="ai-thinking-preview-mask min-w-0 flex-1 truncate text-[11.5px] leading-4 text-ink3 sm:text-[12px]">
              {liveAction.thinking.slice(-120)}
            </span>
          )}
        </div>
      )}

      {/* 静态/受阻补充说明：live 态移动端仅展示当前进行中/受阻步的单行说明 */}
      {step.note && !hasSubProgress && !hasSubTool && !hasSubThink && (
        <div
          className={`mt-0.5 min-w-0 select-text pl-5 text-[11.5px] leading-4 sm:pl-6 sm:text-[12px] ${
            showNoteOnMobile ? "block" : "hidden sm:block"
          } ${isLiveMode ? "truncate" : "break-words"} ${
            isFailed ? "text-warnd/90" : "text-ink4"
          }`}
          title={step.note}
        >
          {step.note}
        </div>
      )}
    </div>
  );
}

/** 短宽兜底：在元素尚未排版（clientWidth===0）时按宽字符权重估算是否需要展开按钮 */
function isFallbackLongExplanation(text: string): boolean {
  if (!text) return false;
  if (text.includes("\n")) return true;
  let units = 0;
  for (let i = 0; i < text.length; i++) {
    units += text.charCodeAt(i) >= 0x2e80 ? 2 : 1;
    if (units > 24) return true;
  }
  return false;
}

function PlanChecklist({
  plan,
  mode,
  isActive,
  liveAction,
  stepToolCounts,
  selectedStepKey,
  onSelectStep,
  noScrollLimit = false,
  className = "",
}: {
  plan: PlanState;
  mode: "live" | "full";
  isActive: boolean;
  liveAction?: PlanLiveAction | null;
  stepToolCounts?: Record<string, number>;
  selectedStepKey?: string | null;
  onSelectStep?: (stepKey: string) => void;
  noScrollLimit?: boolean;
  className?: string;
}) {
  const [showAll, setShowAll] = useState(false);
  const [explainOpen, setExplainOpen] = useState(false);
  const [explainOverflow, setExplainOverflow] = useState(false);
  const explainRef = useRef<HTMLDivElement | null>(null);
  const explainId = useId();
  const steps = plan.steps;
  const stats = useMemo(() => summarizePlan(steps), [steps]);

  useEffect(() => {
    setExplainOpen(false);
  }, [plan.explanation]);

  useLayoutEffect(() => {
    const text = plan.explanation || "";
    if (!text) {
      setExplainOverflow(false);
      return;
    }
    if (explainOpen) return;
    const el = explainRef.current;
    if (!el) return;
    const measure = () => {
      if (el.clientWidth > 0 || el.clientHeight > 0) {
        setExplainOverflow(
          el.scrollHeight > el.clientHeight + 1 || el.scrollWidth > el.clientWidth + 1,
        );
      } else {
        setExplainOverflow(isFallbackLongExplanation(text));
      }
    };
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [plan.explanation, explainOpen, mode]);

  const { mobileFocusedSet, desktopFocusedSet } = useMemo(() => {
    if (mode !== "live" || steps.length <= MOBILE_FOCUS_ROWS) {
      return {
        mobileFocusedSet: null as Set<number> | null,
        desktopFocusedSet: null as Set<number> | null,
      };
    }
    const order = computeFocusPriorityOrder(steps);
    return {
      mobileFocusedSet: new Set(order.slice(0, MOBILE_FOCUS_ROWS)),
      desktopFocusedSet:
        steps.length > DESKTOP_FOCUS_ROWS ? new Set(order.slice(0, DESKTOP_FOCUS_ROWS)) : null,
    };
  }, [mode, steps]);

  const mobileHiddenCount = mobileFocusedSet ? Math.max(0, steps.length - mobileFocusedSet.size) : 0;
  const desktopHiddenCount = desktopFocusedSet ? Math.max(0, steps.length - desktopFocusedSet.size) : 0;

  const firstActiveIdx = useMemo(
    () => steps.findIndex((s) => s.status === "in_progress"),
    [steps],
  );

  const rawPct = stats.total > 0 ? Math.round((stats.done / stats.total) * 100) : 0;
  const barPct =
    stats.total === 0
      ? 0
      : isActive && stats.done === 0 && stats.inProgress > 0
        ? 8
        : Math.max(0, Math.min(100, rawPct));

  const barTone =
    !isActive && stats.failed > 0
      ? "bg-warn"
      : !isActive && stats.done === stats.total
        ? "bg-ok"
        : "bg-acc";

  if (!steps.length) return null;

  const useSoftScrollLimit = !noScrollLimit && (mode === "full" || (mode === "live" && showAll));
  const showExplainToggle = Boolean(plan.explanation && (explainOpen || explainOverflow));

  return (
    <div className={`min-w-0 space-y-1 sm:space-y-1.5 ${className}`.trim()}>
      {/* 顶部极细 2px 总进度条 + 右侧紧凑进度标注（live 态移动端头部已显 X/Y，此处仅留 2px 细条压低高度） */}
      <div className="flex min-w-0 items-center gap-2 px-0.5 sm:gap-2.5">
        <div
          className="h-[2px] flex-1 overflow-hidden rounded-full bg-line/85"
          role="progressbar"
          aria-valuenow={rawPct}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-label={`计划进度 ${stats.done}/${stats.total}`}
        >
          <div
            className={`h-full rounded-full transition-[width] duration-[180ms] ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none ${barTone} ${
              isActive && barPct < 100 ? "progress-shimmer" : ""
            }`}
            style={{ width: `${barPct}%` }}
          />
        </div>
        <span
          className={`${
            mode === "live" ? "hidden sm:inline" : "inline"
          } shrink-0 font-mono text-[11px] font-medium tabular-nums text-ink3`}
        >
          计划 {stats.done}/{stats.total}
        </span>
      </div>

      {/* 变更/增补说明（若有）：窄屏默认单行裁切防撑高，基于真实 DOM 溢出检测提供触控与键盘展开/收起 */}
      {plan.explanation && (
        <div className="flex min-w-0 items-start gap-1.5 px-0.5">
          <div
            ref={explainRef}
            id={explainId}
            className={`min-w-0 flex-1 select-text break-words text-[11px] leading-4 text-ink3 sm:text-[11.5px] ${
              explainOpen
                ? ""
                : mode === "full"
                  ? "line-clamp-1 sm:line-clamp-none"
                  : "line-clamp-1"
            }`}
            title={plan.explanation}
          >
            {plan.explanation}
          </div>
          {showExplainToggle && (
            <button
              type="button"
              aria-expanded={explainOpen}
              aria-controls={explainId}
              aria-label={explainOpen ? "收起计划变更说明" : "展开计划变更说明全文"}
              onClick={(e) => {
                e.stopPropagation();
                setExplainOpen((v) => !v);
              }}
              className={`shrink-0 cursor-pointer rounded px-1 py-0 text-[11px] font-medium leading-4 text-accd transition hover:bg-accs active:scale-[0.96] motion-reduce:transition-none motion-reduce:active:scale-100 ${
                mode === "full" ? "sm:hidden" : ""
              }`}
            >
              {explainOpen ? "收起" : "展开"}
            </button>
          )}
        </div>
      )}

      {/* 计划条目列表：纯 CSS 响应式聚焦窗口（移动端 ≤3 项、桌面端 ≤6 项），零 JS resize 抖动 */}
      <div
        className={`flex min-w-0 flex-col ${
          useSoftScrollLimit
            ? "max-h-[34vh] overflow-y-auto overscroll-contain sm:max-h-none sm:overflow-visible"
            : ""
        }`}
      >
        {steps.map((step, idx) => {
          const stepKey = planStepKey(step);
          const key = step.id || `plan-step-${idx}-${step.title}`;
          const rowInner = (
            <PlanStepRow
              step={step}
              mode={mode}
              isActive={isActive}
              isCcPlan={plan.source === "cc_tasks"}
              showLiveSubAction={idx === firstActiveIdx}
              liveAction={liveAction}
              stepToolCount={stepToolCounts?.[stepKey]}
              isSelected={mode === "full" && !!selectedStepKey && selectedStepKey === stepKey}
              onSelectStep={mode === "full" ? onSelectStep : undefined}
            />
          );

          // Tier 1: 全端聚焦窗口内（或 full 模式 / ≤3 步）
          if (!mobileFocusedSet || mobileFocusedSet.has(idx)) {
            return (
              <div key={key} className="flex min-w-0 flex-col py-px sm:py-0.5">
                {rowInner}
              </div>
            );
          }

          // Tier 2: 桌面端聚焦窗口内、移动端窗口外（纯 CSS hidden sm:flex 隐藏，展开时显露）
          if (!desktopFocusedSet || desktopFocusedSet.has(idx)) {
            return (
              <div
                key={key}
                className={`${
                  showAll ? "flex" : "hidden sm:flex"
                } min-w-0 flex-col py-px sm:py-0.5`}
              >
                {rowInner}
              </div>
            );
          }

          // Tier 3: 双端聚焦窗口外（>6 步时的超出项，SmoothCollapse 原位阻尼开合）
          return (
            <SmoothCollapse
              key={key}
              open={showAll}
              unmountOnClose={false}
              className="grid-cols-1 min-w-0"
            >
              <div className="flex min-w-0 flex-col py-px sm:py-0.5">{rowInner}</div>
            </SmoothCollapse>
          );
        })}
      </div>

      {/* 折叠提示与展开入口：4–6 步仅移动端显示（sm:hidden）；>6 步双端按各自隐藏数提示 */}
      {mobileHiddenCount > 0 && (
        <div
          className={`flex min-w-0 items-center justify-between ${
            desktopHiddenCount === 0 ? "sm:hidden" : ""
          }`}
        >
          <button
            type="button"
            aria-expanded={showAll}
            onClick={(e) => {
              e.stopPropagation();
              setShowAll((v) => !v);
            }}
            className="inline-flex min-w-0 max-w-full cursor-pointer items-center gap-1 rounded-lg px-1.5 py-0.5 text-[11px] font-medium leading-4 text-ink3 transition duration-150 hover:bg-raise/75 hover:text-ink active:scale-[0.97] motion-reduce:transition-none motion-reduce:active:scale-100"
          >
            <Icon
              name="chevron"
              size={11}
              className={`shrink-0 transition-transform duration-[180ms] ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none ${
                showAll ? "rotate-180" : ""
              }`}
            />
            {showAll ? (
              <span className="truncate">收起计划视图</span>
            ) : (
              <>
                <span className="truncate sm:hidden">
                  其余 {mobileHiddenCount} 项已折叠 · 展开查看全部
                </span>
                {desktopHiddenCount > 0 && (
                  <span className="hidden truncate sm:inline">
                    还有 {desktopHiddenCount} 项 · 展开查看全部
                  </span>
                )}
              </>
            )}
          </button>
        </div>
      )}
    </div>
  );
}

const MemoPlanChecklist = React.memo(PlanChecklist);
export default MemoPlanChecklist;

export interface FloatingPlanDockProps {
  plan: PlanState | null | undefined;
  visible: boolean;
  isActive: boolean;
  textStreaming?: boolean;
  liveAction?: PlanLiveAction | null;
  sessionKey?: string;
  /** 轮次/尝试重置键（同会话新轮或重试变化时自动收起浮层并重置进度单调锁） */
  resetKey?: string;
}

/* ── 输入框正上方动态浮出计划条：默认 1 行紧凑胶囊（~38px），点击向上毛玻璃浮层展开完整清单 ── */
export const FloatingPlanDock = React.memo(function FloatingPlanDock({
  plan,
  visible,
  isActive,
  textStreaming = false,
  liveAction,
  sessionKey = "",
  resetKey,
}: FloatingPlanDockProps) {
  const [open, setOpen] = useState(false);
  const [sheetMounted, setSheetMounted] = useState(false);
  const [sheetShown, setSheetShown] = useState(false);
  const [sheetMaxHeight, setSheetMaxHeight] = useState<number | null>(null);

  const rootRef = useRef<HTMLDivElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const sheetRef = useRef<HTMLDivElement | null>(null);
  const progressLockRef = useRef<MonotonicProgressState | null>(null);
  const sheetId = useId();
  const effectiveResetKey = resetKey || sessionKey;

  // 同会话轮次结束时短保留上次计划内容，供 SmoothCollapse 平滑收隐；切会话时立即清空，不闪现旧会话计划
  const retainedRef = useRef<{ key: string; plan: PlanState } | null>(null);
  const hasPlan = Boolean(visible && plan && plan.steps.length > 0);
  if (hasPlan && plan) {
    retainedRef.current = { key: sessionKey, plan };
  } else if (retainedRef.current && retainedRef.current.key !== sessionKey) {
    retainedRef.current = null;
  }
  const renderPlan = hasPlan
    ? plan!
    : retainedRef.current && retainedRef.current.key === sessionKey
      ? retainedRef.current.plan
      : null;

  const sheetOpen = hasPlan && open;

  useEffect(() => {
    if (!hasPlan) setOpen(false);
  }, [hasPlan]);

  useEffect(() => {
    setOpen(false);
    setSheetMounted(false);
    setSheetShown(false);
    progressLockRef.current = null;
  }, [effectiveResetKey]);

  // 动态按锚点上方真实剩余视口空间限高，兼容矮屏、多行输入与手机软键盘弹出，绝不裁切顶部标题
  useLayoutEffect(() => {
    if (!sheetOpen) return;
    const measure = () => {
      const anchor = rootRef.current;
      if (!anchor || typeof window === "undefined") return;
      const rect = anchor.getBoundingClientRect();
      const vh = window.visualViewport?.height || window.innerHeight || 0;
      setSheetMaxHeight(computeDockSheetMaxHeight(rect.top, vh));
    };
    measure();
    window.addEventListener("resize", measure);
    const vv = typeof window !== "undefined" ? window.visualViewport : null;
    vv?.addEventListener("resize", measure);
    vv?.addEventListener("scroll", measure);
    let ro: ResizeObserver | null = null;
    if (typeof ResizeObserver !== "undefined" && rootRef.current?.parentElement) {
      ro = new ResizeObserver(measure);
      ro.observe(rootRef.current.parentElement);
    }
    return () => {
      window.removeEventListener("resize", measure);
      vv?.removeEventListener("resize", measure);
      vv?.removeEventListener("scroll", measure);
      ro?.disconnect();
    };
  }, [sheetOpen]);

  // 浮层挂载与 180ms 对称入退场（尊重 prefers-reduced-motion）
  useEffect(() => {
    const reduced =
      typeof window !== "undefined" &&
      !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (sheetOpen) {
      setSheetMounted(true);
      if (reduced) {
        setSheetShown(true);
        return;
      }
      let raf2 = 0;
      const raf1 = requestAnimationFrame(() => {
        raf2 = requestAnimationFrame(() => setSheetShown(true));
      });
      return () => {
        cancelAnimationFrame(raf1);
        if (raf2) cancelAnimationFrame(raf2);
      };
    }
    setSheetShown(false);
    if (!sheetMounted) return;
    if (reduced) {
      setSheetMounted(false);
      return;
    }
    const timer = window.setTimeout(() => setSheetMounted(false), 190);
    return () => window.clearTimeout(timer);
  }, [sheetOpen, sheetMounted]);

  // P2-4 无障碍：收起时面板立刻 inert，且若焦点停留在面板内则归还触发按钮
  useLayoutEffect(() => {
    const el = sheetRef.current;
    if (!el) return;
    if (!sheetOpen) {
      const active = document.activeElement;
      if (active instanceof HTMLElement && el.contains(active)) {
        const trigger = triggerRef.current;
        if (trigger && trigger.offsetParent !== null && !el.contains(trigger)) {
          trigger.focus({ preventScroll: true });
        } else {
          active.blur();
        }
      }
      el.inert = true;
    } else {
      el.inert = false;
    }
  }, [sheetOpen, sheetMounted]);

  // 点击外部或按 Escape 收起（若上方存在 Modal / Lightbox / ConfirmDialog 则不抢占其 Escape）
  useEffect(() => {
    if (!sheetOpen) return;
    const onPointerDown = (e: PointerEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented || e.isComposing) return;
      if (
        document.querySelector(
          '[role="dialog"][aria-modal="true"], [role="alertdialog"][aria-modal="true"]',
        )
      ) {
        return;
      }
      e.preventDefault();
      e.stopPropagation();
      setOpen(false);
      triggerRef.current?.focus({ preventScroll: true });
    };
    document.addEventListener("pointerdown", onPointerDown);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [sheetOpen]);

  const wrappedLiveAction = useMemo<PlanLiveAction | null>(() => {
    if (!liveAction) return null;
    return {
      ...liveAction,
      onOpenLiveLog: liveAction.onOpenLiveLog
        ? (e) => {
            setOpen(false);
            liveAction.onOpenLiveLog?.(e);
          }
        : undefined,
      onOpenLiveThinking: liveAction.onOpenLiveThinking
        ? () => {
            setOpen(false);
            liveAction.onOpenLiveThinking?.();
          }
        : undefined,
    };
  }, [liveAction]);

  const steps = renderPlan?.steps || [];
  const stats = useMemo(() => summarizePlan(steps), [steps]);
  const activeStep = useMemo(
    () => steps.find((s) => s.status === "in_progress") ?? null,
    [steps],
  );
  const failedStep = useMemo(() => {
    for (let i = steps.length - 1; i >= 0; i--) {
      if (steps[i].status === "failed") return steps[i];
    }
    return null;
  }, [steps]);

  if (!renderPlan || steps.length === 0) return null;

  const allDone = stats.total > 0 && stats.done === stats.total && stats.failed === 0 && stats.inProgress === 0;
  const blockedOnly = stats.failed > 0 && stats.inProgress === 0 && !textStreaming;
  const rawPct = stats.total > 0 ? Math.round((stats.done / stats.total) * 100) : 0;
  const barPct =
    stats.total === 0
      ? 0
      : isActive && !textStreaming && stats.done === 0 && stats.inProgress > 0
        ? 8
        : Math.max(0, Math.min(100, rawPct));
  const barTone = blockedOnly ? "bg-warn" : allDone ? "bg-ok" : "bg-acc";

  const barTitle = textStreaming
    ? `已完成 ${stats.done}/${stats.total} 项计划 · 正在整理回复`
    : activeStep
      ? activeStep.title
      : blockedOnly && failedStep
        ? `受阻：${failedStep.title}`
        : allDone
          ? `已完成 ${stats.done}/${stats.total} 项计划`
          : renderPlan.title || "正在推进执行计划";

  const subProgressPct =
    !textStreaming && liveAction?.progress?.percent != null ? liveAction.progress.percent : null;
  const dockSubTool = !textStreaming ? resolvePlanLiveToolLabel(liveAction) : null;
  const subActionLabel =
    !textStreaming && liveAction?.progress?.stage
      ? liveAction.progress.stage
      : dockSubTool?.dockLabel || "";
  // 细进度条沿计划总进度单调推进（同轮/同 rev/同步骤内启用 max 单调锁，子操作结束或消失绝不从 90% 倒退回 50%）
  const progressScopeKey = `${effectiveResetKey}|rev:${renderPlan.rev ?? ""}|n:${stats.total}|done:${stats.done}|step:${activeStep ? planStepKey(activeStep) : ""}`;
  const lockedProgress = computeMonotonicDockBarPct(progressLockRef.current, {
    scopeKey: progressScopeKey,
    barPct,
    subProgressPct,
    done: stats.done,
    total: stats.total,
    allDone,
  });
  progressLockRef.current = lockedProgress;
  const weightedBarPct = lockedProgress.maxPct;

  const badgeTone = allDone
    ? "bg-oks text-okd"
    : blockedOnly
      ? "bg-warns text-warnd"
      : "bg-accs text-accd";

  return (
    <div ref={rootRef} className="relative min-w-0">
      <span className="sr-only" role="status" aria-live="polite" aria-atomic="true">
        {hasPlan ? `计划 ${stats.done}/${stats.total}：${barTitle}` : ""}
      </span>

      {/* 向上浮出的完整计划 Popover Sheet（脱离文档流，按上方实际可用高度限高且标题区 shrink-0 永不裁切） */}
      {sheetMounted && (
        <div
          ref={sheetRef}
          id={sheetId}
          role="region"
          aria-label="当前执行计划详情"
          aria-hidden={!sheetOpen}
          style={sheetMaxHeight != null ? { maxHeight: `${sheetMaxHeight}px` } : undefined}
          className={`absolute bottom-full left-0 right-0 z-20 mb-1.5 flex origin-bottom flex-col overflow-hidden rounded-2xl border border-line bg-card/95 shadow-pop backdrop-blur-md transition-[opacity,transform] duration-[180ms] ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none ${
            sheetShown
              ? "translate-y-0 scale-100 opacity-100"
              : "pointer-events-none translate-y-1.5 scale-[0.99] opacity-0"
          }`}
        >
          <div className="flex min-w-0 shrink-0 items-center gap-2 border-b border-line/70 px-3 py-2">
            <Icon name="layers" size={13} className="shrink-0 text-acc" />
            <span
              className="min-w-0 flex-1 truncate text-[12.5px] font-semibold text-ink"
              title={renderPlan.title || "执行计划"}
            >
              {renderPlan.title || "执行计划"}
            </span>
            <span
              className={`inline-flex shrink-0 items-center rounded-full px-1.5 py-0.5 font-mono text-[11px] font-medium leading-4 tabular-nums ${badgeTone}`}
            >
              {stats.done}/{stats.total}
            </span>
            <button
              type="button"
              aria-label="收起计划面板"
              title="收起计划面板（Esc）"
              onClick={() => {
                setOpen(false);
                triggerRef.current?.focus({ preventScroll: true });
              }}
              className="flex h-6 w-6 shrink-0 cursor-pointer items-center justify-center rounded-lg text-ink4 transition duration-150 hover:bg-raise hover:text-ink active:scale-[0.94] motion-reduce:transition-none motion-reduce:active:scale-100"
            >
              <Icon name="close" size={12} />
            </button>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-3 py-2.5">
            <MemoPlanChecklist
              plan={renderPlan}
              mode="full"
              noScrollLimit
              isActive={isActive && !textStreaming}
              liveAction={wrappedLiveAction}
            />
          </div>
        </div>
      )}

      {/* 默认 1 行紧凑胶囊：位于底部列自然文档流，轮次结束后平滑收隐 */}
      <SmoothCollapse open={hasPlan} unmountOnClose className="grid-cols-1 min-w-0">
        <div className="pb-2">
          <button
            ref={triggerRef}
            type="button"
            aria-expanded={sheetOpen}
            aria-controls={sheetId}
            onClick={() => {
              if (isSelecting()) return;
              setOpen((v) => !v);
            }}
            className={`flex h-[38px] w-full min-w-0 cursor-pointer items-center gap-2 rounded-2xl border px-3 text-left transition duration-150 active:scale-[0.996] motion-reduce:transition-none motion-reduce:active:scale-100 ${
              sheetOpen
                ? "border-acc/45 bg-card shadow-card ring-1 ring-inset ring-acc/15"
                : blockedOnly
                  ? "border-warn/35 bg-card/95 shadow-card hover:border-warn/55 hover:bg-card"
                  : "border-line/90 bg-card/95 shadow-card hover:border-acc/35 hover:bg-card"
            }`}
          >
            {/* 左侧状态指示 */}
            <span className="flex h-4 w-4 shrink-0 items-center justify-center" aria-hidden="true">
              {allDone ? (
                <Icon name="check" size={13} className="text-ok" />
              ) : blockedOnly ? (
                <Icon name="alert" size={13} className="text-warnd" />
              ) : (
                <Spinner size={12} className="text-acc" />
              )}
            </span>

            {/* 紧凑进度徽章 X/Y */}
            <span
              className={`inline-flex shrink-0 items-center rounded-full px-1.5 py-0.5 font-mono text-[11px] font-medium leading-4 tabular-nums ${badgeTone}`}
              title={`已完成 ${stats.done} / 共 ${stats.total} 项计划`}
            >
              {stats.done}/{stats.total}
            </span>

            {/* 当前进行中步骤标题 */}
            <span
              key={barTitle}
              className={`chat-action-swap min-w-0 flex-1 truncate text-[12.5px] font-medium leading-5 sm:text-[13px] ${
                blockedOnly ? "text-warnd" : "text-ink"
              }`}
              title={barTitle}
            >
              {barTitle}
            </span>

            {/* 中右：极简子动作标签（桌面）+ 细进度条（sm+）+ 核心百分比 + 向上展开箭头 */}
            <span className="flex shrink-0 items-center gap-1.5 sm:gap-2">
              {subActionLabel && (
                <span
                  className="hidden max-w-[140px] truncate text-[11px] text-ink3 md:inline"
                  title={subActionLabel}
                >
                  {subActionLabel}
                </span>
              )}
              <span
                className="hidden h-1 w-14 shrink-0 overflow-hidden rounded-full bg-line/85 sm:block"
                aria-hidden="true"
              >
                <span
                  className={`block h-full rounded-full transition-[width] duration-[180ms] ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none ${barTone} ${
                    isActive && !textStreaming && weightedBarPct < 100 ? "progress-shimmer" : ""
                  }`}
                  style={{ width: `${weightedBarPct}%` }}
                />
              </span>
              <span
                className={`shrink-0 font-mono text-[11px] tabular-nums ${
                  subProgressPct != null ? "font-semibold text-accd" : "text-ink4"
                }`}
                title={subProgressPct != null ? `当前步骤进度 ${subProgressPct}%` : `计划进度 ${rawPct}%`}
              >
                {subProgressPct != null ? `${subProgressPct}%` : `${rawPct}%`}
              </span>
              <Icon
                name="chevron"
                size={12}
                className={`shrink-0 text-ink4 transition-transform duration-[180ms] ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none ${
                  sheetOpen ? "rotate-0" : "rotate-180"
                }`}
              />
            </span>
          </button>
        </div>
      </SmoothCollapse>
    </div>
  );
});
