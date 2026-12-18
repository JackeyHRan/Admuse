import React, { memo, useEffect, useState } from "react";
import { Handle, Position, useUpdateNodeInternals, type NodeProps } from "@xyflow/react";
import { posterUrl } from "@/lib/api";
import { Button, Icon, Spinner, Tag } from "@/components/ui";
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
  NodeVideoPlayer,
  PromptRefChips,
  QuickChainHandle,
} from "./NodeParts";
import type { AspectRatio, CanvasFlowNode } from "./types";
import {
  ASPECT_OPTIONS,
  canRenderAspect,
  DEFAULT_FPS,
  DURATION_OPTIONS,
  isH3Model,
  normalizeAspect,
  normalizeVideoModel,
  VIDEO_MODELS,
} from "./utils";

function VideoNodeInner({ id, data, selected }: NodeProps<CanvasFlowNode>) {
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
  const model = normalizeVideoModel(data.model);
  const h3 = isH3Model(model);
  const [dialogueOpen, setDialogueOpen] = useState(Boolean(data.dialogue_text));

  useEffect(() => {
    updateNodeInternals(id);
  }, [id, h3, isOverview, updateNodeInternals]);

  const liveNode: CanvasFlowNode = { id, type: "video", position: { x: 0, y: 0 }, data };
  const incoming = actions.store.getIncoming(id);
  const dirty = actions.store.getDirty(liveNode);
  const effectiveAspect: AspectRatio =
    incoming.lockedAspect || normalizeAspect(data.aspect as string | undefined);
  const duration = Number(data.duration) || 5;
  const durationChoices = DURATION_OPTIONS.includes(duration)
    ? DURATION_OPTIONS
    : [...DURATION_OPTIONS, duration].sort((a, b) => a - b);

  const takes = hydrated?.takes || [];
  const activeTake =
    takes.find((t) => (hydrated?.active_take_id ? t.tid === hydrated.active_take_id : t.active)) ||
    takes[0];
  const activeFile = activeTake?.file || hydrated?.active_file || null;
  const activeFps = activeTake?.fps || DEFAULT_FPS;

  const status = hydrated?.status;
  const isRunning = status === "queued" || status === "running" || status === "waiting_agent";
  const hasFirstFrame = Boolean(incoming.firstFrameEdge);
  const hasRef = incoming.refEdges.length > 0;
  const hasAudioRef = Boolean(incoming.audioRefEdge);
  const expanded = selected || pinned;
  const renderable = canRenderAspect(effectiveAspect);
  const canRenderNow = Boolean(activeFile) && renderable && !isRunning && busy !== "generating";

  const shortModel =
    model === "h3" ? "H3" : model === "Seedance-2.5" ? "SD 2.5" : "SD 2.0F";

  // Overview LOD (< 0.35): 保留全部真实 <Handle> 锚点确保连线不消失，零表单 DOM / 零 <video>
  if (isOverview) {
    return (
      <div
        className={`canvas-node-card relative w-[324px] select-none ${
          selected ? "canvas-node-card-selected" : ""
        }`}>
        {h3 && (
          <Handle
            type="target"
            position={Position.Left}
            id="first_frame"
            style={{ top: "28%" }}
            isConnectable={false}
            className="!pointer-events-none !h-2 !w-2 !border-0 !bg-transparent !opacity-0"
          />
        )}
        <Handle
          type="target"
          position={Position.Left}
          id="ref"
          style={{ top: "50%" }}
          isConnectable={false}
          className="!pointer-events-none !h-2 !w-2 !border-0 !bg-transparent !opacity-0"
        />
        {h3 && (
          <Handle
            type="target"
            position={Position.Left}
            id="audio_ref"
            style={{ top: "72%" }}
            isConnectable={false}
            className="!pointer-events-none !h-2 !w-2 !border-0 !bg-transparent !opacity-0"
          />
        )}
        <Handle
          type="source"
          position={Position.Right}
          id="out"
          className="canvas-handle"
        />
        <div className="flex items-center gap-2.5 p-2.5">
          <div className="flex h-14 w-20 shrink-0 items-center justify-center overflow-hidden rounded-xl bg-stage">
            {activeFile ? (
              <img
                src={posterUrl(activeFile, 240)}
                alt=""
                loading="lazy"
                className="h-full w-full object-cover"
              />
            ) : (
              <Icon name="video" size={18} className="text-ink4" />
            )}
          </div>
          <div className="min-w-0 flex-1">
            <div className="truncate text-[14px] font-semibold text-ink">
              {data.shot_code ? `${data.shot_code} · ` : ""}
              {data.title || "视频分镜"}
            </div>
            <div className="mt-1 flex items-center gap-1.5 font-mono text-[11px] text-ink4">
              <span>{shortModel}</span>
              <span>·</span>
              <span>{duration}s</span>
              <span>·</span>
              <span>{effectiveAspect}</span>
            </div>
          </div>
          <NodeStatusDot status={status} />
        </div>
      </div>
    );
  }

  return (
    <div
      className={`canvas-node-card relative w-[324px] select-none ${
        selected ? "canvas-node-card-selected" : ""
      } ${highlighted ? "canvas-node-focus-flash" : ""} ${agentClass}`}>
      {/* 模型感知动态输入端口（H3：首帧 / 参考图 / 音频参考；Seedance：仅参考图；标签外挂左侧不遮挡画面） */}
      {h3 ? (
        <>
          <div
            className="pointer-events-none absolute -left-[6px] top-[68px] z-10 flex items-center"
            title="H3 严格首帧锁帧（FL2VA），最多 1 张，与普通参考图/音频驱动互斥">
            <span
              className={`canvas-handle-label pointer-events-none absolute right-[18px] whitespace-nowrap rounded-full border px-1.5 py-0.5 text-[10px] font-medium leading-none shadow-xs ${
                hasFirstFrame
                  ? "border-violet/40 bg-card text-violetd"
                  : "border-line bg-card/95 text-ink4"
              }`}>
              首帧
            </span>
            <Handle
              type="target"
              position={Position.Left}
              id="first_frame"
              className={`canvas-handle pointer-events-auto !static !transform-none ${
                hasFirstFrame ? "canvas-handle-first-frame" : ""
              }`}
            />
          </div>

          <div
            className="pointer-events-none absolute -left-[6px] top-[104px] z-10 flex items-center"
            title="H3 多图参考（Ref2VA），1~9 张同画幅图片，与严格首帧互斥">
            <span
              className={`canvas-handle-label pointer-events-none absolute right-[18px] whitespace-nowrap rounded-full border px-1.5 py-0.5 text-[10px] font-medium leading-none shadow-xs ${
                hasRef
                  ? "border-acc/35 bg-card text-accd"
                  : "border-line bg-card/95 text-ink4"
              }`}>
              参考图{incoming.refEdges.length > 0 ? ` ${incoming.refEdges.length}` : ""}
            </span>
            <Handle
              type="target"
              position={Position.Left}
              id="ref"
              className={`canvas-handle pointer-events-auto !static !transform-none ${
                hasRef ? "canvas-handle-connected" : ""
              }`}
            />
          </div>

          <div
            className="pointer-events-none absolute -left-[6px] top-[140px] z-10 flex items-center"
            title="H3 音频驱动/对口型参考（连接 AudioNode，与严格首帧互斥）">
            <span
              className={`canvas-handle-label pointer-events-none absolute right-[18px] whitespace-nowrap rounded-full border px-1.5 py-0.5 text-[10px] font-medium leading-none shadow-xs ${
                hasAudioRef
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
                hasAudioRef ? "canvas-handle-audio" : ""
              }`}
            />
          </div>
        </>
      ) : (
        <div
          className="pointer-events-none absolute -left-[6px] top-[92px] z-10 flex items-center"
          title="Seedance 参考图输入（仅支持普通参考图，不支持严格首帧与音频驱动）">
          <span
            className={`canvas-handle-label pointer-events-none absolute right-[18px] whitespace-nowrap rounded-full border px-1.5 py-0.5 text-[10px] font-medium leading-none shadow-xs ${
              hasRef
                ? "border-acc/35 bg-card text-accd"
                : "border-line bg-card/95 text-ink4"
            }`}>
            参考图{incoming.refEdges.length > 0 ? ` ${incoming.refEdges.length}` : ""}
          </span>
          <Handle
            type="target"
            position={Position.Left}
            id="ref"
            className={`canvas-handle pointer-events-auto !static !transform-none ${
              hasRef ? "canvas-handle-connected" : ""
            }`}
          />
        </div>
      )}

      {/* 右侧视频输出端口 + `+` 快捷串联（连入智能成片 / 抽帧续写） */}
      <QuickChainHandle
        nodeId={id}
        top={92}
        label="视频"
        title="拖线连入「智能成片」分镜序列，或点击 + 快捷串联下一步"
      />

      <NodeHeader
        icon="video"
        title={data.title}
        fallbackTitle={data.shot_code ? `${data.shot_code} 视频分镜` : "视频生成"}
        badge={
          hasFirstFrame ? (
            <Tag tone="violet">首帧锁帧</Tag>
          ) : hasAudioRef ? (
            <Tag tone="ok">音频驱动</Tag>
          ) : hasRef ? (
            <Tag tone="info">参考 {incoming.refEdges.length}</Tag>
          ) : (
            <Tag>{effectiveAspect}</Tag>
          )
        }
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

      <div className="space-y-2 p-2.5">
        {/* 视频播放与精准取帧派生（全局 LRU 解码池管控，静息态极轻 poster） */}
        <NodeVideoPlayer
          nodeId={id}
          file={activeFile}
          aspect={effectiveAspect}
          selected={selected}
          compact={!expanded}
          showFrameBar={expanded && lod !== "compact"}
          fps={activeFps}
          extracting={busy === "extracting"}
          onRegisterVideo={actions.registerVideoElement}
          onExtractFrame={(timestampS, videoEl) =>
            void actions.extractFrameAndDerive(id, {
              timestamp_s: timestampS,
              fps: activeFps,
              slot: data.slot_id || "S01",
              tid: activeTake?.tid,
              file: activeFile || undefined,
              prefer_clean: true,
              sourceLabel: data.title || data.job_id || "视频节点",
              videoEl,
            })
          }
        />

        {/* 静息态紧凑视觉摘要（未选中且未固定：ZERO .grad-cta 墙、ZERO 3 下拉框噪音） */}
        {!expanded && (
          <div className="space-y-1 px-0.5">
            <div className="flex items-center justify-between gap-2 text-[11.5px] text-ink3">
              <span className="min-w-0 flex-1 truncate">
                {(data.dialogue_text || "").trim()
                  ? `「${(data.dialogue_text || "").trim()}」`
                  : (data.draft_prompt || "").trim() || "点击选中编辑镜头提示词与参数"}
              </span>
              <span className="shrink-0 rounded-md bg-raise px-1.5 py-0.5 font-mono text-[10px] text-ink4">
                {shortModel} · {duration}s
              </span>
            </div>
            {status === "failed" && hydrated?.error && (
              <div className="truncate rounded-lg bg-bads px-2 py-1 text-[10.5px] text-badd" title={hydrated.error}>
                {hydrated.error}
              </div>
            )}
          </div>
        )}

        {/* 展开态完整编辑区（选中或钉住，且 zoom >= 0.35） */}
        {expanded && lod !== "compact" && (
          <>
            {/* 模型 / 时长 / 画幅控制条 */}
            <div className="nodrag grid grid-cols-3 gap-1.5">
              <label className="min-w-0">
                <span className="mb-0.5 block text-[10.5px] text-ink4">模型</span>
                <select
                  value={model}
                  disabled={isRunning}
                  onChange={(e) => actions.switchVideoModel(id, e.target.value)}
                  className="h-7 w-full rounded-lg border border-line bg-raise pl-2 pr-5 text-[11.5px] font-medium text-ink2 outline-none transition hover:bg-press focus:border-acc focus:bg-card disabled:opacity-45">
                  {VIDEO_MODELS.map((m) => (
                    <option key={m.value} value={m.value}>
                      {m.label}
                    </option>
                  ))}
                </select>
              </label>

              <label className="min-w-0">
                <span className="mb-0.5 block text-[10.5px] text-ink4">时长</span>
                <select
                  value={duration}
                  disabled={isRunning}
                  onChange={(e) =>
                    actions.updateNodeData(
                      id,
                      { duration: Number(e.target.value) },
                      { recordUndo: true },
                    )
                  }
                  className="h-7 w-full rounded-lg border border-line bg-raise pl-2 pr-5 font-mono text-[11.5px] font-medium text-ink2 outline-none transition hover:bg-press focus:border-acc focus:bg-card disabled:opacity-45">
                  {durationChoices.map((sec) => (
                    <option key={sec} value={sec}>
                      {sec}s
                    </option>
                  ))}
                </select>
              </label>

              <label className="min-w-0">
                <span className="mb-0.5 flex items-center gap-1 text-[10.5px] text-ink4">
                  <span>画幅</span>
                  {incoming.lockedAspect && <Icon name="lock" size={10} className="text-acc" />}
                </span>
                <select
                  value={effectiveAspect}
                  disabled={isRunning || Boolean(incoming.lockedAspect)}
                  title={
                    incoming.lockedAspect
                      ? `画幅已锁定为参考图比例 ${incoming.lockedAspect}`
                      : "选择视频输出画幅"
                  }
                  onChange={(e) =>
                    actions.updateNodeData(
                      id,
                      { aspect: e.target.value as AspectRatio },
                      { recordUndo: true },
                    )
                  }
                  className="h-7 w-full rounded-lg border border-line bg-raise pl-2 pr-5 font-mono text-[11.5px] font-medium text-ink2 outline-none transition hover:bg-press focus:border-acc focus:bg-card disabled:cursor-not-allowed disabled:opacity-60">
                  {ASPECT_OPTIONS.map((ar) => (
                    <option key={ar} value={ar}>
                      {ar}
                    </option>
                  ))}
                </select>
              </label>
            </div>

            {/* 上游 @参考图 缩略胶囊 */}
            <PromptRefChips
              chips={incoming.refChips}
              onInsert={(token) =>
                actions.updateNodeData(id, {
                  draft_prompt: `${data.draft_prompt || ""}${data.draft_prompt ? " " : ""}${token}`,
                })
              }
            />

            {/* 草稿提示词 */}
            <textarea
              rows={3}
              value={data.draft_prompt ?? ""}
              onChange={(e) => actions.updateNodeData(id, { draft_prompt: e.target.value })}
              placeholder="描述镜头运动、人物表演、光影变化与声音氛围…"
              className="nodrag nowheel block w-full resize-y rounded-xl border border-line bg-raise/70 px-2.5 py-2 text-[16px] leading-5 text-ink outline-none transition placeholder:text-ink4 focus:border-acc focus:bg-card focus:shadow-[0_0_0_3px_var(--color-accs)] md:text-[13px]"
            />

            {/* 可折叠 台词 / 口播 输入（dialogue_text） */}
            <div className="nodrag">
              <button
                type="button"
                onClick={() => setDialogueOpen((v) => !v)}
                className="flex w-full items-center justify-between rounded-lg px-1 py-0.5 text-[11px] font-medium text-ink3 transition hover:bg-raise hover:text-ink">
                <span className="flex items-center gap-1">
                  <Icon name="mic" size={11} />
                  <span>台词 / 口播（可选）</span>
                  {(data.dialogue_text || "").trim() && (
                    <span className="h-1.5 w-1.5 rounded-full bg-acc" />
                  )}
                </span>
                <Icon
                  name="chevron"
                  size={11}
                  className={`transition-transform duration-150 ${dialogueOpen ? "rotate-180" : ""}`}
                />
              </button>
              {dialogueOpen && (
                <textarea
                  rows={2}
                  value={(data.dialogue_text as string) ?? ""}
                  onChange={(e) => actions.updateNodeData(id, { dialogue_text: e.target.value })}
                  placeholder="填写本镜人物台词或原声口播内容（可用于原声合成与成片字幕对齐）…"
                  className="nodrag nowheel mt-1 block w-full resize-y rounded-xl border border-line bg-raise/70 px-2.5 py-1.5 text-[16px] leading-5 text-ink outline-none placeholder:text-ink4 focus:border-acc focus:bg-card md:text-[12.5px]"
                />
              )}
            </div>

            {/* 历史候选版本 */}
            <NodeTakeStrip
              takes={takes}
              activeTakeId={hydrated?.active_take_id}
              busy={busy === "picking" || isRunning}
              onPick={(tid) => void actions.pickNodeTake(id, tid, "shot")}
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

            {/* 主操作条（仅选中态用 .grad-cta，单镜渲染保留为轻量图标动作，多镜成片走智能成片节点） */}
            <div className="nodrag space-y-1.5">
              {dirty.isDirty && dirty.hasResult && (
                <div className="flex items-center justify-between gap-1.5 rounded-lg bg-warns/80 px-2 py-1 text-[11px] text-warnd">
                  <span className="truncate">待应用修改：{dirty.changedFields.join("、")}</span>
                </div>
              )}

              <div className="flex items-center gap-1.5">
                {dirty.isDirty && dirty.hasResult && (
                  <Button
                    size="sm"
                    variant="secondary"
                    disabled={isRunning || busy === "applying" || busy === "generating"}
                    onClick={() => void actions.applyNode(id)}
                    title="仅将草稿写回工单，不触发付费重新生成">
                    {busy === "applying" ? <Spinner size={11} /> : null}
                    应用
                  </Button>
                )}
                <Button
                  size="sm"
                  variant={selected ? "cta" : "primary"}
                  icon={isRunning || busy === "generating" ? undefined : "sparkles"}
                  disabled={isRunning || busy === "generating"}
                  onClick={() =>
                    void actions.generateNode(id, dirty.hasResult ? "regenerate" : "generate")
                  }
                  className="flex-1">
                  {(isRunning || busy === "generating") && (
                    <Spinner size={12} className="text-white" />
                  )}
                  {isRunning
                    ? status === "queued"
                      ? "排队中…"
                      : status === "waiting_agent"
                        ? "等待会话…"
                        : "生成中…"
                    : dirty.hasResult
                      ? "重新生成"
                      : "生成视频"}
                </Button>
                {activeFile && (
                  <button
                    type="button"
                    disabled={!canRenderNow}
                    onClick={() => void actions.generateNode(id, "render")}
                    title={
                      renderable
                        ? "单独将此镜渲染为单镜成片（多镜合成请连入右侧「智能成片」）"
                        : "仅 9:16 和 16:9 画幅支持单独渲染"
                    }
                    className="inline-flex h-7 shrink-0 items-center gap-1 rounded-[8px] border border-line bg-card px-2 text-[11.5px] font-medium text-ink3 transition hover:border-line2 hover:bg-raise hover:text-ink disabled:pointer-events-none disabled:opacity-40">
                    <Icon name="film" size={12} />
                    <span>单镜出片</span>
                  </button>
                )}
              </div>
            </div>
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

export const VideoNode = memo(VideoNodeInner);
