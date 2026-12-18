import { Fragment, memo, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api, apiUrl, fetchMe, setDevMode as saveDevMode, onDevModeChanged, mediaSrc, mediaUrl, posterUrl, mediaDownloadName, streamChat, attachLive, uploadFile, deleteSkill, steerChat, followUpChat, clearChatQueue, getChatQueue, getCanvasSessions, currentSid, setCurrentSid, fmtTime, fmtClock, studioUser, studioUserChanged } from "@/lib/api";
import * as bus from "@/lib/assistantBus";
import { useBus, useCanvasNodeMeta } from "@/lib/assistantBus";
import ToolDetailPanel from "@/components/ToolDetailPanel";
import { classifyChatFailure, recoveredAfter, type ChatFailure } from "@/lib/chatNotice";
import { Button, CopyButton, DelayedSpinner, Empty, ErrorBox, Icon, IconButton, Link, Modal, Skeleton, Spinner, StatusBadge, Tabs, Tag, hashPath, isNativeNav } from "@/components/ui";
import RefThumbs, { mediaRefsOf, type MediaRef } from "@/components/RefThumbs";
import ReferenceVideo from "@/components/ReferenceVideo";
import Markdown from "@/components/Markdown";
import FilePreviewPanel, { type PreviewLayout } from "@/components/FilePreview";
import { Logo } from "@/components/Logo";
import { ResizeHandle, usePanelSize } from "@/components/ResizeHandle";
import Video from "@/components/Video";
import { StrategyForm, StrategyGrid, StrategyBreezeStage } from "@/components/StrategyKit";
import CreativeGuide, { CreativeGuideEntry } from "@/components/CreativeGuide";
import type { GuideDraft } from "@/lib/creativeGuide";
import { defaultValues, fieldFilled, renderSkillPrompt, type Strategy, type Values } from "@/lib/strategies";
import { jobDirBases, jobsRootBases, previewKind, sessionWorkBases } from "@/lib/filelink";
import { probeFile } from "@/lib/fileExist";
import { buildPreviewDocument } from "@/lib/htmlPreview";
import { classifyUrl, extractBashWrittenPaths, extractHtmlTitle, extractJobFromHtmlPath, extractMessageHtmlPaths, extractMessageLinks, loadLocalHtmlSource, normalizeRepoRelPath, partitionTurnFiles, type TurnFileCategory, type UrlDescriptor } from "@/lib/deliverables";
import { pickSessionForJob, jobSessionList, fallbackSessionForJob, type JobSessionRow } from "@/lib/jobSessionSync";
import { fetchAllPersonas } from "@/lib/personaList";
import { orderByPinned, readPinned, writePinned, nextPinned } from "@/lib/pinnedSessions";
import { usePageTitle } from "@/components/PageTitle";
import { ctxRefText, withCtxRef, sameJob, sampleIdOf } from "@/lib/sample";
import { toolChangesCanvas } from "@/lib/canvasRefresh";
import { isIntranetOffline } from "@/lib/connectivity";
import { useSubPermission } from "@/lib/memberScope";
import { useSampleAdoption } from "@/lib/useSampleAdoption";
import SampleAdoptionMenu from "@/components/SampleAdoptionMenu";
import SampleSkillCard from "@/components/SampleSkillCard";
import AgentActivityCard, {
  ThinkingPanel,
  type ActivityLiveState,
  type ActivityMediaRef,
  type ActivityTimelineItem,
} from "@/components/AgentActivityCard";
import {
  FloatingPlanDock,
  type PlanLiveAction,
} from "@/components/PlanChecklist";
import {
  hasClosedBashDescription,
  isPendingReceivingTool,
  partialToolArgs,
} from "@/lib/partialToolArgs";
import {
  analyzeTurnSlice,
  DESIGN_FILE_RE,
  deriveActivePlanStepId,
  extractPlanFromEvent,
  inferAssistantStopReason,
  isCcTaskToolName,
  isPlanToolName,
  isSilentPlanToolEvent,
  isSuccessfulFinalAssistant,
  isToolFailed,
  mergeEventsMonotonic,
  mergePlanState,
  parseSubmitProgress,
  resolveEventPlanStepId,
  stripRepeatSuffix,
  translateToolCall,
  type PlanState,
  type PlanStep,
  type TurnOutcome,
} from "@/lib/toolReadable";
import { organizeSampleSkillPrompt, sampleSkillVideoPrompt, sampleSkillVideoName, type SampleSkill } from "@/lib/sampleSkill";

import { chatBootState, draftKey, loadDraft, saveDraft } from "@/lib/chatDraft";
import { sumTokenUsage, type SessionTokenStats } from "@/lib/tokenUsage";
import { availableDraftModel } from "@/lib/draftModel";
import {
  watchSessionTurn,
  touchSessionStream,
  noteSessionOutput,
  finishWatchedSession,
  unwatchSession,
} from "@/lib/notify";


function saneSid(s?: string | null): string | undefined {
  return s && s !== "new" && s !== "null" && s !== "undefined" ? s : undefined;
}

const META_CACHE_TTL_MS = 60_000;
type ModelEntry = { key: string; label: string; model: string; owner?: boolean };
type ModelsResp = { default: string; models: ModelEntry[] };
type SkillEntry = { name: string; description: string; core?: boolean; kind?: string; source?: string };
type SkillsResp = { skills: SkillEntry[] };
type StrategiesResp = { strategies: Strategy[] };

let modelsCache: { user: string; at: number; data: ModelsResp } | null = null;
let modelsInFlight: { user: string; promise: Promise<ModelsResp> } | null = null;
let skillsCache: { at: number; data: SkillsResp } | null = null;
let skillsInFlight: Promise<SkillsResp> | null = null;
let strategiesCache: { at: number; data: StrategiesResp } | null = null;
let strategiesInFlight: Promise<StrategiesResp> | null = null;

function fetchModelsCached(user: string): Promise<ModelsResp> {
  if (modelsCache && modelsCache.user === user && Date.now() - modelsCache.at < META_CACHE_TTL_MS) {
    return Promise.resolve(modelsCache.data);
  }
  if (modelsInFlight && modelsInFlight.user === user) {
    return modelsInFlight.promise;
  }
  const promise = api<ModelsResp>("/api/models").then((data) => {
    modelsCache = { user, at: Date.now(), data };
    return data;
  }).finally(() => {
    if (modelsInFlight?.promise === promise) modelsInFlight = null;
  });
  modelsInFlight = { user, promise };
  return promise;
}

function fetchSkillsCached(force = false): Promise<SkillsResp> {
  if (!force && skillsCache && Date.now() - skillsCache.at < META_CACHE_TTL_MS) {
    return Promise.resolve(skillsCache.data);
  }
  if (!force && skillsInFlight) return skillsInFlight;
  const promise = api<SkillsResp>("/api/skills").then((data) => {
    skillsCache = { at: Date.now(), data };
    return data;
  }).finally(() => {
    if (skillsInFlight === promise) skillsInFlight = null;
  });
  skillsInFlight = promise;
  return promise;
}

function fetchStrategiesCached(force = false): Promise<StrategiesResp> {
  if (!force && strategiesCache && Date.now() - strategiesCache.at < META_CACHE_TTL_MS) {
    return Promise.resolve(strategiesCache.data);
  }
  if (!force && strategiesInFlight) return strategiesInFlight;
  const promise = api<StrategiesResp>("/api/skills/strategies").then((data) => {
    strategiesCache = { at: Date.now(), data };
    return data;
  }).finally(() => {
    if (strategiesInFlight === promise) strategiesInFlight = null;
  });
  strategiesInFlight = promise;
  return promise;
}


/* ── 模型选择的前端记忆（只存 localStorage，后端不记）──────────────
   studio.model           切换器当前选择（刷新后保持）
   studio.model.sessions  sid → 该会话最后一次真正发出消息用的模型
   新建会话固定用服务端默认模型（DeepSeek），不沿用别的会话或上次的选择；
   已有会话继续用自己最后用过的模型。能不能选仍由 /api/models 的清单决定
   （已按当前用户过滤），记录只作记忆。 */
const MODEL_CUR_KEY = "studio.model";
const MODEL_SESSIONS_KEY = "studio.model.sessions";
const MODEL_SESSIONS_MAX = 300;   // 超量丢最旧记录，避免长期使用后无限增长

function readModelChoice(): string {
  try { return localStorage.getItem(MODEL_CUR_KEY) || ""; } catch { return ""; }
}
function saveModelChoice(key: string) {
  try { localStorage.setItem(MODEL_CUR_KEY, key); } catch { /* 满/隐私模式忽略 */ }
}
function readSessionModels(): Record<string, string> {
  try {
    const v = JSON.parse(localStorage.getItem(MODEL_SESSIONS_KEY) || "{}");
    return v && typeof v === "object" ? v as Record<string, string> : {};
  } catch { return {}; }
}
/* 该会话最后用过的模型 */
function recallModel(sid: string): string {
  const v = readSessionModels()[sid];
  return typeof v === "string" ? v : "";
}
/* 消息真正发出时记一笔，切回本会话时据此恢复 */
function rememberModel(sid: string, key: string) {
  if (!key) return;
  try {
    const map = readSessionModels();
    delete map[sid];   // 重新插到末尾：超量裁剪时丢的是最久没发消息的会话
    map[sid] = key;
    const keys = Object.keys(map);
    for (const k of keys.slice(0, Math.max(0, keys.length - MODEL_SESSIONS_MAX))) delete map[k];
    localStorage.setItem(MODEL_SESSIONS_KEY, JSON.stringify(map));
  } catch { /* 存储不可用只丢记忆，不影响发送 */ }
}

const SUGGESTIONS = [
  "拍一条 30 秒达人带货视频：节奏参考样本库的头部作品，人设用资产库里的",
  "我会传一个参考视频，帮我拆片入库，再照它的结构做一条新的",
  "参考 J030 工单的结构，换一个品重新做一版",
];

type LiveToolRun = import("@/components/AgentActivityCard").LiveToolRun;
type ShellTaskInfo = import("@/lib/toolReadable").ShellTaskInfo;

/* 精确匹配 @节点:<id> 令牌（不吞末尾句点/冒号，匹配与后端 _NODE_MENTION_RE 一致） */
const CANVAS_NODE_TOKEN_SPLIT_RE = /(@节点[:：]\s*[A-Za-z0-9](?:[A-Za-z0-9_.:-]{0,62}[A-Za-z0-9_-])?)/g;
const CANVAS_NODE_TOKEN_PARSE_RE = /^@节点[:：]\s*([A-Za-z0-9](?:[A-Za-z0-9_.:-]{0,62}[A-Za-z0-9_-])?)$/;

function extractMentionedCanvasNodeIds(text?: string): Set<string> {
  const out = new Set<string>();
  if (!text || !text.includes("@节点")) return out;
  for (const m of text.matchAll(CANVAS_NODE_TOKEN_SPLIT_RE)) {
    const parsed = m[1].match(CANVAS_NODE_TOKEN_PARSE_RE);
    if (parsed?.[1]) {
      out.add(parsed[1].replace(/[.:]+$/, ""));
    }
  }
  return out;
}

/* 用户消息里点到的工单（与后端 _extract_job_ids 同一口径）：
   明确写法（@工单:/工单路径）和机器号 vk-… 直接显示；裸短号 J210 只在会话已确认的
   工单列表里才显示，提示词里的示例编号（J01/J02/J03/J99）不会再变成工单 chip。 */
const EXPLICIT_JOB_REF_RE = /@工单\s*[:：]\s*(J\d[\w.\-]*|vk-\d{6}-\d{4}-[0-9a-f]{4}(?:-v\d+)?)|production\/jobs\/(?:[^/\s]+\/)?(J\d[\w.\-]*|vk-\d{6}-\d{4}-[0-9a-f]{4}(?:-v\d+)?)(?=\/)/g;
const VK_JOB_REF_RE = /(?:sample-)?vk-\d{6}-\d{4}-[0-9a-f]{4}(?:-v\d+)?/g;
const BARE_JOB_REF_RE = /(^|[^\w.\-])(J\d{3,}(?:[.\-]\w+)?)(?![\w\-])/g;

function userJobRefs(text: string, known: Set<string>): string[] {
  const src = text || "";
  const hits: { i: number; j: string }[] = [];
  const covered: [number, number][] = [];
  for (const m of src.matchAll(EXPLICIT_JOB_REF_RE)) {
    hits.push({ i: m.index!, j: m[1] || m[2] });
    covered.push([m.index!, m.index! + m[0].length]);
  }
  const coveredAt = (i: number) => covered.some(([a, b]) => i >= a && i < b);
  for (const m of src.matchAll(VK_JOB_REF_RE)) {
    if (!coveredAt(m.index!)) hits.push({ i: m.index!, j: m[0] });
  }
  for (const m of src.matchAll(BARE_JOB_REF_RE)) {
    const i = m.index! + m[1].length;
    if (!coveredAt(i) && known.has(m[2])) hits.push({ i, j: m[2] });
  }
  const out: string[] = [];
  for (const h of hits.sort((a, b) => a.i - b.i)) if (!out.includes(h.j)) out.push(h.j);
  return out;
}

function asCanvasIdArray(v: unknown): string[] | undefined {
  if (!Array.isArray(v)) return undefined;
  return v.filter((x): x is string => typeof x === "string" && x.length > 0);
}

function canvasNodeTypeIcon(type?: string): string {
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

function canvasNodeTypeShort(type?: string): string {
  switch (type) {
    case "image": return "图片";
    case "video": return "分镜";
    case "imported_film": return "成片";
    case "audio": return "音频";
    case "smart_film": return "智能成片";
    case "section": return "分区";
    default: return "节点";
  }
}

function canvasLiveToolLabel(name?: string): string {
  switch (name) {
    case "canvas_read": return "正在读取画布结构…";
    case "canvas_mutate": return "正在编排画布节点…";
    case "canvas_layout": return "正在自动排版画布…";
    case "canvas_generate": return "正在触发画布生成…";
    default: return "Agent 正在编排画布…";
  }
}

function CanvasNodeInlinePill({ id, cid }: { id: string; cid?: string | null }) {
  const entry = useCanvasNodeMeta(id, cid);
  const label = entry?.title || `@节点:${id}`;
  return (
    <button
      type="button"
      onClick={(ev) => {
        ev.stopPropagation();
        const activeCtx = bus.getCtxCanvasSnapshot();
        if (cid && activeCtx?.cid !== cid) {
          window.location.hash = hashPath("canvas", cid);
          return;
        }
        if (activeCtx) {
          bus.focusCanvasNode(id);
        }
      }}
      title={
        cid && bus.getCtxCanvasSnapshot()?.cid !== cid
          ? `打开所属画布（${cid}）查看节点 ${id}`
          : entry?.title
            ? `点击定位画布节点：${entry.title} (${id})`
            : `点击定位画布节点 ${id}`
      }
      className="mx-0.5 inline-flex max-w-[200px] items-center gap-1 rounded-full bg-card/85 px-2 py-0.5 align-baseline text-[11.5px] font-medium leading-[18px] text-accd ring-1 ring-inset ring-acc/20 transition hover:bg-acc hover:text-white"
    >
      <Icon name={canvasNodeTypeIcon(entry?.type)} size={10.5} className="shrink-0" />
      <span className="truncate">{label}</span>
    </button>
  );
}

function renderUserTextWithNodeRefs(text: string, cid?: string | null): React.ReactNode {
  if (!text.includes("@节点")) return text;
  const parts = text.split(CANVAS_NODE_TOKEN_SPLIT_RE);
  return parts.map((part, idx) => {
    const m = part.match(CANVAS_NODE_TOKEN_PARSE_RE);
    if (m) return <CanvasNodeInlinePill key={`${idx}-${m[1]}`} id={m[1]} cid={cid} />;
    return <Fragment key={idx}>{part}</Fragment>;
  });
}

function UserCanvasContextPills({ ids, text, cid }: { ids?: string[]; text?: string; cid?: string | null }) {
  if (!ids || ids.length === 0) return null;
  const mentioned = extractMentionedCanvasNodeIds(text);
  const remaining = ids.filter((id) => !mentioned.has(id));
  if (remaining.length === 0) return null;
  return (
    <div className="mb-1.5 flex flex-wrap gap-1">
      {remaining.map((id) => (
        <CanvasNodeInlinePill key={id} id={id} cid={cid} />
      ))}
    </div>
  );
}

interface SessionMeta { id: string; title: string; updated: string; live?: boolean; jobs?: string[]; last_job?: string | null; slot?: string; slot_status?: string; bwrap?: boolean; group?: string; user?: string | null; snippet?: string; pinned?: boolean; messages?: number; canvas_id?: string | null }
interface Ev {
  ts: number; type: string; text?: string; refs?: string[]; stop_reason?: string;
  canvas_context?: { cid?: string; selected_node_ids?: string[] };
  /* canvas_sync v1 实时协同事件（不落历史流，转发给 NodeCanvasView） */
  v?: number; cid?: string; base_rev?: number; op?: string; changes?: any;
  idempotency_key?: string;
  focus_node_ids?: string[]; statuses?: Record<string, string>;
  batch_id?: string; active?: boolean; fit?: string; replayed?: boolean;
  install_id?: string;
  attachments?: { name: string; path: string; kind: string }[];
  name?: string; args?: any; status?: string; result?: string; failed?: boolean; final?: boolean; settled?: boolean;
  task_id?: string; title?: string; job?: string; url?: string; kind?: string;
  shell_task_id?: string; shell_task?: ShellTaskInfo; handoff?: string; policy_block?: string; tool_stopped?: boolean;
  effective_timeout_ms?: number; tool_timed_out?: boolean;
  dl?: string; /* 成片下载规范名 <job>-<slug><后缀>（后端下发，a[download] 与 /media Content-Disposition 同名） */
  error?: string; thinking?: string;
  /* 思考来源：summary=网关 reasoning.summary 的可读摘要（展示用）；reasoning_content=原始思考通道；content=正文内嵌已剥出 */
  think_channel?: string;
  /* 本步网关只回了加密 reasoning（无明文/摘要）：内容不可读，只用于跨轮上下文回放，界面不提示 */
  reasoning_encrypted?: boolean;
  /* 模型侧拒答（finish_reason=refusal）：不是网络/空回复错误，不重试；正文给拒答理由与改法 */
  refusal?: boolean;
  local?: boolean; /* 前端本地错误气泡（ASR/附件/执行模式等客户端失败）：重跑上一轮无意义，不显「重试」按钮 */


  image?: string; image_v?: string; video?: string; video_v?: string;
  prompt_tokens?: number; completion_tokens?: number;
  cached_tokens?: number; /* 网关 prefix cache 命中量（usage.prompt_tokens_details.cached_tokens） */
  cache_write_tokens?: number; /* 缓存写（cache_creation）：按输入价的 cache write 倍率计费 */
  /* 本步花费：后端按模型单价估算（含缓存读写差异），前端只累加 */
  cost?: { model?: string; input_tokens: number; cache_read_tokens: number; cache_write_tokens: number;
    output_tokens: number; input_usd: number; cache_read_usd: number; cache_write_usd: number;
    output_usd: number; usd: number };


  summary?: string; tokens_before?: number; post_tokens?: number; kept_from_ts?: number;
  details?: { readFiles?: string[]; modifiedFiles?: string[] };
  summary_chars?: number;
  /* 本条回复实际调用的模型 id（如 qwen3.8-27b-uncensored，后端随 usage 落盘） */
  model?: string;
  /* 本步 LLM 耗时拆解（assistant 事件）：首 token / 推理总耗时 / 调用前间隙（工具执行+组装消息等非推理开销） */
  ttft_ms?: number; llm_ms?: number; overhead_ms?: number; startup_ms?: number;
  /* 单次工具调用耗时（tool done 事件；重复调用回放为 0） */
  dur_ms?: number;
  /* 工具（write/edit/bash）产出或修改的仓内文件路径清单（tool done 落盘） */
  files?: { path: string; op?: string }[];
  files_total?: number;
  files_truncated?: boolean;
  /* pi queue_update 事件（Steer/Follow Up 余量广播，不落盘）：全量两队列 */
  steering?: string[]; followUp?: string[];
  /* plan 事件 / delta(kind="plan") / tool(done) 附带快照与归属步骤 */
  rev?: number;
  explanation?: string;
  updated_at?: number;
  source?: string;
  steps?: PlanStep[];
  plan?: PlanState;
  plan_snapshot?: PlanState;
  plan_rev?: number;
  plan_step_id?: string | null;
  call_id?: string;
}



/* 路径取文件名（缩略图 alt/title 用） */
const baseName = (p: string) => p.split("/").pop() || p;

/* 文件扩展名标签（pi-web 式 chip）：.tsx→TSX / .json→JSON / 无扩展名→FILE */
const extTag = (p: string) => {
  const m = /\.([a-z0-9]{1,4})$/i.exec(p.split("/").pop() || "");
  return m ? m[1].toUpperCase() : "FILE";
};


/* 会话里点到的工单名：样本名 sample-<id> 只显示样本号（样本页就是工单页），
   跳转也按样本页走，不落到同名的生产工单 */
const jobLabel = (job: string | null | undefined) => (job && (sampleIdOf(job) || job)) || "";
const jobOpenTip = (job: string) => {
  const sample = sampleIdOf(job);
  return `${sample ? "样本" : "工单"} ${sample || job}（点击进${sample ? "样本页" : "工单页"}）`;
};

/* 会话相关工单下拉面板（工单徽标下方）：只列会话里记录的工单号。
   不拉 /api/jobs 全量快照——那是一次全目录扫描，点开要等好几秒，而这里只需要单号。 */
function JobListMenu({ open, sessionJobs, current, onPick }: {
  open: boolean; sessionJobs: string[]; current: string | null; onPick: (job: string) => void;
}) {
  /* 当前（last_job）置顶，其余按工单号倒序（新单在前）；纯前端计算，点开就是结果 */
  const list = useMemo(() => {
    const rows = [...new Set(sessionJobs.filter(Boolean))];
    rows.sort((a, b) => b.localeCompare(a));
    const ci = current ? rows.indexOf(current) : -1;
    if (ci > 0) { const [c] = rows.splice(ci, 1); rows.unshift(c); }
    return rows;
  }, [sessionJobs, current]);

  if (!open) return null;
  return (
    <div className="absolute right-0 top-full z-50 w-[340px] max-w-[86vw] pt-1.5">
      <div className="flex max-h-[min(420px,64vh)] flex-col overflow-hidden rounded-xl border border-line bg-card shadow-pop">
        <div className="min-h-0 flex-1 overflow-auto p-1.5">
          {list.length === 0 && (
            <div className="px-2 py-5 text-center text-[12px] text-ink4">本会话暂无关联工单</div>
          )}
          {list.map((job) => {
            const isCur = job === current;
            return (
              <button key={job} onClick={() => onPick(job)}
                title={jobOpenTip(job)}
                className={`flex w-full items-center gap-1.5 rounded-lg px-2 py-1.5 text-left transition hover:bg-raise ${isCur ? "bg-acc/10" : ""}`}>
                <span className={`min-w-0 flex-1 truncate font-mono text-[12px] ${isCur ? "text-acc" : "text-ink2"}`}>{jobLabel(job)}</span>
                {sampleIdOf(job) && <span className="shrink-0 rounded bg-raise px-1 py-px text-[10px] text-ink4">样本</span>}
                {isCur && <span className="shrink-0 rounded bg-acc/10 px-1 py-px text-[10px] text-acc">当前</span>}
              </button>
            );
          })}
        </div>
        <div className="border-t border-line px-2.5 py-1.5 text-[10.5px] text-ink4">
          本会话相关 {list.length} 个工单
        </div>
      </div>
    </div>
  );
}


function JobEntry({ boundJob, boundJobs, onOpenJob }: {
  boundJob: string | null; boundJobs: string[]; onOpenJob: (j: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const pick = useCallback((j: string) => { setOpen(false); onOpenJob(j); }, [onOpenJob]);
  return (
    <div className="relative shrink-0">
      {open && <div className="fixed inset-0 z-40" onClick={() => setOpen(false)} />}
      <Button variant="secondary" size="sm" icon="film" className="shrink-0"
        title={`${boundJob ? jobOpenTip(boundJob) : "会话相关工单"}${boundJobs.length > 1 ? ` · 共 ${boundJobs.length} 单` : ""}（点击展开，选一个跳转）`}
        onClick={() => setOpen((v) => !v)}>
        <span className="max-w-[150px] max-sm:max-w-[148px] max-sm:text-[10px] truncate font-mono">{jobLabel(boundJob)}</span>
        {boundJobs.length > 1 && <span className="shrink-0 text-[10px] text-ink4">+{boundJobs.length - 1}</span>}
      </Button>
      <JobListMenu open={open} sessionJobs={boundJobs} current={boundJob} onPick={pick} />
    </div>
  );
}

/* 正文是否真的可读：历史里可能残留「只有零宽占位符」的 assistant 消息（服务端给纯工具调用轮的占位），
   它们不该当正文渲染，也不该算作本轮最终回复 */
const hasBody = (t?: string | null) =>
  !!t && t.replace(/[\u200b\u200c\u200d\u2060\ufeff]/g, "").trim().length > 0;


/* 失败行：默认只占一行（归类 · 原因 · 状态），点开才看原始报错和下一步该做什么。
   只有「这一轮真的停在这里」的失败才出行——已继续的失败不进对话流。 */
function FailureRow({ info, text, count, status, onRetry }: {
  info: ChatFailure; text: string; count: number; status: string; onRetry?: () => void;
}) {
  const [open, setOpen] = useState(false);
  return (
    <div className="rounded-xl border border-bad/25 bg-bads px-3 py-2">
      <div className="flex items-center gap-2">
        <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open}
          title={open ? "收起报错原文" : "展开报错原文"}
          className="flex min-w-0 flex-1 items-center gap-2 text-left">
          <Icon name="alert" size={13} className="shrink-0 text-bad" />
          <span className="shrink-0 text-[12px] font-medium text-badd">{info.label}</span>
          <span className="min-w-0 flex-1 truncate text-[12px] text-ink3">{info.brief}</span>
          {count > 1 && <span className="shrink-0 rounded bg-press px-1 font-mono text-[10.5px] text-ink4">×{count}</span>}
          <span className="shrink-0 whitespace-nowrap text-[11px] text-badd/85">{status}</span>
          <Icon name="chevron" size={11} className={`shrink-0 text-ink4 transition-transform ${open ? "rotate-180" : ""}`} />
        </button>
        {onRetry && (
          <Button variant="secondary" size="sm" icon="replay" onClick={onRetry}>重试</Button>
        )}
      </div>
      {open && (
        <div className="mt-2 space-y-1.5 border-t border-line/70 pt-2">
          <div className="max-h-40 overflow-auto whitespace-pre-wrap break-words font-mono text-[11px] leading-5 text-ink3">
            {text || info.brief}
          </div>
          <div className="text-[11px] leading-5 text-ink4">{info.hint}</div>
        </div>
      )}
    </div>
  );
}


const fmtTokPi = (n: number) =>
  n < 1000 ? String(n)
  : n < 10000 ? `${(n / 1000).toFixed(1)}k`
  : n < 1e6 ? `${Math.round(n / 1000)}k`
  : n < 1e7 ? `${(n / 1e6).toFixed(1)}M`
  : `${Math.round(n / 1e6)}M`;

/* 精确计数（千分位）：缓存明细要看得出「新增 282」这种差别，不能用 k 取整 */
const fmtTokExact = (n: number) => n.toLocaleString("en-US");

/* 估算花费：小于 1 美元看三位小数，避免每次都显示 $0.00 */
const fmtUsd = (n: number) => (n >= 1 ? `$${n.toFixed(2)}` : `$${n.toFixed(3)}`);

/* 耗时缩写：830→830ms，1200→1.20s，83000→83.0s */
const fmtDur = (ms?: number | null) =>
  ms == null ? "" : ms >= 10000 ? `${(ms / 1000).toFixed(1)}s` : ms >= 1000 ? `${(ms / 1000).toFixed(2)}s` : `${ms}ms`;

/* 轮次请求被拒（后端 4xx/5xx，消息里已带 {"detail"} 正文）时直出后端原文，
   不拿通用「请检查后端服务」盖掉具体原因（如「该会话正在其他实例执行」）。 */
function turnFailText(e: unknown): string {
  const msg = String((e as { message?: unknown })?.message ?? e);
  const m = /^(\d{3})\s+([\s\S]+)$/.exec(msg);
  if (m) return `本轮没有开始（HTTP ${m[1]}）：${m[2]}。这条消息还留在输入框，可直接改后重发`;
  return `发送失败：${msg}。请检查后端服务后重新发送这条消息。`;
}



function CompactionDivider({ e }: { e: Ev }) {
  const [open, setOpen] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  return (
    <div>
      <div className="relative my-3 flex items-center gap-3">
        <div className="h-px flex-1 bg-line2" />
        <button ref={trigger} type="button" aria-haspopup="dialog" onClick={() => setOpen(true)}
          className="flex max-w-full items-center gap-1.5 rounded-md border border-line2 bg-card px-2.5 py-1 text-[11px] leading-none text-ink4 transition hover:bg-raise hover:text-ink2"
          title="点击查看上下文摘要">
          <Icon name="shrink" size={12} className="shrink-0" />
          <span className="shrink-0">上下文已压缩</span>
          <Icon name="chevron" size={11} className="shrink-0 rotate-[-90deg]" />
        </button>
        <div className="h-px flex-1 bg-line2" />
      </div>
      {open && (
        <Modal title="上下文压缩摘要"
          subtitle={e.tokens_before != null && e.post_tokens != null
            ? `上下文估算 · ${e.tokens_before.toLocaleString()} → ${e.post_tokens.toLocaleString()} tokens` : undefined}
          onClose={() => { setOpen(false); trigger.current?.focus(); }}>
          <pre tabIndex={0} autoFocus className="whitespace-pre-wrap [overflow-wrap:anywhere] rounded-lg border border-line bg-raise/50 p-3 font-mono text-[12px] leading-relaxed text-ink2">{e.summary}</pre>
        </Modal>
      )}
    </div>
  );
}

/* 轻文字行动按钮：与 复制/编辑/查看日志 同款 house style（11px 灰字，hover 浅底） */
const subtleAct =
  "inline-flex h-6 shrink-0 items-center gap-1 rounded-md px-1.5 text-[11px] leading-none text-ink4 transition hover:bg-raise hover:text-ink2";


const DESIGN_MD_RE = DESIGN_FILE_RE;
export function designJobOf(e: Ev): string | null {
  if (e.type !== "tool" || (e.name !== "write" && e.name !== "edit")) return null;
  if (isToolFailed(e)) return null;
  const p = (e.args || {}).path || (e.args || {}).file;
  const m = typeof p === "string" ? DESIGN_MD_RE.exec(p) : null;
  return m ? m[1] : null;
}

/* 事件流里的工单号清单（设计稿写入 + product:job）：自动开单基线用 */
function collectDesignJobs(evs: Ev[]): string[] {
  const out: string[] = [];
  for (const e of evs) {
    const dj = designJobOf(e);
    if (dj) out.push(dj);
    if (e.type === "product" && e.kind === "job" && e.job) out.push(e.job);
  }
  return out;
}

/* 工单设计卡：左缘与工具行同轴（38px）；展开=拉 /api/jobs/{job}/design 内联渲染
   Markdown（失败回退事件自带的 write 正文）；「打开工单」切画布 */
function JobDesignCard({ e, job, onOpenJob, onOpenFile, onOpenUrl, jobBases }: {
  e: Ev; job: string; onOpenJob: (job: string) => void; onOpenFile?: (file: string) => void; onOpenUrl?: (url: string, label?: string) => void; jobBases?: string[];
}) {
  const [open, setOpen] = useState(false);
  const [content, setContent] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const fname = String((e.args || {}).path || "").split("/").pop() || "DESIGN.md";
  const toggle = async () => {
    const next = !open;
    setOpen(next);
    if (next && content == null && !loading) {
      setLoading(true);
      try {
        const d = await api<{ path: string; content: string }>(`/api/jobs/${job}/design`);
        setContent(d.content);
      } catch {
        setContent(typeof (e.args || {}).content === "string" ? (e.args || {}).content : "");
      } finally { setLoading(false); }
    }
  };
  return (
    <div className="pl-[38px]">
      <div className="max-w-[560px] overflow-hidden rounded-xl border border-line bg-card shadow-card">
        <div className="flex items-center gap-2 px-3 py-2">
          <Icon name="doc" size={14} className="text-violet" />
          <span className="min-w-0 flex-1 truncate text-[13px] font-medium text-ink">
            工单设计稿 <span className="font-mono text-[12px] text-ink4">{job}</span>
          </span>
          <span className="shrink-0 text-[11px] text-ink4">{e.name === "write" ? "已写入" : "已修改"} {fname}</span>
          <button onClick={toggle} className={subtleAct}>
            <Icon name={open ? "chevron" : "forward"} size={12}
              className={`transition-transform ${open ? "rotate-180" : ""}`} />
            <span>{open ? "收起" : "展开"}</span>
          </button>
          <button onClick={() => onOpenJob(job)}
            className="inline-flex h-6 shrink-0 items-center gap-1 rounded-md bg-accs px-1.5 text-[11px] leading-none text-accd transition hover:bg-acc hover:text-white">
            打开工单<Icon name="forward" size={12} />
          </button>
        </div>
        {open && (
          <div className="max-h-[420px] overflow-auto border-t border-line bg-bg/50 p-3.5">
            {loading ? (
              <div className="flex items-center gap-2 px-1 py-2 text-[12px] text-ink4"><Spinner size={13} />加载设计稿…</div>
            ) : content ? (
              <Markdown text={content} onOpenFile={onOpenFile} onOpenUrl={onOpenUrl} jobBases={jobBases} />
            ) : (
              <div className="px-1 py-2 text-[12px] text-ink4">暂时读不到内容（工单目录还没落盘？）——点「打开工单」看实时状态</div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

/* 网页交付物卡片：写/改出 .html/.htm 时在轮次末外露，支持内嵌静态沙箱预览、大屏预览与全屏查看 */
function HtmlDeliverableCard({
  path,
  op,
  jobBases,
  onOpenFile,
  onOpenJob,
  liveNew,
}: {
  path: string;
  op: string;
  jobBases: string[];
  onOpenFile: (file: string, fullscreen?: boolean) => void;
  onOpenJob: (job: string) => void;
  liveNew?: boolean;
}) {
  const [resolvedPath, setResolvedPath] = useState(path);
  const [inlineOpen, setInlineOpen] = useState(false);
  const [htmlText, setHtmlText] = useState<string | null>(null);
  const [htmlBase, setHtmlBase] = useState<string | undefined>();
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState("");
  const [blobUrl, setBlobUrl] = useState("");
  const basesKey = jobBases.join("\0");

  useEffect(() => {
    setResolvedPath(path);
    setInlineOpen(false);
    setHtmlText(null);
    setHtmlBase(undefined);
    setErr("");
    let alive = true;
    probeFile(path, jobBases).then((r) => {
      if (alive && r) setResolvedPath(r);
    });
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, basesKey]);

  useEffect(() => {
    if (!inlineOpen || htmlText == null) {
      setBlobUrl("");
      return;
    }
    const body = buildPreviewDocument(htmlText, { baseUrl: htmlBase, mode: "static" });
    const u = URL.createObjectURL(new Blob([body], { type: "text/html" }));
    setBlobUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [inlineOpen, htmlText, htmlBase]);

  const loadInline = async () => {
    setLoading(true);
    setErr("");
    try {
      const loaded = await loadLocalHtmlSource({ filePath: resolvedPath || path, jobBases });
      if (loaded.resolvedPath && loaded.resolvedPath !== resolvedPath) setResolvedPath(loaded.resolvedPath);
      setHtmlBase(loaded.baseUrl);
      setHtmlText(loaded.content);
    } catch (e: any) {
      setErr(e?.message || String(e));
    } finally {
      setLoading(false);
    }
  };

  const toggleInline = () => {
    const next = !inlineOpen;
    setInlineOpen(next);
    if (next && htmlText == null && !loading) void loadInline();
  };

  const jobId = extractJobFromHtmlPath(resolvedPath);
  const docTitle = htmlText ? extractHtmlTitle(htmlText) : null;
  const opText = op === "write" ? "已写入" : op === "deliver" ? "已生成" : op === "edit" ? "已更新" : "已产出";

  return (
    <div className={`pl-[38px] ${liveNew ? "chat-step-breathe" : ""}`}>
      <div className="w-full max-w-[560px] overflow-hidden rounded-2xl border border-line bg-card shadow-card transition hover:shadow-lift">
        <div className="flex items-center gap-2.5 px-3.5 py-2.5">
          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-accs text-accd">
            <Icon name="globe" size={15} />
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-1.5">
              <span className="truncate text-[13px] font-semibold tracking-[-0.01em] text-ink" title={docTitle || baseName(resolvedPath)}>
                {docTitle || baseName(resolvedPath)}
              </span>
              <Tag tone="info">网页交付物</Tag>
            </div>
            <div className="select-text cursor-text truncate font-mono text-[10.5px] leading-4 text-ink4" title={resolvedPath}>
              {opText} · {resolvedPath}
            </div>
          </div>
          <button type="button" onClick={toggleInline} className={subtleAct}>
            <Icon name="chevron" size={12} className={`transition-transform duration-150 ${inlineOpen ? "rotate-180" : ""}`} />
            <span>{inlineOpen ? "收起" : "内嵌预览"}</span>
          </button>
        </div>

        {inlineOpen && (
          <div className="border-t border-line bg-bg/50">
            {loading ? (
              <div className="flex items-center gap-2 px-4 py-6 text-[12px] text-ink4">
                <DelayedSpinner size={14} />正在载入网页预览…
              </div>
            ) : err ? (
              <div className="p-3">
                <ErrorBox text={`网页预览加载失败：${err}`} onRetry={() => void loadInline()} />
              </div>
            ) : blobUrl ? (
              <iframe
                src={blobUrl}
                sandbox=""
                referrerPolicy="no-referrer"
                title={docTitle || baseName(resolvedPath)}
                className="block h-[340px] w-full border-0 bg-white"
              />
            ) : null}
          </div>
        )}

        <div className="flex flex-wrap items-center gap-1 border-t border-line bg-sidebar/40 px-2.5 py-2">
          <button type="button" onClick={() => onOpenFile(resolvedPath)}
            className="inline-flex h-6 shrink-0 items-center gap-1 rounded-md bg-accs px-2 text-[11px] font-medium leading-none text-accd transition hover:bg-acc hover:text-white">
            <Icon name="panel" size={12} /><span>大屏预览</span>
          </button>
          <button type="button" onClick={() => onOpenFile(resolvedPath, true)} className={subtleAct}>
            <Icon name="expand" size={11.5} /><span>全屏</span>
          </button>
          <a href={mediaUrl(resolvedPath)} download className={subtleAct}>
            <Icon name="download" size={12} /><span>下载</span>
          </a>
          <CopyButton text={resolvedPath} label="复制路径" />
          <span className="flex-1" />
          {jobId && (
            <button type="button" onClick={() => onOpenJob(jobId)} className={subtleAct}>
              <span>打开工单</span><Icon name="forward" size={12} />
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

/* 历史会话或 bash 产出的 .html 未带 tool.files 时，从助手正文引用探测存在文件并补挂网页交付卡 */
function TurnMentionedHtmlCards({
  text,
  excludePaths,
  jobBases,
  maxCount,
  onOpenFile,
  onOpenJob,
  liveNew,
}: {
  text: string;
  excludePaths: string[];
  jobBases: string[];
  maxCount: number;
  onOpenFile: (file: string, fullscreen?: boolean) => void;
  onOpenJob: (job: string) => void;
  liveNew?: boolean;
}) {
  const candidates = useMemo(() => extractMessageHtmlPaths(text), [text]);
  const basesKey = jobBases.join("\0");
  const excludeKey = excludePaths.join("\0");
  const excludeSet = useMemo(() => new Set(excludePaths.map(normalizeRepoRelPath)), [excludeKey]);
  const [hits, setHits] = useState<string[]>([]);

  useEffect(() => {
    if (!candidates.length || maxCount <= 0) {
      setHits([]);
      return;
    }
    let alive = true;
    Promise.all(candidates.map((c) => probeFile(c, jobBases))).then((res) => {
      if (!alive) return;
      const out: string[] = [];
      const seen = new Set<string>();
      res.forEach((r, idx) => {
        if (!r) return;
        const candNorm = normalizeRepoRelPath(candidates[idx]);
        const norm = normalizeRepoRelPath(r);
        if (excludeSet.has(candNorm) || excludeSet.has(norm) || seen.has(norm)) return;
        seen.add(norm);
        out.push(norm);
      });
      setHits(out.slice(0, maxCount));
    });
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [candidates, basesKey, excludeKey, maxCount]);

  if (!hits.length) return null;
  return (
    <>
      {hits.map((p) => (
        <HtmlDeliverableCard
          key={`mention-html-${p}`}
          path={p}
          op="deliver"
          jobBases={jobBases}
          onOpenFile={onOpenFile}
          onOpenJob={onOpenJob}
          liveNew={liveNew}
        />
      ))}
    </>
  );
}

/* 已发布网页 / 站内链接型 HTML 交付卡：对齐本地网页交付物视觉层级，支持卡片内折叠预览与大屏/全屏开启 */
function PublishedWebDeliverableCard({
  desc,
  title,
  jobBases,
  onOpenUrl,
}: {
  desc: UrlDescriptor;
  title: string;
  jobBases?: string[];
  onOpenUrl: (url: string, title?: string, fullscreen?: boolean) => void;
}) {
  const isStudioHtml = desc.kind === "studio-media" && desc.mediaKind === "html";
  const canPreview = desc.embeddable && !desc.mixedContentBlocked;
  const [inlineOpen, setInlineOpen] = useState(false);
  const [frameLoaded, setFrameLoaded] = useState(false);
  const [htmlText, setHtmlText] = useState<string | null>(null);
  const [htmlBase, setHtmlBase] = useState<string | undefined>();
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState("");
  const [blobUrl, setBlobUrl] = useState("");

  useEffect(() => {
    setInlineOpen(false);
    setFrameLoaded(false);
    setHtmlText(null);
    setHtmlBase(undefined);
    setErr("");
    setBlobUrl("");
  }, [desc.url]);

  useEffect(() => {
    if (!inlineOpen || isStudioHtml || htmlText != null || !canPreview) return;
    setFrameLoaded(false);
    const tm = window.setTimeout(() => setFrameLoaded(true), 2200);
    return () => window.clearTimeout(tm);
  }, [inlineOpen, isStudioHtml, htmlText, canPreview, desc.url]);

  useEffect(() => {
    if (!inlineOpen || !isStudioHtml || htmlText == null) {
      setBlobUrl("");
      return;
    }
    const body = buildPreviewDocument(htmlText, { baseUrl: htmlBase, mode: "static" });
    const u = URL.createObjectURL(new Blob([body], { type: "text/html" }));
    setBlobUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [inlineOpen, isStudioHtml, htmlText, htmlBase]);

  const loadStaticMediaHtml = async () => {
    setLoading(true);
    setErr("");
    try {
      const loaded = await loadLocalHtmlSource({
        filePath: desc.mediaFile,
        directUrl: desc.url,
        jobBases,
      });
      setHtmlBase(loaded.baseUrl);
      setHtmlText(loaded.content);
    } catch (e: any) {
      setErr(e?.message || String(e));
    } finally {
      setLoading(false);
    }
  };

  const toggleInline = () => {
    const next = !inlineOpen;
    setInlineOpen(next);
    if (next && isStudioHtml && htmlText == null && !loading) void loadStaticMediaHtml();
  };

  const docTitle = htmlText ? extractHtmlTitle(htmlText) : null;
  const displayTitle = docTitle || title;

  return (
    <div className="w-full overflow-hidden rounded-2xl border border-line bg-card shadow-card transition duration-150 hover:border-line2 hover:shadow-lift">
      <div className="flex items-center gap-2.5 px-3.5 py-2.5">
        <span className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-xl ${
          desc.badgeTone === "ok" ? "bg-oks text-okd" : "bg-accs text-accd"
        }`}>
          <Icon name="globe" size={15} />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5">
            <span className="select-text cursor-text truncate text-[13px] font-semibold tracking-[-0.01em] text-ink" title={displayTitle}>
              {displayTitle}
            </span>
            <Tag tone={desc.badgeTone}>{desc.badgeLabel}</Tag>
          </div>
          <div className="select-text cursor-text truncate font-mono text-[10.5px] leading-4 text-ink4" title={desc.url}>
            {desc.displayPath}
          </div>
        </div>
        {canPreview && (
          <button type="button" onClick={toggleInline} className={subtleAct}>
            <Icon name="chevron" size={12} className={`transition-transform duration-150 ${inlineOpen ? "rotate-180" : ""}`} />
            <span>{inlineOpen ? "收起" : "内嵌预览"}</span>
          </button>
        )}
      </div>

      {inlineOpen && canPreview && (
        <div className="border-t border-line bg-bg/50">
          {isStudioHtml ? (
            loading ? (
              <div className="flex items-center gap-2 px-4 py-6 text-[12px] text-ink4">
                <DelayedSpinner size={14} />正在载入网页预览…
              </div>
            ) : err ? (
              <div className="p-3">
                <ErrorBox text={`网页预览加载失败：${err}`} onRetry={() => void loadStaticMediaHtml()} />
              </div>
            ) : blobUrl ? (
              <iframe
                src={blobUrl}
                sandbox=""
                referrerPolicy="no-referrer"
                title={displayTitle}
                className="block h-[340px] w-full border-0 bg-white"
              />
            ) : null
          ) : (
            <div className="relative h-[340px] w-full bg-white">
              {!frameLoaded && (
                <div className="pointer-events-none absolute inset-x-0 top-0 z-10 flex items-center gap-2 border-b border-line bg-card/90 px-3 py-1.5 text-[11px] text-ink3 backdrop-blur-sm">
                  <DelayedSpinner size={12} />正在连接 {desc.host}…
                </div>
              )}
              <iframe
                src={desc.url}
                sandbox="allow-scripts allow-same-origin allow-forms allow-modals allow-downloads allow-popups allow-popups-to-escape-sandbox"
                referrerPolicy="strict-origin-when-cross-origin"
                allow="fullscreen; clipboard-write"
                onLoad={() => setFrameLoaded(true)}
                title={displayTitle}
                className="block h-full w-full border-0 bg-white"
              />
            </div>
          )}
        </div>
      )}

      <div className="flex flex-wrap items-center gap-1 border-t border-line bg-sidebar/40 px-2.5 py-2">
        {canPreview ? (
          <>
            <button type="button" onClick={() => onOpenUrl(desc.url, displayTitle, false)}
              className="inline-flex h-6 shrink-0 items-center gap-1 rounded-md bg-accs px-2 text-[11px] font-medium leading-none text-accd transition hover:bg-acc hover:text-white">
              <Icon name="panel" size={12} /><span>大屏预览</span>
            </button>
            <button type="button" onClick={() => onOpenUrl(desc.url, displayTitle, true)} className={subtleAct}>
              <Icon name="expand" size={11.5} /><span>全屏</span>
            </button>
          </>
        ) : !isStudioHtml ? (
          <a href={desc.url} target="_blank" rel="noreferrer" title="在新标签页打开"
            className="inline-flex h-6 shrink-0 items-center gap-1 rounded-md bg-accs px-2 text-[11px] font-medium leading-none text-accd transition hover:bg-acc hover:text-white">
            <span>打开链接</span><Icon name="external" size={11.5} />
          </a>
        ) : null}
        {isStudioHtml ? (
          <a href={desc.url} download className={subtleAct}>
            <Icon name="download" size={12} /><span>下载</span>
          </a>
        ) : canPreview ? (
          <a href={desc.url} target="_blank" rel="noreferrer" title="在新标签页打开" className={subtleAct}>
            <Icon name="external" size={11.5} /><span>新标签</span>
          </a>
        ) : null}
        <CopyButton text={desc.url} label="复制链接" />
      </div>
    </div>
  );
}

/* 助手回复中的链接交付卡：已发布网页出展示大卡，其余链接保留紧凑卡片 */
function AssistantLinkCards({
  text,
  skipUrls,
  skipFiles,
  jobBases,
  onOpenUrl,
  onNavigateHash,
}: {
  text: string;
  skipUrls?: Set<string>;
  skipFiles?: Set<string>;
  jobBases?: string[];
  onOpenUrl: (url: string, title?: string, fullscreen?: boolean) => void;
  onNavigateHash: (hash: string) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const cards = useMemo(() => {
    const extracted = extractMessageLinks(text);
    if (!extracted.length) return [];
    return extracted
      .filter((item) => !skipUrls?.has(item.url))
      .map((item) => {
        const desc = classifyUrl(item.url);
        const title = item.label && item.label !== item.url && !/^https?:\/\//i.test(item.label)
          ? item.label
          : desc.titleHint;
        return { item, desc, title };
      })
      .filter(({ desc }) => !(desc.kind === "studio-media" && desc.mediaFile && skipFiles?.has(normalizeRepoRelPath(desc.mediaFile))));
  }, [text, skipUrls, skipFiles]);

  if (!cards.length) return null;
  const shown = expanded ? cards : cards.slice(0, 3);

  return (
    <div className="mt-2.5 max-w-[560px] space-y-2">
      {shown.map(({ desc, title }) => {
        if (desc.kind === "published-web" || (desc.kind === "studio-media" && desc.mediaKind === "html")) {
          return <PublishedWebDeliverableCard key={desc.url} desc={desc} title={title} jobBases={jobBases} onOpenUrl={onOpenUrl} />;
        }
        const canPreview = desc.kind !== "studio-hash" && desc.embeddable && !desc.mixedContentBlocked;
        return (
          <div key={desc.url}
            className="flex items-center gap-2.5 rounded-2xl border border-line bg-card px-3 py-2 shadow-card transition duration-150 hover:border-line2 hover:shadow-lift">
            <span className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-xl ${
              desc.badgeTone === "ok" ? "bg-oks text-okd"
                : desc.badgeTone === "info" ? "bg-accs text-accd"
                : "bg-raise text-ink3"
            }`}>
              <Icon name={desc.icon} size={15} />
            </span>
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-1.5">
                <span className="select-text cursor-text truncate text-[12.5px] font-semibold tracking-[-0.01em] text-ink" title={title}>
                  {title}
                </span>
                <Tag tone={desc.badgeTone}>{desc.badgeLabel}</Tag>
              </div>
              <div className="select-text cursor-text truncate font-mono text-[10.5px] leading-4 text-ink4" title={desc.url}>
                {desc.displayPath}
              </div>
            </div>
            <div className="flex shrink-0 items-center gap-1">
              {desc.kind === "studio-hash" && desc.hashRoute ? (
                <button type="button" onClick={() => onNavigateHash(desc.hashRoute!)}
                  className="inline-flex h-6 shrink-0 items-center gap-1 rounded-md bg-accs px-2 text-[11px] font-medium leading-none text-accd transition hover:bg-acc hover:text-white">
                  <span>打开</span><Icon name="forward" size={11.5} />
                </button>
              ) : canPreview ? (
                <>
                  <button type="button" onClick={() => onOpenUrl(desc.url, title)}
                    className="inline-flex h-6 shrink-0 items-center gap-1 rounded-md bg-accs px-2 text-[11px] font-medium leading-none text-accd transition hover:bg-acc hover:text-white">
                    <Icon name={desc.icon} size={11.5} /><span>预览</span>
                  </button>
                  <a href={desc.url} target="_blank" rel="noreferrer" title="在新标签页打开" className={subtleAct}>
                    <Icon name="external" size={11.5} /><span className="hidden sm:inline">新标签</span>
                  </a>
                </>
              ) : (
                <a href={desc.url} target="_blank" rel="noreferrer" title="在新标签页打开"
                  className="inline-flex h-6 shrink-0 items-center gap-1 rounded-md bg-accs px-2 text-[11px] font-medium leading-none text-accd transition hover:bg-acc hover:text-white">
                  <span>打开链接</span><Icon name="external" size={11.5} />
                </a>
              )}
              <CopyButton text={desc.url} label="复制链接" />
            </div>
          </div>
        );
      })}
      {cards.length > 3 && !expanded && (
        <button type="button" onClick={() => setExpanded(true)}
          className="inline-flex items-center gap-1 rounded-full border border-line bg-card px-2.5 py-1 text-[11px] font-medium text-ink3 transition hover:bg-raise hover:text-ink">
          <span>展开其余 {cards.length - 3} 个链接</span>
          <Icon name="chevron" size={11} />
        </button>
      )}
    </div>
  );
}

/* 本轮改动文件卡：仅默认展示网页/关键文档画布/主素材，脚本、配置、切帧与附属静态资源折叠按需展开 */
function TurnFilesCard({
  files,
  extraCount = 0,
  truncated = false,
  onOpenFile,
  liveNew,
}: {
  files: [string, string][];
  extraCount?: number;
  truncated?: boolean;
  onOpenFile: (file: string) => void;
  liveNew?: boolean;
}) {
  const [showAll, setShowAll] = useState(false);
  const { primary, rest, kindOf } = useMemo(() => partitionTurnFiles(files), [files]);
  const extra = Math.max(0, extraCount);
  const hiddenTotal = rest.length + extra;
  const totalCount = files.length + extra;

  const badgeTone = (cat: TurnFileCategory | undefined, secondary: boolean) => {
    if (secondary) return "bg-raise text-ink4";
    if (cat === "web") return "bg-accs text-accd";
    if (cat === "media") return "bg-oks text-okd";
    if (cat === "key") return "bg-raise text-ink3";
    return "bg-raise text-ink4";
  };

  const renderChip = ([p, op]: [string, string], secondary: boolean) => (
    <button
      key={p}
      type="button"
      onClick={() => onOpenFile(p)}
      title={`${op === "write" ? "写入" : op === "edit" ? "修改" : "产出"}：${p}（点击右侧栏打开）`}
      className={`inline-flex max-w-full items-center gap-1.5 rounded-lg border px-2 py-1 text-left font-mono text-[11px] transition ${
        secondary
          ? "border-line/80 bg-card/75 text-ink3 hover:border-acc/40 hover:bg-card hover:text-ink2"
          : "border-line bg-card text-ink2 hover:border-acc/50 hover:bg-raise"
      }`}
    >
      <span className={`shrink-0 rounded px-1 font-mono text-[9px] uppercase leading-[14px] ${badgeTone(kindOf[p], secondary)}`}>
        {extTag(p)}
      </span>
      <span className="max-w-[220px] truncate">{baseName(p)}</span>
    </button>
  );

  return (
    <div className={`pl-[38px] ${liveNew ? "chat-step-breathe" : ""}`}>
      <div className="w-full max-w-[560px] rounded-xl border border-line bg-bg/50 px-3 py-2">
        <div className="mb-1.5 flex items-center gap-1.5 text-[11px] leading-4 text-ink4">
          <Icon name="doc" size={12} className="shrink-0" />
          <span>{hiddenTotal > 0 ? `本轮关键文件 · ${primary.length}` : `本轮写入/修改文件 · ${primary.length}`}</span>
          {hiddenTotal > 0 && (
            <button
              type="button"
              onClick={() => setShowAll((v) => !v)}
              aria-expanded={showAll}
              title={showAll ? "收起过程与附属文件" : "展开查看所有改动文件"}
              className="ml-auto inline-flex items-center gap-1 rounded px-1 py-0.5 font-mono text-[10.5px] text-ink4 transition hover:bg-raise hover:text-ink2"
            >
              <span>共 {totalCount}{truncated && extra === 0 ? "+" : ""} 个改动</span>
              <Icon name="chevron" size={10} className={`transition-transform duration-150 ${showAll ? "rotate-180" : ""}`} />
            </button>
          )}
        </div>
        <div className="flex flex-wrap gap-1.5">
          {primary.map((item) => renderChip(item, false))}
          {hiddenTotal > 0 && !showAll && (
            <button
              type="button"
              onClick={() => setShowAll(true)}
              title={rest.length
                ? `过程/附属文件：${rest.slice(0, 8).map(([p]) => baseName(p)).join("、")}${rest.length > 8 ? " 等" : ""}`
                : "查看省略文件说明"}
              className="inline-flex items-center gap-1 rounded-lg border border-dashed border-line2 px-2 py-1 text-[11px] text-ink4 transition hover:border-acc/40 hover:bg-card hover:text-ink2"
            >
              <span>+ 其余 {hiddenTotal} 个过程文件</span>
              <Icon name="chevron" size={10} />
            </button>
          )}
        </div>
        {showAll && hiddenTotal > 0 && (
          <div className="chat-subpanel-in mt-2 border-t border-line pt-2">
            <div className="mb-1.5 flex items-center justify-between text-[10.5px] leading-4 text-ink4">
              <span>过程与附属文件 · {rest.length}</span>
              <button
                type="button"
                onClick={() => setShowAll(false)}
                className="inline-flex items-center gap-0.5 rounded px-1 py-0.5 text-ink4 transition hover:bg-raise hover:text-ink2"
              >
                <span>收起</span>
                <Icon name="chevron" size={10} className="rotate-180" />
              </button>
            </div>
            {rest.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {rest.map((item) => renderChip(item, true))}
              </div>
            )}
            {(extra > 0 || truncated) && (
              <div className="mt-1.5 text-[10.5px] leading-4 text-ink4">
                {extra > 0
                  ? `另有 ${extra} 个底层附属资源未逐一列出（已优先保留主网页与关键产物）`
                  : "部分底层附属资源已按扫描上限省略（已优先保留主网页与关键产物）"}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

/* 事件流只装已落定的内容：工具的 running 事件是服务端的重启识别碎片（不落盘就不能
   识别重启），执行中的那条由流式面板的直播行承载——两边都算会出现同一条命令两遍。 */
const settledEvents = (list: Ev[]) =>
  list.filter((e) => !(e.type === "tool" && e.status === "running"));


/* ── 60fps 自适应流式打字步进器：把模型大块到达的 thinking / text delta 匀成丝滑流动，
   切会话或清流时立刻归零，绝不残留旧字符 ── */
function useFluidText(target: string, active: boolean): string {
  const [shown, setShown] = useState(target);
  const shownRef = useRef(shown);
  const targetRef = useRef(target);
  targetRef.current = target;

  useEffect(() => {
    if (!active || !target) {
      shownRef.current = target;
      setShown(target);
      return;
    }
    if (!target.startsWith(shownRef.current)) {
      shownRef.current = target;
      setShown(target);
      return;
    }
    if (shownRef.current === target) return;

    let raf = 0;
    let last = performance.now();
    let carry = 0;
    const step = (now: number) => {
      const tgt = targetRef.current;
      if (!tgt.startsWith(shownRef.current)) {
        shownRef.current = tgt;
        setShown(tgt);
        return;
      }
      const backlog = tgt.length - shownRef.current.length;
      if (backlog <= 0) return;

      const dt = Math.min(0.05, Math.max(0.004, (now - last) / 1000));
      last = now;
      const cps = backlog > 260 ? backlog * 14 : backlog > 60 ? 320 + backlog * 3 : 96 + backlog * 3.2;
      carry += cps * dt;
      let adv = Math.floor(carry);
      if (adv < 1 && backlog > 0) {
        adv = 1;
        carry = 0;
      } else {
        carry -= adv;
      }
      let nextLen = Math.min(tgt.length, shownRef.current.length + adv);
      if (nextLen < tgt.length) {
        const code = tgt.charCodeAt(nextLen - 1);
        if (code >= 0xd800 && code <= 0xdbff) nextLen += 1;
      }
      const next = tgt.slice(0, nextLen);
      shownRef.current = next;
      setShown(next);
      if (next.length < tgt.length) raf = requestAnimationFrame(step);
    };

    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [target, active]);

  return active ? (target.startsWith(shown) ? shown : target) : target;
}

/* ── 工单生成信息反查（聊天浮卡用）：路径含 jobs/J<NNN>/ 或 jobs/vk-yymmdd-hhmm-x4/ 时拉 takes+geninfo，
   按 basename 反查「这段视频/图属于哪格」，拿到提示词与参考图。30s 缓存。 ── */
const _genInfoCache = new Map<string, { t0: number; p: Promise<{ d: any; g: any }> }>;
function fetchGenInfo(job: string) {
  const hit = _genInfoCache.get(job);
  if (hit && Date.now() - hit.t0 < 30_000) return hit.p;
  const p = Promise.all([
    api<any>(`/api/jobs/${job}`).catch(() => null),
    api<any>(`/api/jobs/${job}/geninfo`).catch(() => null),
  ]).then(([d, g]) => ({ d, g }));
  _genInfoCache.set(job, { t0: Date.now(), p });
  return p;
}


function MediaLightbox({ lb, onClose }: {
  lb: { kind: "image" | "video"; src: string; name: string }; onClose: () => void;
}) {
  const [info, setInfo] = useState<{ take?: any; slot?: string; image?: any; shot?: any } | null>(null);
  const [main, setMain] = useState<{ kind: "image" | "video"; src: string; reference?: MediaRef }>({ kind: lb.kind, src: lb.src });
  const [closing, setClosing] = useState(false);
  const closeTm = useRef<number | null>(null);
  useEffect(() => () => { if (closeTm.current != null) clearTimeout(closeTm.current); }, []);
  const requestClose = useCallback(() => {
    if (closing) return;
    const reduced = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduced) { onClose(); return; }
    setClosing(true);
    closeTm.current = window.setTimeout(() => { closeTm.current = null; onClose(); }, 155);
  }, [closing, onClose]);
  const closeRef = useRef(requestClose);
  closeRef.current = requestClose;
  useEffect(() => {
    const h = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopImmediatePropagation(); closeRef.current(); } };
    window.addEventListener("keydown", h, true);
    return () => window.removeEventListener("keydown", h, true);
  }, []);
  useEffect(() => { setMain({ kind: lb.kind, src: lb.src }); setInfo(null); }, [lb.src, lb.kind]);
  useEffect(() => {

    const m = /production\/jobs\/(?:[^/]+\/)?(J\d+|vk-\d{6}-\d{4}-[0-9a-f]{4}(?:-v\d+)?)\//.exec(lb.name);
    if (!m) return;
    let alive = true;
    fetchGenInfo(m[1]).then(({ d, g }) => {
      if (!alive || !g) return;
      const base = lb.name.split("/").pop();
      let take: any = null, slot = "";
      for (const s of d?.takes || []) {
        for (const t of s.takes || []) {
          if (String(t.file || "").split("/").pop() === base) { take = t; slot = s.slot; break; }
        }
        if (take) break;
      }
      let image: any = null;
      for (const im of g.images || []) {
        if (String(im.file || "").split("/").pop() === base) { image = im; break; }
      }
      const shot = slot ? (g.shots || []).find((x: any) => x.id === slot) : undefined;
      if (take || image || shot) setInfo({ take, slot, image, shot });
    }).catch(() => {});
    return () => { alive = false; };
  }, [lb.name]);
  const prompt: string = info?.take?.prompt || info?.shot?.full_prompt || info?.shot?.prompt || info?.image?.prompt || "";
  const promptSrc = info?.take ? `采用卡 ${String(info.take.tid).slice(0, 8)}`
    : info?.shot ? "生成时将使用（按工单源码现算）" : info?.image ? "生图提示词" : "";
  const refs = info?.shot ? mediaRefsOf(info.shot, info.take?.video_refs) : info?.image?.refs;
  return (
    <div className={`fixed inset-0 z-[60] flex flex-col bg-black/80 px-3 pb-[max(12px,env(safe-area-inset-bottom))] pt-[max(12px,env(safe-area-inset-top))] backdrop-blur-sm md:p-8 ${closing ? "backdrop-out" : "backdrop-in"}`} onClick={requestClose}>
      <div className="flex items-center justify-between gap-3 pb-2 text-[12px] text-white/75">
        <span className="min-w-0 truncate font-mono" title={lb.name}>{lb.name}</span>
        <span className="flex shrink-0 items-center gap-2">
          <span className="hidden md:inline">Esc / 点背景关闭</span>
          <IconButton icon="close" label="关闭" onClick={requestClose} />
        </span>
      </div>
      {/* stopPropagation 只放媒体与信息面板上；媒体不抻 flex-1，元素盒子=画面实际大小，四周黑边属于背景可点关闭 */}
      <div className={`${closing ? "modal-out" : "modal-in"} flex min-h-0 flex-1 gap-3 ${info ? "max-lg:flex-col" : ""} items-center justify-center`}>
        {main.kind === "video" ? (
          main.reference ? (
            <div className="min-h-0 max-h-full max-w-full" onClick={(e) => e.stopPropagation()}>
              <ReferenceVideo key={`${main.src}/${main.reference.start}/${main.reference.end}`}
                reference={main.reference} src={main.src} controls autoPlay showWindow
                className="max-h-[70vh] max-w-full object-contain" />
            </div>
          ) : <Video src={main.src} controls autoPlay onClick={(e) => e.stopPropagation()} className="min-h-0 max-h-full max-w-full object-contain" />
        ) : (
          <img src={main.src} alt={lb.name} onClick={(e) => e.stopPropagation()}
            className="min-h-0 max-h-full max-w-full rounded-lg object-contain shadow-pop" />
        )}
        {info && (
          <div onClick={(e) => e.stopPropagation()}
            className="w-[360px] shrink-0 space-y-3 overflow-auto rounded-lg border border-line bg-card p-3 max-lg:max-h-52 max-lg:w-full">
            {(info.slot || info.image) && (
              <div className="flex items-center gap-2">
                <span className="font-mono text-[13px] font-medium text-ink">{info.slot || info.image.name}</span>
                {info.image && <Tag tone="info">{{ persona: "人设", scene: "场景", prop: "道具" }[info.image.kind as string] || info.image.kind}</Tag>}
              </div>
            )}
            {prompt && (
              <div>
                <div className="mb-1 flex items-center gap-2">
                  <span className="text-[12px] font-medium text-ink3">提示词</span>
                  {promptSrc && <span className="text-[11px] text-ink4">{promptSrc}</span>}
                  <CopyButton text={prompt} label="复制提示词" className="ml-auto" />
                </div>
                <pre className="max-h-56 overflow-auto whitespace-pre-wrap rounded-lg border border-line bg-raise/50 p-2.5 font-mono text-[11px] leading-4.5 text-ink3">{prompt}</pre>
              </div>
            )}
            {main.reference && (
              <Button variant="secondary" size="sm" onClick={() => setMain({ kind: lb.kind, src: lb.src })}>返回原视频</Button>
            )}
            <RefThumbs refs={refs}
              onOpen={(file, _ref, kind, media) => setMain({
                kind: kind === "video" ? "video" : "image", src: mediaUrl(file), reference: media,
              })} />
          </div>
        )}
      </div>
    </div>
  );
}

function SessTokenStats(stats: SessionTokenStats) {
  const { input, output, cachedTotal, cacheWriteTotal, promptTotal, cacheRate, cacheReported,
    usageEvents, ctx, lastPrompt, lastCached, lastWrite, costUsd, costInput, costCacheRead,
    costCacheWrite, costOutput, costUnpriced, model, priceIn, priceCacheRead, priceCacheWrite,
    priceOut } = stats;
  const fresh = lastPrompt != null ? lastPrompt - (lastCached || 0) - (lastWrite || 0) : null;
  const mono = { fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace" };
  /* 金额为 0 的行不留 $0.000，直接空着，避免和「没花」混淆 */
  const money = (n: number) => (n > 0 ? fmtUsd(n) : "—");
  const unit = (p: number | null) => (p == null ? "—" : `$${Number(p.toFixed(2))}/M`);
  /* 一次请求的输入 = 缓存读 + 缓存写 + 新增，三段各自计价，所以按这三行摊开：
     面板上的 token 数才能和供应商账单的 cache read / cache write / output 逐项对 */
  const rows: {label: string; tokens: number | null; unit: string; usd: number | null; divider?: boolean}[] = [
    {label: "累计请求输入", tokens: promptTotal, unit: "", usd: null},
    {label: `├ 缓存读${cacheRate != null ? ` ${cacheRate.toFixed(1)}%` : ""}`,
      tokens: cachedTotal, unit: unit(priceCacheRead), usd: costCacheRead},
    {label: "├ 缓存写", tokens: cacheWriteTotal, unit: unit(priceCacheWrite), usd: costCacheWrite},
    {label: "└ 新增（全价）", tokens: input, unit: unit(priceIn), usd: costInput},
    {label: "累计输出", tokens: output, unit: unit(priceOut), usd: costOutput},
    {label: "合计", tokens: null, unit: "", usd: costUsd, divider: true},
  ];
  /* 触屏没有 hover：点一下展开、再点/点外面收起；鼠标仍是悬停展开（Tailwind v4 的
     hover 只在支持悬停的设备生效，所以手机上不会残留悬停态） */
  const [open, setOpen] = useState(false);
  return (
    <div className="group/tok relative shrink-0">
      <button
        className="flex h-8 items-center gap-0.5 rounded-lg px-2 text-[11px] leading-none text-ink4 transition hover:bg-raise hover:text-ink2"
        title={costUsd > 0 ? "Token 与花费统计（点击/悬停展开明细）" : "Token 统计（点击/悬停展开明细）"}
        style={{ fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace" }}
        aria-expanded={open}
        aria-label={`Token 统计：当前上下文 ${fmtTokPi(ctx)}${costUsd > 0 ? `，会话估算花费 ${fmtUsd(costUsd)}` : ""}，点击展开明细`}
        onClick={() => setOpen((v) => !v)}
      >
        {fmtTokPi(ctx)}
        {costUsd > 0 && <span className="text-ink4">·{fmtUsd(costUsd)}</span>}
        <Icon name="chevron" size={11} className={`translate-y-px text-ink4 transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && <div className="fixed inset-0 z-40" onClick={() => setOpen(false)} />}
      <div className={`pop-in glass-pop pointer-events-none absolute right-0 top-full z-50 mt-1.5 w-[352px] max-w-[calc(100vw-24px)] rounded-2xl border border-line p-3.5 text-left shadow-pop group-hover/tok:block ${open ? "block" : "hidden"}`}>
        <div className="mb-1.5 flex items-baseline justify-between gap-2">
          <span className="text-[11px] font-medium tracking-wide text-ink3">Token 用量 · 估算</span>
          {model && <span className="truncate text-[10px] text-ink4" title={model}>{model}</span>}
        </div>
        <div className="grid grid-cols-[1fr_auto_auto_auto] items-baseline gap-x-2.5">
          <span className="text-[10px] leading-4 text-ink4"> </span>
          <span className="text-right text-[10px] leading-4 text-ink4">token</span>
          <span className="text-right text-[10px] leading-4 text-ink4">单价</span>
          <span className="text-right text-[10px] leading-4 text-ink4">估算</span>
          {rows.map((r) => (
            <Fragment key={r.label}>
              {r.divider && <div className="col-span-4 mt-1 border-t border-line" />}
              <span className={`py-[3px] text-[11px] leading-5 ${r.divider ? "font-medium text-ink3" : "text-ink4"}`}>{r.label}</span>
              <span className="py-[3px] text-right text-[11px] leading-5 text-ink2" style={mono}>
                {r.tokens != null ? fmtTokExact(r.tokens) : ""}
              </span>
              <span className="py-[3px] text-right text-[10px] leading-5 text-ink4" style={mono}>{r.unit}</span>
              <span className={`py-[3px] text-right text-[11px] leading-5 ${r.divider ? "font-medium" : ""} text-ink2`} style={mono}>
                {r.usd != null ? money(r.usd) : ""}
              </span>
            </Fragment>
          ))}
        </div>
        {/* 缓存量未上报时不推算命中率 */}
        <div className="mt-1 text-[10px] leading-4 text-ink4">
          {cacheReported === 0
            ? "上游未上报缓存量，无法计算命中率"
            : cacheReported < usageEvents
              ? `命中率按 ${usageEvents} 次请求计算，${usageEvents - cacheReported} 次未上报按未命中`
              : `命中率按 ${usageEvents} 次请求计算`}
          {costUnpriced > 0 ? ` · ${costUnpriced} 次未定价` : ""}
          {" · 新增仅含缓存断点后的尾部；费用为估算，可能与账单不同。"}
        </div>
        <div className="mt-1.5 border-t border-line pt-1.5">
          <div className="flex items-baseline justify-between gap-3 py-[3px]">
            <span className="text-[11px] leading-5 text-ink4">当前上下文</span>
            <span className="text-[12px] leading-5 text-ink2" style={mono}>{fmtTokPi(ctx ?? 0)}</span>
          </div>
        </div>
        {/* 最近请求的输入拆分 */}
        <div className="mt-1.5 border-t border-line pt-1.5">
          <div className="mb-1 text-[11px] font-medium tracking-wide text-ink3">最近一次输入</div>
          {([
            ["缓存读", lastCached != null ? fmtTokExact(lastCached) : "—"],
            ["缓存写", lastWrite ? fmtTokExact(lastWrite) : "—"],
            ["新增", fresh != null ? fmtTokExact(fresh) : "—"],
            ["合计", lastPrompt != null ? fmtTokExact(lastPrompt) : "—"],
          ] as const).map(([k, v]) => (
            <div key={k} className="flex items-baseline justify-between gap-3 py-[3px]">
              <span className="text-[11px] leading-5 text-ink4">{k}</span>
              <span className="text-[12px] leading-5 text-ink2" style={mono}>{v}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}


function UserMessageRail({ boxRef, contentRef, msgs, onJump }: {
  boxRef: React.RefObject<HTMLDivElement | null>;
  contentRef: React.RefObject<HTMLDivElement | null>;
  msgs: { idx: number; text: string; ts: number }[];
  onJump: (idx: number) => void;
}) {
  const [hover, setHover] = useState<{ idx: number; x: number; y: number } | null>(null);
  const [active, setActive] = useState(-1); // 当前视口所在 user 消息的序号（-1=第一条之前）
  const stripRef = useRef<HTMLDivElement>(null);

  /* 测各条 user 消息的内容坐标 → 只用于「当前位置」高亮（tick 本身固定排布） */
  const measure = useCallback(() => {
    const box = boxRef.current;
    const content = contentRef.current;
    if (!box || !content) return;
    const boxTop = box.getBoundingClientRect().top;
    const tops: Record<number, number> = {};
    content.querySelectorAll<HTMLElement>("[data-chat-user]").forEach((el) => {
      tops[Number(el.dataset.chatUser)] = el.getBoundingClientRect().top - boxTop + box.scrollTop;
    });
    let act = -1;
    msgs.forEach((m, n) => {
      const t = tops[m.idx];
      if (t != null && t <= box.scrollTop + 64) act = n; // 视口顶（+64px）之上最后一条 = 当前所在
    });
    setActive(act);
  }, [boxRef, contentRef, msgs]);

  /* 内容几何变化（新消息 / 图片加载 / 懒载 / 窗口 resize）→ 重测 */
  useEffect(() => {
    measure();
    const content = contentRef.current;
    const ro = content ? new ResizeObserver(() => measure()) : null;
    if (ro && content) ro.observe(content);
    const onResize = () => measure();
    window.addEventListener("resize", onResize);
    return () => { ro?.disconnect(); window.removeEventListener("resize", onResize); };
  }, [measure, contentRef]);

  /* 消息列表变化（发送 / 回退编辑 / 切会话）→ 渲染后重测 */
  useEffect(() => { measure(); }, [msgs, measure]);


  useEffect(() => {
    const box = boxRef.current;
    if (!box) return;
    box.addEventListener("scroll", measure, { passive: true });
    return () => box.removeEventListener("scroll", measure);
  }, [boxRef, measure]);

  /* 超长会话（tick 数超条高、滚动条被隐藏）：主动把「当前」tick 滚进可见窗口 */
  useEffect(() => {
    const strip = stripRef.current;
    if (!strip || active < 0 || strip.scrollHeight <= strip.clientHeight) return;
    (strip.children[active] as HTMLElement | undefined)?.scrollIntoView({ block: "nearest" });
  }, [active]);

  const hoverMsg = hover ? msgs.find((m) => m.idx === hover.idx) : null;
  const hoverNo = hover ? msgs.findIndex((m) => m.idx === hover.idx) + 1 : 0;
  return (
    <>
      <div ref={stripRef}
        className="absolute right-0 top-2 z-20 hidden max-h-[calc(100%-16px)] w-7 flex-col overflow-y-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden md:flex">
        {msgs.map((m, n) => {
          const on = hover?.idx === m.idx;
          const act = active === n;
          return (
            <button key={m.idx}
              title={`${n + 1}. ${m.text.slice(0, 60) || "用户消息（附件）"}`}
              aria-label={`跳到用户消息 ${n + 1}：${m.text.slice(0, 40) || "附件"}`}
              className="flex h-3.5 shrink-0 items-center justify-center"
              onMouseEnter={(e) => {
                const r = e.currentTarget.getBoundingClientRect();
                setHover({ idx: m.idx, x: r.left, y: r.top + r.height / 2 });
              }}
              onMouseLeave={() => setHover(null)}
              onClick={() => { setHover(null); onJump(m.idx); }}>
              <span className={`block h-[3px] rounded-full transition-all ${act ? "w-3 bg-acc" : on ? "w-2.5 scale-125 bg-acc" : "w-2.5 bg-ink/25"}`} />
            </button>
          );
        })}
      </div>
      {hover && hoverMsg && (
        <div className="glass-pop pointer-events-none fixed z-[90] w-[300px] max-w-[46vw] -translate-x-full -translate-y-1/2 rounded-xl border border-line px-3 py-2 shadow-pop"
          style={{ left: hover.x - 6, top: Math.max(52, hover.y) }}>
          <div className="line-clamp-3 whitespace-pre-wrap break-all text-[12px] leading-5 text-ink2">
            {hoverMsg.text || "（无文本，附件消息）"}
          </div>
          <div className="mt-1 flex items-center gap-1.5 text-[10px] leading-4 text-ink4">
            <Icon name="user" size={10} /> 第 {hoverNo} 条用户消息{hoverMsg.ts > 0 ? ` · ${fmtClock(hoverMsg.ts)}` : ""}
          </div>
        </div>
      )}
    </>
  );
}

function FeedbackThumbnail({ file }: { file: File }) {
  const [url, setUrl] = useState("");
  useEffect(() => {
    const next = URL.createObjectURL(file);
    setUrl(next);
    return () => URL.revokeObjectURL(next);
  }, [file]);
  return <img src={url || undefined} alt={file.name} className="h-9 w-9 shrink-0 rounded-lg border border-line bg-raise object-cover" />;
}

type SampleAdoptMap = ReturnType<typeof useSampleAdoption>["states"];

interface PrecomputedTurn {
  userIdx: number | null;
  start: number;
  end: number;
  attemptStartIdx: number;
  hasPriorFailure?: boolean;
  foldKey: string;
  files?: [string, string][];
  filesMeta?: { extraCount: number; truncated: boolean };
  submits?: Set<string>;
  htmlEntries: [string, string][];
  turnMediaUrls: Set<string>;
  turnHtmlFiles: Set<string>;
  settledAnswerIdx: number;
  settledFoldSet: Set<number>;
  settledActivityItems: ActivityTimelineItem[];
  settledFoldAnswerThinking: boolean;
  settledFirstFold: number;
  activeAnswerIdx: number;
  activeFoldSet: Set<number>;
  activeActivityItems: ActivityTimelineItem[];
  activeFoldAnswerThinking: boolean;
  activeFirstFold: number;
  plan?: PlanState;
  activePlan?: PlanState;
  turnOutcome?: TurnOutcome;
}

interface EventsDerived {
  jobMerged: Set<number>;
  designAll: Set<number>;
  designKeep: Record<number, string>;
  videoAll: Set<number>;
  videoKeep: Record<number, true>;
  turns: PrecomputedTurn[];
}

function createEmptyTurn(activeSid: string | null): PrecomputedTurn {
  return {
    userIdx: null,
    start: 0,
    end: 0,
    attemptStartIdx: 0,
    foldKey: `${activeSid || "draft"}:start`,
    htmlEntries: [],
    turnMediaUrls: new Set(),
    turnHtmlFiles: new Set(),
    settledAnswerIdx: -1,
    settledFoldSet: new Set(),
    settledActivityItems: [],
    settledFoldAnswerThinking: false,
    settledFirstFold: 0,
    activeAnswerIdx: -1,
    activeFoldSet: new Set(),
    activeActivityItems: [],
    activeFoldAnswerThinking: false,
    activeFirstFold: 0,
  };
}

function buildEventsDerived(
  events: Ev[],
  activeSid: string | null,
  settledBaseCount: number,
): EventsDerived {
  /* 工单卡×成片卡 合成：提交时的小工单卡在同工单的成片卡到达后并入成片卡 */
  const jobMerged = new Set<number>();
  for (let i = 0; i < events.length; i++) {
    const e = events[i];
    if (e.type !== "product" || e.kind !== "job" || !e.job) continue;
    for (let j = i + 1; j < events.length; j++) {
      const f = events[j];
      if (f.type === "product" && f.kind === "video" && f.job === e.job) { jobMerged.add(i); break; }
    }
  }

  /* 工单设计稿写入：同工单多次写只保留最后一张 */
  const designAll = new Set<number>();
  const designKeep: Record<number, string> = {};
  {
    const perJob: Record<string, number> = {};
    for (let i = 0; i < events.length; i++) {
      const j = designJobOf(events[i]);
      if (!j) continue;
      designAll.add(i);
      if (perJob[j] != null) delete designKeep[perJob[j]];
      perJob[j] = i;
    }
    for (const [j, i] of Object.entries(perJob)) designKeep[Number(i)] = j;
  }

  /* 同工单多次渲染只保留最后一张成片卡 */
  const videoAll = new Set<number>();
  const videoKeep: Record<number, true> = {};
  {
    const perJob: Record<string, number> = {};
    for (let i = 0; i < events.length; i++) {
      const e = events[i];
      if (e.type !== "product" || e.kind === "job" || !e.job) continue;
      videoAll.add(i);
      if (perJob[e.job] != null) delete videoKeep[perJob[e.job]];
      perJob[e.job] = i;
    }
    for (const i of Object.values(perJob)) videoKeep[i] = true;
  }

  /* 轮切分：普通 user 事件是轮边界；kind="steering" 的轮内引导消息延续同一任务与计划 */
  const groups: { userIdx: number | null; start: number; end: number }[] = [];
  for (let i = 0; i < events.length; i++) {
    if (events[i].type === "user" && (events[i].kind !== "steering" || !groups.length)) {
      if (groups.length) groups[groups.length - 1].end = i;
      groups.push({ userIdx: i, start: i + 1, end: i + 1 });
    } else {
      if (!groups.length) groups.push({ userIdx: null, start: i, end: i + 1 });
      else groups[groups.length - 1].end = i + 1;
    }
  }

  const isLiveNew = (i: number) => i >= settledBaseCount;
  const turns: PrecomputedTurn[] = [];

  for (const g of groups) {
    const analysis = analyzeTurnSlice(events, g.start, g.end);
    const { attemptStartIdx, hasPriorFailure, hasExplicitPlanEvent, plan: latestPlan, activePlan, turnOutcome } = analysis;
    const seen = new Map<string, string>();
    const submits = new Set<string>();
    let extraCount = 0;
    let truncated = false;

    for (let i = attemptStartIdx; i < g.end; i++) {
      const e = events[i];
      if (e.type !== "tool" || isPlanToolName(e.name)) continue;
      if (e.name === "submit_job") {
        const df = (e.args || {}).data_file;
        if (typeof df === "string" && df.trim()) submits.add(normalizeRepoRelPath(df));
      }
      if (e.name !== "bash" && e.name !== "write" && e.name !== "edit") continue;
      if (isToolFailed(e)) continue;
      if (Array.isArray(e.files) && e.files.length > 0) {
        for (const item of e.files) {
          if (!item?.path) continue;
          const norm = normalizeRepoRelPath(item.path);
          if (!norm) continue;
          seen.set(norm, item.op || (e.name === "edit" ? "edit" : "write"));
        }
        if (typeof e.files_total === "number" && e.files_total > e.files.length) {
          extraCount += e.files_total - e.files.length;
        }
        if (e.files_truncated) truncated = true;
        continue;
      }
      if (e.name === "write" || e.name === "edit") {
        const raw = (e.args || {}).path || (e.args || {}).file;
        if (typeof raw === "string" && raw.trim()) {
          const norm = normalizeRepoRelPath(raw);
          if (norm) seen.set(norm, e.name);
        }
      } else if (e.name === "bash") {
        for (const [p, op] of extractBashWrittenPaths(String((e.args || {}).command || ""))) {
          if (!seen.has(p)) seen.set(p, op);
        }
      }
    }

    const files = seen.size ? [...seen.entries()] : undefined;
    const filesMeta = extraCount > 0 || truncated ? { extraCount, truncated } : undefined;
    const submitSet = submits.size ? submits : undefined;
    const isSubmitTarget = (p: string) => {
      if (!submitSet || !submitSet.size) return false;
      const np = normalizeRepoRelPath(p);
      for (const df of submitSet) {
        if (np === df || np.endsWith("/" + df) || df.endsWith("/" + np)) return true;
      }
      return false;
    };
    const htmlEntries = files ? files.filter(([p]) => /\.html?$/i.test(p) && !isSubmitTarget(p)) : [];
    const showcasedHtml = htmlEntries.slice(0, 3);
    const turnMediaUrls = new Set<string>();
    const turnHtmlFiles = new Set<string>();
    for (const [p] of showcasedHtml) {
      turnHtmlFiles.add(normalizeRepoRelPath(p));
      const u = mediaUrl(p);
      turnMediaUrls.add(u);
      turnMediaUrls.add(mediaSrc(u));
    }
    for (let i = attemptStartIdx; i < g.end; i++) {
      const ev = events[i];
      if (ev.type === "product" && ev.kind !== "job" && ev.url) {
        turnMediaUrls.add(ev.url);
        turnMediaUrls.add(mediaSrc(ev.url));
      }
    }

    const foldKey = `${activeSid || "draft"}:${g.userIdx == null ? "start" : events[g.userIdx].ts}`;

    const buildMode = (activeMode: boolean) => {
      // 重试刚启动且最新尝试尚未落盘事件时，直播视图先清空前次失败尝试遗留的过程与计划
      const effectiveStart = activeMode && hasPriorFailure ? g.end : attemptStartIdx;
      let answerIdx = -1;
      for (let i = g.end - 1; i >= effectiveStart; i--) {
        const e = events[i];
        if (e.type === "user" && e.kind === "steering") break;
        if (e.type === "tool" && !isSilentPlanToolEvent(e)) break;
        if (activeMode && (e.type === "tool" || e.type === "plan")) break;
        if (e.type === "assistant" && hasBody(e.text)) {
          if (activeMode) {
            if (isSuccessfulFinalAssistant(e) && isLiveNew(i)) {
              answerIdx = i;
              break;
            }
            continue;
          }
          answerIdx = i;
          break;
        }
      }

      const foldSet = new Set<number>();
      const activityItems: ActivityTimelineItem[] = [];
      let curPlan: PlanState | undefined;
      let activePlanStepId: string | undefined;
      let lastSteeringBeforeAnswer = -1;

      for (let i = g.start; i < g.end; i++) {
        const e = events[i];
        if (e.type === "user" && e.kind === "steering") {
          if (answerIdx < 0 || i < answerIdx) lastSteeringBeforeAnswer = i;
          continue;
        }
        // 前次失败尝试的 plan/tool/assistant 一律折叠隔离：不外泄到对话流，也不混入最新尝试的活动项、工具计数或计划
        if (i < effectiveStart) {
          if (e.type === "plan" || e.type === "tool" || e.type === "assistant") {
            foldSet.add(i);
          }
          continue;
        }
        if (i === answerIdx) continue;
        if (e.type === "plan") {
          foldSet.add(i);
          const parsed = extractPlanFromEvent(e);
          if (parsed) {
            const merged = mergePlanState(curPlan, parsed);
            if (merged && merged !== curPlan) {
              curPlan = merged;
              activePlanStepId = deriveActivePlanStepId(curPlan.steps);
            }
          }
          continue;
        }
        if (e.type === "tool") {
          foldSet.add(i);
          // 计划工具也保留时间线节点；快照生效前归属当时的活动步骤。
          activityItems.push({
            kind: "tool",
            key: `tool-${i}`,
            event: e,
            isLiveNew: isLiveNew(i),
            planStepId: resolveEventPlanStepId(e, activePlanStepId),
          });
          if ((isPlanToolName(e.name) || isCcTaskToolName(e.name)) &&
            (e.plan_snapshot || !hasExplicitPlanEvent)) {
            const parsed = extractPlanFromEvent(e);
            if (parsed) {
              const merged = mergePlanState(curPlan, parsed);
              if (merged && merged !== curPlan) {
                curPlan = merged;
                activePlanStepId = deriveActivePlanStepId(curPlan.steps);
              }
            }
          }
          continue;
        }
        if (e.type === "assistant") {
          foldSet.add(i);
          const body = hasBody(e.text);
          const trimmed = (e.text || "").trim();
          const isAbnormal = Boolean(inferAssistantStopReason(e) || e.refusal);
          if (body) {
            // 停机/拒答占位在直播重试中不塞进时间线
            if (isAbnormal && activeMode) continue;
            activityItems.push({
              kind: "note",
              key: `note-${i}`,
              text: trimmed,
              thinking: e.thinking,
              thinkChannel: e.think_channel,
              planStepId: resolveEventPlanStepId(e, activePlanStepId),
            });
          } else if (e.thinking) {
            activityItems.push({
              kind: "thinking",
              key: `think-${i}`,
              text: e.thinking,
              channel: e.think_channel,
              planStepId: resolveEventPlanStepId(e, activePlanStepId),
            });
          }
          continue;
        }
      }

      const modePlan = activeMode ? activePlan : latestPlan;
      const answerThinking = answerIdx >= 0 ? (events[answerIdx].thinking || "") : "";
      // 纯聊天轮无工具/过程记录时不将最终回复思考抽离进卡片，避免结束瞬间闪卡
      const foldAnswerThinking = !!(answerThinking && (activityItems.length > 0 || !!modePlan));
      if (foldAnswerThinking) {
        activityItems.push({
          kind: "thinking",
          key: `ans-think-${answerIdx}`,
          text: answerThinking,
          channel: events[answerIdx].think_channel,
        });
      }
      const rawFirstFold =
        activeMode && answerIdx < 0
          ? g.end
          : foldSet.values().next().value ?? (foldAnswerThinking ? answerIdx : g.end);
      // 若轮内包含引导消息，唯一工作卡固定放在最后一条引导气泡之后，保证直播与刷新视图顺序一致
      const firstFold =
        lastSteeringBeforeAnswer >= 0
          ? Math.max(rawFirstFold, lastSteeringBeforeAnswer + 1)
          : rawFirstFold;

      return {
        answerIdx,
        foldSet,
        activityItems,
        foldAnswerThinking,
        firstFold,
      };
    };

    const settled = buildMode(false);
    const active = buildMode(true);

    turns.push({
      userIdx: g.userIdx,
      start: g.start,
      end: g.end,
      attemptStartIdx,
      hasPriorFailure,
      foldKey,
      files,
      filesMeta,
      submits: submitSet,
      htmlEntries,
      turnMediaUrls,
      turnHtmlFiles,
      settledAnswerIdx: settled.answerIdx,
      settledFoldSet: settled.foldSet,
      settledActivityItems: settled.activityItems,
      settledFoldAnswerThinking: settled.foldAnswerThinking,
      settledFirstFold: settled.firstFold,
      activeAnswerIdx: active.answerIdx,
      activeFoldSet: active.foldSet,
      activeActivityItems: active.activityItems,
      activeFoldAnswerThinking: active.foldAnswerThinking,
      activeFirstFold: active.firstFold,
      plan: latestPlan,
      activePlan,
      turnOutcome,
    });
  }

  return { jobMerged, designAll, designKeep, videoAll, videoKeep, turns };
}

/* ── 单轮对话渲染单元（React.memo 隔离历史轮：60fps 流式仅重渲当前活跃轮）── */
const ChatTurn = memo(function ChatTurn({
  turn,
  events,
  derived,
  isActive,
  live,
  foldOpen,
  activeSid,
  sessionCanvasCid,
  busy,
  sending,
  loadingSession,
  flashIdx,
  isProfileTurn,
  settledBaseCount,
  sampleAdopt,
  knownJobsKey,
  jobBases,
  streamedAssistantKeysRef,
  onToggleFold,
  onActivityMedia,
  onOpenFile,
  onOpenUrl,
  onOpenJob,
  onFileChip,
  onEditMsg,
  onLightbox,
  onAdoptSample,
  onOpenProfile,
  onRetryTurn,
  onNavigateHash,
}: {
  turn: PrecomputedTurn;
  events: Ev[];
  derived: EventsDerived;
  isActive: boolean;
  live: ActivityLiveState | null;
  foldOpen: boolean;
  activeSid: string | null;
  sessionCanvasCid?: string | null;
  busy: boolean;
  sending: boolean;
  loadingSession: boolean;
  flashIdx: number | null;
  isProfileTurn: boolean;
  settledBaseCount: number;
  sampleAdopt: SampleAdoptMap;
  knownJobsKey: string;
  jobBases: string[];
  streamedAssistantKeysRef: React.RefObject<Set<string>>;
  onToggleFold: (foldKey: string) => void;
  onActivityMedia: (m: ActivityMediaRef) => void;
  onOpenFile: (p: string) => void;
  onOpenUrl: (url: string, title?: string) => void;
  onOpenJob: (job: string) => void;
  onFileChip: (p: string) => void;
  onEditMsg?: (e: Ev) => void;
  onLightbox: (lb: { kind: "image" | "video"; src: string; name: string }) => void;
  onAdoptSample: (job: string, organize: boolean, name: string) => Promise<boolean>;
  onOpenProfile: (sid: string) => void;
  onRetryTurn?: () => void;
  onNavigateHash: (h: string) => void;
}) {
  const isLiveNewEvent = (i: number) => i >= settledBaseCount;
  /* 服务端确认过的会话工单：裸短号只有落在这里才算引用 */
  const knownJobSet = useMemo(() => new Set(knownJobsKey ? knownJobsKey.split(",") : []), [knownJobsKey]);

  /* 失败行：连续同类并成一行（×N）。这一轮后面还有正常输出的失败（已继续）
     不进对话流——它只是过程中的一次重试；真停住的才露出来。 */
  const failureRows = useMemo(() => {
    const rows = new Map<number, { info: ChatFailure; count: number; hidden: boolean }>();
    let prev = -1;
    for (let i = 0; i < events.length; i++) {
      const e = events[i];
      if (e.type !== "error") { prev = -1; continue; }
      const info = classifyChatFailure(e.text || e.error);
      if (recoveredAfter(events, i)) {
        rows.set(i, { info, count: 1, hidden: true });
        prev = -1;
        continue;
      }
      const last = prev >= 0 ? rows.get(prev) : undefined;
      if (last && last.info.label === info.label) {
        last.count += 1;
        rows.set(i, { ...last, hidden: true });
      } else {
        rows.set(i, { info, count: 1, hidden: false });
      }
      prev = i;
    }
    return rows;
  }, [events]);
  const answerIdx = isActive ? turn.activeAnswerIdx : turn.settledAnswerIdx;
  const foldSet = isActive ? turn.activeFoldSet : turn.settledFoldSet;
  const activityItems = isActive ? turn.activeActivityItems : turn.settledActivityItems;
  const foldAnswerThinking = isActive ? turn.activeFoldAnswerThinking : turn.settledFoldAnswerThinking;
  const firstFold = isActive ? turn.activeFirstFold : turn.settledFirstFold;
  const turnDone = !isActive;

  const profileLink = (): null => null;

  const renderUserBubble = (e: Ev, i: number): React.ReactNode => {
    const liveNew = isLiveNewEvent(i);
    return (
      <div key={i} data-chat-user={i} className={`flex flex-col items-end ${liveNew ? "chat-user-send-in" : ""}`}>
        <div
          className={`max-w-[88%] rounded-[20px] rounded-br-[6px] bg-bubble px-4 py-2.5 text-[14px] leading-[1.58] text-ink ring-1 ring-inset ring-acc/12 md:max-w-[76%] ${
            flashIdx === i ? "chat-user-flash" : ""
          }`}
        >
          <UserCanvasContextPills
            ids={e.canvas_context?.selected_node_ids}
            text={e.text}
            cid={e.canvas_context?.cid || sessionCanvasCid}
          />
          {e.refs?.length > 0 && (
            <div className="mb-1 whitespace-pre-wrap break-all text-[12px] leading-5 text-ink3">{e.refs.join(" ")}</div>
          )}
          {e.text && (
            <div className="whitespace-pre-wrap break-all">
              {renderUserTextWithNodeRefs(e.text, e.canvas_context?.cid || sessionCanvasCid)}
            </div>
          )}
          {(() => {
            const jobs = userJobRefs((e.text || "") + " " + (e.refs || []).join(" "), knownJobSet);
            if (!jobs.length) return null;
            return (
              <div className="mt-1.5 flex flex-wrap gap-1">
                {jobs.map((j) => (
                  <Link
                    key={j}
                    to={["jobs", j]}
                    onClick={() => onOpenJob(j)}
                    title={`打开工单 ${j}`}
                    className="inline-flex max-w-[180px] items-center gap-1 truncate rounded-full bg-card/85 px-2 py-0.5 font-mono text-[11px] font-medium leading-[18px] text-accd ring-1 ring-inset ring-acc/20 transition hover:bg-acc hover:text-white"
                  >
                    <Icon name="film" size={10} className="shrink-0" />
                    {j}
                  </Link>
                ))}
              </div>
            );
          })()}
          {e.attachments?.map((a) => (
            <div key={a.path} className="mt-1.5">
              {a.kind === "image" && (
                <img src={mediaUrl(a.path)} className="max-h-52 rounded-xl" alt={a.name} loading="lazy" />
              )}
              {a.kind === "video" && <Video src={mediaUrl(a.path)} controls className="max-h-52 rounded-xl" />}
              {a.kind === "doc" && (
                <span className="inline-flex items-center gap-1.5 rounded-xl border border-line bg-card/90 px-2.5 py-1.5 text-[12px] text-ink3">
                  <Icon name="doc" size={13} className="text-ink4" />
                  {a.name}
                </span>
              )}
            </div>
          ))}
        </div>
        <div className="mt-1 flex items-center gap-1 pr-0.5">
          {e.kind === "steering" && (
            <span className="inline-flex items-center gap-0.5 rounded-full bg-warns px-1.5 py-px text-[10.5px] font-medium leading-[16px] text-warnd">
              <Icon name="steer" size={10} />
              <span>引导</span>
            </span>
          )}
          {e.ts > 0 && <span className="text-[11px] leading-5 text-ink4">{fmtClock(e.ts)}</span>}
          {!busy && e.ts > 0 && onEditMsg && (
            <button
              title="编辑此消息（其后的对话将被移除）"
              aria-label="编辑此消息"
              onClick={() => onEditMsg(e)}
              className="inline-flex h-6 shrink-0 items-center gap-1 rounded-md px-1.5 text-[11px] leading-none text-ink4 transition hover:bg-raise hover:text-ink2"
            >
              <Icon name="edit" size={12} />
              <span>编辑</span>
            </button>
          )}
          {e.text && <CopyButton text={e.text} />}
        </div>
      </div>
    );
  };

  const renderEv = (
    e: Ev,
    i: number,
    opts?: {
      skipThinking?: boolean;
      showProfile?: boolean;
      isLiveNew?: boolean;
      showLinkCards?: boolean;
      skipUrls?: Set<string>;
      skipFiles?: Set<string>;
    },
  ): React.ReactNode => {
    const isNew = opts?.isLiveNew ?? isLiveNewEvent(i);
    if (e.type === "user") return renderUserBubble(e, i);
    if (e.type === "assistant") {
      const justStreamed = isNew && !!e.ts && !!streamedAssistantKeysRef.current?.has(`${e.type}|${e.ts}`);
      const body = hasBody(e.text);
      /* 一条既没正文、也没思考、也没拒答的 assistant 消息，回看里就是一个空头像行（历史残留的零宽占位）：不渲染。
         只有加密思考块的轮次同样没有可读内容，一并跳过——「已加密」对用户没有信息量。 */
      if (!body && !e.thinking && !e.refusal) return null;
      return (
        <div key={i} className={`flex items-start gap-2.5 ${isNew && !justStreamed ? "chat-step-breathe" : ""}`}>
          <Logo className="mt-0.5 h-7 w-7 shrink-0 rounded-full" />
          <div className="min-w-0 flex-1">
            {!opts?.skipThinking && e.thinking && (
              <ThinkingPanel text={e.thinking} live={false} channel={e.think_channel} />
            )}
{body && <Markdown text={e.text || ""} onOpenFile={onOpenFile} onOpenUrl={onOpenUrl} jobBases={jobBases} canvasCid={sessionCanvasCid} />}
            {opts?.showLinkCards && body && (
              <AssistantLinkCards
                text={e.text}
                skipUrls={opts.skipUrls}
                skipFiles={opts.skipFiles}
                jobBases={jobBases}
                onOpenUrl={onOpenUrl}
                onNavigateHash={onNavigateHash}
              />
            )}
            {e.refusal && (
              <div
                className="mt-2 flex items-start gap-1.5 rounded-lg border border-amber-500/30 bg-amber-400/10 px-2.5 py-1.5 text-[12px] leading-5 text-amber-600"
                title="网关 finish_reason=refusal：模型主动拒答，不是空回复，不会自动重试"
              >
                <Icon name="sparkle" size={12} className="mt-1 shrink-0 opacity-70" />
                <span>模型侧拒答（refusal）：不是网络或空回复错误，原样重发不会成功。</span>
              </div>
            )}
            {body && (
              <div className={`mt-1 flex flex-wrap items-center gap-x-1.5 gap-y-0.5 ${isNew ? "chat-meta-settle" : ""}`}>
                <CopyButton text={e.text} label="复制回复原文" />
                {e.ts > 0 && <span className="whitespace-nowrap text-[11px] leading-5 text-ink4">{fmtClock(e.ts)}</span>}
                {e.model && (
                  <span
                    className="max-w-[180px] truncate whitespace-nowrap text-[11px] leading-5 text-ink4"
                    title={`本条回复实际调用的模型：${e.model}`}
                  >
                    {e.model}
                  </span>
                )}
                {opts?.showProfile && profileLink()}
              </div>
            )}
          </div>
        </div>
      );
    }
    if (e.type === "tool") return null;
    if (e.type === "product") {
      if (e.kind === "job" && !derived.jobMerged.has(i)) {
        return (
          <div key={i} className={`pl-[38px] ${isNew ? "chat-step-breathe" : ""}`}>
            <div className="inline-flex max-w-full items-center gap-2 rounded-full border border-line bg-card py-1 pl-3 pr-1.5 text-[12px] text-ink3 shadow-card">
              <Icon name="film" size={13} className="shrink-0 text-acc" />
              <span className="truncate font-medium text-ink">{e.title || e.text || `工单 ${e.job || ""}`}</span>
              {e.job && (
                <Link to={["jobs", e.job!]} onClick={() => onOpenJob(e.job!)} className={subtleAct}>
                  <span>打开</span>
                  <Icon name="forward" size={12} />
                </Link>
              )}
            </div>
          </div>
        );
      }
      if (e.kind !== "job") {
        return (
          <div key={i} className={`pl-[38px] ${isNew ? "chat-step-breathe" : ""}`}>
            <div className="w-full max-w-[560px] overflow-hidden rounded-2xl border border-line bg-card shadow-card">
              <div className="flex flex-wrap items-center gap-2 px-3.5 py-2.5">
                <Icon name="film" size={14} className="text-acc" />
                <span className="min-w-0 flex-1 truncate text-[13px] font-semibold tracking-[-0.01em] text-ink">
                  {e.text || e.title || "成片"}
                </span>
              </div>
              {e.url && <Video src={mediaSrc(e.url)} controls className="mx-auto block max-h-[440px] max-w-full rounded-xl" />}
              <div className="flex flex-wrap items-center gap-1 px-2.5 py-2">
                {e.url && (
                  <button
                    className={subtleAct}
                    onClick={() =>
                      onLightbox({
                        kind: "video",
                        src: mediaSrc(e.url!),
                        name: e.title || e.text || "本次渲染输出",
                      })
                    }
                  >
                    <Icon name="video" size={12} />
                    <span>预览此输出</span>
                  </button>
                )}
                {e.url && (
                  <a href={mediaSrc(e.url)} download={mediaDownloadName(e.job, e.url, e.dl, e.title)} className={subtleAct}>
                    <Icon name="download" size={12} />
                    <span>下载成片</span>
                  </a>
                )}
                {e.job && !sampleIdOf(e.job) && (
                  <SampleAdoptionMenu
                    job={e.job}
                    state={sampleAdopt[e.job]}
                    canOrganize={!busy && !sending && !loadingSession}
                    onConfirm={(organize, name) => onAdoptSample(e.job!, organize, name)}
                  />
                )}
                <span className="flex-1" />
                {e.job && (
                  <Link to={["jobs", e.job!]} onClick={() => onOpenJob(e.job!)} className={subtleAct}>
                    <span>打开工单</span>
                    <Icon name="forward" size={12} />
                  </Link>
                )}
              </div>
            </div>
          </div>
        );
      }
      return null;
    }
    if (e.type === "compaction") {
      return isNew ? (
        <div key={i} className="chat-step-breathe">
          <CompactionDivider e={e} />
        </div>
      ) : (
        <CompactionDivider key={i} e={e} />
      );
    }
    if (e.type === "error") {
      const row = failureRows.get(i);
      if (row?.hidden) return null;
      const info = row?.info || classifyChatFailure(e.text || e.error);
      const status = e.local ? "未完成" : busy ? "处理中" : "本轮已停止";
      const box = <FailureRow key={i} info={info} text={e.text || e.error || ""} count={row?.count || 1}
        status={status} onRetry={activeSid && !e.local ? onRetryTurn : undefined} />;
      return isNew ? (
        <div key={i} className="chat-step-breathe">
          {box}
        </div>
      ) : (
        box
      );
    }
    return null;
  };

  const isCardActive = isActive && answerIdx < 0;
  const effectivePlan = useMemo<PlanState | undefined>(() => {
    if (!isCardActive) return turn.plan;
    return mergePlanState(turn.activePlan, live?.plan);
  }, [isCardActive, live?.plan, turn.activePlan, turn.plan]);
  const hasTurnPlan = !!(effectivePlan && effectivePlan.steps.length > 0);
  // 执行中且有计划时由输入框正上方 FloatingPlanDock 承载清单，流内唯一工作卡不重复渲染大块 PlanChecklist；
  // 轮次结束后 hideInlinePlan 自动变为 false，由这同一张工作卡承载完整 1 行收口标题与按计划项分组抽屉
  const dockOwnsPlan = isCardActive && hasTurnPlan;
  const showActivityCard =
    activityItems.length > 0 || hasTurnPlan || (isCardActive && !live?.textStreaming);
  const activityNode = showActivityCard ? (
    <div key={`activity-${turn.foldKey}`} className="w-full min-w-0 max-w-full">
      <AgentActivityCard
        foldKey={turn.foldKey}
        items={activityItems}
        plan={effectivePlan}
        hideInlinePlan={dockOwnsPlan}
        live={isCardActive ? live : null}
        isActive={isCardActive}
        turnOutcome={turn.turnOutcome}
        showAvatar={isCardActive && !live?.textStreaming}
        open={foldOpen}
        onToggle={onToggleFold}
        onMedia={onActivityMedia}
        onOpenFile={onOpenFile}
        onOpenUrl={onOpenUrl}
        onOpenJob={onOpenJob}
        jobBases={jobBases}
        canvasCid={sessionCanvasCid}
      />
    </div>
  ) : null;

  const out: React.ReactNode[] = [];
  if (turn.userIdx != null) out.push(renderUserBubble(events[turn.userIdx], turn.userIdx));

  for (let i = turn.start; i < turn.end; i++) {
    if (i === firstFold && activityNode) out.push(activityNode);
    const e = events[i];
    if (foldSet.has(i)) {
      if (!derived.designKeep[i]) continue;
    }
    if (derived.designAll.has(i)) {
      if (derived.designKeep[i]) {
        const card = (
          <JobDesignCard
            key={i}
            e={e}
            job={derived.designKeep[i]}
            onOpenJob={onOpenJob}
            onOpenFile={onOpenFile}
            onOpenUrl={onOpenUrl}
            jobBases={jobBases}
          />
        );
        out.push(isLiveNewEvent(i) ? <div key={i} className="chat-step-breathe">{card}</div> : card);
      }
      continue;
    }
    if (derived.videoAll.has(i) && !derived.videoKeep[i]) continue;
    out.push(
      renderEv(
        e,
        i,
        i === answerIdx
          ? {
              skipThinking: foldAnswerThinking,
              showProfile: isProfileTurn,
              isLiveNew: isLiveNewEvent(i),
              showLinkCards: true,
              skipUrls: turn.turnMediaUrls,
              skipFiles: turn.turnHtmlFiles,
            }
          : { isLiveNew: isLiveNewEvent(i) },
      ),
    );
  }
  if (firstFold === turn.end && activityNode) out.push(activityNode);

  if (turnDone) {
    const showcasedHtml = turn.htmlEntries.slice(0, 3);
    for (const [p, op] of showcasedHtml) {
      out.push(
        <HtmlDeliverableCard
          key={`html-deliv-${turn.start}-${p}`}
          path={p}
          op={op}
          jobBases={jobBases}
          onOpenFile={onOpenFile}
          onOpenJob={onOpenJob}
          liveNew={isLiveNewEvent(turn.end - 1)}
        />,
      );
    }
    if (answerIdx >= 0 && showcasedHtml.length < 3) {
      const answerText = events[answerIdx].text || "";
      const linkedMediaHtmlPaths = extractMessageLinks(answerText)
        .map((item) => classifyUrl(item.url))
        .filter((d) => d.kind === "studio-media" && d.mediaKind === "html" && !!d.mediaFile)
        .map((d) => normalizeRepoRelPath(d.mediaFile!));
      out.push(
        <TurnMentionedHtmlCards
          key={`turn-html-mentions-${turn.start}`}
          text={answerText}
          excludePaths={[
            ...turn.htmlEntries.map(([p]) => p),
            ...(turn.submits ? [...turn.submits] : []),
            ...linkedMediaHtmlPaths,
          ]}
          jobBases={jobBases}
          maxCount={3 - showcasedHtml.length}
          onOpenFile={onOpenFile}
          onOpenJob={onOpenJob}
          liveNew={isLiveNewEvent(turn.end - 1)}
        />,
      );
    }
    if (turn.files?.length) {
      out.push(
        <TurnFilesCard
          key={`turn-files-${activeSid || "new"}-${turn.start}`}
          files={turn.files}
          extraCount={turn.filesMeta?.extraCount}
          truncated={turn.filesMeta?.truncated}
          onOpenFile={onFileChip}
          liveNew={isLiveNewEvent(turn.end - 1)}
        />,
      );
    }
  }

  if (isProfileTurn && answerIdx < 0) {
    out.push(
      <div key={`profile-link-${turn.start}`} className="pl-[38px]">
        {profileLink()}
      </div>,
    );
  }

  return <>{out}</>;
});

export default function ChatView({ sid, agentTaskId, draftText, draftSeq, draftSelect, draftModel, onConsumeDraft, navigate, onOpenJob, onToggleCollapsed, canvasFollow = true, visible = true, safeBottom = false }: {
  sid?: string; agentTaskId?: string; draftText?: string; draftSeq?: number; draftSelect?: string; draftModel?: string;
  onConsumeDraft?: (seq: number) => void;
  navigate: (v: string, p?: string) => void;
  /** 面板模式：在右侧画布打开工单（缺省回退路由跳转） */
  onOpenJob?: (job: string) => void;
  /** 桌面面板折叠（移动端抽屉不传） */
  onToggleCollapsed?: () => void;


  canvasFollow?: boolean;


  visible?: boolean;


  safeBottom?: boolean;
}) {
  const busState = useBus();
  const openJob = useCallback((j: string) => {
    if (onOpenJob) onOpenJob(j);
    else navigate("jobs", j);
  }, [onOpenJob, navigate]);


  const sessHref = (sid: string) => hashPath("chat", sid);
  /* 独立 chat 页（canvasFollow=false，#/chat）= 左侧竖排会话列表；
     cockpit 常驻面板 / 移动抽屉（canvasFollow=true）= 顶栏会话下拉，两者互斥 */
  const listPane = !canvasFollow;
  const chatLayoutRef = useRef<HTMLDivElement | null>(null);
  const [sessionsWidth, setSessionsWidth] = usePanelSize("studio.layout.sessions.width", null);
  const maxSessionsWidth = useCallback(
    () => Math.max(200, (chatLayoutRef.current?.clientWidth ?? 0) - 360),
    [],
  );
  const [sessions, setSessions] = useState<SessionMeta[]>([]);
  const deletedSessionIds = useRef(new Set<string>());
  const sessionRequestSeq = useRef(0);
  const [sessErr, setSessErr] = useState("");
  const [sessLoaded, setSessLoaded] = useState(false);   // 首次加载完成前空态显示「加载中」而非「还没有会话」
  /* 普通成员只有自己的会话，分组与发起人筛选没有可选项，整行不展示。 */
  const restrictedMember = !useSubPermission("sessions_team", true);


  const [sessGroup, setSessGroup] = useState<string>(() => {
    const v = localStorage.getItem("studio.sessGroup");
    return v === "front" || v === "api"
      || v === "all" || v === "running" ? v : "front";
  });
  const [sessUser, setSessUser] = useState<string>(() => {
    try { return localStorage.getItem("studio.sessUser") || ""; } catch { return ""; }
  });
  /* 置顶会话（只存本浏览器）：顺序即置顶顺序，列表渲染时据此排到最前 */
  const [pinnedIds, setPinnedIds] = useState<string[]>(readPinned);
  const pinnedRef = useRef(pinnedIds);
  pinnedRef.current = pinnedIds;

  /* 后端筛选后分页；刷新直接替换已请求窗口，当前会话详情独立于列表。 */
  const SESS_PAGE = 25;
  const sessMax = sessGroup === "front" ? 10000 : 2000;
  const [sessHasMore, setSessHasMore] = useState(false);
  const [sessTotal, setSessTotal] = useState<number | null>(null);
  const [sessLoadingMore, setSessLoadingMore] = useState(false);
  const sessLimitRef = useRef(SESS_PAGE);
  const sessionListRequest = useRef<AbortController | null>(null);
  const [groupMembers, setGroupMembers] = useState<[string, number][]>([]);
  const [menuOpen, setMenuOpen] = useState(false);
  /* 独立 chat 页移动端会话抽屉（桌面=左列，移动=抽屉） */
  const [drawerOpen, setDrawerOpen] = useState(false);

  /* 会话关键词搜索（同时匹配标题与对话文案；IME 组合期间暂缓防抖） */
  const [sessSearchInput, setSessSearchInput] = useState("");
  const [sessSearch, setSessSearch] = useState("");
  const [sessSearching, setSessSearching] = useState(false);
  const [sessComposing, setSessComposing] = useState(false);
  const clearSessSearch = useCallback(() => {
    setSessComposing(false);
    setSessSearchInput("");
    setSessSearch("");
  }, []);
  useEffect(() => {
    if (sessComposing) return;
    const next = sessSearchInput.trim();
    if (!next) {
      setSessSearch("");
      return;
    }
    const t = window.setTimeout(() => setSessSearch(next), 180);
    return () => window.clearTimeout(t);
  }, [sessSearchInput, sessComposing]);
  useEffect(() => {
    if (!listPane && !menuOpen) clearSessSearch();
  }, [listPane, menuOpen, clearSessSearch]);


  const [sessMode, setSessMode] = useState<"all" | "job" | "canvas">("all");
  const [sessJob, setSessJob] = useState<string | null>(null);
  const canvasCtx = canvasFollow ? busState.ctxCanvas : null;
  const canvasCid = canvasCtx?.cid || null;
  const canvasCidRef = useRef<string | null>(canvasCid);
  canvasCidRef.current = canvasCid;
  const [canvasSessions, setCanvasSessions] = useState<SessionMeta[]>([]);
  const canvasSessionsRef = useRef<SessionMeta[]>([]);
  canvasSessionsRef.current = canvasSessions;
  const [canvasSessLoaded, setCanvasSessLoaded] = useState(false);
  const canvasSessLoadedRef = useRef(false);
  canvasSessLoadedRef.current = canvasSessLoaded;
  const [canvasSessErr, setCanvasSessErr] = useState("");
  const canvasSessErrRef = useRef("");
  canvasSessErrRef.current = canvasSessErr;
  const mountedRef = useRef(true);
  const canvasSessionsReqSeqRef = useRef(0);
  const canvasCreateSeqRef = useRef(0);
  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      ++canvasSessionsReqSeqRef.current;
      ++canvasCreateSeqRef.current;
    };
  }, []);
  const isStillOnCanvas = useCallback((expectedCid: string | null | undefined) => {
    if (!mountedRef.current) return false;
    if (!expectedCid) return true;
    return (
      canvasCidRef.current === expectedCid &&
      bus.getBusState().ctxCanvas?.cid === expectedCid
    );
  }, []);
  const canvasSyncRef = useRef<string | null>(null);
  const pendingEditCanvasCtxRef = useRef<{ cid: string; selected_node_ids: string[] } | null>(null);
  const [dismissedSelIds, setDismissedSelIds] = useState<string[]>([]);
  const [trayPulse, setTrayPulse] = useState(false);

  const canvasSelKey = useMemo(() => {
    if (!canvasCid || busState.canvasSelection.cid !== canvasCid) return "";
    return `${canvasCid}:${busState.canvasSelection.items.map((x) => x.id).join(",")}`;
  }, [canvasCid, busState.canvasSelection]);

  useEffect(() => {
    setDismissedSelIds([]);
  }, [canvasSelKey]);

  const seenTrayPulseRef = useRef(busState.canvasTrayPulseSeq);
  useEffect(() => {
    if (seenTrayPulseRef.current === busState.canvasTrayPulseSeq) return;
    seenTrayPulseRef.current = busState.canvasTrayPulseSeq;
    setTrayPulse(true);
    const tm = window.setTimeout(() => setTrayPulse(false), 680);
    return () => window.clearTimeout(tm);
  }, [busState.canvasTrayPulseSeq]);

  const activeCanvasSel = useMemo(() => {
    if (!canvasCid || busState.canvasSelection.cid !== canvasCid) return [];
    const dismissed = new Set(dismissedSelIds);
    return busState.canvasSelection.items.filter((it) => !dismissed.has(it.id));
  }, [canvasCid, busState.canvasSelection, dismissedSelIds]);

  const reloadCanvasSessions = useCallback(async (cid: string) => {
    const reqSeq = ++canvasSessionsReqSeqRef.current;
    try {
      const res = await getCanvasSessions(cid);
      if (
        !mountedRef.current ||
        reqSeq !== canvasSessionsReqSeqRef.current ||
        canvasCidRef.current !== cid ||
        bus.getBusState().ctxCanvas?.cid !== cid
      ) {
        return null;
      }
      const normalized: SessionMeta[] = (res.items || []).map((it) => ({
        id: it.id,
        title: it.title || "新对话",
        updated: String(it.updated || ""),
        live: Boolean(it.live),
        user: it.user ?? null,
        messages: typeof it.messages === "number" ? it.messages : undefined,
        canvas_id: cid,
      }));
      canvasSessionsRef.current = normalized;
      setCanvasSessions(normalized);
      setCanvasSessErr("");
      setCanvasSessLoaded(true);
      return res;
    } catch (e: any) {
      if (
        !mountedRef.current ||
        reqSeq !== canvasSessionsReqSeqRef.current ||
        canvasCidRef.current !== cid ||
        bus.getBusState().ctxCanvas?.cid !== cid
      ) {
        return null;
      }
      canvasSessionsRef.current = [];
      setCanvasSessions([]);
      setCanvasSessErr(e instanceof Error ? e.message : "无法读取本画布对话列表");
      setCanvasSessLoaded(true);
      return null;
    }
  }, []);


  const [boot] = useState(() =>
    canvasCid
      ? { activeSid: undefined, draft: loadDraft(null, canvasCid), isNewDraft: true }
      : chatBootState(sid, currentSid(), draftText, false),
  );
  const [activeSid, setActiveSid] = useState<string | undefined>(boot.activeSid);
  const viewingAgent: string | undefined = undefined;
  const activeSidRef = useRef<string | undefined>(activeSid);
  activeSidRef.current = activeSid;
  const [activeMeta, setActiveMeta] = useState<SessionMeta | null>(null);
  const activeMetaRef = useRef<SessionMeta | null>(null);
  useEffect(() => { activeMetaRef.current = activeMeta; }, [activeMeta]);
  const [events, setEvents] = useState<Ev[]>([]);
  const eventsLenRef = useRef(0);
  eventsLenRef.current = events.length;
  /* 单调递增的事件快照请求代际：切会话、启动新直播流或发起新拉取时递增，旧响应直接丢弃 */
  const reloadGenRef = useRef(0);
  /* 流式到达事件水位与近期缓冲：同代 GET 响应在途期间若有新流事件到达，按水位单调合并而不抹掉流事件 */
  const liveEvSeqRef = useRef(0);
  const liveEvBufferRef = useRef<{ seq: number; sid: string; ev: Ev }[]>([]);
  const recordLiveEvent = useCallback((sidForEv: string, ev: Ev) => {
    const seq = ++liveEvSeqRef.current;
    const buf = liveEvBufferRef.current;
    buf.push({ seq, sid: sidForEv, ev });
    if (buf.length > 200) buf.splice(0, buf.length - 200);
  }, []);
  const mergeWithLiveArrived = useCallback((sidForEv: string, snapSeq: number, nextEvs: Ev[]): Ev[] => {
    if (liveEvSeqRef.current === snapSeq) return nextEvs;
    const arrived = liveEvBufferRef.current
      .filter((item) => item.sid === sidForEv && item.seq > snapSeq)
      .map((item) => item.ev);
    if (!arrived.length) return nextEvs;
    return mergeEventsMonotonic(nextEvs, arrived);
  }, []);


  const [eventsSid, setEventsSid] = useState<string | null>(null);


  const [input, setInput] = useState(boot.draft.text);
  /* 当前输入框是否为纯机器写入（用户未触碰）：持久层据此标 auto（见 loadDraft）。
     机器写入点（引用插入/预填/建议/策略同步）置位；用户输入与用户文本回填清零 */
  const autoTextRef = useRef(false);
  const [attachments, setAttachments] = useState<any[]>([]);
  const hasFeedbackImage = attachments.some((attachment) => attachment.feedback === true);
  /* 附件上传进度（分片上传驱动，0..1；null=未在传）：大视频单发会被 30s 代理超时
     掐断，现在自动分片+逐片进度显示，传多少看得见（.mov 上传失败过） */
  const [uploadProg, setUploadProg] = useState<{ name: string; frac: number } | null>(null);


  const [busy, setBusy] = useState(false);


  const [queued, setQueued] = useState<{ steering: string[]; followUp: string[] }>(
    { steering: [], followUp: [] });


  const [streaming, setStreaming] = useState<{
    thinking: string; text: string; toolRaw: string; toolRawName?: string;
    toolName?: string; toolArgs?: any; toolOut: string; toolImage?: string; toolImageV?: string;
    toolVideo?: string; toolVideoV?: string;
    toolStartTs?: number;
    tools?: LiveToolRun[];
    toolOrphan?: boolean; compactNote?: string; retryNote?: string;
    gateNote?: string; gateAborted?: boolean; plan?: PlanState;
  } | null>(null);
  const streamRef = useRef({
    thinking: "", text: "", toolRaw: "",
    toolRawName: undefined as string | undefined,
    toolName: undefined as string | undefined,
    toolArgs: undefined as any,
    toolOut: "",
    tools: [] as LiveToolRun[],
    toolStartTs: undefined as number | undefined,
    toolImage: undefined as string | undefined,
    toolImageV: undefined as string | undefined,
    toolVideo: undefined as string | undefined,
    toolVideoV: undefined as string | undefined,
    toolOrphan: false,
    compactNote: undefined as string | undefined,
    retryNote: undefined as string | undefined,
    gateNote: undefined as string | undefined,
    gateAborted: false,
    plan: undefined as PlanState | undefined,
  });
  const rafRef = useRef(0);
  const silentToolRawRef = useRef(false);


  const streamSidRef = useRef<string | null>(null);
  /* 断流自愈用：当前直播流的 AbortController（POST 流与 /live 重连流共用槽位）
     与最后收到事件的时刻（看门狗静默判据，见 probeLive） */
  const streamCtlRef = useRef<AbortController | null>(null);
  const lastEvAtRef = useRef(0);
  const [pickerOpen, setPickerOpen] = useState(false);


  const [llmModels, setLlmModels] = useState<{ key: string; label: string; model: string; owner?: boolean }[]>([]);
  const [llmDefault, setLlmDefault] = useState("");
  const [draftModelNotice, setDraftModelNotice] = useState("");
  const [llmChoice, setLlmChoice] = useState<string>(readModelChoice);
  /* 清单的最新值给 effect/回调里的判定用：切会话拉快照时可能晚于清单到货 */
  const modelsRef = useRef(llmModels);
  modelsRef.current = llmModels;


  const [userName, setUserName] = useState(studioUser);
  useEffect(() => studioUserChanged(() => setUserName(studioUser())), []);
  useEffect(() => {
    if (!visible) return;
    fetchModelsCached(userName)
      .then((m) => { setLlmModels(m.models || []); setLlmDefault(m.default || ""); })
      .catch(() => { /* 切换器加载失败则隐藏：后端照走默认模型 */ });
  }, [visible, userName]);
  const effModel = llmModels.some((m) => m.key === llmChoice)
    ? llmChoice : (llmDefault || (llmModels[0]?.key ?? ""));
  /* 自动同步门：切会话后自动拨一次；用户手选过就不再覆盖（含清单重拉的场景） */
  const modelSyncRef = useRef<{ sid: string | null; done: boolean; manual: boolean }>(
    { sid: null, done: false, manual: false });
  function chooseModel(key: string, manual = true) {
    if (manual) {
      modelSyncRef.current = { ...modelSyncRef.current, manual: true };
      setDraftModelNotice("");
    }
    setLlmChoice(key);
    saveModelChoice(key);
  }
  /* 新会话一律用服务端默认模型；已有会话拨到自己最后用过的模型，
     没记录或无权限（模型已下线/非本人专属）就保持当前选择 */
  function applySessionModel(sid: string | null) {
    const want = sid ? recallModel(sid) : llmDefault;
    if (!want || !modelsRef.current.some((m) => m.key === want)) return;
    chooseModel(want, false);
  }
  useEffect(() => {
    if (!llmModels.length) return;   // 等按权限过滤后的清单，免得拨到没权限的模型
    const sid = activeSid ?? null;
    const st = modelSyncRef.current;
    if ((st.done || st.manual) && st.sid === sid) return;
    modelSyncRef.current = { sid, done: true, manual: false };
    const requested = !sid && boot.isNewDraft && !canvasFollow ? draftModel : undefined;
    const preferred = availableDraftModel(llmModels, requested);
    if (preferred) chooseModel(preferred, false);
    else {
      applySessionModel(sid);
      if (requested) setDraftModelNotice("指定的对话模型当前不可用，已保留可用模型，请在输入框下方确认");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeSid, llmModels, draftModel]);
  /* 本机没记录（别的端/别的同事用过的会话）：从快照里最后一条带 model 的助手事件
     反推；同名配置认不出或不在我的清单里就保持现状 */
  function refineSessionModel(sid: string, evs: Ev[]) {
    const st = modelSyncRef.current;
    if (st.manual || st.sid !== sid) return;   // 用户已手选 / 已切走
    for (let i = evs.length - 1; i >= 0; i--) {
      const id = evs[i].model;
      if (!id) continue;
      const hits = modelsRef.current.filter((m) => m.model === id);
      if (hits.length === 1 && hits[0].key !== recallModel(sid)) {
        rememberModel(sid, hits[0].key);
        chooseModel(hits[0].key, false);
      }
      return;
    }
  }


  const [skillList, setSkillList] = useState<{ name: string; description: string; core?: boolean; kind?: string; source?: string; owner?: string }[]>([]);
  const [disabledSkills, setDisabledSkills] = useState<string[]>(() => {
    try { return JSON.parse(localStorage.getItem("studio.skills.disabled") || "[]"); }
    catch { return []; }
  });
  const [skillsOpen, setSkillsOpen] = useState(false);


  const [plusOpen, setPlusOpen] = useState(false);
  const [modelOpen, setModelOpen] = useState(false);   // 桌面外置模型按钮的下拉


  const composerRef = useRef<HTMLDivElement | null>(null);
  const composerDidMountRef = useRef(false);
  /* 区分历史快照 vs 本轮实时到达事件：历史切换不逐条闪动，直播新步轻柔呼吸出场 */
  const settledBaseRef = useRef<{ sid: string | null; count: number }>({ sid: null, count: 0 });
  const streamedAssistantKeysRef = useRef<Set<string>>(new Set());
  const [composerW, setComposerW] = useState(0);
  useEffect(() => {
    const el = composerRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver((es) => { for (const e of es) setComposerW(e.contentRect.width); });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const showModelInRow = (composerW === 0 ? (typeof window === "undefined" || window.innerWidth >= 768) : composerW >= 490) && (!busy || composerW >= 540);
  const showAtInRow = showModelInRow || composerW >= (busy ? 420 : 340);


  /* 执行模式：只有用户级全局开发开关（管理员访问名单内默认开），没有会话级切换 */
  const [devMode, setDevMode] = useState(false);
  const [developmentAllowed, setDevelopmentAllowed] = useState(false);
  const [modeSaving, setModeSaving] = useState(false);
  useEffect(() => {
    if (!visible) return;
    setDevelopmentAllowed(false);
    setDevMode(false);
    fetchMe()
      .then((me) => {
        setDevelopmentAllowed(me.development_allowed === true);
        setDevMode(me.dev_mode === true);
      })
      .catch(() => {
        setDevelopmentAllowed(false);
      });
  }, [visible, userName]);
  async function toggleDevMode(next: boolean) {
    if (modeSaving || (next && !developmentAllowed)) return;
    setModeSaving(true);
    try {
      const r = await saveDevMode(next);
      setDevMode(r.dev_mode === true);
    } catch (e: any) {
      setEvents((es) => [...es, { ts: Date.now() / 1000, type: "error", local: true, text: `开发模式保存失败：${String(e)}` }]);
    } finally { setModeSaving(false); }
  }
  useEffect(() => {
    if (!visible) return;
    fetchSkillsCached()
      .then((d) => {
        const list = d.skills || [];
        setSkillList(list);
        /* 清掉已不在技能列表里的禁用条目（skill 改名/删除）：
           否则「关 N」角标残留，技能弹层里又没有对应条目，用户没法重新启用 */
        setDisabledSkills((cur) => {
          const known = new Set(list.map((s) => s.name));
          const next = cur.filter((n) => known.has(n));
          if (next.length !== cur.length) {
            try { localStorage.setItem("studio.skills.disabled", JSON.stringify(next)); } catch { /* ignore */ }
          }
          return next;
        });
      })
      .catch(() => { /* 加载失败隐藏入口：agent 照走全量注入 */ });
  }, [visible]);
  function toggleSkill(name: string) {
    setDisabledSkills((cur) => {
      const next = cur.includes(name) ? cur.filter((x) => x !== name) : [...cur, name];
      try { localStorage.setItem("studio.skills.disabled", JSON.stringify(next)); } catch { /* ignore */ }
      return next;
    });
  }


  const [strategies, setStrategies] = useState<Strategy[]>([]);
  const [strategiesLoaded, setStrategiesLoaded] = useState(false);   // 首拉完成前空态显「技能加载中…」而非建议占位
  const [selStrategy, setSelStrategy] = useState<Strategy | null>(null);
  const [stratValues, setStratValues] = useState<Values>({});
  const [stratPickOpen, setStratPickOpen] = useState(false);
  const [stratCollapsed, setStratCollapsed] = useState(false);
  const [guideOpen, setGuideOpen] = useState(false);
  const [guidedDraft, setGuidedDraft] = useState<GuideDraft | null>(null);
  useEffect(() => { setGuideOpen(false); setGuidedDraft(null); }, [activeSid]);
  const guideContext = useRef({ activeSid, input, busy, sending: false });

  async function applyGuideDraft(draft: GuideDraft): Promise<boolean> {
    if (busy || sending) return false;
    const original = guideContext.current;
    if (input.trim() && input !== draft.text && !(await bus.askConfirm({
      title: "替换输入框里的草稿？",
      desc: "已有文字不会自动合并。确认后将换成整理好的创作需求，上传的附件会保留。",
      confirmText: "替换为创作需求", cancelText: "保留原草稿",
    }))) return false;
    const current = guideContext.current;
    if (current.activeSid !== original.activeSid || current.input !== original.input || current.busy || current.sending) return false;
    closeStrategy();
    autoTextRef.current = true;
    stratFollowRef.current = false;
    setInput(draft.text);
    setGuidedDraft(draft);
    setGuideOpen(false);
    requestAnimationFrame(() => taRef.current?.focus());
    bus.toast("创作需求已放入输入框，可以修改后再发送");
    return true;
  }
  const stratNameRef = useRef<string | null>(null);
  const stratValuesCache = useRef<Record<string, Values>>({});


  const stratSyncedRef = useRef(false);
  const stratFollowRef = useRef(false);
  useEffect(() => {
    if (!visible) return;
    fetchStrategiesCached()
      .then((d) => setStrategies(d.strategies || []))
      .catch(() => { /* 加载失败保留空态建议 */ })
      .finally(() => setStrategiesLoaded(true));
  }, [visible]);
  function selectStrategy(s: Strategy) {
    if (!s) return;
    setGuideOpen(false);
    setGuidedDraft(null);
    if (stratNameRef.current !== s.skill.name) {
      stratNameRef.current = s.skill.name;
      setStratValues(stratValuesCache.current[s.skill.name] || defaultValues(s.schema));
    }
    setSelStrategy(s);
    setStratPickOpen(false);
    setStratCollapsed(false);
    /* 点选技能不自动填提示词——同步/跟随都失效，首写只能点右下「同步到输入框」 */
    stratSyncedRef.current = false;
    stratFollowRef.current = false;
    /* 面板上移到消息区顶部——打开时解除贴底并滚到顶展示（发送后 send 会重新贴底跟随） */
    stickRef.current = false;
    requestAnimationFrame(() => scrollBoxRef.current?.scrollTo({ top: 0 }));
    taRef.current?.focus();
  }
  function closeStrategy() {
    if (selStrategy) stratValuesCache.current[selStrategy.skill.name] = stratValues;
    setSelStrategy(null);
    stratNameRef.current = null;
    stratSyncedRef.current = false;
    stratFollowRef.current = false;
    setStratCollapsed(false);
  }
  function setStratValue(key: string, v: any) {
    setStratValues((cur) => {
      const next = { ...cur, [key]: v };
      if (selStrategy) stratValuesCache.current[selStrategy.skill.name] = next;
      return next;
    });
  }
  const rendered = useMemo(
    () => (selStrategy ? renderSkillPrompt(selStrategy, stratValues) : ""),
    [selStrategy, stratValues]);


  useEffect(() => {
    if (!selStrategy || !rendered || !stratFollowRef.current) return;
    autoTextRef.current = true;
    setInput(rendered);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rendered, selStrategy]);
  const stratInSync = !!selStrategy && rendered !== "" && input === rendered;
  /* 本次选策略期间是否点过「同步到输入框」：面板头部/尾栏提示按此分三态 */
  const stratEverSynced = !!selStrategy && stratSyncedRef.current;
  function forceSyncStrat() {
    if (!rendered) return;
    stratSyncedRef.current = true;
    stratFollowRef.current = true;
    autoTextRef.current = true;
    setInput(rendered);
  }
  const stratMissing = selStrategy
    ? selStrategy.schema.filter((f) => f.required && !fieldFilled(f, stratValues))
    : [];
  /* 空态与「+」菜单共用全量策略清单 */
  const availStrategies = strategies;

  /* 技能删除（只能删自己的技能；上传入口在「技能」页） */
  async function refreshSkillLists() {
    const [r1, r2] = await Promise.all([
      fetchSkillsCached(true),
      fetchStrategiesCached(true),
    ]);
    setSkillList(r1.skills || []);
    setStrategies(r2.strategies || []);
  }
  async function onSkillDelete(name: string) {
    if (!(await bus.askConfirm({
      title: `删除技能「${name}」？`,
      desc: "将从你自己的技能目录永久删除；团队与生产技能不可删。",
      confirmText: "删除技能",
      danger: true,
    }))) return;
    try {
      await deleteSkill(name);
      await refreshSkillLists();
      bus.toast(`已删除技能：${name}`);
    } catch (err: any) {
      bus.toast(`删除失败：${String(err)}`);
    }
  }
  /* 媒体灯箱：工具行/直播行 read 到的图片/视频点击放大查看，Esc 或点遮罩关闭 */
  const [lightbox, setLightbox] = useState<{ kind: "image" | "video"; src: string; name: string } | null>(null);
  const sampleJobs = useMemo(() => events.flatMap((e) =>
    e.type === "product" && e.kind !== "job" && e.job && !sampleIdOf(e.job) ? [e.job] : []
  ), [events]);
  const { states: sampleAdopt, add: adoptAsSample, refresh: refreshSampleAdoption } = useSampleAdoption(sampleJobs, visible);
  /* 右侧/全屏交付物预览工作台：支持本地文件与已发布网页/外链，Esc/关闭钮收起 */
  const [previewTarget, setPreviewTarget] = useState<{ kind: "file"; path: string } | { kind: "url"; url: string; title?: string } | null>(null);
  const [previewLayout, setPreviewLayout] = useState<PreviewLayout>("normal");
  const [previewClosing, setPreviewClosing] = useState(false);
  const previewTimerRef = useRef<number | null>(null);
  useEffect(() => () => { if (previewTimerRef.current != null) clearTimeout(previewTimerRef.current); }, []);
  const openFile = useCallback((p: string, fullscreen = false) => {
    if (previewTimerRef.current != null) { clearTimeout(previewTimerRef.current); previewTimerRef.current = null; }
    setPreviewClosing(false);
    setPreviewLayout(fullscreen ? "fullscreen" : previewKind(p) === "html" ? "wide" : "normal");
    setPreviewTarget({ kind: "file", path: p });
  }, []);
  const openUrl = useCallback((rawUrl: string, title?: string, fullscreen = false) => {
    const desc = classifyUrl(rawUrl);
    if (desc.kind === "studio-hash" && desc.hashRoute) {
      window.location.hash = desc.hashRoute;
      return;
    }
    if (previewTimerRef.current != null) { clearTimeout(previewTimerRef.current); previewTimerRef.current = null; }
    setPreviewClosing(false);
    setPreviewLayout(fullscreen ? "fullscreen" : "wide");
    setPreviewTarget({ kind: "url", url: desc.url, title });
  }, []);
  const closePreview = useCallback(() => {
    if (!previewTarget || previewClosing) return;
    const reduced = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduced) { setPreviewTarget(null); setPreviewClosing(false); return; }
    setPreviewClosing(true);
    previewTimerRef.current = window.setTimeout(() => {
      previewTimerRef.current = null;
      setPreviewTarget(null);
      setPreviewClosing(false);
    }, 160);
  }, [previewTarget, previewClosing]);
  /* 拖入附件：dragenter/dragleave 会随子元素冒泡成对触发，用计数器判定是否在拖拽区内 */
  const dragDepth = useRef(0);
  const [dragOver, setDragOver] = useState(false);
  /* 拖入会话（左侧会话行拖到右侧）= 引用该会话，落点提示与附件拖拽分开显示 */
  const [sessDragOver, setSessDragOver] = useState(false);
  /* 会话拖到「新对话」按钮上（按钮高亮 → 松手在新对话里引用） */
  const [draftDropOver, setDraftDropOver] = useState(false);
  /* 拖拽被取消（Esc、在面板外松手、拖到别的窗口）时 dragleave 不一定补发：
     全局收尾一次，别让投放提示层挂在屏幕上 */
  useEffect(() => {
    const reset = () => { dragDepth.current = 0; setDragOver(false); setSessDragOver(false); };
    window.addEventListener("dragend", reset);
    window.addEventListener("drop", reset);
    return () => { window.removeEventListener("dragend", reset); window.removeEventListener("drop", reset); };
  }, []);
  const scrollBottomRef = useRef<HTMLDivElement>(null);
  const scrollBoxRef = useRef<HTMLDivElement>(null);


  const stickRef = useRef(true);
  const expectedRef = useRef(0);
  const isAtBottom = (el: HTMLElement, tol = 8) =>
    el.scrollTop + el.clientHeight >= el.scrollHeight - tol;
  const scrollToBottom = (behavior: ScrollBehavior = "instant") => {
    const el = scrollBoxRef.current;
    if (!el || viewingAgent) return;
    el.scrollTo({ top: el.scrollHeight, behavior });
    expectedRef.current = el.scrollTop;
  };


  const onScrollBox = () => {
    const el = scrollBoxRef.current;
    if (!el || viewingAgent) return;
    const st = el.scrollTop;
    const wasStuck = stickRef.current;
    const stuck = isAtBottom(el) ||
      !(st < expectedRef.current) &&
      ((!wasStuck && st > expectedRef.current && isAtBottom(el, 96)) || wasStuck);
    stickRef.current = stuck;
    expectedRef.current = st;
    if (!wasStuck && stuck) scrollToBottom("auto");
  };
  const onWheelBox = (e: React.WheelEvent) => {
    if (e.deltaY < 0) stickRef.current = false; // 向上滚：立即解除贴底，抢在同帧跟随之前
  };
  const onTouchMoveBox = () => {
    const el = scrollBoxRef.current;
    if (el && el.scrollTop < expectedRef.current) stickRef.current = false;
  };
  const onKeyDownBox = (e: React.KeyboardEvent) => {
    // 键盘滚动键（上滚方向）：同样在输入阶段解除贴底；下滚到底由 scroll 的 96px 重入逻辑重新贴住
    if (["PageUp", "ArrowUp", "Home"].includes(e.key) && scrollBoxRef.current === e.currentTarget) {
      stickRef.current = false;
    }
  };


  const contentRef = useRef<HTMLDivElement>(null); // 消息内容内层（rail 测量锚点）
  const [flashIdx, setFlashIdx] = useState<number | null>(null);
  const flashTimerRef = useRef(0);
  const railMsgs = useMemo(() => {
    const out: { idx: number; text: string; ts: number }[] = [];
    for (let i = 0; i < events.length; i++) {
      const e = events[i];
      if (e.type !== "user") continue;
      out.push({ idx: i, text: [e.refs?.join(" "), e.text].filter(Boolean).join("\n").trim(), ts: e.ts });
    }
    return out;
  }, [events]);
  const jumpToUserMsg = useCallback((idx: number) => {
    const box = scrollBoxRef.current;
    const el = box?.querySelector<HTMLElement>(`[data-chat-user="${idx}"]`);
    if (!box || !el) return;
    const top = el.getBoundingClientRect().top - box.getBoundingClientRect().top + box.scrollTop;
    stickRef.current = false; // 跳到中段：解除贴底，否则流式自动滚会立刻拉回片尾
    /* 近距（≤1.5 屏）滑动过去，远距直接到位——长会话跨几万像素的 smooth 动画太拖 */
    const dist = Math.abs(top - box.scrollTop);
    box.scrollTo({ top: Math.max(0, top - 12), behavior: dist > box.clientHeight * 1.5 ? "instant" : "smooth" });
    setFlashIdx(idx);
    window.clearTimeout(flashTimerRef.current);
    flashTimerRef.current = window.setTimeout(() => setFlashIdx(null), 1800);
  }, []);
  /* 新行落列表：贴底时即时跟随（pi-web 用 instant，不用 smooth，避免动画追不上内容） */
  useEffect(() => {
    if (stickRef.current) scrollToBottom("instant");
  }, [events.length]);
  /* 流式增量（每帧 rAF 批量）：贴底时跟到最新一行 */
  useEffect(() => {
    if (streaming && stickRef.current) scrollToBottom("instant");
  }, [streaming]);
  const fileRef = useRef<HTMLInputElement>(null);
  const taRef = useRef<HTMLTextAreaElement>(null);
  /* 上一条已发送消息（错误时「重试」用） */
  const lastPayloadRef = useRef<{
    text: string;
    atts: any[];
    canvasContext?: { cid: string; selected_node_ids: string[] };
  } | null>(null);

  /* 会话列表 */
  const applySessions = useCallback((items: SessionMeta[]) => {
    const next = items.filter(s => !deletedSessionIds.current.has(s.id));
    setSessions(orderByPinned(next, pinnedRef.current));
  }, []);

  const sessionQuery = useMemo(() => {
    const params = new URLSearchParams({ group: sessGroup, user: sessUser });
    if (sessSearch) params.set("q", sessSearch);
    return params.toString();
  }, [sessGroup, sessUser, sessSearch]);
  const sessionFilterKey = JSON.stringify([sessGroup, sessUser, userName]);
  const prevFilterKeyRef = useRef(sessionFilterKey);
  const prevSearchRef = useRef(sessSearch);
  const sessionScope = JSON.stringify([sessionQuery, userName]);
  const sessionScopeRef = useRef(sessionScope);
  sessionScopeRef.current = sessionScope;
  const fetchSessions = useCallback(async (target: number, more = false) => {
    // 旧直播回调不能用旧筛选发请求；刷新也不能覆盖正在加载的更大窗口。
    if (sessionScope !== sessionScopeRef.current || sessionListRequest.current) return;
    const ctl = new AbortController();
    sessionListRequest.current = ctl;
    const seq = ++sessionRequestSeq.current;
    if (more) setSessLoadingMore(true);
    try {
      {
        const d = await api<{ items: SessionMeta[]; has_more: boolean; total: number; members: [string, number][] }>(
          `/api/sessions?limit=${target}&${sessionQuery}`, { signal: ctl.signal });
        if (seq !== sessionRequestSeq.current || sessionScope !== sessionScopeRef.current) return;
        applySessions(d.items || []);
        setSessHasMore(!!d.has_more);
        setSessTotal(d.total);
        setGroupMembers(d.members || []);
      }
      sessLimitRef.current = target;
      setSessErr("");
      setSessLoaded(true);
    } catch {
      if (!ctl.signal.aborted && seq === sessionRequestSeq.current && sessionScope === sessionScopeRef.current) {
        setSessErr("会话列表加载失败，点重试再试一次。");
      }
    } finally {
      if (sessionListRequest.current === ctl) {
        sessionListRequest.current = null;
        setSessLoadingMore(false);
        setSessSearching(false);
      }
    }
  }, [sessSearch, sessionQuery, sessionScope, applySessions]);

  const reloadSessions = useCallback(() => {
    void fetchSessions(sessLimitRef.current);
    if (canvasCid) void reloadCanvasSessions(canvasCid);
  }, [fetchSessions, canvasCid, reloadCanvasSessions]);
  /* 开发模式切换会改可见范围（会话、用户技能）：立即按新范围重取 */
  useEffect(() => onDevModeChanged(() => {
    void refreshSkillLists().catch(() => {});
    reloadSessions();
  }), [reloadSessions]);
  const loadMoreSessions = useCallback(() => {
    if (!sessHasMore || sessionListRequest.current || sessLimitRef.current >= sessMax) return;
    void fetchSessions(Math.min(sessLimitRef.current + SESS_PAGE, sessMax), true);
  }, [sessHasMore, sessMax, fetchSessions]);
  const onSessionsScroll = useCallback((e: React.UIEvent<HTMLDivElement>) => {
    const el = e.currentTarget;
    if (el.scrollHeight - el.scrollTop - el.clientHeight < 240) loadMoreSessions();
  }, [loadMoreSessions]);

  const sessionPagination = sessHasMore ? (
    sessLimitRef.current >= sessMax ? (
      <div className="px-2 py-2 text-center text-[11px] leading-5 text-ink4">
        已达到当前分组 {sessMax.toLocaleString("zh-CN")} 条加载上限，可按成员筛选缩小范围。
      </div>
    ) : (
      <button onClick={loadMoreSessions} disabled={sessLoadingMore}
        className="w-full rounded-lg px-2 py-2 text-center text-[11px] text-ink4 transition hover:bg-raise hover:text-ink2 disabled:opacity-50">
        {sessLoadingMore ? "加载中…" : "加载更早的会话（还有更多）"}
      </button>
    )
  ) : null;
  /* 空列表提示：「运行中」是跨分组的实时视图，空就说明此刻没人在跑 */
  const sessEmptyText = "此刻没有正在运行的会话";

  const sessUserWant = sessUser === "__me__" ? userName : sessUser;
  // 跨组保留已选成员的零计数选项，避免 select 在无匹配结果时跳成「全部成员」。
  const memberCounts = groupMembers.some(([u]) => u === sessUserWant) || !sessUserWant
    ? groupMembers : [...groupMembers, [sessUserWant, 0] as [string, number]];
  const memberSelectOptions = <>
    <option value="">全部成员</option>
    <option value="__me__" disabled={!userName}>只看我的{userName ? `（${userName}）` : "（未登录）"}</option>
    {memberCounts.filter(([u]) => u !== userName || u === sessUser).map(([u, n]) => (
      <option key={u} value={u}>{u}（{n}）</option>
    ))}
  </>;

  function changeSessionFilter(group: string, user: string) {
    const creator = user === "__me__" ? userName : user;
    /* 「全部分组」「运行中」是跨分组范围：当前会话不必因为分组变化而取消选中 */
    const crossGroup = group === "all" || group === "running";
    if (activeSid && ((!crossGroup && activeSession?.group !== group)
        || (creator && activeSession?.user !== creator))) {
      draftIntentRef.current = true;
      setActiveSid(undefined);
      setCurrentSid(null);
      if (canvasFollow) bus.syncSid(null);
    }
    setSessGroup(group);
    setSessUser(user);
    try {
      localStorage.setItem("studio.sessGroup", group);
      localStorage.setItem("studio.sessUser", user);
    } catch { /* ignore */ }
  }
  function onSessGroupChange(group: string) { changeSessionFilter(group, sessUser); }

  /* 普通成员没有分组可切：筛选行已隐藏，这里把存量选择（以前当开发者时存的 all/api）收回前台，
     否则他们一进来就停在一个筛不出任何会话的范围里。 */
  useEffect(() => {
    if (!restrictedMember) return;
    if (sessGroup !== "front") changeSessionFilter("front", sessUser);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [restrictedMember]);
  function onSessUserChange(user: string) { changeSessionFilter(sessGroup, user); }

  useEffect(() => {
    const filterChanged = prevFilterKeyRef.current !== sessionFilterKey;
    const searchChanged = prevSearchRef.current !== sessSearch;
    prevFilterKeyRef.current = sessionFilterKey;
    prevSearchRef.current = sessSearch;
    sessLimitRef.current = SESS_PAGE;
    if (filterChanged) {
      setSessions([]);
      setSessLoaded(false);
      setSessHasMore(false);
      setSessLoadingMore(false);
      setSessTotal(null);
    } else if (searchChanged && sessSearch) {
      setSessSearching(true);
    }
    setSessErr("");
    return () => {
      ++sessionRequestSeq.current;
      sessionListRequest.current?.abort();
      sessionListRequest.current = null;
      setSessSearching(false);
    };
  }, [reloadSessions, sessionFilterKey, sessSearch]);
  /* 仅保留原有状态刷新；筛选、加载状态和当前选中行不再触发自动翻页。 */
  useEffect(() => {
    if (!visible) return;
    const refresh = () => {
      if (!document.hidden && !isIntranetOffline()) {
        reloadSessions();
        refreshSampleAdoption();
      }
    };
    const resume = () => {
      refresh();
      if (!document.hidden && !isIntranetOffline()) refreshSampleAdoption(true);
    };
    refresh();
    window.addEventListener("studio-intranet-online", resume);
    window.addEventListener("focus", resume);
    document.addEventListener("visibilitychange", resume);
    const t = setInterval(refresh, 5000);
    return () => {
      clearInterval(t);
      window.removeEventListener("studio-intranet-online", resume);
      window.removeEventListener("focus", resume);
      document.removeEventListener("visibilitychange", resume);
    };
  }, [reloadSessions, visible, refreshSampleAdoption]);


  const [jobSessions, setJobSessions] = useState<SessionMeta[] | null>(null);
  /* 工单任务 → 会话（打开「切换会话」下拉时查一次）：任务 detail.session_ids 带上了发起任务
     的会话，用来在行上标「该工单任务在跑」——agent 轮次结束但渲染/生成还没跑完是常见态，
     会话自身的 live 圈圈看不到这个。只在下拉打开时查，不做后台轮询。 */
  const [jobTaskSids, setJobTaskSids] = useState<Record<string, string>>({});
  useEffect(() => {
    if (!menuOpen || !sessJob) return;
    let alive = true;
    const qSuffix = sessSearch ? `?q=${encodeURIComponent(sessSearch)}` : "";
    api<{ job: string; sessions: SessionMeta[] }>(`/api/jobs/${encodeURIComponent(sessJob)}/sessions${qSuffix}`)
      .then((d) => { if (alive) setJobSessions(d.sessions || []); })
      .catch(() => { if (alive) setJobSessions(null); });
    return () => { alive = false; };
  }, [menuOpen, sessJob, sessSearch]);
  useEffect(() => {
    if (!menuOpen || !sessJob) return;
    let alive = true;
    api<{ id: string; type: string; status: string; detail?: { session_ids?: string[] } }[]>(
      `/api/tasks?job=${encodeURIComponent(sessJob)}`)
      .then((ts) => {
        if (!alive) return;
        const m: Record<string, string> = {};
        for (const t of ts || []) {
          if (t.status !== "queued" && t.status !== "running") continue;
          const what = t.type === "render" ? "渲染" : "生成";
          for (const sid of t.detail?.session_ids || []) if (sid) m[sid] = what;
        }
        setJobTaskSids(m);
      })
      .catch(() => { if (alive) setJobTaskSids({}); });
    return () => { alive = false; };
  }, [menuOpen, sessJob]);

  /* 切会话：只切面板状态；「画布跟随当前会话」由下方 [activeSid] effect 统一
     驱动（手动切/双实例 sync/删除回跳全走一条路，不逐点补跳） */
  function switchToSession(id: string) {
    ++canvasCreateSeqRef.current;
    draftIntentRef.current = false;
    pendingEditCanvasCtxRef.current = null;
    activeSidRef.current = id;
    setActiveSid(id); setCurrentSid(id); if (canvasFollow) bus.syncSid(id, canvasCid);
  }


  const prevActiveSidRef = useRef<string | undefined>(undefined);
  useEffect(() => {
    const prev = prevActiveSidRef.current;
    const sidChanged = prev !== activeSid;
    prevActiveSidRef.current = activeSid;
    const streamingThis = streamSidRef.current === activeSid;
    if (sidChanged) {
      ++reloadGenRef.current;
      liveEvBufferRef.current = [];
      /* 切会话重置上个会话的草稿/直播态；busy 跟「本会话流是否持流」对齐
         （只在 activeSid 真变时重置——可见性切换不得清输入框草稿） */
      /* 在飞发送（刚建会话/刚把消息交出去，尚未被接受）：文本先留在框里，
         等 clearAccepted 清，别在这里提前抹掉 */
      if (!sendingSidsRef.current.includes(sendKey(activeSid))) {
        setInput("");
        stratFollowRef.current = false; // 输入框重置为目标会话草稿 → 模板跟随失效
        setAttachments([]);
      }
      setActiveMeta(cur => cur?.id === activeSid ? cur : null);
      if (activeMetaRef.current?.id !== activeSid) activeMetaRef.current = null;
      setEditMsg(null);
      setLightbox(null);
      setPickerOpen(false);
      setQueued({ steering: [], followUp: [] }); // 队列余量属会话态，切会话先清零再对账
      clearStream();
      if (streamingThis) setBusy(true); else setBusy(false);
    }
    if (!activeSid) {
      ++reloadGenRef.current;
      settledBaseRef.current = { sid: null, count: 0 };
      streamedAssistantKeysRef.current.clear();
      setEvents([]);
      setEventsSid(null);
      return;
    }
    if (!visible) return; /* 面板不可见不拉会话快照/不连 /live（重可见时本 effect 重跑补齐） */
    let alive = true;
    const ctl = new AbortController();
    (async () => {


      if (streamingThis && (prev === undefined || prev === null)) {
        settledBaseRef.current = { sid: activeSid, count: 0 };
        setEventsSid(activeSid);
        return;
      }
      const loadGen = ++reloadGenRef.current;
      const snapSeq = liveEvSeqRef.current;
      try {
        const d = await api<{ events: Ev[]; meta?: SessionMeta }>(`/api/sessions/${activeSid}`);
        if (!alive || loadGen !== reloadGenRef.current || activeSidRef.current !== activeSid) return;
        const loadedMeta = d.meta || null;
        activeMetaRef.current = loadedMeta;
        setActiveMeta(loadedMeta);
        const nextEvs = settledEvents(d.events || []);
        const mergedEvs = mergeWithLiveArrived(activeSid, snapSeq, nextEvs);
        settledBaseRef.current = { sid: activeSid, count: nextEvs.length };
        streamedAssistantKeysRef.current.clear();
        setEvents(mergedEvs);
        setEventsSid(activeSid); // 快照替换完成：列表归属翻转为本会话，加载占位收掉
        refineSessionModel(activeSid, d.events || []);
        stickRef.current = true; // 载入会话：重置为贴底态
        requestAnimationFrame(() => { if (stickRef.current) scrollToBottom("instant"); });
        setTimeout(() => { if (stickRef.current) scrollToBottom("instant"); }, 60);
      } catch {
        if (alive && loadGen === reloadGenRef.current && activeSidRef.current === activeSid) {
          settledBaseRef.current = { sid: activeSid, count: 0 };
          setEvents([]);
          setEventsSid(activeSid);
        } // 拉取失败：落空态，不让加载占位永转
      }
      if (!alive || loadGen !== reloadGenRef.current || activeSidRef.current !== activeSid) return;
      if (streamSidRef.current === activeSid) return; // 本轮事件已由 POST 流推送，勿再开 /live 双份
      try {


        const prevCtl = streamCtlRef.current;
        if (prevCtl && prevCtl !== ctl) { streamCtlRef.current = null; prevCtl.abort(); }
        streamCtlRef.current = ctl; // 纳入断流看门狗：刷新/切回后的 /live 流静默死掉，
        // probeLive 也能探到并重连——此前只有 POST 发送流在监管内，这条流死了要手动刷新
        await attachLive(activeSid, (ev: Ev) => {
          lastEvAtRef.current = Date.now();
          handleStreamEvent(activeSid, ev);
        }, ctl.signal);
        // /live 正常结束 = 轮次已完（它不发 done 事件，直接断流）→ 重载落盘
        // 事件对账 + 清 busy（旧口径靠看门狗 10s 后才对账，期间 UI 一直显示处理中）；
        // 切会话 abort / 看门狗接管重挂都不走这里（ctl 不再是自己）
        if (streamCtlRef.current === ctl && activeSidRef.current === activeSid) {
          const m = activeMetaRef.current?.id === activeSid ? activeMetaRef.current : null;
          finishWatchedSession(activeSid, { title: m?.title, job: m?.last_job || undefined });
          clearStream(); setBusy(false); reloadEvents(activeSid);
        }
      } catch { /* 无进行中轮次或连接中断：probeLive 对账兜底 */ }
      if (streamCtlRef.current === ctl) streamCtlRef.current = null;
    })();
    return () => { alive = false; ctl.abort(); };
  }, [activeSid, visible]);


  useEffect(() => {
    /* 在飞发送（新会话首发/刚发出）：文本还没被服务端接受，不拿草稿覆盖它 */
    if (sendingSidsRef.current.includes(sendKey(activeSid)) && !compactingSids.includes(activeSid || "")) return;
    const d = loadDraft(activeSid || null, canvasCid);
    setInput(d.text);
    autoTextRef.current = d.auto;
  }, [activeSid, canvasCid]);
  useEffect(() => {


    if (autoTextRef.current) return;
    saveDraft(activeSid || null, input, false, canvasCid);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [input]);


  useEffect(() => {
    if (!canvasFollow || !busState.syncSidSeq) return;
    // 画布模式仅采纳同画布 cid 的同步信号，杜绝跨画布串联
    if (canvasCid && busState.syncSidCid !== canvasCid) return;
    if (!canvasCid && busState.syncSidCid) return;
    if ((busState.syncSid || undefined) !== activeSid) {
      setActiveSid(busState.syncSid || undefined);
    }
  }, [busState.syncSidSeq, busState.syncSid, busState.syncSidCid, canvasFollow, canvasCid, activeSid]);

  /* 工单页「发送到对话」：下拉切本工单模式并展开（信号驱动，面板只在工单页挂载，调用方也在工单页） */
  useEffect(() => {
    if (!busState.jobFilterSeq) return;
    if (busState.jobFilterJob) { setSessJob(busState.jobFilterJob); setSessMode("job"); }
    setMenuOpen(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [busState.jobFilterSeq]);


  const jobSyncRef = useRef<string | null | undefined>(undefined);
  const [alignedJob, setAlignedJob] = useState<string | null>(null);
  /* 用户主动开草稿（「改工单」/新对话）后，不要被下方的会话兜底自动切回旧会话 */
  const draftIntentRef = useRef(boot.isNewDraft);
  /* 画布↔会话双向跟随的豁免旗标：画布驱动的自动切会话不反推画布（见 [activeSid] effect） */
  const followSkipRef = useRef(false);
  const followBootRef = useRef(true); // 首帧豁免：URL/书签落点优先，不被上次会话拽走
  /* 节点画布 v3 会话生命周期：切换画布时立即同步复位会话与流状态，并用 (expectedCid, reqSeq) 拦截迟到回调 */
  const prevCanvasCidRef = useRef<string | null>(canvasCid);
  useEffect(() => {
    const cidChanged = prevCanvasCidRef.current !== canvasCid;
    prevCanvasCidRef.current = canvasCid;
    if (cidChanged) {
      ++canvasSessionsReqSeqRef.current;
      ++canvasCreateSeqRef.current;
      ++reloadGenRef.current;
      streamCtlRef.current?.abort();
      streamCtlRef.current = null;
      streamSidRef.current = null;
      liveEvBufferRef.current = [];
      pendingEditCanvasCtxRef.current = null;
      lastPayloadRef.current = null;
      canvasSyncRef.current = null;
      activeMetaRef.current = null;
      activeSidRef.current = undefined;
      setActiveMeta(null);
      setActiveSid(undefined);
      setEvents([]);
      setEventsSid(null);
      clearStream();
      setBusy(false);
      setQueued({ steering: [], followUp: [] });
      canvasSessionsRef.current = [];
      setCanvasSessions([]);
      setCanvasSessLoaded(false);
      setCanvasSessErr("");
    }
    if (!canvasCid) {
      canvasSyncRef.current = null;
      canvasSessionsRef.current = [];
      setCanvasSessions([]);
      setCanvasSessLoaded(false);
      setCanvasSessErr("");
      return;
    }
    setSessJob(null);
    setSessMode("canvas");
    if (!visible) return;
    if (canvasSyncRef.current === canvasCid) return;
    const expectedCid = canvasCid;
    canvasSyncRef.current = expectedCid;
    draftIntentRef.current = false;
    let alive = true;
    setCanvasSessLoaded(false);
    setCanvasSessErr("");
    void reloadCanvasSessions(expectedCid).then((res) => {
      if (
        !alive ||
        !isStillOnCanvas(expectedCid) ||
        draftIntentRef.current
      ) {
        return;
      }
      if (res?.last_session_id) {
        followSkipRef.current = true;
        activeSidRef.current = res.last_session_id;
        setActiveSid(res.last_session_id);
        setCurrentSid(res.last_session_id);
        bus.syncSid(res.last_session_id, expectedCid);
      } else {
        activeSidRef.current = undefined;
        setActiveSid(undefined);
        setCurrentSid(null);
        bus.syncSid(null, expectedCid);
        setEvents([]);
        setEventsSid(null);
      }
    });
    return () => { alive = false; };
  }, [canvasCid, visible, reloadCanvasSessions, isStillOnCanvas]);

  useEffect(() => {
    const job = busState.ctxJob;


    if (canvasCid || (!canvasFollow && boot.isNewDraft)) return;
    /* 开单 → 下拉自动锁「本工单」过滤；离单（回列表/切视图）→ 回「全部」。
       与下方会话自动同步配套：打开工单后左面板只列该单的会话且停在最近动过的一条 */
    if (job) { setSessJob(job); setSessMode("job"); }
    else { setSessJob(null); setSessMode("all"); }
    if (!visible) return;
    if (jobSyncRef.current === job) return;  // 同一 ctxJob（含首次挂载 null）只同步一次
    jobSyncRef.current = job;
    setAlignedJob(null);
    draftIntentRef.current = false;   // 换画布 = 重新跟随画布，上一张单的草稿意图不沿用
    let alive = true;
    let aligned = false;
    const markAligned = () => { aligned = true; setAlignedJob(job); };
    (async () => {
      if (!job) {
        /* 没开单（移动抽屉从非工单页拉起）：没会话时落到最近一条，便于接着聊 */
        if (activeSid) return;
        try {
          const d = await api<{ items: SessionMeta[] }>(`/api/sessions?limit=1&include=`);
          const newest = (d.items || [])[0];
          /* 期间若已明确起新会话（用户点「+新对话」，或外部页面如创作雷达「复刻」带来的预填），
             不把最近一条顶上来——否则刚拉起的新会话会被这条异步回跳覆盖 */
          if (!alive || !newest || draftIntentRef.current) return;
          setActiveSid(newest.id); setCurrentSid(newest.id); bus.syncSid(newest.id);
        } catch { /* 拉不到就留草稿态 */ }
        return;
      }
      /* 画布工单是权威：面板会话对不上这单就换过来，别让「生成中」的画布配别的对话。
         新开的工单可能还没被会话索引收进来，短暂轮询几次；期间先回落草稿，
         不把上一张单（或后台流水线）的会话挂在这张单上 */
      let cur = activeSid;
      let cleared = false;
      for (let i = 0; i < 4; i++) {
        let ss: JobSessionRow[] = [];
        try {
          const d = await api<{ sessions: JobSessionRow[] }>(`/api/jobs/${job}/sessions`);
          ss = d.sessions || [];
        } catch {
          if (alive) markAligned();
          return;
        }
        if (!alive) return;
        if (draftIntentRef.current) { markAligned(); return; }
        const pick = pickSessionForJob({
          activeSid: cur, rows: ss,
          streaming: !!cur && streamSidRef.current === cur, // 本实例正持 POST 流
        });
        if (pick.kind === "switch") {
          draftIntentRef.current = false;
          followSkipRef.current = true; // 画布驱动的自动切会话：不反推画布（防开单→切会话→再跳单乒乓）
          setActiveSid(pick.sid); setCurrentSid(pick.sid); bus.syncSid(pick.sid);
          markAligned();
          return;
        }
        if (pick.kind === "keep") { markAligned(); return; }
        if (!cleared) {
          cleared = true;
          setActiveSid(undefined); setCurrentSid(null); bus.syncSid(null);
          cur = undefined;
          markAligned();
        }
        if (i < 3) await new Promise((r) => setTimeout(r, 4000));
      }
    })();
    return () => {
      alive = false;
      if (job && !aligned && jobSyncRef.current === job) jobSyncRef.current = undefined;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [busState.ctxJob, visible]);

  /* 工单会话迟到兜底：上面的轮询只跑十几秒，而 /api/jobs/<job>/sessions 是索引的已构建快照
     （服务刚重启、索引刚补时会先回空）。会话列表每 5s 刷新一次，出现本工单的会话就补上——
     否则面板会一直停在草稿，看起来就像「这张单的会话找不到了」。 */
  useEffect(() => {
    if (sessSearch || canvasCid) return;
    if (busState.jobFeedbackDrafts.some((draft) => draft.job === busState.ctxJob)) return;
    const sid = fallbackSessionForJob({
      job: busState.ctxJob,
      sessions, activeSid, draftIntent: draftIntentRef.current,
    });
    if (!sid) return;
    followSkipRef.current = true;   // 与上面的自动切会话同口径：不反推画布
    setActiveSid(sid); setCurrentSid(sid); bus.syncSid(sid);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessions, activeSid, busState.ctxJob, canvasCid, sessSearch]);


  useEffect(() => {
    if (followBootRef.current) { followBootRef.current = false; return; }
    if (!canvasFollow || canvasCid) return; // 独立 chat 页与节点画布页：切会话绝不拽去工单页
    if (!activeSid) return; // 草稿态（新对话）不牵动画布
    if (followSkipRef.current) { followSkipRef.current = false; return; }
    const s = sessions.find((x) => x.id === activeSid);
    const j = s?.last_job || ((s?.jobs || []).length === 1 ? s!.jobs![0] : null);
    /* 样本页当前样本的 id 就是来源工单号：会话把裸样本号记成最后触碰的工单时不算别的单，
       否则切会话会把样本页拽到一张不存在（或另有内容）的生产工单上 */
    if (j && !sameJob(j, busState.ctxJob)) openJob(j);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeSid]);


  const sessionRouteRef = useRef({ sid, canvasFollow });
  useEffect(() => {
    const previous = sessionRouteRef.current;
    sessionRouteRef.current = { sid, canvasFollow };
    if (canvasFollow) return;
    /* 路由变化先接管会话；只有本地切会话才写回 URL，避免旧会话与新路由互相覆盖。 */
    if (previous.sid !== sid || previous.canvasFollow) {
      const fromRoute = sid === undefined ? activeSid : saneSid(sid);
      draftIntentRef.current = sid === "new";
      setCurrentSid(fromRoute || null);
      if (fromRoute !== activeSid) {
        setActiveSid(fromRoute);
        return;
      }
    }
    const target = hashPath("chat", activeSid || (sid === "new" ? "new" : undefined));
    if (location.hash !== target) location.hash = target;
  }, [activeSid, canvasFollow, sid]);


  const seenFocusSeq = useRef(visible ? 0 : busState.focusSeq);
  useEffect(() => {
    if (!visible || !busState.focusSeq || seenFocusSeq.current === busState.focusSeq) return;
    seenFocusSeq.current = busState.focusSeq;
    taRef.current?.focus();
  }, [visible, busState.focusSeq]);
  /* 元素引用 → 插入输入框（以 ref 基线消费 insertSeq，避免新挂载重放历史插入） */
  const seenInsertSeq = useRef(busState.insertSeq);
  useEffect(() => {
    if (!busState.insertSeq || seenInsertSeq.current === busState.insertSeq || !busState.insertText) return;
    seenInsertSeq.current = busState.insertSeq;
    const t = busState.insertText;
    const ta = taRef.current;
    setInput((cur) => {
      let at = cur.length;
      if (ta && document.activeElement === ta && ta.selectionStart != null) at = ta.selectionStart;
      const before = cur.slice(0, at), after = cur.slice(at);
      const gap = before && !/\s$/.test(before) ? " " : "";
      return before + gap + t + (after && !/^\s/.test(after) ? " " : "") + after;
    });
    /* 空框/纯机器框 → 插入后仍是机器文本；框里已有用户文字 → 插入后算用户草稿 */
    autoTextRef.current = autoTextRef.current || input.trim() === "";
    stratFollowRef.current = false; // 框被引用改动 → 模板跟随失效
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [busState.insertSeq]);
  useEffect(() => {
    if (!busState.newDraftSeq) return;
    stratFollowRef.current = false; // 新对话预填/beginDraft 文本 → 框不再是纯模板
    startDraft();
    if (busState.draftPrefill) { autoTextRef.current = true; setInput(busState.draftPrefill); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [busState.newDraftSeq]);
  useEffect(() => {
    if (!busState.prefillSeq || !busState.draftPrefill) return;
    stratFollowRef.current = false;
    autoTextRef.current = true;
    setInput(busState.draftPrefill);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [busState.prefillSeq]);

  /* 外部预填作为仅供 /chat/new 消费的一次性请求：应用后立刻清除，避免从会话资料页返回时重放抢焦点；
     不在应用前提前覆盖 localStorage 原草稿，并仅在输入框内容仍匹配请求时选中占位词。 */
  useEffect(() => {
    if (draftText === undefined || canvasFollow) return;
    if (sid && sid !== "new") return;
    startDraft();
    setInput(draftText);
    autoTextRef.current = false;
    stratFollowRef.current = false;
    if (draftSeq !== undefined) onConsumeDraft?.(draftSeq);
    const rafId = requestAnimationFrame(() => {
      const ta = taRef.current;
      if (!ta || ta.value !== draftText) return;
      ta.focus();
      if (draftSelect) {
        const at = draftText.indexOf(draftSelect);
        if (at >= 0) ta.setSelectionRange(at, at + draftSelect.length);
      }
    });
    return () => cancelAnimationFrame(rafId);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draftText, draftSeq, sid]);


  const autoSeenRef = useRef<Set<string>>(new Set());
  const autoBaselineSidRef = useRef<string | null | undefined>(undefined);
  useEffect(() => {


    const activeMetaMatches = activeMeta?.id === activeSid ? activeMeta : null;
    const activeMetaRefMatches = activeMetaRef.current?.id === activeSid ? activeMetaRef.current : null;
    if (canvasCid || activeMetaMatches?.canvas_id || activeMetaRefMatches?.canvas_id) return; // 画布模式及 #/chat 中的画布绑定会话严禁自动跳去工单页
    if (events.length === 0) return;
    /* 乱序/陈旧快照（翻阅对话中切走又切回）：这份列表不属于当前前台会话，跳过——
       既不按新会话的名字花基线，也不拿旧会话的事件触发跳转 */
    const evSid = eventsSid ?? activeSid;
    if (evSid !== activeSid) return;
    const sidKey = evSid || "_new";
    if (autoBaselineSidRef.current !== sidKey) {
      autoBaselineSidRef.current = sidKey;
      for (const j of collectDesignJobs(events)) autoSeenRef.current.add(j);
      return;
    }
    /* 对话在前台 = 本实例可见 + tab 未后台；不在前台的新出单只标记，翻回来不补跳 */
    const inForeground = visible && !document.hidden;
    for (const e of events) {
      let job: string | null = null;
      const dj = canvasFollow ? designJobOf(e) : null;
      if (dj) job = dj;
      else if (e.type === "product" && e.kind === "job" && e.job) job = e.job;
      if (!job || autoSeenRef.current.has(job)) continue;
      autoSeenRef.current.add(job);
      if (!inForeground) continue;
      if (busState.ctxJob !== job) navigate("jobs", job);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [events]);
  /* 面板/FAB 呼吸点跟随本实例的轮次；卸载时收回（面板只挂在工单页/画布页，离开即卸载，
     不收回会让角标一直呼吸） */
  useEffect(() => { bus.setLive(busy); return () => { if (busy) bus.setLive(false); }; }, [busy]);
  const isCanvasSessionMatched = useCallback(
    (sidToCheck?: string | null) => {
      const cidNow = canvasCidRef.current;
      if (!cidNow) return true;
      if (!canvasSessLoadedRef.current || Boolean(canvasSessErrRef.current)) return false;
      if (!sidToCheck) return true;
      return (
        (activeMetaRef.current?.id === sidToCheck && activeMetaRef.current?.canvas_id === cidNow) ||
        canvasSessionsRef.current.some((cs) => cs.id === sidToCheck)
      );
    },
    [],
  );

  const canvasSessionReady =
    !canvasCid ||
    (canvasSessLoaded &&
      !canvasSessErr &&
      (!activeSid ||
        (activeMeta?.id === activeSid && activeMeta?.canvas_id === canvasCid) ||
        canvasSessions.some((cs) => cs.id === activeSid)));

  useEffect(() => {
    if (!canvasCid) return;
    const ownedBusy = busy && canvasSessionReady;
    const label = ownedBusy ? canvasLiveToolLabel(streaming?.toolName) : undefined;
    bus.setCanvasAgentBusy(canvasCid, ownedBusy, label);
    return () => {
      if (ownedBusy) bus.setCanvasAgentBusy(canvasCid, false);
    };
  }, [canvasCid, busy, canvasSessionReady, streaming?.toolName]);
  /* 任务终态 → 画布刷新的轮询不在这里：助手面板只在工单页挂载，任务监听随画布页
     按工单过滤拉取（JobDetail），在跑会话数角标由 App 轮询 /api/agent/active */


  function startDraft() {
    ++canvasCreateSeqRef.current;
    ++reloadGenRef.current;
    liveEvBufferRef.current = [];
    draftIntentRef.current = true;
    pendingEditCanvasCtxRef.current = null;
    activeSidRef.current = undefined;
    setActiveSid(undefined);
    setCurrentSid(null);
    bus.syncSid(null, canvasCid);


    settledBaseRef.current = { sid: null, count: 0 };
    streamedAssistantKeysRef.current.clear();
    setEvents([]);
    setEventsSid(null);


    const job = visible && !canvasCid ? busState.ctxJob : null;
    if (job) {
      const cur = loadDraft(null, canvasCid);


      if (!cur.text.trim() || cur.auto || /^@(?:工单|样本):\S+\s*$/.test(cur.text)) {
        const ref = `${ctxRefText(job)} `;
        if (cur.text !== ref) {
          saveDraft(null, ref, true, canvasCid);
          autoTextRef.current = true;
          stratFollowRef.current = false; // 框变 @jobs/@样本 预填 → 模板跟随失效
          if (activeSid === undefined) setInput(ref);
        }
      }
    }
    taRef.current?.focus();
  }

  /* 会话拖到「新对话」按钮上：开一张空白对话，并在它的输入框里引用这个会话。
     startDraft 可能按工单/样本上下文预填引用（落草稿+setInput），所以先让它跑完，
     再读回它落的草稿追加本会话引用——直接 setInput 会被切换会话时的草稿回读盖掉。 */
  function startDraftWithRef(sid: string) {
    startDraft();
    const token = sessionRefText(sid);
    const cur = loadDraft(null, canvasCid);
    const text = cur.text.includes(token) ? cur.text.trim() : `${cur.text.trimEnd()} ${token}`.trim();
    const ref = `${text} `;
    saveDraft(null, ref, true, canvasCid);
    autoTextRef.current = true;
    stratFollowRef.current = false;
    setInput(ref);
    taRef.current?.focus();
  }

  /* ── 会话改名 / 删除（交互对齐 pi-web：hover 出按钮，改名=行内输入，删除=行内确认）──
     renaming 用 ref 镜像：Escape 取消后输入框卸载触发的 blur 不再重复提交 */
  const [renaming, setRenamingState] = useState<{ sid: string; val: string } | null>(null);
  const renamingRef = useRef<{ sid: string; val: string } | null>(null);
  const setRenaming = (r: { sid: string; val: string } | null) => {
    renamingRef.current = r;
    setRenamingState(r);
  };
  const [confirmDelSid, setConfirmDelSid] = useState<string | null>(null);

  function startRename(s: SessionMeta) {
    setRenaming({ sid: s.id, val: s.title || "新对话" });
    setConfirmDelSid(null);
  }
  function startDelete(sid: string) {
    setConfirmDelSid(sid);
    setRenaming(null);
  }
  async function commitRename() {
    const r = renamingRef.current;
    if (!r) return;
    setRenaming(null);
    const s = sessions.find((x) => x.id === r.sid);
    const next = r.val.trim();
    if (!s || next === (s.title || "").trim()) return;
    try {
      await api(`/api/sessions/${r.sid}`, { method: "PATCH", body: JSON.stringify({ name: next }) });
      reloadSessions();
    } catch (e: any) {
      setSessErr(`改名失败：${String(e)}`);
    }
  }

  /* 置顶/取消置顶：只改本浏览器的偏好（localStorage）并就地重排，不请求后端 */
  function togglePin(s: SessionMeta) {
    const ids = nextPinned(pinnedRef.current, s.id);
    pinnedRef.current = ids;
    setPinnedIds(ids);
    writePinned(ids);
    setSessions((prev) => orderByPinned(prev, ids));
  }


  async function doDelete(sid: string) {
    setConfirmDelSid(null);
    if (pinnedRef.current.includes(sid)) {   // 删掉的会话不该在置顶偏好里留残号
      const ids = pinnedRef.current.filter((x) => x !== sid);
      pinnedRef.current = ids;
      setPinnedIds(ids);
      writePinned(ids);
    }
    unwatchSession(sid);
    deletedSessionIds.current.add(sid);
    ++sessionRequestSeq.current;
    setSessions(prev => prev.filter(x => x.id !== sid));
    if (canvasCid) {
      setCanvasSessions(prev => prev.filter(x => x.id !== sid));
    }
    const expectedCanvasCid = canvasCidRef.current;
    try {
      await api(`/api/sessions/${sid}`, { method: "DELETE" });
    } catch (e: any) {
      deletedSessionIds.current.delete(sid);
      ++sessionRequestSeq.current;
      if (!mountedRef.current) return;
      bus.toast(`删除失败：${String(e)}`);
      reloadSessions();
      if (expectedCanvasCid && isStillOnCanvas(expectedCanvasCid)) void reloadCanvasSessions(expectedCanvasCid);
      return;
    }
    if (!mountedRef.current || (expectedCanvasCid && !isStillOnCanvas(expectedCanvasCid))) return;
    lastPayloadRef.current = null;
    if (activeSidRef.current === sid) {
      ++reloadGenRef.current;
      setEvents([]);
      setEventsSid(null);
      setAttachments([]);
      sessionStorage.removeItem(draftKey(sid, expectedCanvasCid));
      const pool = expectedCanvasCid
        ? canvasSessionsRef.current.filter((x) => x.id !== sid)
        : sessions.filter((x) => x.id !== sid);
      if (pool.length) switchToSession(pool[0].id);
      else startDraft();
    }
    reloadSessions();
    if (expectedCanvasCid && isStillOnCanvas(expectedCanvasCid)) void reloadCanvasSessions(expectedCanvasCid);
  }

  /* 引用（人设/样本/特效/BGM/jobs）统一以纯文本写进输入框（再点一次从输入框移除） */
  function insertRefText(r: string) {
    setInput((v) => {
      if (v.includes(r)) return v.replace(r, "").replace(/\s{2,}/g, " ").trim();
      const sep = v && !/\s$/.test(v) ? " " : "";
      return v + sep + r + " ";
    });
    autoTextRef.current = autoTextRef.current || input.trim() === "";
    stratFollowRef.current = false;
    taRef.current?.focus();
  }

  /* 拖进来的会话：正文插 `@会话:<sid>`（不抄标题）。
     按 sid 判重（同一会话再拖一次 = 移除） */
  function insertSessionRef(sid: string) {
    const token = sessionRefText(sid);
    setInput((v) => {
      const re = new RegExp(`@(?:会话|session)\\s*[:：]\\s*${sid}(?:「[^」]*」)?`, "i");
      if (re.test(v)) return v.replace(re, "").replace(/[ \t]{2,}/g, " ").trim();
      const sep = v && !/\s$/.test(v) ? " " : "";
      return v + sep + token + " ";
    });
    autoTextRef.current = autoTextRef.current || input.trim() === "";
    stratFollowRef.current = false;
    taRef.current?.focus();
  }

  /* 粘贴附件：截图（Ctrl+V）或从文件管理器复制的文件，直接进附件列表。
    只有剪贴板带文件时才拦截默认行为，纯文本粘贴不受影响 */
  const onPasteTa = (e: React.ClipboardEvent) => {
    const files = e.clipboardData?.files;
    if (files && files.length > 0) {
      e.preventDefault();
      onFiles(files);
    }
  };

  /* 拖入附件（整个对话主区都是投放区）：图片/视频/文档落到附件列表，与 📎 上传同一条管线 */
  const hasDragFiles = (e: React.DragEvent) =>
    Array.from(e.dataTransfer?.types || []).includes("Files");
  const hasDragSession = (e: React.DragEvent) =>
    Array.from(e.dataTransfer?.types || []).includes(SESSION_DND_MIME);
  /* 拖拽数据里的会话 sid：本页拖的行带私有 MIME，外部拖进来的纯文本也认 */
  const sessDropSid = (e: React.DragEvent) => {
    let sid = "";
    try {
      const d = JSON.parse(e.dataTransfer.getData(SESSION_DND_MIME) || "{}");
      sid = String(d.sid || "");
    } catch { /* 非本页数据：退回下面从纯文本里取 sid */ }
    if (!sid) {
      const m = /@(?:会话|session)\s*[:：]\s*([0-9a-z-]+)/i.exec(e.dataTransfer.getData("text/plain") || "");
      sid = m ? m[1] : "";
    }
    return sid;
  };
  /* 「新对话」按钮既是投放点也是普通按钮：只接管会话拖拽，其余事件照旧 */
  const draftDropProps = {
    onDragEnter: (e: React.DragEvent) => {
      if (!hasDragSession(e)) return;
      e.preventDefault();
      e.stopPropagation();
      setDraftDropOver(true);
    },
    onDragOver: (e: React.DragEvent) => {
      if (!hasDragSession(e)) return;
      e.preventDefault();
      e.stopPropagation();
      e.dataTransfer.dropEffect = "copy";
    },
    onDragLeave: (e: React.DragEvent) => {
      /* 子元素间移动也会触发 dragleave：指针还在按钮里就不清高亮 */
      if (!hasDragSession(e)) return;
      if (e.currentTarget.contains(e.relatedTarget as Node | null)) return;
      setDraftDropOver(false);
    },
    onDrop: (e: React.DragEvent) => {
      if (!hasDragSession(e)) return;
      e.preventDefault();
      e.stopPropagation();
      setDraftDropOver(false);
      const sid = sessDropSid(e);
      if (sid) { setDrawerOpen(false); setMenuOpen(false); startDraftWithRef(sid); }
    },
  };
  const onDragEnterBox = (e: React.DragEvent) => {
    const sess = hasDragSession(e);
    if (!sess && !hasDragFiles(e)) return;
    e.preventDefault();
    dragDepth.current += 1;
    if (sess) setSessDragOver(true);
    else setDragOver(true);
  };
  const onDragOverBox = (e: React.DragEvent) => {
    if (!hasDragSession(e) && !hasDragFiles(e)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "copy";
  };
  const onDragLeaveBox = () => {
    /* dragenter/dragleave 随子元素成对冒泡：计数归零才算真正离开（文件/会话共用一个计数） */
    dragDepth.current = Math.max(0, dragDepth.current - 1);
    if (dragDepth.current === 0) { setDragOver(false); setSessDragOver(false); }
  };
  const onDropBox = (e: React.DragEvent) => {
    if (hasDragSession(e)) {
      /* 左侧会话拖进来 = 引用该会话：正文插 @会话:<sid>，再拖一次即移除 */
      e.preventDefault();
      dragDepth.current = 0;
      setSessDragOver(false);
      const sid = sessDropSid(e);
      if (sid) insertSessionRef(sid);
      return;
    }
    if (!hasDragFiles(e) || !e.dataTransfer.files?.length) return;
    e.preventDefault();
    dragDepth.current = 0;
    setDragOver(false);
    onFiles(e.dataTransfer.files);
    taRef.current?.focus();
  };

  /* 草稿态附件只记本地 File（会话还没建、无法上传），send 时有了 sid 再统一上传 */
  const draftKind = (name: string, type: string) => {
    const ext = name.slice(name.lastIndexOf(".")).toLowerCase();
    if ([".mp4", ".mov", ".webm", ".mkv", ".avi"].includes(ext) || type.startsWith("video/")) return "video";
    if ([".png", ".jpg", ".jpeg", ".webp", ".gif"].includes(ext) || type.startsWith("image/")) return "image";
    return "doc";
  };

  /* 带进度的附件上传：分片粒度回调 0..1 刷进度条；单发小文件只有 0→1 一跳（不显） */
  async function uploadProgressive(sid: string, f: File, fileIdx: number, fileTotal: number) {
    const label = fileTotal > 1 ? `${f.name}（${fileIdx + 1}/${fileTotal}）` : f.name;
    setUploadProg({ name: label, frac: 0 });
    return uploadFile(sid, f, (frac) => setUploadProg({ name: label, frac }));
  }

  async function onFiles(files: FileList | null) {
    if (!files) return;
    const list = Array.from(files);
    for (let fi = 0; fi < list.length; fi++) {
      const f = list[fi];
      try {
        if (!activeSid) {
          const kind = draftKind(f.name, f.type);
          setAttachments((a) => [...a, {
            name: f.name, kind, file: f,
            url: kind === "image" || kind === "video" ? URL.createObjectURL(f) : undefined,
          }]);
        } else {
          const up = await uploadProgressive(activeSid, f, fi, list.length);
          setAttachments((a) => [...a, up]);
        }
      } catch (e: any) {
        setEvents((es) => [...es, { ts: Date.now() / 1000, type: "error", local: true, text: `附件上传失败（${f.name}）：${String(e)}` }]);
      } finally {
        if (fi === list.length - 1) setUploadProg(null);   // 最后一个传完/失败都收起进度条
      }
    }
  }

  /* 把 ref 刷进 state；全空则收起整个流式面板 */
  const flushStream = () => {
    const s = streamRef.current;
    if (!s.thinking && !s.text && !s.toolRaw && !s.toolName && !s.tools.length && !s.toolOut && !s.compactNote && !s.retryNote && !s.gateNote && !s.plan) {
      setStreaming(null);
    } else setStreaming({ ...s });
  };
  const scheduleFlush = () => {
    if (!rafRef.current) {
      rafRef.current = requestAnimationFrame(() => { rafRef.current = 0; flushStream(); });
    }
  };

  /* 清掉流式增量缓冲（本轮结束/发送新消息时调用；工具收口时保留 delta 态 plan） */
  const clearStream = (opts?: { keepPlan?: boolean; completedCall?: string }) => {
    if (rafRef.current) { cancelAnimationFrame(rafRef.current); rafRef.current = 0; }
    silentToolRawRef.current = false;
    const preservedPlan = opts?.keepPlan ? streamRef.current.plan : undefined;
    const tools = opts?.completedCall ? streamRef.current.tools.filter((run) => run.id !== opts.completedCall) : [];
    const newest = tools.at(-1);
    streamRef.current = {
      thinking: "", text: "", toolRaw: "", toolRawName: undefined,
      toolName: newest?.name, toolArgs: newest?.args, toolOut: newest?.out ?? "", tools,
      toolImage: newest?.media?.kind === "image" ? newest.media.path : undefined,
      toolImageV: newest?.media?.kind === "image" ? newest.media.v : undefined,
      toolVideo: newest?.media?.kind === "video" ? newest.media.path : undefined,
      toolVideoV: newest?.media?.kind === "video" ? newest.media.v : undefined,
      toolStartTs: newest?.startTs, toolOrphan: false, compactNote: undefined, retryNote: undefined,
      gateNote: undefined, gateAborted: false, plan: preservedPlan,
    };
    setStreaming(preservedPlan || newest ? { ...streamRef.current } : null);
  };

  /* 后台标签页 rAF 暂停：delta 只进 ref 不上屏（flushStream 不被调）。
     回前台时立即补一次 flush + 断流探测，见下方 probeLive（定义在 reloadEvents 后） */

  /* 输入框自适应高度：初始 1 行（空态占高太大挤占对话显示，尤其手机端），
     实际输入多行继续长高，封顶 max-h-40 后内部滚动；min-h 类兜底空态高度 */
  useEffect(() => {
    const el = taRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${el.scrollHeight}px`;
  }, [input]);

  /* 拉取会话落盘事件（agent 轮结束后/重连断开时刷新视图用；reloadGenRef 防跨代覆盖，liveEvSeqRef 水位防同代 GET 抹掉在途新到达的流事件） */
  const reloadEvents = useCallback((sid: string) => {
    const gen = ++reloadGenRef.current;
    const snapSeq = liveEvSeqRef.current;
    api<{ events: Ev[]; meta?: SessionMeta }>(`/api/sessions/${sid}`).then((d) => {
      if (gen !== reloadGenRef.current || activeSidRef.current !== sid) return;
      const loadedMeta = d.meta || null;
      activeMetaRef.current = loadedMeta;
      setActiveMeta(loadedMeta);
      const nextEvs = settledEvents(d.events || []);
      const mergedEvs = mergeWithLiveArrived(sid, snapSeq, nextEvs);
      settledBaseRef.current = { sid, count: nextEvs.length };
      setEvents(mergedEvs);
      setEventsSid(sid); // 写哪段的快照，列表归属就翻到哪段（eventsSid 不变式）
      setTimeout(() => { if (stickRef.current) scrollToBottom("instant"); }, 50);
    }).catch(() => {});
  }, [mergeWithLiveArrived]);


  const PROBE_SILENCE_MS = 90_000;
  const busyRef = useRef(false);
  useEffect(() => { busyRef.current = busy; }, [busy]);
  const probeLive = useCallback(() => {
    const sid = activeSidRef.current;
    if (!sid) return;
    const ctl = streamCtlRef.current;
    if (!busyRef.current && !ctl) return;   // 本地无进行态：无可对账
    if (ctl && Date.now() - lastEvAtRef.current < PROBE_SILENCE_MS) return;  // 持流且事件在流：健康
    lastEvAtRef.current = Date.now(); // 先记账：探测期间不重复触发
    const probeMark = Date.now(); // 在途判据：.then 里「收到过新事件」才算流已恢复
    /* include= 捕获活跃行（分页后活跃会话可能不在最新 15 条里，缺了会被误判「轮已结束」误对账） */
    const ssPromise: Promise<SessionMeta[]> = api<{ items: SessionMeta[] }>(`/api/sessions?limit=1&include=${encodeURIComponent(sid)}`).then((d) => d.items || []);
    ssPromise.then((ss) => {
      if (activeSidRef.current !== sid) return; // 探测期间切走了：新会话的状态接管
      const s = ss.find((x) => x.id === sid);
      if (!s || !s.live) {
        // 服务端轮已结束（或会话没了）而流没送 done / 流已不在：本地对账收尾跟上
        if (busyRef.current || streamCtlRef.current) {
          const singleJob = Array.isArray(s?.jobs) && s.jobs.length === 1 ? s.jobs[0] : undefined;
          finishWatchedSession(sid, { title: s?.title, job: s?.last_job || singleJob });
          if (streamCtlRef.current) { streamCtlRef.current = null; streamCtlRef.current.abort(); }
          if (activeSidRef.current === sid) { clearStream(); setBusy(false); reloadEvents(sid); }
        }
        reloadSessions();
        return;
      }


      if (streamCtlRef.current && lastEvAtRef.current > probeMark
          && Date.now() - lastEvAtRef.current < PROBE_SILENCE_MS) return;
      // 轮还活着：确保有一条直播流在推——旧流静默超阈多半已死，abort 掉重挂
      if (streamCtlRef.current) { streamCtlRef.current = null; streamCtlRef.current.abort(); }
      if (activeSidRef.current !== sid) return;
      ++reloadGenRef.current; // 启动新直播重连：使之前在途的 reloadEvents 快照失效
      clearStream(); // 断连前的半步增量：/live 尾部回放会整段重发当前步，不清会拼重
      const ctl2 = new AbortController();
      streamCtlRef.current = ctl2;
      attachLive(sid, (ev) => {
        lastEvAtRef.current = Date.now();
        handleStreamEvent(sid, ev);
      }, ctl2.signal)
        .then(() => {
          if (!ctl2.signal.aborted && streamCtlRef.current === ctl2) {
            const m = activeMetaRef.current?.id === sid ? activeMetaRef.current : null;
            finishWatchedSession(sid, { title: m?.title, job: m?.last_job || undefined });
            if (activeSidRef.current === sid) { clearStream(); setBusy(false); reloadEvents(sid); }
          }
        })
        .catch(() => { /* 后端重启/轮中途结束：下轮探测对账兜底 */ })
        .finally(() => { if (streamCtlRef.current === ctl2) streamCtlRef.current = null; });
    }).catch(() => { /* 探测失败下轮再试 */ });
  }, []);

  /* 回前台：补 flush 积压增量 + 若静默已超阈值立即探测（不等下个看门狗周期） */
  useEffect(() => {
    const h = () => {
      if (document.hidden) return;
      if (rafRef.current) { cancelAnimationFrame(rafRef.current); rafRef.current = 0; flushStream(); }
      probeLive();
    };
    document.addEventListener("visibilitychange", h);
    return () => document.removeEventListener("visibilitychange", h);
  }, [probeLive]);

  /* 看门狗：可见状态下每 10s 检查一次静默（后台时 JS 被冻/节流，交给回前台探测） */
  useEffect(() => {
    const t = setInterval(() => { if (!document.hidden) probeLive(); }, 10_000);
    return () => clearInterval(t);
  }, [probeLive]);

  /* activeSidRef 已在 activeSid state 声明处同步镜像，此处保留首屏 /api/me 补挂逻辑 */

  /* 首屏 /api/me 晚于 /live 返回时：身份就绪后补挂本人进行中的前台对话 */
  useEffect(() => {
    if (!busy || !activeSid || !userName) return;
    const m = activeMetaRef.current;
    if (!m || m.id !== activeSid) return;
    if ((m.user || "").trim() === userName.trim() && (!m.group || m.group === "front")) {
      watchSessionTurn(activeSid, {
        title: m.title,
        job: visible ? busState.ctxJob : null,
        owner: m.user,
        group: m.group || "front",
      });
    }
  }, [userName, busy, activeSid, visible, busState.ctxJob]);


  /* 画布实时刷新：agent 改了画布/样本/特效源码、或跑了 bash（渲染、素材、发布）就重拉
     工单详情，右侧的版本、预览、分镜、资产跟着变，不用用户手动刷新页面。
     连续写入合并成一次，避免一次改多个文件刷十几遍。 */
  const canvasRefresh = useRef<{ at: number; timer: any }>({ at: 0, timer: 0 });
  function refreshCanvasSoon() {
    const job = visible ? busState.ctxJob : null;
    if (!job) return;
    const wait = Math.max(0, 600 - (Date.now() - canvasRefresh.current.at));
    if (!wait) {
      canvasRefresh.current.at = Date.now();
      bus.refreshJob(job);
      return;
    }
    if (canvasRefresh.current.timer) return; // 已在等：合并到待发的那次
    canvasRefresh.current.timer = setTimeout(() => {
      canvasRefresh.current = { at: Date.now(), timer: 0 };
      bus.refreshJob(job);
    }, wait);
  }

  const observeNotifyEvent = (sid: string, ev: Ev) => {
    touchSessionStream(sid);
    if (ev.type === "live" && sid === activeSidRef.current) {
      const m = activeMetaRef.current?.id === sid ? activeMetaRef.current : null;
      watchSessionTurn(sid, {
        title: m?.title,
        job: visible ? busState.ctxJob : null,
        owner: m?.user,
        group: m?.group,
      });
      return;
    }
    if (ev.type === "tool" && ev.status !== "running" && ev.name === "submit_job" && ev.result) {
      try {
        const r = JSON.parse(ev.result);
        if (r && typeof r === "object" && r.job) {
          noteSessionOutput(sid, { job: String(r.job) });
        }
      } catch {
        /* ignore */
      }
      return;
    }
    if (ev.type === "product") {
      if (ev.kind === "job") {
        noteSessionOutput(sid, { job: ev.job, title: ev.title || ev.text });
      } else {
        noteSessionOutput(sid, { job: ev.job, videoTitle: ev.title || ev.text, hasVideo: true });
      }
      return;
    }
    if (ev.type === "error" && !ev.local) {
      noteSessionOutput(sid, { errorText: ev.text || ev.error || "任务执行异常" });
      return;
    }
    if (ev.type === "assistant") {
      if (ev.stop_reason === "stopped" || ev.stop_reason === "paused" || ev.text === "（已停止）") {
        noteSessionOutput(sid, { stopped: true });
      } else if (ev.stop_reason === "timeout") {
        noteSessionOutput(sid, { errorText: "会话等待超时" });
      } else if (ev.text) {
        noteSessionOutput(sid, { replyText: ev.text });
      }
      return;
    }
    if (ev.type === "done") {
      const m = activeMetaRef.current?.id === sid ? activeMetaRef.current : null;
      finishWatchedSession(sid, {
        title: m?.title,
        job: m?.last_job || undefined,
      });
    }
  };

  const handleStreamEvent = (sid: string, ev: Ev) => {
    observeNotifyEvent(sid, ev);
    /* 画布 v3 实时协同事件：不进入聊天历史流，直接走 assistantBus 零重渲通道转发给 NodeCanvasView */
    if (ev.type === "canvas_sync" && ev.v === 1 && typeof ev.rev === "number" && ev.cid) {
      const rawCh = ev.changes && typeof ev.changes === "object" ? ev.changes : null;
      const verifiedChanges = rawCh
        ? {
            added_nodes: asCanvasIdArray(rawCh.added_nodes),
            updated_nodes: asCanvasIdArray(rawCh.updated_nodes),
            removed_nodes: asCanvasIdArray(rawCh.removed_nodes),
            added_edges: asCanvasIdArray(rawCh.added_edges),
            removed_edges: asCanvasIdArray(rawCh.removed_edges),
            layout_only: typeof rawCh.layout_only === "boolean" ? rawCh.layout_only : undefined,
          }
        : undefined;
      bus.emitCanvasSync({
        cid: ev.cid,
        rev: ev.rev,
        base_rev: ev.base_rev,
        op: ev.op || "mutate",
        ts: ev.ts,
        call_id: ev.call_id,
        idempotency_key: ev.idempotency_key,
        summary: ev.summary,
        changes: verifiedChanges,
        focus_node_ids: asCanvasIdArray(ev.focus_node_ids),
        statuses: ev.statuses && typeof ev.statuses === "object" ? ev.statuses : undefined,
        batch_id: ev.batch_id,
        task_id: ev.task_id,
        active: ev.active,
        fit: ev.fit,
        replayed: ev.replayed,
        source: "live",
      });
      return;
    }
    if (
      ev.type === "tool" &&
      ev.status === "done" &&
      /^canvas_(mutate|layout|generate)$/.test(ev.name || "") &&
      ev.result
    ) {
      try {
        const r = JSON.parse(stripRepeatSuffix(ev.result));
        const sessionBoundCid =
          (activeMetaRef.current?.id === sid ? activeMetaRef.current?.canvas_id : null) ||
          canvasSessionsRef.current.find((cs) => cs.id === sid)?.canvas_id ||
          (sid === activeSidRef.current ? canvasCidRef.current : null);
        const targetCid = (r && typeof r.cid === "string" && r.cid) || sessionBoundCid;
        const nestedGen = r && typeof r === "object" && r.generate && typeof r.generate === "object" ? r.generate : null;
        const topRev = r && typeof r.rev === "number" ? r.rev : -1;
        const nestedRev = nestedGen && typeof nestedGen.rev === "number" ? nestedGen.rev : -1;
        const effectiveRev = Math.max(topRev, nestedRev);
        if (r && typeof r === "object" && effectiveRev >= 0 && targetCid) {
          // canvas_mutate 返回的 changes 是数值计数（如 {updated_nodes: 1}），严禁把数值当成 string[] 传给画布
          const rawCh = r.changes && typeof r.changes === "object" ? r.changes : null;
          const addedArr = rawCh ? asCanvasIdArray(rawCh.added_nodes) : undefined;
          const updatedArr = rawCh ? asCanvasIdArray(rawCh.updated_nodes) : undefined;
          const removedArr = rawCh ? asCanvasIdArray(rawCh.removed_nodes) : undefined;
          const addedEdgesArr = rawCh ? asCanvasIdArray(rawCh.added_edges) : undefined;
          const removedEdgesArr = rawCh ? asCanvasIdArray(rawCh.removed_edges) : undefined;
          const hasAnyArray = Boolean(
            addedArr || updatedArr || removedArr || addedEdgesArr || removedEdgesArr,
          );
          const createdVals = Array.isArray(r.created)
            ? asCanvasIdArray(r.created) || []
            : r.created && typeof r.created === "object"
              ? Object.values(r.created).filter((x): x is string => typeof x === "string" && x.length > 0)
              : [];
          const focusIds = Array.from(
            new Set([
              ...(asCanvasIdArray(r.focus_node_ids) || []),
              ...createdVals,
              ...(asCanvasIdArray(r.queued) || []),
              ...(typeof r.smart_film_id === "string" && r.smart_film_id ? [r.smart_film_id] : []),
              ...(nestedGen ? asCanvasIdArray(nestedGen.queued) || [] : []),
              ...(nestedGen && typeof nestedGen.smart_film_id === "string" && nestedGen.smart_film_id
                ? [nestedGen.smart_film_id]
                : []),
              ...(asCanvasIdArray(ev.args?.targets) || []),
            ]),
          );
          const batchId =
            (typeof r.batch_id === "string" && r.batch_id) ||
            (nestedGen && typeof nestedGen.batch_id === "string" ? nestedGen.batch_id : undefined);
          const taskId =
            (typeof r.task_id === "string" && r.task_id) ||
            (nestedGen && typeof nestedGen.task_id === "string" ? nestedGen.task_id : undefined);
          const mergedStatuses =
            (r.statuses && typeof r.statuses === "object") ||
            (nestedGen?.statuses && typeof nestedGen.statuses === "object")
              ? {
                  ...(r.statuses && typeof r.statuses === "object" ? r.statuses : {}),
                  ...(nestedGen?.statuses && typeof nestedGen.statuses === "object" ? nestedGen.statuses : {}),
                }
              : undefined;
          const nestedGenFailed = Boolean(nestedGen && (nestedGen.ok === false || nestedGen.error));
          const batchTerminal = ["done", "partial", "failed", "cancelled"].includes(
            String(r.batch_status || nestedGen?.batch_status || ""),
          );
          bus.emitCanvasSync({
            cid: targetCid,
            rev: effectiveRev,
            base_rev: typeof r.base_rev === "number" ? r.base_rev : undefined,
            op: (ev.name || "").replace("canvas_", ""),
            ts: ev.ts,
            call_id: ev.call_id,
            idempotency_key:
              typeof ev.args?.idempotency_key === "string" ? ev.args.idempotency_key : undefined,
            summary: typeof r.summary === "string" ? r.summary : undefined,
            changes: hasAnyArray
              ? {
                  added_nodes: addedArr,
                  updated_nodes: updatedArr,
                  removed_nodes: removedArr,
                  added_edges: addedEdgesArr,
                  removed_edges: removedEdgesArr,
                  layout_only: ev.name === "canvas_layout" ? true : undefined,
                }
              : undefined,
            focus_node_ids: focusIds.length > 0 ? focusIds : undefined,
            statuses: mergedStatuses,
            batch_id: batchId,
            task_id: taskId,
            active: !nestedGenFailed && !batchTerminal && Boolean(batchId || taskId || r.active || nestedGen?.active),
            fit: typeof r.fit === "string" ? r.fit : undefined,
            replayed: Boolean(r.replayed),
            source: "tool_done",
          });
        }
      } catch { /* ignore */ }
    }
    if (sid !== activeSidRef.current) return; // 已切走：丢弃，切回时快照+/live 尾部对账
    if (ev.type === "queue_update") {
      /* pi queue_update：队列一变就发全量余量（steer/follow-up 排队/交付/移回都会触发） */
      setQueued({ steering: ev.steering || [], followUp: ev.followUp || [] });
      return;
    }
    if (ev.type === "delta") {
      const s = streamRef.current;
      if (ev.kind === "thinking") {
        silentToolRawRef.current = false;
        s.compactNote = undefined; s.retryNote = undefined; s.gateNote = undefined; s.gateAborted = false;
        s.thinking += ev.text || "";
      }
      else if (ev.kind === "tool_raw") {
        if (isPlanToolName(ev.name)) {
          silentToolRawRef.current = true;
          return;
        }
        if (ev.name) silentToolRawRef.current = false;
        if (silentToolRawRef.current) return;
        s.compactNote = undefined; s.retryNote = undefined; s.gateNote = undefined; s.gateAborted = false;
        s.toolRaw += ev.text || "";
        if (ev.name) s.toolRawName = ev.name;   // 参数流到位前先知道在调哪个工具
      }
      else if (ev.kind === "tool_out") {
        if (silentToolRawRef.current) return;
        const call = (ev as Ev & { call_id?: string }).call_id;
        if (call && s.tools.some((run) => run.id === call)) {
          s.tools = s.tools.map((run) => run.id === call ? { ...run, out: (run.out + (ev.text || "")).slice(-64000) } : run);
          s.toolOut = s.tools.at(-1)?.out ?? "";
        } else {
          s.toolOut += ev.text || "";
        }
        /* 孤儿输出：没见过 tool running（刷新重连时被 /live 尾部回放跳过）
           就先收到输出增量——标记 orphan，直播行显通用的「工具执行中」 */
        if (!s.toolName && !s.toolRaw) s.toolOrphan = true;
      }
      else if (ev.kind === "compact_start" || ev.kind === "compact_done" || ev.kind === "compact_error") {
        /* 上下文压缩状态行（轮内自动压缩：总结较老部分、保留最近 ~20k tokens） */
        s.compactNote = ev.text || "";
      }
      else if (ev.kind === "retry") {
        /* LLM 自动重试提示（独立状态行，不混进正文；重试一出真实内容即被上面各
           kind 清掉——重试成功后不再残留） */
        s.retryNote = ev.text || "";
      }
      else if (ev.kind === "gate_wait") {
        /* 并发配额排队等待提示（来自 app.py 并发闸门，放入状态槽而非拼进正文） */
        s.gateNote = ev.text || "会话额度已满，排队等待…";
        s.gateAborted = false;
      }
      else if (ev.kind === "gate_abort") {
        /* 排队阶段被停止（放入状态槽，不污染正文） */
        s.gateNote = ev.text || "排队中已停止，本轮未开始";
        s.gateAborted = true;
      }
      else if (ev.kind === "plan") {
        const nextPlan = extractPlanFromEvent(ev);
        if (nextPlan) {
          s.plan = mergePlanState(s.plan, nextPlan);
        }
      }
      else {
        silentToolRawRef.current = false;
        s.compactNote = undefined; s.retryNote = undefined; s.gateNote = undefined; s.gateAborted = false;
        s.text += ev.text || "";
      }
      scheduleFlush();
      return;
    }
    if (ev.type === "plan") {
      recordLiveEvent(sid, ev);
      const nextPlan = extractPlanFromEvent(ev);
      if (nextPlan && streamRef.current.plan) {
        const mergedStream = mergePlanState(streamRef.current.plan, nextPlan);
        if (
          mergedStream === nextPlan ||
          (nextPlan.source === streamRef.current.plan.source &&
            nextPlan.rev != null &&
            streamRef.current.plan.rev != null &&
            nextPlan.rev >= streamRef.current.plan.rev)
        ) {
          streamRef.current.plan = undefined;
        } else {
          streamRef.current.plan = mergedStream;
        }
        flushStream();
      }
      setEvents((es) => {
        if (ev.rev != null) {
          let turnStart = 0;
          for (let j = es.length - 1; j >= 0; j--) {
            if (es[j].type === "user" && es[j].kind !== "steering") {
              turnStart = j + 1;
              break;
            }
          }
          for (let j = es.length - 1; j >= turnStart; j--) {
            const x = es[j];
            if (x.type === "plan" && x.rev != null) {
              if ((ev.source === "cc_tasks") !== (x.source === "cc_tasks")) {
                if (x.source === "cc_tasks") return es;
                break;
              }
              if (ev.rev < x.rev) return es; // 忽略旧版本计划事件，防止单调倒退
              if (ev.rev === x.rev) {
                const prevP = extractPlanFromEvent(x);
                const merged = mergePlanState(prevP, nextPlan);
                if (!merged || merged === prevP) return es;
                const copy = es.slice();
                copy[j] = {
                  ...x,
                  ...ev,
                  title: merged.title,
                  explanation: merged.explanation,
                  steps: merged.steps,
                  updated_at: merged.updatedAt,
                  ...(merged.source ? { source: merged.source } : {}),
                };
                return copy;
              }
              break;
            }
          }
        } else if (ev.ts) {
          const idx = es.findIndex((x) => x.type === "plan" && x.ts === ev.ts && x.rev === ev.rev);
          if (idx >= 0) return es;
        }
        return settledEvents([...es, ev]);
      });
      return;
    }
    if (ev.type === "assistant" || ev.type === "error") {
      // 正文/思考已落盘进历史流：收起直播文本段（工具直播行若在则保留）
      silentToolRawRef.current = false;
      const s = streamRef.current;
      if (ev.type === "assistant" && s.text && ev.ts) {
        streamedAssistantKeysRef.current.add(`${ev.type}|${ev.ts}`);
      }
      s.thinking = ""; s.text = ""; s.toolRaw = ""; s.toolRawName = undefined;
      s.retryNote = undefined; s.gateNote = undefined; s.gateAborted = false;
      flushStream();
    }
    if (ev.type === "tool") {
      silentToolRawRef.current = false;
      if (isCcTaskToolName(ev.name)) {
        const nextPlan = extractPlanFromEvent(ev);
        if (nextPlan) {
          streamRef.current.plan = mergePlanState(streamRef.current.plan, nextPlan);
          flushStream();
        }
      }
      if (isPlanToolName(ev.name)) {
        // 计划变更工具静默更新，不清掉并行运行中的其他真实工具
        if (ev.status === "running") return;
        recordLiveEvent(sid, ev);
        const planToolKey = `${ev.type}|${ev.ts}|${ev.name || ""}`;
        setEvents((es) => {
          if (ev.ts && es.some((x) => `${x.type}|${x.ts}|${x.name || ""}` === planToolKey)) return es;
          return settledEvents([...es, ev]);
        });
        return;
      }
      if (ev.status === "running") {
        // 工具开始执行：直播灰色小字行切到已解析的参数（参数已由 tool_raw 流过）；
        // 读图预检命中时 ev.image 已带仓库相对路径，直播行直接先显缩略图
        const s = streamRef.current;
        s.toolRaw = ""; s.toolRawName = undefined;
        s.gateNote = undefined; s.gateAborted = false;
        s.toolName = ev.name;
        s.toolArgs = ev.args;
        s.toolOut = "";
        s.toolImage = ev.image; s.toolImageV = ev.image_v;
        s.toolVideo = ev.video; s.toolVideoV = ev.video_v; s.toolOrphan = false;
        /* 已等待计时起点：running 事件的服务端 epoch 秒（/live 重连尾部回放会
           重发 running 带原 ts——刷新页面后计时连续，不用本地收包时刻重算） */
        s.toolStartTs = typeof ev.ts === "number" ? ev.ts : undefined;
        flushStream();
        return;
      }
      // done：整步收口 → 历史流折叠行（点开看完整参数/输出），直播行清掉，
      // 下一步的思考/正文重新从空白开始（上一步正文已随 assistant 事件进历史流）
      if (ev.name === "submit_job" && ev.result) {


        try {
          const r = JSON.parse(ev.result);
          if (r && typeof r === "object" && r.job) bus.refreshJob(r.job);
        } catch { /* ignore */ }
      }
      /* 写文件可能改的是画布/样本/特效组件；bash 可能刚跑完渲染或换了素材
         （`scripts/vk render` / `vk bgmgen`）——两种都要让面板立即跟上 */
      else if (toolChangesCanvas(ev.name)) refreshCanvasSoon();
      clearStream({ keepPlan: true, completedCall: (ev as Ev & { call_id?: string }).call_id });
    }
    if (ev.type === "live") { ++reloadGenRef.current; setBusy(true); reloadSessions(); return; }
    if (ev.type === "start" || ev.type === "idle") return;
    if (ev.type === "done") {
      clearStream();
      setBusy(false);
      const doneTargetCid =
        (activeMetaRef.current?.id === sid ? activeMetaRef.current?.canvas_id : null) ||
        canvasSessionsRef.current.find((cs) => cs.id === sid)?.canvas_id ||
        (sid === activeSidRef.current ? canvasCidRef.current : null);
      if (doneTargetCid) {
        bus.emitCanvasSync({
          cid: doneTargetCid,
          rev: -1,
          op: "turn_done",
          ts: ev.ts,
          active: false,
          source: "turn_done",
        });
      }
      reloadEvents(sid);
      reloadSessions();
      refreshCanvasSoon(); // 兜底：后台任务在工具之后落的文件，轮次结束也重拉一次
      return;
    }
    recordLiveEvent(sid, ev);
    const key = ev.type === "tool" ? `${ev.type}|${ev.ts}|${ev.name || ""}` : `${ev.type}|${ev.ts}`;
    setEvents((es) => {
      // 重连回放会重复磁盘已有的落盘事件：去重
      if (ev.ts && es.some((x) => (x.type === "tool" ? `${x.type}|${x.ts}|${x.name || ""}` : `${x.type}|${x.ts}`) === key)) return es;
      return settledEvents([...es, ev]);
    });
  };


  const DRAFT_SEND_KEY = "__draft__";
  const [sendingSids, setSendingSids] = useState<string[]>([]);
  const sendingSidsRef = useRef<string[]>([]);
  const [compactingSids, setCompactingSids] = useState<string[]>([]);
  const setSendFlag = (key: string, on: boolean) => {
    const cur = new Set(sendingSidsRef.current);
    if (on) cur.add(key); else cur.delete(key);
    sendingSidsRef.current = [...cur];
    setSendingSids(sendingSidsRef.current);
  };
  const sendKey = (sid?: string | null) => sid || DRAFT_SEND_KEY;
  /* 「当前会话已发出、尚未被服务端接受」（发送钮 disable 与「发送中…」/输入框只读共用）；
     收到本轮第一条事件即解除：此后输入框照常可编辑，运行中按 Enter 走引导/排队 */
  const sending = sendingSids.includes(sendKey(activeSid));
  const compacting = !!activeSid && compactingSids.includes(activeSid);
  guideContext.current = { activeSid, input, busy, sending };

  useEffect(() => {
    const job = busState.ctxJob;
    if (!canvasFollow || !visible || sending || !job || alignedJob !== job) return;
    if (!busState.jobFeedbackDrafts.some((draft) => draft.job === job)) return;
    const drafts = bus.takeJobFeedbackDrafts(job);
    if (!drafts.length) return;
    if (!activeSid) draftIntentRef.current = true;
    stratFollowRef.current = false;
    autoTextRef.current = false;
    const feedback = drafts.map(({ text }) => text).join("\n\n");
    setInput((current) => current.trim() && current.trim() !== ctxRefText(job)
      ? `${current.trimEnd()}\n\n${feedback}` : feedback);
    const images = drafts.flatMap(({ image }) => image ? [{ name: image.name, file: image, kind: "image", feedback: true }] : []);
    if (images.length) setAttachments((current) => [...current, ...images]);
    taRef.current?.focus();
  }, [activeSid, alignedJob, busState.ctxJob, busState.jobFeedbackDrafts, canvasFollow, sending, visible]);

  async function adoptAndOrganizeSample(job: string, organize: boolean, name: string): Promise<boolean> {
    if (!visible || (organize && (busy || sending || loadingSession))) return false;
    const adding = adoptAsSample(job);
    if (!organize) return adding;
    // 收录照常进行，整理立即发到当前会话；不带上未发送的正文、附件与引用。
    void adding;
    void send(organizeSampleSkillPrompt(job, name), undefined, [], []);
    return true;
  }

  async function useSampleSkill(skill: SampleSkill) {
    const original = guideContext.current;
    if (busy || sending) return;
    const text = sampleSkillVideoPrompt(skill.name);
    if (input.trim() && input.trim() !== ctxRefText(busState.ctxJob || "") && input !== text
        && !(await bus.askConfirm({ title: "使用这份创作方案？", desc: "下方已有草稿，将替换为方案模板；附件保留。不会自动发送。",
          confirmText: "预填方案", cancelText: "保留草稿" }))) return;
    const current = guideContext.current;
    if (current.activeSid !== original.activeSid || current.input !== original.input || current.busy || current.sending) return;
    autoTextRef.current = false; stratFollowRef.current = false;
    bus.clearRefs(); setInput(text); setGuidedDraft(null);
    setDisabledSkills((ds) => ds.filter((name) => name !== skill.name));
    taRef.current?.focus();
  }

  async function send(
    pendingText?: string,
    pendingImage?: File,
    pendingAtts?: any[],
    pendingRefs?: string[],
    overrideCanvasContext?: { cid: string; selected_node_ids: string[] },
  ) {
    const expectedCanvasCid = canvasCidRef.current;
    if (!isStillOnCanvas(expectedCanvasCid)) return false;
    const initialSid = activeSid;
    if (expectedCanvasCid && !isCanvasSessionMatched(initialSid)) {
      bus.toast(
        canvasSessErrRef.current
          ? `本画布会话不可用：${canvasSessErrRef.current}`
          : "画布会话正在同步中，请稍候再发送",
      );
      return false;
    }
    const newVideoSkill = !pendingText && canvasFollow && sampleIdOf(busState.ctxJob)
      ? sampleSkillVideoName(input) : null;
    if (newVideoSkill && !input.slice(sampleSkillVideoPrompt(newVideoSkill).length).trim() && !attachments.length) {
      bus.toast("请先补充要制作的视频内容，再发送。"); return false;
    }
    let curKey = sendKey(newVideoSkill ? null : initialSid);
    if (busy || sendingSidsRef.current.includes(curKey) || sendingSidsRef.current.includes(sendKey(initialSid))) return;
    setSendFlag(curKey, true);
    const sendStarted = performance.now();
    const reportSendStage = (stage: string) => console.info("[chat-perf]", {
      stage, elapsed_ms: Math.round(performance.now() - sendStarted), sid: curKey,
    });
    let text = pendingText ?? input;
    const typedText = text;   // 输入框原文：发送被接受后按它比对清空（下面可能补上下文引用）
    let atts = pendingAtts ?? attachments;
    if (pendingImage) {
      if (initialSid) {
        const up = await uploadProgressive(initialSid, pendingImage, 0, 1);
        if (!isStillOnCanvas(expectedCanvasCid) || activeSidRef.current !== initialSid) {
          if (mountedRef.current) {
            setUploadProg(null);
            setSendFlag(curKey, false);
          }
          return false;
        }
        atts = [...atts, up];
      } else {
        /* 草稿态：先按本地附件暂存，创建会话后随其他本地附件统一上传 */
        const kind = draftKind(pendingImage.name, pendingImage.type);
        atts = [...atts, { name: pendingImage.name || "screenshot.png", kind, file: pendingImage,
          url: kind === "image" || kind === "video" ? URL.createObjectURL(pendingImage) : undefined }];
      }
      if (!text) text = "看一下这个截图标注的问题，帮我修：";
    }
    setUploadProg(null);   // 粘贴截图单发完成（草稿态分支没设进度，此处收起无害）


    if (!text.trim() && atts.length === 0) { setSendFlag(curKey, false); return; }

    /* 画布模式发消息前先刷盘 500ms 自动保存防抖队列，避免新建/选中节点尚未落盘被后端剥离 */
    if (expectedCanvasCid) {
      const flushed = await bus.flushCanvasBeforeChat(expectedCanvasCid);
      if (
        !flushed ||
        !isStillOnCanvas(expectedCanvasCid) ||
        (initialSid && activeSidRef.current !== initialSid)
      ) {
        if (isStillOnCanvas(expectedCanvasCid) && !flushed) {
          bus.toast("画布有未保存更改或更新冲突，请先处理冲突后再发送");
        }
        if (mountedRef.current) setSendFlag(curKey, false);
        return false;
      }
    }

    /* 草稿态（#/chat/new）：第一条消息真正发出时才创建会话 */
    let sid0 = newVideoSkill ? undefined : initialSid;
    /* 输入框先不清空：只置只读（内容仍在，改不了）；服务端接受本轮（收到第一条事件）
       才清空，被拒（如会话属于别的实例 → 409）原样留着，用户可直接改后重发 */
    const clearAccepted = () => {
      /* 本轮已被接受（服务端开始回推事件）：解除发送态 → 输入框不再只读，
         用户可以边看回复边打字引导/排队；被拒（409 等）不会走到这里，字仍留在框里 */
      if (!mountedRef.current) return;
      setSendFlag(curKey, false);
      pendingEditCanvasCtxRef.current = null;
      const stillHere = (activeSidRef.current ?? sid0) === sid0; // 已切走：不动当前会话草稿
      if (!stillHere) return;
      setInput((v) => (v === typedText ? "" : v));
      stratFollowRef.current = false;
      const sentPaths = new Set(atts.map((a: any) => a.path).filter(Boolean));
      const sentNames = new Set(atts.map((a: any) => a.name).filter(Boolean));
      /* 本地附件（草稿态先入框后上传）没有服务端 path，按文件名清 */
      setAttachments((cur) => cur.filter((a) => !(sentPaths.has(a.path) || (a.file && sentNames.has(a.name)))));
      if (pendingRefs === undefined) bus.clearRefs(); // 独立整理指令不清掉用户未发送的引用草稿
    };

    if (!sid0) {
      if (newVideoSkill) draftIntentRef.current = true;
      const createSeqAtSend = ++canvasCreateSeqRef.current;
      try {
        /* 建会话随传发起上下文：画布模式传 canvas_id（不附 job）；工单页传 job */
        const sessBody: Record<string, unknown> = {};
        if (expectedCanvasCid) {
          sessBody.canvas_id = expectedCanvasCid;
        } else if (!newVideoSkill && visible && busState.ctxJob) {
          sessBody.job = busState.ctxJob;
        }
        /* 使用样本方案制作新视频与节点画布对话均不绑定参考样本/工单前缀 */
        if (!expectedCanvasCid) {
          text = withCtxRef(text, !newVideoSkill && visible ? busState.ctxJob : null);
        }
        const s = await api<SessionMeta>("/api/sessions", { method: "POST", body: JSON.stringify(sessBody) });
        // 卸载/切画布/手动切会话后晚到的 POST /api/sessions 响应直接丢弃，绝不覆写 studio.sid 或发起对话；
        // 使用独立 canvasCreateSeqRef，不与会话下拉刷新 canvasSessionsReqSeqRef 互相打断。
        if (
          !isStillOnCanvas(expectedCanvasCid) ||
          canvasCreateSeqRef.current !== createSeqAtSend
        ) {
          if (mountedRef.current) setSendFlag(curKey, false);
          return false;
        }
        if (expectedCanvasCid && !s.canvas_id) s.canvas_id = expectedCanvasCid;
        sid0 = s.id;
        activeMetaRef.current = s;
        setActiveMeta(s);
        if (expectedCanvasCid) {
          const nextList = [s, ...canvasSessionsRef.current.filter((cs) => cs.id !== s.id)];
          canvasSessionsRef.current = nextList;
          setCanvasSessions(nextList);
        }
        setSendFlag(curKey, false); setSendFlag(sid0, true); // 改 key：在飞态跟到新会话（不再锁住草稿/其他会话）
        curKey = sid0;
        if (newVideoSkill) setEvents([]);
        reportSendStage("session_created");
        streamSidRef.current = sid0; // 先于 effect 标记持流：新会话快照 effect 走「草稿态首发」
        // 早退（见下），附件上传空窗期晚到的空磁盘快照不会洗掉刚流出的事件
        settledBaseRef.current = { sid: sid0, count: 0 };
        streamedAssistantKeysRef.current.clear();
        activeSidRef.current = sid0;
        setActiveSid(sid0);
        setCurrentSid(sid0);
        setEventsSid(sid0); // 本轮直播事件（POST 流推送）即属新会话，无需等快照对位


        try { sessionStorage.removeItem(draftKey(null, expectedCanvasCid)); } catch { /* 隐私模式忽略 */ }
        /* 面板模式才广播：独立 chat 页（canvasFollow=false）不推隐藏面板跟随——
           否则面板的画布跟随会把 #/chat 拽回工单页（回画布时靠 ctxJob jobSync 对齐） */
        if (canvasFollow) bus.syncSid(sid0, expectedCanvasCid);
        /* 面板模式：不再同步 hash（画布路由与助手会话互不干扰）；
           活动会话靠 localStorage（studio.sid）刷新恢复 */
        reloadSessions(); // 会话列表立刻出现新会话
      } catch (e: any) {
        /* 建会话失败：输入框/附件本来就没清，只报错并释放发送态 */
        if (!isStillOnCanvas(expectedCanvasCid)) return false;
        setEvents((es) => [...es, { ts: Date.now() / 1000, type: "error", local: true, text: `创建会话失败：${String(e)}` }]);
        setSendFlag(curKey, false);
        return;
      }
    }

    /* 草稿态的本地附件（还没上传）：此刻有了 sid，统一上传换回服务端路径 */
    const uploaded: any[] = [];
    for (let ai = 0; ai < atts.length; ai++) {
      const a = atts[ai];
      if (!a.file) { uploaded.push(a); continue; }
      try {
        const up = await uploadProgressive(sid0, a.file, ai, atts.length);
        if (!isStillOnCanvas(expectedCanvasCid) || activeSidRef.current !== sid0) {
          if (mountedRef.current) {
            setUploadProg(null);
            setSendFlag(curKey, false);
          }
          if (streamSidRef.current === sid0) streamSidRef.current = null;
          return false;
        }
        uploaded.push(up);
      } catch (e: any) {
        if (!mountedRef.current) return false;
        setEvents((es) => [...es, { ts: Date.now() / 1000, type: "error", local: true, text: `附件上传失败（${a.name}）：${String(e)}` }]);
        setUploadProg(null);
        setSendFlag(curKey, false);
        if (!initialSid && streamSidRef.current === sid0) streamSidRef.current = null; // 草稿态：释放建会话时早置的 sid
        return;
      }
    }
    setUploadProg(null);
    atts = uploaded;
    reportSendStage("attachments_ready");

    if (!isStillOnCanvas(expectedCanvasCid) || activeSidRef.current !== sid0) {
      if (mountedRef.current) setSendFlag(curKey, false);
      if (streamSidRef.current === sid0) streamSidRef.current = null;
      return false;
    }

    reportSendStage("chat_request");
    const isCanvasBoundSession = Boolean(
      expectedCanvasCid &&
      ((activeMetaRef.current?.id === sid0 && activeMetaRef.current?.canvas_id === expectedCanvasCid) ||
        canvasSessionsRef.current.some((cs) => cs.id === sid0)),
    );
    if (expectedCanvasCid && !isCanvasBoundSession) {
      bus.toast("当前会话不属于本画布，已取消发送");
      setSendFlag(curKey, false);
      return false;
    }
    const editCtx =
      pendingEditCanvasCtxRef.current && pendingEditCanvasCtxRef.current.cid === expectedCanvasCid
        ? pendingEditCanvasCtxRef.current
        : undefined;
    const resolvedCanvasContext = isCanvasBoundSession
      ? overrideCanvasContext && overrideCanvasContext.cid === expectedCanvasCid
        ? overrideCanvasContext
        : editCtx
          ? editCtx
          : { cid: expectedCanvasCid!, selected_node_ids: activeCanvasSel.map((it) => it.id) }
      : undefined;
    lastPayloadRef.current = {
      text,
      atts: [...atts],
      canvasContext: resolvedCanvasContext,
    }; // 重试快照（带服务端路径与精确画布选区）
    const canvasContextPayload = resolvedCanvasContext
      ? { canvas_context: resolvedCanvasContext }
      : {};
    const { gotAny } = await runTurn(sid0, {
      text,
      attachments: atts.map((a) => a.path),
      refs: pendingRefs ?? (newVideoSkill ? [] : busState.refs.map((r) => r.text)),
      model: effModel,
      disabled_skills: disabledSkills.filter((name) => name !== newVideoSkill),
      ...canvasContextPayload,
    }, clearAccepted, newVideoSkill || expectedCanvasCid ? null : (visible ? busState.ctxJob : null));
    if (!mountedRef.current) return;
    /* 外部传入的文本（工单页「发送到对话」等）不在输入框里：本轮没被接受就放回框里 */
    if (!gotAny && pendingText && (activeSidRef.current ?? sid0) === sid0)
      setInput((v) => [pendingText, v].filter(Boolean).join("\n\n"));
    setSendFlag(curKey, false); // 兜底：一条事件都没收到（未被接受）时也要释放发送态
  }

  /* 跑一轮流式 turn（发送与重试共用）：流式接收 + 断流 /live 重连兑底 + 收尾。
     返回 {gotAny}：一条事件都没收到 = 请求没建立起来（调用方决定是否兑底）。 */
  async function runTurn(sid0: string, body: object, onAccepted?: () => void,
    contextJob: string | null = visible ? busState.ctxJob : null): Promise<{ gotAny: boolean }> {
    /* 消息真正发出这一刻记模型：新建会话的默认值、切回本会话时的选择都靠它 */
    const sentModel = (body as { model?: string }).model;
    if (sentModel) rememberModel(sid0, sentModel);
    ++reloadGenRef.current; // 启动新直播流：立即作废此前未返回的旧快照拉取
    if ((body as { retry?: boolean }).retry && activeSidRef.current === sid0) {
      settledBaseRef.current = { sid: sid0, count: eventsLenRef.current };
    }
    setBusy(true);
    streamSidRef.current = sid0; // 先于 effect 运行（同 tick），挡住 /live 双订阅
    clearStream();
    stickRef.current = true; // 用户本来就在底部，恢复跟随


    let sawDone = false, gotAny = false, streamErr: any = null;
    const ctl = new AbortController();


    const prevCtl = streamCtlRef.current;
    if (prevCtl && prevCtl !== ctl) { streamCtlRef.current = null; prevCtl.abort(); }
    streamCtlRef.current = ctl;
    lastEvAtRef.current = Date.now();
    const requestStarted = performance.now();
    let sawToken = false;
    const reportStreamStage = (stage: string) => console.info("[chat-perf]", {
      stage, elapsed_ms: Math.round(performance.now() - requestStarted), sid: sid0,
    });
    const onEv = (ev: Ev) => {
      if (!gotAny) { reportStreamStage("first_event"); onAccepted?.(); } // 收到事件 = 本轮已被接受
      if (!sawToken && ev.type === "delta" && ["thinking", "text", "tool_raw"].includes(ev.kind || "")) {
        sawToken = true;
        reportStreamStage("first_model_token");
      }
      gotAny = true;
      lastEvAtRef.current = Date.now();
      if (ev.type === "done") sawDone = true;
      handleStreamEvent(sid0!, ev);
    };
    const promptText = typeof (body as { text?: unknown }).text === "string"
      ? (body as { text: string }).text
      : "";
    const m0 = activeMetaRef.current?.id === sid0 ? activeMetaRef.current : null;
    watchSessionTurn(sid0, {
      title: (m0?.title && m0.title !== "新对话" ? m0.title : "") || promptText,
      job: contextJob,
      owner: m0?.user || userName,
      group: m0?.group || "front",
      initiatedByMe: true,
    });
    try {
      await streamChat(sid0, body, onEv, ctl.signal);
    } catch (e) {
      streamErr = e; // 流异常中断（含看门狗 abort）：下面 /live 重连兑底，不在这里急着报错
    }
    /* 看门狗已接管断流重连（probeLive abort 了本流并自行重挂 /live）：
       下面的本地重连不再做，避免两条 /live 同订一个 LiveHub 把 delta 投两份 */
    const takenOver = streamCtlRef.current !== null && streamCtlRef.current !== ctl;
    if (streamCtlRef.current === ctl) streamCtlRef.current = null;
    if (!gotAny && !takenOver && !ctl.signal.aborted) {
      unwatchSession(sid0);
    }
    if (!sawDone && activeSidRef.current === sid0) {
      if (gotAny) {
        if (!takenOver) {
          ++reloadGenRef.current;
          clearStream();
          const ctl2 = new AbortController();
          streamCtlRef.current = ctl2; // 重连流同样纳入看门狗监管
          try {
            /* 无进行中轮次 → 服务端立即回 idle（轮已结束，下面 reloadEvents 对账）；
               有 → 回放缺失尾部并续推到 done（type|ts 去重，不重不漏） */
            await attachLive(sid0, onEv, ctl2.signal);
            if (!ctl2.signal.aborted) {
              const mDone = activeMetaRef.current?.id === sid0 ? activeMetaRef.current : null;
              finishWatchedSession(sid0, { title: mDone?.title, job: mDone?.last_job || undefined });
            }
          } catch (e: any) {
            if (streamCtlRef.current === ctl2) {
              /* 未被看门狗接管才是真重连失败；接管了是它主动 abort，不报冗余错 */
              setEvents((es) => [...es, { ts: Date.now() / 1000, type: "error", text: `连接中断且重连失败：${String(e)}。请检查后端服务，或刷新页面恢复进度。` }]);
            }
          }
          if (streamCtlRef.current === ctl2) streamCtlRef.current = null;
        }
        reloadEvents(sid0); // 对账收尾：浮卡/任务卡/成片卡从落盘事件补齐，不漏
      } else if (!takenOver) {
        // 请求都没建立起来（409/500/网络拒绝）：真失败，直接报错
        // （看门狗已接管重连 = 轮实际在跑，别误报「发送失败」）
        setEvents((es) => [...es, { ts: Date.now() / 1000, type: "error", text: turnFailText(streamErr) }]);
      }
    }
    /* 收尾（原 finally）：本函数内无提前 return，无条件执行 */


    if (streamSidRef.current === sid0) streamSidRef.current = null;


    if (activeSidRef.current === sid0 && !takenOver) { clearStream(); setBusy(false); }
    reloadSessions();
    return { gotAny };
  }


  async function retryTurn() {
    const targetSid = activeSid;
    const expectedCanvasCid = canvasCidRef.current;
    if (!isStillOnCanvas(expectedCanvasCid) || busy || !targetSid || sendingSidsRef.current.includes(targetSid)) return;
    if (expectedCanvasCid && !isCanvasSessionMatched(targetSid)) {
      bus.toast("画布会话尚未对齐，暂时无法重试");
      return;
    }
    let lastUserCanvasCtx: { cid: string; selected_node_ids: string[] } | undefined;
    const pickLastUserCanvasCtx = (evs: any[]): { cid: string; selected_node_ids: string[] } | undefined => {
      for (let i = evs.length - 1; i >= 0; i--) {
        const ev = evs[i];
        if (ev?.type === "user" && ev?.kind !== "steering") {
          const cc = ev.canvas_context;
          if (cc && typeof cc.cid === "string" && Array.isArray(cc.selected_node_ids)) {
            return { cid: cc.cid, selected_node_ids: cc.selected_node_ids.filter((x: unknown) => typeof x === "string") };
          }
          return undefined;
        }
      }
      return undefined;
    };
    try {
      const st = await api<{ events?: any[] }>(`/api/sessions/${targetSid}`);
      if (
        !isStillOnCanvas(expectedCanvasCid) ||
        activeSidRef.current !== targetSid ||
        (expectedCanvasCid && !isCanvasSessionMatched(targetSid))
      ) {
        return;
      }
      if (!(st.events || []).length) {
        const lp = lastPayloadRef.current;
        if (lp) void send(lp.text, undefined, lp.atts, undefined, lp.canvasContext);
        return;
      }
      lastUserCanvasCtx = pickLastUserCanvasCtx(st.events || []);
    } catch {
      if (
        !isStillOnCanvas(expectedCanvasCid) ||
        activeSidRef.current !== targetSid ||
        (expectedCanvasCid && !isCanvasSessionMatched(targetSid))
      ) {
        return;
      }
      lastUserCanvasCtx = pickLastUserCanvasCtx(events);
    }
    const matchedLastCtx =
      lastUserCanvasCtx && (!expectedCanvasCid || lastUserCanvasCtx.cid === expectedCanvasCid)
        ? lastUserCanvasCtx
        : undefined;
    const retryCanvasCtx =
      matchedLastCtx ||
      (expectedCanvasCid && lastPayloadRef.current?.canvasContext?.cid === expectedCanvasCid
        ? lastPayloadRef.current.canvasContext
        : undefined);
    await runTurn(targetSid, {
      retry: true,
      model: effModel,
      disabled_skills: disabledSkills,
      ...(retryCanvasCtx ? { canvas_context: retryCanvasCtx } : {}),
    });
  }


  const sendRef = useRef(send);
  sendRef.current = send;
  useEffect(() => {
    return bus.registerSender((o) => { void sendRef.current(o.text, o.image); });
  }, []);

  const stopChatRef = useRef(stopChat);
  stopChatRef.current = stopChat;
  useEffect(() => {
    if (!canvasCid) return;
    bus.registerCanvasAgentStop(() => { void stopChatRef.current(); });
    return () => bus.registerCanvasAgentStop(null);
  }, [canvasCid]);

  const [stoppingSid, setStoppingSid] = useState<string | null>(null);
  const stopRequests = useRef(new Set<string>());
  useEffect(() => {
    if (!busy || stoppingSid !== activeSid) setStoppingSid(null);
  }, [busy, activeSid, stoppingSid]);

  /* 取消模型请求和关联生产；等后端实际收尾再恢复发送，避免新旧执行重叠。 */
  async function stopChat() {
    const sid = activeSid;
    const expectedCanvasCid = canvasCidRef.current;
    if (!isStillOnCanvas(expectedCanvasCid) || !sid || stopRequests.current.has(sid)) return;
    if (expectedCanvasCid && !isCanvasSessionMatched(sid)) return;
    stopRequests.current.add(sid);
    setStoppingSid(sid);
    const ctl = new AbortController();
    const timer = window.setTimeout(() => ctl.abort(), 10_000);
    try {
      const result = await api<{ ok: boolean }>(`/api/chat/${sid}/stop`, {
        method: "POST", body: "{}", signal: ctl.signal,
      });
      if (result.ok) unwatchSession(sid);
      else if (isStillOnCanvas(expectedCanvasCid)) {
        setStoppingSid((current) => current === sid ? null : current);
        bus.toast("未找到可停止的执行，请确认会话是否正在当前实例运行。");
      }
    } catch (e) {
      if (isStillOnCanvas(expectedCanvasCid)) {
        setStoppingSid((current) => current === sid ? null : current);
        bus.toast(ctl.signal.aborted ? "停止请求未确认，请重试；当前执行状态以会话和任务卡为准。"
          : `停止失败：${String(e).slice(0, 160)}`);
      }
    } finally {
      window.clearTimeout(timer);
      stopRequests.current.delete(sid);
    }
  }

  /* ── Steer / Follow Up（pi rpc 同名语义，按钮/快捷键对齐 pi-web 聊天输入框）── */
  async function submitQueued(kind: "steer" | "followUp") {
    if (hasFeedbackImage) {
      bus.toast("截图反馈已保留在输入框。等本轮结束后可连同截图发送。");
      return;
    }
    const targetSid = activeSid;
    const expectedCanvasCid = canvasCidRef.current;
    if (!isStillOnCanvas(expectedCanvasCid)) return;
    if (expectedCanvasCid && !isCanvasSessionMatched(targetSid)) {
      bus.toast("画布会话尚未对齐，暂时无法排队");
      return;
    }
    const text = input.trim();
    if (!text || !targetSid || !busy) return; // 空闲时不可排（后端同样 409 拒）
    if (expectedCanvasCid) {
      const flushed = await bus.flushCanvasBeforeChat(expectedCanvasCid);
      if (
        !isStillOnCanvas(expectedCanvasCid) ||
        activeSidRef.current !== targetSid ||
        !isCanvasSessionMatched(targetSid)
      ) {
        return;
      }
      if (!flushed) {
        bus.toast("画布有未保存更改或更新冲突，请先处理后再引导");
        return;
      }
    }
    setInput("");
    stratFollowRef.current = false; // 排队发送清空 → 模板跟随失效
    let outgoing = text;
    if (expectedCanvasCid && activeCanvasSel.length > 0) {
      const mentioned = extractMentionedCanvasNodeIds(outgoing);
      const missingTokens = activeCanvasSel
        .filter((it) => !mentioned.has(it.id))
        .map((it) => `@节点:${it.id}`);
      if (missingTokens.length > 0) {
        outgoing = `${missingTokens.join(" ")} ${outgoing}`;
      }
    }
    try {
      const r = await (kind === "steer" ? steerChat : followUpChat)(targetSid, outgoing);
      if (!mountedRef.current) return;
      const mQ = activeMetaRef.current?.id === targetSid ? activeMetaRef.current : null;
      watchSessionTurn(targetSid, {
        title: mQ?.title,
        job: visible ? busState.ctxJob : null,
        owner: mQ?.user || userName,
        group: mQ?.group || "front",
        initiatedByMe: true,
      });
      if (isStillOnCanvas(expectedCanvasCid) && activeSidRef.current === targetSid) {
        setQueued({ steering: r.steering || [], followUp: r.followUp || [] });
      }
    } catch (e: any) {
      if (!isStillOnCanvas(expectedCanvasCid) || activeSidRef.current !== targetSid) return;
      autoTextRef.current = false; // 用户自己的文本 → 用户草稿
      stratFollowRef.current = false;
      setInput(text); // 排队失败回填，不丢用户打的字
      bus.toast(`排队失败：${String(e).slice(0, 120)}`);
    }
  }

  /* 移回输入框（pi clear_queue：清空两队列，返回文本恢复进编辑器） */
  async function recallQueue() {
    if (!activeSid) return;
    try {
      const r = await clearChatQueue(activeSid);
      const texts = [...(r.steering || []), ...(r.followUp || [])];
      setQueued({ steering: [], followUp: [] });
      if (texts.length) {
        autoTextRef.current = false; // 移回的是用户自己排队的文本 → 用户草稿
        stratFollowRef.current = false;
        setInput((v) => [texts.join("\n\n"), v].filter(Boolean).join("\n\n")); // pi prepend 语义
        taRef.current?.focus();
      }
    } catch (e: any) {
      bus.toast(`移回失败：${String(e).slice(0, 120)}`);
    }
  }

  /* 队列余量刷新后对账（queue_update 是直播事件不落盘：切回/刷新后
     GET /queue 对账；切会话重置、对账结果只在当前会话时采纳） */
  const activeSidQ = activeSid;
  useEffect(() => {
    let alive = true;
    if (!activeSidQ) { setQueued({ steering: [], followUp: [] }); return; }
    getChatQueue(activeSidQ)
      .then((r) => {
        if (!alive) return;
        if (activeSidRef.current !== activeSidQ) return;
        setQueued({ steering: r.steering || [], followUp: r.followUp || [] });
      })
      .catch(() => { /* 探测失败静默：落盘 user 事件交付后自然跟上 */ });
    return () => { alive = false; };
  }, [activeSidQ, busy]);


  const [editMsg, setEditMsg] = useState<Ev | null>(null);
  const [openFold, setOpenFold] = useState<Record<string, boolean>>({});
  const [truncating, setTruncating] = useState(false);

  async function confirmEditMsg() {
    const m = editMsg;
    if (!m || !activeSid || busy) return;
    setTruncating(true);
    try {
      await api(`/api/sessions/${activeSid}/truncate`, { method: "POST", body: JSON.stringify({ ts: m.ts }) });
      ++reloadGenRef.current;
      liveEvBufferRef.current = [];
      setEvents((es) => {
        const idx = es.findIndex((x) => x.type === "user" && x.ts === m.ts);
        return idx >= 0 ? es.slice(0, idx) : es;
      });
      setEditMsg(null);
      if (
        canvasCid &&
        m.canvas_context &&
        m.canvas_context.cid === canvasCid &&
        Array.isArray(m.canvas_context.selected_node_ids)
      ) {
        pendingEditCanvasCtxRef.current = {
          cid: canvasCid,
          selected_node_ids: [...m.canvas_context.selected_node_ids],
        };
      } else {
        pendingEditCanvasCtxRef.current = null;
      }
      autoTextRef.current = false; // 历史消息原文回填 → 用户草稿
      stratFollowRef.current = false;
      setInput(m.text || "");
      setAttachments((m.attachments || []).map((a) => ({ name: a.name, path: a.path, kind: a.kind })));
      stickRef.current = true;
      setTimeout(() => { taRef.current?.focus(); scrollToBottom("instant"); }, 50);
    } catch (e: any) {
      bus.toast(`回退失败：${String(e)}`);
    } finally {
      setTruncating(false);
    }
  }


  /* 稳定事件回调：配合 React.memo(ChatTurn) 与 React.memo(AgentActivityCard)，避免 60fps 流式重渲历史轮 */
  const handleActivityToggle = useCallback((foldKey: string) => {
    setOpenFold((m) => ({ ...m, [foldKey]: !m[foldKey] }));
  }, []);
  const handleActivityMedia = useCallback((m: ActivityMediaRef) => {
    setLightbox({ kind: m.kind, src: mediaUrl(m.path, m.v), name: m.path });
  }, []);
  const handleLightbox = useCallback((lb: { kind: "image" | "video"; src: string; name: string }) => {
    setLightbox(lb);
  }, []);
  const handleEditMsg = useCallback((e: Ev) => {
    setEditMsg(e);
  }, []);
  const handleNavigateHash = useCallback((h: string) => {
    window.location.hash = h;
  }, []);
  const handleOpenProfile = useCallback((_sid: string) => {}, []);
  const retryTurnRef = useRef(retryTurn);
  retryTurnRef.current = retryTurn;
  const stableRetryTurn = useCallback(() => {
    void retryTurnRef.current();
  }, []);
  const adoptSampleRef = useRef(adoptAndOrganizeSample);
  adoptSampleRef.current = adoptAndOrganizeSample;
  const stableAdoptSample = useCallback(
    (job: string, organize: boolean, name: string) => adoptSampleRef.current(job, organize, name),
    [],
  );

  const canSend =
    !busy &&
    !sending &&
    canvasSessionReady &&
    (input.trim().length > 0 || attachments.length > 0);


  const jobSessList = useMemo(() => {
    if (!sessJob) return null;
    return jobSessionList(sessJob, sessions, jobSessions);
  }, [sessJob, sessions, jobSessions]);
  const activeSession = sessions.find((s) => s.id === activeSid)
    || (canvasCid ? canvasSessions.find((s) => s.id === activeSid) : undefined)
    || (jobSessList ? jobSessList.find((s) => s.id === activeSid) : undefined)
    || (activeMeta?.id === activeSid ? activeMeta : undefined);

  /* 面板文案：节点画布为「新对话」，样本页为「改视频」，工单页为「改工单」 */
  const isSampleCtx = !!sampleIdOf(busState.ctxJob);
  const editAction = canvasCid ? "新对话" : isSampleCtx ? "改视频" : busState.ctxJob ? "改工单" : "修改";


  const boundJobs = activeSession?.jobs || [];
  const boundJob = activeSession?.last_job || (boundJobs.length ? boundJobs[0] : null);


  const jobBases = useMemo(() => {
    const out: string[] = [];
    for (const j of [...new Set(boundJobs)].slice(0, 2)) out.push(...jobDirBases(j, activeSession?.group));
    out.push(...sessionWorkBases(activeSid, activeSession?.group));
    out.push(...jobsRootBases());
    return [...new Set(out)];
  }, [boundJobs, activeSid, activeSession?.group]);
  /* 文件 chip 点击（不是打勾逻辑）：一律右侧预览栏打开——
     绝对路径 /media 的 safe_relpath 也能吃（仓库内才 200，仓库外面板 404 报错兜底） */
  const onFileChip = useCallback((p: string) => { openFile(p); }, [openFile]);


  /* 只调工具的步骤把 usage 挂在 tool 事件上（见 lib/tokenUsage），累加时两种事件一起算 */
  const sessStats = useMemo(() => sumTokenUsage(events), [events]);

  /* 耗时分析入口跟在对话流末尾（最后一轮回复的耗时/token 行之后），轮次结束后出现，
     出现过就常驻：多轮也只一个入口，不按轮次长链接
     （分析页默认首轮生产，可切「全部轮次」看后续轮） */
  const [profileReady, setProfileReady] = useState<string[]>([]);
  useEffect(() => {
    if (!activeSid || busy || eventsSid !== activeSid) return;
    if (!events.some((e) => e.type === "user")) return;
    setProfileReady((cur) => (cur.includes(activeSid) ? cur : [...cur, activeSid]));
  }, [activeSid, busy, events, eventsSid]);


  const loadingSession = !!activeSid && eventsSid !== activeSid;
  /* 思考段进入工具/正文阶段立刻铺满，不再滞后挤字 */
  const smoothThinking = useFluidText(
    streaming?.thinking || "",
    !loadingSession && !!streaming && !streaming.text && !streaming.toolRaw && !streaming.toolName && !streaming.toolOrphan,
  );
  const smoothText = useFluidText(streaming?.text || "", !loadingSession && !!streaming);

  const settledBaseCount =
    settledBaseRef.current.sid === activeSid && settledBaseRef.current.sid !== null
      ? settledBaseRef.current.count
      : Number.POSITIVE_INFINITY;
  const taskViewTitle = activeSession?.title || "新对话";
  usePageTitle(canvasFollow ? null : taskViewTitle);
  const displayEvents = events;
  const knownJobKey = (activeSession?.jobs || []).join(",");
  const eventsDerived = useMemo(
    () => buildEventsDerived(displayEvents, activeSid, settledBaseCount),
    [displayEvents, activeSid, settledBaseCount],
  );
  const emptyActiveTurn = useMemo(() => createEmptyTurn(activeSid), [activeSid]);
  const renderedTurns = useMemo(
    () => (busy && eventsDerived.turns.length === 0 ? [emptyActiveTurn] : eventsDerived.turns),
    [busy, eventsDerived.turns, emptyActiveTurn],
  );
  const shownTurns = renderedTurns;
  const shownBusy = busy;
  const profileTurnStart =
    !loadingSession && !busy && activeSid && profileReady.includes(activeSid) && renderedTurns.length > 0
      ? renderedTurns[renderedTurns.length - 1].start
      : null;

  const activeLiveState = useMemo<ActivityLiveState | null>(() => {
    if (!busy) return null;
    return {
      thinking: smoothThinking,
      toolRaw: streaming?.toolRaw || "",
      toolRawName: streaming?.toolRawName,
      toolName: streaming?.toolName,
      toolArgs: streaming?.toolArgs,
      toolOut: streaming?.toolOut || "",
      toolStartTs: streaming?.toolStartTs,
      toolOrphan: streaming?.toolOrphan,
      tools: streaming?.tools,
      toolMedia: streaming?.toolImage
        ? { kind: "image", path: streaming.toolImage, v: streaming.toolImageV }
        : streaming?.toolVideo
          ? { kind: "video", path: streaming.toolVideo, v: streaming.toolVideoV }
          : undefined,
      textStreaming: !!smoothText,
      compactNote: streaming?.compactNote,
      retryNote: streaming?.retryNote,
      gateNote: streaming?.gateNote,
      gateAborted: streaming?.gateAborted,
      plan: streaming?.plan,
    };
  }, [busy, smoothThinking, smoothText, streaming]);

  // 避免 compactNote / retryNote / gateNote 在活动工作卡与底部流式气泡重复显示
  const lastTurn = renderedTurns.length > 0 ? renderedTurns[renderedTurns.length - 1] : null;
  const activeTurnShowsStatusInCard = busy && !smoothText && (!lastTurn || lastTurn.activeAnswerIdx < 0);
  const liveStatusNote = streaming?.retryNote || streaming?.gateNote || streaming?.compactNote;
  const bottomStatusNote = !activeTurnShowsStatusInCard ? liveStatusNote : undefined;

  // 输入框正上方动态浮出计划条（FloatingPlanDock）：仅当前活跃轮存在有效计划且未终结时浮出
  const activeTurnForDock =
    busy && !loadingSession && lastTurn && lastTurn.activeAnswerIdx < 0 ? lastTurn : null;
  const dockStreamingPlan = streaming?.plan;
  const dockPlan = useMemo<PlanState | undefined>(() => {
    if (!activeTurnForDock) return undefined;
    return mergePlanState(activeTurnForDock.activePlan, dockStreamingPlan);
  }, [activeTurnForDock, dockStreamingPlan]);
  const showFloatingPlanDock = Boolean(dockPlan && dockPlan.steps.length > 0);
  const activeTurnHasActivity = Boolean(
    busy &&
      lastTurn &&
      (lastTurn.activeActivityItems.length > 0 || !!lastTurn.activePlan || !!dockStreamingPlan),
  );
  const activeTurnFoldKey = activeTurnForDock ? activeTurnForDock.foldKey : null;
  const handleDockOpenLiveLog = useCallback(() => {
    if (!activeTurnFoldKey) return;
    setOpenFold((m) => (m[activeTurnFoldKey] ? m : { ...m, [activeTurnFoldKey]: true }));
    requestAnimationFrame(() => scrollToBottom("smooth"));
  }, [activeTurnFoldKey]);

  // 严格收窄 Dock 依赖到具体原子字段，避免 60fps 思考流增长反复触发 partialToolArgs / translateToolCall 与 Dock 重渲染
  const dockToolName = streaming?.toolName;
  const dockToolRawName = streaming?.toolRawName;
  const dockToolRaw = streaming?.toolRaw || "";
  const dockToolArgs = streaming?.toolArgs;
  const dockToolOut = streaming?.toolOut || "";
  const dockToolOrphan = Boolean(streaming?.toolOrphan);
  const dockHasThinking = Boolean(streaming?.thinking);
  const dockTextStreaming = Boolean(streaming?.text);
  const dockResetKey = lastTurn
    ? `${activeSid || "__draft__"}:${lastTurn.foldKey}:${lastTurn.attemptStartIdx}:${lastTurn.hasPriorFailure ? "r" : "c"}`
    : activeSid || "__draft__";

  const dockLiveAction = useMemo<PlanLiveAction | null>(() => {
    if (!showFloatingPlanDock || !busy || dockTextStreaming) return null;
    const rawName = dockToolName || dockToolRawName;
    const hasLiveTool = Boolean(
      !isPlanToolName(rawName) && (dockToolRaw || dockToolName || dockToolOrphan),
    );
    const toolName = hasLiveTool ? rawName : undefined;
    const receiving = Boolean(hasLiveTool && dockToolRaw && !dockToolName);
    const rawSlice = hasLiveTool && dockToolRaw ? dockToolRaw.slice(0, 2000) : "";
    const args = hasLiveTool
      ? dockToolArgs ?? (rawSlice ? partialToolArgs(toolName, rawSlice) : undefined)
      : undefined;
    const bashDescClosed = toolName === "bash" && hasClosedBashDescription(args);
    const waitingToolHeader = Boolean(
      hasLiveTool && isPendingReceivingTool(toolName, args, receiving),
    );
    const info =
      hasLiveTool && !waitingToolHeader
        ? translateToolCall(toolName, args, {
            orphan: dockToolOrphan && !toolName,
            receiving,
          })
        : null;
    const progress =
      hasLiveTool && toolName === "submit_job"
        ? parseSubmitProgress(dockToolOut)
        : null;
    let outTail = "";
    if (!progress && hasLiveTool && dockToolOut) {
      const src = dockToolOut;
      let end = src.length;
      while (end > 0) {
        while (end > 0 && src.charCodeAt(end - 1) <= 32) end--;
        if (end === 0) break;
        const nl = src.lastIndexOf("\n", end - 1);
        const line = src.slice(nl + 1, end).trim();
        if (line) {
          outTail = line;
          break;
        }
        end = nl;
      }
    }
    const toolTitle = waitingToolHeader
      ? undefined
      : receiving && toolName !== "bash"
        ? info?.action
        : info?.title;
    return {
      hasLiveTool: hasLiveTool && !waitingToolHeader,
      toolName,
      toolTitle,
      receiving,
      bashDescClosed,
      progress,
      outTail,
      thinking: (!hasLiveTool || waitingToolHeader) && dockHasThinking ? "正在思考中…" : undefined,
      onOpenLiveLog: handleDockOpenLiveLog,
      onOpenLiveThinking: handleDockOpenLiveLog,
    };
  }, [
    showFloatingPlanDock,
    busy,
    dockTextStreaming,
    dockToolName,
    dockToolRawName,
    dockToolRaw,
    dockToolArgs,
    dockToolOut,
    dockToolOrphan,
    dockHasThinking,
    handleDockOpenLiveLog,
  ]);

  useEffect(() => {
    if (showFloatingPlanDock && stickRef.current) scrollToBottom("instant");
  }, [showFloatingPlanDock]);

  /* 切会话时输入胶囊做一次极轻微的弹性安顿，与消息流同频呼应（不影响输入与焦点） */
  useEffect(() => {
    if (!composerDidMountRef.current) {
      composerDidMountRef.current = true;
      return;
    }
    const el = composerRef.current;
    if (!el || typeof el.animate !== "function") return;
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    el.animate(
      [
        { transform: "translateY(3px) scale(0.995)" },
        { transform: "translateY(-1px) scale(1.001)", offset: 0.55 },
        { transform: "none" },
      ],
      { duration: 320, easing: "cubic-bezier(0.22, 1, 0.36, 1)" },
    );
  }, [activeSid]);

  /* 桌面会话列表液态滑块指示器：追踪当前激活 SessionRow，切换时弹簧滑移 */
  const sessListRef = useRef<HTMLDivElement | null>(null);
  const [sessPill, setSessPill] = useState<{
    x: number; y: number; w: number; h: number; visible: boolean; animate: boolean;
  }>({ x: 0, y: 0, w: 0, h: 0, visible: false, animate: false });
  const measureSessPill = useCallback((animate: boolean) => {
    const box = sessListRef.current;
    if (!box) return;
    const act = box.querySelector<HTMLElement>('[data-sess-active="1"]');
    if (!act) {
      setSessPill((prev) => (prev.visible ? { ...prev, visible: false, animate } : prev));
      return;
    }
    setSessPill((prev) => ({
      x: act.offsetLeft,
      y: act.offsetTop,
      w: act.offsetWidth,
      h: act.offsetHeight,
      visible: true,
      animate: animate && prev.visible && prev.h > 0,
    }));
  }, []);
  useLayoutEffect(() => {
    measureSessPill(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [activeSid, sessions, renaming, confirmDelSid, listPane]);
  useEffect(() => {
    const box = sessListRef.current;
    if (!box || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => measureSessPill(false));
    ro.observe(box);
    return () => ro.disconnect();
  }, [measureSessPill]);

  const renderSessionEmptyState = (padClass: string) => {
    if (sessSearch) {
      return (
        <SessionSearchEmpty
          query={sessSearch}
          sessGroup={sessGroup}
          sessUser={sessUser}
          onGroupAll={() => onSessGroupChange("all")}
          onUserAll={() => onSessUserChange("")}
          onClear={clearSessSearch}
          className={padClass}
        />
      );
    }
    if (sessUser && sessLoaded) {
      return (
        <div className={`${padClass} text-center text-[12px] leading-5 text-ink4`}>
          当前分组没有「{sessUser === "__me__" ? "我的" : sessUser}」的会话。
          <button className="ml-1 text-acc transition hover:underline" onClick={() => onSessUserChange("")}>看全部成员</button>
        </div>
      );
    }
    return (
      <div className={`${padClass} text-center text-[12px] text-ink4`}>
        {!sessLoaded ? "加载中…" : sessGroup === "running" ? sessEmptyText : "还没有会话，点上方「新对话」开始"}
      </div>
    );
  };

  const sessionSearchBoxNode = (opts?: { compact?: boolean; autoFocus?: boolean; className?: string; total?: number | null }) => (
    <div className={opts?.className}>
      <SessionSearchBox
        value={sessSearchInput}
        onChange={setSessSearchInput}
        onClear={clearSessSearch}
        onCompositionStart={() => setSessComposing(true)}
        onCompositionEnd={(val) => { setSessSearchInput(val); setSessComposing(false); }}
        searching={sessSearching}
        total={opts?.total !== undefined ? opts.total : sessTotal}
        activeQuery={sessSearch}
        compact={opts?.compact}
        autoFocus={opts?.autoFocus}
      />
    </div>
  );

  return (
    <div ref={chatLayoutRef} className="flex h-full min-w-0 bg-card">
      {/* 会话列表（独立 chat 页桌面；cockpit 面板不渲染） */}
      {listPane && (
        <div className="relative hidden min-w-0 shrink-0 flex-col border-r border-line bg-sidebar md:flex"
          style={{ width: Math.max(200, sessionsWidth ?? 244), maxWidth: sessionsWidth === null ? undefined : "max(200px, calc(100% - 360px))" }}>
          <ResizeHandle
            edge="right"
            label="调整会话列表宽度"
            min={200}
            max={maxSessionsWidth}
            onResizeStart={() => () => setSessionsWidth(sessionsWidth)}
            onResize={setSessionsWidth}
            onReset={() => setSessionsWidth(null)}
          />
          <div className="p-3">
            <>
                {/* 会话拖到这上面松手 = 直接开新对话并引用该会话（见 draftDropProps） */}
                <Button variant="primary" icon="plus"
                  className={`w-full ${draftDropOver ? "ring-2 ring-acc ring-offset-1" : ""}`}
                  {...draftDropProps} onClick={startDraft}>新对话</Button>
                <div className={restrictedMember ? "hidden" : "mt-2.5 grid grid-cols-2 gap-1.5 [&>select]:min-w-0"}>
                  {/* 会话分组筛选：API 会话在子文件夹，主列表默认只显工作台 */}
                  <select value={sessGroup} onChange={(e) => onSessGroupChange(e.target.value)}
                    className="h-7 w-full cursor-pointer truncate rounded-[8px] border border-transparent bg-raise pl-2 text-[11.5px] font-medium text-ink2 outline-none transition hover:bg-press focus:border-acc/50 focus:bg-card"
                    title="按分组筛选会话（API 会话默认隐藏）">
                    <option value="front">工作台</option>
                    <option value="api">API</option>
                    <option value="running">运行中（全部）</option>
                    <option value="all">全部分组</option>
                  </select>
                  {/* 发起人来自会话创建记录；计数覆盖当前分组的已有快照。 */}
                  <select value={sessUser} onChange={(e) => onSessUserChange(e.target.value)}
                    className="h-7 w-full cursor-pointer truncate rounded-[8px] border border-transparent bg-raise pl-2 text-[11.5px] font-medium text-ink2 outline-none transition hover:bg-press focus:border-acc/50 focus:bg-card"
                    title="按发起人筛选会话（发起人=会话首建时登录的用户；老会话可能没记录）。用的人多时先「只看我的」再找">
                    {memberSelectOptions}
                  </select>
                </div>
                {sessionSearchBoxNode({ className: "mt-2" })}
            </>
          </div>
          <div ref={sessListRef} className="relative min-h-0 flex-1 space-y-0.5 overflow-auto px-2 pb-3" onScroll={onSessionsScroll}>
            {sessPill.h > 0 && (
              <span
                aria-hidden
                className="pointer-events-none absolute left-0 top-0 z-0 rounded-[11px] border border-line bg-card shadow-[0_2px_10px_rgba(0,0,0,0.06),0_1px_2px_rgba(0,0,0,0.03)]"
                style={{
                  width: sessPill.w,
                  height: sessPill.h,
                  opacity: sessPill.visible ? 1 : 0,
                  transform: `translate3d(${sessPill.x}px, ${sessPill.y}px, 0) scale(${sessPill.visible ? 1 : 0.975})`,
                  transition: sessPill.animate
                    ? "transform 300ms cubic-bezier(0.32, 0.72, 0, 1), height 250ms cubic-bezier(0.32, 0.72, 0, 1), width 250ms cubic-bezier(0.32, 0.72, 0, 1), opacity 200ms ease"
                    : "opacity 200ms ease, transform 240ms cubic-bezier(0.22, 1, 0.36, 1)",
                }}
              >
                <span className="absolute left-[5px] top-1/2 h-3.5 w-[3px] -translate-y-1/2 rounded-full bg-acc/85" />
              </span>
            )}
            {sessErr && <ErrorBox text={sessErr} onRetry={reloadSessions} className="mb-2" />}
            {sessions.map((s) => (
              <SessionRow key={s.id} s={s} active={s.id === activeSid} pillOwned={sessPill.h > 0} href={sessHref(s.id)}
                searchQuery={sessSearch}
                renaming={renaming} confirmDel={confirmDelSid}
                onSelect={() => switchToSession(s.id)}
                onStartRename={() => startRename(s)} onStartDelete={() => startDelete(s.id)}
                onTogglePin={() => togglePin(s)}
                onRenameChange={(v) => setRenaming({ sid: s.id, val: v })}
                onRenameCommit={commitRename} onRenameCancel={() => setRenaming(null)}
                onDelConfirm={() => doDelete(s.id)} onDelCancel={() => setConfirmDelSid(null)} />
            ))}
            {sessionPagination}
            {!sessErr && sessions.length === 0 && renderSessionEmptyState("px-2 py-6")}
          </div>
        </div>
      )}


      <div className="flex min-w-0 flex-1 flex-col"
        onDragEnter={onDragEnterBox} onDragOver={onDragOverBox}
        onDragLeave={onDragLeaveBox} onDrop={onDropBox}>
        {/* 拖拽提示层：松手即加为附件 */}
        {dragOver && !viewingAgent && (
          <div className="pointer-events-none fixed inset-0 z-50 flex items-center justify-center bg-acc/10">
            <div className="flex items-center gap-2 rounded-2xl border-2 border-dashed border-acc bg-card/95 px-6 py-4 text-[14px] font-medium text-acc shadow-card">
              <Icon name="clip" size={18} /> 松开添加为附件（图片 / 视频 / 文档）
            </div>
          </div>
        )}
        {/* 会话拖入提示层：松手把该会话作为引用写进输入框 */}
        {sessDragOver && !viewingAgent && (
          <div className="pointer-events-none fixed inset-0 z-50 flex items-center justify-center bg-acc/10">
            <div className="flex max-w-[min(560px,80vw)] items-center gap-2 rounded-2xl border-2 border-dashed border-acc bg-card/95 px-6 py-4 text-[14px] font-medium text-acc shadow-card">
              <Icon name="at" size={18} className="shrink-0" />
              <span className="min-w-0 truncate">
                松开引用会话{draggingSession?.title ? `「${draggingSession.title}」` : ""}
              </span>
            </div>
          </div>
        )}
        {listPane ? (
          /* 顶栏（独立 chat 页）：会话列表在左侧竖排——顶栏只留状态点+标题
             + token 统计；移动端补「菜单（抽屉）」入口，新对话在抽屉里 */
          <div className="glass-bar z-10 flex items-center gap-2 border-b border-line px-3.5 py-2.5">
            <IconButton icon="menu" label="会话列表" className="-ml-1 md:hidden" onClick={() => setDrawerOpen(true)} />
            <div className="min-w-0 flex-1">
              <div key={viewingAgent || activeSid || "__draft__"} className="chat-header-swap flex items-center gap-2">
                <span className="relative flex h-2 w-2 shrink-0">
                  {shownBusy && <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-acc opacity-60" />}
                  <span className={`relative inline-flex h-2 w-2 rounded-full transition-colors ${shownBusy ? "bg-acc" : activeSid ? "bg-emerald-500/75" : "bg-acc/55"}`} />
                </span>
                <span className="min-w-0 flex-1 truncate text-[14px] font-semibold tracking-[-0.015em] text-ink">{taskViewTitle}</span>
              </div>
              {/* 副标题行已去：只留状态点+标题 */}
            </div>
            {/* 右上角工单入口：点击 = 会话相关工单下拉（只显当前会话涉及的工单；无单不显） */}
            {!viewingAgent && boundJob && <JobEntry boundJob={boundJob} boundJobs={boundJobs} onOpenJob={openJob} />}
            {!viewingAgent && !loadingSession && sessStats.ctx != null && <SessTokenStats {...sessStats} />}
          </div>
        ) : (

        <div className="glass-bar relative z-20 flex items-center gap-1.5 border-b border-line px-2.5 py-2 md:px-3">
          <button onClick={() => {
            const opening = !menuOpen;
            setMenuOpen(opening);
            /* 打开即按画布上下文定默认：在节点画布 → 本画布；在工单页 → 本工单 */
            if (opening && canvasCid) { setSessJob(null); setSessMode("canvas"); void reloadCanvasSessions(canvasCid); }
            else if (opening && busState.ctxJob) { setSessJob(busState.ctxJob); setSessMode("job"); }
          }} title="切换 / 管理会话"
            className="flex min-w-0 flex-1 items-center gap-2 rounded-[10px] px-2 py-1 text-left transition hover:bg-raise">
            <span key={activeSid || "__draft__"} className="chat-header-swap flex min-w-0 flex-1 items-center gap-2">
              <span className="relative flex h-2 w-2 shrink-0">
                {busy && <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-acc opacity-60" />}
                <span className={`relative inline-flex h-2 w-2 rounded-full transition-colors ${busy ? "bg-acc" : activeSid ? "bg-emerald-500/75" : "bg-acc/55"}`} />
              </span>
              <span className="min-w-0 flex-1">
                <span className="block truncate text-[14px] font-semibold tracking-[-0.015em] text-ink">{activeSession?.title || "新对话"}</span>
                {/* 副标题行已去（独立 chat 页/面板同口径） */}
              </span>
            </span>
            <Icon name="chevron" size={13} className={`shrink-0 text-ink4 transition-transform ${menuOpen ? "rotate-180" : ""}`} />
          </button>
          {/* 新对话提到顶栏：面板只在工单/样本页挂载，这里开新对话就是「让 Agent 改这条视频」，
              藏在会话下拉里没人找得到 */}
          {(
            <Button variant="primary" size="sm" icon="plus"
              onClick={() => { setMenuOpen(false); startDraft(); }}
              title={canvasCid
                ? "在当前画布开启一段新对话（仍绑定本画布）"
                : `开一个新对话，说完要怎么改，Agent 直接改${isSampleCtx ? "这条样本视频" : "这张工单"}并重新渲染（自动带上引用）`}
              className="relative z-50 shrink-0 whitespace-nowrap rounded-full px-3">{editAction}</Button>
          )}
                    {/* Token 统计（浮动展开）：明细悬停展开，口径同 pi TUI footer */}
          {!loadingSession && sessStats.ctx != null && <SessTokenStats {...sessStats} />}
          {onToggleCollapsed && (
            <IconButton
              icon="panel"
              label={canvasCid ? "收起 Agent 面板 (⌘J)" : "收起面板（工单内容获得全宽）"}
              onClick={onToggleCollapsed}
            />
          )}

          {menuOpen && (() => {
            const filteredCanvasSessions = sessSearch
              ? canvasSessions.filter((s) =>
                  (s.title || "").toLowerCase().includes(sessSearch.toLowerCase()),
                )
              : canvasSessions;
            const visibleDropdownSessions =
              canvasCid
                ? filteredCanvasSessions
                : sessMode === "job" && sessJob && jobSessList
                  ? jobSessList
                  : sessions;
            return (
          <>
            <div className="fixed inset-0 z-40" onClick={() => setMenuOpen(false)} />
            <div className="pop-in glass-pop absolute inset-x-1.5 top-full z-50 mt-1.5 max-h-[min(420px,60vh)] overflow-auto rounded-2xl border border-line p-1.5 shadow-pop">
              {sessionSearchBoxNode({
                compact: true,
                autoFocus: true,
                className: "mb-1.5",
                total:
                  canvasCid
                    ? filteredCanvasSessions.length
                    : sessMode === "job" && sessJob && jobSessList
                      ? jobSessList.length
                      : sessTotal,
              })}
              {canvasCid && (
                <div className="mb-1.5 flex items-center justify-between rounded-[10px] bg-raise/80 px-2.5 py-1 text-[11.5px] font-medium text-ink2"
                  title="仅展示绑定当前节点画布的协作会话，防止跨画布串联">
                  <span>本画布对话 <span className="font-mono text-ink4">{canvasSessions.length}</span></span>
                  <button
                    type="button"
                    onClick={() => { setMenuOpen(false); startDraft(); }}
                    className="rounded-md px-1.5 py-0.5 text-[11px] font-medium text-acc transition hover:bg-accs">
                    + 新对话
                  </button>
                </div>
              )}
              {!canvasCid && sessJob && (
                <div className="mb-1.5 flex items-center gap-0.5 rounded-[10px] bg-press p-0.5"
                  title="「本工单」= 只列出与工单相关的会话（消息里引用过 / 该单的任务或设计稿出在这个会话）">
                  <button onClick={() => setSessMode("job")}
                    className={`flex-1 rounded-[8px] px-2 py-1 text-[11.5px] font-medium transition ${sessMode === "job" ? "bg-card text-ink shadow-[0_1px_3px_rgba(0,0,0,0.08)]" : "text-ink4 hover:text-ink2"}`}>
                    本工单 <span className="font-mono">{jobSessList ? jobSessList.length : 0}</span>
                  </button>
                  <button onClick={() => setSessMode("all")}
                    className={`flex-1 rounded-[8px] px-2 py-1 text-[11.5px] font-medium transition ${sessMode === "all" ? "bg-card text-ink shadow-[0_1px_3px_rgba(0,0,0,0.08)]" : "text-ink4 hover:text-ink2"}`}>
                    全部 {sessTotal ?? sessions.length}
                  </button>
                </div>
              )}
              {/* 发起人筛选仅用于「全部」列表，本工单/本画布模式不受影响。 */}
              {!canvasCid && sessMode === "all" && (
                <select value={sessUser} onChange={(e) => onSessUserChange(e.target.value)}
                  className="mb-1.5 h-8 w-full cursor-pointer rounded-[9px] border border-transparent bg-raise pl-2.5 text-[12px] font-medium text-ink2 outline-none transition hover:bg-press max-md:h-9 max-md:text-[16px]"
                  title="按发起人筛选会话（发起人=会话首建时登录的用户；老会话可能没记录）">
                  {memberSelectOptions}
                </select>
              )}
              {canvasCid && canvasSessErr && (
                <ErrorBox text={canvasSessErr} onRetry={() => void reloadCanvasSessions(canvasCid)} className="mb-1.5" />
              )}
              {sessErr && !canvasCid && <ErrorBox text={sessErr} onRetry={reloadSessions} className="mb-1" />}
              {canvasCid && !canvasSessErr && filteredCanvasSessions.length === 0 && (
                <div className="px-2 py-3 text-center text-[12px] text-ink4">
                  {!canvasSessLoaded
                    ? "加载中…"
                    : sessSearch
                      ? `本画布没有包含「${sessSearch}」的会话。`
                      : "这张画布还没有对话记录，直接发送第一条消息即可开始"}
                </div>
              )}
              {!canvasCid && sessions.length === 0 && !sessErr && sessMode === "all" && (
                sessSearch ? (
                  renderSessionEmptyState("px-2 py-3")
                ) : sessUser && sessLoaded ? (
                  <div className="px-2 py-3 text-center text-[12px] leading-5 text-ink4">
                    当前分组没有「{sessUser === "__me__" ? "我的" : sessUser}」的会话。
                    <button className="ml-1 text-acc transition hover:underline" onClick={() => onSessUserChange("")}>看全部成员</button>
                  </div>
                ) : (
                  <div className="px-2 py-3 text-center text-[12px] text-ink4">{!sessLoaded ? "加载中…" : sessGroup === "running" ? sessEmptyText : `还没有会话，点上方「${editAction}」开始`}</div>
                )
              )}
              {sessions.length === 0 && !sessErr && sessMode === "job" && !sessJob && (
                <div className="px-2 py-3 text-center text-[12px] text-ink4">{!sessLoaded ? "加载中…" : `还没有会话，点上方「${editAction}」开始`}</div>
              )}
              {sessMode === "job" && sessJob && jobSessList && jobSessList.length === 0 &&
                (sessLoaded || jobSessions) && (
                  sessSearch ? (
                    <div className="px-2 py-3 text-center text-[12px] leading-5 text-ink4">
                      <div>本工单没有包含「{sessSearch}」的会话。</div>
                      <div className="mt-1 flex flex-wrap items-center justify-center gap-2">
                        <button className="text-acc transition hover:underline" onClick={() => setSessMode("all")}>搜全部会话</button>
                        <button className="text-acc transition hover:underline" onClick={clearSessSearch}>清除搜索</button>
                      </div>
                    </div>
                  ) : (
                    <div className="px-2 py-3 text-center text-[12px] text-ink4">
                      这张工单还没有相关会话 —— 点上方「{editAction}」直接开（会自动带上工单/样本引用）
                    </div>
                  )
                )}
              {visibleDropdownSessions.map((s) => (
                <SessionRow key={s.id} s={s} active={s.id === activeSid} flat href={hashPath("chat", s.id)}
                  task={sessMode === "job" ? jobTaskSids[s.id] : undefined}
                  searchQuery={sessSearch}
                  renaming={renaming} confirmDel={confirmDelSid}
                  onSelect={() => { setMenuOpen(false); switchToSession(s.id); }}
                  onStartRename={() => startRename(s)} onStartDelete={() => startDelete(s.id)}
                  onTogglePin={() => togglePin(s)}
                  onRenameChange={(v) => setRenaming({ sid: s.id, val: v })}
                  onRenameCommit={commitRename} onRenameCancel={() => setRenaming(null)}
                  onDelConfirm={() => doDelete(s.id)} onDelCancel={() => setConfirmDelSid(null)} />
              ))}
              {!canvasCid && sessMode === "all" && sessionPagination}
            </div>
          </>
            );
          })()}
        </div>
        )}

        {/* 消息区（点 chat 背景=非面板/非弹层区域 → 退出策略面板，回到选技能位）
            外层 relative 包裹层：右缘叠「用户消息快速导航」rail */}
        <div className="relative min-h-0 min-w-0 flex-1">
        <div ref={scrollBoxRef}
          onScroll={onScrollBox}
          onWheel={onWheelBox}
          onTouchMove={onTouchMoveBox}
          onKeyDown={onKeyDownBox}
          onClick={(e) => {
            if (!selStrategy) return;
            /* 面板自身（含内部弹出的选样本/选人设 Modal，非 portal 都在面板 DOM 内）不退出 */
            if ((e.target as HTMLElement).closest("[data-strat-panel]")) return;
            closeStrategy();
          }}
          className="h-full overflow-auto py-4 pl-3 pr-3 md:py-5 md:pl-6 md:pr-10">
          <div ref={contentRef} className={`mx-auto w-full min-w-0 space-y-4 ${!loadingSession && events.length === 0 && !selStrategy && !canvasFollow ? "max-w-[1040px]" : "max-w-[860px]"}`}>
            {!viewingAgent && <>
            {!loadingSession && events.length === 0 && (selStrategy || !canvasFollow) && (
              guideOpen ? (
                <div className="chat-stage-breathe mt-[3.5vh]">
                  <CreativeGuide model={effModel} disabledSkills={disabledSkills}
                    materialNames={attachments.map((a) => String(a.name || "附件"))}
                    onClose={() => setGuideOpen(false)} onApply={applyGuideDraft} />
                </div>
              ) : selStrategy ? (
                <div key={`strat-${selStrategy.skill.name}`} className="chat-stage-breathe mt-[7vh]">
                  <StrategyForm
                    strategy={selStrategy}
                    values={stratValues}
                    onChange={setStratValue}
                    input={input}
                    inSync={stratInSync}
                    everSynced={stratEverSynced}
                    onForceSync={forceSyncStrat}
                    onClose={closeStrategy}
                    busy={busy}
                    missing={stratMissing}
                    collapsed={stratCollapsed}
                    onToggleCollapsed={() => setStratCollapsed((c) => !c)}
                  />
                </div>
              ) : (
              <div key="draft-hero" className="chat-stage-breathe mx-auto mt-[3.5vh] max-w-[1040px]">
                <div className="flex flex-col items-center text-center">
                  <div className="chat-draft-orb relative mb-4">
                    <span aria-hidden className="ai-hero-orbit pointer-events-none absolute -inset-6 rounded-[36px] opacity-85" />
                    <div className="relative rounded-[24px] bg-gradient-to-br from-[#38bdf8]/45 via-[#818cf8]/45 to-[#ff574d]/45 p-[1.5px] shadow-[0_18px_48px_rgba(99,102,241,0.22),0_6px_18px_rgba(0,0,0,0.08)]">
                      <Logo className="relative h-[76px] w-[76px] rounded-[22px] bg-white" />
                    </div>
                  </div>
                  <span className="mb-2 inline-flex items-center gap-1.5 rounded-full border border-line bg-card/85 px-3 py-1 text-[10.5px] font-semibold tracking-[0.18em] text-ink3 uppercase shadow-xs backdrop-blur-md">
                    <span className="h-1.5 w-1.5 rounded-full bg-gradient-to-r from-[#007aff] to-[#ec4899]" />
                    AI Native Video Studio
                  </span>
                  <h2 className="text-[27px] font-bold tracking-[-0.03em] leading-tight text-ink sm:text-[31px]">
                    你想做一条<span className="ai-hero-title-gradient">什么视频？</span>
                  </h2>
                  <p className="mt-1.5 max-w-[460px] text-[13.5px] leading-6 text-ink3">
                    没想好，可以一起找方向；有想法，就挑个方案或直接写下来。
                  </p>
                </div>
                <div className="mt-5">
                  <CreativeGuideEntry onStart={() => setGuideOpen(true)} disabled={busy || sending} />
                  <p className="mb-3 text-center text-[12px] text-ink4">已经有想法？直接挑选创作技能，或在下方输入需求</p>
                  {availStrategies.length > 0 ? (
                    <StrategyBreezeStage strategies={availStrategies} activeName={selStrategy?.skill.name} onPick={selectStrategy} />
                  ) : !strategiesLoaded ? (
                    /* 首拉中：显「技能加载中…」占位，不出建议列表 */
                    <div className="flex items-center justify-center gap-2 py-6 text-[13px] text-ink4">
                      <Spinner size={14} /> 技能加载中…
                    </div>
                  ) : (
                    <div className="stagger-grid grid gap-2.5">
                      {SUGGESTIONS.map((s, i) => (
                        <button key={i} onClick={() => { autoTextRef.current = true; stratFollowRef.current = false; setInput(s); taRef.current?.focus(); }}
                          className="card-lift group flex items-center gap-3 rounded-2xl border border-line bg-card px-4 py-3 text-left text-[13.5px] text-ink2 shadow-card">
                          <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-accs text-acc transition group-hover:bg-acc group-hover:text-white">
                            <Icon name="arrow-up" size={14} />
                          </span>
                          <span className="line-clamp-2 leading-5">{s}</span>
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              </div>
              )
            )}
            {/* 面板空态（节点画布模式：0-LLM-call 草稿态 + 4 张 Apple-HIG 起手卡 + 本画布历史会话） */}
            {!loadingSession && events.length === 0 && !selStrategy && canvasFollow && !busy && !sending && canvasCid && (() => {
              const hasExistingNodes = Object.keys(busState.canvasNodeIndex).length > 0;
              const starters = [
                {
                  icon: "canvas",
                  title: "规划一条 15 秒短片蓝图",
                  sub: "0 成本搭建角色、分镜与配乐节点，先不触发生成",
                  prompt: "帮我在这张画布上规划一条 15 秒竖屏短片的完整蓝图：先建角色图、3 个分镜视频、背景音乐和智能成片节点，并连好上下游关系，先不要触发生成。",
                },
                {
                  icon: "clapperboard",
                  title: "把我的剧本拆解成分镜卡",
                  sub: "逐镜拆解提示词与时长，自动排好拓扑连线",
                  prompt: "请帮我把下面这段剧本拆解成画布上的角色图和逐镜视频卡，排好分镜泳道并连入智能成片：\n",
                },
                {
                  icon: "user",
                  title: "选个人设和 BGM 快速起盘",
                  sub: "直接复用人设库与配乐库放进画布分区",
                  prompt: "先帮我从人设库和 BGM 库挑一套适合现代轻喜剧风格的主角和配乐，放到画布对应分区里，我们再继续细化分镜。",
                },
                hasExistingNodes
                  ? {
                      icon: "sparkles",
                      title: "基于画布已有素材扩写分镜",
                      sub: "读取当前节点与风格，增量续写承接镜头",
                      prompt: "先读取我当前画布里已有的节点和连线，基于现有角色和画面风格，帮我续写 2 个承接分镜并自动排版。",
                    }
                  : {
                      icon: "wand",
                      title: "从一句卖点搭出信息流广告",
                      sub: "角色、场景、镜头、配音与成片一次排齐",
                      prompt: "我想做一条竖屏信息流产品广告，先帮我在画布里搭出商品展示、角色口播和结尾转化 3 段分镜蓝图，先不要触发付费生成。",
                    },
              ];
              return (
                <div key="canvas-empty" className="chat-stage-breathe mx-auto mt-[3vh] max-w-[440px] px-1">
                  <div className="text-center">
                    <div className="mb-3 flex justify-center">
                      <div className="flex h-12 w-12 items-center justify-center rounded-[16px] bg-accs text-acc ring-1 ring-inset ring-acc/15">
                        <Icon name="sparkles" size={22} />
                      </div>
                    </div>
                    <h2 className="text-[17px] font-semibold tracking-[-0.02em] leading-6 text-ink">
                      画布创作助手
                    </h2>
                    <p className="mt-1 text-[12.5px] leading-5 text-ink3">
                      {canvasCtx?.name ? `正在协作「${canvasCtx.name}」· ` : ""}说出想法，Agent 直接在右侧实时搭出分镜与链路；点选画布卡片即可上下文联动。
                    </p>
                  </div>
                  {canvasSessErr && canvasCid && (
                    <ErrorBox text={canvasSessErr} onRetry={() => void reloadCanvasSessions(canvasCid)} className="mt-3 text-left" />
                  )}
                  <div className="mt-4 grid gap-2">
                    {starters.map((st) => (
                      <button
                        key={st.title}
                        type="button"
                        onClick={() => {
                          autoTextRef.current = true;
                          stratFollowRef.current = false;
                          setInput(st.prompt);
                          taRef.current?.focus();
                        }}
                        className="card-lift group flex items-start gap-2.5 rounded-2xl border border-line bg-card px-3 py-2.5 text-left shadow-card transition hover:border-acc/35"
                      >
                        <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-xl bg-accs text-acc transition group-hover:bg-acc group-hover:text-white">
                          <Icon name={st.icon} size={14} />
                        </span>
                        <span className="min-w-0 flex-1">
                          <span className="block text-[13px] font-medium leading-5 text-ink">{st.title}</span>
                          <span className="block text-[11.5px] leading-4 text-ink4">{st.sub}</span>
                        </span>
                      </button>
                    ))}
                  </div>
                  {canvasSessions.length > 0 && (
                    <div className="mt-5 space-y-1 text-left">
                      <div className="px-1 pb-1 text-[11px] font-medium text-ink4">本画布最近对话（{canvasSessions.length}）</div>
                      {canvasSessions.slice(0, 4).map((s) => (
                        <button
                          key={s.id}
                          type="button"
                          onClick={() => switchToSession(s.id)}
                          title={s.title || "新对话"}
                          className="flex w-full items-center gap-2 rounded-xl border border-line bg-card px-3 py-2 text-left text-[12px] text-ink2 shadow-card transition hover:border-acc/40 hover:text-ink"
                        >
                          <Icon name="chat" size={12} className="shrink-0 text-ink4" />
                          <span className="min-w-0 flex-1 truncate">{s.title || "新对话"}</span>
                          <span className="shrink-0 font-mono text-[10px] text-ink4">{(s.updated || "").slice(5, 16).replace("T", " ")}</span>
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              );
            })()}
            {/* 面板空态（jobs/样本页、无会话内容）：直接说清这里就是让 Agent 改视频的地方，
                不只靠一个按钮标题暗示 */}
{!loadingSession && events.length === 0 && !selStrategy && canvasFollow && !busy && !sending && !canvasCid && (
              <div key="cockpit-empty" className="chat-stage-breathe mx-auto mt-[7vh] max-w-[440px] px-2 text-center">
                <div className="mb-4 flex justify-center">
                  <div className="flex h-14 w-14 items-center justify-center rounded-[18px] bg-accs text-acc ring-1 ring-inset ring-acc/15">
                    <Icon name="code" size={26} />
                  </div>
                </div>
                <h2 className="text-[19px] font-semibold tracking-[-0.02em] leading-7 text-ink">
                  {isSampleCtx ? "在对话里改这条视频" : "在对话里改这张工单"}
                </h2>
                <p className="mt-2 text-[13px] leading-6 text-ink3">
                  说清要改的地方（镜头、文案、配色、时长…），Agent 直接改源码并重新渲染。
                  想从头开一条，点右上「{editAction}」——会自动带上这张
                  {isSampleCtx ? "样本" : "工单"}的引用。
                </p>
                {isSampleCtx && <SampleSkillCard sampleId={sampleIdOf(busState.ctxJob)!} running={busy}
                  disabled={busy || sending} onUse={(skill) => void useSampleSkill(skill)} />}
                {/* 这张单已经有会话时不靠下拉藏：直接列在空态里，点一下就回去 */}
                {sessJob && jobSessList && jobSessList.length > 0 && (
                  <div className="mt-5 space-y-1 text-left">
                    <div className="px-1 pb-1 text-[11px] text-ink4">这张工单的会话（{jobSessList.length}）</div>
                    {jobSessList.slice(0, 5).map((s) => (
                      <button key={s.id} onClick={() => switchToSession(s.id)} title={s.title || "新对话"}
                        className="flex w-full items-center gap-2 rounded-lg border border-line bg-card px-3 py-2 text-left text-[12px] text-ink2 shadow-card transition hover:border-acc/40 hover:text-ink">
                        <Icon name="chat" size={12} className="shrink-0 text-ink4" />
                        <span className="min-w-0 flex-1 truncate">{s.title || "新对话"}</span>
                        <span className="shrink-0 font-mono text-[10px] text-ink4">{(s.updated || "").slice(5, 16).replace("T", " ")}</span>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}
            {canvasFollow && isSampleCtx && !loadingSession && (events.length > 0 || busy || sending || selStrategy) && (
              <SampleSkillCard key={busState.ctxJob} sampleId={sampleIdOf(busState.ctxJob)!} running={busy}
                disabled={busy || sending} onUse={(skill) => void useSampleSkill(skill)} />
            )}
            {loadingSession && (
              /* 切会话后、新会话快照替换旧 events 前的过渡态：居中呼吸加载胶囊（90ms 后淡入，极快切换不闪屏） */
              <div className="flex min-h-[46vh] items-center justify-center">
                <div className="chat-loader-capsule flex max-w-[84%] items-center gap-3 rounded-2xl border border-line bg-card/90 px-4 py-2.5 text-[13px] text-ink3 shadow-card backdrop-blur-md">
                  <Logo className="h-7 w-7 shrink-0 rounded-[9px] bg-white shadow-xs" thinking />
                  <span className="ai-shimmer-text truncate font-medium">
                    {activeSession?.title ? `正在打开「${activeSession.title}」…` : "正在加载对话…"}
                  </span>
                </div>
              </div>
            )}
            </>}
            {(viewingAgent ? shownTurns.length > 0 : !loadingSession && (events.length > 0 || busy)) && (
              <div key={`sess-stream-${viewingAgent || eventsSid || "draft"}`} className="chat-session-stream w-full min-w-0 space-y-4">
                {shownTurns.map((turn, idx) => {
                  const isTurnActive = shownBusy && idx === shownTurns.length - 1;
                  return (
                    <ChatTurn
                      key={turn.foldKey}
                      turn={turn}
                      events={displayEvents}
                      derived={eventsDerived}
                      isActive={isTurnActive}
                      live={isTurnActive && !viewingAgent ? activeLiveState : null}
                      foldOpen={!!openFold[turn.foldKey]}
                      activeSid={activeSid}
                      sessionCanvasCid={canvasCid || (activeMeta?.id === activeSid ? activeMeta?.canvas_id : null) || activeSession?.canvas_id || null}
                      busy={shownBusy}
                      sending={!viewingAgent && sending}
                      loadingSession={!viewingAgent && loadingSession}
                      flashIdx={viewingAgent ? null : flashIdx}
                      isProfileTurn={!viewingAgent && turn.start === profileTurnStart}
                      settledBaseCount={viewingAgent ? Number.POSITIVE_INFINITY : settledBaseCount}
                      sampleAdopt={sampleAdopt}
                      knownJobsKey={knownJobKey}
                      jobBases={jobBases}
                      streamedAssistantKeysRef={streamedAssistantKeysRef}
                      onToggleFold={handleActivityToggle}
                      onActivityMedia={handleActivityMedia}
                      onOpenFile={openFile}
                      onOpenUrl={openUrl}
                      onOpenJob={openJob}
                      onFileChip={onFileChip}
                      onEditMsg={viewingAgent ? undefined : handleEditMsg}
                      onLightbox={handleLightbox}
                      onAdoptSample={stableAdoptSample}
                      onOpenProfile={handleOpenProfile}
                      onRetryTurn={viewingAgent ? undefined : stableRetryTurn}
                      onNavigateHash={handleNavigateHash}
                    />
                  );
                })}
              </div>
            )}
            {!viewingAgent && !loadingSession && streaming && (smoothText || bottomStatusNote) && (
              <div className="chat-bubble-in flex items-start gap-2.5">
                <Logo className="mt-0.5 h-7 w-7 shrink-0 rounded-full" thinking={!!smoothText} />
                <div className="min-w-0 flex-1 space-y-2">
                  {smoothThinking && !activeTurnHasActivity && (
                    <ThinkingPanel text={smoothThinking} live={false} className="" />
                  )}
                  {smoothText && (
                    <Markdown
                      text={smoothText}
                      onOpenFile={openFile}
                      onOpenUrl={openUrl}
                      jobBases={jobBases}
                      canvasCid={canvasCid || (activeMeta?.id === activeSid ? activeMeta?.canvas_id : null) || activeSession?.canvas_id || null}
                      streaming
                    />
                  )}
                  {bottomStatusNote && (
                    <div
                      className={`chat-step-breathe flex items-center gap-1.5 text-[11px] leading-5 ${
                        streaming.gateNote ? "text-warnd" : "text-ink4"
                      }`}
                    >
                      {streaming.retryNote
                        ? <Spinner size={11} className="shrink-0" />
                        : <Icon
                            name={streaming.gateNote ? "clock" : "shrink"}
                            size={11}
                            className="shrink-0 animate-pulse motion-reduce:animate-none"
                          />}
                      <span>{bottomStatusNote}</span>
                    </div>
                  )}
                </div>
              </div>
            )}
            {!viewingAgent && sending && !busy && !loadingSession && !streaming && (
              <div className="chat-bubble-in flex items-start gap-2.5">
                <Logo className="mt-0.5 h-7 w-7 shrink-0 rounded-full" />
                <div className="flex items-center gap-2 pt-1 text-[12px] text-ink4">
                  <Spinner size={12} /> <span className="ai-shimmer-text font-medium">发送中…</span>
                </div>
              </div>
            )}
            <div ref={scrollBottomRef} className="h-1" />
          </div>
        </div>
          {/* 用户消息快速导航：右上角固定竖排，一条横线=一条用户消息（顺序索引；悬浮看原文，点击跳转） */}
          {!viewingAgent && <UserMessageRail boxRef={scrollBoxRef} contentRef={contentRef} msgs={railMsgs} onJump={jumpToUserMsg} />}
        </div>


        <div className={`bg-card px-3 pt-2.5 md:px-5 ${safeBottom ? "pb-[max(10px,env(safe-area-inset-bottom))]" : "pb-3"}`}>
          <div className="mx-auto max-w-[860px]">
            <div hidden={!!viewingAgent}>
            {/* 附件上传进度（分片粒度）：大视频单发会被 30s 代理超时掐断，
                现在自动分片逐片上传，进度条传多少看得见（.mov 上传失败过） */}
            {uploadProg && (
              <div className="mb-2 flex items-center gap-2 rounded-xl border border-line bg-raise/70 px-3 py-1.5">
                <span className="shrink-0 animate-pulse text-acc"><Icon name="clip" size={13} /></span>
                <span className="min-w-0 flex-1 truncate text-[11px] leading-4 text-ink3" title={`上传中：${uploadProg.name}`}>
                  上传中{uploadProg.frac >= 1 ? "" : ` ${Math.round(uploadProg.frac * 100)}%`}：{uploadProg.name}
                </span>
                <div className="h-1 w-28 shrink-0 overflow-hidden rounded-full bg-press">
                  <div className="h-full rounded-full bg-acc transition-[width] duration-200"
                    style={{ width: `${Math.min(100, Math.round(uploadProg.frac * 100))}%` }} />
                </div>
              </div>
            )}
            {/* 附件预览：图片类（粘贴/拖入/上传）带缩略图，视频/文档保持图标行 */}
            {attachments.length > 0 && (
              <div className="mb-2 flex flex-wrap gap-2">
                {attachments.map((a, ai) => (
                  <span key={a.path || a.url || `${a.name}-${ai}`} className={`inline-flex items-center gap-1.5 rounded-xl border border-line bg-card px-2.5 py-1.5 text-[12px] text-ink3 shadow-card ${a.kind === "image" ? "pl-1.5 pr-2" : ""}`}>
                    {a.kind === "image" ? (
                      a.feedback ? <FeedbackThumbnail file={a.file} />
                        : <img src={a.url || mediaUrl(a.path)} alt={a.name} className="h-9 w-9 shrink-0 rounded-lg border border-line bg-raise object-cover" loading="lazy" />
                    ) : (
                      <Icon name={a.kind === "video" ? "video" : "doc"} size={13} className="text-ink4" />
                    )}
                    <span className="max-w-[180px] truncate">{a.name}</span>
                    <button aria-label={`移除附件 ${a.name}`} className="rounded-full p-0.5 text-ink4 transition hover:bg-press hover:text-bad"
                      onClick={() => {
                        if (a.url) URL.revokeObjectURL(a.url); // 草稿态本地预览对象一并回收
                        setAttachments((x) => x.filter((_, i2) => i2 !== ai));
                      }}>
                      <Icon name="close" size={11} />
                    </button>
                  </span>
                ))}
              </div>
            )}
            {busy && hasFeedbackImage && <p role="status" className="mb-2 px-1 text-[12px] text-ink3">截图反馈已加入草稿，本轮结束后可发送。</p>}
            {/* 排队块（pi-web 同构）：queue_update 驱动的余量展示 + 移回输入框。
                引导/后续消息在交付前只是排队（不落盘），交付后以 user 事件进消息流 */}
            {(queued.steering.length > 0 || queued.followUp.length > 0) && (
              <div className="mb-1.5 rounded-2xl border border-line bg-raise/60 px-3 pb-1.5 pt-1">
                <div className="flex items-center justify-between gap-2 py-0.5">
                  <span className="font-mono text-[10px] uppercase leading-4 tracking-[0.4px] text-ink4">
                    已排队 · {queued.steering.length + queued.followUp.length}
                  </span>
                  <button onClick={() => void recallQueue()} title="移除所有排队消息并将其放回输入框编辑"
                    className="shrink-0 whitespace-nowrap rounded-full border border-line bg-card px-2.5 py-0.5 text-[11.5px] font-medium leading-4 text-ink2 transition hover:bg-raise">
                    移回输入框
                  </button>
                </div>
                {queued.steering.map((t, i) => (
                  <div key={`steer-${i}`} title={t} className="flex min-w-0 items-center gap-2 px-0 py-[3px] text-[12px] text-ink3">
                    <span className="shrink-0 rounded-full border border-[rgba(234,179,8,0.45)] px-[7px] py-px font-mono text-[10px] text-[rgba(180,130,0,1)]">引导</span>
                    <span className="min-w-0 truncate whitespace-nowrap text-ink4">{t}</span>
                  </div>
                ))}
                {queued.followUp.map((t, i) => (
                  <div key={`followup-${i}`} title={t} className="flex min-w-0 items-center gap-2 px-0 py-[3px] text-[12px] text-ink3">
                    <span className="shrink-0 rounded-full border border-line2 px-[7px] py-px font-mono text-[10px] text-ink3">后续</span>
                    <span className="min-w-0 truncate whitespace-nowrap text-ink4">{t}</span>
                  </div>
                ))}
              </div>
            )}
            {draftModelNotice && <div role="status" className="mb-2 rounded-xl border border-warn/30 bg-warns px-3 py-2 text-[12px] text-ink2">{draftModelNotice}</div>}
            {guidedDraft && input.trim() && !busy && !sending && events.length === 0 && (
              <div className="mb-2 flex flex-wrap items-center gap-2 px-1 text-[12px] text-ink3">
                <Tag tone="info">{guidedDraft.skillName ? "采用方案" : "已整理"}：{guidedDraft.label}</Tag>
                <span>可继续编辑，确认后再发送</span>
                <button type="button" className="ml-auto text-acc hover:underline" onClick={() => setGuideOpen(true)}>重新找方向</button>
              </div>
            )}
            {canvasFollow && isSampleCtx && sampleSkillVideoName(input) && <div role="status"
              className="mb-2 rounded-xl border border-acc/20 bg-accs px-3 py-2 text-[12px] leading-5 text-ink2">
              使用方案制作独立新视频，不修改当前样本。补充视频内容后，发送时会创建新会话。
            </div>}
            {/* Lovart "Touch" 实时选区上下文条：在画布模式选中 ≥1 个节点时自动附着在输入框上方 */}
            {canvasCid && activeCanvasSel.length > 0 && (() => {
              const visibleChips = activeCanvasSel.slice(0, 4);
              const overflowChips = activeCanvasSel.slice(4);
              return (
                <div
                  className={`mb-1.5 flex items-center gap-1.5 overflow-x-auto rounded-2xl border px-2.5 py-1.5 transition-all duration-200 ${
                    trayPulse
                      ? "border-acc bg-accs/75 ring-2 ring-acc/25"
                      : "border-line bg-raise/70"
                  }`}
                >
                  <span className="shrink-0 text-[11px] font-medium text-ink4">
                    已选
                  </span>
                  {visibleChips.map((item) => (
                    <span
                      key={item.id}
                      className="inline-flex h-6 max-w-[148px] shrink-0 items-center gap-1 rounded-full border border-acc/20 bg-card pl-1.5 pr-1 text-[11.5px] font-medium text-ink shadow-xs"
                    >
                      <button
                        type="button"
                        onClick={() => bus.focusCanvasNode(item.id)}
                        title={`定位画布节点：${item.title} (${item.id})`}
                        className="flex min-w-0 items-center gap-1 text-left transition hover:text-accd"
                      >
                        {item.thumb ? (
                          <img
                            src={posterUrl(item.thumb, 64)}
                            alt=""
                            className="h-4 w-4 shrink-0 rounded-full object-cover"
                          />
                        ) : (
                          <Icon name={canvasNodeTypeIcon(item.type)} size={11} className="shrink-0 text-acc" />
                        )}
                        <span className="truncate">{item.title}</span>
                      </button>
                      <button
                        type="button"
                        aria-label={`本次发送排除 ${item.title}`}
                        title="本次发送不携带此节点"
                        onClick={() => setDismissedSelIds((prev) => (prev.includes(item.id) ? prev : [...prev, item.id]))}
                        className="flex h-4 w-4 shrink-0 items-center justify-center rounded-full text-ink4 transition hover:bg-press hover:text-bad"
                      >
                        <Icon name="close" size={9.5} />
                      </button>
                    </span>
                  ))}
                  {overflowChips.length > 0 && (
                    <span
                      title={overflowChips.map((c) => c.title).join("、")}
                      className="inline-flex h-6 shrink-0 items-center rounded-full bg-accs px-2 font-mono text-[11px] font-medium text-accd"
                    >
                      +{overflowChips.length}
                    </span>
                  )}
                  <button
                    type="button"
                    onClick={() => setDismissedSelIds(busState.canvasSelection.items.map((x) => x.id))}
                    className="ml-auto shrink-0 rounded-full px-1.5 py-0.5 text-[11px] text-ink4 transition hover:bg-press hover:text-ink2"
                  >
                    清空
                  </button>
                </div>
              );
            })()}
            {/* 输入框正上方动态浮出计划条（Codex / Manus 范式）：执行中有 plan 时浮出，点击向上弹出完整毛玻璃清单，轮次结束平滑收隐 */}
            <FloatingPlanDock
              plan={dockPlan}
              visible={showFloatingPlanDock}
              isActive={busy && !dockTextStreaming}
              textStreaming={dockTextStreaming}
              liveAction={dockLiveAction}
              sessionKey={activeSid || "__draft__"}
              resetKey={dockResetKey}
            />
            {compacting && (
              <div role="status" className="mb-2 flex items-center gap-2 px-2 text-[12px] text-ink3">
                <Spinner size={13} /> 正在压缩上下文，原始对话会保留。
              </div>
            )}
            {/* 悬浮胶囊输入盒（Apple Intelligence / iMessage 风格）：运行中激活呼吸流光环，聚焦展开柔光蓝环 */}
            <div ref={composerRef} className={`rounded-[24px] border bg-bg/80 p-2 shadow-[0_4px_20px_rgba(0,0,0,0.045)] transition-[box-shadow,border-color,background-color] duration-200 focus-within:border-acc/55 focus-within:bg-card focus-within:shadow-[0_6px_24px_rgba(0,122,255,0.10),0_0_0_3px_rgba(0,122,255,0.10)] ${(busy || sending) ? "ai-composer-glow" : "border-line"}`}>
              <textarea
                ref={taRef}
                value={input}
                readOnly={sending} /* 发出后到被接受前只读（字还在，但改不了）；接受后即解锁 */
                onChange={(e) => { autoTextRef.current = false; stratFollowRef.current = false; setInput(e.target.value); }}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault();
                    /* pi-web 快捷键：运行中 Enter=引导（Steer），Alt+Enter=后续消息（Follow-up）；
                       空闲 Enter=发送 */
                    if (busy) void submitQueued(e.altKey ? "followUp" : "steer");
                    else send();
                  }
                }}
                onPaste={onPasteTa}
                rows={1}
                /* 手机输入法回车键的文字由浏览器按控件类型默认给：textarea 是「换行」，
                   但本框 Enter 就是发送（Shift+Enter 才换行，软键盘没有 Shift）。
                   enterkeyhint=send 让输入法显示「发送」，与真实行为一致；桌面无影响 */
                enterKeyHint="send"
                placeholder={busy
                  ? (canvasCid
                      ? "引导 Agent 调整节点或方向（Enter），或排队下一步（Alt+Enter）…"
                      : "引导进行中的任务 / 排队后续消息…")
                  : canvasCid
                    ? (activeCanvasSel.length > 0
                        ? `对选中的 ${activeCanvasSel.length} 个节点说出修改或编排要求…`
                        : "告诉 Agent 你想在画布上做什么…")
                    : canvasFollow ? "说一句要怎么改…" : "描述你要的视频…"}
                className={`min-h-[34px] max-h-40 w-full resize-none overflow-y-auto bg-transparent px-2.5 py-1.5 text-[16px] leading-[22px] text-ink outline-none placeholder:text-ink4 md:text-[14px] ${sending ? "cursor-not-allowed opacity-70" : ""}`}
              />
              <div className="flex flex-wrap items-center gap-1 px-1 pb-0.5">
                <input ref={fileRef} type="file" multiple hidden
                  accept="video/*,image/*,.md,.txt,.pdf,.doc,.docx,.json"
                  onChange={(e) => { onFiles(e.target.files); e.target.value = ""; }} />
                {/* 左下角「+」四合一：引用 / 上传 / 技能 / 模型（向上弹开）；
                    禁用技能数作角标留在按钮上，保持一眼可见 */}
                <span className="relative shrink-0">
                  <button
                    onClick={() => setPlusOpen((o) => !o)}
                    aria-expanded={plusOpen}
                    title="引用 / 附件 / 技能 / 模型"
                    className={`flex h-8 w-8 items-center justify-center rounded-full transition active:scale-[0.94] ${plusOpen ? "bg-press text-ink" : "bg-raise text-ink2 hover:bg-press hover:text-ink"}`}
                  >
                    <span className={`transition-transform duration-150 ${plusOpen ? "rotate-45" : ""}`}>
                      <Icon name="plus" size={16} />
                    </span>
                    {disabledSkills.length > 0 && (
                      <span className="absolute -right-1 -top-1 flex h-3.5 min-w-3.5 items-center justify-center rounded-full bg-acc px-1 text-[9px] font-semibold leading-none text-white">
                        {disabledSkills.length}
                      </span>
                    )}
                    {devMode && activeSession?.group === "front" && (
                      <span className="absolute -left-2 -top-1.5 rounded-full bg-warn px-1.5 text-[8px] font-semibold leading-3 tracking-wide text-white" title="开发模式：允许宿主执行；API 会话与子 Agent 始终使用沙箱">
                        dev
                      </span>
                    )}
                  </button>
                  {plusOpen && (
                    <>
                      <div className="fixed inset-0 z-40" onClick={() => setPlusOpen(false)} />
                      <div className="pop-in glass-pop absolute bottom-full left-0 z-50 mb-2 w-[294px] max-w-[calc(100vw-32px)] rounded-2xl border border-line p-1.5 shadow-pop">

                        <button
                          onClick={() => { setPlusOpen(false); setPickerOpen(true); }}
                          className={`flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-left transition hover:bg-raise ${showAtInRow ? "hidden" : ""}`}>
                          <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-[9px] bg-accs text-acc"><Icon name="at" size={14} /></span>
                          <span className="min-w-0 flex-1">
                            <span className="block text-[13px] font-medium leading-5 text-ink">引用库内资产</span>
                            <span className="block truncate text-[11px] leading-4 text-ink4">样本 / 特效 / BGM / 人设 / 工单</span>
                          </span>
                        </button>
                        <button
                          onClick={() => { setPlusOpen(false); fileRef.current?.click(); }}
                          className="flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-left transition hover:bg-raise">
                          <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-[9px] bg-accs text-acc"><Icon name="clip" size={14} /></span>
                          <span className="min-w-0 flex-1">
                            <span className="block text-[13px] font-medium leading-5 text-ink">上传附件</span>
                            <span className="block truncate text-[11px] leading-4 text-ink4">视频 / 图片 / 文档（也可粘贴 / 拖入）</span>
                          </span>
                        </button>
                        {/* 生产策略入口：短剧 / 样本复刻…（待上线的置灰不可选） */}
                        {strategies.length > 0 && (
                          <button
                            onClick={() => { setPlusOpen(false); setStratPickOpen(true); }}
                            className="flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-left transition hover:bg-raise">
                            <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-[9px] bg-accs text-acc"><Icon name="layers" size={14} /></span>
                            <span className="min-w-0 flex-1">
                              <span className="block text-[13px] font-medium leading-5 text-ink">生产策略</span>
                              <span className="block truncate text-[11px] leading-4 text-ink4">短剧 / 样本复刻… 选一个组装需求模板</span>
                            </span>
                            {selStrategy && <Tag tone="info">{selStrategy.label}</Tag>}
                          </button>
                        )}
                        {skillList.length > 0 && (
                          <button
                            onClick={() => { setPlusOpen(false); setSkillsOpen(true); }}
                            className="flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-left transition hover:bg-raise">
                            <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-[9px] bg-accs text-acc"><Icon name="sparkle" size={14} /></span>
                            <span className="min-w-0 flex-1">
                              <span className="block text-[13px] font-medium leading-5 text-ink">技能开关</span>
                              <span className="block truncate text-[11px] leading-4 text-ink4">启用 / 禁用 skill（存在本浏览器）</span>
                            </span>
                            <span className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-medium leading-none ${disabledSkills.length ? "bg-accs text-acc" : "bg-press text-ink4"}`}>
                              {disabledSkills.length ? `关 ${disabledSkills.length}` : "全部启用"}
                            </span>
                          </button>
                        )}


                        {/* 账号级开发开关仅对前台会话生效。 */}
                        <button
                          onClick={() => void toggleDevMode(!devMode)}
                          disabled={modeSaving || (!devMode && !developmentAllowed)}
                          title={developmentAllowed
                            ? "账号级开关：授权账号的工作台会话可免沙箱；API 会话与子 Agent 始终受限"
                            : "开发模式需管理员授权；普通模式仍可查询历史素材"}
                          className={`flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-left transition hover:bg-raise disabled:cursor-not-allowed disabled:opacity-45 ${devMode ? "bg-warns" : ""}`}>
                          <span className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-[9px] ${devMode ? "bg-warn/20 text-warnd" : "bg-press text-ink3"}`}><Icon name="block" size={14} /></span>
                          <span className="min-w-0 flex-1">
                            <span className="block text-[13px] font-medium leading-5 text-ink">{modeSaving ? "正在保存开发模式" : devMode ? "开发模式（仅前台）" : "普通模式"}</span>
                            <span className="block truncate text-[11px] leading-4 text-ink4">{devMode ? "仅前台会话免沙箱，其他分组始终受限" : "保护系统与代码，支持生产和数据分析"}</span>
                          </span>
                          <span className={`relative h-[18px] w-8 shrink-0 rounded-full transition ${devMode ? "bg-warn" : "bg-press"}`}>
                            <span className={`absolute top-[2px] h-3.5 w-3.5 rounded-full bg-white shadow transition-all ${devMode ? "left-[16px]" : "left-[2px]"}`} />
                          </span>
                        </button>
                        {/* 模型切换：选中后弹层保持展开（可连续切换对比），点外面才关 */}

                        {llmModels.length > 0 && (
                          <div className={`mt-1 border-t border-line pt-1.5 ${showModelInRow ? "hidden" : ""}`}>
                            <div className="flex items-center gap-1.5 px-2 pb-1 text-[12px] font-medium text-ink3">
                              <Icon name="box" size={13} className="text-ink4" /> 模型
                              <span className="ml-auto text-[10px] font-normal text-ink4">选择已记住，下条继续用</span>
                            </div>
                            <ModelListPanel models={llmModels} eff={effModel} onPick={chooseModel} userName={userName} />
                          </div>
                        )}
                      </div>
                    </>
                  )}
                </span>

                {showAtInRow && (
                  <button
                    onClick={() => setPickerOpen(true)}
                    title="引用库内资产（人设 / 样本 / 技能 / 特效 / BGM / 工单）"
                    className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-ink3 transition hover:bg-press hover:text-ink active:scale-[0.94]"
                  >
                    <Icon name="at" size={15} />
                  </button>
                )}
                {llmModels.length > 0 && showModelInRow && (
                  <span className="relative block">
                    <button
                      onClick={() => setModelOpen((o) => !o)}
                      aria-expanded={modelOpen}
                      title="切换 LLM 模型（选择已记住，下条继续用）"
                      className={`flex h-8 max-w-[156px] shrink-0 items-center gap-1.5 rounded-full px-2.5 transition active:scale-[0.96] ${modelOpen ? "bg-press text-ink" : "text-ink3 hover:bg-press hover:text-ink"}`}
                    >
                      <Icon name="box" size={13.5} className="shrink-0" />
                      <span className="truncate text-[12px] font-medium">{llmModels.find((m) => m.key === effModel)?.label || effModel || "模型"}</span>
                      <Icon name="chevron" size={11} className="shrink-0 text-ink4" />
                    </button>
                    {modelOpen && (
                      <>
                        <div className="fixed inset-0 z-40" onClick={() => setModelOpen(false)} />
                        <div className="pop-in glass-pop absolute bottom-full left-0 z-50 mb-2 w-[236px] max-w-[calc(100vw-32px)] rounded-2xl border border-line p-1.5 shadow-pop">
                          <div className="flex items-center gap-1.5 px-2 pb-1 pt-0.5 text-[12px] font-medium text-ink3">
                            <Icon name="box" size={13} className="text-ink4" /> 模型
                            <span className="ml-auto text-[10px] font-normal text-ink4">选择已记住，下条继续用</span>
                          </div>
                          <ModelListPanel models={llmModels} eff={effModel} onPick={chooseModel} userName={userName} />
                        </div>
                      </>
                    )}
                  </span>
                )}
                <span className="flex-1" />
                {busy ? (
                  <>
                    {/* 运行中队列双键：引导（橙色插队） / 后续（紫色排队），统一圆角胶囊与 Token 色值 */}
                    <Button variant="secondary" size="sm" icon="stop" onClick={stopChat}
                      disabled={!canvasSessionReady}
                      className="h-8 shrink-0 whitespace-nowrap rounded-full px-3"
                      title="立即取消模型请求，终止正在执行的命令和生成／渲染任务">
                      {stoppingSid === activeSid ? "正在停止…" : "停止"}
                    </Button>
                    <button onClick={() => void submitQueued("steer")} disabled={!canvasSessionReady || !input.trim() || hasFeedbackImage}
                      title={hasFeedbackImage ? "本轮结束后可发送截图" : input.trim() ? "中断当前运行并立即注入此消息（Enter）" : "先输入要引导的内容；中断当前运行并立即注入此消息（Enter）"}
                      className="inline-flex h-8 shrink-0 select-none items-center gap-1 whitespace-nowrap rounded-full border border-warn/35 bg-warns px-3 text-[12.5px] font-semibold tracking-[-0.01em] text-warnd transition duration-150 hover:bg-warn/20 active:scale-[0.97] disabled:pointer-events-none disabled:border-line disabled:bg-transparent disabled:text-ink4 disabled:opacity-55">
                      <Icon name="steer" size={13} />
                      引导
                    </button>
                    <button onClick={() => void submitQueued("followUp")} disabled={!canvasSessionReady || !input.trim() || hasFeedbackImage}
                      title={hasFeedbackImage ? "本轮结束后可发送截图" : input.trim() ? "在 Agent 完成后排队此消息（Alt+Enter）" : "先输入要排队的内容；在 Agent 完成后排队此消息（Alt+Enter）"}
                      className="inline-flex h-8 shrink-0 select-none items-center gap-1 whitespace-nowrap rounded-full border border-violet/35 bg-violets px-3 text-[12.5px] font-semibold tracking-[-0.01em] text-violetd transition duration-150 hover:bg-violet/18 active:scale-[0.97] disabled:pointer-events-none disabled:border-line disabled:bg-transparent disabled:text-ink4 disabled:opacity-55">
                      <Icon name="queue" size={13} />
                      后续
                    </button>
                  </>
                ) : (
                  <Button
                    variant="cta"
                    size="sm"
                    icon="arrow-up"
                    className="h-8 shrink-0 whitespace-nowrap rounded-full px-3.5 text-[13px]"
                    onClick={() => send()}
                    disabled={!canSend}
                    title={!canSend ? (!canvasSessionReady ? (canvasSessErr || "正在同步本画布对话…") : sending ? "发送中…" : "先输入内容或添加附件") : undefined}
                  >
                    发送
                  </Button>
                )}
              </div>
            </div>
            </div>
          </div>
        </div>
      </div>


      {pickerOpen && (
        <RefPicker
          input={input}
          includeSkills
          canvasNodeIndex={canvasCid ? busState.canvasNodeIndex : undefined}
          onPickText={insertRefText}
          onClose={() => { setPickerOpen(false); taRef.current?.focus(); }}
        />
      )}

      {/* 生产策略选择：选一个 → chat 背景空态位开表单面板，填好字段后同步输入框（技能多可搜索） */}
      {stratPickOpen && (
        <Modal title="选一个生产策略" subtitle="技能多可用搜索框过滤；选完在面板里填字段，点「同步到输入框」后发送"
          onClose={() => setStratPickOpen(false)}
          footer={<Button variant="secondary" onClick={() => setStratPickOpen(false)}>完成</Button>}>
          <div className="pt-1">
            <StrategyGrid strategies={strategies} activeName={selStrategy?.skill.name} onPick={selectStrategy} />
          </div>
        </Modal>
      )}



      {skillsOpen && (
        <Modal title="技能开关" subtitle="存在本浏览器（默认全部启用），对所有对话生效；禁用的 skill 不注入 Agent 系统提示词"
          onClose={() => setSkillsOpen(false)}
          footer={<Button variant="secondary" onClick={() => setSkillsOpen(false)}>完成</Button>}>
          <div className="flex items-center justify-between gap-2 pb-2 pt-1">
            <span className="text-[12px] leading-4 text-ink4">生产技能 = 做什么样视频 · 能力技能 = 怎么用工具；新增技能在「技能」页上传 zip</span>
          </div>
          {([
            ["生产技能（定义做什么样视频）", skillList.filter((s) => s.kind === "production")],
            ["能力技能（教 Agent 用工具）", skillList.filter((s) => (s.kind || "tool") !== "production")],
          ] as [string, typeof skillList][]).map(([title, list]) => list.length > 0 && (
            <div key={title} className="mb-2">
              <div className="mb-1.5 text-[11px] font-medium tracking-wide text-ink4">{title}</div>
              <div className="flex flex-col gap-1.5">
                {list.map((s) => {
                  const off = disabledSkills.includes(s.name);
                  return (
                    <div key={s.name} role="button" tabIndex={0} aria-pressed={!off}
                      onClick={() => toggleSkill(s.name)}
                      onKeyDown={(e) => { if (e.key === "Enter") toggleSkill(s.name); }}
                      className={`flex cursor-pointer items-start gap-3 rounded-xl border p-3 text-left transition ${off ? "border-line bg-raise opacity-55" : "border-acc/50 bg-card hover:border-acc"}`}>
                      <span className={`mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded border ${off ? "border-line2" : "border-acc bg-acc text-white"}`}>
                        {!off && <Icon name="check" size={11} />}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="flex items-center gap-1.5 text-[13px] font-medium leading-5 text-ink">
                          {s.name}
                          {s.core && <span className="rounded bg-raise px-1 py-0.5 text-[10px] font-normal leading-none text-ink4">主 SOP·常驻</span>}
                          {s.source === "user" && <span className="rounded bg-accs px-1 py-0.5 text-[10px] font-normal leading-none text-accd">{s.owner ? "我的" : "团队"}</span>}
                        </span>
                        {s.description && <span title={s.description} className="mt-0.5 line-clamp-2 text-[12px] leading-snug text-ink4">{s.description}</span>}
                      </span>
                      {s.source === "user" && s.owner && (
                        <button title={`删除技能 ${s.name}`} aria-label={`删除技能 ${s.name}`}
                          onClick={(e) => { e.stopPropagation(); void onSkillDelete(s.name); }}
                          className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-ink4 transition hover:bg-bads hover:text-bad">
                          <Icon name="trash" size={13} />
                        </button>
                      )}
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
        </Modal>
      )}

      {/* 回退编辑警告框：下方对话过程会丢失，但实际改动不回退，可能状态混乱 */}
      {editMsg && (
        <Modal title="编辑这条历史消息？" subtitle="回退到此处重新输入" onClose={() => { if (!truncating) setEditMsg(null); }}
          footer={<>
            <Button variant="secondary" onClick={() => setEditMsg(null)} disabled={truncating}>取消</Button>
            <Button variant="danger" onClick={confirmEditMsg} disabled={truncating}>
              {truncating ? "回退中…" : "确定回退编辑"}
            </Button>
          </>}>
          <div className="space-y-3 text-[13px] leading-6 text-ink3">
            <div className="flex items-start gap-2.5 rounded-lg border border-warn/30 bg-warns px-3.5 py-2.5 text-ink2">
              <Icon name="alert" size={15} className="mt-0.5 shrink-0 text-warnd" />
              <div>回退编辑后，这条消息<b>下面的对话过程会丢失</b>（不再显示，也不再带入后续对话的上下文）。</div>
            </div>
            <ul className="ml-1 list-disc space-y-1 pl-4">
              <li>会话将回退到这条消息之前，你在输入框修改后重新发送，Agent 会从这里重新开始；</li>
              <li><b>但已经实际造成的改动不会被回退</b>——过程中生成的文件、工单、资产等都保持原样；</li>
              <li>因此在这里编辑，很有可能导致 Agent 的对话状态与实际状态不一致（状态混乱）。</li>
            </ul>
            <div className="text-ink2">确定要回退并编辑这条消息吗？</div>
          </div>
        </Modal>
      )}

      {/* 媒体浮卡：能反查到工单镜头/图片的附提示词+参考图，否则纯媒体放大 */}
      {lightbox && <MediaLightbox lb={lightbox} onClose={() => setLightbox(null)} />}

      {/* 独立 chat 页移动端会话抽屉（左竖排列表的移动形态，对齐旧 C-03） */}
      {listPane && drawerOpen && (
        <div className="fixed inset-0 z-40 bg-black/28 backdrop-blur-[4px] md:hidden" onClick={() => setDrawerOpen(false)}>
          <div className="drawer-in flex h-full w-[min(296px,84vw)] flex-col rounded-r-[22px] border-r border-line bg-sidebar pb-[env(safe-area-inset-bottom)] pt-[env(safe-area-inset-top)] shadow-pop" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between border-b border-line px-3.5 py-3">
              <span className="text-[15px] font-semibold tracking-[-0.015em] text-ink">会话</span>
              <IconButton icon="close" label="关闭" onClick={() => setDrawerOpen(false)} />
            </div>
            <div className="px-3 pb-2 pt-3">
              <>
                  {/* 会话拖到这上面松手 = 直接开新对话并引用该会话（见 draftDropProps） */}
                  <Button variant="primary" icon="plus"
                    className={`w-full ${draftDropOver ? "ring-2 ring-acc ring-offset-1" : ""}`}
                    {...draftDropProps} onClick={() => { setDrawerOpen(false); startDraft(); }}>
                    新对话
                  </Button>
                  <div className={restrictedMember ? "hidden" : "mt-2.5 grid grid-cols-2 gap-1.5"}>
                    <select value={sessGroup} onChange={(e) => onSessGroupChange(e.target.value)}
                      className="h-9 w-full cursor-pointer truncate rounded-[10px] border border-transparent bg-raise pl-2.5 text-[16px] font-medium text-ink2 outline-none transition hover:bg-press">
                      <option value="front">工作台</option>
                      <option value="api">API</option>
                      <option value="running">运行中（全部）</option>
                      <option value="all">全部分组</option>
                    </select>
                    {/* 与桌面列表使用同一筛选结果。 */}
                    <select value={sessUser} onChange={(e) => onSessUserChange(e.target.value)}
                      className="h-9 w-full cursor-pointer truncate rounded-[10px] border border-transparent bg-raise pl-2.5 text-[16px] font-medium text-ink2 outline-none transition hover:bg-press">
                      {memberSelectOptions}
                    </select>
                  </div>
                  {sessionSearchBoxNode({ className: "mt-2" })}
              </>
            </div>
            <div className="min-h-0 flex-1 space-y-0.5 overflow-auto px-2 pb-3" onScroll={onSessionsScroll}>
              {sessErr && <ErrorBox text={sessErr} onRetry={reloadSessions} className="mb-2" />}
              {sessions.map((s) => (
                <SessionRow key={s.id} s={s} active={s.id === activeSid} flat href={sessHref(s.id)}
                  searchQuery={sessSearch}
                  renaming={renaming} confirmDel={confirmDelSid}
                  onSelect={() => { setDrawerOpen(false); switchToSession(s.id); }}
                  onStartRename={() => startRename(s)} onStartDelete={() => startDelete(s.id)}
                  onTogglePin={() => togglePin(s)}
                  onRenameChange={(v) => setRenaming({ sid: s.id, val: v })}
                  onRenameCommit={commitRename} onRenameCancel={() => setRenaming(null)}
                  onDelConfirm={() => doDelete(s.id)} onDelCancel={() => setConfirmDelSid(null)} />
              ))}
              {sessionPagination}
              {!sessErr && sessions.length === 0 && renderSessionEmptyState("px-3 py-6")}
            </div>
          </div>
        </div>
      )}

      {/* 网页 / 链接 / 文件预览工作台（Portal 挂 body，兼容桌面宽屏抽屉、全屏与移动端助手浮层） */}
      {previewTarget && typeof document !== "undefined" && createPortal(
        previewLayout === "fullscreen" ? (
          <div
            role="dialog"
            aria-modal="true"
            aria-label="交付物全屏预览"
            className={`fixed inset-0 z-[75] flex items-center justify-center bg-black/42 p-2 pb-[max(8px,env(safe-area-inset-bottom))] pt-[max(8px,env(safe-area-inset-top))] backdrop-blur-md md:p-5 ${previewClosing ? "backdrop-out" : "backdrop-in"}`}
            onClick={closePreview}
          >
            <div
              onClick={(e) => e.stopPropagation()}
              className={`flex h-full max-h-[94dvh] w-full max-w-[1440px] flex-col overflow-hidden rounded-[20px] border border-line bg-card shadow-pop ${previewClosing ? "modal-out" : "modal-in"}`}
            >
              <FilePreviewPanel
                path={previewTarget.kind === "file" ? previewTarget.path : undefined}
                url={previewTarget.kind === "url" ? previewTarget.url : undefined}
                initialTitle={previewTarget.kind === "url" ? previewTarget.title : undefined}
                jobBases={jobBases}
                layout={previewLayout}
                onLayoutChange={setPreviewLayout}
                onOpenJob={(j) => { setPreviewTarget(null); openJob(j); }}
                onClose={closePreview}
                onOpenFile={openFile}
                onOpenUrl={openUrl}
              />
            </div>
          </div>
        ) : (
          <div role="dialog" aria-modal="true" aria-label="交付物预览"
            className={`${previewClosing ? "file-prev-out" : "file-prev-in"} fixed inset-y-0 right-0 z-[70] flex w-full max-w-[96vw] flex-col border-l border-line bg-card pb-[env(safe-area-inset-bottom)] pt-[env(safe-area-inset-top)] shadow-pop transition-[width] duration-200 ease-out ${
              previewLayout === "wide" ? "md:w-[min(860px,64vw)] lg:w-[min(980px,66vw)]" : "md:w-[500px]"
            }`}
          >
            <FilePreviewPanel
              path={previewTarget.kind === "file" ? previewTarget.path : undefined}
              url={previewTarget.kind === "url" ? previewTarget.url : undefined}
              initialTitle={previewTarget.kind === "url" ? previewTarget.title : undefined}
              jobBases={jobBases}
              layout={previewLayout}
              onLayoutChange={setPreviewLayout}
              onOpenJob={(j) => { setPreviewTarget(null); openJob(j); }}
              onClose={closePreview}
              onOpenFile={openFile}
              onOpenUrl={openUrl}
            />
          </div>
        ),
        document.body,
      )}
    </div>
  );
}

/* ── 资产/样本引用选择器 ─────────────────────────────────── */
const SLOT_STAT: Record<string, string> = { queued: "排队", drafting: "写稿", running: "生产中", done: "完成", failed: "失败", cancelled: "已终止" };

function highlightMatch(text: string, query?: string): React.ReactNode {
  if (!text || !query) return text;
  const tokens = [...new Set(query.trim().toLowerCase().split(/\s+/).filter(Boolean))].slice(0, 8);
  if (tokens.length === 0) return text;
  const escaped = tokens
    .sort((a, b) => b.length - a.length)
    .map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const re = new RegExp(`(${escaped.join("|")})`, "gi");
  const parts = text.split(re);
  if (parts.length <= 1) return text;
  const tokSet = new Set(tokens);
  return parts.map((part, i) =>
    tokSet.has(part.toLowerCase()) ? (
      <mark key={i} className="rounded-[3px] bg-acc/15 px-0.5 font-medium text-ink">
        {part}
      </mark>
    ) : (
      <Fragment key={i}>{part}</Fragment>
    ),
  );
}

function SessionSearchBox({
  value,
  onChange,
  onClear,
  onCompositionStart,
  onCompositionEnd,
  searching,
  total,
  activeQuery,
  compact = false,
  autoFocus = false,
}: {
  value: string;
  onChange: (v: string) => void;
  onClear: () => void;
  onCompositionStart: () => void;
  onCompositionEnd: (v: string) => void;
  searching: boolean;
  total: number | null;
  activeQuery: string;
  compact?: boolean;
  autoFocus?: boolean;
}) {
  return (
    <div>
      <div className="relative">
        <Icon name="search" size={13} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-ink4" />
        <input
          type="text"
          value={value}
          autoFocus={autoFocus}
          onChange={(e) => onChange(e.target.value)}
          onCompositionStart={onCompositionStart}
          onCompositionEnd={(e) => onCompositionEnd(e.currentTarget.value)}
          onKeyDown={(e) => {
            if (e.key === "Escape" && value) {
              e.stopPropagation();
              onClear();
            }
          }}
          placeholder="搜索标题或对话文案"
          aria-label="搜索会话标题或对话文案"
          className={`w-full rounded-[9px] border border-transparent bg-raise pl-7 pr-7 text-ink outline-none transition duration-150 placeholder:text-ink4 hover:bg-press focus:border-acc/50 focus:bg-card focus:shadow-[0_0_0_3px_rgba(0,122,255,0.12)] ${
            compact
              ? "h-8 text-[13px] max-md:h-9 max-md:text-[16px]"
              : "h-8 text-[12px] max-md:h-9 max-md:text-[16px]"
          }`}
        />
        {searching && value ? (
          <span className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2">
            <Spinner size={12} />
          </span>
        ) : value ? (
          <button
            type="button"
            aria-label="清除会话搜索"
            onClick={onClear}
            className="absolute right-1.5 top-1/2 flex h-5 w-5 -translate-y-1/2 items-center justify-center rounded-full text-ink4 transition hover:bg-press hover:text-ink2"
          >
            <Icon name="close" size={11} />
          </button>
        ) : null}
      </div>
      {activeQuery && total != null && (
        <div className="mt-1 flex items-center justify-between px-0.5 text-[11px] leading-4 text-ink4">
          <span className="truncate">
            找到 <span className="font-medium text-ink2">{total}</span> 条匹配会话
          </span>
          {value && (
            <button type="button" onClick={onClear} className="shrink-0 text-acc transition hover:underline">
              清空
            </button>
          )}
        </div>
      )}
    </div>
  );
}

function SessionSearchEmpty({
  query,
  sessGroup,
  sessUser,
  onGroupAll,
  onUserAll,
  onClear,
  className = "px-2 py-6",
}: {
  query: string;
  sessGroup: string;
  sessUser: string;
  onGroupAll: () => void;
  onUserAll: () => void;
  onClear: () => void;
  className?: string;
}) {
  return (
    <div className={`${className} text-center text-[12px] leading-5 text-ink4`}>
      <div className="break-words">未找到包含「{query}」的会话。</div>
      <div className="mt-1 flex flex-wrap items-center justify-center gap-2">
        {sessGroup !== "all" && (
          <button type="button" className="text-acc transition hover:underline" onClick={onGroupAll}>
            搜全部分组
          </button>
        )}
        {sessUser && (
          <button type="button" className="text-acc transition hover:underline" onClick={onUserAll}>
            搜全部成员
          </button>
        )}
        <button type="button" className="text-acc transition hover:underline" onClick={onClear}>
          清除搜索
        </button>
      </div>
    </div>
  );
}

/* ── 会话引用（拖拽）：左侧会话行拖到右侧对话区 = 正文插入 `@会话:<sid>`（只带 sid，
   不把标题抄进正文；标题只在拖动提示层里给人看）。后端把它展开成「读该会话记录」的提示。
   私有 MIME 只认会话拖拽，文件拖拽仍走附件那条管线，两者互不干扰。 ── */
const SESSION_DND_MIME = "application/x-studio-session";
/** 正在拖的会话：dragover 阶段拿不到 dataTransfer 里的数据，靠它给落点提示提供标题 */
let draggingSession: { sid: string; title: string } | null = null;

/** 会话引用的正文写法：`@会话:<sid>` */
function sessionRefText(sid: string) {
  return `@会话:${sid}`;
}

/* ── 会话行（交互对齐 pi-web）：hover 出改名/删除按钮；
   改名 = 行内输入（Enter/失焦提交，Esc 取消）；删除 = 行内确认（红底 + 确认/取消）── */
function SessionRow({ s, active, pillOwned, flat, href, searchQuery, renaming, confirmDel, task,
  onSelect, onStartRename, onStartDelete, onRenameChange, onRenameCommit, onRenameCancel,
  onDelConfirm, onDelCancel, onTogglePin }: {
  s: SessionMeta; active: boolean; pillOwned?: boolean; flat?: boolean;
  searchQuery?: string;
  /** 该工单在该会话上有在跑的任务时的短语（「生成」/「渲染」）：agent 轮次已结束但后台任务未完成 */
  task?: string;
  /** 会话深链：给了就是真 <a>——Ctrl/Cmd+click、中键、Shift+click 开新标签/新窗口
      （新 tab 里独立 chat 页按 hash 落该会话）；普通左键仍走 onSelect 切会话 */
  href?: string;
  renaming: { sid: string; val: string } | null; confirmDel: string | null;
  onSelect: () => void;
  onStartRename: () => void; onStartDelete: () => void;
  onRenameChange: (v: string) => void;
  onRenameCommit: () => void; onRenameCancel: () => void;
  onDelConfirm: () => void; onDelCancel: () => void;
  /** 置顶/取消置顶（只有会话列表传；工单关联等场景不传就不出按钮） */
  onTogglePin?: () => void;
}) {
  const title = s.title || "新对话";
  // 显式判空：老数据缺 id 时 s.id=undefined，renaming?.sid 也是 undefined，
  // `undefined===undefined` 会误判为改名中 → renaming!.val 崩溃（实测）
  const editing = renaming != null && renaming.sid === s.id;
  const confirming = confirmDel === s.id;
  const rowCls = confirming
    ? "border-bad/40 bg-bads"
    : active
      ? (pillOwned
        ? "border-transparent bg-transparent pl-3.5"
        : "border-line bg-card pl-3.5 shadow-[0_2px_8px_rgba(0,0,0,0.05)]")
      : "border-transparent hover:bg-raise";
  const stop = (e: React.MouseEvent) => e.stopPropagation();
  /* 悬浮动作区：标题行右侧覆盖，给最后一个按钮让出宽度（置顶按钮可选） */
  const actPad = onTogglePin ? "group-hover:pr-[78px]" : "group-hover:pr-[50px]";


  const rowClsFull = `group relative z-[1] block w-full cursor-pointer rounded-[11px] border px-3 py-2 text-left transition duration-150 ${!editing && !confirming ? "active:scale-[0.986]" : ""} ${rowCls}`;
  /* 普通左键：拦掉锚点导航走 onSelect（切会话由 activeSid→hash effect 统一写 URL，
     避免双写）；Ctrl/Cmd/Shift/Alt+click、中键 = 浏览器原生开新标签/新窗口，不拦 */
  const rowClick = (e: React.MouseEvent) => {
    if (editing || confirming) { e.preventDefault(); return; }
    if (isNativeNav(e)) return;
    e.preventDefault();
    onSelect();
  };
  const rowKey = (e: React.KeyboardEvent) => { if (e.key === "Enter" && !editing && !confirming) onSelect(); };
  /* 拖到右侧对话区 = 引用这个会话（正文插 @会话:<sid>）；
     改名/删除确认中、老数据缺 id 的会话不拖（拖了也拿不到可引用的 sid） */
  const dragProps = editing || confirming || !s.id ? {} : {
    draggable: true,
    onDragStart: (e: React.DragEvent) => {
      const payload = { sid: s.id, title: s.title || "新对话" };
      draggingSession = payload;
      e.dataTransfer.effectAllowed = "copy";
      e.dataTransfer.setData(SESSION_DND_MIME, JSON.stringify(payload));
      e.dataTransfer.setData("text/plain", sessionRefText(payload.sid));
    },
    onDragEnd: () => { draggingSession = null; },
  };
  const shared = { role: "button" as const, tabIndex: 0, "aria-current": active ? ("true" as const) : undefined,
    "data-sess-active": active ? ("1" as const) : undefined,
    onClick: rowClick, onKeyDown: rowKey, className: rowClsFull, ...dragProps };
  const inner = (
    confirming ? (
      /* 行内删除确认（pi-web 同款：整行红底 + 标题提示 + 确认/取消） */
        <div className="flex items-center gap-1.5 py-0.5">
          <span className="min-w-0 flex-1 truncate text-[12px] font-medium text-badd">删除会话「{title}」？</span>
          <button onClick={(e) => { stop(e); onDelConfirm(); }}
            className="h-6 shrink-0 rounded-md bg-bad px-2 text-[11px] font-medium text-white transition hover:bg-badd">删除</button>
          <button onClick={(e) => { stop(e); onDelCancel(); }}
            className="h-6 shrink-0 rounded-md border border-line2 bg-card px-2 text-[11px] text-ink3 transition hover:bg-raise">取消</button>
        </div>
      ) : editing ? (
        /* 行内改名输入（Enter/失焦提交，Esc 取消；autoFocus 全选） */
        <input
          autoFocus
          value={renaming!.val}
          onChange={(e) => onRenameChange(e.target.value)}
          onFocus={(e) => e.currentTarget.select()}
          onBlur={onRenameCommit}
          onClick={stop}
          onKeyDown={(e) => {
            e.stopPropagation();
            if (e.key === "Enter") e.currentTarget.blur();
            else if (e.key === "Escape") onRenameCancel();
          }}
          className="h-8 w-full rounded-md border border-acc bg-card px-2 text-[16px] text-ink outline-none md:text-[13px]"
        />
      ) : (
        <>
          {active && !pillOwned && (
            <span aria-hidden className="absolute left-[5px] top-1/2 h-3.5 w-[3px] -translate-y-1/2 rounded-full bg-acc/85" />
          )}
          <div className="relative flex items-center gap-1.5">
            {s.pinned && (
              <span title="已置顶（排在列表最前）" className="shrink-0 text-acc"><Icon name="pin" size={11} /></span>
            )}
            <span className={`min-w-0 flex-1 truncate text-[13px] transition-all ${actPad} ${active ? "text-ink max-md:pr-[80px]" : "text-ink2 group-hover:text-ink"}`}>
              {highlightMatch(title, searchQuery)}
            </span>
            {s.live && <span title="这轮对话正在处理中" className="shrink-0"><Spinner size={11} /></span>}
            {task && !s.live && <span title={`该工单的${task}任务还在跑`} className="shrink-0 text-acc"><Spinner size={11} /></span>}
            {/* 悬浮按钮：相对标题行垂直居中覆盖，不参与布局且不遮挡下方摘要/标签 */}
            <span className={`absolute right-0 top-1/2 hidden -translate-y-1/2 items-center gap-0.5 group-hover:flex group-focus-within:flex ${active ? "max-md:flex" : ""}`}>
              {onTogglePin && (
                <button title={s.pinned ? "取消置顶" : "置顶会话"} aria-label={s.pinned ? "取消置顶" : "置顶会话"}
                  aria-pressed={!!s.pinned} onClick={(e) => { stop(e); onTogglePin(); }}
                  className={`flex h-6 w-6 items-center justify-center rounded-md border border-line2 bg-raise transition hover:bg-press ${s.pinned ? "text-acc" : "text-ink4 hover:text-acc"}`}>
                  <Icon name="pin" size={12} />
                </button>
              )}
              <button title="改名会话" aria-label="改名会话" onClick={(e) => { stop(e); onStartRename(); }}
                className="flex h-6 w-6 items-center justify-center rounded-md border border-line2 bg-raise text-ink4 transition hover:bg-press hover:text-ink">
                <Icon name="edit" size={12} />
              </button>
              <button title="删除会话" aria-label="删除会话" onClick={(e) => { stop(e); onStartDelete(); }}
                className="flex h-6 w-6 items-center justify-center rounded-md border border-line2 bg-raise text-ink4 transition hover:bg-press hover:text-bad">
                <Icon name="trash" size={12} />
              </button>
            </span>
          </div>
          {s.snippet && (
            <div className="mt-1 line-clamp-2 break-words text-[11px] leading-[15px] text-ink3" title={s.snippet}>
              {highlightMatch(s.snippet, searchQuery)}
            </div>
          )}
          {(s.slot || (s.jobs || []).length > 0) && (
            <div className="mt-1 flex flex-wrap items-center gap-1">
              {s.slot && (
                <span title={`slot ${s.slot} 生产状态：${s.slot_status || "—"}`}
                  className={`inline-flex shrink-0 items-center rounded px-1.5 py-px font-mono text-[10px] leading-[16px] ${
                    s.slot_status === "done" ? "bg-oks text-okd"
                      : s.slot_status === "failed" ? "bg-bads text-badd"
                        : s.slot_status === "cancelled" ? "bg-raise text-ink4"
                          : "bg-accs text-accd"}`}>
                  {s.slot} · {SLOT_STAT[s.slot_status || ""] || s.slot_status}
                </span>
              )}
              {(s.jobs || []).slice(0, 2).map((j) => (
                <span key={j} title={`关联工单 ${j}（点击进工单页）`}
                  className="inline-flex max-w-[130px] items-center gap-1 truncate rounded bg-raise px-1.5 py-px font-mono text-[10px] leading-[16px] text-ink3">
                  <Icon name="film" size={9} className="shrink-0 text-accd" />{j}
                </span>
              ))}
              {(s.jobs || []).length > 2 && (
                <span className="text-[10px] leading-[16px] text-ink4">+{(s.jobs || []).length - 2}</span>
              )}
            </div>
          )}
          {/* 时间 + 发起人（会话行时间旁显发起人；老会话无记录不显） */}
          <div className="mt-0.5 flex min-w-0 items-center gap-1 text-[11px] leading-4 text-ink4">
            <span className="shrink-0">{fmtTime(Date.parse(s.updated) / 1000)}</span>
            {/* 发起人（2610xx）：自己的名字 acc 色加粗，一眼分清哪些是别人的会话 */}
            {s.user && <span className={`truncate ${s.user === studioUser() ? "font-medium text-acc" : ""}`} title={`发起人：${s.user}`}>· {s.user}</span>}
          </div>
        </>
    )
  );
  return href ? <a href={href} {...shared}>{inner}</a> : <div {...shared}>{inner}</div>;
}


function ModelListPanel({ models, eff, onPick, userName }: {
  models: { key: string; label: string; model: string; owner?: boolean }[];
  eff: string; onPick: (key: string) => void; userName?: string;
}) {
  return (
    <div className="flex flex-col gap-0.5 px-1 pb-1">
      {models.map((m) => (
        <button key={m.key} onClick={() => onPick(m.key)}
          className={`flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left transition ${eff === m.key ? "bg-accs" : "hover:bg-raise"}`}>
          <span className={`flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-full border ${eff === m.key ? "border-acc bg-acc text-white" : "border-line2 bg-transparent"}`}>
            {eff === m.key && <Icon name="check" size={9} />}
          </span>
          <span className="min-w-0 flex-1">
            <span className={`block truncate text-[12px] leading-5 ${eff === m.key ? "font-medium text-accd" : "text-ink2"}`}>{m.label}</span>
            <span className="block truncate text-[10px] leading-4 text-ink4">{m.model}</span>
          </span>
          {m.owner && (
            <span className="shrink-0 rounded bg-accs px-1 py-0.5 text-[9px] font-medium leading-none text-acc"
              title={`仅当前用户（${userName}）可用，其他人看不到`}>专属</span>
          )}
        </button>
      ))}
    </div>
  );
}

function RefPicker({ input, includeSkills, canvasNodeIndex, onPickText, onClose }: {
  input: string;
  includeSkills: boolean;
  canvasNodeIndex?: Record<string, bus.CanvasNodeIndexEntry>;
  /* 所有类目统一：点击后以 @引用 纯文本写入输入框（再点一次移除），与手打等价 */
  onPickText: (r: string) => void;
  onClose: () => void;
}) {
  const hasCanvasTab = Boolean(canvasNodeIndex);
  const canJobs = useSubPermission("jobs", true);
  type RefTab = "画布节点" | "人设" | "样本" | "技能" | "特效花字" | "BGM" | "工单";
  const defaultTab: RefTab = hasCanvasTab ? "画布节点" : "人设";
  const [tab, setTab] = useState<RefTab>(defaultTab);
  const [nonce, setNonce] = useState(0); // 重试计数：进 deps 强制重跑加载 effect
  const [data, setData] = useState<any>({});
  const [err, setErr] = useState("");
  const [loading, setLoading] = useState(!hasCanvasTab);

  useEffect(() => {
    if (tab === "工单" && !canJobs) {
      setTab(defaultTab);
    }
  }, [tab, canJobs, defaultTab]);

  useEffect(() => {
    if (tab === "画布节点") {
      setLoading(false);
      setErr("");
      return;
    }
    if (tab === "工单" && !canJobs) {
      return;
    }
    let alive = true;
    setLoading(true); setErr("");
    const urls: Record<string, string> = { 样本: "/api/samples", 技能: "/api/skills", 特效花字: "/api/fx", BGM: "/api/bgm", 工单: "/api/jobs" };
    /* 人设要翻页取全量：接口单页 200 条，只取首页会把最新登记的编号落在外头 */
    const request = tab === "人设" ? fetchAllPersonas<any>("status=active")
      : tab === "技能" ? fetchSkillsCached(nonce > 0)
      : api(urls[tab]);
    request.then((d) => { if (alive) { setData({ [tab]: d }); setLoading(false); } })
      .catch(() => { if (alive) { setErr("列表加载失败，请点重试。"); setLoading(false); } });
    return () => { alive = false; };
  }, [tab, nonce, canJobs]);

  const canvasNodeEntries = useMemo(
    () => (canvasNodeIndex ? Object.entries(canvasNodeIndex) : []),
    [canvasNodeIndex],
  );

  /* 技能返回 {skills:[…]}（非裸数组）；其余类目裸数组 */
  const list: any[] = tab === "画布节点" ? canvasNodeEntries
    : tab === "技能" ? (data[tab]?.skills || [])
    : (data[tab] || []);
  const tabDefs: { key: RefTab; label: string }[] = [
    ...(hasCanvasTab ? [{ key: "画布节点" as const, label: `画布节点${canvasNodeEntries.length ? ` (${canvasNodeEntries.length})` : ""}` }] : []),
    { key: "人设", label: "人设" },
    { key: "样本", label: "样本" },
    ...(includeSkills ? [{ key: "技能" as const, label: "技能" }] : []),
    { key: "特效花字", label: "特效花字" },
    { key: "BGM", label: "BGM" },
    ...(canJobs ? [{ key: "工单" as const, label: "工单" }] : []),
  ];
  return (
    <Modal title="引用到对话" subtitle="点击后以 @引用 文本写入输入框（再点一次移除），Agent 会按引用取用" onClose={onClose} wide
      footer={<Button variant="secondary" onClick={onClose}>完成</Button>}>
      <Tabs
        tabs={tabDefs}
        value={tab} onChange={(v) => setTab(v)}
      />
      <div className="pt-4">
        {loading && (
          <div className="grid grid-cols-3 gap-2 max-md:grid-cols-2">
            {Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-14" />)}
          </div>
        )}
        {!loading && err && <ErrorBox text={err} onRetry={() => setNonce((n) => n + 1)} />}
        {!loading && !err && list.length === 0 && (
          <Empty icon="inbox" title="这里还是空的" desc="该类别下还没有可引用的内容" />
        )}
        {!loading && !err && (
          <div className={tab === "人设"
            ? "grid max-h-[62vh] grid-cols-6 gap-1.5 overflow-auto max-md:grid-cols-4"
            : "grid max-h-[52vh] grid-cols-3 gap-2 overflow-auto max-md:grid-cols-2"}>
            {(() => {


              if (tab === "画布节点") {
                return canvasNodeEntries.map(([nodeId, entry]) => {
                  const ref = `@节点:${nodeId}`;
                  const sel = input.includes(ref);
                  return (
                    <button key={nodeId} onClick={() => { onPickText(ref); onClose(); }} aria-pressed={sel}
                      className={`flex items-center gap-2 rounded-lg border p-2 text-left transition ${sel ? "border-acc bg-accs/50" : "border-line bg-card hover:border-acc/50"}`}>
                      <div className="flex h-10 w-10 shrink-0 items-center justify-center overflow-hidden rounded-md bg-raise text-ink4">
                        {entry.thumb ? (
                          <img src={posterUrl(entry.thumb, 120)} alt="" loading="lazy" className="h-full w-full object-cover" />
                        ) : (
                          <Icon name={canvasNodeTypeIcon(entry.type)} size={15} />
                        )}
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-1">
                          <span className="min-w-0 flex-1 truncate text-[12.5px] font-medium text-ink">{entry.title}</span>
                          {sel && <Icon name="check" size={13} className="shrink-0 text-acc" />}
                        </div>
                        <div className="mt-0.5 flex items-center gap-1 text-[10.5px] text-ink4">
                          <span>{canvasNodeTypeShort(entry.type)}</span>
                          <span className="truncate font-mono">{nodeId}</span>
                        </div>
                      </div>
                    </button>
                  );
                });
              }

              const items: { key: string; ref: string; icon: string; title: React.ReactNode; sub?: string; imgUrl?: string | null; poster?: string | null; group?: string }[] =
                tab === "人设" ? list.map((p: any) => ({ key: p.id, ref: `@人设:${p.id}`, icon: "user", imgUrl: apiUrl(`/api/personas/${encodeURIComponent(p.id)}/media/full_scene?thumb=160`), title: <><span className="font-mono text-[12px]">{p.id}</span>{p.name}</>, sub: [p.age_band, p.occupation !== "未设定" ? p.occupation : "", p.archetype].filter(Boolean).join(" · ") }))
                : tab === "样本" ? list.map((s: any) => ({
                    key: s.id, ref: `@样本:${s.id}`, icon: "film", poster: s.final,
                    title: s.title || s.id,
                    sub: [(s.tags || []).slice(0, 2).join("/"), s.seconds ? `${Math.round(s.seconds)}s` : "", s.final ? "" : "无成片"].filter(Boolean).join(" · "),
                  }))
                : tab === "特效花字" ? list.map((f: any) => ({ key: f.kind, ref: `@特效:${f.kind}`, icon: "sparkle", title: <span className="font-mono">{f.kind}</span>, sub: f.desc }))
                : tab === "BGM" ? list.map((b: any) => ({ key: b.file, ref: `@BGM:${b.name}`, icon: "music", title: b.name, sub: b.desc }))
                : tab === "技能" ? list.map((s: any) => ({
                    key: s.name, ref: `@技能:${s.name}`, icon: s.kind === "production" ? "layers" : "sparkle",
                    title: <span className="font-mono">{s.name}</span>,
                    sub: s.description,
                    /* 与「技能」页同一套分组：谁住在哪个文件夹，就归哪一组 */
                    group: s.source === "user" ? "用户技能" : s.kind === "production" ? "生产技能" : "能力技能",
                  }))
                : tab === "工单" ? list.map((j: any) => ({
                    key: j.job, ref: `@工单:${j.job}`, icon: "film",
                    title: <><span className="font-mono text-[12px]">{j.job}</span>{j.title}</>,
                    sub: [j.updated ? `更新 ${fmtTime(Date.parse(j.updated) / 1000)}` : "", j.seconds ? `${Math.round(j.seconds)}s` : "", j.versions ? `${j.versions} 版本` : ""].filter(Boolean).join(" · "),
                  }))
                : [];
              const card = (it: (typeof items)[number]) => {
                const sel = input.includes(it.ref);
                const dense = tab === "人设";
                /* 图／样本封面走缩略图接口（服务端抽帧 + 缓存），比卡片里直接挂 <video> 省一个量级 */
                const thumb = it.imgUrl ? it.imgUrl : it.poster ? posterUrl(it.poster, 240) : "";
                return (
                  <button key={it.key} onClick={() => { onPickText(it.ref); onClose(); }} aria-pressed={sel}
                    className={`rounded-lg border text-left transition ${dense ? "p-1.5" : "p-2.5"} ${sel ? "border-acc bg-accs/50" : "border-line bg-card hover:border-acc/50"}`}>
                    {thumb && (
                      <div className={`${dense ? "mb-1" : "mb-2"} overflow-hidden rounded-md bg-raise`}>
                        <img src={thumb} alt="" loading="lazy" decoding="async" className="aspect-square w-full object-cover" />
                      </div>
                    )}
                    <div className={`flex items-center truncate ${dense ? "gap-1 text-[11px]" : "gap-1.5 text-[13px]"} text-ink`}>
                      {!thumb && <Icon name={it.icon} size={13} className="shrink-0 text-ink4" />}
                      <span className="min-w-0 flex-1 truncate">{it.title}</span>
                      {sel && <Icon name="check" size={14} className="shrink-0 text-acc" />}
                    </div>
                    {it.sub && !dense && <div className="mt-0.5 truncate text-[11px] text-ink4">{it.sub}</div>}
                  </button>
                );
              };
              /* 技能按三组展示（生产 / 能力 / 用户，与「技能」页同口径）：一百多个平铺找不到东西 */
              if (tab === "技能") {
                return (["生产技能", "能力技能", "用户技能"] as const).map((group) => {
                  const groupItems = items.filter((it) => it.group === group);
                  return groupItems.length > 0 && (
                    <div key={group} className="col-span-full">
                      <div className="mb-1.5 text-[11px] font-medium tracking-wide text-ink4">{group} · {groupItems.length}</div>
                      <div className="grid grid-cols-3 gap-2 max-md:grid-cols-2">{groupItems.map(card)}</div>
                    </div>
                  );
                });
              }
              return items.map(card);
            })()}
          </div>
        )}
      </div>
    </Modal>
  );
}
