import { apiUrl, userHeaders } from "@/lib/api";
import { noteApiLiveSuccess, noteApiNetworkFailure } from "@/lib/connectivity";
import type {
  CanvasBatchGenerateResult,
  CanvasExpandJobResult,
  CanvasExtractFrameResult,
  CanvasJobPickItem,
  CanvasLibraryKind,
  CanvasNodeData,
  CanvasProject,
  CanvasProjectSummary,
  CanvasUploadAudioResult,
  CanvasUploadResult,
  HydratedNodeState,
  StoredCanvasEdge,
  StoredCanvasNode,
} from "./types";

export class CanvasApiError extends Error {
  status: number;
  data: any;

  constructor(status: number, message: string, data?: any) {
    super(message);
    this.name = "CanvasApiError";
    this.status = status;
    this.data = data;
  }
}

function parseDetail(status: number, raw: string): { message: string; data: any } {
  let data: any = null;
  let detail = raw.trim();
  try {
    data = JSON.parse(raw);
    if (data && typeof data === "object") {
      const inner = data.detail;
      if (typeof inner === "string") {
        detail = inner;
      } else if (inner && typeof inner === "object") {
        data = { ...data, ...inner };
        detail = String(inner.detail || inner.message || inner.error || detail);
      } else if (typeof data.error === "string") {
        detail = data.error;
      }
    }
  } catch {
    /* 非 JSON 错误体按文本保留 */
  }
  const clean = detail.replace(/\s+/g, " ").trim().slice(0, 320);
  return { message: clean || `请求失败（${status}）`, data };
}

async function canvasFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const isForm = init?.body instanceof FormData;
  const headers: Record<string, string> = {
    ...(!isForm ? { "Content-Type": "application/json" } : {}),
    ...userHeaders(),
    ...((init?.headers as Record<string, string>) || {}),
  };
  let resp: Response;
  try {
    resp = await fetch(apiUrl(path), { ...init, headers });
  } catch (err) {
    if (init?.signal?.aborted) throw err;
    noteApiNetworkFailure();
    if (err instanceof TypeError) {
      throw new CanvasApiError(0, "无法连接 studio 服务，请确认网络恢复后重试");
    }
    throw err;
  }
  if (resp.status < 500) noteApiLiveSuccess();
  if (!resp.ok) {
    const raw = await resp.text().catch(() => "");
    if (resp.status === 401 && /login|sso/i.test(raw)) {
      window.location.reload();
      return new Promise(() => {});
    }
    const { message, data } = parseDetail(resp.status, raw);
    throw new CanvasApiError(resp.status, message, data);
  }
  return (await resp.json()) as T;
}

export async function listCanvases(): Promise<CanvasProjectSummary[]> {
  const res = await canvasFetch<{ items: CanvasProjectSummary[] }>("/api/canvas");
  return res.items || [];
}

export async function createCanvas(name?: string): Promise<CanvasProject> {
  return canvasFetch<CanvasProject>("/api/canvas", {
    method: "POST",
    body: JSON.stringify(name ? { name } : {}),
  });
}

export async function getCanvas(cid: string): Promise<CanvasProject> {
  return canvasFetch<CanvasProject>(`/api/canvas/${encodeURIComponent(cid)}`);
}

export async function saveCanvas(
  cid: string,
  body: {
    base_rev: number;
    name?: string;
    viewport?: { x: number; y: number; zoom: number };
    nodes?: StoredCanvasNode[];
    edges?: StoredCanvasEdge[];
    force?: boolean;
  },
  opts?: { keepalive?: boolean },
): Promise<{ ok: boolean; rev: number; updated_at: number }> {
  return canvasFetch(`/api/canvas/${encodeURIComponent(cid)}`, {
    method: "PUT",
    body: JSON.stringify(body),
    keepalive: opts?.keepalive,
  });
}

export async function deleteCanvas(cid: string): Promise<{ ok: boolean }> {
  return canvasFetch(`/api/canvas/${encodeURIComponent(cid)}`, { method: "DELETE" });
}

export async function uploadCanvasImage(cid: string, file: File): Promise<CanvasUploadResult> {
  const fd = new FormData();
  fd.append("file", file, file.name || "reference.png");
  return canvasFetch<CanvasUploadResult>(`/api/canvas/${encodeURIComponent(cid)}/upload`, {
    method: "POST",
    body: fd,
  });
}

export async function uploadCanvasAudio(cid: string, file: File): Promise<CanvasUploadAudioResult> {
  const fd = new FormData();
  fd.append("file", file, file.name || "audio.mp3");
  return canvasFetch<CanvasUploadAudioResult>(
    `/api/canvas/${encodeURIComponent(cid)}/upload-audio`,
    {
      method: "POST",
      body: fd,
    },
  );
}

export async function extractCanvasFrame(
  cid: string,
  body: {
    source_job: string;
    version_key?: string;
    slot?: string;
    tid?: string;
    file?: string;
    timestamp_s: number;
    prefer_clean?: boolean;
    allow_black?: boolean;
  },
): Promise<CanvasExtractFrameResult> {
  return canvasFetch<CanvasExtractFrameResult>(
    `/api/canvas/${encodeURIComponent(cid)}/extract-frame`,
    {
      method: "POST",
      body: JSON.stringify(body),
    },
  );
}

export async function searchCanvasJobs(
  q = "",
  limit = 24,
  signal?: AbortSignal,
): Promise<CanvasJobPickItem[]> {
  const qs = new URLSearchParams();
  if (q.trim()) qs.set("q", q.trim());
  qs.set("limit", String(limit));
  const res = await canvasFetch<{ items: CanvasJobPickItem[] }>(
    `/api/canvas-jobs?${qs.toString()}`,
    signal ? { signal } : undefined,
  );
  return res.items || [];
}

export async function searchCanvasLibrary<T = Record<string, unknown>>(
  kind: CanvasLibraryKind,
  q = "",
  limit = 24,
): Promise<T[]> {
  const qs = new URLSearchParams();
  qs.set("kind", kind);
  if (q.trim()) qs.set("q", q.trim());
  qs.set("limit", String(limit));
  const res = await canvasFetch<{ items: T[] }>(`/api/canvas-library?${qs.toString()}`);
  return res.items || [];
}

export async function importCanvasJob(
  cid: string,
  ref: string,
): Promise<{
  ok: boolean;
  job_id: string;
  title: string;
  aspect?: string;
  has_parts?: boolean;
  hydrated: HydratedNodeState;
}> {
  return canvasFetch(`/api/canvas/${encodeURIComponent(cid)}/import-job`, {
    method: "POST",
    body: JSON.stringify({ ref }),
  });
}

export async function expandCanvasJob(
  cid: string,
  body: {
    ref: string;
    base_rev: number;
    anchor_x?: number;
    anchor_y?: number;
  },
): Promise<CanvasExpandJobResult> {
  return canvasFetch<CanvasExpandJobResult>(
    `/api/canvas/${encodeURIComponent(cid)}/expand-job`,
    {
      method: "POST",
      body: JSON.stringify(body),
    },
  );
}

export async function applyCanvasNode(
  cid: string,
  nid: string,
  body: {
    base_rev: number;
    expected_old?: Record<string, unknown>;
    node_data?: CanvasNodeData;
    edges?: StoredCanvasEdge[];
    force?: boolean;
  },
): Promise<{
  ok: boolean;
  rev: number;
  apply_state: "applied" | "queued_for_agent";
  job_id: string;
  slot_id: string;
  node?: StoredCanvasNode;
  hydrated: HydratedNodeState;
}> {
  return canvasFetch(`/api/canvas/${encodeURIComponent(cid)}/nodes/${encodeURIComponent(nid)}/apply`, {
    method: "POST",
    body: JSON.stringify(body),
  });
}

export async function generateCanvasNode(
  cid: string,
  nid: string,
  body: {
    client_request_id: string;
    action: "generate" | "regenerate" | "render";
    base_rev: number;
    node_data?: CanvasNodeData;
    edges?: StoredCanvasEdge[];
  },
): Promise<{
  ok: boolean;
  deduplicated: boolean;
  rev: number;
  job_id: string;
  slot_id: string;
  task_id?: string | null;
  node?: StoredCanvasNode;
  hydrated: HydratedNodeState;
}> {
  return canvasFetch(
    `/api/canvas/${encodeURIComponent(cid)}/nodes/${encodeURIComponent(nid)}/generate`,
    {
      method: "POST",
      body: JSON.stringify(body),
    },
  );
}

export async function batchGenerateCanvas(
  cid: string,
  body: {
    client_request_id: string;
    base_rev: number;
    target_node_ids?: string[];
    for_smart_film_id?: string;
    only_missing?: boolean;
  },
): Promise<CanvasBatchGenerateResult> {
  return canvasFetch<CanvasBatchGenerateResult>(
    `/api/canvas/${encodeURIComponent(cid)}/batch-generate`,
    {
      method: "POST",
      body: JSON.stringify(body),
    },
  );
}

export async function pickCanvasTake(
  cid: string,
  nid: string,
  tid: string,
  slot_kind?: "shot" | "image" | "audio",
): Promise<{ ok: boolean; hydrated: HydratedNodeState }> {
  return canvasFetch(`/api/canvas/${encodeURIComponent(cid)}/nodes/${encodeURIComponent(nid)}/pick`, {
    method: "POST",
    body: JSON.stringify(slot_kind ? { tid, slot_kind } : { tid }),
  });
}

export async function openCanvasNodeChat(
  cid: string,
  nid: string,
): Promise<{ ok: boolean; session_id: string; job_id: string; rev: number }> {
  return canvasFetch(
    `/api/canvas/${encodeURIComponent(cid)}/nodes/${encodeURIComponent(nid)}/open-chat`,
    {
      method: "POST",
      body: "{}",
    },
  );
}

export async function getCanvasStatus(
  cid: string,
): Promise<{ rev: number; updated_at: number; hydrated: Record<string, HydratedNodeState> }> {
  return canvasFetch(`/api/canvas/${encodeURIComponent(cid)}/status`);
}

export async function getCanvasRev(
  cid: string,
): Promise<{ rev: number; updated_at: number }> {
  return canvasFetch(`/api/canvas/${encodeURIComponent(cid)}/rev`);
}

export interface CanvasSessionListItem {
  id: string;
  title?: string;
  updated: string;
  live?: boolean;
  user?: string;
  messages?: number;
}

export async function getCanvasSessions(
  cid: string,
): Promise<{ last_session_id: string | null; items: CanvasSessionListItem[] }> {
  return canvasFetch(`/api/canvas/${encodeURIComponent(cid)}/sessions`);
}
