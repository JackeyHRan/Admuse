import type { CanvasSyncEvent } from "@/lib/assistantBus";
import type { CanvasNodeType, StoredCanvasEdge, StoredCanvasNode } from "./types";
import {
  SERVER_OWNED_DATA_KEYS,
  canonicalizeJson,
  normalizeNodeType,
  SECTION_COLLAPSED_H,
  SECTION_COLLAPSED_W,
  SECTION_MIN_H,
  SECTION_MIN_W,
  userEditableGraphFingerprint,
} from "./utils";

export interface CanvasGraphSnapshot {
  name: string;
  nodes: StoredCanvasNode[];
  edges: StoredCanvasEdge[];
}

export interface ThreeWayMergeResult {
  name: string;
  nodes: StoredCanvasNode[];
  edges: StoredCanvasEdge[];
  conflicts: string[];
  mergedDiffersFromServer: boolean;
}

const SERVER_KEY_SET = new Set<string>(SERVER_OWNED_DATA_KEYS);
const LAYOUT_DATA_KEYS = new Set<string>(["expanded_width", "expanded_height"]);

const TARGET_HANDLE_CAPS: Record<string, number> = {
  ref: 9,
  first_frame: 1,
  audio_ref: 1,
  shots: 64,
  bgm: 4,
  vo: 1,
};

function edgeTypesAllowed(srcType: CanvasNodeType, tgtType: CanvasNodeType, targetHandle: string): boolean {
  if (targetHandle === "ref") {
    return srcType === "image" && (tgtType === "image" || tgtType === "video");
  }
  if (targetHandle === "first_frame") {
    return srcType === "image" && tgtType === "video";
  }
  if (targetHandle === "audio_ref") {
    return srcType === "audio" && (tgtType === "video" || tgtType === "audio");
  }
  if (targetHandle === "shots") {
    return (srcType === "video" || srcType === "imported_film") && tgtType === "smart_film";
  }
  if (targetHandle === "bgm" || targetHandle === "vo") {
    return srcType === "audio" && tgtType === "smart_film";
  }
  return false;
}

function valSig(v: unknown): string {
  if (v === undefined) return "__undef__";
  return JSON.stringify(canonicalizeJson(v));
}

function stripForSemantic(data: Record<string, unknown> | undefined): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  if (!data) return out;
  for (const [k, v] of Object.entries(data)) {
    if (SERVER_KEY_SET.has(k) || LAYOUT_DATA_KEYS.has(k)) continue;
    if (v !== undefined) out[k] = v;
  }
  return out;
}

function nodeSemanticSig(node: StoredCanvasNode): string {
  const type = normalizeNodeType(node.type);
  const parentId = type !== "section" && node.parentId ? node.parentId : null;
  const extent = parentId && node.extent === "parent" ? "parent" : null;
  return JSON.stringify(
    canonicalizeJson({
      type,
      parentId,
      extent,
      data: stripForSemantic(node.data as Record<string, unknown> | undefined),
    }),
  );
}

function getEffectiveExpandedSize(node: StoredCanvasNode): { width: number; height: number } {
  const collapsed = Boolean(node.data?.collapsed);
  const rawW = collapsed
    ? (node.data?.expanded_width ?? node.style?.width)
    : (node.style?.width ?? node.data?.expanded_width);
  const rawH = collapsed
    ? (node.data?.expanded_height ?? node.style?.height)
    : (node.style?.height ?? node.data?.expanded_height);
  return {
    width: Math.max(SECTION_MIN_W, Math.round(Number(rawW) || 460)),
    height: Math.max(SECTION_MIN_H, Math.round(Number(rawH) || 360)),
  };
}

function normalizeSectionStyle(
  type: CanvasNodeType,
  collapsed: boolean,
  expandedSize: { width: number; height: number },
): { width: number; height: number } | undefined {
  if (type !== "section") return undefined;
  if (collapsed) {
    return { width: SECTION_COLLAPSED_W, height: SECTION_COLLAPSED_H };
  }
  return {
    width: Math.max(SECTION_MIN_W, Math.round(expandedSize.width)),
    height: Math.max(SECTION_MIN_H, Math.round(expandedSize.height)),
  };
}

function applyServerOwnedKeys(
  targetData: Record<string, unknown>,
  serverData: Record<string, unknown> | undefined,
): Record<string, unknown> {
  const out: Record<string, unknown> = { ...targetData };
  for (const k of SERVER_OWNED_DATA_KEYS) {
    if (serverData && serverData[k] !== undefined) {
      out[k] = serverData[k];
    } else {
      delete out[k];
    }
  }
  return out;
}

function roundPos(pos?: { x?: number; y?: number } | null): { x: number; y: number } {
  return {
    x: Math.round(Number(pos?.x) || 0),
    y: Math.round(Number(pos?.y) || 0),
  };
}

function posSig(pos: { x: number; y: number }): string {
  return `${Math.round(pos.x)},${Math.round(pos.y)}`;
}

function worldPosOf(
  node: StoredCanvasNode,
  nodeMap: Map<string, StoredCanvasNode>,
): { x: number; y: number } {
  let x = Math.round(Number(node.position?.x) || 0);
  let y = Math.round(Number(node.position?.y) || 0);
  let curParent = normalizeNodeType(node.type) !== "section" ? (node.parentId ?? null) : null;
  const visited = new Set<string>([node.id]);
  while (curParent && !visited.has(curParent)) {
    visited.add(curParent);
    const parent = nodeMap.get(curParent);
    if (!parent) break;
    x += Math.round(Number(parent.position?.x) || 0);
    y += Math.round(Number(parent.position?.y) || 0);
    curParent = normalizeNodeType(parent.type) !== "section" ? (parent.parentId ?? null) : null;
  }
  return { x, y };
}

function edgeSemanticTuple(e: StoredCanvasEdge): string {
  return `${e.source}|${e.sourceHandle ?? "out"}|${e.target}|${e.targetHandle ?? "ref"}`;
}

function mergeScalar3Way<T>(
  b: T,
  l: T,
  s: T,
): { value: T; conflicted: boolean } {
  const bv = valSig(b);
  const lv = valSig(l);
  const sv = valSig(s);
  if (lv === bv) return { value: s, conflicted: false };
  if (sv === bv) return { value: l, conflicted: false };
  if (lv === sv) return { value: s, conflicted: false };
  return { value: l, conflicted: true };
}

interface PendingNodePlan {
  id: string;
  type: CanvasNodeType;
  parentId: string | null;
  extent: "parent" | null;
  data: Record<string, unknown>;
  style?: { width: number; height: number };
  b?: StoredCanvasNode;
  l?: StoredCanvasNode;
  s?: StoredCanvasNode;
  /** Source snapshot when only one side created or survived */
  singleSrc?: "local" | "server";
}

/**
 * Pure 3-way merge of canvas graph (base = last known synced snapshot,
 * local = current editor state, server = freshly fetched server snapshot).
 *
 * - Node data is merged per-key so independent edits on the same node
 *   (e.g. local title rename + Agent draft_prompt update, or section collapse
 *   + remote section resize) merge cleanly without false conflicts.
 * - Reparenting and dangling-parent stripping convert node positions through
 *   world coordinates so child cards never jump by the parent's offset, and
 *   `extent: "parent"` is preserved whenever a valid parent remains.
 * - Server-owned keys (job_id, slot_id, session_id, last_task_id, etc.) always
 *   come from server (including deletions when server clears a key).
 * - Edges use 3-way tuple merge by id (preserving local retargets), filter out
 *   invalid endpoint types, and enforce backend target handle caps (`first_frame`,
 *   `audio_ref`, `vo` <= 1, etc.) so merged PUTs never fail with 400.
 */
export function threeWayMerge(
  base: CanvasGraphSnapshot,
  local: CanvasGraphSnapshot,
  server: CanvasGraphSnapshot,
): ThreeWayMergeResult {
  const baseNodes = new Map((base.nodes || []).map((n) => [n.id, n]));
  const localNodes = new Map((local.nodes || []).map((n) => [n.id, n]));
  const serverNodes = new Map((server.nodes || []).map((n) => [n.id, n]));

  // Deterministic ordering: server order first, then local-only nodes
  const orderedIds: string[] = [];
  const seen = new Set<string>();
  for (const n of server.nodes || []) {
    if (!seen.has(n.id)) {
      seen.add(n.id);
      orderedIds.push(n.id);
    }
  }
  for (const n of local.nodes || []) {
    if (!seen.has(n.id)) {
      seen.add(n.id);
      orderedIds.push(n.id);
    }
  }

  const conflictsSet = new Set<string>();
  const addConflict = (id: string) => {
    if (id) conflictsSet.add(id);
  };

  const plans: PendingNodePlan[] = [];

  for (const id of orderedIds) {
    const b = baseNodes.get(id);
    const l = localNodes.get(id);
    const s = serverNodes.get(id);

    if (b && l && s) {
      const bType = normalizeNodeType(b.type);
      const lType = normalizeNodeType(l.type);
      const sType = normalizeNodeType(s.type);
      const typeMerge = mergeScalar3Way(bType, lType, sType);
      if (typeMerge.conflicted) addConflict(id);
      const mergedType = typeMerge.value;

      const bPid = bType !== "section" ? (b.parentId ?? null) : null;
      const lPid = lType !== "section" ? (l.parentId ?? null) : null;
      const sPid = sType !== "section" ? (s.parentId ?? null) : null;
      const pidMerge =
        mergedType === "section"
          ? { value: null as string | null, conflicted: false }
          : mergeScalar3Way(bPid, lPid, sPid);
      if (pidMerge.conflicted) addConflict(id);
      const mergedParentId = pidMerge.value;

      const bExt = bPid && b.extent === "parent" ? "parent" : null;
      const lExt = lPid && l.extent === "parent" ? "parent" : null;
      const sExt = sPid && s.extent === "parent" ? "parent" : null;
      const extMerge =
        mergedParentId
          ? mergeScalar3Way<"parent" | null>(bExt, lExt, sExt)
          : { value: null as "parent" | null, conflicted: false };
      if (extMerge.conflicted) addConflict(id);
      const mergedExtent = mergedParentId ? extMerge.value : null;

      // Per-key merge of semantic data fields
      const bData = (b.data || {}) as Record<string, unknown>;
      const lData = (l.data || {}) as Record<string, unknown>;
      const sData = (s.data || {}) as Record<string, unknown>;
      const allKeys = new Set<string>([
        ...Object.keys(bData),
        ...Object.keys(lData),
        ...Object.keys(sData),
      ]);
      const mergedData: Record<string, unknown> = {};
      for (const k of allKeys) {
        if (SERVER_KEY_SET.has(k) || LAYOUT_DATA_KEYS.has(k)) continue;
        const km = mergeScalar3Way(bData[k], lData[k], sData[k]);
        if (km.conflicted) addConflict(id);
        if (km.value !== undefined) {
          mergedData[k] = km.value;
        }
      }

      // Section expanded size merge (independent of collapsed flag!)
      let style: { width: number; height: number } | undefined;
      if (mergedType === "section") {
        const bExp = getEffectiveExpandedSize(b);
        const lExp = getEffectiveExpandedSize(l);
        const sExp = getEffectiveExpandedSize(s);
        const bExpSig = `${bExp.width}x${bExp.height}`;
        const lExpSig = `${lExp.width}x${lExp.height}`;
        const sExpSig = `${sExp.width}x${sExp.height}`;
        let chosenExp: { width: number; height: number };
        if (lExpSig === bExpSig) chosenExp = sExp;
        else if (sExpSig === bExpSig) chosenExp = lExp;
        else chosenExp = lExp;

        const collapsed = Boolean(mergedData.collapsed);
        if (
          collapsed ||
          lData.expanded_width !== undefined ||
          sData.expanded_width !== undefined
        ) {
          mergedData.expanded_width = chosenExp.width;
          mergedData.expanded_height = chosenExp.height;
        }
        style = normalizeSectionStyle(mergedType, collapsed, chosenExp);
      }

      const finalData = applyServerOwnedKeys(mergedData, sData);
      plans.push({
        id,
        type: mergedType,
        parentId: mergedParentId,
        extent: mergedExtent,
        data: finalData,
        style,
        b,
        l,
        s,
      });
    } else if (b && !l && s) {
      // User deleted locally while server still has it
      if (nodeSemanticSig(s) === nodeSemanticSig(b)) {
        // Unchanged on server → honor local delete
      } else {
        addConflict(id);
        const type = normalizeNodeType(s.type);
        const pid = type !== "section" ? (s.parentId ?? null) : null;
        const exp = type === "section" ? getEffectiveExpandedSize(s) : undefined;
        plans.push({
          id,
          type,
          parentId: pid,
          extent: pid && s.extent === "parent" ? "parent" : null,
          data: applyServerOwnedKeys({ ...(s.data || {}) }, s.data as Record<string, unknown>),
          style: exp ? normalizeSectionStyle(type, Boolean(s.data?.collapsed), exp) : undefined,
          s,
          singleSrc: "server",
        });
      }
    } else if (b && l && !s) {
      // Server/Agent deleted while user still has it
      if (nodeSemanticSig(l) === nodeSemanticSig(b)) {
        // Unchanged locally → honor server delete
      } else {
        addConflict(id);
        const type = normalizeNodeType(l.type);
        const pid = type !== "section" ? (l.parentId ?? null) : null;
        const exp = type === "section" ? getEffectiveExpandedSize(l) : undefined;
        plans.push({
          id,
          type,
          parentId: pid,
          extent: pid && l.extent === "parent" ? "parent" : null,
          data: { ...(l.data || {}) },
          style: exp ? normalizeSectionStyle(type, Boolean(l.data?.collapsed), exp) : undefined,
          l,
          singleSrc: "local",
        });
      }
    } else if (!b && l && !s) {
      // Added locally
      const type = normalizeNodeType(l.type);
      const pid = type !== "section" ? (l.parentId ?? null) : null;
      const exp = type === "section" ? getEffectiveExpandedSize(l) : undefined;
      plans.push({
        id,
        type,
        parentId: pid,
        extent: pid && l.extent === "parent" ? "parent" : null,
        data: { ...(l.data || {}) },
        style: exp ? normalizeSectionStyle(type, Boolean(l.data?.collapsed), exp) : undefined,
        l,
        singleSrc: "local",
      });
    } else if (!b && !l && s) {
      // Added on server / by Agent
      const type = normalizeNodeType(s.type);
      const pid = type !== "section" ? (s.parentId ?? null) : null;
      const exp = type === "section" ? getEffectiveExpandedSize(s) : undefined;
      plans.push({
        id,
        type,
        parentId: pid,
        extent: pid && s.extent === "parent" ? "parent" : null,
        data: applyServerOwnedKeys({ ...(s.data || {}) }, s.data as Record<string, unknown>),
        style: exp ? normalizeSectionStyle(type, Boolean(s.data?.collapsed), exp) : undefined,
        s,
        singleSrc: "server",
      });
    } else if (!b && l && s) {
      // Both added same id
      const lType = normalizeNodeType(l.type);
      const sType = normalizeNodeType(s.type);
      const sameSem = nodeSemanticSig(l) === nodeSemanticSig(s);
      if (!sameSem) addConflict(id);
      const chosen = sameSem ? s : l;
      const type = sameSem ? sType : lType;
      const pid = type !== "section" ? (chosen.parentId ?? null) : null;
      const exp = type === "section" ? getEffectiveExpandedSize(l) : undefined;
      plans.push({
        id,
        type,
        parentId: pid,
        extent: pid && chosen.extent === "parent" ? "parent" : null,
        data: applyServerOwnedKeys(
          { ...(chosen.data || {}) },
          s.data as Record<string, unknown>,
        ),
        style: exp ? normalizeSectionStyle(type, Boolean(chosen.data?.collapsed), exp) : undefined,
        l,
        s,
        singleSrc: "local",
      });
    }
  }

  // Pass 1: Resolve all surviving section positions first (sections are always root world coords)
  const validSections = new Map<string, { x: number; y: number }>();
  const resolvedSections: StoredCanvasNode[] = [];
  for (const plan of plans) {
    if (plan.type !== "section") continue;
    let pos: { x: number; y: number };
    if (plan.b && plan.l && plan.s) {
      const bp = roundPos(plan.b.position);
      const lp = roundPos(plan.l.position);
      const sp = roundPos(plan.s.position);
      if (posSig(lp) === posSig(bp)) pos = sp;
      else if (posSig(sp) === posSig(bp)) pos = lp;
      else pos = lp;
    } else if (plan.singleSrc === "local" && plan.l) {
      pos = roundPos(plan.l.position);
    } else if (plan.s) {
      pos = roundPos(plan.s.position);
    } else if (plan.l) {
      pos = roundPos(plan.l.position);
    } else {
      pos = { x: 0, y: 0 };
    }
    validSections.set(plan.id, pos);
    const out: StoredCanvasNode = {
      id: plan.id,
      type: "section",
      position: pos,
      data: plan.data as StoredCanvasNode["data"],
    };
    if (plan.style) out.style = plan.style;
    resolvedSections.push(out);
  }

  // Pass 2: Resolve all non-section nodes with coordinate-space-safe reparenting & dangling parent stripping
  const resolvedChildren: StoredCanvasNode[] = [];
  for (const plan of plans) {
    if (plan.type === "section") continue;
    const finalParentId =
      plan.parentId && validSections.has(plan.parentId) ? plan.parentId : null;
    const finalParentPos = finalParentId ? validSections.get(finalParentId)! : null;
    const finalExtent = finalParentId && plan.extent === "parent" ? "parent" : null;

    let pos: { x: number; y: number };
    if (plan.b && plan.l && plan.s) {
      const bPid = normalizeNodeType(plan.b.type) !== "section" ? (plan.b.parentId ?? null) : null;
      const lPid = normalizeNodeType(plan.l.type) !== "section" ? (plan.l.parentId ?? null) : null;
      const sPid = normalizeNodeType(plan.s.type) !== "section" ? (plan.s.parentId ?? null) : null;
      const parentUnchanged =
        lPid === bPid && sPid === bPid && finalParentId === bPid;

      if (parentUnchanged) {
        const bp = roundPos(plan.b.position);
        const lp = roundPos(plan.l.position);
        const sp = roundPos(plan.s.position);
        if (posSig(lp) === posSig(bp)) pos = sp;
        else if (posSig(sp) === posSig(bp)) pos = lp;
        else pos = lp;
      } else {
        // Reparenting or dangling parent strip: resolve in world coords then project into finalParentId frame
        const bWorld = worldPosOf(plan.b, baseNodes);
        const lWorld = worldPosOf(plan.l, localNodes);
        const sWorld = worldPosOf(plan.s, serverNodes);
        let chosenWorld: { x: number; y: number };
        if (posSig(lWorld) === posSig(bWorld)) chosenWorld = sWorld;
        else if (posSig(sWorld) === posSig(bWorld)) chosenWorld = lWorld;
        else chosenWorld = lWorld;

        pos = finalParentPos
          ? {
              x: Math.round(chosenWorld.x - finalParentPos.x),
              y: Math.round(chosenWorld.y - finalParentPos.y),
            }
          : { x: Math.round(chosenWorld.x), y: Math.round(chosenWorld.y) };
      }
    } else {
      const useLocal = plan.singleSrc === "local" || (!plan.s && Boolean(plan.l));
      const srcNode = useLocal ? plan.l! : plan.s!;
      const srcMap = useLocal ? localNodes : serverNodes;
      const srcPid = normalizeNodeType(srcNode.type) !== "section" ? (srcNode.parentId ?? null) : null;

      if (srcPid === finalParentId) {
        pos = roundPos(srcNode.position);
      } else {
        // Parent vanished or changed: convert via world coordinates
        const w = worldPosOf(srcNode, srcMap);
        pos = finalParentPos
          ? {
              x: Math.round(w.x - finalParentPos.x),
              y: Math.round(w.y - finalParentPos.y),
            }
          : { x: Math.round(w.x), y: Math.round(w.y) };
      }
    }

    const out: StoredCanvasNode = {
      id: plan.id,
      type: plan.type,
      position: pos,
      data: plan.data as StoredCanvasNode["data"],
    };
    if (finalParentId) {
      out.parentId = finalParentId;
      if (finalExtent === "parent") {
        out.extent = "parent";
      }
    }
    resolvedChildren.push(out);
  }

  const sectionsFirst = [...resolvedSections, ...resolvedChildren];
  const aliveNodeTypes = new Map<string, CanvasNodeType>(
    sectionsFirst.map((n) => [n.id, n.type]),
  );

  // 3-way tuple merge for edges by id (preserves local retargets & enforces target handle caps)
  const baseEdges = new Map((base.edges || []).map((e) => [e.id, e]));
  const localEdges = new Map((local.edges || []).map((e) => [e.id, e]));
  const serverEdges = new Map((server.edges || []).map((e) => [e.id, e]));
  const edgeIds: string[] = [];
  const seenEdgeIds = new Set<string>();
  for (const e of server.edges || []) {
    if (!seenEdgeIds.has(e.id)) {
      seenEdgeIds.add(e.id);
      edgeIds.push(e.id);
    }
  }
  for (const e of local.edges || []) {
    if (!seenEdgeIds.has(e.id)) {
      seenEdgeIds.add(e.id);
      edgeIds.push(e.id);
    }
  }

  interface CandidateEdge {
    edge: StoredCanvasEdge;
    priority: number; // 3 = unchanged base edge, 2 = local added/modified, 1 = server added/modified
    changedByLocal: boolean;
    changedByServer: boolean;
  }

  const candidates: CandidateEdge[] = [];
  const seenTuples = new Set<string>();

  for (const eid of edgeIds) {
    const b = baseEdges.get(eid);
    const l = localEdges.get(eid);
    const s = serverEdges.get(eid);
    let chosen: StoredCanvasEdge | undefined;
    let changedByLocal = false;
    let changedByServer = false;

    if (b && l && s) {
      const bT = edgeSemanticTuple(b);
      const lT = edgeSemanticTuple(l);
      const sT = edgeSemanticTuple(s);
      if (lT === bT) {
        chosen = s;
        changedByServer = sT !== bT;
      } else if (sT === bT) {
        chosen = l;
        changedByLocal = true;
      } else if (lT === sT) {
        chosen = s;
        changedByLocal = true;
        changedByServer = true;
      } else {
        // Both sides retargeted the same edge ID differently
        addConflict(l.target);
        chosen = l;
        changedByLocal = true;
        changedByServer = true;
      }
    } else if (b && !l && s) {
      if (edgeSemanticTuple(s) === edgeSemanticTuple(b)) {
        chosen = undefined; // local delete
      } else {
        // Server retargeted while local deleted
        addConflict(s.target);
        chosen = s;
        changedByServer = true;
      }
    } else if (b && l && !s) {
      if (edgeSemanticTuple(l) === edgeSemanticTuple(b)) {
        chosen = undefined; // server delete
      } else {
        // Local retargeted while server deleted
        addConflict(l.target);
        chosen = l;
        changedByLocal = true;
      }
    } else if (!b && l && s) {
      if (edgeSemanticTuple(l) === edgeSemanticTuple(s)) {
        chosen = s;
      } else {
        addConflict(l.target);
        chosen = l;
        changedByLocal = true;
      }
    } else if (!b && l) {
      chosen = l;
      changedByLocal = true;
    } else if (!b && s) {
      chosen = s;
      changedByServer = true;
    }

    if (!chosen) continue;
    if (chosen.source === chosen.target) continue;
    const srcType = aliveNodeTypes.get(chosen.source);
    const tgtType = aliveNodeTypes.get(chosen.target);
    if (!srcType || !tgtType) continue;
    const sh = chosen.sourceHandle ?? "out";
    const th = chosen.targetHandle ?? "ref";
    if (!edgeTypesAllowed(srcType, tgtType, th)) continue;

    const normalized: StoredCanvasEdge = {
      id: chosen.id,
      source: chosen.source,
      target: chosen.target,
      sourceHandle: sh,
      targetHandle: th,
    };
    const tuple = edgeSemanticTuple(normalized);
    if (seenTuples.has(tuple)) continue;
    seenTuples.add(tuple);

    candidates.push({
      edge: normalized,
      priority: !changedByLocal && !changedByServer ? 3 : changedByLocal ? 2 : 1,
      changedByLocal,
      changedByServer,
    });
  }

  // Enforce backend target handle caps across single-cap and multi-cap handles:
  // never silently drop untouched base edges; flag conflict on concurrent cap overflow.
  const byTargetHandle = new Map<string, CandidateEdge[]>();
  for (const c of candidates) {
    const key = `${c.edge.target}|${c.edge.targetHandle ?? "ref"}`;
    const list = byTargetHandle.get(key) || [];
    list.push(c);
    byTargetHandle.set(key, list);
  }

  const droppedEdgeIds = new Set<string>();
  for (const list of byTargetHandle.values()) {
    const th = list[0].edge.targetHandle ?? "ref";
    const cap = TARGET_HANDLE_CAPS[th];
    if (cap == null || list.length <= cap) continue;
    const ranked = [...list].sort((a, b) => b.priority - a.priority);
    const dropped = ranked.slice(cap);
    for (const d of dropped) {
      droppedEdgeIds.add(d.edge.id);
    }
    const hasLocalSide = list.some((c) => c.changedByLocal);
    const hasServerSide = list.some((c) => c.changedByServer);
    const droppedUntouched = dropped.some((c) => !c.changedByLocal && !c.changedByServer);
    if ((hasLocalSide && hasServerSide) || droppedUntouched) {
      addConflict(list[0].edge.target);
    }
  }

  const mergedEdges = candidates
    .filter((c) => !droppedEdgeIds.has(c.edge.id))
    .map((c) => c.edge);

  // 3-way scalar merge for canvas name
  let mergedName: string;
  if (local.name === base.name) mergedName = server.name;
  else if (server.name === base.name) mergedName = local.name;
  else if (local.name === server.name) mergedName = server.name;
  else mergedName = local.name;

  const mergedFp = userEditableGraphFingerprint(mergedName, sectionsFirst, mergedEdges);
  const serverFp = userEditableGraphFingerprint(server.name, server.nodes || [], server.edges || []);

  return {
    name: mergedName,
    nodes: sectionsFirst,
    edges: mergedEdges,
    conflicts: Array.from(conflictsSet),
    mergedDiffersFromServer: mergedFp !== serverFp,
  };
}

function asNonEmptyStringArray(v: unknown): string[] {
  if (!Array.isArray(v)) return [];
  return v.filter((x): x is string => typeof x === "string" && x.length > 0);
}

function cloneJsonValue<T>(v: T): T {
  if (v === null || v === undefined || typeof v !== "object") return v;
  return JSON.parse(JSON.stringify(v)) as T;
}

/**
 * 3-way merge incoming edges for `targetNodeId` during force-mine `applyNode`,
 * preserving all remote edges targeting other nodes and all remote additions/changes
 * on untouched handles of `targetNodeId`.
 */
export function mergeTargetIncomingEdgesForForceApply(
  targetNodeId: string,
  baseEdges: StoredCanvasEdge[],
  localEdges: StoredCanvasEdge[],
  remoteEdges: StoredCanvasEdge[],
  remoteNodes: StoredCanvasNode[],
): StoredCanvasEdge[] {
  const preservedRemoteOther = remoteEdges.filter((e) => e.target !== targetNodeId);
  const aliveRemoteTypes = new Map<string, CanvasNodeType>(
    remoteNodes.map((n) => [n.id, normalizeNodeType(n.type)]),
  );
  const tgtType = aliveRemoteTypes.get(targetNodeId);
  if (!tgtType) return preservedRemoteOther;

  const baseInc = new Map(
    baseEdges.filter((e) => e.target === targetNodeId).map((e) => [e.id, e]),
  );
  const localInc = new Map(
    localEdges.filter((e) => e.target === targetNodeId).map((e) => [e.id, e]),
  );
  const remoteInc = new Map(
    remoteEdges.filter((e) => e.target === targetNodeId).map((e) => [e.id, e]),
  );

  const edgeIds: string[] = [];
  const seenIds = new Set<string>();
  for (const e of remoteEdges) {
    if (e.target === targetNodeId && !seenIds.has(e.id)) {
      seenIds.add(e.id);
      edgeIds.push(e.id);
    }
  }
  for (const e of localEdges) {
    if (e.target === targetNodeId && !seenIds.has(e.id)) {
      seenIds.add(e.id);
      edgeIds.push(e.id);
    }
  }

  interface IncomingCandidate {
    edge: StoredCanvasEdge;
    priority: number; // 3 = unchanged base, 2 = local force-mine edit, 1 = remote edit
  }

  const candidates: IncomingCandidate[] = [];
  const seenTupleIdx = new Map<string, number>();
  const usedIds = new Set<string>(preservedRemoteOther.map((e) => e.id));

  for (const eid of edgeIds) {
    const b = baseInc.get(eid);
    const l = localInc.get(eid);
    const s = remoteInc.get(eid);
    let chosen: StoredCanvasEdge | undefined;
    let changedByLocal = false;
    let changedByServer = false;

    if (b && l && s) {
      const bT = edgeSemanticTuple(b);
      const lT = edgeSemanticTuple(l);
      const sT = edgeSemanticTuple(s);
      if (lT === bT) {
        chosen = s;
        changedByServer = sT !== bT;
      } else if (sT === bT) {
        chosen = l;
        changedByLocal = true;
      } else if (lT === sT) {
        chosen = s;
        changedByLocal = true;
        changedByServer = true;
      } else {
        chosen = l;
        changedByLocal = true;
        changedByServer = true;
      }
    } else if (b && !l && s) {
      chosen = undefined; // force-mine honors explicit local removal
    } else if (b && l && !s) {
      if (edgeSemanticTuple(l) === edgeSemanticTuple(b)) {
        chosen = undefined; // unchanged locally, removed remotely
      } else {
        chosen = l;
        changedByLocal = true;
      }
    } else if (!b && l && s) {
      if (edgeSemanticTuple(l) === edgeSemanticTuple(s)) {
        chosen = s;
        changedByLocal = true;
        changedByServer = true;
      } else {
        chosen = l;
        changedByLocal = true;
      }
    } else if (!b && l) {
      chosen = l;
      changedByLocal = true;
    } else if (!b && s) {
      chosen = s;
      changedByServer = true;
    }

    if (!chosen) continue;
    if (chosen.source === chosen.target) continue;
    const srcType = aliveRemoteTypes.get(chosen.source);
    if (!srcType) continue;
    const sh = chosen.sourceHandle ?? "out";
    const th = chosen.targetHandle ?? "ref";
    if (!edgeTypesAllowed(srcType, tgtType, th)) continue;

    const priority = !changedByLocal && !changedByServer ? 3 : changedByLocal ? 2 : 1;
    const tuple = `${chosen.source}|${sh}|${chosen.target}|${th}`;
    const existingIdx = seenTupleIdx.get(tuple);
    if (existingIdx !== undefined) {
      if (priority > candidates[existingIdx].priority) {
        candidates[existingIdx].priority = priority;
      }
      continue;
    }

    let finalId = chosen.id;
    if (usedIds.has(finalId)) {
      let suffix = 1;
      while (usedIds.has(`${finalId}_${suffix}`)) suffix += 1;
      finalId = `${finalId}_${suffix}`;
    }

    const normalized: StoredCanvasEdge = {
      id: finalId,
      source: chosen.source,
      target: chosen.target,
      sourceHandle: sh,
      targetHandle: th,
    };
    seenTupleIdx.set(tuple, candidates.length);
    usedIds.add(finalId);
    candidates.push({ edge: normalized, priority });
  }

  const byHandle = new Map<string, IncomingCandidate[]>();
  for (const c of candidates) {
    const th = c.edge.targetHandle ?? "ref";
    const list = byHandle.get(th) || [];
    list.push(c);
    byHandle.set(th, list);
  }

  const droppedIds = new Set<string>();
  for (const [th, list] of byHandle.entries()) {
    const cap = TARGET_HANDLE_CAPS[th];
    if (cap == null || list.length <= cap) continue;
    const ranked = [...list].sort((a, b) => b.priority - a.priority);
    for (const d of ranked.slice(cap)) {
      droppedIds.add(d.edge.id);
    }
  }

  const mergedIncoming = candidates
    .filter((c) => !droppedIds.has(c.edge.id))
    .map((c) => c.edge);

  return [...preservedRemoteOther, ...mergedIncoming];
}

/**
 * Coalesce two canvas_sync events while tracking exact `statuses_rev` and `active_rev`
 * so an out-of-order lower-`rev` event can neither overwrite higher-`rev` values nor
 * leak stale lower-`rev` `statuses`/`active` into a higher-`rev` coalesced envelope.
 */
export function coalesceCanvasSyncEvents(
  prev: CanvasSyncEvent,
  ev: CanvasSyncEvent,
): CanvasSyncEvent {
  const prevC = prev.changes;
  const evC = ev.changes;
  const hasChanges = Boolean(prevC || evC);

  const prevRev = typeof prev.rev === "number" && prev.rev > 0 ? prev.rev : 0;
  const evRev = typeof ev.rev === "number" && ev.rev > 0 ? ev.rev : 0;
  const maxPositiveRev = Math.max(prevRev, evRev);
  const evIsStrictlyOlder = prevRev > 0 && evRev > 0 && evRev < prevRev;
  const sameRevOlderTs =
    prevRev === evRev &&
    typeof prev.ts === "number" &&
    typeof ev.ts === "number" &&
    ev.ts < prev.ts;
  const evOlder = evIsStrictlyOlder || sameRevOlderTs;

  const prevStatusesRev =
    prev.statuses !== undefined
      ? (typeof prev.statuses_rev === "number" ? prev.statuses_rev : prevRev)
      : -1;
  const evStatusesRev =
    ev.statuses !== undefined
      ? (typeof ev.statuses_rev === "number" ? ev.statuses_rev : evRev)
      : -1;

  let mergedStatuses: Record<string, string> | undefined;
  let mergedStatusesRev: number | undefined;
  if (prevStatusesRev >= 0 || evStatusesRev >= 0) {
    if (evStatusesRev > prevStatusesRev) {
      mergedStatuses = ev.statuses ? { ...ev.statuses } : undefined;
      mergedStatusesRev = evStatusesRev;
    } else if (prevStatusesRev > evStatusesRev) {
      mergedStatuses = prev.statuses ? { ...prev.statuses } : undefined;
      mergedStatusesRev = prevStatusesRev;
    } else {
      mergedStatuses = sameRevOlderTs
        ? { ...(ev.statuses || {}), ...(prev.statuses || {}) }
        : { ...(prev.statuses || {}), ...(ev.statuses || {}) };
      mergedStatusesRev = prevStatusesRev;
    }
    if (maxPositiveRev > 0 && mergedStatusesRev !== undefined && mergedStatusesRev < maxPositiveRev) {
      mergedStatuses = undefined;
      mergedStatusesRev = undefined;
    }
  }

  const prevActiveRev =
    prev.active !== undefined
      ? (typeof prev.active_rev === "number" ? prev.active_rev : prevRev)
      : -1;
  const evActiveRev =
    ev.active !== undefined
      ? (typeof ev.active_rev === "number" ? ev.active_rev : evRev)
      : -1;

  let mergedActive: boolean | undefined;
  let mergedActiveRev: number | undefined;
  if (ev.source === "turn_done" || (prev.source === "turn_done" && evOlder)) {
    mergedActive = false;
    mergedActiveRev = maxPositiveRev;
  } else if (prevActiveRev >= 0 || evActiveRev >= 0) {
    if (evActiveRev > prevActiveRev) {
      mergedActive = ev.active;
      mergedActiveRev = evActiveRev;
    } else if (prevActiveRev > evActiveRev) {
      mergedActive = prev.active;
      mergedActiveRev = prevActiveRev;
    } else if (sameRevOlderTs) {
      mergedActive = prev.active;
      mergedActiveRev = prevActiveRev;
    } else if (ev.active === false) {
      mergedActive = false;
      mergedActiveRev = evActiveRev;
    } else if (ev.active === true) {
      mergedActive = true;
      mergedActiveRev = evActiveRev;
    } else {
      mergedActive = prev.active;
      mergedActiveRev = prevActiveRev;
    }
    if (maxPositiveRev > 0 && mergedActiveRev !== undefined && mergedActiveRev < maxPositiveRev) {
      mergedActive = undefined;
      mergedActiveRev = undefined;
    }
  }

  const baseMeta = evOlder ? ev : prev;
  const topMeta = evOlder ? prev : ev;
  const preservedOp =
    ev.op === "turn_done" && prev.op && prev.op !== "turn_done"
      ? prev.op
      : topMeta.op;

  return {
    ...baseMeta,
    ...topMeta,
    op: preservedOp,
    rev: Math.max(prev.rev, ev.rev),
    ts: evOlder ? prev.ts : (ev.ts ?? prev.ts),
    idempotency_key: topMeta.idempotency_key ?? baseMeta.idempotency_key,
    fit: ev.fit && ev.fit !== "none" ? ev.fit : prev.fit,
    replayed: Boolean(prev.replayed && ev.replayed),
    active: mergedActive,
    active_rev: mergedActiveRev,
    statuses: mergedStatuses,
    statuses_rev: mergedStatusesRev,
    focus_node_ids: Array.from(
      new Set([
        ...asNonEmptyStringArray(prev.focus_node_ids),
        ...asNonEmptyStringArray(ev.focus_node_ids),
      ]),
    ),
    changes: hasChanges
      ? {
          added_nodes: Array.from(
            new Set([
              ...asNonEmptyStringArray(prevC?.added_nodes),
              ...asNonEmptyStringArray(evC?.added_nodes),
            ]),
          ),
          updated_nodes: Array.from(
            new Set([
              ...asNonEmptyStringArray(prevC?.updated_nodes),
              ...asNonEmptyStringArray(evC?.updated_nodes),
            ]),
          ),
          removed_nodes: Array.from(
            new Set([
              ...asNonEmptyStringArray(prevC?.removed_nodes),
              ...asNonEmptyStringArray(evC?.removed_nodes),
            ]),
          ),
          added_edges: Array.from(
            new Set([
              ...asNonEmptyStringArray(prevC?.added_edges),
              ...asNonEmptyStringArray(evC?.added_edges),
            ]),
          ),
          removed_edges: Array.from(
            new Set([
              ...asNonEmptyStringArray(prevC?.removed_edges),
              ...asNonEmptyStringArray(evC?.removed_edges),
            ]),
          ),
          layout_only: Boolean(prevC?.layout_only && evC?.layout_only),
        }
      : undefined,
    source: ev.source === "turn_done" || prev.source === "turn_done" ? "turn_done" : topMeta.source,
  };
}

export interface ScopedFieldDiff<T = unknown> {
  before: T;
  after: T;
}

export interface ScopedNodeDiff {
  kind: "added" | "removed" | "updated";
  afterNode?: StoredCanvasNode;
  beforeNode?: StoredCanvasNode;
  data?: Record<string, ScopedFieldDiff<unknown>>;
  type?: ScopedFieldDiff<CanvasNodeType>;
  parentId?: ScopedFieldDiff<string | null>;
  extent?: ScopedFieldDiff<"parent" | null>;
  position?: ScopedFieldDiff<{ x: number; y: number }>;
  style?: ScopedFieldDiff<{ width?: number; height?: number } | null | undefined>;
}

export interface ScopedAgentUndoStep {
  before: CanvasGraphSnapshot;
  after: CanvasGraphSnapshot;
  touchedNodeIds: Set<string>;
  touchedEdgeIds: Set<string>;
  nodeDiffs?: Record<string, ScopedNodeDiff>;
}

export interface ScopedUndoBuildOpts {
  layoutOnly?: boolean;
}

function computeScopedNodeDiff(
  bn: StoredCanvasNode | undefined,
  an: StoredCanvasNode | undefined,
  opts?: ScopedUndoBuildOpts,
): ScopedNodeDiff | null {
  if (!bn && !an) return null;
  if (!bn && an) {
    if (opts?.layoutOnly) return null;
    return { kind: "added", afterNode: cloneJsonValue(an) };
  }
  if (bn && !an) {
    if (opts?.layoutOnly) return null;
    return { kind: "removed", beforeNode: cloneJsonValue(bn) };
  }

  const diff: ScopedNodeDiff = { kind: "updated" };
  let hasAny = false;

  const bType = normalizeNodeType(bn!.type);
  const aType = normalizeNodeType(an!.type);
  const bPid = bType !== "section" ? (bn!.parentId ?? null) : null;
  const aPid = aType !== "section" ? (an!.parentId ?? null) : null;
  const bExt: "parent" | null = bPid && bn!.extent === "parent" ? "parent" : null;
  const aExt: "parent" | null = aPid && an!.extent === "parent" ? "parent" : null;

  if (!opts?.layoutOnly) {
    if (bType !== aType) {
      diff.type = { before: bType, after: aType };
      hasAny = true;
    }
    if (bPid !== aPid) {
      diff.parentId = { before: bPid, after: aPid };
      hasAny = true;
    }
    if (bExt !== aExt) {
      diff.extent = { before: bExt, after: aExt };
      hasAny = true;
    }
  }

  const bPos = roundPos(bn!.position);
  const aPos = roundPos(an!.position);
  if (posSig(bPos) !== posSig(aPos) || (!opts?.layoutOnly && bPid !== aPid)) {
    diff.position = { before: bPos, after: aPos };
    hasAny = true;
  }

  if (valSig(bn!.style ?? null) !== valSig(an!.style ?? null)) {
    diff.style = {
      before: bn!.style ? { ...bn!.style } : undefined,
      after: an!.style ? { ...an!.style } : undefined,
    };
    hasAny = true;
  }

  const bData = (bn!.data || {}) as Record<string, unknown>;
  const aData = (an!.data || {}) as Record<string, unknown>;
  const allKeys = new Set<string>([...Object.keys(bData), ...Object.keys(aData)]);
  const dataDiffs: Record<string, ScopedFieldDiff<unknown>> = {};
  for (const k of allKeys) {
    if (SERVER_KEY_SET.has(k)) continue;
    if (opts?.layoutOnly && !LAYOUT_DATA_KEYS.has(k)) continue;
    if (valSig(bData[k]) !== valSig(aData[k])) {
      dataDiffs[k] = {
        before: cloneJsonValue(bData[k]),
        after: cloneJsonValue(aData[k]),
      };
      hasAny = true;
    }
  }
  if (Object.keys(dataDiffs).length > 0) {
    diff.data = dataDiffs;
  }

  return hasAny ? diff : null;
}

function applyScopedNodeDiffSide(
  anchor: StoredCanvasNode,
  diff: ScopedNodeDiff,
  side: "before" | "after",
): StoredCanvasNode {
  const nextData: Record<string, unknown> = cloneJsonValue(
    (anchor.data || {}) as Record<string, unknown>,
  );
  if (diff.data) {
    for (const [k, fd] of Object.entries(diff.data)) {
      const val = side === "before" ? fd.before : fd.after;
      if (val === undefined) {
        delete nextData[k];
      } else {
        nextData[k] = cloneJsonValue(val);
      }
    }
  }

  const nextType = diff.type
    ? (side === "before" ? diff.type.before : diff.type.after)
    : anchor.type;
  const nextPos = diff.position
    ? { ...(side === "before" ? diff.position.before : diff.position.after) }
    : roundPos(anchor.position);

  const out: StoredCanvasNode = {
    id: anchor.id,
    type: nextType,
    position: nextPos,
    data: nextData as StoredCanvasNode["data"],
  };

  const rawPid = diff.parentId
    ? (side === "before" ? diff.parentId.before : diff.parentId.after)
    : (anchor.parentId ?? null);
  const rawExt = diff.extent
    ? (side === "before" ? diff.extent.before : diff.extent.after)
    : (anchor.extent ?? null);
  if (normalizeNodeType(nextType) !== "section" && rawPid) {
    out.parentId = rawPid;
    if (rawExt === "parent") {
      out.extent = "parent";
    }
  }

  const rawStyle = diff.style
    ? (side === "before" ? diff.style.before : diff.style.after)
    : anchor.style;
  if (rawStyle != null) {
    out.style = { ...rawStyle };
  }

  return out;
}

function mergeFieldDiff<T>(
  prev: ScopedFieldDiff<T> | undefined,
  next: ScopedFieldDiff<T> | undefined,
): ScopedFieldDiff<T> | undefined {
  if (!prev) return next;
  if (!next) return prev;
  if (valSig(prev.before) === valSig(next.after)) return undefined;
  return { before: prev.before, after: next.after };
}

function mergeTwoScopedNodeDiffs(
  prev: ScopedNodeDiff,
  next: ScopedNodeDiff,
  curBefore: StoredCanvasNode | undefined,
  curAfter: StoredCanvasNode | undefined,
): ScopedNodeDiff | null {
  if (prev.kind === "added") {
    if (next.kind === "removed") return null;
    if (next.kind === "updated") {
      const base = prev.afterNode ?? curAfter;
      return base
        ? { kind: "added", afterNode: applyScopedNodeDiffSide(base, next, "after") }
        : prev;
    }
    return { kind: "added", afterNode: next.afterNode ? cloneJsonValue(next.afterNode) : prev.afterNode };
  }

  if (prev.kind === "removed") {
    if (next.kind === "added") {
      return computeScopedNodeDiff(prev.beforeNode, next.afterNode ?? curAfter);
    }
    return prev;
  }

  // prev.kind === "updated"
  if (next.kind === "removed") {
    const anchor = curBefore ?? next.beforeNode;
    return {
      kind: "removed",
      beforeNode: anchor ? applyScopedNodeDiffSide(anchor, prev, "before") : next.beforeNode,
    };
  }
  if (next.kind === "added") {
    return computeScopedNodeDiff(curBefore, next.afterNode ?? curAfter) ?? next;
  }

  const merged: ScopedNodeDiff = { kind: "updated" };
  let hasAny = false;

  const t = mergeFieldDiff(prev.type, next.type);
  if (t) { merged.type = t; hasAny = true; }
  const p = mergeFieldDiff(prev.parentId, next.parentId);
  if (p) { merged.parentId = p; hasAny = true; }
  const ext = mergeFieldDiff(prev.extent, next.extent);
  if (ext) { merged.extent = ext; hasAny = true; }
  const pos = mergeFieldDiff(prev.position, next.position);
  if (pos) { merged.position = pos; hasAny = true; }
  const st = mergeFieldDiff(prev.style, next.style);
  if (st) { merged.style = st; hasAny = true; }

  const prevData = prev.data || {};
  const nextData = next.data || {};
  const allDataKeys = new Set<string>([...Object.keys(prevData), ...Object.keys(nextData)]);
  const mergedData: Record<string, ScopedFieldDiff<unknown>> = {};
  for (const k of allDataKeys) {
    const fd = mergeFieldDiff(prevData[k], nextData[k]);
    if (fd) {
      mergedData[k] = fd;
      hasAny = true;
    }
  }
  if (Object.keys(mergedData).length > 0) {
    merged.data = mergedData;
  }

  return hasAny ? merged : null;
}

/**
 * Extract strictly Agent-touched node/edge IDs from a `canvas_sync` event.
 * Never infers edge ownership from focused nodes when explicit `added_edges`/`removed_edges`
 * are absent, so unrelated collaborator edges are never attributed to an Agent undo step.
 */
export function extractAgentTouchedIds(
  ev: CanvasSyncEvent,
  _beforeSnap?: CanvasGraphSnapshot,
  _afterSnap?: CanvasGraphSnapshot,
): { nodeIds: Set<string>; edgeIds: Set<string> } {
  const nodeIds = new Set<string>();
  const edgeIds = new Set<string>();

  if (ev.changes) {
    for (const id of asNonEmptyStringArray(ev.changes.added_nodes)) nodeIds.add(id);
    for (const id of asNonEmptyStringArray(ev.changes.updated_nodes)) nodeIds.add(id);
    for (const id of asNonEmptyStringArray(ev.changes.removed_nodes)) nodeIds.add(id);
    for (const id of asNonEmptyStringArray(ev.changes.added_edges)) edgeIds.add(id);
    for (const id of asNonEmptyStringArray(ev.changes.removed_edges)) edgeIds.add(id);
    return { nodeIds, edgeIds };
  }

  // Fallback only when live canvas_sync was missed and tool_done fired for mutate/layout:
  // only attribute explicit focus_node_ids; never guess edge ownership.
  if ((ev.op === "mutate" || ev.op === "layout") && ev.source === "tool_done") {
    for (const id of asNonEmptyStringArray(ev.focus_node_ids)) nodeIds.add(id);
  }

  return { nodeIds, edgeIds };
}

/**
 * Build a scoped Agent-turn undo step `{ before, after, nodeDiffs }` where ONLY
 * Agent-touched keys/fields and edges differ between `before` and `after`.
 * Any untouched collaborator edits are placed identically in both `before` and `after`,
 * so Undo leaves collaborator edits (including other fields on the same node) intact.
 */
export function buildScopedAgentUndoStep(
  beforeSnap: CanvasGraphSnapshot,
  afterSnap: CanvasGraphSnapshot,
  touchedNodeIds: Set<string>,
  touchedEdgeIds: Set<string>,
  opts?: ScopedUndoBuildOpts,
): ScopedAgentUndoStep | null {
  if (touchedNodeIds.size === 0 && touchedEdgeIds.size === 0) return null;

  const beforeNodesMap = new Map((beforeSnap.nodes || []).map((n) => [n.id, n]));
  const afterNodesMap = new Map((afterSnap.nodes || []).map((n) => [n.id, n]));
  const orderedNodeIds: string[] = [];
  const seenNodes = new Set<string>();
  for (const n of afterSnap.nodes || []) {
    if (!seenNodes.has(n.id)) {
      seenNodes.add(n.id);
      orderedNodeIds.push(n.id);
    }
  }
  for (const n of beforeSnap.nodes || []) {
    if (!seenNodes.has(n.id)) {
      seenNodes.add(n.id);
      orderedNodeIds.push(n.id);
    }
  }

  const scopedBeforeNodes: StoredCanvasNode[] = [];
  const scopedAfterNodes: StoredCanvasNode[] = [];
  const nodeDiffs: Record<string, ScopedNodeDiff> = {};

  for (const id of orderedNodeIds) {
    const bn = beforeNodesMap.get(id);
    const an = afterNodesMap.get(id);
    if (touchedNodeIds.has(id)) {
      const diff = computeScopedNodeDiff(bn, an, opts);
      if (diff) {
        nodeDiffs[id] = diff;
        if (diff.kind === "added") {
          if (diff.afterNode) scopedAfterNodes.push(diff.afterNode);
        } else if (diff.kind === "removed") {
          if (diff.beforeNode) scopedBeforeNodes.push(diff.beforeNode);
        } else if (an) {
          scopedBeforeNodes.push(applyScopedNodeDiffSide(an, diff, "before"));
          scopedAfterNodes.push(applyScopedNodeDiffSide(an, diff, "after"));
        }
      } else if (an) {
        scopedBeforeNodes.push(an);
        scopedAfterNodes.push(an);
      }
    } else if (an) {
      scopedBeforeNodes.push(an);
      scopedAfterNodes.push(an);
    }
  }

  const beforeEdgesMap = new Map((beforeSnap.edges || []).map((e) => [e.id, e]));
  const afterEdgesMap = new Map((afterSnap.edges || []).map((e) => [e.id, e]));
  const orderedEdgeIds: string[] = [];
  const seenEdges = new Set<string>();
  for (const e of afterSnap.edges || []) {
    if (!seenEdges.has(e.id)) {
      seenEdges.add(e.id);
      orderedEdgeIds.push(e.id);
    }
  }
  for (const e of beforeSnap.edges || []) {
    if (!seenEdges.has(e.id)) {
      seenEdges.add(e.id);
      orderedEdgeIds.push(e.id);
    }
  }

  const scopedBeforeEdges: StoredCanvasEdge[] = [];
  const scopedAfterEdges: StoredCanvasEdge[] = [];
  for (const id of orderedEdgeIds) {
    const be = beforeEdgesMap.get(id);
    const ae = afterEdgesMap.get(id);
    if (touchedEdgeIds.has(id)) {
      if (be) scopedBeforeEdges.push(be);
      if (ae) scopedAfterEdges.push(ae);
    } else if (ae) {
      scopedBeforeEdges.push(ae);
      scopedAfterEdges.push(ae);
    }
  }

  const scopedBefore: CanvasGraphSnapshot = {
    name: afterSnap.name,
    nodes: scopedBeforeNodes,
    edges: scopedBeforeEdges,
  };
  const scopedAfter: CanvasGraphSnapshot = {
    name: afterSnap.name,
    nodes: scopedAfterNodes,
    edges: scopedAfterEdges,
  };
  if (
    JSON.stringify(scopedBefore.nodes) === JSON.stringify(scopedAfter.nodes) &&
    JSON.stringify(scopedBefore.edges) === JSON.stringify(scopedAfter.edges)
  ) {
    return null;
  }

  return {
    before: scopedBefore,
    after: scopedAfter,
    touchedNodeIds: new Set(touchedNodeIds),
    touchedEdgeIds: new Set(touchedEdgeIds),
    nodeDiffs,
  };
}

/**
 * Extend an in-progress Agent-turn undo entry with another Agent pull in the same turn,
 * merging per-key node diffs so collaborator edits to untouched fields on the same node
 * (e.g. `title` while Agent edited `draft_prompt`) are absorbed into BOTH `before` and `after`.
 */
export function mergeScopedAgentUndoStep(
  existing: ScopedAgentUndoStep,
  beforeSnap: CanvasGraphSnapshot,
  afterSnap: CanvasGraphSnapshot,
  newTouchedNodeIds: Set<string>,
  newTouchedEdgeIds: Set<string>,
  opts?: ScopedUndoBuildOpts,
): ScopedAgentUndoStep {
  const accNodeIds = new Set<string>([...existing.touchedNodeIds, ...newTouchedNodeIds]);
  const accEdgeIds = new Set<string>([...existing.touchedEdgeIds, ...newTouchedEdgeIds]);

  const existBeforeN = new Map((existing.before.nodes || []).map((n) => [n.id, n]));
  const existAfterN = new Map((existing.after.nodes || []).map((n) => [n.id, n]));
  const curBeforeN = new Map((beforeSnap.nodes || []).map((n) => [n.id, n]));
  const curAfterN = new Map((afterSnap.nodes || []).map((n) => [n.id, n]));

  const existingDiffs: Record<string, ScopedNodeDiff> = {};
  if (existing.nodeDiffs) {
    for (const [id, d] of Object.entries(existing.nodeDiffs)) {
      existingDiffs[id] = cloneJsonValue(d);
    }
  } else {
    for (const id of existing.touchedNodeIds) {
      const derived = computeScopedNodeDiff(existBeforeN.get(id), existAfterN.get(id));
      if (derived) existingDiffs[id] = derived;
    }
  }

  const orderedNodeIds: string[] = [];
  const seenNodes = new Set<string>();
  for (const list of [
    afterSnap.nodes || [],
    beforeSnap.nodes || [],
    existing.after.nodes || [],
    existing.before.nodes || [],
  ]) {
    for (const n of list) {
      if (!seenNodes.has(n.id)) {
        seenNodes.add(n.id);
        orderedNodeIds.push(n.id);
      }
    }
  }

  const nextBeforeNodes: StoredCanvasNode[] = [];
  const nextAfterNodes: StoredCanvasNode[] = [];
  const nextNodeDiffs: Record<string, ScopedNodeDiff> = {};

  for (const id of orderedNodeIds) {
    const prevDiff = existingDiffs[id];
    const nextDiff = newTouchedNodeIds.has(id)
      ? computeScopedNodeDiff(curBeforeN.get(id), curAfterN.get(id), opts)
      : null;

    let mergedDiff: ScopedNodeDiff | null = null;
    if (prevDiff && nextDiff) {
      mergedDiff = mergeTwoScopedNodeDiffs(prevDiff, nextDiff, curBeforeN.get(id), curAfterN.get(id));
    } else if (prevDiff) {
      mergedDiff = prevDiff;
    } else if (nextDiff) {
      mergedDiff = nextDiff;
    }

    if (mergedDiff) {
      nextNodeDiffs[id] = mergedDiff;
      if (mergedDiff.kind === "added") {
        if (mergedDiff.afterNode) nextAfterNodes.push(mergedDiff.afterNode);
      } else if (mergedDiff.kind === "removed") {
        if (mergedDiff.beforeNode) nextBeforeNodes.push(mergedDiff.beforeNode);
      } else {
        const anchor =
          curAfterN.get(id) ?? existAfterN.get(id) ?? curBeforeN.get(id) ?? existBeforeN.get(id);
        if (anchor) {
          nextBeforeNodes.push(applyScopedNodeDiffSide(anchor, mergedDiff, "before"));
          nextAfterNodes.push(applyScopedNodeDiffSide(anchor, mergedDiff, "after"));
        }
      }
    } else {
      const an = curAfterN.get(id);
      if (an) {
        nextBeforeNodes.push(an);
        nextAfterNodes.push(an);
      }
    }
  }

  const existBeforeE = new Map((existing.before.edges || []).map((e) => [e.id, e]));
  const existAfterE = new Map((existing.after.edges || []).map((e) => [e.id, e]));
  const curBeforeE = new Map((beforeSnap.edges || []).map((e) => [e.id, e]));
  const curAfterE = new Map((afterSnap.edges || []).map((e) => [e.id, e]));

  const orderedEdgeIds: string[] = [];
  const seenEdges = new Set<string>();
  for (const list of [
    afterSnap.edges || [],
    beforeSnap.edges || [],
    existing.after.edges || [],
    existing.before.edges || [],
  ]) {
    for (const e of list) {
      if (!seenEdges.has(e.id)) {
        seenEdges.add(e.id);
        orderedEdgeIds.push(e.id);
      }
    }
  }

  const nextBeforeEdges: StoredCanvasEdge[] = [];
  const nextAfterEdges: StoredCanvasEdge[] = [];
  for (const id of orderedEdgeIds) {
    if (existing.touchedEdgeIds.has(id)) {
      const be = existBeforeE.get(id);
      const ae = newTouchedEdgeIds.has(id) ? curAfterE.get(id) : existAfterE.get(id);
      if (be) nextBeforeEdges.push(be);
      if (ae) nextAfterEdges.push(ae);
    } else if (newTouchedEdgeIds.has(id)) {
      const be = curBeforeE.get(id);
      const ae = curAfterE.get(id);
      if (be) nextBeforeEdges.push(be);
      if (ae) nextAfterEdges.push(ae);
    } else {
      const ae = curAfterE.get(id);
      if (ae) {
        nextBeforeEdges.push(ae);
        nextAfterEdges.push(ae);
      }
    }
  }

  return {
    before: { name: afterSnap.name, nodes: nextBeforeNodes, edges: nextBeforeEdges },
    after: { name: afterSnap.name, nodes: nextAfterNodes, edges: nextAfterEdges },
    touchedNodeIds: accNodeIds,
    touchedEdgeIds: accEdgeIds,
    nodeDiffs: nextNodeDiffs,
  };
}

/**
 * Apply an Agent-scoped undo step against the live graph snapshot using per-key 3-way merge,
 * preserving collaborator edits on untouched nodes, edges, and untouched keys of the same node.
 */
export function applyScopedAgentUndo(
  step: ScopedAgentUndoStep,
  currentSnap: CanvasGraphSnapshot,
): ThreeWayMergeResult {
  if (!step.nodeDiffs || Object.keys(step.nodeDiffs).length === 0) {
    return threeWayMerge(step.after, currentSnap, step.before);
  }
  const curNodesMap = new Map((currentSnap.nodes || []).map((n) => [n.id, n]));
  const rebasedBeforeNodes = (step.before.nodes || []).map((n) => {
    const diff = step.nodeDiffs?.[n.id];
    const cur = curNodesMap.get(n.id);
    if (diff?.kind === "updated" && cur) {
      return applyScopedNodeDiffSide(cur, diff, "before");
    }
    return n;
  });
  const rebasedAfterNodes = (step.after.nodes || []).map((n) => {
    const diff = step.nodeDiffs?.[n.id];
    const cur = curNodesMap.get(n.id);
    if (diff?.kind === "updated" && cur) {
      return applyScopedNodeDiffSide(cur, diff, "after");
    }
    return n;
  });
  return threeWayMerge(
    { ...step.after, nodes: rebasedAfterNodes },
    currentSnap,
    { ...step.before, nodes: rebasedBeforeNodes },
  );
}
