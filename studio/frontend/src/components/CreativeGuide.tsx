import { useEffect, useRef, useState } from "react";
import { buildGuideDraft, emptyAnswers, guideGoals, guideMissing, guideStyles, guideValues, matchGuide,
  type GuideAnswers, type GuideDraft, type GuideProgress, type GuideRecommendation, type GuideResult } from "@/lib/creativeGuide";
import { fieldVisible, type Values } from "@/lib/strategies";
import { Button, Icon, IconButton, Spinner } from "./ui";

const inputClass = "w-full rounded-[10px] border border-line bg-bg px-3 py-2.5 text-[14px] text-ink outline-none transition placeholder:text-ink4 focus:border-acc/50 focus:ring-2 focus:ring-acc/10 max-md:text-[16px]";
const optionClass = "card-lift flex min-h-16 items-center gap-3 rounded-2xl border p-3.5 text-left transition focus-visible:outline-2 focus-visible:outline-acc";

export function CreativeGuideEntry({ onStart, disabled }: { onStart: () => void; disabled?: boolean }) {
  return (
    <div className="mx-auto mb-5 flex max-w-[680px] flex-wrap items-center gap-3 rounded-2xl border border-acc/15 bg-card p-4 shadow-card sm:p-5">
      <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-accs text-acc"><Icon name="sparkles" size={22} /></span>
      <div className="min-w-[180px] flex-1 text-left">
        <h3 className="text-[16px] font-semibold text-ink">还没想好？一起找个方向</h3>
        <p className="mt-1 text-[13px] leading-5 text-ink3">回答几个小问题，帮你选方案、整理创作需求。</p>
      </div>
      <Button onClick={onStart} disabled={disabled} variant="primary" className="max-sm:w-full">帮我找方向<Icon name="arrow-up" size={14} /></Button>
    </div>
  );
}

function GuideSearchProgress({ progress }: { progress: GuideProgress }) {
  const [elapsed, setElapsed] = useState(0);
  const viewport = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    const start = Date.now();
    const timer = window.setInterval(() => setElapsed(Math.floor((Date.now() - start) / 1000)), 1000);
    return () => window.clearInterval(timer);
  }, []);
  useEffect(() => {
    const box = viewport.current, text = content.current;
    if (!box || !text) return;
    let animation: Animation | undefined;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
    function animate() {
      animation?.cancel();
      const distance = text!.scrollWidth - box!.clientWidth;
      if (distance <= 0 || reduced.matches) return;
      const duration = Math.max(6000, distance / 35 * 1000 + 2500);
      animation = text!.animate([
        { transform: "translateX(0)", offset: 0 },
        { transform: "translateX(0)", offset: 0.15 },
        { transform: `translateX(-${distance}px)`, offset: 0.85 },
        { transform: `translateX(-${distance}px)`, offset: 1 },
      ], { duration, iterations: Infinity, direction: "alternate", easing: "linear" });
    }
    const observer = new ResizeObserver(animate);
    observer.observe(box); observer.observe(text);
    reduced.addEventListener("change", animate);
    animate();
    return () => { observer.disconnect(); animation?.cancel(); reduced.removeEventListener("change", animate); };
  }, [progress.message]);
  return <div data-testid="guide-search-progress" data-stage={progress.stage} className="mt-3 flex h-5 min-w-0 items-center gap-2 text-[12px] text-ink3">
    <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-acc" aria-hidden="true" />
    <div ref={viewport} className="relative min-w-0 flex-1 overflow-hidden whitespace-nowrap" title={progress.message}>
      <span ref={content} className="inline-block w-max" aria-hidden="true">{progress.message}</span>
      <span className="sr-only" role="status" aria-live="polite">{progress.message}</span>
    </div>
    <span data-testid="guide-search-elapsed" className="shrink-0 tabular-nums text-ink4">已等待 {elapsed} 秒</span>
  </div>;
}

export default function CreativeGuide({ model, disabledSkills, materialNames, onClose, onApply }: {
  model: string; disabledSkills: string[]; materialNames: string[];
  onClose: () => void; onApply: (draft: GuideDraft) => Promise<boolean>;
}) {
  const [answers, setAnswers] = useState<GuideAnswers>(emptyAnswers);
  const [step, setStep] = useState(0);
  const [result, setResult] = useState<GuideResult | null>(null);
  const [selected, setSelected] = useState<GuideRecommendation | null>(null);
  const [values, setValues] = useState<Values>({});
  const [loading, setLoading] = useState(false);
  const [progress, setProgress] = useState<GuideProgress>({ stage: "connect", message: "正在连接方案匹配服务…" });
  const [error, setError] = useState("");
  const [applying, setApplying] = useState(false);
  const [showAlternatives, setShowAlternatives] = useState(false);
  const request = useRef<AbortController | null>(null);
  const generation = useRef(0);
  const heading = useRef<HTMLHeadingElement | null>(null);
  const section = useRef<HTMLElement | null>(null);
  const applied = useRef(false);
  useEffect(() => () => { generation.current++; request.current?.abort(); }, []);
  useEffect(() => {
    heading.current?.focus({ preventScroll: true });
    section.current?.scrollIntoView({ block: "start", behavior: "instant" });
  }, [step, selected, result, loading]);

  function update(key: keyof GuideAnswers, value: string) {
    setAnswers((cur) => ({ ...cur, [key]: value }));
  }
  function adjust() {
    generation.current++;
    request.current?.abort();
    setLoading(false); setResult(null); setSelected(null); setError(""); setStep(0);
  }
  async function match() {
    const id = ++generation.current;
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setLoading(true); setError(""); setResult(null); setSelected(null); setShowAlternatives(false);
    setProgress({ stage: "connect", message: "正在连接方案匹配服务…" });
    const timer = window.setTimeout(() => controller.abort(), 165_000);
    try {
      const data = await matchGuide({ answers,
        material_names: materialNames.slice(0, 20).map((s) => s.slice(0, 200)), model, disabled_skills: disabledSkills,
      }, controller.signal, (event) => { if (id === generation.current) setProgress(event); });
      if (id === generation.current) setResult(data);
    } catch (err: any) {
      if (id === generation.current) setError(controller.signal.aborted
        ? "这次匹配等待较久，回答已保留。可以重试，或先把需求整理到输入框。"
        : String(err?.message || "暂时无法匹配方案，请重试。"));
    } finally {
      window.clearTimeout(timer);
      if (id === generation.current) setLoading(false);
    }
  }
  async function apply() {
    if (applied.current) return;
    applied.current = true;
    setApplying(true);
    const materials = materialNames.length ? `\n已在输入框上传：${materialNames.join("、")}` : "";
    try {
      if (!await onApply(buildGuideDraft({ ...answers, constraints: answers.constraints + materials }, selected || undefined, values))) {
        applied.current = false;
      }
    } finally { applied.current = false; setApplying(false); }
  }
  function pick(rec: GuideRecommendation) { setSelected(rec); setValues(guideValues(rec)); }
  const title = selected ? "把想法整理成一份创作需求" : result ? "为你找到这些创作方向" : loading ? "正在为你匹配创作方案" : [
    "你想用这个视频做什么？", answers.goal.includes("推广") ? "你想推广什么？" : "你想围绕什么内容做？",
    "希望观众看完有什么感受？", "主要给谁看？有什么需要避开的？",
  ][step];
  const preview = buildGuideDraft(answers, selected || undefined, values);
  const steps = ["创作目的", "内容主题", "表达方式", "观众与限制"];
  const ready = step === 0 ? !!answers.goal.trim() : step === 1 ? !!answers.subject.trim() : step === 2 ? !!answers.style.trim() : true;

  function renderRec(rec: GuideRecommendation, index: number) {
    return (
      <div key={rec.strategy.skill.name} className={`rounded-2xl border bg-card p-4 ${index === 0 ? "border-acc/30" : "border-line"}`}>
        <div className="mb-2 flex flex-wrap items-center gap-2">
          <span className={`rounded-full px-2 py-0.5 text-[11px] ${index === 0 ? "bg-accs text-acc" : "bg-raise text-ink3"}`}>{index === 0 ? "主推荐" : "备选方向"}</span>
          <span className="text-[11px] text-ink4">采用方案：{rec.strategy.label}</span>
        </div>
        <h4 className="text-[16px] font-semibold text-ink">{rec.title}</h4>
        <p className="mt-2 whitespace-pre-wrap text-[14px] leading-6 text-ink2">{rec.concept}</p>
        <p className="mt-3 text-[13px] leading-5 text-ink3"><span className="font-medium text-ink2">为什么适合你：</span>{rec.reason}</p>
        {rec.needs.length > 0 && <p className="mt-2 text-[12px] leading-5 text-ink3">制作前需确认：{rec.needs.join("；")}</p>}
        <Button className="mt-4" variant={index === 0 ? "primary" : "secondary"} onClick={() => pick(rec)}>用这个方向</Button>
      </div>
    );
  }

  return (
    <section ref={section} data-testid="creative-guide" aria-label="创作向导" className="mx-auto max-w-[760px] scroll-mt-4 rounded-2xl border border-line bg-card p-4 shadow-card sm:p-6">
      <div className="mb-5 flex items-center justify-between gap-2">
        <span className="flex items-center gap-2 text-[13px] font-semibold text-acc"><Icon name="sparkles" size={17} />帮我找创作方向</span>
        <IconButton icon="close" label="退出创作向导" onClick={onClose} />
      </div>
      {!result && !selected && !loading && <ol className="mb-5 grid grid-cols-4 gap-2" aria-label="引导进度">
        {steps.map((label, index) => <li key={label} aria-current={index === step ? "step" : undefined} className={`border-t-2 pt-2 text-[11px] sm:text-[12px] ${index <= step ? "border-acc text-acc" : "border-line text-ink4"}`}>{index + 1}. {label}</li>)}
      </ol>}
      <h3 ref={heading} tabIndex={-1} className="text-[20px] font-semibold tracking-[-0.02em] text-ink outline-none">{title}</h3>
      <p className="mt-2 text-[13px] leading-5 text-ink3">{selected ? "下面是需求草稿，放入输入框后还可以修改。不会自动发送或生成视频。" : "不需要了解技能名称。我们先明确想法，再找到合适的创作方式。"}</p>

      {loading ? <div className="my-8 flex items-start gap-3 rounded-2xl bg-bg p-5"><span className="mt-0.5 shrink-0"><Spinner size={22} /></span><div className="min-w-0 flex-1"><div className="text-[14px] text-ink2">正在理解你的回答，并核对技能的适用条件…</div><div className="mt-1 text-[12px] text-ink4">只匹配方案，不会生成素材。你的回答会保留。</div><GuideSearchProgress progress={progress} /></div></div> : selected ? (
        <div className="mt-5 space-y-4">
          <div className="rounded-2xl bg-accs p-3.5 text-[13px] text-acc"><span className="font-semibold">采用方案：{selected.strategy.label}</span><p className="mt-1 leading-5">{selected.title}</p></div>
          {selected.strategy.schema.some((f) => f.required && fieldVisible(f, values) && !["persona", "sample"].includes(f.type)) && (
            <div className="space-y-3 rounded-2xl border border-line p-4">
              <p className="text-[13px] font-semibold text-ink2">补充方案需要的信息<span className="ml-2 text-[12px] font-normal text-ink4">不知道的可以留空，制作前再确认</span></p>
              {selected.strategy.schema.filter((f) => f.required && fieldVisible(f, values) && !["persona", "sample"].includes(f.type)).map((f) => (
                <label key={f.key} className="block text-[13px] text-ink2"><span className="mb-1.5 block">{f.label}</span>
                  {f.type === "select" ? <select className={inputClass} value={String(values[f.key] ?? "")} onChange={(e) => setValues((v) => ({ ...v, [f.key]: e.target.value }))}><option value="">还没确定</option>{f.options?.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>
                  : f.type === "checkbox" ? <input type="checkbox" checked={!!values[f.key]} onChange={(e) => setValues((v) => ({ ...v, [f.key]: e.target.checked }))} />
                  : <textarea className={inputClass} rows={2} maxLength={2000} value={String(values[f.key] ?? "")} placeholder={f.placeholder || "可以先留空"} onChange={(e) => setValues((v) => ({ ...v, [f.key]: e.target.value }))} />}
                </label>
              ))}
            </div>
          )}
          {guideMissing(selected, values).length > 0 && <p className="text-[12px] leading-5 text-ink3">仍需确认：{guideMissing(selected, values).join("、")}。会写进需求，请助手先补充信息再制作。</p>}
          <div className="rounded-2xl border border-line bg-bg p-4"><div className="mb-2 text-[12px] font-semibold text-ink3">创作需求预览</div><p data-testid="guide-draft-preview" className="whitespace-pre-wrap break-words text-[14px] leading-6 text-ink2">{preview.text}</p></div>
          <div className="flex flex-wrap gap-2"><Button variant="primary" disabled={applying} onClick={apply}>{applying ? <Spinner size={14} /> : null}整理到输入框</Button><Button variant="secondary" disabled={applying} onClick={() => setSelected(null)}>换个方案</Button><Button variant="ghost" disabled={applying} onClick={adjust}>调整我的想法</Button></div>
        </div>
      ) : result ? (
        <div className="mt-5 space-y-3">
          {result.recommendations.length ? <>{renderRec(result.recommendations[0], 0)}
            {result.recommendations.length > 1 && <Button variant="ghost" onClick={() => setShowAlternatives((v) => !v)}>{showAlternatives ? "收起其他方向" : `看看其他方向（${result.recommendations.length - 1}）`}</Button>}
            {showAlternatives && result.recommendations.slice(1).map((rec, i) => renderRec(rec, i + 1))}
          </> : <div className="rounded-2xl border border-dashed border-line p-5"><p className="text-[14px] font-medium text-ink2">暂时没有足够匹配的现成方案</p><p className="mt-2 text-[13px] leading-6 text-ink3">{result.note}</p><Button className="mt-3" variant="secondary" disabled={applying} onClick={apply}>先把需求整理到输入框</Button></div>}
          <Button variant="ghost" onClick={adjust}>调整我的想法</Button>
        </div>
      ) : (
        <div className="mt-5 space-y-4">
          {step === 0 && <><div className="grid gap-2.5 sm:grid-cols-2">{guideGoals.map((o) => <button type="button" key={o.label} aria-pressed={answers.goal === o.label} className={`${optionClass} ${answers.goal === o.label ? "border-acc/40 bg-accs" : "border-line bg-card hover:border-acc/30"}`} onClick={() => update("goal", o.label)}><Icon name={o.icon} size={20} className="shrink-0 text-acc" /><span><span className="block text-[14px] font-medium text-ink">{o.label}</span><span className="mt-1 block text-[12px] leading-5 text-ink3">{o.hint}</span></span></button>)}</div><input aria-label="其他创作目的" className={inputClass} placeholder="或者自己说：我想用视频做什么…" value={guideGoals.some((o) => o.label === answers.goal) ? "" : answers.goal} maxLength={200} onChange={(e) => update("goal", e.target.value)} /></>}
          {step === 1 && <><textarea aria-label="内容主题" className={inputClass} rows={3} value={answers.subject} maxLength={2000} onChange={(e) => update("subject", e.target.value)} placeholder={answers.goal.includes("推广") ? "例如：一款给上班族喝的咖啡。也可以贴商品链接。" : "例如：猫咪的日常、旅行见闻，或者想讲清楚的一个问题。"} /><div className="flex flex-wrap gap-2">{(answers.goal.includes("试试") ? ["宠物的有趣日常", "一个意想不到的小故事", "城市与旅行", "还没想好主题，先推荐方向"] : ["还没有具体内容，先推荐方向"]).map((v) => <Button key={v} variant="secondary" size="sm" onClick={() => update("subject", v)}>{v}</Button>)}</div><p className="text-[12px] leading-5 text-ink4">商品图或参考素材可在下方输入框上传，已有附件会保留。</p></>}
          {step === 2 && <><div className="grid gap-2.5 sm:grid-cols-2">{guideStyles.map((o) => <button type="button" key={o.label} aria-pressed={answers.style === o.label} className={`${optionClass} ${answers.style === o.label ? "border-acc/40 bg-accs" : "border-line bg-card hover:border-acc/30"}`} onClick={() => update("style", o.label)}><span><span className="block text-[14px] font-medium text-ink">{o.label}</span><span className="mt-1 block text-[12px] leading-5 text-ink3">{o.hint}</span></span></button>)}</div><input aria-label="其他表达方式" className={inputClass} placeholder="或者描述你喜欢的感觉…" value={guideStyles.some((o) => o.label === answers.style) ? "" : answers.style} maxLength={1000} onChange={(e) => update("style", e.target.value)} /></>}
          {step === 3 && <><label className="block text-[13px] text-ink2">希望给谁看？<input aria-label="目标观众" className={`${inputClass} mt-1.5`} value={answers.audience} maxLength={1000} onChange={(e) => update("audience", e.target.value)} placeholder="例如：年轻上班族、宝妈、长辈。没想好可以留空。" /></label><label className="block text-[13px] text-ink2">已有素材、不能出现的内容或其他要求<textarea aria-label="已有素材与限制" className={`${inputClass} mt-1.5`} rows={3} value={answers.constraints} maxLength={2000} onChange={(e) => update("constraints", e.target.value)} placeholder="例如：只有商品图，不想出现人物，不要口播。没有特别要求可以留空。" /></label>{materialNames.length > 0 && <p className="text-[12px] text-ink3">已上传：{materialNames.join("、")}</p>}</>}
          {error && <div role="alert" className="rounded-2xl bg-bads p-3.5 text-[13px] leading-5 text-badd">{error}</div>}
          <div className="flex flex-wrap items-center gap-2 border-t border-line pt-4">
            {step > 0 && <Button variant="secondary" onClick={() => { setError(""); setStep((s) => s - 1); }}>上一步</Button>}
            <Button variant="primary" disabled={!ready} onClick={() => step < 3 ? setStep((s) => s + 1) : match()}>{step === 3 ? error ? "重新匹配方案" : "帮我匹配方案" : "下一步"}</Button>
            {step === 3 && error && <Button variant="ghost" disabled={applying} onClick={apply}>先整理需求</Button>}
            <span className="ml-auto text-[11px] text-ink4">只整理需求，不会开始制作</span>
          </div>
        </div>
      )}
      {loading && <Button variant="ghost" onClick={adjust}>返回修改想法</Button>}
    </section>
  );
}
