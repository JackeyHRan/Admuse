import { useCallback, useEffect, useMemo, useState } from "react";
import { api, posterUrl } from "@/lib/api";
import { sampleToken } from "@/lib/sample";
import { heroMediaStyle, primeHeroMedia, warmJobDetail } from "@/lib/viewTransition";
import { Empty, ErrorBox, FadeImage, Icon, Link, MobileBackLink, PageHeader, SearchInput, SegmentedTabs, Skeleton, SkeletonCards, Tag, isSelecting } from "@/components/ui";


/* 样本条目（后端 /api/samples）：一句话说明在 note/title，画幅在 size，时长在 seconds */
type Sample = {
  id: string;
  job: string;
  title: string;
  note: string;
  tags: string[];
  created: string;
  code: string;
  files?: string[];
  media: boolean;
  problems: string[];
  final: string | null;
  missing?: string[];
  size?: { width?: number | null; height?: number | null } | null;
  seconds?: number | null;
};

type Shape = "all" | "portrait" | "landscape" | "square";

function shapeOf(s: Sample): Exclude<Shape, "all"> {
  const w = Number(s.size?.width || 0);
  const h = Number(s.size?.height || 0);
  if (!w || !h) return "portrait";           /* 老样本没登记画幅：按竖屏算，多数生产片是 9:16 */
  if (Math.abs(w - h) <= Math.max(w, h) * 0.06) return "square";
  return h > w ? "portrait" : "landscape";
}

const SHAPE_LABEL: Record<string, string> = { portrait: "竖屏", landscape: "横屏", square: "方形" };

function durationText(seconds?: number | null): string {
  const n = Number(seconds || 0);
  if (!n) return "";
  const m = Math.floor(n / 60);
  const sec = Math.round(n % 60);
  return m ? `${m}:${String(sec).padStart(2, "0")}` : `${sec}s`;
}


/* 卡片封面用首帧图：视频卡片只看一眼也要发 Range 请求，且 videoQueue 串行，
   一屏十几张要等好几秒；图片请求几十 KB 且并发，抽帧失败才退回原视频 */
function SampleCover({ file }: { file: string }) {
  const [broken, setBroken] = useState(false);
  useEffect(() => setBroken(false), [file]);
  if (broken) {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-1 text-ink4">
        <Icon name="video" size={22} />
        <span className="text-[11px]">封面没取到</span>
      </div>
    );
  }
  return (
    <FadeImage src={posterUrl(file)} alt="" loading="lazy" decoding="async"
      onError={() => setBroken(true)}
      className="h-full w-full object-contain transition-transform duration-500 ease-[cubic-bezier(0.22,1,0.36,1)] group-hover:scale-[1.03]" />
  );
}


let samplesSwrSnap: Sample[] | null = null;

function warmSample(id: string) {
  warmJobDetail(sampleToken(id));
}

/* 筛选小按钮：画幅与标签共用一套样式 */
function FilterPill({ active, onClick, children }: {
  active: boolean; onClick: () => void; children: React.ReactNode;
}) {
  return (
    <button type="button" onClick={onClick}
      className={`shrink-0 rounded-full border px-3 py-1 text-[12px] font-medium transition duration-150 active:scale-[0.96] ${
        active
          ? "border-transparent bg-stage text-white shadow-xs"
          : "border-line bg-card text-ink3 hover:border-line2 hover:text-ink"}`}>
      {children}
    </button>
  );
}

/* 样本卡片栅格与「工单」列表同一列宽，两个库摆在一起卡片大小一致 */
const CARD_GRID = "grid-cols-[repeat(auto-fill,minmax(158px,1fr))] gap-4 max-sm:gap-2.5 max-sm:[grid-template-columns:repeat(2,minmax(0,1fr))]";

/* 样本卡打开对应的画布详情。 */
export default function SamplesView(_: { navigate: (v: string, p?: string) => void }) {
  const [samples, setSamples] = useState<Sample[] | null>(() => samplesSwrSnap);
  const [err, setErr] = useState("");
  const [q, setQ] = useState("");
  const [shape, setShape] = useState<Shape>("all");
  const [tag, setTag] = useState("");

  const load = useCallback(() => {
    setErr("");
    api<Sample[]>("/api/samples")
      .then((d) => { samplesSwrSnap = d; setSamples(d); })
      .catch((e) => { if (!samplesSwrSnap) setErr(`样本列表加载失败：${String(e)}`); });
  }, []);
  useEffect(load, [load]);

  const base = samples || [];

  const counts = useMemo(() => {
    const c = { all: base.length, portrait: 0, landscape: 0, square: 0 };
    for (const s of base) c[shapeOf(s)] += 1;
    return c;
  }, [base]);

  const tagOptions = useMemo(() => {
    const c = new Map<string, number>();
    for (const s of base) for (const t of s.tags || []) c.set(t, (c.get(t) || 0) + 1);
    return [...c.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([t]) => t);
  }, [base]);

  const list = useMemo(() => base.filter((s) => {
    if (shape !== "all" && shapeOf(s) !== shape) return false;
    if (tag && !(s.tags || []).includes(tag)) return false;
    if (!q) return true;
    const key = s.id + (s.note || "") + (s.title || "") + (s.tags || []).join("");
    return key.toLowerCase().includes(q.toLowerCase());
  }), [base, shape, tag, q]);

  const filtering = shape !== "all" || !!tag || !!q;
  const clear = () => { setQ(""); setShape("all"); setTag(""); };

  return (
    <div className="studio-ambient-canvas h-full overflow-auto">
      <div className="mx-auto max-w-[1200px] px-4 py-5 lg:px-6">
        <MobileBackLink />
        <PageHeader title="样本库"
          desc="按类型浏览样本，打开查看画布和成片">
          <SearchInput value={q} onChange={setQ} placeholder="搜索样本号 / 打法…" className="w-44 sm:w-64" />
          {samples != null && !err && <span className="shrink-0 text-[12px] text-ink4">{base.length} 个样本</span>}
        </PageHeader>

        <div className="mt-3">
          {err && <ErrorBox text={err} onRetry={load} className="mb-4 max-w-[560px]" />}
          {!err && samples == null && (
            <SkeletonCards count={6} gridClass={CARD_GRID} mediaClass="aspect-[4/5] w-full rounded-none"
              body={<div className="space-y-2 p-3.5">
                <Skeleton className="h-3.5 w-full" />
                <Skeleton className="h-3 w-2/3" />
                <Skeleton className="h-3 w-1/2" />
              </div>} />
          )}
          {!err && samples != null && base.length === 0 && (
            <Empty icon="book" title="样本库还是空的"
              desc="当前工作区还没有样本。完成一个画布工单后，可在成片卡使用「添加至样本」。" />
          )}
          {!err && samples != null && list.length === 0 && base.length > 0 && (
            <Empty icon="search" title="没有匹配的样本"
              action={{ label: "清除筛选", icon: "close", onClick: clear }} />
          )}
          {!err && samples != null && list.length > 0 && (
            <>
              {/* 画幅 + 打法筛选：分段滑块 + 标签芯片 */}
              <div className="mb-4 flex flex-wrap items-center gap-2">
                <SegmentedTabs<Shape>
                  size="sm"
                  value={shape}
                  onChange={setShape}
                  counts={counts}
                  tabs={[
                    { key: "all" as Shape, label: "全部" },
                    ...(["portrait", "landscape", "square"] as const)
                      .filter((k) => counts[k] > 0)
                      .map((k) => ({ key: k as Shape, label: SHAPE_LABEL[k] })),
                  ]}
                />
                {tagOptions.length > 0 && <span className="mx-0.5 h-4 w-px bg-press" />}
                {tagOptions.map((t) => (
                  <FilterPill key={t} active={tag === t} onClick={() => setTag(tag === t ? "" : t)}>{t}</FilterPill>
                ))}
                {filtering && (
                  <button type="button" onClick={clear}
                    className="ml-1 shrink-0 rounded-full px-2 py-1 text-[12px] text-ink4 transition hover:text-ink">
                    清除筛选
                  </button>
                )}
              </div>

              <div className={`stagger-grid grid ${CARD_GRID}`}>
                {list.map((s: Sample, idx: number) => {
                  const shapeKey = shapeOf(s);
                  const dur = durationText(s.seconds);
                  const heroKey = sampleToken(s.id);
                  return (
                    <Link key={s.id} to={["samples", s.id]}
                      onClick={(e) => {
                        if (isSelecting()) { e.preventDefault(); return; }
                        primeHeroMedia(heroKey, e.currentTarget.firstElementChild as HTMLElement | null);
                      }}
                      onPointerEnter={() => warmSample(s.id)}
                      onFocus={() => warmSample(s.id)}
                      className={`card-lift group flex cursor-pointer flex-col overflow-hidden rounded-2xl border border-line bg-card text-left shadow-card ${idx >= 12 ? "no-stagger" : ""}`}>
                      {/* 封面区：竖屏/横屏都按内容完整摆在中间，不各自塑成 16:9 */}
                      <div className="relative flex w-full shrink-0 items-center justify-center overflow-hidden bg-[#101217]"
                        style={{ aspectRatio: shapeKey === "portrait" ? "4 / 5" : shapeKey === "square" ? "1 / 1" : "16 / 9", ...heroMediaStyle(heroKey) }}>
                        {s.final ? (
                          <>
                            <SampleCover file={s.final} />
                            <span className="pointer-events-none absolute inset-0 flex items-center justify-center bg-black/15 opacity-0 transition-opacity duration-200 group-hover:opacity-100">
                              <span className="flex h-10 w-10 scale-95 items-center justify-center rounded-full bg-black/55 text-white shadow-lift backdrop-blur-md transition-transform duration-200 group-hover:scale-100">
                                <Icon name="play" size={16} />
                              </span>
                            </span>
                          </>
                        ) : (
                          <div className="flex h-full flex-col items-center justify-center gap-1 px-2 text-center text-ink4">
                            <Icon name="video" size={22} />
                            <span className="text-[11px] leading-4">本环境还没有成片</span>
                          </div>
                        )}
                        <span className="pointer-events-none absolute left-2 top-2 flex items-center gap-1 rounded-full bg-black/50 px-2 py-[3px] text-[10px] font-medium text-white/90 backdrop-blur-md">
                          <Icon name={shapeKey === "landscape" ? "video" : "phone"} size={11} />
                          {SHAPE_LABEL[shapeKey]}{dur ? ` · ${dur}` : ""}
                        </span>
                        {(!s.media || s.problems?.length > 0) && (
                          <span className="pointer-events-none absolute right-2 top-2 flex gap-1">
                            {!s.media && (
                              <span title={`本工作区还缺素材：${(s.missing || []).join("、") || "见样本索引"}\n请补齐该样本的素材，再重新渲染。`}>
                                <Tag tone="warn">缺素材</Tag>
                              </span>
                            )}
                            {s.problems?.length > 0 && <span title={s.problems.join("\n")}><Tag tone="bad">待修</Tag></span>}
                          </span>
                        )}
                      </div>

                      <div className="flex flex-col select-text p-3.5 max-sm:p-2.5">
                        <div className="line-clamp-2 min-h-[40px] text-[13px] font-medium leading-5 text-ink max-sm:min-h-0">
                          {s.note || s.title || "（无说明）"}
                        </div>
                        <div className="mt-2 flex min-h-[22px] flex-wrap items-center gap-1">
                          {(s.tags || []).slice(0, 3).map((t: string) => (
                            <Tag key={t} tone="info">{t}</Tag>
                          ))}
                          {(s.tags || []).length > 3 && (
                            <span className="text-[11px] text-ink4">+{s.tags.length - 3}</span>
                          )}
                        </div>
                        <div className="mt-auto pt-2 truncate font-mono text-[11px] text-ink4" title={s.code}>{s.id}</div>
                      </div>
                    </Link>
                  );
                })}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
