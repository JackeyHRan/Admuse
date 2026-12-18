/* ── API 客户端 ─────────────────────────────────────────────── */
import { markIntranetOnline, markServedFromCache, noteApiLiveSuccess, noteApiNetworkFailure } from "./connectivity";


export function studioUser(): string {
  try { return localStorage.getItem("studio.user") || ""; } catch { return ""; }
}
export function setStudioUser(name: string) {
  try {
    const n = name.trim();
    const next = n || null;
    const prev = localStorage.getItem("studio.user") || null;
    if (next === prev) return;
    if (n) localStorage.setItem("studio.user", n);
    else localStorage.removeItem("studio.user");
    invalidateMeCache();
    window.dispatchEvent(new Event("studio-user-changed"));
  } catch { /* ignore */ }
}

/* 订阅用户名变更（App 登录弹窗改名字后，ChatView 重拉 /api/models）；返回取消函数 */
export function studioUserChanged(cb: () => void): () => void {
  const fn = () => cb();
  window.addEventListener("studio-user-changed", fn);
  return () => window.removeEventListener("studio-user-changed", fn);
}
export function userHeaders(): Record<string, string> {
  return {};
}


export type NotifySceneMap = {
  reply_done: boolean;
  video_done: boolean;
  turn_error: boolean;
};

export type NotifyChannelConfig = {
  enabled: boolean;
  scenes: NotifySceneMap;
};

export type NotifySettings = {
  browser: NotifyChannelConfig;
};

export type PermissionKey =
  | "canvas"
  | "jobs"
  | "sessions_team"
  | "skills_manage"
  | "personas_admin";

export type PermissionMode = "all" | "dev" | "allowlist" | "admin" | "off";
export type PermissionMap = Partial<Record<PermissionKey, boolean>>;

export type MeResponse = {
  user: string | null; auth: "local" | "dev" | "service" | null;
  is_admin?: boolean;
  restricted?: boolean;
  development_allowed?: boolean; dev_mode?: boolean;
  permissions?: PermissionMap;
};

const ME_CACHE_TTL_MS = 15_000;
let meCache: { user: string; at: number; data: MeResponse } | null = null;
let meInFlight: { user: string; promise: Promise<MeResponse> } | null = null;

export function invalidateMeCache(): void {
  meCache = null;
  meInFlight = null;
}

export async function fetchMe(force = false): Promise<MeResponse> {
  const user = studioUser();
  if (!force && meCache && meCache.user === user && Date.now() - meCache.at < ME_CACHE_TTL_MS) {
    return meCache.data;
  }
  if (!force && meInFlight && meInFlight.user === user) {
    return meInFlight.promise;
  }
  const promise = api<MeResponse>("/api/me").then((data) => {
    meCache = { user: data.user || user, at: Date.now(), data };
    return data;
  }).finally(() => {
    if (meInFlight?.promise === promise) meInFlight = null;
  });
  meInFlight = { user, promise };
  return promise;
}

const BASE = ((import.meta as any).env?.BASE_URL || "/").replace(/\/$/, "");

export function apiUrl(path: string): string {
  return `${BASE}${path}`;
}

/* 后端错误 → 可读错误：`{"detail": "…"}` 取 detail 正文，别的（网关 HTML 等）保留原文。
   错误消息统一带 HTTP 状态前缀，调用方据此区分「请求被拒」与网络/流异常。 */
function httpError(status: number, text: string): Error {
  let detail = text.trim();
  try {
    const j = JSON.parse(text);
    if (j && typeof j === "object") detail = String((j as any).detail ?? (j as any).error ?? detail);
  } catch { /* 非 JSON：保留原文 */ }
  const msg = detail.replace(/\s+/g, " ").trim().slice(0, 300);
  return new Error(msg ? `${status} ${msg}` : String(status));
}

export async function api<T = any>(path: string, init?: RequestInit): Promise<T> {
  return (await apiWithHeaders<T>(path, init)).data;
}


export async function apiWithHeaders<T = any>(path: string, init?: RequestInit): Promise<{ data: T; headers: Headers }> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json", ...userHeaders(),
    ...((init?.headers as Record<string, string>) || {}),
  };
  let r: Response;
  try {
    r = await fetch(`${BASE}${path}`, { ...init, headers });
  } catch (err) {
    if (init?.signal?.aborted) throw err;
    noteApiNetworkFailure();
    if (err instanceof TypeError) {
      throw new Error("无法连接 admuse studio 服务，请确认后端已启动后重试");
    }
    throw err;
  }
  const fromCache = r.headers.get("X-Studio-From-Cache") === "1";
  if (fromCache) {
    markServedFromCache();
  } else if (r.status < 500) {
    if (path === "/api/me") markIntranetOnline();
    else noteApiLiveSuccess();
  }
  if (!r.ok) {
    const text = await r.text().catch(() => "");
    throw httpError(r.status, text);
  }
  return { data: (await r.json()) as T, headers: r.headers };
}

/* 服务端生成的下载文件（导出 CSV 等）：先用 fetch 取回 Blob 再触发保存，调用方才有真实的
   「导出中」状态与失败提示；<a download> 直链点完就当成功，服务端报错或慢时会被反复点。 */
export async function downloadFile(path: string, fallbackName: string): Promise<void> {
  const r = await fetch(`${BASE}${path}`, { headers: userHeaders() });
  if (!r.ok) {
    const text = await r.text().catch(() => "");
    throw httpError(r.status, text);
  }
  const disposition = r.headers.get("Content-Disposition") || "";
  const match = /filename\*=UTF-8''([^;]+)|filename="?([^";]+)"?/i.exec(disposition);
  let name = fallbackName;
  try { name = decodeURIComponent(match?.[1] || match?.[2] || "") || fallbackName; } catch { /* 文件名坏了就用兜底名 */ }
  const url = URL.createObjectURL(await r.blob());
  const a = document.createElement("a");
  a.href = url; a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function mediaUrl(relPath: string | null | undefined, v?: string): string {
  if (!relPath) return "";
  if (/^https?:\/\//i.test(relPath)) return relPath;

  // v：文件版本令牌（read 事件 image_v/video_v 下发）——同路径被原地覆盖后令牌变 →

  return `${BASE}/media?f=${encodeURIComponent(relPath)}${v ? `&v=${encodeURIComponent(v)}` : ""}`;
}

/* 小图（服务端抽帧/缩放 + 私有缓存）：网格卡片用它代替 <video> 取首帧和几 MB 的原图，
   省掉每张卡一次视频 Range 请求与 videoQueue 的串行等待，图片也只下几十 KB */
export function posterUrl(relPath: string | null | undefined, width = 480): string {
  if (!relPath) return "";
  if (/^https?:\/\//i.test(relPath)) return relPath;
  return `${BASE}/media?f=${encodeURIComponent(relPath)}&thumb=${width}`;
}


export function mediaSrc(url?: string | null): string {
  if (!url) return "";
  if (url.startsWith("/media?")) {
    return apiUrl(url);
  }
  return url;
}

/* 标题 → 文件名安全段（对齐后端 common.slugify_filename）：
   文件名不友好字符 / 空格 / · → -，去首尾 - */
function slugifyFilename(s?: string | null): string {
  if (!s) return "";
  return s.replace(/[\\/:*?"<>|\s·]+/g, "-").replace(/^-+|-+$/g, "");
}


export function mediaDownloadName(job?: string | null, url?: string | null,
                                   dl?: string | null, title?: string | null): string | undefined {
  if (!job) return undefined;
  const m = /\.([A-Za-z0-9]{2,5})(?:[?#]|$)/.exec(url || "");
  const ext = (m ? m[1] : "mp4").toLowerCase();
  if (dl) return dl;
  /* title 回退：manifest 无 title 时后端会填 job 本体，此时 job-title 会变成 job-job，跳过 */
  const slug = slugifyFilename(title);
  if (slug && (title || "") !== job) return `${job}-${slug}.${ext}`;
  return `${job}.${ext}`;
}

/* ── NDJSON 流式聊天 ───────────────────────────────────────── */
export async function streamChat(
  sid: string,
  body: object,
  onEvent: (ev: any) => void,
  signal?: AbortSignal
): Promise<void> {
  // retry=true 走上一轮重放端点（不重发用户消息）；普通发送走常规端点。

  const url = (body as { retry?: boolean }).retry === true
    ? `${BASE}/api/chat/${sid}/retry`
    : `${BASE}/api/chat/${sid}`;
  const r = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...userHeaders() },
    body: JSON.stringify(body),
    signal,
  });
  if (!r.ok) throw httpError(r.status, await r.text().catch(() => ""));
  if (!r.body) throw new Error("chat 响应没有数据流");
  const reader = r.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let idx;
    while ((idx = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, idx).trim();
      buf = buf.slice(idx + 1);
      if (line) {
        try { onEvent(JSON.parse(line)); } catch { /* skip */ }
      }
    }
  }
}


export async function attachLive(
  sid: string,
  onEvent: (ev: any) => void,
  signal?: AbortSignal
): Promise<void> {
  const r = await fetch(`${BASE}/api/chat/${sid}/live`, { signal, headers: userHeaders() });
  if (!r.ok) throw httpError(r.status, await r.text().catch(() => ""));
  if (!r.body) throw new Error("live 响应没有数据流");
  const reader = r.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let idx;
    while ((idx = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, idx).trim();
      buf = buf.slice(idx + 1);
      if (line) {
        try { onEvent(JSON.parse(line)); } catch { /* skip */ }
      }
    }
  }
}


export async function uploadFile(sid: string, file: File,
                                 onProgress?: (frac: number) => void): Promise<any> {
  const CHUNK = 8 * 1024 * 1024;
  if (file.size <= CHUNK) {
    const fd = new FormData();
    fd.append("file", file);
    const r = await fetch(`${BASE}/api/upload/${sid}`, { method: "POST", body: fd });
    if (!r.ok) throw httpError(r.status, await r.text().catch(() => ""));
    onProgress?.(1);
    return r.json();
  }
  const uploadId = (typeof crypto !== "undefined" && crypto.randomUUID)
    ? crypto.randomUUID()
    : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
  const total = Math.ceil(file.size / CHUNK);
  for (let i = 0; i < total; i++) {
    const blob = file.slice(i * CHUNK, Math.min((i + 1) * CHUNK, file.size));
    let lastErr: unknown = null;
    for (let attempt = 1; attempt <= 3; attempt++) {
      const fd = new FormData();
      fd.append("upload_id", uploadId);
      fd.append("chunk_index", String(i));
      fd.append("total_chunks", String(total));
      fd.append("final_name", file.name || "file.bin");
      fd.append("part", blob, file.name || "file.bin");
      let r: Response;
      try {
        r = await fetch(`${BASE}/api/upload-chunk/${sid}`, { method: "POST", body: fd });
      } catch (e) {
        lastErr = e;                 // 网络断开 = 可重试
        continue;
      }
      if (r.ok) {
        onProgress?.((i + 1) / total);
        if (i === total - 1) return r.json();   // 最后一片 = 拼合完成，与单发同构
        lastErr = null;
        break;
      }
      const text = await r.text().catch(() => "");
      lastErr = new Error(text || `upload ${r.status}`);
      if (r.status >= 400 && r.status < 500 && r.status !== 429) break;  // 4xx=数据问题，重试无意义
    }
    if (lastErr) throw new Error(`分片 ${i + 1}/${total} 上传失败（已重试 3 次）：${String(lastErr)}`);
  }
  throw new Error("上传未完成");
}


export async function asrAudio(blob: Blob, filename = "rec.webm"): Promise<{
  text: string; segments: { text: string; start: number; end: number }[];
  duration?: number | null;
}> {
  const fd = new FormData();
  fd.append("file", blob, filename);
  const r = await fetch(`${BASE}/api/asr`, { method: "POST", body: fd, headers: userHeaders() });
  if (!r.ok) {
    const text = await r.text().catch(() => "");
    throw new Error(text.slice(0, 200) || `asr ${r.status}`);
  }
  return r.json();
}

/* ── 技能上传（只收 .zip 技能包，落用户技能目录）── */
export async function uploadSkillFile(file: File): Promise<any> {
  const fd = new FormData();
  fd.append("file", file);
  const r = await fetch(`${BASE}/api/skills/upload`, { method: "POST", body: fd });
  if (!r.ok) {
    const text = await r.text().catch(() => "");
    throw new Error(text.slice(0, 200) || `upload ${r.status}`);
  }
  return r.json();
}

export async function deleteSkill(name: string): Promise<any> {
  return api(`/api/skills/${encodeURIComponent(name)}`, { method: "DELETE" });
}


export async function steerChat(sid: string, text: string) {
  return api(`/api/chat/${sid}/steer`, { method: "POST", body: JSON.stringify({ text }) });
}
export async function followUpChat(sid: string, text: string) {
  return api(`/api/chat/${sid}/follow-up`, { method: "POST", body: JSON.stringify({ text }) });
}
export async function clearChatQueue(sid: string): Promise<{ steering?: string[]; followUp?: string[] }> {
  return api(`/api/chat/${sid}/clear-queue`, { method: "POST", body: "{}" });
}
export async function getChatQueue(sid: string): Promise<{ steering?: string[]; followUp?: string[] }> {
  return api(`/api/chat/${sid}/queue`);
}

export type CanvasSessionMeta = {
  id: string;
  title?: string;
  updated: string;
  live?: boolean;
  user?: string;
  messages?: number;
};

export async function getCanvasSessions(
  cid: string,
): Promise<{ last_session_id: string | null; items: CanvasSessionMeta[] }> {
  return api(`/api/canvas/${encodeURIComponent(cid)}/sessions`);
}

export async function getCanvasRev(
  cid: string,
): Promise<{ rev: number; updated_at: number }> {
  return api(`/api/canvas/${encodeURIComponent(cid)}/rev`);
}

export async function listProdSkills(): Promise<any[]> {
  const d = await api<any>("/api/skills/prod");
  return d.skills || [];
}

/* 用户技能（.muse/skills-user/：团队平铺只读 + 本人可编辑可删） */
export async function listUserSkills(): Promise<any[]> {
  const d = await api<any>("/api/skills/user");
  return d.skills || [];
}

/* ── 技能文件管理（「技能」页：轻量文件管理器 + 文本编辑器）────────────── */

export async function listSkillFiles(name: string): Promise<any[]> {
  const d = await api<any>(`/api/skills/${encodeURIComponent(name)}/files`);
  return d.files || [];
}

export async function getSkillFile(name: string, path: string): Promise<{ path: string; content: string }> {
  return api(`/api/skills/${encodeURIComponent(name)}/file?path=${encodeURIComponent(path)}`);
}

export async function putSkillFile(name: string, path: string, content: string): Promise<any> {
  return api(`/api/skills/${encodeURIComponent(name)}/file`, { method: "PUT", body: JSON.stringify({ path, content }) });
}

/* 打包下载整个技能目录（服务端压成 zip，包内结构可直接再上传） */
export async function downloadSkillZip(name: string): Promise<void> {
  await downloadFile(`/api/skills/${encodeURIComponent(name)}/zip`, `${name}.zip`);
}

/* 成片卡「添加至样本」：把这个工单收成样本（源码进样本库、素材与成片按工作区补齐）。
   样本源码是 git 跟踪的代码，收进来还要提交才进正式环境，返回里带待提交的提示。 */
export type AdoptSampleResp = {
  id: string;              // 样本 id（= 来源工单号）
  job: string;             // 样本页用的工单名（sample-<id>）
  code: string;            // 样本源码的仓库相对路径
  files: string[];
  note: string;
  tags: string[];
  final: string | null;    // 样本目录里的成片
  size: { width: number; height: number } | null;
  seconds: number | null;
  existed: boolean;        // 样本库里已有这条（没有覆盖已有源码）
  warnings: string[];
};
export type SampleAdoptionStatus = {
  state: "not_added" | "adding" | "added" | "failed";
  error: string;
};
export async function sampleAdoptionStatus(job: string, signal?: AbortSignal): Promise<SampleAdoptionStatus> {
  return api<SampleAdoptionStatus>(`/api/jobs/${encodeURIComponent(job)}/adopt-sample`,
    { cache: "no-store", signal });
}
export async function adoptSample(job: string, body?: { note?: string; tags?: string[] }): Promise<AdoptSampleResp> {
  return api<AdoptSampleResp>(`/api/jobs/${encodeURIComponent(job)}/adopt-sample`,
    { method: "POST", body: JSON.stringify(body || {}) });
}


export function currentSid(): string | null {
  const v = localStorage.getItem("studio.sid");
  return v && v !== "null" && v !== "undefined" ? v : null;
}
export function setCurrentSid(sid: string | null) {
  if (sid) localStorage.setItem("studio.sid", sid);
  else localStorage.removeItem("studio.sid");
}

export function fmtDur(s?: number | null): string {
  if (s == null) return "-";
  const total = Math.round(s); // 先取整再拆分，避免「1分60秒」进位 bug
  const m = Math.floor(total / 60);
  const sec = total % 60;
  return m > 0 ? `${m}分${sec}秒` : `${sec}秒`;
}

export function fmtBytes(n?: number): string {
  if (!n) return "-";
  if (n > 1e9) return (n / 1e9).toFixed(2) + " GB";
  if (n > 1e6) return (n / 1e6).toFixed(1) + " MB";
  return Math.round(n / 1e3) + " KB";
}

export function fmtTime(ts?: number): string {
  if (!ts) return "";
  const d = new Date(ts * (ts < 1e12 ? 1000 : 1));
  return d.toLocaleString("zh-CN", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
}

/* 消息时间戳：只显 HH:mm（聊天流内用） */
export function fmtClock(ts?: number): string {
  if (!ts) return "";
  return new Date(ts * (ts < 1e12 ? 1000 : 1)).toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" });
}

const DEV_MODE_CHANGED_EVENT = "studio-dev-mode-changed";

/* 开发模式开关同时决定可见范围（关 = 普通成员视角），切换后广播给导航与各页重新取身份 */
export async function setDevMode(enabled: boolean): Promise<{ ok: boolean; dev_mode: boolean }> {
  const res = await api<{ ok: boolean; dev_mode: boolean }>("/api/dev-mode", {
    method: "POST",
    body: JSON.stringify({ enabled }),
  });
  invalidateMeCache();
  if (typeof window !== "undefined") window.dispatchEvent(new Event(DEV_MODE_CHANGED_EVENT));
  return res;
}

export function onDevModeChanged(cb: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  window.addEventListener(DEV_MODE_CHANGED_EVENT, cb);
  return () => window.removeEventListener(DEV_MODE_CHANGED_EVENT, cb);
}

const PERMISSIONS_CHANGED_EVENT = "studio-permissions-changed";

export function notifyPermissionsChanged(): void {
  invalidateMeCache();
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event(PERMISSIONS_CHANGED_EVENT));
  }
}

export function onPermissionsChanged(cb: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  window.addEventListener(PERMISSIONS_CHANGED_EVENT, cb);
  return () => window.removeEventListener(PERMISSIONS_CHANGED_EVENT, cb);
}
