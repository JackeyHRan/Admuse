import { fmtTime, mediaUrl } from "@/lib/api";
import type {
  AspectRatio,
  CanvasFlowEdge,
  CanvasFlowNode,
  CanvasNodeType,
  HydratedNodeState,
  HydratedRefEntry,
  ImageModel,
  ImageSemanticRole,
  LibraryVoiceItem,
  SectionKind,
  SectionTint,
  SmartFilmReadiness,
  SmartFilmTransition,
  StoredCanvasEdge,
  StoredCanvasNode,
  SubtitleStyle,
  VideoModel,
} from "./types";

export const ASPECT_OPTIONS: readonly AspectRatio[] = [
  "9:16",
  "16:9",
  "3:4",
  "4:3",
  "1:1",
  "21:9",
];

export const RENDERABLE_ASPECTS = new Set<AspectRatio>(["9:16", "16:9"]);

export const ASPECT_VALUES: Record<AspectRatio, number> = {
  "9:16": 9 / 16,
  "16:9": 16 / 9,
  "3:4": 3 / 4,
  "4:3": 4 / 3,
  "1:1": 1,
  "21:9": 21 / 9,
};

export const IMAGE_ASPECT_SIZES: Record<AspectRatio, string> = {
  "9:16": "864x1536",
  "16:9": "1536x864",
  "3:4": "960x1280",
  "4:3": "1280x960",
  "1:1": "1024x1024",
  "21:9": "1792x768",
};

export const VIDEO_MODELS: readonly { value: VideoModel; label: string; hint: string }[] = [
  { value: "h3", label: "H3", hint: "支持严格首帧锁帧、多图参考与音频驱动" },
  { value: "Seedance-2.5", label: "Seedance 2.5", hint: "仅支持参考图，不支持严格首帧" },
  { value: "Seedance-2.0-Fast", label: "Seedance 2.0 Fast", hint: "快速模式 · 仅支持参考图" },
];

export const IMAGE_MODELS: readonly { value: ImageModel; label: string }[] = [
  { value: "qwen-image-2.1", label: "Qwen Image 2.1" },
  { value: "GPT-Image-2.5-Flare", label: "GPT Image 2.5" },
  { value: "Kling-Image-4.0", label: "Kling Image 4.0" },
];

export const DURATION_OPTIONS: readonly number[] = [4, 5, 6, 8, 10, 12, 15];
export const AUDIO_DURATION_OPTIONS: readonly number[] = [15, 30, 60];
export const TTS_SPEED_OPTIONS: readonly number[] = [0.9, 1.0, 1.05, 1.1, 1.2];
export const DEFAULT_FPS = 24;

export const IMAGE_ROLE_OPTIONS: readonly {
  value: ImageSemanticRole;
  label: string;
  short: string;
  tone: "default" | "info" | "ok" | "warn" | "violet";
}[] = [
  { value: "character", label: "角色定妆", short: "角色", tone: "violet" },
  { value: "scene", label: "场景设定", short: "场景", tone: "info" },
  { value: "storyboard", label: "分镜画面", short: "分镜", tone: "default" },
  { value: "prop", label: "商品道具", short: "商品", tone: "warn" },
  { value: "frame", label: "视频取帧", short: "抽帧", tone: "ok" },
];

export const SECTION_PRESETS: readonly {
  kind: SectionKind;
  title: string;
  tint: SectionTint;
  lane: number;
}[] = [
  { kind: "character", title: "角色设定区", tint: "violet", lane: 0 },
  { kind: "scene", title: "场景设定区", tint: "blue", lane: 1 },
  { kind: "storyboard", title: "分镜画面区", tint: "blue", lane: 1 },
  { kind: "shots", title: "镜头视频区", tint: "neutral", lane: 2 },
  { kind: "audio", title: "配乐配音区", tint: "green", lane: 2 },
  { kind: "film", title: "成片包装区", tint: "amber", lane: 3 },
  { kind: "custom", title: "自定义分区", tint: "neutral", lane: 1 },
];

export const TRANSITION_OPTIONS: readonly { value: SmartFilmTransition; label: string }[] = [
  { value: "", label: "硬切（默认）" },
  { value: "fade", label: "柔和淡化" },
  { value: "hblur", label: "动感模糊" },
  { value: "fadeblack", label: "黑场过渡" },
];

export const SUBTITLE_STYLE_OPTIONS: readonly { value: SubtitleStyle; label: string }[] = [
  { value: "stroke_shadow", label: "描边阴影" },
  { value: "feed", label: "信息流白字" },
  { value: "feed_yellow", label: "信息流黄字" },
  { value: "karaoke_glow", label: "卡拉OK高亮" },
  { value: "neon_green", label: "荧光绿发光" },
];

export const DEFAULT_VOICE_PRESETS: readonly LibraryVoiceItem[] = [
  { id: "BV701_streaming", name: "擎苍（沉稳男声）", engine: "volcano", gender: "男" },
  { id: "BV001_streaming", name: "通用女声", engine: "volcano", gender: "女" },
  { id: "BV002_streaming", name: "通用男声", engine: "volcano", gender: "男" },
  { id: "BV700_streaming", name: "灿灿（自然女声）", engine: "volcano", gender: "女" },
  { id: "BV102_streaming", name: "儒雅青年", engine: "volcano", gender: "男" },
];

export function imageRoleMeta(role?: ImageSemanticRole | null, origin?: string) {
  const resolved: ImageSemanticRole =
    role || (origin === "frame" ? "frame" : "storyboard");
  return IMAGE_ROLE_OPTIONS.find((x) => x.value === resolved) || IMAGE_ROLE_OPTIONS[2];
}

export function normalizeVideoModel(model?: string | null): VideoModel {
  const m = (model || "").trim().toLowerCase();
  if (!m || m === "h3") return "h3";
  if (m === "sd25" || m === "seedance-2.5" || m === "seedance2.5") return "Seedance-2.5";
  if (m === "sd20-fast" || m === "seedance-2.0-fast" || m === "seedance2.0-fast") return "Seedance-2.0-Fast";
  return (model as VideoModel) || "h3";
}

export function isH3Model(model?: string | null): boolean {
  return normalizeVideoModel(model) === "h3";
}

export function canRenderAspect(aspect?: string | null): boolean {
  return RENDERABLE_ASPECTS.has(normalizeAspect(aspect));
}

export function normalizeAspect(raw?: string | null, w?: number | null, h?: number | null): AspectRatio {
  if (w && h && w > 0 && h > 0) {
    return closestAspect(w / h);
  }
  if (raw) {
    const clean = raw.trim().replace(/[xX×/]/g, ":");
    if ((ASPECT_OPTIONS as readonly string[]).includes(clean)) {
      return clean as AspectRatio;
    }
    const parts = clean.split(":").map(Number);
    if (parts.length === 2 && parts[0] > 0 && parts[1] > 0) {
      return closestAspect(parts[0] / parts[1]);
    }
  }
  return "9:16";
}

export function closestAspect(ratio: number): AspectRatio {
  return classifyAspectRatio(ratio, 1).label;
}

/** 识别最接近的标准画幅，并判断实际宽高比是否严格在标准容差内（|log diff| ≤ 0.02） */
export function classifyAspectRatio(
  w: number,
  h: number,
): { label: AspectRatio; exact: boolean } {
  const ratio = w > 0 && h > 0 ? w / h : ASPECT_VALUES["9:16"];
  let best: AspectRatio = "9:16";
  let bestDiff = Infinity;
  for (const ar of ASPECT_OPTIONS) {
    const diff = Math.abs(Math.log(ratio / ASPECT_VALUES[ar]));
    if (diff < bestDiff) {
      bestDiff = diff;
      best = ar;
    }
  }
  return { label: best, exact: bestDiff <= 0.02 };
}

/** 预览盒真实比例与合适高度：无裁切呈现真实画幅，竖屏卡片也保持紧凑 */
export function aspectBoxStyle(
  aspect: AspectRatio,
  actualW?: number,
  actualH?: number,
  compact?: boolean,
): { aspectRatio: string; maxHeight: number } {
  if (actualW && actualH && actualW > 0 && actualH > 0) {
    const portrait = actualH > actualW;
    return {
      aspectRatio: `${actualW} / ${actualH}`,
      maxHeight: compact ? (portrait ? 220 : 164) : portrait ? 276 : 196,
    };
  }
  const [w, h] = aspect.split(":").map(Number);
  const portrait = h > w;
  return {
    aspectRatio: `${w} / ${h}`,
    maxHeight: compact ? (portrait ? 220 : 164) : portrait ? 276 : 196,
  };
}

export interface NodeAspectInfo {
  aspect: AspectRatio;
  exact: boolean;
  width: number;
  height: number;
}

export const ASPECT_REDUCED_RATIOS: Record<AspectRatio, [number, number]> = {
  "9:16": [9, 16],
  "16:9": [16, 9],
  "3:4": [3, 4],
  "4:3": [4, 3],
  "1:1": [1, 1],
  "21:9": [7, 3],
};

export function getNodeAspectInfo(
  node: CanvasFlowNode | undefined,
  hydrated?: HydratedNodeState,
): NodeAspectInfo {
  if (!node) return { aspect: "9:16", exact: true, width: 0, height: 0 };
  // 节点显式指定静态/替换图片 asset_file 时，绝不回退继承旧 hydrated take 的历史宽高
  if (node.data.asset_file) {
    if (node.data.width && node.data.height && node.data.width > 0 && node.data.height > 0) {
      const cls = classifyAspectRatio(node.data.width, node.data.height);
      return { aspect: cls.label, exact: cls.exact, width: node.data.width, height: node.data.height };
    }
    return {
      aspect: normalizeAspect(node.data.aspect as string | undefined),
      exact: true,
      width: 0,
      height: 0,
    };
  }
  if (node.type === "imported_film") {
    const sel = resolveImportedFilmSelection(node, hydrated);
    const w = sel.kind === "version" ? sel.version?.width : sel.take?.width;
    const h = sel.kind === "version" ? sel.version?.height : sel.take?.height;
    if (w && h && w > 0 && h > 0) {
      const cls = classifyAspectRatio(w, h);
      return { aspect: cls.label, exact: cls.exact, width: w, height: h };
    }
    const rawAr =
      (sel.kind === "take" ? sel.take?.aspect : undefined) ||
      (node.data.aspect as string | undefined) ||
      hydrated?.applied?.aspect;
    return { aspect: normalizeAspect(rawAr), exact: true, width: 0, height: 0 };
  }
  const activeTake =
    hydrated?.takes?.find((t) =>
      hydrated.active_take_id ? t.tid === hydrated.active_take_id : t.active,
    ) || hydrated?.takes?.[0];
  if (activeTake?.width && activeTake?.height && activeTake.width > 0 && activeTake.height > 0) {
    const cls = classifyAspectRatio(activeTake.width, activeTake.height);
    return { aspect: cls.label, exact: cls.exact, width: activeTake.width, height: activeTake.height };
  }
  if (node.data.width && node.data.height && node.data.width > 0 && node.data.height > 0) {
    const cls = classifyAspectRatio(node.data.width, node.data.height);
    return { aspect: cls.label, exact: cls.exact, width: node.data.width, height: node.data.height };
  }
  if (activeTake?.aspect) {
    return { aspect: normalizeAspect(activeTake.aspect), exact: true, width: 0, height: 0 };
  }
  if (node.data.aspect) {
    return { aspect: normalizeAspect(String(node.data.aspect)), exact: true, width: 0, height: 0 };
  }
  if (hydrated?.applied?.aspect) {
    return { aspect: normalizeAspect(hydrated.applied.aspect), exact: true, width: 0, height: 0 };
  }
  return { aspect: "9:16", exact: true, width: 0, height: 0 };
}

/** 离屏 Canvas 居中无损裁切至精确标准整数比例（W=a*k, H=b*k 且均为偶数，绝不加 crossOrigin） */
export async function centerCropImageToAspect(
  imageSrc: string,
  targetAspect: AspectRatio,
): Promise<{ file: File; width: number; height: number }> {
  const img = await new Promise<HTMLImageElement>((resolve, reject) => {
    const el = new Image();
    el.onload = () => resolve(el);
    el.onerror = () => reject(new Error("图片加载失败，无法裁剪"));
    el.src = imageSrc;
  });
  const natW = img.naturalWidth;
  const natH = img.naturalHeight;
  if (!natW || !natH) {
    throw new Error("无法读取图片原始尺寸");
  }
  const [a, b] = ASPECT_REDUCED_RATIOS[targetAspect];
  const needEvenK = a % 2 !== 0 || b % 2 !== 0;
  let k = Math.min(Math.floor(natW / a), Math.floor(natH / b));
  if (needEvenK) k = Math.floor(k / 2) * 2;
  if (k < 2) {
    throw new Error(`图片尺寸（${natW}×${natH}）过小，无法裁切为标准 ${targetAspect}`);
  }
  const outW = a * k;
  const outH = b * k;
  const sx = Math.floor((natW - outW) / 2);
  const sy = Math.floor((natH - outH) / 2);

  const canvas = document.createElement("canvas");
  canvas.width = outW;
  canvas.height = outH;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("浏览器不支持 Canvas 图像裁剪");
  ctx.drawImage(img, sx, sy, outW, outH, 0, 0, outW, outH);

  const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/png"));
  if (!blob) throw new Error("裁剪图像导出失败");
  const file = new File([blob], `crop-${targetAspect.replace(":", "x")}-${outW}x${outH}.png`, {
    type: "image/png",
  });
  return { file, width: outW, height: outH };
}

export function getNodeOutputAspect(
  node: CanvasFlowNode | undefined,
  hydrated?: HydratedNodeState,
): AspectRatio {
  return getNodeAspectInfo(node, hydrated).aspect;
}

export function getNodeImageFile(
  node: CanvasFlowNode | undefined,
  hydrated?: HydratedNodeState,
): string | null {
  if (!node) return null;
  if (node.data.asset_file) return node.data.asset_file;
  if (hydrated?.active_file) return hydrated.active_file;
  const activeTake =
    hydrated?.takes?.find((t) =>
      hydrated.active_take_id ? t.tid === hydrated.active_take_id : t.active,
    ) || hydrated?.takes?.[0];
  return activeTake?.file || null;
}

export function resolveImportedFilmSelection(
  node: CanvasFlowNode | undefined,
  hydrated?: HydratedNodeState,
) {
  const versions = hydrated?.versions || [];
  const takes = hydrated?.takes || [];
  if (node?.data.pinned_take_id) {
    const tk = takes.find((t) => t.tid === node.data.pinned_take_id);
    if (tk) return { kind: "take" as const, take: tk, version: null };
  }
  if (node?.data.pinned_version_key) {
    const ver = versions.find((v) => v.key === node.data.pinned_version_key);
    if (ver) return { kind: "version" as const, version: ver, take: null };
  }
  if (versions.length > 0) {
    return { kind: "version" as const, version: versions[0], take: null };
  }
  if (takes.length > 0) {
    const act = takes.find((t) => t.active) || takes[0];
    return { kind: "take" as const, take: act, version: null };
  }
  return { kind: "empty" as const, version: null, take: null };
}

export function getNodeVideoFile(
  node: CanvasFlowNode | undefined,
  hydrated?: HydratedNodeState,
): string | null {
  if (!node) return null;
  if (node.type === "imported_film") {
    const sel = resolveImportedFilmSelection(node, hydrated);
    if (sel.kind === "version") return sel.version?.file || hydrated?.active_file || null;
    if (sel.kind === "take") return sel.take?.file || hydrated?.active_file || null;
    return hydrated?.active_file || null;
  }
  const takes = hydrated?.takes || [];
  const activeTake =
    takes.find((t) => (hydrated?.active_take_id ? t.tid === hydrated.active_take_id : t.active)) ||
    takes[0];
  return activeTake?.file || hydrated?.active_file || null;
}

/** 严格按 audio_mode 解析当前生效音频源与云端可用性（不把旧生成 take 泄漏给 upload/bgm_library） */
export function getNodeAudioSrc(
  node: CanvasFlowNode | undefined,
  hydrated?: HydratedNodeState,
): {
  src: string | null;
  file: string | null;
  remoteUrl: string | null;
  hasCloudUrl: boolean;
  duration: number | null;
  sha256: string | null;
} {
  if (!node) {
    return {
      src: null,
      file: null,
      remoteUrl: null,
      hasCloudUrl: false,
      duration: null,
      sha256: null,
    };
  }
  const mode = (node.data.audio_mode as string | undefined) || "bgm_generate";
  if (mode === "upload") {
    const file = (node.data.audio_file as string | undefined) || null;
    const remoteUrl = (node.data.remote_url as string | undefined) || null;
    const src = file ? mediaUrl(file) : remoteUrl ? mediaUrl(remoteUrl) : null;
    const duration =
      typeof node.data.audio_duration === "number" ? node.data.audio_duration : null;
    const sha256 = (node.data.audio_sha256 as string | undefined) || null;
    return { src, file, remoteUrl, hasCloudUrl: Boolean(remoteUrl), duration, sha256 };
  }
  if (mode === "bgm_library") {
    const file = (node.data.audio_file as string | undefined) || null;
    const remoteUrl = (node.data.remote_url as string | undefined) || null;
    const bgmId = (node.data.bgm_id as string | undefined) || null;
    const src = file ? mediaUrl(file) : remoteUrl ? mediaUrl(remoteUrl) : null;
    const duration =
      typeof node.data.audio_duration === "number" ? node.data.audio_duration : null;
    const sha256 = (node.data.audio_sha256 as string | undefined) || null;
    return {
      src,
      file,
      remoteUrl,
      hasCloudUrl: Boolean(bgmId || remoteUrl),
      duration,
      sha256,
    };
  }

  // bgm_generate / tts：严格按 hydrated 生成结果解析，绝不把之前 upload / bgm_library 的 remote_url / audio_sha256 泄漏进来
  const takes = hydrated?.takes || [];
  const activeTake =
    takes.find((t) => (hydrated?.active_take_id ? t.tid === hydrated.active_take_id : t.active)) ||
    takes[0];
  if (activeTake) {
    const file = activeTake.file || null;
    const remoteUrl = activeTake.remote_url || null;
    const src = file ? mediaUrl(file) : remoteUrl ? mediaUrl(remoteUrl) : null;
    const duration = activeTake.duration ?? hydrated?.audio_duration ?? null;
    const sha256 = activeTake.sha256 || null;
    return { src, file, remoteUrl, hasCloudUrl: Boolean(remoteUrl), duration, sha256 };
  }
  const file = hydrated?.active_file || null;
  const remoteUrl = hydrated?.audio_url || null;
  const src = file ? mediaUrl(file) : remoteUrl ? mediaUrl(remoteUrl) : null;
  const duration = hydrated?.audio_duration ?? null;
  return { src, file, remoteUrl, hasCloudUrl: Boolean(remoteUrl), duration, sha256: null };
}

export function getNodeImageSha256(
  node: CanvasFlowNode | undefined,
  hydrated?: HydratedNodeState,
): string | null {
  if (!node) return null;
  // 若已显式设置/替换 asset_file，绝不继承旧生成 take 的 sha256
  if (node.data.asset_file) {
    return node.data.asset_sha256 || node.data.provenance?.sha256 || null;
  }
  const activeTake =
    hydrated?.takes?.find((t) =>
      hydrated.active_take_id ? t.tid === hydrated.active_take_id : t.active,
    ) || hydrated?.takes?.[0];
  return (
    activeTake?.sha256 ||
    node.data.asset_sha256 ||
    node.data.provenance?.sha256 ||
    null
  );
}

export interface RefThumbChip {
  edgeId: string;
  nodeId: string;
  index: number;
  title: string;
  role: ImageSemanticRole;
  file: string | null;
}

export function getIncomingInfo(
  nodeId: string,
  nodes: CanvasFlowNode[],
  edges: CanvasFlowEdge[],
  hydratedMap: Record<string, HydratedNodeState>,
): {
  firstFrameEdge: CanvasFlowEdge | null;
  refEdges: CanvasFlowEdge[];
  audioRefEdge: CanvasFlowEdge | null;
  shotEdges: CanvasFlowEdge[];
  bgmEdges: CanvasFlowEdge[];
  voEdges: CanvasFlowEdge[];
  lockedAspect: AspectRatio | null;
  lockedSourceTitle: string | null;
  refChips: RefThumbChip[];
} {
  const incoming = edges.filter((e) => e.target === nodeId);
  const firstFrameEdge = incoming.find((e) => e.targetHandle === "first_frame") || null;
  const audioRefEdge = incoming.find((e) => e.targetHandle === "audio_ref") || null;
  const shotEdges = incoming.filter((e) => e.targetHandle === "shots");
  const bgmEdges = incoming.filter((e) => e.targetHandle === "bgm");
  const voEdges = incoming.filter((e) => e.targetHandle === "vo");
  const refEdges = incoming.filter(
    (e) => !e.targetHandle || e.targetHandle === "ref",
  );

  const nodesById = new Map(nodes.map((n) => [n.id, n]));
  const refChips: RefThumbChip[] = refEdges.map((e, idx) => {
    const src = nodesById.get(e.source);
    const file = getNodeImageFile(src, hydratedMap[e.source]);
    const role = (src?.data.image_role as ImageSemanticRole | undefined) ||
      (src?.data.provenance ? "frame" : "storyboard");
    return {
      edgeId: e.id,
      nodeId: e.source,
      index: idx + 1,
      title: src?.data.title || `图${idx + 1}`,
      role,
      file,
    };
  });

  const leadEdge = firstFrameEdge || refEdges[0] || null;
  if (!leadEdge) {
    return {
      firstFrameEdge,
      refEdges,
      audioRefEdge,
      shotEdges,
      bgmEdges,
      voEdges,
      lockedAspect: null,
      lockedSourceTitle: null,
      refChips,
    };
  }
  const src = nodesById.get(leadEdge.source);
  if (!src || src.type !== "image") {
    return {
      firstFrameEdge,
      refEdges,
      audioRefEdge,
      shotEdges,
      bgmEdges,
      voEdges,
      lockedAspect: null,
      lockedSourceTitle: null,
      refChips,
    };
  }
  const info = getNodeAspectInfo(src, hydratedMap[src.id]);
  return {
    firstFrameEdge,
    refEdges,
    audioRefEdge,
    shotEdges,
    bgmEdges,
    voEdges,
    lockedAspect: info.exact ? info.aspect : null,
    lockedSourceTitle: src.data.title || "参考图",
    refChips,
  };
}

/** 根据 shot_order 规范化 SmartFilm 上游分镜有序序列（保序、追加新连、剔除已断） */
export function resolveOrderedSmartFilmShots(
  filmNode: CanvasFlowNode,
  nodes: CanvasFlowNode[],
  edges: CanvasFlowEdge[],
): CanvasFlowNode[] {
  const nodesById = new Map(nodes.map((n) => [n.id, n]));
  const connectedIds: string[] = [];
  const seen = new Set<string>();
  for (const e of edges) {
    if (e.target === filmNode.id && e.targetHandle === "shots" && !seen.has(e.source)) {
      const src = nodesById.get(e.source);
      if (src && (src.type === "video" || src.type === "imported_film")) {
        seen.add(e.source);
        connectedIds.push(e.source);
      }
    }
  }
  const savedOrder = Array.isArray(filmNode.data.shot_order) ? filmNode.data.shot_order : [];
  const orderedIds: string[] = [];
  const added = new Set<string>();
  for (const sid of savedOrder) {
    if (seen.has(sid) && !added.has(sid)) {
      added.add(sid);
      orderedIds.push(sid);
    }
  }
  for (const cid of connectedIds) {
    if (!added.has(cid)) {
      added.add(cid);
      orderedIds.push(cid);
    }
  }
  return orderedIds
    .map((id) => nodesById.get(id))
    .filter((n): n is CanvasFlowNode => Boolean(n));
}

/** 客户端即时计算 SmartFilm 就绪度（服务端 hydrated.smart_film_readiness 可覆盖，本地秒级响应） */
export function computeClientSmartFilmReadiness(
  filmNode: CanvasFlowNode,
  nodes: CanvasFlowNode[],
  edges: CanvasFlowEdge[],
  hydratedMap: Record<string, HydratedNodeState>,
): SmartFilmReadiness {
  const orderedShots = resolveOrderedSmartFilmShots(filmNode, nodes, edges);
  const targetAspect: AspectRatio =
    filmNode.data.film_aspect === "16:9" ? "16:9" : "9:16";
  const missing: string[] = [];
  const mismatches: string[] = [];
  let readyShots = 0;
  let totalDuration = 0;

  const nodesById = new Map(nodes.map((n) => [n.id, n]));
  const missingSet = new Set<string>();

  for (const shot of orderedShots) {
    const h = hydratedMap[shot.id];
    const file = getNodeVideoFile(shot, h);
    let dur = Number(shot.data.duration) || 5;
    if (shot.type === "imported_film") {
      const sel = resolveImportedFilmSelection(shot, h);
      dur =
        (sel.kind === "version" ? sel.version?.duration : sel.take?.duration) ||
        Number(shot.data.duration) ||
        5;
    } else {
      const activeTake =
        h?.takes?.find((t) => (h.active_take_id ? t.tid === h.active_take_id : t.active)) ||
        h?.takes?.[0];
      dur = activeTake?.duration || Number(shot.data.duration) || 5;
    }
    totalDuration += dur;

    const info = getNodeAspectInfo(shot, h);
    if (info.aspect !== targetAspect) {
      mismatches.push(shot.id);
    }

    if (file) {
      readyShots += 1;
    } else {
      if (!missingSet.has(shot.id)) {
        missingSet.add(shot.id);
        missing.push(shot.id);
      }
      // 同时检查其未就绪的上游图片/音频节点
      for (const e of edges) {
        if (e.target !== shot.id) continue;
        const up = nodesById.get(e.source);
        if (!up) continue;
        const upH = hydratedMap[up.id];
        if (up.type === "image" && !getNodeImageFile(up, upH) && !missingSet.has(up.id)) {
          missingSet.add(up.id);
          missing.push(up.id);
        } else if (up.type === "audio" && !getNodeAudioSrc(up, upH).src && !missingSet.has(up.id)) {
          missingSet.add(up.id);
          missing.push(up.id);
        }
      }
    }
  }

  // 也检查直接连入 SmartFilm 的 BGM / VO AudioNode 是否缺失
  for (const e of edges) {
    if (e.target === filmNode.id && (e.targetHandle === "bgm" || e.targetHandle === "vo")) {
      const up = nodesById.get(e.source);
      if (up && up.type === "audio" && !getNodeAudioSrc(up, hydratedMap[up.id]).src) {
        if (!missingSet.has(up.id)) {
          missingSet.add(up.id);
          missing.push(up.id);
        }
      }
    }
  }

  const serverReady = hydratedMap[filmNode.id]?.smart_film_readiness;
  return {
    total_shots: orderedShots.length,
    ready_shots: readyShots,
    missing_node_ids: serverReady?.missing_node_ids?.length
      ? serverReady.missing_node_ids
      : missing,
    total_duration_s: Math.round(totalDuration * 10) / 10,
    aspect_mismatches: mismatches,
    stale_since_last_render: Boolean(serverReady?.stale_since_last_render),
  };
}

function parseAppliedRefIdentity(entry: HydratedRefEntry | null | undefined): {
  sha256: string | null;
  file: string | null;
} | null {
  if (!entry) return null;
  if (typeof entry === "string") {
    const clean = entry.trim();
    if (!clean) return null;
    const m = clean.match(/(?:^|\/)(?:canvas|frame|audioref)_([0-9a-f]{12})(?:[_.]|$)/i);
    return { sha256: m ? m[1].toLowerCase() : null, file: clean };
  }
  const sha = entry.sha256 ? entry.sha256.trim().toLowerCase() : null;
  const file = entry.file ? entry.file.trim() : null;
  if (!sha && !file) return null;
  return { sha256: sha, file };
}

function refIdentitiesMatch(
  cur: { sha256: string | null; file: string | null },
  app: { sha256: string | null; file: string | null },
): boolean {
  if (cur.sha256 && app.sha256) {
    const a = cur.sha256.toLowerCase();
    const b = app.sha256.toLowerCase();
    const len = Math.min(a.length, b.length);
    if (len >= 12) return a.slice(0, len) === b.slice(0, len);
    return a === b;
  }
  if (cur.file && app.file) {
    if (cur.file === app.file) return true;
    const baseA = cur.file.split("/").pop();
    const baseB = app.file.split("/").pop();
    if (baseA && baseB && baseA === baseB) return true;
  }
  return false;
}

function refListsEqual(
  curList: { sha256: string | null; file: string | null }[],
  appList: { sha256: string | null; file: string | null }[],
): boolean {
  if (curList.length !== appList.length) return false;
  const used = new Array<boolean>(appList.length).fill(false);
  for (const c of curList) {
    const idx = appList.findIndex((a, i) => !used[i] && refIdentitiesMatch(c, a));
    if (idx === -1) return false;
    used[idx] = true;
  }
  return true;
}

export function roleSummaryLabel(role?: string | null): string {
  switch ((role || "").toLowerCase()) {
    case "fl2va":
    case "strict":
      return "严格首帧 FL2VA";
    case "ref2va":
    case "ref":
      return "参考图 Ref2VA";
    case "t2va":
    case "t2v":
      return "纯文本 T2V";
    case "i2i":
      return "参考图生图";
    case "image":
    case "t2i":
      return "文生图";
    case "bgm":
    case "bgm_generate":
      return "AI 作曲";
    case "tts":
      return "AI 配音";
    default:
      return role || "";
  }
}

export function computeNodeDirty(
  node: CanvasFlowNode,
  hydrated: HydratedNodeState | undefined,
  incomingEdges: CanvasFlowEdge[],
  nodesById: Map<string, CanvasFlowNode>,
  hydratedMap: Record<string, HydratedNodeState>,
): { isDirty: boolean; hasResult: boolean; changedFields: string[] } {
  const hasResult = Boolean(
    hydrated?.active_file ||
      hydrated?.audio_url ||
      (hydrated?.takes && hydrated.takes.length > 0),
  );
  const applied = hydrated?.applied;
  if (!applied || !hydrated?.job_id) {
    return { isDirty: false, hasResult, changedFields: [] };
  }

  const changed: string[] = [];
  const draftPrompt = (node.data.draft_prompt ?? "").trim();
  const appliedPrompt = (applied.prompt ?? "").trim();
  if (draftPrompt !== appliedPrompt) changed.push("提示词");

  if (node.type === "video") {
    const curModel = normalizeVideoModel(node.data.model);
    const appModel = applied.model ? normalizeVideoModel(applied.model) : null;
    if (appModel && curModel !== appModel) changed.push("模型");
    const curDlg = (node.data.dialogue_text ?? "").trim();
    const appDlg = (applied.dialogue_text ?? "").trim();
    if (applied.dialogue_text !== undefined && curDlg !== appDlg) changed.push("台词");
  } else if (node.type === "image") {
    const curModel = (node.data.model || "qwen-image-2.1").trim().toLowerCase();
    const appModel = (applied.model || "").trim().toLowerCase();
    if (appModel && curModel !== appModel) changed.push("模型");
  }

  const ffEdge = incomingEdges.find((e) => e.targetHandle === "first_frame");
  const refEdges = incomingEdges.filter(
    (e) => !e.targetHandle || e.targetHandle === "ref",
  );
  const audioRefEdge = incomingEdges.find((e) => e.targetHandle === "audio_ref");

  const leadEdge = ffEdge || refEdges[0] || null;
  const leadNode = leadEdge ? nodesById.get(leadEdge.source) : undefined;
  const leadInfo =
    leadNode && leadNode.type === "image"
      ? getNodeAspectInfo(leadNode, hydratedMap[leadNode.id])
      : null;
  const effectiveAspect =
    leadInfo && leadInfo.exact
      ? leadInfo.aspect
      : normalizeAspect(node.data.aspect as string | undefined);
  const appliedAspect = applied.aspect ? normalizeAspect(applied.aspect) : null;
  if (appliedAspect && (node.type === "video" || node.type === "image") && effectiveAspect !== appliedAspect) {
    changed.push("画幅");
  }

  if (node.type === "video" && applied.duration != null && node.data.duration != null) {
    if (Math.abs(Number(node.data.duration) - Number(applied.duration)) > 0.15) {
      changed.push("时长");
    }
  }

  if (node.type === "video") {
    const ffNode = ffEdge ? nodesById.get(ffEdge.source) : undefined;
    const curFfFile = ffEdge ? getNodeImageFile(ffNode, hydratedMap[ffEdge.source]) : null;
    const curFfSha = ffEdge ? getNodeImageSha256(ffNode, hydratedMap[ffEdge.source]) : null;
    const appFfParsed = parseAppliedRefIdentity(applied.first_frame);
    const curFfStrict = Boolean(ffEdge && isH3Model(node.data.model));
    const appFfStrict = (applied.first_frame_mode || "auto") === "strict";
    const curFfPresent = Boolean(curFfFile || curFfSha);
    const appFfPresent = Boolean(appFfParsed);
    if (
      curFfStrict !== appFfStrict ||
      curFfPresent !== appFfPresent ||
      (curFfPresent &&
        appFfParsed &&
        !refIdentitiesMatch({ sha256: curFfSha, file: curFfFile }, appFfParsed))
    ) {
      changed.push("首帧连线");
    }

    const appAudioRef = parseAppliedRefIdentity(applied.audio_ref);
    const audioNode = audioRefEdge ? nodesById.get(audioRefEdge.source) : undefined;
    const curAudioInfo = audioRefEdge
      ? getNodeAudioSrc(audioNode, hydratedMap[audioRefEdge.source])
      : null;
    const curAudioId =
      curAudioInfo && curAudioInfo.src && (curAudioInfo.sha256 || curAudioInfo.file || curAudioInfo.remoteUrl)
        ? {
            sha256: curAudioInfo.sha256,
            file: curAudioInfo.file || curAudioInfo.remoteUrl,
          }
        : null;
    const curAudioPresent = Boolean(audioRefEdge && curAudioInfo?.src);
    const appAudioPresent = Boolean(appAudioRef);
    if (
      curAudioPresent !== appAudioPresent ||
      (curAudioPresent && appAudioPresent && curAudioId && appAudioRef && !refIdentitiesMatch(curAudioId, appAudioRef))
    ) {
      changed.push("音频参考");
    }
  }

  if (node.type === "video" || node.type === "image") {
    const curRefs = refEdges
      .map((e) => {
        const src = nodesById.get(e.source);
        const file = getNodeImageFile(src, hydratedMap[e.source]);
        const sha256 = getNodeImageSha256(src, hydratedMap[e.source]);
        return file || sha256 ? { file, sha256 } : null;
      })
      .filter((x): x is { file: string | null; sha256: string | null } => Boolean(x));
    const appRefs = (applied.ref_items || [])
      .map(parseAppliedRefIdentity)
      .filter((x): x is { file: string | null; sha256: string | null } => Boolean(x));
    if (!refListsEqual(curRefs, appRefs)) {
      changed.push("参考图连线");
    }
  }

  return { isDirty: changed.length > 0, hasResult, changedFields: changed };
}

export function newNodeId(prefix: string): string {
  const rand = Math.random().toString(36).slice(2, 8);
  return `${prefix}_${Date.now().toString(36)}_${rand}`;
}

export function newClientRequestId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `req_${Date.now().toString(36)}_${Math.random().toString(36).slice(2, 12)}`;
}

export function fmtTimecode(sec?: number | null): string {
  if (sec == null || !Number.isFinite(sec)) return "00.00s";
  const s = Math.max(0, sec);
  if (s < 60) return `${s.toFixed(2).padStart(5, "0")}s`;
  const m = Math.floor(s / 60);
  const rem = s - m * 60;
  return `${m}:${rem.toFixed(2).padStart(5, "0")}`;
}

export function formatClockDuration(sec?: number | null): string {
  if (sec == null || !Number.isFinite(sec) || sec < 0) return "00:00";
  const total = Math.round(sec);
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

export function fmtRelativeTime(ts?: number | null): string {
  if (!ts) return "";
  const ms = ts < 1e12 ? ts * 1000 : ts;
  const diff = Math.max(0, Date.now() - ms);
  const sec = Math.floor(diff / 1000);
  if (sec < 45) return "刚刚";
  const min = Math.floor(sec / 60);
  if (min < 60) return `${min} 分钟前`;
  const hr = Math.floor(min / 60);
  if (hr < 24) return `${hr} 小时前`;
  const days = Math.floor(hr / 24);
  if (days === 1) return "昨天";
  if (days < 7) return `${days} 天前`;
  return fmtTime(ts);
}

export function isEditableTarget(target: EventTarget | null): boolean {
  const check = (el: EventTarget | null): boolean => {
    if (!(el instanceof HTMLElement)) return false;
    const tag = el.tagName;
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return true;
    if (el.isContentEditable) return true;
    return Boolean(el.closest("[contenteditable='true']"));
  };
  return check(target) || check(typeof document !== "undefined" ? document.activeElement : null);
}

/** 从剪贴板文本中识别 Studio 工单链接或工单号（#/jobs/<id>、#/samples/<id>、vk-... 等） */
export function extractJobRefFromPaste(raw: string): string | null {
  const t = raw.trim();
  if (!t || t.includes("\n") || t.length > 260) return null;
  const hashMatch = t.match(/#\/(jobs|samples)\/([^/?#\s]+)/i);
  if (hashMatch) {
    const kind = hashMatch[1].toLowerCase();
    let id = hashMatch[2];
    try {
      id = decodeURIComponent(id);
    } catch {
      /* ignore */
    }
    return kind === "samples" && !id.startsWith("sample-") ? `sample-${id}` : id;
  }
  const pathMatch = t.match(/\/(?:jobs|samples)\/([A-Za-z0-9._-]+)(?:[/?#]|$)/i);
  if (pathMatch) return pathMatch[1];
  if (/^(?:vk-[A-Za-z0-9._-]+|sample-[A-Za-z0-9._-]+|ep\d+-[A-Za-z0-9._-]+|J\d{2,}[A-Za-z0-9._-]*)$/i.test(t)) {
    return t;
  }
  return null;
}

/** 按指定帧率精准步进 ±1 帧，落在帧中心 (k+0.5)/fps 避免帧边界抖动 */
export function stepVideoFrame(video: HTMLVideoElement, delta: -1 | 1, fps = DEFAULT_FPS): number {
  const rate = fps > 0 && Number.isFinite(fps) ? fps : DEFAULT_FPS;
  if (!video.paused) video.pause();
  const cur = Number.isFinite(video.currentTime) ? Math.max(0, video.currentTime) : 0;
  const duration = Number.isFinite(video.duration) && video.duration > 0 ? video.duration : 0;
  const curFrame = Math.floor(cur * rate + 1e-6);
  const maxFrame = duration > 0 ? Math.max(0, Math.floor(duration * rate - 1e-6)) : curFrame + 1;
  const nextFrame = Math.max(0, Math.min(maxFrame, curFrame + delta));
  let target = (nextFrame + 0.5) / rate;
  if (duration > 0) target = Math.min(target, Math.max(0, duration - 0.005));
  video.currentTime = target;
  return target;
}

/* ── 父子分区坐标换算与无重叠空间排布算法 ────────────────────────────────── */
export interface Rect {
  x: number;
  y: number;
  w: number;
  h: number;
}

/** 计算节点在画布上的绝对坐标（兼容 React Flow parentId 相对坐标） */
export function getAbsoluteNodePosition(
  node: CanvasFlowNode,
  nodesById: Map<string, CanvasFlowNode>,
): { x: number; y: number } {
  let x = node.position.x;
  let y = node.position.y;
  let curParent = node.parentId;
  const visited = new Set<string>([node.id]);
  while (curParent && !visited.has(curParent)) {
    visited.add(curParent);
    const parent = nodesById.get(curParent);
    if (!parent) break;
    x += parent.position.x;
    y += parent.position.y;
    curParent = parent.parentId;
  }
  return { x, y };
}

export function getDefaultNodeSize(node: CanvasFlowNode): { w: number; h: number } {
  if (node.type === "section") {
    if (node.data.collapsed) return { w: 340, h: 72 };
    const sw = typeof node.style?.width === "number" ? node.style.width : 460;
    const sh = typeof node.style?.height === "number" ? node.style.height : 360;
    return { w: sw, h: sh };
  }
  if (node.type === "smart_film") return { w: 448, h: 520 };
  if (node.type === "audio") return { w: 296, h: 240 };
  if (node.type === "image") return { w: 288, h: 310 };
  if (node.type === "imported_film") return { w: 324, h: 360 };
  return { w: 324, h: 350 };
}

export function estimateNodeBox(
  node: CanvasFlowNode,
  nodesById?: Map<string, CanvasFlowNode>,
): Rect {
  const def = getDefaultNodeSize(node);
  const abs = nodesById ? getAbsoluteNodePosition(node, nodesById) : node.position;
  const sw = typeof node.style?.width === "number" ? node.style.width : 0;
  const sh = typeof node.style?.height === "number" ? node.style.height : 0;
  const mw = node.measured?.width || 0;
  const mh = node.measured?.height || 0;
  return {
    x: abs.x,
    y: abs.y,
    w: node.type === "section" ? (sw || mw || def.w) : Math.max(mw, def.w),
    h: node.type === "section" ? (sh || mh || def.h) : Math.max(mh, def.h),
  };
}

function rectsOverlap(a: Rect, b: Rect, gap: number): boolean {
  return !(
    a.x + a.w + gap <= b.x ||
    b.x + b.w + gap <= a.x ||
    a.y + a.h + gap <= b.y ||
    b.y + b.h + gap <= a.y
  );
}

export function findFreePosition(
  originX: number,
  originY: number,
  w: number,
  h: number,
  existingNodes: CanvasFlowNode[],
  gap = 28,
): { x: number; y: number } {
  const nodesById = new Map(existingNodes.map((n) => [n.id, n]));
  const boxes = existingNodes
    .filter((n) => n.type !== "section" && !n.hidden)
    .map((n) => estimateNodeBox(n, nodesById));
  let y = originY;
  for (let i = 0; i < 64; i++) {
    const candidate: Rect = { x: originX, y, w, h };
    if (!boxes.some((b) => rectsOverlap(candidate, b, gap))) {
      return { x: Math.round(originX), y: Math.round(y) };
    }
    y += 56;
  }
  return { x: Math.round(originX + 40), y: Math.round(originY + 40) };
}

/** 抽帧派生分支的无碰撞水平双卡排布：[抽帧图片卡] -> [派生视频卡] */
export function planDerivationBranchLayout(
  sourceNode: CanvasFlowNode,
  existingNodes: CanvasFlowNode[],
): { framePos: { x: number; y: number }; videoPos: { x: number; y: number } } {
  const nodesById = new Map(existingNodes.map((n) => [n.id, n]));
  const src = estimateNodeBox(sourceNode, nodesById);
  const frameW = 288;
  const frameH = 310;
  const videoW = 324;
  const videoH = 360;
  const hGap = 72;
  const gap = 28;
  const frameX = src.x + src.w + hGap;
  const videoX = frameX + frameW + hGap;
  const boxes = existingNodes
    .filter((n) => n.type !== "section" && !n.hidden)
    .map((n) => estimateNodeBox(n, nodesById));

  let y = src.y;
  for (let i = 0; i < 80; i++) {
    const fBox: Rect = { x: frameX, y, w: frameW, h: frameH };
    const vBox: Rect = { x: videoX, y, w: videoW, h: videoH };
    const hit = boxes.some(
      (b) => rectsOverlap(fBox, b, gap) || rectsOverlap(vBox, b, gap),
    );
    if (!hit) {
      return {
        framePos: { x: Math.round(frameX), y: Math.round(y) },
        videoPos: { x: Math.round(videoX), y: Math.round(y) },
      };
    }
    y += 64;
  }
  return {
    framePos: { x: Math.round(frameX), y: Math.round(src.y) },
    videoPos: { x: Math.round(videoX), y: Math.round(src.y) },
  };
}

/** 自然排序选中视频（按 shot_code/标题编号 S01..S16，再按画布从左到右、从上到下） */
export function sortNodesForTimeline(
  targetNodes: CanvasFlowNode[],
  allNodes: CanvasFlowNode[],
): CanvasFlowNode[] {
  const nodesById = new Map(allNodes.map((n) => [n.id, n]));
  const extractShotNum = (n: CanvasFlowNode): number | null => {
    const raw = `${n.data.shot_code || ""} ${n.data.title || ""}`;
    const m = raw.match(/(?:^|[^A-Za-z0-9])S0*(\d+)(?:$|[^0-9])|第\s*(\d+)\s*镜|镜\s*(\d+)/i);
    const numStr = m?.[1] || m?.[2] || m?.[3];
    if (numStr) {
      const parsed = Number(numStr);
      if (Number.isFinite(parsed)) return parsed;
    }
    return null;
  };
  return [...targetNodes].sort((a, b) => {
    const na = extractShotNum(a);
    const nb = extractShotNum(b);
    if (na != null && nb != null && na !== nb) return na - nb;
    if (na != null && nb == null) return -1;
    if (na == null && nb != null) return 1;
    const pa = getAbsoluteNodePosition(a, nodesById);
    const pb = getAbsoluteNodePosition(b, nodesById);
    if (Math.abs(pa.y - pb.y) > 120) return pa.y - pb.y;
    return pa.x - pb.x;
  });
}

/** 客户端视频帧解码校验（16×16 像素采样，绝不加 crossOrigin="anonymous"） */
export async function verifyVideoFrameReady(
  video: HTMLVideoElement | null | undefined,
  fps = DEFAULT_FPS,
): Promise<{
  ok: boolean;
  timestamp_s: number;
  isNearBlack: boolean;
  clientChecked: boolean;
  reason?: string;
}> {
  if (!video) {
    return {
      ok: false,
      timestamp_s: 0,
      isNearBlack: false,
      clientChecked: false,
      reason: "请先展开并加载视频画面后再取帧",
    };
  }
  if (!video.paused) video.pause();

  const rate = fps > 0 && Number.isFinite(fps) ? fps : DEFAULT_FPS;
  const rawTime = Number.isFinite(video.currentTime) ? Math.max(0, video.currentTime) : 0;
  const duration = Number.isFinite(video.duration) && video.duration > 0 ? video.duration : 0;

  const waitDecode = async (): Promise<boolean> => {
    if (video.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA && video.videoWidth > 0 && video.played.length > 0) {
      return true;
    }
    return new Promise<boolean>((resolve) => {
      let settled = false;
      const done = (ok: boolean) => {
        if (settled) return;
        settled = true;
        window.clearTimeout(timer);
        video.removeEventListener("seeked", onSeeked);
        video.removeEventListener("error", onError);
        resolve(ok);
      };
      const onSeeked = () => {
        const rvfc = (video as HTMLVideoElement & {
          requestVideoFrameCallback?: (cb: () => void) => number;
        }).requestVideoFrameCallback;
        if (typeof rvfc === "function") {
          rvfc.call(video, () => done(true));
        } else {
          requestAnimationFrame(() => done(true));
        }
      };
      const onError = () => done(false);
      const timer = window.setTimeout(() => done(video.readyState >= 2 && video.videoWidth > 0), 2500);
      video.addEventListener("seeked", onSeeked, { once: true });
      video.addEventListener("error", onError, { once: true });

      const frameIdx = Math.floor(rawTime * rate + 1e-6);
      let target = (frameIdx + 0.5) / rate;
      if (Math.abs(target - rawTime) < 1e-5) target = rawTime + 0.0001;
      if (duration > 0) target = Math.min(Math.max(0, target), Math.max(0, duration - 0.01));
      if (Math.abs(target - video.currentTime) < 1e-6) {
        target = Math.max(0, target - 0.0002);
      }
      try {
        video.currentTime = target;
      } catch {
        done(false);
      }
    });
  };

  const decoded = await waitDecode();
  const ts = Number.isFinite(video.currentTime) ? Math.max(0, video.currentTime) : rawTime;
  if (!decoded || video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA || video.videoWidth <= 0) {
    return {
      ok: false,
      timestamp_s: ts,
      isNearBlack: false,
      clientChecked: false,
      reason: "当前画面尚未解码完成，请先播放或微调进度条后再取帧",
    };
  }

  const src = video.currentSrc || video.src || "";
  const isSameOrigin =
    src.startsWith("/") ||
    src.startsWith("blob:") ||
    (typeof window !== "undefined" && src.startsWith(window.location.origin));
  if (!isSameOrigin) {
    return { ok: true, timestamp_s: ts, isNearBlack: false, clientChecked: false };
  }

  try {
    const c = document.createElement("canvas");
    c.width = 16;
    c.height = 16;
    const ctx = c.getContext("2d", { willReadFrequently: true });
    if (!ctx) return { ok: true, timestamp_s: ts, isNearBlack: false, clientChecked: false };
    ctx.drawImage(video, 0, 0, 16, 16);
    const { data } = ctx.getImageData(0, 0, 16, 16);
    let maxAlpha = 0;
    let maxRgb = 0;
    for (let i = 0; i < data.length; i += 4) {
      if (data[i + 3] > maxAlpha) maxAlpha = data[i + 3];
      if (data[i] > maxRgb) maxRgb = data[i];
      if (data[i + 1] > maxRgb) maxRgb = data[i + 1];
      if (data[i + 2] > maxRgb) maxRgb = data[i + 2];
    }
    if (maxAlpha === 0) {
      return {
        ok: false,
        timestamp_s: ts,
        isNearBlack: false,
        clientChecked: true,
        reason: "浏览器尚未完成该帧像素解码，请轻推一帧后再试",
      };
    }
    return { ok: true, timestamp_s: ts, isNearBlack: maxRgb <= 2, clientChecked: true };
  } catch {
    return { ok: true, timestamp_s: ts, isNearBlack: false, clientChecked: false };
  }
}

/** React Flow v12 要求父分区节点必须严格排在子节点之前 */
export function sortNodesParentsFirst(nodes: CanvasFlowNode[]): CanvasFlowNode[] {
  const sections: CanvasFlowNode[] = [];
  const others: CanvasFlowNode[] = [];
  for (const n of nodes) {
    if (n.type === "section") sections.push(n);
    else others.push(n);
  }
  return [...sections, ...others];
}

export function normalizeNodeType(raw: string | undefined): CanvasNodeType {
  if (raw === "film") return "imported_film";
  if (
    raw === "image" ||
    raw === "video" ||
    raw === "imported_film" ||
    raw === "audio" ||
    raw === "smart_film" ||
    raw === "section"
  ) {
    return raw;
  }
  return "video";
}

export const SECTION_MIN_W = 320;
export const SECTION_MIN_H = 180;
export const SECTION_COLLAPSED_W = 340;
export const SECTION_COLLAPSED_H = 72;

export const SERVER_OWNED_DATA_KEYS = [
  "job_id",
  "slot_id",
  "session_id",
  "last_task_id",
  "last_task_summary",
  "pending_agent_op",
] as const;

export function serializeNodes(nodes: CanvasFlowNode[]): StoredCanvasNode[] {
  const sorted = sortNodesParentsFirst(nodes);
  const validSections = new Set(sorted.filter((n) => n.type === "section").map((n) => n.id));
  return sorted.map((n) => {
    const out: StoredCanvasNode = {
      id: n.id,
      type: normalizeNodeType(n.type),
      position: { x: Math.round(n.position.x), y: Math.round(n.position.y) },
      data: { ...n.data },
    };
    if (n.parentId && validSections.has(n.parentId) && n.type !== "section") {
      out.parentId = n.parentId;
      if (n.extent === "parent") {
        out.extent = "parent";
      }
    }
    const w = typeof n.style?.width === "number" ? Math.round(n.style.width) : undefined;
    const h = typeof n.style?.height === "number" ? Math.round(n.style.height) : undefined;
    if (n.type === "section") {
      out.style = n.data?.collapsed
        ? { width: SECTION_COLLAPSED_W, height: SECTION_COLLAPSED_H }
        : {
            width: Math.max(SECTION_MIN_W, w || 460),
            height: Math.max(SECTION_MIN_H, h || 360),
          };
    }
    return out;
  });
}

export function serializeEdges(edges: CanvasFlowEdge[]): StoredCanvasEdge[] {
  return edges.map((e) => ({
    id: e.id,
    source: e.source,
    target: e.target,
    sourceHandle: e.sourceHandle ?? "out",
    targetHandle: e.targetHandle ?? "ref",
  }));
}

/** 仅覆盖持久化字段的稳定指纹：彻底排除 selected/dragging/measured，防止点选触发保存与 409 风暴 */
export function persistentGraphFingerprint(
  name: string,
  nodes: CanvasFlowNode[],
  edges: CanvasFlowEdge[],
): string {
  return JSON.stringify({
    name,
    nodes: serializeNodes(nodes),
    edges: serializeEdges(edges),
  });
}

export function canonicalizeJson(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(canonicalizeJson);
  if (value && typeof value === "object") {
    const out: Record<string, unknown> = {};
    for (const key of Object.keys(value as Record<string, unknown>).sort()) {
      const v = (value as Record<string, unknown>)[key];
      if (v !== undefined) out[key] = canonicalizeJson(v);
    }
    return out;
  }
  return value;
}

/** 剥离服务端写回字段（job_id/slot_id/last_task_id 等）并递归按键排序后的用户可编辑图指纹，避免 Python/JS 键序差异误报 409 */
export function userEditableGraphFingerprint(
  name: string,
  nodes: StoredCanvasNode[],
  edges: StoredCanvasEdge[],
): string {
  const canonicalNodes = serializeNodes(hydrateFlowNodes(nodes || [])).map((n) => {
    const cleanData: Record<string, unknown> = { ...n.data };
    for (const k of SERVER_OWNED_DATA_KEYS) {
      delete cleanData[k];
    }
    return { ...n, data: cleanData };
  });
  const canonicalEdges = serializeEdges(hydrateFlowEdges(edges || []));
  return JSON.stringify(
    canonicalizeJson({ name, nodes: canonicalNodes, edges: canonicalEdges }),
  );
}

/** 仅合入服务端拥有的节点运行键（含清理已移除的 pending_agent_op），绝不覆盖用户本地草稿编辑 */
export function mergeServerOwnedKeysIntoNodes(
  localNodes: CanvasFlowNode[],
  serverNodes: StoredCanvasNode[],
): { nodes: CanvasFlowNode[]; changed: boolean } {
  const srvMap = new Map(serverNodes.map((n) => [n.id, n]));
  let changed = false;
  const next = localNodes.map((n) => {
    const srv = srvMap.get(n.id);
    if (!srv?.data) return n;
    let nodeChanged = false;
    const nextData: Record<string, unknown> = { ...n.data };
    for (const k of SERVER_OWNED_DATA_KEYS) {
      const sv = srv.data[k];
      const lv = n.data[k];
      if (sv === undefined) {
        if (lv !== undefined) {
          delete nextData[k];
          nodeChanged = true;
        }
      } else if (JSON.stringify(lv) !== JSON.stringify(sv)) {
        nextData[k] = sv;
        nodeChanged = true;
      }
    }
    if (!nodeChanged) return n;
    changed = true;
    return { ...n, data: nextData as CanvasFlowNode["data"] };
  });
  return { nodes: changed ? next : localNodes, changed };
}

export function hydrateFlowNodes(stored: StoredCanvasNode[]): CanvasFlowNode[] {
  const raw = (stored || []).map((n) => ({
    ...n,
    type: normalizeNodeType(n.type),
  }));
  const sectionMap = new Map<string, StoredCanvasNode>();
  for (const n of raw) {
    if (n.type === "section") sectionMap.set(n.id, n);
  }
  const hydrated: CanvasFlowNode[] = raw.map((n) => {
    const isSection = n.type === "section";
    const parent = !isSection && n.parentId ? sectionMap.get(n.parentId) : undefined;
    const node: CanvasFlowNode = {
      id: n.id,
      type: n.type,
      position: n.position || { x: 0, y: 0 },
      data: n.data || {},
      ...(parent ? { parentId: parent.id } : {}),
      ...(parent && n.extent === "parent" ? { extent: "parent" as const } : {}),
      ...(parent?.data?.collapsed ? { hidden: true } : {}),
      ...(isSection
        ? {
            zIndex: -10,
            style: n.data?.collapsed
              ? { width: SECTION_COLLAPSED_W, height: SECTION_COLLAPSED_H }
              : {
                  width: Math.max(SECTION_MIN_W, Number(n.style?.width) || 460),
                  height: Math.max(SECTION_MIN_H, Number(n.style?.height) || 360),
                },
          }
        : {}),
    };
    return node;
  });
  return sortNodesParentsFirst(hydrated);
}

export function hydrateFlowEdges(stored: StoredCanvasEdge[]): CanvasFlowEdge[] {
  return (stored || []).map((e) => ({
    id: e.id,
    type: "semantic",
    source: e.source,
    target: e.target,
    sourceHandle: e.sourceHandle ?? "out",
    targetHandle: e.targetHandle ?? "ref",
  }));
}
