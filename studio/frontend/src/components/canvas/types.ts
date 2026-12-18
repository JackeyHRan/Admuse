import type { Edge, Node } from "@xyflow/react";

export type AspectRatio = "9:16" | "16:9" | "3:4" | "4:3" | "1:1" | "21:9";
export type VideoModel = "h3" | "Seedance-2.5" | "Seedance-2.0-Fast";
export type ImageModel = "qwen-image-2.1" | "GPT-Image-2.5-Flare" | "Kling-Image-4.0";
export type CanvasNodeType =
  | "image"
  | "video"
  | "imported_film"
  | "audio"
  | "smart_film"
  | "section";
export type CanvasNodeStatus = "idle" | "waiting_agent" | "queued" | "running" | "done" | "failed";

export type ImageSemanticRole = "character" | "scene" | "storyboard" | "prop" | "frame";
export type AudioNodeMode = "bgm_library" | "bgm_generate" | "tts" | "upload";
export type SectionKind =
  | "character"
  | "scene"
  | "storyboard"
  | "shots"
  | "audio"
  | "film"
  | "custom";
export type SectionTint = "neutral" | "blue" | "violet" | "green" | "amber";
export type SmartFilmTransition = "" | "fade" | "hblur" | "fadeblack" | "smoothleft";
export type SubtitleStyle =
  | "stroke_shadow"
  | "feed"
  | "feed_yellow"
  | "karaoke_glow"
  | "neon_green";
export type ZoomLod = "detail" | "compact" | "overview";

export interface CanvasProvenance {
  source_job?: string;
  source_node_id?: string;
  source_title?: string;
  version_key?: string;
  version_label?: string;
  slot?: string;
  tid?: string;
  file?: string;
  timestamp_s?: number;
  sha256?: string;
  clean_clip_used?: boolean;
}

export interface CanvasNodeData extends Record<string, unknown> {
  title?: string;
  job_id?: string;
  slot_id?: string;
  session_id?: string;
  model?: string;
  aspect?: AspectRatio | string;
  duration?: number;
  draft_prompt?: string;
  asset_file?: string;
  asset_sha256?: string;
  width?: number;
  height?: number;
  pinned_version_key?: string;
  pinned_run?: string;
  pinned_take_id?: string;
  prefer_clean_frame?: boolean;
  provenance?: CanvasProvenance | null;
  last_task_id?: string;
  last_task_summary?: string;
  pending_agent_op?: Record<string, unknown> | null;
  origin?: "upload" | "generate" | "frame" | "library";

  /* v2 ImageNode fields */
  image_role?: ImageSemanticRole;
  persona_id?: string | null;

  /* v2 VideoNode fields */
  dialogue_text?: string;
  shot_code?: string;

  /* v2 AudioNode fields */
  audio_mode?: AudioNodeMode;
  bgm_id?: string | null;
  bgm_name?: string | null;
  bgm_artist?: string | null;
  bgm_mood?: string | null;
  remote_url?: string | null;
  audio_file?: string | null;
  audio_sha256?: string | null;
  audio_duration?: number | null;
  music_model?: "acestep" | "suno" | string;
  instrumental?: boolean;
  lyrics?: string;
  vocal_gender?: "" | "m" | "f";
  tts_engine?: "volcano" | "qwen3";
  voice_type?: string;
  voice_label?: string;
  tts_speed?: number;

  /* v2 GroupSectionNode fields */
  section_kind?: SectionKind;
  tint?: SectionTint;
  collapsed?: boolean;
  expanded_width?: number;
  expanded_height?: number;

  /* v2 SmartFilmNode fields */
  shot_order?: string[];
  muted_shots?: string[];
  shot_trims?: Record<string, { start?: number; end?: number }>;
  film_aspect?: "9:16" | "16:9";
  transition?: SmartFilmTransition;
  subtitles_enabled?: boolean;
  subtitle_style?: SubtitleStyle;
  keep_source_audio?: boolean;
  bgm_level_dbfs?: number;
  trim_breath?: boolean;
}

export type CanvasFlowNode = Node<CanvasNodeData, CanvasNodeType>;
export type CanvasFlowEdge = Edge;

export interface StoredCanvasNode {
  id: string;
  type: CanvasNodeType;
  position: { x: number; y: number };
  data: CanvasNodeData;
  parentId?: string | null;
  extent?: "parent" | null;
  style?: { width?: number; height?: number } | null;
}

export interface StoredCanvasEdge {
  id: string;
  source: string;
  target: string;
  sourceHandle?: string | null;
  targetHandle?: string | null;
}

export type HydratedRefEntry = string | { file?: string | null; sha256?: string | null };

export interface HydratedApplied {
  prompt?: string;
  full_prompt?: string;
  model?: string;
  aspect?: string;
  duration?: number | null;
  ref_items?: HydratedRefEntry[];
  first_frame?: HydratedRefEntry | null;
  first_frame_mode?: string;
  audio_ref?: HydratedRefEntry | null;
  dialogue_text?: string;
}

export interface HydratedTake {
  tid: string;
  active: boolean;
  file?: string;
  sha256?: string;
  prompt?: string;
  model?: string;
  seed?: number | null;
  attempt?: number | null;
  aspect?: string;
  role_summary?: string;
  slot?: string;
  fps?: number;
  width?: number;
  height?: number;
  duration?: number;
  remote_url?: string;
}

export interface HydratedVersion {
  key: string;
  run?: string;
  label?: string;
  file?: string;
  has_clean_clips?: boolean;
  width?: number;
  height?: number;
  duration?: number;
  fps?: number;
  created_at?: number | string;
}

export interface SmartFilmReadiness {
  total_shots: number;
  ready_shots: number;
  missing_node_ids: string[];
  total_duration_s: number;
  aspect_mismatches: string[];
  stale_since_last_render: boolean;
}

export interface HydratedNodeState {
  job_id?: string;
  job_exists?: boolean;
  accessible?: boolean;
  has_parts?: boolean;
  source_sha256?: string;
  source_mtime?: number;
  applied?: HydratedApplied | null;
  active_take_id?: string | null;
  active_file?: string | null;
  takes?: HydratedTake[];
  versions?: HydratedVersion[];
  status?: CanvasNodeStatus;
  progress_text?: string;
  error?: string | null;
  task_id?: string | null;
  session_id?: string | null;
  session_busy?: boolean;
  /* v2 fields */
  audio_url?: string | null;
  audio_duration?: number | null;
  smart_film_readiness?: SmartFilmReadiness | null;
}

export interface CanvasProjectSummary {
  id: string;
  name: string;
  owner: string;
  created_at: number;
  updated_at: number;
  rev: number;
  node_count: number;
  cover_file?: string | null;
}

export interface CanvasProject {
  id: string;
  name: string;
  owner: string;
  rev: number;
  created_at: number;
  updated_at: number;
  viewport: { x: number; y: number; zoom: number };
  nodes: StoredCanvasNode[];
  edges: StoredCanvasEdge[];
  hydrated: Record<string, HydratedNodeState>;
}

export interface CanvasJobPickItem {
  job_id: string;
  title: string;
  aspect?: string;
  cover_file?: string | null;
  published?: boolean;
  updated_at?: number;
  has_parts?: boolean;
  shot_count?: number;
}

export interface CanvasUploadResult {
  ok: boolean;
  file: string;
  width: number;
  height: number;
  aspect: AspectRatio;
  sha256: string;
}

export interface CanvasUploadAudioResult {
  ok: boolean;
  file: string;
  remote_url?: string | null;
  duration?: number | null;
  sha256: string;
}

export interface CanvasExtractFrameResult {
  ok: boolean;
  file: string;
  width: number;
  height: number;
  aspect: AspectRatio;
  sha256: string;
  clean_clip_used: boolean;
  is_near_black: boolean;
  provenance: CanvasProvenance;
}

export interface NodeConflictState {
  conflictType: "canvas_rev" | "job_field";
  detail: string;
  currentValues?: Record<string, unknown>;
  currentRev?: number;
  serverCanvas?: CanvasProject;
}

/* ── Studio 资产库桥接类型（GET /api/canvas-library）────────────────────── */
export type CanvasLibraryKind = "persona" | "bgm" | "prod" | "voice";

export interface LibraryPersonaItem {
  id: string;
  name: string;
  gender?: string;
  age?: string | number;
  role?: string;
  tags?: string[];
  front_file?: string | null;
  half_file?: string | null;
  has_voice?: boolean;
}

export interface LibraryBgmItem {
  id: string;
  name: string;
  mood?: string;
  artist?: string;
  duration?: number | null;
  remote_url?: string | null;
  file?: string | null;
  tags?: string[];
}

export interface LibraryProdItem {
  id: string;
  name: string;
  cover_file?: string | null;
  category?: string;
  files?: string[];
}

export interface LibraryVoiceItem {
  id: string;
  name: string;
  engine?: "volcano" | "qwen3";
  gender?: string;
  style?: string;
  persona_id?: string | null;
}

export interface CanvasBatchGenerateResult {
  ok: boolean;
  rev?: number;
  deduplicated?: boolean;
  batch_id?: string;
  queued_node_ids?: string[];
  skipped_node_ids?: string[];
  submitted?: number;
  hydrated?: Record<string, HydratedNodeState>;
  detail?: string;
}

export interface CanvasExpandJobResult {
  ok: boolean;
  rev?: number;
  job_id?: string;
  title?: string;
  canvas?: CanvasProject;
  nodes?: StoredCanvasNode[];
  edges?: StoredCanvasEdge[];
  added_nodes?: StoredCanvasNode[];
  added_edges?: StoredCanvasEdge[];
  hydrated?: Record<string, HydratedNodeState>;
}
