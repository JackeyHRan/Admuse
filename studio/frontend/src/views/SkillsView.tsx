import { useCallback, useEffect, useRef, useState } from "react";
import {
  uploadSkillFile, deleteSkill, listProdSkills, listUserSkills, listSkillFiles, getSkillFile, putSkillFile,
  downloadSkillZip, studioUser,
} from "@/lib/api";
import { askConfirm } from "@/lib/assistantBus";
import { useRestrictedMember } from "@/lib/memberScope";
import { Button, CopyButton, Empty, Icon, MobileBackLink, PageHeader, SearchInput, Skeleton, Tag } from "@/components/ui";

interface SkillItem {
  name: string; description: string; core: boolean;
  kind: "tool" | "production"; source: "builtin" | "user" | "prod";
  owner?: string;            // 用户技能归属：空 = 团队平铺（只读），登录名 = 个人技能
}

/* 生产技能与团队平铺技能只读；个人技能（有 owner）可改可删 */
const isEditable = (s?: SkillItem | null) => !!s && s.source === "user" && !!s.owner;
interface FileItem { path: string; size: number }

export default function SkillsView() {
  /* 普通成员：生产技能 + 团队技能（只读）+ 自己的技能（可改可删） */
  useRestrictedMember();      // 订阅开发模式切换，切换后重新拉列表
  const me = studioUser();
  const [skills, setSkills] = useState<SkillItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [q, setQ] = useState("");
  const [loadErr, setLoadErr] = useState("");
  const [sel, setSel] = useState<string | null>(null);

  const [files, setFiles] = useState<FileItem[]>([]);
  const [curFile, setCurFile] = useState("");
  const [content, setContent] = useState("");
  const [saved, setSaved] = useState("");      // 已落盘内容（脏判断）
  const [status, setStatus] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [saving, setSaving] = useState(false);

  const [uploadMsg, setUploadMsg] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [zipping, setZipping] = useState(false);
  /* 分组折叠：技能多时默认收起，只留组标题；「我的技能」默认展开，搜索命中时全部展开 */
  const [openGroups, setOpenGroups] = useState<Record<string, boolean>>({});
  const isOpen = (key: string) => openGroups[key] ?? (key === "mine");
  const toggleGroup = (key: string) => setOpenGroups((m) => ({ ...m, [key]: !isOpen(key) }));
  const fileRef = useRef<HTMLInputElement>(null);

  const reloadSkills = useCallback(async (pick?: string) => {
    try {
      // 快端点：生产技能文件夹 + 用户上传文件夹（不碰平台管理能力技能，慢文件系统友好）
      const [prod, user] = await Promise.all([listProdSkills(), listUserSkills()]);
      setSkills([...prod, ...user]);
      setLoadErr("");
      if (pick) setSel(pick);
    } catch (e: any) {
      setLoadErr(String(e.message || e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { reloadSkills(); }, [reloadSkills]);

  const loadSkillFiles = useCallback(async (name: string) => {
    setCurFile(""); setContent(""); setSaved(""); setStatus(null);
    setFiles([]);
    try {
      const fs = await listSkillFiles(name);
      setFiles(fs);
      const sk = fs.find((f) => f.path === "SKILL.md");
      if (sk) openFile(name, sk.path);
      else if (fs[0]) openFile(name, fs[0].path);
    } catch (e: any) {
      setStatus({ kind: "err", text: String(e.message || e) });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function openFile(name: string, path: string) {
    setCurFile(path);
    setStatus(null);
    try {
      const d = await getSkillFile(name, path);
      setContent(d.content);
      setSaved(d.content);
    } catch (e: any) {
      setContent(""); setSaved("");
      setStatus({ kind: "err", text: String(e.message || e) });
    }
  }

  const selectSkill = (name: string) => {
    if (name === sel) return;
    setSel(name);
    loadSkillFiles(name);
  };

  const dirty = content !== saved;

  async function save() {
    if (!sel || !curFile) return;
    setSaving(true);
    setStatus(null);
    try {
      await putSkillFile(sel, curFile, content);
      setSaved(content);
      setStatus({ kind: "ok", text: curFile === "SKILL.md" ? "已保存，frontmatter 校验通过" : "已保存" });
      reloadSkills();
    } catch (e: any) {
      setStatus({ kind: "err", text: String(e.message || e) });
    } finally {
      setSaving(false);
    }
  }

  async function doUpload(f: File) {
    setUploadMsg(null);
    try {
      const d = await uploadSkillFile(f);
      const where = `.muse/skills-user/${d.skill?.owner || me}/`;
      setUploadMsg({ kind: "ok", text: d.updated
        ? `已更新：${d.skill?.name}（覆盖了 ${where} 里的旧版本）`
        : `上传成功：${d.skill?.name}（${where}，可编辑可删）` });
      await reloadSkills(d.skill?.name);
      if (d.skill?.name) loadSkillFiles(d.skill.name);
    } catch (e: any) {
      setUploadMsg({ kind: "err", text: String(e.message || e) });
    }
  }

  async function doDownloadZip(name: string) {
    if (dirty && !(await askConfirm({
      title: "有未保存的修改，继续下载？",
      desc: "打包下载的是磁盘上已保存的版本，编辑器中尚未保存的改动不会包含在内。",
      confirmText: "继续下载",
    }))) return;
    setZipping(true);
    setUploadMsg(null);
    try {
      await downloadSkillZip(name);
      setUploadMsg({ kind: "ok", text: `已打包下载 ${name}.zip（${files.length} 个文件，解压后可再上传）` });
    } catch (e: any) {
      setUploadMsg({ kind: "err", text: `打包下载失败：${String(e.message || e)}` });
    } finally {
      setZipping(false);
    }
  }

  async function doRemove(name: string) {
    const s = skills.find((x) => x.name === name);
    const where = s?.source === "user" && s.owner ? `.muse/skills-user/${s.owner}/` : ".muse/skills-prod/";
    if (!(await askConfirm({
      title: `删除技能「${name}」？`,
      desc: `将从 ${where} 永久删除，此操作不可恢复。`,
      confirmText: "删除技能",
      danger: true,
    }))) return;
    try {
      await deleteSkill(name);
      setUploadMsg({ kind: "ok", text: `已删除：${name}` });
      if (sel === name) setSel(null);
      await reloadSkills(sel);
    } catch (e: any) {
      setUploadMsg({ kind: "err", text: String(e.message || e) });
    }
  }

  const qLow = q.trim().toLowerCase();
  const matchSkill = (s: SkillItem) => !qLow || `${s.name} ${s.description || ""}`.toLowerCase().includes(qLow);
  const prod = skills.filter((s) => s.kind === "production" && matchSkill(s));
  const teamSkills = skills.filter((s) => s.source === "user" && !s.owner && matchSkill(s));
  const mine = skills.filter((s) => s.source === "user" && s.owner === me && matchSkill(s));
  const selSkill = skills.find((s) => s.name === sel);
  const selEditable = isEditable(selSkill);

  return (
    <div className="flex h-full min-h-0 flex-col bg-bg">
      {/* 头 */}
      <div className="border-b border-line bg-card px-4 py-2.5 lg:px-6 max-md:px-3">
        <MobileBackLink />
        <PageHeader title="技能" desc={`生产技能与团队技能只读；你上传的技能落在 .muse/skills-user/${me || "<登录名>"}/，`
          + "可编辑、可删除，同名重传即覆盖"}>
          <input ref={fileRef} type="file" accept=".zip" className="hidden"
            onChange={(e) => { const f = e.target.files?.[0]; if (f) doUpload(f); e.target.value = ""; }} />
          <Button variant="secondary" size="sm" icon="upload" className="shrink-0 whitespace-nowrap"
            title="上传 .zip 技能包（含 SKILL.md 的技能目录），落进你自己的技能目录；同名重传会覆盖旧版本"
            onClick={() => fileRef.current?.click()}>上传技能包</Button>
        </PageHeader>
      </div>

      {uploadMsg && (
        <div className={`flex shrink-0 items-center gap-1.5 px-4 py-1.5 text-[12px] max-md:px-3 ${uploadMsg.kind === "ok" ? "bg-oks text-okd" : "bg-bads text-badd"}`}>
          <Icon name={uploadMsg.kind === "ok" ? "check" : "alert"} size={13} />
          <span className="min-w-0 flex-1 truncate">{uploadMsg.text}</span>
          <button className="text-ink4 hover:text-ink" onClick={() => setUploadMsg(null)}><Icon name="close" size={12} /></button>
        </div>
      )}

      {loadErr && (
        <div className="flex shrink-0 items-center gap-1.5 px-4 py-1.5 text-[12px] text-badd max-md:px-3">
          <Icon name="alert" size={13} /><span className="min-w-0 flex-1 truncate">{loadErr}</span>
        </div>
      )}

      <div className="flex min-h-0 flex-1">

        <div className={`flex w-[268px] shrink-0 flex-col border-r border-line bg-card max-md:w-full max-md:border-r-0 ${sel ? "max-md:hidden" : ""}`}>
          <div className="shrink-0 border-b border-line p-2.5">
            <SearchInput value={q} onChange={setQ} placeholder="搜索技能名或简介…" className="w-full" />
          </div>
          <div className="min-h-0 flex-1 overflow-auto">
            {loading && skills.length === 0 ? (
              <div className="space-y-2.5 p-3">
                {Array.from({ length: 6 }).map((_, i) => (
                  <div key={i} className="space-y-1.5 rounded-xl border border-line bg-bg/50 p-2.5">
                    <Skeleton className="h-3.5 w-1/2" />
                    <Skeleton className="h-3 w-full" />
                  </div>
                ))}
              </div>
            ) : (
              <>
                <SkillGroup id="prod" open={!!qLow || isOpen("prod")} onToggle={() => toggleGroup("prod")}
                  title={`生产技能（${prod.length}）`} hint="skills-prod/ · 只读" skills={prod} sel={sel} onPick={selectSkill} onRemove={doRemove} />
                <SkillGroup id="mine" open={!!qLow || isOpen("mine")} onToggle={() => toggleGroup("mine")}
                  title={`我的技能（${mine.length}）`} hint={`skills-user/.users/${me || ""} · 可改可删`}
                  empty="还没有自己的技能：点右上「上传技能包」传一个 zip，就会建出你自己的目录"
                  skills={mine} sel={sel} onPick={selectSkill} onRemove={doRemove} />
                <SkillGroup id="team" open={!!qLow || isOpen("team")} onToggle={() => toggleGroup("team")}
                  title={`团队技能（${teamSkills.length}）`} hint="skills-user/ · 只读" skills={teamSkills} sel={sel} onPick={selectSkill} onRemove={doRemove} />
              </>
            )}
          </div>
        </div>

        {/* 右：文件 + 编辑器（移动端仅选中技能时显示，顶部可返回清单） */}
        <div className={`flex min-h-0 min-w-0 flex-1 flex-col ${sel ? "" : "max-md:hidden"}`}>
          {!sel || !selSkill ? (
            <div className="studio-ambient-canvas flex flex-1 items-center justify-center">
              <Empty icon="doc" title="选一个技能" desc="左侧点技能名，打开它的 SKILL.md 与附带文件，直接编辑保存" />
            </div>
          ) : (
            <div key={sel} className="panel-breathe flex min-h-0 flex-1 flex-col">
              <div className="flex shrink-0 flex-wrap items-center gap-1.5 border-b border-line bg-card px-3 py-2 max-md:px-2.5">
                {/* 移动端：返回清单（桌面双栏常驻，不需要） */}
                <Button variant="ghost" size="sm" icon="back" className="md:hidden" onClick={() => setSel(null)}>
                  清单
                </Button>
                <span className="mr-1 flex min-w-0 items-center gap-1.5 text-[13px] font-medium text-ink">
                  <span className="select-text truncate font-mono">{selSkill.name}</span>
                  {dirty && <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-warn" title="有未保存改动" />}
                  <CopyButton text={selSkill.name} label="复制技能名" />
                  {selSkill.source === "user" && <Tag tone="default">{selSkill.owner ? "我的技能" : "团队技能"}</Tag>}
                  {!selEditable && <Tag tone="default">只读</Tag>}
                  {selSkill.core && <Tag tone="ok">主 skill</Tag>}
                </span>
                <div className="flex min-w-0 flex-1 flex-wrap items-center gap-1">
                  {files.map((f) => (
                    <button key={f.path} onClick={() => openFile(sel, f.path)}
                      className={`max-w-[180px] truncate rounded-lg border px-2.5 py-1 font-mono text-[11px] transition ${
                        curFile === f.path ? "border-acc/40 bg-accs font-medium text-accd" : "border-line bg-card text-ink3 hover:bg-raise"
                      }`}
                      title={f.path}>
                      {f.path}
                    </button>
                  ))}
                </div>
                <Button variant="secondary" size="sm" icon="download"
                  className="shrink-0 whitespace-nowrap" disabled={zipping}
                  title="把整个技能目录打包成 zip 下载（含全部文件，解压后可再上传）"
                  onClick={() => doDownloadZip(sel)}>
                  {zipping ? "打包中…" : "打包下载"}
                </Button>
              </div>

              <div className="relative min-h-0 flex-1 p-3 max-md:p-2">
                <textarea
                  key={`${sel}:${curFile}`}
                  value={content}
                  readOnly={!selEditable}
                  onChange={(e) => setContent(e.target.value)}
                  onKeyDown={(e) => {
                    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") {
                      e.preventDefault();
                      if (curFile && dirty && !saving) void save();
                    }
                  }}
                  spellCheck={false}
                  className="panel-breathe h-full w-full resize-none rounded-2xl border border-line bg-card p-3.5 font-mono text-[12px] leading-5 text-ink shadow-card outline-none transition focus:border-acc focus:ring-2 focus:ring-accs max-md:text-[16px]"
                  placeholder="（文件内容）" />
              </div>

              <div className="flex shrink-0 flex-wrap items-center gap-2 border-t border-line bg-card px-3 py-2 max-md:px-2.5">
                <span className="min-w-0 flex-1 text-[12px] leading-4">
                  {status?.kind === "err" && <span className="text-badd">{status.text}</span>}
                  {status?.kind === "ok" && <span className="text-okd">{status.text}</span>}
                  {!status && (dirty ? <span className="text-warnd">有未保存改动 · Cmd/Ctrl+S 保存</span>
                    : <span className="text-ink4">未改动{curFile ? ` · ${curFile}` : ""}</span>)}
                </span>
                <Button variant="secondary" size="sm" icon="replay"
                  disabled={!curFile}
                  onClick={async () => {
                    if (!curFile) return;
                    if (dirty && !(await askConfirm({
                      title: "放弃未保存的修改？",
                      desc: "重新加载后，当前编辑器中尚未保存的改动将丢失。",
                      confirmText: "放弃并重载",
                      danger: true,
                    }))) return;
                    openFile(sel, curFile);
                  }}
                  title={dirty ? "有未保存改动，点它放弃改动后重载" : "从磁盘重载"}>
                  重载
                </Button>
                <Button variant="primary" size="sm" icon="check" onClick={save}
                  disabled={!curFile || !dirty || saving || !selEditable}
                  title={curFile === "SKILL.md" ? "保存并校验 frontmatter（策略/schema/模板）" : "保存文件"}>
                  {saving ? "保存中…" : "保存"}
                </Button>
              </div>
            </div>
          )}
        </div>
      </div>

    </div>
  );
}

function SkillGroup({ id, title, hint, empty, open, onToggle, skills, sel, onPick, onRemove }: {
  id: string; title: string; hint?: string; empty?: string; open: boolean; onToggle: () => void;
  skills: SkillItem[]; sel: string | null;
  onPick: (name: string) => void; onRemove: (name: string) => void;
}) {
  return (
    <div className="border-b border-line">
      <button onClick={onToggle} aria-expanded={open} aria-controls={`skill-group-${id}`}
        className="flex w-full items-center gap-1.5 px-3 pb-1 pt-2.5 text-left transition hover:text-ink2">
        <Icon name={open ? "back" : "forward"} size={12} className="shrink-0 rotate-[-90deg] text-ink4" />
        <span className="text-[11px] font-medium tracking-wide text-ink4">{title}</span>
        <span className="min-w-0 flex-1" />
        {hint && <span className="max-w-[55%] truncate font-mono text-[10px] text-ink4/70">{hint}</span>}
      </button>
      {!open ? null : skills.length === 0 ? (
        <div className="px-3 pb-2 pl-8 text-[12px] leading-5 text-ink4">{empty || "（空）"}</div>
      ) : (
      <div id={`skill-group-${id}`} className="space-y-0.5 px-2 pb-2">
        {skills.map((s) => {
          const on = sel === s.name;

          return (
            <div key={s.name}
              className={`group flex items-start gap-1.5 rounded-lg px-2 py-1.5 transition ${on ? "bg-accs/60" : "hover:bg-raise"}`}>
              <button onClick={() => onPick(s.name)} className="min-w-0 flex-1 text-left">
                <span className="flex items-center gap-1.5">
                  <span className={`truncate font-mono text-[12px] ${on ? "text-accd" : "text-ink"}`}>{s.name}</span>
                  {s.core && <span className="shrink-0 rounded bg-oks px-1 text-[10px] leading-4 text-okd">主</span>}
                </span>
                {/* 描述最多两行（line-clamp 自带 -webkit-box display，不能再挂 block，会被覆盖失效） */}
                <span title={s.description} className="mt-0.5 line-clamp-2 text-[11px] leading-4 text-ink4">{s.description || "（无描述）"}</span>
              </button>

              {isEditable(s) && (
                <button onClick={() => onRemove(s.name)} title={`删除技能 ${s.name}`}
                  className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-ink4 transition hover:bg-raise hover:text-bad active:scale-95 max-md:opacity-100 md:opacity-0 md:group-hover:opacity-100">
                  <Icon name="trash" size={13} />
                </button>
              )}
            </div>
          );
        })}
      </div>
      )}
    </div>
  );
}
