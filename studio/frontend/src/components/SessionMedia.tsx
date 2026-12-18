import { useEffect, useState } from "react";
import { api, mediaUrl, posterUrl } from "@/lib/api";
import { useJobRefresh } from "@/lib/assistantBus";
import { Button, ErrorBox, FadeImage, Icon, Modal, Spinner } from "@/components/ui";

type Kind = "video" | "audio" | "image";
type Media = { path: string; name: string; kind: Kind; bytes: number; mtime: number; source: string };
type Result = { items: Media[]; total: number; has_more: boolean; truncated: boolean };
const GROUPS: { kind: Kind; title: string; icon: string }[] = [
  { kind: "video", title: "视频素材", icon: "video" },
  { kind: "audio", title: "音频素材", icon: "music" },
  { kind: "image", title: "图片素材", icon: "image" },
];
const fileSize = (bytes: number) => bytes >= 1024 * 1024
  ? `${(bytes / (1024 * 1024)).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;

function InlineVideo({ item }: { item: Media }) {
  const [started, setStarted] = useState(false);
  return <div>
    {started ? (
      <video src={mediaUrl(item.path)} controls autoPlay playsInline preload="metadata"
        aria-label={`播放 ${item.name}`} className="block aspect-video w-full bg-black object-contain" />
    ) : (
      <button type="button" onClick={() => setStarted(true)} title={`播放 ${item.name}`} aria-label={`播放 ${item.name}`}
        className="group relative block aspect-video w-full overflow-hidden bg-raise">
        <FadeImage src={posterUrl(item.path, 320)} loading="lazy" alt={item.name}
          className="h-full w-full object-contain transition group-hover:scale-[1.02]" />
        <span className="absolute inset-0 flex items-center justify-center"><span className="rounded-full bg-black/50 p-2 text-white"><Icon name="play" size={17} /></span></span>
      </button>
    )}
    <div className="truncate px-2.5 pt-2 text-[12px] font-medium text-ink" title={item.path}>{item.name}</div>
  </div>;
}

function MediaGroup({ job, kind, title, icon }: { job: string; kind: Kind; title: string; icon: string }) {
  const [open, setOpen] = useState(false);
  return (
    <section>
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}
        className="flex min-h-10 w-full items-center gap-2 rounded-lg px-2 text-left text-[12px] font-medium text-ink3 transition hover:bg-raise hover:text-ink">
        <Icon name="chevron" size={13} className={`shrink-0 transition-transform ${open ? "" : "-rotate-90"}`} />
        <Icon name={icon} size={14} className="text-ink4" />{title}
      </button>
      {open && <MediaList job={job} kind={kind} title={title} />}
    </section>
  );
}

function MediaList({ job, kind, title }: { job: string; kind: Kind; title: string }) {
  const [data, setData] = useState<Result | null>(null);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [preview, setPreview] = useState<Media | null>(null);
  const refresh = useJobRefresh(job);
  useEffect(() => { setOffset(0); setData(null); }, [job, kind, refresh]);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    api<Result>(`/api/jobs/${encodeURIComponent(job)}/session-media?kind=${kind}&offset=${offset}&limit=48`, { signal: controller.signal })
      .then((next) => {
        if (controller.signal.aborted) return;
        setData((prev) => ({ ...next, items: offset === 0 ? next.items
          : [...(prev?.items || []), ...next.items].filter((item, i, rows) => rows.findIndex((row) => row.path === item.path) === i) }));
      })
      .catch((e) => { if (!controller.signal.aborted) setError(`素材读取失败：${String(e)}`); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [job, kind, offset, retry, refresh]);
  return (
    <div className="space-y-2 px-2 pb-3" aria-label={`${title}列表`}>
      {error && <ErrorBox text={error} onRetry={() => setRetry(retry + 1)} retrying={loading} />}
      {!data && loading && <div className="flex items-center gap-2 py-3 text-[12px] text-ink4"><Spinner size={13} />正在读取素材…</div>}
      {data && <>
        <div className="text-[11px] text-ink4">{data.truncated ? "已找到" : "共"} {data.total} 个{data.truncated ? "，素材较多，仅展示本次读取结果" : ""}</div>
        {!data.items.length && <div className="rounded-lg border border-dashed border-line2 px-3 py-2.5 text-[12px] text-ink4">暂无{title}</div>}
        <div className={kind === "audio" ? "space-y-2" : "grid grid-cols-2 gap-2"}>
          {data.items.map((item) => <div key={item.path} className="min-w-0 overflow-hidden rounded-lg border border-line bg-card">
            {kind === "audio" ? (
              <div className="p-2.5">
                <div className="truncate text-[12px] font-medium text-ink" title={item.path}>{item.name}</div>
                <audio src={mediaUrl(item.path)} controls preload="none" className="mt-2 h-8 w-full"
                  onPlay={(e) => document.querySelectorAll("audio").forEach((audio) => { if (audio !== e.currentTarget) audio.pause(); })} />
              </div>
            ) : kind === "video" ? <InlineVideo item={item} /> : (
              <button type="button" onClick={() => setPreview(item)} title={`预览 ${item.name}`}
                className="group block w-full text-left">
                <div className="relative aspect-video overflow-hidden bg-raise">
                  <FadeImage src={/\.svg$/i.test(item.path) ? mediaUrl(item.path) : posterUrl(item.path, 320)} loading="lazy" alt={item.name}
                    className="h-full w-full object-contain transition group-hover:scale-[1.02]" />
                </div>
                <div className="truncate px-2.5 pt-2 text-[12px] font-medium text-ink" title={item.path}>{item.name}</div>
              </button>
            )}
            <div className="flex min-w-0 items-center gap-2 px-2.5 pb-2 pt-1 text-[10px] text-ink4">
              <span className="min-w-0 flex-1 truncate" title={item.path}>{item.source} · {fileSize(item.bytes)}</span>
              <a href={mediaUrl(item.path)} download={item.name} title={`下载 ${item.name}`} aria-label={`下载 ${item.name}`}
                className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md transition hover:bg-raise hover:text-acc"><Icon name="download" size={12} /></a>
            </div>
          </div>)}
        </div>
        {data.has_more && <Button size="sm" variant="secondary" disabled={loading || !!error} onClick={() => setOffset(offset + 48)}>{loading ? "正在读取…" : "加载更多"}</Button>}
      </>}
      {preview && <Modal title={preview.name} subtitle={preview.path} onClose={() => setPreview(null)} wide>
        <img src={mediaUrl(preview.path)} alt={preview.name} className="mx-auto max-h-[65vh] max-w-full object-contain" />
      </Modal>}
    </div>
  );
}

export default function SessionMedia({ job }: { job: string }) {
  const [open, setOpen] = useState(false);
  return (
    <section className="border-t border-line pt-3">
      <button type="button" aria-expanded={open} onClick={() => setOpen(!open)}
        className="flex min-h-10 w-full items-center gap-2 rounded-lg px-1 text-left text-[12px] font-medium text-ink3 transition hover:bg-raise hover:text-ink">
        <Icon name="chevron" size={14} className={`shrink-0 transition-transform ${open ? "" : "-rotate-90"}`} />
        会话素材
      </button>
      {open && <div className="pl-2">{GROUPS.map((group) => <MediaGroup key={group.kind} job={job} {...group} />)}</div>}
    </section>
  );
}
