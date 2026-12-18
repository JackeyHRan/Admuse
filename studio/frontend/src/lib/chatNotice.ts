/* 对话流里的失败行：先分类，再决定怎么显示。

   上游和网络类失败经常只是「这一次调用没跑完」，下一轮又正常出结果——这类留在流里
   一行灰字就够，不该占一个红块。真正停住的失败必须一眼能看出来，否则用户不知道
   Agent 是在跑还是已经停了，所以分类结果里带 label（归类）+ hint（下一步怎么办），
   由对话流决定折叠还是提示。正则都对应后端真实报错文本。 */
export interface ChatFailure {
  kind: "runtime" | "moderation" | "busy" | "empty" | "timeout" | "llm" | "other";
  label: string;
  /** 原因摘要（取原始报错的一句，去掉前缀与 response id） */
  brief: string;
  /** 展开后的一句话：这条失败意味着什么、下一步怎么办 */
  hint: string;
}

const PREFIX = /^(LLM 调用失败|模型调用失败|responses 失败|生成失败|执行出错|工具执行出错)[:：]\s*/;

/** 报错文本 → 一句可读摘要（逐层去掉「LLM 调用失败：」「responses 失败：」这类前缀、
    response id、换行后的展开内容） */
export function failureBrief(text?: string | null, max = 48): string {
  const raw = String(text || "").replace(/\r/g, "").trim();
  const first = raw.replace(/[（(]\s*response id[^）)]*[）)]/gi, "").split("\n").map((l) => l.trim()).find(Boolean) || "";
  let s = first.trim();
  for (let i = 0; i < 3 && PREFIX.test(s); i++) s = s.replace(PREFIX, "").trim();
  if (!s) return "没有给出失败原因";
  return s.length > max ? `${s.slice(0, max - 1).trimEnd()}…` : s;
}

export function classifyChatFailure(text?: string | null): ChatFailure {
  const e = String(text || "");
  let kind: ChatFailure["kind"] = "other";
  let label = "执行出错";
  let hint = "重试可以从本轮重新开始；连续出现同一句报错请发给管理员。";
  /* 运行环境问题排在最前：它常被包在「LLM 调用失败：No module named ...」里 */
  if (/No module named|ModuleNotFoundError|ImportError|Traceback \(most recent call last\)|SyntaxError|PermissionError|Connection refused|ECONNREFUSED|后端已重启|Broken pipe/i.test(e)) {
    kind = "runtime"; label = "运行环境出错";
    hint = "Agent 的运行环境没准备好（缺模块、进程重启或权限不足），重跑通常能恢复；反复出现请把这段报错发给管理员。";
  } else if (/SensitiveContentDetected|PrivacyInformation|审核拦截|内容审核|合规拦|moderation|ContentPolicy|content_policy/i.test(e)) {
    kind = "moderation"; label = "内容审核拦截";
    hint = "这轮请求被上游内容安全拦下，原样重发不会成功；换参考图或改提示词再试。";
  } else if (/BackendBusy|实例忙|429|503|限流|重试 .* 次仍被限/i.test(e)) {
    kind = "busy"; label = "上游繁忙";
    hint = "上游排队或限流，不是内容问题，过一会儿重试即可。";
  } else if (/返回为空|没有返回内容|空回复/.test(e)) {
    kind = "empty"; label = "模型没有返回内容";
    hint = "这几轮模型都没有输出正文；再重试一次多半能出结果。";
  } else if (/超时|timeout|Timeout/.test(e)) {
    kind = "timeout"; label = "等待超时";
    hint = "上游长时间没有响应；生成任务仍在后台跑，重试只会重新发起本轮对话。";
  } else if (/LLM 调用失败|responses 失败|上游|拒答|refusal/i.test(e)) {
    kind = "llm"; label = "模型调用失败";
    hint = "上游这次调用没有跑完，平台已自动重试过；重试会从本轮重新开始。";
  }
  return { kind, label, hint, brief: trimLabel(label, failureBrief(e)) };
}

/* 摘要以归类开头时去掉归类（「内容审核拦截 内容审核拦截 …」读着像结巴） */
function trimLabel(label: string, brief: string): string {
  if (!brief.startsWith(label)) return brief;
  const rest = brief.slice(label.length).replace(/^[:：\s·]+/, "").trim();
  return rest || brief;
}

/** 这一条失败之后是否还有正常输出（说明 Agent 接着跑通了，不该当致命错误展示） */
export function recoveredAfter(events: { type: string }[], i: number): boolean {
  for (let j = i + 1; j < events.length; j++) {
    const t = events[j].type;
    if (t === "assistant" || t === "tool" || t === "product") return true;
  }
  return false;
}
