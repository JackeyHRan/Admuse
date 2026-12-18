import { useEffect, useRef, useState } from "react";
import { apiUrl } from "@/lib/api";
import { Button, CopyButton, copyText, FadeImage, Icon, ImageLightbox, isSelecting, Link, Modal, Spinner, Tag } from "@/components/ui";

export type Persona = {
  id: string; name: string; status: string; type: string; desc: string; scene: string;
  archetype: string; age_band: string; ethnicity: string; occupation: string; outfit: string;
  gender: string; age: number | null; voice_desc?: string; notes?: string; review_note?: string;
  images: Record<"ref_sheet" | "full_scene", string>;
  reference_voice?: { file: string; text: string; seconds?: number; language?: string };
};
const VIEWS = [["full_scene", "场景图", "人物与环境 · 口播参考"], ["ref_sheet", "角色参考板", "大脸／正面／斜背面 · 身份参考"]] as const;
export const STATUS_TEXT: Record<string, string> = { active: "可用", retired: "停用" };
const STATUS_OPTIONS = [
  ["active", "可用", "进入默认检索，可直接用于生产"],
  ["retired", "停用", "不再进入默认检索，已有引用不受影响"],
] as const;

/* 状态下拉：卡片上与详情里共用，点开改可用/停用 */
function StatusMenu({ p, onChange, variant = "badge", className = "" }: {
  p: Persona; onChange: (status: string) => Promise<void>;
  variant?: "badge" | "row"; className?: string;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const box = useRef<HTMLDivElement | null>(null);
  useEffect(() => {
    if (!open) return;
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    const away = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    window.addEventListener("keydown", esc);
    window.addEventListener("mousedown", away);
    return () => { window.removeEventListener("keydown", esc); window.removeEventListener("mousedown", away); };
  }, [open]);
  const pick = async (status: string) => {
    setOpen(false);
    if (status === p.status) return;
    setBusy(true);
    try { await onChange(status); } catch { /* 失败提示由调用方展示 */ } finally { setBusy(false); }
  };
  const label = STATUS_TEXT[p.status] || p.status;
  // 卡片徽章比卡片右缘内缩 10px：菜单补偿这 10px 与卡片右缘对齐；
  // 手机卡片只有三列宽，下拉会顶出屏幕，改成贴底的整宽面板
  const menuPos = variant === "badge" ? "sm:-right-2.5" : "sm:right-0";
  const trigger = variant === "badge"
    ? `inline-flex items-center gap-1 rounded-full px-1.5 py-0.5 text-[9px] font-medium backdrop-blur-md transition hover:brightness-95 sm:px-2 sm:py-1 sm:text-[10px] ${p.status === "active" ? "bg-card/92 text-okd" : "bg-card/92 text-warnd"}`
    : "inline-flex items-center gap-1.5 rounded-[10px] border border-line bg-card px-2.5 py-1 text-xs font-medium text-ink2 transition hover:border-acc/50";
  return <div className={className}>
    <div className="relative" ref={box}>
      <button type="button" disabled={busy} aria-haspopup="menu" aria-expanded={open} title="点击修改状态"
        onClick={(e) => { e.preventDefault(); e.stopPropagation(); setOpen((v) => !v); }} className={trigger}>
        {busy ? <Spinner size={10} /> : null}{variant === "row" ? `状态：${label}` : label}<Icon name="chevron" size={10} className="max-sm:hidden" />
      </button>
      {open && <div role="menu" className={`glass-pop pop-in absolute top-full z-40 mt-1.5 w-[228px] overflow-hidden rounded-2xl border border-line p-1 text-left shadow-pop max-sm:fixed max-sm:inset-x-2 max-sm:bottom-2 max-sm:top-auto max-sm:mt-0 max-sm:w-auto ${menuPos}`}
        onClick={(e) => { e.preventDefault(); e.stopPropagation(); }}>
        {STATUS_OPTIONS.map(([value, text, hint]) => <button key={value} role="menuitem" type="button" onClick={() => void pick(value)}
          className="flex w-full flex-col gap-0.5 rounded-xl px-2.5 py-2 text-left transition hover:bg-raise">
          <span className="flex items-center gap-1.5 text-[12px] text-ink2"><b className="font-medium">{text}</b>{value === p.status && <Icon name="check" size={11} className="text-acc" />}</span>
          <span className="text-[10px] leading-4 text-ink4">{hint}</span>
        </button>)}
      </div>}
    </div>
  </div>;
}

export function TwoImageCard({ p, to, onStatus, className = "" }: {
  p: Persona; to: [string, string]; onStatus: (status: string) => Promise<void>; className?: string;
}) {
  return <div className={`card-lift group relative rounded-2xl border border-line bg-card shadow-card hover:z-10 hover:border-acc/35 [&:has([aria-expanded=true])]:z-20 ${className}`}>
    <Link to={to} onClick={(e) => { if (isSelecting()) e.preventDefault(); }}
      className="block select-text overflow-hidden rounded-2xl text-left focus-visible:outline-2 focus-visible:outline-acc">
      <div className="relative aspect-[3/4] overflow-hidden bg-raise">
        <FadeImage src={apiUrl(`/api/personas/${encodeURIComponent(p.id)}/media/full_scene?thumb=480`)} alt={`${p.name} · 场景图`} loading="lazy" decoding="async"
          className="h-full w-full object-cover object-top transition-transform duration-500 ease-[cubic-bezier(0.22,1,0.36,1)] group-hover:scale-[1.03]" />
        <div className="pointer-events-none absolute inset-x-0 bottom-0 h-24 bg-gradient-to-t from-black/40 to-transparent" />
        <span className="absolute left-1.5 top-1.5 rounded-md bg-black/25 px-1 py-0.5 font-mono text-[9px] tracking-wide text-white backdrop-blur-md sm:left-2.5 sm:top-2.5 sm:px-2 sm:py-1 sm:text-[10px]">{p.id}</span>
        <span className="absolute bottom-3 right-3 flex items-center gap-1 text-[11px] text-white/90 opacity-0 transition group-hover:opacity-100 group-focus-visible:opacity-100 max-sm:hidden">查看档案<Icon name="forward" size={12} /></span>
      </div>
      <div className="space-y-1.5 p-2 sm:space-y-2.5 sm:p-3.5">
        <div className="truncate text-[11.5px] font-medium text-ink sm:text-[14px]" title={p.name}>{p.name}</div>
        <p className="line-clamp-2 min-h-10 text-[12px] leading-5 text-ink3 max-sm:hidden">{p.archetype}</p>
        <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-ink4 max-sm:gap-1 max-sm:text-[9.5px]">
          {[p.age_band, p.gender, p.occupation !== "未设定" ? p.occupation : ""].filter(Boolean).map((tag, i) =>
            <span key={i} className="truncate rounded-md bg-raise/80 px-2 py-0.5 max-sm:px-1 max-sm:py-0">{tag}</span>)}
          {p.reference_voice?.file && <span className="rounded-md bg-raise/80 px-2 py-0.5 max-sm:px-1 max-sm:py-0" title="有可试听的参考音色">参考音色</span>}
        </div>
      </div>
    </Link>
    <StatusMenu p={p} onChange={onStatus} className="absolute right-2.5 top-2.5 max-sm:right-1.5 max-sm:top-1.5" />
  </div>;
}

export function TwoImageDetail({ p: d, onClose, onStatus }: {
  p: Persona; onClose: () => void; onStatus: (status: string) => Promise<void>;
}) {
  const [view, setView] = useState<"ref_sheet" | "full_scene">("full_scene");
  const [zoom, setZoom] = useState(false);
  const [copied, setCopied] = useState("");
  const selected = VIEWS.find(([key]) => key === view)!;
  const copy = async (text: string, label: string) => {
    if (await copyText(text)) setCopied(`${label}已复制`);
    else setCopied("复制未成功，请选中路径手动复制");
  };
  return <>
    <Modal title={`人设 · ${d.name}`}
      subtitle={`${d.id} · ${STATUS_TEXT[d.status] || d.status} · 一人一档`}
      onClose={onClose} wide
      footer={<>
        <span aria-live="polite" className="mr-auto text-xs text-ink3">{copied}</span>
        <Button variant="secondary" icon="at" onClick={() => copy(`@人设:${d.id}`, "对话引用")}>复制 @ 引用</Button>
        <Button onClick={onClose}>关闭</Button>
      </>}>
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
        <section className="min-w-0">
          <button className="relative block w-full overflow-hidden rounded-2xl border border-line bg-raise/50" onClick={() => setZoom(true)} aria-label={`放大${selected[1]}`}>
            <div key={view} className="panel-breathe">
              <FadeImage src={apiUrl(`/api/personas/${encodeURIComponent(d.id)}/media/${view}?thumb=960`)} alt={selected[1]} className="h-[390px] w-full object-contain max-sm:h-[280px]" />
            </div>
            <span className="absolute bottom-3 right-3 rounded-full bg-black/45 px-2.5 py-1 text-[11px] text-white backdrop-blur-md">点击放大</span>
          </button>
          <div role="tablist" aria-label="参考图片" className="mt-3 grid grid-cols-2 gap-2">
            {VIEWS.map(([key, label, hint]) => <button key={key} role="tab" aria-selected={view === key} onClick={() => setView(key)}
              className={`flex min-w-0 items-center gap-2 rounded-xl border p-2 text-left transition ${view === key ? "border-acc/50 bg-accs/40" : "border-line hover:bg-raise"}`}>
              <img src={apiUrl(`/api/personas/${encodeURIComponent(d.id)}/media/${key}?thumb=160`)} alt="" className="h-12 w-12 shrink-0 rounded-md bg-white object-contain" />
              <span className="min-w-0"><b className="block text-xs font-medium text-ink">{label}</b><span className="mt-0.5 block truncate text-[10px] text-ink4">{hint}</span></span>
            </button>)}
          </div>
          <div className="mt-3 flex flex-wrap gap-2">
            <Button variant="secondary" size="sm" onClick={() => copy(d.images[view], "图片路径")}>复制图片路径</Button>
            <Button variant="secondary" size="sm" onClick={() => copy(`ImageSpec(name='HOST', kind='persona', file=${JSON.stringify(d.images[view])})`, "画布引用")}>复制画布引用</Button>
          </div>
          <code className="mt-2 block select-text break-all text-[10px] leading-4 text-ink4">{d.images[view]}</code>
        </section>
        <section className="min-w-0">
          <div className="mb-4 flex flex-wrap items-center gap-1.5"><Tag>{d.age_band}</Tag>{d.gender && <Tag>{d.gender}</Tag>}{d.ethnicity && <Tag>{d.ethnicity}</Tag>}<StatusMenu p={d} onChange={onStatus} variant="row" className="ml-auto" /></div>
          <h2 className="text-lg font-medium leading-7 text-ink">{d.archetype}</h2>
          <dl className="mt-5 space-y-4 text-[13px] leading-6">
            {[["职业设定", d.occupation || "不适用"], ["年龄段", d.age_band + (d.age != null ? ` · ${d.age}岁` : "")],
              ["人种设定", d.ethnicity || "不适用"], ["默认穿着", d.outfit]].map(([label, text]) => <div key={label} className="grid grid-cols-[72px_minmax(0,1fr)] gap-3">
              <dt className="text-ink4">{label}</dt><dd className="break-words text-ink2">{text}</dd>
            </div>)}
          </dl>
          {d.reference_voice?.file && <div className="mt-5 rounded-xl border border-line bg-raise/40 p-3">
            <div className="mb-2 flex items-baseline justify-between gap-2">
              <b className="text-xs font-medium text-ink2">参考音色</b>
              <span className="text-[11px] text-ink4">{[d.reference_voice.language, d.reference_voice.seconds ? `${d.reference_voice.seconds.toFixed(1)}s` : ""].filter(Boolean).join(" · ")}</span>
            </div>
            <audio controls preload="none" src={apiUrl(`/api/personas/${encodeURIComponent(d.id)}/media/voice`)} className="w-full" />
            <div className="mt-2 flex items-start justify-between gap-2">
              <p className="select-text cursor-text text-[11px] leading-5 text-ink4">逐字稿：{d.reference_voice.text}</p>
              {d.reference_voice.text && <CopyButton text={d.reference_voice.text} label="复制逐字稿" />}
            </div>
            <code className="mt-1 block select-text break-all text-[10px] leading-4 text-ink4">{d.reference_voice.file}</code>
          </div>}
          <p className="mt-5 rounded-xl bg-raise/70 p-3 text-[11px] leading-5 text-ink4">职业与人种是人物设定标签，不是演员真实履历或资质证明。口播选场景图；短剧选角色参考板并另写剧情环境。</p>
          {d.status === "retired" && <p className="mt-3 rounded-xl bg-warns p-3 text-xs leading-5 text-warnd">已停用：不再进入默认检索，已有引用不受影响。</p>}
        </section>
      </div>
      <details className="mt-6 border-t border-line pt-4"><summary className="cursor-pointer text-xs font-medium text-ink3">外观、场景与声音描述</summary>
        <div className="mt-3 space-y-3 text-xs leading-6 text-ink3"><p><b>外观：</b>{d.desc}</p><p><b>场景：</b>{d.scene}</p>
          {d.voice_desc && <p><b>音色：</b>{d.voice_desc}（文本提示，非已生成音频）</p>}
          {d.notes && <p><b>说明：</b>{d.notes}</p>}{d.review_note && <p><b>图片检查：</b>{d.review_note}</p>}
        </div>
      </details>
      <details className="mt-4"><summary className="cursor-pointer text-xs text-ink4">来源与完整档案</summary>
        <div className="mt-2 flex justify-end"><CopyButton text={JSON.stringify(d, null, 2)} label="复制 JSON" /></div>
        <pre className="select-text cursor-text mt-1 max-h-[30vh] overflow-auto whitespace-pre-wrap break-all rounded-xl bg-bg p-3 text-[11px] text-ink3">{JSON.stringify(d, null, 2)}</pre>
      </details>
    </Modal>
    {zoom && (
      <ImageLightbox
        src={apiUrl(`/api/personas/${encodeURIComponent(d.id)}/media/${view}`)}
        alt={`${d.name} · ${selected[1]}（${selected[2]}）`}
        onClose={() => setZoom(false)}
      />
    )}
  </>;
}
