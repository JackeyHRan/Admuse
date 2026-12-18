export type VideoWindow = {
  start?: number | null;
  end?: number | null;
  max_duration?: number;
  keep_audio?: boolean;
};

export function videoWindow(ref: VideoWindow, duration?: number) {
  if (ref.start == null && ref.end == null && ref.max_duration == null) return null;
  let start = Number.isFinite(ref.start) ? Math.max(0, ref.start!) : 0;
  const sourceEnd = Number.isFinite(duration) && duration! > 0 ? duration! : Infinity;
  if (sourceEnd !== Infinity) start = Math.min(start, Math.max(0, sourceEnd - 0.05));
  let end = Number.isFinite(ref.end) ? ref.end! : Infinity;
  if (Number.isFinite(ref.max_duration) && ref.max_duration! > 0) end = Math.min(end, start + ref.max_duration!);
  end = Math.min(end, sourceEnd);
  return end > start ? { start, end } : null;
}

export function videoWindowLabel(ref: VideoWindow, duration?: number) {
  const window = videoWindow(ref, duration);
  if (!window) return "";
  const seconds = (n: number) => String(Math.round(n * 1000) / 1000);
  return Number.isFinite(window.end)
    ? `${seconds(window.start)}–${seconds(window.end)}s`
    : `${seconds(window.start)}s–片尾`;
}

export function syncVideoWindow(el: Pick<HTMLVideoElement, "duration" | "currentTime" | "pause">,
                                ref: VideoWindow, event: "loadedmetadata" | "seeking" | "timeupdate" | "play") {
  if (!Number.isFinite(el.duration) || el.duration <= 0) return;
  const window = videoWindow(ref, el.duration);
  if (!window) return;
  const { start, end } = window;
  if (event === "loadedmetadata" || (event === "play" && el.currentTime >= end)) {
    if (el.currentTime !== start) el.currentTime = start;
  } else if (el.currentTime < start) {
    el.currentTime = start;
  } else if (el.currentTime >= end) {
    if (el.currentTime > end) el.currentTime = end;
    if (event !== "seeking") el.pause();
  }
}
