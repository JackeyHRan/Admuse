export type ToolExecStatus = "running" | "background" | "done" | "failed" | "stopped" | "restarted" | "blocked" | "denied" | "partial";

export type ExecPhaseKey = "research" | "plan" | "author" | "verify" | "produce" | "other";

export type PlanStepStatus = "pending" | "in_progress" | "done" | "failed" | "skipped";

export interface PlanStep {
  id?: string;
  title: string;
  status: PlanStepStatus;
  note?: string;
  dur_ms?: number;
  added?: boolean;
}

export interface PlanState {
  title?: string;
  rev?: number;
  explanation?: string;
  steps: PlanStep[];
  updatedAt?: number;
  source?: string;
}

export interface PlanSummaryStats {
  total: number;
  done: number;
  inProgress: number;
  failed: number;
  skipped: number;
  pending: number;
}

export interface ToolReadableInfo {
  icon: string;
  action: string;
  target?: string;
  title: string;
  rawName: string;
  phase: ExecPhaseKey;
  phaseLabel: string;
  tags: string[];
}

export interface ToolEventEvaluation {
  info: ToolReadableInfo;
  failed: boolean;
  status: ToolExecStatus;
}

export interface SubmitProgressInfo {
  stage: string;
  percent?: number;
  detail?: string;
  waitedText?: string;
}

export interface StructuredToolResult {
  status: string;
  tone: "ok" | "bad" | "warn" | "neutral";
  statusLabel: string;
  msg: string;
  job?: string;
  master?: string;
  collected?: string;
  override?: string;
  submitOutput?: string;
  error?: string;
  logTail?: string;
  raw: string;
}

export interface PhaseSummary {
  key: ExecPhaseKey;
  label: string;
  shortLabel: string;
  icon: string;
  count: number;
  failed: number;
  status: "done" | "active" | "failed" | "partial";
}

export interface TurnOutcome {
  stopReason?: string;
  hasError?: boolean;
  hasRefusal?: boolean;
  hasFinalAnswer?: boolean;
  priorAttemptToolCount?: number;
}

export interface SettledProcessSummary {
  headline: string;
  outcome: "ok" | "warn" | "bad";
  normalSettled: boolean;
  totalDurMs: number;
  completedCount: number;
  failures: number;
  stoppedCount: number;
  restartedCount: number;
  blockedCount: number;
  slowCount: number;
  phases: PhaseSummary[];
}

export interface ShellTaskInfo {
  id: string;
  sid: string;
  title: string;
  kind: "shell" | "agent";
  status: "queued" | "running" | "done" | "failed" | "stopped";
  output: string;
  exit_code?: number | null;
  started_at?: number | null;
  duration_ms?: number | null;
  timed_out?: boolean;
  reason: string;
  parent_task_id?: string | null;
  profile?: string | null;
  background?: boolean;
  /* 子 Agent 领到的任务说明（活动记录只留尾部，首条不保证还在） */
  prompt?: string;
  handoff?: "explicit" | "timeout" | "legacy" | null;
  command_input?: { command?: string | null; timeout_ms?: number | null } | null;
  output_truncated?: boolean;
  /* 子 Agent 的活动记录与主对话的工具事件同形；早期记录只有 text / task_id。 */
  activity?: { ts: number; type: "phase" | "tool" | "user" | "assistant" | "error";
    name?: string; status?: "running" | "done" | "failed"; text?: string; result?: string;
    call_id?: string; task_id?: string; shell_task_id?: string; args?: any; failed?: boolean;
    batch_id?: string; dur_ms?: number; effective_timeout_ms?: number; tool_timed_out?: boolean;
    image?: string; image_v?: string; video?: string; video_v?: string }[];
}

export interface ToolLikeEvent {
  ts?: number;
  type: string;
  name?: string;
  args?: any;
  status?: string;
  result?: string;
  failed?: boolean;
  settled?: boolean;
  dur_ms?: number;
  text?: string;
  thinking?: string;
  think_channel?: string;
  reasoning_encrypted?: boolean;
  image?: string;
  image_v?: string;
  video?: string;
  video_v?: string;
  plan_snapshot?: PlanState;
  plan_rev?: number;
  plan_step_id?: string | null;
  rev?: number;
  title?: string;
  explanation?: string;
  updated_at?: number;
  source?: string;
  steps?: PlanStep[];
  plan?: PlanState;
  kind?: string;
  final?: boolean;
  stop_reason?: string;
  refusal?: boolean;
  local?: boolean;
  call_id?: string;
  shell_task_id?: string;
  shell_task?: ShellTaskInfo;
  handoff?: string;
  policy_block?: string;
  tool_stopped?: boolean;
  tool_timed_out?: boolean;
}

export const SLOW_TOOL_MS = 30_000;
export const PROG_RE = /^\[进度\]\s*(\d+(?:\.\d+)?)%\s*(.*)$/;
const BASH_TAIL_FAIL =
  /(^|\n)(Command exited with code -?[1-9]\d*$|Command timed out after (\d+h )?(\d+m )?\d+s\b)/;
const USER_STOP_SUFFIX = "[用户停止：正在执行的命令已被终止，未跑完]";

const PHASE_LABELS: Record<ExecPhaseKey, string> = {
  research: "查看与查找",
  plan: "规划方案",
  author: "编辑修改",
  verify: "检查验证",
  produce: "生成渲染",
  other: "其他操作",
};

const PHASE_SHORT_LABELS: Record<ExecPhaseKey, string> = {
  research: "查看",
  plan: "规划",
  author: "修改",
  verify: "检查",
  produce: "生成",
  other: "其他",
};

const PHASE_ICONS: Record<ExecPhaseKey, string> = {
  research: "search",
  plan: "doc",
  author: "edit",
  verify: "check",
  produce: "clapperboard",
  other: "zap",
};

const PHASE_ORDER: readonly ExecPhaseKey[] = [
  "research",
  "plan",
  "author",
  "verify",
  "produce",
  "other",
];

export function isPlanToolName(name?: string | null): boolean {
  return name === "update_plan" || name === "task_create" || name === "task_update";
}

export function isCcTaskToolName(name?: string | null): boolean {
  return name === "task_create" || name === "task_update" || name === "task_get" || name === "task_list";
}

export function planStepKey(step: Pick<PlanStep, "id" | "title">): string {
  return step.id || step.title;
}

const SUBMIT_STATUS_META: Record<
  string,
  { tone: StructuredToolResult["tone"]; label: string }
> = {
  done: { tone: "ok", label: "已完成" },
  stopped: { tone: "warn", label: "已停止" },
  waiting_stopped: { tone: "warn", label: "已停止等待" },
  wait_timeout: { tone: "warn", label: "等待超时" },
  gate_blocked: { tone: "warn", label: "需确认范围" },
  submit_blocked: { tone: "warn", label: "需确认参数" },
  production_busy: { tone: "warn", label: "原任务执行中" },
  check_failed: { tone: "bad", label: "画布检查未通过" },
  submit_failed: { tone: "bad", label: "提交生成失败" },
  render_failed: { tone: "bad", label: "渲染失败" },
  failed: { tone: "bad", label: "生成失败" },
  production_interrupted: { tone: "bad", label: "生产任务已中断" },
  not_generated: { tone: "bad", label: "素材尚未生成" },
};

const SUBMIT_STOPPED_STATUSES = new Set(["stopped", "waiting_stopped", "wait_timeout"]);
const SUBMIT_BLOCKED_STATUSES = new Set(["gate_blocked", "submit_blocked", "production_busy"]);

const IMAGE_EXT_RE = /\.(png|jpe?g|webp|gif|bmp|svg|avif)$/i;
const VIDEO_EXT_RE = /\.(mp4|mov|webm|mkv|avi|m4v)$/i;
const AUDIO_EXT_RE = /\.(mp3|wav|m4a|aac|flac|ogg)$/i;
export const DESIGN_FILE_RE = /production\/jobs\/(?:[^/]+\/)?([^/]+)\/(?:DESIGN\.md|工单\.md)$/i;
const JOB_CANVAS_RE = /production\/jobs\/(?:[^/]+\/)?([^/]+)\/[^/]+\.py$/i;
const JOB_ID_RE = /(?:^|[^A-Za-z0-9])(J\d+(?:[-.]\d+)?|vk-\d{6}-\d{4}-[0-9a-f]{4}(?:-v\d+)?)(?=$|[^A-Za-z0-9])/i;

const EVENT_CACHE = new WeakMap<ToolLikeEvent, ToolEventEvaluation>();

export function baseNameOf(p: string): string {
  const s = String(p || "").replace(/\/+$/, "");
  return s.split("/").pop() || s;
}

export function fmtDurShort(ms?: number | null): string {
  if (ms == null || !Number.isFinite(ms)) return "";
  if (ms < 1000) return `${Math.max(0, Math.round(ms))}ms`;
  if (ms < 9_950) return `${(ms / 1000).toFixed(1)}s`;
  const totalSec = Math.round(ms / 1000);
  if (totalSec < 60) return `${totalSec}s`;
  const m = Math.floor(totalSec / 60);
  const rem = totalSec % 60;
  return rem > 0 ? `${m}分${String(rem).padStart(2, "0")}秒` : `${m}分`;
}

export function fmtWaitCompact(sec: number): string {
  const s = Math.max(0, Math.floor(sec));
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${m}:${String(rem).padStart(2, "0")}`;
}

export function fmtWaitHuman(sec: number): string {
  const s = Math.max(0, Math.floor(sec));
  if (s < 60) return `${s} 秒`;
  const m = Math.floor(s / 60);
  const rem = s % 60;
  return `${m} 分 ${String(rem).padStart(2, "0")} 秒`;
}

interface ShellWordToken {
  raw: string;
  value: string;
  quoted: boolean;
}

interface ShellRedirToken {
  op: string;
  fd?: number;
  target?: string;
}

interface ShellSimpleCmd {
  words: ShellWordToken[];
  redirs: ShellRedirToken[];
}

interface ShellStatement {
  pipeline: ShellSimpleCmd[];
}

interface BashCommandMatch {
  action: string;
  target?: string;
  phase: ExecPhaseKey;
  icon: string;
  matched: boolean;
  generic?: boolean;
  specificity?: number;
}

const SHELL_ASSIGN_PREFIX_RE = /^[A-Za-z_][A-Za-z0-9_]*=/;
const TIMEOUT_DURATION_RE = /^\d+(?:\.\d+)?[smhd]?$/i;
const TIMEOUT_OPT_WITH_ARG = new Set(["-k", "--kill-after", "-s", "--signal"]);
const TIMEOUT_OPT_NO_ARG = new Set(["-v", "--verbose", "--preserve-status", "--foreground"]);
const ENV_OPT_WITH_ARG = new Set(["-u", "--unset", "-C", "--chdir", "-S", "--split-string"]);
const ENV_OPT_NO_ARG = new Set(["-", "-i", "--ignore-environment", "-0", "--null", "-v", "--debug"]);
const SHELL_FLOW_PREFIXES = new Set(["do", "then", "else", "elif", "if", "while", "until", "!", "{", "}"]);
const SHELL_DECL_BUILTINS = new Set(["export", "local", "readonly", "declare", "typeset"]);
const SHELL_END_KEYWORDS = new Set(["done", "fi", "esac", "}", "true", "false", ":"]);
const RESEARCH_CMDS = new Set([
  "rg", "grep", "egrep", "fgrep", "find", "fd", "ls", "tree", "cat", "head", "tail",
  "wc", "stat", "file", "sed", "awk", "readlink", "which", "env", "printenv", "echo",
  "printf", "pwd", "du", "df", "date", "uname", "id", "whoami", "sort", "uniq", "cut",
  "tr", "jq", "realpath", "dirname", "basename",
]);
const GIT_READ_SUBCMDS = new Set([
  "status", "diff", "log", "show", "branch", "check-ignore", "rev-parse", "ls-files", "describe", "tag",
]);
const FILE_OP_CMDS = new Set(["mkdir", "cp", "mv", "rm", "touch", "ln", "chmod"]);
const PHASE_PRIORITY: Record<ExecPhaseKey, number> = {
  produce: 5,
  verify: 4,
  author: 3,
  plan: 3,
  research: 2,
  other: 1,
};

function consumeDollarParen(s: string, start: number): number {
  let i = start + 2;
  const n = s.length;
  let depth = 1;
  while (i < n && depth > 0) {
    const ch = s[i];
    if (ch === "\\" && i + 1 < n) {
      i += 2;
      continue;
    }
    if (ch === "'") {
      i += 1;
      while (i < n && s[i] !== "'") i += 1;
      if (i < n) i += 1;
      continue;
    }
    if (ch === '"') {
      i += 1;
      while (i < n && s[i] !== '"') {
        if (s[i] === "\\" && i + 1 < n) i += 2;
        else i += 1;
      }
      if (i < n) i += 1;
      continue;
    }
    if (ch === "`") {
      i += 1;
      while (i < n && s[i] !== "`") {
        if (s[i] === "\\" && i + 1 < n) i += 2;
        else i += 1;
      }
      if (i < n) i += 1;
      continue;
    }
    if (ch === "(") depth += 1;
    else if (ch === ")") depth -= 1;
    i += 1;
  }
  return i;
}

function readShellWord(s: string, start: number): { token: ShellWordToken; next: number } {
  let i = start;
  const n = s.length;
  let value = "";
  let quoted = false;

  while (i < n) {
    const ch = s[i];
    if (ch === "\\") {
      if (i + 1 < n && s[i + 1] === "\n") {
        i += 2;
        continue;
      }
      if (i + 2 < n && s[i + 1] === "\r" && s[i + 2] === "\n") {
        i += 3;
        continue;
      }
      if (i + 1 < n) {
        quoted = true;
        value += s[i + 1];
        i += 2;
        continue;
      }
      value += ch;
      i += 1;
      continue;
    }
    if (ch === "'") {
      quoted = true;
      i += 1;
      const segStart = i;
      while (i < n && s[i] !== "'") i += 1;
      value += s.slice(segStart, i);
      if (i < n) i += 1;
      continue;
    }
    if (ch === '"') {
      quoted = true;
      i += 1;
      while (i < n && s[i] !== '"') {
        const c = s[i];
        if (c === "\\" && i + 1 < n) {
          const nxt = s[i + 1];
          if (nxt === "\n") {
            i += 2;
            continue;
          }
          if (nxt === '"' || nxt === "\\" || nxt === "$" || nxt === "`") {
            value += nxt;
            i += 2;
            continue;
          }
          value += c + nxt;
          i += 2;
          continue;
        }
        if (c === "$" && s[i + 1] === "(") {
          const end = consumeDollarParen(s, i);
          value += s.slice(i, end);
          i = end;
          continue;
        }
        if (c === "`") {
          const btStart = i;
          i += 1;
          while (i < n && s[i] !== "`") {
            if (s[i] === "\\" && i + 1 < n) i += 2;
            else i += 1;
          }
          if (i < n) i += 1;
          value += s.slice(btStart, i);
          continue;
        }
        value += c;
        i += 1;
      }
      if (i < n) i += 1;
      continue;
    }
    if (ch === "$" && s[i + 1] === "(") {
      const end = consumeDollarParen(s, i);
      value += s.slice(i, end);
      i = end;
      continue;
    }
    if (ch === "`") {
      const btStart = i;
      i += 1;
      while (i < n && s[i] !== "`") {
        if (s[i] === "\\" && i + 1 < n) i += 2;
        else i += 1;
      }
      if (i < n) i += 1;
      value += s.slice(btStart, i);
      continue;
    }
    if (
      ch === " " ||
      ch === "\t" ||
      ch === "\n" ||
      ch === "\r" ||
      ch === ";" ||
      ch === "&" ||
      ch === "|" ||
      ch === "<" ||
      ch === ">" ||
      ch === "(" ||
      ch === ")"
    ) {
      break;
    }
    value += ch;
    i += 1;
  }

  return {
    token: { raw: s.slice(start, i), value, quoted },
    next: i,
  };
}

function consumeHeredocs(
  s: string,
  start: number,
  pending: { delim: string; stripTabs: boolean }[],
): number {
  let i = start;
  const n = s.length;
  for (const h of pending) {
    while (i < n) {
      const lineStart = i;
      let nl = s.indexOf("\n", i);
      if (nl < 0) nl = n;
      let line = s.slice(lineStart, nl);
      if (line.endsWith("\r")) line = line.slice(0, -1);
      if (h.stripTabs) {
        let t = 0;
        while (t < line.length && line[t] === "\t") t += 1;
        if (t > 0) line = line.slice(t);
      }
      i = nl < n ? nl + 1 : n;
      if (line === h.delim) break;
    }
  }
  return i;
}

/* ── 纯线性 O(n) Shell 词元与语句扫描器：严格区分引号/转义/$(...)/heredoc，仅在未引号分隔符拆分 ── */
function parseShellStatements(command: string): ShellStatement[] {
  const s = String(command ?? "");
  const n = s.length;
  const statements: ShellStatement[] = [];
  let curPipeline: ShellSimpleCmd[] = [];
  let curCmd: ShellSimpleCmd = { words: [], redirs: [] };
  let pendingHeredocs: { delim: string; stripTabs: boolean }[] = [];

  const flushCmd = () => {
    if (curCmd.words.length > 0 || curCmd.redirs.length > 0) {
      curPipeline.push(curCmd);
      curCmd = { words: [], redirs: [] };
    }
  };
  const flushStmt = () => {
    flushCmd();
    if (curPipeline.length > 0) {
      statements.push({ pipeline: curPipeline });
      curPipeline = [];
    }
  };

  let i = 0;
  while (i < n) {
    const ch = s[i];
    if (ch === " " || ch === "\t" || ch === "\r") {
      i += 1;
      continue;
    }
    if (ch === "\\" && (s[i + 1] === "\n" || (s[i + 1] === "\r" && s[i + 2] === "\n"))) {
      i += s[i + 1] === "\r" ? 3 : 2;
      continue;
    }
    if (ch === "#") {
      while (i < n && s[i] !== "\n") i += 1;
      continue;
    }
    if (ch === "\n") {
      i += 1;
      flushStmt();
      if (pendingHeredocs.length > 0) {
        const pending = pendingHeredocs;
        pendingHeredocs = [];
        i = consumeHeredocs(s, i, pending);
      }
      continue;
    }
    if (ch === ";") {
      i += s[i + 1] === ";" ? 2 : 1;
      flushStmt();
      continue;
    }
    if (ch === "&") {
      if (s[i + 1] === "&") {
        i += 2;
        flushStmt();
        continue;
      }
      if (s[i + 1] === ">") {
        const op = s[i + 2] === ">" ? "&>>" : "&>";
        i += op.length;
        while (i < n && (s[i] === " " || s[i] === "\t")) i += 1;
        let target: string | undefined;
        if (i < n && !";&|<>\n\r()".includes(s[i])) {
          const w = readShellWord(s, i);
          target = w.token.value;
          i = w.next;
        }
        curCmd.redirs.push({ op, target });
        continue;
      }
      i += 1;
      flushStmt();
      continue;
    }
    if (ch === "|") {
      if (s[i + 1] === "|") {
        i += 2;
        flushStmt();
        continue;
      }
      i += s[i + 1] === "&" ? 2 : 1;
      flushCmd();
      continue;
    }
    if (ch === "(" || ch === ")") {
      i += 1;
      flushStmt();
      continue;
    }

    // 检查可选 fd 前缀的重定向（如 2>/dev/null、2>&1、1>>log、<<'EOF'）
    let fd: number | undefined;
    let opStart = i;
    if (ch >= "0" && ch <= "9") {
      let d = i;
      while (d < n && s[d] >= "0" && s[d] <= "9") d += 1;
      if (d < n && (s[d] === ">" || s[d] === "<")) {
        fd = Number(s.slice(i, d));
        opStart = d;
      }
    }
    if (s[opStart] === ">" || s[opStart] === "<") {
      let op = s[opStart];
      if (op === "<") {
        if (s[opStart + 1] === "<") {
          op = s[opStart + 2] === "-" ? "<<-" : s[opStart + 2] === "<" ? "<<<" : "<<";
        } else if (s[opStart + 1] === "&" || s[opStart + 1] === ">") {
          op = s.slice(opStart, opStart + 2);
        }
      } else {
        if (s[opStart + 1] === ">" || s[opStart + 1] === "&" || s[opStart + 1] === "|") {
          op = s.slice(opStart, opStart + 2);
        }
      }
      i = opStart + op.length;
      while (i < n && (s[i] === " " || s[i] === "\t")) i += 1;
      let target: string | undefined;
      if (i < n && !";&|<>\n\r()".includes(s[i])) {
        const w = readShellWord(s, i);
        target = w.token.value;
        i = w.next;
      }
      curCmd.redirs.push({ op, fd, target });
      if ((op === "<<" || op === "<<-") && target) {
        pendingHeredocs.push({ delim: target, stripTabs: op === "<<-" });
      }
      continue;
    }

    const prevI = i;
    const { token, next } = readShellWord(s, i);
    i = next > prevI ? next : prevI + 1;
    if (token.raw.length > 0) curCmd.words.push(token);
  }

  flushStmt();
  return statements;
}

function unwrapSimpleCommand(words: ShellWordToken[]): {
  words: ShellWordToken[];
  kind: "command" | "boilerplate" | "for_header" | "echo_only";
} {
  let idx = 0;
  const len = words.length;

  // 线性剥离前导流程关键字、行内变量赋值与包装器（env / timeout / time / nohup / nice / command / exec）
  while (idx < len) {
    const tok = words[idx];
    if (!tok.quoted && SHELL_FLOW_PREFIXES.has(tok.value)) {
      idx += 1;
      continue;
    }
    if (SHELL_ASSIGN_PREFIX_RE.test(tok.raw)) {
      idx += 1;
      continue;
    }
    const base = baseNameOf(tok.value).toLowerCase();
    if (!tok.quoted && SHELL_DECL_BUILTINS.has(base)) {
      return { words: [], kind: "boilerplate" };
    }
    if (base === "env") {
      let j = idx + 1;
      while (j < len) {
        const w = words[j];
        const v = w.value;
        if (v === "--") {
          j += 1;
          break;
        }
        if (ENV_OPT_WITH_ARG.has(v)) {
          j += 2;
          continue;
        }
        if (/^(?:--unset=|--chdir=|--split-string=|-u.+|-C.+|-S.+)$/.test(v)) {
          j += 1;
          continue;
        }
        if (ENV_OPT_NO_ARG.has(v)) {
          j += 1;
          continue;
        }
        if (SHELL_ASSIGN_PREFIX_RE.test(w.raw)) {
          j += 1;
          continue;
        }
        break;
      }
      if (j < len) {
        idx = j;
        continue;
      }
      break;
    }
    if (base === "timeout") {
      let j = idx + 1;
      while (j < len) {
        const v = words[j].value;
        if (v === "--") {
          j += 1;
          break;
        }
        if (TIMEOUT_OPT_WITH_ARG.has(v)) {
          j += 2;
          continue;
        }
        if (/^(?:--kill-after=|--signal=|-k.+|-s.+)$/.test(v)) {
          j += 1;
          continue;
        }
        if (TIMEOUT_OPT_NO_ARG.has(v)) {
          j += 1;
          continue;
        }
        break;
      }
      if (j < len && TIMEOUT_DURATION_RE.test(words[j].value)) {
        j += 1;
        if (j < len) {
          idx = j;
          continue;
        }
      }
      break;
    }
    if (base === "time") {
      let j = idx + 1;
      while (j < len && (words[j].value === "-p" || words[j].value === "--")) j += 1;
      if (j < len) {
        idx = j;
        continue;
      }
      break;
    }
    if (base === "nohup") {
      if (idx + 1 < len) {
        idx += 1;
        continue;
      }
      break;
    }
    if (base === "nice") {
      let j = idx + 1;
      if (j < len && words[j].value === "-n" && j + 1 < len) j += 2;
      else if (j < len && /^-\d+$/.test(words[j].value)) j += 1;
      if (j < len) {
        idx = j;
        continue;
      }
      break;
    }
    if (base === "command") {
      let j = idx + 1;
      let queryOnly = false;
      while (j < len && words[j].value.startsWith("-")) {
        const v = words[j].value;
        if (v === "--") {
          j += 1;
          break;
        }
        if (v === "-v" || v === "-V") {
          queryOnly = true;
          break;
        }
        if (v === "-p") {
          j += 1;
          continue;
        }
        break;
      }
      if (!queryOnly && j < len) {
        idx = j;
        continue;
      }
      break;
    }
    if (base === "exec") {
      if (idx + 1 < len && !words[idx + 1].value.startsWith("-")) {
        idx += 1;
        continue;
      }
      break;
    }
    break;
  }

  const rest = words.slice(idx);
  if (rest.length === 0) return { words: [], kind: "boilerplate" };

  const head = rest[0];
  const headLower = baseNameOf(head.value).toLowerCase();
  if (!head.quoted && SHELL_END_KEYWORDS.has(headLower)) {
    return { words: [], kind: "boilerplate" };
  }
  if (!head.quoted && headLower === "for") {
    return { words: rest, kind: "for_header" };
  }
  if (headLower === "cd") {
    return { words: rest, kind: "boilerplate" };
  }
  if (headLower === "set") {
    const allFlags =
      rest.length > 1 &&
      rest.slice(1).every((w) => /^[-+][a-zA-Z0-9]+$/.test(w.value) || w.value === "pipefail" || w.value === "errexit" || w.value === "nounset");
    if (allFlags || rest.length === 1) return { words: rest, kind: "boilerplate" };
  }
  if (headLower === "echo" || headLower === "printf") {
    return { words: rest, kind: "echo_only" };
  }
  return { words: rest, kind: "command" };
}

function extractVkKeywordFromTokens(argTokens: ShellWordToken[]): string | undefined {
  const words: string[] = [];
  for (const t of argTokens) {
    const v = t.value.trim();
    if (!v || v.startsWith("-")) continue;
    words.push(v);
    if (words.length >= 2) break;
  }
  const kw = words.join(" ").trim();
  if (!kw || kw.length > 26 || kw.includes("/")) return undefined;
  return kw;
}

function hasStdoutFileRedir(redirs: ShellRedirToken[]): boolean {
  return redirs.some((r) => {
    if (r.op !== ">" && r.op !== ">>" && r.op !== ">|" && r.op !== "&>" && r.op !== "&>>") return false;
    if (r.fd != null && r.fd !== 1) return false;
    const t = (r.target || "").trim();
    if (!t || t === "/dev/null" || t.startsWith("&")) return false;
    return true;
  });
}

function classifySimpleCommand(words: ShellWordToken[], redirs: ShellRedirToken[]): BashCommandMatch {
  const w0 = words[0].value;
  const cmdBase = baseNameOf(w0).toLowerCase();
  const args = words.slice(1);

  // 1. videokit (vk / scripts/vk) 生态命令确定性翻译（仅匹配真实命令位）
  if (cmdBase === "vk") {
    const sub = (args[0]?.value || "").toLowerCase();
    const sub2 = (args[1]?.value || "").toLowerCase();
    if (
      sub === "--help" ||
      sub === "-h" ||
      sub2 === "--help" ||
      sub2 === "-h" ||
      (args.length <= 3 && args.some((a) => a.value === "--help" || a.value === "-h"))
    ) {
      return { action: "查看工具用法", phase: "research", icon: "book", matched: true, specificity: 3 };
    }
    if (sub === "lookup") {
      if (sub2 === "sample") {
        return { action: "检索样本库", target: extractVkKeywordFromTokens(args.slice(2)), phase: "research", icon: "film", matched: true, specificity: 4 };
      }
      if (sub2 === "persona") {
        return { action: "检索人设库", target: extractVkKeywordFromTokens(args.slice(2)), phase: "research", icon: "user", matched: true, specificity: 4 };
      }
      if (sub2 === "prod") {
        return { action: "查询商品信息", target: extractVkKeywordFromTokens(args.slice(2)), phase: "research", icon: "package", matched: true, specificity: 4 };
      }
      if (sub2 === "bgm") {
        return { action: "检索背景音乐", target: extractVkKeywordFromTokens(args.slice(2)), phase: "research", icon: "music", matched: true, specificity: 4 };
      }
      if (sub2 === "sfx") {
        return { action: "检索音效素材", target: extractVkKeywordFromTokens(args.slice(2)), phase: "research", icon: "speaker", matched: true, specificity: 4 };
      }
      if (sub2 === "fx") {
        return { action: "查询花字特效", target: extractVkKeywordFromTokens(args.slice(2)), phase: "research", icon: "sparkles", matched: true, specificity: 4 };
      }
      if (sub2 === "hot") {
        return { action: "查询热点趋势", phase: "research", icon: "flame", matched: true, specificity: 4 };
      }
      if (sub2 === "job" || sub2 === "session") {
        return { action: "查询历史记录", target: extractVkKeywordFromTokens(args.slice(2)), phase: "research", icon: "search", matched: true, specificity: 4 };
      }
      return { action: "检索资产库", phase: "research", icon: "search", matched: true, specificity: 3 };
    }
    if (sub === "explain") {
      if (sub2 === "fx") {
        return { action: "查询花字特效", target: extractVkKeywordFromTokens(args.slice(2)), phase: "research", icon: "sparkles", matched: true, specificity: 4 };
      }
      return { action: "查阅工具文档", target: extractVkKeywordFromTokens(args.slice(1)), phase: "research", icon: "book", matched: true, specificity: 3 };
    }
    if (sub === "doc") {
      return { action: "查阅工具文档", target: extractVkKeywordFromTokens(args.slice(1)), phase: "research", icon: "book", matched: true, specificity: 3 };
    }
    if (sub === "fetch") {
      return { action: "拉取媒体素材", phase: "research", icon: "download", matched: true, specificity: 4 };
    }
    if (sub === "novels") {
      return { action: "检索灵感文库", target: extractVkKeywordFromTokens(args.slice(1)), phase: "research", icon: "book", matched: true, specificity: 4 };
    }
    if (sub === "persona" && sub2 === "create") {
      return { action: "创建角色人设", phase: "author", icon: "user", matched: true, specificity: 4 };
    }
    if (sub === "check") {
      return { action: "检查画布规范", phase: "verify", icon: "check", matched: true, specificity: 4 };
    }
    if (sub === "takes") {
      return { action: "查看分镜版本", phase: "produce", icon: "layers", matched: true, specificity: 4 };
    }
    if (sub === "pick") {
      return { action: "选定分镜版本", phase: "produce", icon: "check", matched: true, specificity: 4 };
    }
    if (sub === "render") {
      return { action: "渲染视频预览", phase: "produce", icon: "clapperboard", matched: true, specificity: 5 };
    }
    if (sub === "asr") {
      return { action: "识别语音字幕", phase: "research", icon: "mic", matched: true, specificity: 4 };
    }
    if (sub === "bgmgen") {
      return { action: "生成配乐素材", phase: "produce", icon: "music", matched: true, specificity: 4 };
    }
    if (sub === "jobs") {
      return { action: "查看任务进度", phase: "produce", icon: "clock", matched: true, specificity: 3 };
    }
    if (sub === "auth") {
      return { action: "核验服务连接", phase: "verify", icon: "check", matched: true, specificity: 4 };
    }
    return { action: "执行视频工具", phase: "author", icon: "wand", matched: true, generic: true, specificity: 2 };
  }

  if (cmdBase === "ffprobe" || cmdBase === "mediainfo") {
    return { action: "分析音视频信息", phase: "research", icon: "video", matched: true, specificity: 3 };
  }
  if (cmdBase === "ffmpeg") {
    return { action: "处理音视频素材", phase: "author", icon: "film", matched: true, specificity: 4 };
  }
  if (
    cmdBase === "pytest" ||
    cmdBase === "vitest" ||
    cmdBase === "jest" ||
    w0 === "scripts/test" ||
    w0.endsWith("/scripts/test")
  ) {
    return { action: "运行校验与测试", phase: "verify", icon: "check", matched: true, specificity: 4 };
  }
  if (cmdBase === "tsc") {
    return { action: "运行校验与测试", phase: "verify", icon: "check", matched: true, specificity: 4 };
  }
  if (cmdBase === "npm" || cmdBase === "pnpm" || cmdBase === "yarn") {
    let j = 0;
    while (j < args.length) {
      const v = args[j].value;
      if (v === "--prefix" || v === "-C" || v === "--cwd" || v === "--dir") {
        j += 2;
        continue;
      }
      if (v.startsWith("-")) {
        j += 1;
        continue;
      }
      break;
    }
    let script = (args[j]?.value || "").toLowerCase();
    if (script === "run" && j + 1 < args.length) {
      script = args[j + 1].value.toLowerCase();
    }
    if (script === "check" || script === "test" || script === "lint" || script === "typecheck") {
      return { action: "运行校验与测试", phase: "verify", icon: "check", matched: true, specificity: 4 };
    }
    return { action: "构建前端页面", phase: "author", icon: "code", matched: true, specificity: 4 };
  }
  if (cmdBase === "npx" || cmdBase === "vite") {
    let j = 0;
    while (j < args.length && args[j].value.startsWith("-")) j += 1;
    const sub = (args[j]?.value || "").toLowerCase();
    if (cmdBase === "npx" && (sub === "tsc" || sub === "vitest" || sub === "jest" || sub === "eslint")) {
      return { action: "运行校验与测试", phase: "verify", icon: "check", matched: true, specificity: 4 };
    }
    return { action: "构建前端页面", phase: "author", icon: "code", matched: true, specificity: 4 };
  }
  if (cmdBase === "diff" || cmdBase === "cmp" || cmdBase === "md5sum" || cmdBase === "sha256sum" || cmdBase === "shasum") {
    return { action: "比对文件差异", phase: "verify", icon: "check", matched: true, specificity: 4 };
  }
  if (isPythonExecutable(cmdBase) || cmdBase === "node" || (cmdBase === "uv" && args[0]?.value === "run")) {
    const pyEntry = resolvePythonEntry(cmdBase, args);
    if (pyEntry?.kind === "module") {
      const mod = pyEntry.name.toLowerCase();
      if (mod === "py_compile" || mod === "pytest" || mod === "unittest" || mod === "compileall") {
        return { action: "运行校验与测试", phase: "verify", icon: "check", matched: true, specificity: 4 };
      }
    }
    return { action: "运行处理脚本", phase: "author", icon: "code", matched: true, generic: true, specificity: 3 };
  }
  if (cmdBase === "cat" && hasStdoutFileRedir(redirs)) {
    return { action: "写入临时文件", phase: "author", icon: "doc", matched: true, generic: true, specificity: 2 };
  }
  if (cmdBase === "sed") {
    const hasInPlace = args.some((a) => {
      const v = a.value;
      if (v === "--in-place" || v.startsWith("--in-place=")) return true;
      return /^-[a-zA-Z]*i/.test(v);
    });
    if (hasInPlace) {
      return { action: "修改文件内容", phase: "author", icon: "edit", matched: true, specificity: 4 };
    }
    return { action: "检索目录与内容", phase: "research", icon: "search", matched: true, specificity: 2 };
  }
  if (RESEARCH_CMDS.has(cmdBase)) {
    return { action: "检索目录与内容", phase: "research", icon: "search", matched: true, specificity: 2 };
  }
  if (cmdBase === "curl" || cmdBase === "wget" || cmdBase === "http") {
    return { action: "请求数据接口", phase: "research", icon: "globe", matched: true, specificity: 3 };
  }
  if (cmdBase === "git") {
    let j = 0;
    while (j < args.length) {
      const v = args[j].value;
      if (v === "-C" || v === "-c" || v === "--git-dir" || v === "--work-tree") {
        j += 2;
        continue;
      }
      if (v.startsWith("-")) {
        j += 1;
        continue;
      }
      break;
    }
    const sub = (args[j]?.value || "").toLowerCase();
    if (GIT_READ_SUBCMDS.has(sub)) {
      return { action: "核对代码仓库状态", phase: "research", icon: "search", matched: true, specificity: 3 };
    }
    return { action: "操作代码仓库", phase: "other", icon: "code", matched: true, specificity: 2 };
  }
  if (FILE_OP_CMDS.has(cmdBase)) {
    return { action: "整理工作区文件", phase: "author", icon: "box", matched: true, specificity: 1 };
  }
  if (cmdBase === "bash" || cmdBase === "sh" || cmdBase === "zsh") {
    return { action: "运行处理脚本", phase: "author", icon: "code", matched: true, generic: true, specificity: 2 };
  }

  return { action: "执行处理命令", phase: "other", icon: "zap", matched: false, specificity: 0 };
}

export function stripRepeatSuffix(raw: string): string {
  return raw.split("\n（同参数重复调用，", 1)[0].trimEnd();
}

const PYTHON_VAL_FLAGS = new Set(["-W", "-X", "--check-hash-based-pycs"]);
const UV_RUN_VAL_FLAGS = new Set([
  "-p",
  "--python",
  "--with",
  "--with-editable",
  "--with-requirements",
  "--directory",
  "-C",
  "--project",
  "--env-file",
  "--group",
  "--extra",
  "--package",
]);

function isPythonExecutable(cmdBase: string): boolean {
  return /^python3?(?:\.\d+)?$/.test(cmdBase);
}

type PythonEntry =
  | { kind: "module"; name: string }
  | { kind: "code" }
  | { kind: "script"; script: string; args: ShellWordToken[] };

function parsePythonArgs(args: ShellWordToken[]): PythonEntry | null {
  let j = 0;
  while (j < args.length) {
    const av = args[j].value;
    if (av === "-c" || av.startsWith("-c")) return { kind: "code" };
    if (av === "-m") {
      return j + 1 < args.length ? { kind: "module", name: args[j + 1].value } : null;
    }
    if (av.startsWith("-m") && av.length > 2) {
      return { kind: "module", name: av.slice(2) };
    }
    if (av === "--") {
      j += 1;
      break;
    }
    if (PYTHON_VAL_FLAGS.has(av)) {
      j += 2;
      continue;
    }
    if (av.startsWith("-")) {
      j += 1;
      continue;
    }
    break;
  }
  if (j >= args.length) return null;
  return { kind: "script", script: args[j].value, args: args.slice(j + 1) };
}

function resolvePythonEntry(cmdBase: string, args: ShellWordToken[]): PythonEntry | null {
  if (isPythonExecutable(cmdBase)) {
    return parsePythonArgs(args);
  }
  if (cmdBase === "uv" && args[0]?.value === "run") {
    let j = 1;
    while (j < args.length) {
      const av = args[j].value;
      if (av === "--") {
        j += 1;
        break;
      }
      if (av === "--script") {
        return j + 1 < args.length
          ? { kind: "script", script: args[j + 1].value, args: args.slice(j + 2) }
          : null;
      }
      if (UV_RUN_VAL_FLAGS.has(av)) {
        j += 2;
        continue;
      }
      if (av.startsWith("-")) {
        j += 1;
        continue;
      }
      break;
    }
    if (j >= args.length) return null;
    const entryBase = baseNameOf(args[j].value).toLowerCase();
    if (isPythonExecutable(entryBase)) {
      return parsePythonArgs(args.slice(j + 1));
    }
    return { kind: "script", script: args[j].value, args: args.slice(j + 1) };
  }
  return null;
}

function translateBashCommand(command: string): BashCommandMatch {
  const statements = parseShellStatements(command);
  if (statements.length === 0) {
    return { action: "执行处理命令", phase: "other", icon: "zap", matched: false };
  }

  const realCmds: { words: ShellWordToken[]; redirs: ShellRedirToken[] }[] = [];
  const echoCmds: { words: ShellWordToken[]; redirs: ShellRedirToken[] }[] = [];
  let sawFor = false;

  for (const stmt of statements) {
    for (const simple of stmt.pipeline) {
      if (simple.words.length === 0) continue;
      const unwrapped = unwrapSimpleCommand(simple.words);
      if (unwrapped.kind === "for_header") {
        sawFor = true;
      } else if (unwrapped.kind === "echo_only") {
        echoCmds.push({ words: unwrapped.words, redirs: simple.redirs });
      } else if (unwrapped.kind === "command") {
        realCmds.push({ words: unwrapped.words, redirs: simple.redirs });
      }
    }
  }

  const activeCmds = realCmds.length > 0 ? realCmds : echoCmds;
  if (activeCmds.length === 0) {
    if (sawFor) {
      return { action: "批量检查与处理", phase: "research", icon: "search", matched: true, generic: true };
    }
    return {
      action: statements.length > 1 ? "执行复合命令" : "执行处理命令",
      phase: "other",
      icon: "zap",
      matched: false,
    };
  }

  const matches = activeCmds.map((c) => classifySimpleCommand(c.words, c.redirs));
  const matchedList = matches.filter((m) => m.matched);
  if (matchedList.length === 0) {
    const isCompound = statements.length > 1 || statements.some((st) => st.pipeline.length > 1);
    return {
      action: isCompound ? "执行复合命令" : "执行处理命令",
      phase: "other",
      icon: "zap",
      matched: false,
    };
  }

  // 多段复合命令按实际命令位置语义择优：produce > verify > author/plan > research > other；同语义按 specificity 择优
  let best = matchedList[0];
  for (let i = 1; i < matchedList.length; i++) {
    const cur = matchedList[i];
    const curRank = PHASE_PRIORITY[cur.phase];
    const bestRank = PHASE_PRIORITY[best.phase];
    if (curRank > bestRank || (curRank === bestRank && (cur.specificity ?? 0) > (best.specificity ?? 0))) {
      best = cur;
    }
  }

  return best;
}

function inferPhaseFromBashDesc(desc: string, fallback: ExecPhaseKey): ExecPhaseKey {
  // 1. 检查验证（高置信度：验证/测试/断言/冒烟/自检/复核/回归/比对/校验）
  if (/验证|测试|断言|冒烟(?!文件)|自检|复核|回归|比对|校验|反例|核对|确认.*(?:一致|完整|发现|未动|范围|拦住|通过|正确|只剩|生效|可用)/.test(desc)) {
    return "verify";
  }
  // 2. 生成渲染
  if (/渲染|生成|提交|合成|发布|导出|出片|配音|音乐/.test(desc)) {
    return "produce";
  }
  // 3. 规划方案（收窄「脚本」，避免把跑透传脚本/冒烟脚本误判为规划方案）
  if (/分镜脚本|口播脚本|写脚本|脚本设计|方案设计|大纲|分镜方案|制定计划|规划方案/.test(desc)) {
    return "plan";
  }
  // 4. 编辑修改（明确写入/修改/迁移/覆盖/备份/清理动作，避免单字「写/改」与「检查」误伤只读对比）
  if (/编写|写入|修改|编辑|修正|修复|重构|替换|覆盖|迁移|同步|拷贝|复制|备份|清理|移出|移到|删除|创建|构建|剪辑|切帧|抽帧|抽取|转码/.test(desc)) {
    return "author";
  }
  // 5. 查看与查找
  if (/查看|查找|查询|搜索|检索|读取|阅读|对比|分析|识别|获取|统计|拉取|下载|列出|定位|检查/.test(desc)) {
    return "research";
  }
  return fallback;
}

function skillNameFromPath(p: string): string | undefined {
  const m = p.match(/\/([^/]+)\/SKILL\.md$/i);
  return m ? m[1] : undefined;
}

function jobIdFromPath(p: string): string | undefined {
  const m = p.match(JOB_ID_RE);
  return m ? m[1] : undefined;
}

export function readRangeTag(args?: any): string | null {
  const offset = typeof args?.offset === "number" ? args.offset : undefined;
  const limit = typeof args?.limit === "number" ? args.limit : undefined;
  if (offset == null && limit == null) return null;
  const start = offset ?? 1;
  if (limit != null) return `第 ${start}–${start + limit - 1} 行`;
  return `从第 ${start} 行起`;
}

export function translateToolCall(
  name?: string,
  args?: any,
  opts?: { orphan?: boolean; receiving?: boolean },
): ToolReadableInfo {
  if (!name) {
    if (opts?.orphan) {
      return {
        icon: "zap",
        action: "命令持续执行中",
        title: "命令持续执行中",
        rawName: "bash",
        phase: "other",
        phaseLabel: PHASE_LABELS.other,
        tags: [],
      };
    }
    return {
      icon: "sparkles",
      action: opts?.receiving ? "准备下一步操作" : "执行操作",
      title: opts?.receiving ? "准备下一步操作" : "执行操作",
      rawName: "",
      phase: "other",
      phaseLabel: PHASE_LABELS.other,
      tags: [],
    };
  }

  const rawPath = String(args?.path || args?.data_file || args?.file || "").trim();
  const base = rawPath ? baseNameOf(rawPath) : "";

  if (name === "read") {
    const tags: string[] = [];
    const range = readRangeTag(args);
    if (range) tags.push(range);

    let icon = "doc";
    let action = "读取文件";
    let target = base || undefined;
    let phase: ExecPhaseKey = "research";

    if (/SKILL\.md$/i.test(rawPath)) {
      icon = "book";
      action = "阅读技能规范";
      target = skillNameFromPath(rawPath) || base;
    } else if (DESIGN_FILE_RE.test(rawPath)) {
      icon = "doc";
      action = "查阅工单设计稿";
      target = DESIGN_FILE_RE.exec(rawPath)?.[1] || jobIdFromPath(rawPath) || base;
      phase = "plan";
    } else if (IMAGE_EXT_RE.test(rawPath)) {
      icon = "image";
      action = "查看图片素材";
    } else if (VIDEO_EXT_RE.test(rawPath)) {
      icon = "video";
      action = "查看视频片段";
    } else if (AUDIO_EXT_RE.test(rawPath)) {
      icon = "music";
      action = "检查音频文件";
    } else if (JOB_CANVAS_RE.test(rawPath)) {
      icon = "code";
      action = "读取画布源码";
    } else if (/\.html?$/i.test(rawPath)) {
      icon = "globe";
      action = "读取网页源码";
    } else if (/\.md$/i.test(rawPath)) {
      icon = "book";
      action = "阅读参考文档";
    }

    return {
      icon,
      action,
      target,
      title: target ? `${action} · ${target}` : action,
      rawName: name,
      phase,
      phaseLabel: PHASE_LABELS[phase],
      tags,
    };
  }

  if (name === "write" || name === "edit") {
    const isEdit = name === "edit";
    const tags: string[] = [];
    if (isEdit && Array.isArray(args?.edits) && args.edits.length > 0) {
      tags.push(`${args.edits.length} 处修改`);
    }

    let icon = isEdit ? "edit" : "doc";
    let action = isEdit ? "修改文件" : "编写文件";
    let target = base || undefined;
    let phase: ExecPhaseKey = "author";

    if (DESIGN_FILE_RE.test(rawPath)) {
      icon = "doc";
      action = isEdit ? "更新工单设计稿" : "编写工单设计稿";
      target = DESIGN_FILE_RE.exec(rawPath)?.[1] || jobIdFromPath(rawPath) || base;
      phase = "plan";
    } else if (/SKILL\.md$/i.test(rawPath)) {
      icon = "book";
      action = isEdit ? "更新技能文档" : "编写技能文档";
      target = skillNameFromPath(rawPath) || base;
    } else if (JOB_CANVAS_RE.test(rawPath)) {
      icon = "clapperboard";
      action = isEdit ? "修改视频画布" : "编写视频画布";
    } else if (/\.html?$/i.test(rawPath)) {
      icon = "globe";
      action = isEdit ? "更新交互页面" : "生成交互页面";
    } else if (/\.(tsx?|jsx?|css|py|json)$/i.test(rawPath)) {
      icon = "code";
      action = isEdit ? "修改代码" : "编写代码";
    }

    return {
      icon,
      action,
      target,
      title: target ? `${action} · ${target}` : action,
      rawName: name,
      phase,
      phaseLabel: PHASE_LABELS[phase],
      tags,
    };
  }

  if (name === "canvas_read") {
    const view = String(args?.view || "summary").toLowerCase();
    const nodeIds = Array.isArray(args?.node_ids) ? args.node_ids.filter(Boolean) : [];
    const libKind = typeof args?.library_kind === "string" ? args.library_kind.toLowerCase() : "";
    const query = typeof args?.query === "string" ? args.query.trim() : "";
    const libLabelMap: Record<string, string> = {
      persona: "人设库",
      bgm: "BGM 库",
      prod: "商品库",
      voice: "音色库",
    };
    let action = "读取画布结构";
    if (view === "library") action = "检索画布资产库";
    else if (view === "status") action = "查看画布生成状态";
    else if (view === "nodes" || nodeIds.length > 0) action = "查看画布节点详情";
    const tags: string[] = [];
    if (view === "library" && libKind) tags.push(libLabelMap[libKind] || libKind);
    if (nodeIds.length > 0) tags.push(`${nodeIds.length} 个节点`);
    const target = query || (nodeIds.length === 1 ? String(nodeIds[0]) : undefined);
    return {
      icon: "canvas",
      action,
      target,
      title: target ? `${action} · ${target}` : action,
      rawName: name,
      phase: "research",
      phaseLabel: PHASE_LABELS.research,
      tags,
    };
  }

  if (name === "canvas_mutate") {
    const ops = Array.isArray(args?.ops) ? (args.ops as Array<Record<string, unknown>>) : [];
    let addN = 0;
    let updN = 0;
    let delN = 0;
    let connN = 0;
    let discN = 0;
    let grpN = 0;
    let impN = 0;
    for (const op of ops) {
      const k = String(op?.op || op?.type || "").toLowerCase();
      if (k === "add_node") addN += 1;
      else if (k === "update_node") updN += 1;
      else if (k === "remove_node" || k === "delete_node") delN += 1;
      else if (k === "connect" || k === "add_edge") connN += 1;
      else if (k === "disconnect" || k === "remove_edge") discN += 1;
      else if (k === "add_section" || k === "group_nodes") grpN += 1;
      else if (k === "import_job") impN += 1;
    }
    const nonZeroKinds = [addN, updN, delN, connN, discN, grpN, impN].filter((n) => n > 0).length;
    let action = "编排画布节点";
    if (nonZeroKinds === 1) {
      if (addN > 0) action = `新增 ${addN} 个画布节点`;
      else if (updN > 0) action = `更新 ${updN} 个画布节点`;
      else if (delN > 0) action = `删除 ${delN} 个画布节点`;
      else if (connN > 0) action = `连接 ${connN} 条画布链路`;
      else if (discN > 0) action = `断开 ${discN} 条画布连线`;
      else if (grpN > 0) action = `新建 ${grpN} 个画布分区`;
      else if (impN > 0) action = `导入 ${impN} 个工单到画布`;
    }
    const tags: string[] = [];
    if (addN > 0) tags.push(`+${addN} 节点`);
    if (updN > 0) tags.push(`更新 ${updN}`);
    if (delN > 0) tags.push(`-${delN} 节点`);
    if (connN > 0) tags.push(`连线 ${connN}`);
    if (discN > 0) tags.push(`断开 ${discN}`);
    if (grpN > 0) tags.push(`分区 ${grpN}`);
    if (impN > 0) tags.push(`导入工单 ${impN}`);
    if (args?.run === true) tags.push("提交并生成");
    if (args?.confirm_paid === true) tags.push("已确认付费");
    return {
      icon: "canvas",
      action,
      title: action,
      rawName: name,
      phase: args?.run === true ? "produce" : "author",
      phaseLabel: PHASE_LABELS[args?.run === true ? "produce" : "author"],
      tags,
    };
  }

  if (name === "canvas_layout") {
    const scope = String(args?.scope || args?.mode || "all").toLowerCase();
    const nodeIds = Array.isArray(args?.node_ids) ? args.node_ids.filter(Boolean) : [];
    const sectionId = typeof args?.section_id === "string" ? args.section_id.trim() : "";
    let action = "自动排版画布";
    const tags: string[] = [];
    if (scope === "section" || sectionId) {
      action = "重排画布分区";
      tags.push("局部分区");
    } else if (scope === "nodes" || nodeIds.length > 0) {
      action = "重排指定节点";
      if (nodeIds.length > 0) tags.push(`${nodeIds.length} 个节点`);
    } else {
      tags.push("全图拓扑");
    }
    return {
      icon: "wand",
      action,
      target: sectionId || undefined,
      title: sectionId ? `${action} · ${sectionId}` : action,
      rawName: name,
      phase: "author",
      phaseLabel: PHASE_LABELS.author,
      tags,
    };
  }

  if (name === "canvas_generate") {
    const scope = String(args?.scope || "").toLowerCase();
    const mode = String(args?.mode || "missing").toLowerCase();
    const isPreflight = args?.preflight === true;
    const targets = Array.isArray(args?.targets)
      ? args.targets.filter(Boolean)
      : Array.isArray(args?.node_ids)
        ? args.node_ids.filter(Boolean)
        : typeof args?.node_id === "string" && args.node_id.trim()
          ? [args.node_id.trim()]
          : [];
    let action = "批量触发节点生成";
    let icon = "sparkles";
    let phase: ExecPhaseKey = "produce";
    if (isPreflight) {
      action = "预检画布生成计划";
      icon = "check";
      phase = "verify";
    } else if (scope === "film") {
      action = "合成画布智能成片";
      icon = "clapperboard";
    } else if (scope === "all") {
      action = "全画布批量生成";
    } else if (targets.length === 1) {
      action = "触发画布节点生成";
    }
    const tags: string[] = [];
    if (isPreflight) tags.push("预检 · 0成本");
    if (targets.length > 0) tags.push(`${targets.length} 个目标`);
    if (scope === "upstream") tags.push("含上游依赖");
    if (mode === "regenerate") tags.push("强制重生成");
    else if (!isPreflight && mode === "missing") tags.push("仅补缺失");
    if (args?.confirm_paid === true) tags.push("已确认付费");
    const target = targets.length === 1 ? String(targets[0]) : undefined;
    return {
      icon,
      action,
      target,
      title: target ? `${action} · ${target}` : action,
      rawName: name,
      phase,
      phaseLabel: PHASE_LABELS[phase],
      tags,
    };
  }

  if (name === "submit_job") {
    const mode = String(args?.mode || "full").toLowerCase();
    let action = "生成素材并渲染成片";
    let icon = "clapperboard";
    if (mode === "render") {
      action = "渲染成片";
      icon = "film";
    } else if (args?.images_only) {
      action = "生成角色与场景图";
      icon = "image";
    } else if (mode === "generate") {
      action = "生成分镜素材";
      icon = "sparkles";
    }

    const jobTarget =
      (typeof args?.job === "string" && args.job.trim() ? baseNameOf(args.job.trim()) : undefined) ||
      (rawPath ? jobIdFromPath(rawPath) || base : undefined);

    const tags: string[] = [];
    if (args?.shots) tags.push(`仅 ${String(args.shots)}`);
    if (args?.images) tags.push(`重抽图 ${String(args.images)}`);
    if (args?.force) tags.push("强制重抽");
    if (args?.images_only && mode !== "render") tags.push("仅补图");

    return {
      icon,
      action,
      target: jobTarget,
      title: jobTarget ? `${action} · ${jobTarget}` : action,
      rawName: name,
      phase: "produce",
      phaseLabel: PHASE_LABELS.produce,
      tags,
    };
  }

  if (name === "update_plan") {
    const stepCount = Array.isArray(args?.steps) ? args.steps.length : 0;
    const target = stepCount > 0 ? `${stepCount} 项步骤` : undefined;
    return {
      icon: "layers",
      action: "更新执行计划",
      target,
      title: target ? `更新执行计划 · ${target}` : "更新执行计划",
      rawName: name,
      phase: "plan",
      phaseLabel: PHASE_LABELS.plan,
      tags: [],
    };
  }

  if (isCcTaskToolName(name)) {
    const actions: Record<string, string> = {
      task_create: "创建待办任务",
      task_update: "更新待办任务",
      task_get: "查看待办任务",
      task_list: "列出待办任务",
    };
    const action = actions[name];
    const target = typeof args?.subject === "string" && args.subject.trim()
      ? args.subject.trim() : args?.taskId ?? args?.task_id;
    const phase: ExecPhaseKey = isPlanToolName(name) ? "plan" : "research";
    return { icon: phase === "plan" ? "layers" : "search", action, target,
      title: target ? `${action} · ${target}` : action, rawName: name,
      phase, phaseLabel: PHASE_LABELS[phase], tags: [] };
  }

  if (name === "agent") {
    const action = String(args?.description || "委派子 Agent");
    const target = args?.subagent_type || "general-purpose";
    return { icon: "sparkles", action, target, title: action, rawName: name,
      phase: "research", phaseLabel: PHASE_LABELS.research, tags: [] };
  }
  if (name === "glob" || name === "grep" || name === "task_output" || name === "task_stop") {
    const names = { glob: "查找文件", grep: "搜索文本", task_output: "查看后台输出",
      task_stop: "停止后台任务" };
    const action = names[name];
    const target = args?.pattern ?? args?.task_id;
    return { icon: "search", action, target, title: target ? `${action} · ${target}` : action,
      rawName: name, phase: "research", phaseLabel: PHASE_LABELS.research, tags: [] };
  }
  if (name === "bash") {
    const cmd = String(args?.command ?? "");
    const inferred = translateBashCommand(cmd);
    const desc = typeof args?.description === "string" ? args.description.replace(/\s+/g, " ").trim() : "";
    const action = desc || inferred.action;
    const target = desc ? undefined : inferred.target;
    // 具体确定性命令优先采用命令分类；兜底或通用执行器（通用 vk / python3 / 复合脚手架）允许高置信度中文描述覆盖
    const phase =
      inferred.matched && !inferred.generic
        ? inferred.phase
        : desc
          ? inferPhaseFromBashDesc(desc, inferred.phase)
          : inferred.phase;
    const icon = phase === "verify" && inferred.generic ? "check" : inferred.icon;
    return {
      icon,
      action,
      target,
      title: target ? `${action} · ${target}` : action,
      rawName: name,
      phase,
      phaseLabel: PHASE_LABELS[phase],
      tags: args?.timeout != null ? [`超时 ${args.timeout}s`] : [],
    };
  }

  return {
    icon: "zap",
    action: "执行工具操作",
    target: name,
    title: `执行工具操作 · ${name}`,
    rawName: name,
    phase: "other",
    phaseLabel: PHASE_LABELS.other,
    tags: [],
  };
}

export function parseSubmitProgress(out: string): SubmitProgressInfo | null {
  if (!out) return null;
  const lines = out.split("\n");
  let lastProgLine = "";
  let lastDetail = "";

  for (let i = lines.length - 1; i >= 0; i--) {
    const ln = lines[i].trim();
    if (!ln) continue;
    if (!lastProgLine && PROG_RE.test(ln)) {
      lastProgLine = ln;
      continue;
    }
    if (!lastDetail && !PROG_RE.test(ln) && /^\[(?:ok|fail|warn|block|unblock|check|submit|render|native|gen)/i.test(ln)) {
      lastDetail = ln.replace(/\s+/g, " ").slice(0, 88);
    }
    if (lastProgLine && lastDetail) break;
  }

  if (lastProgLine) {
    const match = lastProgLine.match(PROG_RE);
    if (match) {
      let rest = match[2].trim();
      const wm = rest.match(/（已等 (.+?)）\s*$/);
      const waitedText = wm ? wm[1] : undefined;
      if (wm) rest = rest.slice(0, wm.index).trim();
      if (/(?:^|\s)(?:失败|已中断|已手动终止)(?:\s|$)/.test(rest)) return null;
      return {
        percent: Math.max(0, Math.min(100, Math.round(Number(match[1])))),
        stage: rest || "正在执行后台生产任务",
        detail: lastDetail || undefined,
        waitedText,
      };
    }
  }

  if (/^\[(?:render|native)\] /m.test(out)) return { stage: "启动成片渲染", detail: lastDetail || undefined };
  if (/^\[submit\] /m.test(out)) return { stage: "提交生成任务", detail: lastDetail || undefined };
  if (/^\[check\] /m.test(out)) return { stage: "检查画布规范", detail: lastDetail || undefined };
  return null;
}

function parseSubmitResultStatus(raw: string): string | null {
  if (!raw || raw[0] !== "{") return null;
  try {
    const parsed = JSON.parse(stripRepeatSuffix(raw));
    return typeof parsed?.status === "string" ? parsed.status : null;
  } catch {
    return null;
  }
}

export function isToolResultFailure(result?: unknown): boolean {
  if (typeof result !== "string") return false;
  const r = result.trim();
  if (!r) return false;
  if (
    r.startsWith("[权限不足]") ||
    r.startsWith("[路径越界]") ||
    r.startsWith("未知工具 ") ||
    r.startsWith("[error]") ||
    r.startsWith("[Error]") ||
    r.startsWith("Error:") ||
    r.startsWith("error:") ||
    r.startsWith("[后端已重启") ||
    r.startsWith("[后端刚刚重启") ||
    r.startsWith("[用户停止")
  ) {
    return true;
  }
  if (r.startsWith("[工具 ") && r.includes("执行出错")) return true;
  if (stripRepeatSuffix(r.slice(-500)).endsWith(USER_STOP_SUFFIX)) return true;
  if (/^(?:update_plan\s*(?:failed|error)|未更新计划|计划更新失败|更新计划失败|参数无效|参数错误|无效的计划|steps\s*(?:不能为空|无效|格式错误))/i.test(r)) {
    return true;
  }
  if (r.startsWith("{")) {
    try {
      const parsed = JSON.parse(stripRepeatSuffix(r));
      if (parsed && typeof parsed === "object") {
        if (parsed.ok === false || parsed.error) return true;
        if (parsed.status === "failed" || parsed.status === "error" || parsed.status === "interrupted" || parsed.status === "stopped") {
          return true;
        }
      }
    } catch {
      /* ignore non-json */
    }
  }
  return false;
}

function hasSuccessfulPlanToolResult(ev: {
  type?: string;
  status?: string;
  failed?: boolean;
  settled?: boolean;
  result?: unknown;
}): boolean {
  return (ev.type == null || ev.type === "tool") && ev.status === "done" &&
    ev.failed !== true && !ev.settled && !isToolResultFailure(ev.result);
}

export function isPlanToolSucceeded(ev: {
  type?: string;
  name?: string;
  status?: string;
  failed?: boolean;
  settled?: boolean;
  result?: unknown;
  plan_snapshot?: unknown;
}): boolean {
  if (!isPlanToolName(ev.name)) return false;
  if (!hasSuccessfulPlanToolResult(ev)) return false;
  if (isCcTaskToolName(ev.name)) return extractCcTaskPlan(ev.plan_snapshot) != null;
  const hasSnapshot =
    ev.plan_snapshot != null &&
    typeof ev.plan_snapshot === "object" &&
    Array.isArray((ev.plan_snapshot as { steps?: unknown }).steps) &&
    (ev.plan_snapshot as { steps: unknown[] }).steps.length > 0;
  // 无 plan_snapshot 走旧格式回退时，必须存在非空成功回执文本，绝不从缺失 result 的 done 回执捏造计划
  if (!hasSnapshot) {
    if (typeof ev.result !== "string" || ev.result.trim().length === 0) return false;
  }
  return true;
}

/** 仅成功或运行中的计划变更工具静默隐藏；失败项保留为可查看的诊断活动项 */
export function isSilentPlanToolEvent(e: ToolLikeEvent): boolean {
  return e.type === "tool" && isPlanToolName(e.name) && !isToolFailed(e);
}

function computeIsToolFailed(e: ToolLikeEvent, submitStatus?: string | null): boolean {
  if (e.type !== "tool" || e.status === "running" || e.status === "interrupted" || e.status === "stopped") {
    return false;
  }
  if (e.status === "failed") return true;
  if (typeof e.result !== "string") return e.failed === true;
  const r = e.result;
  if (e.name === "submit_job") {
    if (r.startsWith("[后端已重启") || r.startsWith("[后端刚刚重启")) return false;
    const st = submitStatus !== undefined ? submitStatus : parseSubmitResultStatus(r);
    if (st && (st === "done" || SUBMIT_STOPPED_STATUSES.has(st) || SUBMIT_BLOCKED_STATUSES.has(st))) {
      return false;
    }
  }
  if (typeof e.failed === "boolean") return e.failed;
  if (e.settled) return false;
  if (r.startsWith("[权限不足]") || r.startsWith("[路径越界]") || r.startsWith("未知工具 ")) return true;
  if (r.startsWith("[工具 ") && r.includes("执行出错")) return true;
  if (e.name === "write" || e.name === "edit") {
    return !(
      r.startsWith("Successfully") ||
      r.startsWith("File created successfully at: ") ||
      /^The file .* has been updated( successfully)?\./.test(r)
    );
  }
  if (e.name === "read") {
    return /^(\[read error\]|path 不能为空$|Offset \d+ is beyond end of file|File does not exist\.|EISDIR: illegal operation on a directory|File content \(.*\) exceeds maximum allowed size)/.test(
      r,
    );
  }
  if (e.name === "bash") {
    if (
      r.startsWith("command 不能为空") ||
      r.startsWith("Invalid timeout") ||
      r.startsWith("[error] ") ||
      r.startsWith("<error>") ||
      r.startsWith("「vk ")
    ) {
      return true;
    }
    const head = stripRepeatSuffix(r.slice(0, 500));
    const tail = stripRepeatSuffix(r.slice(-500));
    if (tail.endsWith(USER_STOP_SUFFIX)) return false;
    return BASH_TAIL_FAIL.test(head) || BASH_TAIL_FAIL.test(tail);
  }
  if (e.name === "submit_job") {
    const st = submitStatus !== undefined ? submitStatus : parseSubmitResultStatus(r);
    if (!st) return true;
    return !(st === "done" || SUBMIT_STOPPED_STATUSES.has(st) || SUBMIT_BLOCKED_STATUSES.has(st));
  }
  if (isPlanToolName(e.name) || isCcTaskToolName(e.name)) {
    return isToolResultFailure(r);
  }
  if (e.name && /^canvas_(read|mutate|layout|generate)$/.test(e.name)) {
    const canvasOutcome = inspectCanvasToolOutcome(e.name, r);
    if (canvasOutcome) return canvasOutcome === "failed";
    return isToolResultFailure(r);
  }
  return false;
}

function payloadIndicatesPaidConfirmBlock(p: unknown): boolean {
  if (!p || typeof p !== "object") return false;
  const obj = p as Record<string, unknown>;
  if (
    obj.requires_confirmation === true ||
    obj.code === "PAID_MODEL_CONFIRM_REQUIRED" ||
    obj.status === "needs_confirmation"
  ) {
    return true;
  }
  const msg = String(obj.error || obj.message || obj.detail || "");
  if (/confirm_paid|付费模型|需.*确认/.test(msg)) return true;
  if (obj.generate && typeof obj.generate === "object") {
    return payloadIndicatesPaidConfirmBlock(obj.generate);
  }
  return false;
}

type CanvasOutcome = "blocked" | "failed" | "stopped" | "partial" | null;

function inspectCanvasPayloadOutcome(p: unknown, allowBatchFields: boolean): CanvasOutcome {
  if (!p || typeof p !== "object") return null;
  const obj = p as Record<string, unknown>;
  if (payloadIndicatesPaidConfirmBlock(obj)) return "blocked";
  if (obj.ok === false || Boolean(obj.error)) return "failed";
  const st = typeof obj.status === "string" ? obj.status : "";
  if (st === "failed" || st === "error") return "failed";
  if (st === "cancelled" || st === "canceled" || st === "stopped" || st === "interrupted") {
    return "stopped";
  }
  if (st === "partial") return "partial";
  if (allowBatchFields) {
    const bs = typeof obj.batch_status === "string" ? obj.batch_status : "";
    if (bs === "failed" || bs === "error") return "failed";
    if (bs === "cancelled" || bs === "canceled") return "stopped";
    if (bs === "partial") return "partial";
    if (obj.stopped === true) return "stopped";
    if (Boolean(obj.batch_error)) return "failed";
    if (Array.isArray(obj.failed) && obj.failed.length > 0) return "partial";
    if (obj.generate && typeof obj.generate === "object") {
      return inspectCanvasPayloadOutcome(obj.generate, true);
    }
  }
  return null;
}

function inspectCanvasToolOutcome(name?: string, r?: string): CanvasOutcome {
  if (!name || !/^canvas_(read|mutate|layout|generate)$/.test(name) || !r) return null;
  const trimmed = r.trim();
  if (trimmed.startsWith("{")) {
    try {
      const p = JSON.parse(stripRepeatSuffix(trimmed));
      const outcome = inspectCanvasPayloadOutcome(
        p,
        name === "canvas_generate" || name === "canvas_mutate",
      );
      if (outcome) return outcome;
    } catch {
      /* ignore */
    }
  }
  if (name === "canvas_generate" && /confirm_paid|付费模型.*确认/.test(trimmed)) {
    return "blocked";
  }
  return null;
}

export function isCanvasPaidConfirmBlocked(name?: string, r?: string): boolean {
  return inspectCanvasToolOutcome(name, r) === "blocked";
}

/** 从 canvas_* 工具调用的入参与结果中提取涉及的画布节点 ID（去重保序），用于渲染可点击跳转胶囊 */
export function extractCanvasToolNodeIds(
  name?: string,
  args?: Record<string, unknown>,
  result?: unknown,
): string[] {
  if (!name || !/^canvas_(read|mutate|layout|generate)$/.test(name)) return [];
  const out: string[] = [];
  const push = (v: unknown) => {
    if (typeof v !== "string") return;
    const s = v.trim();
    if (!s || out.includes(s)) return;
    out.push(s);
  };
  const pushMany = (arr: unknown) => {
    if (Array.isArray(arr)) arr.forEach(push);
  };
  if (typeof result === "string" && result.trim().startsWith("{")) {
    try {
      const p = JSON.parse(stripRepeatSuffix(result.trim()));
      if (p && typeof p === "object") {
        pushMany(p.focus_node_ids);
        if (Array.isArray(p.created)) {
          pushMany(p.created);
        } else if (p.created && typeof p.created === "object") {
          pushMany(Object.values(p.created as Record<string, unknown>));
        }
        pushMany(p.updated);
        pushMany(p.queued);
        pushMany(p.touched_node_ids);
        push(p.smart_film_id);
        if (p.changes && typeof p.changes === "object") {
          pushMany(p.changes.added_nodes);
          pushMany(p.changes.updated_nodes);
        }
        if (p.generate && typeof p.generate === "object") {
          const gen = p.generate as Record<string, unknown>;
          pushMany(gen.queued);
          push(gen.smart_film_id);
        }
        if (p.node && typeof p.node === "object") push((p.node as Record<string, unknown>).id);
      }
    } catch {
      /* ignore */
    }
  }
  if (out.length === 0 && args) {
    pushMany(args.targets);
    push(args.node_id);
    pushMany(args.node_ids);
    push(args.for_smart_film_id);
    push(args.section_id);
  }
  return out;
}

function computeToolExecStatus(e: ToolLikeEvent): ToolExecStatus {
  if (e.policy_block) return "denied";
  if (e.tool_stopped) return "stopped";
  if (e.shell_task_id) {
    const status = e.shell_task?.status;
    if (status === "done" || status === "failed" || status === "stopped") return status;
    if (e.shell_task?.background !== false && !(e.name === "agent" && e.args?.run_in_background === false)) {
      return "background";
    }
  }
  if (e.status === "running") return "running";
  if (e.status === "interrupted" || e.status === "stopped") return "stopped";
  if (e.settled) return "restarted";
  const r = typeof e.result === "string" ? e.result : "";
  if (r.startsWith("[后端已重启") || r.startsWith("[后端刚刚重启")) return "restarted";
  if (r) {
    const tail = stripRepeatSuffix(r.slice(-500));
    if (tail.endsWith(USER_STOP_SUFFIX)) return "stopped";
  }
  let submitStatus: string | null | undefined;
  if (e.name === "submit_job" && r) {
    submitStatus = parseSubmitResultStatus(r);
    if (submitStatus && SUBMIT_STOPPED_STATUSES.has(submitStatus)) return "stopped";
    if (submitStatus && SUBMIT_BLOCKED_STATUSES.has(submitStatus)) return "blocked";
  }
  const canvasOutcome = inspectCanvasToolOutcome(e.name, r);
  if (canvasOutcome) return canvasOutcome;
  if (e.status === "failed" || computeIsToolFailed(e, submitStatus)) return "failed";
  return "done";
}

export function inspectToolEvent(e: ToolLikeEvent): ToolEventEvaluation {
  const canCache = e.type === "tool" && e.status !== "running";
  if (canCache) {
    const hit = EVENT_CACHE.get(e);
    if (hit) return hit;
  }
  const status = computeToolExecStatus(e);
  const failed = e.type === "tool" && status === "failed";
  const info = translateToolCall(e.name, e.args);
  const evaluated: ToolEventEvaluation = { info, failed, status };
  if (canCache) EVENT_CACHE.set(e, evaluated);
  return evaluated;
}

export function isToolFailed(e: ToolLikeEvent): boolean {
  if (e.type !== "tool" || e.status === "running") return false;
  return inspectToolEvent(e).failed;
}

export function toolExecStatus(e: ToolLikeEvent): ToolExecStatus {
  return inspectToolEvent(e).status;
}

function isCompletedHandoff(e: ToolLikeEvent): boolean {
  return e.status === "done" && !e.tool_stopped && !e.failed && Boolean(
    e.handoff || e.shell_task?.handoff || (e.shell_task_id && e.name === "agent"
      && (e.shell_task?.background ?? (e.args?.run_in_background !== false))));
}

export function parseStructuredToolResult(
  raw: string,
  toolName?: string,
): StructuredToolResult | null {
  // 仅对 submit_job 的协议 JSON 做结构化渲染，避免劫持 bash --json 或 read 读取的 JSON 文件
  if (toolName !== "submit_job" || !raw || raw[0] !== "{") return null;
  let j: any = null;
  try {
    j = JSON.parse(stripRepeatSuffix(raw));
  } catch {
    return null;
  }
  if (!j || typeof j !== "object" || typeof j.status !== "string") return null;
  const st = String(j.status);
  const msg = typeof j.msg === "string" && j.msg.trim()
    ? j.msg.trim()
    : typeof j.action === "string" && j.action.trim()
      ? j.action.trim()
      : "";

  const meta = SUBMIT_STATUS_META[st] ?? { tone: "bad" as const, label: "执行失败" };

  let logTail: string | undefined;
  if (typeof j.log === "string" && j.log.trim()) {
    const tail = j.log.split("\n").filter(Boolean).slice(-8).join("\n");
    if (tail) logTail = tail;
  } else if (typeof j.output === "string" && j.output.trim() && meta.tone !== "ok") {
    const tail = j.output.split("\n").filter(Boolean).slice(-12).join("\n");
    if (tail) logTail = tail;
  }

  const submitOutput =
    typeof j.submit_output === "string" && j.submit_output.trim()
      ? j.submit_output.trim()
      : undefined;
  const override =
    typeof j.override === "string" && j.override.trim()
      ? j.override.trim()
      : undefined;

  return {
    status: st,
    tone: meta.tone,
    statusLabel: meta.label,
    msg: msg || meta.label,
    job: typeof j.job === "string" ? j.job : undefined,
    master: typeof j.master === "string" ? j.master : undefined,
    collected: typeof j.collected === "string" ? j.collected : undefined,
    override,
    submitOutput,
    error: j.error ? String(j.error).slice(0, 600) : undefined,
    logTail,
    raw,
  };
}

export function buildPhaseSummaries(
  tools: ToolLikeEvent[],
  activePhase?: ExecPhaseKey | null,
): PhaseSummary[] {
  // 按固定动作类别聚合统计，不暗示虚假单向执行顺序，防止标签位置跳变
  const buckets = new Map<ExecPhaseKey, { count: number; failed: number }>();
  for (const e of tools) {
    if (e.type !== "tool" || isSilentPlanToolEvent(e)) continue;
    const { info, failed, status } = inspectToolEvent(e);
    const cur = buckets.get(info.phase) || { count: 0, failed: 0 };
    cur.count += 1;
    if (failed || status === "partial") cur.failed += 1;
    buckets.set(info.phase, cur);
  }
  if (activePhase) {
    const cur = buckets.get(activePhase) || { count: 0, failed: 0 };
    cur.count += 1;
    buckets.set(activePhase, cur);
  }

  const out: PhaseSummary[] = [];
  for (const key of PHASE_ORDER) {
    const b = buckets.get(key);
    if (!b || b.count <= 0) continue;
    const status: PhaseSummary["status"] =
      activePhase === key
        ? "active"
        : b.failed > 0 && b.failed === b.count
          ? "failed"
          : b.failed > 0
            ? "partial"
            : "done";
    out.push({
      key,
      label: PHASE_LABELS[key],
      shortLabel: PHASE_SHORT_LABELS[key],
      icon: PHASE_ICONS[key],
      count: b.count,
      failed: b.failed,
      status,
    });
  }
  return out;
}

const VALID_PLAN_STATUSES = new Set<PlanStepStatus>([
  "pending",
  "in_progress",
  "done",
  "failed",
  "skipped",
]);

function normalizePlanStatus(raw: unknown): PlanStepStatus {
  const s = typeof raw === "string" ? raw.trim().toLowerCase() : "";
  if (VALID_PLAN_STATUSES.has(s as PlanStepStatus)) return s as PlanStepStatus;
  if (s === "completed" || s === "complete" || s === "finished" || s === "success" || s === "ok") {
    return "done";
  }
  if (s === "running" || s === "active" || s === "doing" || s === "working" || s === "current") {
    return "in_progress";
  }
  if (s === "error" || s === "err" || s === "blocked") {
    return "failed";
  }
  if (s === "skip" || s === "cancelled" || s === "canceled") {
    return "skipped";
  }
  return "pending";
}

export function normalizePlanSteps(raw: unknown): PlanStep[] {
  let list: unknown = raw;
  if (typeof list === "string" && list.trim().startsWith("[")) {
    try {
      list = JSON.parse(list);
    } catch {
      return [];
    }
  }
  if (!Array.isArray(list)) return [];
  const out: PlanStep[] = [];
  for (const item of list) {
    if (typeof item === "string") {
      const title = item.trim();
      if (title) out.push({ title, status: "pending" });
      continue;
    }
    if (!item || typeof item !== "object") continue;
    const obj = item as Record<string, unknown>;
    const title = typeof obj.title === "string" ? obj.title.trim() : "";
    if (!title) continue;
    const status = normalizePlanStatus(obj.status);
    const step: PlanStep = { title, status };
    if (typeof obj.id === "string" && obj.id.trim()) step.id = obj.id.trim();
    if (typeof obj.note === "string" && obj.note.trim()) step.note = obj.note.trim();
    if (typeof obj.dur_ms === "number" && Number.isFinite(obj.dur_ms) && obj.dur_ms >= 0) {
      step.dur_ms = obj.dur_ms;
    }
    if (obj.added === true) step.added = true;
    out.push(step);
  }
  return out;
}

function extractCcTaskPlan(snapshot: unknown): PlanState | null {
  if (!snapshot || typeof snapshot !== "object") return null;
  const p = snapshot as Record<string, unknown>;
  if (p.source !== "cc_tasks" || !Array.isArray(p.steps)) return null;
  if (typeof p.rev !== "number" || !Number.isFinite(p.rev)) return null;
  const updatedAt = p.updated_at ?? p.updatedAt;
  if (typeof updatedAt !== "number" || !Number.isFinite(updatedAt)) return null;
  if (!p.steps.every((step) => step && typeof step === "object" &&
    typeof step.id === "string" && step.id.trim() &&
    typeof step.title === "string" && step.title.trim() &&
    ["pending", "in_progress", "done"].includes(step.status))) return null;
  return { rev: p.rev, updatedAt, steps: normalizePlanSteps(p.steps), source: "cc_tasks" };
}

export function extractPlanFromEvent(ev: {
  type?: string;
  status?: string;
  failed?: boolean;
  settled?: boolean;
  result?: unknown;
  title?: string;
  rev?: number;
  explanation?: string;
  updated_at?: number;
  source?: string;
  steps?: unknown;
  plan?: unknown;
  plan_snapshot?: unknown;
  text?: string;
  ts?: number;
  name?: string;
  args?: any;
}): PlanState | null {
  // CC 任务工具只读取成功回执的完整服务端快照，绝不从增量 args 或结果文本构造计划。
  const isPlanToolEv = ev.type === "tool" ||
    (ev.type == null && (isPlanToolName(ev.name) || isCcTaskToolName(ev.name)));
  if (isPlanToolEv) {
    if (isCcTaskToolName(ev.name)) {
      return hasSuccessfulPlanToolResult(ev) ? extractCcTaskPlan(ev.plan_snapshot) : null;
    }
    if (!isPlanToolSucceeded(ev)) return null;
  }

  const ccSnapshot = [ev.plan_snapshot, ev.plan, ev].find((snap) =>
    snap && typeof snap === "object" && (snap as { source?: unknown }).source === "cc_tasks");
  if (ccSnapshot) return extractCcTaskPlan(ccSnapshot);

  let rawSteps: unknown = ev.steps;
  let title = typeof ev.title === "string" && ev.title.trim() ? ev.title.trim() : undefined;
  let rev = typeof ev.rev === "number" && Number.isFinite(ev.rev) ? ev.rev : undefined;
  let explanation =
    typeof ev.explanation === "string" && ev.explanation.trim() ? ev.explanation.trim() : undefined;
  let updatedAt =
    typeof ev.updated_at === "number" && Number.isFinite(ev.updated_at)
      ? ev.updated_at
      : typeof ev.ts === "number" && Number.isFinite(ev.ts)
        ? ev.ts
        : undefined;

  const absorbSnapshot = (snap: unknown) => {
    if (!snap || typeof snap !== "object") return;
    const p = snap as Record<string, unknown>;
    if (!Array.isArray(rawSteps) && p.steps != null) rawSteps = p.steps;
    if (!title && typeof p.title === "string" && p.title.trim()) title = p.title.trim();
    if (rev == null && typeof p.rev === "number" && Number.isFinite(p.rev)) rev = p.rev;
    if (!explanation && typeof p.explanation === "string" && p.explanation.trim()) {
      explanation = p.explanation.trim();
    }
    if (typeof p.updated_at === "number" && Number.isFinite(p.updated_at)) {
      updatedAt = p.updated_at;
    } else if (typeof p.updatedAt === "number" && Number.isFinite(p.updatedAt)) {
      updatedAt = p.updatedAt;
    }
  };

  // 优先读取服务端原子附带的 plan_snapshot，再看 ev.plan
  if (ev.plan_snapshot && typeof ev.plan_snapshot === "object") {
    absorbSnapshot(ev.plan_snapshot);
  }
  if (!Array.isArray(rawSteps) && ev.plan && typeof ev.plan === "object") {
    absorbSnapshot(ev.plan);
  }

  // 仅当明确成功的 update_plan 回执（带非空成功结果文本）未携带 plan_snapshot 时，兼容旧日志从 ev.args 兜底
  if (
    !rawSteps &&
    isPlanToolEv &&
    typeof ev.result === "string" &&
    ev.result.trim().length > 0 &&
    !isToolResultFailure(ev.result) &&
    ev.args &&
    typeof ev.args === "object"
  ) {
    rawSteps = ev.args.steps;
    if (!title && typeof ev.args.title === "string" && ev.args.title.trim()) {
      title = ev.args.title.trim();
    }
    if (!explanation && typeof ev.args.explanation === "string" && ev.args.explanation.trim()) {
      explanation = ev.args.explanation.trim();
    }
  }

  if (!rawSteps && typeof ev.text === "string" && ev.text.trim().startsWith("{")) {
    try {
      const parsed = JSON.parse(ev.text);
      if (parsed && typeof parsed === "object") {
        if (parsed.source === "cc_tasks") return extractCcTaskPlan(parsed);
        absorbSnapshot(parsed);
      }
    } catch {
      /* ignore invalid json */
    }
  }

  const steps = normalizePlanSteps(rawSteps);
  if (!steps.length) return null;
  return {
    title,
    rev,
    explanation,
    steps,
    updatedAt: updatedAt ?? Date.now() / 1000,
  };
}

/* ── 计划版本单调合并：忽略更低 rev；同 rev 绝不覆盖步骤业务 status，仅按稳定 id 补齐缺失元数据 ── */
export function mergePlanState(
  prev: PlanState | null | undefined,
  next: PlanState | null | undefined,
): PlanState | undefined {
  // 空 CC 快照是保留版本号的清空标记，不能丢弃后让旧计划重新浮出。
  if (!next || (!next.steps.length && next.source !== "cc_tasks")) {
    return prev && (prev.steps.length || prev.source === "cc_tasks") ? prev : undefined;
  }
  if (!prev || (!prev.steps.length && prev.source !== "cc_tasks")) return next;
  // 待办与旧执行计划使用独立版本空间；待办快照不受旧计划版本号压制。
  if (next.source === "cc_tasks" && prev.source !== "cc_tasks") return next;
  if (prev.source === "cc_tasks" && next.source !== "cc_tasks") return prev;

  const prevRev = typeof prev.rev === "number" && Number.isFinite(prev.rev) ? prev.rev : undefined;
  const nextRev = typeof next.rev === "number" && Number.isFinite(next.rev) ? next.rev : undefined;

  if (prevRev != null && nextRev != null) {
    if (nextRev < prevRev) return prev;
    if (nextRev > prevRev) {
      return {
        ...next,
        title: next.title || prev.title,
      };
    }
    const prevHasUpd = typeof prev.updatedAt === "number" && Number.isFinite(prev.updatedAt);
    const nextHasUpd = typeof next.updatedAt === "number" && Number.isFinite(next.updatedAt);
    // 同 rev 若双方均有时间戳且新快照时间戳更旧，直接忽略，防止乱序快照回滚
    if (prevHasUpd && nextHasUpd && next.updatedAt! < prev.updatedAt!) {
      return prev;
    }

    if (next.source === "cc_tasks" && !next.steps.length) return next;
    if (prev.source === "cc_tasks" && !prev.steps.length) return prev;

    // 同 rev 绝不覆盖已有步骤业务 status，仅按稳定步骤 id（缺失 id 时同位且同标题）补齐缺失元数据
    const nextById = new Map<string, PlanStep>();
    for (const ns of next.steps) {
      if (ns.id) nextById.set(ns.id, ns);
    }
    let stepsChanged = false;
    const mergedSteps = prev.steps.map((ps, idx) => {
      let ns: PlanStep | undefined;
      if (ps.id) {
        ns = nextById.get(ps.id);
      } else if (
        prev.steps.length === next.steps.length &&
        next.steps[idx] &&
        (!ps.title || next.steps[idx].title === ps.title)
      ) {
        ns = next.steps[idx];
      }
      if (!ns) return ps;
      const mergedId = ps.id || ns.id;
      const mergedTitle = ps.title || ns.title;
      const mergedNote = ps.note || ns.note;
      const mergedDur = ps.dur_ms ?? ns.dur_ms;
      const mergedAdded = ps.added ?? ns.added;
      if (
        mergedId === ps.id &&
        mergedTitle === ps.title &&
        mergedNote === ps.note &&
        mergedDur === ps.dur_ms &&
        mergedAdded === ps.added
      ) {
        return ps;
      }
      stepsChanged = true;
      return {
        ...ps,
        id: mergedId,
        title: mergedTitle,
        note: mergedNote,
        dur_ms: mergedDur,
        added: mergedAdded,
      };
    });

    const mergedTitle = prev.title || next.title;
    const mergedExplanation = prev.explanation || next.explanation;
    const mergedSource = prev.source || next.source;
    const mergedUpdatedAt =
      prevHasUpd && nextHasUpd
        ? Math.max(prev.updatedAt!, next.updatedAt!)
        : prevHasUpd
          ? prev.updatedAt
          : nextHasUpd
            ? next.updatedAt
            : undefined;

    if (
      !stepsChanged &&
      mergedTitle === prev.title &&
      mergedExplanation === prev.explanation &&
      mergedSource === prev.source &&
      mergedUpdatedAt === prev.updatedAt
    ) {
      return prev;
    }

    return {
      title: mergedTitle,
      rev: prevRev,
      explanation: mergedExplanation,
      ...(mergedSource ? { source: mergedSource } : {}),
      steps: mergedSteps,
      updatedAt: mergedUpdatedAt,
    };
  }

  // 有版本号的规范快照不被无版本号的旧格式入参覆盖
  if (prevRev != null && nextRev == null) return prev;
  if (prevRev == null && nextRev != null) {
    return {
      ...next,
      title: next.title || prev.title,
    };
  }

  // 双方均无 rev（历史旧日志）：按时间单调不倒退
  if ((next.updatedAt ?? 0) < (prev.updatedAt ?? 0)) return prev;
  return {
    ...next,
    title: next.title || prev.title,
  };
}

/** 严格解析事件归属的计划步骤：显式 plan_step_id=null 或带 plan_rev 但缺 plan_step_id 一律视为无归属，绝不回退猜测 */
export function resolveEventPlanStepId(
  e: Pick<ToolLikeEvent, "plan_step_id" | "plan_rev">,
  activePlanStepId?: string,
): string | undefined {
  if (typeof e.plan_step_id === "string") {
    const trimmed = e.plan_step_id.trim();
    return trimmed || undefined;
  }
  if ("plan_step_id" in e && e.plan_step_id == null) {
    return undefined;
  }
  if (e.plan_rev != null) {
    return undefined;
  }
  return activePlanStepId;
}

export const STEP_LIMIT_TEXT = "（本轮工具调用已达上限，先到这里。你可以让我继续。）";

/** 推断助手事件的异常停机原因（兼容新版 stop_reason 与旧日志固定文案） */
export function inferAssistantStopReason(e: Pick<ToolLikeEvent, "stop_reason" | "text">): string | undefined {
  if (e.stop_reason) return e.stop_reason;
  const trimmed = (e.text || "").trim();
  if (trimmed === "（已停止）") return "stopped";
  if (trimmed === STEP_LIMIT_TEXT) return "step_limit";
  return undefined;
}

/** 严格判定是否为有效可读正文（排除纯空白与零宽占位符） */
export function hasReadableBody(t?: string | null): boolean {
  return !!t && t.replace(/[\u200b\u200c\u200d\u2060\ufeff]/g, "").trim().length > 0;
}

/** 严格判定成功终答：必须显式 final===true、无停机原因、无拒答且有可读正文 */
export function isSuccessfulFinalAssistant(
  e: Pick<ToolLikeEvent, "type" | "final" | "stop_reason" | "refusal" | "text">,
): boolean {
  if (e.type !== "assistant") return false;
  if (e.final !== true) return false;
  if (e.refusal) return false;
  if (inferAssistantStopReason(e)) return false;
  return hasReadableBody(e.text);
}

/** 稳定事件去重键（与流式事件去重保持一致） */
export function eventDedupKey(e: ToolLikeEvent): string {
  if (e.type === "tool") {
    if (e.call_id) return `tool|cid|${e.call_id}`;
    return `${e.type}|${e.ts ?? ""}|${e.name || ""}`;
  }
  if (e.type === "plan") {
    return `plan|${e.ts ?? ""}|${e.rev ?? ""}`;
  }
  return `${e.type}|${e.ts ?? ""}`;
}

/** 将 GET 快照与请求在途期间新到达的实时流事件单调合并，防止同代快照抹掉新流事件或倒退计划版本 */
export function mergeEventsMonotonic<T extends ToolLikeEvent>(
  snapshot: T[],
  liveArrived: T[],
): T[] {
  if (!liveArrived.length) return snapshot;
  const out = snapshot.slice();
  const seenKeys = new Set<string>();
  for (const e of out) {
    if (e.ts != null || e.call_id) seenKeys.add(eventDedupKey(e));
  }

  const findTurnStart = (arr: T[]): number => {
    for (let i = arr.length - 1; i >= 0; i--) {
      if (arr[i].type === "user" && arr[i].kind !== "steering") return i + 1;
    }
    return 0;
  };

  for (const ev of liveArrived) {
    if (ev.type === "tool" && ev.status === "running") continue;

    if (ev.type === "plan" && ev.rev != null) {
      const nextPlan = extractPlanFromEvent(ev);
      const turnStart = findTurnStart(out);
      let handled = false;
      for (let j = out.length - 1; j >= turnStart; j--) {
        const x = out[j];
        if (x.type === "plan" && x.rev != null) {
          if ((ev.source === "cc_tasks") !== (x.source === "cc_tasks")) {
            handled = x.source === "cc_tasks";
            break;
          }
          if (ev.rev < x.rev) {
            handled = true;
            break;
          }
          if (ev.rev === x.rev) {
            const prevP = extractPlanFromEvent(x);
            const prevUpd = prevP?.updatedAt ?? -Infinity;
            const nextUpd = nextPlan?.updatedAt ?? -Infinity;
            const merged =
              nextPlan && prevP && nextUpd > prevUpd
                ? mergePlanState(nextPlan, prevP)
                : mergePlanState(prevP, nextPlan);
            if (merged && merged !== prevP) {
              out[j] = {
                ...x,
                ...ev,
                title: merged.title,
                explanation: merged.explanation,
                steps: merged.steps,
                updated_at: merged.updatedAt,
                ...(merged.source ? { source: merged.source } : {}),
              };
            }
            handled = true;
            break;
          }
          break;
        }
      }
      if (handled) continue;
    }

    const key = eventDedupKey(ev);
    if ((ev.ts != null || ev.call_id) && seenKeys.has(key)) continue;
    if (ev.ts != null || ev.call_id) seenKeys.add(key);
    out.push(ev);
  }
  return out;
}

/** 平衡括号剥离 Markdown 链接与图片（支持 URL 内含括号如 https://a.com/foo(1) 不残留多余右括号） */
function stripMarkdownLinks(src: string): string {
  let out = "";
  let i = 0;
  const n = src.length;
  while (i < n) {
    const isImg = src[i] === "!" && src[i + 1] === "[";
    if (isImg || src[i] === "[") {
      const labelStart = isImg ? i + 2 : i + 1;
      let j = labelStart;
      let bracketDepth = 1;
      while (j < n && bracketDepth > 0) {
        if (src[j] === "\\" && j + 1 < n) {
          j += 2;
          continue;
        }
        if (src[j] === "[") bracketDepth++;
        else if (src[j] === "]") bracketDepth--;
        j++;
      }
      if (bracketDepth === 0 && src[j] === "(") {
        const label = src.slice(labelStart, j - 1);
        let k = j + 1;
        let parenDepth = 1;
        while (k < n && parenDepth > 0) {
          if (src[k] === "\\" && k + 1 < n) {
            k += 2;
            continue;
          }
          if (src[k] === "(") parenDepth++;
          else if (src[k] === ")") parenDepth--;
          k++;
        }
        if (parenDepth === 0) {
          out += label;
          i = k;
          continue;
        }
      }
    }
    out += src[i];
    i++;
  }
  return out;
}

export interface MonotonicProgressState {
  scopeKey: string;
  maxPct: number;
}

/** FloatingPlanDock 加权进度单调锁：同一 scopeKey（轮次/尝试 + rev + 步骤）内绝不因副进度消失而回退 */
export function computeMonotonicDockBarPct(
  prev: MonotonicProgressState | null,
  params: {
    scopeKey: string;
    barPct: number;
    subProgressPct: number | null;
    done: number;
    total: number;
    allDone: boolean;
  },
): MonotonicProgressState {
  const { scopeKey, barPct, subProgressPct, done, total, allDone } = params;
  const rawWeighted =
    subProgressPct != null && total > 0 && !allDone
      ? Math.max(barPct, Math.min(99, Math.round(((done + subProgressPct / 100) / total) * 100)))
      : barPct;
  const clamped = Math.max(0, Math.min(100, rawWeighted));
  if (prev && prev.scopeKey === scopeKey) {
    return { scopeKey, maxPct: Math.max(prev.maxPct, clamped) };
  }
  return { scopeKey, maxPct: clamped };
}

/** 计算 FloatingPlanDock 展开浮层最大高度：按锚点上方真实剩余视口空间限高，绝不裁切顶部标题 */
export function computeDockSheetMaxHeight(anchorTop: number, viewportHeight: number): number {
  const safeVh = Math.max(0, Number.isFinite(viewportHeight) ? viewportHeight : 0);
  const availableAbove = Number.isFinite(anchorTop) ? anchorTop - 16 : 0;
  if (availableAbove <= 0) {
    return Math.round(Math.max(160, safeVh * 0.45));
  }
  if (availableAbove < 160) {
    return Math.round(Math.max(96, availableAbove));
  }
  return Math.round(Math.max(160, Math.min(safeVh * 0.45, availableAbove)));
}

/** 计划步骤视觉与读屏统一状态词：非活跃时的 in_progress 一律读「未完成」，与可见徽标完全一致 */
export function resolvePlanStepStatusLabel(status: PlanStepStatus, isActive: boolean): string {
  if (status === "done") return "已完成";
  if (status === "in_progress") return isActive ? "进行中" : "未完成";
  if (status === "failed") return "未走通";
  if (status === "skipped") return "已跳过";
  return "待执行";
}

export interface TurnAttemptAnalysis {
  attemptStartIdx: number;
  hasPriorFailure: boolean;
  hasExplicitPlanEvent: boolean;
  plan?: PlanState;
  activePlan?: PlanState;
  turnOutcome: TurnOutcome;
}

/** 统一解析单轮（[start, end)）的重试尝试边界、最新尝试计划与严格终态（纯函数，直播与历史共用） */
export function analyzeTurnSlice(
  events: ToolLikeEvent[],
  start: number,
  end: number,
): TurnAttemptAnalysis {
  let stopReason: string | undefined;
  let hasError = false;
  let hasRefusal = false;
  let hasFinalAnswer = false;
  let hasPriorFailure = false;
  let attemptStartIdx = start;

  const maybeStartNewAttempt = (idx: number) => {
    if (!hasPriorFailure) return;
    stopReason = undefined;
    hasError = false;
    hasRefusal = false;
    hasFinalAnswer = false;
    hasPriorFailure = false;
    attemptStartIdx = idx;
  };

  // Pass 1：识别前次失败边界（error / refusal / stopped / paused / timeout / output_limit / step_limit）与最新尝试起点
  for (let i = start; i < end; i++) {
    const e = events[i];
    if (e.type === "user" && e.kind === "steering") {
      hasFinalAnswer = false;
      continue;
    }
    if (e.type === "plan") {
      maybeStartNewAttempt(i);
      hasFinalAnswer = false;
      continue;
    }
    if (e.type === "error") {
      if (!e.local) {
        hasError = true;
        hasFinalAnswer = false;
        hasPriorFailure = true;
      }
      continue;
    }
    if (e.type === "assistant") {
      const inferredStop = inferAssistantStopReason(e);
      const isAbnormal = Boolean(inferredStop || e.refusal);
      if (!isAbnormal) {
        if (hasReadableBody(e.text) || e.thinking || e.reasoning_encrypted) {
          maybeStartNewAttempt(i);
        }
        // 仅显式 final===true 且无停机/拒答且含可读正文才算成功终答；中途未标 final 的说明落在尾部也不算终答
        hasFinalAnswer = isSuccessfulFinalAssistant(e);
      } else {
        if (inferredStop) stopReason = inferredStop;
        if (e.refusal) hasRefusal = true;
        hasFinalAnswer = false;
        hasPriorFailure = true;
      }
      continue;
    }
    if (e.type !== "tool") continue;
    if (isPlanToolName(e.name)) {
      if (isPlanToolSucceeded(e)) {
        maybeStartNewAttempt(i);
        hasFinalAnswer = false;
      } else {
        const st = inspectToolEvent(e).status;
        if (st === "failed") {
          maybeStartNewAttempt(i);
          hasFinalAnswer = false;
        } else if (st === "stopped") {
          hasFinalAnswer = false;
          hasPriorFailure = true;
        }
      }
      continue;
    }
    // A handoff closes the model's tool call. Later task cancellation doesn't invalidate its answer.
    const toolStatus = isCompletedHandoff(e) ? "done" : inspectToolEvent(e).status;
    if (
      toolStatus === "done" ||
      toolStatus === "running" ||
      toolStatus === "blocked" ||
      toolStatus === "failed"
    ) {
      maybeStartNewAttempt(i);
    }
    hasFinalAnswer = false;
    // 重启结算（restarted）不算「前次尝试失败」：同一轮会在新进程里继续跑，把边界挪到重启之后
    // 会把重启前的全部操作与计划分组当成旧尝试整段隐藏。只有用户真停机（stopped）才断新尝试。
    if (toolStatus === "stopped") {
      hasPriorFailure = true;
    }
  }

  // Pass 2：仅从最新尝试（i >= attemptStartIdx）提取计划，绝不把前次失败尝试遗留的未完成计划带进新尝试
  let hasExplicitPlanEvent = false;
  for (let i = attemptStartIdx; i < end; i++) {
    if (events[i].type === "plan") {
      hasExplicitPlanEvent = true;
      break;
    }
  }

  let latestPlan: PlanState | undefined;
  for (let i = attemptStartIdx; i < end; i++) {
    const e = events[i];
    if (e.type === "plan") {
      const parsed = extractPlanFromEvent(e);
      if (parsed) latestPlan = mergePlanState(latestPlan, parsed);
    } else if (e.type === "tool" && (isPlanToolName(e.name) || isCcTaskToolName(e.name))) {
      if (e.plan_snapshot || !hasExplicitPlanEvent) {
        const parsed = extractPlanFromEvent(e);
        if (parsed) latestPlan = mergePlanState(latestPlan, parsed);
      }
    }
  }

  return {
    attemptStartIdx,
    hasPriorFailure,
    hasExplicitPlanEvent,
    plan: latestPlan,
    activePlan: hasPriorFailure ? undefined : latestPlan,
    turnOutcome: {
      stopReason,
      hasError,
      hasRefusal,
      hasFinalAnswer,
      priorAttemptToolCount: 0,
    },
  };
}

/** 将中间阶段说明 Markdown 精简为适合 2–3 行播报的干净纯文本（纯代码块提取首行非空内容加 [代码] 标识，绝不残留围栏或多余括号） */
export function summarizeNotePreview(src: string): string {
  let firstCodeLine = "";
  let sawCodeBlock = false;
  const captureCodeLine = (body: string) => {
    sawCodeBlock = true;
    if (firstCodeLine) return;
    for (const rawLine of body.split("\n")) {
      const line = rawLine.trim();
      if (line) {
        firstCodeLine = line;
        break;
      }
    }
  };

  // 先剥离闭合围栏代码块（``` 或 ~~~），再兜底剥离未闭合尾部代码块
  const withoutFences = src
    .replace(/(^|\n)[ \t]*(`{3,}|~{3,})[^\n]*\n?([\s\S]*?)\n?[ \t]*\2[ \t]*(?=\n|$)/g, (_, lead: string, _fence: string, body: string) => {
      captureCodeLine(body);
      return lead ? "\n" : " ";
    })
    .replace(/(^|\n)[ \t]*(`{3,}|~{3,})[^\n]*\n?([\s\S]*)$/g, (_, lead: string, _fence: string, body: string) => {
      captureCodeLine(body);
      return lead ? "\n" : " ";
    });

  const cleaned = stripMarkdownLinks(withoutFences)
    .replace(/(^|\n)\s*#{1,6}\s+/g, "$1")
    .replace(/(^|\n)\s*>\s*/g, "$1")
    .replace(/(^|\n)\s*[-*+]\s+/g, "$1")
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/__([^_]+)__/g, "$1")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\s+/g, " ")
    .trim();

  if (cleaned) return cleaned;
  if (sawCodeBlock) {
    return firstCodeLine ? `[代码] ${firstCodeLine.replace(/\s+/g, " ")}` : "[代码]";
  }
  return src.replace(/`{3,}|~{3,}/g, "").replace(/\s+/g, " ").trim();
}

/* ── 仅在计划恰好存在唯一 1 个 in_progress 步骤时返回其 key；无或多个并发时返回 undefined，绝不瞎猜归属 ── */
export function deriveActivePlanStepId(
  nextSteps: PlanStep[],
  _prevSteps: PlanStep[] = [],
): string | undefined {
  if (!nextSteps.length) return undefined;
  let activeKey: string | undefined;
  for (const s of nextSteps) {
    if (s.status !== "in_progress") continue;
    if (activeKey !== undefined) return undefined;
    activeKey = planStepKey(s);
  }
  return activeKey;
}

export function summarizePlan(steps: PlanStep[]): PlanSummaryStats {
  let done = 0;
  let inProgress = 0;
  let failed = 0;
  let skipped = 0;
  let pending = 0;
  for (const s of steps) {
    if (s.status === "done") done += 1;
    else if (s.status === "in_progress") inProgress += 1;
    else if (s.status === "failed") failed += 1;
    else if (s.status === "skipped") skipped += 1;
    else pending += 1;
  }
  return { total: steps.length, done, inProgress, failed, skipped, pending };
}

export function resolvePlanState(
  plan: PlanState | null | undefined,
  opts: { isActive: boolean; normalSettled: boolean },
): PlanState | null {
  if (!plan || !plan.steps.length) return null;
  if (plan.source === "cc_tasks" || opts.isActive || !opts.normalSettled) return plan;
  if (!plan.steps.some((s) => s.status === "in_progress")) return plan;
  return {
    ...plan,
    steps: plan.steps.map((s) => (s.status === "in_progress" ? { ...s, status: "done" } : s)),
  };
}

export function buildSettledProcessSummary(opts: {
  tools: ToolLikeEvent[];
  noteCount: number;
  hasThinking: boolean;
  turnOutcome?: TurnOutcome;
  plan?: PlanState | null;
}): SettledProcessSummary {
  const { tools, noteCount, hasThinking, turnOutcome, plan } = opts;
  const attemptToolStart = Math.max(0, turnOutcome?.priorAttemptToolCount ?? 0);
  let totalDurMs = 0;
  let stepCount = 0;
  let completedCount = 0;
  let failures = 0;
  let stoppedCount = 0;
  let restartedCount = 0;
  let blockedCount = 0;
  let slowCount = 0;
  let lastStatus: ToolExecStatus | null = null;
  let backgroundCount = 0;
  let backgroundStopped = 0;
  let backgroundFailed = 0;
  let deniedCount = 0;
  const actions: string[] = [];

  for (const e of tools) {
    if (e.type !== "tool" || isSilentPlanToolEvent(e)) continue;
    const toolIdx = stepCount;
    stepCount += 1;
    if (typeof e.dur_ms === "number" && e.dur_ms > 0) totalDurMs += e.dur_ms;
    const { info, status: taskStatus } = inspectToolEvent(e);
    const handedOff = isCompletedHandoff(e);
    const status = handedOff ? "done" : taskStatus;
    const inLatestAttempt = toolIdx >= attemptToolStart;
    if (inLatestAttempt) lastStatus = status;
    if (handedOff && taskStatus === "background") backgroundCount += 1;
    if (handedOff && taskStatus === "stopped") backgroundStopped += 1;
    if (handedOff && taskStatus === "failed") backgroundFailed += 1;
    if (status === "denied") deniedCount += 1;
    if (status === "done") completedCount += 1;
    else if (status === "failed") failures += 1;
    else if (status === "partial") { completedCount += 1; failures += 1; }
    else if (status === "stopped" && inLatestAttempt) stoppedCount += 1;
    else if (status === "restarted" && inLatestAttempt) restartedCount += 1;
    else if (status === "blocked" && inLatestAttempt) blockedCount += 1;
    if (!handedOff && (e.dur_ms ?? 0) >= SLOW_TOOL_MS) slowCount += 1;
    if (!actions.includes(info.action)) actions.push(info.action);
  }

  const phases = buildPhaseSummaries(tools, null);
  if (backgroundCount) {
    return {
      headline: `${backgroundCount} 个任务在后台运行`, outcome: "ok", normalSettled: false,
      totalDurMs, completedCount, failures, stoppedCount, restartedCount, blockedCount, slowCount, phases,
    };
  }
  const stopReason = turnOutcome?.stopReason;
  const hasError = !!turnOutcome?.hasError;
  const hasRefusal = !!turnOutcome?.hasRefusal;
  const hasFinalAnswer = turnOutcome?.hasFinalAnswer === true;
  // 归态要求同时满足：有明确成功终答且无拒答/异常/中止/未决阻断；无成功证据绝不把 in_progress 自动改 done。
  // 中途被后端重启打断的工具（restarted）不算失败：本轮照样跑完并给了终答，就不算未收口
  const normalSettled =
    hasFinalAnswer &&
    !hasRefusal &&
    !stopReason &&
    !hasError &&
    stoppedCount === 0 &&
    !(blockedCount > 0 && lastStatus === "blocked");
  const backgroundOutcome = [
    backgroundStopped > 0 && `${backgroundStopped} 个后台任务已停止`,
    backgroundFailed > 0 && `${backgroundFailed} 个后台任务失败`,
  ].filter(Boolean).join(" · ");

  if (deniedCount) {
    // 策略拦截只在标题里说明；整轮已正常收口时外层保持中性，不因中途被拦而标黄
    return {
      headline: deniedCount === stepCount ? "工具调用被策略拦截" : `已执行 ${stepCount} 步 · 策略拦截 ${deniedCount} 步`,
      outcome: normalSettled ? "ok" : "warn",
      normalSettled,
      totalDurMs, completedCount, failures, stoppedCount, restartedCount, blockedCount, slowCount, phases,
    };
  }

  if (plan && plan.steps.length > 0) {
    const resolved = resolvePlanState(plan, { isActive: false, normalSettled }) || plan;
    const stats = summarizePlan(resolved.steps);
    const opsSuffix = stepCount > 0 ? ` · 共 ${stepCount} 步操作` : "";

    let outcome: SettledProcessSummary["outcome"] = "ok";
    let headline: string;

    if (stopReason === "stopped" || stopReason === "paused") {
      outcome = "warn";
      const prefix = stopReason === "paused" ? "已暂停" : "已停止";
      headline = `${prefix} · 完成 ${stats.done}/${stats.total} 项计划`;
    } else if (stopReason === "timeout") {
      outcome = "warn";
      headline = `等待超时 · 完成 ${stats.done}/${stats.total} 项计划`;
    } else if (hasError) {
      outcome = "bad";
      headline = `执行异常 · 完成 ${stats.done}/${stats.total} 项计划`;
    } else if (hasRefusal) {
      outcome = "warn";
      headline = `已拒答 · 完成 ${stats.done}/${stats.total} 项计划`;
    } else if (stoppedCount > 0) {
      outcome = "warn";
      headline = `已停止 · 完成 ${stats.done}/${stats.total} 项计划`;
    } else if (restartedCount > 0 && !hasFinalAnswer) {
      outcome = "warn";
      headline = `服务重启中断 · 完成 ${stats.done}/${stats.total} 项计划`;
    } else if (stopReason === "step_limit") {
      outcome = "warn";
      headline = `达到步数上限 · 完成 ${stats.done}/${stats.total} 项计划`;
    } else if (stats.failed > 0) {
      // 计划项受阻但整轮已正常收口：标题里说明即可，外层不标黄
      outcome = normalSettled ? "ok" : "warn";
      headline = `完成 ${stats.done}/${stats.total} 项计划（${stats.failed} 项受阻）${opsSuffix}`;
    } else if (blockedCount > 0 && lastStatus === "blocked") {
      outcome = "warn";
      headline = `需确认后继续 · 完成 ${stats.done}/${stats.total} 项计划`;
    } else if (stopReason === "output_limit") {
      outcome = "warn";
      headline = `达到输出上限 · 完成 ${stats.done}/${stats.total} 项计划`;
    } else if (stopReason) {
      outcome = "warn";
      headline = `执行中断 · 完成 ${stats.done}/${stats.total} 项计划`;
    } else if (!hasFinalAnswer) {
      outcome = "warn";
      headline = `模型未生成回复 · 完成 ${stats.done}/${stats.total} 项计划`;
    } else {
      outcome = "ok";
      headline = `已完成 ${stats.done}/${stats.total} 项计划${opsSuffix}`;
    }

    return {
      headline: normalSettled && backgroundOutcome ? `${headline} · ${backgroundOutcome}` : headline,
      outcome,
      normalSettled,
      totalDurMs,
      completedCount,
      failures,
      stoppedCount,
      restartedCount,
      blockedCount,
      slowCount,
      phases,
    };
  }

  // 无 Plan 收口标题：按步数与状态简洁呈现人话，不拼抽象分类计数
  let outcome: SettledProcessSummary["outcome"] = "ok";
  let headline: string;

  if (stopReason === "stopped" || stopReason === "paused") {
    outcome = "warn";
    const prefix = stopReason === "paused" ? "已暂停" : "已停止";
    if (stepCount > 0) {
      headline = `${prefix} · 完成 ${completedCount}/${stepCount} 步`;
    } else {
      headline = noteCount > 0 ? `${prefix} · ${noteCount} 条阶段说明` : prefix;
    }
  } else if (stopReason === "timeout") {
    outcome = "warn";
    headline =
      stepCount > 0
        ? `等待超时 · 完成 ${completedCount}/${stepCount} 步`
        : "等待超时";
  } else if (hasError) {
    outcome = "bad";
    headline =
      stepCount > 0
        ? `执行异常 · 完成 ${completedCount}/${stepCount} 步`
        : "执行异常";
  } else if (hasRefusal) {
    outcome = "warn";
    headline =
      stepCount > 0
        ? `已拒答 · 完成 ${completedCount}/${stepCount} 步`
        : "已拒答";
  } else if (stoppedCount > 0) {
    outcome = "warn";
    headline = `已停止 · 完成 ${completedCount}/${stepCount} 步`;
  } else if (restartedCount > 0 && !hasFinalAnswer) {
    outcome = "warn";
    headline = `服务重启中断 · 完成 ${completedCount}/${stepCount} 步`;
  } else if (blockedCount > 0 && lastStatus === "blocked") {
    outcome = "warn";
    headline = `需确认后继续（已执行 ${stepCount} 步）`;
  } else if (stopReason === "step_limit") {
    outcome = "warn";
    headline =
      stepCount > 0
        ? `达到步数上限 · 完成 ${completedCount}/${stepCount} 步`
        : "达到步数上限";
  } else if (stopReason === "output_limit") {
    outcome = "warn";
    headline =
      stepCount > 0
        ? `达到输出上限 · 完成 ${completedCount}/${stepCount} 步`
        : "达到输出上限";
  } else if (stopReason) {
    outcome = "warn";
    headline =
      stepCount > 0
        ? `执行中断 · 完成 ${completedCount}/${stepCount} 步`
        : "执行中断";
  } else if (!hasFinalAnswer) {
    outcome = "warn";
    headline =
      stepCount > 0
        ? `模型未生成回复 · 完成 ${completedCount}/${stepCount} 步`
        : "模型未生成回复";
  } else if (stepCount === 0) {
    headline = noteCount > 0
      ? `处理过程 · ${noteCount} 条阶段说明`
      : hasThinking
        ? "查看思考过程"
        : "处理过程";
  } else if (stepCount === 1) {
    const action = actions[0];
    if (failures > 0) {
      // 中途步骤没走通且本轮正常收口：外层保持克制中性口径，不在头部标红或喊失败
      outcome = "ok";
      headline = action ? `已执行 1 步 · ${action}` : "已执行 1 步操作";
    } else {
      headline = action ? `已完成 · ${action}` : "已完成 1 步操作";
    }
  } else if (stepCount === 2) {
    const digest = actions.slice(0, 2).join("、");
    const shortDigest = digest && digest.length <= 24 ? digest : "";
    if (failures > 0) {
      outcome = "ok";
      headline = shortDigest ? `已执行 2 步 · ${shortDigest}` : "已执行 2 步操作";
    } else {
      headline = shortDigest ? `已完成 2 步 · ${shortDigest}` : "已完成 2 步操作";
    }
  } else if (failures > 0) {
    // 中途步骤没走通且本轮正常收口：外层保持克制中性口径，不在头部标红或喊失败
    outcome = "ok";
    headline = `已执行 ${stepCount} 步操作`;
  } else {
    headline = `已完成 ${stepCount} 步操作`;
  }

  return {
    headline: normalSettled && backgroundOutcome ? `已答复 · ${backgroundOutcome}` : headline,
    outcome,
    normalSettled,
    totalDurMs,
    completedCount,
    failures,
    stoppedCount,
    restartedCount,
    blockedCount,
    slowCount,
    phases,
  };
}
