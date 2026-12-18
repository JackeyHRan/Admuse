import React, {
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  Background,
  BackgroundVariant,
  MiniMap,
  Panel,
  ReactFlow,
  ReactFlowProvider,
  SelectionMode,
  useEdgesState,
  useNodesState,
  useReactFlow,
  useStore,
  useViewport,
  type Connection,
  type OnBeforeDelete,
  type OnConnectEnd,
  type OnConnectStart,
  type Viewport,
} from "@xyflow/react";
import { mediaUrl } from "@/lib/api";
import {
  askConfirm,
  openAssistant,
  openCanvasAgent,
  registerCanvasSaveBarrier,
  setCanvasNodeIndex,
  setCanvasPanelCollapsed,
  setCanvasSelection,
  setCtxCanvas,
  stopCanvasAgent,
  subscribeCanvasFocus,
  subscribeCanvasSync,
  toast,
  toggleCanvasPanel,
  useBus,
  type CanvasNodeIndexEntry,
  type CanvasSelItem,
  type CanvasSyncEvent,
} from "@/lib/assistantBus";
import { isIntranetOffline } from "@/lib/connectivity";
import { isDesktopLayout } from "@/lib/layout";
import {
  Button,
  CopyButton,
  DelayedSpinner,
  ErrorBox,
  Icon,
  ImageLightbox,
  Spinner,
  hashPath,
} from "@/components/ui";
import { PageTitle } from "@/components/PageTitle";
import {
  CanvasApiError,
  applyCanvasNode,
  batchGenerateCanvas,
  expandCanvasJob,
  extractCanvasFrame,
  generateCanvasNode,
  getCanvas,
  getCanvasRev,
  getCanvasStatus,
  importCanvasJob,
  pickCanvasTake,
  saveCanvas,
  uploadCanvasAudio,
  uploadCanvasImage,
} from "@/components/canvas/api";
import { AudioNode } from "@/components/canvas/AudioNode";
import { alignAndDistributeNodes, computeAutoLayout } from "@/components/canvas/autoLayout";
import { BatchSelectionHud } from "@/components/canvas/BatchSelectionHud";
import { CanvasGallery } from "@/components/canvas/CanvasGallery";
import {
  CanvasActionsContext,
  CanvasLiveStore,
  type AlignKind,
  type CanvasActions,
  type ExtractFrameRequest,
} from "@/components/canvas/context";
import { GroupSectionNode } from "@/components/canvas/GroupSectionNode";
import { ImageNode } from "@/components/canvas/ImageNode";
import { ImportedFilmNode } from "@/components/canvas/ImportedFilmNode";
import type { LibraryPickSelection } from "@/components/canvas/LibraryPickerModal";
import {
  applyScopedAgentUndo,
  buildScopedAgentUndoStep,
  coalesceCanvasSyncEvents,
  extractAgentTouchedIds,
  mergeScopedAgentUndoStep,
  mergeTargetIncomingEdgesForForceApply,
  threeWayMerge,
  type CanvasGraphSnapshot,
  type ScopedAgentUndoStep,
  type ScopedNodeDiff,
} from "@/components/canvas/rebase";
import { SemanticEdge } from "@/components/canvas/SemanticEdge";
import { SmartFilmNode } from "@/components/canvas/SmartFilmNode";
import { VideoNode } from "@/components/canvas/VideoNode";
import type {
  AspectRatio,
  AudioNodeMode,
  CanvasFlowEdge,
  CanvasFlowNode,
  CanvasLibraryKind,
  CanvasNodeData,
  CanvasNodeType,
  CanvasProject,
  SectionKind,
  StoredCanvasEdge,
  StoredCanvasNode,
  VideoModel,
  ZoomLod,
} from "@/components/canvas/types";
import {
  DEFAULT_FPS,
  SECTION_PRESETS,
  centerCropImageToAspect,
  classifyAspectRatio,
  estimateNodeBox,
  extractJobRefFromPaste,
  findFreePosition,
  getAbsoluteNodePosition,
  getNodeAspectInfo,
  getNodeAudioSrc,
  getNodeImageFile,
  getNodeVideoFile,
  hydrateFlowEdges,
  hydrateFlowNodes,
  isEditableTarget,
  isH3Model,
  mergeServerOwnedKeysIntoNodes,
  newClientRequestId,
  newNodeId,
  normalizeAspect,
  normalizeVideoModel,
  persistentGraphFingerprint,
  planDerivationBranchLayout,
  SECTION_COLLAPSED_H,
  SECTION_COLLAPSED_W,
  SECTION_MIN_H,
  SECTION_MIN_W,
  SERVER_OWNED_DATA_KEYS,
  serializeEdges,
  serializeNodes,
  sortNodesForTimeline,
  sortNodesParentsFirst,
  stepVideoFrame,
  userEditableGraphFingerprint,
  verifyVideoFrameReady,
} from "@/components/canvas/utils";
import "@/components/canvas/canvas.css";

/* 懒加载次级弹窗与大纲抽屉，保持 NodeCanvasView 主块轻巧（严格 ≤500 kB 预算） */
const ImportJobModal = lazy(() => import("@/components/canvas/ImportJobModal"));
const LibraryPickerModal = lazy(() => import("@/components/canvas/LibraryPickerModal"));
const CanvasOutlineDrawer = lazy(() => import("@/components/canvas/CanvasOutlineDrawer"));

/* 节点与边类型严格模块级常量，防止重渲时卸载重置内部 <video> 与输入态 */
const NODE_TYPES = {
  image: ImageNode,
  video: VideoNode,
  imported_film: ImportedFilmNode,
  audio: AudioNode,
  smart_film: SmartFilmNode,
  section: GroupSectionNode,
};

const EDGE_TYPES = {
  semantic: SemanticEdge,
};

function preserveTransientFlowProps(
  nextNodes: CanvasFlowNode[],
  prevNodes: CanvasFlowNode[],
): CanvasFlowNode[] {
  const prevMap = new Map(prevNodes.map((n) => [n.id, n]));
  return nextNodes.map((n) => {
    const prev = prevMap.get(n.id);
    if (!prev) return n;
    return {
      ...n,
      ...(prev.selected ? { selected: true } : {}),
      ...(prev.dragging ? { dragging: true } : {}),
      ...(prev.measured ? { measured: prev.measured } : {}),
      ...(prev.width !== undefined ? { width: prev.width } : {}),
      ...(prev.height !== undefined ? { height: prev.height } : {}),
    };
  });
}

function defaultNodeDisplayTitle(node: CanvasFlowNode): string {
  if (node.data?.title) return String(node.data.title);
  if (node.type === "video") {
    return node.data?.shot_code ? `${node.data.shot_code} 视频分镜` : "视频分镜";
  }
  if (node.type === "image") return "参考图";
  if (node.type === "audio") return "音频";
  if (node.type === "imported_film") return node.data?.job_id || "带入成片";
  if (node.type === "smart_film") return "智能成片";
  if (node.type === "section") return "分区";
  return node.id;
}

function resolveNodePreviewFile(
  node: CanvasFlowNode,
  h: ReturnType<CanvasLiveStore["getHydrated"]>,
): string | undefined {
  if (node.type === "image") return getNodeImageFile(node, h) || undefined;
  if (node.type === "video" || node.type === "imported_film") {
    return getNodeVideoFile(node, h) || undefined;
  }
  if (node.type === "smart_film") {
    return h?.active_file || h?.versions?.[0]?.file || undefined;
  }
  return undefined;
}

function rectsOverlapWithGap(
  a: { x: number; y: number; w: number; h: number },
  b: { x: number; y: number; w: number; h: number },
  gap = 12,
): boolean {
  return (
    a.x < b.x + b.w + gap &&
    a.x + a.w + gap > b.x &&
    a.y < b.y + b.h + gap &&
    a.y + a.h + gap > b.y
  );
}

const MAX_UNDO = 40;
const MAX_SYNC_DEFER_RETRIES = 25;

type GraphSnapshot = {
  nodes: StoredCanvasNode[];
  edges: StoredCanvasEdge[];
};

type UndoEntry = {
  before: CanvasGraphSnapshot;
  after: CanvasGraphSnapshot;
  isAgentTurn?: boolean;
  agentTouchedNodeIds?: Set<string>;
  agentTouchedEdgeIds?: Set<string>;
  agentNodeDiffs?: Record<string, ScopedNodeDiff>;
};

function asStringArray(v: unknown): string[] {
  if (!Array.isArray(v)) return [];
  return v.filter((x): x is string => typeof x === "string" && x.length > 0);
}

function preserveCurrentServerKeys(
  nextNodes: CanvasFlowNode[],
  currentNodes: CanvasFlowNode[],
): CanvasFlowNode[] {
  const curMap = new Map(currentNodes.map((n) => [n.id, n]));
  return nextNodes.map((n) => {
    const cur = curMap.get(n.id);
    if (!cur?.data) return n;
    let changed = false;
    const data: Record<string, unknown> = { ...n.data };
    for (const k of SERVER_OWNED_DATA_KEYS) {
      const cv = cur.data[k];
      if (cv === undefined) {
        if (data[k] !== undefined) {
          delete data[k];
          changed = true;
        }
      } else if (JSON.stringify(data[k]) !== JSON.stringify(cv)) {
        data[k] = cv;
        changed = true;
      }
    }
    return changed ? { ...n, data: data as CanvasFlowNode["data"] } : n;
  });
}

type QuickSpawnState = {
  sourceNodeId: string;
  sourceType: CanvasNodeType;
  sourceAspect: AspectRatio;
  screenX: number;
  screenY: number;
  flowPos: { x: number; y: number };
};

type SpotlightMenuState = {
  screenX: number;
  screenY: number;
  flowPos: { x: number; y: number };
};

type SaveState = "saved" | "dirty" | "saving" | "conflict";

function ZoomResetButton({ onReset }: { onReset: () => void }) {
  const { zoom } = useViewport();
  const pct = Math.round(zoom * 100);
  return (
    <button
      type="button"
      onClick={onReset}
      title="点击重置缩放至 100%（⇧0）"
      className="h-7 min-w-[44px] rounded-lg px-1.5 font-mono text-[11.5px] font-medium text-ink2 transition hover:bg-raise hover:text-ink">
      {pct}%
    </button>
  );
}

/** 量化 Zoom LOD 桥接器：仅在跨过 0.65 / 0.45 / 0.35 档位阈值时更新 store，连续捏合缩放 0 重渲 */
function ZoomLodBridge({
  store,
  onLodChange,
}: {
  store: CanvasLiveStore;
  onLodChange: (lod: ZoomLod) => void;
}) {
  const bucket = useStore((s) => {
    const z = s.transform[2];
    const lod: ZoomLod = z >= 0.65 ? "detail" : z >= 0.35 ? "compact" : "overview";
    const allowVid = z >= 0.45 ? 1 : 0;
    return `${lod}:${allowVid}`;
  });

  useEffect(() => {
    const [lod, allowVid] = bucket.split(":") as [ZoomLod, string];
    const repZoom =
      lod === "detail" ? 1 : allowVid === "1" ? 0.55 : lod === "compact" ? 0.4 : 0.25;
    store.setZoom(repZoom);
    onLodChange(lod);
  }, [bucket, store, onLodChange]);

  return null;
}

function CanvasWorkbench({
  cid,
  navigate,
}: {
  cid: string;
  navigate: (v: string, p?: string) => void;
}) {
  const rf = useReactFlow<CanvasFlowNode, CanvasFlowEdge>();
  const rfRef = useRef(rf);
  rfRef.current = rf;
  const busState = useBus();

  const [store] = useState(() => new CanvasLiveStore());
  const [nodes, setNodes, onNodesChange] = useNodesState<CanvasFlowNode>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<CanvasFlowEdge>([]);
  const [loading, setLoading] = useState(true);
  const [loadErr, setLoadErr] = useState("");
  const [projectName, setProjectName] = useState("未命名画布");
  const [editingTitle, setEditingTitle] = useState(false);
  const [titleDraft, setTitleDraft] = useState("");
  const [saveState, setSaveState] = useState<SaveState>("saved");
  const [canvasConflict, setCanvasConflict] = useState<{
    detail: string;
    currentRev?: number;
    serverCanvas?: CanvasProject;
  } | null>(null);
  const [hasActiveJobs, setHasActiveJobs] = useState(false);
  const [batchBusy, setBatchBusy] = useState(false);
  const [zoomLodAttr, setZoomLodAttr] = useState<ZoomLod>("detail");

  const [importOpen, setImportOpen] = useState(false);
  const [libraryModal, setLibraryModal] = useState<{
    kind: CanvasLibraryKind;
    targetNodeId?: string;
  } | null>(null);
  const [outlineOpen, setOutlineOpen] = useState(false);
  const [hydratedVer, setHydratedVer] = useState(0);
  const [showMiniMap, setShowMiniMap] = useState(false);
  const [showShortcuts, setShowShortcuts] = useState(false);
  const [draggingFiles, setDraggingFiles] = useState(false);
  const [quickSpawn, setQuickSpawn] = useState<QuickSpawnState | null>(null);
  const [spotlightMenu, setSpotlightMenu] = useState<SpotlightMenuState | null>(null);
  const [lightbox, setLightbox] = useState<{ src: string; alt?: string } | null>(null);

  const [undoDepth, setUndoDepth] = useState(0);
  const [redoDepth, setRedoDepth] = useState(0);
  const [canvasWidth, setCanvasWidth] = useState(1200);
  const [agentUpdatePill, setAgentUpdatePill] = useState<{
    count: number;
    focusIds: string[];
  } | null>(null);

  const wrapperRef = useRef<HTMLDivElement>(null);
  const uploadInputRef = useRef<HTMLInputElement>(null);
  const paneClickRef = useRef<{ at: number; x: number; y: number } | null>(null);

  /* 最新图状态引用（用于回调/保存/撤销，不引发重渲） */
  const nodesRef = useRef<CanvasFlowNode[]>([]);
  const edgesRef = useRef<CanvasFlowEdge[]>([]);
  const nameRef = useRef(projectName);
  const viewportRef = useRef<Viewport>({ x: 0, y: 0, zoom: 1 });
  nodesRef.current = nodes;
  edgesRef.current = edges;
  nameRef.current = projectName;

  /* 撤销/重做栈（按步骤记录 before/after，通过 3-way 增量撤销保护协作者/Agent 新增节点） */
  const undoStackRef = useRef<UndoEntry[]>([]);
  const redoStackRef = useRef<UndoEntry[]>([]);
  const pendingUndoBeforeRef = useRef<CanvasGraphSnapshot | null>(null);
  const dragBeforeRef = useRef<CanvasGraphSnapshot | null>(null);
  const skipNextRemoveUndoRef = useRef(false);

  /* 持久化单飞合并与变更序列化通道 */
  const revRef = useRef<number>(1);
  const lastSavedFpRef = useRef<string>("");
  const lastSavedUserFpRef = useRef<string>("");
  const lastSavedGraphRef = useRef<CanvasGraphSnapshot>({ name: "", nodes: [], edges: [] });
  const rebaseInFlightRef = useRef(false);
  const checkedServerRevRef = useRef<number>(0);
  const initializedRef = useRef(false);
  const unmountedRef = useRef(false);
  const saveTimerRef = useRef<number | null>(null);
  const viewportTimerRef = useRef<number | null>(null);
  const inFlightSavePromiseRef = useRef<Promise<boolean> | null>(null);
  const mutationActiveRef = useRef(0);
  const mutationEpochRef = useRef(0);
  const mutationChainRef = useRef<Promise<unknown>>(Promise.resolve());
  const pendingSaveRef = useRef<{ graph: boolean; viewport: boolean }>({
    graph: false,
    viewport: false,
  });
  const conflictLockRef = useRef(false);
  const leavingGuardRef = useRef(false);
  const discardOnUnmountRef = useRef(false);
  const lastSavedViewportRef = useRef<string>("");
  const pendingReqIdsRef = useRef<Map<string, string>>(new Map());
  const batchPollingUntilRef = useRef<number>(0);

  /* Agent 双向实时同步与防打扰状态 */
  const isDraggingRef = useRef(false);
  const isComposingRef = useRef(false);
  const lastUserPanAtRef = useRef(0);
  const pendingSyncRef = useRef<CanvasSyncEvent | null>(null);
  const pendingSyncTimerRef = useRef<number | null>(null);
  const syncInFlightRef = useRef(false);
  const syncDeferRetriesRef = useRef(0);
  const highestSyncStatusRevRef = useRef(0);
  const highestSyncActiveRevRef = useRef(0);
  const lastSyncReceivedAtRef = useRef(0);
  const turnUndoPushedRef = useRef(false);
  const agentTurnTouchedNodeIdsRef = useRef<Set<string>>(new Set());
  const agentTurnTouchedEdgeIdsRef = useRef<Set<string>>(new Set());
  const agentAuraTimerRef = useRef<number | null>(null);
  const agentUpdatePillTimerRef = useRef<number | null>(null);
  const overlapNudgeTimerRef = useRef<number | null>(null);
  const pendingOverlapNudgeIdsRef = useRef<Set<string>>(new Set());
  const scheduleRemoteSyncRef = useRef<((ev: CanvasSyncEvent) => void) | null>(null);
  const drainPendingSyncIfIdleRef = useRef<(() => void) | null>(null);
  const prevAgentBusyRef = useRef(false);

  /* 拖线空白处新建节点跟踪 */
  const connectStartRef = useRef<{
    nodeId: string | null;
    handleId: string | null;
    handleType: string | null;
  } | null>(null);
  const connectSucceededRef = useRef(false);

  /* 节点内原生 <video> 注册表（供 K 播放/暂停与 ,/. 逐帧微调快捷键使用） */
  const videoRegistryRef = useRef<Map<string, { el: HTMLVideoElement; fps: number }>>(new Map());
  const focusHighlightTimerRef = useRef<number | null>(null);

  /* 同步图拓扑快照与多选集合进外部仓库 */
  useEffect(() => {
    store.setGraphSnapshot(nodes, edges);
    store.setSelectedNodeIds(nodes.filter((n) => n.selected).map((n) => n.id));
  }, [store, nodes, edges]);

  /* 监听仓库活跃任务状态，驱动按需 2.5s 轮询开关（空闲 0 req/s） */
  useEffect(() => {
    const sync = () => {
      const active = store.hasActiveJobs() || Date.now() < batchPollingUntilRef.current;
      setHasActiveJobs(active);
      setHydratedVer((v) => v + 1);
    };
    sync();
    return store.subscribeAll(sync);
  }, [store]);

  const syncHistoryCounts = useCallback(() => {
    setUndoDepth(undoStackRef.current.length);
    setRedoDepth(redoStackRef.current.length);
  }, []);

  const currentGraphSnapshot = useCallback(
    (): CanvasGraphSnapshot => ({
      name: nameRef.current,
      nodes: serializeNodes(nodesRef.current),
      edges: serializeEdges(edgesRef.current),
    }),
    [],
  );

  const resetAgentTurnUndo = useCallback(() => {
    turnUndoPushedRef.current = false;
    agentTurnTouchedNodeIdsRef.current.clear();
    agentTurnTouchedEdgeIdsRef.current.clear();
  }, []);

  const pushScopedAgentUndo = useCallback(
    (
      beforeSnap: CanvasGraphSnapshot,
      afterSnap: CanvasGraphSnapshot,
      touchedNodeIds: Set<string>,
      touchedEdgeIds: Set<string>,
      opts?: { layoutOnly?: boolean },
    ) => {
      if (touchedNodeIds.size === 0 && touchedEdgeIds.size === 0) return;
      for (const id of touchedNodeIds) agentTurnTouchedNodeIdsRef.current.add(id);
      for (const id of touchedEdgeIds) agentTurnTouchedEdgeIdsRef.current.add(id);
      const stack = undoStackRef.current;
      const top = stack[stack.length - 1];
      if (top?.isAgentTurn && turnUndoPushedRef.current) {
        const existing: ScopedAgentUndoStep = {
          before: top.before,
          after: top.after,
          touchedNodeIds: top.agentTouchedNodeIds ?? new Set<string>(),
          touchedEdgeIds: top.agentTouchedEdgeIds ?? new Set<string>(),
          nodeDiffs: top.agentNodeDiffs,
        };
        const mergedStep = mergeScopedAgentUndoStep(
          existing,
          beforeSnap,
          afterSnap,
          touchedNodeIds,
          touchedEdgeIds,
          opts,
        );
        top.before = mergedStep.before;
        top.after = mergedStep.after;
        top.agentTouchedNodeIds = mergedStep.touchedNodeIds;
        top.agentTouchedEdgeIds = mergedStep.touchedEdgeIds;
        top.agentNodeDiffs = mergedStep.nodeDiffs;
        syncHistoryCounts();
        return;
      }
      const step = buildScopedAgentUndoStep(
        beforeSnap,
        afterSnap,
        touchedNodeIds,
        touchedEdgeIds,
        opts,
      );
      if (!step) return;
      stack.push({
        before: step.before,
        after: step.after,
        isAgentTurn: true,
        agentTouchedNodeIds: step.touchedNodeIds,
        agentTouchedEdgeIds: step.touchedEdgeIds,
        agentNodeDiffs: step.nodeDiffs,
      });
      if (stack.length > MAX_UNDO) stack.shift();
      redoStackRef.current = [];
      turnUndoPushedRef.current = true;
      syncHistoryCounts();
    },
    [syncHistoryCounts],
  );

  const pushUndoEntry = useCallback(
    (before: CanvasGraphSnapshot, after: CanvasGraphSnapshot, isAgentTurn = false) => {
      if (
        before.name === after.name &&
        JSON.stringify(before.nodes) === JSON.stringify(after.nodes) &&
        JSON.stringify(before.edges) === JSON.stringify(after.edges)
      ) {
        return;
      }
      const stack = undoStackRef.current;
      stack.push({ before, after, isAgentTurn });
      if (stack.length > MAX_UNDO) stack.shift();
      redoStackRef.current = [];
      syncHistoryCounts();
    },
    [syncHistoryCounts],
  );

  const finalizePendingUndo = useCallback(() => {
    const before = pendingUndoBeforeRef.current;
    if (!before) return;
    pendingUndoBeforeRef.current = null;
    pushUndoEntry(before, currentGraphSnapshot(), false);
  }, [pushUndoEntry, currentGraphSnapshot]);

  const pushUndoSnapshot = useCallback(
    (snap?: GraphSnapshot | CanvasGraphSnapshot) => {
      if (snap) {
        pendingUndoBeforeRef.current = null;
        const before: CanvasGraphSnapshot = {
          name: "name" in snap ? snap.name : nameRef.current,
          nodes: snap.nodes,
          edges: snap.edges,
        };
        pushUndoEntry(before, currentGraphSnapshot(), false);
        return;
      }
      if (!pendingUndoBeforeRef.current) {
        pendingUndoBeforeRef.current = currentGraphSnapshot();
      }
    },
    [pushUndoEntry, currentGraphSnapshot],
  );

  useEffect(() => {
    if (!initializedRef.current || !pendingUndoBeforeRef.current) return;
    finalizePendingUndo();
  }, [nodes, edges, projectName, finalizePendingUndo]);

  const handleUndo = useCallback(() => {
    finalizePendingUndo();
    const step = undoStackRef.current.pop();
    if (!step) return;
    mutationEpochRef.current += 1;
    const currentSnap = currentGraphSnapshot();
    const merged = step.isAgentTurn
      ? applyScopedAgentUndo(
          {
            before: step.before,
            after: step.after,
            touchedNodeIds: step.agentTouchedNodeIds ?? new Set<string>(),
            touchedEdgeIds: step.agentTouchedEdgeIds ?? new Set<string>(),
            nodeDiffs: step.agentNodeDiffs,
          },
          currentSnap,
        )
      : threeWayMerge(step.after, currentSnap, step.before);
    const nextNodes = preserveTransientFlowProps(
      preserveCurrentServerKeys(hydrateFlowNodes(merged.nodes), nodesRef.current),
      nodesRef.current,
    );
    const nextEdges = hydrateFlowEdges(merged.edges);
    const nextSnap: CanvasGraphSnapshot = {
      name: merged.name,
      nodes: serializeNodes(nextNodes),
      edges: serializeEdges(nextEdges),
    };
    redoStackRef.current.push({ before: currentSnap, after: nextSnap });
    if (redoStackRef.current.length > MAX_UNDO) redoStackRef.current.shift();
    if (merged.name !== nameRef.current) {
      setProjectName(merged.name);
      nameRef.current = merged.name;
    }
    nodesRef.current = nextNodes;
    edgesRef.current = nextEdges;
    setNodes(nextNodes);
    setEdges(nextEdges);
    store.setGraphSnapshot(nextNodes, nextEdges);
    syncHistoryCounts();
  }, [finalizePendingUndo, currentGraphSnapshot, setNodes, setEdges, store, syncHistoryCounts]);

  const handleRedo = useCallback(() => {
    finalizePendingUndo();
    const step = redoStackRef.current.pop();
    if (!step) return;
    mutationEpochRef.current += 1;
    const currentSnap = currentGraphSnapshot();
    const merged = threeWayMerge(step.after, currentSnap, step.before);
    const nextNodes = preserveTransientFlowProps(
      preserveCurrentServerKeys(hydrateFlowNodes(merged.nodes), nodesRef.current),
      nodesRef.current,
    );
    const nextEdges = hydrateFlowEdges(merged.edges);
    const nextSnap: CanvasGraphSnapshot = {
      name: merged.name,
      nodes: serializeNodes(nextNodes),
      edges: serializeEdges(nextEdges),
    };
    undoStackRef.current.push({ before: currentSnap, after: nextSnap });
    if (undoStackRef.current.length > MAX_UNDO) undoStackRef.current.shift();
    if (merged.name !== nameRef.current) {
      setProjectName(merged.name);
      nameRef.current = merged.name;
    }
    nodesRef.current = nextNodes;
    edgesRef.current = nextEdges;
    setNodes(nextNodes);
    setEdges(nextEdges);
    store.setGraphSnapshot(nextNodes, nextEdges);
    syncHistoryCounts();
  }, [finalizePendingUndo, currentGraphSnapshot, setNodes, setEdges, store, syncHistoryCounts]);

  /** 获取节点精确绝对坐标（优先 React Flow 内部 positionAbsolute，兼容 parentId 嵌套） */
  const getAbsPos = useCallback(
    (node: CanvasFlowNode, allNodes: CanvasFlowNode[]) => {
      const internal = rfRef.current.getInternalNode(node.id);
      if (internal?.internals?.positionAbsolute) {
        return {
          x: internal.internals.positionAbsolute.x,
          y: internal.internals.positionAbsolute.y,
        };
      }
      const map = new Map(allNodes.map((n) => [n.id, n]));
      return getAbsoluteNodePosition(node, map);
    },
    [],
  );

  const markGraphSaved = useCallback(
    (name: string, flowNodes: CanvasFlowNode[], flowEdges: CanvasFlowEdge[]) => {
      const sNodes = serializeNodes(flowNodes);
      const sEdges = serializeEdges(flowEdges);
      lastSavedGraphRef.current = { name, nodes: sNodes, edges: sEdges };
      lastSavedFpRef.current = JSON.stringify({ name, nodes: sNodes, edges: sEdges });
      lastSavedUserFpRef.current = userEditableGraphFingerprint(name, sNodes, sEdges);
      checkedServerRevRef.current = revRef.current;
    },
    [],
  );

  /* ── 加载项目 ─────────────────────────────────────────────────────────── */
  const loadProject = useCallback(async () => {
    mutationEpochRef.current += 1;
    setLoading(true);
    setLoadErr("");
    initializedRef.current = false;
    conflictLockRef.current = false;
    discardOnUnmountRef.current = false;
    syncDeferRetriesRef.current = 0;
    resetAgentTurnUndo();
    setCanvasConflict(null);
    undoStackRef.current = [];
    redoStackRef.current = [];
    pendingUndoBeforeRef.current = null;
    syncHistoryCounts();
    try {
      const proj = await getCanvas(cid);
      const flowNodes = hydrateFlowNodes(proj.nodes || []);
      const flowEdges = hydrateFlowEdges(proj.edges || []);
      const vp = proj.viewport || { x: 0, y: 0, zoom: 1 };
      revRef.current = proj.rev || 1;
      highestSyncStatusRevRef.current = revRef.current;
      highestSyncActiveRevRef.current = revRef.current;
      viewportRef.current = vp;
      lastSavedViewportRef.current = JSON.stringify({
        x: Math.round(vp.x),
        y: Math.round(vp.y),
        zoom: Number(vp.zoom.toFixed(3)),
      });
      setProjectName(proj.name || "未命名画布");
      nameRef.current = proj.name || "未命名画布";
      setNodes(flowNodes);
      setEdges(flowEdges);
      nodesRef.current = flowNodes;
      edgesRef.current = flowEdges;
      store.setGraphSnapshot(flowNodes, flowEdges);
      store.replaceHydrated(proj.hydrated || {});
      markGraphSaved(proj.name || "未命名画布", flowNodes, flowEdges);
      setSaveState("saved");
      initializedRef.current = true;
      requestAnimationFrame(() => {
        if (flowNodes.length > 0 && vp.x === 0 && vp.y === 0 && vp.zoom === 1) {
          void rfRef.current.fitView({ padding: 0.16, maxZoom: 1, duration: 0 });
        } else {
          void rfRef.current.setViewport(vp, { duration: 0 });
        }
      });
    } catch (e) {
      setLoadErr(e instanceof Error ? e.message : "无法读取画布项目");
    } finally {
      setLoading(false);
    }
  }, [cid, setNodes, setEdges, store, syncHistoryCounts, markGraphSaved, resetAgentTurnUndo]);

  /* ── 单飞合并保存（PUT /api/canvas/{cid}）──────────────────────────────── */
  const flushSave = useCallback(
    async (opts?: {
      force?: boolean;
      includeViewportOnly?: boolean;
      insideMutation?: boolean;
    }): Promise<boolean> => {
      if (!initializedRef.current) return true;
      if (discardOnUnmountRef.current) return false;
      if (conflictLockRef.current && !opts?.force) return false;
      if (saveTimerRef.current) {
        window.clearTimeout(saveTimerRef.current);
        saveTimerRef.current = null;
      }
      if (viewportTimerRef.current) {
        window.clearTimeout(viewportTimerRef.current);
        viewportTimerRef.current = null;
      }

      const curName = nameRef.current;
      const curNodes = nodesRef.current;
      const curEdges = edgesRef.current;
      const curFp = persistentGraphFingerprint(curName, curNodes, curEdges);
      const vp = viewportRef.current;
      const vpSig = JSON.stringify({
        x: Math.round(vp.x),
        y: Math.round(vp.y),
        zoom: Number(vp.zoom.toFixed(3)),
      });

      const graphDirty = curFp !== lastSavedFpRef.current;
      const vpDirty = Boolean(opts?.includeViewportOnly) && vpSig !== lastSavedViewportRef.current;
      if (!graphDirty && !vpDirty && !opts?.force) {
        if (!unmountedRef.current) setSaveState("saved");
        return true;
      }

      if (!opts?.insideMutation && mutationActiveRef.current > 0) {
        pendingSaveRef.current.graph = pendingSaveRef.current.graph || graphDirty;
        pendingSaveRef.current.viewport = pendingSaveRef.current.viewport || vpDirty;
        return false;
      }

      if (inFlightSavePromiseRef.current) {
        pendingSaveRef.current.graph = pendingSaveRef.current.graph || graphDirty;
        pendingSaveRef.current.viewport = pendingSaveRef.current.viewport || vpDirty;
        return inFlightSavePromiseRef.current;
      }

      const isViewportOnly = !graphDirty && vpDirty && !opts?.force;
      const runPut = (async (): Promise<boolean> => {
        mutationEpochRef.current += 1;
        if (!unmountedRef.current && !isViewportOnly) setSaveState("saving");
        try {
          if (isViewportOnly) {
            const vpPayload = {
              x: Math.round(vp.x),
              y: Math.round(vp.y),
              zoom: Number(vp.zoom.toFixed(3)),
            };
            const sentBaseRev = revRef.current;
            const res = await saveCanvas(cid, {
              base_rev: sentBaseRev,
              viewport: vpPayload,
            });
            lastSavedViewportRef.current = vpSig;
            // 仅视口 PUT 绝不盲目推进 revRef / lastSavedGraphRef；若服务端 rev 已领先则立即合入远端改动
            if (typeof res.rev === "number" && res.rev > revRef.current) {
              scheduleRemoteSyncRef.current?.({
                cid,
                rev: res.rev,
                op: "viewport_rev_behind",
                source: "live",
              });
            }
            const liveFp = persistentGraphFingerprint(
              nameRef.current,
              nodesRef.current,
              edgesRef.current,
            );
            if (liveFp !== lastSavedFpRef.current) {
              pendingSaveRef.current.graph = true;
              if (!unmountedRef.current) setSaveState("dirty");
              return !opts?.insideMutation;
            }
            if (!unmountedRef.current) setSaveState("saved");
            return true;
          }

          // mutation 通道内若 PUT 在途期间用户继续改动画布，最多连续补刷 3 次直至前后端指纹一致；
          // 若仍持续变化则返回 false，阻止下游 API 基于过期服务端图执行。
          const maxAttempts = opts?.insideMutation ? 3 : 1;
          for (let attempt = 0; attempt < maxAttempts; attempt++) {
            if (discardOnUnmountRef.current) return false;
            const snapName = attempt === 0 ? curName : nameRef.current;
            const snapNodes = attempt === 0 ? curNodes : nodesRef.current;
            const snapEdges = attempt === 0 ? curEdges : edgesRef.current;
            const snapFp =
              attempt === 0
                ? curFp
                : persistentGraphFingerprint(snapName, snapNodes, snapEdges);
            const snapVp = attempt === 0 ? vp : viewportRef.current;
            const snapVpPayload = {
              x: Math.round(snapVp.x),
              y: Math.round(snapVp.y),
              zoom: Number(snapVp.zoom.toFixed(3)),
            };
            const snapVpSig = JSON.stringify(snapVpPayload);
            if (attempt > 0) mutationEpochRef.current += 1;
            const sentBaseRev = revRef.current;
            const res = await saveCanvas(cid, {
              base_rev: sentBaseRev,
              name: snapName,
              viewport: snapVpPayload,
              nodes: serializeNodes(snapNodes),
              edges: serializeEdges(snapEdges),
              ...(opts?.force && attempt === 0 ? { force: true } : {}),
            });
            lastSavedViewportRef.current = snapVpSig;
            const isContiguousRev =
              Boolean(opts?.force) || res.rev === sentBaseRev + 1 || res.rev === sentBaseRev;
            if (!isContiguousRev) {
              scheduleRemoteSyncRef.current?.({
                cid,
                rev: res.rev,
                op: "put_rev_gap",
                source: "live",
              });
              if (!unmountedRef.current) setSaveState("dirty");
              return false;
            }
            revRef.current = res.rev;
            markGraphSaved(snapName, snapNodes, snapEdges);
            conflictLockRef.current = false;
            const liveFp = persistentGraphFingerprint(
              nameRef.current,
              nodesRef.current,
              edgesRef.current,
            );
            const changedInFlight = liveFp !== snapFp;
            if (!changedInFlight) {
              if (!unmountedRef.current) {
                setCanvasConflict(null);
                setSaveState("saved");
              }
              return true;
            }
            if (!opts?.insideMutation || attempt === maxAttempts - 1) {
              pendingSaveRef.current.graph = true;
              if (!unmountedRef.current) {
                setCanvasConflict(null);
                setSaveState("dirty");
              }
              return !opts?.insideMutation;
            }
          }
          return false;
        } catch (e) {
          if (e instanceof CanvasApiError && e.status === 409) {
            const srv = e.data?.canvas as CanvasProject | undefined;
            if (!opts?.force && srv && Array.isArray(srv.nodes)) {
              const localSnap: CanvasGraphSnapshot = {
                name: nameRef.current,
                nodes: serializeNodes(nodesRef.current),
                edges: serializeEdges(edgesRef.current),
              };
              const serverSnap: CanvasGraphSnapshot = {
                name: srv.name || nameRef.current,
                nodes: srv.nodes || [],
                edges: srv.edges || [],
              };
              const merged = threeWayMerge(lastSavedGraphRef.current, localSnap, serverSnap);
              if (merged.conflicts.length === 0) {
                mutationEpochRef.current += 1;
                const mergedFlowNodes = preserveTransientFlowProps(
                  hydrateFlowNodes(merged.nodes),
                  nodesRef.current,
                );
                const mergedFlowEdges = hydrateFlowEdges(merged.edges);
                revRef.current = srv.rev;
                checkedServerRevRef.current = srv.rev;
                highestSyncStatusRevRef.current = Math.max(highestSyncStatusRevRef.current, srv.rev);
                highestSyncActiveRevRef.current = Math.max(highestSyncActiveRevRef.current, srv.rev);
                lastSavedGraphRef.current = serverSnap;
                lastSavedUserFpRef.current = userEditableGraphFingerprint(
                  serverSnap.name,
                  serverSnap.nodes,
                  serverSnap.edges,
                );
                setProjectName(merged.name);
                nameRef.current = merged.name;
                nodesRef.current = mergedFlowNodes;
                edgesRef.current = mergedFlowEdges;
                setNodes(mergedFlowNodes);
                setEdges(mergedFlowEdges);
                store.setGraphSnapshot(mergedFlowNodes, mergedFlowEdges);
                if (srv.hydrated) store.replaceHydrated(srv.hydrated);

                if (!merged.mergedDiffersFromServer) {
                  markGraphSaved(merged.name, mergedFlowNodes, mergedFlowEdges);
                  conflictLockRef.current = false;
                  if (!unmountedRef.current) {
                    setCanvasConflict(null);
                    setSaveState("saved");
                  }
                  return true;
                }
                // 无语义冲突：用合并结果 + 最新 rev 自动重试 PUT 一次
                if (discardOnUnmountRef.current) return false;
                const retryFp = persistentGraphFingerprint(
                  merged.name,
                  mergedFlowNodes,
                  mergedFlowEdges,
                );
                try {
                  const retryVp = viewportRef.current;
                  const retryVpPayload = {
                    x: Math.round(retryVp.x),
                    y: Math.round(retryVp.y),
                    zoom: Number(retryVp.zoom.toFixed(3)),
                  };
                  const retryBaseRev = srv.rev;
                  const retryRes = await saveCanvas(cid, {
                    base_rev: retryBaseRev,
                    name: merged.name,
                    viewport: retryVpPayload,
                    nodes: merged.nodes,
                    edges: merged.edges,
                  });
                  lastSavedViewportRef.current = JSON.stringify(retryVpPayload);
                  if (retryRes.rev !== retryBaseRev + 1 && retryRes.rev !== retryBaseRev) {
                    scheduleRemoteSyncRef.current?.({
                      cid,
                      rev: retryRes.rev,
                      op: "retry_put_rev_gap",
                      source: "live",
                    });
                    if (!unmountedRef.current) setSaveState("dirty");
                    return false;
                  }
                  revRef.current = retryRes.rev;
                  markGraphSaved(merged.name, mergedFlowNodes, mergedFlowEdges);
                  conflictLockRef.current = false;
                  const liveFp = persistentGraphFingerprint(
                    nameRef.current,
                    nodesRef.current,
                    edgesRef.current,
                  );
                  if (liveFp !== retryFp) {
                    pendingSaveRef.current.graph = true;
                    if (!unmountedRef.current) {
                      setCanvasConflict(null);
                      setSaveState("dirty");
                    }
                    return !opts?.insideMutation;
                  }
                  if (!unmountedRef.current) {
                    setCanvasConflict(null);
                    setSaveState("saved");
                  }
                  return true;
                } catch (retryErr) {
                  if (retryErr instanceof CanvasApiError && retryErr.status === 409) {
                    conflictLockRef.current = true;
                    if (!unmountedRef.current) {
                      setSaveState("conflict");
                      setCanvasConflict({
                        detail: retryErr.message || "画布在保存期间再次更新，你的本地草稿已完整保留",
                        currentRev: retryErr.data?.current_rev,
                        serverCanvas: retryErr.data?.canvas,
                      });
                    }
                    return false;
                  }
                  if (!unmountedRef.current) {
                    setSaveState("dirty");
                    toast(
                      retryErr instanceof Error ? retryErr.message : "画布保存失败，稍后将自动重试",
                    );
                  }
                  return false;
                }
              }
              const conflictTitles = merged.conflicts
                .slice(0, 3)
                .map((id) => {
                  const n = nodesRef.current.find((x) => x.id === id);
                  return n ? defaultNodeDisplayTitle(n) : id;
                })
                .join("、");
              conflictLockRef.current = true;
              if (!unmountedRef.current) {
                setSaveState("conflict");
                setCanvasConflict({
                  detail: conflictTitles
                    ? `节点「${conflictTitles}」在本地与服务端均有修改，请选择保留版本`
                    : e.message || "画布已在其他标签页或 Agent 更新，你的本地草稿已完整保留",
                  currentRev: e.data?.current_rev ?? srv.rev,
                  serverCanvas: srv,
                });
              }
              return false;
            }
            conflictLockRef.current = true;
            if (!unmountedRef.current) {
              setSaveState("conflict");
              setCanvasConflict({
                detail: e.message || "画布已在其他标签页更新，你的本地草稿已完整保留",
                currentRev: e.data?.current_rev,
                serverCanvas: e.data?.canvas,
              });
            }
            return false;
          }
          if (!unmountedRef.current) {
            setSaveState(graphDirty ? "dirty" : "saved");
            if (!isViewportOnly) {
              toast(e instanceof Error ? e.message : "画布保存失败，稍后将自动重试");
            }
          }
          return false;
        } finally {
          mutationEpochRef.current += 1;
          inFlightSavePromiseRef.current = null;
          const queued = pendingSaveRef.current;
          if (
            (queued.graph || queued.viewport) &&
            mutationActiveRef.current === 0 &&
            !conflictLockRef.current &&
            !discardOnUnmountRef.current
          ) {
            const needVp = queued.viewport && !queued.graph;
            pendingSaveRef.current = { graph: false, viewport: false };
            void flushSave({ includeViewportOnly: needVp });
          } else if (!discardOnUnmountRef.current) {
            drainPendingSyncIfIdleRef.current?.();
          }
        }
      })();

      inFlightSavePromiseRef.current = runPut;
      return runPut;
    },
    [cid, markGraphSaved],
  );

  const flushSaveRef = useRef(flushSave);
  flushSaveRef.current = flushSave;

  const runInMutationLane = useCallback(<T,>(fn: () => Promise<T>): Promise<T> => {
    const exec = async (): Promise<T> => {
      mutationActiveRef.current += 1;
      mutationEpochRef.current += 1;
      if (saveTimerRef.current) {
        window.clearTimeout(saveTimerRef.current);
        saveTimerRef.current = null;
      }
      if (viewportTimerRef.current) {
        window.clearTimeout(viewportTimerRef.current);
        viewportTimerRef.current = null;
      }
      if (inFlightSavePromiseRef.current) {
        await inFlightSavePromiseRef.current.catch(() => false);
      }
      try {
        return await fn();
      } finally {
        mutationEpochRef.current += 1;
        mutationActiveRef.current -= 1;
        if (
          mutationActiveRef.current === 0 &&
          !conflictLockRef.current &&
          !discardOnUnmountRef.current
        ) {
          const queued = pendingSaveRef.current;
          const curFp = persistentGraphFingerprint(
            nameRef.current,
            nodesRef.current,
            edgesRef.current,
          );
          const stillDirty = curFp !== lastSavedFpRef.current;
          if (queued.graph || queued.viewport || stillDirty) {
            const needVp = queued.viewport && !queued.graph && !stillDirty;
            pendingSaveRef.current = { graph: false, viewport: false };
            void flushSaveRef.current({ includeViewportOnly: needVp });
          } else {
            drainPendingSyncIfIdleRef.current?.();
          }
        }
      }
    };
    const next = mutationChainRef.current.then(exec, exec);
    mutationChainRef.current = next.then(
      () => undefined,
      () => undefined,
    );
    return next;
  }, []);

  useEffect(() => {
    unmountedRef.current = false;
    void loadProject();
    return () => {
      unmountedRef.current = true;
      if (saveTimerRef.current) {
        window.clearTimeout(saveTimerRef.current);
        saveTimerRef.current = null;
      }
      if (viewportTimerRef.current) {
        window.clearTimeout(viewportTimerRef.current);
        viewportTimerRef.current = null;
      }
      if (focusHighlightTimerRef.current) {
        window.clearTimeout(focusHighlightTimerRef.current);
        focusHighlightTimerRef.current = null;
      }
      if (initializedRef.current && !conflictLockRef.current && !discardOnUnmountRef.current) {
        void flushSaveRef.current({ includeViewportOnly: true });
      }
    };
  }, [loadProject]);

  /* 仅当持久化指纹真实变化时防抖 500ms 保存 */
  useEffect(() => {
    if (!initializedRef.current || conflictLockRef.current) return;
    const fp = persistentGraphFingerprint(projectName, nodes, edges);
    if (fp === lastSavedFpRef.current) return;
    setSaveState("dirty");
    if (saveTimerRef.current) window.clearTimeout(saveTimerRef.current);
    saveTimerRef.current = window.setTimeout(() => {
      saveTimerRef.current = null;
      void flushSave();
    }, 500);
    return () => {
      if (saveTimerRef.current) {
        window.clearTimeout(saveTimerRef.current);
        saveTimerRef.current = null;
      }
    };
  }, [projectName, nodes, edges, flushSave]);

  /* 切走标签页时主动刷盘 */
  useEffect(() => {
    const onVis = () => {
      if (
        document.hidden &&
        initializedRef.current &&
        !conflictLockRef.current &&
        !discardOnUnmountRef.current
      ) {
        void flushSave({ includeViewportOnly: true });
      }
    };
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      if (!initializedRef.current) return;
      const fp = persistentGraphFingerprint(nameRef.current, nodesRef.current, edgesRef.current);
      if (
        conflictLockRef.current ||
        fp !== lastSavedFpRef.current ||
        Boolean(inFlightSavePromiseRef.current)
      ) {
        e.preventDefault();
        e.returnValue = "";
      }
    };
    document.addEventListener("visibilitychange", onVis);
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => {
      document.removeEventListener("visibilitychange", onVis);
      window.removeEventListener("beforeunload", onBeforeUnload);
    };
  }, [flushSave]);

  /* ── 单一画布级轮询器（仅活跃任务存在时 2.5s 轮询；含严格 CAS 校验的 rev 安全变基） ── */
  const pollStatus = useCallback(async () => {
    if (!initializedRef.current || document.hidden || isIntranetOffline()) return;
    const epochAtPollStart = mutationEpochRef.current;
    try {
      const res = await getCanvasStatus(cid);
      if (unmountedRef.current || epochAtPollStart !== mutationEpochRef.current) return;
      let adoptedServerHydrated = false;
      // 严守 CAS：仅当服务端用户可编辑图（排除 job_id/last_task_id 等服务端键）等于上次保存基线时才变基 rev，
      // 若另一标签页确实改动了图结构或提示词，绝不静默覆盖，直接进入非破坏性冲突流程。
      if (
        typeof res.rev === "number" &&
        res.rev > revRef.current &&
        res.rev !== checkedServerRevRef.current &&
        !rebaseInFlightRef.current &&
        !syncInFlightRef.current &&
        !isDraggingRef.current &&
        !isComposingRef.current &&
        mutationActiveRef.current === 0 &&
        !inFlightSavePromiseRef.current &&
        !conflictLockRef.current
      ) {
        rebaseInFlightRef.current = true;
        checkedServerRevRef.current = res.rev;
        try {
          const srv = await getCanvas(cid);
          if (
            unmountedRef.current ||
            epochAtPollStart !== mutationEpochRef.current ||
            mutationActiveRef.current > 0 ||
            Boolean(inFlightSavePromiseRef.current) ||
            isDraggingRef.current ||
            isComposingRef.current ||
            conflictLockRef.current
          ) {
            checkedServerRevRef.current = 0;
          } else {
            const curFp = persistentGraphFingerprint(
              nameRef.current,
              nodesRef.current,
              edgesRef.current,
            );
            const isLocalDirty = curFp !== lastSavedFpRef.current;
            const srvUserFp = userEditableGraphFingerprint(
              srv.name || "",
              srv.nodes || [],
              srv.edges || [],
            );
            if (srvUserFp === lastSavedUserFpRef.current) {
              // 仅服务端后台任务推进了运行元数据（如 batch-generate 波次写 job_id/task_id），安全变基
              revRef.current = srv.rev;
              checkedServerRevRef.current = srv.rev;
              highestSyncStatusRevRef.current = Math.max(highestSyncStatusRevRef.current, srv.rev);
              highestSyncActiveRevRef.current = Math.max(highestSyncActiveRevRef.current, srv.rev);
              lastSavedGraphRef.current = {
                name: srv.name || nameRef.current,
                nodes: srv.nodes || [],
                edges: srv.edges || [],
              };
              const merged = mergeServerOwnedKeysIntoNodes(nodesRef.current, srv.nodes || []);
              if (merged.changed) {
                nodesRef.current = merged.nodes;
                setNodes(merged.nodes);
                store.setGraphSnapshot(merged.nodes, edgesRef.current);
                if (!isLocalDirty) {
                  markGraphSaved(nameRef.current, merged.nodes, edgesRef.current);
                }
              }
            } else if (isLocalDirty) {
              // 尝试 3-way 自动合并：无同节点语义冲突则静默合入，保留本地未保存草稿
              const localSnap: CanvasGraphSnapshot = {
                name: nameRef.current,
                nodes: serializeNodes(nodesRef.current),
                edges: serializeEdges(edgesRef.current),
              };
              const serverSnap: CanvasGraphSnapshot = {
                name: srv.name || nameRef.current,
                nodes: srv.nodes || [],
                edges: srv.edges || [],
              };
              const merged = threeWayMerge(lastSavedGraphRef.current, localSnap, serverSnap);
              if (merged.conflicts.length === 0) {
                const nextNodes = preserveTransientFlowProps(
                  hydrateFlowNodes(merged.nodes),
                  nodesRef.current,
                );
                const nextEdges = hydrateFlowEdges(merged.edges);
                revRef.current = srv.rev;
                checkedServerRevRef.current = srv.rev;
                highestSyncStatusRevRef.current = Math.max(highestSyncStatusRevRef.current, srv.rev);
                highestSyncActiveRevRef.current = Math.max(highestSyncActiveRevRef.current, srv.rev);
                lastSavedGraphRef.current = serverSnap;
                lastSavedUserFpRef.current = srvUserFp;
                setProjectName(merged.name);
                nameRef.current = merged.name;
                nodesRef.current = nextNodes;
                edgesRef.current = nextEdges;
                setNodes(nextNodes);
                setEdges(nextEdges);
                store.setGraphSnapshot(nextNodes, nextEdges);
                if (srv.hydrated) {
                  store.replaceHydrated(srv.hydrated);
                  adoptedServerHydrated = true;
                }
                if (!merged.mergedDiffersFromServer) {
                  markGraphSaved(merged.name, nextNodes, nextEdges);
                  setSaveState("saved");
                } else {
                  lastSavedFpRef.current = JSON.stringify({
                    name: serverSnap.name,
                    nodes: serverSnap.nodes,
                    edges: serverSnap.edges,
                  });
                  setSaveState("dirty");
                }
              } else {
                conflictLockRef.current = true;
                if (!unmountedRef.current) {
                  setSaveState("conflict");
                  setCanvasConflict({
                    detail: "画布已在其他标签页更新，你的本地草稿已完整保留",
                    currentRev: srv.rev,
                    serverCanvas: srv,
                  });
                }
              }
            } else {
              // 本地画布无未保存改动 → 直接采纳服务端最新版本并保留瞬时选中态
              const nextName = srv.name || nameRef.current;
              const nextNodes = preserveTransientFlowProps(
                hydrateFlowNodes(srv.nodes || []),
                nodesRef.current,
              );
              const nextEdges = hydrateFlowEdges(srv.edges || []);
              revRef.current = srv.rev;
              highestSyncStatusRevRef.current = Math.max(highestSyncStatusRevRef.current, srv.rev);
              highestSyncActiveRevRef.current = Math.max(highestSyncActiveRevRef.current, srv.rev);
              setProjectName(nextName);
              nameRef.current = nextName;
              nodesRef.current = nextNodes;
              edgesRef.current = nextEdges;
              setNodes(nextNodes);
              setEdges(nextEdges);
              store.setGraphSnapshot(nextNodes, nextEdges);
              if (srv.hydrated) {
                store.replaceHydrated(srv.hydrated);
                adoptedServerHydrated = true;
              }
              markGraphSaved(nextName, nextNodes, nextEdges);
              setSaveState("saved");
            }
          }
        } catch {
          /* 校验请求失败时允许下周期重试 */
          checkedServerRevRef.current = 0;
        } finally {
          rebaseInFlightRef.current = false;
        }
      }
      if (unmountedRef.current || epochAtPollStart !== mutationEpochRef.current) return;
      const effectiveHydrated = adoptedServerHydrated ? store.getHydratedAll() : res.hydrated;
      if (effectiveHydrated) {
        if (!adoptedServerHydrated) {
          store.replaceHydrated(effectiveHydrated);
        }
        if (!store.hasActiveJobs() && Date.now() >= batchPollingUntilRef.current) {
          setHasActiveJobs(false);
        }
        const curNodes = nodesRef.current;
        const curEdges = edgesRef.current;
        const aspectPatches = new Map<string, AspectRatio>();
        for (const n of curNodes) {
          if (n.type !== "image") continue;
          const h = effectiveHydrated[n.id];
          const info = getNodeAspectInfo(n, h);
          if (info.width > 0 && info.height > 0 && info.exact) {
            for (const e of curEdges) {
              if (e.source !== n.id) continue;
              if (e.targetHandle && e.targetHandle !== "ref" && e.targetHandle !== "first_frame") {
                continue;
              }
              const target = curNodes.find((x) => x.id === e.target);
              if (!target || (target.type !== "image" && target.type !== "video")) continue;
              const siblingIncoming = curEdges.filter(
                (x) =>
                  x.target === target.id &&
                  (!x.targetHandle || x.targetHandle === "ref" || x.targetHandle === "first_frame"),
              );
              if (
                siblingIncoming.length === 1 &&
                normalizeAspect(target.data.aspect as string | undefined) !== info.aspect
              ) {
                aspectPatches.set(target.id, info.aspect);
              }
            }
          }
        }
        if (aspectPatches.size > 0) {
          setNodes((prev) =>
            prev.map((n) => {
              const nextAr = aspectPatches.get(n.id);
              return nextAr ? { ...n, data: { ...n.data, aspect: nextAr } } : n;
            }),
          );
        }
      }
    } catch {
      /* 轮询瞬断静默忽略，下周期自愈 */
    }
  }, [cid, store, setNodes, setEdges, markGraphSaved, syncHistoryCounts]);

  useEffect(() => {
    if (!hasActiveJobs) return;
    let alive = true;
    const tick = () => {
      if (!alive) return;
      void pollStatus();
    };
    const tm = window.setInterval(tick, 2500);
    const onVis = () => {
      if (!document.hidden) tick();
    };
    document.addEventListener("visibilitychange", onVis);
    return () => {
      alive = false;
      window.clearInterval(tm);
      document.removeEventListener("visibilitychange", onVis);
    };
  }, [hasActiveJobs, pollStatus]);

  /* 订阅全站 bus.jobRefreshSeq */
  const seenBusRefreshRef = useRef(busState.jobRefreshSeq);
  useEffect(() => {
    if (seenBusRefreshRef.current === busState.jobRefreshSeq) return;
    seenBusRefreshRef.current = busState.jobRefreshSeq;
    const changedJob = busState.jobRefreshJob;
    if (!changedJob) return;
    const hit = nodesRef.current.some(
      (n) => n.data.job_id === changedJob || store.getHydrated(n.id)?.job_id === changedJob,
    );
    if (hit) void pollStatus();
  }, [busState.jobRefreshSeq, busState.jobRefreshJob, store, pollStatus]);

  /* ── 视口中心坐标计算 ─────────────────────────────────────────────────── */
  const viewportCenterFlow = useCallback(() => {
    const el = wrapperRef.current;
    if (!el) return { x: 160, y: 120 };
    const rect = el.getBoundingClientRect();
    return rfRef.current.screenToFlowPosition({
      x: rect.left + rect.width * 0.5,
      y: rect.top + rect.height * 0.45,
    });
  }, []);

  /* ── 节点增删改、画幅联动与分组 ───────────────────────────────────────── */
  const updateNodeData = useCallback(
    (nodeId: string, patch: Partial<CanvasNodeData>, opts?: { recordUndo?: boolean }) => {
      if (opts?.recordUndo) pushUndoSnapshot();
      setNodes((prev) => {
        const nextNodes = prev.map((n) =>
          n.id === nodeId ? { ...n, data: { ...n.data, ...patch } } : n,
        );
        if (patch.aspect) {
          const targetAspect = normalizeAspect(String(patch.aspect));
          const curEdges = edgesRef.current;
          const downstreamIds = new Set<string>();
          for (const e of curEdges) {
            if (e.source === nodeId) {
              if (e.targetHandle && e.targetHandle !== "ref" && e.targetHandle !== "first_frame") {
                continue;
              }
              const incoming = curEdges.filter(
                (x) =>
                  x.target === e.target &&
                  (!x.targetHandle || x.targetHandle === "ref" || x.targetHandle === "first_frame"),
              );
              if (incoming.length === 1) downstreamIds.add(e.target);
            }
          }
          if (downstreamIds.size > 0) {
            return nextNodes.map((n) =>
              downstreamIds.has(n.id) && (n.type === "video" || n.type === "image")
                ? { ...n, data: { ...n.data, aspect: targetAspect } }
                : n,
            );
          }
        }
        return nextNodes;
      });
    },
    [pushUndoSnapshot, setNodes],
  );

  const switchVideoModel = useCallback(
    (nodeId: string, nextModel: string) => {
      const normalized = normalizeVideoModel(nextModel);
      const nextIsH3 = isH3Model(normalized);
      const dropEdges = edgesRef.current.filter(
        (e) =>
          e.target === nodeId &&
          (e.targetHandle === "first_frame" || e.targetHandle === "audio_ref"),
      );
      pushUndoSnapshot();
      setNodes((prev) =>
        prev.map((n) =>
          n.id === nodeId ? { ...n, data: { ...n.data, model: normalized } } : n,
        ),
      );
      if (!nextIsH3 && dropEdges.length > 0) {
        const dropIds = new Set(dropEdges.map((e) => e.id));
        setEdges((prev) => prev.filter((e) => !dropIds.has(e.id)));
        toast("Seedance 模型不支持严格首帧锁帧与音频驱动，已自动断开相关连线");
      }
    },
    [pushUndoSnapshot, setNodes, setEdges],
  );

  const switchAudioMode = useCallback(
    (nodeId: string, nextMode: AudioNodeMode) => {
      const dropEdges =
        nextMode !== "bgm_generate"
          ? edgesRef.current.filter(
              (e) => e.target === nodeId && e.targetHandle === "audio_ref",
            )
          : [];
      pushUndoSnapshot();
      setNodes((prev) =>
        prev.map((n) => {
          if (n.id !== nodeId) return n;
          const leavingLibraryForUpload =
            nextMode === "upload" &&
            (n.data.audio_mode === "bgm_library" || Boolean(n.data.bgm_id));
          return {
            ...n,
            data: {
              ...n.data,
              audio_mode: nextMode,
              ...(leavingLibraryForUpload
                ? {
                    bgm_id: undefined,
                    bgm_name: undefined,
                    bgm_artist: undefined,
                    bgm_mood: undefined,
                    remote_url: undefined,
                    audio_file: undefined,
                    audio_duration: undefined,
                    audio_sha256: undefined,
                  }
                : {}),
            },
          };
        }),
      );
      if (dropEdges.length > 0) {
        const dropIds = new Set(dropEdges.map((e) => e.id));
        setEdges((prev) => prev.filter((e) => !dropIds.has(e.id)));
        toast("当前音频模式不使用参考音频，已自动断开音频参考连线");
      }
    },
    [pushUndoSnapshot, setNodes, setEdges],
  );

  const spawnBlankVideo = useCallback(
    (pos?: { x: number; y: number }, init?: Partial<CanvasNodeData>) => {
      pushUndoSnapshot();
      const base = pos || viewportCenterFlow();
      const free = findFreePosition(base.x - 162, base.y - 175, 324, 360, nodesRef.current);
      const id = newNodeId("vid");
      const count = nodesRef.current.filter((n) => n.type === "video").length + 1;
      const node: CanvasFlowNode = {
        id,
        type: "video",
        position: free,
        selected: true,
        data: {
          title: `镜头 S${String(count).padStart(2, "0")}`,
          shot_code: `S${String(count).padStart(2, "0")}`,
          model: "h3",
          aspect: "9:16",
          duration: 5,
          draft_prompt: "",
          ...init,
        },
      };
      setNodes((prev) => [
        ...prev.map((n) => (n.selected ? { ...n, selected: false } : n)),
        node,
      ]);
      return id;
    },
    [pushUndoSnapshot, viewportCenterFlow, setNodes],
  );

  const spawnBlankImage = useCallback(
    (pos?: { x: number; y: number }, init?: Partial<CanvasNodeData>) => {
      pushUndoSnapshot();
      const base = pos || viewportCenterFlow();
      const free = findFreePosition(base.x - 144, base.y - 155, 288, 310, nodesRef.current);
      const id = newNodeId("img");
      const node: CanvasFlowNode = {
        id,
        type: "image",
        position: free,
        selected: true,
        data: {
          title: `图片 ${nodesRef.current.filter((n) => n.type === "image").length + 1}`,
          origin: "generate",
          image_role: "storyboard",
          model: "qwen-image-2.1",
          aspect: "9:16",
          draft_prompt: "",
          ...init,
        },
      };
      setNodes((prev) => [
        ...prev.map((n) => (n.selected ? { ...n, selected: false } : n)),
        node,
      ]);
      return id;
    },
    [pushUndoSnapshot, viewportCenterFlow, setNodes],
  );

  const spawnBlankAudio = useCallback(
    (pos?: { x: number; y: number }, init?: Partial<CanvasNodeData>) => {
      pushUndoSnapshot();
      const base = pos || viewportCenterFlow();
      const free = findFreePosition(base.x - 148, base.y - 120, 296, 240, nodesRef.current);
      const id = newNodeId("aud");
      const node: CanvasFlowNode = {
        id,
        type: "audio",
        position: free,
        selected: true,
        data: {
          title: `音频 ${nodesRef.current.filter((n) => n.type === "audio").length + 1}`,
          audio_mode: "bgm_generate",
          music_model: "acestep",
          instrumental: true,
          duration: 30,
          draft_prompt: "",
          ...init,
        },
      };
      setNodes((prev) => [
        ...prev.map((n) => (n.selected ? { ...n, selected: false } : n)),
        node,
      ]);
      return id;
    },
    [pushUndoSnapshot, viewportCenterFlow, setNodes],
  );

  const spawnSmartFilm = useCallback(
    (pos?: { x: number; y: number }, init?: Partial<CanvasNodeData>) => {
      pushUndoSnapshot();
      const base = pos || viewportCenterFlow();
      const free = findFreePosition(base.x - 224, base.y - 240, 448, 500, nodesRef.current);
      const id = newNodeId("sfilm");
      const count = nodesRef.current.filter((n) => n.type === "smart_film").length + 1;
      const node: CanvasFlowNode = {
        id,
        type: "smart_film",
        position: free,
        selected: true,
        data: {
          title: count === 1 ? "智能成片" : `智能成片 ${count}`,
          film_aspect: "9:16",
          transition: "",
          subtitles_enabled: false,
          subtitle_style: "stroke_shadow",
          keep_source_audio: true,
          bgm_level_dbfs: -28,
          trim_breath: false,
          shot_order: [],
          muted_shots: [],
          ...init,
        },
      };
      setNodes((prev) => [
        ...prev.map((n) => (n.selected ? { ...n, selected: false } : n)),
        node,
      ]);
      return id;
    },
    [pushUndoSnapshot, viewportCenterFlow, setNodes],
  );

  const spawnBlankSection = useCallback(
    (pos?: { x: number; y: number }, kind: SectionKind = "shots") => {
      pushUndoSnapshot();
      const base = pos || viewportCenterFlow();
      const preset = SECTION_PRESETS.find((p) => p.kind === kind) || SECTION_PRESETS[3];
      const id = newNodeId("sec");
      const node: CanvasFlowNode = {
        id,
        type: "section",
        position: { x: Math.round(base.x - 230), y: Math.round(base.y - 180) },
        zIndex: -10,
        style: { width: 480, height: 360 },
        selected: true,
        data: {
          title: preset.title,
          section_kind: preset.kind,
          tint: preset.tint,
          collapsed: false,
          expanded_width: 480,
          expanded_height: 360,
        },
      };
      // 父分区节点必须严格置于数组前部（React Flow v12 parentId 不变量）
      setNodes((prev) =>
        sortNodesParentsFirst([
          node,
          ...prev.map((n) => (n.selected ? { ...n, selected: false } : n)),
        ]),
      );
      return id;
    },
    [pushUndoSnapshot, viewportCenterFlow, setNodes],
  );

  /** ⌘G 打组：将选中节点包进分区框，并严格完成 absPos -> parentId 相对坐标换算 */
  const groupSelection = useCallback(() => {
    const curNodes = nodesRef.current;
    const selectedKids = curNodes.filter((n) => n.selected && n.type !== "section");
    if (selectedKids.length === 0) {
      toast("请先框选至少 1 个节点再打组为分区");
      return;
    }
    pushUndoSnapshot();

    const absMap = new Map<string, { x: number; y: number; w: number; h: number }>();
    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    for (const k of selectedKids) {
      const abs = getAbsPos(k, curNodes);
      const box = estimateNodeBox(k);
      absMap.set(k.id, { x: abs.x, y: abs.y, w: box.w, h: box.h });
      minX = Math.min(minX, abs.x);
      minY = Math.min(minY, abs.y);
      maxX = Math.max(maxX, abs.x + box.w);
      maxY = Math.max(maxY, abs.y + box.h);
    }

    const padX = 28;
    const headerH = 58;
    const padBottom = 28;
    const secX = Math.round(minX - padX);
    const secY = Math.round(minY - headerH);
    const secW = Math.max(360, Math.round(maxX - minX + padX * 2));
    const secH = Math.max(220, Math.round(maxY - minY + headerH + padBottom));

    // 自动推断最贴合的分区预设
    let inferredKind: SectionKind = "custom";
    if (selectedKids.every((k) => k.type === "video" || k.type === "imported_film")) {
      inferredKind = "shots";
    } else if (selectedKids.every((k) => k.type === "audio")) {
      inferredKind = "audio";
    } else if (selectedKids.every((k) => k.type === "smart_film")) {
      inferredKind = "film";
    } else if (selectedKids.every((k) => k.type === "image")) {
      if (selectedKids.some((k) => k.data.image_role === "character")) inferredKind = "character";
      else if (selectedKids.some((k) => k.data.image_role === "scene")) inferredKind = "scene";
      else inferredKind = "storyboard";
    }
    const preset = SECTION_PRESETS.find((p) => p.kind === inferredKind) || SECTION_PRESETS[6];
    const secId = newNodeId("sec");
    const sectionNode: CanvasFlowNode = {
      id: secId,
      type: "section",
      position: { x: secX, y: secY },
      zIndex: -10,
      style: { width: secW, height: secH },
      selected: true,
      data: {
        title: preset.title,
        section_kind: preset.kind,
        tint: preset.tint,
        collapsed: false,
        expanded_width: secW,
        expanded_height: secH,
      },
    };

    const kidIds = new Set(selectedKids.map((k) => k.id));
    setNodes((prev) => {
      const updated = prev.map((n) => {
        if (!kidIds.has(n.id)) return n.selected ? { ...n, selected: false } : n;
        const abs = absMap.get(n.id)!;
        return {
          ...n,
          parentId: secId,
          hidden: false,
          selected: false,
          position: {
            x: Math.round(abs.x - secX),
            y: Math.round(abs.y - secY),
          },
        };
      });
      return sortNodesParentsFirst([sectionNode, ...updated]);
    });
    toast(`已将 ${selectedKids.length} 个节点归入「${preset.title}」`);
  }, [pushUndoSnapshot, getAbsPos, setNodes]);

  /** ⇧⌘G 解组：还原全部子节点到画布绝对坐标，并移除分区框 */
  const ungroupSection = useCallback(
    (sectionId: string) => {
      const curNodes = nodesRef.current;
      const sec = curNodes.find((n) => n.id === sectionId && n.type === "section");
      if (!sec) return;
      pushUndoSnapshot();
      setNodes((prev) => {
        const next: CanvasFlowNode[] = [];
        for (const n of prev) {
          if (n.id === sectionId) continue;
          if (n.parentId === sectionId) {
            const abs = getAbsPos(n, prev);
            const clone: CanvasFlowNode = {
              ...n,
              position: { x: Math.round(abs.x), y: Math.round(abs.y) },
              hidden: false,
            };
            delete clone.parentId;
            next.push(clone);
          } else {
            next.push(n);
          }
        }
        return sortNodesParentsFirst(next);
      });
      toast("已解散分区并保留全部节点");
    },
    [pushUndoSnapshot, getAbsPos, setNodes],
  );

  const toggleSectionCollapse = useCallback(
    (sectionId: string) => {
      pushUndoSnapshot();
      setNodes((prev) => {
        const sec = prev.find((n) => n.id === sectionId && n.type === "section");
        if (!sec) return prev;
        const nextCollapsed = !Boolean(sec.data.collapsed);
        const curW =
          typeof sec.style?.width === "number"
            ? sec.style.width
            : sec.measured?.width || 460;
        const curH =
          typeof sec.style?.height === "number"
            ? sec.style.height
            : sec.measured?.height || 360;
        const restoreW = Number(sec.data.expanded_width) || 460;
        const restoreH = Number(sec.data.expanded_height) || 360;

        return prev.map((n) => {
          if (n.id === sectionId) {
            return {
              ...n,
              data: {
                ...n.data,
                collapsed: nextCollapsed,
                ...(nextCollapsed ? { expanded_width: curW, expanded_height: curH } : {}),
              },
              style: nextCollapsed
                ? { width: SECTION_COLLAPSED_W, height: SECTION_COLLAPSED_H }
                : {
                    width: Math.max(SECTION_MIN_W, restoreW),
                    height: Math.max(SECTION_MIN_H, restoreH),
                  },
            };
          }
          if (n.parentId === sectionId) {
            return { ...n, hidden: nextCollapsed, selected: false };
          }
          return n;
        });
      });
    },
    [pushUndoSnapshot, setNodes],
  );

  /* ── 零依赖一键排版（⇧⌘L）与对齐整理 ─────────────────────────────────── */
  const handleAutoLayout = useCallback(() => {
    if (nodesRef.current.length === 0) return;
    pushUndoSnapshot();
    const laidOut = computeAutoLayout(nodesRef.current, edgesRef.current);
    setNodes(laidOut);
    requestAnimationFrame(() => {
      void rfRef.current.fitView({ padding: 0.14, maxZoom: 1, duration: 280 });
    });
    toast("已完成拓扑泳道与分区自动排版");
  }, [pushUndoSnapshot, setNodes]);

  const handleAlignSelection = useCallback(
    (kind: AlignKind) => {
      const selIds = nodesRef.current.filter((n) => n.selected && n.type !== "section").map((n) => n.id);
      if (selIds.length < 2) return;
      pushUndoSnapshot();
      setNodes((prev) => alignAndDistributeNodes(prev, selIds, kind));
    },
    [pushUndoSnapshot, setNodes],
  );

  const handleBatchParamUpdate = useCallback(
    (patch: { aspect?: AspectRatio; duration?: number; model?: VideoModel }) => {
      const selIds = new Set(
        nodesRef.current.filter((n) => n.selected && n.type !== "section").map((n) => n.id),
      );
      if (selIds.size === 0) return;
      pushUndoSnapshot();
      setNodes((prev) =>
        prev.map((n) => {
          if (!selIds.has(n.id)) return n;
          const nextData: CanvasNodeData = { ...n.data };
          if (patch.aspect && (n.type === "video" || n.type === "image")) {
            nextData.aspect = patch.aspect;
          }
          if (patch.duration && n.type === "video") {
            nextData.duration = patch.duration;
          }
          if (patch.model && n.type === "video") {
            nextData.model = patch.model;
          }
          return { ...n, data: nextData };
        }),
      );
      const videoSelIds = new Set(
        nodesRef.current.filter((n) => n.selected && n.type === "video").map((n) => n.id),
      );
      let droppedCount = 0;
      if (patch.model && !isH3Model(patch.model) && videoSelIds.size > 0) {
        const incompatible = edgesRef.current.filter(
          (e) =>
            videoSelIds.has(e.target) &&
            (e.targetHandle === "first_frame" || e.targetHandle === "audio_ref"),
        );
        droppedCount = incompatible.length;
        if (droppedCount > 0) {
          const dropIds = new Set(incompatible.map((e) => e.id));
          setEdges((prev) => prev.filter((e) => !dropIds.has(e.id)));
        }
      }
      toast(
        droppedCount > 0
          ? `已批量切换模型，并自动断开 ${droppedCount} 条 Seedance 不支持的首帧/音频参考连线`
          : `已批量更新 ${selIds.size} 个节点参数`,
      );
    },
    [pushUndoSnapshot, setNodes, setEdges],
  );

  /* ── 一键连入智能成片（多选视频/音频 -> 现有或新建 SmartFilmNode） ────── */
  const wireNodesToSmartFilm = useCallback(
    (nodeIds: string[]) => {
      const curNodes = nodesRef.current;
      const curEdges = edgesRef.current;
      const targetSet = new Set(nodeIds);
      const videoNodes = sortNodesForTimeline(
        curNodes.filter(
          (n) => targetSet.has(n.id) && (n.type === "video" || n.type === "imported_film"),
        ),
        curNodes,
      );
      const audioNodes = curNodes.filter((n) => targetSet.has(n.id) && n.type === "audio");
      if (videoNodes.length === 0 && audioNodes.length === 0) {
        toast("请至少选择 1 个视频或音频节点");
        return;
      }

      pushUndoSnapshot();
      let filmNode = curNodes.find((n) => n.type === "smart_film");
      let createdFilm: CanvasFlowNode | null = null;
      if (!filmNode) {
        const anchorSources = videoNodes.length > 0 ? videoNodes : audioNodes;
        let maxX = -Infinity;
        let sumY = 0;
        for (const s of anchorSources) {
          const abs = getAbsPos(s, curNodes);
          const box = estimateNodeBox(s);
          maxX = Math.max(maxX, abs.x + box.w);
          sumY += abs.y;
        }
        const free = findFreePosition(
          maxX + 120,
          Math.round(sumY / anchorSources.length),
          448,
          500,
          curNodes,
        );
        const leadAspect = normalizeAspect(videoNodes[0]?.data.aspect as string | undefined);
        createdFilm = {
          id: newNodeId("sfilm"),
          type: "smart_film",
          position: free,
          selected: true,
          data: {
            title: "智能成片",
            film_aspect: leadAspect === "16:9" ? "16:9" : "9:16",
            transition: "",
            subtitles_enabled: false,
            subtitle_style: "stroke_shadow",
            keep_source_audio: true,
            bgm_level_dbfs: -28,
            trim_breath: false,
            shot_order: [],
            muted_shots: [],
          },
        };
        filmNode = createdFilm;
      }

      const filmId = filmNode.id;
      const addedEdges: CanvasFlowEdge[] = [];
      const existingOrder = Array.isArray(filmNode.data.shot_order)
        ? [...filmNode.data.shot_order]
        : [];
      const orderSet = new Set(existingOrder);

      let existingShotCount = curEdges.filter(
        (e) => e.target === filmId && e.targetHandle === "shots",
      ).length;
      let existingBgmCount = curEdges.filter(
        (e) => e.target === filmId && e.targetHandle === "bgm",
      ).length;
      let skippedShots = 0;
      let skippedBgm = 0;
      let skippedVo = 0;
      let assignedVo = false;

      for (const v of videoNodes) {
        const dup = curEdges.some(
          (e) => e.source === v.id && e.target === filmId && e.targetHandle === "shots",
        );
        if (!dup) {
          if (existingShotCount >= 64) {
            skippedShots += 1;
            continue;
          }
          existingShotCount += 1;
          addedEdges.push({
            id: newNodeId("e"),
            type: "semantic",
            source: v.id,
            target: filmId,
            sourceHandle: "out",
            targetHandle: "shots",
          });
        }
        if (!orderSet.has(v.id)) {
          orderSet.add(v.id);
          existingOrder.push(v.id);
        }
      }

      for (const a of audioNodes) {
        const handle = a.data.audio_mode === "tts" ? "vo" : "bgm";
        if (handle === "vo") {
          if (assignedVo) {
            skippedVo += 1;
            continue;
          }
          assignedVo = true;
          const dup = curEdges.some(
            (e) => e.source === a.id && e.target === filmId && e.targetHandle === "vo",
          );
          if (!dup) {
            addedEdges.push({
              id: newNodeId("e"),
              type: "semantic",
              source: a.id,
              target: filmId,
              sourceHandle: "out",
              targetHandle: "vo",
            });
          }
          continue;
        }
        const dup = curEdges.some(
          (e) => e.source === a.id && e.target === filmId && e.targetHandle === "bgm",
        );
        if (!dup) {
          if (existingBgmCount >= 4) {
            skippedBgm += 1;
            continue;
          }
          existingBgmCount += 1;
          addedEdges.push({
            id: newNodeId("e"),
            type: "semantic",
            source: a.id,
            target: filmId,
            sourceHandle: "out",
            targetHandle: "bgm",
          });
        }
      }

      setNodes((prev) => {
        if (createdFilm) {
          createdFilm.data.shot_order = existingOrder;
          return [
            ...prev.map((n) => (n.selected ? { ...n, selected: false } : n)),
            createdFilm,
          ];
        }
        return prev.map((n) =>
          n.id === filmId ? { ...n, data: { ...n.data, shot_order: existingOrder } } : n,
        );
      });
      if (addedEdges.length > 0) {
        setEdges((prev) => {
          const hasNewVo = addedEdges.some((e) => e.targetHandle === "vo");
          const base = hasNewVo
            ? prev.filter((e) => !(e.target === filmId && e.targetHandle === "vo"))
            : prev;
          return [...base, ...addedEdges];
        });
      }
      const limitNotes: string[] = [];
      if (skippedShots > 0) limitNotes.push(`超出 64 镜头上限跳过 ${skippedShots} 个`);
      if (skippedBgm > 0) limitNotes.push(`超出 4 条配乐上限跳过 ${skippedBgm} 条`);
      if (skippedVo > 0) limitNotes.push(`旁白总轨仅限 1 条已跳过 ${skippedVo} 条`);
      const suffix = limitNotes.length > 0 ? `（${limitNotes.join("，")}）` : "";
      const addedVideoCount = addedEdges.filter((e) => e.targetHandle === "shots").length;
      const addedAudioCount = addedEdges.filter(
        (e) => e.targetHandle === "bgm" || e.targetHandle === "vo",
      ).length;
      toast(
        createdFilm
          ? `已创建智能成片并连入 ${addedVideoCount} 个分镜${addedAudioCount ? `与 ${addedAudioCount} 条音频` : ""}${suffix}`
          : addedEdges.length > 0
            ? `已连入智能成片（新增 ${addedEdges.length} 条连线）${suffix}`
            : limitNotes.length > 0
              ? `未新增连线：${limitNotes.join("，")}`
              : "所选节点均已连入智能成片",
      );
    },
    [pushUndoSnapshot, getAbsPos, setNodes, setEdges],
  );

  /* ── 图片与音频上传（桌面拖放 / 文件选择器） ──────────────────────────── */
  const uploadImagesAt = useCallback(
    async (files: File[], originFlowPos?: { x: number; y: number }) => {
      const images = files.filter((f) => f.type.startsWith("image/"));
      if (images.length === 0) return;
      const base = originFlowPos || viewportCenterFlow();
      let offset = 0;
      let nonExactCount = 0;
      for (const file of images) {
        try {
          const res = await uploadCanvasImage(cid, file);
          pushUndoSnapshot();
          const cls = classifyAspectRatio(res.width, res.height);
          if (!cls.exact) nonExactCount += 1;
          const free = findFreePosition(
            base.x - 144 + offset * 36,
            base.y - 155 + offset * 28,
            288,
            310,
            nodesRef.current,
          );
          const id = newNodeId("img");
          const cleanName = (file.name || "").replace(/\.[^.]+$/, "").trim() || "参考图";
          const node: CanvasFlowNode = {
            id,
            type: "image",
            position: free,
            data: {
              title: cleanName.slice(0, 28),
              origin: "upload",
              image_role: "character",
              asset_file: res.file,
              asset_sha256: res.sha256,
              width: res.width,
              height: res.height,
              aspect: cls.label,
            },
          };
          setNodes((prev) => [...prev, node]);
          offset += 1;
        } catch (e) {
          toast(e instanceof Error ? e.message : `上传「${file.name}」失败`);
        }
      }
      if (offset > 0) {
        if (nonExactCount > 0) {
          toast("图片已上传（存在非标准画幅，可在卡片上点「裁为标准比例」后再连线）");
        } else {
          toast(offset > 1 ? `已添加 ${offset} 张参考图` : "已添加参考图到画布");
        }
      }
    },
    [cid, viewportCenterFlow, pushUndoSnapshot, setNodes],
  );

  const uploadAudioFilesAt = useCallback(
    async (files: File[], originFlowPos?: { x: number; y: number }) => {
      const audios = files.filter(
        (f) => f.type.startsWith("audio/") || /\.(mp3|wav|m4a|ogg|flac)$/i.test(f.name || ""),
      );
      if (audios.length === 0) return;
      const base = originFlowPos || viewportCenterFlow();
      let offset = 0;
      for (const file of audios) {
        try {
          const res = await uploadCanvasAudio(cid, file);
          pushUndoSnapshot();
          const free = findFreePosition(
            base.x - 148 + offset * 36,
            base.y - 120 + offset * 28,
            296,
            240,
            nodesRef.current,
          );
          const id = newNodeId("aud");
          const cleanName = (file.name || "").replace(/\.[^.]+$/, "").trim() || "本地音频";
          const node: CanvasFlowNode = {
            id,
            type: "audio",
            position: free,
            data: {
              title: cleanName.slice(0, 28),
              audio_mode: "upload",
              audio_file: res.file,
              audio_sha256: res.sha256,
              remote_url: res.remote_url || null,
              audio_duration: res.duration ?? null,
            },
          };
          setNodes((prev) => [...prev, node]);
          offset += 1;
        } catch (e) {
          toast(e instanceof Error ? e.message : `上传音频「${file.name}」失败`);
        }
      }
      if (offset > 0) toast(offset > 1 ? `已上传 ${offset} 条音频` : "已添加音频节点到画布");
    },
    [cid, viewportCenterFlow, pushUndoSnapshot, setNodes],
  );

  const uploadAudioForNode = useCallback(
    async (nodeId: string, file: File) => {
      store.setBusy(nodeId, "uploading");
      try {
        const res = await uploadCanvasAudio(cid, file);
        pushUndoSnapshot();
        setNodes((prev) =>
          prev.map((n) =>
            n.id === nodeId
              ? {
                  ...n,
                  data: {
                    ...n.data,
                    audio_mode: "upload",
                    bgm_id: undefined,
                    bgm_name: undefined,
                    bgm_artist: undefined,
                    bgm_mood: undefined,
                    audio_file: res.file,
                    audio_sha256: res.sha256,
                    remote_url: res.remote_url || null,
                    audio_duration: res.duration ?? null,
                    title: n.data.title || (file.name || "").replace(/\.[^.]+$/, "").slice(0, 28),
                  },
                }
              : n,
          ),
        );
        setEdges((prev) =>
          prev.filter((e) => !(e.target === nodeId && e.targetHandle === "audio_ref")),
        );
        toast(
          res.remote_url
            ? "音频已上传并同步云端，可直接连入智能成片"
            : "音频已上传到本地（未同步云端，暂不可用于远程成片 BGM）",
        );
      } catch (e) {
        toast(e instanceof Error ? e.message : "上传音频失败");
      } finally {
        store.setBusy(nodeId, null);
      }
    },
    [cid, store, pushUndoSnapshot, setNodes, setEdges],
  );

  const replaceNodeImage = useCallback(
    async (nodeId: string, file: File) => {
      store.setBusy(nodeId, "uploading");
      try {
        const res = await uploadCanvasImage(cid, file);
        const cls = classifyAspectRatio(res.width, res.height);
        pushUndoSnapshot();
        setNodes((prev) => {
          const next = prev.map((n) =>
            n.id === nodeId
              ? {
                  ...n,
                  data: {
                    ...n.data,
                    asset_file: res.file,
                    asset_sha256: res.sha256,
                    provenance: undefined,
                    width: res.width,
                    height: res.height,
                    aspect: cls.label,
                  },
                }
              : n,
          );
          if (!cls.exact) return next;
          const downstream = new Set<string>();
          for (const e of edgesRef.current) {
            if (
              e.source === nodeId &&
              (!e.targetHandle || e.targetHandle === "ref" || e.targetHandle === "first_frame") &&
              edgesRef.current.filter(
                (x) =>
                  x.target === e.target &&
                  (!x.targetHandle || x.targetHandle === "ref" || x.targetHandle === "first_frame"),
              ).length === 1
            ) {
              downstream.add(e.target);
            }
          }
          return downstream.size > 0
            ? next.map((n) =>
                downstream.has(n.id) && (n.type === "video" || n.type === "image")
                  ? { ...n, data: { ...n.data, aspect: cls.label } }
                  : n,
              )
            : next;
        });
        toast(
          cls.exact
            ? `已替换图片（${res.width}×${res.height} · ${cls.label}）`
            : `已替换图片（${res.width}×${res.height} 非标准画幅），可在卡片内裁切对齐`,
        );
      } catch (e) {
        toast(e instanceof Error ? e.message : "替换图片失败");
      } finally {
        store.setBusy(nodeId, null);
      }
    },
    [cid, store, pushUndoSnapshot, setNodes],
  );

  const cropNodeImage = useCallback(
    async (nodeId: string, targetAspect: AspectRatio) => {
      const node = nodesRef.current.find((n) => n.id === nodeId);
      if (!node) return;
      const file = getNodeImageFile(node, store.getHydrated(nodeId));
      if (!file) {
        toast("当前节点没有可裁剪的图片");
        return;
      }
      store.setBusy(nodeId, "cropping");
      try {
        const cropped = await centerCropImageToAspect(mediaUrl(file), targetAspect);
        const res = await uploadCanvasImage(cid, cropped.file);
        pushUndoSnapshot();
        setNodes((prev) => {
          const next = prev.map((n) =>
            n.id === nodeId
              ? {
                  ...n,
                  data: {
                    ...n.data,
                    asset_file: res.file,
                    asset_sha256: res.sha256,
                    width: res.width,
                    height: res.height,
                    aspect: targetAspect,
                  },
                }
              : n,
          );
          const downstream = new Set<string>();
          for (const e of edgesRef.current) {
            if (
              e.source === nodeId &&
              (!e.targetHandle || e.targetHandle === "ref" || e.targetHandle === "first_frame") &&
              edgesRef.current.filter(
                (x) =>
                  x.target === e.target &&
                  (!x.targetHandle || x.targetHandle === "ref" || x.targetHandle === "first_frame"),
              ).length === 1
            ) {
              downstream.add(e.target);
            }
          }
          return downstream.size > 0
            ? next.map((n) =>
                downstream.has(n.id) && (n.type === "video" || n.type === "image")
                  ? { ...n, data: { ...n.data, aspect: targetAspect } }
                  : n,
              )
            : next;
        });
        toast(`已居中裁切为 ${targetAspect}（${res.width}×${res.height}）`);
      } catch (e) {
        toast(e instanceof Error ? e.message : "裁剪图片失败");
      } finally {
        store.setBusy(nodeId, null);
      }
    },
    [cid, store, pushUndoSnapshot, setNodes],
  );

  /* ── 资产库选择回调（人设 / BGM / 商品） ──────────────────────────────── */
  const handleLibrarySelect = useCallback(
    (sel: LibraryPickSelection) => {
      pushUndoSnapshot();
      const center = viewportCenterFlow();

      if (sel.kind === "persona" && sel.persona) {
        const { item, file, viewLabel } = sel.persona;
        const patch: Partial<CanvasNodeData> = {
          title: `${item.name || item.id} · ${viewLabel}`.slice(0, 28),
          origin: "upload",
          image_role: "character",
          persona_id: item.id,
          asset_file: file,
          asset_sha256: undefined,
          provenance: undefined,
          width: undefined,
          height: undefined,
          aspect: "9:16",
        };
        if (sel.targetNodeId) {
          setNodes((prev) =>
            prev.map((n) => (n.id === sel.targetNodeId ? { ...n, data: { ...n.data, ...patch } } : n)),
          );
          toast(`已应用人设「${item.name || item.id}」`);
        } else {
          const free = findFreePosition(center.x - 144, center.y - 155, 288, 310, nodesRef.current);
          setNodes((prev) => [
            ...prev,
            { id: newNodeId("img"), type: "image", position: free, selected: true, data: patch },
          ]);
          toast(`已从人设库添加「${item.name || item.id}」`);
        }
        return;
      }

      if (sel.kind === "bgm" && sel.bgm) {
        const b = sel.bgm;
        const patch: Partial<CanvasNodeData> = {
          title: (b.name || b.id).slice(0, 28),
          audio_mode: "bgm_library",
          bgm_id: b.id,
          bgm_name: b.name,
          bgm_artist: b.artist || null,
          bgm_mood: b.mood || null,
          remote_url: b.remote_url || null,
          audio_file: b.file || undefined,
          audio_sha256: undefined,
          audio_duration: b.duration ?? null,
        };
        if (sel.targetNodeId) {
          setNodes((prev) =>
            prev.map((n) => (n.id === sel.targetNodeId ? { ...n, data: { ...n.data, ...patch } } : n)),
          );
          setEdges((prev) =>
            prev.filter((e) => !(e.target === sel.targetNodeId && e.targetHandle === "audio_ref")),
          );
          toast(`已选用 BGM「${b.name || b.id}」`);
        } else {
          const free = findFreePosition(center.x - 148, center.y - 120, 296, 240, nodesRef.current);
          setNodes((prev) => [
            ...prev,
            { id: newNodeId("aud"), type: "audio", position: free, selected: true, data: patch },
          ]);
          toast(`已从 BGM 库添加「${b.name || b.id}」`);
        }
        return;
      }

      if (sel.kind === "prod" && sel.prod) {
        const pr = sel.prod;
        const patch: Partial<CanvasNodeData> = {
          title: (pr.name || pr.id).slice(0, 28),
          origin: "upload",
          image_role: "prop",
          asset_file: pr.cover_file || undefined,
          asset_sha256: undefined,
          provenance: undefined,
          width: undefined,
          height: undefined,
          aspect: "9:16",
        };
        if (sel.targetNodeId) {
          setNodes((prev) =>
            prev.map((n) => (n.id === sel.targetNodeId ? { ...n, data: { ...n.data, ...patch } } : n)),
          );
          toast(`已应用商品图「${pr.name}」`);
        } else {
          const free = findFreePosition(center.x - 144, center.y - 155, 288, 310, nodesRef.current);
          setNodes((prev) => [
            ...prev,
            { id: newNodeId("img"), type: "image", position: free, selected: true, data: patch },
          ]);
          toast(`已从商品库添加「${pr.name}」`);
        }
      }
    },
    [pushUndoSnapshot, viewportCenterFlow, setNodes, setEdges],
  );

  /* ── 工单单卡带入 & 多镜头工单拆解展开为完整画布管线 ────────────────────── */
  const handleImportJobRef = useCallback(
    async (refStr: string, originFlowPos?: { x: number; y: number }) => {
      const res = await importCanvasJob(cid, refStr);
      pushUndoSnapshot();
      const base = originFlowPos || viewportCenterFlow();
      const free = findFreePosition(base.x - 162, base.y - 180, 324, 360, nodesRef.current);
      const id = newNodeId("film");
      const firstVer = res.hydrated?.versions?.[0];
      const firstTake = res.hydrated?.takes?.find((t) => t.active) || res.hydrated?.takes?.[0];
      const node: CanvasFlowNode = {
        id,
        type: "imported_film",
        position: free,
        data: {
          title: res.title || res.job_id,
          job_id: res.job_id,
          aspect: normalizeAspect(
            res.aspect,
            firstVer?.width || firstTake?.width,
            firstVer?.height || firstTake?.height,
          ),
          pinned_version_key: firstVer?.key,
          pinned_run: firstVer?.run,
          pinned_take_id: !firstVer ? firstTake?.tid : undefined,
          slot_id: !firstVer ? firstTake?.slot : undefined,
          prefer_clean_frame: true,
        },
      };
      setNodes((prev) => [...prev, node]);
      store.patchHydratedNode(id, res.hydrated);
      toast(`已带入「${res.title || res.job_id}」`);
    },
    [cid, pushUndoSnapshot, viewportCenterFlow, setNodes, store],
  );

  const expandJobToCanvas = useCallback(
    async (jobRef: string, anchorPos?: { x: number; y: number }) => {
      const anchor = anchorPos || viewportCenterFlow();
      try {
        await runInMutationLane(async () => {
          if (conflictLockRef.current) {
            throw new Error("画布存在未解决的更新冲突，请先处理冲突后再拆解展开工单");
          }
          const fp = persistentGraphFingerprint(
            nameRef.current,
            nodesRef.current,
            edgesRef.current,
          );
          if (fp !== lastSavedFpRef.current) {
            const savedOk = await flushSave({ insideMutation: true });
            if (!savedOk) {
              throw new Error("画布保存未完成，已中止拆解展开以避免丢失本地草稿");
            }
          }
          const baseRev = revRef.current;
          const res = await expandCanvasJob(cid, {
            ref: jobRef,
            base_rev: baseRev,
            anchor_x: Math.round(anchor.x),
            anchor_y: Math.round(anchor.y),
          });

          const beforeExpandSnap = currentGraphSnapshot();
          let serverSnap: CanvasGraphSnapshot;
          let serverRev = baseRev;
          let serverHydrated: Record<string, import("@/components/canvas/types").HydratedNodeState> | undefined;
          let serverCanvasObj: CanvasProject | undefined;

          if (res.canvas) {
            serverCanvasObj = res.canvas;
            serverRev =
              typeof res.canvas.rev === "number"
                ? res.canvas.rev
                : typeof res.rev === "number"
                  ? res.rev
                  : baseRev;
            serverSnap = {
              name: res.canvas.name || nameRef.current,
              nodes: res.canvas.nodes || [],
              edges: res.canvas.edges || [],
            };
            serverHydrated = res.canvas.hydrated;
          } else if (res.nodes && res.edges) {
            serverRev = typeof res.rev === "number" ? res.rev : baseRev;
            serverSnap = {
              name: nameRef.current,
              nodes: res.nodes,
              edges: res.edges,
            };
            serverHydrated = res.hydrated;
          } else if (
            res.added_nodes &&
            (typeof res.rev !== "number" || res.rev === baseRev + 1 || res.rev === baseRev)
          ) {
            serverRev = typeof res.rev === "number" ? res.rev : baseRev;
            const prevBase = lastSavedGraphRef.current;
            serverSnap = {
              name: prevBase.name || nameRef.current,
              nodes: [...(prevBase.nodes || []), ...res.added_nodes],
              edges: [...(prevBase.edges || []), ...(res.added_edges || [])],
            };
            serverHydrated = res.hydrated
              ? { ...store.getHydratedAll(), ...res.hydrated }
              : undefined;
          } else {
            // rev 存在并发间隔或返回不含全图时，兜底重拉最新服务端画布
            const fresh = await getCanvas(cid);
            serverCanvasObj = fresh;
            serverRev = fresh.rev;
            serverSnap = {
              name: fresh.name || nameRef.current,
              nodes: fresh.nodes || [],
              edges: fresh.edges || [],
            };
            serverHydrated = fresh.hydrated || {};
          }

          const currentLocalSnap = currentGraphSnapshot();
          const merged = threeWayMerge(lastSavedGraphRef.current, currentLocalSnap, serverSnap);
          if (merged.conflicts.length > 0) {
            const conflictTitles = merged.conflicts
              .slice(0, 3)
              .map((id) => {
                const n = nodesRef.current.find((x) => x.id === id);
                return n ? defaultNodeDisplayTitle(n) : id;
              })
              .join("、");
            conflictLockRef.current = true;
            setSaveState("conflict");
            setCanvasConflict({
              detail: conflictTitles
                ? `拆解展开期间节点「${conflictTitles}」在本地与服务端均有修改，请选择保留版本`
                : "拆解展开期间画布出现并发编辑冲突，你的本地草稿已完整保留",
              currentRev: serverRev,
              serverCanvas: serverCanvasObj,
            });
            toast("拆解展开期间检测到并发冲突，已保留你的本地草稿");
            return;
          }

          const nextName = merged.name;
          const nextNodes = preserveTransientFlowProps(
            hydrateFlowNodes(merged.nodes),
            nodesRef.current,
          );
          const nextEdges = hydrateFlowEdges(merged.edges);
          revRef.current = serverRev;
          checkedServerRevRef.current = serverRev;
          highestSyncStatusRevRef.current = Math.max(highestSyncStatusRevRef.current, serverRev);
          highestSyncActiveRevRef.current = Math.max(highestSyncActiveRevRef.current, serverRev);
          lastSavedGraphRef.current = serverSnap;
          lastSavedUserFpRef.current = userEditableGraphFingerprint(
            serverSnap.name,
            serverSnap.nodes,
            serverSnap.edges,
          );
          setProjectName(nextName);
          nameRef.current = nextName;
          nodesRef.current = nextNodes;
          edgesRef.current = nextEdges;
          setNodes(nextNodes);
          setEdges(nextEdges);
          store.setGraphSnapshot(nextNodes, nextEdges);
          if (serverHydrated) store.replaceHydrated(serverHydrated);
          if (merged.mergedDiffersFromServer) {
            lastSavedFpRef.current = JSON.stringify({
              name: serverSnap.name,
              nodes: serverSnap.nodes,
              edges: serverSnap.edges,
            });
            setSaveState("dirty");
          } else {
            markGraphSaved(nextName, nextNodes, nextEdges);
            setSaveState("saved");
          }
          pushUndoEntry(currentLocalSnap.nodes.length || currentLocalSnap.edges.length ? currentLocalSnap : beforeExpandSnap, {
            name: nextName,
            nodes: serializeNodes(nextNodes),
            edges: serializeEdges(nextEdges),
          });
          requestAnimationFrame(() => {
            void rfRef.current.fitView({ padding: 0.14, maxZoom: 0.95, duration: 320 });
          });
          toast(`已将工单「${res.title || jobRef}」拆解展开为完整画布管线`);
        });
      } catch (e) {
        toast(e instanceof Error ? e.message : "拆解展开工单失败");
        throw e;
      }
    },
    [cid, viewportCenterFlow, runInMutationLane, flushSave, currentGraphSnapshot, pushUndoEntry, setNodes, setEdges, store, markGraphSaved],
  );

  /* ── 复制与安全删除节点（删分区时先把子节点还原为绝对坐标防孤立报错！） ── */
  const duplicateNodes = useCallback(
    (nodeIds: string[]) => {
      if (nodeIds.length === 0) return;
      const targetSet = new Set(nodeIds);
      const srcNodes = nodesRef.current.filter((n) => targetSet.has(n.id) && n.type !== "section");
      if (srcNodes.length === 0) return;

      pushUndoSnapshot();
      const idMap = new Map<string, string>();
      const addedNodes: CanvasFlowNode[] = [];
      const allSoFar = [...nodesRef.current];

      for (const n of srcNodes) {
        const prefix =
          n.type === "image"
            ? "img"
            : n.type === "audio"
              ? "aud"
              : n.type === "smart_film"
                ? "sfilm"
                : n.type === "video"
                  ? "vid"
                  : "film";
        const newId = newNodeId(prefix);
        idMap.set(n.id, newId);
        const abs = getAbsPos(n, nodesRef.current);
        const box = estimateNodeBox(n);
        const free = findFreePosition(abs.x + 48, abs.y + 48, box.w, box.h, allSoFar);
        const clonedData: CanvasNodeData = {
          ...n.data,
          title: n.data.title ? `${n.data.title} 副本` : undefined,
        };
        if (n.type !== "imported_film") {
          delete clonedData.job_id;
          delete clonedData.session_id;
          delete clonedData.last_task_id;
          delete clonedData.last_task_summary;
          delete clonedData.pending_agent_op;
          delete clonedData.pinned_take_id;
          delete clonedData.pinned_version_key;
        }
        const clone: CanvasFlowNode = {
          id: newId,
          type: n.type,
          position: free,
          selected: true,
          data: clonedData,
        };
        addedNodes.push(clone);
        allSoFar.push(clone);
        if (n.type === "imported_film") {
          const h = store.getHydrated(n.id);
          if (h) store.patchHydratedNode(newId, h);
        }
      }

      const addedEdges: CanvasFlowEdge[] = [];
      for (const e of edgesRef.current) {
        const mappedTarget = idMap.get(e.target);
        if (!mappedTarget) continue;
        const mappedSource = idMap.get(e.source) || e.source;
        addedEdges.push({
          id: newNodeId("e"),
          type: "semantic",
          source: mappedSource,
          target: mappedTarget,
          sourceHandle: e.sourceHandle ?? "out",
          targetHandle: e.targetHandle ?? "ref",
        });
      }

      setNodes((prev) => [
        ...prev.map((n) => (n.selected ? { ...n, selected: false } : n)),
        ...addedNodes,
      ]);
      if (addedEdges.length > 0) setEdges((prev) => [...prev, ...addedEdges]);
      toast(addedNodes.length > 1 ? `已复制 ${addedNodes.length} 个节点` : "已复制节点");
    },
    [pushUndoSnapshot, getAbsPos, setNodes, setEdges, store],
  );

  const deleteNode = useCallback(
    (nodeId: string) => {
      const target = nodesRef.current.find((n) => n.id === nodeId);
      if (!target) return;
      if (target.type === "section") {
        // 删除分区前先将子节点还原为画布绝对坐标，避免 React Flow "Parent node not found"
        ungroupSection(nodeId);
        return;
      }
      pushUndoSnapshot();
      store.releaseVideoMount(nodeId);
      setNodes((prev) => prev.filter((n) => n.id !== nodeId));
      setEdges((prev) => prev.filter((e) => e.source !== nodeId && e.target !== nodeId));
    },
    [ungroupSection, pushUndoSnapshot, store, setNodes, setEdges],
  );

  const deleteEdge = useCallback(
    (edgeId: string) => {
      pushUndoSnapshot();
      setEdges((prev) => prev.filter((e) => e.id !== edgeId));
    },
    [pushUndoSnapshot, setEdges],
  );

  const focusNode = useCallback(
    (nodeId: string) => {
      const target = nodesRef.current.find((n) => n.id === nodeId);
      if (!target) {
        toast("目标节点已不在当前画布中");
        return;
      }
      // 若目标节点位于已折叠的分区内，自动展开其父分区再聚焦
      if (target.parentId && target.hidden) {
        toggleSectionCollapse(target.parentId);
      }
      const abs = getAbsPos(target, nodesRef.current);
      const box = estimateNodeBox(target);
      void rfRef.current.setCenter(abs.x + box.w / 2, abs.y + box.h / 2, {
        zoom: Math.max(rfRef.current.getZoom(), 0.85),
        duration: 320,
      });
      store.setHighlighted(nodeId);
      if (focusHighlightTimerRef.current) window.clearTimeout(focusHighlightTimerRef.current);
      focusHighlightTimerRef.current = window.setTimeout(() => {
        store.setHighlighted(null);
      }, 1500);
    },
    [getAbsPos, store, toggleSectionCollapse],
  );

  /* ── v2 全量连线规则校验（严格对齐 #54 端口白名单） ───────────────────── */
  const isValidConnection = useCallback((conn: Connection | CanvasFlowEdge): boolean => {
    if (!conn.source || !conn.target) return false;
    if (conn.source === conn.target) return false;
    const src = nodesRef.current.find((n) => n.id === conn.source);
    const tgt = nodesRef.current.find((n) => n.id === conn.target);
    if (!src || !tgt) return false;
    if (src.type === "section" || tgt.type === "section") return false;

    const handle = conn.targetHandle || "ref";
    let allowed = false;
    if (src.type === "image" && (tgt.type === "image" || tgt.type === "video")) {
      if (handle === "ref") allowed = true;
      else if (handle === "first_frame" && tgt.type === "video" && isH3Model(tgt.data.model)) {
        allowed = true;
      }
    } else if (src.type === "audio" && tgt.type === "video") {
      if (handle === "audio_ref" && isH3Model(tgt.data.model)) allowed = true;
    } else if (src.type === "audio" && tgt.type === "audio") {
      if (handle === "audio_ref" && (tgt.data.audio_mode || "bgm_generate") === "bgm_generate") {
        allowed = true;
      }
    } else if (
      (src.type === "video" || src.type === "imported_film") &&
      tgt.type === "smart_film"
    ) {
      if (handle === "shots") allowed = true;
    } else if (src.type === "audio" && tgt.type === "smart_film") {
      if (handle === "bgm" || handle === "vo") allowed = true;
    }
    if (!allowed) return false;

    const dup = edgesRef.current.some(
      (e) =>
        e.source === conn.source &&
        e.target === conn.target &&
        (e.targetHandle || "ref") === handle,
    );
    return !dup;
  }, []);

  const handleConnect = useCallback(
    (conn: Connection) => {
      connectSucceededRef.current = true;
      if (!conn.source || !conn.target) return;
      const src = nodesRef.current.find((n) => n.id === conn.source);
      const tgt = nodesRef.current.find((n) => n.id === conn.target);
      if (!src || !tgt) return;

      const targetHandle = conn.targetHandle || "ref";
      const curEdges = edgesRef.current;
      const targetIncoming = curEdges.filter((e) => e.target === tgt.id);

      // 1. 图片 -> 图片/视频（ref / first_frame）
      if (src.type === "image" && (tgt.type === "image" || tgt.type === "video")) {
        const existingFf = targetIncoming.filter((e) => e.targetHandle === "first_frame");
        const existingAudio = targetIncoming.filter((e) => e.targetHandle === "audio_ref");
        const existingRefs = targetIncoming.filter(
          (e) => !e.targetHandle || e.targetHandle === "ref",
        );

        if (tgt.type === "video" && isH3Model(tgt.data.model)) {
          if (targetHandle === "first_frame" && existingRefs.length > 0) {
            toast("H3 严格首帧模式与普通参考图互斥，请先断开已有参考图连线");
            return;
          }
          if (targetHandle === "first_frame" && existingAudio.length > 0) {
            toast("H3 严格首帧模式与音频参考互斥，请先断开音频参考连线");
            return;
          }
          if (targetHandle === "ref" && existingFf.length > 0) {
            toast("该视频节点已连接严格首帧，与普通参考图互斥；如需多图参考请先断开首帧连线");
            return;
          }
        }
        if (targetHandle === "ref" && existingRefs.length >= 9) {
          toast("单节点最多连接 9 张参考图");
          return;
        }

        const srcInfo = getNodeAspectInfo(src, store.getHydrated(src.id));
        if (!srcInfo.exact && srcInfo.width > 0 && srcInfo.height > 0) {
          toast(`参考图比例 ${srcInfo.width}×${srcInfo.height} 不是标准画幅，请先裁成标准比例后再连接`);
          return;
        }
        const srcAspect = srcInfo.aspect;

        if (targetHandle === "ref" && existingRefs.length > 0) {
          const refNode = nodesRef.current.find((n) => n.id === existingRefs[0].source);
          const existingInfo = getNodeAspectInfo(
            refNode,
            refNode ? store.getHydrated(refNode.id) : undefined,
          );
          if (existingInfo.aspect !== srcAspect) {
            toast("多张参考图与输出视频需保持相同画幅比例");
            return;
          }
        }

        pushUndoSnapshot();
        const newEdge: CanvasFlowEdge = {
          id: newNodeId("e"),
          type: "semantic",
          source: conn.source,
          target: conn.target,
          sourceHandle: conn.sourceHandle || "out",
          targetHandle,
        };
        setEdges((prev) => {
          const base =
            targetHandle === "first_frame"
              ? prev.filter((e) => !(e.target === tgt.id && e.targetHandle === "first_frame"))
              : prev;
          return [...base, newEdge];
        });

        const prevAspect = normalizeAspect(tgt.data.aspect as string | undefined);
        if (prevAspect !== srcAspect) {
          setNodes((prev) =>
            prev.map((n) =>
              n.id === tgt.id ? { ...n, data: { ...n.data, aspect: srcAspect } } : n,
            ),
          );
          toast(`已连接，画幅自动对齐为 ${srcAspect}`);
        }
        return;
      }

      // 2. 音频 -> 视频 / 音频（audio_ref）
      if (src.type === "audio" && targetHandle === "audio_ref") {
        if (tgt.type === "audio" && (tgt.data.audio_mode || "bgm_generate") !== "bgm_generate") {
          toast("仅 AI 作曲模式支持音频参考连线");
          return;
        }
        if (tgt.type === "video") {
          if (!isH3Model(tgt.data.model)) {
            toast("仅 H3 视频模型支持音频参考驱动");
            return;
          }
          if (targetIncoming.some((e) => e.targetHandle === "first_frame")) {
            toast("H3 严格首帧与音频参考互斥，请先断开首帧连线");
            return;
          }
        }
        pushUndoSnapshot();
        const newEdge: CanvasFlowEdge = {
          id: newNodeId("e"),
          type: "semantic",
          source: conn.source,
          target: conn.target,
          sourceHandle: conn.sourceHandle || "out",
          targetHandle: "audio_ref",
        };
        setEdges((prev) => [
          ...prev.filter((e) => !(e.target === tgt.id && e.targetHandle === "audio_ref")),
          newEdge,
        ]);
        toast("已连接音频参考");
        return;
      }

      // 3. 视频 / 带入成片 -> 智能成片（shots）
      if (
        (src.type === "video" || src.type === "imported_film") &&
        tgt.type === "smart_film" &&
        targetHandle === "shots"
      ) {
        const existingShots = targetIncoming.filter((e) => e.targetHandle === "shots");
        if (existingShots.length >= 64) {
          toast("单个智能成片最多串联 64 个分镜");
          return;
        }
        pushUndoSnapshot();
        const newEdge: CanvasFlowEdge = {
          id: newNodeId("e"),
          type: "semantic",
          source: conn.source,
          target: conn.target,
          sourceHandle: conn.sourceHandle || "out",
          targetHandle: "shots",
        };
        setEdges((prev) => [...prev, newEdge]);
        setNodes((prev) =>
          prev.map((n) => {
            if (n.id !== tgt.id) return n;
            const order = Array.isArray(n.data.shot_order) ? [...n.data.shot_order] : [];
            if (!order.includes(src.id)) order.push(src.id);
            return { ...n, data: { ...n.data, shot_order: order } };
          }),
        );
        return;
      }

      // 4. 音频 -> 智能成片（bgm / vo）
      if (
        src.type === "audio" &&
        tgt.type === "smart_film" &&
        (targetHandle === "bgm" || targetHandle === "vo")
      ) {
        if (targetHandle === "bgm") {
          const existingBgm = targetIncoming.filter((e) => e.targetHandle === "bgm");
          if (existingBgm.length >= 4) {
            toast("最多连接 4 条背景配乐");
            return;
          }
        }
        pushUndoSnapshot();
        const newEdge: CanvasFlowEdge = {
          id: newNodeId("e"),
          type: "semantic",
          source: conn.source,
          target: conn.target,
          sourceHandle: conn.sourceHandle || "out",
          targetHandle,
        };
        setEdges((prev) => {
          const base =
            targetHandle === "vo"
              ? prev.filter((e) => !(e.target === tgt.id && e.targetHandle === "vo"))
              : prev;
          return [...base, newEdge];
        });
      }
    },
    [store, pushUndoSnapshot, setEdges, setNodes],
  );

  /* ── 拖线到空白画布 & 悬浮 `+` 快捷串联菜单 ──────────────────────────── */
  const openQuickChainAt = useCallback(
    (srcNode: CanvasFlowNode, clientX: number, clientY: number) => {
      const wrap = wrapperRef.current?.getBoundingClientRect();
      if (!wrap) return;
      const srcInfo = getNodeAspectInfo(srcNode, store.getHydrated(srcNode.id));
      if (
        srcNode.type === "image" &&
        !srcInfo.exact &&
        srcInfo.width > 0 &&
        srcInfo.height > 0
      ) {
        toast(`参考图比例 ${srcInfo.width}×${srcInfo.height} 不是标准画幅，请先裁成标准比例后再连接`);
        return;
      }
      const menuW = 264;
      const menuH = 168;
      const localX = Math.max(12, Math.min(clientX - wrap.left, wrap.width - menuW - 12));
      const localY = Math.max(12, Math.min(clientY - wrap.top, wrap.height - menuH - 12));
      const flowPos = rfRef.current.screenToFlowPosition({ x: clientX, y: clientY });
      setSpotlightMenu(null);
      setQuickSpawn({
        sourceNodeId: srcNode.id,
        sourceType: (srcNode.type as CanvasNodeType) || "image",
        sourceAspect: srcInfo.aspect,
        screenX: localX,
        screenY: localY,
        flowPos,
      });
    },
    [store],
  );

  const openQuickChainMenu = useCallback(
    (sourceNodeId: string, anchorEl: HTMLElement) => {
      const srcNode = nodesRef.current.find((n) => n.id === sourceNodeId);
      if (!srcNode) return;
      const rect = anchorEl.getBoundingClientRect();
      openQuickChainAt(srcNode, rect.right + 10, rect.top - 8);
    },
    [openQuickChainAt],
  );

  const handleConnectStart: OnConnectStart = useCallback((_, params) => {
    connectStartRef.current = {
      nodeId: params.nodeId,
      handleId: params.handleId,
      handleType: params.handleType,
    };
    connectSucceededRef.current = false;
    setQuickSpawn(null);
    setSpotlightMenu(null);
  }, []);

  const handleConnectEnd: OnConnectEnd = useCallback(
    (event, connectionState) => {
      const start = connectStartRef.current;
      connectStartRef.current = null;
      if (connectSucceededRef.current || connectionState?.isValid) return;
      if (!start?.nodeId || start.handleType !== "source") return;

      const targetEl = event.target as HTMLElement | null;
      if (!targetEl || !targetEl.closest(".react-flow__pane")) return;

      const srcNode = nodesRef.current.find((n) => n.id === start.nodeId);
      if (!srcNode || srcNode.type === "section" || srcNode.type === "smart_film") return;

      const pt =
        "changedTouches" in event && event.changedTouches.length > 0
          ? event.changedTouches[0]
          : (event as MouseEvent);
      openQuickChainAt(srcNode, pt.clientX, pt.clientY);
    },
    [openQuickChainAt],
  );

  const handleQuickSpawnChoice = useCallback(
    (
      kind:
        | "video_first_frame"
        | "video_ref"
        | "image_ref"
        | "wire_smart_film"
        | "next_video_shot"
        | "audio_to_bgm"
        | "audio_to_vo"
        | "audio_to_h3",
    ) => {
      if (!quickSpawn) return;
      const { sourceNodeId, sourceAspect, flowPos } = quickSpawn;
      setQuickSpawn(null);

      if (kind === "wire_smart_film") {
        wireNodesToSmartFilm([sourceNodeId]);
        return;
      }

      if (kind === "audio_to_bgm" || kind === "audio_to_vo") {
        const curNodes = nodesRef.current;
        const curEdges = edgesRef.current;
        let film = curNodes.find((n) => n.type === "smart_film");
        const handle = kind === "audio_to_vo" ? "vo" : "bgm";
        if (film && handle === "bgm") {
          const alreadyConnected = curEdges.some(
            (e) =>
              e.source === sourceNodeId &&
              e.target === film!.id &&
              e.targetHandle === "bgm",
          );
          const existingBgmCount = curEdges.filter(
            (e) => e.target === film!.id && e.targetHandle === "bgm",
          ).length;
          if (!alreadyConnected && existingBgmCount >= 4) {
            toast("最多连接 4 条背景配乐");
            return;
          }
        }
        pushUndoSnapshot();
        let newFilm: CanvasFlowNode | null = null;
        if (!film) {
          const free = findFreePosition(flowPos.x + 24, flowPos.y - 160, 448, 500, curNodes);
          newFilm = {
            id: newNodeId("sfilm"),
            type: "smart_film",
            position: free,
            selected: true,
            data: {
              title: "智能成片",
              film_aspect: "9:16",
              transition: "",
              subtitles_enabled: false,
              subtitle_style: "stroke_shadow",
              keep_source_audio: true,
              bgm_level_dbfs: -28,
              trim_breath: false,
              shot_order: [],
              muted_shots: [],
            },
          };
          film = newFilm;
        }
        const edge: CanvasFlowEdge = {
          id: newNodeId("e"),
          type: "semantic",
          source: sourceNodeId,
          target: film.id,
          sourceHandle: "out",
          targetHandle: handle,
        };
        if (newFilm) setNodes((prev) => [...prev, newFilm!]);
        setEdges((prev) => {
          const base =
            handle === "vo"
              ? prev.filter((e) => !(e.target === film!.id && e.targetHandle === "vo"))
              : prev;
          if (
            base.some(
              (e) =>
                e.source === sourceNodeId &&
                e.target === film!.id &&
                e.targetHandle === handle,
            )
          ) {
            return base;
          }
          return [...base, edge];
        });
        toast(handle === "vo" ? "已连入智能成片「旁白总轨」" : "已连入智能成片「背景配乐」");
        return;
      }

      pushUndoSnapshot();
      const spawnX = flowPos.x + 48;
      if (kind === "next_video_shot") {
        const newId = newNodeId("vid");
        const count = nodesRef.current.filter((n) => n.type === "video").length + 1;
        const free = findFreePosition(spawnX, flowPos.y - 120, 324, 360, nodesRef.current);
        setNodes((prev) => [
          ...prev.map((n) => (n.selected ? { ...n, selected: false } : n)),
          {
            id: newId,
            type: "video",
            position: free,
            selected: true,
            data: {
              title: `镜头 S${String(count).padStart(2, "0")}`,
              shot_code: `S${String(count).padStart(2, "0")}`,
              model: "h3",
              aspect: sourceAspect,
              duration: 5,
              draft_prompt: "",
            },
          },
        ]);
        return;
      }

      let newId: string;
      let targetHandle = "ref";
      if (kind === "image_ref") {
        newId = newNodeId("img");
        const free = findFreePosition(spawnX, flowPos.y - 120, 288, 310, nodesRef.current);
        setNodes((prev) => [
          ...prev.map((n) => (n.selected ? { ...n, selected: false } : n)),
          {
            id: newId,
            type: "image",
            position: free,
            selected: true,
            data: {
              title: `分镜图 ${nodesRef.current.filter((n) => n.type === "image").length + 1}`,
              origin: "generate",
              image_role: "storyboard",
              model: "qwen-image-2.1",
              aspect: sourceAspect,
              draft_prompt: "",
            },
          },
        ]);
      } else {
        newId = newNodeId("vid");
        targetHandle =
          kind === "video_first_frame"
            ? "first_frame"
            : kind === "audio_to_h3"
              ? "audio_ref"
              : "ref";
        const count = nodesRef.current.filter((n) => n.type === "video").length + 1;
        const free = findFreePosition(spawnX, flowPos.y - 140, 324, 360, nodesRef.current);
        setNodes((prev) => [
          ...prev.map((n) => (n.selected ? { ...n, selected: false } : n)),
          {
            id: newId,
            type: "video",
            position: free,
            selected: true,
            data: {
              title: `镜头 S${String(count).padStart(2, "0")}`,
              shot_code: `S${String(count).padStart(2, "0")}`,
              model: "h3",
              aspect: kind === "audio_to_h3" ? "9:16" : sourceAspect,
              duration: 5,
              draft_prompt: "",
            },
          },
        ]);
      }
      setEdges((prev) => [
        ...prev,
        {
          id: newNodeId("e"),
          type: "semantic",
          source: sourceNodeId,
          target: newId,
          sourceHandle: "out",
          targetHandle,
        },
      ]);
    },
    [quickSpawn, wireNodesToSmartFilm, pushUndoSnapshot, setNodes, setEdges],
  );

  /* RF v12 删除拦截（修复 parentHit 连带误删分区子节点与边的问题）：
     删分区时只删除分区本身和用户显式选中的节点，未选中的子节点先还原为绝对坐标完整保留 */
  const handleBeforeDelete: OnBeforeDelete<CanvasFlowNode, CanvasFlowEdge> = useCallback(
    async ({ nodes: delNodes, edges: delEdges }) => {
      const activeEl = document.activeElement;
      if (
        isEditableTarget(activeEl) ||
        (activeEl instanceof HTMLElement &&
          activeEl !== document.body &&
          activeEl !== document.documentElement &&
          Boolean(wrapperRef.current) &&
          !wrapperRef.current!.contains(activeEl))
      ) {
        return false;
      }
      const removedSectionIds = new Set(
        delNodes.filter((n) => n.type === "section").map((n) => n.id),
      );
      if (removedSectionIds.size === 0) {
        for (const n of delNodes) store.releaseVideoMount(n.id);
        return true;
      }

      const explicitSelectedNonSections = new Set(
        nodesRef.current
          .filter((n) => n.selected && n.type !== "section")
          .map((n) => n.id),
      );
      const nodesToRemove = delNodes.filter(
        (n) => n.type === "section" || explicitSelectedNonSections.has(n.id),
      );
      const removeNodeIdSet = new Set(nodesToRemove.map((n) => n.id));
      const edgesToRemove = delEdges.filter(
        (e) =>
          Boolean(e.selected) ||
          removeNodeIdSet.has(e.source) ||
          removeNodeIdSet.has(e.target),
      );

      pushUndoSnapshot();
      skipNextRemoveUndoRef.current = true;
      setNodes((prev) =>
        sortNodesParentsFirst(
          prev.map((n) => {
            if (
              n.parentId &&
              removedSectionIds.has(n.parentId) &&
              !removeNodeIdSet.has(n.id)
            ) {
              const abs = getAbsPos(n, prev);
              const clone: CanvasFlowNode = {
                ...n,
                position: { x: Math.round(abs.x), y: Math.round(abs.y) },
                hidden: false,
              };
              delete clone.parentId;
              return clone;
            }
            return n;
          }),
        ),
      );
      for (const nid of removeNodeIdSet) {
        store.releaseVideoMount(nid);
      }
      return { nodes: nodesToRemove, edges: edgesToRemove };
    },
    [pushUndoSnapshot, getAbsPos, setNodes, store],
  );

  /* 删除节点或边前抢先记录撤销快照；删除分区时先还原全部子节点到绝对坐标（兜底编程式删除） */
  const handleNodesChange: typeof onNodesChange = useCallback(
    (changes) => {
      const removedIds = changes
        .filter((c): c is { type: "remove"; id: string } => c.type === "remove")
        .map((c) => c.id);

      if (removedIds.length > 0) {
        if (skipNextRemoveUndoRef.current) {
          skipNextRemoveUndoRef.current = false;
        } else {
          pushUndoSnapshot();
        }
        const removedSections = new Set(
          removedIds.filter(
            (id) => nodesRef.current.find((n) => n.id === id)?.type === "section",
          ),
        );
        if (removedSections.size > 0) {
          const remaining = changes.filter(
            (c) => !(c.type === "remove" && removedSections.has(c.id)),
          );
          setNodes((prev) => {
            const next: CanvasFlowNode[] = [];
            for (const n of prev) {
              if (removedSections.has(n.id)) continue;
              if (n.parentId && removedSections.has(n.parentId)) {
                const abs = getAbsPos(n, prev);
                const clone: CanvasFlowNode = {
                  ...n,
                  position: { x: Math.round(abs.x), y: Math.round(abs.y) },
                  hidden: false,
                };
                delete clone.parentId;
                next.push(clone);
              } else {
                next.push(n);
              }
            }
            return sortNodesParentsFirst(next);
          });
          if (remaining.length > 0) onNodesChange(remaining);
          return;
        }
      }

      // 分区 NodeResizer 拖动结束时把尺寸回写进 style（进入持久化指纹）
      const resizedSections = changes.filter(
        (c) =>
          c.type === "dimensions" &&
          c.resizing === false &&
          c.dimensions &&
          nodesRef.current.find((n) => n.id === c.id)?.type === "section",
      );
      onNodesChange(changes);
      if (resizedSections.length > 0) {
        setNodes((prev) =>
          prev.map((n) => {
            const hit = resizedSections.find(
              (c) => c.type === "dimensions" && c.id === n.id && c.dimensions,
            );
            if (!hit || hit.type !== "dimensions" || !hit.dimensions || n.data.collapsed) {
              return n;
            }
            const w = Math.max(SECTION_MIN_W, Math.round(hit.dimensions.width));
            const h = Math.max(SECTION_MIN_H, Math.round(hit.dimensions.height));
            return {
              ...n,
              data: { ...n.data, expanded_width: w, expanded_height: h },
              style: { ...n.style, width: w, height: h },
            };
          }),
        );
      }
    },
    [onNodesChange, pushUndoSnapshot, getAbsPos, setNodes],
  );

  const handleEdgesChange: typeof onEdgesChange = useCallback(
    (changes) => {
      if (changes.some((c) => c.type === "remove")) {
        pushUndoSnapshot();
      }
      onEdgesChange(changes);
    },
    [onEdgesChange, pushUndoSnapshot],
  );

  /* ── 节点后端动作：apply / generate / batch-generate / pick / open-chat / extract-frame ── */
  const mergeServerNodePreservingDraft = useCallback(
    (
      nid: string,
      serverNode: StoredCanvasNode | undefined,
      submittedPrompt: string,
      wasCleanBeforeCall: boolean,
      syncBaseNode = false,
      serverKeysOnly = false,
    ) => {
      if (!serverNode?.data) return;
      let keptLocalDraft = false;
      const nextNodes = nodesRef.current.map((n) => {
        if (n.id !== nid) return n;
        const curDraft = n.data.draft_prompt ?? "";
        const userKeptTyping = curDraft !== submittedPrompt;
        if (userKeptTyping) keptLocalDraft = true;
        const mergedData: Record<string, unknown> = serverKeysOnly
          ? { ...n.data }
          : {
              ...n.data,
              ...serverNode.data,
              draft_prompt: userKeptTyping ? curDraft : (serverNode.data.draft_prompt ?? curDraft),
            };
        for (const k of SERVER_OWNED_DATA_KEYS) {
          const sv = serverNode.data[k];
          if (sv === undefined) delete mergedData[k];
          else mergedData[k] = sv;
        }
        return {
          ...n,
          data: mergedData as CanvasNodeData,
        };
      });
      nodesRef.current = nextNodes;
      setNodes(nextNodes);
      store.setGraphSnapshot(nextNodes, edgesRef.current);
      if (wasCleanBeforeCall && !keptLocalDraft && !serverKeysOnly) {
        markGraphSaved(nameRef.current, nextNodes, edgesRef.current);
        setSaveState("saved");
      } else if (syncBaseNode) {
        const prevBase = lastSavedGraphRef.current;
        const updatedBaseNodes = prevBase.nodes.map((bn) => {
          if (bn.id !== nid) return bn;
          const nextData: Record<string, unknown> = serverKeysOnly
            ? { ...bn.data }
            : { ...bn.data, ...serverNode.data };
          for (const k of SERVER_OWNED_DATA_KEYS) {
            const sv = serverNode.data[k];
            if (sv === undefined) delete nextData[k];
            else nextData[k] = sv;
          }
          return { ...bn, data: nextData as CanvasNodeData };
        });
        lastSavedGraphRef.current = { ...prevBase, nodes: updatedBaseNodes };
        lastSavedFpRef.current = JSON.stringify(lastSavedGraphRef.current);
        lastSavedUserFpRef.current = userEditableGraphFingerprint(
          lastSavedGraphRef.current.name,
          lastSavedGraphRef.current.nodes,
          lastSavedGraphRef.current.edges,
        );
      }
    },
    [setNodes, store, markGraphSaved],
  );

  const applyNode = useCallback(
    async (
      nodeId: string,
      opts?: { force?: boolean; baseRevOverride?: number; serverCanvas?: CanvasProject },
    ) => {
      if (!nodesRef.current.some((n) => n.id === nodeId)) return;
      store.setBusy(nodeId, "applying");
      try {
        await runInMutationLane(async () => {
          let cleanBefore = false;
          if (conflictLockRef.current) {
            toast("画布存在未解决的更新冲突，请先处理冲突后再应用修改");
            return;
          }
          const fp = persistentGraphFingerprint(
            nameRef.current,
            nodesRef.current,
            edgesRef.current,
          );
          if (fp !== lastSavedFpRef.current) {
            cleanBefore = await flushSave({ insideMutation: true });
            if (!cleanBefore) return;
          } else {
            cleanBefore = true;
          }
          // flushSave（含可能的 409 自动 3-way 合并）完成后再重读最新节点与连线
          const node = nodesRef.current.find((n) => n.id === nodeId);
          if (!node) return;
          const submittedPrompt = node.data.draft_prompt ?? "";
          const prevApplied = store.getHydrated(nodeId)?.applied;
          const incomingInfo = store.getIncoming(nodeId);
          const effectiveAspect =
            incomingInfo.lockedAspect || normalizeAspect(node.data.aspect as string | undefined);
          const payloadNodeData: CanvasNodeData = { ...node.data, aspect: effectiveAspect };
          const fpAtSubmit = persistentGraphFingerprint(
            nameRef.current,
            nodesRef.current,
            edgesRef.current,
          );
          const expectedOld =
            !opts?.force && prevApplied
              ? {
                  prompt: prevApplied.prompt,
                  model: prevApplied.model,
                  aspect: prevApplied.aspect,
                  duration: prevApplied.duration,
                }
              : undefined;
          const prevRev = revRef.current;
          let sentBaseRev =
            opts?.baseRevOverride != null ? opts.baseRevOverride : prevRev;
          let payloadEdges: StoredCanvasEdge[] | undefined = serializeEdges(edgesRef.current);

          if (opts?.force) {
            // force_mine 绝不能用过期本地 edges 全量覆盖协作者/Agent 新增的无关连线：
            // 仅在目标节点入边确实有本地变更时，基于远端最新连线定向合入该节点入边，否则省略 edges。
            let remoteCanvas: CanvasProject | undefined = opts.serverCanvas;
            try {
              remoteCanvas = await getCanvas(cid);
            } catch {
              /* 无法预拉时回退已有 serverCanvas 或省略 edges */
            }
            if (remoteCanvas && typeof remoteCanvas.rev === "number") {
              sentBaseRev = Math.max(sentBaseRev, remoteCanvas.rev);
            }
            const edgeSigOf = (list: StoredCanvasEdge[]) =>
              list
                .filter((e) => e.target === nodeId)
                .map((e) => `${e.source}|${e.sourceHandle ?? "out"}|${e.targetHandle ?? "ref"}`)
                .sort()
                .join("\n");
            const localAllEdges = serializeEdges(edgesRef.current);
            const localIncomingChanged =
              edgeSigOf(localAllEdges) !== edgeSigOf(lastSavedGraphRef.current.edges || []);
            if (!localIncomingChanged) {
              payloadEdges = undefined;
            } else if (remoteCanvas && Array.isArray(remoteCanvas.edges)) {
              payloadEdges = mergeTargetIncomingEdgesForForceApply(
                nodeId,
                lastSavedGraphRef.current.edges || [],
                localAllEdges,
                remoteCanvas.edges,
                remoteCanvas.nodes || [],
              );
            } else {
              payloadEdges = undefined;
            }
          }

          const res = await applyCanvasNode(cid, nodeId, {
            base_rev: sentBaseRev,
            expected_old: expectedOld,
            node_data: payloadNodeData,
            ...(payloadEdges !== undefined ? { edges: payloadEdges } : {}),
            ...(opts?.force ? { force: true } : {}),
          });
          store.setConflict(nodeId, null);
          const fpAfterAwait = persistentGraphFingerprint(
            nameRef.current,
            nodesRef.current,
            edgesRef.current,
          );
          const resDeduplicated = Boolean((res as { deduplicated?: boolean }).deduplicated);
          const isContiguousRev =
            !resDeduplicated &&
            sentBaseRev === prevRev &&
            (res.rev === prevRev + 1 || res.rev === prevRev);
          if (isContiguousRev) {
            revRef.current = res.rev;
            mergeServerNodePreservingDraft(
              nodeId,
              res.node,
              submittedPrompt,
              cleanBefore && fpAfterAwait === fpAtSubmit,
              true,
              false,
            );
          } else {
            // 期间服务端有并发改动 / force_mine 跨越 rev / deduplicated 重放：
            // 只更新本节点服务端键并立即拉取合并远端增量，绝不盲目推进 revRef
            mergeServerNodePreservingDraft(nodeId, res.node, submittedPrompt, false, false, true);
            scheduleRemoteSyncRef.current?.({
              cid,
              rev: res.rev > revRef.current ? res.rev : 0,
              op: resDeduplicated ? "apply_deduplicated" : "apply_rev_gap",
              focus_node_ids: [nodeId],
              source: "live",
            });
          }
          store.patchHydratedNode(nodeId, res.hydrated);
          toast(
            res.apply_state === "queued_for_agent"
              ? "关联会话正在运行，修改已排队等待会话处理"
              : "已将修改应用到工单",
          );
        });
      } catch (e) {
        if (e instanceof CanvasApiError && e.status === 409) {
          store.setConflict(nodeId, {
            conflictType: e.data?.conflict_type === "canvas_rev" ? "canvas_rev" : "job_field",
            detail: e.message || "工单内容已被其他标签页或对话修改",
            currentValues: e.data?.current_values,
            currentRev: e.data?.current_rev,
            serverCanvas: e.data?.canvas,
          });
          toast("检测到工单变更冲突，已保留你的本地草稿");
        } else {
          if (
            e instanceof CanvasApiError &&
            typeof e.data?.current_rev === "number" &&
            e.data.current_rev > revRef.current
          ) {
            scheduleRemoteSyncRef.current?.({
              cid,
              rev: e.data.current_rev,
              op: "apply_err_reconcile",
              focus_node_ids: [nodeId],
              source: "live",
            });
          }
          toast(e instanceof Error ? e.message : "应用修改失败");
        }
      } finally {
        store.setBusy(nodeId, null);
      }
    },
    [cid, store, runInMutationLane, flushSave, mergeServerNodePreservingDraft],
  );

  const resolveConflict = useCallback(
    async (nodeId: string, mode: "accept_latest" | "force_mine") => {
      const conflict = store.getConflict(nodeId);
      if (!conflict) return;
      if (mode === "accept_latest") {
        if (conflict.serverCanvas) {
          const serverNode = conflict.serverCanvas.nodes?.find((n) => n.id === nodeId);
          if (serverNode) {
            setNodes((prev) =>
              prev.map((n) => (n.id === nodeId ? { ...n, data: { ...serverNode.data } } : n)),
            );
          }
          if (conflict.serverCanvas.hydrated?.[nodeId]) {
            store.patchHydratedNode(nodeId, conflict.serverCanvas.hydrated[nodeId]);
          }
          store.setConflict(nodeId, null);
          if (conflict.serverCanvas.rev > revRef.current) {
            scheduleRemoteSyncRef.current?.({
              cid,
              rev: conflict.serverCanvas.rev,
              op: "resolve_node_conflict",
              focus_node_ids: [nodeId],
              source: "live",
            });
          }
        } else if (conflict.currentValues) {
          const vals = conflict.currentValues;
          setNodes((prev) =>
            prev.map((n) =>
              n.id === nodeId
                ? {
                    ...n,
                    data: {
                      ...n.data,
                      ...(typeof vals.prompt === "string" ? { draft_prompt: vals.prompt } : {}),
                      ...(typeof vals.model === "string" ? { model: vals.model } : {}),
                      ...(typeof vals.aspect === "string" ? { aspect: vals.aspect } : {}),
                      ...(typeof vals.duration === "number" ? { duration: vals.duration } : {}),
                    },
                  }
                : n,
            ),
          );
          store.setConflict(nodeId, null);
        } else {
          store.setConflict(nodeId, null);
        }
        void pollStatus();
        toast("已同步服务端最新值");
        return;
      }

      // force_mine 不直接盲推进 revRef，传 baseRevOverride 与 serverCanvas 给 applyNode，
      // 令服务端写入前保留无关远端连线，写入后通过 3-way 合并拉取其他远端变更
      await applyNode(nodeId, {
        force: true,
        baseRevOverride: conflict.currentRev,
        serverCanvas: conflict.serverCanvas,
      });
    },
    [cid, store, setNodes, pollStatus, applyNode],
  );

  const generateNode = useCallback(
    async (nodeId: string, action: "generate" | "regenerate" | "render") => {
      const preNode = nodesRef.current.find((n) => n.id === nodeId);
      if (!preNode) return;
      if (action !== "render" && preNode.type !== "smart_film" && !(preNode.data.draft_prompt || "").trim()) {
        toast(preNode.type === "audio" ? "请先填写音乐风格描述或配音台词" : "请先填写提示词再开始生成");
        return;
      }
      // 校验上游图片/音频节点就绪态
      const incoming = edgesRef.current.filter((e) => e.target === nodeId);
      if (preNode.type === "image" || preNode.type === "video" || preNode.type === "audio") {
        for (const e of incoming) {
          const src = nodesRef.current.find((n) => n.id === e.source);
          if (!src) continue;
          const srcH = store.getHydrated(src.id);
          if (src.type === "image" && preNode.type !== "audio") {
            if (!getNodeImageFile(src, srcH)) {
              toast(`上游图片节点「${src.data.title || "图片"}」尚未生成完成，请先生成或上传该图片`);
              return;
            }
            const srcInfo = getNodeAspectInfo(src, srcH);
            if (!srcInfo.exact && srcInfo.width > 0 && srcInfo.height > 0) {
              toast(
                `上游参考图比例 ${srcInfo.width}×${srcInfo.height} 不是标准画幅，请先在图片卡片上裁为标准比例后再生成`,
              );
              return;
            }
          } else if (src.type === "audio" && e.targetHandle === "audio_ref") {
            if (!getNodeAudioSrc(src, srcH).src) {
              toast(`上游音频节点「${src.data.title || "音频"}」尚未就绪，请先生成或上传音频`);
              return;
            }
          }
        }
      }

      const reqKey = `${nodeId}:${action}`;
      let clientRequestId = pendingReqIdsRef.current.get(reqKey);
      if (!clientRequestId) {
        clientRequestId = newClientRequestId();
        pendingReqIdsRef.current.set(reqKey, clientRequestId);
      }

      let submittedPromptForErr = "";
      store.setBusy(nodeId, "generating");
      try {
        await runInMutationLane(async () => {
          let cleanBefore = false;
          if (conflictLockRef.current) {
            pendingReqIdsRef.current.delete(reqKey);
            toast("画布存在未解决的更新冲突，请先处理冲突后再提交生成");
            return;
          }
          const fp = persistentGraphFingerprint(
            nameRef.current,
            nodesRef.current,
            edgesRef.current,
          );
          if (fp !== lastSavedFpRef.current) {
            cleanBefore = await flushSave({ insideMutation: true });
            if (!cleanBefore) {
              pendingReqIdsRef.current.delete(reqKey);
              return;
            }
          } else {
            cleanBefore = true;
          }
          // flushSave（含可能的 409 自动 3-way 合并）后再重读最新节点与连线
          const node = nodesRef.current.find((n) => n.id === nodeId);
          if (!node) {
            pendingReqIdsRef.current.delete(reqKey);
            return;
          }
          if (action !== "render" && node.type !== "smart_film" && !(node.data.draft_prompt || "").trim()) {
            pendingReqIdsRef.current.delete(reqKey);
            toast(node.type === "audio" ? "请先填写音乐风格描述或配音台词" : "请先填写提示词再开始生成");
            return;
          }
          const submittedPrompt = node.data.draft_prompt ?? "";
          submittedPromptForErr = submittedPrompt;
          const incomingInfo = store.getIncoming(nodeId);
          const effectiveAspect =
            incomingInfo.lockedAspect || normalizeAspect(node.data.aspect as string | undefined);
          const payloadNodeData: CanvasNodeData =
            node.type === "image" || node.type === "video"
              ? { ...node.data, aspect: effectiveAspect }
              : { ...node.data };
          const fpAtSubmit = persistentGraphFingerprint(
            nameRef.current,
            nodesRef.current,
            edgesRef.current,
          );
          const baseRev = revRef.current;
          const res = await generateCanvasNode(cid, nodeId, {
            client_request_id: clientRequestId!,
            action,
            base_rev: baseRev,
            node_data: payloadNodeData,
            edges: serializeEdges(edgesRef.current),
          });
          pendingReqIdsRef.current.delete(reqKey);
          store.setConflict(nodeId, null);
          const fpAfterAwait = persistentGraphFingerprint(
            nameRef.current,
            nodesRef.current,
            edgesRef.current,
          );
          // deduplicated 重放绕过 CAS，即使 res.rev === baseRev + 1 也可能包含协作者提交；
          // 必须只合入本节点服务端键并立刻触发完整合并拉取。
          const isContiguousRev =
            !res.deduplicated && (res.rev === baseRev + 1 || res.rev === baseRev);
          if (isContiguousRev) {
            revRef.current = res.rev;
            mergeServerNodePreservingDraft(
              nodeId,
              res.node,
              submittedPrompt,
              cleanBefore && fpAfterAwait === fpAtSubmit,
              true,
              false,
            );
          } else {
            mergeServerNodePreservingDraft(nodeId, res.node, submittedPrompt, false, false, true);
            scheduleRemoteSyncRef.current?.({
              cid,
              rev: res.rev > revRef.current ? res.rev : 0,
              op: res.deduplicated ? "generate_deduplicated" : "generate_rev_gap",
              focus_node_ids: [nodeId],
              active: true,
              source: "live",
            });
          }
          store.patchHydratedNode(nodeId, res.hydrated);
          if (res.deduplicated) {
            toast("该节点任务已在执行中，已自动接续进度");
          } else if (action === "render") {
            toast(
              node.type === "smart_film"
                ? "已开始合成智能成片，完成后可直接播放或打开工单"
                : "已开始渲染成片，完成后可在工单详情下载",
            );
          } else {
            toast(action === "regenerate" ? "已提交重新生成，保留历史候选版本" : "已开始生成");
          }
        });
      } catch (e) {
        if (e instanceof CanvasApiError) {
          if (e.status >= 400 && e.status < 500) {
            pendingReqIdsRef.current.delete(reqKey);
          }
          const errRev = typeof e.data?.current_rev === "number" ? e.data.current_rev : undefined;
          // 错误路径绝不盲目推进 revRef（即使 errRev === baseRev + 1 也可能是协作者提交）；
          // 仅合入本节点服务端键，非 409 冲突且远端 rev 领先时触发完整合并拉取。
          if (e.data?.node) {
            mergeServerNodePreservingDraft(
              nodeId,
              e.data.node,
              submittedPromptForErr,
              false,
              false,
              true,
            );
          }
          if (e.status === 422 || e.status === 400) {
            const baseH = e.data?.hydrated || store.getHydrated(nodeId);
            store.patchHydratedNode(nodeId, {
              job_id: e.data?.node?.data?.job_id || baseH?.job_id || "",
              job_exists: baseH?.job_exists ?? Boolean(e.data?.node?.data?.job_id),
              accessible: baseH?.accessible ?? true,
              has_parts: baseH?.has_parts ?? false,
              applied: baseH?.applied ?? null,
              takes: baseH?.takes ?? [],
              versions: baseH?.versions ?? [],
              ...baseH,
              status: "failed",
              error: e.message,
            });
          }
          if (e.status === 409 && e.data?.conflict_type === "canvas_rev") {
            conflictLockRef.current = true;
            setSaveState("conflict");
            setCanvasConflict({
              detail: e.message || "画布已在其他标签页更新，你的本地草稿已完整保留",
              currentRev: e.data?.current_rev,
              serverCanvas: e.data?.canvas,
            });
          } else if (errRev !== undefined && errRev > revRef.current) {
            scheduleRemoteSyncRef.current?.({
              cid,
              rev: errRev,
              op: "generate_err_reconcile",
              focus_node_ids: [nodeId],
              source: "live",
            });
          }
        }
        toast(e instanceof Error ? e.message : "提交生成失败");
      } finally {
        store.setBusy(nodeId, null);
      }
    },
    [cid, store, runInMutationLane, flushSave, mergeServerNodePreservingDraft],
  );

  /* ── 拓扑波次批量生成（POST /api/canvas/{cid}/batch-generate） ───────────── */
  const batchGenerate = useCallback(
    async (opts: { targetNodeIds?: string[]; forSmartFilmId?: string; onlyMissing?: boolean }) => {
      setBatchBusy(true);
      if (opts.forSmartFilmId) store.setBusy(opts.forSmartFilmId, "batch");
      try {
        await runInMutationLane(async () => {
          if (conflictLockRef.current) {
            toast("画布存在未解决的更新冲突，请先处理冲突后再提交批量生成");
            return;
          }
          const fp = persistentGraphFingerprint(
            nameRef.current,
            nodesRef.current,
            edgesRef.current,
          );
          if (fp !== lastSavedFpRef.current) {
            const savedOk = await flushSave({ insideMutation: true });
            if (!savedOk) return;
          }
          const baseRev = revRef.current;
          const res = await batchGenerateCanvas(cid, {
            client_request_id: newClientRequestId(),
            base_rev: baseRev,
            target_node_ids: opts.targetNodeIds,
            for_smart_film_id: opts.forSmartFilmId,
            only_missing: opts.onlyMissing !== false,
          });
          if (res.hydrated) {
            store.replaceHydrated({ ...store.getHydratedAll(), ...res.hydrated });
          }
          // 若批量提交推进了 rev（写回 job_id/last_task_id 或存在并发更新），走合并拉取同步基线
          if (typeof res.rev === "number" && res.rev > baseRev) {
            scheduleRemoteSyncRef.current?.({
              cid,
              rev: res.rev,
              op: "batch_generate",
              batch_id: res.batch_id,
              focus_node_ids: res.queued_node_ids,
              active: true,
              source: "live",
            });
          }
          // 开启 15s 活跃轮询窗口，实时接住后台波次状态与 rev 推进
          batchPollingUntilRef.current = Date.now() + 15000;
          setHasActiveJobs(true);
          void pollStatus();
          const count = res.submitted ?? res.queued_node_ids?.length ?? 0;
          if (res.deduplicated) {
            toast("批量任务已在后台按依赖波次执行中");
          } else if (count > 0) {
            toast(`已按依赖顺序提交 ${count} 个节点生成（已完成节点自动跳过）`);
          } else {
            toast(res.detail || "所选节点均已就绪，无需重复生成");
          }
        });
      } catch (e) {
        toast(e instanceof Error ? e.message : "批量生成提交失败");
      } finally {
        setBatchBusy(false);
        if (opts.forSmartFilmId) store.setBusy(opts.forSmartFilmId, null);
      }
    },
    [cid, store, runInMutationLane, flushSave, pollStatus],
  );

  const pickNodeTake = useCallback(
    async (nodeId: string, tid: string, slotKind: "shot" | "image" | "audio") => {
      mutationEpochRef.current += 1;
      store.setBusy(nodeId, "picking");
      try {
        const res = await pickCanvasTake(cid, nodeId, tid, slotKind);
        store.patchHydratedNode(nodeId, res.hydrated);
        const resExt = res as {
          ok: boolean;
          hydrated: import("@/components/canvas/types").HydratedNodeState;
          rev?: number;
          deduplicated?: boolean;
          node?: StoredCanvasNode;
        };
        if (resExt.deduplicated || (typeof resExt.rev === "number" && resExt.rev > revRef.current)) {
          if (resExt.node) {
            const curPrompt =
              nodesRef.current.find((n) => n.id === nodeId)?.data.draft_prompt ?? "";
            mergeServerNodePreservingDraft(nodeId, resExt.node, curPrompt, false, false, true);
          }
          scheduleRemoteSyncRef.current?.({
            cid,
            rev: typeof resExt.rev === "number" && resExt.rev > revRef.current ? resExt.rev : 0,
            op: resExt.deduplicated ? "pick_deduplicated" : "pick_rev_gap",
            focus_node_ids: [nodeId],
            source: "live",
          });
        }
        toast("已切换采用版本");
      } catch (e) {
        toast(e instanceof Error ? e.message : "切换版本失败");
      } finally {
        mutationEpochRef.current += 1;
        store.setBusy(nodeId, null);
      }
    },
    [cid, store, mergeServerNodePreservingDraft],
  );

  const sendNodeToAgent = useCallback(
    (nodeId: string) => {
      const target = nodesRef.current.find((n) => n.id === nodeId);
      if (!target) return;
      if (!target.selected) {
        setNodes((prev) =>
          prev.map((n) => ({ ...n, selected: n.id === nodeId })),
        );
      }
      openCanvasAgent({ token: `@节点:${nodeId} ` });
    },
    [setNodes],
  );

  const sendSelectionToAgent = useCallback(() => {
    const sel = nodesRef.current.filter((n) => n.selected);
    if (sel.length === 0) {
      openCanvasAgent();
      return;
    }
    if (sel.length === 1) {
      openCanvasAgent({ token: `@节点:${sel[0].id} ` });
      return;
    }
    openCanvasAgent({ pulseTray: true });
  }, []);

  /* 画布 v3：节点底栏「发给 Agent」留在画布左侧面板中协作精修，不再跳离画布页 */
  const openNodeChat = useCallback(
    async (nodeId: string) => {
      sendNodeToAgent(nodeId);
    },
    [sendNodeToAgent],
  );

  /* ── v3 双向实时 Agent ⇄ 画布协同通道 ──────────────────────────────────── */
  // 1. 画布上下文名称发布 + 容器宽度监听（用于大纲与左侧 Agent 面板共存）
  useEffect(() => {
    setCtxCanvas({ cid, name: projectName || "未命名画布" });
  }, [cid, projectName]);

  // 1.5 注册发消息前刷盘屏障（消除 500ms 自动保存防抖与 POST /api/chat 竞态）
  useEffect(() => {
    return registerCanvasSaveBarrier(cid, async () => {
      if (!initializedRef.current) return true;
      if (conflictLockRef.current) return false;
      const fp = persistentGraphFingerprint(
        nameRef.current,
        nodesRef.current,
        edgesRef.current,
      );
      if (
        fp === lastSavedFpRef.current &&
        !inFlightSavePromiseRef.current &&
        mutationActiveRef.current === 0
      ) {
        return true;
      }
      return runInMutationLane(() => flushSaveRef.current({ insideMutation: true }));
    });
  }, [cid, runInMutationLane]);

  useEffect(() => {
    if (loading || loadErr) return;
    const el = wrapperRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    setCanvasWidth(el.clientWidth || 1200);
    const ro = new ResizeObserver(() => {
      setCanvasWidth(el.clientWidth || 1200);
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, [loading, loadErr]);

  // 窄画布（< 760px）展开左侧 Agent 面板时自动收起分镜大纲，避免双抽屉挤占画布
  useEffect(() => {
    if (canvasWidth < 760 && !busState.canvasPanelCollapsed && outlineOpen) {
      setOutlineOpen(false);
    }
  }, [canvasWidth, busState.canvasPanelCollapsed, outlineOpen]);

  // 2. IME 输入法合成态追踪（依赖 loading/loadErr 确保挂到已渲染容器；中文输入期间延迟远端同步防断词）
  useEffect(() => {
    if (loading || loadErr) return;
    const el = wrapperRef.current;
    if (!el) return;
    const onStart = () => {
      isComposingRef.current = true;
    };
    const onEnd = () => {
      isComposingRef.current = false;
      drainPendingSyncIfIdleRef.current?.();
    };
    el.addEventListener("compositionstart", onStart, true);
    el.addEventListener("compositionend", onEnd, true);
    return () => {
      isComposingRef.current = false;
      el.removeEventListener("compositionstart", onStart, true);
      el.removeEventListener("compositionend", onEnd, true);
    };
  }, [loading, loadErr]);

  // 3. 发布实时选中节点到 assistantBus（供左侧 Agent 面板 Lovart Selection Tray 使用）
  useEffect(() => {
    const hydratedAll = store.getHydratedAll();
    const selItems: CanvasSelItem[] = nodes
      .filter((n) => n.selected)
      .map((n) => {
        const h = hydratedAll[n.id];
        return {
          id: n.id,
          type: n.type || "video",
          title: defaultNodeDisplayTitle(n),
          thumb: resolveNodePreviewFile(n, h),
          role: typeof n.data?.role === "string" ? n.data.role : undefined,
          status: h?.status,
        };
      });
    setCanvasSelection(cid, selItems);
  }, [cid, nodes, hydratedVer, store]);

  // 4. 节流 250ms 发布节点索引表（供 Markdown / 用户气泡 / 工具卡 / @Picker 渲染可读名称）
  useEffect(() => {
    const tm = window.setTimeout(() => {
      const hydratedAll = store.getHydratedAll();
      const idx: Record<string, CanvasNodeIndexEntry> = {};
      for (const n of nodesRef.current) {
        const h = hydratedAll[n.id];
        idx[n.id] = {
          title: defaultNodeDisplayTitle(n),
          type: n.type || "video",
          thumb: resolveNodePreviewFile(n, h),
          role: typeof n.data?.role === "string" ? n.data.role : undefined,
        };
      }
      setCanvasNodeIndex(idx);
    }, 250);
    return () => window.clearTimeout(tm);
  }, [nodes, hydratedVer, store]);

  // 5. 订阅从 ChatView 点击 @节点:<id> 胶囊发出的聚焦请求
  useEffect(() => {
    return subscribeCanvasFocus((nodeId) => {
      focusNode(nodeId);
    });
  }, [focusNode]);

  // 6. Agent 新增节点渲染后实测防重叠微调（累积批次、避让拖拽/IME、并约束在父分区边界内）
  const schedulePostMeasureOverlapNudge = useCallback(
    (addedIds: string[]) => {
      if (addedIds.length === 0) return;
      for (const id of addedIds) pendingOverlapNudgeIdsRef.current.add(id);
      if (overlapNudgeTimerRef.current) window.clearTimeout(overlapNudgeTimerRef.current);
      const runNudge = () => {
        overlapNudgeTimerRef.current = null;
        if (unmountedRef.current || conflictLockRef.current) {
          pendingOverlapNudgeIdsRef.current.clear();
          return;
        }
        if (isDraggingRef.current || isComposingRef.current) {
          overlapNudgeTimerRef.current = window.setTimeout(runNudge, 240);
          return;
        }
        const batchIds = Array.from(pendingOverlapNudgeIdsRef.current);
        pendingOverlapNudgeIdsRef.current.clear();
        if (batchIds.length === 0) return;

        const cur = nodesRef.current;
        const addedSet = new Set(batchIds);
        const sectionsById = new Map(
          cur.filter((n) => n.type === "section").map((n) => [n.id, n]),
        );
        const byParent = new Map<string, CanvasFlowNode[]>();
        for (const n of cur) {
          if (n.type === "section") continue;
          const pk = n.parentId || "__root__";
          const arr = byParent.get(pk) || [];
          arr.push(n);
          byParent.set(pk, arr);
        }
        const adjustments = new Map<string, { x: number; y: number }>();
        const sectionGrow = new Map<string, { width: number; height: number }>();

        for (const [pk, siblings] of byParent.entries()) {
          const parentSec = pk !== "__root__" ? sectionsById.get(pk) : undefined;
          const secW = parentSec
            ? Math.max(
                SECTION_MIN_W,
                Number(parentSec.style?.width) || Number(parentSec.data?.expanded_width) || 460,
              )
            : Infinity;
          const secH = parentSec
            ? Math.max(
                SECTION_MIN_H,
                Number(parentSec.style?.height) || Number(parentSec.data?.expanded_height) || 360,
              )
            : Infinity;
          let needSecW = secW;
          let needSecH = secH;

          const placed: Array<{ id: string; x: number; y: number; w: number; h: number }> = [];
          for (const s of siblings) {
            if (addedSet.has(s.id)) continue;
            const box = estimateNodeBox(s);
            placed.push({ id: s.id, x: s.position.x, y: s.position.y, w: box.w, h: box.h });
          }
          for (const s of siblings) {
            if (!addedSet.has(s.id)) continue;
            const box = estimateNodeBox(s);
            let x = parentSec ? Math.max(20, s.position.x) : s.position.x;
            let y = parentSec ? Math.max(56, s.position.y) : s.position.y;
            let moved = x !== s.position.x || y !== s.position.y;
            for (let guard = 0; guard < 12; guard++) {
              const hit = placed.find((p) =>
                rectsOverlapWithGap({ x, y, w: box.w, h: box.h }, p, 16),
              );
              if (!hit) break;
              y = Math.round(hit.y + hit.h + 28);
              moved = true;
            }
            if (parentSec) {
              const maxAllowedX = Math.max(20, secW - box.w - 20);
              if (x > maxAllowedX && s.extent === "parent") {
                x = maxAllowedX;
                moved = true;
              }
              if (y + box.h + 28 > needSecH) needSecH = Math.ceil(y + box.h + 28);
              if (x + box.w + 24 > needSecW) needSecW = Math.ceil(x + box.w + 24);
            }
            if (moved) adjustments.set(s.id, { x, y });
            placed.push({ id: s.id, x, y, w: box.w, h: box.h });
          }
          if (parentSec && !parentSec.data?.collapsed && (needSecW > secW || needSecH > secH)) {
            sectionGrow.set(parentSec.id, { width: needSecW, height: needSecH });
          }
        }
        if (adjustments.size === 0 && sectionGrow.size === 0) return;
        setNodes((prev) =>
          prev.map((n) => {
            const pos = adjustments.get(n.id);
            if (pos) return { ...n, position: pos };
            const grow = sectionGrow.get(n.id);
            if (grow && n.type === "section" && !n.data?.collapsed) {
              return {
                ...n,
                style: { ...n.style, width: grow.width, height: grow.height },
                data: { ...n.data, expanded_width: grow.width, expanded_height: grow.height },
              };
            }
            return n;
          }),
        );
      };
      overlapNudgeTimerRef.current = window.setTimeout(runNudge, 220);
    },
    [setNodes],
  );

  // 7. 远端 canvas_sync 执行器（单一 post-await 闸门 + 冲突锁保护 + 协作者安全 Undo + 防晕动镜头）
  const queuePendingSync = useCallback((ev: CanvasSyncEvent) => {
    const prev = pendingSyncRef.current;
    pendingSyncRef.current =
      prev && prev.cid === ev.cid ? coalesceCanvasSyncEvents(prev, ev) : ev;
  }, []);

  const runMergedRemotePull = useCallback(
    async (ev: CanvasSyncEvent) => {
      if (unmountedRef.current || !initializedRef.current || ev.cid !== cid) return;
      // 存在未解决冲突时绝对锁死，绝不由后续 canvas_sync 静默清空冲突或覆盖 Agent 修改
      if (conflictLockRef.current) return;

      if (syncInFlightRef.current) {
        queuePendingSync(ev);
        return;
      }

      const busyLocal =
        isDraggingRef.current ||
        isComposingRef.current ||
        mutationActiveRef.current > 0 ||
        Boolean(inFlightSavePromiseRef.current);
      if (busyLocal) {
        queuePendingSync(ev);
        if (syncDeferRetriesRef.current < MAX_SYNC_DEFER_RETRIES) {
          syncDeferRetriesRef.current += 1;
          if (pendingSyncTimerRef.current) window.clearTimeout(pendingSyncTimerRef.current);
          pendingSyncTimerRef.current = window.setTimeout(() => {
            pendingSyncTimerRef.current = null;
            const next = pendingSyncRef.current;
            pendingSyncRef.current = null;
            if (next) void runMergedRemotePull(next);
          }, 240);
        } else if (pendingSyncTimerRef.current) {
          // 达到延迟重试上限（6s）后停止空转定时器，待写通道/拖拽/IME 结束时由 drainPendingSyncIfIdle 立即触发
          window.clearTimeout(pendingSyncTimerRef.current);
          pendingSyncTimerRef.current = null;
        }
        return;
      }

      syncDeferRetriesRef.current = 0;

      // 在任何 await（含 /rev 与 /canvas）之前即抢占单飞锁与 epoch 快照，杜绝并发双拉
      syncInFlightRef.current = true;
      const epochAtPullStart = mutationEpochRef.current;
      try {
        if (ev.source === "turn_done") {
          if (agentAuraTimerRef.current) window.clearTimeout(agentAuraTimerRef.current);
          agentAuraTimerRef.current = window.setTimeout(() => {
            store.clearAgentActive();
          }, 900);
          let revInfo: { rev: number; updated_at: number };
          try {
            revInfo = await getCanvasRev(cid);
          } catch {
            return;
          }
          if (unmountedRef.current || conflictLockRef.current) return;
          if (revInfo.rev <= revRef.current) {
            resetAgentTurnUndo();
            return;
          }
        } else if (ev.rev > 0 && ev.rev <= revRef.current) {
          if (ev.active === false) {
            if (agentAuraTimerRef.current) window.clearTimeout(agentAuraTimerRef.current);
            store.clearAgentActive();
          }
          return;
        }

        const srv = await getCanvas(cid);

        // 单一 post-await 合入闸门：任意本地编辑/保存/拖拽/IME/冲突发生均重新排队，绝不强行写穿
        if (unmountedRef.current || conflictLockRef.current) return;
        if (
          epochAtPullStart !== mutationEpochRef.current ||
          mutationActiveRef.current > 0 ||
          Boolean(inFlightSavePromiseRef.current) ||
          isDraggingRef.current ||
          isComposingRef.current
        ) {
          queuePendingSync(ev);
          return;
        }

        if (srv.rev <= revRef.current) {
          if (srv.rev === revRef.current && srv.hydrated) {
            store.replaceHydrated(srv.hydrated);
          }
          if (ev.source === "turn_done") {
            resetAgentTurnUndo();
          }
          return;
        }

        const prevDataCount = nodesRef.current.filter((n) => n.type !== "section").length;
        const prevIdSet = new Set(nodesRef.current.map((n) => n.id));
        const localSnap: CanvasGraphSnapshot = {
          name: nameRef.current,
          nodes: serializeNodes(nodesRef.current),
          edges: serializeEdges(edgesRef.current),
        };
        const serverSnap: CanvasGraphSnapshot = {
          name: srv.name || nameRef.current,
          nodes: srv.nodes || [],
          edges: srv.edges || [],
        };

        const merged = threeWayMerge(lastSavedGraphRef.current, localSnap, serverSnap);

        // 先检查语义冲突再动任何状态：有冲突时保留原 revRef、lastSavedGraphRef 与本地草稿直到用户显式解决
        if (merged.conflicts.length > 0) {
          const conflictTitles = merged.conflicts
            .slice(0, 3)
            .map((id) => {
              const n = nodesRef.current.find((x) => x.id === id);
              return n ? defaultNodeDisplayTitle(n) : id;
            })
            .join("、");
          conflictLockRef.current = true;
          setSaveState("conflict");
          setCanvasConflict({
            detail: conflictTitles
              ? `节点「${conflictTitles}」在本地与 Agent 中均有修改，请选择保留版本`
              : "画布存在与 Agent 的同节点并发编辑冲突，你的本地草稿已保留",
            currentRev: srv.rev,
            serverCanvas: srv,
          });
          if (ev.source === "turn_done") {
            resetAgentTurnUndo();
          }
          return;
        }

        const nextFlowNodes = preserveTransientFlowProps(
          hydrateFlowNodes(merged.nodes),
          nodesRef.current,
        );
        const nextFlowEdges = hydrateFlowEdges(merged.edges);
        const newlyAddedIds = nextFlowNodes
          .filter((n) => !prevIdSet.has(n.id))
          .map((n) => n.id);
        const mergedSnap: CanvasGraphSnapshot = {
          name: merged.name,
          nodes: serializeNodes(nextFlowNodes),
          edges: serializeEdges(nextFlowEdges),
        };

        // 仅按 ev.changes 声明的 Agent 改动 ID 构建增量 Undo（绝不误伤同窗口协作者新增/编辑节点）
        const { nodeIds: agentTouchedNodes, edgeIds: agentTouchedEdges } =
          extractAgentTouchedIds(ev, localSnap, mergedSnap);
        if (agentTouchedNodes.size > 0 || agentTouchedEdges.size > 0) {
          finalizePendingUndo();
          pushScopedAgentUndo(localSnap, mergedSnap, agentTouchedNodes, agentTouchedEdges, {
            layoutOnly: Boolean(ev.changes?.layout_only),
          });
        }

        // 递增 mutationEpochRef 阻止并发在途的 /status 覆盖本次更新后的 hydration
        mutationEpochRef.current += 1;
        revRef.current = srv.rev;
        checkedServerRevRef.current = srv.rev;
        highestSyncStatusRevRef.current = Math.max(highestSyncStatusRevRef.current, srv.rev);
        highestSyncActiveRevRef.current = Math.max(highestSyncActiveRevRef.current, srv.rev);
        lastSavedGraphRef.current = serverSnap;
        lastSavedUserFpRef.current = userEditableGraphFingerprint(
          serverSnap.name,
          serverSnap.nodes,
          serverSnap.edges,
        );

        setProjectName(merged.name);
        nameRef.current = merged.name;
        nodesRef.current = nextFlowNodes;
        edgesRef.current = nextFlowEdges;
        setNodes(nextFlowNodes);
        setEdges(nextFlowEdges);
        store.setGraphSnapshot(nextFlowNodes, nextFlowEdges);
        if (srv.hydrated) {
          store.replaceHydrated(srv.hydrated);
        }
        const effectiveStatusesRev =
          typeof ev.statuses_rev === "number" ? ev.statuses_rev : ev.rev;
        if (
          ev.statuses &&
          effectiveStatusesRev >= srv.rev &&
          effectiveStatusesRev >= highestSyncStatusRevRef.current
        ) {
          store.patchStatuses(ev.statuses);
        }

        if (merged.mergedDiffersFromServer) {
          // 保留服务端 fp 作脏检测基准，让正常保存去重将合并结果写回服务端
          lastSavedFpRef.current = JSON.stringify({
            name: serverSnap.name,
            nodes: serverSnap.nodes,
            edges: serverSnap.edges,
          });
          conflictLockRef.current = false;
          setCanvasConflict(null);
          setSaveState("dirty");
        } else {
          markGraphSaved(merged.name, nextFlowNodes, nextFlowEdges);
          conflictLockRef.current = false;
          setCanvasConflict(null);
          setSaveState("saved");
        }

        // 入场轻动效 + 克制蓝色光晕 + 防重叠微调（防御性数组守卫防数值 changes 崩溃）
        const touchedIds = Array.from(
          new Set([
            ...newlyAddedIds,
            ...asStringArray(ev.changes?.updated_nodes),
            ...asStringArray(ev.focus_node_ids),
          ]),
        ).filter((id) => nextFlowNodes.some((n) => n.id === id));

        if (newlyAddedIds.length > 0 && !ev.replayed) {
          store.markAgentEnter(newlyAddedIds, 420);
          schedulePostMeasureOverlapNudge(newlyAddedIds);
        }
        if (ev.active === false || ev.source === "turn_done") {
          if (agentAuraTimerRef.current) window.clearTimeout(agentAuraTimerRef.current);
          store.clearAgentActive();
        } else if (touchedIds.length > 0 && !ev.replayed) {
          store.addAgentActive(touchedIds);
          if (agentAuraTimerRef.current) window.clearTimeout(agentAuraTimerRef.current);
          agentAuraTimerRef.current = window.setTimeout(() => {
            if (!busState.canvasAgentBusy?.busy) store.clearAgentActive();
          }, 2200);
        }

        if (ev.active || ev.batch_id || ev.task_id || store.hasActiveJobs()) {
          batchPollingUntilRef.current = Math.max(
            batchPollingUntilRef.current,
            Date.now() + 60_000,
          );
          setHasActiveJobs(true);
        }

        // 防晕动镜头策略：空白画布 0 -> N 首次自动 fitView（或显式全图排版 fit==="all" 且近期未手动平移），其余仅弹轻胶囊
        const nextDataCount = nextFlowNodes.filter((n) => n.type !== "section").length;
        if (
          (prevDataCount === 0 && nextDataCount > 0) ||
          (ev.fit === "all" && ev.op === "layout" && Date.now() - lastUserPanAtRef.current > 1500)
        ) {
          requestAnimationFrame(() => {
            void rfRef.current.fitView({ padding: 0.16, maxZoom: 0.95, duration: 360 });
          });
        } else if (
          !ev.replayed &&
          touchedIds.length > 0 &&
          Date.now() - lastUserPanAtRef.current > 1200
        ) {
          setAgentUpdatePill({ count: touchedIds.length, focusIds: touchedIds });
          if (agentUpdatePillTimerRef.current) window.clearTimeout(agentUpdatePillTimerRef.current);
          agentUpdatePillTimerRef.current = window.setTimeout(() => {
            setAgentUpdatePill(null);
          }, 12000);
        }

        if (ev.source === "turn_done") {
          resetAgentTurnUndo();
        }
      } catch {
        /* 远端拉取偶发失败静默忽略，由下一次 sync 或兜底轮询自愈 */
      } finally {
        syncInFlightRef.current = false;
        const queued = pendingSyncRef.current;
        if (queued && !unmountedRef.current && !conflictLockRef.current) {
          pendingSyncRef.current = null;
          if (pendingSyncTimerRef.current) window.clearTimeout(pendingSyncTimerRef.current);
          pendingSyncTimerRef.current = window.setTimeout(() => {
            pendingSyncTimerRef.current = null;
            void runMergedRemotePull(queued);
          }, 120);
        }
      }
    },
    [
      cid,
      store,
      queuePendingSync,
      finalizePendingUndo,
      pushScopedAgentUndo,
      resetAgentTurnUndo,
      setNodes,
      setEdges,
      markGraphSaved,
      schedulePostMeasureOverlapNudge,
      busState.canvasAgentBusy?.busy,
    ],
  );

  drainPendingSyncIfIdleRef.current = () => {
    if (
      unmountedRef.current ||
      conflictLockRef.current ||
      syncInFlightRef.current ||
      isDraggingRef.current ||
      isComposingRef.current ||
      mutationActiveRef.current > 0 ||
      Boolean(inFlightSavePromiseRef.current)
    ) {
      return;
    }
    const next = pendingSyncRef.current;
    if (!next) return;
    pendingSyncRef.current = null;
    syncDeferRetriesRef.current = 0;
    if (pendingSyncTimerRef.current) {
      window.clearTimeout(pendingSyncTimerRef.current);
      pendingSyncTimerRef.current = null;
    }
    void runMergedRemotePull(next);
  };

  const scheduleRemoteSync = useCallback(
    (ev: CanvasSyncEvent) => {
      if (ev.cid !== cid || unmountedRef.current) return;
      lastSyncReceivedAtRef.current = Date.now();
      // 先做陈旧校验：落后于当前 revRef 的旧事件绝不覆盖新 hydration/状态
      if (ev.source !== "turn_done" && ev.rev > 0 && ev.rev < revRef.current) {
        return;
      }
      const evRev = ev.rev > 0 ? ev.rev : 0;
      const evStatusesRev = typeof ev.statuses_rev === "number" ? ev.statuses_rev : evRev;
      const evActiveRev = typeof ev.active_rev === "number" ? ev.active_rev : evRev;
      const canApplyStatus =
        evStatusesRev === 0
          ? highestSyncStatusRevRef.current <= revRef.current
          : evStatusesRev >= Math.max(revRef.current, highestSyncStatusRevRef.current);
      const canApplyActive =
        ev.source === "turn_done" ||
        evActiveRev === 0 ||
        evActiveRev >= Math.max(revRef.current, highestSyncActiveRevRef.current);

      if (canApplyActive) {
        if (ev.active !== undefined && evActiveRev > highestSyncActiveRevRef.current) {
          highestSyncActiveRevRef.current = evActiveRev;
        }
        if (ev.active === false || ev.source === "turn_done") {
          if (agentAuraTimerRef.current) window.clearTimeout(agentAuraTimerRef.current);
          store.clearAgentActive();
        }
        if (ev.active || ev.batch_id || ev.task_id) {
          batchPollingUntilRef.current = Math.max(
            batchPollingUntilRef.current,
            Date.now() + 60_000,
          );
          setHasActiveJobs(true);
        }
        if (ev.active !== false && ev.source !== "turn_done" && !ev.replayed) {
          const immediateIds = [
            ...asStringArray(ev.focus_node_ids),
            ...asStringArray(ev.changes?.updated_nodes),
          ];
          if (immediateIds.length > 0) {
            store.addAgentActive(immediateIds);
          }
        }
      }
      if (ev.statuses && canApplyStatus) {
        if (evStatusesRev > highestSyncStatusRevRef.current) {
          highestSyncStatusRevRef.current = evStatusesRev;
        }
        store.patchStatuses(ev.statuses);
      }

      if (conflictLockRef.current) return;
      queuePendingSync(ev);

      if (pendingSyncTimerRef.current) window.clearTimeout(pendingSyncTimerRef.current);
      pendingSyncTimerRef.current = window.setTimeout(() => {
        pendingSyncTimerRef.current = null;
        const next = pendingSyncRef.current;
        pendingSyncRef.current = null;
        if (next) void runMergedRemotePull(next);
      }, 120);
    },
    [cid, store, queuePendingSync, runMergedRemotePull],
  );
  scheduleRemoteSyncRef.current = scheduleRemoteSync;

  useEffect(() => {
    return subscribeCanvasSync(scheduleRemoteSync);
  }, [scheduleRemoteSync]);

  // 8. Agent 运行期 5s 轻量 /rev 兜底 + 轮次结束收尾拉取 + 切回标签页时轻量 /rev 对账
  const isAgentBusy = Boolean(
    busState.canvasAgentBusy?.cid === cid && busState.canvasAgentBusy.busy,
  );
  useEffect(() => {
    let alive = true;
    const checkRev = () => {
      if (!alive || unmountedRef.current || !initializedRef.current) return;
      if (document.hidden || isIntranetOffline() || conflictLockRef.current) return;
      void getCanvasRev(cid)
        .then((r) => {
          if (!alive || unmountedRef.current || conflictLockRef.current) return;
          if (r.rev > revRef.current) {
            scheduleRemoteSync({
              cid,
              rev: r.rev,
              op: "poll_rev",
              source: "live",
            });
          }
        })
        .catch(() => {});
    };

    const wasBusy = prevAgentBusyRef.current;
    prevAgentBusyRef.current = isAgentBusy;
    if (wasBusy && !isAgentBusy) {
      // Agent 刚结束本轮：做一次最终收尾拉取，在拉取完成后才复位 turnUndoPushedRef 并清光晕
      scheduleRemoteSync({
        cid,
        rev: -1,
        op: "turn_done",
        active: false,
        source: "turn_done",
      });
    }

    const onFocusOrVis = () => {
      if (!document.hidden) checkRev();
    };
    window.addEventListener("focus", onFocusOrVis);
    document.addEventListener("visibilitychange", onFocusOrVis);

    const tm = isAgentBusy
      ? window.setInterval(() => {
          if (Date.now() - lastSyncReceivedAtRef.current < 4000) return;
          checkRev();
        }, 5000)
      : null;

    return () => {
      alive = false;
      if (tm != null) window.clearInterval(tm);
      window.removeEventListener("focus", onFocusOrVis);
      document.removeEventListener("visibilitychange", onFocusOrVis);
    };
  }, [cid, isAgentBusy, scheduleRemoteSync]);

  // 清理全部同步与动效定时器
  useEffect(() => {
    return () => {
      pendingSyncRef.current = null;
      pendingOverlapNudgeIdsRef.current.clear();
      if (pendingSyncTimerRef.current) {
        window.clearTimeout(pendingSyncTimerRef.current);
        pendingSyncTimerRef.current = null;
      }
      if (agentAuraTimerRef.current) {
        window.clearTimeout(agentAuraTimerRef.current);
        agentAuraTimerRef.current = null;
      }
      if (agentUpdatePillTimerRef.current) {
        window.clearTimeout(agentUpdatePillTimerRef.current);
        agentUpdatePillTimerRef.current = null;
      }
      if (overlapNudgeTimerRef.current) {
        window.clearTimeout(overlapNudgeTimerRef.current);
        overlapNudgeTimerRef.current = null;
      }
      store.dispose();
    };
  }, [store]);

  const handleToggleOutline = useCallback(() => {
    setOutlineOpen((prev) => {
      const next = !prev;
      if (next && canvasWidth < 760 && !busState.canvasPanelCollapsed) {
        setCanvasPanelCollapsed(true);
      }
      return next;
    });
  }, [canvasWidth, busState.canvasPanelCollapsed]);

  const handleToggleAgentDock = useCallback(() => {
    if (!isDesktopLayout()) {
      if (outlineOpen) setOutlineOpen(false);
      openAssistant();
      return;
    }
    if (busState.canvasPanelCollapsed && canvasWidth < 760 && outlineOpen) {
      setOutlineOpen(false);
    }
    toggleCanvasPanel();
  }, [busState.canvasPanelCollapsed, canvasWidth, outlineOpen]);

  const navigateWithUnsavedGuard = useCallback(
    async (targetView: string, targetParam?: string) => {
      if (leavingGuardRef.current) return;
      leavingGuardRef.current = true;
      try {
        const hasUnsavedBefore =
          initializedRef.current &&
          (conflictLockRef.current ||
            persistentGraphFingerprint(nameRef.current, nodesRef.current, edgesRef.current) !==
              lastSavedFpRef.current ||
            Boolean(inFlightSavePromiseRef.current));
        let savedOk = true;
        if (conflictLockRef.current) {
          savedOk = false;
        } else if (initializedRef.current) {
          savedOk = await flushSave({ includeViewportOnly: true });
        }
        if (unmountedRef.current) return;
        const stillUnsaved =
          conflictLockRef.current ||
          (!savedOk &&
            (hasUnsavedBefore ||
              persistentGraphFingerprint(nameRef.current, nodesRef.current, edgesRef.current) !==
                lastSavedFpRef.current));
        if (stillUnsaved) {
          const confirmed = await askConfirm({
            title: "画布仍有未解决的冲突或未保存修改",
            desc: "现在离开将丢失当前本地未保存的改动，确定离开吗？",
            confirmText: "放弃修改并离开",
            danger: true,
          });
          if (!confirmed || unmountedRef.current) return;
          discardOnUnmountRef.current = true;
          pendingSaveRef.current = { graph: false, viewport: false };
          if (saveTimerRef.current) {
            window.clearTimeout(saveTimerRef.current);
            saveTimerRef.current = null;
          }
          if (viewportTimerRef.current) {
            window.clearTimeout(viewportTimerRef.current);
            viewportTimerRef.current = null;
          }
        }
        navigate(targetView, targetParam);
      } finally {
        leavingGuardRef.current = false;
      }
    },
    [flushSave, navigate],
  );

  const openJobDetail = useCallback(
    (jobId: string) => {
      void navigateWithUnsavedGuard("jobs", jobId);
    },
    [navigateWithUnsavedGuard],
  );

  const extractFrameAndDerive = useCallback(
    async (sourceNodeId: string, req: ExtractFrameRequest) => {
      const srcNode = nodesRef.current.find((n) => n.id === sourceNodeId);
      if (!srcNode) return;
      const sourceJob = srcNode.data.job_id || store.getHydrated(sourceNodeId)?.job_id;
      if (!sourceJob) {
        toast("该视频尚未绑定工单，无法提取帧");
        return;
      }

      store.setBusy(sourceNodeId, "extracting");
      try {
        const check = await verifyVideoFrameReady(req.videoEl, req.fps || DEFAULT_FPS);
        if (!check.ok) {
          toast(check.reason || "当前画面尚未解码完成，请微调后再取帧");
          return;
        }
        let allowBlack = false;
        if (check.isNearBlack) {
          const ok = await askConfirm({
            title: "当前时间点画面接近全黑",
            desc: "检测到该帧几乎全黑（可能是片头或转场黑场）。建议取消并用「-1帧 / +1帧」微调时间点后再取帧，仍要使用这一帧吗？",
            confirmText: "仍要使用",
            cancelText: "取消去微调",
          });
          if (!ok) return;
          allowBlack = true;
        }

        const runExtract = (forceBlack: boolean) =>
          extractCanvasFrame(cid, {
            source_job: sourceJob,
            version_key: req.version_key,
            slot: req.slot,
            tid: req.tid,
            file: req.file,
            timestamp_s: check.timestamp_s,
            prefer_clean: req.prefer_clean,
            ...(forceBlack ? { allow_black: true } : {}),
          });

        let res;
        try {
          res = await runExtract(allowBlack);
        } catch (err) {
          if (
            err instanceof CanvasApiError &&
            err.status === 422 &&
            !allowBlack &&
            /黑/.test(err.message)
          ) {
            const ok = await askConfirm({
              title: "检测到黑场帧",
              desc: `${err.message}\n\n建议取消并微调时间点后再试，或确认强制使用这一帧。`,
              confirmText: "强制使用",
              cancelText: "取消去微调",
            });
            if (!ok) return;
            res = await runExtract(true);
          } else {
            throw err;
          }
        }

        pushUndoSnapshot();
        const { framePos, videoPos } = planDerivationBranchLayout(srcNode, nodesRef.current);
        const frameId = newNodeId("frm");
        const vidId = newNodeId("vid");

        const frameNode: CanvasFlowNode = {
          id: frameId,
          type: "image",
          position: framePos,
          data: {
            title: `抽帧 ${check.timestamp_s.toFixed(2)}s`,
            origin: "frame",
            image_role: "frame",
            asset_file: res.file,
            asset_sha256: res.sha256,
            width: res.width,
            height: res.height,
            aspect: res.aspect,
            provenance: {
              ...(res.provenance || {}),
              source_job: sourceJob,
              source_node_id: sourceNodeId,
              source_title: req.sourceLabel || srcNode.data.title || sourceJob,
              version_key: req.version_key,
              slot: req.slot,
              tid: req.tid,
              timestamp_s: check.timestamp_s,
              sha256: res.sha256,
              clean_clip_used: res.clean_clip_used,
            },
          },
        };

        const count = nodesRef.current.filter((n) => n.type === "video").length + 1;
        const derivedVideoNode: CanvasFlowNode = {
          id: vidId,
          type: "video",
          position: videoPos,
          selected: true,
          data: {
            title: `派生镜头 S${String(count).padStart(2, "0")}`,
            shot_code: `S${String(count).padStart(2, "0")}`,
            model: "h3",
            aspect: res.aspect,
            duration: 5,
            draft_prompt: "",
          },
        };

        const linkEdge: CanvasFlowEdge = {
          id: newNodeId("e"),
          type: "semantic",
          source: frameId,
          target: vidId,
          sourceHandle: "out",
          targetHandle: "first_frame",
        };

        setNodes((prev) => [
          ...prev.map((n) => (n.selected ? { ...n, selected: false } : n)),
          frameNode,
          derivedVideoNode,
        ]);
        setEdges((prev) => [...prev, linkEdge]);

        requestAnimationFrame(() => {
          const midX = (framePos.x + videoPos.x + 324) / 2;
          const midY = framePos.y + 180;
          void rfRef.current.setCenter(midX, midY, {
            zoom: Math.min(rfRef.current.getZoom(), 0.92),
            duration: 320,
          });
        });

        toast(
          res.is_near_black
            ? "已截取该帧（画面偏暗，请确认效果）并创建首帧派生视频"
            : res.clean_clip_used
              ? "已从无字幕干净分镜取帧，并自动锁帧对齐画幅"
              : "已截取当前帧，并创建首帧锁帧视频节点",
        );
      } catch (e) {
        toast(e instanceof Error ? e.message : "取帧失败，请重试");
      } finally {
        store.setBusy(sourceNodeId, null);
      }
    },
    [cid, store, pushUndoSnapshot, setNodes, setEdges],
  );

  const registerVideoElement = useCallback(
    (nodeId: string, el: HTMLVideoElement | null, fps = DEFAULT_FPS) => {
      if (el) videoRegistryRef.current.set(nodeId, { el, fps });
      else videoRegistryRef.current.delete(nodeId);
    },
    [],
  );

  const modalOverlayOpen =
    importOpen || Boolean(libraryModal) || Boolean(lightbox) || Boolean(busState.confirmModal);

  /* ── 键盘快捷键（严守输入框/IME 隔离 + 模态/确认弹窗隔离 + ⌘G/⇧⌘G/⇧⌘L/⌘Z/⌘D/K/,/.） ── */
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (
        e.isComposing ||
        isEditableTarget(e.target) ||
        modalOverlayOpen ||
        Boolean(document.querySelector('[role="dialog"]:not([inert]):not([aria-hidden="true"])'))
      ) {
        return;
      }
      const activeEl = document.activeElement;
      if (
        activeEl instanceof HTMLElement &&
        activeEl !== document.body &&
        activeEl !== document.documentElement &&
        Boolean(wrapperRef.current) &&
        !wrapperRef.current!.contains(activeEl)
      ) {
        return;
      }
      if (e.key === "Escape") {
        setQuickSpawn(null);
        setSpotlightMenu(null);
        setShowShortcuts(false);
        return;
      }

      const mod = e.metaKey || e.ctrlKey;
      const lower = e.key.toLowerCase();

      if (mod && lower === "z") {
        e.preventDefault();
        if (e.shiftKey) handleRedo();
        else handleUndo();
        return;
      }
      if (mod && lower === "y") {
        e.preventDefault();
        handleRedo();
        return;
      }
      if (mod && lower === "d") {
        e.preventDefault();
        const selIds = nodesRef.current.filter((n) => n.selected).map((n) => n.id);
        if (selIds.length > 0) duplicateNodes(selIds);
        return;
      }
      if (mod && lower === "g") {
        e.preventDefault();
        if (e.shiftKey) {
          const sec = nodesRef.current.find((n) => n.selected && n.type === "section");
          if (sec) ungroupSection(sec.id);
        } else {
          groupSelection();
        }
        return;
      }
      if (mod && e.shiftKey && lower === "l") {
        e.preventDefault();
        handleAutoLayout();
        return;
      }
      if (mod && !e.shiftKey && !e.altKey && lower === "l") {
        const selCount = nodesRef.current.filter((n) => n.selected).length;
        if (selCount > 0) {
          e.preventDefault();
          sendSelectionToAgent();
          return;
        }
      }

      if (!mod && !e.altKey && e.shiftKey && (e.code === "Digit1" || e.key === "!")) {
        e.preventDefault();
        void rfRef.current.fitView({ padding: 0.16, duration: 240 });
        return;
      }
      if (!mod && !e.altKey && e.shiftKey && (e.code === "Digit0" || e.key === ")")) {
        e.preventDefault();
        const vp = rfRef.current.getViewport();
        void rfRef.current.setViewport({ x: vp.x, y: vp.y, zoom: 1 }, { duration: 200 });
        return;
      }

      if (!mod && !e.altKey) {
        const selectedVideoNode = nodesRef.current.find(
          (n) =>
            n.selected &&
            (n.type === "video" || n.type === "imported_film" || n.type === "smart_film"),
        );
        if (!selectedVideoNode) return;
        const entry = videoRegistryRef.current.get(selectedVideoNode.id);
        if (!entry) return;

        if (lower === "k") {
          e.preventDefault();
          if (entry.el.paused) void entry.el.play().catch(() => {});
          else entry.el.pause();
          return;
        }
        if (e.key === "," || e.key === "[") {
          if (entry.el.paused) {
            e.preventDefault();
            stepVideoFrame(entry.el, -1, entry.fps);
          }
          return;
        }
        if (e.key === "." || e.key === "]") {
          if (entry.el.paused) {
            e.preventDefault();
            stepVideoFrame(entry.el, 1, entry.fps);
          }
        }
      }
    };

    const onPaste = (e: ClipboardEvent) => {
      if (
        isEditableTarget(e.target) ||
        modalOverlayOpen ||
        Boolean(document.querySelector('[role="dialog"]:not([inert]):not([aria-hidden="true"])'))
      ) {
        return;
      }
      const dt = e.clipboardData;
      if (!dt) return;
      const imgFiles: File[] = [];
      for (const item of Array.from(dt.items)) {
        if (item.kind === "file" && item.type.startsWith("image/")) {
          const f = item.getAsFile();
          if (f) imgFiles.push(f);
        }
      }
      if (imgFiles.length > 0) {
        e.preventDefault();
        void uploadImagesAt(imgFiles);
        return;
      }
      const text = dt.getData("text/plain");
      const jobRef = extractJobRefFromPaste(text);
      if (jobRef) {
        e.preventDefault();
        void handleImportJobRef(jobRef).catch((err) => {
          toast(err instanceof Error ? err.message : `带入工单「${jobRef}」失败`);
        });
      }
    };

    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("paste", onPaste);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("paste", onPaste);
    };
  }, [
    handleUndo,
    handleRedo,
    duplicateNodes,
    groupSelection,
    ungroupSection,
    handleAutoLayout,
    sendSelectionToAgent,
    modalOverlayOpen,
    uploadImagesAt,
    handleImportJobRef,
  ]);

  /* ── 桌面文件拖入画布上传（支持图片与音频） ───────────────────────────── */
  const handleDragOver = useCallback((e: React.DragEvent) => {
    if (Array.from(e.dataTransfer.types).includes("Files")) {
      e.preventDefault();
      e.dataTransfer.dropEffect = "copy";
      setDraggingFiles(true);
    }
  }, []);

  const handleDragLeave = useCallback((e: React.DragEvent) => {
    if (e.currentTarget === e.target) setDraggingFiles(false);
  }, []);

  const handleDrop = useCallback(
    (e: React.DragEvent) => {
      setDraggingFiles(false);
      const files = Array.from(e.dataTransfer.files || []);
      if (files.length === 0) return;
      e.preventDefault();
      const pos = rfRef.current.screenToFlowPosition({ x: e.clientX, y: e.clientY });
      const imgs = files.filter((f) => f.type.startsWith("image/"));
      const auds = files.filter(
        (f) => f.type.startsWith("audio/") || /\.(mp3|wav|m4a|ogg|flac)$/i.test(f.name || ""),
      );
      if (imgs.length > 0) void uploadImagesAt(imgs, pos);
      if (auds.length > 0) void uploadAudioFilesAt(auds, pos);
      if (imgs.length === 0 && auds.length === 0) {
        toast("请拖入 PNG/JPG/WebP 图片或 MP3/WAV/M4A 音频文件");
      }
    },
    [uploadImagesAt, uploadAudioFilesAt],
  );

  /* ── 双击空白画布弹出 Spotlight 快捷新建浮层 ──────────────────────────── */
  const handlePaneClick = useCallback((e: React.MouseEvent) => {
    setQuickSpawn(null);
    setShowShortcuts(false);

    const now = Date.now();
    const prev = paneClickRef.current;
    paneClickRef.current = { at: now, x: e.clientX, y: e.clientY };

    if (
      prev &&
      now - prev.at < 320 &&
      Math.hypot(e.clientX - prev.x, e.clientY - prev.y) < 10
    ) {
      paneClickRef.current = null;
      const wrap = wrapperRef.current?.getBoundingClientRect();
      if (!wrap) return;
      const menuW = 248;
      const menuH = 264;
      const localX = Math.max(12, Math.min(e.clientX - wrap.left, wrap.width - menuW - 12));
      const localY = Math.max(12, Math.min(e.clientY - wrap.top, wrap.height - menuH - 12));
      const flowPos = rfRef.current.screenToFlowPosition({ x: e.clientX, y: e.clientY });
      setSpotlightMenu({ screenX: localX, screenY: localY, flowPos });
    } else {
      setSpotlightMenu(null);
    }
  }, []);

  /* ── 顶栏标题编辑 ─────────────────────────────────────────────────────── */
  const commitTitle = () => {
    setEditingTitle(false);
    const trimmed = titleDraft.trim();
    if (trimmed && trimmed !== projectName) {
      setProjectName(trimmed);
    }
  };

  /* ── 全局冲突处理（409 画布版本冲突）──────────────────────────────────── */
  const acceptServerCanvas = async () => {
    mutationEpochRef.current += 1;
    let srv: CanvasProject | undefined;
    try {
      srv = await getCanvas(cid);
    } catch {
      srv = canvasConflict?.serverCanvas;
    }
    if (unmountedRef.current) return;
    if (srv) {
      const nextName = srv.name || projectName;
      const nextNodes = hydrateFlowNodes(srv.nodes || []);
      const nextEdges = hydrateFlowEdges(srv.edges || []);
      revRef.current = srv.rev;
      highestSyncStatusRevRef.current = srv.rev;
      highestSyncActiveRevRef.current = srv.rev;
      syncDeferRetriesRef.current = 0;
      resetAgentTurnUndo();
      setProjectName(nextName);
      nameRef.current = nextName;
      nodesRef.current = nextNodes;
      edgesRef.current = nextEdges;
      setNodes(nextNodes);
      setEdges(nextEdges);
      store.setGraphSnapshot(nextNodes, nextEdges);
      store.replaceHydrated(srv.hydrated || {});
      markGraphSaved(nextName, nextNodes, nextEdges);
      conflictLockRef.current = false;
      setCanvasConflict(null);
      setSaveState("saved");
      toast("已加载画布最新版本");
    } else {
      void loadProject();
    }
  };

  const forceSaveMyCanvas = () => {
    if (canvasConflict?.currentRev != null) {
      revRef.current = canvasConflict.currentRev;
    }
    void flushSave({ force: true });
  };

  const actions = useMemo<CanvasActions>(
    () => ({
      cid,
      store,
      updateNodeData,
      switchVideoModel,
      switchAudioMode,
      applyNode,
      generateNode,
      batchGenerate,
      pickNodeTake,
      openNodeChat,
      sendNodeToAgent,
      openJobDetail,
      extractFrameAndDerive,
      replaceNodeImage,
      uploadAudioForNode,
      cropNodeImage,
      expandJobToCanvas,
      duplicateNodes,
      deleteNode,
      deleteEdge,
      focusNode,
      openLightbox: (src, alt) => setLightbox({ src, alt }),
      resolveConflict,
      registerVideoElement,
      openLibraryPicker: (opts) =>
        setLibraryModal({ kind: opts?.kind || "persona", targetNodeId: opts?.targetNodeId }),
      openQuickChainMenu,
      wireNodesToSmartFilm,
      toggleSectionCollapse,
      ungroupSection,
    }),
    [
      cid,
      store,
      updateNodeData,
      switchVideoModel,
      switchAudioMode,
      applyNode,
      generateNode,
      batchGenerate,
      pickNodeTake,
      openNodeChat,
      sendNodeToAgent,
      openJobDetail,
      extractFrameAndDerive,
      replaceNodeImage,
      uploadAudioForNode,
      cropNodeImage,
      expandJobToCanvas,
      duplicateNodes,
      deleteNode,
      deleteEdge,
      focusNode,
      resolveConflict,
      registerVideoElement,
      openQuickChainMenu,
      wireNodesToSmartFilm,
      toggleSectionCollapse,
      ungroupSection,
    ],
  );

  const selectedNodes = useMemo(() => nodes.filter((n) => n.selected), [nodes]);
  const dataNodeCount = useMemo(
    () => nodes.filter((n) => n.type !== "section").length,
    [nodes],
  );
  const shareUrl = `${window.location.origin}${window.location.pathname}${window.location.search}${hashPath("canvas", cid)}`;

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center bg-bg text-ink4">
        <DelayedSpinner size={20} />
      </div>
    );
  }

  if (loadErr) {
    return (
      <div className="flex h-full flex-col items-center justify-center bg-bg p-6">
        <div className="w-full max-w-[460px] space-y-3">
          <ErrorBox text={loadErr} onRetry={() => void loadProject()} />
          <div className="flex justify-center">
            <Button variant="secondary" size="sm" icon="back" onClick={() => navigate("canvas")}>
              返回画布列表
            </Button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <PageTitle title={projectName || "画布"}>
      <CanvasActionsContext.Provider value={actions}>
        <div
          ref={wrapperRef}
          data-zoom-lod={zoomLodAttr}
          onDragOver={handleDragOver}
          onDragLeave={handleDragLeave}
          onDrop={handleDrop}
          className="studio-node-canvas relative h-full w-full overflow-hidden bg-bg">
          <input
            ref={uploadInputRef}
            type="file"
            accept="image/png,image/jpeg,image/webp,audio/*,.mp3,.wav,.m4a"
            multiple
            className="hidden"
            onChange={(e) => {
              const files = Array.from(e.target.files || []);
              e.target.value = "";
              if (files.length === 0) return;
              const imgs = files.filter((f) => f.type.startsWith("image/"));
              const auds = files.filter(
                (f) =>
                  f.type.startsWith("audio/") || /\.(mp3|wav|m4a|ogg|flac)$/i.test(f.name || ""),
              );
              if (imgs.length > 0) void uploadImagesAt(imgs);
              if (auds.length > 0) void uploadAudioFilesAt(auds);
            }}
          />

          <ReactFlow
            nodes={nodes}
            edges={edges}
            nodeTypes={NODE_TYPES}
            edgeTypes={EDGE_TYPES}
            onlyRenderVisibleElements
            onBeforeDelete={handleBeforeDelete}
            onNodesChange={handleNodesChange}
            onEdgesChange={handleEdgesChange}
            onConnect={handleConnect}
            onConnectStart={handleConnectStart}
            onConnectEnd={handleConnectEnd}
            isValidConnection={isValidConnection}
            onNodeMouseEnter={(_, node) => {
              if (node.type !== "section") store.setHoveredNodeId(node.id);
            }}
            onNodeMouseLeave={() => store.setHoveredNodeId(null)}
            onNodeDragStart={() => {
              isDraggingRef.current = true;
              dragBeforeRef.current = {
                name: nameRef.current,
                nodes: serializeNodes(nodesRef.current),
                edges: serializeEdges(edgesRef.current),
              };
            }}
            onNodeDragStop={() => {
              isDraggingRef.current = false;
              if (dragBeforeRef.current) {
                pushUndoSnapshot(dragBeforeRef.current);
                dragBeforeRef.current = null;
              }
              drainPendingSyncIfIdleRef.current?.();
            }}
            onMoveStart={(ev) => {
              if (ev) lastUserPanAtRef.current = Date.now();
            }}
            onPaneClick={handlePaneClick}
            onMoveEnd={(ev, vp) => {
              if (ev) lastUserPanAtRef.current = Date.now();
              viewportRef.current = vp;
              if (!initializedRef.current || conflictLockRef.current) return;
              if (viewportTimerRef.current) window.clearTimeout(viewportTimerRef.current);
              viewportTimerRef.current = window.setTimeout(() => {
                viewportTimerRef.current = null;
                void flushSave({ includeViewportOnly: true });
              }, 1000);
            }}
            panOnScroll
            panOnDrag={[1, 2]}
            panActivationKeyCode="Space"
            selectionOnDrag
            selectionMode={SelectionMode.Partial}
            multiSelectionKeyCode="Shift"
            deleteKeyCode={modalOverlayOpen ? null : ["Backspace", "Delete"]}
            minZoom={0.2}
            maxZoom={2}
            fitViewOptions={{ padding: 0.16, maxZoom: 1 }}
            defaultEdgeOptions={{ type: "semantic" }}>
            <ZoomLodBridge store={store} onLodChange={setZoomLodAttr} />
            <Background
              variant={BackgroundVariant.Dots}
              gap={22}
              size={1.25}
              color="color-mix(in srgb, var(--color-ink4) 36%, transparent)"
            />

            {showMiniMap && (
              <MiniMap
                position="bottom-right"
                pannable
                zoomable
                className="!mb-16 !mr-3"
              />
            )}

            {/* 左上角毛玻璃悬浮胶囊：返回 / 大纲开关 / 标题编辑 / 同步态 / 复制链接 */}
            <Panel position="top-left" className="!m-3">
              <div className="glass-bar flex items-center gap-1.5 rounded-2xl border border-line px-2.5 py-1.5 shadow-card">
                <button
                  type="button"
                  onClick={() => {
                    void navigateWithUnsavedGuard("canvas");
                  }}
                  title="返回画布列表"
                  className="inline-flex h-7 items-center gap-1 rounded-lg px-2 text-[12.5px] font-medium text-acc transition hover:bg-accs">
                  <Icon name="back" size={14} />
                  <span>画布</span>
                </button>
                <span className="h-4 w-px bg-line" />
                <button
                  type="button"
                  onClick={handleToggleOutline}
                  title={outlineOpen ? "收起分镜大纲" : "打开左侧分镜大纲导航"}
                  className={`inline-flex h-7 items-center gap-1 rounded-lg px-2 text-[12px] font-medium transition ${
                    outlineOpen
                      ? "bg-accs text-accd"
                      : "text-ink2 hover:bg-raise hover:text-ink"
                  }`}>
                  <Icon name="panel" size={13} />
                  <span className="hidden sm:inline">大纲</span>
                  {dataNodeCount >= 10 && (
                    <span className="rounded-full bg-raise px-1.5 py-px font-mono text-[10px] text-ink3">
                      {dataNodeCount}
                    </span>
                  )}
                </button>
                <button
                  type="button"
                  onClick={handleToggleAgentDock}
                  title={busState.canvasPanelCollapsed ? "展开左侧 Agent 面板 (⌘J)" : "收起左侧 Agent 面板 (⌘J)"}
                  className={`inline-flex h-7 items-center gap-1 rounded-lg px-2 text-[12px] font-medium transition ${
                    !busState.canvasPanelCollapsed
                      ? "bg-accs text-accd"
                      : "text-ink2 hover:bg-raise hover:text-ink"
                  }`}>
                  <Icon name="sparkles" size={13} />
                  <span className="hidden sm:inline">Agent</span>
                  {isAgentBusy && (
                    <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-acc" />
                  )}
                </button>
                <span className="h-4 w-px bg-line" />
                {editingTitle ? (
                  <input
                    autoFocus
                    value={titleDraft}
                    onChange={(e) => setTitleDraft(e.target.value)}
                    onBlur={commitTitle}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") commitTitle();
                      else if (e.key === "Escape") setEditingTitle(false);
                    }}
                    className="h-7 w-44 rounded-lg border border-acc bg-card px-2 text-[16px] font-semibold text-ink outline-none md:text-[13px]"
                  />
                ) : (
                  <button
                    type="button"
                    onClick={() => {
                      setTitleDraft(projectName);
                      setEditingTitle(true);
                    }}
                    title="点击重命名画布"
                    className="max-w-[180px] truncate rounded-lg px-2 py-1 text-[13px] font-semibold tracking-[-0.01em] text-ink transition hover:bg-raise">
                    {projectName}
                  </button>
                )}

                <span className="inline-flex items-center gap-1 rounded-full bg-raise/90 px-2 py-0.5 text-[11px] text-ink3">
                  {saveState === "saving" ? (
                    <>
                      <Spinner size={10} />
                      <span>保存中…</span>
                    </>
                  ) : saveState === "conflict" ? (
                    <span className="font-medium text-warnd">存在更新冲突</span>
                  ) : saveState === "dirty" ? (
                    <span>待保存</span>
                  ) : (
                    <>
                      <Icon name="check" size={11} className="text-ok" />
                      <span>已保存</span>
                    </>
                  )}
                </span>

                <CopyButton text={shareUrl} label="复制项目链接" />
              </div>

              {canvasConflict && (
                <div className="glass-pop mt-2 flex max-w-[440px] flex-wrap items-center gap-2 rounded-2xl border border-warn/35 px-3 py-2 text-[12px] shadow-pop">
                  <Icon name="alert" size={14} className="shrink-0 text-warnd" />
                  <span className="min-w-0 flex-1 text-ink2">{canvasConflict.detail}</span>
                  <div className="flex items-center gap-1.5">
                    <Button size="sm" variant="secondary" onClick={acceptServerCanvas}>
                      加载最新
                    </Button>
                    <Button size="sm" variant="primary" onClick={forceSaveMyCanvas}>
                      保留我的草稿覆盖保存
                    </Button>
                  </div>
                </div>
              )}
            </Panel>

            {/* 右上角轻量控制胶囊：小地图与快捷键说明 */}
            <Panel position="top-right" className="!m-3">
              <div className="glass-bar flex items-center gap-1 rounded-2xl border border-line p-1 shadow-card">
                <button
                  type="button"
                  onClick={() => setShowMiniMap((v) => !v)}
                  title={showMiniMap ? "隐藏导览缩略图" : "显示导览缩略图"}
                  className={`inline-flex h-7 items-center gap-1 rounded-xl px-2.5 text-[12px] font-medium transition ${
                    showMiniMap ? "bg-accs text-accd" : "text-ink3 hover:bg-raise hover:text-ink"
                  }`}>
                  <Icon name="layers" size={13} />
                  <span className="hidden sm:inline">导览</span>
                </button>
                <button
                  type="button"
                  onClick={() => setShowShortcuts((v) => !v)}
                  title="查看画布快捷键"
                  className={`inline-flex h-7 items-center gap-1 rounded-xl px-2.5 text-[12px] font-medium transition ${
                    showShortcuts ? "bg-accs text-accd" : "text-ink3 hover:bg-raise hover:text-ink"
                  }`}>
                  <Icon name="sliders" size={13} />
                  <span className="hidden sm:inline">快捷键</span>
                </button>
              </div>

              {showShortcuts && (
                <div className="glass-pop pop-in mt-2 w-[276px] rounded-2xl border border-line p-3 text-[11.5px] text-ink2 shadow-pop">
                  <div className="mb-2 text-[12px] font-semibold text-ink">画布快捷键</div>
                  <div className="space-y-1.5">
                    {[
                      ["⌘J", "展开 / 收起 Agent 面板"],
                      ["⌘L", "将选中节点发给 Agent"],
                      ["双击空白画布", "Spotlight 快捷新建"],
                      ["双指滑动 / Space 拖拽", "平移画布"],
                      ["双指捏合 / ⌘滚轮", "缩放视图（三档 LOD）"],
                      ["拖选空白 / Shift 点选", "框选触发批量浮条"],
                      ["⌘G / ⇧⌘G", "打组分区 / 解散分区"],
                      ["⇧⌘L", "一键拓扑排版"],
                      ["⌘Z / ⌘⇧Z", "撤销 / 重做"],
                      ["⌘D", "复制选中节点"],
                      ["⌘V", "粘贴图片或工单链接"],
                      ["⇧1 / ⇧0", "适应视图 / 100%"],
                      ["K / , .", "播放暂停 / 逐帧 -1 +1"],
                    ].map(([k, desc]) => (
                      <div key={k} className="flex items-center justify-between gap-2">
                        <span className="text-ink3">{desc}</span>
                        <span className="rounded-md bg-raise px-1.5 py-0.5 font-mono text-[10.5px] text-ink2">
                          {k}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </Panel>

            {/* 底部居中升级版 Apple Creation Dock */}
            <Panel position="bottom-center" className="!mb-4">
              <div className="glass-bar flex flex-wrap items-center justify-center gap-0.5 rounded-2xl border border-line px-2 py-1.5 shadow-pop">
                <button
                  type="button"
                  onClick={() => spawnBlankImage()}
                  className="inline-flex h-8 items-center gap-1 rounded-xl px-2 text-[12px] font-medium text-ink transition hover:bg-raise active:scale-[0.97]">
                  <Icon name="image" size={13.5} className="text-acc" />
                  <span>+ 图片</span>
                </button>
                <button
                  type="button"
                  onClick={() => spawnBlankVideo()}
                  className="inline-flex h-8 items-center gap-1 rounded-xl px-2 text-[12px] font-medium text-ink transition hover:bg-raise active:scale-[0.97]">
                  <Icon name="video" size={13.5} className="text-acc" />
                  <span>+ 视频</span>
                </button>
                <button
                  type="button"
                  onClick={() => spawnBlankAudio()}
                  className="inline-flex h-8 items-center gap-1 rounded-xl px-2 text-[12px] font-medium text-ink transition hover:bg-raise active:scale-[0.97]">
                  <Icon name="music" size={13.5} className="text-ok" />
                  <span>+ 音频</span>
                </button>
                <button
                  type="button"
                  onClick={() => spawnSmartFilm()}
                  className="inline-flex h-8 items-center gap-1 rounded-xl px-2 text-[12px] font-medium text-ink transition hover:bg-raise active:scale-[0.97]">
                  <Icon name="clapperboard" size={13.5} className="text-violet" />
                  <span>+ 智能成片</span>
                </button>
                <button
                  type="button"
                  onClick={() => spawnBlankSection()}
                  className="inline-flex h-8 items-center gap-1 rounded-xl px-2 text-[12px] font-medium text-ink2 transition hover:bg-raise hover:text-ink active:scale-[0.97]">
                  <Icon name="layers" size={13.5} />
                  <span>+ 分区</span>
                </button>

                <span className="mx-1 h-4 w-px bg-line" />

                <button
                  type="button"
                  onClick={() => setLibraryModal({ kind: "persona" })}
                  className="inline-flex h-8 items-center gap-1 rounded-xl px-2 text-[12px] font-medium text-ink2 transition hover:bg-raise hover:text-ink active:scale-[0.97]">
                  <Icon name="user" size={13.5} />
                  <span>资产库</span>
                </button>
                <button
                  type="button"
                  onClick={() => setImportOpen(true)}
                  className="inline-flex h-8 items-center gap-1 rounded-xl px-2 text-[12px] font-medium text-ink2 transition hover:bg-raise hover:text-ink active:scale-[0.97]">
                  <Icon name="film" size={13.5} />
                  <span>带入/展开工单</span>
                </button>
                <button
                  type="button"
                  onClick={handleAutoLayout}
                  disabled={nodes.length === 0}
                  title="零依赖分层泳道 + 分区自动排版（⇧⌘L）"
                  className="inline-flex h-8 items-center gap-1 rounded-xl px-2 text-[12px] font-medium text-ink2 transition hover:bg-raise hover:text-ink active:scale-[0.97] disabled:opacity-40">
                  <Icon name="wand" size={13.5} />
                  <span>一键排版</span>
                </button>

                <span className="mx-1 h-4 w-px bg-line" />

                <button
                  type="button"
                  disabled={undoDepth === 0}
                  onClick={handleUndo}
                  title="撤销（⌘Z）"
                  aria-label="撤销"
                  className="flex h-7 w-7 items-center justify-center rounded-lg text-ink2 transition hover:bg-raise hover:text-ink disabled:pointer-events-none disabled:opacity-35">
                  <Icon name="undo" size={14} />
                </button>
                <button
                  type="button"
                  disabled={redoDepth === 0}
                  onClick={handleRedo}
                  title="重做（⌘⇧Z）"
                  aria-label="重做"
                  className="flex h-7 w-7 items-center justify-center rounded-lg text-ink2 transition hover:bg-raise hover:text-ink disabled:pointer-events-none disabled:opacity-35">
                  <Icon name="redo" size={14} />
                </button>
                <button
                  type="button"
                  onClick={() => void rf.fitView({ padding: 0.16, duration: 240 })}
                  title="适应视图（⇧1）"
                  aria-label="适应视图"
                  className="flex h-7 w-7 items-center justify-center rounded-lg text-ink2 transition hover:bg-raise hover:text-ink">
                  <Icon name="fit" size={13.5} />
                </button>
                <ZoomResetButton
                  onReset={() => {
                    const vp = rf.getViewport();
                    void rf.setViewport({ x: vp.x, y: vp.y, zoom: 1 }, { duration: 200 });
                  }}
                />
              </div>
            </Panel>
          </ReactFlow>

          {/* 顶部居中多选批量浮动 HUD（框选 ≥2 个节点自动浮出） */}
          <BatchSelectionHud
            selectedNodes={selectedNodes}
            batchBusy={batchBusy}
            onBatchGenerate={() => {
              const ids = selectedNodes
                .filter(
                  (n) =>
                    n.type === "video" ||
                    (n.type === "image" &&
                      n.data.origin !== "upload" &&
                      n.data.origin !== "frame" &&
                      !(n.data.origin === "library" && Boolean(n.data.asset_file))) ||
                    (n.type === "audio" &&
                      (n.data.audio_mode === "bgm_generate" || n.data.audio_mode === "tts")),
                )
                .map((n) => n.id);
              if (ids.length === 0) return;
              void batchGenerate({ targetNodeIds: ids, onlyMissing: true });
            }}
            onSendToAgent={sendSelectionToAgent}
            onWireToSmartFilm={() => {
              const ids = selectedNodes
                .filter((n) => n.type !== "section")
                .map((n) => n.id);
              wireNodesToSmartFilm(ids);
            }}
            onGroup={groupSelection}
            onUngroup={ungroupSection}
            onAlign={handleAlignSelection}
            onBatchUpdate={handleBatchParamUpdate}
          />

          {/* 顶部居中 Agent 实时编排轻状态胶囊（不遮挡节点；多选 HUD 显示时顺移其下方） */}
          {isAgentBusy && (
            <div
              className={`pointer-events-none absolute left-1/2 z-30 -translate-x-1/2 transition-all duration-200 ${
                selectedNodes.length >= 2 ? "top-[60px]" : "top-3.5"
              }`}>
              <div className="glass-pop pop-in pointer-events-auto flex items-center gap-2 rounded-full border border-acc/25 px-3 py-1.5 text-[12px] shadow-pop">
                <Spinner size={12} className="text-acc" />
                <span className="max-w-[240px] truncate font-medium text-ink">
                  {busState.canvasAgentBusy?.label || "Agent 正在编排画布…"}
                </span>
                {busState.canvasPanelCollapsed && (
                  <button
                    type="button"
                    onClick={handleToggleAgentDock}
                    className="rounded-full bg-accs px-2 py-0.5 text-[11px] font-medium text-accd transition hover:bg-acc hover:text-white">
                    展开对话
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => stopCanvasAgent()}
                  title="停止当前 Agent 执行"
                  className="rounded-full bg-raise px-2 py-0.5 text-[11px] font-medium text-ink2 transition hover:bg-bads hover:text-bad">
                  停止
                </button>
              </div>
            </div>
          )}

          {/* 底部防晕动定位胶囊：Agent 增量更新时不动用户镜头，按需点击定位 */}
          {agentUpdatePill && (
            <div className="pointer-events-none absolute bottom-[74px] left-1/2 z-20 -translate-x-1/2">
              <div className="glass-pop pop-in pointer-events-auto flex items-center gap-1.5 rounded-full border border-line px-3 py-1.5 text-[12px] shadow-pop">
                <Icon name="sparkles" size={12.5} className="text-acc" />
                <span className="text-ink2">Agent 更新了 {agentUpdatePill.count} 个节点</span>
                <button
                  type="button"
                  onClick={() => {
                    const targets = agentUpdatePill.focusIds.map((id) => ({ id }));
                    setAgentUpdatePill(null);
                    void rf.fitView({ nodes: targets, padding: 0.22, maxZoom: 1, duration: 320 });
                  }}
                  className="rounded-full bg-accs px-2 py-0.5 text-[11.5px] font-medium text-accd transition hover:bg-acc hover:text-white">
                  定位查看
                </button>
                <button
                  type="button"
                  aria-label="关闭提示"
                  onClick={() => setAgentUpdatePill(null)}
                  className="flex h-5 w-5 items-center justify-center rounded-full text-ink4 transition hover:bg-raise hover:text-ink">
                  <Icon name="close" size={11} />
                </button>
              </div>
            </div>
          )}

          {/* 左侧可折叠分镜大纲导航抽屉（React.lazy 按需分块） */}
          {outlineOpen && (
            <Suspense fallback={null}>
              <CanvasOutlineDrawer
                nodes={nodes}
                edges={edges}
                hydratedMap={hydratedVer >= 0 ? store.getHydratedAll() : {}}
                narrow={canvasWidth < 960}
                onFocusNode={focusNode}
                onClose={() => setOutlineOpen(false)}
              />
            </Suspense>
          )}

          {/* 空白画布温和引导提示 */}
          {nodes.length === 0 && (
            <div className="pointer-events-none absolute inset-0 flex items-center justify-center p-6">
              <div className="max-w-[420px] rounded-2xl border border-line bg-card/85 px-5 py-4 text-center shadow-card">
                <div className="mx-auto mb-2.5 flex h-10 w-10 items-center justify-center rounded-xl bg-accs text-acc">
                  <Icon name="canvas" size={20} />
                </div>
                <div className="text-[14px] font-semibold tracking-[-0.01em] text-ink">
                  短剧与视频分镜画布已就绪
                </div>
                <p className="mt-1 text-[12px] leading-5 text-ink3">
                  在左侧告诉 Agent 你想做什么片子，或双击空白处手动新建角色图、分镜视频、AI 配乐与智能成片
                </p>
              </div>
            </div>
          )}

          {/* 桌面拖入图片/音频覆层 */}
          {draggingFiles && (
            <div className="pointer-events-none absolute inset-3 z-30 flex items-center justify-center rounded-3xl border-2 border-dashed border-acc bg-accs/65">
              <div className="glass-pop flex items-center gap-2.5 rounded-2xl border border-acc/30 px-5 py-3 text-[13.5px] font-semibold text-accd shadow-pop">
                <Icon name="upload" size={17} />
                <span>松开鼠标上传参考图或音频到此位置</span>
              </div>
            </div>
          )}

          {/* 拖线空白处 / 悬浮 `+` 上下文快捷串联菜单 */}
          {quickSpawn && (
            <div
              style={{ left: quickSpawn.screenX, top: quickSpawn.screenY }}
              className="glass-pop pop-in absolute z-40 w-[264px] overflow-hidden rounded-2xl border border-line p-1.5 shadow-pop">
              <div className="flex items-center justify-between px-2.5 py-1 text-[11px] font-medium text-ink4">
                <span>
                  {quickSpawn.sourceType === "image"
                    ? "从该图片派生节点"
                    : quickSpawn.sourceType === "audio"
                      ? "串联该音频到下一步"
                      : "串联该分镜到下一步"}
                </span>
                {quickSpawn.sourceType !== "audio" && (
                  <span className="font-mono">{quickSpawn.sourceAspect}</span>
                )}
              </div>

              {quickSpawn.sourceType === "image" && (
                <>
                  <button
                    type="button"
                    onClick={() => handleQuickSpawnChoice("video_first_frame")}
                    className="flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-left text-[12.5px] font-medium text-ink transition hover:bg-accs hover:text-accd">
                    <Icon name="frame" size={15} className="shrink-0 text-violet" />
                    <span className="min-w-0 flex-1 truncate">作为首帧生视频（H3 锁帧）</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => handleQuickSpawnChoice("video_ref")}
                    className="flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-left text-[12.5px] font-medium text-ink transition hover:bg-accs hover:text-accd">
                    <Icon name="video" size={15} className="shrink-0 text-acc" />
                    <span className="min-w-0 flex-1 truncate">作为参考图生视频</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => handleQuickSpawnChoice("image_ref")}
                    className="flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-left text-[12.5px] font-medium text-ink transition hover:bg-accs hover:text-accd">
                    <Icon name="image" size={15} className="shrink-0 text-acc" />
                    <span className="min-w-0 flex-1 truncate">作为参考生分镜图</span>
                  </button>
                </>
              )}

              {(quickSpawn.sourceType === "video" ||
                quickSpawn.sourceType === "imported_film") && (
                <>
                  <button
                    type="button"
                    onClick={() => handleQuickSpawnChoice("wire_smart_film")}
                    className="flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-left text-[12.5px] font-medium text-ink transition hover:bg-accs hover:text-accd">
                    <Icon name="clapperboard" size={15} className="shrink-0 text-violet" />
                    <span className="min-w-0 flex-1 truncate">连入智能成片（分镜序列）</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => handleQuickSpawnChoice("next_video_shot")}
                    className="flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-left text-[12.5px] font-medium text-ink transition hover:bg-accs hover:text-accd">
                    <Icon name="video" size={15} className="shrink-0 text-acc" />
                    <span className="min-w-0 flex-1 truncate">续建下一个分镜视频</span>
                  </button>
                </>
              )}

              {quickSpawn.sourceType === "audio" && (
                <>
                  <button
                    type="button"
                    onClick={() => handleQuickSpawnChoice("audio_to_bgm")}
                    className="flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-left text-[12.5px] font-medium text-ink transition hover:bg-accs hover:text-accd">
                    <Icon name="music" size={15} className="shrink-0 text-ok" />
                    <span className="min-w-0 flex-1 truncate">作为背景配乐连入智能成片</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => handleQuickSpawnChoice("audio_to_vo")}
                    className="flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-left text-[12.5px] font-medium text-ink transition hover:bg-accs hover:text-accd">
                    <Icon name="mic" size={15} className="shrink-0 text-violet" />
                    <span className="min-w-0 flex-1 truncate">作为旁白总轨连入智能成片</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => handleQuickSpawnChoice("audio_to_h3")}
                    className="flex w-full items-center gap-2.5 rounded-xl px-2.5 py-2 text-left text-[12.5px] font-medium text-ink transition hover:bg-accs hover:text-accd">
                    <Icon name="video" size={15} className="shrink-0 text-acc" />
                    <span className="min-w-0 flex-1 truncate">作为音频参考生成 H3 视频</span>
                  </button>
                </>
              )}
            </div>
          )}

          {/* 双击空白画布 Spotlight 快捷新建浮层 */}
          {spotlightMenu && (
            <div
              style={{ left: spotlightMenu.screenX, top: spotlightMenu.screenY }}
              className="glass-pop pop-in absolute z-40 w-[240px] overflow-hidden rounded-2xl border border-line p-1.5 shadow-pop">
              <div className="px-2.5 py-1 text-[11px] font-medium text-ink4">在此处快捷新建</div>
              {[
                {
                  icon: "image",
                  cls: "text-acc",
                  label: "新建图片节点（角色/场景/分镜）",
                  run: () => spawnBlankImage(spotlightMenu.flowPos),
                },
                {
                  icon: "video",
                  cls: "text-acc",
                  label: "新建分镜视频节点",
                  run: () => spawnBlankVideo(spotlightMenu.flowPos),
                },
                {
                  icon: "music",
                  cls: "text-ok",
                  label: "新建音频节点（BGM / 配音）",
                  run: () => spawnBlankAudio(spotlightMenu.flowPos),
                },
                {
                  icon: "clapperboard",
                  cls: "text-violet",
                  label: "新建智能成片节点",
                  run: () => spawnSmartFilm(spotlightMenu.flowPos),
                },
                {
                  icon: "layers",
                  cls: "text-ink3",
                  label: "新建分区框",
                  run: () => spawnBlankSection(spotlightMenu.flowPos),
                },
                {
                  icon: "user",
                  cls: "text-ink3",
                  label: "从人设 / BGM / 商品库添加…",
                  run: () => setLibraryModal({ kind: "persona" }),
                },
                {
                  icon: "upload",
                  cls: "text-ink3",
                  label: "上传本地图片 / 音频…",
                  run: () => uploadInputRef.current?.click(),
                },
              ].map((item) => (
                <button
                  key={item.label}
                  type="button"
                  onClick={() => {
                    setSpotlightMenu(null);
                    item.run();
                  }}
                  className="flex w-full items-center gap-2.5 rounded-xl px-2.5 py-1.5 text-left text-[12.5px] font-medium text-ink transition hover:bg-accs hover:text-accd">
                  <Icon name={item.icon} size={14} className={`shrink-0 ${item.cls}`} />
                  <span className="min-w-0 flex-1 truncate">{item.label}</span>
                </button>
              ))}
            </div>
          )}

          {/* 懒加载工单带入 / 拆解展开弹窗 */}
          {importOpen && (
            <Suspense fallback={null}>
              <ImportJobModal
                onClose={() => setImportOpen(false)}
                onImportRef={(refStr) => handleImportJobRef(refStr)}
                onExpandRef={(refStr) => expandJobToCanvas(refStr)}
              />
            </Suspense>
          )}

          {/* 懒加载 Studio 资产库挑选弹窗 */}
          {libraryModal && (
            <Suspense fallback={null}>
              <LibraryPickerModal
                initialKind={libraryModal.kind}
                targetNodeId={libraryModal.targetNodeId}
                onClose={() => setLibraryModal(null)}
                onSelect={handleLibrarySelect}
              />
            </Suspense>
          )}

          {lightbox && (
            <ImageLightbox
              src={lightbox.src}
              alt={lightbox.alt}
              onClose={() => setLightbox(null)}
            />
          )}
        </div>
      </CanvasActionsContext.Provider>
    </PageTitle>
  );
}

export default function NodeCanvasView({
  cid,
  navigate,
}: {
  cid?: string;
  navigate: (v: string, p?: string) => void;
}) {
  if (!cid) {
    return <CanvasGallery navigate={navigate} />;
  }
  return (
    <ReactFlowProvider>
      <CanvasWorkbench key={cid} cid={cid} navigate={navigate} />
    </ReactFlowProvider>
  );
}
