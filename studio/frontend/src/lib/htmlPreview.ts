import { htmlPreviewBridge, htmlPreviewWrapperBridge, previewRuntime } from "./htmlPreviewBridge";
import type { PreviewMessage } from "./htmlPreviewBridge";

export { previewRuntime };
export type { PreviewMessage, PreviewSpec } from "./htmlPreviewBridge";
export type HtmlPreviewSource = { path: string; content: string; base_url: string; expires: number };
export type PreviewDocumentOptions = {
  origin?: string;
  document?: Document;
} & (
  | { mode: "timeline"; baseUrl: string }
  /** Static by default. Without a capability, only inline/data/blob content is allowed. */
  | { mode?: "static"; baseUrl?: string }
);

/** Parent-side cursor: requested range position is independent of rendered-frame receipts. */
export function createPreviewCursor() {
  return {
    seq: 0, target: 0, cur: 0, playing: false, dragging: false,
    request() { return ++this.seq; },
    accept(message: Extract<PreviewMessage, { type: "time" }>) {
      if (message.seq !== this.seq) return false;
      this.cur = message.time;
      this.playing = message.playing;
      if (!this.dragging) this.target = message.time;
      return true;
    },
  };
}

export function escapeHtml(value: string): string {
  return value.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}

/** The backend already includes the deployment prefix. Never pass this URL through apiUrl(). */
export function previewCapability(baseUrl: string, origin: string): { base: string; root: string } {
  const site = new URL(origin);
  if (typeof baseUrl !== "string" || !baseUrl || /[\\\s\u0000-\u001f\u007f]/.test(baseUrl)
    || !(baseUrl.startsWith("/") && !baseUrl.startsWith("//") || /^https?:\/\//i.test(baseUrl)))
    throw new Error("HTML 资源地址无效，请重新加载获取本单预览能力");
  const url = new URL(baseUrl, site.origin);
  if (!/^https?:$/.test(url.protocol) || url.origin !== site.origin || url.username || url.password
    || url.search || url.hash || !url.pathname.endsWith("/"))
    throw new Error("HTML 资源必须使用同站点的本单限时地址");
  const match = /^(\/(?:[A-Za-z0-9_~.%+-]+\/)*?media-html\/([A-Za-z0-9_-]+\.[0-9a-f]{64})\/)(.*)$/.exec(url.pathname);
  if (!match || match[2].length > 2048) throw new Error("HTML 资源地址缺少有效的 media-html 签名能力路径");
  const rawPath = baseUrl.startsWith("/") ? baseUrl : baseUrl.replace(/^https?:\/\/[^/]+/i, "");
  const segments = [...rawPath.split("/"), ...url.pathname.split("/")];
  for (const segment of segments) {
    let decoded: string;
    try { decoded = decodeURIComponent(segment); } catch { throw new Error("HTML 资源路径编码无效"); }
    if (decoded === "." || decoded === ".." || /[\\/\u0000-\u001f\u007f]/.test(decoded)
      || /%[0-9a-f]{2}/i.test(decoded)) throw new Error("HTML 资源路径无效");
  }
  return { base: url.href, root: `${url.origin}${match[1]}` };
}

export function previewCsp(root = "", scripts = false): string {
  const resources = root ? `${root} ` : "";
  return [
    "default-src 'none'", `script-src ${scripts && root ? `'unsafe-inline' ${root}` : "'none'"}`,
    `style-src 'unsafe-inline'${root ? ` ${root}` : ""}`, `img-src ${resources}data: blob:`,
    `media-src ${resources}data: blob:`, `font-src ${resources}data: blob:`, `connect-src ${root || "'none'"}`,
    "frame-src 'none'", "object-src 'none'", "worker-src 'none'", "form-action 'none'",
    `base-uri ${root || "'none'"}`, "manifest-src 'none'",
  ].join("; ");
}

/** Timeline-only trusted outer document; author HTML is data assigned to a nested opaque srcdoc. */
export function buildPreviewWrapper(authorDocument: string, baseUrl: string, options: { origin?: string; document?: Document } = {}): string {
  if (typeof authorDocument !== "string") throw new Error("HTML 作者文档无效");
  const origin = options.origin ?? options.document?.location?.origin ?? location.origin;
  const { root } = previewCapability(baseUrl, origin);
  const encoded = JSON.stringify(authorDocument).replace(/</g, "\\u003c").replace(/>/g, "\\u003e")
    .replace(/\u2028/g, "\\u2028").replace(/\u2029/g, "\\u2029");
  return '<!doctype html><html><head>'
    + `<meta http-equiv="Content-Security-Policy" content="${escapeHtml(previewCsp(root, true))}">`
    + `<script>(${htmlPreviewWrapperBridge.toString()})(window,${encoded});</script>`
    + '<style>html,body{margin:0;width:100%;height:100%;overflow:hidden}body{position:relative}</style>'
    + '</head><body></body></html>';
}

/* Fragment parsing drops html/head/body. Rename only structural tokens, not strings in scripts,
   raw text or comments, so template parsing retains the complete source document without loading it. */
function structuralMarkup(source: string, prefix: string): { markup: string; doctype: string } {
  let markup = "";
  let doctype = "<!doctype html>";
  let position = 0;
  let raw = "";
  const rawTags = new Set(["script", "style", "textarea", "title", "xmp", "iframe", "noembed", "noframes", "noscript"]);
  while (position < source.length) {
    if (raw) {
      const close = new RegExp(`</${raw}(?=[\\s/>])`, "ig");
      close.lastIndex = position;
      const found = close.exec(source);
      if (!found) { markup += source.slice(position); break; }
      markup += source.slice(position, found.index);
      position = found.index;
      raw = "";
    }
    const open = source.indexOf("<", position);
    if (open === -1) { markup += source.slice(position); break; }
    markup += source.slice(position, open);
    if (source.startsWith("<!--", open)) {
      const end = source.indexOf("-->", open + 4);
      position = end === -1 ? source.length : end + 3;
      markup += source.slice(open, position);
      continue;
    }
    const token = /^<(!doctype\b|\/?[a-z][\w:-]*)(?=[\s/>])/i.exec(source.slice(open));
    if (!token) { markup += "<"; position = open + 1; continue; }
    let end = open + token[0].length;
    let quote = "";
    for (; end < source.length; end++) {
      const char = source[end];
      if (quote) { if (char === quote) quote = ""; }
      else if (char === "'" || char === '"') quote = char;
      else if (char === ">") { end++; break; }
    }
    const tag = token[1].toLowerCase();
    const text = source.slice(open, end);
    if (tag === "!doctype") {
      // Preserve normal HTML doctypes, not arbitrary declarations capable of breaking the prefix.
      if (/^<!doctype\s+html(?:\s+(?:public|system)\s+(?:"[^"<>]*"|'[^'<>]*')(?:\s+(?:"[^"<>]*"|'[^'<>]*'))?)?\s*>$/i.test(text)) doctype = text;
    } else {
      const name = tag.replace(/^\//, "");
      markup += ["html", "head", "body"].includes(name)
        ? text.replace(/^(<\/?)([a-z]+)/i, `$1${prefix}-$2`) : text;
      if (!tag.startsWith("/") && rawTags.has(name)) raw = name;
      if (name === "plaintext") { markup += source.slice(end); break; }
    }
    position = end;
  }
  return { markup, doctype };
}

export function buildPreviewDocument(content: string, options: PreviewDocumentOptions): string {
  const doc = options.document ?? document;
  if (options.mode === "timeline" && !options.baseUrl) throw new Error("HTML 时间轴预览必须提供本单资源能力");
  const { base, root } = options.baseUrl
    ? previewCapability(options.baseUrl, options.origin ?? doc.location?.origin ?? location.origin)
    : { base: "", root: "" };
  if (typeof content !== "string") throw new Error("HTML 源码响应无效");
  let prefix = "x-studio-preview";
  while (content.toLowerCase().includes(prefix)) prefix += "-x";
  const { markup, doctype } = structuralMarkup(content, prefix);
  const template = doc.createElement("template");
  template.innerHTML = markup;
  function clean(fragment: DocumentFragment | Element) {
    for (const node of fragment.querySelectorAll("base,meta[http-equiv]")) node.remove();
    for (const nested of fragment.querySelectorAll<HTMLTemplateElement>("template")) clean(nested.content);
    if (options.mode !== "timeline") {
      for (const script of fragment.querySelectorAll("script")) script.remove();
      for (const node of fragment.querySelectorAll("*")) {
        for (const attr of Array.from(node.attributes)) if (/^on/i.test(attr.name)) node.removeAttribute(attr.name);
      }
    }
  }
  clean(template.content);
  const html = template.content.querySelector(`${prefix}-html`);
  const head = template.content.querySelector(`${prefix}-head`);
  const body = template.content.querySelector(`${prefix}-body`);
  const attrs = (node: Element | null) => node ? Array.from(node.attributes)
    .filter(a => /^[^\s"'<>/=]+$/.test(a.name))
    .map(a => ` ${a.name}="${escapeHtml(a.value)}"`).join("") : "";
  const htmlAttrs = attrs(html), headAttrs = attrs(head), bodyAttrs = attrs(body);
  let authorHead = head?.innerHTML ?? "";
  if (html) html.replaceWith(...Array.from(html.childNodes));
  // An omitted head consumes only the leading head-compatible nodes, including scripts/importmaps.
  // Once body content begins, never promote later metadata or move scripts across the body boundary.
  if (!head) {
    for (const node of Array.from(template.content.childNodes)) {
      if (node === body) break;
      if (node.nodeType === 8 || (node.nodeType === 3 && !node.textContent?.trim())) {
        authorHead += node.nodeType === 8 ? `<!--${node.textContent ?? ""}-->` : escapeHtml(node.textContent ?? "");
        node.remove();
        continue;
      }
      if (node.nodeType !== 1 || !/^(META|TITLE|STYLE|LINK|SCRIPT|NOSCRIPT|TEMPLATE)$/.test((node as Element).tagName)) break;
      authorHead += (node as Element).outerHTML;
      node.remove();
    }
  }
  head?.remove();
  // Unwrap body in place rather than prepending its contents before earlier author nodes.
  if (body) body.replaceWith(...Array.from(body.childNodes));
  const bridge = options.mode === "timeline"
    ? `<script>(${htmlPreviewBridge.toString()})(window,${JSON.stringify(root).replace(/</g, "\\u003c")});</script>` : "";
  return `${doctype}<html${htmlAttrs}><head${headAttrs}>`
    + `<meta http-equiv="Content-Security-Policy" content="${escapeHtml(previewCsp(root, options.mode === "timeline"))}">`
    + `${base ? `<base href="${escapeHtml(base)}">` : ""}${bridge}${authorHead}</head>`
    + `<body${bodyAttrs}>${template.innerHTML}</body></html>`;
}
