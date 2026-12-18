import { useEffect, useMemo, useRef, useState } from "react";
import { api, apiUrl, mediaUrl } from "@/lib/api";
import { Button, CopyButton, Empty, ErrorBox, Icon, Link, MobileBackLink, Modal, PageHeader, SearchInput, Skeleton, Tag, Tabs, isSelecting } from "@/components/ui";
import Markdown from "@/components/Markdown";
import { FxThumbBox, FxLive, FxMasonry, FX_BG } from "@/components/FxPreview";
import { hasSubPerm, usePermissions } from "@/lib/memberScope";


function FxCard({ f, onOpen }: { f: any; onOpen: () => void }) {
  const tags: string[] = f.tags || [];
  return (
    <button onClick={() => { if (!isSelecting()) onOpen(); }} title={f.desc}
      className="card-lift group mb-3 block w-full overflow-hidden rounded-2xl border border-line bg-card text-left shadow-card">
      <FxThumbBox f={f} />
      <div className="cursor-text select-text px-3 pb-2.5 pt-2">
        <div className="truncate text-[13px] font-medium leading-5 text-ink">{f.title || f.kind}</div>
        <div className="mt-1 flex min-w-0 items-center gap-1.5">
          <span className="shrink-0 font-mono text-[11px] text-ink4">{f.kind}</span>
          <span className="flex min-w-0 flex-1 justify-end gap-1 overflow-hidden">
            {tags.slice(0, 2).map((t) => (
              <span key={t} className={`shrink-0 rounded-full px-2 text-[10.5px] font-medium leading-[17px] ${
                t === "海外" ? "bg-accs text-accd" : "bg-raise text-ink3"}`}>{t}</span>
            ))}
          </span>
        </div>
      </div>
    </button>
  );
}

/* 标签多选（交集过滤）：自动换行，计数跟随当前分组 */
function TagPicker({ options, value, onChange }: {
  options: { key: string; n: number }[]; value: string[]; onChange: (v: string[]) => void;
}) {
  if (!options.length) return null;
  const pill = (on: boolean) => `whitespace-nowrap rounded-full border px-2.5 py-0.5 text-[12px] leading-[18px] transition ${
    on ? "border-acc bg-accs font-medium text-accd" : "border-line bg-card text-ink3 hover:border-line2 hover:text-ink2"}`;
  return (
    <div className="flex items-start gap-2">
      <span className="shrink-0 pt-0.5 text-[11px] leading-[18px] text-ink4">标签</span>
      <div className="flex min-w-0 flex-wrap gap-1.5">
        {options.map((o) => {
          const on = value.includes(o.key);
          return (
            <button key={o.key} className={pill(on)}
              onClick={() => onChange(on ? value.filter((x) => x !== o.key) : [...value, o.key])}>
              {o.key}<span className={`ml-1 text-[10.5px] ${on ? "text-accd/70" : "text-ink4"}`}>{o.n}</span>
            </button>
          );
        })}
        {value.length > 0 && (
          <button onClick={() => onChange([])} className="px-1.5 text-[12px] leading-[22px] text-ink4 hover:text-ink2">清除</button>
        )}
      </div>
    </div>
  );
}


type TabKey = "fx" | "sfx" | "bgm";


const ASSET_GROUPS: { title: string; items: { to: [string]; icon: string; label: string; sub: string }[] }[] = [
  {
    title: "核心资产与技能",
    items: [
      { to: ["samples"], icon: "book", label: "样本", sub: "对标复刻" },
      { to: ["personas"], icon: "user", label: "人设", sub: "一人·两图" },
      { to: ["skills"], icon: "sparkle", label: "技能", sub: "生产·管理" },
    ],
  },
  {
    title: "视听包装",
    items: [
      { to: ["fx"], icon: "sparkle", label: "特效·花字", sub: "预览·契约" },
      { to: ["sfx"], icon: "speaker", label: "音效", sub: "分类·试听" },
      { to: ["bgm"], icon: "music", label: "BGM", sub: "风格·试听" },
    ],
  },
  {
    title: "更多",
    items: [
      { to: ["canvas"], icon: "canvas", label: "画布", sub: "节点·取帧" },
    ],
  },
];

function AssetHub() {
  /* 按服务端下发的子权限裁剪节点画布入口；样本页开放但只读（无工单编辑权限时写接口拒绝） */
  const permState = usePermissions();
  const canCanvas = hasSubPerm(permState, "canvas", true);
  const groups = ASSET_GROUPS
    .map((g) => ({
      ...g,
      items: g.items.filter((n) => n.to[0] !== "canvas" || canCanvas),
    }))
    .filter((g) => g.items.length > 0);
  return (
    <div className="h-full overflow-auto">
      <div className="mx-auto max-w-[720px] px-4 py-5 lg:px-6">
        <PageHeader title="资产库" desc="样本 / 人设 / 技能 / 特效 / 音效 / BGM / 画布" />
        <div className="mt-4 space-y-5">
          {groups.map((g) => (
            <section key={g.title}>
              <h2 className="mb-2 px-1 text-[12px] font-semibold tracking-[-0.01em] text-ink3">{g.title}</h2>
              <div className="stagger-grid grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                {g.items.map((n) => (
                  <Link key={n.to[0]} to={n.to} title={n.label}
                    className="card-lift group flex items-center gap-3 rounded-2xl border border-line bg-card p-3 shadow-card active:scale-[0.98]">
                    <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-[12px] bg-accs text-acc transition group-hover:bg-acc group-hover:text-white">
                      <Icon name={n.icon} size={19} />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-[13.5px] font-semibold tracking-[-0.01em] leading-4 text-ink">{n.label}</span>
                      <span className="mt-1 block truncate text-[11px] leading-3 text-ink4">{n.sub}</span>
                    </span>
                  </Link>
                ))}
              </div>
            </section>
          ))}
        </div>
        <p className="mt-5 text-center text-[11.5px] leading-5 text-ink4">
          各库内容均可在对话里 @ 引用，随下一条消息带入
        </p>
      </div>
    </div>
  );
}

const EMPTY_COPY: Record<TabKey, { title: string; desc: string }> = {
  fx: { title: "特效库还是空的", desc: "assets/fx-cards 里的特效花字会出现在这里，对话里可 @ 引用" },
  sfx: { title: "音效库还是空的", desc: "assets/sfx-library 里的音效会出现在这里，对话里可 @ 引用" },
  bgm: { title: "BGM 库还是空的", desc: "登记到音乐库的曲目会出现在这里，可试听或在对话中 @ 引用" },
};


const PAGE_TITLE: Record<TabKey, string> = { fx: "特效 · 花字", sfx: "音效", bgm: "BGM" };


const SFX_CAT_ZH: Record<string, string> = {
  impact: "打击", ui: "界面", jingle: "音乐点缀", scifi: "科幻", fx: "电子",
  casino: "棋牌筹码", rpg: "游戏", meme: "搞笑", whoosh: "转场风", fail: "失败", success: "成功",
};
const BGM_MOOD_ZH: Record<string, string> = {
  pop_upbeat: "流行律动", ambient_cinematic: "氛围史诗", edm_electronic: "电子舞曲",
  suspense_cinematic: "悬疑电影", folk_acoustic: "民谣国风", funk_groove: "放克律动",
  lofi_chillhop: "Lo-fi 慵懒", corporate: "商用说明", rock: "摇滚", hiphop_trap: "嘻哈 Trap",
};
const TAG_ZH: Record<string, string> = {
  "2x变速(ffmpeg atempo)": "2×变速",
};
/* kenney 包名 tag 与分类一一对应（casino-audio↔casino 等），信息冗余 → 筛选与卡片里隐藏 */
const TAG_HIDDEN = new Set(["casino-audio", "digital-audio", "impact-sounds", "interface-sounds", "music-jingles", "rpg-audio", "sci-fi-sounds"]);
const zhOf = (m: Record<string, string>, v?: string | null) => (v ? m[v] ?? v : "");
const visTags = (tags?: string[]) => (tags || []).filter((t) => !TAG_HIDDEN.has(t)).map((t) => zhOf(TAG_ZH, t));

/* 频次聚合（筛选 chips 用）：keysOf 返回单值或数组 */
function tally(items: any[] | undefined, keysOf: (x: any) => any): { key: string; label: string; n: number }[] {
  const m = new Map<string, number>();
  for (const x of items || []) {
    for (const k of [].concat(keysOf(x) || [])) {
      if (!k) continue;
      m.set(k, (m.get(k) || 0) + 1);
    }
  }
  return [...m.entries()].map(([key, n]) => ({ key, label: key, n }))
    .sort((a, b) => b.n - a.n || a.key.localeCompare(b.key, "zh"));
}

/* 秒 → 0.3s / 42s / 1:55 */
function fmtDur(s?: number | null): string {
  if (s == null || !(s > 0)) return "";
  if (s < 10) return `${s.toFixed(1)}s`;
  const m = Math.floor(s / 60), r = Math.round(s % 60);
  return m > 0 ? `${m}:${String(r).padStart(2, "0")}` : `${Math.round(s)}s`;
}


function FilterRow({ label, options, value, onChange }: {
  label: string; options: { key: string; label: string; n: number }[]; value: string; onChange: (v: string) => void;
}) {
  const rowRef = useRef<HTMLDivElement | null>(null);
  const drag = useRef({ on: false, moved: false, x: 0, left: 0 });
  if (!options.length) return null;
  const pill = (active: boolean) =>
    `shrink-0 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-[12px] leading-[18px] transition ${
      active ? "border-acc bg-accs font-medium text-accd" : "border-line bg-card text-ink3 hover:border-line2 hover:text-ink2"}`;
  return (
    <div className="flex items-center gap-2">
      <span className="shrink-0 text-[11px] leading-[18px] text-ink4">{label}</span>
      <div ref={rowRef}
        className="flex min-w-0 flex-nowrap select-none items-center gap-1.5 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden"
        onPointerDown={(e) => {
          if (e.pointerType !== "mouse" || e.button !== 0) return;   // 触屏走原生滚动
          const d = drag.current;
          d.on = true; d.moved = false; d.x = e.clientX; d.left = rowRef.current?.scrollLeft ?? 0;
        }}
        onPointerMove={(e) => {
          const d = drag.current;
          if (!d.on || e.buttons !== 1 || !rowRef.current) return;
          const dx = e.clientX - d.x;
          if (!d.moved && Math.abs(dx) > 4) d.moved = true;
          rowRef.current.scrollLeft = d.left - dx;
        }}
        onPointerUp={() => { drag.current.on = false; }}
        onPointerLeave={() => { drag.current.on = false; drag.current.moved = false; }}
        onClickCapture={(e) => {
          if (!drag.current.moved) return;
          e.preventDefault(); e.stopPropagation();   // 拖动结束的落点是行内 pill → 不当点击
          drag.current.moved = false;
        }}>
        <button onClick={() => onChange("")} className={pill(!value)}>全部</button>
        {options.map((o) => (
          <button key={o.key} onClick={() => onChange(value === o.key ? "" : o.key)}
            title={`${o.label} · ${o.n} 条`} className={pill(value === o.key)}>
            {o.label}
            <span className={`ml-1 text-[10.5px] ${value === o.key ? "text-accd/70" : "text-ink4"}`}>{o.n}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

// 试听互斥：点任一 audio 播放时暂停页面内其它 audio，避免声音叠加
function pauseOthers(e: React.SyntheticEvent<HTMLAudioElement>) {
  const el = e.currentTarget;
  document.querySelectorAll("audio").forEach((a) => { if (a !== el) (a as HTMLAudioElement).pause(); });
}


function MiniPlayer({ src }: { src: string }) {
  const [open, setOpen] = useState(false);      // 首次点播放才挂 audio（不预拉流）
  const [playing, setPlaying] = useState(false);
  const [prog, setProg] = useState(0);
  const ref = useRef<HTMLAudioElement | null>(null);
  useEffect(() => {
    if (open) ref.current?.play().catch(() => {});   // 挂载即播（toggle 首点开琴）
  }, [open]);
  if (!src) return null;
  return (
    <span className="flex shrink-0 items-center gap-1.5">
      <button onClick={() => {
          if (!open) { setOpen(true); return; }   // 首点：挂 audio → effect 自动播
          const a = ref.current;
          if (!a) return;
          if (a.paused) a.play().catch(() => {}); else a.pause();
        }}
        title={playing ? "暂停" : "播放"}
        className={`flex h-7 w-7 items-center justify-center rounded-full border transition active:scale-[0.94] ${
          playing ? "live-ring-breathe border-acc bg-accs text-accd" : "border-line bg-card text-ink3 hover:border-acc hover:text-acc"}`}>
        {playing ? (
          <svg viewBox="0 0 24 24" width={11} height={11}><path d="M7 5h4v14H7zM13 5h4v14h-4z" fill="currentColor" /></svg>
        ) : (
          <svg viewBox="0 0 24 24" width={11} height={11} className="ml-0.5"><path d="M8 5v14l11-7z" fill="currentColor" /></svg>
        )}
      </button>
      {open && (
        <>
          <audio ref={ref} src={mediaUrl(src)} preload="auto"
            onPlay={(e) => { pauseOthers(e); setPlaying(true); }}
            onPause={() => setPlaying(false)}
            onEnded={() => { setPlaying(false); setProg(0); }}
            onTimeUpdate={(e) => {
              const a = e.currentTarget;
              setProg(a.duration ? a.currentTime / a.duration : 0);
            }} />
          <span title="点击 seek" className="h-1.5 w-14 cursor-pointer overflow-hidden rounded-full bg-raise"
            onClick={(e) => {
              const a = ref.current;
              if (!a || !a.duration) return;
              const r = (e.currentTarget as HTMLElement).getBoundingClientRect();
              a.currentTime = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)) * a.duration;
            }}>
            <span className="block h-full rounded-full bg-acc" style={{ width: `${prog * 100}%` }} />
          </span>
        </>
      )}
    </span>
  );
}

export default function AssetsView(props: { navigate: (v: string, p?: string) => void; tab?: "fx" | "sfx" | "bgm" }) {


  return props.tab ? <LibraryView tab={props.tab} /> : <AssetHub />;
}

function LibraryView({ tab }: { tab: TabKey }) {
  const [fxGroup, setFxGroup] = useState("");
  const [fxTags, setFxTags] = useState<string[]>([]);
  const [sfxCat, setSfxCat] = useState("");       // 默认不选分类，直接看全量
  const [sfxTag, setSfxTag] = useState("");
  const [bgmMood, setBgmMood] = useState("");     // BGM 风格（DB mood）
  const [bgmTag, setBgmTag] = useState("");
  const [q, setQ] = useState("");
  const [data, setData] = useState<Partial<Record<TabKey, any[]>>>({});
  const [err, setErr] = useState("");
  const [fxDetail, setFxDetail] = useState<any>(null);
  const [fxErr, setFxErr] = useState("");
  const [fxReplay, setFxReplay] = useState(0);
  const [fxOpen, setFxOpen] = useState<any>(null);   // 列表项（标题/标签/缩略图 meta），详情契约异步补
  const [sfxVisible, setSfxVisible] = useState(60); // 音效 597 项分页，避免一次性挂 597 个 audio
  useEffect(() => { setSfxVisible(60); }, [tab, q, sfxCat, sfxTag, bgmMood, bgmTag]);

  const load = (t: TabKey) => {
    const urls: Record<TabKey, string> = { fx: "/api/fx", sfx: "/api/sfx", bgm: "/api/bgm" };
    setErr("");
    api(urls[t]).then((d) => setData((m) => ({ ...m, [t]: d }))).catch((e) => setErr(`列表加载失败：${String(e)}`));
  };
  useEffect(() => { load(tab); }, [tab]);

  const list = useMemo(() => {
    const arr = data[tab] || null;
    if (!arr) return null;
    let out = arr;
    if (tab === "fx" && fxGroup) out = out.filter((x: any) => x.group === fxGroup);
    if (tab === "fx" && fxTags.length) out = out.filter((x: any) => fxTags.every((t) => (x.tags || []).includes(t)));
    if (tab === "sfx" && sfxCat) out = out.filter((x: any) => x.cat === sfxCat);
    if (tab === "sfx" && sfxTag) out = out.filter((x: any) => (x.tags || []).includes(sfxTag));
    if (tab === "bgm" && bgmMood) out = out.filter((x: any) => x.mood === bgmMood);
    if (tab === "bgm" && bgmTag) out = out.filter((x: any) => (x.tags || []).includes(bgmTag));
    if (!q) return out;
    const k = q.toLowerCase();
    return out.filter((x: any) =>
      [x.kind, x.title, x.desc, x.name, x.pack, x.cat, x.cat_name, x.group_name, x.定位, x.id, x.artist, x.mood, ...(x.tags || [])]
        .filter(Boolean)
        .some((s: any) => String(s).toLowerCase().includes(k)));
  }, [data, tab, q, fxGroup, fxTags, sfxCat, sfxTag, bgmMood, bgmTag]);


  const fxGroups = useMemo(() => {
    const m = new Map<string, { key: string; label: string; n: number }>();
    for (const x of data.fx || []) {
      const cur = m.get(x.group);
      if (cur) cur.n += 1;
      else m.set(x.group, { key: x.group, label: x.group_name || x.group, n: 1 });
    }
    return [{ key: "", label: "全部", n: (data.fx || []).length }, ...m.values()];
  }, [data.fx]);
  /* 标签候选 = 当前分组内出现 ≥2 次的标签（单件标签留给搜索与卡片），已选标签始终保留 */
  const fxTagOpts = useMemo(() => {
    const pool = (data.fx || []).filter((x: any) => !fxGroup || x.group === fxGroup);
    return tally(pool, (x: any) => x.tags).filter((o) => o.n >= 2 || fxTags.includes(o.key));
  }, [data.fx, fxGroup, fxTags]);
  const openFx = (f: any) => {
    setFxOpen(f); setFxDetail(null); setFxErr("");
    api(`/api/fx/${f.kind}`).then(setFxDetail).catch((e) => setFxErr(String(e)));
    setFxReplay((v) => v + 1);
  };


  const sfxCats = useMemo(() => tally(data.sfx, (x: any) => x.cat), [data.sfx]);
  const sfxTags = useMemo(() => {
    const pool = sfxCat && data.sfx ? data.sfx.filter((x: any) => x.cat === sfxCat) : data.sfx;   // 数据未到时全量池（tally 自兜 undefined）
    return tally(pool, (x: any) => (x.tags || []).filter((t: string) => !TAG_HIDDEN.has(t)));
  }, [data.sfx, sfxCat]);
  const bgmMoods = useMemo(() => tally(data.bgm, (x: any) => x.mood), [data.bgm]);
  const bgmTags = useMemo(() => {
    const pool = bgmMood && data.bgm ? data.bgm.filter((x: any) => x.mood === bgmMood) : data.bgm;
    return tally(pool, (x: any) => x.tags);
  }, [data.bgm, bgmMood]);
  /* 切分类/风格时清掉已选标签（旧标签在新池子里可能不存在，避免空列表） */
  const pickSfxCat = (v: string) => { setSfxCat(v); setSfxTag(""); };
  const pickBgmMood = (v: string) => { setBgmMood(v); setBgmTag(""); };

  return (
    <div className="flex h-full flex-col">
      <div className="border-b border-line/80 bg-card px-4 pb-0 pt-4 lg:px-6 max-md:pt-2.5">
        {/* 手机端：返回资产总入口宫格（桌面走侧栏，md 隐藏；真锚点） */}
        <MobileBackLink />
        <PageHeader title={PAGE_TITLE[tab]} desc="对话里可 @ 引用到下一条消息">
          <SearchInput value={q} onChange={setQ} placeholder="搜索…" className="w-40 sm:w-56" />
          {list && <span className="shrink-0 text-[12px] text-ink4">{list.length} 项</span>}
        </PageHeader>
        {tab === "fx" && fxGroups.length > 1 && (
          <>
            <div className="-mb-px mt-1">
              <Tabs value={fxGroup}
                onChange={(v) => { setFxGroup(v); setFxTags([]); }}
                counts={Object.fromEntries(fxGroups.map((c) => [c.key, c.n]))}
                tabs={fxGroups.map((c) => ({ key: c.key, label: c.label }))} />
            </div>
            {fxTagOpts.length > 0 && <div className="py-1.5"><TagPicker options={fxTagOpts} value={fxTags} onChange={setFxTags} /></div>}
          </>
        )}

        {tab === "sfx" && sfxCats.length > 0 && (
          <div className="space-y-1.5 pb-3 pt-2">
            <FilterRow label="分类" options={sfxCats.map((o) => ({ ...o, label: zhOf(SFX_CAT_ZH, o.key) }))} value={sfxCat} onChange={pickSfxCat} />
            <FilterRow label="标签" options={sfxTags.map((o) => ({ ...o, label: zhOf(TAG_ZH, o.key) }))} value={sfxTag} onChange={setSfxTag} />
          </div>
        )}
        {tab === "bgm" && bgmMoods.length > 0 && (
          <div className="space-y-1.5 pb-3 pt-2">
            <FilterRow label="风格" options={bgmMoods.map((o) => ({ ...o, label: zhOf(BGM_MOOD_ZH, o.key) }))} value={bgmMood} onChange={pickBgmMood} />
            <FilterRow label="标签" options={bgmTags} value={bgmTag} onChange={setBgmTag} />
          </div>
        )}
      </div>

      <div className="studio-ambient-canvas min-h-0 flex-1 overflow-auto p-4 lg:p-5">
        {err && <ErrorBox text={err} onRetry={() => load(tab)} className="mb-4 max-w-[560px]" />}
        {!err && list == null && (
          <div className="gap-3 [column-width:200px]">
            {Array.from({ length: 10 }).map((_, i) => (
              <div key={i} className="mb-3 break-inside-avoid overflow-hidden rounded-2xl border border-line bg-card shadow-card">
                <Skeleton className={`w-full rounded-none ${["aspect-[9/16]", "aspect-[4/3]", "aspect-[2/1]"][i % 3]}`} />
                <div className="space-y-2 p-3"><Skeleton className="h-3.5 w-1/2" /><Skeleton className="h-3 w-full" /></div>
              </div>
            ))}
          </div>
        )}
        {!err && list != null && list.length === 0 && (
          q
            ? <Empty icon="search" title={`没有匹配「${q}」的内容`} action={{ label: "清除搜索", icon: "close", onClick: () => setQ("") }} />
            : <Empty icon="inbox" {...EMPTY_COPY[tab]} />
        )}

        {tab === "fx" && list != null && list.length > 0 && (
          <div key={`fx-${fxGroup}-${q}`} className="panel-breathe">
            <FxMasonry items={list} keyOf={(f) => f.kind} renderCard={(f) => <FxCard f={f} onOpen={() => openFx(f)} />} />
          </div>
        )}

        {tab === "sfx" && list != null && list.length > 0 && (
          <div key={`sfx-${sfxCat}-${sfxTag}-${q}`} className="panel-breathe">
            <div className="stagger-grid grid grid-cols-[repeat(auto-fill,minmax(300px,1fr))] gap-2.5">
              {list.slice(0, sfxVisible).map((s: any, idx: number) => (
                <div key={s.sfx_id || s.file} className={`cv-row rounded-2xl border border-line bg-card px-3.5 py-2.5 shadow-card transition hover:border-line2 ${idx >= 12 ? "no-stagger" : ""}`}>
                  <div className="flex items-center gap-2">
                    <MiniPlayer src={s.file} />
                    <span className="min-w-0 flex-1 cursor-text select-text truncate text-[13px] font-medium text-ink" title={s.name}>{s.name}</span>
                    <CopyButton text={s.name || s.sfx_id} label="复制名称" />
                    <span className="shrink-0 font-mono text-[11px] text-ink4">{fmtDur(s.duration)}</span>
                  </div>
                  <div className="mt-1 flex items-center gap-1">
                    {s.cat && <Tag title={`包：${s.pack}`}>{zhOf(SFX_CAT_ZH, s.cat)}</Tag>}
                    {visTags(s.tags).slice(0, 3).map((t) => <Tag key={t} tone="info">{t}</Tag>)}
                    <span className="min-w-0 flex-1 truncate text-right text-[10.5px] text-ink4" title={`${s.source}｜${s.license}`}>{s.license}</span>
                  </div>
                  {s.desc && s.desc !== s.name && (
                    <div className="mt-0.5 cursor-text select-text truncate text-[11px] leading-4 text-ink4" title={s.desc}>{s.desc}</div>
                  )}
                </div>
              ))}
            </div>
            {list.length > sfxVisible && (
              <div className="mt-4 flex justify-center">
                <Button variant="secondary" size="sm" onClick={() => setSfxVisible((v) => v + 60)}>
                  加载更多（已显示 {sfxVisible}/{list.length}）
                </Button>
              </div>
            )}
          </div>
        )}

        {tab === "bgm" && list != null && list.length > 0 && (
          <div key={`bgm-${bgmMood}-${bgmTag}-${q}`} className="panel-breathe">
            <div className="stagger-grid grid grid-cols-[repeat(auto-fill,minmax(340px,1fr))] gap-2.5">
              {list.slice(0, sfxVisible).map((b: any, idx: number) => (
                <div key={b.bgm_id || b.file} className={`cv-row rounded-2xl border border-line bg-card px-3.5 py-2.5 shadow-card transition hover:border-line2 ${idx >= 12 ? "no-stagger" : ""}`}>
                  <div className="flex items-center gap-2">
                    <MiniPlayer src={b.file} />
                    <span className="min-w-0 flex-1 cursor-text select-text truncate text-[13px] font-medium text-ink" title={b.name}>{b.name}</span>
                    {b.vocal === "NV" && <Tag title="无人声，可垫口播">纯音乐</Tag>}
                    {b.vocal === "VOC" && <Tag tone="warn" title="带人声">人声</Tag>}
                    <CopyButton text={b.name || b.bgm_id} label="复制名称" />
                    <span className="shrink-0 font-mono text-[11px] text-ink4">{fmtDur(b.duration)}</span>
                  </div>
                  <div className="mt-1 flex items-center gap-1">
                    {b.mood && <Tag title="风格">{zhOf(BGM_MOOD_ZH, b.mood)}</Tag>}
                    {visTags(b.tags).slice(0, 3).map((t) => <Tag key={t} tone="info">{t}</Tag>)}
                    {b.artist && <span className="min-w-0 flex-1 truncate text-right text-[10.5px] text-ink4" title={b.artist}>{b.artist}</span>}
                    <span className="shrink-0 text-[10.5px] text-ink4">·</span>
                    <span className="max-w-[90px] shrink-0 truncate text-[10.5px] text-ink4" title={`${b.source}｜${b.license}`}>{b.license}</span>
                  </div>
                  {b.desc && (
                    <div className="mt-0.5 cursor-text select-text truncate text-[11px] leading-4 text-ink4" title={b.desc}>{b.desc}</div>
                  )}
                </div>
              ))}
            </div>
            {list.length > sfxVisible && (
              <div className="mt-4 flex justify-center">
                <Button variant="secondary" size="sm" onClick={() => setSfxVisible((v) => v + 60)}>
                  加载更多（已显示 {sfxVisible}/{list.length}）
                </Button>
              </div>
            )}
          </div>
        )}

      </div>

      {fxOpen && (
        <Modal title={fxOpen.title || fxOpen.kind} subtitle={`${fxOpen.kind} · ${fxOpen.group_name}${fxOpen.preview ? " · 实时渲染示例数据，循环播放（出片以字段契约为准）" : ""}`}
          onClose={() => setFxOpen(null)} wide
          footer={<>
            <Button variant="secondary" icon="replay" disabled={!fxOpen.preview}
              title={fxOpen.preview ? undefined : "该特效还没有预览示例"}
              onClick={() => setFxReplay((v) => v + 1)}>重播</Button>
            <Button variant="primary" onClick={() => setFxOpen(null)}>关闭</Button>
          </>}>
          <div className="flex flex-col gap-4 md:flex-row">
            <div className="shrink-0 md:w-[280px]">
              <div className="relative aspect-[9/16] w-full overflow-hidden rounded-lg border border-line"
                style={{ background: FX_BG[fxOpen.thumb?.bg || "dark"] }}>
                {fxOpen.preview
                  ? <FxLive kind={fxOpen.kind} bg={fxOpen.thumb?.bg || "dark"} replay={fxReplay} />
                  : <div className="absolute inset-0 flex items-center justify-center text-[12px] text-white/60">暂无预览</div>}
              </div>
            </div>
            <div className="min-w-0 flex-1">
              <div className="mb-2 flex flex-wrap gap-1.5">
                {(fxOpen.tags || []).map((t: string) => <Tag key={t} tone={t === "海外" ? "info" : "default"}>{t}</Tag>)}
              </div>
              <p className="mb-3 select-text text-[13px] leading-5 text-ink2">{fxOpen.desc}</p>
              <div className="mb-2 flex items-center justify-between gap-2">
                <span className="text-[12px] font-medium text-ink3">字段契约（vk explain fx）</span>
                {fxDetail?.detail && <CopyButton text={fxDetail.detail} label="复制字段契约" />}
              </div>
              {fxDetail
                ? <pre className="select-text cursor-text whitespace-pre-wrap rounded-xl border border-line bg-raise/70 p-3.5 font-mono text-[12px] leading-5 text-ink2">{fxDetail.detail}</pre>
                : fxErr ? <ErrorBox text={`字段契约加载失败：${fxErr}`} onRetry={() => openFx(fxOpen)} />
                  : <div className="space-y-2"><Skeleton className="h-3 w-2/3" /><Skeleton className="h-3 w-full" /><Skeleton className="h-3 w-5/6" /></div>}
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
}
