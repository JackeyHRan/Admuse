import React, { memo, useEffect, useMemo } from "react";
import { Handle, Position, useUpdateNodeInternals, type NodeProps } from "@xyflow/react";
import { posterUrl } from "@/lib/api";
import { Button, Icon, Spinner, Tag } from "@/components/ui";
import {
  useCanvasActions,
  useNodeAgentClass,
  useNodeBusy,
  useNodeHighlighted,
  useNodeHydrated,
  useNodePinned,
  useZoomLod,
} from "./context";
import {
  NodeFooterLinks,
  NodeHeader,
  NodeStatusDot,
  NodeVideoPlayer,
  QuickChainHandle,
} from "./NodeParts";
import type { AspectRatio, CanvasFlowNode } from "./types";
import { DEFAULT_FPS, normalizeAspect } from "./utils";

function ImportedFilmNodeInner({ id, data, selected }: NodeProps<CanvasFlowNode>) {
  const actions = useCanvasActions();
  const hydrated = useNodeHydrated(id);
  const busy = useNodeBusy(id);
  const highlighted = useNodeHighlighted(id);
  const agentClass = useNodeAgentClass(id);
  const pinned = useNodePinned(id);
  const lod = useZoomLod();
  const isOverview = lod === "overview";
  const updateNodeInternals = useUpdateNodeInternals();

  useEffect(() => {
    updateNodeInternals(id);
  }, [id, isOverview, updateNodeInternals]);

  const versions = hydrated?.versions || [];
  const takes = hydrated?.takes || [];
  const jobId = data.job_id || hydrated?.job_id || "";
  const preferClean = data.prefer_clean_frame !== false;
  const expanded = selected || pinned;

  const selection = useMemo(() => {
    if (data.pinned_take_id) {
      const tk = takes.find((t) => t.tid === data.pinned_take_id);
      if (tk) {
        return { kind: "take" as const, take: tk, version: null };
      }
    }
    if (data.pinned_version_key) {
      const ver = versions.find((v) => v.key === data.pinned_version_key);
      if (ver) {
        return { kind: "version" as const, version: ver, take: null };
      }
    }
    if (versions.length > 0) {
      return { kind: "version" as const, version: versions[0], take: null };
    }
    if (takes.length > 0) {
      const active = takes.find((t) => t.active) || takes[0];
      return { kind: "take" as const, take: active, version: null };
    }
    return { kind: "empty" as const, version: null, take: null };
  }, [data.pinned_take_id, data.pinned_version_key, versions, takes]);

  const activeFile =
    selection.kind === "version"
      ? selection.version?.file || hydrated?.active_file || null
      : selection.kind === "take"
        ? selection.take?.file || hydrated?.active_file || null
        : hydrated?.active_file || null;

  const activeFps =
    selection.kind === "version"
      ? selection.version?.fps || DEFAULT_FPS
      : selection.kind === "take"
        ? selection.take?.fps || DEFAULT_FPS
        : DEFAULT_FPS;

  const aspect: AspectRatio = normalizeAspect(
    (data.aspect as string | undefined) ||
      (selection.kind === "take" ? selection.take?.aspect : undefined) ||
      hydrated?.applied?.aspect,
    selection.kind === "version" ? selection.version?.width : selection.take?.width,
    selection.kind === "version" ? selection.version?.height : selection.take?.height,
  );

  const hasCleanClips =
    selection.kind === "version" && Boolean(selection.version?.has_clean_clips);

  const selectValue =
    selection.kind === "version" && selection.version
      ? `ver:${selection.version.key}`
      : selection.kind === "take" && selection.take
        ? `take:${selection.take.tid}`
        : "";

  const inaccessible = hydrated && (hydrated.job_exists === false || hydrated.accessible === false);

  if (isOverview) {
    return (
      <div
        className={`canvas-node-card relative w-[324px] select-none ${
          selected ? "canvas-node-card-selected" : ""
        } ${agentClass}`}>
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
              <Icon name="film" size={18} className="text-ink4" />
            )}
          </div>
          <div className="min-w-0 flex-1">
            <div className="truncate text-[14px] font-semibold text-ink">
              {data.title || jobId || "带入成片"}
            </div>
            <div className="mt-1 font-mono text-[11px] text-ink4">
              {jobId} · {aspect}
            </div>
          </div>
          <NodeStatusDot status={hydrated?.status} />
        </div>
      </div>
    );
  }

  return (
    <div
      className={`canvas-node-card relative w-[324px] select-none ${
        selected ? "canvas-node-card-selected" : ""
      } ${highlighted ? "canvas-node-focus-flash" : ""} ${agentClass}`}>
      {/* 右侧输出端口：可直接连入「智能成片」分镜序列 */}
      <QuickChainHandle
        nodeId={id}
        top={92}
        label="视频"
        title="拖线连入「智能成片」分镜序列，或点击 + 快捷串联"
      />

      <NodeHeader
        icon="film"
        title={data.title}
        fallbackTitle={jobId || "带入成片"}
        badge={
          <div className="flex shrink-0 items-center gap-1">
            {hydrated?.has_parts && <Tag title="多文件拆分工单（vkpart_*.py）">分片</Tag>}
            <Tag>{aspect}</Tag>
          </div>
        }
        status={hydrated?.status}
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
        {inaccessible ? (
          <div className="rounded-xl border border-warn/25 bg-warns px-3 py-3 text-[12px] leading-5 text-warnd">
            {hydrated.job_exists === false
              ? "来源工单已不存在或已被移除，无法继续取帧。"
              : "当前账号没有该来源工单的读取权限。"}
          </div>
        ) : (
          <>
            <NodeVideoPlayer
              nodeId={id}
              file={activeFile}
              aspect={aspect}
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
                  version_key:
                    selection.kind === "version" ? selection.version?.key : undefined,
                  slot:
                    selection.kind === "take"
                      ? selection.take?.slot || data.slot_id
                      : undefined,
                  tid: selection.kind === "take" ? selection.take?.tid : undefined,
                  file: activeFile || undefined,
                  prefer_clean: hasCleanClips ? preferClean : false,
                  sourceLabel: data.title || jobId || "带入成片",
                  videoEl,
                })
              }
            />

            {!expanded && (
              <div className="flex items-center justify-between gap-2 px-0.5 text-[11px] text-ink3">
                <span className="truncate font-mono text-ink4">{jobId || "工单引用"}</span>
                {jobId && (
                  <button
                    type="button"
                    disabled={busy === "expanding"}
                    onClick={(e) => {
                      e.stopPropagation();
                      void actions.expandJobToCanvas(jobId);
                    }}
                    className="nodrag shrink-0 font-medium text-acc hover:underline disabled:opacity-45">
                    {busy === "expanding" ? "展开中…" : "展开为画布管线"}
                  </button>
                )}
              </div>
            )}

            {expanded && lod !== "compact" && (
              <>
                {(versions.length > 0 || takes.length > 0) && (
                  <div className="nodrag flex items-center gap-1.5">
                    <span className="shrink-0 text-[11px] text-ink4">片源</span>
                    <select
                      value={selectValue}
                      onChange={(e) => {
                        const val = e.target.value;
                        if (val.startsWith("ver:")) {
                          const key = val.slice(4);
                          const v = versions.find((x) => x.key === key);
                          actions.updateNodeData(
                            id,
                            {
                              pinned_version_key: key,
                              pinned_run: v?.run || undefined,
                              pinned_take_id: undefined,
                            },
                            { recordUndo: true },
                          );
                        } else if (val.startsWith("take:")) {
                          const tid = val.slice(5);
                          const tk = takes.find((x) => x.tid === tid);
                          actions.updateNodeData(
                            id,
                            {
                              pinned_take_id: tid,
                              slot_id: tk?.slot || data.slot_id,
                              pinned_version_key: undefined,
                              pinned_run: undefined,
                            },
                            { recordUndo: true },
                          );
                        }
                      }}
                      className="h-7 min-w-0 flex-1 rounded-lg border border-line bg-raise pl-2 pr-5 text-[12px] font-medium text-ink2 outline-none transition hover:bg-press focus:border-acc focus:bg-card">
                      {versions.length > 0 && (
                        <optgroup label="发布成片版本">
                          {versions.map((v) => (
                            <option key={v.key} value={`ver:${v.key}`}>
                              {v.label || v.key}
                              {v.has_clean_clips ? " · 含干净分镜" : ""}
                            </option>
                          ))}
                        </optgroup>
                      )}
                      {takes.length > 0 && (
                        <optgroup label="原始镜头候选">
                          {takes.map((t, idx) => (
                            <option key={t.tid} value={`take:${t.tid}`}>
                              {t.slot ? `${t.slot} · ` : ""}候选 T{idx + 1}
                              {t.active ? "（采用）" : ""}
                            </option>
                          ))}
                        </optgroup>
                      )}
                    </select>
                  </div>
                )}

                {hasCleanClips && (
                  <label className="nodrag flex cursor-pointer items-center justify-between gap-2 rounded-xl border border-line bg-raise/60 px-2.5 py-1.5 text-[11.5px] text-ink2 transition hover:bg-raise">
                    <span className="flex items-center gap-1.5">
                      <Icon name="sparkles" size={12.5} className="shrink-0 text-acc" />
                      <span>优先提取无字幕干净分镜</span>
                    </span>
                    <input
                      type="checkbox"
                      checked={preferClean}
                      onChange={(e) =>
                        actions.updateNodeData(
                          id,
                          { prefer_clean_frame: e.target.checked },
                          { recordUndo: true },
                        )
                      }
                      className="h-3.5 w-3.5 accent-[var(--color-acc)]"
                    />
                  </label>
                )}

                {jobId && (
                  <Button
                    size="sm"
                    variant="secondary"
                    icon={busy === "expanding" ? undefined : "layers"}
                    disabled={busy === "expanding"}
                    onClick={() => void actions.expandJobToCanvas(jobId)}
                    className="nodrag w-full">
                    {busy === "expanding" ? <Spinner size={11} /> : null}
                    {busy === "expanding" ? "正在拆解展开…" : "拆解展开为完整画布管线"}
                  </Button>
                )}
              </>
            )}
          </>
        )}
      </div>

      {expanded && (
        <NodeFooterLinks
          jobId={jobId}
          openingChat={busy === "opening_chat"}
          onOpenChat={() => void actions.openNodeChat(id)}
          onOpenJob={() => {
            if (jobId) actions.openJobDetail(jobId);
          }}
        />
      )}
    </div>
  );
}

export const ImportedFilmNode = memo(ImportedFilmNodeInner);
