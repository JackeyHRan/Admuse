import { useEffect, useState } from "react";
import { mediaUrl, posterUrl } from "@/lib/api";
import { Icon, IconButton } from "./ui";
import ReferenceVideo from "./ReferenceVideo";
import { videoWindowLabel, type VideoWindow } from "@/lib/videoWindow";

export type RefKind = "image" | "video" | "audio";
export type MediaRef = VideoWindow & {
  ref: string;
  file?: string | null;
  error?: string;
  kind?: RefKind;
  /* 参考视频/音频的语义位（「参考动作/运镜 · 0–5s」「音频参考」），卡片上用 */
  note?: string;
};

/* 生成规格的参考素材合集：参考图 + 参考视频 + 参考音频，顺序与画布 <Picture>/<Video>/<Audio> 编号一致 */
export function mediaRefsOf(spec?: {
  refs?: MediaRef[]; video_refs?: MediaRef[]; audio_ref?: MediaRef | null;
} | null, videoRefs?: MediaRef[] | null): MediaRef[] {
  return [...(spec?.refs || []), ...(videoRefs ?? spec?.video_refs ?? []), ...(spec?.audio_ref ? [spec.audio_ref] : [])];
}

/* 试听互斥：播放任一 audio 时暂停其它 audio（主视频 <video> 不受影响） */
function pauseOtherAudio(e: { currentTarget: HTMLAudioElement }) {
  const el = e.currentTarget;
  document.querySelectorAll("audio").forEach((a) => { if (a !== el) a.pause(); });
}

/* 参考素材缩略图行：命中→缩略图/视频首帧/音频块；未解析（未入库/资产缺失）→ 虚线占位带原因。
   onOpen 缺省 = 内置浮层（图放大 / 视频播放 / 音频播放）；传入则把图与视频的点击交给调用方
   （如聊天浮卡换主画面），音频始终在本组件内播。
   emptyHint：一条都没有时说清为什么（生成信息没取到 / 画布没写引用），否则整块会静默消失。 */
export default function RefThumbs({ refs, onOpen, emptyHint }: {
  refs?: MediaRef[];
  onOpen?: (file: string, ref: string, kind: RefKind, media: MediaRef) => void;
  emptyHint?: string;
}) {
  const [big, setBig] = useState<MediaRef | null>(null);
  const [durations, setDurations] = useState<Record<string, number>>({});
  useEffect(() => {
    if (!big) return;
    const close = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.stopImmediatePropagation(); setBig(null); }
    };
    window.addEventListener("keydown", close, true);
    return () => window.removeEventListener("keydown", close, true);
  }, [big]);
  if (!refs?.length) {
    if (!emptyHint) return null;
    return (
      <div>
        <div className="mb-1.5 flex items-center gap-2">
          <span className="text-[12px] font-medium text-ink3">参考图</span>
        </div>
        <div className="rounded-lg border border-dashed border-line2 px-3 py-2 text-[12px] leading-5 text-ink4">{emptyHint}</div>
      </div>
    );
  }
  const mixed = refs.some((r) => (r.kind || "image") !== "image");
  const open = (r: MediaRef) => {
    const kind: RefKind = r.kind || "image";
    if (kind !== "audio" && onOpen) { onOpen(r.file!, r.ref, kind, r); return; }
    setBig({ ...r, kind });
  };
  return (
    <div>
      <div className="mb-1.5 flex items-center gap-2">
        <span className="text-[12px] font-medium text-ink3">{mixed ? "参考素材" : "参考图"}</span>
        <span className="text-[11px] text-ink4">
          {mixed ? "生成时锚定这些图/视频/音频（点开看大图或播放）" : "生成时锚定这些图（点开看大图）"}
        </span>
      </div>
      <div className="flex flex-wrap gap-2">
        {refs.map((r) => {
          const kind: RefKind = r.kind || "image";
          const icon = kind === "video" ? "video" : kind === "audio" ? "music" : "image";
          const label = r.note || r.ref;
          const windowLabel = kind === "video" ? videoWindowLabel(r, durations[r.file || ""]) : "";
          const title = [r.ref, r.note, windowLabel && `引用区间 ${windowLabel}`, r.error].filter(Boolean).join(" · ");
          return r.file ? (
            <button key={`${kind}/${r.ref}/${r.start}/${r.end}`} onClick={() => open(r)} title={`${title}（点开播放）`}
              className={`group relative h-24 ${kind === "video" ? "w-28" : "w-16"} overflow-hidden rounded-lg border border-line bg-raise/60 transition hover:border-acc/60`}>
              {kind === "image" ? (
                <img src={posterUrl(r.file, 160)} alt={r.ref} className="h-full w-full object-cover" loading="lazy" decoding="async" />
              ) : kind === "video" ? (
                <>
                  <ReferenceVideo reference={r} src={mediaUrl(r.file)} muted playsInline
                    onLoadedMetadata={(e) => {
                      const duration = e.currentTarget.duration;
                      setDurations((prev) => prev[r.file!] === duration ? prev : { ...prev, [r.file!]: duration });
                    }}
                    className="pointer-events-none h-full w-full bg-black object-cover" />
                  <span className="absolute right-1 top-1 flex items-center gap-0.5 rounded bg-black/60 px-1 py-px text-[9px] leading-3 text-white/85">
                    <Icon name="video" size={9} />视频
                  </span>
                </>
              ) : (
                <span className="flex h-full w-full flex-col items-center justify-center gap-1 text-ink4">
                  <Icon name="music" size={16} />
                  <span className="text-[9px] leading-3">音频</span>
                </span>
              )}
              <span className="absolute inset-x-0 bottom-0 bg-black/70 px-1 py-px text-white/90">
                <span className="block truncate text-[9px]">{label}</span>
                {windowLabel && <span className="block whitespace-nowrap font-mono text-[11px]">{windowLabel}</span>}
              </span>
            </button>
          ) : (
            <div key={`${kind}/${r.ref}`} title={title || "未入库"}
              className="flex h-24 w-16 flex-col items-center justify-center gap-1 rounded-lg border border-dashed border-line2 px-1 text-center text-ink4">
              <Icon name={icon} size={14} />
              <span className="line-clamp-2 break-all text-[9px] leading-3">{r.note || r.ref}</span>
            </div>
          );
        })}
      </div>
      {big && (
        <div className="fixed inset-0 z-[60] flex items-center justify-center bg-black/80 p-6" onClick={() => setBig(null)}>
          <div className="max-h-full max-w-full" onClick={(e) => e.stopPropagation()}>
            {big.kind === "video" ? (
              <ReferenceVideo key={`${big.file}/${big.start}/${big.end}`} reference={big}
                src={mediaUrl(big.file!)} controls autoPlay showWindow
                className="max-h-[80vh] max-w-full rounded-lg bg-black object-contain" />
            ) : big.kind === "audio" ? (
              <div className="w-[min(560px,88vw)] rounded-xl border border-line bg-card p-4">
                <div className="mb-2 flex items-center gap-1.5 text-[12px] text-ink3">
                  <Icon name="music" size={14} />音频参考
                </div>
                <audio src={mediaUrl(big.file!)} controls autoPlay onPlay={pauseOtherAudio} className="w-full" />
              </div>
            ) : (
              <img src={mediaUrl(big.file!)} alt={big.ref} className="max-h-[85vh] max-w-full rounded-lg object-contain" />
            )}
            <div className="mt-2 text-center font-mono text-[12px] text-white/70">{big.ref}</div>
          </div>
          <IconButton icon="close" label="关闭" onClick={() => setBig(null)} className="absolute right-4 top-4" />
        </div>
      )}
    </div>
  );
}
