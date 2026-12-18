import React, { useMemo, useState } from "react";
import { posterUrl } from "@/lib/api";
import { Icon } from "@/components/ui";
import { NodeStatusDot } from "./NodeParts";
import type {
  CanvasFlowEdge,
  CanvasFlowNode,
  CanvasNodeStatus,
  HydratedNodeState,
} from "./types";
import {
  formatClockDuration,
  getNodeAudioSrc,
  getNodeImageFile,
  getNodeVideoFile,
  resolveOrderedSmartFilmShots,
} from "./utils";

type FilterKind = "all" | "idle" | "running" | "failed";

function nodeVisualThumb(node: CanvasFlowNode, h?: HydratedNodeState): string | null {
  if (node.type === "image") return getNodeImageFile(node, h);
  if (node.type === "video" || node.type === "imported_film") return getNodeVideoFile(node, h);
  if (node.type === "smart_film") return h?.active_file || h?.versions?.[0]?.file || null;
  return null;
}

function nodeIconName(type: CanvasFlowNode["type"]): string {
  switch (type) {
    case "image":
      return "image";
    case "video":
      return "video";
    case "imported_film":
      return "film";
    case "audio":
      return "music";
    case "smart_film":
      return "clapperboard";
    case "section":
      return "layers";
    default:
      return "box";
  }
}

function matchesFilter(
  node: CanvasFlowNode,
  h: HydratedNodeState | undefined,
  filter: FilterKind,
): boolean {
  if (filter === "all") return true;
  const st: CanvasNodeStatus = h?.status || "idle";
  if (filter === "running") {
    return st === "running" || st === "queued" || st === "waiting_agent";
  }
  if (filter === "failed") return st === "failed";
  // idle: 未生成出成品的节点
  if (node.type === "image") return !getNodeImageFile(node, h);
  if (node.type === "video" || node.type === "imported_film") return !getNodeVideoFile(node, h);
  if (node.type === "audio") return !getNodeAudioSrc(node, h).src;
  if (node.type === "smart_film") return !(h?.active_file || h?.versions?.length);
  return false;
}

export function CanvasOutlineDrawer({
  nodes,
  edges,
  hydratedMap,
  narrow = false,
  onFocusNode,
  onClose,
}: {
  nodes: CanvasFlowNode[];
  edges: CanvasFlowEdge[];
  hydratedMap: Record<string, HydratedNodeState>;
  narrow?: boolean;
  onFocusNode: (nodeId: string) => void;
  onClose: () => void;
}) {
  const [filter, setFilter] = useState<FilterKind>("all");

  const { sections, ungrouped, smartFilms, counts } = useMemo(() => {
    const secs = nodes.filter((n) => n.type === "section");
    const secIds = new Set(secs.map((s) => s.id));
    const dataNodes = nodes.filter((n) => n.type !== "section");

    const bySection = new Map<string, CanvasFlowNode[]>();
    for (const s of secs) bySection.set(s.id, []);
    const free: CanvasFlowNode[] = [];

    let idleCount = 0;
    let runningCount = 0;
    let failedCount = 0;

    for (const n of dataNodes) {
      const h = hydratedMap[n.id];
      if (matchesFilter(n, h, "idle")) idleCount += 1;
      if (matchesFilter(n, h, "running")) runningCount += 1;
      if (matchesFilter(n, h, "failed")) failedCount += 1;

      if (!matchesFilter(n, h, filter)) continue;
      if (n.parentId && secIds.has(n.parentId)) {
        bySection.get(n.parentId)!.push(n);
      } else {
        free.push(n);
      }
    }

    const films = dataNodes
      .filter((n) => n.type === "smart_film")
      .map((f) => ({
        film: f,
        shots: resolveOrderedSmartFilmShots(f, nodes, edges),
      }));

    return {
      sections: secs.map((s) => ({ section: s, items: bySection.get(s.id) || [] })),
      ungrouped: free,
      smartFilms: films,
      counts: {
        all: dataNodes.length,
        idle: idleCount,
        running: runningCount,
        failed: failedCount,
      },
    };
  }, [nodes, edges, hydratedMap, filter]);

  const renderRow = (n: CanvasFlowNode, prefix?: string) => {
    const h = hydratedMap[n.id];
    const thumb = nodeVisualThumb(n, h);
    const dur =
      n.type === "video"
        ? `${Number(n.data.duration) || 5}s`
        : n.type === "audio" && getNodeAudioSrc(n, h).duration
          ? formatClockDuration(getNodeAudioSrc(n, h).duration)
          : "";

    return (
      <button
        key={n.id}
        type="button"
        onClick={() => onFocusNode(n.id)}
        className={`flex w-full items-center gap-2 rounded-xl px-2 py-1.5 text-left transition hover:bg-raise ${
          n.selected ? "bg-accs/80 text-accd" : "text-ink"
        }`}>
        <div className="flex h-7 w-7 shrink-0 items-center justify-center overflow-hidden rounded-lg bg-stage/90 text-ink4">
          {thumb ? (
            <img
              src={posterUrl(thumb, 100)}
              alt=""
              loading="lazy"
              className="h-full w-full object-cover"
            />
          ) : (
            <Icon name={nodeIconName(n.type)} size={13} />
          )}
        </div>
        <div className="min-w-0 flex-1">
          <div className="truncate text-[12px] font-medium leading-4">
            {prefix ? <span className="mr-1 font-mono text-[10.5px] text-acc">{prefix}</span> : null}
            {n.data.title || n.type}
          </div>
          {dur && <div className="font-mono text-[10px] text-ink4">{dur}</div>}
        </div>
        <NodeStatusDot status={h?.status} />
      </button>
    );
  };

  return (
    <aside
      className={`glass-sidebar drawer-in absolute bottom-3 left-3 top-[60px] z-20 flex flex-col overflow-hidden rounded-2xl border border-line shadow-pop ${
        narrow ? "w-[236px]" : "w-[256px]"
      }`}>
      <div className="flex items-center justify-between gap-2 border-b border-line/80 px-3 py-2.5">
        <div className="flex items-center gap-1.5">
          <Icon name="layers" size={14} className="text-acc" />
          <span className="text-[13px] font-semibold text-ink">分镜大纲</span>
          <span className="font-mono text-[11px] text-ink4">{counts.all}</span>
        </div>
        <button
          type="button"
          onClick={onClose}
          title="收起分镜大纲"
          aria-label="收起分镜大纲"
          className="flex h-6 w-6 items-center justify-center rounded-lg text-ink4 transition hover:bg-raise hover:text-ink">
          <Icon name="close" size={13} />
        </button>
      </div>

      {/* 快速状态筛选胶囊 */}
      <div className="grid grid-cols-4 gap-1 border-b border-line/70 px-2.5 py-2 text-[11px]">
        {(
          [
            { key: "all", label: "全部", n: counts.all },
            { key: "idle", label: "未生", n: counts.idle },
            { key: "running", label: "进行", n: counts.running },
            { key: "failed", label: "失败", n: counts.failed },
          ] as const
        ).map((tab) => (
          <button
            key={tab.key}
            type="button"
            onClick={() => setFilter(tab.key)}
            className={`rounded-lg py-1 font-medium transition ${
              filter === tab.key
                ? "bg-accs text-accd"
                : "bg-raise/70 text-ink3 hover:bg-press hover:text-ink"
            }`}>
            {tab.label}
            {tab.n > 0 ? <span className="ml-0.5 font-mono text-[10px]">{tab.n}</span> : null}
          </button>
        ))}
      </div>

      <div className="min-h-0 flex-1 space-y-3 overflow-auto p-2">
        {/* 成片分镜序总览 */}
        {filter === "all" && smartFilms.length > 0 && (
          <div className="space-y-1">
            {smartFilms.map(({ film, shots }) => (
              <div key={film.id} className="rounded-xl border border-line/80 bg-card/70 p-1.5">
                <button
                  type="button"
                  onClick={() => onFocusNode(film.id)}
                  className="flex w-full items-center justify-between gap-1.5 rounded-lg px-1.5 py-1 text-left text-[11.5px] font-semibold text-accd hover:bg-accs/60">
                  <span className="flex min-w-0 items-center gap-1.5">
                    <Icon name="clapperboard" size={12} className="shrink-0" />
                    <span className="truncate">{film.data.title || "智能成片"}</span>
                  </span>
                  <span className="shrink-0 font-mono text-[10.5px] text-ink4">
                    {shots.length} 镜
                  </span>
                </button>
                {shots.length > 0 && (
                  <div className="mt-1 space-y-0.5 pl-1">
                    {shots.map((s, idx) =>
                      renderRow(s, String(idx + 1).padStart(2, "0")),
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}

        {/* 按分区树展示 */}
        {sections.map(({ section, items }) => {
          if (filter !== "all" && items.length === 0) return null;
          return (
            <div key={section.id} className="space-y-1">
              <button
                type="button"
                onClick={() => onFocusNode(section.id)}
                className="flex w-full items-center justify-between px-2 py-0.5 text-[11px] font-semibold text-ink3 hover:text-ink">
                <span className="truncate">{section.data.title || "分区"}</span>
                <span className="font-mono text-[10px] text-ink4">{items.length}</span>
              </button>
              <div className="space-y-0.5">
                {items.map((n) => renderRow(n))}
              </div>
            </div>
          );
        })}

        {/* 未归分区节点 */}
        {ungrouped.length > 0 && (
          <div className="space-y-1">
            {sections.length > 0 && (
              <div className="px-2 py-0.5 text-[11px] font-semibold text-ink4">
                画布节点
              </div>
            )}
            <div className="space-y-0.5">
              {ungrouped.map((n) => renderRow(n))}
            </div>
          </div>
        )}

        {sections.every((s) => s.items.length === 0) && ungrouped.length === 0 && (
          <div className="py-10 text-center text-[12px] text-ink4">
            当前筛选条件下暂无节点
          </div>
        )}
      </div>
    </aside>
  );
}

export default CanvasOutlineDrawer;
