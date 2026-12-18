/* ── 流式参数 JSON 渐进解析（tool_raw 逐字到达时即可提炼可读摘要与参数预览）── */

export interface PartialJsonString {
  value: string;
  next: number;
  closed: boolean;
}

const RAW_BASH_CMD_DESC_RE =
  /^(?:\$\s*)?(?:cd|ls|cat|python|python3|bash|sh|vk|scripts\/vk|rg|grep|find|curl)\b/i;

const HEX4_RE = /^[0-9a-fA-F]{4}$/;

/** 严格按 JSON 字符串语法读取（支持流式未闭合），遇到非法反斜杠转义（如 \q）或非法 \uXXXX 一律判 closed=false */
export function readPartialJsonString(src: string, at: number): PartialJsonString | null {
  if (src[at] !== '"') return null;
  let out = "";
  for (let i = at + 1; i < src.length; i++) {
    const ch = src[i];
    if (ch === '"') return { value: out, next: i + 1, closed: true };
    if (ch !== "\\") {
      out += ch;
      continue;
    }
    const nx = src[i + 1];
    if (nx === undefined) break;
    i++;
    if (nx === '"') out += '"';
    else if (nx === "\\") out += "\\";
    else if (nx === "/") out += "/";
    else if (nx === "b") out += "\b";
    else if (nx === "f") out += "\f";
    else if (nx === "n") out += "\n";
    else if (nx === "r") out += "\r";
    else if (nx === "t") out += "\t";
    else if (nx === "u") {
      const hex = src.slice(i + 1, i + 5);
      if (hex.length < 4 || !HEX4_RE.test(hex)) {
        return { value: out, next: src.length, closed: false };
      }
      out += String.fromCharCode(parseInt(hex, 16));
      i += 4;
    } else {
      // 非法 JSON 转义序列（如 \q）：拒绝提前判闭合
      return { value: out, next: src.length, closed: false };
    }
  }
  return { value: out, next: src.length, closed: false };
}

function skipWs(src: string, at: number): number {
  let i = at;
  while (i < src.length) {
    const c = src.charCodeAt(i);
    if (c === 32 || c === 9 || c === 10 || c === 13) i++;
    else break;
  }
  return i;
}

function skipJsonStringRaw(src: string, at: number): { next: number; closed: boolean } {
  if (src[at] !== '"') return { next: at, closed: false };
  let i = at + 1;
  while (i < src.length) {
    const ch = src[i];
    if (ch === '"') return { next: i + 1, closed: true };
    if (ch === "\\") {
      if (i + 1 >= src.length) return { next: src.length, closed: false };
      i += 2;
      continue;
    }
    i++;
  }
  return { next: src.length, closed: false };
}

function skipJsonValue(src: string, at: number): { next: number; closed: boolean } {
  const i0 = skipWs(src, at);
  if (i0 >= src.length) return { next: src.length, closed: false };
  const ch = src[i0];
  if (ch === '"') return skipJsonStringRaw(src, i0);
  if (ch === "{" || ch === "[") {
    const stack: string[] = [ch];
    let i = i0 + 1;
    while (i < src.length && stack.length > 0) {
      const c = src[i];
      if (c === '"') {
        const s = skipJsonStringRaw(src, i);
        i = s.next;
        if (!s.closed) return { next: src.length, closed: false };
        continue;
      }
      if (c === "{" || c === "[") {
        stack.push(c);
      } else if (c === "}" || c === "]") {
        const top = stack[stack.length - 1];
        if ((c === "}" && top === "{") || (c === "]" && top === "[")) {
          stack.pop();
        } else {
          return { next: src.length, closed: false };
        }
      }
      i++;
    }
    return { next: i, closed: stack.length === 0 };
  }
  let i = i0;
  while (i < src.length) {
    const c = src[i];
    if (c === "," || c === "}" || c === "]" || c === " " || c === "\t" || c === "\n" || c === "\r") {
      break;
    }
    i++;
  }
  return { next: i, closed: i < src.length };
}

interface ScannedObjectEntry {
  key: string;
  valueStart: number;
}

/** 仅扫描指定 `{` 对象最外层（depth===1）的直接键值对，不把字符串内容或嵌套对象键误当外层字段 */
function scanObjectEntries(
  src: string,
  objStart: number,
): { entries: ScannedObjectEntry[]; end: number; closed: boolean } {
  const entries: ScannedObjectEntry[] = [];
  let i = skipWs(src, objStart);
  if (src[i] !== "{") return { entries, end: i, closed: false };
  i++;
  while (i < src.length) {
    i = skipWs(src, i);
    if (i >= src.length) return { entries, end: i, closed: false };
    if (src[i] === "}") return { entries, end: i + 1, closed: true };
    if (src[i] === ",") {
      i++;
      continue;
    }
    if (src[i] !== '"') {
      return { entries, end: src.length, closed: false };
    }
    const keyParsed = readPartialJsonString(src, i);
    if (!keyParsed || !keyParsed.closed) {
      return { entries, end: src.length, closed: false };
    }
    i = skipWs(src, keyParsed.next);
    if (i >= src.length || src[i] !== ":") {
      return { entries, end: src.length, closed: false };
    }
    i = skipWs(src, i + 1);
    if (i >= src.length) {
      return { entries, end: src.length, closed: false };
    }
    entries.push({ key: keyParsed.value, valueStart: i });
    const skipped = skipJsonValue(src, i);
    i = skipped.next;
    if (!skipped.closed) {
      return { entries, end: src.length, closed: false };
    }
    i = skipWs(src, i);
    if (i < src.length && src[i] === ",") {
      i++;
      continue;
    }
    if (i < src.length && src[i] === "}") {
      return { entries, end: i + 1, closed: true };
    }
  }
  return { entries, end: src.length, closed: false };
}

function readStringFieldFromEntries(
  raw: string,
  entries: ScannedObjectEntry[],
  key: string,
): PartialJsonString | null {
  for (const e of entries) {
    if (e.key === key && raw[e.valueStart] === '"') {
      return readPartialJsonString(raw, e.valueStart);
    }
  }
  return null;
}

function readBoolFieldFromEntries(
  raw: string,
  entries: ScannedObjectEntry[],
  key: string,
): boolean | undefined {
  for (const e of entries) {
    if (e.key !== key) continue;
    const tail = raw.slice(e.valueStart);
    if (/^true(?=$|[\s,}\]])/i.test(tail)) return true;
    if (/^false(?=$|[\s,}\]])/i.test(tail)) return false;
  }
  return undefined;
}

/** 从根 JSON 对象（depth===1）提取指定字符串字段，支持流式未闭合值 */
export function partialField(raw: string, key: string): PartialJsonString | null {
  const { entries } = scanObjectEntries(raw, 0);
  return readStringFieldFromEntries(raw, entries, key);
}

function parsePartialEditsArray(raw: string, arrayStart: number): { oldText: string; newText: string }[] {
  const edits: { oldText: string; newText: string }[] = [];
  let i = skipWs(raw, arrayStart);
  if (raw[i] !== "[") return edits;
  i++;
  while (i < raw.length) {
    i = skipWs(raw, i);
    if (i >= raw.length || raw[i] === "]") break;
    if (raw[i] === ",") {
      i++;
      continue;
    }
    if (raw[i] === "{") {
      // 按数组内每个 `{ ... }` 独立对象边界分别提取 oldText / newText，与键顺序无关
      const obj = scanObjectEntries(raw, i);
      const o = readStringFieldFromEntries(raw, obj.entries, "oldText");
      const n = readStringFieldFromEntries(raw, obj.entries, "newText");
      if (o || n) {
        edits.push({ oldText: o?.value || "", newText: n?.value || "" });
      }
      i = obj.end;
      if (!obj.closed) break;
      continue;
    }
    const skipped = skipJsonValue(raw, i);
    i = skipped.next;
    if (!skipped.closed) break;
  }
  return edits;
}

function isUsableBashDescription(desc: string): boolean {
  const s = desc.replace(/\s+/g, " ").trim();
  if (!s) return false;
  if (!/[\u4e00-\u9fa5]/.test(s) && RAW_BASH_CMD_DESC_RE.test(s)) return false;
  return true;
}

/** 判断 bash 参数是否已具备完整闭合且可用的 description（未闭合时绝不拿半截 command 猜标题） */
export function hasClosedBashDescription(args: any): boolean {
  if (!args || typeof args !== "object") return false;
  if (typeof args._bashDescClosed === "boolean") return args._bashDescClosed;
  return typeof args.description === "string" && isUsableBashDescription(args.description);
}

/** 参数流接收中且尚不足以展示稳定任务名（未知工具名，或 bash 尚无闭合 description） */
export function isPendingReceivingTool(
  name: string | undefined,
  args: any,
  receiving: boolean,
): boolean {
  if (!receiving) return false;
  if (!name) return true;
  return name === "bash" && !hasClosedBashDescription(args);
}

export function partialToolArgs(name: string | undefined, raw: string): any {
  if (!raw) return null;
  const { entries } = scanObjectEntries(raw, 0);
  if (!entries.length) return null;

  if (name === "bash") {
    const d = readStringFieldFromEntries(raw, entries, "description");
    const c = readStringFieldFromEntries(raw, entries, "command");
    const description = d?.closed ? d.value : undefined;
    const command = c ? c.value : undefined;
    if (description === undefined && command === undefined) return null;
    const descClosed = Boolean(d?.closed && isUsableBashDescription(d.value));
    return {
      ...(description !== undefined ? { description } : {}),
      ...(command !== undefined ? { command } : {}),
      _bashDescClosed: descClosed,
    };
  }
  if (name === "write") {
    const p = readStringFieldFromEntries(raw, entries, "path");
    const c = readStringFieldFromEntries(raw, entries, "content");
    const path = p?.closed ? p.value : "";
    const content = c ? c.value : "";
    return path || c ? { path, content } : null;
  }
  if (name === "edit") {
    const p = readStringFieldFromEntries(raw, entries, "path");
    const path = p?.closed ? p.value : "";
    const editsEntry = entries.find((e) => e.key === "edits");
    const edits =
      editsEntry && raw[editsEntry.valueStart] === "["
        ? parsePartialEditsArray(raw, editsEntry.valueStart)
        : [];
    return path || edits.length ? { path, edits } : null;
  }
  if (name === "submit_job") {
    const df = readStringFieldFromEntries(raw, entries, "data_file");
    const job = readStringFieldFromEntries(raw, entries, "job");
    const mode = readStringFieldFromEntries(raw, entries, "mode");
    const shots = readStringFieldFromEntries(raw, entries, "shots");
    const images = readStringFieldFromEntries(raw, entries, "images");
    const imagesOnly = readBoolFieldFromEntries(raw, entries, "images_only") === true;
    const dataFileVal = df?.closed ? df.value : undefined;
    const jobVal = job?.closed ? job.value : undefined;
    const modeVal = mode?.closed ? mode.value : undefined;
    const shotsVal = shots?.closed ? shots.value : undefined;
    const imagesVal = images?.closed ? images.value : undefined;
    return dataFileVal !== undefined ||
      jobVal !== undefined ||
      modeVal !== undefined ||
      shotsVal !== undefined ||
      imagesVal !== undefined ||
      imagesOnly
      ? {
          ...(dataFileVal !== undefined ? { data_file: dataFileVal } : {}),
          ...(jobVal !== undefined ? { job: jobVal } : {}),
          ...(modeVal !== undefined ? { mode: modeVal } : {}),
          ...(shotsVal !== undefined ? { shots: shotsVal } : {}),
          ...(imagesVal !== undefined ? { images: imagesVal } : {}),
          ...(imagesOnly ? { images_only: true } : {}),
        }
      : null;
  }
  const p =
    readStringFieldFromEntries(raw, entries, "path") ||
    readStringFieldFromEntries(raw, entries, "data_file") ||
    readStringFieldFromEntries(raw, entries, "file");
  return p?.closed ? { path: p.value } : null;
}
