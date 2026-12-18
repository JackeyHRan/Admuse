import React, { memo } from "react";
import {
  BaseEdge,
  EdgeLabelRenderer,
  getBezierPath,
  type EdgeProps,
} from "@xyflow/react";
import { Icon } from "@/components/ui";
import {
  useCanvasActions,
  useEdgeHighlightMode,
  useZoomLod,
} from "./context";

function semanticEdgeStroke(targetHandle?: string | null): string {
  switch (targetHandle) {
    case "first_frame":
    case "vo":
      return "var(--color-violet)";
    case "bgm":
    case "audio_ref":
      return "var(--color-ok)";
    case "shots":
    case "ref":
    default:
      return "var(--color-acc)";
  }
}

function SemanticEdgeInner({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  targetHandleId,
  selected,
  markerEnd,
}: EdgeProps) {
  const actions = useCanvasActions();
  const mode = useEdgeHighlightMode(id);
  const lod = useZoomLod();

  const [edgePath, labelX, labelY] = getBezierPath({
    sourceX,
    sourceY,
    sourcePosition,
    targetX,
    targetY,
    targetPosition,
  });

  const isActive = Boolean(selected || mode === "focus");
  const strokeColor = isActive
    ? semanticEdgeStroke(targetHandleId)
    : "var(--color-line2)";
  const strokeOpacity = selected
    ? 1
    : mode === "focus"
      ? 0.96
      : mode === "dim"
        ? 0.08
        : lod === "overview"
          ? 0.12
          : 0.28;
  const strokeWidth = selected ? 2.6 : mode === "focus" ? 2.3 : 1.5;

  return (
    <>
      <BaseEdge
        id={id}
        path={edgePath}
        markerEnd={markerEnd}
        interactionWidth={18}
        style={{
          stroke: strokeColor,
          strokeOpacity,
          strokeWidth,
          transition: "stroke 140ms ease, stroke-opacity 140ms ease, stroke-width 140ms ease",
        }}
      />
      {selected && (
        <EdgeLabelRenderer>
          <div
            style={{
              position: "absolute",
              transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)`,
              pointerEvents: "all",
            }}
            className="nodrag nopan z-20">
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                actions.deleteEdge(id);
              }}
              title="断开此连线"
              aria-label="断开连线"
              className="flex h-5 w-5 items-center justify-center rounded-full border border-line bg-card text-ink3 shadow-card transition hover:border-bad/40 hover:bg-bads hover:text-bad active:scale-95">
              <Icon name="close" size={10} />
            </button>
          </div>
        </EdgeLabelRenderer>
      )}
    </>
  );
}

export const SemanticEdge = memo(SemanticEdgeInner);
