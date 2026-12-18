export interface StrategyOption { value: string; label: string }

export interface SchemaField {
  key: string;
  label: string;
  type: "text" | "textarea" | "select" | "checkbox" | "sample" | "persona";
  required?: boolean;
  default?: any;
  help?: string;
  placeholder?: string;
  group?: string;
  options?: StrategyOption[];
  chips?: boolean;
  show_if?: Record<string, string>;
}

export interface Strategy {
  label: string;
  tagline: string;
  icon: string;
  sort?: number;
  source?: string;
  skill: { name: string; description: string; location: string };
  schema: SchemaField[];
  template: string;
}

export type Values = Record<string, any>;

/* 表单初始值（default；checkbox 布尔、persona 数组、其余字符串） */
export function defaultValues(schema: SchemaField[]): Values {
  const v: Values = {};
  for (const f of schema) {
    if (f.type === "checkbox") v[f.key] = f.default ? true : false;
    else if (f.type === "persona") v[f.key] = Array.isArray(f.default) ? [...f.default] : [];
    else v[f.key] = f.default ?? "";
  }
  return v;
}

/* show_if 条件显隐（{other_key: value}） */
export function fieldVisible(f: SchemaField, values: Values): boolean {
  if (!f.show_if) return true;
  return Object.entries(f.show_if).every(([k, v]) => String(values[k] ?? "") === String(v));
}

/* 必填判定（checkbox/select 永远满足；persona 要非空数组） */
export function fieldFilled(f: SchemaField, values: Values): boolean {
  const v = values[f.key];
  if (f.type === "persona") return Array.isArray(v) && v.length > 0;
  if (f.type === "sample") return typeof v === "string" && v.trim() !== "";
  return typeof v === "string" && v.trim() !== "";
}

/* 显示值：select=选项 label；checkbox=勾选才出「是」；其余原值 */
export function displayValue(f: SchemaField | null, key: string, values: Values): string {
  const v = values[key];
  if (!f) return typeof v === "string" ? v : (v == null ? "" : String(v));
  switch (f.type) {
    case "select": {
      const o = (f.options || []).find((x) => x.value === String(v));
      return o ? o.label : String(v ?? "");
    }
    case "checkbox": return v ? "是" : "";
    case "persona": return Array.isArray(v) ? v.join(", ") : String(v || "");
    default: return typeof v === "string" ? v : (v == null ? "" : String(v));
  }
}

const OPEN_RE = /^\s*\{\{#(\w+)(?:=(\S+))?\}\}\s*$/;
const CLOSE_RE = /^\s*\{\{\/(\w+)(?:=(\S+))?\}\}\s*$/;

export function renderStrategy(schema: SchemaField[], template: string, values: Values): string {
  const fields = new Map(schema.map((f) => [f.key, f]));
  const stack: boolean[] = [];
  const out: string[] = [];
  for (const line of (template || "").replace(/\r\n/g, "\n").split("\n")) {
    const openM = OPEN_RE.exec(line);
    if (openM) {
      const key = openM[1];
      const want = openM[2];
      const f = fields.get(key);
      const v = values[key];
      let active: boolean;
      if (want != null) active = String(v ?? "") === want;
      else if (f?.type === "checkbox") active = !!v;
      else active = displayValue(f, key, values) !== "";
      stack.push(active);
      continue;
    }
    const closeM = CLOSE_RE.exec(line);
    if (closeM) {
      stack.pop();
      continue;
    }
    if (!stack.every(Boolean)) continue;
    /* 占位替换；行内任一占位字段值为空（且无兑底文本）→ 整行删
       （{{key|兑底}} 为空时渲染兑底文本不删行） */
    let drop = false;
    const text = line.replace(/\{\{(\w+)(\|([^}]*))?\}\}/g, (_, key: string, _m: string | undefined, fb?: string) => {
      const f = fields.get(key);
      const dv = displayValue(f, key, values);
      if (dv === "") {
        if (fb != null) return fb;
        drop = true;
        return "";
      }
      return dv;
    });
    if (drop) continue;
    out.push(text);
  }
  /* 收尾：去首尾空行、3+ 连续空行压成 1 */
  while (out.length && out[0].trim() === "") out.shift();
  while (out.length && out[out.length - 1].trim() === "") out.pop();
  const collapsed: string[] = [];
  let blanks = 0;
  for (const l of out) {
    blanks = l.trim() === "" ? blanks + 1 : 0;
    if (blanks <= 2) collapsed.push(l);
  }
  return collapsed.join("\n");
}

export function renderSkillPrompt(strategy: Strategy, values: Values): string {
  const prompt = renderStrategy(strategy.schema, strategy.template, values);
  if (!prompt) return "";
  return `按生产技能「${strategy.skill.name}」执行本条生产：先完整阅读技能正文 ${strategy.skill.location}，`
    + "技能内相对路径以该文件所在目录为准，不按技能名拼接目录。\n"
    + prompt;
}
