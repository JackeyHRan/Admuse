/* ── 人设库取全量 ────────────────────────────────────────────────
   接口单页上限 200 条且默认按编号升序，人设库已接近 500 份：
   只取第一页时，编号靠后的（也就是最新登记的那批）根本返回不到，
   界面上看着像「新加的人没进库」。这里逐页取完再按编号倒序排，
   最新的人设排在前面。
*/
import { api } from "./api";

export const PERSONA_PAGE = 200;
const PERSONA_CACHE_TTL_MS = 30_000;
const cache = new Map<string, { at: number; rows: any[] }>();
const inFlight = new Map<string, Promise<any[]>>();

export function invalidatePersonasCache(): void {
  cache.clear();
  inFlight.clear();
}

export function newestFirst<T extends { id: string }>(rows: T[]): T[] {
  return [...rows].sort((a, b) => (a.id < b.id ? 1 : a.id > b.id ? -1 : 0));
}

async function fetchPages<T extends { id: string }>(query: string): Promise<T[]> {
  const first = await api<T[]>(`/api/personas?${query}&limit=${PERSONA_PAGE}&offset=0`);
  const firstRows = Array.isArray(first) ? first : [];
  const all: T[] = [...firstRows];
  if (firstRows.length < PERSONA_PAGE) return newestFirst(all);

  for (let offset = PERSONA_PAGE; offset < PERSONA_PAGE * 60; offset += PERSONA_PAGE * 2) {
    const [p1, p2] = await Promise.all([
      api<T[]>(`/api/personas?${query}&limit=${PERSONA_PAGE}&offset=${offset}`),
      api<T[]>(`/api/personas?${query}&limit=${PERSONA_PAGE}&offset=${offset + PERSONA_PAGE}`),
    ]);
    const r1 = Array.isArray(p1) ? p1 : [];
    const r2 = Array.isArray(p2) ? p2 : [];
    all.push(...r1);
    if (r1.length < PERSONA_PAGE) break;
    all.push(...r2);
    if (r2.length < PERSONA_PAGE) break;
  }
  return newestFirst(all);
}

export async function fetchAllPersonas<T extends { id: string }>(
  query = "status=all&view=full_scene",
): Promise<T[]> {
  const hit = cache.get(query);
  if (hit && Date.now() - hit.at < PERSONA_CACHE_TTL_MS) {
    return hit.rows as T[];
  }
  const running = inFlight.get(query);
  if (running) return running as Promise<T[]>;
  const promise = fetchPages<T>(query).then((rows) => {
    cache.set(query, { at: Date.now(), rows });
    return rows;
  }).finally(() => {
    if (inFlight.get(query) === promise) inFlight.delete(query);
  });
  inFlight.set(query, promise);
  return promise;
}
