import { apiUrl, mediaUrl } from "./api";

const TTL_OK = 10 * 60_000;     /* 存在：仓库文件追加式命名，长缓存 */
const TTL_MISS = 2 * 60_000;    /* 不存在：短——agent 可能稍后才写出该文件，重渲染可再探 */
const LIMIT = 8;
const MAX_CACHE = 4000;
const REPO_ROOTED_RE = /^(?:\/|(?:production|samples|learning|assets|data|\.muse|docs)\/)/;

type Entry = { ok: string | null; at: number };
const cache = new Map<string, Entry>();
const inflight = new Map<string, Promise<string | null>>();
let running = 0;
const waiters: (() => void)[] = [];

function withLimit<T>(fn: () => Promise<T>): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const run = () => {
      running++;
      fn().then(
        (v) => { running--; waiters.shift()?.(); resolve(v); },
        (e) => { running--; waiters.shift()?.(); reject(e); },
      );
    };
    if (running < LIMIT) run(); else waiters.push(run);
  });
}

async function probeOne(f: string): Promise<boolean> {
  try {
    const r = await fetch(mediaUrl(f), { method: "GET", cache: "no-store", headers: { Range: "bytes=0-0" } });
    return r.status === 206 || r.status === 200;
  } catch {
    return false; /* 网络错误按不存在处理（不缓存，下次重探） */
  }
}


export function probeFile(f: string, bases: string[] = []): Promise<string | null> {
  const effectiveBases = REPO_ROOTED_RE.test(f) ? [] : bases;
  const key = f.startsWith("/") || effectiveBases.length === 0 ? f : `${f}\0${effectiveBases.join("\0")}`;
  const now = Date.now();
  const hit = cache.get(key);
  if (hit && now - hit.at < (hit.ok ? TTL_OK : TTL_MISS)) return Promise.resolve(hit.ok);
  const fly = inflight.get(key);
  if (fly) return fly;
  if (cache.size > MAX_CACHE) cache.clear(); /* 兜底防膨胀（会话路径量级其实远不到） */
  const cands = f.startsWith("/") || effectiveBases.length === 0 ? [f] : [f, ...effectiveBases.map((b) => b + f)];
  const p = withLimit(async () => {
    try {
      const qs = new URLSearchParams({ f });
      if (effectiveBases.length) qs.set("bases", effectiveBases.join("\n"));
      const r = await fetch(apiUrl(`/api/file-probe?${qs.toString()}`), { method: "GET", cache: "no-store" });
      if (r.ok) {
        const d = (await r.json()) as { hit?: string | null };
        const matched = typeof d?.hit === "string" && d.hit ? d.hit : null;
        cache.set(key, { ok: matched, at: Date.now() });
        return matched;
      }
      if (r.status !== 404) {
        cache.set(key, { ok: null, at: Date.now() });
        return null;
      }
    } catch {
      return null; /* 网络错误按不存在处理（不缓存，下次重探） */
    }
    for (let i = 0; i < cands.length; i++) {
      if (await probeOne(cands[i])) {
        cache.set(key, { ok: cands[i], at: Date.now() });
        return cands[i];
      }
    }
    cache.set(key, { ok: null, at: Date.now() });
    return null;
  });
  inflight.set(key, p);
  p.then(() => inflight.delete(key), () => inflight.delete(key));
  return p;
}
