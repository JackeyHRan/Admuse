import React, { memo, useEffect, useMemo, useState } from "react";
import { Handle, Position, useUpdateNodeInternals, type NodeProps } from "@xyflow/react";
import { posterUrl } from "@/lib/api";
import { askConfirm } from "@/lib/assistantBus";
import { Button, Icon, Spinner, Tag } from "@/components/ui";
import {
  useCanvasActions,
  useNodeAgentClass,
  useNodeBusy,
  useNodeConflict,
  useNodeHighlighted,
  useNodeHydrated,
  useNodeIncomingSig,
  useSmartFilmLiveSig,
  useZoomLod,
} from "./context";
import {
  NodeConflictBar,
  NodeErrorBar,
  NodeFooterLinks,
  NodeHeader,
  NodeStatusDot,
  NodeVideoPlayer,
} from "./NodeParts";
import type {
  AspectRatio,
  CanvasFlowNode,
  SmartFilmTransition,
  SubtitleStyle,
} from "./types";
import {
  computeClientSmartFilmReadiness,
  DEFAULT_FPS,
  formatClockDuration,
  getNodeAudioSrc,
  getNodeVideoFile,
  resolveOrderedSmartFilmShots,
  SUBTITLE_STYLE_OPTIONS,
  TRANSITION_OPTIONS,
} from "./utils";

function SmartFilmNodeInner({ id, data, selected }: NodeProps<CanvasFlowNode>) {
  const actions = useCanvasActions();
  const hydrated = useNodeHydrated(id);
  const conflict = useNodeConflict(id);
  const busy = useNodeBusy(id);
  const highlighted = useNodeHighlighted(id);
  const agentClass = useNodeAgentClass(id);
  const lod = useZoomLod();
  const isOverview = lod === "overview";
  const updateNodeInternals = useUpdateNodeInternals();
  useNodeIncomingSig(id);
  const liveSig = useSmartFilmLiveSig(id);

  useEffect(() => {
    updateNodeInternals(id);
  }, [id, isOverview, updateNodeInternals]);

  const [packagingOpen, setPackagingOpen] = useState(false);
  const [dragShotId, setDragShotId] = useState<string | null>(null);
  const [dragOverId, setDragOverId] = useState<string | null>(null);

  const allNodes = actions.store.getNodes();
  const allEdges = actions.store.getEdges();
  const hydratedAll = actions.store.getHydratedAll();

  const liveNode: CanvasFlowNode = { id, type: "smart_film", position: { x: 0, y: 0 }, data };
  const incoming = actions.store.getIncoming(id);
  const orderedShots = useMemo(
    () => resolveOrderedSmartFilmShots(liveNode, allNodes, allEdges),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [id, data.shot_order, allNodes, allEdges],
  );
  const readiness = useMemo(
    () => computeClientSmartFilmReadiness(liveNode, allNodes, allEdges, hydratedAll),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [id, data.shot_order, data.film_aspect, allNodes, allEdges, hydratedAll, liveSig],
  );

  const mutedSet = useMemo(
    () => new Set(Array.isArray(data.muted_shots) ? data.muted_shots : []),
    [data.muted_shots],
  );

  const filmAspect: "9:16" | "16:9" = data.film_aspect === "16:9" ? "16:9" : "9:16";
  const transition: SmartFilmTransition = (data.transition as SmartFilmTransition) || "";
  const subtitlesEnabled = Boolean(data.subtitles_enabled);
  const subtitleStyle: SubtitleStyle = (data.subtitle_style as SubtitleStyle) || "stroke_shadow";
  const keepSourceAudio = data.keep_source_audio !== false;
  const bgmLevelDbfs =
    typeof data.bgm_level_dbfs === "number" ? data.bgm_level_dbfs : -28;
  const trimBreath = Boolean(data.trim_breath);

  const versions = hydrated?.versions || [];
  const selectedVer =
    (data.pinned_version_key && versions.find((v) => v.key === data.pinned_version_key)) ||
    versions[0] ||
    null;
  const finalFile = selectedVer?.file || hydrated?.active_file || null;
  const finalFps = selectedVer?.fps || DEFAULT_FPS;

  const status = hydrated?.status;
  const isRunning = status === "queued" || status === "running" || status === "waiting_agent";

  // 检验已连入 BGM/VO 音频节点是否有云端 URL（遵守 #59 #7）
  const nodesById = useMemo(() => new Map(allNodes.map((n) => [n.id, n])), [allNodes]);
  const bgmNodes = incoming.bgmEdges
    .map((e) => nodesById.get(e.source))
    .filter((n): n is CanvasFlowNode => Boolean(n));
  const voNodes = incoming.voEdges
    .map((e) => nodesById.get(e.source))
    .filter((n): n is CanvasFlowNode => Boolean(n));

  // 仅校验背景配乐 BGM 节点的云端 URL/bgm_id（与 be-v2 对齐：vo 旁白由服务端本地物化为 Sfx，不要求云端 URL）
  const localOnlyAudioTitles = bgmNodes
    .filter((an) => {
      const a = getNodeAudioSrc(an, hydratedAll[an.id]);
      return Boolean(a.src && !a.hasCloudUrl);
    })
    .map((an) => an.data.title || "BGM");

  const hasDialogueShots = orderedShots.some((s) => Boolean((s.data.dialogue_text || "").trim()));

  const commitOrder = (nextIds: string[]) => {
    actions.updateNodeData(id, { shot_order: nextIds }, { recordUndo: true });
  };

  const moveShot = (index: number, delta: -1 | 1) => {
    const nextIdx = index + delta;
    if (nextIdx < 0 || nextIdx >= orderedShots.length) return;
    const ids = orderedShots.map((s) => s.id);
    const [moved] = ids.splice(index, 1);
    ids.splice(nextIdx, 0, moved);
    commitOrder(ids);
  };

  const reorderByDrop = (fromId: string, toId: string) => {
    if (!fromId || !toId || fromId === toId) return;
    const ids = orderedShots.map((s) => s.id);
    const fromIdx = ids.indexOf(fromId);
    const toIdx = ids.indexOf(toId);
    if (fromIdx === -1 || toIdx === -1) return;
    const [moved] = ids.splice(fromIdx, 1);
    ids.splice(toIdx, 0, moved);
    commitOrder(ids);
  };

  const toggleShotMute = (shotId: string) => {
    const next = new Set(mutedSet);
    if (next.has(shotId)) next.delete(shotId);
    else next.add(shotId);
    actions.updateNodeData(id, { muted_shots: Array.from(next) }, { recordUndo: true });
  };

  const handleRenderSmartFilm = async () => {
    if (readiness.ready_shots === 0 || localOnlyAudioTitles.length > 0) return;
    if (readiness.ready_shots < readiness.total_shots) {
      const ok = await askConfirm({
        title: `当前仅有 ${readiness.ready_shots} / ${readiness.total_shots} 个分镜就绪`,
        desc: "未生成的分镜将不会进入本次预览合成。你也可以取消并先点「一键生成缺失上游」补齐全部镜头。",
        confirmText: `先用 ${readiness.ready_shots} 个镜头合成`,
        cancelText: "取消",
      });
      if (!ok) return;
    }
    void actions.generateNode(id, "render");
  };

  // Overview LOD (< 0.35): 保留真实 <Handle> 锚点确保连线不消失
  if (isOverview) {
    return (
      <div
        className={`canvas-node-card relative w-[448px] select-none p-4 ${
          selected ? "canvas-node-card-selected" : ""
        } ${agentClass}`}>
        <Handle
          type="target"
          position={Position.Left}
          id="shots"
          style={{ top: "28%" }}
          isConnectable={false}
          className="!pointer-events-none !h-2 !w-2 !border-0 !bg-transparent !opacity-0"
        />
        <Handle
          type="target"
          position={Position.Left}
          id="bgm"
          style={{ top: "52%" }}
          isConnectable={false}
          className="!pointer-events-none !h-2 !w-2 !border-0 !bg-transparent !opacity-0"
        />
        <Handle
          type="target"
          position={Position.Left}
          id="vo"
          style={{ top: "76%" }}
          isConnectable={false}
          className="!pointer-events-none !h-2 !w-2 !border-0 !bg-transparent !opacity-0"
        />
        <Handle
          type="source"
          position={Position.Right}
          id="out"
          className="canvas-handle"
        />
        <div className="flex items-center gap-3">
          <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-accs text-acc">
            <Icon name="clapperboard" size={22} />
          </span>
          <div className="min-w-0 flex-1">
            <div className="truncate text-[16px] font-semibold text-ink">
              {data.title || "智能成片"}
            </div>
            <div className="mt-0.5 font-mono text-[12px] text-ink3">
              {readiness.ready_shots}/{readiness.total_shots} 镜 · {formatClockDuration(readiness.total_duration_s)} · {filmAspect}
            </div>
          </div>
          <NodeStatusDot status={status} />
        </div>
      </div>
    );
  }

  return (
    <div
      className={`canvas-node-card relative w-[448px] select-none ${
        selected ? "canvas-node-card-selected" : ""
      } ${highlighted ? "canvas-node-focus-flash" : ""} ${agentClass}`}>
      {/* 左侧三层语义汇聚端口：分镜序列 / 背景配乐 / 旁白总轨（标签外挂左侧，绝不遮挡卡内文字） */}
      <div
        className="pointer-events-none absolute -left-[6px] top-[72px] z-10 flex items-center"
        title="连接多个分镜视频或带入成片（按下方条带顺序剪辑拼接）">
        <span
          className={`canvas-handle-label pointer-events-none absolute right-[18px] whitespace-nowrap rounded-full border px-1.5 py-0.5 text-[10px] font-medium leading-none shadow-xs ${
            orderedShots.length > 0
              ? "border-acc/35 bg-card text-accd"
              : "border-line bg-card/95 text-ink4"
          }`}>
          分镜序列{orderedShots.length > 0 ? ` ${orderedShots.length}` : ""}
        </span>
        <Handle
          type="target"
          position={Position.Left}
          id="shots"
          className={`canvas-handle pointer-events-auto !static !transform-none ${
            orderedShots.length > 0 ? "canvas-handle-connected" : ""
          }`}
        />
      </div>

      <div
        className="pointer-events-none absolute -left-[6px] top-[112px] z-10 flex items-center"
        title="连接背景配乐 AudioNode（建议 1 条主 BGM）">
        <span
          className={`canvas-handle-label pointer-events-none absolute right-[18px] whitespace-nowrap rounded-full border px-1.5 py-0.5 text-[10px] font-medium leading-none shadow-xs ${
            bgmNodes.length > 0
              ? "border-ok/40 bg-card text-okd"
              : "border-line bg-card/95 text-ink4"
          }`}>
          背景配乐{bgmNodes.length > 0 ? ` ${bgmNodes.length}` : ""}
        </span>
        <Handle
          type="target"
          position={Position.Left}
          id="bgm"
          className={`canvas-handle pointer-events-auto !static !transform-none ${
            bgmNodes.length > 0 ? "canvas-handle-audio" : ""
          }`}
        />
      </div>

      <div
        className="pointer-events-none absolute -left-[6px] top-[152px] z-10 flex items-center"
        title="可选：连接旁白音轨 AudioNode（保留原声与 BGM 混音）">
        <span
          className={`canvas-handle-label pointer-events-none absolute right-[18px] whitespace-nowrap rounded-full border px-1.5 py-0.5 text-[10px] font-medium leading-none shadow-xs ${
            voNodes.length > 0
              ? "border-violet/40 bg-card text-violetd"
              : "border-line bg-card/95 text-ink4"
          }`}>
          旁白总轨
        </span>
        <Handle
          type="target"
          position={Position.Left}
          id="vo"
          className={`canvas-handle pointer-events-auto !static !transform-none ${
            voNodes.length > 0 ? "canvas-handle-first-frame" : ""
          }`}
        />
      </div>

      {/* 右侧成片输出端口 */}
      <div
        className="pointer-events-none absolute -right-[6px] top-[92px] z-10 flex items-center"
        title="成片输出">
        <Handle
          type="source"
          position={Position.Right}
          id="out"
          className="canvas-handle canvas-handle-connected pointer-events-auto !static !transform-none"
        />
        <span className="canvas-handle-label pointer-events-none absolute left-[18px] whitespace-nowrap rounded-full border border-line bg-card/95 px-1.5 py-0.5 text-[10px] font-medium leading-none text-ink4 shadow-xs">
          成片
        </span>
      </div>

      <NodeHeader
        icon="clapperboard"
        title={data.title}
        fallbackTitle="智能成片"
        badge={
          <div className="flex shrink-0 items-center gap-1">
            <Tag tone="info">{filmAspect}</Tag>
            {versions.length > 0 && <Tag tone="ok">V{versions.length}</Tag>}
          </div>
        }
        status={status}
        progressText={hydrated?.progress_text}
        selected={selected}
        onSendToAgent={() => actions.sendNodeToAgent(id)}
        onRename={(next) => actions.updateNodeData(id, { title: next }, { recordUndo: true })}
        onDuplicate={() => actions.duplicateNodes([id])}
        onDelete={() => actions.deleteNode(id)}
      />

      <div className="space-y-2.5 p-3">
        {/* 实时就绪度条与一键补齐上游 */}
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-raise/70 px-2.5 py-2">
          <div className="min-w-0">
            <div className="flex items-center gap-1.5 text-[12px] font-semibold text-ink">
              <span>
                {readiness.ready_shots} / {readiness.total_shots} 镜头已就绪
              </span>
              <span className="font-mono text-[11px] font-normal text-ink3">
                · 预估 {formatClockDuration(readiness.total_duration_s)}
              </span>
            </div>
            <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[10.5px] text-ink3">
              {bgmNodes.length > 0 && (
                <span className="inline-flex items-center gap-0.5 text-okd">
                  <Icon name="music" size={10} />
                  {bgmNodes.map((b) => b.data.bgm_name || b.data.title || "BGM").join("、")}
                </span>
              )}
              {voNodes.length > 0 && (
                <span className="inline-flex items-center gap-0.5 text-violetd">
                  <Icon name="mic" size={10} />
                  {voNodes[0].data.title || "旁白"}
                </span>
              )}
              {bgmNodes.length === 0 && voNodes.length === 0 && (
                <span>可从左侧连入 BGM 或旁白音轨</span>
              )}
            </div>
          </div>

          {readiness.missing_node_ids.length > 0 && (
            <Button
              size="sm"
              variant="primary"
              icon={busy === "batch" ? undefined : "zap"}
              disabled={busy === "batch" || isRunning}
              onClick={() =>
                void actions.batchGenerate({ forSmartFilmId: id, onlyMissing: true })
              }
              className="nodrag shrink-0">
              {busy === "batch" ? <Spinner size={11} className="text-white" /> : null}
              一键生成缺失的 {readiness.missing_node_ids.length} 个上游
            </Button>
          )}
        </div>

        {/* 异常提醒区（上游更新 / 画幅不一致 / 本地音频未传云 / 多 BGM 叠加） */}
        {readiness.stale_since_last_render && finalFile && (
          <div className="flex items-center gap-1.5 rounded-lg border border-warn/30 bg-warns px-2.5 py-1.5 text-[11px] font-medium text-warnd">
            <Icon name="alert" size={12} className="shrink-0" />
            <span>上游分镜已更新，建议重新合成（仅重混渲染，不重复生成镜头）</span>
          </div>
        )}

        {readiness.aspect_mismatches.length > 0 && (
          <div className="nodrag flex items-center justify-between gap-2 rounded-lg border border-warn/30 bg-warns px-2.5 py-1.5 text-[11px] text-warnd">
            <span className="min-w-0 flex-1">
              有 {readiness.aspect_mismatches.length} 个分镜画幅与成片（{filmAspect}）不一致
            </span>
            <button
              type="button"
              onClick={() => actions.focusNode(readiness.aspect_mismatches[0])}
              className="shrink-0 rounded-md bg-card px-2 py-0.5 text-[10.5px] font-medium text-ink2 ring-1 ring-inset ring-line hover:text-accd">
              定位镜头
            </button>
          </div>
        )}

        {localOnlyAudioTitles.length > 0 && (
          <div className="flex items-center gap-1.5 rounded-lg border border-warn/30 bg-warns px-2.5 py-1.5 text-[11px] text-warnd">
            <Icon name="alert" size={12} className="shrink-0" />
            <span>
              音频「{localOnlyAudioTitles.join("、")}」未上传云端，不能用于成片
            </span>
          </div>
        )}

        {bgmNodes.length > 1 && (
          <div className="flex items-center gap-1.5 rounded-lg bg-raise px-2.5 py-1 text-[10.5px] text-ink3">
            <Icon name="music" size={11} className="shrink-0 text-okd" />
            <span>已连入 {bgmNodes.length} 条背景配乐，多条全片 BGM 会同时叠加，建议仅保留 1 条主配乐</span>
          </div>
        )}

        {/* 有序分镜序列胶片条（拖拽排序 + ←/→ 按钮 + 单镜静音 + 点击定位） */}
        <div className="nodrag space-y-1.5">
          <div className="flex items-center justify-between text-[11px] text-ink3">
            <span className="font-medium text-ink2">分镜时间轴序列</span>
            {orderedShots.length > 1 && (
              <span className="text-[10.5px] text-ink4">拖拽或用箭头调序，不移动画布位置</span>
            )}
          </div>

          {orderedShots.length === 0 ? (
            <div className="rounded-xl border border-dashed border-line2 bg-bg/55 px-3 py-4 text-center text-[11.5px] leading-5 text-ink3">
              将分镜视频拖线连入左侧「分镜序列」，或框选多个视频后点击顶部「一键连入智能成片」
            </div>
          ) : (
            <div className="nowheel grid max-h-[212px] grid-cols-4 gap-1.5 overflow-auto pr-0.5">
              {orderedShots.map((shot, idx) => {
                const sh = hydratedAll[shot.id];
                const clipFile = getNodeVideoFile(shot, sh);
                const dur = Number(shot.data.duration) || sh?.versions?.[0]?.duration || 5;
                const isMuted = mutedSet.has(shot.id);
                const shotStatus = sh?.status;
                const isMismatch = readiness.aspect_mismatches.includes(shot.id);

                return (
                  <div
                    key={shot.id}
                    draggable
                    onDragStart={(e) => {
                      e.stopPropagation();
                      setDragShotId(shot.id);
                      e.dataTransfer.effectAllowed = "move";
                    }}
                    onDragOver={(e) => {
                      e.preventDefault();
                      e.stopPropagation();
                      if (dragShotId && dragShotId !== shot.id) setDragOverId(shot.id);
                    }}
                    onDragLeave={() => {
                      if (dragOverId === shot.id) setDragOverId(null);
                    }}
                    onDrop={(e) => {
                      e.preventDefault();
                      e.stopPropagation();
                      if (dragShotId) reorderByDrop(dragShotId, shot.id);
                      setDragShotId(null);
                      setDragOverId(null);
                    }}
                    onDragEnd={() => {
                      setDragShotId(null);
                      setDragOverId(null);
                    }}
                    className={`group/tile relative flex flex-col overflow-hidden rounded-xl border bg-card transition ${
                      dragOverId === shot.id
                        ? "border-acc ring-2 ring-accs"
                        : isMismatch
                          ? "border-warn/60"
                          : "border-line hover:border-acc/45"
                    }`}>
                    <button
                      type="button"
                      onClick={() => actions.focusNode(shot.id)}
                      title={`点击定位到「${shot.data.title || `镜头 ${idx + 1}`}」`}
                      className="relative aspect-[16/11] w-full overflow-hidden bg-stage">
                      {clipFile ? (
                        <img
                          src={posterUrl(clipFile, 240)}
                          alt=""
                          loading="lazy"
                          className="h-full w-full object-cover"
                        />
                      ) : (
                        <div className="flex h-full w-full flex-col items-center justify-center bg-raise/90 text-ink4">
                          <Icon name="video" size={14} />
                        </div>
                      )}
                      <span className="absolute left-1 top-1 rounded bg-black/65 px-1 py-px font-mono text-[9.5px] font-semibold text-white">
                        {String(idx + 1).padStart(2, "0")}
                      </span>
                      <span className="absolute right-1 top-1">
                        {clipFile ? (
                          <span className="flex h-3.5 w-3.5 items-center justify-center rounded-full bg-ok text-white">
                            <Icon name="check" size={8} />
                          </span>
                        ) : shotStatus === "running" || shotStatus === "queued" ? (
                          <span className="flex h-3.5 w-3.5 items-center justify-center rounded-full bg-warn text-white">
                            <Spinner size={8} className="text-white" />
                          </span>
                        ) : (
                          <span className="block h-2.5 w-2.5 rounded-full bg-ink4/70 ring-1 ring-white/80" />
                        )}
                      </span>
                      <span className="absolute bottom-1 right-1 rounded bg-black/60 px-1 font-mono text-[9px] text-white">
                        {Number(dur).toFixed(0)}s
                      </span>
                    </button>

                    <div className="flex items-center justify-between gap-0.5 px-1 py-1">
                      <button
                        type="button"
                        disabled={idx === 0}
                        onClick={() => moveShot(idx, -1)}
                        title="前移一位"
                        aria-label="前移一位"
                        className="flex h-4 w-4 items-center justify-center rounded text-ink3 hover:bg-raise hover:text-ink disabled:opacity-25">
                        <Icon name="back" size={9} />
                      </button>
                      <button
                        type="button"
                        onClick={() => toggleShotMute(shot.id)}
                        title={isMuted ? "已静音，点击恢复该镜原声" : "保留原声，点击静音该镜"}
                        className={`flex h-4 flex-1 items-center justify-center gap-0.5 rounded px-1 text-[9.5px] font-medium transition ${
                          isMuted
                            ? "bg-bads text-badd"
                            : "bg-raise text-ink3 hover:text-ink"
                        }`}>
                        <Icon name={isMuted ? "block" : "speaker"} size={8.5} />
                        <span>{isMuted ? "静音" : "原声"}</span>
                      </button>
                      <button
                        type="button"
                        disabled={idx === orderedShots.length - 1}
                        onClick={() => moveShot(idx, 1)}
                        title="后移一位"
                        aria-label="后移一位"
                        className="flex h-4 w-4 items-center justify-center rounded text-ink3 hover:bg-raise hover:text-ink disabled:opacity-25">
                        <Icon name="forward" size={9} />
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* 可折叠智能包装配置网格（1:1 映射 videokit.model RenderPlan / SubtitlePolicy / AudioPlan / EditPlan） */}
        <div className="nodrag overflow-hidden rounded-xl border border-line bg-raise/45">
          <button
            type="button"
            onClick={() => setPackagingOpen((v) => !v)}
            className="flex w-full items-center justify-between gap-2 px-2.5 py-2 text-[12px] font-medium text-ink2 transition hover:bg-raise">
            <span className="flex items-center gap-1.5">
              <Icon name="sliders" size={13} className="text-acc" />
              <span>成片包装与混音设置</span>
            </span>
            <span className="flex items-center gap-1.5 text-[11px] font-normal text-ink4">
              <span>
                {filmAspect} · {TRANSITION_OPTIONS.find((t) => t.value === transition)?.label || "硬切"}
                {subtitlesEnabled ? " · 字幕开" : ""}
              </span>
              <Icon
                name="chevron"
                size={12}
                className={`transition-transform duration-150 ${packagingOpen ? "rotate-180" : ""}`}
              />
            </span>
          </button>

          {packagingOpen && (
            <div className="space-y-2.5 border-t border-line/70 bg-card/80 p-2.5 text-[11.5px]">
              <div className="grid grid-cols-2 gap-2">
                <label className="min-w-0">
                  <span className="mb-0.5 block text-[10.5px] text-ink4">成片画幅</span>
                  <select
                    value={filmAspect}
                    disabled={isRunning}
                    onChange={(e) =>
                      actions.updateNodeData(
                        id,
                        { film_aspect: e.target.value as "9:16" | "16:9" },
                        { recordUndo: true },
                      )
                    }
                    className="h-7 w-full rounded-lg border border-line bg-raise pl-2 pr-5 font-mono text-[11.5px] font-medium text-ink2 outline-none focus:border-acc focus:bg-card">
                    <option value="9:16">9:16 竖屏成片</option>
                    <option value="16:9">16:9 横屏成片</option>
                  </select>
                </label>

                <label className="min-w-0">
                  <span className="mb-0.5 block text-[10.5px] text-ink4">镜头转场</span>
                  <select
                    value={transition}
                    disabled={isRunning}
                    onChange={(e) =>
                      actions.updateNodeData(
                        id,
                        { transition: e.target.value as SmartFilmTransition },
                        { recordUndo: true },
                      )
                    }
                    className="h-7 w-full rounded-lg border border-line bg-raise pl-2 pr-5 text-[11.5px] font-medium text-ink2 outline-none focus:border-acc focus:bg-card">
                    {TRANSITION_OPTIONS.map((t) => (
                      <option key={t.value} value={t.value}>
                        {t.label}
                      </option>
                    ))}
                  </select>
                </label>
              </div>

              {/* 智能字幕开关与样式（遵循 #59 #7：明确说明 ASR 语音识别依赖） */}
              <div className="space-y-1.5 rounded-lg border border-line/80 bg-raise/50 p-2">
                <div className="flex items-center justify-between gap-2">
                  <label className="flex cursor-pointer items-center gap-1.5 font-medium text-ink2">
                    <input
                      type="checkbox"
                      checked={subtitlesEnabled}
                      disabled={isRunning}
                      onChange={(e) =>
                        actions.updateNodeData(
                          id,
                          { subtitles_enabled: e.target.checked },
                          { recordUndo: true },
                        )
                      }
                      className="h-3.5 w-3.5 accent-[var(--color-acc)]"
                    />
                    <span>自动压制字幕</span>
                  </label>
                  {subtitlesEnabled && (
                    <select
                      value={subtitleStyle}
                      disabled={isRunning}
                      onChange={(e) =>
                        actions.updateNodeData(
                          id,
                          { subtitle_style: e.target.value as SubtitleStyle },
                          { recordUndo: true },
                        )
                      }
                      className="h-6 rounded-md border border-line bg-card pl-1.5 pr-5 text-[11px] font-medium text-ink2 outline-none focus:border-acc">
                      {SUBTITLE_STYLE_OPTIONS.map((s) => (
                        <option key={s.value} value={s.value}>
                          {s.label}
                        </option>
                      ))}
                    </select>
                  )}
                </div>
                {subtitlesEnabled && !hasDialogueShots && (
                  <div className="text-[10.5px] leading-4 text-warnd">
                    提示：当前连入分镜未填写「台词/口播」，合成时需由服务端语音识别（ASR）提取原声字幕；纯无声画面将不生成字幕。
                  </div>
                )}
              </div>

              {/* 混音与剪辑 */}
              <div className="space-y-2 rounded-lg border border-line/80 bg-raise/50 p-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <label className="flex cursor-pointer items-center gap-1.5 text-ink2">
                    <input
                      type="checkbox"
                      checked={keepSourceAudio}
                      disabled={isRunning}
                      onChange={(e) =>
                        actions.updateNodeData(
                          id,
                          { keep_source_audio: e.target.checked },
                          { recordUndo: true },
                        )
                      }
                      className="h-3.5 w-3.5 accent-[var(--color-acc)]"
                    />
                    <span>保留分镜原声</span>
                  </label>
                  <label className="flex cursor-pointer items-center gap-1.5 text-ink2">
                    <input
                      type="checkbox"
                      checked={trimBreath}
                      disabled={isRunning}
                      onChange={(e) =>
                        actions.updateNodeData(
                          id,
                          { trim_breath: e.target.checked },
                          { recordUndo: true },
                        )
                      }
                      className="h-3.5 w-3.5 accent-[var(--color-acc)]"
                    />
                    <span>剪除气口停顿</span>
                  </label>
                </div>

                <label className="block">
                  <div className="mb-1 flex items-center justify-between text-[10.5px] text-ink3">
                    <span>BGM 混音音量</span>
                    <span className="font-mono font-medium text-ink2">{bgmLevelDbfs} dBFS</span>
                  </div>
                  <input
                    type="range"
                    min={-40}
                    max={-16}
                    step={1}
                    value={bgmLevelDbfs}
                    disabled={isRunning}
                    onChange={(e) =>
                      actions.updateNodeData(id, { bgm_level_dbfs: Number(e.target.value) })
                    }
                    className="h-1.5 w-full cursor-pointer accent-[var(--color-acc)]"
                  />
                </label>
              </div>
            </div>
          )}
        </div>

        {/* 成品内联播放器与 V1/V2 版本切换 */}
        {finalFile && (
          <div className="space-y-1.5">
            {versions.length > 1 && (
              <div className="nodrag flex items-center gap-1">
                <span className="text-[10.5px] text-ink4">成片版本</span>
                {versions.map((v, idx) => {
                  const isCur = selectedVer?.key === v.key;
                  return (
                    <button
                      key={v.key}
                      type="button"
                      onClick={() =>
                        actions.updateNodeData(
                          id,
                          { pinned_version_key: v.key, pinned_run: v.run },
                          { recordUndo: true },
                        )
                      }
                      className={`h-5 rounded-md px-1.5 font-mono text-[10.5px] transition ${
                        isCur
                          ? "bg-accs font-semibold text-accd ring-1 ring-inset ring-acc/30"
                          : "bg-raise text-ink3 hover:text-ink"
                      }`}>
                      V{versions.length - idx}
                    </button>
                  );
                })}
              </div>
            )}
            <NodeVideoPlayer
              nodeId={id}
              file={finalFile}
              aspect={filmAspect as AspectRatio}
              selected={selected}
              compact={!selected}
              showFrameBar={selected}
              fps={finalFps}
              extracting={busy === "extracting"}
              onRegisterVideo={actions.registerVideoElement}
              onExtractFrame={(timestampS, videoEl) =>
                void actions.extractFrameAndDerive(id, {
                  timestamp_s: timestampS,
                  fps: finalFps,
                  version_key: selectedVer?.key,
                  file: finalFile,
                  prefer_clean: Boolean(selectedVer?.has_clean_clips),
                  sourceLabel: data.title || "智能成片",
                  videoEl,
                })
              }
            />
          </div>
        )}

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
            onRetry={() => void handleRenderSmartFilm()}
          />
        )}

        {/* 全画布主角 CTA：合成智能成片（始终可见，零重复扣费渲染） */}
        <Button
          size="md"
          variant="cta"
          icon={isRunning || busy === "generating" ? undefined : "clapperboard"}
          disabled={
            isRunning ||
            busy === "generating" ||
            readiness.ready_shots === 0 ||
            localOnlyAudioTitles.length > 0
          }
          title={
            readiness.ready_shots === 0
              ? "请先连入并生成至少 1 个分镜视频后再合成成片"
              : localOnlyAudioTitles.length > 0
                ? `背景配乐「${localOnlyAudioTitles.join("、")}」未上传云端，不能用于成片，请更换曲库 BGM 或重新上传`
                : "零重复计费组装并渲染完整多镜头 Studio 成片"
          }
          onClick={() => void handleRenderSmartFilm()}
          className="nodrag w-full">
          {(isRunning || busy === "generating") && <Spinner size={13} className="text-white" />}
          {isRunning
            ? status === "queued"
              ? "成片排队中…"
              : "智能合成渲染中…"
            : finalFile
              ? "重新合成智能成片"
              : "合成智能成片"}
        </Button>
      </div>

      <NodeFooterLinks
        jobId={data.job_id || hydrated?.job_id}
        openingChat={busy === "opening_chat"}
        onOpenChat={() => void actions.openNodeChat(id)}
        onOpenJob={() => {
          const jid = data.job_id || hydrated?.job_id;
          if (jid) actions.openJobDetail(jid);
        }}
      />
    </div>
  );
}

export const SmartFilmNode = memo(SmartFilmNodeInner);
