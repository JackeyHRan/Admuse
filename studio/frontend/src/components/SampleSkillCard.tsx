import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { SampleSkill } from "@/lib/sampleSkill";
import { Button, Icon } from "./ui";

export default function SampleSkillCard({ sampleId, running, disabled, onUse }: {
  sampleId: string; running: boolean; disabled: boolean; onUse: (skill: SampleSkill) => void;
}) {
  const [skills, setSkills] = useState<SampleSkill[] | null>(null);
  const [error, setError] = useState("");
  const request = useRef<AbortController | null>(null);
  const refresh = useCallback(async () => {
    if (request.current) return;
    const ctl = new AbortController(); request.current = ctl;
    const timer = window.setTimeout(() => ctl.abort(), 15_000);
    try {
      const r = await api<{ skills: SampleSkill[] }>(`/api/samples/${encodeURIComponent(sampleId)}/skills`,
        { signal: ctl.signal, cache: "no-store" });
      if (request.current === ctl) { setSkills(r.skills || []); setError(""); }
    } catch (e) {
      if (request.current === ctl) setError(String((e as Error)?.message || "无法读取方案，请重试"));
    } finally {
      window.clearTimeout(timer);
      if (request.current === ctl) request.current = null;
    }
  }, [sampleId]);
  useEffect(() => {
    setSkills(null); setError("");
    return () => { request.current?.abort(); request.current = null; };
  }, [sampleId]);
  useEffect(() => {
    void refresh();
    const resume = () => { if (!document.hidden) void refresh(); };
    window.addEventListener("focus", resume);
    document.addEventListener("visibilitychange", resume);
    const timer = running ? window.setInterval(resume, 5000) : undefined;
    return () => {
      if (timer) window.clearInterval(timer);
      window.removeEventListener("focus", resume);
      document.removeEventListener("visibilitychange", resume);
      request.current?.abort(); request.current = null;
    };
  }, [refresh, running]);
  return <section className="mx-auto my-5 max-w-[440px] rounded-2xl border border-line bg-card p-4 text-left shadow-card" aria-label="视频创作方案">
    <div className="flex items-center gap-2">
      <Icon name="code" size={15} className="text-acc" />
      <h3 className="flex-1 text-[13px] font-semibold text-ink">创作方案 skill</h3>
      <Button variant="ghost" size="sm" onClick={() => void refresh()}>重新读取</Button>
    </div>
    {error ? <p role="alert" className="mt-2 text-[12px] leading-5 text-badd">{error}</p>
      : skills === null ? <p className="mt-2 text-[12px] text-ink3">正在核对已保存的方案…</p>
      : skills.length === 0 ? <p className="mt-2 text-[12px] leading-5 text-ink3">尚未整理创作方案。保存成功后会自动出现在这里。</p> : null}
    {skills?.map((skill) => <div key={skill.name} className="mt-3 border-t border-line pt-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="min-w-0 flex-1 break-all text-[13px] font-medium text-ink select-text">{skill.name}</span>
        <Button variant="primary" size="sm" disabled={disabled} onClick={() => onUse(skill)}>使用该方案</Button>
      </div>
      <p className="mt-1 text-[11px] text-ink4">由此视频整理 · {skill.owner ? `${skill.owner} 的技能` : "团队技能"}</p>
      <p className="mt-1 text-[12px] leading-5 text-ink3">{skill.description}</p>
    </div>)}
    {!!skills?.length && <p className="mt-3 text-[11px] leading-5 text-ink4">仅预填到下方输入框，补充视频内容后再发送；制作独立新视频，不改这条样本。</p>}
  </section>;
}
