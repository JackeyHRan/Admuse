/* 会话置顶：纯本浏览器的列表偏好，只存 localStorage，不进会话元数据、不同步服务端，
   也不区分用户（同一浏览器看到的就是同一份置顶）。存的是会话 id 数组，顺序即置顶顺序
   （最新置顶的在最前，与置顶区展示顺序一致）。 */
const KEY = "studio.sessions.pinned";

export function readPinned(): string[] {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) || "[]");
    return Array.isArray(raw) ? raw.filter((x): x is string => typeof x === "string") : [];
  } catch {
    return [];
  }
}

export function writePinned(ids: string[]): void {
  try {
    if (ids.length) localStorage.setItem(KEY, JSON.stringify(ids));
    else localStorage.removeItem(KEY);
  } catch { /* 隐私模式写不进去：本次会话内仍可用，只是不落盘 */ }
}

/** 切换一条会话的置顶，返回新的置顶 id 列表（新置顶排最前） */
export function nextPinned(ids: string[], sid: string): string[] {
  return ids.includes(sid) ? ids.filter((x) => x !== sid) : [sid, ...ids];
}

/** 置顶会话排到最前（按置顶顺序），其余保持接口给的顺序；顺带把 pinned 标成派生值 */
export function orderByPinned<T extends { id: string; pinned?: boolean }>(rows: T[], pinned: string[]): T[] {
  const rank = new Map(pinned.map((sid, i) => [sid, i]));
  const head = rows
    .filter((r) => rank.has(r.id))
    .sort((a, b) => (rank.get(a.id) as number) - (rank.get(b.id) as number));
  const tail = rows.filter((r) => !rank.has(r.id));
  return [...head, ...tail].map((r) => ({ ...r, pinned: rank.has(r.id) }));
}
