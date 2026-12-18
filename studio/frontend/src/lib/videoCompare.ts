export type CompareVideo = { path: string; name: string; group: "会话素材" };
export type CompareControls = { seek(time: number, play?: boolean): void; toggle(): void; pause(): void };

export const finiteDuration = (duration: number | undefined): number =>
  Number.isFinite(duration) && Number(duration) > 0 ? Number(duration) : 0;

export function comparisonTime(time: number, duration: number): number {
  return Math.min(finiteDuration(duration), Math.max(0, Number.isFinite(time) ? time : 0));
}

export type CompareMedia = {
  duration: number;
  currentTime: number;
  seeking: boolean;
  pause(): void;
};

export function seekComparison(videos: Iterable<CompareMedia>, time: number, force = false): void {
  for (const video of videos) {
    if (!finiteDuration(video.duration)) continue;
    const target = comparisonTime(time, video.duration);
    if (time >= video.duration) video.pause();
    if ((force || !video.seeking) && Math.abs(video.currentTime - target) > (force ? 0.001 : 0.18)) {
      video.currentTime = target;
    }
  }
}
