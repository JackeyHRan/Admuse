export interface GenErrorInfo {
  kind: "moderation" | "busy" | "timeout" | "missingref" | "generic";
  label: string;
  hint: string;
}

/** 按错误文本分类；空/不认识 → generic（原样展示）。正则都是后端真实报错的子串。 */
export function classifyGenError(err?: string | null): GenErrorInfo {
  const e = String(err || "");
  if (!e) return { kind: "generic", label: "失败", hint: "" };
  if (/SensitiveContentDetected|PrivacyInformation|审核拦截|内容审核|合规拦|moderation|ContentPolicy|content_policy/i.test(e)) {
    return {
      kind: "moderation",
      label: "审核拒绝",
      hint: "提示词或参考图未过平台审核，Agent 会修改提示词后重新生成",
    };
  }
  if (/BackendBusy|实例忙|429|限流|503|重试 .* 次仍被限/i.test(e)) {
    return {
      kind: "busy",
      label: "资源繁忙",
      hint: "实例忙（不是失败），会自动排队重试",
    };
  }
  if (/轮询超时|生成超时|timeout|Timeout/i.test(e)) {
    return {
      kind: "timeout",
      label: "生成超时",
      hint: "等待超时，后台会继续/Agent 会重发",
    };
  }
  if (/FileNotFoundError/.test(e) && /图 |还没入库|未入库/.test(e)) {
    return {
      kind: "missingref",
      label: "依赖图片缺失",
      hint: "参考图还没入库，Agent 修复后会自动续跑",
    };
  }
  return { kind: "generic", label: "失败", hint: "" };
}

/** 被依赖失败挡住（blocked + 根因）→ 也是红色问题态；纯等待（无根因）不走这里。 */
export function classifyBlocked(err?: string | null): GenErrorInfo {
  const e = String(err || "");
  if (/失败|未入库/.test(e)) {
    return {
      kind: "moderation",
      label: "依赖失败",
      hint: "依赖的图生成失败，本轮不跑；Agent 修复后会自动解锁重新开始",
    };
  }
  return classifyGenError(e);
}
