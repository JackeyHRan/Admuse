import { defaultValues, displayValue, fieldFilled, fieldVisible, type Strategy, type Values } from "./strategies";
import { apiUrl, userHeaders } from "./api";
import { noteApiLiveSuccess, noteApiNetworkFailure } from "./connectivity";

export type GuideAnswers = {
  goal: string;
  subject: string;
  style: string;
  audience: string;
  constraints: string;
};
export type GuideRecommendation = {
  strategy: Strategy;
  title: string;
  concept: string;
  reason: string;
  needs: string[];
  values: Values;
};
export type GuideResult = { recommendations: GuideRecommendation[]; note: string };
export type GuideDraft = { text: string; label: string; skillName?: string };
export type GuideProgress = { stage: string; message: string };

export async function matchGuide(
  payload: { answers: GuideAnswers; material_names: string[]; model: string; disabled_skills: string[] },
  signal: AbortSignal,
  onProgress: (progress: GuideProgress) => void,
): Promise<GuideResult> {
  let response: Response;
  try {
    response = await fetch(apiUrl("/api/creative-guide/recommend/stream"), {
      method: "POST", headers: { "Content-Type": "application/json", ...userHeaders() },
      body: JSON.stringify(payload), signal,
    });
  } catch (error) {
    if (!signal.aborted) noteApiNetworkFailure();
    throw error;
  }
  if (response.status < 500) noteApiLiveSuccess();
  if (!response.ok) {
    const text = await response.text();
    let message = text;
    try { message = JSON.parse(text).detail || text; } catch { /* 保留非 JSON 的错误 */ }
    throw new Error(`${response.status} ${String(message).slice(0, 300)}`);
  }
  if (!response.body) throw new Error("匹配连接未返回内容，请重试。");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  function receive(line: string): GuideResult | undefined {
    if (!line.trim()) return;
    const event = JSON.parse(line);
    if (event.type === "progress" && typeof event.message === "string") {
      onProgress({ stage: String(event.stage || ""), message: event.message.replace(/\s+/g, " ") });
    } else if (event.type === "error") {
      throw new Error(String(event.message || "方案匹配失败，请重试。"));
    } else if (event.type === "result" && Array.isArray(event.data?.recommendations)) {
      return event.data;
    }
  }
  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      const lines = buffer.split("\n");
      buffer = lines.pop() || "";
      for (const line of lines) {
        const result = receive(line);
        if (result) return result;
      }
      if (done) {
        const result = receive(buffer);
        if (result) return result;
        throw new Error("方案匹配连接中断，回答已保留，可以重试。");
      }
    }
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

export const emptyAnswers = (): GuideAnswers => ({ goal: "", subject: "", style: "", audience: "", constraints: "" });

export const guideGoals = [
  { label: "推广商品或服务", hint: "让别人了解产品、产生兴趣", icon: "package" },
  { label: "分享知识、讲清楚一件事", hint: "科普、教程、观点或经验", icon: "book" },
  { label: "讲故事、吸引人看下去", hint: "有情节、有反差或有情绪", icon: "clapperboard" },
  { label: "展示品牌或作品", hint: "突出形象、质感和记忆点", icon: "film" },
  { label: "只是想试试，帮我找点灵感", hint: "没有具体主题也没关系", icon: "sparkles" },
];
export const guideStyles = [
  { label: "简洁、有质感", hint: "画面说话，突出主体，不用夸张叫卖" },
  { label: "真实自然，像朋友推荐", hint: "生活化表达，不像生硬的广告" },
  { label: "先被故事吸引", hint: "用人物、情节或反转带出内容" },
  { label: "看完能学到一点东西", hint: "讲清知识，再自然引出主题" },
  { label: "有趣、出乎意料", hint: "有梗、有节奏，让人想看完" },
  { label: "还不确定，帮我推荐", hint: "根据我的目的选一个合适的方向" },
];

export function guideValues(rec: GuideRecommendation): Values {
  const values = defaultValues(rec.strategy.schema);
  // 价格、商品等文本不拿模板默认值冒充用户已提供的信息。
  for (const field of rec.strategy.schema) {
    if (["text", "textarea", "sample", "persona"].includes(field.type)) {
      values[field.key] = field.type === "persona" ? [] : "";
    }
  }
  return { ...values, ...rec.values };
}

export function guideMissing(rec: GuideRecommendation, values: Values): string[] {
  return rec.strategy.schema.filter((f) => f.required && fieldVisible(f, values)
    && (f.type === "checkbox" ? typeof values[f.key] !== "boolean" : !fieldFilled(f, values))).map((f) => f.label);
}

export function buildGuideDraft(answers: GuideAnswers, rec?: GuideRecommendation, values: Values = {}): GuideDraft {
  const lines = ["我想制作一条视频，请按以下需求帮我创作：", `创作目的：${answers.goal || "先探索一个适合的创作方向"}。`];
  if (answers.subject.trim()) lines.push(`围绕的内容：${answers.subject.trim()}`);
  if (answers.style.trim()) lines.push(`希望的表达方式：${answers.style.trim()}`);
  if (answers.audience.trim()) lines.push(`面向的观众：${answers.audience.trim()}`);
  if (answers.constraints.trim()) lines.push(`已有素材与限制：${answers.constraints.trim()}`);
  if (rec) {
    lines.push("", `建议创作方向（可调整）：${rec.title}`, rec.concept);
    const parameters = rec.strategy.schema.filter((f) => fieldVisible(f, values))
      .map((f) => [f.label, displayValue(f, f.key, values)]).filter(([, value]) => value);
    if (parameters.length) lines.push("", "方案参数：", ...parameters.map(([label, value]) => `${label}：${value}`));
    const missing = guideMissing(rec, values);
    const needs = [...new Set([...rec.needs, ...missing])];
    if (needs.length) lines.push("", `制作前请确认或补充：${needs.join("；")}。`);
    lines.push("", `采用创作方案：${rec.strategy.label}（@技能:${rec.strategy.skill.name}）。请先完整阅读该技能。`);
  }
  lines.push("尚未提供的商品事实、价格、优惠和素材不要自行编造；必要信息或方案适用条件不满足时，请先向我确认，不要直接开始生成。尺寸和时长没有特别要求时，请按方案建议安排。");
  return { text: lines.join("\n"), label: rec?.strategy.label || "创作需求", skillName: rec?.strategy.skill.name };
}
