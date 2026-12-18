import { useCallback, useEffect, useMemo, useRef, useState, type RefObject } from "react";
import { api, mediaUrl, posterUrl } from "@/lib/api";
import { comparisonTime, finiteDuration, seekComparison, type CompareControls, type CompareVideo } from "@/lib/videoCompare";
import { Button, ErrorBox, FadeImage, Icon, Spinner } from "@/components/ui";

type Props = {
  job: string;
  mainVideo: HTMLVideoElement | null;
  controls: RefObject<CompareControls | null>;
  onPlaybackChange: (playing: boolean) => void;
  onClose: () => void;
};
type MediaPage = { items: { path: string; name: string }[]; has_more: boolean; truncated: boolean };
const timecode = (time: number) => {
  const safe = Math.max(0, Number.isFinite(time) ? time : 0);
  return `${Math.floor(safe / 60)}:${String(Math.floor(safe % 60)).padStart(2, "0")}.${Math.floor(safe % 1 * 10)}`;
};

export default function VideoCompare({ job, mainVideo, controls, onPlaybackChange, onClose }: Props) {
  const [materials, setMaterials] = useState<CompareVideo[]>([]);
  const [offset, setOffset] = useState(0);
  const [more, setMore] = useState(false);
  const [truncated, setTruncated] = useState(false);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [retry, setRetry] = useState(0);
  const [query, setQuery] = useState("");
  const [selected, setSelected] = useState<CompareVideo | null>(null);
  const [mainDuration, setMainDuration] = useState(finiteDuration(mainVideo?.duration));
  const [rightDuration, setRightDuration] = useState(0);
  const [mediaError, setMediaError] = useState("");
  const [rightMuted, setRightMuted] = useState(true);
  const [current, setCurrent] = useState(mainVideo?.currentTime || 0);
  const [playing, setPlaying] = useState(false);
  const [buffering, setBuffering] = useState(false);
  const [playError, setPlayError] = useState("");
  const rightVideo = useRef<HTMLVideoElement | null>(null);
  const main = useRef(mainVideo);
  const intent = useRef(false);
  const clock = useRef(mainVideo?.currentTime || 0);
  const buffer = useRef(false);
  const starting = useRef(false);
  const generation = useRef(0);
  const mounted = useRef(true);
  const total = Math.max(mainDuration, rightDuration);
  const allReady = !!selected && mainDuration > 0 && rightDuration > 0 && !mediaError;
  const displayChoices = useMemo(() => materials.filter((item) => !query.trim()
    || `${item.name} ${item.path}`.toLowerCase().includes(query.trim().toLowerCase())), [materials, query]);
  const nodes = useCallback(() => [main.current, rightVideo.current].filter((video): video is HTMLVideoElement => !!video), []);
  const pauseAll = useCallback(() => nodes().forEach((video) => video.pause()), [nodes]);
  const stop = useCallback(() => {
    intent.current = false; buffer.current = false; generation.current += 1; starting.current = false;
    pauseAll(); setPlaying(false); setBuffering(false);
  }, [pauseAll]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setLoadError("");
    api<MediaPage>(`/api/jobs/${encodeURIComponent(job)}/session-media?kind=video&offset=${offset}&limit=100`, { signal: controller.signal })
      .then((data) => {
        if (controller.signal.aborted) return;
        const rows = data.items.map((item): CompareVideo => ({ ...item, group: "会话素材" }));
        setMaterials((old) => (offset === 0 ? rows : [...old, ...rows])
          .filter((row, i, list) => list.findIndex((item) => item.path === row.path) === i));
        setMore(data.has_more); setTruncated(data.truncated);
      })
      .catch((e) => { if (!controller.signal.aborted) setLoadError(`视频列表读取失败：${String(e)}`); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [job, offset, retry]);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false; intent.current = false; generation.current += 1;
      nodes().forEach((video) => video.pause()); onPlaybackChange(false);
    };
  }, [nodes, onPlaybackChange]);
  useEffect(() => { onPlaybackChange(playing); }, [playing, onPlaybackChange]);

  const start = useCallback(async () => {
    if (!intent.current || starting.current || !mounted.current) return;
    const active = nodes().filter((video) => finiteDuration(video.duration) && clock.current < video.duration - 0.001);
    if (!active.length) { stop(); return; }
    if (active.some((video) => video.readyState < 3 || video.seeking)) {
      buffer.current = true; pauseAll(); setBuffering(true); return;
    }
    starting.current = true;
    const token = generation.current;
    try {
      const rate = main.current?.playbackRate || 1;
      active.forEach((video) => { video.playbackRate = rate; });
      await Promise.all(active.map((video) => video.play()));
      if (!mounted.current || generation.current !== token || !intent.current) return;
      buffer.current = false; setBuffering(false); setPlaying(true); setPlayError("");
    } catch {
      if (mounted.current && generation.current === token) {
        stop(); setPlayError("视频暂时无法同步播放，请重试，或选择其他会话视频。");
      }
    } finally {
      if (generation.current === token) starting.current = false;
    }
  }, [nodes, pauseAll, stop]);
  const resumeReady = useCallback(() => { if (intent.current && buffer.current) void start(); }, [start]);
  const waiting = useCallback(() => {
    if (!intent.current) return;
    buffer.current = true; pauseAll(); setBuffering(true);
  }, [pauseAll]);

  useEffect(() => {
    const previous = main.current;
    if (previous !== mainVideo) { previous?.pause(); stop(); }
    main.current = mainVideo;
    if (!mainVideo) { setMainDuration(0); return; }
    mainVideo.pause();
    const metadata = () => setMainDuration(finiteDuration(mainVideo.duration));
    const failure = () => { stop(); setPlayError("左侧成片加载失败，请重新读取工单。"); };
    metadata();
    clock.current = mainVideo.currentTime || 0; setCurrent(clock.current);
    seekComparison(nodes(), clock.current, true);
    mainVideo.addEventListener("loadedmetadata", metadata);
    mainVideo.addEventListener("durationchange", metadata);
    mainVideo.addEventListener("waiting", waiting);
    mainVideo.addEventListener("canplay", resumeReady);
    mainVideo.addEventListener("seeked", resumeReady);
    mainVideo.addEventListener("error", failure);
    return () => {
      mainVideo.removeEventListener("loadedmetadata", metadata);
      mainVideo.removeEventListener("durationchange", metadata);
      mainVideo.removeEventListener("waiting", waiting);
      mainVideo.removeEventListener("canplay", resumeReady);
      mainVideo.removeEventListener("seeked", resumeReady);
      mainVideo.removeEventListener("error", failure);
    };
  }, [mainVideo, stop, waiting, resumeReady, nodes]);

  useEffect(() => {
    if (!playing || buffering) return;
    let frame = 0;
    const tick = () => {
      if (!intent.current || buffer.current) return;
      const pair = nodes();
      const leader = pair.reduce<HTMLVideoElement | null>((longest, video) =>
        finiteDuration(video.duration) > finiteDuration(longest?.duration) ? video : longest, null);
      if (!leader) return;
      const next = comparisonTime(leader.currentTime, total);
      clock.current = next; setCurrent(next);
      seekComparison(pair.filter((video) => video !== leader), next);
      if (next >= total - 0.015 || leader.ended) { clock.current = total; setCurrent(total); stop(); return; }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing, buffering, total, selected, nodes, stop]);

  const seek = useCallback((target: number, play?: boolean) => {
    const next = comparisonTime(target, total);
    const resume = play == null ? intent.current : play;
    stop(); clock.current = next; setCurrent(next); setPlayError("");
    seekComparison(nodes(), next, true);
    if (resume && allReady && next < total) {
      intent.current = true; buffer.current = true; setPlaying(true); setBuffering(true); void start();
    }
  }, [total, allReady, nodes, stop, start]);
  const togglePlay = useCallback(() => {
    if (intent.current) { stop(); return; }
    if (!allReady) return;
    const next = clock.current >= total - 0.015 ? 0 : clock.current;
    clock.current = next; setCurrent(next); setPlayError("");
    seekComparison(nodes(), next, true);
    intent.current = true; setPlaying(true); void start();
  }, [allReady, total, nodes, stop, start]);
  useEffect(() => {
    const bridge = { seek, toggle: togglePlay, pause: stop };
    controls.current = bridge;
    return () => { if (controls.current === bridge) controls.current = null; };
  }, [controls, seek, togglePlay, stop]);

  const bindRight = useCallback((video: HTMLVideoElement | null) => {
    if (!video) rightVideo.current?.pause();
    rightVideo.current = video;
  }, []);
  const choose = (item: CompareVideo) => {
    stop(); setPlayError(""); setMediaError(""); setRightDuration(0);
    const next = selected?.path === item.path ? null : item;
    setSelected(next);
    if (clock.current > mainDuration) {
      clock.current = mainDuration; setCurrent(mainDuration); seekComparison(nodes(), mainDuration, true);
    }
  };
  const metadata = (video: HTMLVideoElement) => {
    const duration = finiteDuration(video.duration);
    if (!duration) { setMediaError("无法读取视频时长"); return; }
    setRightDuration(duration); setMediaError("");
    const at = comparisonTime(clock.current, duration);
    if (Math.abs(video.currentTime - at) > 0.001) video.currentTime = at;
    resumeReady();
  };

  return <section className="flex min-h-0 min-w-0 flex-1 flex-col bg-bg/70" aria-label="视频对比扩展区">
    <header className="shrink-0 space-y-2 border-b border-line bg-card px-3 py-2.5">
      <div className="flex flex-wrap items-center gap-2">
        <span className="min-w-0 flex-1 text-[12px] font-medium text-ink3">左右视频对比</span>
        {buffering && <span className="inline-flex items-center gap-1 text-[11px] text-ink4"><Spinner size={11} />同步缓冲中…</span>}
        <Button size="sm" variant="primary" icon={playing ? "pause" : "play"} disabled={!allReady} onClick={togglePlay}
          aria-label={playing ? "暂停左右视频" : "同时播放左右视频"}>{playing ? "暂停" : "播放"}</Button>
        <Button size="sm" variant="ghost" icon="close" onClick={() => { stop(); onClose(); }} aria-label="关闭视频对比">关闭</Button>
      </div>
      <div className="flex items-center gap-2.5">
        <Button size="sm" variant="ghost" icon="replay" disabled={!allReady} onClick={() => seek(0)} aria-label="对比回到开头" />
        <input type="range" aria-label="统一视频进度" min={0} max={total || 1} step={0.01} value={Math.min(current, total || 1)}
          disabled={!allReady} onChange={(e) => seek(Number(e.target.value))} className="min-w-0 flex-1 cursor-pointer accent-acc disabled:cursor-default disabled:opacity-45" />
        <span className="shrink-0 font-mono text-[10px] tabular-nums text-ink3" aria-label="对比时间码">{timecode(current)} / {timecode(total)}</span>
      </div>
    </header>
    <div className="flex min-h-0 min-w-0 flex-1 flex-col sm:flex-row">
      <div className="flex min-h-[240px] min-w-0 flex-1 flex-col p-3" aria-label="右侧对比播放框">
        <div className="relative flex min-h-[200px] flex-1 items-center justify-center overflow-hidden rounded-2xl border border-line bg-stage shadow-card">
          {selected ? <>
            <video key={selected.path} ref={bindRight} src={mediaUrl(selected.path)} preload="auto" playsInline muted={rightMuted}
              aria-label={`右侧对比视频 ${selected.name}`} className="absolute inset-0 h-full w-full object-contain"
              onLoadedMetadata={(e) => metadata(e.currentTarget)} onDurationChange={(e) => {
                if (finiteDuration(e.currentTarget.duration)) metadata(e.currentTarget);
              }} onWaiting={waiting} onCanPlay={resumeReady} onSeeked={resumeReady}
              onError={() => { stop(); setMediaError("视频加载失败，请重新选择或换一个视频"); }} />
            {!rightDuration && !mediaError && <span className="pointer-events-none absolute text-white/70"><Spinner size={20} /></span>}
          </> : <div className="px-4 text-center text-[12px] leading-6 text-white/60"><Icon name="video" size={24} className="mx-auto mb-2" />从右侧列表选择一个视频</div>}
        </div>
        <div className="mt-2 flex min-w-0 items-center gap-2 rounded-xl border border-line bg-card px-3 py-2 text-[11px] text-ink3">
          <span className="min-w-0 flex-1 truncate" title={selected?.path}>{selected?.name || "尚未选择会话视频"}</span>
          {selected && <>
            <span className="shrink-0 font-mono text-[10px] text-ink4">{rightDuration ? timecode(rightDuration) : "读取时长…"}</span>
            <button type="button" aria-label={rightMuted ? "开启右侧视频声音" : "静音右侧视频"} onClick={() => setRightMuted(!rightMuted)}
              className={`rounded p-1 transition hover:bg-raise ${rightMuted ? "text-ink4" : "text-acc"}`}><Icon name="speaker" size={13} /></button>
          </>}
        </div>
        {selected && rightDuration > 0 && current >= rightDuration && <p className="mt-2 text-[10px] text-ink4">右侧已结束 · 停留末帧</p>}
        <p className="mt-2 text-[10px] leading-4 text-ink4">统一进度以左右较长视频为准，短视频结束后停留末帧。右侧默认静音。</p>
        {(mediaError || playError) && <ErrorBox text={mediaError || playError} className="mt-2" />}
      </div>
      <aside className="flex max-h-[240px] w-full shrink-0 flex-col border-t border-line bg-card sm:max-h-none sm:w-[180px] sm:border-l sm:border-t-0 xl:w-[208px]" aria-label="会话视频对比列表">
        <div className="shrink-0 space-y-2 border-b border-line p-2.5">
          <div className="flex items-center gap-1.5 text-[11px] font-medium text-ink3"><Icon name="video" size={13} />会话视频素材<span className="ml-auto font-normal text-ink4">{materials.length}</span></div>
          <input type="search" aria-label="搜索会话视频" placeholder="搜索视频名称" value={query} onChange={(e) => setQuery(e.target.value)}
            className="h-8 w-full rounded-lg border border-line bg-raise px-2 text-[11px] text-ink outline-none focus:border-acc/50" />
        </div>
        <div className="min-h-0 flex-1 space-y-2 overflow-y-auto p-2">
          {displayChoices.map((item) => <button key={item.path} type="button" aria-label={`选择会话视频 ${item.name}`} aria-pressed={selected?.path === item.path}
            onClick={() => choose(item)} title={item.path}
            className={`block w-full overflow-hidden rounded-lg border text-left transition ${selected?.path === item.path ? "border-acc bg-accs ring-1 ring-acc/20" : "border-line bg-card hover:border-acc/40"}`}>
            <FadeImage src={posterUrl(item.path, 240)} loading="lazy" alt="" className="aspect-video w-full bg-raise object-contain" />
            <span className="block truncate px-2 py-1.5 text-[11px] font-medium text-ink">{item.name}</span>
          </button>)}
          {!displayChoices.length && !loading && !loadError && <div className="px-2 py-4 text-[11px] text-ink4">{query ? "没有匹配的视频" : "暂无会话视频素材"}</div>}
          {loading && <div className="flex items-center gap-2 px-2 text-[11px] text-ink4"><Spinner size={12} />读取视频列表…</div>}
          {loadError && <ErrorBox text={loadError} onRetry={() => setRetry(retry + 1)} />}
          {truncated && <p className="px-2 text-[11px] text-warn">素材较多，当前列表未完整读取。</p>}
          {more && <Button size="sm" disabled={loading || !!loadError} onClick={() => setOffset(offset + 100)}>加载更多视频</Button>}
        </div>
      </aside>
    </div>
  </section>;
}
