import { createContext, useContext, useSyncExternalStore } from "react";
import type {
  AspectRatio,
  AudioNodeMode,
  CanvasFlowEdge,
  CanvasFlowNode,
  CanvasLibraryKind,
  CanvasNodeData,
  HydratedNodeState,
  NodeConflictState,
  ZoomLod,
} from "./types";
import {
  computeNodeDirty,
  getIncomingInfo,
  getNodeAudioSrc,
  getNodeImageFile,
  getNodeVideoFile,
  type RefThumbChip,
} from "./utils";

export interface IncomingConnectionInfo {
  firstFrameEdge: CanvasFlowEdge | null;
  refEdges: CanvasFlowEdge[];
  audioRefEdge: CanvasFlowEdge | null;
  shotEdges: CanvasFlowEdge[];
  bgmEdges: CanvasFlowEdge[];
  voEdges: CanvasFlowEdge[];
  lockedAspect: AspectRatio | null;
  lockedSourceTitle: string | null;
  refChips: RefThumbChip[];
}

export interface ExtractFrameRequest {
  timestamp_s: number;
  fps?: number;
  version_key?: string;
  slot?: string;
  tid?: string;
  file?: string;
  prefer_clean?: boolean;
  sourceLabel?: string;
  videoEl?: HTMLVideoElement | null;
}

export type AlignKind =
  | "left"
  | "center_x"
  | "top"
  | "distribute_h"
  | "distribute_v"
  | "grid_4";

export type EdgeHighlightMode = "rest" | "focus" | "dim";

type Listener = () => void;

const MAX_MOUNTED_VIDEOS = 2;

function quantizeZoomLod(zoom: number): ZoomLod {
  if (zoom >= 0.65) return "detail";
  if (zoom >= 0.35) return "compact";
  return "overview";
}

/**
 * 节点外部状态细粒度仓库（60fps 高密度分镜架构核心）：
 * 1. 按节点订阅 hydrated / conflict / busy / pin 状态，2.5s 轮询零全图重渲；
 * 2. 全局 LRU <video> 解码器池（max 2 挂载，max 1 播放，zoom < 0.45 或离开视口自动卸载回 poster，记住 currentTime）；
 * 3. 三档量化 Zoom LOD（detail / compact / overview），连续捏合缩放 0 React 重渲，仅跨阈值时更新；
 * 4. 焦点链路（hover / selected）边高亮订阅，零节点重渲。
 */
export class CanvasLiveStore {
  private hydrated: Record<string, HydratedNodeState> = {};
  private hydratedSig: Record<string, string> = {};
  private conflicts: Record<string, NodeConflictState> = {};
  private busy: Record<string, string> = {};
  private highlightedNodeId: string | null = null;
  private pinnedNodeIds = new Set<string>();
  private agentActiveIds = new Set<string>();
  private agentEnterIds = new Set<string>();
  private agentEnterTimers = new Map<string, ReturnType<typeof setTimeout>>();

  private nodes: CanvasFlowNode[] = [];
  private edges: CanvasFlowEdge[] = [];
  private nodesById = new Map<string, CanvasFlowNode>();

  /* 3-Tier 量化缩放 LOD */
  private zoomLod: ZoomLod = "detail";
  private zoomAllowsVideo = true;
  private zoomListeners = new Set<Listener>();

  /* 全局 LRU <video> 解码池（上限 2 挂载 / 1 播放） */
  private activeVideoIds: string[] = [];
  private playingVideoId: string | null = null;
  private autoPlayNextId: string | null = null;
  private savedVideoTimes = new Map<string, number>();
  private videoEls = new Map<string, { el: HTMLVideoElement; fps: number }>();
  private videoPoolListeners = new Map<string, Set<Listener>>();

  /* Focus-Lineage 悬停/选中高亮（驱动 SemanticEdge 零全图重渲） */
  private hoveredNodeId: string | null = null;
  private selectedNodeIds = new Set<string>();
  private focusActive = false;
  private focusedEdgeIds = new Set<string>();
  private edgeListeners = new Set<Listener>();

  private nodeListeners = new Map<string, Set<Listener>>();
  private globalListeners = new Set<Listener>();

  subscribeNode(nodeId: string, fn: Listener): () => void {
    let set = this.nodeListeners.get(nodeId);
    if (!set) {
      set = new Set();
      this.nodeListeners.set(nodeId, set);
    }
    set.add(fn);
    return () => {
      set!.delete(fn);
      if (set!.size === 0) this.nodeListeners.delete(nodeId);
    };
  }

  subscribeAll(fn: Listener): () => void {
    this.globalListeners.add(fn);
    return () => {
      this.globalListeners.delete(fn);
    };
  }

  subscribeZoom(fn: Listener): () => void {
    this.zoomListeners.add(fn);
    return () => {
      this.zoomListeners.delete(fn);
    };
  }

  subscribeVideoPool(nodeId: string, fn: Listener): () => void {
    let set = this.videoPoolListeners.get(nodeId);
    if (!set) {
      set = new Set();
      this.videoPoolListeners.set(nodeId, set);
    }
    set.add(fn);
    return () => {
      set!.delete(fn);
      if (set!.size === 0) this.videoPoolListeners.delete(nodeId);
    };
  }

  subscribeEdges(fn: Listener): () => void {
    this.edgeListeners.add(fn);
    return () => {
      this.edgeListeners.delete(fn);
    };
  }

  private emitNode(nodeId: string) {
    this.nodeListeners.get(nodeId)?.forEach((fn) => fn());
  }

  private emitVideoNode(nodeId: string) {
    this.videoPoolListeners.get(nodeId)?.forEach((fn) => fn());
  }

  private emitEdges() {
    this.edgeListeners.forEach((fn) => fn());
  }

  private emitAll() {
    this.globalListeners.forEach((fn) => fn());
    this.nodeListeners.forEach((set) => set.forEach((fn) => fn()));
  }

  /* ── 量化 Zoom LOD 与低缩放自动退化视频解码器 ────────────────────────── */
  getZoomLod(): ZoomLod {
    return this.zoomLod;
  }

  getZoomAllowsVideo(): boolean {
    return this.zoomAllowsVideo;
  }

  setZoom(zoom: number) {
    const nextLod = quantizeZoomLod(zoom);
    const nextAllows = zoom >= 0.45;
    const lodChanged = nextLod !== this.zoomLod;
    const videoAllowedChanged = nextAllows !== this.zoomAllowsVideo;
    if (!lodChanged && !videoAllowedChanged) return;
    this.zoomLod = nextLod;
    this.zoomAllowsVideo = nextAllows;
    if (videoAllowedChanged && !nextAllows && this.activeVideoIds.length > 0) {
      const evicted = [...this.activeVideoIds];
      this.activeVideoIds = [];
      this.playingVideoId = null;
      this.autoPlayNextId = null;
      for (const id of evicted) {
        const reg = this.videoEls.get(id);
        if (reg) {
          if (Number.isFinite(reg.el.currentTime)) {
            this.savedVideoTimes.set(id, reg.el.currentTime);
          }
          try {
            reg.el.pause();
            reg.el.removeAttribute("src");
            reg.el.load();
          } catch {
            /* ignore */
          }
        }
        this.emitVideoNode(id);
      }
    }
    if (lodChanged) {
      this.zoomListeners.forEach((fn) => fn());
      this.emitEdges();
    } else if (videoAllowedChanged) {
      this.zoomListeners.forEach((fn) => fn());
    }
  }

  /* ── 全局 LRU <video> 解码池（Cap 2 挂载，Cap 1 播放） ────────────────── */
  isVideoMounted(nodeId: string): boolean {
    if (!this.zoomAllowsVideo) return false;
    return this.activeVideoIds.includes(nodeId);
  }

  consumeAutoPlay(nodeId: string): boolean {
    if (this.autoPlayNextId === nodeId) {
      this.autoPlayNextId = null;
      return true;
    }
    return false;
  }

  requestVideoMount(nodeId: string, autoPlay = false) {
    if (!this.zoomAllowsVideo) return;
    if (autoPlay) this.autoPlayNextId = nodeId;
    const existingIdx = this.activeVideoIds.indexOf(nodeId);
    if (existingIdx !== -1) {
      // 刷新至 MRU 队尾
      this.activeVideoIds.splice(existingIdx, 1);
      this.activeVideoIds.push(nodeId);
      if (autoPlay) {
        const reg = this.videoEls.get(nodeId);
        if (reg) void reg.el.play().catch(() => {});
      }
      return;
    }

    const evicted: string[] = [];
    while (this.activeVideoIds.length >= MAX_MOUNTED_VIDEOS) {
      // 优先淘汰非播放中的最旧槽位
      const victimIdx = this.activeVideoIds.findIndex((id) => id !== this.playingVideoId);
      const idx = victimIdx === -1 ? 0 : victimIdx;
      const [removed] = this.activeVideoIds.splice(idx, 1);
      if (removed) evicted.push(removed);
    }

    this.activeVideoIds.push(nodeId);
    for (const id of evicted) {
      if (this.playingVideoId === id) this.playingVideoId = null;
      const reg = this.videoEls.get(id);
      if (reg) {
        if (Number.isFinite(reg.el.currentTime)) {
          this.savedVideoTimes.set(id, reg.el.currentTime);
        }
        try {
          reg.el.pause();
          reg.el.removeAttribute("src");
          reg.el.load();
        } catch {
          /* ignore */
        }
      }
      this.emitVideoNode(id);
    }
    this.emitVideoNode(nodeId);
  }

  releaseVideoMount(nodeId: string) {
    const idx = this.activeVideoIds.indexOf(nodeId);
    if (idx === -1) return;
    const reg = this.videoEls.get(nodeId);
    if (reg) {
      if (Number.isFinite(reg.el.currentTime)) {
        this.savedVideoTimes.set(nodeId, reg.el.currentTime);
      }
      try {
        reg.el.pause();
        reg.el.removeAttribute("src");
        reg.el.load();
      } catch {
        /* ignore */
      }
    }
    this.activeVideoIds.splice(idx, 1);
    if (this.playingVideoId === nodeId) this.playingVideoId = null;
    if (this.autoPlayNextId === nodeId) this.autoPlayNextId = null;
    this.emitVideoNode(nodeId);
  }

  notifyVideoPlay(nodeId: string) {
    if (this.playingVideoId && this.playingVideoId !== nodeId) {
      const other = this.videoEls.get(this.playingVideoId);
      if (other && !other.el.paused) {
        try {
          other.el.pause();
        } catch {
          /* ignore */
        }
      }
    }
    this.playingVideoId = nodeId;
  }

  notifyVideoPause(nodeId: string, selected: boolean) {
    if (this.playingVideoId === nodeId) this.playingVideoId = null;
    if (!selected) {
      this.releaseVideoMount(nodeId);
    }
  }

  saveVideoTime(nodeId: string, time: number) {
    if (Number.isFinite(time) && time >= 0) {
      this.savedVideoTimes.set(nodeId, time);
    }
  }

  getSavedVideoTime(nodeId: string): number {
    return this.savedVideoTimes.get(nodeId) ?? 0;
  }

  registerVideoEl(nodeId: string, el: HTMLVideoElement | null, fps = 24) {
    if (el) this.videoEls.set(nodeId, { el, fps });
    else this.videoEls.delete(nodeId);
  }

  getVideoEl(nodeId: string) {
    return this.videoEls.get(nodeId);
  }

  /* ── Focus-Lineage 悬停与选中边高亮 ────────────────────────────────────── */
  private recomputeFocusLineage() {
    const roots = new Set<string>(this.selectedNodeIds);
    if (this.hoveredNodeId) roots.add(this.hoveredNodeId);
    const nextActive = roots.size > 0;
    const nextEdges = new Set<string>();
    if (nextActive) {
      for (const e of this.edges) {
        if (roots.has(e.source) || roots.has(e.target)) {
          nextEdges.add(e.id);
        }
      }
    }
    const prevActive = this.focusActive;
    const sameSize = nextEdges.size === this.focusedEdgeIds.size;
    let same = prevActive === nextActive && sameSize;
    if (same) {
      for (const id of nextEdges) {
        if (!this.focusedEdgeIds.has(id)) {
          same = false;
          break;
        }
      }
    }
    if (!same) {
      this.focusActive = nextActive;
      this.focusedEdgeIds = nextEdges;
      this.emitEdges();
    }
  }

  setHoveredNodeId(nodeId: string | null) {
    if (this.hoveredNodeId === nodeId) return;
    this.hoveredNodeId = nodeId;
    this.recomputeFocusLineage();
  }

  setSelectedNodeIds(ids: string[]) {
    const next = new Set(ids);
    let changed = next.size !== this.selectedNodeIds.size;
    if (!changed) {
      for (const id of next) {
        if (!this.selectedNodeIds.has(id)) {
          changed = true;
          break;
        }
      }
    }
    if (!changed) return;
    const prev = this.selectedNodeIds;
    this.selectedNodeIds = next;
    // 取消选中且未在播放的节点立即释放 <video> 解码器槽位
    for (const oldId of prev) {
      if (!next.has(oldId) && this.playingVideoId !== oldId) {
        this.releaseVideoMount(oldId);
      }
    }
    this.recomputeFocusLineage();
  }

  getEdgeHighlightMode(edgeId: string): EdgeHighlightMode {
    if (!this.focusActive) return "rest";
    return this.focusedEdgeIds.has(edgeId) ? "focus" : "dim";
  }

  /* ── 卡片展开钉住态（Progressive Disclosure） ──────────────────────────── */
  isPinned(nodeId: string): boolean {
    return this.pinnedNodeIds.has(nodeId);
  }

  togglePinned(nodeId: string) {
    if (this.pinnedNodeIds.has(nodeId)) this.pinnedNodeIds.delete(nodeId);
    else this.pinnedNodeIds.add(nodeId);
    this.emitNode(nodeId);
  }

  /* ── 图拓扑与服务端状态同步 ────────────────────────────────────────────── */
  setGraphSnapshot(nodes: CanvasFlowNode[], edges: CanvasFlowEdge[]) {
    this.nodes = nodes;
    this.edges = edges;
    this.nodesById = new Map(nodes.map((n) => [n.id, n]));
    this.recomputeFocusLineage();
    this.emitAll();
  }

  getNodes(): CanvasFlowNode[] {
    return this.nodes;
  }

  getNode(nodeId: string): CanvasFlowNode | undefined {
    return this.nodesById.get(nodeId);
  }

  getEdges(): CanvasFlowEdge[] {
    return this.edges;
  }

  getHydratedAll(): Record<string, HydratedNodeState> {
    return this.hydrated;
  }

  getHydrated(nodeId: string): HydratedNodeState | undefined {
    return this.hydrated[nodeId];
  }

  replaceHydrated(next: Record<string, HydratedNodeState>) {
    const changed = new Set<string>();
    const keys = new Set([...Object.keys(this.hydrated), ...Object.keys(next || {})]);
    const nextMap: Record<string, HydratedNodeState> = {};
    const nextSig: Record<string, string> = {};
    for (const k of keys) {
      const val = next?.[k];
      if (!val) {
        if (this.hydrated[k]) changed.add(k);
        continue;
      }
      const sig = JSON.stringify(val);
      if (sig === this.hydratedSig[k]) {
        nextMap[k] = this.hydrated[k];
        nextSig[k] = sig;
      } else {
        nextMap[k] = val;
        nextSig[k] = sig;
        changed.add(k);
      }
    }
    if (changed.size === 0) return;
    this.hydrated = nextMap;
    this.hydratedSig = nextSig;
    this.globalListeners.forEach((fn) => fn());
    // 下游依赖上游状态变化（参考图画幅、SmartFilm 就绪度、分区就绪数）同步通知
    const notify = new Set<string>(changed);
    for (const e of this.edges) {
      if (changed.has(e.source)) notify.add(e.target);
    }
    for (const id of changed) {
      const n = this.nodesById.get(id);
      if (n?.parentId) notify.add(n.parentId);
    }
    for (const n of this.nodes) {
      if (n.type === "smart_film") notify.add(n.id);
    }
    notify.forEach((id) => this.emitNode(id));
  }

  patchHydratedNode(nodeId: string, state: HydratedNodeState) {
    const sig = JSON.stringify(state);
    if (sig === this.hydratedSig[nodeId]) return;
    this.hydrated = { ...this.hydrated, [nodeId]: state };
    this.hydratedSig = { ...this.hydratedSig, [nodeId]: sig };
    this.globalListeners.forEach((fn) => fn());
    this.emitNode(nodeId);
    const selfNode = this.nodesById.get(nodeId);
    if (selfNode?.parentId) this.emitNode(selfNode.parentId);
    for (const e of this.edges) {
      if (e.source === nodeId) this.emitNode(e.target);
    }
    for (const n of this.nodes) {
      if (n.type === "smart_film") this.emitNode(n.id);
    }
  }

  getConflict(nodeId: string): NodeConflictState | undefined {
    return this.conflicts[nodeId];
  }

  setConflict(nodeId: string, conflict: NodeConflictState | null) {
    if (!conflict) {
      if (!this.conflicts[nodeId]) return;
      const next = { ...this.conflicts };
      delete next[nodeId];
      this.conflicts = next;
    } else {
      this.conflicts = { ...this.conflicts, [nodeId]: conflict };
    }
    this.emitNode(nodeId);
  }

  getBusy(nodeId: string): string | undefined {
    return this.busy[nodeId];
  }

  setBusy(nodeId: string, label: string | null) {
    if (!label) {
      if (!this.busy[nodeId]) return;
      const next = { ...this.busy };
      delete next[nodeId];
      this.busy = next;
    } else {
      if (this.busy[nodeId] === label) return;
      this.busy = { ...this.busy, [nodeId]: label };
    }
    this.emitNode(nodeId);
  }

  isHighlighted(nodeId: string): boolean {
    return this.highlightedNodeId === nodeId;
  }

  setHighlighted(nodeId: string | null) {
    const prev = this.highlightedNodeId;
    if (prev === nodeId) return;
    this.highlightedNodeId = nodeId;
    if (prev) this.emitNode(prev);
    if (nodeId) this.emitNode(nodeId);
  }

  getAgentClass(nodeId: string): string {
    const active = this.agentActiveIds.has(nodeId);
    const enter = this.agentEnterIds.has(nodeId);
    if (active && enter) return "canvas-node-agent-active canvas-node-agent-enter";
    if (active) return "canvas-node-agent-active";
    if (enter) return "canvas-node-agent-enter";
    return "";
  }

  setAgentActive(ids: Iterable<string>) {
    const next = new Set<string>(ids);
    const changed = new Set<string>();
    for (const id of this.agentActiveIds) {
      if (!next.has(id)) changed.add(id);
    }
    for (const id of next) {
      if (!this.agentActiveIds.has(id)) changed.add(id);
    }
    if (changed.size === 0) return;
    this.agentActiveIds = next;
    changed.forEach((id) => this.emitNode(id));
  }

  addAgentActive(ids: Iterable<string>) {
    const changed: string[] = [];
    for (const id of ids) {
      if (!this.agentActiveIds.has(id)) {
        this.agentActiveIds.add(id);
        changed.push(id);
      }
    }
    changed.forEach((id) => this.emitNode(id));
  }

  clearAgentActive() {
    if (this.agentActiveIds.size === 0) return;
    const prev = [...this.agentActiveIds];
    this.agentActiveIds.clear();
    prev.forEach((id) => this.emitNode(id));
  }

  dispose() {
    for (const tm of this.agentEnterTimers.values()) {
      clearTimeout(tm);
    }
    this.agentEnterTimers.clear();
    this.agentEnterIds.clear();
    this.agentActiveIds.clear();
  }

  markAgentEnter(ids: Iterable<string>, durationMs = 420) {
    const added: string[] = [];
    for (const id of ids) {
      const existing = this.agentEnterTimers.get(id);
      if (existing) clearTimeout(existing);
      if (!this.agentEnterIds.has(id)) {
        this.agentEnterIds.add(id);
        added.push(id);
      }
      const tm = setTimeout(() => {
        this.agentEnterTimers.delete(id);
        if (this.agentEnterIds.delete(id)) {
          this.emitNode(id);
        }
      }, durationMs);
      this.agentEnterTimers.set(id, tm);
    }
    added.forEach((id) => this.emitNode(id));
  }

  patchStatuses(statuses: Record<string, string>) {
    const entries = Object.entries(statuses || {});
    if (entries.length === 0) return;
    const changed = new Set<string>();
    const nextMap = { ...this.hydrated };
    const nextSig = { ...this.hydratedSig };
    for (const [id, status] of entries) {
      if (!status) continue;
      const cur = nextMap[id];
      const next: HydratedNodeState = {
        ...(cur || { status: "idle" }),
        status: status as HydratedNodeState["status"],
      };
      const sig = JSON.stringify(next);
      if (sig !== nextSig[id]) {
        nextMap[id] = next;
        nextSig[id] = sig;
        changed.add(id);
      }
    }
    if (changed.size === 0) return;
    this.hydrated = nextMap;
    this.hydratedSig = nextSig;
    this.globalListeners.forEach((fn) => fn());
    const notify = new Set<string>(changed);
    for (const id of changed) {
      const n = this.nodesById.get(id);
      if (n?.parentId) notify.add(n.parentId);
    }
    for (const n of this.nodes) {
      if (n.type === "smart_film") notify.add(n.id);
    }
    notify.forEach((id) => this.emitNode(id));
  }

  getIncoming(nodeId: string): IncomingConnectionInfo {
    return getIncomingInfo(nodeId, this.nodes, this.edges, this.hydrated);
  }

  getDirty(liveNode: CanvasFlowNode) {
    const incoming = this.edges.filter((e) => e.target === liveNode.id);
    return computeNodeDirty(
      liveNode,
      this.hydrated[liveNode.id],
      incoming,
      this.nodesById,
      this.hydrated,
    );
  }

  hasActiveJobs(): boolean {
    for (const h of Object.values(this.hydrated)) {
      if (h?.status === "queued" || h?.status === "running" || h?.status === "waiting_agent") {
        return true;
      }
    }
    return false;
  }
}

export interface CanvasActions {
  cid: string;
  store: CanvasLiveStore;
  updateNodeData: (nodeId: string, patch: Partial<CanvasNodeData>, opts?: { recordUndo?: boolean }) => void;
  switchVideoModel: (nodeId: string, nextModel: string) => void;
  switchAudioMode: (nodeId: string, nextMode: AudioNodeMode) => void;
  applyNode: (nodeId: string, opts?: { force?: boolean }) => Promise<void>;
  generateNode: (nodeId: string, action: "generate" | "regenerate" | "render") => Promise<void>;
  batchGenerate: (opts: {
    targetNodeIds?: string[];
    forSmartFilmId?: string;
    onlyMissing?: boolean;
  }) => Promise<void>;
  pickNodeTake: (nodeId: string, tid: string, slotKind: "shot" | "image" | "audio") => Promise<void>;
  openNodeChat: (nodeId: string) => Promise<void>;
  sendNodeToAgent: (nodeId: string) => void;
  openJobDetail: (jobId: string) => void;
  extractFrameAndDerive: (sourceNodeId: string, req: ExtractFrameRequest) => Promise<void>;
  replaceNodeImage: (nodeId: string, file: File) => Promise<void>;
  uploadAudioForNode: (nodeId: string, file: File) => Promise<void>;
  cropNodeImage: (nodeId: string, targetAspect: AspectRatio) => Promise<void>;
  expandJobToCanvas: (jobRef: string, anchorPos?: { x: number; y: number }) => Promise<void>;
  duplicateNodes: (nodeIds: string[]) => void;
  deleteNode: (nodeId: string) => void;
  deleteEdge: (edgeId: string) => void;
  focusNode: (nodeId: string) => void;
  openLightbox: (src: string, alt?: string) => void;
  resolveConflict: (nodeId: string, mode: "accept_latest" | "force_mine") => Promise<void>;
  registerVideoElement: (nodeId: string, el: HTMLVideoElement | null, fps?: number) => void;
  openLibraryPicker: (opts?: { kind?: CanvasLibraryKind; targetNodeId?: string }) => void;
  openQuickChainMenu: (sourceNodeId: string, anchorEl: HTMLElement) => void;
  wireNodesToSmartFilm: (nodeIds: string[]) => void;
  toggleSectionCollapse: (sectionId: string) => void;
  ungroupSection: (sectionId: string) => void;
}

export const CanvasActionsContext = createContext<CanvasActions | null>(null);

export function useCanvasActions(): CanvasActions {
  const ctx = useContext(CanvasActionsContext);
  if (!ctx) throw new Error("useCanvasActions must be used inside CanvasActionsContext.Provider");
  return ctx;
}

export function useNodeHydrated(nodeId: string): HydratedNodeState | undefined {
  const { store } = useCanvasActions();
  return useSyncExternalStore(
    (cb) => store.subscribeNode(nodeId, cb),
    () => store.getHydrated(nodeId),
  );
}

export function useNodeConflict(nodeId: string): NodeConflictState | undefined {
  const { store } = useCanvasActions();
  return useSyncExternalStore(
    (cb) => store.subscribeNode(nodeId, cb),
    () => store.getConflict(nodeId),
  );
}

export function useNodeBusy(nodeId: string): string | undefined {
  const { store } = useCanvasActions();
  return useSyncExternalStore(
    (cb) => store.subscribeNode(nodeId, cb),
    () => store.getBusy(nodeId),
  );
}

export function useNodeHighlighted(nodeId: string): boolean {
  const { store } = useCanvasActions();
  return useSyncExternalStore(
    (cb) => store.subscribeNode(nodeId, cb),
    () => store.isHighlighted(nodeId),
  );
}

export function useNodeAgentClass(nodeId: string): string {
  const { store } = useCanvasActions();
  return useSyncExternalStore(
    (cb) => store.subscribeNode(nodeId, cb),
    () => store.getAgentClass(nodeId),
  );
}

export function useNodePinned(nodeId: string): boolean {
  const { store } = useCanvasActions();
  return useSyncExternalStore(
    (cb) => store.subscribeNode(nodeId, cb),
    () => store.isPinned(nodeId),
  );
}

export function useZoomLod(): ZoomLod {
  const { store } = useCanvasActions();
  return useSyncExternalStore(
    (cb) => store.subscribeZoom(cb),
    () => store.getZoomLod(),
  );
}

export function useVideoSlotMounted(nodeId: string): boolean {
  const { store } = useCanvasActions();
  return useSyncExternalStore(
    (cb) => store.subscribeVideoPool(nodeId, cb),
    () => store.isVideoMounted(nodeId),
  );
}

export function useEdgeHighlightMode(edgeId: string): EdgeHighlightMode {
  const { store } = useCanvasActions();
  return useSyncExternalStore(
    (cb) => store.subscribeEdges(cb),
    () => store.getEdgeHighlightMode(edgeId),
  );
}

export function useNodeIncomingSig(nodeId: string): string {
  const { store } = useCanvasActions();
  return useSyncExternalStore(
    (cb) => store.subscribeNode(nodeId, cb),
    () => {
      const info = store.getIncoming(nodeId);
      const chipsSig = info.refChips.map((c) => `${c.nodeId}:${c.file || ""}`).join(",");
      return [
        info.firstFrameEdge?.id || "",
        info.refEdges.map((e) => e.id).join(","),
        info.audioRefEdge?.id || "",
        info.shotEdges.map((e) => e.id).join(","),
        info.bgmEdges.map((e) => e.id).join(","),
        info.voEdges.map((e) => e.id).join(","),
        info.lockedAspect || "",
        chipsSig,
      ].join("|");
    },
  );
}

/** 订阅 SmartFilm 上游镜头/音频文件的实时变化（避免全图重渲，又确保缩略图与就绪数即时更新） */
export function useSmartFilmLiveSig(filmId: string): string {
  const { store } = useCanvasActions();
  return useSyncExternalStore(
    (cb) => store.subscribeNode(filmId, cb),
    () => {
      const edges = store.getEdges();
      const hydrated = store.getHydratedAll();
      const parts: string[] = [];
      for (const e of edges) {
        if (e.target !== filmId) continue;
        const src = store.getNode(e.source);
        const h = hydrated[e.source];
        if (!src) continue;
        if (e.targetHandle === "shots") {
          const f = getNodeVideoFile(src, h) || "";
          parts.push(`s:${src.id}:${f}:${h?.status || ""}:${src.data.aspect || ""}:${src.data.duration || ""}:${src.data.dialogue_text || ""}`);
        } else if (e.targetHandle === "bgm" || e.targetHandle === "vo") {
          const a = getNodeAudioSrc(src, h);
          parts.push(`a:${src.id}:${a.src || ""}:${src.data.remote_url || ""}:${src.data.bgm_id || ""}:${h?.status || ""}`);
        }
      }
      return parts.join("|");
    },
  );
}

/** 订阅分区子节点状态与缩略图变化 */
export function useSectionChildrenSig(sectionId: string): string {
  const { store } = useCanvasActions();
  return useSyncExternalStore(
    (cb) => store.subscribeNode(sectionId, cb),
    () => {
      const nodes = store.getNodes();
      const hydrated = store.getHydratedAll();
      const parts: string[] = [];
      for (const n of nodes) {
        if (n.parentId !== sectionId || n.type === "section") continue;
        const h = hydrated[n.id];
        const f =
          n.type === "image"
            ? getNodeImageFile(n, h) || ""
            : n.type === "audio"
              ? getNodeAudioSrc(n, h).src || ""
              : getNodeVideoFile(n, h) || "";
        parts.push(`${n.id}:${h?.status || ""}:${f}`);
      }
      return parts.join("|");
    },
  );
}
