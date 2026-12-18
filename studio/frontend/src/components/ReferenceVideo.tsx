import { useState } from "react";
import type { VideoHTMLAttributes } from "react";
import Video from "./Video";
import { syncVideoWindow, videoWindowLabel, type VideoWindow } from "@/lib/videoWindow";

export default function ReferenceVideo({ reference, showWindow = false, ...props }:
  VideoHTMLAttributes<HTMLVideoElement> & { reference: VideoWindow; showWindow?: boolean }) {
  const [duration, setDuration] = useState<number>();
  const label = videoWindowLabel(reference, duration);
  return (
    <>
      <Video {...props} muted={reference.keep_audio === false || props.muted}
        onLoadedMetadata={(e) => {
          setDuration(e.currentTarget.duration);
          syncVideoWindow(e.currentTarget, reference, "loadedmetadata");
          props.onLoadedMetadata?.(e);
        }}
        onSeeking={(e) => syncVideoWindow(e.currentTarget, reference, "seeking")}
        onTimeUpdate={(e) => syncVideoWindow(e.currentTarget, reference, "timeupdate")}
        onPlay={(e) => syncVideoWindow(e.currentTarget, reference, "play")} />
      {showWindow && label && (
        <div className="mt-2 text-center font-mono text-[12px] text-white/80">
          引用区间 {label} · 播放限于此区间
        </div>
      )}
    </>
  );
}
