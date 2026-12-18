/* 工单页分组筛选与 URL 的互转：默认「前台」不写进地址，复制地址即可打开同一分组。 */
export const JOB_GROUPS = ["front", "api", "all"] as const;
export const DEFAULT_JOB_GROUP = "front";

export function isJobGroup(value: string): boolean {
  return (JOB_GROUPS as readonly string[]).includes(value);
}

export function parseJobsGroup(hash: string): string {
  const raw = String(hash || "");
  const cut = raw.indexOf("?");
  const value = new URLSearchParams(cut === -1 ? "" : raw.slice(cut + 1)).get("group") || "";
  if (isJobGroup(value)) return value;
  return DEFAULT_JOB_GROUP;
}

export function jobsGroupQueryString(grp: string): string {
  return grp && grp !== DEFAULT_JOB_GROUP ? `?group=${encodeURIComponent(grp)}` : "";
}

/** 工单列表的分享地址：站内地址 + 分组 hash，打开直接落到同一分组 */
export function jobsGroupUrl(grp: string): string {
  const hash = "#/jobs" + jobsGroupQueryString(grp);
  return typeof location === "undefined" ? hash : location.href.split("#")[0] + hash;
}
