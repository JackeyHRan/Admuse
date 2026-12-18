import React, { useState } from "react";
import { Icon, Spinner } from "@/components/ui";
import type { AlignKind } from "./context";
import type { AspectRatio, CanvasFlowNode, VideoModel } from "./types";
import { ASPECT_OPTIONS, DURATION_OPTIONS, VIDEO_MODELS } from "./utils";

export function BatchSelectionHud({
  selectedNodes,
  batchBusy,
  onBatchGenerate,
  onSendToAgent,
  onWireToSmartFilm,
  onGroup,
  onUngroup,
  onAlign,
  onBatchUpdate,
}: {
  selectedNodes: CanvasFlowNode[];
  batchBusy: boolean;
  onBatchGenerate: () => void;
  onSendToAgent: () => void;
  onWireToSmartFilm: () => void;
  onGroup: () => void;
  onUngroup: (sectionId: string) => void;
  onAlign: (kind: AlignKind) => void;
  onBatchUpdate: (patch: { aspect?: AspectRatio; duration?: number; model?: VideoModel }) => void;
}) {
  const [openMenu, setOpenMenu] = useState<"align" | "params" | null>(null);

  const nonSections = selectedNodes.filter((n) => n.type !== "section");
  const selectedSection = selectedNodes.find((n) => n.type === "section");
  if (nonSections.length < 2 && !(selectedNodes.length >= 2)) return null;

  const hasVideoOrAudio = nonSections.some(
    (n) => n.type === "video" || n.type === "imported_film" || n.type === "audio",
  );
  const allVideos = nonSections.length > 0 && nonSections.every((n) => n.type === "video");
  const allVisual =
    nonSections.length > 0 &&
    nonSections.every((n) => n.type === "video" || n.type === "image");
  const generatableCount = nonSections.filter(
    (n) =>
      n.type === "video" ||
      (n.type === "image" &&
        n.data.origin !== "upload" &&
        n.data.origin !== "frame" &&
        !(n.data.origin === "library" && Boolean(n.data.asset_file))) ||
      (n.type === "audio" &&
        (n.data.audio_mode === "bgm_generate" || n.data.audio_mode === "tts")),
  ).length;

  return (
    <div className="pointer-events-none absolute left-1/2 top-3.5 z-30 -translate-x-1/2">
      <div className="glass-pop pop-in pointer-events-auto relative flex flex-wrap items-center gap-1 rounded-2xl border border-line px-2 py-1.5 shadow-pop">
        <span className="rounded-lg bg-accs px-2 py-0.5 font-mono text-[11.5px] font-semibold text-accd">
          已选 {nonSections.length > 0 ? nonSections.length : selectedNodes.length}
        </span>

        {generatableCount > 0 && (
          <button
            type="button"
            disabled={batchBusy}
            onClick={onBatchGenerate}
            title="按拓扑依赖顺序批量生成所选未完成节点（跳过已有成品）"
            className="inline-flex h-7 items-center gap-1 rounded-xl bg-acc px-2.5 text-[12px] font-medium text-white shadow-xs transition hover:bg-accd active:scale-[0.97] disabled:opacity-45">
            {batchBusy ? (
              <Spinner size={11} className="text-white" />
            ) : (
              <Icon name="sparkles" size={12.5} />
            )}
            <span>批量生成 ({generatableCount})</span>
          </button>
        )}

        <button
          type="button"
          onClick={onSendToAgent}
          title="将选中节点发给左侧 Agent 协作修改或编排 (⌘L)"
          className="inline-flex h-7 items-center gap-1 rounded-xl px-2.5 text-[12px] font-medium text-ink transition hover:bg-accs hover:text-accd active:scale-[0.97]">
          <Icon name="chat" size={12.5} className="text-acc" />
          <span>发给 Agent</span>
        </button>

        {hasVideoOrAudio && (
          <button
            type="button"
            onClick={onWireToSmartFilm}
            title="按分镜顺序将所选视频与音频一键连入智能成片节点"
            className="inline-flex h-7 items-center gap-1 rounded-xl px-2.5 text-[12px] font-medium text-ink transition hover:bg-raise active:scale-[0.97]">
            <Icon name="clapperboard" size={13} className="text-acc" />
            <span>一键连入智能成片</span>
          </button>
        )}

        {nonSections.length >= 2 && (
          <button
            type="button"
            onClick={onGroup}
            title="将所选节点归入一个分区框（⌘G）"
            className="inline-flex h-7 items-center gap-1 rounded-xl px-2.5 text-[12px] font-medium text-ink2 transition hover:bg-raise hover:text-ink active:scale-[0.97]">
            <Icon name="layers" size={13} />
            <span>打组分区</span>
          </button>
        )}

        {selectedSection && (
          <button
            type="button"
            onClick={() => onUngroup(selectedSection.id)}
            title="解散选中分区并保留子节点（⇧⌘G）"
            className="inline-flex h-7 items-center gap-1 rounded-xl px-2.5 text-[12px] font-medium text-ink2 transition hover:bg-raise hover:text-ink active:scale-[0.97]">
            <Icon name="shrink" size={13} />
            <span>解散分区</span>
          </button>
        )}

        {nonSections.length >= 2 && (
          <div className="relative">
            <button
              type="button"
              onClick={() => setOpenMenu((m) => (m === "align" ? null : "align"))}
              className={`inline-flex h-7 items-center gap-1 rounded-xl px-2.5 text-[12px] font-medium transition ${
                openMenu === "align"
                  ? "bg-accs text-accd"
                  : "text-ink2 hover:bg-raise hover:text-ink"
              }`}>
              <Icon name="fit" size={12.5} />
              <span>对齐整理</span>
            </button>
            {openMenu === "align" && (
              <div className="glass-pop pop-in absolute left-0 top-full mt-2 w-[164px] rounded-xl border border-line p-1 shadow-pop">
                {(
                  [
                    ["grid_4", "4 列分镜网格"],
                    ["distribute_h", "水平等距排开"],
                    ["distribute_v", "垂直等距排开"],
                    ["left", "左对齐"],
                    ["center_x", "水平居中对齐"],
                    ["top", "顶部对齐"],
                  ] as const
                ).map(([k, label]) => (
                  <button
                    key={k}
                    type="button"
                    onClick={() => {
                      setOpenMenu(null);
                      onAlign(k);
                    }}
                    className="flex w-full items-center rounded-lg px-2.5 py-1.5 text-left text-[12px] text-ink2 transition hover:bg-accs hover:text-accd">
                    {label}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {allVisual && (
          <div className="relative">
            <button
              type="button"
              onClick={() => setOpenMenu((m) => (m === "params" ? null : "params"))}
              className={`inline-flex h-7 items-center gap-1 rounded-xl px-2.5 text-[12px] font-medium transition ${
                openMenu === "params"
                  ? "bg-accs text-accd"
                  : "text-ink2 hover:bg-raise hover:text-ink"
              }`}>
              <Icon name="sliders" size={12.5} />
              <span>批量改参</span>
            </button>
            {openMenu === "params" && (
              <div className="glass-pop pop-in absolute right-0 top-full mt-2 w-[236px] space-y-2.5 rounded-xl border border-line p-3 shadow-pop">
                <div>
                  <div className="mb-1 text-[10.5px] font-medium text-ink4">统一画幅</div>
                  <div className="flex flex-wrap gap-1">
                    {ASPECT_OPTIONS.map((ar) => (
                      <button
                        key={ar}
                        type="button"
                        onClick={() => {
                          onBatchUpdate({ aspect: ar });
                          setOpenMenu(null);
                        }}
                        className="rounded-md bg-raise px-2 py-0.5 font-mono text-[11px] font-medium text-ink2 hover:bg-accs hover:text-accd">
                        {ar}
                      </button>
                    ))}
                  </div>
                </div>

                {allVideos && (
                  <>
                    <div>
                      <div className="mb-1 text-[10.5px] font-medium text-ink4">统一时长</div>
                      <div className="flex flex-wrap gap-1">
                        {DURATION_OPTIONS.map((sec) => (
                          <button
                            key={sec}
                            type="button"
                            onClick={() => {
                              onBatchUpdate({ duration: sec });
                              setOpenMenu(null);
                            }}
                            className="rounded-md bg-raise px-2 py-0.5 font-mono text-[11px] font-medium text-ink2 hover:bg-accs hover:text-accd">
                            {sec}s
                          </button>
                        ))}
                      </div>
                    </div>
                    <div>
                      <div className="mb-1 text-[10.5px] font-medium text-ink4">统一视频模型</div>
                      <div className="flex flex-col gap-1">
                        {VIDEO_MODELS.map((m) => (
                          <button
                            key={m.value}
                            type="button"
                            onClick={() => {
                              onBatchUpdate({ model: m.value });
                              setOpenMenu(null);
                            }}
                            className="rounded-lg bg-raise px-2 py-1 text-left text-[11.5px] font-medium text-ink2 hover:bg-accs hover:text-accd">
                            {m.label}
                          </button>
                        ))}
                      </div>
                    </div>
                  </>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
