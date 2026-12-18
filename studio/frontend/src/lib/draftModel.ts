export interface ModelOption { key: string; model: string }

/** 只在服务端返回的可用清单里选；请求可用 key 或模型 id，不猜标签。 */
export function availableDraftModel(models: ModelOption[], requested?: string): string | null {
  if (!requested) return null;
  const direct = models.find((m) => m.key === requested);
  if (direct) return direct.key;
  const matches = models.filter((m) => m.model === requested);
  return matches.length === 1 ? matches[0].key : null;
}
