import { useCallback, useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Button, Icon } from "./ui";
import type { SampleButtonState } from "@/lib/useSampleAdoption";
import { validSkillName } from "@/lib/sampleSkill";

export default function SampleAdoptionMenu({ job, state = "checking", canOrganize, onConfirm }: {
  job: string; state?: SampleButtonState; canOrganize: boolean;
  onConfirm: (organize: boolean, name: string) => Promise<boolean>;
}) {
  const [open, setOpen] = useState(false);
  const [organize, setOrganize] = useState(false);
  const [name, setName] = useState("");
  const [working, setWorking] = useState(false);
  const [error, setError] = useState("");
  const box = useRef<HTMLDivElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const id = useId();
  const [pos, setPos] = useState<{ top: number; left: number; width: number } | null>(null);
  const done = state === "done";
  const blocked = working || ["checking", "busy", "unavailable"].includes(state);
  const place = useCallback(() => {
    if (!box.current || !panel.current) return;
    const r = box.current.getBoundingClientRect();
    const vv = window.visualViewport;
    const width = Math.min(328, (vv?.width || window.innerWidth) - 24);
    const leftEdge = (vv?.offsetLeft || 0) + 12;
    const bottom = (vv?.offsetTop || 0) + (vv?.height || window.innerHeight) - 12;
    const topEdge = (vv?.offsetTop || 0) + 12;
    const height = Math.min(panel.current.offsetHeight, bottom - topEdge);
    setPos({ width, left: Math.max(leftEdge, Math.min(r.left, leftEdge + (vv?.width || window.innerWidth) - width - 24)),
      top: Math.max(topEdge, Math.min(r.bottom + 6 + height <= bottom ? r.bottom + 6 : r.top - height - 6, bottom - height)) });
  }, []);
  useLayoutEffect(() => {
    if (!open) { setPos(null); return; }
    place();
    const outside = (e: PointerEvent) => {
      if (!box.current?.contains(e.target as Node) && !panel.current?.contains(e.target as Node)) setOpen(false);
    };
    const escape = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault(); e.stopImmediatePropagation(); setOpen(false); box.current?.querySelector("button")?.focus();
    };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", escape, true);
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    window.visualViewport?.addEventListener("resize", place);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("keydown", escape, true);
      window.removeEventListener("resize", place);
      window.removeEventListener("scroll", place, true);
      window.visualViewport?.removeEventListener("resize", place);
    };
  }, [open, organize, error, place]);
  async function confirm() {
    const trimmed = name.trim();
    if (organize && trimmed && !validSkillName(trimmed)) {
      setError("名称请用小写字母、中文、数字或连字符，不含空格。"); return;
    }
    if (blocked || (organize && !canOrganize) || (done && !organize)) return;
    setWorking(true); setError("");
    try {
      if (await onConfirm(organize, trimmed)) setOpen(false);
      else setError("操作尚未完成，请查看对话或稍后重试。");
    } catch (e) { setError(String((e as Error)?.message || e)); }
    finally { setWorking(false); }
  }
  const label = done ? "已加入样本" : state === "busy" ? "添加中…"
    : state === "checking" ? "检查中…" : state === "unavailable" ? "状态待确认"
    : state === "failed" ? "添加未完成" : "添加至样本";
  return <div ref={box} className="ml-1 inline-flex">
    <Button type="button" variant={done ? "secondary" : "primary"} size="sm" icon={done ? "check" : "plus"}
      disabled={blocked} aria-expanded={open} aria-haspopup="dialog" aria-controls={open ? id : undefined}
      title="加入样本，并可选择让当前会话整理创作方案 skill"
      onClick={() => { setOpen((v) => !v); setError(""); }}>
      {label}<Icon name="chevron" size={12} />
    </Button>
    {open && createPortal(<div ref={panel} id={id} role="dialog" aria-label={`${job} 的样本收录选项`}
      style={pos || undefined}
      className={`glass-pop pop-in fixed z-[90] max-h-[calc(100dvh-24px)] overflow-auto rounded-2xl border border-line p-4 text-left shadow-pop ${pos ? "" : "opacity-0"}`}>
      <div className="text-[14px] font-semibold text-ink">{done ? "样本创作方案" : "添加至样本"}</div>
      <p className="mt-1 text-[12px] leading-5 text-ink3">{done ? "视频已收录，可以继续整理可复用的方案。" : "收录这条视频、画布及素材，便于以后参考。"}</p>
      <label className="mt-3 flex cursor-pointer items-start gap-2 rounded-xl bg-raise/70 p-3 text-[13px] leading-5 text-ink2">
        <input type="checkbox" checked={organize} disabled={working || !canOrganize}
          onChange={(e) => { setOrganize(e.target.checked); setError(""); }} className="mt-0.5 accent-acc" />
        <span>整理该视频的创作方案 skill</span>
      </label>
      <label className="mt-3 block text-[12px] text-ink3" htmlFor={`${id}-name`}>Skill 名称（可选）</label>
      <input id={`${id}-name`} value={name} disabled={!organize || working || !canOrganize} maxLength={80}
        onChange={(e) => { setName(e.target.value); setError(""); }} placeholder="留空，由 AI 命名"
        className="mt-1.5 h-9 w-full rounded-[10px] border border-line bg-card px-3 text-[16px] text-ink outline-none focus:border-acc focus:ring-2 focus:ring-acc/15 disabled:opacity-45 sm:text-[13px]" />
      <p className="mt-2 text-[11px] leading-5 text-ink4">{!canOrganize ? "当前会话正在执行或尚未就绪，结束后可整理方案。"
        : "选择整理后会自动向当前会话发送需求，由 AI 梳理并保存到你的技能库。"}</p>
      {error && <p role="alert" className="mt-2 text-[12px] leading-5 text-badd">{error}</p>}
      <div className="mt-3 flex justify-end gap-2">
        <Button size="sm" onClick={() => setOpen(false)}>{working ? "收起" : "取消"}</Button>
        <Button size="sm" variant="primary"
          disabled={blocked || (done && !organize) || (organize && !canOrganize)} onClick={() => void confirm()}>
          {working ? "处理中…" : done ? "发送整理需求" : organize ? "添加并整理方案" : "添加至样本"}
        </Button>
      </div>
    </div>, document.body)}
  </div>;
}
