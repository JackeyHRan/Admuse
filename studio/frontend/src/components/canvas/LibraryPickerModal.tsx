import React, { useEffect, useRef, useState } from "react";
import { mediaUrl, posterUrl } from "@/lib/api";
import {
  Button,
  Empty,
  ErrorBox,
  Icon,
  Modal,
  SearchInput,
  Skeleton,
  Tag,
} from "@/components/ui";
import { searchCanvasLibrary } from "./api";
import type {
  CanvasLibraryKind,
  LibraryBgmItem,
  LibraryPersonaItem,
  LibraryProdItem,
} from "./types";
import { formatClockDuration } from "./utils";

export interface LibraryPickSelection {
  kind: "persona" | "bgm" | "prod";
  targetNodeId?: string;
  persona?: { item: LibraryPersonaItem; file: string; viewLabel: string };
  bgm?: LibraryBgmItem;
  prod?: LibraryProdItem;
}

export function LibraryPickerModal({
  initialKind = "persona",
  targetNodeId,
  onClose,
  onSelect,
}: {
  initialKind?: CanvasLibraryKind;
  targetNodeId?: string;
  onClose: () => void;
  onSelect: (sel: LibraryPickSelection) => void;
}) {
  const [kind, setKind] = useState<"persona" | "bgm" | "prod">(
    initialKind === "bgm" ? "bgm" : initialKind === "prod" ? "prod" : "persona",
  );
  const [query, setQuery] = useState("");
  const [items, setItems] = useState<any[] | null>(null);
  const [err, setErr] = useState("");
  const [playingBgmId, setPlayingBgmId] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const seqRef = useRef(0);

  useEffect(() => {
    const seq = ++seqRef.current;
    setItems(null);
    setErr("");
    const timer = window.setTimeout(() => {
      searchCanvasLibrary<any>(kind, query, 24)
        .then((rows) => {
          if (seq === seqRef.current) setItems(rows);
        })
        .catch((e) => {
          if (seq === seqRef.current) {
            setErr(e instanceof Error ? e.message : "读取 Studio 资产库失败");
            setItems([]);
          }
        });
    }, 180);
    return () => window.clearTimeout(timer);
  }, [kind, query]);

  useEffect(() => {
    return () => {
      audioRef.current?.pause();
    };
  }, []);

  const toggleBgmPreview = (item: LibraryBgmItem) => {
    const src = item.file ? mediaUrl(item.file) : item.remote_url ? mediaUrl(item.remote_url) : "";
    if (!src) return;
    if (playingBgmId === item.id) {
      audioRef.current?.pause();
      setPlayingBgmId(null);
      return;
    }
    if (!audioRef.current) {
      audioRef.current = new Audio();
      audioRef.current.onended = () => setPlayingBgmId(null);
    }
    audioRef.current.pause();
    audioRef.current.src = src;
    void audioRef.current.play().catch(() => {});
    setPlayingBgmId(item.id);
  };

  const tabItems: { key: "persona" | "bgm" | "prod"; label: string; icon: string }[] = [
    { key: "persona", label: "人设库", icon: "user" },
    { key: "bgm", label: "BGM 库", icon: "music" },
    { key: "prod", label: "商品库", icon: "box" },
  ];

  return (
    <Modal
      wide
      title={targetNodeId ? "从 Studio 资产库挑选替换" : "从 Studio 资产库添加到画布"}
      subtitle="复用已有标准化人设定妆图、曲库免计费 BGM 与商品主图，零重复生成"
      onClose={onClose}
      footer={
        <Button variant="secondary" size="sm" onClick={onClose}>
          关闭
        </Button>
      }>
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="inline-flex rounded-[10px] bg-black/[0.05] p-0.5">
            {tabItems.map((t) => (
              <button
                key={t.key}
                type="button"
                onClick={() => {
                  audioRef.current?.pause();
                  setPlayingBgmId(null);
                  setKind(t.key);
                }}
                className={`inline-flex h-7 items-center gap-1.5 rounded-[8px] px-3 text-[12.5px] font-medium transition ${
                  kind === t.key
                    ? "bg-card text-ink shadow-xs"
                    : "text-ink3 hover:text-ink"
                }`}>
                <Icon name={t.icon} size={13} />
                <span>{t.label}</span>
              </button>
            ))}
          </div>

          <SearchInput
            value={query}
            onChange={setQuery}
            placeholder={
              kind === "persona"
                ? "按编号、姓名、职业、年龄搜索人设…"
                : kind === "bgm"
                  ? "按曲名、情绪、风格搜索 BGM…"
                  : "按品名、类目搜索商品…"
            }
            className="w-56 sm:w-64"
          />
        </div>

        {err && <ErrorBox text={err} onRetry={() => setQuery((q) => q)} />}

        {items === null ? (
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
            {Array.from({ length: 6 }).map((_, i) => (
              <div key={i} className="flex items-center gap-3 rounded-2xl border border-line bg-card p-3">
                <Skeleton className="h-16 w-14 shrink-0 rounded-xl" />
                <div className="min-w-0 flex-1 space-y-2">
                  <Skeleton className="h-3.5 w-3/4" />
                  <Skeleton className="h-3 w-1/2" />
                </div>
              </div>
            ))}
          </div>
        ) : items.length === 0 ? (
          <Empty
            icon={kind === "persona" ? "user" : kind === "bgm" ? "music" : "box"}
            title={
              query
                ? `没有匹配「${query}」的${kind === "persona" ? "人设" : kind === "bgm" ? "BGM" : "商品"}`
                : `当前${kind === "persona" ? "人设库" : kind === "bgm" ? "BGM 库" : "商品库"}暂无可选项`
            }
            desc="可尝试更短的关键词，或直接上传本地图片 / 音频文件到画布"
            action={
              query
                ? { label: "清除搜索", icon: "close", onClick: () => setQuery("") }
                : undefined
            }
          />
        ) : kind === "persona" ? (
          <div className="grid max-h-[420px] grid-cols-1 gap-2.5 overflow-auto pr-0.5 sm:grid-cols-2 lg:grid-cols-3">
            {(items as LibraryPersonaItem[]).map((p) => (
              <div
                key={p.id}
                className="flex flex-col gap-2 rounded-2xl border border-line bg-card p-2.5 shadow-card">
                <div className="flex items-start gap-2.5">
                  <div className="flex shrink-0 gap-1">
                    {p.front_file ? (
                      <img
                        src={posterUrl(p.front_file, 160)}
                        alt={p.name}
                        loading="lazy"
                        className="h-16 w-12 rounded-lg bg-stage object-cover"
                      />
                    ) : (
                      <div className="flex h-16 w-12 items-center justify-center rounded-lg bg-raise text-ink4">
                        <Icon name="user" size={16} />
                      </div>
                    )}
                    {p.half_file && (
                      <img
                        src={posterUrl(p.half_file, 160)}
                        alt=""
                        loading="lazy"
                        className="h-16 w-12 rounded-lg bg-stage object-cover"
                      />
                    )}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-[13px] font-semibold text-ink">
                      {p.name || p.id}
                    </div>
                    <div className="mt-0.5 font-mono text-[10.5px] text-ink4">{p.id}</div>
                    <div className="mt-1 flex flex-wrap gap-1">
                      {p.gender && <Tag>{p.gender}</Tag>}
                      {p.age && <Tag>{p.age}</Tag>}
                      {p.role && <Tag tone="violet">{p.role}</Tag>}
                    </div>
                  </div>
                </div>

                <div className="flex items-center gap-1.5 border-t border-line/60 pt-2">
                  {p.front_file && (
                    <button
                      type="button"
                      onClick={() => {
                        onSelect({
                          kind: "persona",
                          targetNodeId,
                          persona: { item: p, file: p.front_file!, viewLabel: "正面定妆" },
                        });
                        onClose();
                      }}
                      className="h-6 flex-1 rounded-lg bg-accs px-2 text-[11px] font-medium text-accd transition hover:bg-acc hover:text-white">
                      选用正面照
                    </button>
                  )}
                  {p.half_file && (
                    <button
                      type="button"
                      onClick={() => {
                        onSelect({
                          kind: "persona",
                          targetNodeId,
                          persona: { item: p, file: p.half_file!, viewLabel: "半身定妆" },
                        });
                        onClose();
                      }}
                      className="h-6 flex-1 rounded-lg border border-line bg-card px-2 text-[11px] font-medium text-ink2 transition hover:border-acc/40 hover:text-accd">
                      选用半身照
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        ) : kind === "bgm" ? (
          <div className="max-h-[420px] space-y-1.5 overflow-auto pr-0.5">
            {(items as LibraryBgmItem[]).map((b) => {
              const isPlaying = playingBgmId === b.id;
              const playable = Boolean(b.file || b.remote_url);
              return (
                <div
                  key={b.id}
                  className="flex items-center gap-2.5 rounded-xl border border-line bg-card px-3 py-2 transition hover:border-ok/40">
                  <button
                    type="button"
                    disabled={!playable}
                    onClick={() => toggleBgmPreview(b)}
                    title={isPlaying ? "暂停试听" : "试听"}
                    className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full transition disabled:opacity-40 ${
                      isPlaying
                        ? "bg-ok text-white"
                        : "bg-raise text-ink2 hover:bg-oks hover:text-okd"
                    }`}>
                    <Icon name={isPlaying ? "pause" : "play"} size={13} className={isPlaying ? "" : "ml-0.5"} />
                  </button>
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-[13px] font-semibold text-ink">
                      {b.name || b.id}
                    </div>
                    <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[11px] text-ink3">
                      {b.artist && <span>{b.artist}</span>}
                      {b.mood && <Tag tone="ok">{b.mood}</Tag>}
                      {b.duration ? (
                        <span className="font-mono text-ink4">
                          {formatClockDuration(b.duration)}
                        </span>
                      ) : null}
                    </div>
                  </div>
                  <Button
                    size="sm"
                    variant="primary"
                    onClick={() => {
                      audioRef.current?.pause();
                      onSelect({ kind: "bgm", targetNodeId, bgm: b });
                      onClose();
                    }}>
                    {targetNodeId ? "应用到此音频" : "添加到画布"}
                  </Button>
                </div>
              );
            })}
          </div>
        ) : (
          <div className="grid max-h-[420px] grid-cols-1 gap-2.5 overflow-auto pr-0.5 sm:grid-cols-2 lg:grid-cols-3">
            {(items as LibraryProdItem[]).map((pr) => {
              const hasCover = Boolean(pr.cover_file);
              return (
                <button
                  key={pr.id}
                  type="button"
                  disabled={!hasCover}
                  title={hasCover ? `选用商品「${pr.name}」` : "该商品暂无可用主图，无法直接带入画布"}
                  onClick={() => {
                    if (!hasCover) return;
                    onSelect({ kind: "prod", targetNodeId, prod: pr });
                    onClose();
                  }}
                  className="card-lift flex items-center gap-2.5 rounded-2xl border border-line bg-card p-2.5 text-left transition hover:border-acc/40 disabled:pointer-events-none disabled:opacity-45">
                  <div className="flex h-16 w-14 shrink-0 items-center justify-center overflow-hidden rounded-xl bg-stage">
                    {pr.cover_file ? (
                      <img
                        src={posterUrl(pr.cover_file, 160)}
                        alt={pr.name}
                        loading="lazy"
                        className="h-full w-full object-cover"
                      />
                    ) : (
                      <Icon name="box" size={18} className="text-ink4" />
                    )}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-[13px] font-semibold text-ink">{pr.name}</div>
                    {pr.category && (
                      <div className="mt-1">
                        <Tag tone="warn">{pr.category}</Tag>
                      </div>
                    )}
                    <div className="mt-1 truncate font-mono text-[10.5px] text-ink4">
                      {hasCover ? pr.id : "暂无商品主图"}
                    </div>
                  </div>
                </button>
              );
            })}
          </div>
        )}
      </div>
    </Modal>
  );
}

export default LibraryPickerModal;
