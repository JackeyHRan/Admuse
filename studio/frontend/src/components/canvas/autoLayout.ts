import type { CanvasFlowEdge, CanvasFlowNode } from "./types";
import type { AlignKind } from "./context";
import {
  estimateNodeBox,
  getAbsoluteNodePosition,
  getDefaultNodeSize,
  SECTION_COLLAPSED_H,
  SECTION_COLLAPSED_W,
  SECTION_MIN_H,
  SECTION_MIN_W,
  sortNodesForTimeline,
  sortNodesParentsFirst,
} from "./utils";

const LANE_GAP_X = 128;
const ROW_GAP_Y = 34;
const COL_GAP_X = 48;
const SECTION_PAD_X = 32;
const SECTION_HEADER_H = 58;
const SECTION_PAD_BOTTOM = 28;

function semanticBaseLane(node: CanvasFlowNode): number {
  if (node.type === "smart_film") return 3;
  if (node.type === "audio") return 2;
  if (node.type === "video" || node.type === "imported_film") return 2;
  if (node.type === "image") {
    if (node.data.image_role === "character" || node.data.image_role === "prop") return 0;
    if (node.data.origin === "upload" && !node.data.image_role) return 0;
    return 1;
  }
  if (node.type === "section") {
    switch (node.data.section_kind) {
      case "character":
        return 0;
      case "scene":
      case "storyboard":
        return 1;
      case "shots":
      case "audio":
        return 2;
      case "film":
        return 3;
      default:
        return 1;
    }
  }
  return 1;
}

function measureNode(node: CanvasFlowNode): { w: number; h: number } {
  const def = getDefaultNodeSize(node);
  return {
    w: Math.max(node.measured?.width || 0, def.w),
    h: Math.max(node.measured?.height || 0, def.h),
  };
}

/**
 * 零依赖分层 DAG + 分区网格自动排版引擎（一键排版 ⇧⌘L）：
 * - 按拓扑深度与语义阶段自动分泳道：[角色/商品] → [场景/分镜图] → [分镜视频网格 + 音频] → [智能成片]；
 * - 完整保留 GroupSectionNode 父子归属关系：自动重排分区内网格并紧贴计算分区尺寸，换算为 parentId 相对坐标；
 * - 无外部库依赖，0 kB 额外包体，保证 ≤500 kB chunk 预算。
 */
export function computeAutoLayout(
  nodes: CanvasFlowNode[],
  edges: CanvasFlowEdge[],
): CanvasFlowNode[] {
  if (nodes.length === 0) return nodes;

  const nodesById = new Map(nodes.map((n) => [n.id, n]));
  const sections = nodes.filter((n) => n.type === "section");
  const sectionIds = new Set(sections.map((s) => s.id));

  /* 1. 计算 DAG 拓扑层级（仅考虑真实数据流节点，防环保护） */
  const dataNodes = nodes.filter((n) => n.type !== "section");
  const inEdges = new Map<string, string[]>();
  for (const n of dataNodes) inEdges.set(n.id, []);
  for (const e of edges) {
    if (inEdges.has(e.target) && nodesById.has(e.source) && e.source !== e.target) {
      inEdges.get(e.target)!.push(e.source);
    }
  }

  const depthMemo = new Map<string, number>();
  const visiting = new Set<string>();
  const getTopoDepth = (id: string): number => {
    if (depthMemo.has(id)) return depthMemo.get(id)!;
    if (visiting.has(id)) return 0;
    visiting.add(id);
    const parents = inEdges.get(id) || [];
    let best = 0;
    for (const pid of parents) {
      best = Math.max(best, getTopoDepth(pid) + 1);
    }
    visiting.delete(id);
    depthMemo.set(id, best);
    return best;
  };

  const nodeLane = new Map<string, number>();
  for (const n of dataNodes) {
    const base = semanticBaseLane(n);
    const topo = getTopoDepth(n.id);
    // 兼顾语义泳道与实际拓扑深度（例如视频抽帧 -> 派生视频 -> 成片自然往右推进）
    let lane = Math.max(base, topo);
    if (n.type === "smart_film") {
      // 智能成片始终落于最右终汇列
      lane = Math.max(3, topo);
    }
    nodeLane.set(n.id, lane);
  }
  const maxNonFilmLane = Math.max(
    0,
    ...dataNodes.filter((n) => n.type !== "smart_film").map((n) => nodeLane.get(n.id) ?? 0),
  );
  for (const n of dataNodes) {
    if (n.type === "smart_film") {
      nodeLane.set(n.id, Math.max(nodeLane.get(n.id) ?? 3, maxNonFilmLane + 1));
    }
  }

  /* 2. 分组收集：每个 Section 内部排成干净网格，并求包围盒尺寸 */
  const childrenBySection = new Map<string, CanvasFlowNode[]>();
  for (const s of sections) childrenBySection.set(s.id, []);
  const topLevelDataNodes: CanvasFlowNode[] = [];

  for (const n of dataNodes) {
    if (n.parentId && sectionIds.has(n.parentId)) {
      childrenBySection.get(n.parentId)!.push(n);
    } else {
      topLevelDataNodes.push(n);
    }
  }

  const updatedPositions = new Map<string, { x: number; y: number }>();
  const updatedSectionSizes = new Map<string, { w: number; h: number; fullW: number; fullH: number }>();
  const sectionLane = new Map<string, number>();

  for (const sec of sections) {
    const kids = childrenBySection.get(sec.id) || [];
    const sortedKids = sortNodesForTimeline(kids, nodes);
    if (sortedKids.length === 0) {
      sectionLane.set(sec.id, semanticBaseLane(sec));
      updatedSectionSizes.set(sec.id, {
        w: sec.data.collapsed ? SECTION_COLLAPSED_W : 420,
        h: sec.data.collapsed ? SECTION_COLLAPSED_H : 240,
        fullW: 420,
        fullH: 240,
      });
      continue;
    }

    // 分区泳道：含智能成片或 film 分区固定落最右终汇列，其余取子节点主泳道中位数
    const lanes = sortedKids.map((k) => nodeLane.get(k.id) ?? 1).sort((a, b) => a - b);
    const hasSmartFilm = sortedKids.some((k) => k.type === "smart_film");
    sectionLane.set(
      sec.id,
      hasSmartFilm || sec.data.section_kind === "film"
        ? lanes[lanes.length - 1]
        : lanes[Math.floor(lanes.length / 2)],
    );

    // 混合配乐/配音 + 智能成片分区：左列紧排音频卡，右列排智能成片，避免高卡片拉空同行垂直间距
    const filmKids = sortedKids.filter((k) => k.type === "smart_film");
    const nonFilmKids = sortedKids.filter((k) => k.type !== "smart_film");
    if (filmKids.length > 0 && nonFilmKids.length > 0) {
      let leftW = 0;
      let leftY = SECTION_HEADER_H;
      for (const k of nonFilmKids) {
        const sz = measureNode(k);
        leftW = Math.max(leftW, sz.w);
        updatedPositions.set(k.id, { x: SECTION_PAD_X, y: Math.round(leftY) });
        leftY += sz.h + 24;
      }
      const rightX = SECTION_PAD_X + leftW + COL_GAP_X + 36;
      let rightW = 0;
      let rightY = SECTION_HEADER_H;
      for (const k of filmKids) {
        const sz = measureNode(k);
        rightW = Math.max(rightW, sz.w);
        updatedPositions.set(k.id, { x: Math.round(rightX), y: Math.round(rightY) });
        rightY += sz.h + ROW_GAP_Y;
      }
      const fullW = Math.max(SECTION_MIN_W, Math.round(rightX + rightW + SECTION_PAD_X));
      const fullH = Math.max(
        SECTION_MIN_H,
        Math.round(Math.max(leftY - 24, rightY - ROW_GAP_Y) + SECTION_PAD_BOTTOM),
      );
      updatedSectionSizes.set(sec.id, {
        w: sec.data.collapsed ? SECTION_COLLAPSED_W : fullW,
        h: sec.data.collapsed ? SECTION_COLLAPSED_H : fullH,
        fullW,
        fullH,
      });
      continue;
    }

    const isShotGrid =
      sec.data.section_kind === "shots" ||
      sortedKids.filter((k) => k.type === "video").length >= 4;
    const cols = isShotGrid
      ? Math.min(4, Math.max(2, Math.ceil(Math.sqrt(sortedKids.length))))
      : sortedKids.length >= 5
        ? 2
        : 1;

    const colWidths = new Array<number>(cols).fill(0);
    const rows = Math.ceil(sortedKids.length / cols);
    const rowHeights = new Array<number>(rows).fill(0);

    sortedKids.forEach((k, idx) => {
      const c = idx % cols;
      const r = Math.floor(idx / cols);
      const sz = measureNode(k);
      colWidths[c] = Math.max(colWidths[c], sz.w);
      rowHeights[r] = Math.max(rowHeights[r], sz.h);
    });

    const colX: number[] = [];
    let cx = SECTION_PAD_X;
    for (let c = 0; c < cols; c++) {
      colX.push(cx);
      cx += colWidths[c] + COL_GAP_X;
    }
    const rowY: number[] = [];
    let cy = SECTION_HEADER_H;
    for (let r = 0; r < rows; r++) {
      rowY.push(cy);
      cy += rowHeights[r] + ROW_GAP_Y;
    }

    sortedKids.forEach((k, idx) => {
      const c = idx % cols;
      const r = Math.floor(idx / cols);
      updatedPositions.set(k.id, { x: Math.round(colX[c]), y: Math.round(rowY[r]) });
    });

    const fullW = Math.max(
      SECTION_MIN_W,
      Math.round(
        SECTION_PAD_X * 2 +
          colWidths.reduce((s, w) => s + w, 0) +
          Math.max(0, cols - 1) * COL_GAP_X,
      ),
    );
    const fullH = Math.max(
      SECTION_MIN_H,
      Math.round(
        SECTION_HEADER_H +
          rowHeights.reduce((s, h) => s + h, 0) +
          Math.max(0, rows - 1) * ROW_GAP_Y +
          SECTION_PAD_BOTTOM,
      ),
    );
    updatedSectionSizes.set(sec.id, {
      w: sec.data.collapsed ? SECTION_COLLAPSED_W : fullW,
      h: sec.data.collapsed ? SECTION_COLLAPSED_H : fullH,
      fullW,
      fullH,
    });
  }

  /* 3. 将顶层节点与分区块按泳道从左到右无碰撞排布（大镜头池自动多列折行） */
  type TopItem = {
    node: CanvasFlowNode;
    lane: number;
    w: number;
    h: number;
    orderWeight: number;
  };

  const topItems: TopItem[] = [];
  for (const s of sections) {
    const sz = updatedSectionSizes.get(s.id) || { w: 420, h: 260 };
    const lane = sectionLane.get(s.id) ?? 1;
    const typeBias = s.data.section_kind === "audio" ? 100 : 0;
    topItems.push({ node: s, lane, w: sz.w, h: sz.h, orderWeight: typeBias });
  }
  for (const n of topLevelDataNodes) {
    const sz = measureNode(n);
    const lane = nodeLane.get(n.id) ?? 1;
    const typeBias = n.type === "audio" ? 100 : n.type === "imported_film" ? 50 : 0;
    topItems.push({ node: n, lane, w: sz.w, h: sz.h, orderWeight: typeBias });
  }

  const byLane = new Map<number, TopItem[]>();
  for (const item of topItems) {
    const list = byLane.get(item.lane) || [];
    list.push(item);
    byLane.set(item.lane, list);
  }

  const sortedLanes = Array.from(byLane.keys()).sort((a, b) => a - b);
  let cursorX = 80;

  for (const lane of sortedLanes) {
    const items = byLane.get(lane)!;
    // 分离音频与常规视觉卡，音频排在泳道底部更符合时间轴直觉
    const nonAudio = items.filter((i) => i.orderWeight < 100);
    const audioItems = items.filter((i) => i.orderWeight >= 100);
    const orderedNonAudio = sortNodesForTimeline(
      nonAudio.map((i) => i.node),
      nodes,
    ).map((n) => nonAudio.find((i) => i.node.id === n.id)!);
    const orderedAudio = sortNodesForTimeline(
      audioItems.map((i) => i.node),
      nodes,
    ).map((n) => audioItems.find((i) => i.node.id === n.id)!);

    // 若未打组的单泳道含 ≥6 个普通镜头，自动折成 2~3 列网格避免垂直超长
    const onlySimpleCards = orderedNonAudio.every((i) => i.node.type !== "section");
    const gridCols =
      onlySimpleCards && orderedNonAudio.length >= 6
        ? Math.min(3, Math.ceil(orderedNonAudio.length / 4))
        : 1;

    let laneMaxW = 0;
    let cursorY = 80;

    if (gridCols > 1) {
      const colWidths = new Array<number>(gridCols).fill(0);
      const rows = Math.ceil(orderedNonAudio.length / gridCols);
      const rowHeights = new Array<number>(rows).fill(0);
      orderedNonAudio.forEach((it, idx) => {
        const c = idx % gridCols;
        const r = Math.floor(idx / gridCols);
        colWidths[c] = Math.max(colWidths[c], it.w);
        rowHeights[r] = Math.max(rowHeights[r], it.h);
      });
      const colOffsets: number[] = [];
      let ox = 0;
      for (let c = 0; c < gridCols; c++) {
        colOffsets.push(ox);
        ox += colWidths[c] + COL_GAP_X;
      }
      laneMaxW = Math.max(laneMaxW, ox - COL_GAP_X);
      let ry = cursorY;
      for (let r = 0; r < rows; r++) {
        for (let c = 0; c < gridCols; c++) {
          const idx = r * gridCols + c;
          if (idx >= orderedNonAudio.length) break;
          const it = orderedNonAudio[idx];
          updatedPositions.set(it.node.id, {
            x: Math.round(cursorX + colOffsets[c]),
            y: Math.round(ry),
          });
        }
        ry += rowHeights[r] + ROW_GAP_Y;
      }
      cursorY = ry + 16;
    } else {
      for (const it of orderedNonAudio) {
        updatedPositions.set(it.node.id, {
          x: Math.round(cursorX),
          y: Math.round(cursorY),
        });
        cursorY += it.h + ROW_GAP_Y;
        laneMaxW = Math.max(laneMaxW, it.w);
      }
    }

    for (const it of orderedAudio) {
      updatedPositions.set(it.node.id, {
        x: Math.round(cursorX),
        y: Math.round(cursorY),
      });
      cursorY += it.h + ROW_GAP_Y;
      laneMaxW = Math.max(laneMaxW, it.w);
    }

    cursorX += Math.max(300, laneMaxW) + LANE_GAP_X;
  }

  /* 4. 组装新节点数组，确保父分区永远排在子节点之前 */
  const nextNodes = nodes.map((n) => {
    const pos = updatedPositions.get(n.id) || n.position;
    if (n.type === "section") {
      const sz = updatedSectionSizes.get(n.id);
      if (sz) {
        return {
          ...n,
          position: pos,
          data: {
            ...n.data,
            expanded_width: sz.fullW,
            expanded_height: sz.fullH,
          },
          style: { ...n.style, width: sz.w, height: sz.h },
        };
      }
    }
    return { ...n, position: pos };
  });

  return sortNodesParentsFirst(nextNodes);
}

/** 多选对齐 / 等距分布 / 4列分镜网格整理（Floating Batch HUD） */
export function alignAndDistributeNodes(
  allNodes: CanvasFlowNode[],
  selectedIds: string[],
  kind: AlignKind,
): CanvasFlowNode[] {
  const idSet = new Set(selectedIds);
  const nodesById = new Map(allNodes.map((n) => [n.id, n]));
  const targets = allNodes.filter((n) => idSet.has(n.id) && n.type !== "section");
  if (targets.length < 2) return allNodes;

  const boxes = targets.map((n) => ({ node: n, box: estimateNodeBox(n, nodesById) }));
  const absTargets = new Map<string, { x: number; y: number }>();

  if (kind === "left") {
    const minX = Math.min(...boxes.map((b) => b.box.x));
    for (const { node, box } of boxes) absTargets.set(node.id, { x: minX, y: box.y });
  } else if (kind === "center_x") {
    const avgCenter =
      boxes.reduce((sum, b) => sum + b.box.x + b.box.w / 2, 0) / boxes.length;
    for (const { node, box } of boxes) {
      absTargets.set(node.id, { x: Math.round(avgCenter - box.w / 2), y: box.y });
    }
  } else if (kind === "top") {
    const minY = Math.min(...boxes.map((b) => b.box.y));
    for (const { node, box } of boxes) absTargets.set(node.id, { x: box.x, y: minY });
  } else if (kind === "distribute_h") {
    const sorted = [...boxes].sort((a, b) => a.box.x - b.box.x);
    let x = sorted[0].box.x;
    const baseY = sorted[0].box.y;
    for (const { node, box } of sorted) {
      absTargets.set(node.id, { x: Math.round(x), y: Math.round(baseY) });
      x += box.w + COL_GAP_X;
    }
  } else if (kind === "distribute_v") {
    const sorted = [...boxes].sort((a, b) => a.box.y - b.box.y);
    const baseX = sorted[0].box.x;
    let y = sorted[0].box.y;
    for (const { node, box } of sorted) {
      absTargets.set(node.id, { x: Math.round(baseX), y: Math.round(y) });
      y += box.h + ROW_GAP_Y;
    }
  } else if (kind === "grid_4") {
    const sortedNodes = sortNodesForTimeline(targets, allNodes);
    const minX = Math.min(...boxes.map((b) => b.box.x));
    const minY = Math.min(...boxes.map((b) => b.box.y));
    const cols = Math.min(4, sortedNodes.length);
    const rows = Math.ceil(sortedNodes.length / cols);
    const colW = new Array<number>(cols).fill(0);
    const rowH = new Array<number>(rows).fill(0);
    sortedNodes.forEach((n, idx) => {
      const b = estimateNodeBox(n, nodesById);
      colW[idx % cols] = Math.max(colW[idx % cols], b.w);
      rowH[Math.floor(idx / cols)] = Math.max(rowH[Math.floor(idx / cols)], b.h);
    });
    const colX: number[] = [];
    let cx = minX;
    for (let c = 0; c < cols; c++) {
      colX.push(cx);
      cx += colW[c] + COL_GAP_X;
    }
    const rowY: number[] = [];
    let cy = minY;
    for (let r = 0; r < rows; r++) {
      rowY.push(cy);
      cy += rowH[r] + ROW_GAP_Y;
    }
    sortedNodes.forEach((n, idx) => {
      absTargets.set(n.id, {
        x: Math.round(colX[idx % cols]),
        y: Math.round(rowY[Math.floor(idx / cols)]),
      });
    });
  }

  return allNodes.map((n) => {
    const abs = absTargets.get(n.id);
    if (!abs) return n;
    if (n.parentId) {
      const parent = nodesById.get(n.parentId);
      if (parent) {
        const pAbs = getAbsoluteNodePosition(parent, nodesById);
        return {
          ...n,
          position: { x: Math.round(abs.x - pAbs.x), y: Math.round(abs.y - pAbs.y) },
        };
      }
    }
    return { ...n, position: abs };
  });
}
