import React, { useEffect, useMemo, useRef, useState } from "react";
import { Marked } from "marked";
import DOMPurify from "dompurify";
import { mediaUrl } from "@/lib/api";
import {
  focusCanvasNode,
  getCanvasNodeIndexSnapshot,
  getCtxCanvasSnapshot,
  useCanvasNodeMetaSig,
  type CanvasNodeIndexEntry,
} from "@/lib/assistantBus";
import { hashPath } from "@/components/ui";
import { pathToMediaF, previewKind } from "@/lib/filelink";
import { probeFile } from "@/lib/fileExist";
import { classifyUrl, cleanMatchedUrl, extractStandaloneHttpUrl } from "@/lib/deliverables";

const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
/* 正文转义：与 marked 一致，不重复转义已有的实体（&amp; / &#123;），否则用户会看到字面的 &amp; */
const escText = (s: string) => s.replace(/&(?!#?\w+;)/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");


function fileAnchor(f: string, text: string): string {
  const prev = previewKind(f) != null;
  const cls = prev ? "md-file md-file-prev" : "md-file md-file-dl";
  const title = prev ? "点击右侧栏打开" : "点击直接下载";
  const data = prev ? ` data-file="${esc(f)}"` : "";
  return `<a class="${cls}" href="${esc(mediaUrl(f))}"${data} title="${title}">${esc(text)}</a>`;
}

/* agent 常把带签名的站内媒体地址直接贴成纯文本（/media?f=<百分号编码>&expires=…&sig=…），
   一整串没有空格的字符会把对话列撑出横向滚动 → 折成按文件名显示的胶囊。 */
const BARE_MEDIA = /\/media\?f=[^\s<>"'`()\[\]，。；：！？、）】」』]+/gi;
const CANVAS_NODE_TOKEN = /@节点[:：]\s*([A-Za-z0-9](?:[A-Za-z0-9_.:-]{0,62}[A-Za-z0-9_-])?)/g;
const CANVAS_NODE_EXACT = /^@节点[:：]\s*([A-Za-z0-9](?:[A-Za-z0-9_.:-]{0,62}[A-Za-z0-9_-])?)$/;
const INLINE_TOKEN_RE = /\/media\?f=[^\s<>"'`()\[\]，。；：！？、）】」』]+|@节点[:：]\s*[A-Za-z0-9](?:[A-Za-z0-9_.:-]{0,62}[A-Za-z0-9_-])?/gi;

function extractCanvasNodeRefIds(text: string): string[] {
  if (!text || !text.includes("@节点")) return [];
  const out: string[] = [];
  for (const m of text.matchAll(CANVAS_NODE_TOKEN)) {
    const id = m[1].replace(/[.:]+$/, "");
    if (id && !out.includes(id)) out.push(id);
  }
  return out;
}

const CANVAS_TYPE_SHORT: Record<string, string> = {
  image: "图片",
  video: "分镜",
  audio: "音频",
  imported_film: "成片",
  smart_film: "智能成片",
  section: "分区",
};

function mediaChip(url: string): string {
  const desc = classifyUrl(url);
  const label = (desc.mediaFile || "").split("/").filter(Boolean).pop() || desc.titleHint || "预览";
  return `<a class="md-url md-url-code" href="${esc(url)}" data-url="${esc(url)}" target="_blank" rel="noreferrer" title="${esc(desc.displayPath || url)}">${esc(label)}</a>`;
}

function canvasNodeChip(id: string, nodeIndex?: Record<string, CanvasNodeIndexEntry>): string {
  const entry = nodeIndex?.[id];
  const typeTag = entry?.type ? CANVAS_TYPE_SHORT[entry.type] || "" : "";
  const label = entry?.title
    ? typeTag
      ? `${entry.title} · ${typeTag}`
      : entry.title
    : `@节点:${id}`;
  const tip = entry?.title ? `点击定位画布节点：${entry.title} (${id})` : `点击定位画布节点 ${id}`;
  return `<a class="md-canvas-node" href="#canvas-node:${esc(id)}" data-canvas-node="${esc(id)}" title="${esc(tip)}">${esc(label)}</a>`;
}

/* 只改写纯文本里的裸媒体链接与 @节点:<id> 令牌：链接文案与代码各自有渲染器 */
function linkifyInlineTokens(raw: string, nodeIndex?: Record<string, CanvasNodeIndexEntry>): string {
  let out = "";
  let last = 0;
  for (const m of raw.matchAll(INLINE_TOKEN_RE)) {
    const token = m[0];
    const start = m.index!;
    if (token.startsWith("@节点")) {
      const idMatch = token.match(CANVAS_NODE_EXACT);
      if (idMatch) {
        out += escText(raw.slice(last, start)) + canvasNodeChip(idMatch[1], nodeIndex);
        last = start + token.length;
      }
      continue;
    }
    const url = token.replace(/[.,;:!?]+$/, "");
    out += escText(raw.slice(last, start)) + mediaChip(url);
    last = start + url.length;
  }
  return out + escText(raw.slice(last));
}

/* marked v18 的 renderer 只认实例/全局配置（parse 传 options.renderer 会内部报错），
   而链接与否依赖本实例的探测状态 → 每次构建新 Marked 实例 */
function makeParser(
  resolved: Record<string, string | null>,
  nodeIndex?: Record<string, CanvasNodeIndexEntry>,
): Marked {
  let inLink = false; // 链接文案里不再折叠，避免 <a> 套 <a>
  return new Marked({
    gfm: true,
    breaks: true, // chat 口径：单换行即换行
    renderer: {

      // 覆盖显式 [text](url) 与 GFM 裸链接 autolink；支持相对文件路径探测与站内链接识别
      link({ href, title, tokens }) {
        inLink = true;
        const text = this.parser.parseInline(tokens);
        inLink = false;
        const rawHref = (href || "").trim();
        const t = title ? ` title="${esc(title)}"` : "";
        const f = pathToMediaF(rawHref);
        if (f != null && resolved[f] != null) {
          const rf = resolved[f]!;
          const prev = previewKind(rf) != null;
          const cls = prev ? "md-file md-file-prev" : "md-file md-file-dl";
          const data = prev ? ` data-file="${esc(rf)}"` : "";
          const tip = title ? esc(title) : prev ? "点击右侧栏打开" : "点击直接下载";
          return `<a class="${cls}" href="${esc(mediaUrl(rf))}"${data} title="${tip}">${text}</a>`;
        }
        if (rawHref.startsWith("#/")) {
          return `<a class="md-hash-link" href="${esc(rawHref)}"${t}>${text}</a>`;
        }
        if (/^(?:https?:\/\/|(?:\/[A-Za-z0-9_-]+)*\/media\?)/i.test(rawHref)) {
          let finalHref = rawHref;
          if (/^https?:\/\//i.test(rawHref)) {
            const cleaned = cleanMatchedUrl(rawHref);
            if (cleaned) {
              const desc = classifyUrl(cleaned);
              finalHref = desc.kind === "published-web" ? desc.url : cleaned;
            }
          }
          return `<a class="md-ext-link" href="${esc(finalHref)}" data-url="${esc(finalHref)}"${t} target="_blank" rel="noreferrer">${text}</a>`;
        }
        return `<a href="${esc(rawHref)}"${t} target="_blank" rel="noreferrer">${text}</a>`;
      },
      // 围栏代码块 → 带语言标签 + 复制按钮的卡片（点击经容器事件委托处理）；
      // 整块为单行文件路径且探测存在，或为独立 HTTP(S) 链接时转可点击预览链接
      code({ text, lang }) {
        const language = (lang || "").split(/\s+/)[0];
        const f = pathToMediaF(text);
        const u = f == null ? extractStandaloneHttpUrl(text) : null;
        const inner = f != null && resolved[f] != null
          ? fileAnchor(resolved[f]!, text.trim())
          : u != null
            ? `<a class="md-url md-url-code" href="${esc(u)}" data-url="${esc(u)}" target="_blank" rel="noreferrer" title="点击预览或打开链接">${esc(text.trim())}</a>`
            : esc(text);
        const isLinkCard = (f != null && resolved[f] != null) || u != null;
        return (
          `<div class="md-code">` +
          `<div class="md-code-head"><span>${esc(language || (u ? "link" : "code"))}</span>` +
          `<button type="button" data-copy>复制</button></div>` +
          `<pre class="${isLinkCard ? "md-code-path" : ""}"><code>${inner}</code></pre>` +
          `</div>`
        );
      },
      // 行内代码：文件路径探测存在 → 预览链接；独立 URL / 站内路由 / media 链接 → 可点预览胶囊
      codespan({ text }) {
        const f = pathToMediaF(text);
        if (f != null && resolved[f] != null) return fileAnchor(resolved[f]!, text.trim());
        const u = extractStandaloneHttpUrl(text);
        if (u) {
          return `<a class="md-url md-url-code" href="${esc(u)}" data-url="${esc(u)}" target="_blank" rel="noreferrer" title="点击预览或打开链接">${esc(text.trim())}</a>`;
        }
        const trimmed = text.trim();
        const nodeMatch = trimmed.match(CANVAS_NODE_EXACT);
        if (nodeMatch) {
          return canvasNodeChip(nodeMatch[1], nodeIndex);
        }
        if (/^#\/[^\s]+$/.test(trimmed)) {
          return `<a class="md-url md-url-hash" href="${esc(trimmed)}" title="打开站内页面">${esc(trimmed)}</a>`;
        }
        if (/^(?:\/[A-Za-z0-9_-]+)*\/media\?[^\s]+$/i.test(trimmed)) {
          return `<a class="md-url md-url-code" href="${esc(trimmed)}" data-url="${esc(trimmed)}" target="_blank" rel="noreferrer" title="点击预览或打开链接">${esc(trimmed)}</a>`;
        }
        return `<code>${esc(text)}</code>`;
      },
      // 纯文本里的裸媒体地址与 @节点:<id> 折叠成胶囊；其余交给默认渲染器处理转义
      text(token) {
        const escaped = "escaped" in token && token.escaped;
        if (inLink || escaped) return false;
        if (!token.text.includes("/media?f=") && !token.text.includes("@节点")) return false;
        return linkifyInlineTokens(token.text, nodeIndex);
      },
    },
  });
}

/* 候选路径提取：扫描单行围栏代码块、行内代码与非图片 Markdown 链接目标，供 probeFile 批量探测 */
function extractCandidates(text: string): string[] {
  const out: string[] = [];
  const push = (raw: string) => {
    const f = pathToMediaF(raw);
    if (f && !out.includes(f)) out.push(f);
  };
  for (const m of text.matchAll(/^\s*(?:```+|~~~+)[^\n]*\n([^\n]+)\n\s*(?:```+|~~~+)\s*$/gm)) push(m[1]);
  for (const m of text.matchAll(/`([^`\n]+)`/g)) push(m[1]);
  for (const m of text.matchAll(/(!?)\[[^\]\n]*\]\(([^)\s]+)(?:\s+"[^"]*")?\)/g)) {
    if (!m[1]) push(m[2]);
  }
  return out;
}

export default function Markdown({ text, onOpenFile, onOpenUrl, jobBases, streaming, canvasCid }: {
  text: string;
  /** 点击「可预览文件」链接时回调（宿主开右侧预览栏）；不传=原生下载 */
  onOpenFile?: (file: string) => void;
  /** 点击已发布网页 / 媒体链接时回调（宿主在宽屏预览台打开） */
  onOpenUrl?: (url: string, label?: string) => void;
  /** 工单与会话工作区探测前缀：agent cwd 常在工单或 sessions/<sid>/work 目录 */
  jobBases?: string[];
  /** 流式生成中：在最后一个 Markdown 块尾挂一颗呼吸光点 */
  streaming?: boolean;
  /** 消息所属画布 ID（用于防跨画布误解析与跨画布跳转） */
  canvasCid?: string | null;
}) {
  const candidates = useMemo(() => extractCandidates(text), [text]);
  const [resolved, setResolved] = useState<Record<string, string | null>>({});
  const basesKey = (jobBases || []).join("\0");
  const basesRef = useRef<string[] | undefined>(jobBases);
  basesRef.current = jobBases;

  useEffect(() => {
    if (!candidates.length) return;
    let alive = true;
    /* probeFile 自带按路径+bases 键的缓存与去重 */
    for (const f of candidates) {
      probeFile(f, basesRef.current || []).then((r) => {
        if (!alive) return;
        setResolved((prev) => (prev[f] === r ? prev : { ...prev, [f]: r }));
      });
    }
    return () => { alive = false; };
  }, [candidates, basesKey]);

  const mentionedNodeIds = useMemo(() => extractCanvasNodeRefIds(text), [text]);
  const nodeMetaSig = useCanvasNodeMetaSig(mentionedNodeIds, canvasCid);

  const html = useMemo(() => {
    if (!text) return "";
    const activeNodeIndex =
      mentionedNodeIds.length > 0 ? getCanvasNodeIndexSnapshot(canvasCid) : undefined;
    const raw = makeParser(resolved, activeNodeIndex).parse(text, { async: false }) as string;

    return DOMPurify.sanitize(raw, {
      ADD_ATTR: ["target", "data-file", "data-url", "data-canvas-node"],
    });
  }, [text, resolved, mentionedNodeIds.length, nodeMetaSig, canvasCid]);
  if (!html) return null;

  const onClick = (e: React.MouseEvent<HTMLDivElement>) => {
    const t = e.target as HTMLElement;
    const btn = t.closest<HTMLButtonElement>("button[data-copy]");
    if (btn) {
      const pre = btn.closest(".md-code")?.querySelector("pre");
      if (pre) {
        navigator.clipboard?.writeText(pre.innerText).then(() => {
          btn.textContent = "已复制";
          window.setTimeout(() => { btn.textContent = "复制"; }, 1400);
        }).catch(() => {});
      }
      return;
    }
    if (window.getSelection()?.toString()) return;
    const nativeNav = e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0;
    const nodeA = t.closest<HTMLAnchorElement>("a[data-canvas-node]");
    if (nodeA?.dataset.canvasNode) {
      e.preventDefault();
      const activeCtx = getCtxCanvasSnapshot();
      if (canvasCid && activeCtx?.cid !== canvasCid) {
        window.location.hash = hashPath("canvas", canvasCid);
        return;
      }
      if (activeCtx) {
        focusCanvasNode(nodeA.dataset.canvasNode);
      }
      return;
    }
    const fileA = t.closest<HTMLAnchorElement>("a.md-file");
    if (fileA?.dataset.file && onOpenFile) {
      if (nativeNav) return;
      e.preventDefault();
      onOpenFile(fileA.dataset.file);
      return;
    }
    const urlA = t.closest<HTMLAnchorElement>("a[data-url]");
    if (urlA?.dataset.url && onOpenUrl) {
      if (nativeNav) return;
      const desc = classifyUrl(urlA.dataset.url);
      if (desc.kind === "studio-hash" && desc.hashRoute) {
        e.preventDefault();
        window.location.hash = desc.hashRoute;
        return;
      }
      if ((desc.kind === "published-web" || desc.kind === "studio-media" || desc.kind === "direct-media") && !desc.mixedContentBlocked) {
        e.preventDefault();
        const rawText = urlA.textContent?.trim() || "";
        const label = rawText && !/^https?:\/\//i.test(rawText) ? rawText : undefined;
        onOpenUrl(desc.url, label);
        return;
      }
    }
  };

  return (
    <div className={streaming ? "md md-streaming text-[14px] leading-6" : "md text-[14px] leading-6"} onClick={onClick}
      dangerouslySetInnerHTML={{ __html: html }} />
  );
}
