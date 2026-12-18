import { useEffect, useMemo, useRef, useState } from "react";
import { api, posterUrl } from "@/lib/api";
import { fetchAllPersonas } from "@/lib/personaList";
import { Button, Icon, Modal, SearchInput, Spinner, Tag } from "@/components/ui";
import {
  SchemaField, Strategy, Values,
  fieldFilled, fieldVisible,
} from "@/lib/strategies";


/* ── 策略卡（+ 菜单选择弹层复用）────────── */
export function StrategyCard({ s, active, onClick }: {
  s: Strategy; active?: boolean; onClick: () => void;
}) {
  return (
    <button
      onClick={onClick}
      aria-pressed={active}
      title={`${s.label}（${s.tagline}）`}
      className={`card-lift group flex items-start gap-3 rounded-2xl border p-3.5 text-left active:scale-[0.985] ${
        active
          ? "border-acc bg-accs/60 shadow-card"
          : "border-line bg-card shadow-card hover:border-acc/35"
      }`}
    >

      <span className={`mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-[11px] transition ${
        !active && s.source === "user"
          ? "bg-raise text-ink4 group-hover:bg-accs group-hover:text-acc"
          : active ? "bg-acc text-white shadow-xs" : "bg-accs text-acc group-hover:bg-acc group-hover:text-white"
      }`}>
        <Icon name={s.icon || "film"} size={17} />
      </span>
      <span className="min-w-0 flex-1">
        <span className="flex items-center gap-1.5 text-[14px] font-semibold tracking-[-0.01em] leading-5 text-ink">
          <span className="min-w-0 truncate">{s.label}</span>
          {s.skill && s.source === "user" && <Tag tone="default">用户上传</Tag>}
        </span>

        <span className="mt-0.5 block truncate text-[12px] leading-5 text-ink4">{s.tagline}</span>
      </span>
    </button>
  );
}

/* ── 风流动舞台单卡（流带 / 搜索网格共用）────────────────────────── */
function BreezeSkillCard({ s, active, ribbon, onClick }: {
  s: Strategy; active?: boolean; ribbon?: boolean; onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      title={`${s.label}${s.tagline ? ` — ${s.tagline}` : ""}`}
      className={`breeze-card group relative flex items-center gap-3 rounded-2xl border px-3.5 py-2.5 text-left backdrop-blur-md active:scale-[0.98] ${
        ribbon ? "w-[228px] shrink-0 sm:w-[248px]" : "w-full"
      } ${
        active
          ? "border-acc/55 bg-accs/85 shadow-[0_6px_22px_-6px_rgba(99,102,241,0.28)] ring-1 ring-acc/20"
          : "border-line bg-card/85 shadow-[0_2px_12px_-4px_rgba(15,23,42,0.06)] hover:border-acc/40 hover:bg-card hover:shadow-[0_10px_28px_-8px_rgba(99,102,241,0.20)]"
      }`}
    >
      <span className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-[11px] transition duration-200 ${
        active
          ? "bg-acc text-white shadow-xs"
          : s.source === "user"
            ? "bg-raise/90 text-ink3 group-hover:bg-accs group-hover:text-acc"
            : "bg-accs/90 text-acc group-hover:bg-acc group-hover:text-white"
      }`}>
        <Icon name={s.icon || "film"} size={17} />
      </span>
      <span className="min-w-0 flex-1">
        <span className="flex items-center gap-1.5 text-[13.5px] font-semibold leading-5 tracking-[-0.01em] text-ink">
          <span className="min-w-0 truncate">{s.label}</span>
          {s.source === "user" && <Tag tone="default">自定义</Tag>}
        </span>
        <span className="mt-0.5 block truncate text-[11.5px] leading-4 text-ink4">{s.tagline || s.skill.name}</span>
      </span>
    </button>
  );
}

/* ── 单条风流丝带：RAF 60fps 平滑位移 + 空气阻尼悬停停驻 + 触控板横向轻拂 ── */
function BreezeRibbonRow({ items, baseSpeed, phase, paused, calm, reducedMotion, activeName, onPick, onHover }: {
  items: Strategy[];
  baseSpeed: number;
  phase: number;
  paused: boolean;
  calm: boolean;
  reducedMotion: boolean;
  activeName?: string | null;
  onPick: (s: Strategy) => void;
  onHover: (inside: boolean) => void;
}) {
  const trackRef = useRef<HTMLDivElement | null>(null);
  const offsetRef = useRef(0);
  const phaseAppliedRef = useRef(false);
  const speedRef = useRef(baseSpeed);
  const targetSpeedRef = useRef(baseSpeed);

  /* 每个循环单元保证足够宽（>= 6 张卡），再双份首尾相接无缝循环 */
  const unit = useMemo(() => {
    if (!items.length) return [];
    const out: Strategy[] = [...items];
    while (out.length < 6) out.push(...items);
    return out;
  }, [items]);

  useEffect(() => {
    if (reducedMotion) targetSpeedRef.current = 0;
    else if (paused) targetSpeedRef.current = 0;
    else if (calm) targetSpeedRef.current = baseSpeed * 0.28;
    else targetSpeedRef.current = baseSpeed;
  }, [baseSpeed, paused, calm, reducedMotion]);

  useEffect(() => {
    const el = trackRef.current;
    if (!el || !unit.length) return;
    if (reducedMotion) {
      el.style.transform = "translate3d(0, 0, 0)";
      return;
    }

    let raf = 0;
    let last = performance.now();
    const tick = (now: number) => {
      const dt = Math.min(0.05, Math.max(0.001, (now - last) / 1000));
      last = now;

      const cycleW = el.scrollWidth / 2;
      if (cycleW > 0) {
        if (!phaseAppliedRef.current) {
          offsetRef.current = (phase * cycleW) % cycleW;
          phaseAppliedRef.current = true;
        }
        /* 空气阻尼平滑靠拢目标流速：tau = 110ms（停稳柔和、离开后如风渐起） */
        const alpha = 1 - Math.exp(-dt / 0.11);
        speedRef.current += (targetSpeedRef.current - speedRef.current) * alpha;
        if (Math.abs(speedRef.current) < 0.08 && targetSpeedRef.current === 0) {
          speedRef.current = 0;
        }
        if (speedRef.current !== 0) {
          offsetRef.current = (offsetRef.current + speedRef.current * dt) % cycleW;
          if (offsetRef.current < 0) offsetRef.current += cycleW;
        }
        el.style.transform = `translate3d(${-offsetRef.current.toFixed(2)}px, 0, 0)`;
      }
      raf = requestAnimationFrame(tick);
    };

    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [unit, phase, reducedMotion]);

  const onWheel = (e: React.WheelEvent<HTMLDivElement>) => {
    const el = trackRef.current;
    if (!el || reducedMotion) return;
    if (Math.abs(e.deltaX) > Math.abs(e.deltaY) && Math.abs(e.deltaX) > 0.5) {
      const cycleW = el.scrollWidth / 2;
      if (cycleW > 0) {
        offsetRef.current = (offsetRef.current + e.deltaX * 0.75) % cycleW;
        if (offsetRef.current < 0) offsetRef.current += cycleW;
        el.style.transform = `translate3d(${-offsetRef.current.toFixed(2)}px, 0, 0)`;
      }
    }
  };

  if (!unit.length) return null;

  return (
    <div
      className={`w-full py-0.5 ${reducedMotion ? "overflow-x-auto no-scrollbar" : "overflow-hidden"}`}
      onMouseEnter={() => onHover(true)}
      onMouseLeave={() => onHover(false)}
      onFocus={() => onHover(true)}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) onHover(false);
      }}
      onWheel={onWheel}
    >
      <div
        ref={trackRef}
        className="flex w-max items-stretch will-change-transform"
      >
        {[0, 1].map((dup) => (
          <div key={dup} className="flex shrink-0 items-stretch gap-3 pr-3" aria-hidden={dup === 1}>
            {unit.map((s, idx) => (
              <BreezeSkillCard
                key={`${dup}-${s.skill.name}-${idx}`}
                s={s}
                ribbon
                active={s.skill.name === activeName}
                onClick={() => onPick(s)}
              />
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}

/* ── 「新对话」技能风流动舞台：横向视差微风流动 + 悬停柔和停驻 + 磨砂搜索筛选 ── */
export function StrategyBreezeStage({ strategies, onPick, activeName }: {
  strategies: Strategy[]; onPick: (s: Strategy) => void; activeName?: string | null;
}) {
  const [q, setQ] = useState("");
  const [expanded, setExpanded] = useState(false);
  const [hoveredRow, setHoveredRow] = useState<number | null>(null);
  const [reducedMotion, setReducedMotion] = useState(() =>
    typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches,
  );

  useEffect(() => {
    const mq = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    if (!mq) return;
    const sync = () => setReducedMotion(mq.matches);
    sync();
    mq.addEventListener?.("change", sync);
    return () => mq.removeEventListener?.("change", sync);
  }, []);

  const ordered = useMemo(() => {
    const back = (s: Strategy) => (s.source === "user" ? 1 : 0);
    return [...strategies].sort((a, b) => back(a) - back(b));
  }, [strategies]);

  const trimmed = q.trim();
  const shown = useMemo(() => {
    if (!trimmed) return ordered;
    const k = trimmed.toLowerCase();
    return ordered.filter((s) =>
      (s.label || "").toLowerCase().includes(k) ||
      (s.tagline || "").toLowerCase().includes(k) ||
      s.skill.name.toLowerCase().includes(k));
  }, [trimmed, ordered]);

  /* 按技能数量分 1~3 条风带，相邻排错峰速度与相位营造空气流动层次 */
  const rows = useMemo(() => {
    const rowCount = ordered.length >= 12 ? 3 : ordered.length >= 6 ? 2 : 1;
    const buckets: Strategy[][] = Array.from({ length: rowCount }, () => []);
    ordered.forEach((s, i) => { buckets[i % rowCount].push(s); });
    return buckets.filter((b) => b.length > 0);
  }, [ordered]);

  if (!strategies.length) return null;

  const isGridMode = Boolean(trimmed) || expanded;
  const rowSpeeds = [27, 18.5, 23];
  const rowPhases = [0.02, 0.37, 0.68];

  return (
    <div className="space-y-3.5">
      {/* 顶部磨砂搜索与「浮光漫游 / 一览全部」切换条 */}
      <div className="mx-auto flex max-w-[680px] flex-wrap items-center gap-2">
        <div className="flex min-w-[200px] flex-1 items-center gap-2 rounded-full border border-line bg-card/80 px-3.5 py-1.5 shadow-[0_2px_10px_-3px_rgba(15,23,42,0.06)] backdrop-blur-md transition focus-within:border-acc/40 focus-within:bg-card focus-within:shadow-[0_4px_16px_-4px_rgba(99,102,241,0.18)]">
          <Icon name="search" size={14} className="shrink-0 text-ink4" />
          <input
            type="text"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder={`搜索 ${strategies.length} 项创作技能…`}
            aria-label="搜索生产技能"
            className="min-w-0 flex-1 bg-transparent text-[13px] leading-6 text-ink outline-none placeholder:text-ink4"
          />
          {q && (
            <button
              type="button"
              onClick={() => setQ("")}
              aria-label="清空技能搜索"
              className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-press text-ink3 transition hover:bg-line2 hover:text-ink"
            >
              <Icon name="close" size={11} />
            </button>
          )}
        </div>

        <button
          type="button"
          onClick={() => {
            if (trimmed) setQ("");
            else setExpanded((v) => !v);
          }}
          className={`inline-flex shrink-0 items-center gap-1.5 rounded-full border px-3 py-1.5 text-[12px] font-medium backdrop-blur-md transition active:scale-[0.97] ${
            isGridMode
              ? "border-acc/30 bg-accs/80 text-acc hover:bg-accs"
              : "border-line bg-card/80 text-ink3 shadow-xs hover:border-black/15 hover:bg-card hover:text-ink"
          }`}
        >
          <Icon name={isGridMode ? "sparkles" : "layers"} size={13} />
          <span>{trimmed ? `收起筛选 (${shown.length})` : expanded ? "浮光漫游" : `一览全部 (${ordered.length})`}</span>
        </button>
      </div>

      {!isGridMode ? (
        <div className="relative">
          <div
            className="breeze-stage-mask space-y-2.5 py-1"
            onMouseLeave={() => setHoveredRow(null)}
          >
            {rows.map((items, idx) => (
              <BreezeRibbonRow
                key={idx}
                items={items}
                baseSpeed={rowSpeeds[idx % rowSpeeds.length]}
                phase={rowPhases[idx % rowPhases.length]}
                paused={hoveredRow === idx}
                calm={hoveredRow !== null && hoveredRow !== idx}
                reducedMotion={reducedMotion}
                activeName={activeName}
                onPick={onPick}
                onHover={(inside) => setHoveredRow(inside ? idx : (cur) => (cur === idx ? null : cur))}
              />
            ))}
          </div>
        </div>
      ) : (
        <div className="mx-auto max-w-[960px]">
          {shown.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-line bg-card/55 py-8 text-center">
              <div className="text-[13px] text-ink3">没有找到与「{trimmed}」匹配的技能</div>
              <button
                type="button"
                onClick={() => setQ("")}
                className="mt-2.5 inline-flex items-center gap-1 rounded-full bg-accs px-3 py-1 text-[12px] font-medium text-acc transition hover:bg-acc hover:text-white"
              >
                <Icon name="close" size={11} />
                <span>清空筛选，回到漫游视图</span>
              </button>
            </div>
          ) : (
            <div className="stagger-grid grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
              {shown.map((s) => (
                <BreezeSkillCard key={s.skill.name} s={s} active={s.skill.name === activeName} onClick={() => onPick(s)} />
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

/* 技能多时的清单网格：响应式多列（md 2 列 / xl 3 列）+ 超过 6 个出搜索框。
   「+」菜单选择弹层复用。 */
export function StrategyGrid({ strategies, onPick, activeName }: {
  strategies: Strategy[]; onPick: (s: Strategy) => void; activeName?: string | null;
}) {
  const [q, setQ] = useState("");


  const ordered = useMemo(() => {
    const back = (s: Strategy) => (s.source === "user" ? 1 : 0);
    return [...strategies].sort((a, b) => back(a) - back(b));
  }, [strategies]);
  const shown = useMemo(() => {
    const k = q.trim().toLowerCase();
    if (!k) return ordered;
    return ordered.filter((s) =>
      (s.label || "").toLowerCase().includes(k) ||
      (s.tagline || "").toLowerCase().includes(k) ||
      s.skill.name.toLowerCase().includes(k));
  }, [q, ordered]);
  if (!strategies.length) return null;
  return (
    <div>
      {strategies.length > 6 && (
        <SearchInput value={q} onChange={setQ} placeholder="搜索技能名 / 描述…" className="mb-2.5" />
      )}
      {shown.length === 0 ? (
        <div className="py-6 text-center text-[13px] text-ink4">没有匹配的技能</div>
      ) : (
        <div className="stagger-grid grid gap-2 max-md:grid-cols-1 md:grid-cols-2 xl:grid-cols-3">
          {shown.map((s) => (
            <StrategyCard key={s.skill.name} s={s} active={s.skill.name === activeName} onClick={() => onPick(s)} />
          ))}
        </div>
      )}
    </div>
  );
}

/* ── 样本选择器（type=sample 字段；单选，值=样本名）────────────────── */
export function SamplePick({ current, onPick, onClose }: {
  current: string; onPick: (name: string) => void; onClose: () => void;
}) {
  const [list, setList] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState("");
  const [q, setQ] = useState("");
  useEffect(() => {
    let alive = true;
    api<any[]>("/api/samples").then((d) => { if (alive) setList(Array.isArray(d) ? d : []); })
      .catch(() => { if (alive) setErr("样本列表加载失败"); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, []);
  const filtered = list.filter((s) => !q || [s.id, s.note, s.title, ...(s.tags || [])].join(" ").includes(q));
  return (
    <Modal title="选择参考样本" subtitle="样本库（samples/canvases/）里选一条作为参考对象" onClose={onClose} wide
      footer={<Button variant="secondary" onClick={onClose}>完成</Button>}>
      <div className="pt-1">
        <SearchInput value={q} onChange={setQ} placeholder="搜索样本号 / 备注 / 标签" className="mb-3" />
        {loading && <div className="flex items-center gap-2 py-6 text-[13px] text-ink4"><Spinner size={14} />加载样本库…</div>}
        {err && <div className="py-4 text-[13px] text-badd">{err}</div>}
        {!loading && !err && filtered.length === 0 && <div className="py-6 text-center text-[13px] text-ink4">没有匹配的样本</div>}
        <div className="grid max-h-[52vh] grid-cols-3 gap-2 overflow-auto max-md:grid-cols-2">
          {filtered.map((s) => {
            const sel = s.id === current;
            return (
              <button key={s.id} onClick={() => { onPick(s.id); onClose(); }} aria-pressed={sel}
                className={`rounded-lg border p-2.5 text-left transition ${sel ? "border-acc bg-accs/50" : "border-line bg-card hover:border-acc/50"}`}>
                <div className="flex items-center gap-1.5 text-[13px] text-ink">
                  <span className="min-w-0 flex-1 truncate">{s.note || s.title || s.id}</span>
                  {sel && <Icon name="check" size={14} className="shrink-0 text-acc" />}
                </div>
                <div className="mt-0.5 truncate text-[11px] text-ink4">
                  {[s.id, ...(s.tags || [])].join(" · ")}
                </div>
              </button>
            );
          })}
        </div>
      </div>
    </Modal>
  );
}

/* ── 人设选择器（type=persona 字段；多选，值=NP编号数组）────────────── */
export function PersonaPick({ current, onPick, onClose }: {
  current: string[]; onPick: (ids: string[]) => void; onClose: () => void;
}) {
  const [list, setList] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState("");
  const [sel, setSel] = useState<string[]>(current);
  useEffect(() => {
    let alive = true;
    fetchAllPersonas<any>("status=active").then((d) => { if (alive) setList(d); })
      .catch(() => { if (alive) setErr("人设列表加载失败"); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, []);
  const toggle = (id: string) =>
    setSel((cur) => (cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id]));
  return (
    <Modal title="选人设（可多选）" subtitle="一人一档、两张参考图，勾完点确定" onClose={onClose} wide
      footer={<>
        <Button variant="secondary" onClick={onClose}>取消</Button>
        <Button variant="primary" icon="check" onClick={() => { onPick(sel); onClose(); }}>确定（{sel.length}）</Button>
      </>}>
      <div className="pt-1">
        {loading && <div className="flex items-center gap-2 py-6 text-[13px] text-ink4"><Spinner size={14} />加载人设库…</div>}
        {err && <div className="py-4 text-[13px] text-badd">{err}</div>}
        {!loading && !err && (
          <div className="grid max-h-[52vh] grid-cols-6 gap-1.5 overflow-auto max-md:grid-cols-4">
            {list.map((p) => {
              const on = sel.includes(p.id);
              return (
                <button key={p.id} onClick={() => toggle(p.id)} aria-pressed={on}
                  className={`rounded-lg border p-1.5 text-left transition ${on ? "border-acc bg-accs/50" : "border-line bg-card hover:border-acc/50"}`}>
                  {p.images?.full_scene && (
                    <div className="mb-1 overflow-hidden rounded-md bg-raise">
                      <img src={posterUrl(p.images.full_scene, 320)} alt="" loading="lazy" decoding="async" className="aspect-square w-full object-cover" />
                    </div>
                  )}
                  <div className="flex items-center gap-1 text-[11px] text-ink">
                    <span className="font-mono text-[12px]">{p.id}</span>
                    <span className="min-w-0 flex-1 truncate">{p.name}</span>
                    {on && <Icon name="check" size={12} className="shrink-0 text-acc" />}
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

/* ── 单个表单字段（按 schema.type 渲染）─────────────────────────────── */
export function FieldControl({ f, value, onChange, onOpenSample, onOpenPersona }: {
  f: SchemaField; value: any; onChange: (v: any) => void;
  onOpenSample: () => void; onOpenPersona: () => void;
}) {
  switch (f.type) {
    case "text":
      return (
        <input value={typeof value === "string" ? value : ""}
          onChange={(e) => onChange(e.target.value)}
          placeholder={f.placeholder || ""}
          className="h-8 w-full rounded-[10px] border border-transparent bg-raise px-2.5 text-[13px] text-ink outline-none transition placeholder:text-ink4 hover:bg-press focus:border-acc/50 focus:bg-card focus:shadow-[0_0_0_3px_rgba(0,122,255,0.12)] max-md:h-9 max-md:text-[16px]" />
      );
    case "textarea":
      return (
        <textarea value={typeof value === "string" ? value : ""}
          onChange={(e) => onChange(e.target.value)}
          placeholder={f.placeholder || ""} rows={2}
          className="w-full resize-none rounded-[10px] border border-transparent bg-raise px-2.5 py-1.5 text-[13px] text-ink outline-none transition placeholder:text-ink4 hover:bg-press focus:border-acc/50 focus:bg-card focus:shadow-[0_0_0_3px_rgba(0,122,255,0.12)] max-md:text-[16px]" />
      );
    case "select": {
      const opts = f.options || [];
      if (f.chips || opts.length <= 4) {
        return (
          <div className="flex flex-wrap gap-1.5">
            {opts.map((o) => {
              const on = String(value ?? "") === o.value;
              return (
                <button key={o.value} type="button" onClick={() => onChange(on ? "" : o.value)} aria-pressed={on}
                  title={o.label + (on ? "（再点一下取消，回到 Agent 定）" : "")}
                  className={`rounded-full border px-3 py-1.5 text-[12px] leading-none transition active:scale-[0.97] ${
                    on ? "border-acc/40 bg-accs font-semibold text-accd" : "border-line bg-card text-ink3 hover:bg-raise"
                  }`}>
                  {o.label}
                </button>
              );
            })}
          </div>
        );
      }
      return (
        <select value={String(value ?? "")} onChange={(e) => onChange(e.target.value)}
          className="h-8 w-full cursor-pointer rounded-[10px] border border-transparent bg-raise pl-2.5 text-[13px] text-ink outline-none transition hover:bg-press focus:border-acc/50 focus:bg-card max-md:h-9 max-md:text-[16px]">
          {String(value ?? "") === "" && !opts.some((o) => o.value === "") && (
            <option value="" disabled>未选（留空 = Agent 定）</option>
          )}
          {opts.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
        </select>
      );
    }
    case "checkbox":
      return (
        <button type="button" onClick={() => onChange(!value)} aria-pressed={!!value}
          className={`flex items-center gap-2 rounded-[10px] border px-2.5 py-1.5 text-[13px] transition ${
            value ? "border-acc/40 bg-accs/50 font-medium text-accd" : "border-line bg-card text-ink3 hover:bg-raise"
          }`}>
          <span className={`flex h-4 w-4 shrink-0 items-center justify-center rounded border ${value ? "border-acc bg-acc text-white" : "border-line2"}`}>
            {value && <Icon name="check" size={11} />}
          </span>
          <span>{f.label}</span>
        </button>
      );
    case "sample": {
      const v = typeof value === "string" ? value : "";
      return (
        <button type="button" onClick={onOpenSample}
          className={`flex h-8 w-full items-center gap-1.5 rounded-[10px] border px-2.5 text-[13px] transition ${v ? "border-acc/40 bg-accs/50 font-medium text-accd" : "border-transparent bg-raise text-ink4 hover:bg-press"}`}>
          <Icon name="film" size={13} className="shrink-0" />
          <span className="min-w-0 flex-1 truncate text-left">{v || "从样本库选择…"}</span>
          {v && <span className="shrink-0 text-[11px]">重选</span>}
        </button>
      );
    }
    case "persona": {
      const ids = Array.isArray(value) ? value : [];
      return (
        <button type="button" onClick={onOpenPersona}
          className={`flex h-8 w-full items-center gap-1.5 rounded-[10px] border px-2.5 text-[13px] transition ${ids.length ? "border-acc/40 bg-accs/50 font-medium text-accd" : "border-transparent bg-raise text-ink4 hover:bg-press"}`}>
          <Icon name="user" size={13} className="shrink-0" />
          <span className="min-w-0 flex-1 truncate text-left">
            {ids.length ? ids.join(", ") : "从人设库选择（可多选）…"}
          </span>
          {ids.length > 0 && <span className="shrink-0 rounded-full bg-acc px-1.5 text-[10px] font-semibold leading-4 text-white">{ids.length}</span>}
        </button>
      );
    }
    default:
      return null;
  }
}


export function StrategyForm({ strategy, values, onChange, input: _input, inSync, everSynced, onForceSync,
  onClose, busy, missing, collapsed, onToggleCollapsed }: {
  strategy: Strategy; values: Values; onChange: (key: string, v: any) => void;
  input: string; inSync: boolean; everSynced: boolean; onForceSync: () => void;
  onClose: () => void; busy: boolean; missing: SchemaField[];
  collapsed: boolean; onToggleCollapsed: () => void;
}) {
  const [picker, setPicker] = useState<{ kind: "sample" | "persona"; key: string } | null>(null);

  const fields = useMemo(
    () => strategy.schema.filter((f) => fieldVisible(f, values)),
    [strategy, values]
  );

  return (
    <div data-strat-panel className="mb-2 overflow-hidden rounded-2xl border border-line bg-card shadow-lift">

      <div className="flex items-center gap-2 border-b border-line/80 bg-raise/40 px-3.5 py-2.5">
        <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-[7px] bg-acc text-white shadow-xs">
          <Icon name={strategy.icon || "film"} size={13} />
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex items-center gap-1.5 text-[13.5px] font-semibold tracking-[-0.01em] leading-5 text-ink">
            <span className="truncate">{strategy.label}</span>
            {strategy.skill && <span className="hidden truncate font-mono text-[11px] font-normal text-ink4 md:inline">{strategy.skill.name}</span>}
          </span>
        </span>
        <span className={`shrink-0 text-[11px] font-medium leading-4 ${inSync ? "text-okd" : "text-warnd"}`}>
          {inSync ? "已同步输入框" : everSynced ? "输入框已改动，点右下同步" : "未同步——填完点右下「同步到输入框」"}
        </span>
        <button onClick={onToggleCollapsed} aria-label={collapsed ? "展开配置" : "收起配置"} title={collapsed ? "展开配置" : "收起配置"}
          className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-ink4 transition hover:bg-press hover:text-ink2">
          <Icon name="chevron" size={14} className={`transition-transform ${collapsed ? "rotate-[-90deg]" : ""}`} />
        </button>
        <button onClick={onClose} aria-label="关闭策略面板（输入框已同步的提示词保留）" title="关闭（保留输入框里的提示词）"
          className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-ink4 transition hover:bg-press hover:text-bad">
          <Icon name="close" size={14} />
        </button>
      </div>

      {!collapsed && (
        <>
          <div className="max-h-[38vh] overflow-auto px-3.5 py-3.5">
            <div className="grid gap-x-3.5 gap-y-3 max-md:grid-cols-1 md:grid-cols-2">
              {fields.map((f) => (
                <div key={f.key} className={f.type === "textarea" || f.type === "select" ? "md:col-span-2" : ""}>

                  <div className="mb-1 flex flex-wrap items-baseline gap-x-2 text-[12px] leading-4">
                    <span className="shrink-0 font-medium text-ink2">
                      {f.label}{f.required && <span className="text-bad"> *</span>}
                    </span>
                    {f.help && f.type !== "checkbox" && (
                      <span className="min-w-0 text-[11px] leading-4 text-ink4">{f.help}</span>
                    )}
                  </div>
                  {f.type !== "checkbox" && (
                    <FieldControl f={f} value={values[f.key]}
                      onChange={(v) => onChange(f.key, v)}
                      onOpenSample={() => setPicker({ kind: "sample", key: f.key })}
                      onOpenPersona={() => setPicker({ kind: "persona", key: f.key })} />
                  )}
                  {f.type === "checkbox" && (
                    <FieldControl f={f} value={values[f.key]}
                      onChange={(v) => onChange(f.key, v)}
                      onOpenSample={() => {}} onOpenPersona={() => {}} />
                  )}
                </div>
              ))}
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 border-t border-line/80 bg-raise/35 px-3.5 py-2.5">
            <span className="min-w-0 flex-1 text-[11px] leading-4 text-ink4">
              {missing.length > 0
                ? <span className="font-medium text-warnd">还有必填项没填：{missing.map((f) => f.label).join("、")}</span>
                : everSynced
                  ? "改选项会实时更新输入框里的提示词；你手改过输入框就不覆盖（点右下「同步到输入框」强制）"
                  : "选项不会自动填入输入框；填好后点右下「同步到输入框」，提示词进下方输入框，发送用它"}
            </span>
            <button onClick={onForceSync} disabled={busy || inSync}
              aria-label="同步到输入框" title="用当前选项重新生成的提示词覆盖输入框（你手改过的内容会被覆盖）；发送用下方输入框的发送钮"
              className="flex h-7 shrink-0 items-center gap-1 rounded-full bg-acc px-3 text-[12px] font-medium leading-none text-white shadow-xs transition hover:bg-accd active:scale-[0.97] disabled:pointer-events-none disabled:opacity-45">
              <Icon name="arrow-down" size={13} />
              同步到输入框
            </button>
          </div>
        </>
      )}

      {picker?.kind === "sample" && (
        <SamplePick current={typeof values[picker.key] === "string" ? values[picker.key] : ""}
          onPick={(name) => onChange(picker.key, name)} onClose={() => setPicker(null)} />
      )}
      {picker?.kind === "persona" && (
        <PersonaPick current={Array.isArray(values[picker.key]) ? values[picker.key] : []}
          onPick={(ids) => onChange(picker.key, ids)} onClose={() => setPicker(null)} />
      )}
    </div>
  );
}

/* 供 ChatView 判断必填 */
export { fieldFilled };
