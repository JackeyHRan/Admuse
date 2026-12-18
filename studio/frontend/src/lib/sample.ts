/* 样本 = git 跟踪的样本源码。样本页就是工单页：在工单接口里以 sample-<样本id> 出现
   （样本 id 就是来源工单号，加前缀才不会撞上那张工单）。 */
export const SAMPLE_PREFIX = "sample-";

export function sampleIdOf(job: string | null | undefined): string {
  return job && job.startsWith(SAMPLE_PREFIX) ? job.slice(SAMPLE_PREFIX.length) : "";
}

export function sampleToken(id: string): string {
  return SAMPLE_PREFIX + id;
}

/* 打开工单页/样本页时新开会话要带的上下文引用：工单页用 @工单:<工单号>（后端把它展开成
   manifest/台账提示）；样本页用 @样本:<样本id> —— 样本是 git 跟踪的样本源码，
   @工单:sample-* 会让 agent 去 production/jobs 下找不存在的目录，按样本引用才对
   （agent 按 @样本 走 vk lookup sample --get <id>）。 */
export function ctxRefText(job: string | null | undefined): string {
  const id = sampleIdOf(job);
  if (id) return `@样本:${id}`;
  return job ? `@工单:${job}` : "";
}

/* 正文里是否已经点到这张单/这条样本：@引用、手打单号都算。样本页接受 sample-<id> 与裸样本号
   （样本 id 就是来源工单号）两种写法；按完整 token 匹配（J001 不命中 J0011），J 号大小写不敏感。 */
export function mentionsJob(text: string | null | undefined, job: string | null | undefined): boolean {
  const id = sampleIdOf(job) || (job || "");
  if (!id) return false;
  const esc = id.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  return new RegExp(`(^|[^\\w-])(?:sample-)?${esc}(?![\\w-])`, "i").test(text || "");
}

/* 会话首发兜底：正文没带上下文引用就补在最前面（用户把预填的 @ 删了、或换了别的话也算） */
export function withCtxRef(text: string, job: string | null | undefined): string {
  const ref = ctxRefText(job);
  if (!ref || mentionsJob(text, job)) return text;
  return text.trim() ? `${ref} ${text}` : ref;
}

/* 两个工单名是不是同一份内容：相等，或当前样本的 id 就是对方的工单号
   （样本 id = 来源工单号；样本页会话常把裸样本号记成“最后触碰的工单”）。
   用于画布跟随：切会话时不把样本页拽到同名生产工单上。 */
export function sameJob(a: string | null | undefined, b: string | null | undefined): boolean {
  if (!a || !b) return false;
  return (sampleIdOf(a) || a) === (sampleIdOf(b) || b);
}
