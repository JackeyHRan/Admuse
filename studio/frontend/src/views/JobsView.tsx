import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as bus from "@/lib/assistantBus";
import { api, apiWithHeaders, fmtDur } from "@/lib/api";
import { isPublishedJob } from "@/lib/jobPreview";
import { jobsGroupQueryString, parseJobsGroup, isJobGroup } from "@/lib/jobsGroupQuery";
import { Button, Empty, ErrorBox, Icon, Link, SearchInput, SegmentedTabs, SkeletonCards, isSelecting } from "@/components/ui";
import PosterVideo from "@/components/PosterVideo";
import { heroMediaStyle, primeHeroMedia, warmJobDetail } from "@/lib/viewTransition";

const jobsSwrSnap = new Map<string, { items: any[]; total: number }>();

const JOBS_GRID = "grid-cols-2 gap-3 sm:grid-cols-[repeat(auto-fill,minmax(204px,1fr))] sm:gap-5";

const GROUP_TABS = [
  { key: "front", label: "工作台" },
  { key: "api", label: "API" },
  { key: "all", label: "全部" },
] as const;

function groupBadgeLabel(j: any): string | null {
  if (j.group === "api") return "API";
  return null;
}

function matchGroup(j: any, grp: string): boolean {
  if (grp === "all") return true;
  if (grp === "front") return j.group === "front" || j.group == null;
  return j.group === grp;
}

function grpParam(g: string): string {
  return g === "front" || g === "api" ? g : "";
}

export default function JobsView({ navigate }: { navigate: (v: string, p?: string) => void }) {
  /* 分组初值取自地址（#/jobs?group=api），分享链接打开即同一分组 */
  const [grp, setGrp] = useState<string>(() => parseJobsGroup(typeof location === "undefined" ? "" : location.hash));
  const [jobs, setJobs] = useState<any[] | null>(() => {
    const initGrp = parseJobsGroup(typeof location === "undefined" ? "" : location.hash);
    return jobsSwrSnap.get(initGrp)?.items ?? null;
  });
  const [err, setErr] = useState("");
  const [q, setQ] = useState("");
  const [dq, setDq] = useState("");
  useEffect(() => {
    const t = q.trim();
    if (!t) { setDq(""); return; }
    const tm = setTimeout(() => setDq(t), 200);
    return () => clearTimeout(tm);
  }, [q]);
  /* 改分组就换掉地址里的查询（replaceState 不触发 hashchange），复制地址即可分享当前分组 */
  useEffect(() => {
    const base = ((typeof location === "undefined" ? "" : location.hash) || "#/jobs").split("?")[0] || "#/jobs";
    if (typeof history !== "undefined" && history.replaceState) {
      history.replaceState(null, "", base + jobsGroupQueryString(grp));
    }
  }, [grp]);
  /* 浏览器前进/后退或从工单详情回来：列表地址上按 group 还原，其余路由交给上层 */
  useEffect(() => {
    const restore = () => {
      if (location.hash.replace(/^#\/?/, "").split("?")[0] !== "jobs") return;
      setGrp(parseJobsGroup(location.hash));
    };
    window.addEventListener("hashchange", restore);
    return () => window.removeEventListener("hashchange", restore);
  }, []);


  const [total, setTotal] = useState(() => jobsSwrSnap.get(grp)?.total ?? 0);
  const [loadingMore, setLoadingMore] = useState(false);
  const loadingMoreRef = useRef(false);   // 滚动连续触发防重入：state 更新异步，ref 同步判定
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const prevLenRef = useRef(0);
  const abortRef = useRef<AbortController | null>(null);
  const reqGenRef = useRef(0);
  const serverFilteredRef = useRef(true);
  const load = useCallback((offset = 0) => {
    let signal: AbortSignal | undefined;
    if (offset === 0) {
      abortRef.current?.abort();
      const ctl = new AbortController();
      abortRef.current = ctl;
      signal = ctl.signal;
      reqGenRef.current += 1;
      loadingMoreRef.current = false;
      setLoadingMore(false);
      setErr("");
      prevLenRef.current = 0;
    } else {
      loadingMoreRef.current = true;
      setLoadingMore(true);
    }
    const gen = reqGenRef.current;
    const g = grpParam(grp);
    const qs = new URLSearchParams({ limit: "20", offset: String(offset), published_only: "true" });
    if (g) qs.set("group", g);
    if (dq) qs.set("q", dq);
    apiWithHeaders<any[]>(`/api/jobs?${qs}`, signal ? { signal } : undefined)
      .then(({ data, headers }) => {
        if (gen !== reqGenRef.current) return;
        if (!headers.has("X-Total-Count")) {
          /* 旧后端兑底（未重启/回滚）：无 total 头 → 回退旧口径全量拉取，
             搜索/筛选仍走客户端过滤（render 里的 all/list 链路不变） */
          serverFilteredRef.current = false;
          const qs0 = new URLSearchParams({ limit: "0", published_only: "true" });
          if (g) qs0.set("group", g);
          return api<any[]>(`/api/jobs?${qs0}`, signal ? { signal } : undefined).then((d) => {
            if (gen !== reqGenRef.current) return;
            const published = d.filter(isPublishedJob);
            setTotal(published.length);
            setJobs(published);
            if (!dq) jobsSwrSnap.set(grp, { items: published, total: published.length });
          });
        }
        serverFilteredRef.current = true;
        const tot = Number(headers.get("X-Total-Count") || 0);
        setTotal(tot);
        setJobs((prev) => {
          const next = offset === 0 || prev == null ? data : [...prev, ...data];
          if (offset === 0 && !dq) jobsSwrSnap.set(grp, { items: next, total: tot });
          return next;
        });
      })
      .catch((e) => {
        if (gen !== reqGenRef.current || e?.name === "AbortError") return;
        if (offset === 0) setErr(`工单列表加载失败：${String(e)}`);
      })
      .finally(() => {
        if (gen === reqGenRef.current && offset !== 0) {
          loadingMoreRef.current = false;
          setLoadingMore(false);
        }
      });
  }, [grp, dq]);
  useEffect(() => {
    load(0);
    return () => abortRef.current?.abort();
  }, [load]);

  /* 无限翻页：滚动近底部自动续拉（与会话列表同口径）；按钮保留作兜底 */
  const loadMore = useCallback(() => {
    if (loadingMoreRef.current || err || jobs == null || jobs.length === 0 || jobs.length >= total) return;
    load(jobs.length);
  }, [err, jobs, total, load]);

  const onScroll = useCallback((e: React.UIEvent<HTMLDivElement>) => {
    const el = e.currentTarget;
    if (el.scrollHeight - el.scrollTop - el.clientHeight < 400) loadMore();
  }, [loadMore]);

  /* 内容不满一屏时没有滚动条 → 主动续拉直至可滚动或取完；空页（长度不增长）时停止防死循环 */
  useEffect(() => {
    if (err || jobs == null || jobs.length === 0 || jobs.length >= total) return;
    const el = scrollRef.current;
    if (!el || el.scrollHeight > el.clientHeight) return;
    if (prevLenRef.current === jobs.length) return;
    prevLenRef.current = jobs.length;
    loadMore();
  }, [err, jobs, total, loadMore]);



  const all = (jobs || []).filter((j) => serverFilteredRef.current || !dq || ((j.title || "") + j.job).toLowerCase().includes(dq.toLowerCase()));
  const list = all.filter((j) => isPublishedJob(j) && matchGroup(j, grp));
  const activeTab = isJobGroup(grp) ? grp : "all";

  return (
    <div ref={scrollRef} className="studio-ambient-canvas h-full overflow-auto" onScroll={onScroll}>
      <div className="mx-auto max-w-[1280px] px-4 py-6 lg:px-7">
        {/* 页头：大标题 + 计数胶囊 + 控制栏（Apple 滑动分段控制 + Spotlight 搜索） */}
        <div className="flex flex-col gap-1">
          <div className="flex flex-wrap items-baseline gap-2.5">
            <h1 className="text-[22px] font-semibold tracking-[-0.024em] leading-7 text-ink">工单</h1>
            {jobs != null && !err && (
              <span className="rounded-full bg-raise px-2.5 py-0.5 font-mono text-[11.5px] font-medium tabular-nums text-ink3">
                {list.length === total ? `${total} 部成片` : `${list.length} / ${total} 部`}
              </span>
            )}
          </div>
          <p className="text-[12.5px] leading-5 text-ink4">
            已交付成片画廊 · 点击封面即刻试播，点击标题进入分镜与时间轴工作台
          </p>
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-2.5">
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            <SegmentedTabs
              tabs={GROUP_TABS}
              value={activeTab}
              onChange={(k) => setGrp(k)}
            />
          </div>
          <SearchInput value={q} onChange={setQ} placeholder="搜索标题或工单号…"
            className="min-w-[180px] flex-1 sm:w-64 sm:flex-none" />
        </div>

        <div className="mt-5">
          {err && <ErrorBox text={err} onRetry={load} className="mb-4 max-w-[560px]" />}
          {!err && jobs == null && (
            <SkeletonCards count={6} gridClass={JOBS_GRID} mediaClass="aspect-[9/16] w-full rounded-none" />
          )}
          {!err && jobs != null && jobs.length === 0 && (
            <Empty icon="film" title="还没有工单"
              desc="在对话里描述你要的视频，Agent 会开工单生成成片，完成后出现在这里。"
              action={{ label: "去对话开工单", icon: "chat", onClick: () => bus.beginDraft() }} />
          )}
          {!err && jobs != null && jobs.length > 0 && all.length === 0 && (
            <Empty icon="search" title={`没有匹配「${q}」的工单`}
              desc="换个关键词试试，或直接看全部工单"
              action={{ label: "清除搜索", icon: "close", onClick: () => setQ("") }} />
          )}
          {!err && jobs != null && jobs.length > 0 && all.length > 0 && list.length === 0 && (
            <Empty icon="layers" title="当前筛选下没有工单"
              desc={grp === "front" || grp === "api" ? "这里只有其他分组的工单，切「全部」看。" : "该分组下还没有已发布的工单。"}
              action={{ label: "显示全部", icon: "close", onClick: () => setGrp("all") }} />
          )}
          {!err && list.length > 0 && (
            <div className={`stagger-grid grid ${JOBS_GRID}`}>
              {list.map((j) => {
                const badge = groupBadgeLabel(j);
                return (
                  <div key={j.job}
                    onPointerEnter={() => warmJobDetail(j.job)}
                    onFocus={() => warmJobDetail(j.job)}
                    className="card-lift group flex flex-col overflow-hidden rounded-2xl border border-line bg-card text-left shadow-card">
                    <div className="relative aspect-[9/16] w-full overflow-hidden bg-stage" style={heroMediaStyle(j.job)}>
                      {j.master ? (
                        <PosterVideo file={j.master} thumb={420} title={j.title || j.job} hoverPlay
                          className="h-full w-full object-contain" />
                      ) : (
                        <div className="flex h-full flex-col items-center justify-center gap-1.5 bg-raise text-ink4">
                          <Icon name="film" size={22} />
                          <span className="text-[11px]">暂无成片</span>
                        </div>
                      )}
                      {badge && (
                        <span className="pointer-events-none absolute right-2.5 top-2.5 z-[3] rounded-full bg-black/42 px-2 py-[2px] text-[10px] font-medium text-white/90 ring-1 ring-inset ring-white/15 backdrop-blur-md">
                          {badge}
                        </span>
                      )}
                      <div className="pointer-events-none absolute inset-x-2.5 bottom-2.5 z-[3] flex items-center justify-between gap-1.5">
                        {j.shots > 0 ? (
                          <span className="rounded-full bg-black/42 px-2 py-[2px] text-[10px] font-medium text-white/92 ring-1 ring-inset ring-white/15 backdrop-blur-md">
                            {j.shots} 镜
                          </span>
                        ) : <span />}
                        {j.seconds != null && (
                          <span className="ml-auto inline-flex items-center gap-1 rounded-full bg-black/52 px-2 py-[2px] font-mono text-[10px] font-medium text-white ring-1 ring-inset ring-white/15 backdrop-blur-md">
                            <Icon name="play" size={8.5} className="fill-current opacity-85" />
                            {fmtDur(j.seconds)}
                          </span>
                        )}
                      </div>
                    </div>
                    {/* 真锚点：Ctrl/Cmd+click、中键开新标签；选中文字时普通点击不跳转 */}
                    <Link to={["jobs", j.job]}
                      onClick={(e) => {
                        if (isSelecting()) { e.preventDefault(); return; }
                        primeHeroMedia(j.job, e.currentTarget.previousElementSibling as HTMLElement | null);
                      }}
                      className="flex flex-1 cursor-pointer select-text flex-col justify-between p-3.5 text-left">
                      <div>
                        <div className="line-clamp-2 text-[13.5px] font-semibold tracking-[-0.012em] leading-[1.42] text-ink transition-colors group-hover:text-accd">
                          {j.title || j.job}
                        </div>
                      </div>
                      <div className="mt-2.5 flex items-center justify-between gap-2 border-t border-line pt-2">
                        <span className="min-w-0 truncate rounded-md bg-raise/85 px-1.5 py-0.5 font-mono text-[10.5px] font-medium text-ink3" title={j.job}>
                          {j.job}
                        </span>
                        <span className="shrink-0 font-mono text-[10.5px] text-ink4">{j.updated?.slice(0, 10) || ""}</span>
                      </div>
                    </Link>
                  </div>
                );
              })}
            </div>
          )}

          {!err && jobs != null && jobs.length > 0 && jobs.length < total && (
            <div className="mt-6 flex justify-center">
              <Button onClick={loadMore} disabled={loadingMore}>
                <Icon name="chevron" size={14} />{loadingMore ? "加载中…" : `加载更多（已显 ${jobs.length}/${total}）`}
              </Button>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
