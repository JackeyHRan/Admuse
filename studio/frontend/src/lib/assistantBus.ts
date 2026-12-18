import { useSyncExternalStore } from "react";
import { ctxRefText, sampleIdOf } from "./sample";

export interface RefItem {
  type: "job" | "shot" | "bshot" | "fx" | "sfx" | "bgm" | "version" | "sub" | "asset";
  job?: string;          // 所属工单
  id?: string;           // 镜头号 / 版本 key / 资产名
  label: string;         // chip 主显示（S03 / v2 / 316内胆）
  t0?: number;           // 成片时间点（秒）
  t1?: number;
  meta?: string;         // 「A-roll 口播」「B-roll 叠窗」「花字」…
  thumb?: string;        // 缩略（/media 相对路径或完整 URL）
  text: string;          // 序列化：@工单:J210 S03（A-roll 口播，成片 0:05–0:09）
}

export interface ToastItem {
  id: number; msg: string;
  action?: { label: string; fn: () => void };
}

export interface ConfirmOptions {
  title: string;
  desc?: string;
  confirmText?: string;
  cancelText?: string;
  danger?: boolean;
}

interface JobFeedbackDraft {
  job: string;
  text: string;
  image?: File;
}

export interface CanvasCtx {
  cid: string;
  name: string;
}

export interface CanvasSelItem {
  id: string;
  type: string;
  title: string;
  thumb?: string;
  role?: string;
  status?: string;
}

export interface CanvasNodeIndexEntry {
  title: string;
  type: string;
  thumb?: string;
  role?: string;
}

export interface CanvasSyncChanges {
  added_nodes?: string[];
  updated_nodes?: string[];
  removed_nodes?: string[];
  added_edges?: string[];
  removed_edges?: string[];
  layout_only?: boolean;
}

export interface CanvasSyncEvent {
  cid: string;
  rev: number;
  base_rev?: number;
  op: string;
  ts?: number;
  call_id?: string;
  idempotency_key?: string;
  summary?: string;
  changes?: CanvasSyncChanges;
  focus_node_ids?: string[];
  statuses?: Record<string, string>;
  statuses_rev?: number;
  batch_id?: string;
  task_id?: string;
  active?: boolean;
  active_rev?: number;
  fit?: string;
  replayed?: boolean;
  source: "live" | "tool_done" | "turn_done";
}

export interface BusState {
  refs: RefItem[];           // 兼容保留（历史草稿迁移用）；新动作一律 insertRef 插文本
  ctxJob: string | null;     // 画布当前打开的工单
  ctxCanvas: CanvasCtx | null; // 当前打开的节点画布（与 ctxJob 互斥）
  canvasSelection: { cid: string; items: CanvasSelItem[] };
  canvasNodeIndex: Record<string, CanvasNodeIndexEntry>;
  canvasAgentBusy: { cid: string; busy: boolean; label?: string } | null;
  canvasPanelCollapsed: boolean;
  canvasTrayPulseSeq: number;
  toasts: ToastItem[];
  live: boolean;             // 助手正在处理（FAB 呼吸点）
  running: number;           // 在跑 agent 会话数（工作台 + API 会话；/api/agent/active 内存探针，FAB 数字角标）
  focusSeq: number;          // 自增 → 面板聚焦输入框
  insertSeq: number;         // 自增 → 面板把 insertText 插进输入框（光标处/末尾）
  insertText: string;
  openSeq: number;           // 自增 → mobile 抽屉弹起
  newDraftSeq: number;       // 自增 → 面板切到新草稿
  prefillSeq: number;        // 自增 → 面板把 draftPrefill 填进输入框
  draftPrefill: string;      // 切新草稿时预填的文本（如「重新生成镜头 S03：」）
  jobFeedbackDrafts: JobFeedbackDraft[];
  /* 会话同步：桌面面板（工单页）与移动抽屉是两个可能互换的 ChatView 实例，
     一方切会话/新开会话后另一方靠这个信号跟上（不靠 localStorage 轮询） */
  syncSid: string | null;
  syncSidCid: string | null;
  syncSidSeq: number;

  jobFilterJob: string | null;
  jobFilterSeq: number;
  /* 工单画布刷新信号：该工单的任务完成/成片发布后，JobDetail 靠 seq 变化重拉
     成片+时间轴+分镜（助手面板 submit_job 收口事件与工单页的任务终态轮询两处触发） */
  jobRefreshJob: string | null;
  jobRefreshSeq: number;
  confirmModal: ConfirmOptions | null;
}

type Listener = () => void;
const listeners = new Set<Listener>();
/* 草稿（sessionStorage，key=studio.draft.<sid|_new>）：bus 在模块加载时预载一次，
   避免首帧 chip 区空闪；StrictMode 双挂载下也不丢（初始值=存储值，effect 重跑是 no-op） */
function _loadDraftForInit(): RefItem[] {
  try {
    const sid = (() => { try { return localStorage.getItem("studio.sid") || ""; } catch { return ""; } })();
    const d = JSON.parse(sessionStorage.getItem(`studio.draft.${sid || "_new"}`) || "null");
    if (d && Array.isArray(d.refs)) return d.refs;
  } catch { /* 损坏忽略 */ }
  return [];
}
const CANVAS_PANEL_COLLAPSED_KEY = "studio.canvas.panel.collapsed";
function _loadCanvasPanelCollapsed(): boolean {
  try {
    return localStorage.getItem(CANVAS_PANEL_COLLAPSED_KEY) === "1";
  } catch {
    return false;
  }
}
let state: BusState = {
  refs: _loadDraftForInit(),
  ctxJob: null,
  ctxCanvas: null,
  canvasSelection: { cid: "", items: [] },
  canvasNodeIndex: {},
  canvasAgentBusy: null,
  canvasPanelCollapsed: _loadCanvasPanelCollapsed(),
  canvasTrayPulseSeq: 0,
  toasts: [], live: false, running: 0,
  focusSeq: 0, insertSeq: 0, insertText: "", openSeq: 0, newDraftSeq: 0, prefillSeq: 0, draftPrefill: "",
  jobFeedbackDrafts: [],
  syncSid: null, syncSidCid: null, syncSidSeq: 0,
  jobFilterJob: null, jobFilterSeq: 0,
  jobRefreshJob: null, jobRefreshSeq: 0,
  confirmModal: null,
};
let toastId = 0;

function set(patch: Partial<BusState>) {
  state = { ...state, ...patch };
  listeners.forEach((l) => l());
}
/* 会话同步信号：任一 ChatView 实例切会话/新开会话后调用，另一实例跟切
   （两个实例同值收敛：setActiveSid 同值 React 自动 bailout，不会乒乓） */
export function syncSid(sid: string | null, cid: string | null = null) {
  if (state.syncSid === sid && state.syncSidCid === cid) return;
  set({ syncSid: sid, syncSidCid: cid, syncSidSeq: state.syncSidSeq + 1 });
}
export function useBus(): BusState {
  return useSyncExternalStore(
    (l) => { listeners.add(l); return () => listeners.delete(l); },
    () => state,
  );
}

/** 窄订阅单个画布节点元数据，避免组件因不相关的全局 bus 更新重复渲染 */
export function useCanvasNodeMeta(
  id: string | null | undefined,
  expectedCid?: string | null,
): CanvasNodeIndexEntry | undefined {
  return useSyncExternalStore(
    (l) => {
      if (!id) return () => {};
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => {
      if (!id) return undefined;
      if (expectedCid && state.ctxCanvas?.cid !== expectedCid) return undefined;
      return state.canvasNodeIndex[id];
    },
  );
}

/** 窄订阅一组节点 ID 的元数据签名（原语字符串快照，无 @节点引用时不挂监听） */
export function useCanvasNodeMetaSig(
  ids: readonly string[],
  expectedCid?: string | null,
): string {
  return useSyncExternalStore(
    (l) => {
      if (ids.length === 0) return () => {};
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => {
      if (ids.length === 0) return "";
      if (expectedCid && state.ctxCanvas?.cid !== expectedCid) return "";
      let sig = "";
      for (let i = 0; i < ids.length; i++) {
        const e = state.canvasNodeIndex[ids[i]];
        if (e) sig += `${ids[i]}\x1f${e.title}\x1f${e.type}\x1e`;
      }
      return sig;
    },
  );
}

export function getCanvasNodeIndexSnapshot(
  expectedCid?: string | null,
): Record<string, CanvasNodeIndexEntry> | undefined {
  if (expectedCid && state.ctxCanvas?.cid !== expectedCid) return undefined;
  return state.canvasNodeIndex;
}

export function getCtxCanvasSnapshot(): CanvasCtx | null {
  return state.ctxCanvas;
}

export function getBusState(): BusState {
  return state;
}

/* ── 序列化 ── */
export function mmss(s: number): string {
  const m = Math.floor(s / 60);
  const sec = Math.round(s % 60);
  return `${m}:${String(sec).padStart(2, "0")}`;
}


/* 引用对象名：样本页用裸样本号（job 是 sample-<id>），工单页就是工单号 */
function labelOf(job: string): string {
  return sampleIdOf(job) || job;
}

export function shotRef(job: string, id: string, kind: "A-roll" | "B-roll" | "动画",
                        t0?: number, t1?: number, thumb?: string): RefItem {
  const meta = kind === "A-roll" ? "A-roll 口播" : kind === "动画" ? "动画科普镜" : "B-roll 插片";
  const t = t0 != null && t1 != null ? `，成片 ${mmss(t0)}–${mmss(t1)}` : "";
  return {
    type: kind === "B-roll" ? "bshot" : "shot", job, id, label: id,
    t0, t1, meta, thumb,
    text: `${ctxRefText(job)} ${id}（${meta}${t}）`,
  };
}

export function jobRef(job: string, label?: string): RefItem {
  return { type: "job", job, label: label || labelOf(job), text: ctxRefText(job) };
}

export function elemRef(job: string, r: Omit<RefItem, "job" | "text"> & { text?: string }): RefItem {
  return { job, text: r.text || `${ctxRefText(job)} ${r.label}`, ...r } as RefItem;
}

/* ── 动作 ── */
type Sender = (o: { text: string; image?: File }) => Promise<void> | void;
let sender: Sender | null = null;
/** 面板挂载时注册真实发送器（面板知道 sid/busy/model 的上下文），返回注销清理函数 */
export function registerSender(fn: Sender): () => void {
  sender = fn;
  return () => {
    if (sender === fn) sender = null;
  };
}

/** 唤起移动端助手抽屉或展开桌面助手面板 */
export function openAssistant() {
  set({ openSeq: state.openSeq + 1, focusSeq: state.focusSeq + 1 });
}


export function insertRef(ref: RefItem, opts?: { toast?: string; silent?: boolean }): void {
  set({
    insertText: ref.text, insertSeq: state.insertSeq + 1,
    openSeq: state.openSeq + 1, focusSeq: state.focusSeq + 1,
  });
  if (!opts?.silent) toast(opts?.toast ?? `已把「${ref.label}」插到输入框`);
}
export function clearRefs() {
  if (state.refs.length) set({ refs: [] });
}
/** 直接替换 chip 区（切会话载草稿用，不弹提示） */
export function setRefs(refs: RefItem[]) {
  set({ refs });
}

/** 直发一条消息（重抽/截图标注/换卡渲染）：面板展开/抽屉弹起后由面板发送 */
export function sendNow(o: { text: string; image?: File }) {
  set({ openSeq: state.openSeq + 1 });
  if (sender) { void sender(o); }
  else toast("助手面板未就绪，稍后重试");
  toast("已发送到对话");
}


export function prefill(refs: RefItem[], text: string) {
  const head = refs.map((r) => r.text).filter(Boolean).join(" ");
  set({
    draftPrefill: [head, text].filter(Boolean).join(" "),
    prefillSeq: state.prefillSeq + 1, // 不切新草稿，只在当前会话预填
    focusSeq: state.focusSeq + 1, openSeq: state.openSeq + 1,
  });
}

/** 新会话 + 预填（整单发起） */
export function beginDraft(job?: string, prefillText?: string) {

  const head = job ? ctxRefText(job) + " " : "";
  set({
    refs: [], ctxJob: job ?? state.ctxJob, draftPrefill: head + (prefillText || ""),
    newDraftSeq: state.newDraftSeq + 1, prefillSeq: state.prefillSeq + 1,
    openSeq: state.openSeq + 1, focusSeq: state.focusSeq + 1,
  });
}

export function addJobFeedbackDraft(draft: JobFeedbackDraft) {
  if (draft.job !== state.ctxJob) return;
  set({ jobFeedbackDrafts: [...state.jobFeedbackDrafts, draft], openSeq: state.openSeq + 1 });
}

export function takeJobFeedbackDrafts(job: string): JobFeedbackDraft[] {
  const drafts = state.jobFeedbackDrafts.filter((draft) => draft.job === job);
  if (drafts.length) set({ jobFeedbackDrafts: state.jobFeedbackDrafts.filter((draft) => draft.job !== job) });
  return drafts;
}

export function setCtxJob(job: string | null) {
  if (state.ctxJob !== job || (job != null && state.ctxCanvas !== null)) {
    set({
      ctxJob: job,
      ...(job != null ? { ctxCanvas: null, canvasSelection: { cid: "", items: [] }, canvasNodeIndex: {}, canvasAgentBusy: null } : {}),
      jobFeedbackDrafts: state.jobFeedbackDrafts.filter((draft) => draft.job === job),
    });
  }
}

export function setCtxCanvas(ctx: CanvasCtx | null) {
  if (ctx) {
    const sameCid = state.ctxCanvas?.cid === ctx.cid;
    const next: CanvasCtx = {
      cid: ctx.cid,
      name: ctx.name || (sameCid ? state.ctxCanvas?.name || "" : ""),
    };
    if (
      sameCid &&
      state.ctxCanvas?.name === next.name &&
      state.ctxJob === null
    ) {
      return;
    }
    set({
      ctxCanvas: next,
      ctxJob: null,
      ...(!sameCid
        ? {
            canvasSelection: { cid: next.cid, items: [] },
            canvasNodeIndex: {},
            canvasAgentBusy: state.canvasAgentBusy?.cid === next.cid ? state.canvasAgentBusy : null,
          }
        : {}),
    });
    return;
  }
  if (state.ctxCanvas !== null) {
    set({
      ctxCanvas: null,
      canvasSelection: { cid: "", items: [] },
      canvasNodeIndex: {},
      canvasAgentBusy: null,
    });
  }
}

export function setCanvasSelection(cid: string, items: CanvasSelItem[]) {
  const prev = state.canvasSelection;
  if (
    prev.cid === cid &&
    prev.items.length === items.length &&
    prev.items.every((p, i) => {
      const n = items[i];
      return (
        p.id === n.id &&
        p.type === n.type &&
        p.title === n.title &&
        p.thumb === n.thumb &&
        p.role === n.role &&
        p.status === n.status
      );
    })
  ) {
    return;
  }
  set({ canvasSelection: { cid, items } });
}

export function setCanvasNodeIndex(index: Record<string, CanvasNodeIndexEntry>) {
  const prev = state.canvasNodeIndex;
  const nextKeys = Object.keys(index);
  const prevKeys = Object.keys(prev);
  let changed = nextKeys.length !== prevKeys.length;
  const stableNext: Record<string, CanvasNodeIndexEntry> = {};
  for (const id of nextKeys) {
    const n = index[id];
    const p = prev[id];
    if (
      p &&
      p.title === n.title &&
      p.type === n.type &&
      p.thumb === n.thumb &&
      p.role === n.role
    ) {
      stableNext[id] = p;
    } else {
      stableNext[id] = n;
      changed = true;
    }
  }
  if (!changed) return;
  set({ canvasNodeIndex: stableNext });
}

export function setCanvasAgentBusy(cid: string, busy: boolean, label?: string) {
  if (!busy) {
    if (state.canvasAgentBusy && (!cid || state.canvasAgentBusy.cid === cid)) {
      set({ canvasAgentBusy: null });
    }
    return;
  }
  const prev = state.canvasAgentBusy;
  if (prev && prev.cid === cid && prev.busy === true && prev.label === label) return;
  set({ canvasAgentBusy: { cid, busy: true, label } });
}

export function setCanvasPanelCollapsed(collapsed: boolean) {
  try {
    localStorage.setItem(CANVAS_PANEL_COLLAPSED_KEY, collapsed ? "1" : "0");
  } catch { /* ignore */ }
  if (state.canvasPanelCollapsed !== collapsed) {
    set({ canvasPanelCollapsed: collapsed });
  }
}

export function toggleCanvasPanel() {
  setCanvasPanelCollapsed(!state.canvasPanelCollapsed);
}

export function openCanvasAgent(opts?: { token?: string; pulseTray?: boolean; toast?: string }) {
  try {
    localStorage.setItem(CANVAS_PANEL_COLLAPSED_KEY, "0");
  } catch { /* ignore */ }
  const patch: Partial<BusState> = {
    canvasPanelCollapsed: false,
    openSeq: state.openSeq + 1,
    focusSeq: state.focusSeq + 1,
  };
  if (opts?.token) {
    patch.insertText = opts.token;
    patch.insertSeq = state.insertSeq + 1;
  }
  if (opts?.pulseTray) {
    patch.canvasTrayPulseSeq = state.canvasTrayPulseSeq + 1;
  }
  set(patch);
  if (opts?.toast) toast(opts.toast);
}

let canvasAgentStopper: (() => void) | null = null;
export function registerCanvasAgentStop(fn: (() => void) | null) {
  canvasAgentStopper = fn;
}
export function stopCanvasAgent() {
  if (canvasAgentStopper) canvasAgentStopper();
}

/* ── 发消息前刷盘屏障（按 cid 隔离，消除 500ms 防抖与 POST /api/chat 竞态） ── */
type CanvasSaveBarrier = () => Promise<boolean>;
const canvasSaveBarriers = new Map<string, CanvasSaveBarrier>();
export function registerCanvasSaveBarrier(cid: string, fn: CanvasSaveBarrier): () => void {
  if (!cid) return () => {};
  canvasSaveBarriers.set(cid, fn);
  return () => {
    if (canvasSaveBarriers.get(cid) === fn) {
      canvasSaveBarriers.delete(cid);
    }
  };
}
export async function flushCanvasBeforeChat(cid: string): Promise<boolean> {
  if (!cid) return true;
  const barrier = canvasSaveBarriers.get(cid);
  if (!barrier) return true;
  try {
    return await barrier();
  } catch {
    return false;
  }
}

/* ── 画布零重渲染事件通道（不触发 BusState 订阅者重渲） ── */
type CanvasSyncListener = (ev: CanvasSyncEvent) => void;
const canvasSyncListeners = new Set<CanvasSyncListener>();
export function emitCanvasSync(ev: CanvasSyncEvent) {
  canvasSyncListeners.forEach((fn) => {
    try { fn(ev); } catch { /* ignore */ }
  });
}
export function subscribeCanvasSync(fn: CanvasSyncListener): () => void {
  canvasSyncListeners.add(fn);
  return () => { canvasSyncListeners.delete(fn); };
}

type CanvasFocusListener = (nodeId: string) => void;
const canvasFocusListeners = new Set<CanvasFocusListener>();
export function focusCanvasNode(nodeId: string) {
  if (!nodeId) return;
  canvasFocusListeners.forEach((fn) => {
    try { fn(nodeId); } catch { /* ignore */ }
  });
}
export function subscribeCanvasFocus(fn: CanvasFocusListener): () => void {
  canvasFocusListeners.add(fn);
  return () => { canvasFocusListeners.delete(fn); };
}

/** 会话下拉切「本工单」过滤并展开（工单页「发送到对话」用）：
    面板弹起/展开 + 下拉默认只显示该工单相关会话（行内有「全部」开关） */
export function setJobFilter(job: string) {
  set({
    jobFilterJob: job, jobFilterSeq: state.jobFilterSeq + 1,
    openSeq: state.openSeq + 1,
  });
}
export function setLive(live: boolean) {
  if (state.live !== live) set({ live });
}

/** 工单刷新信号：该工单有任务完成/成片发布时触发（助手面板收口事件、工单页任务轮询），
    JobDetail 按自己的 job 订阅（useJobRefresh），seq 变即重拉 */
export function refreshJob(job: string) {
  if (!job) return;
  set({ jobRefreshJob: job, jobRefreshSeq: state.jobRefreshSeq + 1 });
}
/** 按 job 订阅刷新信号：返回针对该工单的 seq（未命中恒 0，快照为基元值，
    useSyncExternalStore 无重渲环） */
export function useJobRefresh(job: string): number {
  return useSyncExternalStore(
    (l) => { listeners.add(l); return () => listeners.delete(l); },
    () => (state.jobRefreshJob === job ? state.jobRefreshSeq : 0),
  );
}
export function setRunning(n: number) {
  if (state.running !== n) set({ running: n });
}

let toastTimers: Record<number, any> = {};
export function toast(msg: string, action?: ToastItem["action"]) {
  const id = ++toastId;
  set({ toasts: [...state.toasts, { id, msg, action }] });
  toastTimers[id] = setTimeout(() => {
    set({ toasts: state.toasts.filter((t) => t.id !== id) });
    delete toastTimers[id];
  }, action ? 4200 : 2600);
}
export function dismissToast(id: number) {
  clearTimeout(toastTimers[id]); delete toastTimers[id];
  set({ toasts: state.toasts.filter((t) => t.id !== id) });
}

let confirmResolver: ((ok: boolean) => void) | null = null;
export function askConfirm(opts: ConfirmOptions): Promise<boolean> {
  if (confirmResolver) confirmResolver(false);
  return new Promise<boolean>((resolve) => {
    confirmResolver = resolve;
    set({ confirmModal: opts });
  });
}
export function resolveConfirm(ok: boolean) {
  const r = confirmResolver;
  confirmResolver = null;
  set({ confirmModal: null });
  if (r) r(ok);
}
