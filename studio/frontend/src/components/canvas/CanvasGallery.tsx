import React, { useCallback, useEffect, useState } from "react";
import { posterUrl } from "@/lib/api";
import { askConfirm, toast } from "@/lib/assistantBus";
import {
  Button,
  CopyButton,
  Empty,
  ErrorBox,
  Icon,
  MobileBackLink,
  PageHeader,
  SearchInput,
  SkeletonCards,
  Spinner,
  hashPath,
  isSelecting,
} from "@/components/ui";
import { createCanvas, deleteCanvas, listCanvases, saveCanvas } from "./api";
import type { CanvasProjectSummary } from "./types";
import { fmtRelativeTime } from "./utils";

function EmptyCanvasPreview() {
  return (
    <div className="relative flex h-full w-full items-center justify-center bg-bg/90">
      <div
        aria-hidden
        className="absolute inset-0 opacity-55"
        style={{
          backgroundImage:
            "radial-gradient(circle, color-mix(in srgb, var(--color-ink4) 36%, transparent) 1px, transparent 1px)",
          backgroundSize: "14px 14px",
        }}
      />
      <div className="relative flex items-center gap-3">
        <span className="h-9 w-12 rounded-lg border border-line bg-card shadow-card" />
        <span className="h-px w-6 bg-line2" />
        <span className="h-11 w-14 rounded-lg border border-line bg-card shadow-card" />
      </div>
    </div>
  );
}

export function CanvasGallery({
  navigate,
}: {
  navigate: (v: string, p?: string) => void;
}) {
  const [items, setItems] = useState<CanvasProjectSummary[] | null>(null);
  const [err, setErr] = useState("");
  const [q, setQ] = useState("");
  const [creating, setCreating] = useState(false);
  const [renamingId, setRenamingId] = useState<string | null>(null);
  const [renameDraft, setRenameDraft] = useState("");

  const load = useCallback(() => {
    setErr("");
    listCanvases()
      .then((rows) => setItems(rows))
      .catch((e) => setErr(e instanceof Error ? e.message : "画布列表加载失败"));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function handleCreate() {
    if (creating) return;
    setCreating(true);
    try {
      const proj = await createCanvas();
      navigate("canvas", proj.id);
    } catch (e) {
      toast(e instanceof Error ? e.message : "新建画布失败");
    } finally {
      setCreating(false);
    }
  }

  async function commitRename(item: CanvasProjectSummary) {
    const next = renameDraft.trim();
    setRenamingId(null);
    if (!next || next === item.name) return;
    try {
      const res = await saveCanvas(item.id, { base_rev: item.rev, name: next });
      setItems((prev) =>
        (prev || []).map((x) =>
          x.id === item.id ? { ...x, name: next, rev: res.rev, updated_at: res.updated_at } : x,
        ),
      );
      toast("已重命名画布");
    } catch (e) {
      toast(e instanceof Error ? e.message : "重命名失败，请刷新后重试");
      load();
    }
  }

  async function handleDelete(item: CanvasProjectSummary) {
    const ok = await askConfirm({
      title: `删除画布「${item.name || item.id}」？`,
      desc: "将删除该画布项目的节点排布与连线记录；已生成的工单与成片仍保留在工单库中。",
      confirmText: "确认删除",
      danger: true,
    });
    if (!ok) return;
    try {
      await deleteCanvas(item.id);
      setItems((prev) => (prev || []).filter((x) => x.id !== item.id));
      toast("已删除画布");
    } catch (e) {
      toast(e instanceof Error ? e.message : "删除画布失败");
    }
  }

  const filtered = items
    ? q.trim()
      ? items.filter((x) => {
          const kw = q.trim().toLowerCase();
          return (
            (x.name || "").toLowerCase().includes(kw) ||
            x.id.toLowerCase().includes(kw) ||
            (x.owner || "").toLowerCase().includes(kw)
          );
        })
      : items
    : null;

  const projectUrl = (id: string) => {
    const base = `${window.location.origin}${window.location.pathname}${window.location.search}`;
    return `${base}${hashPath("canvas", id)}`;
  };

  return (
    <div className="flex h-full flex-col">
      <div className="border-b border-line/80 bg-card px-4 py-3.5 lg:px-6 max-md:pt-2.5">
        <MobileBackLink />
        <PageHeader title="画布" desc="以节点连接参考图、首帧与成片，自由取帧派生并延续至对话">
          <SearchInput
            value={q}
            onChange={setQ}
            placeholder="搜索画布…"
            className="w-40 sm:w-52"
          />
          {filtered && (
            <span className="shrink-0 text-[12px] text-ink4">{filtered.length} 个项目</span>
          )}
          <Button
            variant="primary"
            size="sm"
            icon={creating ? undefined : "plus"}
            disabled={creating}
            onClick={() => void handleCreate()}>
            {creating && <Spinner size={12} className="text-white" />}
            新建画布
          </Button>
        </PageHeader>
      </div>

      <div className="studio-ambient-canvas min-h-0 flex-1 overflow-auto p-4 lg:p-6">
        {err && <ErrorBox text={err} onRetry={load} className="mb-4 max-w-[560px]" />}

        {!err && filtered === null && (
          <SkeletonCards count={6} mediaClass="aspect-[16/10] w-full rounded-none" minCol="250px" />
        )}

        {!err && filtered !== null && filtered.length === 0 && (
          q.trim() ? (
            <Empty
              icon="search"
              title={`没有匹配「${q}」的画布`}
              desc="换个关键词，或清除搜索查看全部画布项目"
              action={{ label: "清除搜索", icon: "close", onClick: () => setQ("") }}
            />
          ) : (
            <Empty
              icon="canvas"
              title="还没有画布项目"
              desc="新建空白画布，自由编排图片、参考图连线、首帧派生与成片取帧"
              action={{
                label: "新建画布",
                icon: "plus",
                onClick: () => void handleCreate(),
              }}
            />
          )
        )}

        {!err && filtered !== null && filtered.length > 0 && (
          <div className="stagger-grid grid grid-cols-[repeat(auto-fill,minmax(264px,1fr))] gap-4">
            {filtered.map((item, idx) => {
              const isRenaming = renamingId === item.id;
              return (
                <div
                  key={item.id}
                  onClick={() => {
                    if (isRenaming || isSelecting()) return;
                    navigate("canvas", item.id);
                  }}
                  role="button"
                  tabIndex={0}
                  onKeyDown={(e) => {
                    if (isRenaming) return;
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      navigate("canvas", item.id);
                    }
                  }}
                  className={`card-lift group flex cursor-pointer flex-col overflow-hidden rounded-2xl border border-line bg-card shadow-card ${
                    idx >= 12 ? "no-stagger" : ""
                  }`}>
                  <div className="relative aspect-[16/10] w-full overflow-hidden border-b border-line/70 bg-stage/5">
                    {item.cover_file ? (
                      <img
                        src={posterUrl(item.cover_file, 640)}
                        alt={item.name}
                        loading="lazy"
                        className="h-full w-full object-cover transition duration-300 group-hover:scale-[1.02]"
                      />
                    ) : (
                      <EmptyCanvasPreview />
                    )}
                    <span className="absolute bottom-2 right-2 rounded-full bg-card/90 px-2 py-0.5 font-mono text-[10.5px] font-medium text-ink2 ring-1 ring-inset ring-line">
                      {item.node_count} 个节点
                    </span>
                  </div>

                  <div className="flex flex-1 flex-col gap-2 p-3.5">
                    <div className="flex items-start gap-1.5">
                      {isRenaming ? (
                        <input
                          autoFocus
                          value={renameDraft}
                          onClick={(e) => e.stopPropagation()}
                          onChange={(e) => setRenameDraft(e.target.value)}
                          onBlur={() => void commitRename(item)}
                          onKeyDown={(e) => {
                            e.stopPropagation();
                            if (e.key === "Enter") void commitRename(item);
                            else if (e.key === "Escape") setRenamingId(null);
                          }}
                          className="h-7 min-w-0 flex-1 rounded-lg border border-acc bg-card px-2 text-[16px] font-semibold text-ink outline-none md:text-[13.5px]"
                        />
                      ) : (
                        <div
                          title={item.name}
                          className="min-w-0 flex-1 select-text cursor-text truncate text-[14px] font-semibold tracking-[-0.01em] text-ink">
                          {item.name || "未命名画布"}
                        </div>
                      )}
                    </div>

                    <div className="flex items-center justify-between gap-2 text-[11px] text-ink4">
                      <span className="truncate font-mono select-text cursor-text">
                        {item.owner ? `${item.owner} · ` : ""}
                        {fmtRelativeTime(item.updated_at || item.created_at)}
                      </span>
                      <div
                        className="flex shrink-0 items-center gap-0.5"
                        onClick={(e) => e.stopPropagation()}>
                        <button
                          type="button"
                          title="重命名"
                          aria-label="重命名"
                          onClick={() => {
                            setRenamingId(item.id);
                            setRenameDraft(item.name || "");
                          }}
                          className="inline-flex h-6 w-6 items-center justify-center rounded-md text-ink4 transition hover:bg-raise hover:text-ink2">
                          <Icon name="edit" size={12} />
                        </button>
                        <CopyButton text={projectUrl(item.id)} label="复制画布链接" />
                        <button
                          type="button"
                          title="删除画布"
                          aria-label="删除画布"
                          onClick={() => void handleDelete(item)}
                          className="inline-flex h-6 w-6 items-center justify-center rounded-md text-ink4 transition hover:bg-bads hover:text-bad">
                          <Icon name="trash" size={12} />
                        </button>
                      </div>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
