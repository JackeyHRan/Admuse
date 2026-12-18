import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import { usePageTitle } from "@/components/PageTitle";
import { Empty, ErrorBox, Icon, MobileBackLink, PageHeader, SearchInput, Select, Skeleton, SkeletonCards } from "@/components/ui";
import { fetchAllPersonas, invalidatePersonasCache } from "@/lib/personaList";
import { STATUS_TEXT, TwoImageCard, TwoImageDetail, type Persona } from "./PersonaTwoImages";

const AGE_BANDS = ["少年", "青年", "中年", "老年"];
// 人设卡片栅格：占位卡片和真实卡片共用这一套（改一处两边一起变，加载完不会跳）
const CARD_GRID = "gap-2 sm:gap-4 grid-cols-[repeat(auto-fill,minmax(170px,1fr))] max-sm:[grid-template-columns:repeat(3,minmax(0,1fr))]";
// 占位卡的正文高度对齐真实卡片：名字一行 + 外观描述两行 + 标签行（手机上不显示外观描述）
const SKELETON_BODY = <div className="space-y-1.5 p-2 sm:space-y-2.5 sm:p-3.5">
  <Skeleton className="h-3.5 w-1/2 sm:h-5" />
  <div className="hidden min-h-10 space-y-2 sm:block"><Skeleton className="h-3 w-full" /><Skeleton className="h-3 w-4/5" /></div>
  <div className="flex gap-1 sm:gap-1.5"><Skeleton className="h-[13px] w-10 rounded-md sm:h-[19px]" /><Skeleton className="h-[13px] w-7 rounded-md sm:h-[19px]" /></div>
</div>;

export default function PersonasView({ openId, navigate }: {
  openId?: string; navigate: (v: string, p?: string) => void;
}) {
  const [items, setItems] = useState<Persona[] | null>(null);
  const [cur, setCur] = useState<Persona | null>(null);
  const [err, setErr] = useState("");
  const [detailErr, setDetailErr] = useState("");
  const [actionErr, setActionErr] = useState("");
  const [q, setQ] = useState("");
  const [age, setAge] = useState("");
  const [gender, setGender] = useState("");
  const [occupation, setOccupation] = useState("");
  useEffect(() => {
    let alive = true;
    fetchAllPersonas<Persona>("status=all&view=full_scene")
      .then((d) => { if (alive) setItems(d); })
      .catch((e) => { if (alive) setErr(String(e)); });
    return () => { alive = false; };
  }, []);
  useEffect(() => {
    let alive = true;
    setCur(null); setDetailErr("");
    if (openId) api<Persona | null>(`/api/personas?get=${encodeURIComponent(openId)}`)
      .then((d) => { if (alive) { setCur(d); if (!d) setDetailErr("没有找到这个人设，请使用当前库中的实际编号。"); } })
      .catch(() => { if (alive) setDetailErr("人设详情加载失败"); });
    return () => { alive = false; };
  }, [openId]);
  const changeStatus = async (id: string, status: string) => {
    setActionErr("");
    try {
      const d = await api<Persona>("/api/personas/status", {
        method: "POST", body: JSON.stringify({ id, status, note: `界面上手动改为「${STATUS_TEXT[status] || status}」` }),
      });
      invalidatePersonasCache();
      setItems((prev) => (prev || []).map((x) => (x.id === id ? { ...x, ...d } : x)));
      setCur((c) => (c && c.id === id ? { ...c, ...d } : c));
    } catch (e) {
      setActionErr(`状态没改成：${String(e)}`);
      throw e;
    }
  };
  const occupations = useMemo(() => [...new Set((items || []).map((p) => p.occupation).filter(Boolean))].sort(), [items]);
  const list = useMemo(() => {
    const tokens = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
    return (items || []).filter((p) => {
      if (age && p.age_band !== age || gender && p.gender !== gender || occupation && p.occupation !== occupation) return false;
      const text = [p.id, p.name, p.desc, p.scene, p.archetype, p.age_band, p.ethnicity, p.occupation, p.outfit, p.gender, p.age].join(" ").toLowerCase();
      return !tokens.length || tokens.some((token) => text.includes(token));
    });
  }, [items, q, age, gender, occupation]);
  const filtered = !!(q || age || gender || occupation);
  const BATCH = 48;
  const [visibleCount, setVisibleCount] = useState(BATCH);
  const moreRef = useRef<HTMLDivElement | null>(null);
  useEffect(() => { setVisibleCount(BATCH); }, [q, age, gender, occupation]);
  useEffect(() => {
    const el = moreRef.current;
    if (!el || visibleCount >= list.length || typeof IntersectionObserver === "undefined") return;
    const io = new IntersectionObserver((es) => {
      if (es.some((e) => e.isIntersecting)) setVisibleCount((c) => Math.min(list.length, c + BATCH));
    }, { rootMargin: "600px 0px" });
    io.observe(el);
    return () => io.disconnect();
  }, [visibleCount, list.length]);
  usePageTitle(cur?.name);
  // 手机上让标题栏随列表一起滚走（桌面端保持标题栏固定、列表自己滚）
  return <div className="flex h-full flex-col bg-bg max-sm:block max-sm:overflow-auto">
    <header className="border-b border-line bg-card px-4 pb-3 pt-3 lg:px-6 max-sm:px-3 max-sm:py-2.5">
      <div className="mx-auto max-w-[1500px]">
        <MobileBackLink />
        <PageHeader title="人设库" desc="先看人物与场景，点开查看角色参考板和完整设定">
          <SearchInput value={q} onChange={setQ} placeholder="搜索人设、职业、穿着…" className="w-full sm:w-64" />
          <span className="shrink-0 text-[12px] text-ink4">
            {items ? (filtered ? `${list.length} / ${items.length} 位` : `${items.length} 位`) : "加载中…"}
          </span>
        </PageHeader>
        <div className="mt-2.5 flex flex-wrap items-center gap-2 max-sm:mt-2 max-sm:gap-1.5">
          <Select aria-label="年龄段筛选" value={age} onChange={(e) => setAge(e.target.value)} className="max-w-full">
            <option value="">全部年龄段</option>{AGE_BANDS.map((v) => <option key={v}>{v}</option>)}
          </Select>
          <Select aria-label="性别筛选" value={gender} onChange={(e) => setGender(e.target.value)} className="max-w-full">
            <option value="">全部性别</option><option>女</option><option>男</option>
          </Select>
          <Select aria-label="职业筛选" value={occupation} onChange={(e) => setOccupation(e.target.value)} className="max-w-full">
            <option value="">全部职业</option>{occupations.map((v) => <option key={v}>{v}</option>)}
          </Select>
          {filtered && (
            <button onClick={() => { setQ(""); setAge(""); setGender(""); setOccupation(""); }}
              className="inline-flex h-8 items-center gap-1 rounded-lg px-2 text-[12px] font-medium text-ink3 transition hover:bg-raise hover:text-ink">
              <Icon name="close" size={12} />清除筛选
            </button>
          )}
        </div>
      </div>
    </header>
    <main className="studio-ambient-canvas min-h-0 flex-1 overflow-auto px-4 py-5 lg:px-7 lg:py-6 max-sm:overflow-visible max-sm:px-3 max-sm:py-3">
      <div className="mx-auto max-w-[1500px]">
        {err && <ErrorBox text={`人设库加载失败：${err}`} />}
        {detailErr && <ErrorBox text={detailErr} className="mb-4" />}
        {actionErr && <ErrorBox text={actionErr} className="mb-4" />}
        {!err && items == null && <SkeletonCards count={12} gridClass={CARD_GRID} body={SKELETON_BODY}
          mediaClass="aspect-[3/4] w-full rounded-none" />}
        {!err && items != null && (list.length ? <>
          <div className={`stagger-grid grid ${CARD_GRID}`}>
            {list.slice(0, visibleCount).map((p, idx) => <TwoImageCard key={p.id} p={p} to={["personas", p.id]}
              className={idx >= BATCH ? "no-stagger" : ""}
              onStatus={(status) => changeStatus(p.id, status)} />)}
          </div>
          {visibleCount < list.length && <div ref={moreRef} className="h-8" />}
        </> : <Empty icon="user" title={filtered ? "没有匹配的人设" : "人设库还是空的"}
          desc={filtered ? "试试其他关键词或放宽条件；没有合适候选时，可在对话中创建人设。" : "在对话中创建人设，图片完成后会自动入库。"} />)}
      </div>
    </main>
    {cur && <TwoImageDetail key={cur.id} p={cur} onClose={() => navigate("personas")}
      onStatus={(status) => changeStatus(cur.id, status)} />}
  </div>;
}
