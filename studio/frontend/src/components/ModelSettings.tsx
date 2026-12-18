/* 模型与服务商设置：默认走 Tencent Cloud TokenHub（服务端读环境变量 TOKENHUB_API_KEY_PERSONAL），
   也可添加任意 OpenAI 兼容端点作为个人模型。读写 /api/models/config，密钥只上行不回显。 */
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Button, Icon, Tag } from "@/components/ui";
import { toast } from "@/lib/assistantBus";

export const TOKENHUB_KEY_ENV = "TOKENHUB_API_KEY_PERSONAL";
export const TOKENHUB_KEY_URL = "https://console.cloud.tencent.com/tokenhub/apikey?regionId=1";
export const TOKENHUB_BASE = "https://tokenhub.tencentmaas.com/v1";

type ModelEntry = {
  key: string;
  label?: string;
  base: string;
  model: string;
  credential_configured?: boolean;
  api_key?: string;
  [k: string]: unknown;
};

const field = "h-8 w-full rounded-[8px] border border-line bg-card px-2.5 text-[12.5px] text-ink outline-none transition focus:border-acc/50";

export default function ModelSettings() {
  const [models, setModels] = useState<ModelEntry[] | null>(null);
  const [shared, setShared] = useState<{ key: string; label: string }[]>([]);
  const [err, setErr] = useState("");
  const [saving, setSaving] = useState(false);
  const [draft, setDraft] = useState<ModelEntry>({ key: "", label: "", base: TOKENHUB_BASE, model: "", api_key: "" });

  const load = () => {
    setErr("");
    api<{ models: ModelEntry[] }>("/api/models/config")
      .then((d) => setModels(d.models || []))
      .catch((e) => { setModels([]); setErr(String(e?.message || e)); });
    api<{ models: { key: string; label: string; owner?: boolean }[] }>("/api/models")
      .then((d) => setShared((d.models || []).filter((m) => !m.owner)))
      .catch(() => setShared([]));
  };
  useEffect(load, []);

  async function save(next: ModelEntry[]) {
    setSaving(true);
    try {
      const body = { models: next.map(({ credential_configured: _c, ...m }) => m) };
      const d = await api<{ models: ModelEntry[] }>("/api/models/config", { method: "PUT", body: JSON.stringify(body) });
      setModels(d.models || []);
      toast("模型配置已保存");
      return true;
    } catch (e: any) {
      toast(e?.message || "保存失败");
      return false;
    } finally {
      setSaving(false);
    }
  }

  async function add() {
    const key = draft.key.trim() || draft.model.trim().replace(/[^A-Za-z0-9_.-]/g, "-");
    if (!key || !draft.model.trim() || !draft.base.trim()) { toast("请填写端点与模型名"); return; }
    const entry: ModelEntry = { key, label: draft.label?.trim() || draft.model.trim(), base: draft.base.trim(), model: draft.model.trim() };
    if (draft.api_key) entry.api_key = draft.api_key;
    if (await save([...(models || []), entry])) setDraft({ key: "", label: "", base: TOKENHUB_BASE, model: "", api_key: "" });
  }

  return (
    <div className="space-y-2.5 rounded-2xl border border-line bg-raise/60 px-3.5 py-3">
      <div className="flex items-center gap-2">
        <Icon name="sparkles" size={14} className="shrink-0 text-acc" />
        <span className="flex-1 text-[13px] font-semibold text-ink">模型与服务商</span>
      </div>

      <div className="rounded-xl border border-line bg-card px-3 py-2 text-[11.5px] leading-5 text-ink3">
        <div className="font-medium text-ink2">默认：Tencent Cloud TokenHub</div>
        <div>
          在服务端设置环境变量 <code className="rounded bg-press px-1 font-mono text-[11px]">{TOKENHUB_KEY_ENV}</code> 后重启即可使用对话、图片、视频与配音模型。
        </div>
        <a href={TOKENHUB_KEY_URL} target="_blank" rel="noreferrer"
          className="mt-0.5 inline-flex items-center gap-1 font-medium text-acc hover:underline">
          获取 TokenHub API Key <Icon name="forward" size={11} />
        </a>
      </div>

      {shared.length > 0 && (
        <div className="flex flex-wrap gap-1">
          {shared.map((m) => <Tag key={m.key}>{m.label || m.key}</Tag>)}
        </div>
      )}

      <div>
        <div className="mb-1 text-[11.5px] font-medium text-ink2">个人模型（OpenAI 兼容端点）</div>
        {err && <div className="text-[11.5px] text-badd">{err}</div>}
        {models == null ? (
          <div className="text-[11.5px] text-ink4">读取中…</div>
        ) : models.length === 0 ? (
          <div className="text-[11.5px] text-ink4">暂无个人模型</div>
        ) : (
          <div className="space-y-1">
            {models.map((m) => (
              <div key={m.key} className="flex items-center gap-2 rounded-lg bg-card px-2.5 py-1.5 text-[12px]">
                <span className="min-w-0 flex-1 truncate">
                  <span className="font-medium text-ink">{m.label || m.key}</span>
                  <span className="ml-1.5 font-mono text-[10.5px] text-ink4">{m.model} · {m.base}</span>
                </span>
                {m.credential_configured ? <Tag tone="ok">已配密钥</Tag> : <Tag tone="warn">缺密钥</Tag>}
                <button type="button" disabled={saving} title="删除"
                  onClick={() => void save((models || []).filter((x) => x.key !== m.key))}
                  className="flex h-6 w-6 items-center justify-center rounded-md text-ink4 transition hover:bg-press hover:text-badd">
                  <Icon name="trash" size={12} />
                </button>
              </div>
            ))}
          </div>
        )}
      </div>

      <details className="group">
        <summary className="cursor-pointer list-none text-[11.5px] font-medium text-acc [&::-webkit-details-marker]:hidden">+ 添加模型</summary>
        <div className="mt-2 grid grid-cols-2 gap-1.5">
          <input className={`${field} col-span-2`} placeholder="端点 base URL" value={draft.base}
            onChange={(e) => setDraft({ ...draft, base: e.target.value })} />
          <input className={field} placeholder="模型名（如 deepseek-v3.1）" value={draft.model}
            onChange={(e) => setDraft({ ...draft, model: e.target.value })} />
          <input className={field} placeholder="显示名（可选）" value={draft.label}
            onChange={(e) => setDraft({ ...draft, label: e.target.value })} />
          <input className={`${field} col-span-2`} type="password" autoComplete="off" placeholder="API Key（只保存在服务端，不回显）"
            value={draft.api_key} onChange={(e) => setDraft({ ...draft, api_key: e.target.value })} />
        </div>
        <div className="mt-2 flex justify-end">
          <Button size="sm" variant="primary" disabled={saving} onClick={() => void add()}>{saving ? "保存中…" : "保存"}</Button>
        </div>
      </details>
    </div>
  );
}
