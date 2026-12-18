/* 画布工单 ↔ 助手面板会话的对齐：打开一张工单时，面板必须停在这张工单的会话上，
   否则「正在生成」的画布和左边的对话不是同一件事（面板挂载时还会沿用浏览器上次
   打开的会话，可能是别的工单、也可能是后台 API 会话）。 */

export interface JobSessionRow {
  id: string;
  live?: boolean;
  created?: string;
  updated?: string;
}

export type JobSessionPick =
  | { kind: "keep" }                  // 面板会话就是本工单的（含本工单会话正在跑）→ 不打扰
  | { kind: "switch"; sid: string }   // 切到本工单最近动过的一条会话
  | { kind: "clear" };                // 本工单还没有会话 → 回落草稿，不拿无关会话顶替

/* 会话新旧口径：优先最近更新时间，缺时间字段时退回 id（会话 id 带建会话时间前缀） */
function orderKey(r: JobSessionRow): string {
  return r.updated || r.created || r.id || "";
}

export function pickSessionForJob(opts: {
  activeSid?: string | null;
  /** /api/jobs/<job>/sessions 的结果：本工单相关的会话 */
  rows: JobSessionRow[];
  /** 本实例正持当前会话的 POST 流（用户刚在里面发过消息，切走会看不到这轮回复） */
  streaming: boolean;
}): JobSessionPick {
  const { activeSid, rows, streaming } = opts;
  if (activeSid && rows.some((r) => r.id === activeSid)) return { kind: "keep" };
  if (streaming) return { kind: "keep" };
  if (!rows.length) return { kind: "clear" };
  const target = rows.reduce((a, b) => (orderKey(a) >= orderKey(b) ? a : b)).id;
  return { kind: "switch", sid: target };
}

export interface SessionJobMeta {
  id: string;
  jobs?: string[];
  updated?: string;
}

/** 工单会话迟到兜底：`/api/jobs/<job>/sessions` 是会话索引的已构建快照，服务刚重启或
    索引刚补时可能先回空，面板一回落草稿就再也回不到会话上。这里用一个正在按 5s 刷新的
    会话列表再找一遍。用户主动开草稿（「改工单」）时不抢。 */
export function fallbackSessionForJob(opts: {
  job: string | null | undefined;
  /** 正在刷新的会话列表（带 jobs 关联） */
  sessions: SessionJobMeta[];
  activeSid?: string | null;
  /** 用户自己点了「改工单/新对话」，不要被自动切回去 */
  draftIntent: boolean;
}): string | null {
  const { job, sessions, activeSid, draftIntent } = opts;
  if (!job || draftIntent) return null;
  /* 已经停在某条会话上就不再动：这条兜底只负责把「停在草稿」救回来。
     当前会话不在这个列表里是常态（API 会话不属工作台分组，老会话超出一页），
     这时把列表第一条顶上去，表现就是用户点了别的会话又自己跳回来。 */
  if (activeSid) return null;
  const rows = jobSessionList(job, sessions);
  if (!rows.length) return null;
  return rows[0].id;
}

/** 「本工单」下拉的会话行：只认与本工单有关联的会话（消息里引用过 / 该单的任务、设计稿
    出在这个会话），不合入当前打开的无关会话——否则下拉写着「本工单 1」而那一行在聊别的。 */
export function jobSessionList<T extends SessionJobMeta>(job: string, ...lists: (T[] | null | undefined)[]): T[] {
  const byId = new Map<string, T>();
  for (const list of lists) {
    for (const s of list || []) if ((s.jobs || []).includes(job)) byId.set(s.id, s);
  }
  return [...byId.values()].sort((a, b) => (b.updated || "").localeCompare(a.updated || ""));
}
