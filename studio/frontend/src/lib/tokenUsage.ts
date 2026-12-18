/* 会话 token 与花费累加。
   LLM 一步的 usage 落盘位置随这一步有没有正文而变：有正文落在 assistant 事件上，
   只调工具（无正文）的步骤落在该步首个 tool 事件上（后端 step_extras）。
   两边都要累加，只认 assistant 会把只调工具的步骤全部漏掉——长会话里那是绝大多数。

   一次请求的 prompt_tokens = 新增 + 缓存读 + 缓存写（按上游口径），
   三项分别计价，所以统计按「累计请求输入 → 三段 → 累计输出」摊开，金额能直接对上账单；
   只报「新增」会把带 prompt cache 的会话显示成几十个 token。 */

export interface UsageCost {
  model?: string; input_tokens: number; cache_read_tokens: number; cache_write_tokens: number;
  output_tokens: number; input_usd: number; cache_read_usd: number; cache_write_usd: number;
  output_usd: number; usd: number;
}

export interface UsageEvent {
  type?: string; model?: string;
  prompt_tokens?: number | null; completion_tokens?: number | null;
  cached_tokens?: number | null; cache_write_tokens?: number | null;
  post_tokens?: number | null;
  cost?: UsageCost | null;
}

export interface SessionTokenStats {
  /* 累计请求输入 = 缓存读 + 缓存写 + 新增 */
  promptTotal: number; cachedTotal: number; cacheWriteTotal: number; input: number;
  output: number;
  /* 缓存读占累计请求输入的比例；上游一次都没报缓存量（自部署模型）时为 null */
  cacheRate: number | null;
  cacheReported: number; usageEvents: number;
  ctx: number | null; lastPrompt: number | null; lastCached: number | null; lastWrite: number | null;
  costUsd: number; costInput: number; costCacheRead: number; costCacheWrite: number;
  costOutput: number; costUnpriced: number;
  /* 单价按后端算好的金额反推（金额 ÷ token × 1e6），不在前端复制价格表；
     会话里只用了一个计价模型时才给单价，混用模型时返回 null（加权平均价没有意义） */
  model: string | null;
  priceIn: number | null; priceCacheRead: number | null;
  priceCacheWrite: number | null; priceOut: number | null;
}

/* usage 可能挂的事件类型：assistant（有正文的步骤）与 tool（无正文的步骤） */
const USAGE_TYPES = new Set(["assistant", "tool"]);

export function carriesUsage(e: UsageEvent): boolean {
  return USAGE_TYPES.has(String(e.type || "")) && e.prompt_tokens != null;
}

export function sumTokenUsage(events: readonly UsageEvent[]): SessionTokenStats {
  let promptTotal = 0, cachedTotal = 0, cacheWriteTotal = 0, input = 0, output = 0;
  let ctx: number | null = null;
  let lastPrompt: number | null = null, lastCached: number | null = null, lastWrite: number | null = null;
  let cacheReported = 0, usageEvents = 0;
  let costUsd = 0, costInput = 0, costCacheRead = 0, costCacheWrite = 0, costOutput = 0;
  let costUnpriced = 0;
  /* 只有带 cost 的事件参与单价反推 */
  let paid = { input: 0, cacheRead: 0, cacheWrite: 0, output: 0 };
  const models = new Set<string>();
  for (const e of events) {
    if (e.type === "compaction" && e.post_tokens != null) ctx = e.post_tokens;
    if (!carriesUsage(e)) continue;
    usageEvents += 1;
    const prompt = e.prompt_tokens as number;
    const cached = e.cached_tokens || 0;
    const write = e.cache_write_tokens || 0;
    const fresh = Math.max(0, prompt - cached - write);
    const out = e.completion_tokens || 0;
    promptTotal += prompt;
    cachedTotal += cached;
    cacheWriteTotal += write;
    input += fresh;
    output += out;
    if (e.cached_tokens != null) cacheReported += 1;
    ctx = prompt;
    lastPrompt = prompt;
    lastCached = e.cached_tokens ?? null;
    lastWrite = e.cache_write_tokens ?? null;
    /* 花费只认后端按模型单价算好的金额（回放/直播同一口径）；未定价模型单独计数 */
    if (e.cost) {
      costUsd += e.cost.usd; costInput += e.cost.input_usd;
      costCacheRead += e.cost.cache_read_usd; costCacheWrite += e.cost.cache_write_usd;
      costOutput += e.cost.output_usd;
      paid = { input: paid.input + fresh, cacheRead: paid.cacheRead + cached,
        cacheWrite: paid.cacheWrite + write, output: paid.output + out };
      if (e.cost.model || e.model) models.add(String(e.cost.model || e.model));
    } else {
      costUnpriced += 1;
    }
  }
  const unit = (usd: number, tokens: number) => (tokens > 0 ? (usd / tokens) * 1e6 : null);
  const single = models.size === 1 ? [...models][0] : null;
  return {
    promptTotal, cachedTotal, cacheWriteTotal, input, output,
    /* 命中率用全部请求做分母：没报缓存量的那几次（真 miss）算 0 命中，不能从分母里消失 */
    cacheRate: cacheReported > 0 && promptTotal > 0 ? (cachedTotal / promptTotal) * 100 : null,
    cacheReported, usageEvents, ctx, lastPrompt, lastCached, lastWrite,
    costUsd, costInput, costCacheRead, costCacheWrite, costOutput, costUnpriced,
    model: single,
    priceIn: single ? unit(costInput, paid.input) : null,
    priceCacheRead: single ? unit(costCacheRead, paid.cacheRead) : null,
    priceCacheWrite: single ? unit(costCacheWrite, paid.cacheWrite) : null,
    priceOut: single ? unit(costOutput, paid.output) : null,
  };
}
