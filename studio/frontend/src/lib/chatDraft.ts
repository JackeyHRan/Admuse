export interface ChatDraft { text: string; auto: boolean }

export function draftKey(sid: string | null, canvasCid?: string | null) {
  if (sid) return `studio.draft.${sid}`;
  if (canvasCid) return `studio.draft._canvas_${canvasCid}`;
  return "studio.draft._new";
}

export function loadDraft(sid: string | null, canvasCid?: string | null): ChatDraft {
  try {
    const d = JSON.parse(sessionStorage.getItem(draftKey(sid, canvasCid)) || "null");
    if (d && typeof d.text === "string") return { text: d.text, auto: !!d.auto };
  } catch { /* 损坏/存储不可用：保留空草稿 */ }
  return { text: "", auto: false };
}

export function saveDraft(sid: string | null, text: string, auto = false, canvasCid?: string | null) {
  try { sessionStorage.setItem(draftKey(sid, canvasCid), JSON.stringify({ text, auto })); } catch { /* 存储不可用不影响输入框 */ }
}

/** 路由明确的新对话/外部预填优先于浏览器记住的旧会话。 */
export function chatBootState(
  sid: string | undefined,
  rememberedSid: string | null,
  prefill?: string,
  _unused = false,
  canvasCid?: string | null,
) {
  const isNewDraft = (sid === "new" || prefill !== undefined);
  const fromRoute = sid && !["new", "null", "undefined"].includes(sid) ? sid : undefined;
  const activeSid = isNewDraft ? undefined : fromRoute || (rememberedSid || undefined);
  const draft = prefill !== undefined ? { text: prefill, auto: false } : loadDraft(activeSid || null, canvasCid);
  return { activeSid, draft, isNewDraft };
}
