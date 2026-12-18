import { api, mediaUrl } from "./api";
import { probeFile } from "./fileExist";
import { pathToMediaF, previewKind, type PreviewKind } from "./filelink";
import type { HtmlPreviewSource } from "./htmlPreview";

export type UrlKind = "studio-hash" | "studio-media" | "published-web" | "direct-media" | "external-web";

export interface UrlDescriptor {
  url: string;
  kind: UrlKind;
  host: string;
  displayPath: string;
  titleHint: string;
  badgeLabel: string;
  badgeTone: "default" | "info" | "ok" | "bad" | "warn" | "violet";
  icon: string;
  embeddable: boolean;
  mixedContentBlocked: boolean;
  hashRoute?: string;
  mediaFile?: string;
  mediaKind?: PreviewKind | null;
}

const JOB_HTML_RE = /(?:^|\/)production\/jobs\/(?:api\/)?((?:vk-[\w-]+|J\d+(?:[.-]\w+)?))\/((?:[^/]+\/)*[^/]+\.html?)$/i;

const NO_EMBED_HOSTS: readonly [RegExp, string][] = [
  [/^(?:[\w-]+\.)*douyin\.com$/i, "抖音"],
  [/^(?:[\w-]+\.)*iesdouyin\.com$/i, "抖音"],
  [/^(?:[\w-]+\.)*bilibili\.com$/i, "B站"],
  [/^(?:[\w-]+\.)*b23\.tv$/i, "B站"],
  [/^(?:[\w-]+\.)*weibo\.com$/i, "微博"],
  [/^(?:[\w-]+\.)*xiaohongshu\.com$/i, "小红书"],
  [/^(?:[\w-]+\.)*xhslink\.com$/i, "小红书"],
  [/^(?:[\w-]+\.)*zhihu\.com$/i, "知乎"],
  [/^(?:[\w-]+\.)*baidu\.com$/i, "百度"],
  [/^(?:[\w-]+\.)*toutiao\.com$/i, "头条"],
  [/^(?:[\w-]+\.)*tiktok\.com$/i, "TikTok"],
  [/^(?:[\w-]+\.)*github\.com$/i, "GitHub"],
  [/^(?:[\w-]+\.)*feishu\.cn$/i, "飞书"],
  [/^(?:[\w-]+\.)*docs\.qq\.com$/i, "腾讯文档"],
];

function trimUnbalancedClose(url: string, openCh: string, closeCh: string): string {
  while (url.endsWith(closeCh)) {
    let opens = 0;
    let closes = 0;
    for (let i = 0; i < url.length; i++) {
      if (url[i] === openCh) opens++;
      else if (url[i] === closeCh) closes++;
    }
    if (closes > opens) url = url.slice(0, -1);
    else break;
  }
  return url;
}

export function cleanMatchedUrl(raw: string): string {
  let u = raw.trim();
  for (;;) {
    const before = u;
    u = u.replace(/[.,;:!?*~。，；：！？、”’"“‘'」』】》〉）<>]+$/g, "");
    u = u.replace(/__+$/g, "");
    u = trimUnbalancedClose(u, "(", ")");
    u = trimUnbalancedClose(u, "[", "]");
    u = trimUnbalancedClose(u, "{", "}");
    if (u === before) break;
  }
  return u;
}

/* 已发布静态网页站点：通过 VITE_PUBLISHED_WEB_HOST 配置（逗号分隔），默认无 */
const PUBLISHED_WEB_HOSTS = String((import.meta as any).env?.VITE_PUBLISHED_WEB_HOST || "")
  .split(",").map((h: string) => h.trim().toLowerCase()).filter(Boolean);
function isPublishedWebHost(host: string): boolean {
  return PUBLISHED_WEB_HOSTS.includes(host.toLowerCase());
}

function normalizePublishedWebUrl(parsed: URL, isLocal: boolean): void {
  const pubHost = isPublishedWebHost(parsed.hostname);
  if (pubHost && !isLocal && parsed.protocol === "http:") {
    parsed.protocol = "https:";
  }
  if ((pubHost || /^\/tj5\/.+/i.test(parsed.pathname)) && parsed.pathname !== "/" && !parsed.pathname.endsWith("/")) {
    const lastSeg = parsed.pathname.split("/").filter(Boolean).pop() || "";
    if (!/\.[a-z0-9]{1,8}$/i.test(lastSeg)) {
      parsed.pathname += "/";
    }
  }
}

export function extractStandaloneHttpUrl(raw: string): string | null {
  const s = raw.trim();
  if (!s || s.length > 2000 || /\s/.test(s) || !/^https?:\/\//i.test(s)) return null;
  const cleaned = cleanMatchedUrl(s);
  if (!cleaned || cleaned !== s && s.replace(cleaned, "").trim().length > 2) return null;
  try {
    const u = new URL(cleaned);
    if ((u.protocol !== "http:" && u.protocol !== "https:") || !u.hostname) return null;
    return cleaned;
  } catch {
    return null;
  }
}

export function extractJobHtmlRef(path: string): { job: string; relFile: string } | null {
  const m = JOB_HTML_RE.exec(path.trim());
  return m ? { job: m[1], relFile: m[2] } : null;
}

export function extractJobFromHtmlPath(path: string): string | null {
  return extractJobHtmlRef(path)?.job ?? null;
}

function decodeHtmlEntities(s: string): string {
  return s
    .replace(/&nbsp;/gi, " ")
    .replace(/&amp;/gi, "&")
    .replace(/&lt;/gi, "<")
    .replace(/&gt;/gi, ">")
    .replace(/&quot;/gi, '"')
    .replace(/&#39;/gi, "'");
}

export function extractHtmlTitle(html: string): string | null {
  if (!html) return null;
  const pick = (raw: string): string | null => {
    const plain = decodeHtmlEntities(raw.replace(/<[^>]+>/g, " ")).replace(/\s+/g, " ").trim();
    if (!plain || /^(?:document|untitled|index)$/i.test(plain)) return null;
    return plain.length > 60 ? `${plain.slice(0, 57).trimEnd()}…` : plain;
  };
  const titleMatch = /<title\b[^>]*>([\s\S]*?)<\/title>/i.exec(html);
  const t1 = titleMatch ? pick(titleMatch[1]) : null;
  if (t1) return t1;
  const h1Match = /<h1\b[^>]*>([\s\S]*?)<\/h1>/i.exec(html);
  return h1Match ? pick(h1Match[1]) : null;
}

function hashRouteLabel(hash: string): { badge: string; hint: string } {
  const clean = hash.replace(/^#/, "");
  if (clean.startsWith("/jobs/")) {
    const id = decodeURIComponent(clean.slice(6).split(/[/?#]/)[0] || "");
    return { badge: "工单详情", hint: id ? `工单 ${id}` : "工单详情" };
  }
  if (/^\/jobs(?:[?#]|$)/.test(clean)) return { badge: "工单列表", hint: "工单列表" };
  if (clean.startsWith("/chat/")) {
    const id = decodeURIComponent(clean.slice(6).split(/[/?#]/)[0] || "");
    return { badge: "对话会话", hint: id ? `会话 ${id}` : "对话会话" };
  }
  if (clean.startsWith("/samples")) return { badge: "样本库", hint: "样本库" };
  return { badge: "站内页面", hint: clean || "#/" };
}

function pathnameHint(pathname: string, fallbackHost: string): string {
  const segs = pathname.split("/").filter(Boolean);
  if (!segs.length) return fallbackHost || "网页链接";
  const last = decodeSafe(segs[segs.length - 1]);
  if (/^(?:index|main|default)\.html?$/i.test(last) && segs.length >= 2) {
    return decodeSafe(segs[segs.length - 2]) || last;
  }
  return last || fallbackHost || "网页链接";
}

function decodeSafe(s: string): string {
  try { return decodeURIComponent(s); } catch { return s; }
}

function directMediaKind(pathname: string): PreviewKind | null {
  if (/\.svg$/i.test(pathname)) return "image";
  const k = previewKind(pathname);
  if (k === "video" || k === "image" || k === "audio" || k === "pdf") return k;
  return null;
}

function mediaIconFor(kind: PreviewKind | null | undefined, fallback = "doc"): string {
  if (kind === "video") return "video";
  if (kind === "image") return "image";
  if (kind === "audio") return "music";
  if (kind === "html") return "globe";
  return fallback;
}

export function classifyUrl(rawUrl: string, currentOrigin?: string): UrlDescriptor {
  const raw = rawUrl.trim();
  const siteOrigin = currentOrigin ?? (typeof window !== "undefined" ? window.location.origin : "http://localhost");
  const siteHost = (() => { try { return new URL(siteOrigin).host; } catch { return ""; } })();
  const siteProto = typeof window !== "undefined" ? window.location.protocol : "http:";

  if (raw.startsWith("#/")) {
    const { badge, hint } = hashRouteLabel(raw);
    return {
      url: raw, kind: "studio-hash", host: siteHost, displayPath: raw,
      titleHint: hint, badgeLabel: badge, badgeTone: "info", icon: "layers",
      embeddable: false, mixedContentBlocked: false, hashRoute: raw,
    };
  }

  let parsed: URL;
  try {
    parsed = new URL(raw, siteOrigin);
  } catch {
    return {
      url: raw, kind: "external-web", host: "", displayPath: raw,
      titleHint: raw.slice(0, 48) || "外部链接", badgeLabel: "外部链接", badgeTone: "default",
      icon: "link", embeddable: false, mixedContentBlocked: false,
    };
  }

  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    return {
      url: raw, kind: "external-web", host: parsed.host, displayPath: raw,
      titleHint: raw.slice(0, 48), badgeLabel: "外部链接", badgeTone: "default",
      icon: "link", embeddable: false, mixedContentBlocked: false,
    };
  }

  const host = parsed.hostname;
  const isLocal = host === "localhost" || host === "127.0.0.1" || host === "::1" || host === "[::1]";
  if (parsed.origin !== siteOrigin) {
    normalizePublishedWebUrl(parsed, isLocal);
  }
  const displayPath = `${parsed.host}${parsed.pathname}${parsed.search}${parsed.hash}`.replace(/\/$/, "") || parsed.host;
  const mixedContentBlocked = siteProto === "https:" && parsed.protocol === "http:" && !isLocal;

  if (parsed.origin === siteOrigin) {
    if (parsed.hash.startsWith("#/")) {
      const { badge, hint } = hashRouteLabel(parsed.hash);
      return {
        url: parsed.href, kind: "studio-hash", host: parsed.host, displayPath: parsed.hash,
        titleHint: hint, badgeLabel: badge, badgeTone: "info", icon: "layers",
        embeddable: false, mixedContentBlocked: false, hashRoute: parsed.hash,
      };
    }
    if (/(?:^|\/)media$/.test(parsed.pathname) && parsed.searchParams.has("f")) {
      const mediaFile = parsed.searchParams.get("f") || "";
      const mk = previewKind(mediaFile);
      const signed = parsed.searchParams.has("sig") || parsed.searchParams.has("expires");
      return {
        url: raw.startsWith("/") ? `${parsed.pathname}${parsed.search}${parsed.hash}` : parsed.href,
        kind: "studio-media",
        host: parsed.host,
        displayPath: mediaFile || parsed.pathname,
        titleHint: mediaFile.split("/").pop() || "站内媒体",
        badgeLabel: signed ? "限时链接" : "站内文件",
        badgeTone: "info",
        icon: mediaIconFor(mk, "doc"),
        embeddable: mk != null,
        mixedContentBlocked: false,
        mediaFile,
        mediaKind: mk,
      };
    }
    /* 同源非媒体/非 hash 路由禁止 iframe 自嵌套 */
    return {
      url: parsed.href, kind: "external-web", host: parsed.host, displayPath,
      titleHint: pathnameHint(parsed.pathname, parsed.host),
      badgeLabel: "站内链接", badgeTone: "default", icon: "link",
      embeddable: false, mixedContentBlocked: false,
    };
  }

  /* 先判定已发布静态网页站点，避免落入通用外链分类 */
  const isPublishedHost = isPublishedWebHost(host);
  const isPublishedPath = /^\/mobj\/[^/]+\.html?$/i.test(parsed.pathname)
    || /^\/tj5(?:\/|$)/i.test(parsed.pathname)
    || /\.html?$/i.test(parsed.pathname);

  if (isPublishedHost || isPublishedPath) {
    return {
      url: parsed.href, kind: "published-web", host: parsed.host, displayPath,
      titleHint: pathnameHint(parsed.pathname, parsed.host),
      badgeLabel: "已发布网页", badgeTone: "ok", icon: "globe",
      embeddable: true, mixedContentBlocked,
    };
  }

  const mk = directMediaKind(parsed.pathname);
  if (mk) {
    const labelMap: Record<string, string> = { video: "视频链接", image: "图片链接", audio: "音频链接", pdf: "PDF 文档" };
    return {
      url: parsed.href, kind: "direct-media", host: parsed.host, displayPath,
      titleHint: pathnameHint(parsed.pathname, parsed.host),
      badgeLabel: labelMap[mk] || "媒体链接", badgeTone: "info", icon: mediaIconFor(mk),
      embeddable: true, mixedContentBlocked, mediaKind: mk,
    };
  }

  for (const [re, platform] of NO_EMBED_HOSTS) {
    if (re.test(host)) {
      return {
        url: parsed.href, kind: "external-web", host: parsed.host, displayPath,
        titleHint: pathnameHint(parsed.pathname, platform),
        badgeLabel: platform, badgeTone: "default", icon: "link",
        embeddable: false, mixedContentBlocked,
      };
    }
  }

  return {
    url: parsed.href, kind: "external-web", host: parsed.host, displayPath,
    titleHint: pathnameHint(parsed.pathname, parsed.host),
    badgeLabel: "外部网页", badgeTone: "info", icon: "globe",
    embeddable: true, mixedContentBlocked,
  };
}

function stripFencedCodeBlocks(markdownText: string): string {
  const lines = markdownText.split(/\r?\n/);
  const out: string[] = [];
  let fence = "";
  for (const ln of lines) {
    const m = /^\s*(```+|~~~+)/.exec(ln);
    if (m) {
      if (!fence) fence = m[1][0];
      else if (ln.trim().startsWith(fence.repeat(3))) fence = "";
      out.push("");
      continue;
    }
    if (!fence) out.push(ln);
    else out.push("");
  }
  return out.join("\n");
}

function linkDedupKey(raw: string): string {
  const t = raw.trim();
  if (t.startsWith("#/")) return t;
  try {
    const base = typeof window !== "undefined" ? window.location.origin : "http://localhost";
    const cleaned = /^https?:\/\//i.test(t) ? cleanMatchedUrl(t) : t;
    const u = new URL(cleaned, base);
    u.hostname = u.hostname.toLowerCase();
    const isLocal = u.hostname === "localhost" || u.hostname === "127.0.0.1" || u.hostname === "::1" || u.hostname === "[::1]";
    normalizePublishedWebUrl(u, isLocal);
    if (isPublishedWebHost(u.hostname) || /^\/(?:mobj|tj5)\//i.test(u.pathname)) {
      u.pathname = u.pathname.replace(/\/(?:index|main|default)\.html?$/i, "/");
    }
    return u.href;
  } catch {
    return t;
  }
}

export function extractMessageLinks(markdownText: string): { url: string; label: string }[] {
  if (!markdownText) return [];
  const plain = stripFencedCodeBlocks(markdownText);
  const found: { url: string; label: string }[] = [];
  const keyToIdx = new Map<string, number>();

  const push = (rawUrl: string, rawLabel: string) => {
    const trimmed = rawUrl.trim();
    if (!trimmed) return;
    let url = trimmed;
    if (/^https?:\/\//i.test(url)) {
      url = cleanMatchedUrl(url);
      if (!url || /\s/.test(url)) return;
      const desc = classifyUrl(url);
      if (desc.kind === "published-web") url = desc.url;
    }
    if (!url || /\s/.test(url)) return;
    if (!/^(?:https?:\/\/|#\/|(?:\/[A-Za-z0-9_-]+)*\/media\?)/i.test(url)) return;
    const key = linkDedupKey(url);
    const cleanLabel = rawLabel.replace(/[*`~]+|__+/g, "").trim();
    const meaningfulLabel = cleanLabel && !/^https?:\/\//i.test(cleanLabel) && cleanLabel !== url ? cleanLabel : "";
    const idx = keyToIdx.get(key);
    if (idx == null) {
      keyToIdx.set(key, found.length);
      found.push({ url, label: meaningfulLabel || url });
    } else if (meaningfulLabel && (!found[idx].label || found[idx].label === found[idx].url || /^https?:\/\//i.test(found[idx].label))) {
      found[idx].label = meaningfulLabel;
    }
  };

  let scratch = plain;

  /* 1) Markdown 显式链接 [label](href)（跳过图片 ![alt](url)） */
  scratch = scratch.replace(/(!?)\[([^\]\n]+)\]\(((?:[^()\s]+|\([^()\s]*\))+)(?:\s+"[^"]*")?\)/g, (_m, bang: string, label: string, href: string) => {
    if (!bang) push(href, label);
    return " ";
  });

  /* 2) 尖括号自动链接 <https://...> */
  scratch = scratch.replace(/<(https?:\/\/[^>\s]+)>/gi, (_m, href: string) => {
    push(href, "");
    return " ";
  });

  /* 3) 行内代码反引号中的 URL 或站内路由 `https://...` / `#/...` */
  scratch = scratch.replace(/`([^`\n]+)`/g, (_m, code: string) => {
    const u = extractStandaloneHttpUrl(code);
    if (u) {
      push(u, "");
      return " ";
    }
    const c = code.trim();
    if (/^#\/[^\s]+$/.test(c)) {
      push(c, "");
      return " ";
    }
    if (/^(?:\/[A-Za-z0-9_-]+)*\/media\?[^\s]+$/i.test(c)) {
      push(c, "");
      return " ";
    }
    return " ";
  });

  /* 4) 正文裸 URL */
  for (const m of scratch.matchAll(/https?:\/\/[^\s<>"'`*\u2010-\u2027\u2030-\u205e\u3000-\u303f\u4e00-\u9fff\uff00-\uffef]+/gi)) {
    let raw = m[0];
    const start = m.index ?? 0;
    if (start > 0 && scratch[start - 1] === "_" && raw.endsWith("_")) {
      raw = raw.replace(/_+$/, "");
    }
    push(raw, "");
  }

  return found;
}

const REPO_PREFIX_RE = /\/((?:production|samples|learning|assets|data|\.muse|docs)\/.+)$/;
const WRITABLE_REPO_PATH_RE = /^(?:production\/(?:studio\/sessions\/[^/]+(?:\/[^/]+)?\/work|jobs)|samples|learning)\//;

export function normalizeRepoRelPath(raw: string): string {
  let s = raw.trim().replace(/^(['"])(.*)\1$/, "$2").trim();
  if (s.startsWith("/")) {
    const m = REPO_PREFIX_RE.exec(s);
    if (m) s = m[1];
  }
  return s.replace(/^\.\/+/, "");
}

export function extractMessageHtmlPaths(markdownText: string): string[] {
  if (!markdownText) return [];
  const out: string[] = [];
  const seen = new Set<string>();
  const push = (raw: string) => {
    const norm = normalizeRepoRelPath(raw);
    const f = pathToMediaF(norm);
    if (!f || !/\.html?$/i.test(f) || seen.has(f)) return;
    seen.add(f);
    out.push(f);
  };

  /* 0) 单行围栏代码块中的独立 HTML 路径 */
  for (const m of markdownText.matchAll(/^\s*(?:```+|~~~+)[^\n]*\n([^\n]+)\n\s*(?:```+|~~~+)\s*$/gm)) {
    push(m[1]);
    if (out.length >= 6) return out;
  }

  const plain = stripFencedCodeBlocks(markdownText);
  let scratch = plain;

  /* 1) Markdown 显式链接 [label](path.html)（跳过图片） */
  scratch = scratch.replace(/(!?)\[([^\]\n]+)\]\(((?:[^()\s]+|\([^()\s]*\))+)(?:\s+"[^"]*")?\)/g, (_m, bang: string, _label: string, href: string) => {
    if (!bang) push(href);
    return " ";
  });

  /* 2) 行内代码反引号中的 HTML 路径 */
  scratch = scratch.replace(/`([^`\n]+)`/g, (_m, code: string) => {
    push(code);
    return " ";
  });

  /* 3) 正文裸露的仓内 HTML 路径 */
  for (const m of scratch.matchAll(/(?:production|samples|learning|assets|docs)\/[^\s<>"'`*~，。；：！？）》】()[\]]+?\.html?/gi)) {
    push(m[0]);
    if (out.length >= 6) break;
  }

  return out.slice(0, 6);
}

/** 面向缺少后端 files 列表的历史 bash 事件，仅提取明确的写目标仓内路径 */
export function extractBashWrittenPaths(command: string): [string, string][] {
  if (!command) return [];
  const out: [string, string][] = [];
  const seen = new Set<string>();
  const push = (raw?: string) => {
    if (!raw) return;
    const norm = normalizeRepoRelPath(raw);
    if (!norm || norm.includes("$") || norm.includes("*") || norm.includes("?")) return;
    if (!WRITABLE_REPO_PATH_RE.test(norm)) return;
    if (/(?:^|\/)(?:\.vk|previews)\/|\/\.[^/]+$/.test(norm)) return;
    const f = pathToMediaF(norm);
    if (!f || seen.has(f)) return;
    seen.add(f);
    out.push([f, "write"]);
  };

  for (const m of command.matchAll(/(?:^|[\s;|&])(?:1?>>?|>>?|&>>?|\|\s*tee(?:\s+-a)?)\s+(?:"([^"\n]+)"|'([^'\n]+)'|([^\s;|&><"'`]+))/g)) {
    push(m[1] || m[2] || m[3]);
  }
  for (const m of command.matchAll(/(?:^|\s)(?:-o|--out|--output)(?:=|\s+)(?:"([^"\n]+)"|'([^'\n]+)'|([^\s;|&><"'`]+))/g)) {
    push(m[1] || m[2] || m[3]);
  }
  for (const m of command.matchAll(/open\(\s*(?:Path\(\s*)?['"]([^'"\n]+)['"][^\n)]*,\s*['"][wa][^'"]*['"]/g)) {
    push(m[1]);
  }
  for (const m of command.matchAll(/\.(?:write_text|write_bytes|savefig|to_csv|to_html|to_json|to_excel)\(\s*(?:Path\(\s*)?['"]([^'"\n]+)['"]/g)) {
    push(m[1]);
  }
  for (const m of command.matchAll(/\b(?:cp|mv)\b(?:\s+-[A-Za-z0-9]+)*\s+(?:"[^"\n]+"|'[^'\n]+'|\S+)\s+(?:"([^"\n]+)"|'([^'\n]+)'|([^\s;|&><"'`]+))/g)) {
    push(m[1] || m[2] || m[3]);
  }
  return out;
}

/** 统一拉取站内/jobs HTML 静态预览源：命中工单时优先走 /api/jobs/{job}/html-preview 拿签名 baseUrl，
    保证内嵌 preview 在严格 CSP 下同样可加载本单配套 CSS / 图片 / 字体资源 */
export async function loadLocalHtmlSource(opts: {
  filePath?: string;
  directUrl?: string;
  jobBases?: string[];
  signal?: AbortSignal;
}): Promise<{ content: string; baseUrl?: string; resolvedPath: string; mtime: number | null }> {
  const rawPath = (opts.filePath || "").trim();
  const normRaw = rawPath ? normalizeRepoRelPath(rawPath) : "";
  let resolvedPath = normRaw;
  if (
    normRaw
    && opts.jobBases?.length
    && !normRaw.startsWith("/")
    && !/^(?:production|samples|learning|assets|data|\.muse|docs)\//.test(normRaw)
  ) {
    const hit = await probeFile(normRaw, opts.jobBases);
    if (hit) resolvedPath = normalizeRepoRelPath(hit);
  }
  if (opts.signal?.aborted) throw new DOMException("Aborted", "AbortError");

  const ref = resolvedPath ? extractJobHtmlRef(resolvedPath) : null;
  if (ref) {
    try {
      const q = ref.relFile ? `?file=${encodeURIComponent(ref.relFile)}` : "";
      const data = await api<HtmlPreviewSource>(
        `/api/jobs/${encodeURIComponent(ref.job)}/html-preview${q}`,
        { signal: opts.signal },
      );
      return {
        content: data.content,
        baseUrl: data.base_url,
        resolvedPath: data.path ? normalizeRepoRelPath(data.path) : resolvedPath,
        mtime: null,
      };
    } catch {
      if (opts.signal?.aborted) throw new DOMException("Aborted", "AbortError");
      /* 非法或非工单根路径回退直读静态文件内容 */
    }
  }

  const fetchUrl = opts.directUrl || (resolvedPath ? mediaUrl(resolvedPath, String(Date.now())) : "");
  if (!fetchUrl) throw new Error("缺少可读的 HTML 地址");
  const res = await fetch(fetchUrl, { cache: "no-store", signal: opts.signal });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  const lastModified = Date.parse(res.headers.get("last-modified") || "");
  return {
    content: await res.text(),
    resolvedPath,
    mtime: Number.isFinite(lastModified) ? Math.floor(lastModified / 1000) : null,
  };
}

export type TurnFileCategory = "web" | "key" | "media" | "process";

const BATCH_LOW_DIR_RE = /(?:^|\/)(?:frames|keyframes|thumbs|thumbnails|grids|contact_sheet|sprites|slices|segments|chunks|tmp|temp|cache|\.qc|node_modules|vendor|dist|build)\//i;
const WEB_SUB_DIR_RE = /(?:^|\/)(?:static|css|js|fonts|icons)\//i;
const DESIGN_DOC_RE = /(?:^|\/)(?:DESIGN\.md|工单\.md)$/i;
const TOP_CANVAS_PY_RE = /^(?:production\/jobs\/(?:api\/)?(?:vk-[\w-]+|J\d+(?:[.-]\w+)?)|samples\/canvases\/[^/]+)\/[^/]+\.py$/i;
const KEY_DOC_EXT_RE = /\.(?:md|pdf|csv|tsv|xlsx?|docx?|pptx?|zip)$/i;
const AV_EXT_RE = /\.(?:mp4|webm|mov|mkv|mp3|wav|m4a|flac|ogg)$/i;
const MAIN_IMG_EXT_RE = /\.(?:png|jpe?g|webp|gif)$/i;

/** 本轮改动文件智能分级：默认只外露网页 / 关键设计画布文档 / 主素材（至多 6 项），过程脚本与附属资源收起 */
export function partitionTurnFiles(files: [string, string][]): {
  primary: [string, string][];
  rest: [string, string][];
  kindOf: Record<string, TurnFileCategory>;
} {
  if (!files.length) return { primary: [], rest: [], kindOf: {} };
  const hasHtml = files.some(([p]) => /\.html?$/i.test(p));
  type Ranked = { item: [string, string]; cat: TurnFileCategory; pri: number; isImg: boolean; idx: number };
  const ranked: Ranked[] = files.map((item, idx) => {
    const p = item[0];
    const base = (p.split("/").pop() || p).toLowerCase();
    const isBatchLow = BATCH_LOW_DIR_RE.test(p);
    const isWebAsset = WEB_SUB_DIR_RE.test(p)
      || (hasHtml && /(?:^|\/)(?:assets|images|img)\//i.test(p) && !/\.(?:mp4|webm|mov|mkv)$/i.test(p));
    const isLow = isBatchLow || isWebAsset;

    if (/\.html?$/i.test(base)) {
      const isIndex = base === "index.html" || base === "index.htm";
      return { item, cat: "web", pri: isIndex ? 0 : isLow ? 2 : 1, isImg: false, idx };
    }
    if (DESIGN_DOC_RE.test(p)) return { item, cat: "key", pri: 10, isImg: false, idx };
    if (TOP_CANVAS_PY_RE.test(p)) return { item, cat: "key", pri: 11, isImg: false, idx };
    if (!isLow && KEY_DOC_EXT_RE.test(base)) return { item, cat: "key", pri: 12, isImg: false, idx };
    if (!isBatchLow && AV_EXT_RE.test(base)) return { item, cat: "media", pri: 20, isImg: false, idx };
    if (!isLow && MAIN_IMG_EXT_RE.test(base)) return { item, cat: "media", pri: 21, isImg: true, idx };
    return { item, cat: "process", pri: isLow ? 40 : 30, isImg: false, idx };
  });

  ranked.sort((a, b) => (a.pri - b.pri) || (a.idx - b.idx));
  const kindOf: Record<string, TurnFileCategory> = {};
  for (const r of ranked) kindOf[r.item[0]] = r.cat;

  const primary: [string, string][] = [];
  const rest: [string, string][] = [];
  let imgCount = 0;
  for (const r of ranked) {
    if (r.cat !== "process" && primary.length < 6) {
      if (r.isImg) {
        if (imgCount < 3) {
          imgCount++;
          primary.push(r.item);
          continue;
        }
      } else {
        primary.push(r.item);
        continue;
      }
    }
    rest.push(r.item);
  }

  /* 纯代码/数据调试轮次（无任何 web/key/media）：保底显前 4 个文件，其余全部收起 */
  if (!primary.length) {
    primary.push(...rest.splice(0, 4));
  }
  return { primary, rest, kindOf };
}
