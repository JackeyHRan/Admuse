/* 标签页标题（纯逻辑，供 App/详情页与前端自测共用；React 部分见 components/PageTitle.tsx） */
export const BRAND = "admuse studio";
export const SITE_TITLE = `${BRAND} · AI 视频 Agent 工作台`;

const MAX_LEN = 24;

/** 页面名 → 浏览器标签页标题（页面名与站名用 - 分隔，避免和页面名里的 · 撞） */
export function pageTitleText(name?: string | null): string {
  return name ? `${name} - ${BRAND}` : SITE_TITLE;
}

/** 长名字收成简称：折叠空白、超长截断（标签页放不下全名） */
export function shortTitle(s: string | null | undefined, max = MAX_LEN): string {
  const t = String(s || "").replace(/\s+/g, " ").trim();
  return t.length > max ? `${t.slice(0, max)}…` : t;
}


/** 路由 → 页面基础标题；详情页拿到真实名字后覆盖（工单视频名 / 会话名 / 样本名） */
export function routeTitle(view: string, param?: string, sub?: string): string {
  switch (view) {
    case "chat":
      return param ? "会话" : "新会话";
    case "jobs": return param ? "工单" : "工单列表";
    case "samples":
      if (param === "archive") return sub ? "归档样本" : "归档样本列表";
      return param ? "样本" : "样本库";
    case "fx": return "特效花字";
    case "sfx": return "音效库";
    case "bgm": return "BGM 库";
    case "personas": return "人设档案";
    case "skills": return "技能";
    case "assets": return "资产库";
    case "canvas": return "画布";
    default: return "";
  }
}
