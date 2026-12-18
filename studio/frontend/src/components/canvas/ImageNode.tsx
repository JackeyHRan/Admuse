import React, { memo, useEffect, useRef, useState } from "react";
import { Handle, Position, useUpdateNodeInternals, type NodeProps } from "@xyflow/react";
import { mediaUrl, posterUrl } from "@/lib/api";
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
  PromptRefChips,
  QuickChainHandle,
} from "./NodeParts";
import type { AspectRatio, CanvasFlowNode, ImageSemanticRole } from "./types";
import {
  ASPECT_OPTIONS,
  aspectBoxStyle,
  fmtTimecode,
  getNodeAspectInfo,
  getNodeImageFile,
  IMAGE_MODELS,
  IMAGE_ROLE_OPTIONS,
  imageRoleMeta,
  normalizeAspect,
} from "./utils";

function ImageNodeInner({ id, data, selected }: NodeProps<CanvasFlowNode>) {
  const actions = useCanvasActions();
  const hydrated = useNodeHydrated(id);
  const conflict = useNodeConflict(id);
  const busy = useNodeBusy(id);
  const highlighted = useNodeHighlighted(id);
  const agentClass = useNodeAgentClass(id);
  const pinned = useNodePinned(id);
  const lod = useZoomLod();
  const isOverview = lod === "overview";
  const updateNodeInternals = useUpdateNodeInternals();
  useNodeIncomingSig(id);

  const liveNode: CanvasFlowNode = { id, type: "image", position: { x: 0, y: 0 }, data };
  const incoming = actions.store.getIncoming(id);
  const dirty = actions.store.getDirty(liveNode);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const origin: "upload" | "frame" | "generate" = data.provenance
    ? "frame"
    : data.origin === "upload" ||
        (data.origin === "library" && Boolean(data.asset_file)) ||
        (Boolean(data.asset_file) && !data.job_id && !data.draft_prompt && data.origin !== "generate")
      ? "upload"
      : "generate";

  useEffect(() => {
    updateNodeInternals(id);
  }, [id, isOverview, origin, updateNodeInternals]);

  const imageFile = getNodeImageFile(liveNode, hydrated);
  const aspectInfo = getNodeAspectInfo(liveNode, hydrated);
  const actualW = aspectInfo.width;
  const actualH = aspectInfo.height;
  const requestedAspect: AspectRatio =
    incoming.lockedAspect || normalizeAspect(data.aspect as string | undefined);
  const displayAspect = imageFile ? aspectInfo.aspect : requestedAspect;
  const nonStandard = Boolean(imageFile && actualW > 0 && actualH > 0 && !aspectInfo.exact);
  const expanded = selected || pinned;
  const box = aspectBoxStyle(
    displayAspect,
    nonStandard ? actualW : undefined,
    nonStandard ? actualH : undefined,
    !expanded,
  );

  const [cropAspect, setCropAspect] = useState<AspectRatio>(aspectInfo.aspect);
  useEffect(() => {
    setCropAspect(aspectInfo.aspect);
  }, [aspectInfo.aspect]);

  const status = hydrated?.status;
  const isRunning = status === "queued" || status === "running" || status === "waiting_agent";
  const model = data.model || "qwen-image-2.1";
  const hasRefConnected = incoming.refEdges.length > 0;
  const roleMeta = imageRoleMeta(data.image_role as ImageSemanticRole | undefined, origin);
  const originLabel =
    origin === "frame" ? "视频抽帧" : origin === "upload" ? "参考图" : "图片生成";

  const prov = data.provenance;
  const provText = prov
    ? [
        prov.source_title || prov.source_job || "上游视频",
        prov.version_label || prov.version_key || prov.slot,
        prov.timestamp_s != null ? fmtTimecode(prov.timestamp_s) : null,
      ]
        .filter(Boolean)
        .join(" · ")
    : "";

  // Overview LOD (< 0.35): 保留真实 <Handle> 锚点确保连线不消失，仅呈现极简缩略卡
  if (isOverview) {
    return (
      <div
        className={`canvas-node-card relative w-[288px] select-none ${
          selected ? "canvas-node-card-selected" : ""
        } ${agentClass}`}>
        {origin === "generate" && (
          <Handle
            type="target"
            position={Position.Left}
            id="ref"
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
          <div className="flex h-14 w-14 shrink-0 items-center justify-center overflow-hidden rounded-xl bg-stage">
            {imageFile ? (
              <img
                src={posterUrl(imageFile, 240)}
                alt=""
                loading="lazy"
                className="h-full w-full object-cover"
              />
            ) : (
              <Icon name="image" size={18} className="text-ink4" />
            )}
          </div>
          <div className="min-w-0 flex-1">
            <div className="truncate text-[14px] font-semibold text-ink">
              {data.title || roleMeta.label}
            </div>
            <div className="mt-1 flex items-center gap-1.5">
              <Tag tone={roleMeta.tone}>{roleMeta.short}</Tag>
              <span className="font-mono text-[11px] text-ink4">{displayAspect}</span>
            </div>
          </div>
          <NodeStatusDot status={status} />
        </div>
      </div>
    );
  }

  return (
    <div
      className={`canvas-node-card relative w-[288px] select-none ${
        selected ? "canvas-node-card-selected" : ""
      } ${highlighted ? "canvas-node-focus-flash" : ""} ${agentClass}`}>
      {/* 左侧参考图输入端口（仅 AI 生成/可编辑图片节点；标签外挂左侧不遮挡画面） */}
      {origin === "generate" && (
        <div
          className="pointer-events-none absolute -left-[6px] top-[76px] z-10 flex items-center"
          title="连接参考图（同画幅，可多张）">
          <span
            className={`canvas-handle-label pointer-events-none absolute right-[18px] whitespace-nowrap rounded-full border px-1.5 py-0.5 text-[10px] font-medium leading-none shadow-xs ${
              hasRefConnected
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
              hasRefConnected ? "canvas-handle-connected" : ""
            }`}
          />
        </div>
      )}

      {/* 右侧输出端口 + 悬浮 `+` 快捷串联下一步 */}
      <QuickChainHandle
        nodeId={id}
        top={86}
        label="输出"
        title="拖线连到视频首帧/参考图，或点击 + 快捷派生下一步"
      />

      <NodeHeader
        icon={origin === "frame" ? "frame" : "image"}
        title={data.title}
        fallbackTitle={roleMeta.label || originLabel}
        badge={
          nonStandard ? (
            <Tag
              tone="warn"
              title={`实际比例 ${actualW}×${actualH} 不在标准画幅内，请居中裁切后再连线`}>
              非标准 {actualW}×{actualH}
            </Tag>
          ) : (
            <Tag tone={roleMeta.tone}>{roleMeta.short}</Tag>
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
        {/* 抽帧来源溯源胶囊 */}
        {origin === "frame" && prov && (
          <button
            type="button"
            onClick={() => {
              if (prov.source_node_id) actions.focusNode(prov.source_node_id);
              else if (prov.source_job) actions.openJobDetail(prov.source_job);
            }}
            title="定位到来源视频节点"
            className="nodrag flex w-full items-center gap-1.5 rounded-lg border border-acc/25 bg-accs/70 px-2 py-1 text-left text-[11px] font-medium text-accd transition hover:bg-accs">
            <Icon name="branch" size={12} className="shrink-0" />
            <span className="min-w-0 flex-1 truncate">来自 {provText}</span>
            {prov.clean_clip_used && (
              <span className="shrink-0 rounded-full bg-card/80 px-1.5 py-px text-[10px] text-okd">
                干净分镜
              </span>
            )}
          </button>
        )}

        {/* 图片真实比例预览 */}
        <div className="flex w-full justify-center overflow-hidden rounded-xl bg-raise/70 p-1">
          {imageFile ? (
            <button
              type="button"
              onClick={() => actions.openLightbox(mediaUrl(imageFile), data.title || originLabel)}
              title="点击查看大图"
              style={{ aspectRatio: box.aspectRatio, maxHeight: box.maxHeight }}
              className="nodrag group relative flex w-full items-center justify-center overflow-hidden rounded-lg bg-stage/90">
              <img
                src={posterUrl(imageFile, 640)}
                alt={data.title || originLabel}
                loading="lazy"
                className="h-full w-full object-contain transition duration-200 group-hover:scale-[1.015]"
              />
              <span className="pointer-events-none absolute bottom-1.5 right-1.5 flex items-center gap-1 rounded-full bg-black/55 px-2 py-0.5 font-mono text-[10px] text-white opacity-0 transition group-hover:opacity-100">
                <Icon name="expand" size={10} />
                {actualW > 0 && actualH > 0 ? `${actualW}×${actualH}` : displayAspect}
              </span>
            </button>
          ) : (
            <div
              style={{ aspectRatio: box.aspectRatio, maxHeight: box.maxHeight }}
              className="flex w-full flex-col items-center justify-center rounded-lg border border-dashed border-line2/80 bg-bg/60 px-4 text-center">
              <Icon name="image" size={18} className="mb-1 text-ink4" />
              <span className="text-[11.5px] font-medium text-ink3">
                {origin === "upload" ? "尚未上传图片" : "选中卡片输入提示词生成"}
              </span>
              <span className="mt-0.5 font-mono text-[10.5px] text-ink4">{displayAspect}</span>
            </div>
          )}
        </div>

        {/* 非标准比例一键居中裁切条（存在问题时始终提示，避免静默阻断连线） */}
        {nonStandard && (
          <div className="nodrag space-y-1.5 rounded-xl border border-warn/30 bg-warns/90 px-2.5 py-2">
            <div className="text-[11px] leading-4 text-warnd">
              图片比例（<span className="font-mono">{actualW}×{actualH}</span>）非标准，需裁切后再连入视频
            </div>
            <div className="flex items-center gap-1.5">
              <select
                value={cropAspect}
                disabled={busy === "cropping"}
                onChange={(e) => setCropAspect(e.target.value as AspectRatio)}
                aria-label="选择目标标准画幅"
                className="h-6 rounded-md border border-line bg-card pl-1.5 pr-5 font-mono text-[11px] font-medium text-ink2 outline-none focus:border-acc disabled:opacity-45">
                {ASPECT_OPTIONS.map((ar) => (
                  <option key={ar} value={ar}>
                    {ar}
                  </option>
                ))}
              </select>
              <button
                type="button"
                disabled={busy === "cropping"}
                onClick={() => void actions.cropNodeImage(id, cropAspect)}
                className="inline-flex h-6 flex-1 items-center justify-center gap-1 rounded-md bg-acc px-2 text-[11px] font-medium text-white shadow-xs transition hover:bg-accd active:scale-[0.97] disabled:pointer-events-none disabled:opacity-45">
                {busy === "cropping" ? (
                  <Spinner size={10} className="text-white" />
                ) : (
                  <Icon name="crop" size={11} />
                )}
                <span>{busy === "cropping" ? "裁剪中…" : `裁为 ${cropAspect}`}</span>
              </button>
            </div>
          </div>
        )}

        {/* 静息态紧凑摘要行（未选中且未固定：视觉优先，零下拉框，零 .grad-cta 墙） */}
        {!expanded && (
          <div className="flex items-center justify-between gap-2 px-0.5 text-[11.5px] text-ink3">
            <span className="min-w-0 flex-1 truncate">
              {(data.draft_prompt || "").trim() ||
                (data.persona_id ? `人设 ${data.persona_id}` : originLabel)}
            </span>
            <span className="shrink-0 font-mono text-[10.5px] text-ink4">{displayAspect}</span>
          </div>
        )}

        {/* 展开态完整编辑区（选中或钉住，且 zoom >= 0.35） */}
        {expanded && lod !== "compact" && (
          <>
            {/* 语义角色标签切换 + 资产库直选 */}
            <div className="nodrag flex flex-wrap items-center gap-1">
              {IMAGE_ROLE_OPTIONS.filter((r) => origin === "frame" || r.value !== "frame").map((r) => {
                const active = roleMeta.value === r.value;
                return (
                  <button
                    key={r.value}
                    type="button"
                    onClick={() =>
                      actions.updateNodeData(id, { image_role: r.value }, { recordUndo: true })
                    }
                    className={`h-5 rounded-full px-2 text-[10.5px] font-medium transition ${
                      active
                        ? "bg-accs text-accd ring-1 ring-inset ring-acc/30"
                        : "bg-raise text-ink3 hover:bg-press hover:text-ink"
                    }`}>
                    {r.label}
                  </button>
                );
              })}
              <button
                type="button"
                onClick={() =>
                  actions.openLibraryPicker({
                    kind: roleMeta.value === "prop" ? "prod" : "persona",
                    targetNodeId: id,
                  })
                }
                title="从 Studio 人设库或商品库挑选替换"
                className="ml-auto inline-flex h-5 items-center gap-0.5 rounded-full border border-line bg-card px-2 text-[10.5px] font-medium text-acc transition hover:border-acc/40 hover:bg-accs">
                <Icon name="user" size={10} />
                <span>人设/商品库</span>
              </button>
            </div>

            {/* 静态上传图替换入口 */}
            {origin !== "generate" && (
              <div className="nodrag flex items-center justify-between gap-2 text-[11px] text-ink3">
                <span className="font-mono text-ink4">
                  {actualW > 0 && actualH > 0 ? `${actualW}×${actualH} · ${displayAspect}` : displayAspect}
                </span>
                {origin === "upload" && (
                  <>
                    <input
                      ref={fileInputRef}
                      type="file"
                      accept="image/png,image/jpeg,image/webp"
                      className="hidden"
                      onChange={(e) => {
                        const f = e.target.files?.[0];
                        e.target.value = "";
                        if (f) void actions.replaceNodeImage(id, f);
                      }}
                    />
                    <Button
                      size="sm"
                      variant="secondary"
                      icon="upload"
                      disabled={busy === "uploading"}
                      onClick={() => fileInputRef.current?.click()}>
                      {busy === "uploading" ? "上传中…" : "替换图片"}
                    </Button>
                  </>
                )}
              </div>
            )}

            {/* AI 生成图片节点控制区 */}
            {origin === "generate" && (
              <>
                <div className="nodrag grid grid-cols-2 gap-1.5">
                  <label className="min-w-0">
                    <span className="mb-0.5 block text-[10.5px] text-ink4">图片模型</span>
                    <select
                      value={model}
                      disabled={isRunning}
                      onChange={(e) =>
                        actions.updateNodeData(id, { model: e.target.value }, { recordUndo: true })
                      }
                      className="h-7 w-full rounded-lg border border-line bg-raise pl-2 pr-5 text-[11.5px] font-medium text-ink2 outline-none transition hover:bg-press focus:border-acc focus:bg-card disabled:opacity-45">
                      {IMAGE_MODELS.map((m) => (
                        <option key={m.value} value={m.value}>
                          {m.label}
                        </option>
                      ))}
                    </select>
                  </label>

                  <label className="min-w-0">
                    <span className="mb-0.5 flex items-center gap-1 text-[10.5px] text-ink4">
                      <span>画幅比例</span>
                      {incoming.lockedAspect && <Icon name="lock" size={10} className="text-acc" />}
                    </span>
                    <select
                      value={requestedAspect}
                      disabled={isRunning || Boolean(incoming.lockedAspect)}
                      title={
                        incoming.lockedAspect
                          ? `已跟随上游参考图画幅 ${incoming.lockedAspect}`
                          : "选择输出图片比例"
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

                <textarea
                  rows={3}
                  value={data.draft_prompt ?? ""}
                  onChange={(e) => actions.updateNodeData(id, { draft_prompt: e.target.value })}
                  placeholder="描述画面主体、光影、构图与风格…"
                  className="nodrag nowheel block w-full resize-y rounded-xl border border-line bg-raise/70 px-2.5 py-2 text-[16px] leading-5 text-ink outline-none transition placeholder:text-ink4 focus:border-acc focus:bg-card focus:shadow-[0_0_0_3px_var(--color-accs)] md:text-[13px]"
                />

                <NodeTakeStrip
                  takes={hydrated?.takes || []}
                  activeTakeId={hydrated?.active_take_id}
                  busy={busy === "picking" || isRunning}
                  onPick={(tid) => void actions.pickNodeTake(id, tid, "image")}
                />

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
                        className="flex-1">
                        {busy === "applying" ? <Spinner size={11} /> : null}
                        应用修改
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
                          : "生成中…"
                        : dirty.hasResult
                          ? "重新生成"
                          : "生成图片"}
                    </Button>
                  </div>
                </div>
              </>
            )}
          </>
        )}

        {/* 静息态如发生失败，保留紧凑错误提示以便一眼排障 */}
        {!expanded && status === "failed" && hydrated?.error && (
          <div className="truncate rounded-lg bg-bads px-2 py-1 text-[10.5px] text-badd" title={hydrated.error}>
            {hydrated.error}
          </div>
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

export const ImageNode = memo(ImageNodeInner);
