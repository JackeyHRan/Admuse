import { useLayoutEffect, useRef, useState } from "react";
import { Button, Icon, Modal, Spinner } from "@/components/ui";
import { ctxRefText } from "@/lib/sample";
import { useFeedbackDrag, type FeedbackRegion } from "@/lib/useFeedbackDrag";
import type { FxElementRef } from "@/lib/fxScene";

export type FeedbackRange = { start: number; end: number };
type FeedbackItem = { name: string; start: number; end?: number };
export type FeedbackTrack = { label: string; items: FeedbackItem[] };
export type FrameFeedbackTarget = {
  kind: "frame"; time: number; frame: HTMLCanvasElement | null;
  region?: FeedbackRegion; waiting?: boolean; error?: string;
  /** 画面上点中的那个元素（花字/字幕/角标/整镜）：时间窗与位置都用它的 */
  element?: FxElementRef;
};
export type FeedbackTarget =
  | FrameFeedbackTarget
  | { kind: "range"; range: FeedbackRange };

const clamp = (value: number, max: number) => Math.min(max, Math.max(0, value));
const millis = (seconds: number) => Math.round(seconds * 1000);
const frameTime = (index: number, fps: number) => millis(index / fps) / 1000;

function timecode(seconds: number) {
  const ms = millis(seconds);
  return `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, "0")}.${String(ms % 1000).padStart(3, "0")}`;
}

export function rangeLabel({ start, end }: FeedbackRange) {
  return `${timecode(start)}–${timecode(end)}`;
}

export function feedbackRange(first: number, last: number, total: number, fps: number): FeedbackRange {
  const scale = fps || 100;
  const snap = (t: number) => clamp(frameTime(Math.round(t * scale), scale), total);
  const start = snap(Math.min(first, last));
  const end = snap(Math.max(first, last));
  if (start < end) return { start, end };
  return start < total
    ? { start, end: clamp(frameTime(Math.round(start * scale) + 1, scale), total) }
    : { start: Math.max(0, frameTime(Math.round(total * scale) - 1, scale)), end: total };
}

export function videoPictureBounds(video: HTMLVideoElement, box = video.getBoundingClientRect()): FeedbackRegion {
  if (!video.videoWidth || !video.videoHeight) return box;
  const scale = Math.min(box.width / video.videoWidth, box.height / video.videoHeight);
  const width = video.videoWidth * scale, height = video.videoHeight * scale;
  return { left: box.left + (box.width - width) / 2, top: box.top + (box.height - height) / 2, width, height };
}

/* 记录要截的时刻，画面本身异步取：浏览器要先解码出那一帧才有像素可画。
   从没播过的视频直接 drawImage 拿到的是全黑——画面上看到的还是 poster，不是视频帧。
   所以调用方在原地 seek 一帧、等 seeked 之后再调 drawFeedbackFrame。 */
export function captureFeedbackFrame(video: HTMLVideoElement, region?: FeedbackRegion, time?: number): FrameFeedbackTarget {
  if (!video.paused) video.pause();
  return { kind: "frame", time: time ?? video.currentTime, frame: null, region, waiting: true };
}

/* 只在该时刻的画面已经解码后调用（seeked / 播放中）：此时 drawImage 才是真实画面。 */
export function drawFeedbackFrame(video: HTMLVideoElement, target: FrameFeedbackTarget): FrameFeedbackTarget {
  if (!video.videoWidth || video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA) {
    return { ...target, waiting: false, error: "这一帧还没解码出来。可以等画面显示后重新截图，或按播放时间反馈。" };
  }
  try {
    const frame = document.createElement("canvas");
    const scale = Math.min(1, 1280 / Math.max(video.videoWidth, video.videoHeight));
    frame.width = Math.max(1, Math.round(video.videoWidth * scale));
    frame.height = Math.max(1, Math.round(video.videoHeight * scale));
    const context = frame.getContext("2d");
    if (!context) throw new Error();
    context.drawImage(video, 0, 0, frame.width, frame.height);
    context.getImageData(0, 0, 1, 1);
    return { ...target, waiting: false, frame, error: undefined };
  } catch {
    return { ...target, waiting: false, frame: null, error: "浏览器无法截取此视频。仍可填写时间与区域反馈。" };
  }
}

function elementsInRange(tracks: FeedbackTrack[], range: FeedbackRange) {
  return tracks.map(({ label, items }) => ({
    label,
    items: items.filter(({ start, end }) =>
      end === undefined ? start >= range.start && start < range.end
        : end > start && start < range.end && end > range.start)
      .sort((a, b) => a.start - b.start)
      .map(({ name, start, end }) => `${name}（${end === undefined ? timecode(start) : rangeLabel({ start, end })}）`),
  })).filter(({ items }) => items.length > 0);
}

export function FrameRegionOutline({ region }: { region: FeedbackRegion }) {
  return <span aria-hidden className="pointer-events-none absolute border-2 border-acc ring-1 ring-white"
    style={{ left: `${region.left * 100}%`, top: `${region.top * 100}%`, width: `${region.width * 100}%`, height: `${region.height * 100}%` }} />;
}

function FrameSelection({ frame, region, onRegion }: {
  frame: HTMLCanvasElement; region: FeedbackRegion | null; onRegion: (region: FeedbackRegion | null) => void;
}) {
  const preview = useRef<HTMLCanvasElement>(null);
  const drag = useFeedbackDrag({ onSelect: onRegion });
  const outline = drag.selection?.region || region;
  useLayoutEffect(() => {
    preview.current?.getContext("2d")?.drawImage(frame, 0, 0);
  }, [frame]);
  return <>
    <div className="mb-2 flex items-center justify-between gap-2">
      <span className="text-[12px] text-ink3">{region ? "可拖动重画选框" : "在截图上拖动，可框出要修改的区域"}</span>
      {region && <Button variant="ghost" size="sm" onClick={() => onRegion(null)}>清除选框</Button>}
    </div>
    <div className="flex justify-center rounded-xl bg-stage p-2">
      <div {...drag.handlers} className="relative cursor-crosshair touch-none select-none"
        style={{ width: `min(100%, ${frame.width}px, ${38 * frame.width / frame.height}dvh)` }}>
        <canvas ref={preview} width={frame.width} height={frame.height}
          className="block h-auto w-full" aria-label="当前成片截图" />
        {outline && <FrameRegionOutline region={outline} />}
      </div>
    </div>
  </>;
}

async function screenshotFile(frame: HTMLCanvasElement, region: FeedbackRegion | null, name: string) {
  const image = document.createElement("canvas");
  image.width = frame.width;
  image.height = frame.height;
  const context = image.getContext("2d");
  if (!context) throw new Error();
  context.drawImage(frame, 0, 0);
  if (region) {
    const bounds = [region.left * image.width, region.top * image.height, region.width * image.width, region.height * image.height] as const;
    context.strokeStyle = "white";
    context.lineWidth = 5;
    context.strokeRect(...bounds);
    context.strokeStyle = getComputedStyle(document.documentElement).getPropertyValue("--color-acc").trim() || "#007aff";
    context.lineWidth = 3;
    context.strokeRect(...bounds);
  }
  const blob = await new Promise<Blob | null>((resolve) => image.toBlob(resolve, "image/png"));
  if (!blob) throw new Error();
  return new File([blob], name, { type: "image/png" });
}

export default function JobFeedback({ job, version, target, tracks, precision, total, fps, shot, onRequestShot, onClose, onDraft }: {
  job: string; version: string; target: FeedbackTarget; tracks: FeedbackTrack[];
  precision: "exact" | "approximate" | "unavailable"; total: number; fps: number;
  /** 时间段反馈里可展开的标注截图（默认不展示，也不随反馈发出） */
  shot?: FrameFeedbackTarget | null;
  onRequestShot?: () => void;
  onClose: () => void; onDraft: (text: string, image?: File) => void;
}) {
  const [note, setNote] = useState("");
  const [showShot, setShowShot] = useState(false);
  const [region, setRegion] = useState<FeedbackRegion | null>(target.kind === "frame" ? target.region || null : null);
  const [start, setStart] = useState(target.kind === "range" ? String(target.range.start) : "");
  const [end, setEnd] = useState(target.kind === "range" ? String(target.range.end) : "");
  const [preparing, setPreparing] = useState(false);
  const [error, setError] = useState("");
  const active = useRef(false);
  const noteRef = useRef<HTMLTextAreaElement>(null);
  // 弹窗一出来就把光标放进备注：拖选完直接打字，不用再点一次。
  useLayoutEffect(() => {
    active.current = true;
    noteRef.current?.focus();
    return () => { active.current = false; };
  }, []);
  const frame = target.kind === "frame" ? target.frame : null;
  const waitingForFrame = target.kind === "frame" && target.waiting;
  const element = target.kind === "frame" ? target.element || null : null;
  const frameRate = fps || 1000;
  const frameIndex = target.kind === "frame" ? Math.floor((target.time + 0.0005) * frameRate) : 0;
  const frameStart = total > 0 ? Math.min(frameIndex, Math.max(0, Math.round(total * frameRate) - 1)) : frameIndex;
  const validRange = !!start && !!end && Number(start) >= 0 && Number(end) <= total && Number(end) > Number(start);
  /* 点中元素时，反馈说的是这个元素的整个生命周期，不是单独一帧 */
  const elementRange = element && element.endSec > element.startSec
    ? { start: element.startSec, end: element.endSec } : null;
  const range = target.kind === "frame"
    ? elementRange || { start: frameTime(frameStart, frameRate), end: frameTime(frameStart + 1, frameRate) }
    : validRange ? feedbackRange(Number(start), Number(end), total, fps) : null;
  const found = range ? elementsInRange(tracks, range) : [];
  const timing = target.kind === "frame" ? timecode(target.time) : range ? rangeLabel(range) : "";
  const timeNotice = precision === "approximate" ? "轨道时间为旧版估算，字幕明细暂不可用。"
    : precision === "unavailable" ? "此版本没有可用的轨道明细。" : "";

  async function fillDraft() {
    if (!range || preparing) return;
    setPreparing(true);
    setError("");
    try {
      const image = frame ? await screenshotFile(frame, region, `截图-${job}-${millis(target.kind === "frame" ? target.time : 0)}ms.png`) : undefined;
      if (!active.current) return;
      const ref = ctxRefText(job);
      const intro = target.kind === "frame"
        ? `请看一下 ${ref} 版本 ${version} 在 ${timing} 的画面${image ? "（附截图）" : ""}。`
        : `请看一下 ${ref} 版本 ${version} 在 ${timing} 这段成片。`;
      /* 元素级反馈：把"点的是哪个元素"说清楚，比"左边多少百分比"更好对齐 */
      const picked = element
        ? element.role === "shot"
          ? `我要说的是这个镜头的整体：${element.title}（${rangeLabel({ start: element.startSec, end: element.endSec })}）。`
          : `我点中的是画面上的${element.title}${element.detail ? `（${element.detail}，出现在 ${rangeLabel({ start: element.startSec, end: element.endSec })}）` : ""}。`
        : "";
      /* 时间段反馈的标注截图只用来描述位置，不随反馈发出（image 只在帧模式产出） */
      const shotAt = target.kind === "range" && region ? timecode(shot?.time ?? range.start) : "";
      /* 没被手动改过的框就是元素框，文案按元素说 */
      const isElementBox = !!element?.region && !!region
        && Math.abs(region.left - element.region.left) < 1e-3
        && Math.abs(region.top - element.region.top) < 1e-3
        && Math.abs(region.width - element.region.width) < 1e-3
        && Math.abs(region.height - element.region.height) < 1e-3;
      const areaName = isElementBox
        ? (element?.stale ? "元素框（这一版由旧版特效渲染，只能当参考）" : "元素框")
        : image ? "截图中的选框" : "我选中的区域";
      const position = region
        ? target.kind === "frame"
          ? `${areaName}从画面左侧 ${Math.round(region.left * 100)}%、顶部 ${Math.round(region.top * 100)}% 开始，宽约 ${Math.round(region.width * 100)}%、高约 ${Math.round(region.height * 100)}%。`
          : `我在 ${shotAt} 这一帧框出的区域，从画面左侧 ${Math.round(region.left * 100)}%、顶部 ${Math.round(region.top * 100)}% 开始，宽约 ${Math.round(region.width * 100)}%、高约 ${Math.round(region.height * 100)}%。`
        : "";
      const context = found.length
        ? ["这个位置涉及的时间轴元素如下，请结合修改要求判断具体要调整的内容。",
          ...found.map(({ label, items }) => `- ${label}：${items.join("、")}`)].join("\n")
        : precision !== "unavailable" ? "时间轴在此位置没有匹配的元素。" : "";
      const text = [intro, picked, note.trim() ? `我希望这样修改：${note.trim()}` : "", position, context, timeNotice].filter(Boolean).join("\n");
      onDraft(text, image);
    } catch {
      if (active.current) setError("截图生成失败，请重试。");
    } finally {
      if (active.current) setPreparing(false);
    }
  }

  const toggleShot = () => {
    if (showShot) { setShowShot(false); setRegion(null); return; }   // 收起时清掉选框：不留看不见却在起作用的位置
    setShowShot(true);
    if (!shot) onRequestShot?.();
  };

  return <Modal title={target.kind === "frame" ? (element ? "元素反馈" : "截图反馈") : "时间段反馈"}
    subtitle={[timing, job, `版本 ${version}`].filter(Boolean).join(" · ")} onClose={onClose} closeImmediately
    footer={<>
      {error && <span role="alert" className="mr-auto text-[12px] text-badd">{error}</span>}
      <Button variant="secondary" onClick={onClose}>取消</Button>
      <Button variant="primary" icon={preparing ? undefined : "chat"} onClick={() => void fillDraft()} disabled={!range || preparing || waitingForFrame}>
        {preparing && <Spinner size={14} />}
        {preparing ? "正在整理反馈…" : "填入对话"}
      </Button>
    </>}>
    <div className="space-y-4">
      {element && <div className="flex items-start gap-2 rounded-xl border border-acc/30 bg-accs/55 px-3 py-2 text-[12px] leading-5">
        <Icon name={element.role === "shot" ? "film" : "layers"} size={13} className="mt-0.5 shrink-0 text-accd" />
        <div className="min-w-0">
          <div className="truncate font-medium text-ink" title={element.title}>{element.title}</div>
          <div className="truncate text-[11.5px] text-ink3">
            {element.detail ? `${element.detail} · ` : ""}{rangeLabel({ start: element.startSec, end: element.endSec })}
          </div>
          {element.stale && <div className="text-[11px] text-warn">这一版成片由旧版特效渲染，框只能当参考</div>}
        </div>
      </div>}
      {frame && <div><FrameSelection frame={frame} region={region} onRegion={setRegion} /></div>}
      {waitingForFrame && <p role="status" className="flex items-center gap-2 rounded-lg bg-raise p-2.5 text-[12px] text-ink3"><Spinner size={13} />正在截取所选画面…</p>}
      {target.kind === "frame" && target.error && <p role="status" className="rounded-lg bg-raise p-2.5 text-[12px] text-ink3">{target.error}</p>}
      {target.kind === "range" && <div className="grid grid-cols-2 gap-3">
        {([{ label: "开始时间（秒）", value: start, onChange: setStart }, { label: "结束时间（秒）", value: end, onChange: setEnd }]).map(({ label, value, onChange }) => (
          <label key={label} className="min-w-0 text-[12px] font-medium text-ink3">
            {label}
            <input type="number" min={0} max={total} step="any" value={value} onChange={(e) => onChange(e.target.value)}
              className="mt-1 h-9 w-full rounded-lg border border-line bg-card px-2.5 font-mono text-[16px] text-ink outline-none focus:border-acc sm:text-[13px]" />
          </label>
        ))}
        {!range && <p role="status" className="col-span-2 text-[12px] text-badd">请输入有效的起止时间，结束时间须晚于开始时间且在成片时长内。</p>}
      </div>}
      {/* 时间段反馈：可选展开的截图标注；默认收起，位置只写成文字，不随反馈发图 */}
      {target.kind === "range" && (showShot ? <div className="rounded-xl border border-line bg-raise/40 px-3 pb-3 pt-2">
        <div className="mb-2 flex items-center gap-1.5 text-[12px] font-medium text-ink2">
          <Icon name="image" size={13} />截图标注
          <span className="font-normal text-ink4">只看位置，不随反馈发图</span>
          <button type="button" onClick={toggleShot}
            className="ml-auto rounded-md px-1.5 py-0.5 text-[11.5px] font-normal text-ink3 transition hover:bg-card hover:text-ink">
            收起
          </button>
        </div>
        {shot?.waiting && <p role="status" className="flex items-center gap-2 text-[12px] text-ink3"><Spinner size={12} />正在截取这一帧…</p>}
        {shot?.frame && <FrameSelection frame={shot.frame} region={region} onRegion={setRegion} />}
        {shot?.error && <p role="status" className="text-[12px] text-ink3">{shot.error}</p>}
        {!shot && !!onRequestShot && <p className="text-[12px] text-ink3">正在准备画面…</p>}
      </div> : <div>
        <button type="button" onClick={toggleShot} aria-expanded={false}
          className="inline-flex h-7 items-center gap-1.5 rounded-lg border border-line bg-card px-2.5 text-[12px] font-medium text-ink3 transition hover:border-acc/45 hover:text-ink">
          <Icon name="image" size={12} />截图标注
          <Icon name="chevron" size={11} className="-rotate-90" />
        </button>
        {region && <span className="ml-2 font-mono text-[11px] text-ink4">已框选</span>}
      </div>)}
      <label className="block text-[13px] font-medium text-ink2">
        希望怎么修改（可选）
        <textarea ref={noteRef} rows={2} value={note} onChange={(e) => setNote(e.target.value)}
          placeholder={target.kind === "frame" ? "例如，把框里的花字往上移一点" : "例如，这段背景音乐压低一点，突出人声"}
          className="mt-1 block w-full resize-y rounded-lg border border-line bg-card px-3 py-2 text-[16px] font-normal text-ink outline-none placeholder:text-ink4 focus:border-acc focus:ring-2 focus:ring-accs sm:text-[14px]" />
      </label>
      <div className="rounded-xl border border-line bg-raise/45 px-3 py-2.5">
        <div className="mb-1 flex items-center gap-1.5 text-[12px] font-medium text-ink2"><Icon name="layers" size={13} />相关轨道元素</div>
        {found.length > 0 && <dl className="max-h-32 space-y-1 overflow-auto text-[12px] leading-5 text-ink3">
          {found.map(({ label, items }) => <div key={label} className="flex gap-2">
            <dt className="w-12 shrink-0 font-medium text-ink2">{label}</dt>
            <dd className="min-w-0 break-words">{items.join("、")}</dd>
          </div>)}
        </dl>}
        {timeNotice && <p className="text-[12px] text-ink3">{timeNotice}</p>}
        {range && !found.length && precision !== "unavailable" && <p className="text-[12px] text-ink3">此处没有匹配的轨道元素。</p>}
      </div>
    </div>
  </Modal>;
}
