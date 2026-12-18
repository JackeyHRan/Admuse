import React, { memo, useEffect, useMemo, useRef, useState } from "react";
import { NodeResizer, type NodeProps } from "@xyflow/react";
import { posterUrl } from "@/lib/api";
import { Icon, Spinner, Tag } from "@/components/ui";
import {
  useCanvasActions,
  useNodeAgentClass,
  useNodeBusy,
  useNodeHighlighted,
  useSectionChildrenSig,
} from "./context";
import type { CanvasFlowNode, SectionKind, SectionTint } from "./types";
import {
  getNodeAudioSrc,
  getNodeImageFile,
  getNodeVideoFile,
  SECTION_MIN_H,
  SECTION_MIN_W,
  SECTION_PRESETS,
} from "./utils";

const TINT_CLASS: Record<SectionTint, string> = {
  neutral: "canvas-section-neutral",
  blue: "canvas-section-blue",
  violet: "canvas-section-violet",
  green: "canvas-section-green",
  amber: "canvas-section-amber",
};

function GroupSectionNodeInner({ id, data, selected }: NodeProps<CanvasFlowNode>) {
  const actions = useCanvasActions();
  const busy = useNodeBusy(id);
  const highlighted = useNodeHighlighted(id);
  const agentClass = useNodeAgentClass(id);
  const childrenSig = useSectionChildrenSig(id);

  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(data.title || "");
  const inputRef = useRef<HTMLInputElement>(null);

  const collapsed = Boolean(data.collapsed);
  const sectionKind: SectionKind = (data.section_kind as SectionKind) || "custom";
  const preset = SECTION_PRESETS.find((p) => p.kind === sectionKind) || SECTION_PRESETS[6];
  const tint: SectionTint = (data.tint as SectionTint) || preset.tint;

  const allNodes = actions.store.getNodes();
  const hydratedAll = actions.store.getHydratedAll();

  const stats = useMemo(() => {
    const kids = allNodes.filter((n) => n.parentId === id && n.type !== "section");
    let ready = 0;
    let running = 0;
    const runnableIds: string[] = [];
    const thumbs: string[] = [];

    for (const k of kids) {
      const h = hydratedAll[k.id];
      const st = h?.status;
      if (st === "running" || st === "queued" || st === "waiting_agent") running += 1;

      let file: string | null = null;
      if (k.type === "image") {
        file = getNodeImageFile(k, h);
        if (file) ready += 1;
        else if (
          k.data.origin !== "upload" &&
          k.data.origin !== "frame" &&
          k.data.origin !== "library"
        ) {
          runnableIds.push(k.id);
        }
      } else if (k.type === "video") {
        file = getNodeVideoFile(k, h);
        if (file) ready += 1;
        else runnableIds.push(k.id);
      } else if (k.type === "imported_film") {
        file = getNodeVideoFile(k, h);
        if (file) ready += 1;
      } else if (k.type === "audio") {
        if (getNodeAudioSrc(k, h).src) ready += 1;
        else if (k.data.audio_mode !== "upload" && k.data.audio_mode !== "bgm_library") {
          runnableIds.push(k.id);
        }
      } else if (k.type === "smart_film") {
        file = h?.active_file || h?.versions?.[0]?.file || null;
        if (file) ready += 1;
      }
      if (file && thumbs.length < 4) thumbs.push(file);
    }

    return { total: kids.length, ready, running, runnableIds, thumbs };
  }, [allNodes, hydratedAll, id, childrenSig]);

  useEffect(() => {
    if (editing) {
      setDraft(data.title || preset.title);
      requestAnimationFrame(() => {
        inputRef.current?.focus();
        inputRef.current?.select();
      });
    }
  }, [editing, data.title, preset.title]);

  const commitTitle = () => {
    setEditing(false);
    const trimmed = draft.trim();
    if (trimmed && trimmed !== data.title) {
      actions.updateNodeData(id, { title: trimmed }, { recordUndo: true });
    }
  };

  return (
    <div
      className={`canvas-section-frame relative flex h-full w-full flex-col select-none ${
        TINT_CLASS[tint]
      } ${selected ? "canvas-section-frame-selected" : ""} ${
        highlighted ? "canvas-node-focus-flash" : ""
      } ${agentClass}`}>
      <NodeResizer
        isVisible={Boolean(selected && !collapsed)}
        minWidth={SECTION_MIN_W}
        minHeight={SECTION_MIN_H}
      />

      {/* 分区标题顶栏（拖动此区域移动整个分区与子节点） */}
      <div className="flex items-center gap-2 px-3 py-2.5">
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation();
            actions.toggleSectionCollapse(id);
          }}
          title={collapsed ? "展开分区" : "折叠分区为摘要条"}
          aria-label={collapsed ? "展开分区" : "折叠分区"}
          className="nodrag flex h-6 w-6 shrink-0 items-center justify-center rounded-lg bg-card/90 text-ink3 ring-1 ring-inset ring-line transition hover:text-ink">
          <Icon
            name="chevron"
            size={12}
            className={`transition-transform duration-150 ${collapsed ? "-rotate-90" : ""}`}
          />
        </button>

        <div className="min-w-0 flex-1">
          {editing ? (
            <input
              ref={inputRef}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onBlur={commitTitle}
              onKeyDown={(e) => {
                if (e.key === "Enter") commitTitle();
                else if (e.key === "Escape") setEditing(false);
              }}
              className="nodrag h-6 w-48 rounded-md border border-acc bg-card px-1.5 text-[16px] font-semibold text-ink outline-none md:text-[13px]"
            />
          ) : (
            <button
              type="button"
              onDoubleClick={(e) => {
                e.stopPropagation();
                setEditing(true);
              }}
              title="双击重命名分区"
              className="block max-w-full truncate text-left text-[13.5px] font-semibold tracking-[-0.012em] text-ink hover:text-accd">
              {data.title || preset.title}
            </button>
          )}
        </div>

        {/* 预设类型切换（选中时显现） */}
        {selected && !collapsed && (
          <select
            value={sectionKind}
            onClick={(e) => e.stopPropagation()}
            onChange={(e) => {
              const nextKind = e.target.value as SectionKind;
              const nextPreset =
                SECTION_PRESETS.find((p) => p.kind === nextKind) || SECTION_PRESETS[6];
              actions.updateNodeData(
                id,
                {
                  section_kind: nextKind,
                  tint: nextPreset.tint,
                  ...(!data.title || SECTION_PRESETS.some((p) => p.title === data.title)
                    ? { title: nextPreset.title }
                    : {}),
                },
                { recordUndo: true },
              );
            }}
            aria-label="分区类型"
            className="nodrag h-6 rounded-md border border-line bg-card pl-1.5 pr-5 text-[11px] font-medium text-ink2 outline-none focus:border-acc">
            {SECTION_PRESETS.map((p) => (
              <option key={p.kind} value={p.kind}>
                {p.title}
              </option>
            ))}
          </select>
        )}

        <Tag tone={stats.total > 0 && stats.ready === stats.total ? "ok" : "default"}>
          {stats.ready}/{stats.total} 就绪
        </Tag>

        {stats.runnableIds.length > 0 && (
          <button
            type="button"
            disabled={busy === "batch" || stats.running > 0}
            onClick={(e) => {
              e.stopPropagation();
              void actions.batchGenerate({
                targetNodeIds: stats.runnableIds,
                onlyMissing: true,
              });
            }}
            title={`批量生成本区内未生成的 ${stats.runnableIds.length} 个节点`}
            className="nodrag inline-flex h-6 shrink-0 items-center gap-1 rounded-lg bg-acc px-2 text-[11px] font-medium text-white shadow-xs transition hover:bg-accd active:scale-[0.97] disabled:opacity-45">
            {busy === "batch" || stats.running > 0 ? (
              <Spinner size={10} className="text-white" />
            ) : (
              <Icon name="play" size={10} />
            )}
            <span>运行本区</span>
          </button>
        )}

        <div className="nodrag flex shrink-0 items-center gap-0.5">
          <button
            type="button"
            title="发给 Agent 编排本区 (⌘L)"
            aria-label="发给 Agent"
            onClick={(e) => {
              e.stopPropagation();
              actions.sendNodeToAgent(id);
            }}
            className="flex h-6 w-6 items-center justify-center rounded-md text-ink4 transition hover:bg-accs hover:text-accd">
            <Icon name="chat" size={12} />
          </button>
          {stats.total > 0 && (
            <button
              type="button"
              title="解散分区（保留区内核卡）⇧⌘G"
              aria-label="解散分区"
              onClick={(e) => {
                e.stopPropagation();
                actions.ungroupSection(id);
              }}
              className="flex h-6 w-6 items-center justify-center rounded-md text-ink4 transition hover:bg-card hover:text-ink2">
              <Icon name="shrink" size={12} />
            </button>
          )}
          <button
            type="button"
            title="删除分区框（保留内部节点）"
            aria-label="删除分区框"
            onClick={(e) => {
              e.stopPropagation();
              actions.deleteNode(id);
            }}
            className="flex h-6 w-6 items-center justify-center rounded-md text-ink4 transition hover:bg-bads hover:text-bad">
            <Icon name="trash" size={12} />
          </button>
        </div>
      </div>

      {/* 折叠态摘要条：显示缩略图拼贴与隐藏节点计数 */}
      {collapsed ? (
        <div className="flex items-center justify-between gap-2 px-3 pb-2.5 text-[11px] text-ink3">
          <div className="flex items-center gap-1">
            {stats.thumbs.map((f, i) => (
              <img
                key={i}
                src={posterUrl(f, 80)}
                alt=""
                loading="lazy"
                className="h-5 w-5 rounded border border-line object-cover"
              />
            ))}
            <span>
              {stats.total > 0 ? `已折叠 ${stats.total} 个节点` : "空分区"}
            </span>
          </div>
          <button
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              actions.toggleSectionCollapse(id);
            }}
            className="nodrag font-medium text-acc hover:underline">
            展开
          </button>
        </div>
      ) : (
        stats.total === 0 && (
          <div className="pointer-events-none flex flex-1 items-center justify-center px-6 pb-4 text-center text-[11.5px] text-ink4">
            框选多个节点按 ⌘G 归入分区，或点下方工具坞向画布添加节点
          </div>
        )
      )}
    </div>
  );
}

export const GroupSectionNode = memo(GroupSectionNodeInner);
