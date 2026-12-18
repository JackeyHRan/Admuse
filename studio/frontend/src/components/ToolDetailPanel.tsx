import React, { useId, useMemo, useRef, useState } from "react";
import {
  fmtDurShort,
  fmtWaitHuman,
  parseStructuredToolResult,
  PROG_RE,
  readRangeTag,
  type ToolExecStatus,
} from "@/lib/toolReadable";
import { CopyButton, Icon, SmoothCollapse, Tag } from "@/components/ui";

const MAX_RENDER_OUT_LINES = 400;

function parseWaitSec(s: string): number | undefined {
  const m = s.match(/^(\d+) 分 (\d+) 秒$/);
  if (m) return parseInt(m[1], 10) * 60 + parseInt(m[2], 10);
  const m2 = s.match(/^(\d+) 秒$/);
  return m2 ? parseInt(m2[1], 10) : undefined;
}

function countLines(text?: string): number {
  if (!text) return 0;
  let count = 1;
  for (let i = 0; i < text.length; i++) {
    if (text.charCodeAt(i) === 10) count++;
  }
  return count;
}

function splitBashExitCode(raw: string): { body: string; exitCode?: string; timedOut?: string; hint?: string } {
  const trimmed = raw.trimEnd();
  // stdout 为空时后端会 .strip() 掉前导 \n\n，故同时兼容行首与双换行分隔
  const exitM = trimmed.match(/(?:^|\n\n)Command exited with code (-?\d+)$/);
  if (exitM) return { body: trimmed.slice(0, exitM.index).trimEnd(), exitCode: exitM[1] };
  // 超时行：新记录在输出之前（CC 形态），旧记录在末尾或与提示同行
  const toHead = trimmed.match(/^Command timed out after (\d+(?:\.\d+)?[dhms](?: \d+[dhms])*)(?:\n([\s\S]*))?$/);
  if (toHead) return { body: (toHead[2] ?? "").trimEnd(), timedOut: toHead[1] };
  const toM = trimmed.match(/(?:^|\n\n)Command timed out after (\d+) seconds\b([\s\S]*)$/);
  if (toM) {
    return {
      body: trimmed.slice(0, toM.index).trimEnd(),
      timedOut: `${toM[1]} 秒`,
      hint: toM[2].trim() || undefined,
    };
  }
  return { body: raw };
}

/* ── 工具实时输出渲染（仅保留末尾 400 行防长日志卡顿 + 合并连续进度行 + 流光进度条）── */
export function ToolOutLines({ out, wrap = true }: { out: string; wrap?: boolean }) {
  const lastProgRef = useRef<string | null>(null);
  const progAtRef = useRef(Date.now());
  const allLines = out.split("\n");
  const omitted = allLines.length > MAX_RENDER_OUT_LINES ? allLines.length - MAX_RENDER_OUT_LINES : 0;
  const lines = omitted > 0 ? allLines.slice(-MAX_RENDER_OUT_LINES) : allLines;

  let lastProg: string | null = null;
  for (let n = lines.length - 1; n >= 0; n--) {
    if (PROG_RE.test(lines[n])) {
      lastProg = lines[n];
      break;
    }
  }
  if (lastProg !== lastProgRef.current) {
    lastProgRef.current = lastProg;
    progAtRef.current = Date.now();
  }

  const nodes: React.ReactNode[] = [];
  if (omitted > 0) {
    nodes.push(
      <div
        key="omitted-banner"
        className="mb-1.5 flex min-w-0 items-start gap-1.5 rounded-lg bg-raise/80 px-2 py-1 text-[11px] text-ink4 sm:items-center sm:px-2.5"
      >
        <Icon name="clock" size={11} className="mt-0.5 shrink-0 sm:mt-0" />
        <span className="min-w-0 break-words">已省略前 {omitted} 行日志（展示末尾 {MAX_RENDER_OUT_LINES} 行，完整内容可点右上角复制）</span>
      </div>,
    );
  }

  let i = 0;
  let k = 0;
  while (i < lines.length) {
    const ln = lines[i];
    if (PROG_RE.test(ln)) {
      let last = ln;
      while (i + 1 < lines.length && PROG_RE.test(lines[i + 1])) {
        i++;
        last = lines[i];
      }
      const m = last.match(PROG_RE)!;
      const pct = Math.max(0, Math.min(100, parseFloat(m[1])));
      let rest = m[2].trim();
      const wm = rest.match(/（已等 (.+?)）\s*$/);
      if (wm) rest = rest.slice(0, wm.index).trim();
      const baseS = wm ? parseWaitSec(wm[1]) : undefined;
      const waitedS =
        baseS != null ? baseS + Math.max(0, Math.floor((Date.now() - progAtRef.current) / 1000)) : undefined;
      nodes.push(
        <div key={`p${k++}`} className="my-1 flex min-h-6 min-w-0 max-w-full items-center gap-1.5 rounded-lg bg-raise/75 px-2 py-1 sm:gap-2 sm:px-2.5">
          <div className="h-[5px] w-12 shrink-0 overflow-hidden rounded-full bg-ink4/20 sm:w-20">
            <div
              className="progress-shimmer h-full rounded-full bg-acc transition-[width] duration-[180ms] ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none"
              style={{ width: `${pct}%` }}
            />
          </div>
          <span className="w-8 shrink-0 text-right font-mono text-[11px] font-semibold tabular-nums text-accd sm:w-9">
            {pct.toFixed(0)}%
          </span>
          <span className="min-w-0 flex-1 truncate text-[11.5px] text-ink2 sm:text-[12px]" title={rest}>
            {rest || "正在执行后台生产任务"}
          </span>
          {wm && (
            <span className="hidden shrink-0 items-center gap-1 font-mono text-[11px] tabular-nums text-ink4 sm:inline-flex">
              <Icon name="clock" size={11} />
              <span>{waitedS != null ? fmtWaitHuman(waitedS) : wm[1]}</span>
            </span>
          )}
        </div>,
      );
    } else {
      const okLine = /^\[ok\]/i.test(ln);
      const errLine = /^\[(?:fail|error|必须修改)\]/i.test(ln);
      nodes.push(
        <div
          key={`t${k++}`}
          className={`min-h-[19px] min-w-0 ${wrap ? "whitespace-pre-wrap break-all" : "whitespace-pre"} ${
            okLine ? "text-okd" : errLine ? "text-badd" : ""
          }`}
        >
          {ln || " "}
        </div>,
      );
    }
    i++;
  }
  return <>{nodes}</>;
}

/* ── 结构化结果视图（仅解析 submit_job 协议 JSON + 语义状态横幅 + 退出码高亮）── */
export function StructuredResultView({
  name,
  raw,
  wrap,
  onOpenJob,
  onOpenFile,
}: {
  name?: string;
  raw: string;
  wrap: boolean;
  onOpenJob?: (job: string) => void;
  onOpenFile?: (path: string) => void;
}) {
  const [showRaw, setShowRaw] = useState(false);
  const rawId = useId();
  const parsed = useMemo(() => parseStructuredToolResult(raw, name), [raw, name]);

  if (!parsed) {
    const { body, exitCode, timedOut, hint } = splitBashExitCode(raw);
    const hasExitTag = exitCode != null || timedOut != null;
    const isErrExit = (exitCode != null && exitCode !== "0") || timedOut != null;
    return (
      <div className="min-w-0 max-w-full overflow-hidden rounded-xl border border-line/70 bg-card">
        {hasExitTag && (
          <div
            className={`min-w-0 border-b px-2.5 py-1.5 sm:px-3 ${
              isErrExit ? "border-bad/20 bg-bads/55" : "border-line/60 bg-raise/45"
            }`}
          >
            <div className={`flex min-w-0 items-center gap-1.5 text-[11px] font-medium sm:gap-2 ${
              isErrExit ? "text-badd" : "text-ink3"
            }`}>
              <Icon name={timedOut ? "clock" : "alert"} size={12} className="shrink-0" />
              <span className="min-w-0 break-words">{timedOut ? `命令超时（${timedOut}）` : `命令非零退出（退出码 ${exitCode}）`}</span>
            </div>
            {hint && (
              <p className="mt-1 select-text break-words pl-[18px] text-[11px] font-normal leading-4 text-ink2 sm:pl-5">
                {hint}
              </p>
            )}
          </div>
        )}
        <pre
          className={`max-h-[320px] min-w-0 max-w-full select-text overflow-auto px-2.5 py-2 font-mono text-[11.5px] leading-5 text-ink2 sm:max-h-[380px] sm:px-3 sm:py-2.5 sm:text-[12px] ${
            wrap ? "whitespace-pre-wrap break-all" : "whitespace-pre"
          }`}
        >
          {body || "(无标准输出)"}
        </pre>
      </div>
    );
  }

  const bannerCls = {
    ok: "border-ok/25 bg-oks/65 text-okd",
    bad: "border-bad/30 bg-bads/70 text-badd",
    warn: "border-warn/30 bg-warns/70 text-warnd",
    neutral: "border-line bg-raise/70 text-ink2",
  }[parsed.tone];

  const bannerIcon = parsed.tone === "ok" ? "check" : parsed.tone === "bad" ? "alert" : "clock";

  return (
    <div className="min-w-0 max-w-full space-y-2">
      <div className={`flex min-w-0 items-start gap-2 rounded-xl border px-2.5 py-2 text-[12px] leading-5 sm:px-3 ${bannerCls}`}>
        <Icon name={bannerIcon} size={14} className="mt-0.5 shrink-0" />
        <div className="min-w-0 flex-1 select-text">
          <div className="break-words font-semibold" title={`原始状态：${parsed.status}`}>
            {parsed.statusLabel}
          </div>
          {parsed.msg && parsed.msg !== parsed.statusLabel && (
            <div className="mt-0.5 whitespace-pre-wrap break-all opacity-95">{parsed.msg}</div>
          )}
        </div>
      </div>

      {(parsed.job || parsed.master || parsed.collected || parsed.override || parsed.error) && (
        <div className="min-w-0 max-w-full divide-y divide-line/60 overflow-hidden rounded-xl border border-line/70 bg-card text-[12px]">
          {parsed.job && (
            <div className="flex min-w-0 items-center justify-between gap-2 px-2.5 py-1.5 sm:px-3">
              <span className="shrink-0 text-ink4">关联工单</span>
              {onOpenJob ? (
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onOpenJob(parsed.job!);
                  }}
                  title={parsed.job}
                  className="inline-flex min-w-0 max-w-full cursor-pointer items-center gap-1 rounded-md px-1.5 py-0.5 font-mono font-medium text-accd transition duration-150 hover:bg-accs active:scale-[0.97] motion-reduce:transition-none motion-reduce:active:scale-100"
                >
                  <span className="truncate">{parsed.job}</span>
                  <Icon name="forward" size={11} className="shrink-0" />
                </button>
              ) : (
                <span className="min-w-0 select-text truncate font-mono text-ink2">{parsed.job}</span>
              )}
            </div>
          )}
          {parsed.master && (
            <div className="flex min-w-0 items-center justify-between gap-2 px-2.5 py-1.5 sm:px-3">
              <span className="shrink-0 text-ink4">成片文件</span>
              {onOpenFile ? (
                <button
                  type="button"
                  onClick={(e) => {
                    e.stopPropagation();
                    onOpenFile(parsed.master!);
                  }}
                  className="inline-flex min-w-0 max-w-full cursor-pointer items-center gap-1 rounded-md px-1.5 py-0.5 font-mono text-accd transition duration-150 hover:bg-accs active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100"
                  title={parsed.master}
                >
                  <span className="truncate">{parsed.master}</span>
                  <Icon name="panel" size={11} className="shrink-0" />
                </button>
              ) : (
                <span className="select-text min-w-0 truncate font-mono text-ink2" title={parsed.master}>
                  {parsed.master}
                </span>
              )}
            </div>
          )}
          {parsed.collected && (
            <div className="flex min-w-0 items-center justify-between gap-2 px-2.5 py-1.5 sm:px-3">
              <span className="shrink-0 text-ink4">素材收货</span>
              <span className="select-text min-w-0 truncate text-ink2">{parsed.collected}</span>
            </div>
          )}
          {parsed.override && (
            <div className="min-w-0 px-2.5 py-2 text-warnd sm:px-3">
              <div className="mb-0.5 text-[11px] font-medium opacity-85">放行指引</div>
              <div className="select-text whitespace-pre-wrap break-all text-[12px] leading-5">
                {parsed.override}
              </div>
            </div>
          )}
          {parsed.error && (
            <div className="min-w-0 px-2.5 py-2 text-badd sm:px-3">
              <div className="mb-0.5 text-[11px] font-medium text-badd/80">错误摘要</div>
              <div className="select-text whitespace-pre-wrap break-all font-mono text-[11px] leading-5">
                {parsed.error}
              </div>
            </div>
          )}
        </div>
      )}

      {parsed.submitOutput && (
        <div className="min-w-0 max-w-full overflow-hidden rounded-xl border border-line/70 bg-card">
          <div className="flex min-w-0 items-center justify-between gap-2 border-b border-line/60 bg-raise/45 px-2.5 py-1 text-[11px] text-ink3 sm:px-3">
            <span className="min-w-0 truncate font-medium">提交回执（复用 / 重抽明细）</span>
            <span className="shrink-0 font-mono text-[11px] tabular-nums text-ink4">
              {countLines(parsed.submitOutput)} 行
            </span>
          </div>
          <pre
            className={`max-h-44 min-w-0 max-w-full select-text overflow-auto px-2.5 py-2 font-mono text-[11px] leading-5 text-ink2 sm:px-3 ${
              wrap ? "whitespace-pre-wrap break-all" : "whitespace-pre"
            }`}
          >
            {parsed.submitOutput}
          </pre>
        </div>
      )}

      {parsed.logTail && (
        <div className="min-w-0 max-w-full overflow-hidden rounded-xl border border-line/70 bg-card">
          <div className="flex min-w-0 items-center justify-between gap-2 border-b border-line/60 bg-raise/45 px-2.5 py-1 text-[11px] text-ink3 sm:px-3">
            <span className="min-w-0 truncate font-medium">关键日志尾</span>
            <span className="shrink-0 font-mono text-[11px] tabular-nums text-ink4">{countLines(parsed.logTail)} 行</span>
          </div>
          <pre
            className={`max-h-48 min-w-0 max-w-full select-text overflow-auto px-2.5 py-2 font-mono text-[11px] leading-5 text-ink2 sm:px-3 ${
              wrap ? "whitespace-pre-wrap break-all" : "whitespace-pre"
            }`}
          >
            {parsed.logTail}
          </pre>
        </div>
      )}

      <div className="min-w-0 max-w-full">
        <div className="flex min-w-0 items-center justify-between gap-2">
          <button
            type="button"
            aria-expanded={showRaw}
            aria-controls={rawId}
            onClick={(e) => {
              e.stopPropagation();
              setShowRaw((v) => !v);
            }}
            className="inline-flex shrink-0 cursor-pointer items-center gap-1 rounded-md px-1.5 py-0.5 text-[11px] text-ink4 transition duration-150 hover:bg-raise hover:text-ink2 active:scale-[0.97] motion-reduce:transition-none motion-reduce:active:scale-100"
          >
            <Icon name="code" size={11} />
            <span>{showRaw ? "收起原始返回" : "查看原始返回"}</span>
            <Icon
              name="chevron"
              size={11}
              className={`transition-transform duration-[180ms] motion-reduce:transition-none ${
                showRaw ? "rotate-180" : ""
              }`}
            />
          </button>
          {showRaw && <CopyButton text={parsed.raw} label="复制原始返回" />}
        </div>
        <SmoothCollapse id={rawId} open={showRaw} className="grid-cols-1 min-w-0">
          <pre className="mt-1.5 max-h-56 min-w-0 max-w-full select-text overflow-auto whitespace-pre-wrap break-all rounded-xl border border-line/70 bg-card px-2.5 py-2 font-mono text-[11px] leading-5 text-ink4 sm:px-3">
            {parsed.raw}
          </pre>
        </SmoothCollapse>
      </div>
    </div>
  );
}

/* ── 结构化输入参数视图（带文件预览入口、submit_job 键值表、清晰的 diff 与 bash 头）── */
export function StructuredParamsView({
  name,
  args,
  wrap,
  onOpenFile,
}: {
  name?: string;
  args?: any;
  wrap: boolean;
  onOpenFile?: (path: string) => void;
}) {
  if (args == null) return null;
  if (typeof args !== "object") {
    return (
      <pre className="max-h-60 min-w-0 max-w-full select-text overflow-auto whitespace-pre-wrap break-all rounded-xl border border-line/70 bg-card px-2.5 py-2 font-mono text-[11.5px] leading-5 text-ink3 sm:px-3 sm:text-[12px]">
        {String(args)}
      </pre>
    );
  }
  if (Object.keys(args).length === 0) return null;

  const filePath = String(args.path || args.data_file || args.file || "").trim();

  if (name === "report_findings" && Array.isArray(args.findings) && args.findings.length &&
      args.findings.every((item: any) => item && typeof item.file === "string" &&
        typeof item.summary === "string" && typeof item.failure_scenario === "string")) {
    return (
      <ol className="divide-y divide-line/60 rounded-xl border border-line/70 bg-card text-[12px]">
        {args.findings.map((item: { file: string; line?: number; summary: string; failure_scenario: string; severity?: string; category?: string; verdict?: string; outcome?: string }, index: number) => (
          <li key={index} className="select-text space-y-1 break-words px-3 py-2">
            <div className="font-medium">{item.summary}</div>
            <div className="font-mono text-ink3">{item.file}{typeof item.line === "number" ? `:${item.line}` : ""}</div>
            <div>{item.failure_scenario}</div>
            <div className="text-ink3">{[item.severity, item.category, item.verdict, item.outcome]
              .filter((value) => typeof value === "string").join(" · ")}</div>
          </li>
        ))}
      </ol>
    );
  }

  if (name === "bash") {
    const desc = typeof args.description === "string" ? args.description.trim() : "";
    return (
      <div className="min-w-0 max-w-full overflow-hidden rounded-xl border border-line/70 bg-card">
        <div className="flex min-w-0 flex-wrap items-center gap-1.5 border-b border-line/60 bg-raise/45 px-2.5 py-1.5 text-[11px] text-ink3 sm:gap-2 sm:px-3">
          <span className="shrink-0 font-mono font-semibold text-ink2">$ bash</span>
          {desc && (
            <span className="min-w-0 flex-1 truncate text-ink3" title={desc}>
              {desc}
            </span>
          )}
          {args.timeout != null && (
            <span className="ml-auto shrink-0 rounded-md bg-raise px-1.5 py-px font-mono text-[11px] text-ink4">
              timeout {args.timeout}s
            </span>
          )}
        </div>
        <pre
          className={`max-h-64 min-w-0 max-w-full select-text overflow-auto px-2.5 py-2 font-mono text-[11.5px] leading-5 text-ink sm:max-h-72 sm:px-3 sm:py-2.5 sm:text-[12px] ${
            wrap ? "whitespace-pre-wrap break-all" : "whitespace-pre"
          }`}
        >
          {String(args.command ?? "")}
        </pre>
      </div>
    );
  }

  if (name === "write") {
    const content = String(args.content ?? "");
    const lineCount = countLines(content);
    return (
      <div className="min-w-0 max-w-full overflow-hidden rounded-xl border border-line/70 bg-card">
        {filePath && (
          <div className="flex min-w-0 items-center gap-1.5 border-b border-line/60 bg-raise/45 px-2.5 py-1.5 sm:gap-2 sm:px-3">
            <Icon name="doc" size={12} className="shrink-0 text-ink4" />
            <span className="min-w-0 flex-1 select-text truncate font-mono text-[11.5px] text-ink2 sm:text-[12px]" title={filePath}>
              {filePath}
            </span>
            {lineCount > 0 && (
              <span className="shrink-0 font-mono text-[11px] tabular-nums text-ink4">{lineCount} 行</span>
            )}
            {onOpenFile && (
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  onOpenFile(filePath);
                }}
                className="inline-flex h-6 shrink-0 cursor-pointer items-center gap-1 rounded-md bg-accs px-2 text-[11px] font-medium text-accd transition duration-150 hover:bg-acc hover:text-white active:scale-[0.96] motion-reduce:transition-none motion-reduce:active:scale-100"
              >
                <Icon name="panel" size={11} />
                <span>预览</span>
              </button>
            )}
          </div>
        )}
        <pre
          className={`max-h-72 min-w-0 max-w-full select-text overflow-auto px-2.5 py-2 font-mono text-[11.5px] leading-5 text-ink2 sm:max-h-80 sm:px-3 sm:py-2.5 sm:text-[12px] ${
            wrap ? "whitespace-pre-wrap break-all" : "whitespace-pre"
          }`}
        >
          {content}
        </pre>
      </div>
    );
  }

  if (name === "edit") {
    const replacement = typeof args.old_string === "string" && typeof args.new_string === "string"
      ? [{ oldText: args.old_string, newText: args.new_string }] : [];
    const edits: any[] = Array.isArray(args.edits) ? args.edits : replacement;
    return (
      <div className="min-w-0 max-w-full overflow-hidden rounded-xl border border-line/70 bg-card">
        {filePath && (
          <div className="flex min-w-0 items-center gap-1.5 border-b border-line/60 bg-raise/45 px-2.5 py-1.5 sm:gap-2 sm:px-3">
            <Icon name="edit" size={12} className="shrink-0 text-ink4" />
            <span className="min-w-0 flex-1 select-text truncate font-mono text-[11.5px] text-ink2 sm:text-[12px]" title={filePath}>
              {filePath}
            </span>
            {edits.length > 0 && (
              <span className="shrink-0 text-[11px] tabular-nums text-ink4">{edits.length} 处替换</span>
            )}
            {onOpenFile && (
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  onOpenFile(filePath);
                }}
                className="inline-flex h-6 shrink-0 cursor-pointer items-center gap-1 rounded-md bg-accs px-2 text-[11px] font-medium text-accd transition duration-150 hover:bg-acc hover:text-white active:scale-[0.96] motion-reduce:transition-none motion-reduce:active:scale-100"
              >
                <Icon name="panel" size={11} />
                <span>预览</span>
              </button>
            )}
          </div>
        )}
        <div className="min-w-0 space-y-2 p-2 sm:space-y-2.5 sm:p-2.5">
          {edits.length === 0 && (
            <pre className="min-w-0 max-w-full select-text overflow-auto whitespace-pre-wrap break-all font-mono text-[11px] leading-5 text-ink3">
              {JSON.stringify(args, null, 2)}
            </pre>
          )}
          {edits.map((ed, i) => (
            <div key={i} className="min-w-0 space-y-1.5">
              {edits.length > 1 && (
                <div className="px-0.5 font-mono text-[11px] text-ink4">修改块 #{i + 1}</div>
              )}
              {ed.oldText && (
                <div className="min-w-0 max-w-full overflow-hidden rounded-lg border-l-2 border-bad/70 bg-bads/70">
                  <div className="flex min-w-0 items-center justify-between gap-2 px-2.5 pt-1 text-[11px] font-medium text-badd/85">
                    <span>替换前</span>
                    <span className="shrink-0 font-mono text-[11px] opacity-75">{countLines(ed.oldText)} 行</span>
                  </div>
                  <pre
                    className={`max-h-56 min-w-0 max-w-full select-text overflow-auto px-2.5 pb-1.5 pt-0.5 font-mono text-[11px] leading-5 text-ink2 ${
                      wrap ? "whitespace-pre-wrap break-all" : "whitespace-pre"
                    }`}
                  >
                    {ed.oldText}
                  </pre>
                </div>
              )}
              <div className="min-w-0 max-w-full overflow-hidden rounded-lg border-l-2 border-ok/70 bg-oks/70">
                <div className="flex min-w-0 items-center justify-between gap-2 px-2.5 pt-1 text-[11px] font-medium text-okd/85">
                  <span>替换后</span>
                  <span className="shrink-0 font-mono text-[11px] opacity-75">{countLines(ed.newText ?? "")} 行</span>
                </div>
                <pre
                  className={`max-h-56 min-w-0 max-w-full select-text overflow-auto px-2.5 pb-1.5 pt-0.5 font-mono text-[11px] leading-5 text-ink2 ${
                    wrap ? "whitespace-pre-wrap break-all" : "whitespace-pre"
                  }`}
                >
                  {ed.newText ?? ""}
                </pre>
              </div>
            </div>
          ))}
        </div>
      </div>
    );
  }

  if (name === "read") {
    const range = readRangeTag(args);
    return (
      <div className="flex min-w-0 max-w-full flex-wrap items-center gap-1.5 rounded-xl border border-line/70 bg-card px-2.5 py-2 sm:gap-2 sm:px-3">
        <Icon name="doc" size={13} className="shrink-0 text-ink4" />
        <span className="min-w-0 flex-1 select-text truncate font-mono text-[11.5px] text-ink2 sm:text-[12px]" title={filePath}>
          {filePath || "未指定路径"}
        </span>
        {range && <Tag tone="default">{range}</Tag>}
        {filePath && onOpenFile && (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onOpenFile(filePath);
            }}
            className="inline-flex h-6 shrink-0 cursor-pointer items-center gap-1 rounded-md bg-accs px-2 text-[11px] font-medium text-accd transition duration-150 hover:bg-acc hover:text-white active:scale-[0.96] motion-reduce:transition-none motion-reduce:active:scale-100"
          >
            <Icon name="panel" size={11} />
            <span>打开预览</span>
          </button>
        )}
      </div>
    );
  }

  if (name === "submit_job") {
    const modeLabel =
      args.mode === "render"
        ? "仅渲染成片"
        : args.images_only
          ? "仅生成图片素材"
          : args.mode === "generate"
            ? "仅生成素材（不渲染）"
            : "全流程（检查 → 生成 → 渲染）";
    const rows: { k: string; v: React.ReactNode }[] = [
      { k: "执行模式", v: <span className="truncate">{modeLabel}</span> },
    ];
    if (filePath) {
      rows.push({
        k: "画布文件",
        v: onOpenFile ? (
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onOpenFile(filePath);
            }}
            className="inline-flex min-w-0 max-w-full cursor-pointer items-center gap-1 rounded-md px-1.5 py-0.5 font-mono text-accd transition duration-150 hover:bg-accs active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100"
            title={filePath}
          >
            <span className="truncate">{filePath}</span>
            <Icon name="panel" size={11} className="shrink-0" />
          </button>
        ) : (
          <span className="min-w-0 select-text truncate font-mono">{filePath}</span>
        ),
      });
    } else if (args.job) {
      rows.push({ k: "目标工单", v: <span className="min-w-0 select-text truncate font-mono">{String(args.job)}</span> });
    }
    if (args.shots) rows.push({ k: "指定镜头", v: <span className="min-w-0 select-text truncate font-mono">{String(args.shots)}</span> });
    if (args.images) rows.push({ k: "指定图片", v: <span className="min-w-0 select-text truncate font-mono">{String(args.images)}</span> });
    if (args.force) rows.push({ k: "强制重抽", v: <Tag tone="warn">是（覆盖已有生成）</Tag> });
    if (args.gate_override) rows.push({ k: "人工放行", v: <Tag tone="warn">已确认整单重抽</Tag> });
    if (args.skip_text_gate) rows.push({ k: "文案预审", v: <span className="truncate">跳过（纯内容单）</span> });
    return (
      <div className="min-w-0 max-w-full divide-y divide-line/60 overflow-hidden rounded-xl border border-line/70 bg-card text-[12px]">
        {rows.map((r) => (
          <div key={r.k} className="flex min-w-0 items-center justify-between gap-2 px-2.5 py-1.5 sm:gap-3 sm:px-3">
            <span className="shrink-0 text-ink4">{r.k}</span>
            <span className="flex min-w-0 max-w-full items-center justify-end text-right text-ink2">{r.v}</span>
          </div>
        ))}
      </div>
    );
  }

  if (name === "update_plan") {
    const steps: any[] = Array.isArray(args.steps) ? args.steps : [];
    const explanation = typeof args.explanation === "string" ? args.explanation.trim() : "";
    return (
      <div className="min-w-0 max-w-full divide-y divide-line/60 overflow-hidden rounded-xl border border-line/70 bg-card text-[12px]">
        {explanation && (
          <div className="min-w-0 break-words bg-raise/45 px-2.5 py-1.5 text-[11.5px] leading-4 text-ink3 sm:px-3">
            {explanation}
          </div>
        )}
        {steps.map((st, idx) => {
          const title = typeof st === "string" ? st : String(st?.title || "");
          return (
            <div
              key={st?.id || idx}
              className="flex min-w-0 items-start justify-between gap-2 px-2.5 py-1.5 sm:items-center sm:px-3"
            >
              <span
                className="min-w-0 flex-1 select-text break-words text-ink2 sm:truncate"
                title={title}
              >
                {title}
              </span>
              {st && typeof st === "object" && st.status && (
                <Tag
                  tone={
                    st.status === "done"
                      ? "ok"
                      : st.status === "in_progress"
                        ? "info"
                        : st.status === "failed"
                          ? "warn"
                          : "default"
                  }
                >
                  {st.status === "done"
                    ? "已完成"
                    : st.status === "in_progress"
                      ? "进行中"
                      : st.status === "failed"
                        ? "未走通"
                        : st.status === "skipped"
                          ? "已跳过"
                          : "待执行"}
                </Tag>
              )}
            </div>
          );
        })}
      </div>
    );
  }

  return (
    <pre className="max-h-60 min-w-0 max-w-full select-text overflow-auto whitespace-pre-wrap break-all rounded-xl border border-line/70 bg-card px-2.5 py-2 font-mono text-[11.5px] leading-5 text-ink2 sm:px-3 sm:text-[12px]">
      {JSON.stringify(args, null, 2)}
    </pre>
  );
}

const STATUS_META: Record<ToolExecStatus, { label: string; tone: "ok" | "bad" | "warn" | "info" }> = {
  running: { label: "执行中", tone: "info" },
  background: { label: "后台运行中", tone: "info" },
  denied: { label: "策略拦截", tone: "warn" },
  done: { label: "已完成", tone: "ok" },
  failed: { label: "这一步没走通", tone: "warn" },
  stopped: { label: "已停止", tone: "warn" },
  restarted: { label: "重启已接续", tone: "warn" },
  blocked: { label: "需确认或排队", tone: "warn" },
  partial: { label: "部分失败", tone: "warn" },
};

/* ── 单条工具的展开详情面板（双层对比、元信息栏、自动折行开关、一键复制与跳转）── */
export default function ToolDetailPanel({
  name,
  args,
  out,
  status,
  durMs,
  liveSec,
  outputRef,
  onOpenFile,
  onOpenJob,
}: {
  name?: string;
  args?: any;
  out?: string;
  status: ToolExecStatus;
  durMs?: number;
  liveSec?: number;
  outputRef?: React.Ref<HTMLDivElement>;
  onOpenFile?: (path: string) => void;
  onOpenJob?: (job: string) => void;
}) {
  const [wrap, setWrap] = useState(true);
  const hasArgs = args && (typeof args !== "object" || Object.keys(args).length > 0);
  const copyArgs =
    typeof args === "string"
      ? args
      : name === "bash"
        ? String(args?.command || "")
        : JSON.stringify(args, null, 2);
  const outLineCount = countLines(out);

  return (
    <div className="min-w-0 max-w-full space-y-2.5 border-t border-line/70 bg-bg/55 px-2.5 py-2.5 sm:space-y-3 sm:px-3.5 sm:py-3">
      {/* 元信息条：原始工具名沉降于此，便于排查而不污染外层自然语言 */}
      <div className="flex min-w-0 flex-wrap items-center gap-1.5 text-[11px] text-ink4 sm:gap-2">
        <Tag tone={STATUS_META[status].tone}>{STATUS_META[status].label}</Tag>
        {name && (
          <span className="max-w-full select-text truncate rounded-md bg-raise px-1.5 py-0.5 font-mono text-[11px] text-ink3">
            {name}
          </span>
        )}
        {durMs != null ? (
          <span className="inline-flex shrink-0 items-center gap-1 font-mono tabular-nums text-ink4">
            <Icon name="clock" size={11} />
            <span>耗时 {fmtDurShort(durMs)}</span>
          </span>
        ) : liveSec != null ? (
          <span className="inline-flex shrink-0 items-center gap-1 font-mono tabular-nums text-accd">
            <Icon name="clock" size={11} />
            <span>已执行 {fmtWaitHuman(liveSec)}</span>
          </span>
        ) : null}

        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            setWrap((w) => !w);
          }}
          title={wrap ? "当前已自动折行，点击切换为横向滚动（适合宽表格）" : "当前横向滚动，点击切换自动折行"}
          className={`ml-auto inline-flex h-5 shrink-0 cursor-pointer items-center gap-1 rounded-md px-1.5 text-[11px] transition duration-150 active:scale-[0.96] motion-reduce:transition-none motion-reduce:active:scale-100 sm:h-6 ${
            wrap ? "text-ink4 hover:bg-raise hover:text-ink2" : "bg-accs text-accd"
          }`}
        >
          <span>{wrap ? "自动折行" : "横向不折行"}</span>
        </button>
      </div>

      {hasArgs && (
        <div className="min-w-0 space-y-1.5">
          <div className="flex min-w-0 items-center justify-between gap-2 px-0.5">
            <span className="text-[11px] font-medium text-ink3">输入参数</span>
            {copyArgs && <CopyButton text={copyArgs} label="复制参数" />}
          </div>
          <StructuredParamsView name={name} args={args} wrap={wrap} onOpenFile={onOpenFile} />
        </div>
      )}

      <div className="min-w-0 space-y-1.5">
        <div className="flex min-w-0 items-center justify-between gap-2 px-0.5">
          <div className="flex min-w-0 items-center gap-1.5">
            <span className="text-[11px] font-medium text-ink3">
              {status === "running" ? "实时输出" : "执行结果"}
            </span>
            {outLineCount > 1 && (
              <span className="shrink-0 font-mono text-[11px] tabular-nums text-ink4">{outLineCount} 行</span>
            )}
          </div>
          {out && <CopyButton text={out} label="复制输出" />}
        </div>
        {status === "running" ? (
          <div
            ref={outputRef}
            className="max-h-[320px] min-w-0 max-w-full select-text overflow-auto rounded-xl border border-line/70 bg-card px-2.5 py-2 font-mono text-[11.5px] leading-5 text-ink2 sm:max-h-[380px] sm:px-3 sm:py-2.5 sm:text-[12px]"
          >
            {out ? (
              <ToolOutLines out={out} wrap={wrap} />
            ) : (
              <span className="text-ink4">命令已启动，尚无日志输出</span>
            )}
          </div>
        ) : out ? (
          <StructuredResultView
            name={name}
            raw={out}
            wrap={wrap}
            onOpenJob={onOpenJob}
            onOpenFile={onOpenFile}
          />
        ) : (
          <div className="min-w-0 rounded-xl border border-line/70 bg-card px-2.5 py-2 text-[12px] italic text-ink4 sm:px-3">
            本次调用未返回输出内容
          </div>
        )}
      </div>
    </div>
  );
}
