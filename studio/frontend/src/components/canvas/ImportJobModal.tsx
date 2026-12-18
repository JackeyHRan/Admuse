import React, { useEffect, useRef, useState } from "react";
import { posterUrl } from "@/lib/api";
import {
  Button,
  Empty,
  ErrorBox,
  Icon,
  Modal,
  SearchInput,
  Skeleton,
  Spinner,
  Tag,
} from "@/components/ui";
import { searchCanvasJobs } from "./api";
import type { CanvasJobPickItem } from "./types";
import { fmtRelativeTime } from "./utils";

export function ImportJobModal({
  onClose,
  onImportRef,
  onExpandRef,
}: {
  onClose: () => void;
  onImportRef: (ref: string) => Promise<void>;
  onExpandRef: (ref: string) => Promise<void>;
}) {
  const [directRef, setDirectRef] = useState("");
  const [query, setQuery] = useState("");
  const [items, setItems] = useState<CanvasJobPickItem[] | null>(null);
  const [err, setErr] = useState("");
  const [submitting, setSubmitting] = useState<string | null>(null);
  const seqRef = useRef(0);
  const abortRef = useRef<AbortController | null>(null);

  /* 防抖后发请求，并取消上一次未完成的请求：改一个字就再发一条，慢的时候请求会堆起来互相抢线程 */
  useEffect(() => {
    const seq = ++seqRef.current;
    const timer = window.setTimeout(() => {
      abortRef.current?.abort();
      const ctl = new AbortController();
      abortRef.current = ctl;
      setErr("");
      searchCanvasJobs(query, 24, ctl.signal)
        .then((rows) => {
          if (seq === seqRef.current) setItems(rows);
        })
        .catch((e) => {
          if (ctl.signal.aborted || seq !== seqRef.current) return;
          setErr(e instanceof Error ? e.message : "读取工单列表失败");
          setItems([]);
        });
    }, 180);
    return () => window.clearTimeout(timer);
  }, [query]);

  useEffect(() => () => abortRef.current?.abort(), []);

  async function runAction(ref: string, mode: "import" | "expand") {
    const clean = ref.trim();
    if (!clean || submitting) return;
    setSubmitting(`${mode}:${clean}`);
    setErr("");
    try {
      if (mode === "expand") await onExpandRef(clean);
      else await onImportRef(clean);
      onClose();
    } catch (e) {
      setErr(e instanceof Error ? e.message : mode === "expand" ? "拆解展开工单失败" : "带入成片失败");
    } finally {
      setSubmitting(null);
    }
  }

  return (
    <Modal
      title="带入或拆解展开工单"
      subtitle="单卡带入用于取帧与引用，或「拆解展开」把多镜头工单还原为分区 + 分镜 + 配乐 + 智能成片管线"
      onClose={onClose}
      footer={
        <Button variant="secondary" size="sm" onClick={onClose}>
          关闭
        </Button>
      }>
      <div className="space-y-4">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            void runAction(directRef, "import");
          }}
          className="flex flex-wrap items-center gap-2">
          <input
            value={directRef}
            onChange={(e) => setDirectRef(e.target.value)}
            placeholder="粘贴工单号（如 vk-… / ep01-…）或 #/jobs/… 链接"
            className="h-9 min-w-[200px] flex-1 rounded-[10px] border border-line bg-card px-3 text-[16px] text-ink outline-none transition placeholder:text-ink4 focus:border-acc focus:shadow-[0_0_0_3px_var(--color-accs)] sm:h-8 sm:text-[13px]"
          />
          <Button
            type="submit"
            variant="secondary"
            size="sm"
            disabled={!directRef.trim() || Boolean(submitting)}>
            {submitting === `import:${directRef.trim()}` ? <Spinner size={12} /> : null}
            单卡带入
          </Button>
          <Button
            type="button"
            variant="primary"
            size="sm"
            icon={submitting === `expand:${directRef.trim()}` ? undefined : "layers"}
            disabled={!directRef.trim() || Boolean(submitting)}
            onClick={() => void runAction(directRef, "expand")}>
            {submitting === `expand:${directRef.trim()}` ? (
              <Spinner size={12} className="text-white" />
            ) : null}
            拆解展开为画布管线
          </Button>
        </form>

        {err && <ErrorBox text={err} />}

        <div className="space-y-2.5">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[12px] font-semibold text-ink2">快速选择已有工单</span>
            <SearchInput
              value={query}
              onChange={setQuery}
              placeholder="按标题或工单号搜索…"
              className="w-48 sm:w-56"
            />
          </div>

          {items === null ? (
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {Array.from({ length: 6 }).map((_, i) => (
                <div
                  key={i}
                  className="flex items-center gap-2.5 rounded-xl border border-line bg-card p-2">
                  <Skeleton className="h-14 w-11 shrink-0 rounded-lg" />
                  <div className="min-w-0 flex-1 space-y-1.5">
                    <Skeleton className="h-3.5 w-3/4" />
                    <Skeleton className="h-3 w-1/2" />
                  </div>
                </div>
              ))}
            </div>
          ) : items.length === 0 ? (
            <Empty
              icon="film"
              title={query ? `没有匹配「${query}」的工单` : "还没有可带入的工单"}
              desc="你也可以在上方直接粘贴已有工单号或工单页面链接"
              action={
                query
                  ? { label: "清除搜索", icon: "close", onClick: () => setQuery("") }
                  : undefined
              }
            />
          ) : (
            <div className="grid max-h-[340px] grid-cols-1 gap-2 overflow-auto pr-0.5 sm:grid-cols-2">
              {items.map((item) => {
                const importing = submitting === `import:${item.job_id}`;
                const expanding = submitting === `expand:${item.job_id}`;
                return (
                  <div
                    key={item.job_id}
                    className="flex flex-col gap-2 rounded-xl border border-line bg-card p-2.5 transition hover:border-acc/35">
                    <div className="flex items-center gap-2.5">
                      <div className="flex h-14 w-11 shrink-0 items-center justify-center overflow-hidden rounded-lg bg-stage">
                        {item.cover_file ? (
                          <img
                            src={posterUrl(item.cover_file, 200)}
                            alt=""
                            loading="lazy"
                            className="h-full w-full object-cover"
                          />
                        ) : (
                          <Icon name="film" size={16} className="text-ink4" />
                        )}
                      </div>
                      <div className="min-w-0 flex-1">
                        <div className="truncate text-[12.5px] font-semibold text-ink">
                          {item.title || item.job_id}
                        </div>
                        <div className="mt-0.5 truncate font-mono text-[10.5px] text-ink4">
                          {item.job_id}
                        </div>
                        <div className="mt-1 flex items-center gap-1">
                          {item.aspect && <Tag>{item.aspect}</Tag>}
                          {item.published ? (
                            <Tag tone="ok">有成片</Tag>
                          ) : (
                            <Tag>草稿</Tag>
                          )}
                          {item.updated_at && (
                            <span className="ml-auto truncate text-[10px] text-ink4">
                              {fmtRelativeTime(item.updated_at)}
                            </span>
                          )}
                        </div>
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5 border-t border-line/60 pt-2">
                      <button
                        type="button"
                        disabled={Boolean(submitting)}
                        onClick={() => void runAction(item.job_id, "import")}
                        className="inline-flex h-6 flex-1 items-center justify-center gap-1 rounded-lg border border-line bg-card px-2 text-[11px] font-medium text-ink2 transition hover:bg-raise hover:text-ink disabled:opacity-45">
                        {importing ? <Spinner size={10} /> : <Icon name="film" size={11} />}
                        <span>单卡带入</span>
                      </button>
                      <button
                        type="button"
                        disabled={Boolean(submitting)}
                        onClick={() => void runAction(item.job_id, "expand")}
                        className="inline-flex h-6 flex-1 items-center justify-center gap-1 rounded-lg bg-accs px-2 text-[11px] font-medium text-accd transition hover:bg-acc hover:text-white disabled:opacity-45">
                        {expanding ? <Spinner size={10} /> : <Icon name="layers" size={11} />}
                        <span>展开为画布管线</span>
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </Modal>
  );
}

export default ImportJobModal;
