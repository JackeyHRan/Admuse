import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import * as bus from "@/lib/assistantBus";
import { Button, Icon, Spinner, Tag } from "@/components/ui";
import { useTheme } from "@/lib/theme";
/* 只拉 monaco 核心 + python 语言包：全量 monaco（含 70+ 语言与四个 worker）会让构建翻倍，
   编辑器只用 python；需要新语言时在下方追加对应 contribution 与 worker */
import * as monaco from "monaco-editor/editor/editor.api";
import "monaco-editor/languages/definitions/python/register";
import { loader, Editor, type OnMount } from "@monaco-editor/react";
import editorWorker from "monaco-editor/editor/editor.worker?worker";

/* Monaco worker 表 + 本地 bundle 注入（loader.config 优先用进程内 monaco，不走 CDN） */
(self as any).MonacoEnvironment = {
  getWorker() {
    return new editorWorker();
  },
};
loader.config({ monaco });

/* 主题对齐admuse studio Apple HIG token（底色随主题 + 链路蓝光标/选中，其余沿用 monaco vs 基线） */
monaco.editor.defineTheme("studio-dark", {
  base: "vs-dark",
  inherit: true,
  rules: [],
  colors: {
    "editor.background": "#212126",
    "editor.foreground": "#f5f5f7",
    "editorLineNumber.foreground": "#7e7e88",
    "editorLineNumber.activeForeground": "#d2d2d8",
    "editor.lineHighlightBackground": "#2a2a30",
    "editorCursor.foreground": "#0a84ff",
    "editor.selectionBackground": "rgba(10, 132, 255, 0.30)",
    "editorIndentGuide.background1": "#32323a",
    "editorWidget.background": "#2b2b31",
    "editorWidget.border": "#3f3f47",
    "input.background": "#2b2b31",
    "input.border": "#3f3f47",
    "scrollbarSlider.background": "rgba(245, 245, 247, 0.16)",
    "scrollbarSlider.hoverBackground": "rgba(245, 245, 247, 0.28)",
  },
});

monaco.editor.defineTheme("studio-light", {
  base: "vs",
  inherit: true,
  rules: [],
  colors: {
    "editor.background": "#ffffff",
    "editor.foreground": "#1d1d1f",
    "editorLineNumber.foreground": "#86868b",
    "editorLineNumber.activeForeground": "#424245",
    "editor.lineHighlightBackground": "#f5f9ff",
    "editorCursor.foreground": "#007aff",
    "editor.selectionBackground": "rgba(0, 122, 255, 0.14)",
    "editorIndentGuide.background1": "#e6e6eb",
    "editorWidget.background": "#ffffff",
    "editorWidget.border": "#e6e6eb",
    "input.background": "#ffffff",
    "input.border": "#d2d2d7",
    "scrollbarSlider.background": "rgba(0, 0, 0, 0.16)",
    "scrollbarSlider.hoverBackground": "rgba(0, 0, 0, 0.28)",
  },
});

export default function CanvasEditor({ job, onSaved, onClose, readOnly }: {
  job: string;
  /** 只读说明（有值 = 只读：不能保存/校验，工具栏显示原因） */
  readOnly?: string;
  /** 保存成功后回调（父页 reload 工单详情/生成信息，分镜区即时跟上新画布） */
  onSaved?: () => void;
  /** 提供 = 全屏浮层模式：工具栏左侧多一个「退出全屏」按钮（Esc 由父页处理） */
  onClose?: () => void;
}) {
  const [noFile, setNoFile] = useState(false);
  const { theme } = useTheme();
  const [path, setPath] = useState("");
  const [content, setContent] = useState("");
  const [saved, setSaved] = useState("");      // 已保存版本（脏检测基准）
  const [mtime, setMtime] = useState(0);      // 打开/保存时的 mtime（并发冲突检测）
  const [loading, setLoading] = useState(true);
  const [loadErr, setLoadErr] = useState("");
  const [saving, setSaving] = useState(false);
  const [checking, setChecking] = useState(false);
  const [check, setCheck] = useState<{ ok: boolean; code: number; output: string } | null>(null);
  const [conflict, setConflict] = useState("");
  const [monoFail, setMonoFail] = useState(false);  // monaco 加载失败 → textarea 兜底
  // monaco init 失败检测（4.7 的 Editor 无 onError prop，init() reject 只 console.error）：
  // 失败即降级；cancelation=卸载竞态不算失败（库内同口径）。
  useEffect(() => {
    loader.init().catch((e) => { if (e?.type !== "cancelation") setMonoFail(true); });
  }, []);
  const saveRef = useRef<() => Promise<void>>(async () => {});

  const dirty = content !== saved;

  const load = useCallback(async () => {
    setLoading(true);
    setLoadErr("");
    try {
      const r: any = await api(`/api/jobs/${job}/canvas`);
      setNoFile(false);
      setPath(r.path);
      setContent(r.content);
      setSaved(r.content);
      setMtime(r.mtime);
      setConflict("");
    } catch (e) {
      const msg = String(e);
      if (/^404/.test(msg)) { setNoFile(true); setPath(""); }
      else setLoadErr(msg.replace(/^\d+\s*/, ""));
    } finally {
      setLoading(false);
    }
  }, [job]);
  useEffect(() => { void load(); }, [load]);

  const save = useCallback(async (force = false) => {
    if (saving || noFile || readOnly) return;
    if (!force && !dirty) return;
    setSaving(true);
    setConflict("");
    try {
      const r: any = await api(`/api/jobs/${job}/canvas`, {
        method: "PUT",
        body: JSON.stringify({ content, base_mtime: force ? undefined : mtime }),
      });
      setSaved(content);
      setMtime(r.mtime);
      setCheck(null);
      bus.toast(`画布文件已保存（${(r.size / 1024).toFixed(1)}KB）`);
      onSaved?.();
    } catch (e) {
      const msg = String(e);
      if (/^409/.test(msg)) {
        /* 编辑期间 agent/他人改过文件：不静默覆盖，让用户选 重载 / 强制覆盖 */
        setConflict(msg.replace(/^409\s*/, ""));
      } else {
        bus.toast(`保存失败：${msg}`);
      }
    } finally {
      setSaving(false);
    }
  }, [saving, dirty, noFile, readOnly, content, mtime, job, onSaved]);
  saveRef.current = save;

  const doCheck = useCallback(async () => {
    if (checking || noFile) return;
    setChecking(true);
    setCheck(null);
    try {
      const r: any = await api(`/api/jobs/${job}/canvas/check`, { method: "POST" });
      setCheck(r);
    } catch (e) {
      setCheck({ ok: false, code: -1, output: String(e) });
    } finally {
      setChecking(false);
    }
  }, [checking, noFile, job]);

  const onMount: OnMount = (editor) => {
    editor.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyS, () => { void saveRef.current(); });
    editor.focus();
  };

  /* ⌘S 兜底（textarea 模式 / 编辑器未就绪时） */
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "s") {
        e.preventDefault();
        void saveRef.current();
      }
    };
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, []);

  if (loading) {
    return (
      <div className="flex h-full items-center justify-center text-ink4">
        <Spinner size={18} className="mr-2" /> 读取画布文件…
      </div>
    );
  }

  return (
    <div className="flex h-full min-h-0 flex-col">
      {/* 工具栏：退出全屏（全屏模式）+ 路径 + 脏标记 + 校验 + 保存 */}
      <div className="flex items-center gap-2 pb-2.5">
        {onClose && (
          <Button size="sm" variant="ghost" icon="back" onClick={onClose}
            title="退出全屏编辑，返回工单页（Esc）">
            退出全屏
          </Button>
        )}
        <Icon name="code" size={14} className="shrink-0 text-ink4" />
        <span className="min-w-0 flex-1 truncate font-mono text-[12px] text-ink3" title={path}>
          {noFile ? "production/jobs/…（画布文件）" : path}
        </span>
        {readOnly ? (
          <span title={readOnly}><Tag tone="info">只读</Tag></span>
        ) : (<>
          {dirty && <Tag tone="warn">未保存</Tag>}
          <Button size="sm" variant="ghost" icon="check" title="对盘上文件跑 vk check 静态 guard（不触发生成）"
            onClick={() => void doCheck()} disabled={checking || noFile}>
            {checking ? "校验中…" : "校验"}
          </Button>
          <Button size="sm" variant="primary" icon="check"
            onClick={() => void save()} disabled={saving || noFile || (!dirty && !conflict)}>
            {saving ? "保存中…" : "保存 (⌘S)"}
          </Button>
        </>)}
      </div>

      {readOnly && (
        <div className="mb-2 rounded-lg border border-line bg-raise px-3 py-1.5 text-[12px] leading-5 text-ink3">{readOnly}</div>
      )}

      {/* 并发冲突（保存时 mtime 不匹配）：agent 可能编辑期间改过文件 */}
      {conflict && (
        <div className="mb-2 flex items-center gap-2 rounded-lg border border-warn/30 bg-warns px-3 py-2 text-[12px] leading-4 text-warnd">
          <Icon name="alert" size={13} className="shrink-0" />
          <span className="min-w-0 flex-1">{conflict}</span>
          <Button size="sm" variant="secondary" onClick={() => { setConflict(""); void load(); }}>
            重新加载
          </Button>
          <Button size="sm" variant="primary" onClick={() => void save(true)}>强制覆盖</Button>
        </div>
      )}

      {/* vk check 输出 */}
      {check && (
        <div className={`mb-2 overflow-hidden rounded-lg border text-[12px] ${
          check.ok ? "border-ok/30 bg-oks" : "border-bad/30 bg-bads"
        }`}>
          <div className="flex items-center gap-1.5 px-3 py-1.5 font-medium">
            <Icon name={check.ok ? "check" : "alert"} size={13}
              className={check.ok ? "text-okd" : "text-badd"} />
            <span className={check.ok ? "text-okd" : "text-badd"}>
              {check.ok ? "vk check 通过（0 ERROR）" : "vk check 未通过（按输出里的修法改，或交给 Agent）"}
            </span>
          </div>
          <pre className="max-h-44 overflow-auto border-t border-line bg-card px-3 py-2 font-mono text-[11.5px] leading-4 text-ink2 whitespace-pre-wrap">
            {check.output}
          </pre>
        </div>
      )}

      {loadErr ? (
        <div className="flex flex-1 items-center justify-center rounded-lg border border-line bg-card">
          <div className="max-w-[420px] px-6 text-center text-[13px] text-ink3">
            <p className="mb-2">画布文件读取失败：{loadErr}</p>
            <Button size="sm" variant="secondary" icon="replay" onClick={() => void load()}>重试</Button>
          </div>
        </div>
      ) : noFile ? (
        <div className="flex flex-1 items-center justify-center rounded-lg border border-line bg-card">
          <div className="max-w-[420px] px-6 text-center text-[13px] text-ink3">
            <p className="mb-1 font-medium text-ink2">该工单还没有画布文件（j*.py / vk-*.py）</p>
            <p className="text-[12px] leading-5">在对话里让 Agent 写画布文件（vk new 脚手架）后，这里就能直接编辑。</p>
          </div>
        </div>
      ) : (
        <div className="min-h-0 flex-1 overflow-hidden rounded-lg border border-line bg-card">
          {monoFail ? (
            <>
              <div className="border-b border-line bg-raise px-3 py-1 text-[11px] text-ink4">
                Monaco 加载失败，已降级为纯文本编辑（功能不受影响，无语法高亮）
              </div>
              <textarea
                value={content}
                onChange={(e) => setContent(e.target.value)}
                spellCheck={false}
                readOnly={!!readOnly}
                className="h-full w-full resize-none bg-card px-3 py-2 font-mono text-[12.5px] leading-5 text-ink outline-none max-md:text-[16px]"
              />
            </>
          ) : (
            <Editor
              height="100%"
              theme={theme === "dark" ? "studio-dark" : "studio-light"}
              language="python"
              value={content}
              onChange={(v) => setContent(v ?? "")}
              onMount={onMount}
              loading={<div className="flex h-full items-center justify-center text-[12px] text-ink4">
                <Spinner size={14} className="mr-2" /> Monaco 编辑器加载中…
              </div>}
              options={{
                readOnly: !!readOnly,
                fontSize: 13,
                lineHeight: 20,
                minimap: { enabled: typeof window === "undefined" || window.innerWidth >= 640, scale: 1 },
                scrollBeyondLastLine: false,
                wordWrap: typeof window !== "undefined" && window.innerWidth < 640 ? "on" : "off",
                tabSize: 4,
                renderWhitespace: "selection",
                automaticLayout: true,
                padding: { top: 8, bottom: 8 },
                smoothScrolling: true,
                cursorSmoothCaretAnimation: "on",
                bracketPairColorization: { enabled: true },
                scrollbar: { verticalScrollbarSize: 8, horizontalScrollbarSize: 8 },
                fixedOverflowWidgets: true,
              }}
            />
          )}
        </div>
      )}
    </div>
  );
}
