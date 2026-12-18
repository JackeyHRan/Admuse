import React, { memo, useEffect, useMemo, useRef, useState } from "react";
import { Handle, Position, useUpdateNodeInternals, type NodeProps } from "@xyflow/react";
import { Button, Icon, Spinner, Tag } from "@/components/ui";
import { searchCanvasLibrary } from "./api";
import {
  useCanvasActions,
  useNodeAgentClass,
  useNodeBusy,
  useNodeConflict,
  useNodeHighlighted,
  useNodeHydrated,
  useNodeIncomingSig,
  useNodePinned,
  useZoomLod,
} from "./context";
import {
  NodeConflictBar,
  NodeErrorBar,
  NodeFooterLinks,
  NodeHeader,
  NodeStatusDot,
  NodeTakeStrip,
  QuickChainHandle,
} from "./NodeParts";
import type { AudioNodeMode, CanvasFlowNode, LibraryVoiceItem } from "./types";
import {
  AUDIO_DURATION_OPTIONS,
  DEFAULT_VOICE_PRESETS,
  formatClockDuration,
  getNodeAudioSrc,
  TTS_SPEED_OPTIONS,
} from "./utils";

let cachedVoices: LibraryVoiceItem[] | null = null;
let voicesPromise: Promise<LibraryVoiceItem[]> | null = null;

function loadVoiceCatalog(): Promise<LibraryVoiceItem[]> {
  if (cachedVoices) return Promise.resolve(cachedVoices);
  if (!voicesPromise) {
    voicesPromise = searchCanvasLibrary<LibraryVoiceItem>("voice", "", 40)
      .then((rows) => {
        cachedVoices = rows.length > 0 ? rows : [...DEFAULT_VOICE_PRESETS];
        return cachedVoices;
      })
      .catch(() => [...DEFAULT_VOICE_PRESETS]);
  }
  return voicesPromise;
}

/** 轻量确定性 36 柱形波形（零第三方音频库，稳定 60fps） */
function buildWaveformBars(seedStr: string, count = 36): number[] {
  let hash = 2166136261;
  for (let i = 0; i < seedStr.length; i++) {
    hash ^= seedStr.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  const bars: number[] = [];
  for (let i = 0; i < count; i++) {
    hash = Math.imul(hash ^ (i * 2654435761), 1597334677);
    const norm = ((hash >>> 0) % 1000) / 1000;
    const envelope = Math.sin(((i + 0.5) / count) * Math.PI);
    const h = 0.22 + (0.35 + 0.65 * envelope) * norm * 0.78;
    bars.push(Math.min(1, Math.max(0.18, Number(h.toFixed(2)))));
  }
  return bars;
}

function AudioWaveformPlayer({
  src,
  seed,
  knownDuration,
}: {
  src: string | null;
  seed: string;
  knownDuration?: number | null;
}) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [playing, setPlaying] = useState(false);
  const [curTime, setCurTime] = useState(0);
  const [dur, setDur] = useState<number>(knownDuration || 0);
  const bars = useMemo(() => buildWaveformBars(seed || "audio"), [seed]);

  useEffect(() => {
    setPlaying(false);
    setCurTime(0);
    setDur(knownDuration || 0);
  }, [src, knownDuration]);

  const progress = dur > 0 ? Math.min(1, Math.max(0, curTime / dur)) : 0;

  const togglePlay = (e: React.MouseEvent) => {
    e.stopPropagation();
    const el = audioRef.current;
    if (!el || !src) return;
    if (el.paused) {
      document.querySelectorAll("audio").forEach((other) => {
        if (other !== el && !(other as HTMLAudioElement).paused) {
          (other as HTMLAudioElement).pause();
        }
      });
      void el.play().catch(() => {});
    } else {
      el.pause();
    }
  };

  const handleSeek = (e: React.MouseEvent<HTMLDivElement>) => {
    e.stopPropagation();
    const el = audioRef.current;
    if (!el || !src) return;
    const total = Number.isFinite(el.duration) && el.duration > 0 ? el.duration : dur;
    if (!total) return;
    const rect = e.currentTarget.getBoundingClientRect();
    const frac = Math.min(1, Math.max(0, (e.clientX - rect.left) / Math.max(1, rect.width)));
    el.currentTime = frac * total;
    setCurTime(el.currentTime);
  };

  return (
    <div className="nodrag flex h-[44px] items-center gap-2 rounded-xl border border-line bg-raise/75 px-2">
      {src && (
        <audio
          ref={audioRef}
          src={src}
          preload="metadata"
          className="nodrag hidden"
          onLoadedMetadata={(e) => {
            if (Number.isFinite(e.currentTarget.duration) && e.currentTarget.duration > 0) {
              setDur(e.currentTarget.duration);
            }
          }}
          onTimeUpdate={(e) => setCurTime(e.currentTarget.currentTime)}
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onEnded={() => {
            setPlaying(false);
            setCurTime(0);
          }}
        />
      )}
      <button
        type="button"
        disabled={!src}
        onClick={togglePlay}
        title={src ? (playing ? "暂停试听" : "试听音频") : "暂无可播放音频"}
        aria-label={playing ? "暂停" : "播放"}
        className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full transition active:scale-95 disabled:pointer-events-none disabled:opacity-40 ${
          playing
            ? "bg-ok text-white shadow-xs"
            : "bg-card text-ink2 ring-1 ring-inset ring-line hover:text-okd"
        }`}>
        <Icon name={playing ? "pause" : "play"} size={12} className={playing ? "" : "ml-0.5"} />
      </button>

      <div
        role="slider"
        aria-label="音频波形进度"
        aria-valuemin={0}
        aria-valuemax={Math.round(dur)}
        aria-valuenow={Math.round(curTime)}
        tabIndex={src ? 0 : -1}
        onClick={handleSeek}
        className={`flex h-7 min-w-0 flex-1 items-center gap-[2px] ${src ? "cursor-pointer" : "opacity-45"}`}>
        {bars.map((h, i) => {
          const filled = src && (i + 0.5) / bars.length <= progress;
          return (
            <span
              key={i}
              style={{ height: `${Math.round(h * 100)}%` }}
              className={`flex-1 rounded-full transition-colors duration-100 ${
                filled
                  ? "bg-ok"
                  : src
                    ? "bg-ink4/35 hover:bg-ok/55"
                    : "bg-line2/80"
              }`}
            />
          );
        })}
      </div>

      <span className="shrink-0 select-text cursor-text font-mono text-[10.5px] text-ink3">
        {formatClockDuration(curTime)}/{formatClockDuration(dur)}
      </span>
    </div>
  );
}

function AudioNodeInner({ id, data, selected }: NodeProps<CanvasFlowNode>) {
  const actions = useCanvasActions();
  const hydrated = useNodeHydrated(id);
  const conflict = useNodeConflict(id);
  const busy = useNodeBusy(id);
  const highlighted = useNodeHighlighted(id);
  const agentClass = useNodeAgentClass(id);
  const pinned = useNodePinned(id);
  const lod = useZoomLod();
  const isOverview = lod === "overview";
  useNodeIncomingSig(id);

  const updateNodeInternals = useUpdateNodeInternals();
  const audioMode: AudioNodeMode = (data.audio_mode as AudioNodeMode) || "bgm_generate";
  const showRefHandle = audioMode === "bgm_generate";

  useEffect(() => {
    updateNodeInternals(id);
  }, [id, showRefHandle, isOverview, updateNodeInternals]);

  const [voices, setVoices] = useState<LibraryVoiceItem[]>(() => cachedVoices || [...DEFAULT_VOICE_PRESETS]);
  const [lyricsOpen, setLyricsOpen] = useState(Boolean(data.lyrics));
  const audioFileInputRef = useRef<HTMLInputElement>(null);

  const expanded = selected || pinned;
  const incoming = actions.store.getIncoming(id);
  const liveNode: CanvasFlowNode = { id, type: "audio", position: { x: 0, y: 0 }, data };
  const dirty = actions.store.getDirty(liveNode);

  useEffect(() => {
    if (expanded && audioMode === "tts" && !cachedVoices) {
      void loadVoiceCatalog().then((list) => setVoices(list));
    }
  }, [expanded, audioMode]);

  const audioInfo = getNodeAudioSrc(liveNode, hydrated);
  const takes = hydrated?.takes || [];
  const status = hydrated?.status;
  const isRunning = status === "queued" || status === "running" || status === "waiting_agent";
  const musicModel = (data.music_model as string) || "acestep";
  const instrumental = data.instrumental !== false;
  const musicDuration = Number(data.duration) || 30;
  const ttsEngine = (data.tts_engine as "volcano" | "qwen3") || "volcano";
  const voiceType = (data.voice_type as string) || voices[0]?.id || "BV701_streaming";
  const ttsSpeed = Number(data.tts_speed) || 1.0;

  const hasCloudUrl = audioInfo.hasCloudUrl;
  const localOnlyWarning = Boolean(audioInfo.src && !hasCloudUrl && audioMode !== "tts");

  const modeMeta =
    audioMode === "bgm_library"
      ? { label: "BGM 库", icon: "music", tone: "ok" as const }
      : audioMode === "tts"
        ? { label: "AI 配音", icon: "mic", tone: "violet" as const }
        : audioMode === "upload"
          ? { label: "本地音频", icon: "upload", tone: "default" as const }
          : { label: "AI 作曲", icon: "music", tone: "ok" as const };

  const summaryPreview =
    audioMode === "bgm_library"
      ? [data.bgm_name || data.bgm_id, data.bgm_artist, data.bgm_mood].filter(Boolean).join(" · ")
      : (data.draft_prompt || "").trim() ||
        (audioInfo.file ? audioInfo.file.split("/").pop() : "");

  // Overview LOD (< 0.35): 保留真实 <Handle> 锚点确保连线不消失
  if (isOverview) {
    return (
      <div
        className={`canvas-node-card relative w-[296px] select-none p-3 ${
          selected ? "canvas-node-card-selected" : ""
        } ${agentClass}`}>
        {showRefHandle && (
          <Handle
            type="target"
            position={Position.Left}
            id="audio_ref"
            isConnectable={false}
            className="!pointer-events-none !h-2 !w-2 !border-0 !bg-transparent !opacity-0"
          />
        )}
        <Handle
          type="source"
          position={Position.Right}
          id="out"
          className="canvas-handle canvas-handle-audio"
        />
        <div className="flex items-center gap-2.5">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-oks text-okd">
            <Icon name={modeMeta.icon} size={18} />
          </span>
          <div className="min-w-0 flex-1">
            <div className="truncate text-[14px] font-semibold text-ink">
              {data.title || modeMeta.label}
            </div>
            <div className="mt-0.5 flex items-center gap-1.5 text-[11.5px] text-ink3">
              <span>{modeMeta.label}</span>
              {audioInfo.duration ? (
                <span className="font-mono">{formatClockDuration(audioInfo.duration)}</span>
              ) : null}
            </div>
          </div>
          <NodeStatusDot status={status} />
        </div>
      </div>
    );
  }

  return (
    <div
      className={`canvas-node-card relative w-[296px] select-none ${
        selected ? "canvas-node-card-selected" : ""
      } ${highlighted ? "canvas-node-focus-flash" : ""} ${agentClass}`}>
      {/* 可选音频参考输入（用于 AI 作曲续写/翻唱；标签外挂左侧不遮挡波形） */}
      {showRefHandle && (
        <div
          className="pointer-events-none absolute -left-[6px] top-[72px] z-10 flex items-center"
          title="连接参考音频（可选，用于风格参考/续写）">
          <span
            className={`canvas-handle-label pointer-events-none absolute right-[18px] whitespace-nowrap rounded-full border px-1.5 py-0.5 text-[10px] font-medium leading-none shadow-xs ${
              incoming.audioRefEdge
                ? "border-ok/40 bg-card text-okd"
                : "border-line bg-card/95 text-ink4"
            }`}>
            音频参考
          </span>
          <Handle
            type="target"
            position={Position.Left}
            id="audio_ref"
            className={`canvas-handle pointer-events-auto !static !transform-none ${
              incoming.audioRefEdge ? "canvas-handle-audio" : ""
            }`}
          />
        </div>
      )}

      {/* 右侧绿色音频输出端口 + 快捷串联 + */}
      <QuickChainHandle
        nodeId={id}
        top={72}
        tone="green"
        label="音频"
        title="拖线连入智能成片（BGM / 旁白）或 H3 视频（音频参考），或点 + 快捷串联"
      />

      <NodeHeader
        icon={modeMeta.icon}
        title={data.title}
        fallbackTitle={modeMeta.label}
        badge={<Tag tone={modeMeta.tone}>{modeMeta.label}</Tag>}
        status={status}
        progressText={hydrated?.progress_text}
        selected={selected}
        pinned={pinned}
        onTogglePin={() => actions.store.togglePinned(id)}
        onSendToAgent={() => actions.sendNodeToAgent(id)}
        onRename={(next) => actions.updateNodeData(id, { title: next }, { recordUndo: true })}
        onDuplicate={() => actions.duplicateNodes([id])}
        onDelete={() => actions.deleteNode(id)}
      />

      <div className="space-y-2.5 p-2.5">
        {/* 44px 轻量波形迷你播放器（静息与展开态均直接可试听） */}
        <AudioWaveformPlayer
          src={audioInfo.src}
          seed={`${id}:${audioInfo.file || data.bgm_id || data.title || ""}`}
          knownDuration={audioInfo.duration}
        />

        {/* 未上传云端显式提示（遵守 #59 #7：本地音频无法喂给远程渲染 BgmCue，但可作旁白或口型参考） */}
        {localOnlyWarning && (
          <div className="flex items-center gap-1.5 rounded-lg border border-warn/30 bg-warns px-2 py-1 text-[10.5px] font-medium text-warnd">
            <Icon name="alert" size={11.5} className="shrink-0" />
            <span>未上传云端，不可作背景配乐（可作旁白或音频参考）</span>
          </div>
        )}

        {/* 静息紧凑摘要（未选中且未固定时零下拉框、零 .grad-cta 噪音） */}
        {!expanded && (
          <div className="flex items-center justify-between gap-2 px-0.5 text-[11.5px] text-ink3">
            <span className="min-w-0 flex-1 truncate">
              {summaryPreview || (audioMode === "bgm_library" ? "点击选中后从 BGM 库挑选" : "点击选中配置音频参数")}
            </span>
            {audioMode === "bgm_generate" && (
              <span className="shrink-0 rounded-md bg-raise px-1.5 py-0.5 font-mono text-[10px] text-ink4">
                {musicModel === "suno" ? "Suno" : "ACE"} · {musicDuration}s
              </span>
            )}
            {audioMode === "tts" && (
              <span className="shrink-0 rounded-md bg-raise px-1.5 py-0.5 font-mono text-[10px] text-ink4">
                {ttsSpeed}x
              </span>
            )}
          </div>
        )}

        {/* 展开编辑控制区（仅选中或钉住时渐进披露） */}
        {expanded && lod !== "compact" && (
          <>
            {/* 三段式音频模式切换（DESIGN.md §4 分段胶囊） */}
            <div className="nodrag grid grid-cols-3 gap-0.5 rounded-[10px] bg-black/[0.05] p-0.5">
              {(
                [
                  { key: "bgm_generate", label: "AI 作曲" },
                  { key: "bgm_library", label: "BGM 库" },
                  { key: "tts", label: "配音/上传" },
                ] as const
              ).map((tab) => {
                const active =
                  tab.key === "tts"
                    ? audioMode === "tts" || audioMode === "upload"
                    : audioMode === tab.key;
                return (
                  <button
                    key={tab.key}
                    type="button"
                    onClick={() => actions.switchAudioMode(id, tab.key)}
                    className={`h-6 rounded-[8px] text-[11.5px] font-medium transition ${
                      active
                        ? "bg-card text-ink shadow-xs"
                        : "text-ink3 hover:text-ink"
                    }`}>
                    {tab.label}
                  </button>
                );
              })}
            </div>

            {/* 模式 1：AI 作曲（acestep 默认 / suno） */}
            {audioMode === "bgm_generate" && (
              <div className="nodrag space-y-2">
                <div className="grid grid-cols-2 gap-1.5">
                  <label className="min-w-0">
                    <span className="mb-0.5 block text-[10.5px] text-ink4">作曲模型</span>
                    <select
                      value={musicModel}
                      disabled={isRunning}
                      onChange={(e) =>
                        actions.updateNodeData(
                          id,
                          { music_model: e.target.value },
                          { recordUndo: true },
                        )
                      }
                      className="h-7 w-full rounded-lg border border-line bg-raise pl-2 pr-5 text-[11.5px] font-medium text-ink2 outline-none focus:border-acc focus:bg-card disabled:opacity-45">
                      <option value="acestep">ACE-Step（默认）</option>
                      <option value="suno">Suno</option>
                    </select>
                  </label>
                  <label className="min-w-0">
                    <span className="mb-0.5 block text-[10.5px] text-ink4">时长</span>
                    <select
                      value={musicDuration}
                      disabled={isRunning}
                      onChange={(e) =>
                        actions.updateNodeData(
                          id,
                          { duration: Number(e.target.value) },
                          { recordUndo: true },
                        )
                      }
                      className="h-7 w-full rounded-lg border border-line bg-raise pl-2 pr-5 font-mono text-[11.5px] font-medium text-ink2 outline-none focus:border-acc focus:bg-card disabled:opacity-45">
                      {AUDIO_DURATION_OPTIONS.map((sec) => (
                        <option key={sec} value={sec}>
                          {sec}s
                        </option>
                      ))}
                    </select>
                  </label>
                </div>

                <textarea
                  rows={2}
                  value={data.draft_prompt ?? ""}
                  onChange={(e) => actions.updateNodeData(id, { draft_prompt: e.target.value })}
                  placeholder="描述曲风、情绪、乐器与节奏，如：悬疑短剧弦乐推进，低沉钢琴铺底…"
                  className="nodrag nowheel block w-full resize-y rounded-xl border border-line bg-raise/70 px-2.5 py-1.5 text-[16px] leading-5 text-ink outline-none transition placeholder:text-ink4 focus:border-acc focus:bg-card focus:shadow-[0_0_0_3px_var(--color-accs)] md:text-[12.5px]"
                />

                <div className="flex items-center justify-between gap-2 rounded-lg bg-raise/60 px-2 py-1 text-[11px] text-ink2">
                  <label className="flex cursor-pointer items-center gap-1.5">
                    <input
                      type="checkbox"
                      checked={instrumental}
                      onChange={(e) => {
                        const inst = e.target.checked;
                        actions.updateNodeData(id, { instrumental: inst }, { recordUndo: true });
                        if (!inst) setLyricsOpen(true);
                      }}
                      className="h-3.5 w-3.5 accent-[var(--color-ok)]"
                    />
                    <span>纯音乐（无人声）</span>
                  </label>
                  {!instrumental && (
                    <button
                      type="button"
                      onClick={() => setLyricsOpen((v) => !v)}
                      className="text-[11px] font-medium text-acc hover:underline">
                      {lyricsOpen ? "收起歌词" : "编辑歌词"}
                    </button>
                  )}
                </div>

                {!instrumental && lyricsOpen && (
                  <textarea
                    rows={3}
                    value={(data.lyrics as string) ?? ""}
                    onChange={(e) => actions.updateNodeData(id, { lyrics: e.target.value })}
                    placeholder="输入人声歌词（每句一行）…"
                    className="nodrag nowheel block w-full resize-y rounded-xl border border-line bg-raise/70 px-2.5 py-1.5 text-[16px] leading-4 text-ink outline-none placeholder:text-ink4 focus:border-acc focus:bg-card md:text-[12px]"
                  />
                )}
              </div>
            )}

            {/* 模式 2：BGM 库（免生成计费） */}
            {audioMode === "bgm_library" && (
              <div className="nodrag space-y-2">
                {data.bgm_id ? (
                  <div className="rounded-xl border border-line bg-raise/60 px-2.5 py-2 text-[11.5px]">
                    <div className="truncate font-semibold text-ink">
                      {data.bgm_name || data.bgm_id}
                    </div>
                    <div className="mt-0.5 truncate text-[10.5px] text-ink3">
                      {[data.bgm_artist, data.bgm_mood].filter(Boolean).join(" · ") || "Studio 曲库直引 · 零生成耗时"}
                    </div>
                  </div>
                ) : (
                  <div className="rounded-xl border border-dashed border-line2 bg-bg/50 px-3 py-2.5 text-center text-[11.5px] text-ink3">
                    从 Studio BGM 曲库挑选免计费配乐
                  </div>
                )}
                <Button
                  size="sm"
                  variant="primary"
                  icon="music"
                  className="w-full"
                  onClick={() => actions.openLibraryPicker({ kind: "bgm", targetNodeId: id })}>
                  {data.bgm_id ? "更换曲库 BGM" : "打开 BGM 库挑选"}
                </Button>
              </div>
            )}

            {/* 模式 3：AI 配音 / 本地上传 */}
            {(audioMode === "tts" || audioMode === "upload") && (
              <div className="nodrag space-y-2">
                <div className="flex items-center gap-1 text-[11px]">
                  <button
                    type="button"
                    onClick={() => actions.switchAudioMode(id, "tts")}
                    className={`rounded-md px-2 py-0.5 font-medium transition ${
                      audioMode === "tts"
                        ? "bg-violets text-violetd"
                        : "bg-raise text-ink3 hover:text-ink"
                    }`}>
                    AI 配音 (TTS)
                  </button>
                  <button
                    type="button"
                    onClick={() => actions.switchAudioMode(id, "upload")}
                    className={`rounded-md px-2 py-0.5 font-medium transition ${
                      audioMode === "upload"
                        ? "bg-accs text-accd"
                        : "bg-raise text-ink3 hover:text-ink"
                    }`}>
                    本地上传
                  </button>
                </div>

                {audioMode === "tts" ? (
                  <>
                    <div className="grid grid-cols-3 gap-1.5">
                      <label className="col-span-2 min-w-0">
                        <span className="mb-0.5 block text-[10.5px] text-ink4">音色</span>
                        <select
                          value={ttsEngine === "qwen3" ? "qwen3_custom" : voiceType}
                          disabled={isRunning}
                          onChange={(e) => {
                            const val = e.target.value;
                            if (val === "qwen3_custom") {
                              actions.updateNodeData(
                                id,
                                { tts_engine: "qwen3" },
                                { recordUndo: true },
                              );
                            } else {
                              const picked = voices.find((v) => v.id === val);
                              actions.updateNodeData(
                                id,
                                {
                                  tts_engine: picked?.engine || "volcano",
                                  voice_type: val,
                                  voice_label: picked?.name,
                                },
                                { recordUndo: true },
                              );
                            }
                          }}
                          className="h-7 w-full rounded-lg border border-line bg-raise pl-2 pr-5 text-[11.5px] font-medium text-ink2 outline-none focus:border-acc focus:bg-card disabled:opacity-45">
                          {voices.map((v) => (
                            <option key={v.id} value={v.id}>
                              {v.name}
                            </option>
                          ))}
                          <option value="qwen3_custom">人设克隆音色 (Qwen3)</option>
                        </select>
                      </label>
                      <label className="min-w-0">
                        <span className="mb-0.5 block text-[10.5px] text-ink4">语速</span>
                        <select
                          value={ttsSpeed}
                          disabled={isRunning}
                          onChange={(e) =>
                            actions.updateNodeData(
                              id,
                              { tts_speed: Number(e.target.value) },
                              { recordUndo: true },
                            )
                          }
                          className="h-7 w-full rounded-lg border border-line bg-raise pl-2 pr-5 font-mono text-[11.5px] font-medium text-ink2 outline-none focus:border-acc focus:bg-card disabled:opacity-45">
                          {TTS_SPEED_OPTIONS.map((sp) => (
                            <option key={sp} value={sp}>
                              {sp}x
                            </option>
                          ))}
                        </select>
                      </label>
                    </div>

                    {ttsEngine === "qwen3" && (
                      <input
                        value={(data.persona_id as string) ?? ""}
                        onChange={(e) =>
                          actions.updateNodeData(id, { persona_id: e.target.value.trim() })
                        }
                        placeholder="输入人设编号（如 NP0001）使用其音色"
                        className="nodrag h-7 w-full rounded-lg border border-line bg-raise px-2 font-mono text-[12px] text-ink outline-none focus:border-acc focus:bg-card"
                      />
                    )}

                    <textarea
                      rows={2}
                      value={data.draft_prompt ?? ""}
                      onChange={(e) => actions.updateNodeData(id, { draft_prompt: e.target.value })}
                      placeholder="输入旁白或口播配音台词…"
                      className="nodrag nowheel block w-full resize-y rounded-xl border border-line bg-raise/70 px-2.5 py-1.5 text-[16px] leading-5 text-ink outline-none placeholder:text-ink4 focus:border-acc focus:bg-card focus:shadow-[0_0_0_3px_var(--color-accs)] md:text-[12.5px]"
                    />
                  </>
                ) : (
                  <div className="space-y-1.5">
                    <input
                      ref={audioFileInputRef}
                      type="file"
                      accept="audio/*,.mp3,.wav,.m4a,.ogg,.flac"
                      className="hidden"
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        e.target.value = "";
                        if (f) void actions.uploadAudioForNode(id, f);
                      }}
                    />
                    <Button
                      size="sm"
                      variant="secondary"
                      icon={busy === "uploading" ? undefined : "upload"}
                      disabled={busy === "uploading"}
                      onClick={() => audioFileInputRef.current?.click()}
                      className="w-full">
                      {busy === "uploading" ? (
                        <>
                          <Spinner size={11} />
                          <span>上传音频中…</span>
                        </>
                      ) : audioInfo.file ? (
                        "替换本地音频 (.mp3 / .wav)"
                      ) : (
                        "上传本地音频 (.mp3 / .wav)"
                      )}
                    </Button>
                  </div>
                )}
              </div>
            )}

            {/* 历史候选版本（slot_kind="audio"） */}
            <NodeTakeStrip
              takes={takes}
              activeTakeId={hydrated?.active_take_id}
              busy={busy === "picking" || isRunning}
              onPick={(tid) => void actions.pickNodeTake(id, tid, "audio")}
            />

            {isRunning && hydrated?.progress_text && (
              <div className="flex items-center gap-1.5 rounded-lg bg-raise px-2.5 py-1.5 text-[11px] text-ink3">
                <Spinner size={11} />
                <span className="min-w-0 flex-1 truncate">{hydrated.progress_text}</span>
              </div>
            )}

            {conflict && (
              <NodeConflictBar
                conflict={conflict}
                busy={busy === "applying"}
                onAcceptLatest={() => void actions.resolveConflict(id, "accept_latest")}
                onForceMine={() => void actions.resolveConflict(id, "force_mine")}
              />
            )}

            {status === "failed" && hydrated?.error && (
              <NodeErrorBar
                error={hydrated.error}
                retrying={busy === "generating"}
                onRetry={() =>
                  void actions.generateNode(id, dirty.hasResult ? "regenerate" : "generate")
                }
              />
            )}

            {/* 仅选中/展开的生成模式音频卡显示 .grad-cta（遵守单 CTA 原则） */}
            {(audioMode === "bgm_generate" || audioMode === "tts") && (
              <Button
                size="sm"
                variant={selected ? "cta" : "primary"}
                icon={isRunning || busy === "generating" ? undefined : "sparkles"}
                disabled={isRunning || busy === "generating"}
                onClick={() =>
                  void actions.generateNode(id, dirty.hasResult ? "regenerate" : "generate")
                }
                className="nodrag w-full">
                {(isRunning || busy === "generating") && (
                  <Spinner size={12} className="text-white" />
                )}
                {isRunning
                  ? status === "queued"
                    ? "排队中…"
                    : "生成中…"
                  : audioMode === "tts"
                    ? dirty.hasResult
                      ? "重新合成配音"
                      : "生成 AI 配音"
                    : dirty.hasResult
                      ? "重新作曲"
                      : "生成 AI 音乐"}
              </Button>
            )}
          </>
        )}
      </div>

      {expanded && (
        <NodeFooterLinks
          jobId={data.job_id || hydrated?.job_id}
          openingChat={busy === "opening_chat"}
          onOpenChat={() => void actions.openNodeChat(id)}
          onOpenJob={() => {
            const jid = data.job_id || hydrated?.job_id;
            if (jid) actions.openJobDetail(jid);
          }}
        />
      )}
    </div>
  );
}

export const AudioNode = memo(AudioNodeInner);
