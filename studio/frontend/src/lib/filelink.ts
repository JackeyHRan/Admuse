import { sampleIdOf } from "@/lib/sample";

const FILE_EXT =
  /\.(zip|rar|7z|mp4|webm|mov|mkv|mp3|wav|ogg|m4a|flac|srt|vtt|csv|tsv|xls|xlsx|doc|docx|ppt|pptx|pdf|txt|log|md|json|ya?ml|toml|ini|env|ts|tsx|js|jsx|mjs|cjs|py|sh|css|scss|sql|png|jpe?g|webp|gif|bmp|html?|xml)$/i;


export function pathToMediaF(t: string): string | null {
  const s = t.trim().replace(/^\.\/+/, "");
  if (!s || s.length > 400 || /\s/.test(s)) return null;
  if (/^(?:https?:|mailto:|tel:|data:|blob:|javascript:|\/\/|#|(?:\/[A-Za-z0-9_-]+)*\/media\?)/i.test(s)) return null;
  if (!FILE_EXT.test(s)) return null;
  if (s.startsWith("/")) return s;
  if (!s.includes("/")) return s.startsWith(".") ? null : s; // 仓库根裸文件名
  return s; // 相对路径：工单相对/工单根相对/仓库相对都可能是 agent cwd 口径，探测定生死
}


export const JOBS_ROOT = "production/jobs/";
/* 分组子目录；legacy = 存储回收归档的会话与工单，只按 id 打开 */
const GROUP_DIRS = new Set(["api", "legacy"]);
export const SESSIONS_ROOT = "production/studio/sessions/";


export function jobsRootBases(): string[] {
  return [JOBS_ROOT]; /* 只探平铺根；分组变体不试（工单相对路径由 jobDirBases 按分组确定） */
}

/** 单个工单目录——分组确定性给出唯一布局（不试探 分组变体）。
    样本名 sample-<id> 的内容在 samples/canvases/<id>/，不跟同名生产工单混 */
export function jobDirBases(job: string, group?: string | null): string[] {
  const sample = sampleIdOf(job);
  if (sample) return [`samples/canvases/${sample}/`];
  const g = group && GROUP_DIRS.has(group) ? `${group}/` : "";
  return [`${JOBS_ROOT}${g}${job}/`];
}

/** 会话 id → 它的工单目录名：新会话（yymmdd-hhmm-x4）加 vk- 前缀；历史 vk- 号位会话同名；
 *  更早的会话（yymmdd-hhmm-12hex）按时间前缀 + 随机段前 4 位折算成同名工单号。 */
export function jobNameOfSid(sid: string): string {
  if (/^\d{6}-\d{4}-[0-9a-f]{4}$/.test(sid)) return `vk-${sid}`;
  const legacy = /^(\d{6})-(\d{4})-([0-9a-f]{12})$/.exec(sid);
  if (legacy) return `vk-${legacy[1]}-${legacy[2]}-${legacy[3].slice(0, 4)}`;
  return /^vk-\d{6}-\d{4}-[0-9a-f]{4}$/.test(sid) ? sid : "";
}

/** 会话工作区探测基址：优先查 work/（过程脚本、报告、切帧等产物），再查会话目录与工单目录 */
export function sessionWorkBases(sid?: string | null, group?: string | null): string[] {
  const s = (sid || "").trim();
  if (!s || s === "new" || s === "null" || s === "undefined") return [];
  const g = group && GROUP_DIRS.has(group) ? `${group}/` : "";
  const out = [`${SESSIONS_ROOT}${g}${s}/work/`, `${SESSIONS_ROOT}${g}${s}/`];
  const job = jobNameOfSid(s);
  if (job) out.push(`${JOBS_ROOT}${g}${job}/`);
  return out;
}

export type PreviewKind = "md" | "html" | "pdf" | "image" | "video" | "audio" | "text";

const KIND_BY_EXT: [RegExp, PreviewKind][] = [
  [/\.md$/i, "md"],
  [/\.html?$/i, "html"],
  [/\.pdf$/i, "pdf"],
  [/\.mp4$|\.webm$|\.mov$|\.mkv$/i, "video"],
  [/\.mp3$|\.wav$|\.ogg$|\.m4a$|\.flac$/i, "audio"],
  [/\.png$|\.jpe?g$|\.webp$|\.gif$|\.bmp$/i, "image"],
  [/\.txt$|\.srt$|\.vtt$|\.csv$|\.tsv$|\.json$|\.ya?ml$|\.xml$|\.log$|\.toml$|\.ini$|\.env$|\.ts$|\.tsx$|\.js$|\.jsx$|\.mjs$|\.cjs$|\.py$|\.sh$|\.css$|\.scss$|\.sql$/i, "text"],
];

/** 浏览器可直开的类型；null = 不能预览（归档/office 等）→ 只给下载链接 */
export function previewKind(f: string): PreviewKind | null {
  for (const [re, k] of KIND_BY_EXT) if (re.test(f)) return k;
  return null;
}
export const isPreviewable = (f: string): boolean => previewKind(f) != null;
