type Version = { key: string; master?: string; run?: string };

export function isPublishedJob(job: { pending?: boolean; master?: unknown }): boolean {
  return !job.pending && typeof job.master === "string" && !!job.master.trim();
}

export function jobPreview(versions: Version[], latestKey: string, selectedKey: string) {
  const latest = versions.find((v) => v.key === latestKey);
  const version = versions.find((v) => v.key === selectedKey) || latest;
  return { version, historical: !!version && version.key !== latestKey };
}
