/* 对话里改画布的实时刷新：右侧面板（jobs/样本页）靠会话事件流决定什么时候重拉详情。
   写文件可能改的是画布/样本/特效组件本体（fx_src/src）；bash 可能刚跑完渲染、换素材或发布。
   读文件、查资料不改画布，不触发刷新——否则一次探索几十个 read 会白刷几十次详情。 */
const CANVAS_TOOLS = new Set(["write", "edit", "bash"]);

export function toolChangesCanvas(name: string | undefined | null): boolean {
  return !!name && CANVAS_TOOLS.has(name);
}
