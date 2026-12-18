import { lazy, Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
/* 视图按需加载：所有路由及聊天助手面板按需拆包，避免首屏全量解析 */
const ChatView = lazy(() => import("@/views/ChatView"));
const JobsView = lazy(() => import("@/views/JobsView"));
const SamplesView = lazy(() => import("@/views/SamplesView"));
const AssetsView = lazy(() => import("@/views/AssetsView"));
const PersonasView = lazy(() => import("@/views/PersonasView"));
const SkillsView = lazy(() => import("@/views/SkillsView"));
const JobDetail = lazy(() => import("@/views/JobDetail"));
const NodeCanvasView = lazy(() => import("@/views/NodeCanvasView"));
import { Logo } from "@/components/Logo";
import { ResizeHandle, usePanelSize } from "@/components/ResizeHandle";
import { Icon, Modal, Button, DelayedSpinner, Tag, ConfirmDialog, hashPath } from "@/components/ui";
const MobileAssistant = lazy(() => import("@/components/MobileAssistant"));
import {
  useBus,
  setCtxJob,
  setCtxCanvas,
  setCanvasPanelCollapsed,
  toggleCanvasPanel,
  setRunning,
  dismissToast,
  resolveConfirm,
  askConfirm,
  toast,
} from "@/lib/assistantBus";
import { api, studioUser, setStudioUser, studioUserChanged, fetchMe, setCurrentSid, onDevModeChanged, onPermissionsChanged, type PermissionMap } from "@/lib/api";
const ModelSettings = lazy(() => import("@/components/ModelSettings"));
import { saveDraft } from "@/lib/chatDraft";
import { routeTitle } from "@/lib/pageTitle";
import { sampleIdOf, sampleToken } from "@/lib/sample";
import { PageTitle } from "@/components/PageTitle";
import { useConnectivity, probeIntranet, isIntranetOffline } from "@/lib/connectivity";
import { usePwa, promptPwaInstall, dismissPwaBanner, applyPwaUpdate } from "@/lib/pwa";
import {
  useTaskNotify,
  toggleNotifyChannel,
  updateNotifyScene,
  sendTestNotification,
  type NotifyChannelKey,
  type NotifySceneKey,
} from "@/lib/notify";
import ThemeSwitch from "@/components/ThemeSwitch";
import { BootReady } from "@/lib/bootSplash";
import { runRouteTransition } from "@/lib/viewTransition";
import { DESKTOP_LAYOUT_QUERY } from "@/lib/layout";

/* 视图权限由服务端 /api/me 返回的 permissions 映射控制，各入口与直访路由统一对齐子权限。 */

/* 会话总数按分组统计用的分组（顺序即面板展示顺序，与对话列表的分组口径一致） */
const COUNT_GROUPS: [string, string][] = [
  ["front", "工作台"], ["api", "API"],
];

const NOTIFY_SCENES: { key: NotifySceneKey; label: string }[] = [
  { key: "reply_done", label: "消息回复" },
  { key: "video_done", label: "成片完成" },
  { key: "turn_error", label: "执行异常" },
];

function NotifyChannelRow({
  icon,
  title,
  subtitle,
  enabled,
  disabled,
  testLabel,
  testDisabled,
  onToggle,
  onTest,
  channel,
  scenes,
}: {
  icon: string;
  title: string;
  subtitle: string;
  enabled: boolean;
  disabled?: boolean;
  testLabel?: string;
  testDisabled?: boolean;
  onToggle: () => void;
  onTest?: () => void;
  channel: NotifyChannelKey;
  scenes: Record<NotifySceneKey, boolean>;
}) {
  return (
    <div className="px-3.5 py-2.5">
      <div className="flex w-full items-center gap-3">
        <span className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-[10px] transition-colors ${
          enabled ? "bg-accs text-acc" : "bg-press text-ink3"
        }`}>
          <Icon name={icon} size={15} />
        </span>
        <div className="min-w-0 flex-1">
          <div className="text-[13px] font-medium leading-5 text-ink">{title}</div>
          <div className="truncate text-[11px] leading-4 text-ink4">{subtitle}</div>
        </div>
        {enabled && onTest && testLabel && (
          <button
            type="button"
            disabled={testDisabled}
            onClick={onTest}
            className="shrink-0 rounded-full border border-line bg-card px-2.5 py-0.5 text-[11px] font-medium text-ink2 transition hover:border-acc/35 hover:text-accd disabled:cursor-not-allowed disabled:opacity-45">
            {testLabel}
          </button>
        )}
        <button
          type="button"
          role="switch"
          aria-checked={enabled}
          aria-label={title}
          disabled={disabled}
          onClick={onToggle}
          className={`relative inline-flex h-[26px] w-[44px] shrink-0 cursor-pointer items-center rounded-full p-0.5 transition-colors duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-acc/35 disabled:cursor-not-allowed disabled:opacity-45 ${
            enabled ? "bg-ok" : "bg-line2"
          }`}>
          <span
            className={`ui-switch-thumb pointer-events-none block h-[22px] w-[22px] rounded-full bg-white shadow-[0_1px_3px_rgba(0,0,0,0.22),0_1px_1px_rgba(0,0,0,0.08)] ${
              enabled ? "translate-x-[18px]" : "translate-x-0"
            }`}
          />
        </button>
      </div>

      {enabled && (
        <div className="mt-2 grid grid-cols-3 gap-1.5 sm:pl-11">
          {NOTIFY_SCENES.map((sc) => {
            const on = scenes[sc.key];
            return (
              <button
                key={sc.key}
                type="button"
                aria-pressed={on}
                onClick={() => updateNotifyScene(channel, sc.key, !on)}
                className={`rounded-lg py-1 text-center text-[11px] leading-4 transition ${
                  on
                    ? "bg-accs font-medium text-accd ring-1 ring-inset ring-acc/25"
                    : "bg-raise text-ink4 hover:bg-press hover:text-ink2"
                }`}>
                {sc.label}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}

function useMediaQuery(q: string): boolean {
  const [m, setM] = useState(() => window.matchMedia(q).matches);
  useEffect(() => {
    const mm = window.matchMedia(q);
    const h = () => setM(mm.matches);
    mm.addEventListener("change", h);
    return () => mm.removeEventListener("change", h);
  }, [q]);
  return m;
}

export default function App() {
  const isDesktop = useMediaQuery(DESKTOP_LAYOUT_QUERY);
  const busState = useBus();
  const conn = useConnectivity();
  const pwa = usePwa();
  const notify = useTaskNotify();
  const [netRev, setNetRev] = useState(0);

  /* 面板折叠状态（localStorage 持久化；折叠=display:none 不卸载，对话/任务态不丢） */
  const [collapsed, setCollapsed] = useState(() => {
    try { return localStorage.getItem("studio.panel.collapsed") === "1"; } catch { return false; }
  });
  const [panelSize, setPanelSize] = usePanelSize("studio.layout.assistant.width", null);
  function toggleCollapsed() { setCollapsed(c => !c); }
  useEffect(() => {
    try { localStorage.setItem("studio.panel.collapsed", collapsed ? "1" : "0"); } catch { /* ignore */ }
  }, [collapsed]);

  const [navCollapsed, setNavCollapsed] = useState(() => {
    try { return localStorage.getItem("studio.nav.collapsed") === "1"; } catch { return false; }
  });
  const [navSize, setNavSize] = usePanelSize("studio.layout.nav.width", null);
  function toggleNav() { setNavCollapsed(c => !c); }
  useEffect(() => {
    try { localStorage.setItem("studio.nav.collapsed", navCollapsed ? "1" : "0"); } catch { /* ignore */ }
  }, [navCollapsed]);
  const workspaceRef = useRef<HTMLDivElement>(null);
  const [workspaceWidth, setWorkspaceWidth] = useState(() => window.innerWidth);
  useEffect(() => {
    const el = workspaceRef.current;
    if (!el) return;
    const observer = new ResizeObserver(() => setWorkspaceWidth(el.clientWidth));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);


  const [userName, setUserName] = useState(() => studioUser());
  const [loginOpen, setLoginOpen] = useState(false);
  const [installGuideOpen, setInstallGuideOpen] = useState(false);

  function handleDesktopInstall(closeAccount = false) {
    if (closeAccount) setLoginOpen(false);
    if (pwa.canInstall) {
      void promptPwaInstall();
      return;
    }
    setInstallGuideOpen(true);
  }


  const [authUser, setAuthUser] = useState<string | null>(null);
  const [perms, setPerms] = useState<PermissionMap>({});
  const [memberScope, setMemberScope] = useState<"pending" | "open" | "member">("pending");
  const restrictedMember = memberScope === "member";
  const permReady = memberScope !== "pending";
  const navCanJobs = perms.jobs ?? !restrictedMember;
  const navCanCanvas = perms.canvas ?? true;
  const viewCanJobs = permReady && navCanJobs;
  const viewCanCanvas = permReady && navCanCanvas;
  const meRequestSeq = useRef(0);
  function refreshMe(force = false) {
    const seq = ++meRequestSeq.current;
    fetchMe(force).then((m) => {
      if (seq !== meRequestSeq.current) return;
      setMemberScope(m.restricted === true ? "member" : "open");
      setPerms(m.permissions || {});
      if (m.user) { setAuthUser(m.user); setUserName(m.user); setStudioUser(m.user); }
      else { setAuthUser(null); setUserName(""); setStudioUser(""); }
    }).catch(() => {
      if (seq !== meRequestSeq.current) return;
      setAuthUser(null);
      setPerms({});
      setMemberScope("open");
      if (!isIntranetOffline()) {
        setStudioUser("");
        setUserName("");
      }
    });
  }
  useEffect(() => {
    refreshMe();
    return () => { ++meRequestSeq.current; };
  }, []);
  useEffect(() => onDevModeChanged(() => refreshMe(true)), []);
  useEffect(() => onPermissionsChanged(() => refreshMe(true)), []);
  useEffect(() => studioUserChanged(() => setUserName(studioUser())), []);
  useEffect(() => {
    const onOnline = () => {
      refreshMe(true);
      setNetRev((n) => n + 1);
    };
    window.addEventListener("studio-intranet-online", onOnline);
    return () => window.removeEventListener("studio-intranet-online", onOnline);
  }, []);
  function openLogin() {
    setLoginOpen(true);
    refreshMe(true);
  }

  const parseHash = () => {
    const h = location.hash.replace(/^#\/?/, "");


    const dec = (s?: string) => {
      if (!s) return s;
      try { s = decodeURIComponent(s); } catch { /* 原样 */ }
      const cut = s.search(/[?#]/);
      return cut === -1 ? s : s.slice(0, cut);
    };
    const [v, p, sub, sub2] = h.split("/").map(dec);

    return { view: v || "jobs", param: p, sub, sub2 };
  };
  const [route, setRoute] = useState(() => parseHash());
  const routeRef = useRef(route);
  routeRef.current = route;
  useEffect(() => {
    const onHash = () => {
      const next = parseHash();
      const prev = routeRef.current;
      routeRef.current = next;
      runRouteTransition(prev, next, () => setRoute(next));
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);


  const view = route.view;
  const param = route.param;
  const [moreNavOpen, setMoreNavOpen] = useState(() => route.view === "canvas");
  useEffect(() => {
    if (view === "canvas") setMoreNavOpen(true);
  }, [view]);
  /* 页面间预填直接传状态（带单调 seq，确保同页重复点击也能可靠重置草稿并选中占位）。 */
  const [replicaDraft, setReplicaDraft] = useState<{ text: string; seq: number; model?: string; select?: string } | undefined>();
  useEffect(() => { if (view !== "chat") setReplicaDraft(undefined); }, [view]);
  /* 样本以 sample-<id> 出现在工单接口里；打开它统一落到 #/samples/<id>（同一个工单页） */
  const navigate = (v: string, p?: string) => {
    const sample = v === "jobs" ? sampleIdOf(p) : "";
    location.hash = sample ? `#/samples/${sample}` : `#/${v}${p ? `/${p}` : ""}`;
  };
  const sampleId = view === "samples" ? (param || "") : sampleIdOf(view === "jobs" ? param : "");
  const jobParam = sampleId ? sampleToken(sampleId) : view === "jobs" ? param || "" : "";
  /* 无工单编辑权限时样本完全只读：连助手面板都不挂，否则一句话就能借对话把样本改掉 */
  const sampleForMember = !navCanJobs && !!sampleId;
  useEffect(() => {
    if (view === "jobs" && sampleIdOf(param)) location.replace(`#/samples/${sampleIdOf(param)}`);
  }, [view, param]);

  /* 无对应子权限时直访受限入口回落到对话；服务端对同一批接口独立拒绝。 */
  useEffect(() => {
    if (!permReady) return;
    if ((view === "canvas" && !navCanCanvas) || (view === "jobs" && !param && !navCanJobs)) navigate("chat");
  }, [permReady, navCanCanvas, navCanJobs, view, param]);

  /* 画布当前上下文 → 助手面板的会话上下文（节点画布与工单/样本互斥）：
     节点画布 = ctxCanvas，工单页 = 工单号，样本页 = sample-<id> */
  useEffect(() => {
    if (view === "canvas" && param) {
      setCtxCanvas({ cid: param, name: "" });
      return;
    }
    setCtxCanvas(null);
    setCtxJob(
      view === "jobs" ? param || null
      : view === "samples" ? (param ? sampleToken(param) : null)
      : null,
    );
  }, [view, param]);

  /* 对话角标悬浮面板：在跑会话按模型取自动探测（/api/agent/active 的 models），
     按分组取「运行中」范围（/api/sessions?group=running）后在前端计数。
     两个都是现成接口，不为悬浮新增后端。 */
  const [activeModels, setActiveModels] = useState<Record<string, number> | null>(null);
  const [groupRuns, setGroupRuns] = useState<[string, number][] | null>(null);
  const [loadTip, setLoadTip] = useState<{ left: number; top?: number; bottom?: number; touch: boolean } | null>(null);
  const groupRunsAt = useRef(0);
  const loadGroupRuns = useCallback(() => {
    /* 「运行中」是跨分组范围：一次取回全部在跑会话，再按 group 字段计数。
       悬停只拉一次，30 秒内复用；失败不留时间戳，下次悬停重试。 */
    if (Date.now() - groupRunsAt.current < 30000) return;
    groupRunsAt.current = Date.now();
    void api<{ items: { group?: string }[] }>("/api/sessions?group=running&limit=500")
      .then((d) => {
        const counts = new Map<string, number>();
        for (const row of d.items || []) {
          const key = String(row.group || "");
          counts.set(key, (counts.get(key) || 0) + 1);
        }
        setGroupRuns(COUNT_GROUPS.map(([group, label]) => [label, counts.get(group) || 0] as [string, number]));
      })
      .catch(() => { groupRunsAt.current = 0; });
  }, []);
  /* 输入方式决定展开方式：鼠标悬停展开、移开收起；触摸（手机、平板，包括平板横屏用的桌面排版）
     没有 hover，点角标展开、点任意其他地方收起。 */
  const showLoadTip = useCallback((anchor: HTMLElement, touch = false) => {
    const rect = anchor.getBoundingClientRect();
    const left = Math.round(Math.min(Math.max(8, rect.right + 10), window.innerWidth - 226));
    /* 触摸时角标在下半屏（手机底栏）就往上弹，在上半屏（平板横屏的侧栏）就正常靠右弹出 */
    const above = touch && rect.top > window.innerHeight / 2;
    setLoadTip(above
      ? { left, bottom: Math.round(window.innerHeight - rect.top + 12), touch }
      : { left, top: Math.round(Math.min(Math.max(8, rect.top - 8), window.innerHeight - 300)), touch });
    loadGroupRuns();
  }, [loadGroupRuns]);
  const hideLoadTip = useCallback(() => setLoadTip(null), []);
  /* 触屏没有 mouseleave，也不靠定时器：下一次按下就收起，面板不拦触摸 */
  useEffect(() => {
    if (!loadTip?.touch) return;
    const close = () => setLoadTip(null);
    window.addEventListener("pointerdown", close, true);
    return () => window.removeEventListener("pointerdown", close, true);
  }, [loadTip]);
  /* 换页时收起：触屏面板没有 mouseleave，不能让它飘在下一个页面上 */
  useEffect(() => { setLoadTip(null); }, [view]);

  /* 在跑 agent 会话数（导航/FAB 角标）：纯内存探针，无任务/文件 IO —— 角标是全站 UI，
     所以这个 5s 探针留在 App；任务表的轮询在工单页按 job 走（见 JobDetail） */
  useEffect(() => {
    let alive = true;
    const poll = () => {
      if (document.hidden || isIntranetOffline()) return;
      api<{ active: number; models?: Record<string, number> }>("/api/agent/active")
        .then((a) => {
          if (!alive) return;
          setRunning(a.active || 0);
          setActiveModels(a.models || null);
        })
        .catch(() => {});
    };
    poll();
    const onVis = () => { if (!document.hidden) poll(); };
    const onOnline = () => poll();
    document.addEventListener("visibilitychange", onVis);
    window.addEventListener("studio-intranet-online", onOnline);
    const tm = setInterval(poll, 5000);
    return () => {
      alive = false;
      clearInterval(tm);
      document.removeEventListener("visibilitychange", onVis);
      window.removeEventListener("studio-intranet-online", onOnline);
    };
  }, []);


  useEffect(() => {
    if (isDesktop && view === "assets") navigate("fx");
  }, [isDesktop, view]);


  const onJobDetail = !!jobParam;
  const onCanvasDetail = view === "canvas" && Boolean(param);
  const showAssistantPanel = (onJobDetail && !sampleForMember) || onCanvasDetail;

  const activeCollapsed = onCanvasDetail ? busState.canvasPanelCollapsed : collapsed;
  const setActiveCollapsed = useCallback((next: boolean) => {
    if (onCanvasDetail) setCanvasPanelCollapsed(next);
    else setCollapsed(next);
  }, [onCanvasDetail]);
  const toggleActiveCollapsed = useCallback(() => {
    if (onCanvasDetail) toggleCanvasPanel();
    else setCollapsed((c) => !c);
  }, [onCanvasDetail]);

  /* 画布详情页全局 ⌘J / Ctrl+J 折叠/展开左侧 Agent 面板（在画布与 ChatView 输入框内均可触发） */
  useEffect(() => {
    if (!onCanvasDetail || !isDesktop) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.isComposing || e.altKey || e.shiftKey) return;
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "j") {
        e.preventDefault();
        toggleCanvasPanel();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onCanvasDetail, isDesktop]);

  /* 桌面侧栏滑块指示器：追踪当前激活 NavItem，切路由时顺滑上下滑移 */
  const navRef = useRef<HTMLElement | null>(null);
  const [navPill, setNavPill] = useState<{ y: number; x: number; w: number; h: number; ready: boolean }>({
    y: 0, x: 0, w: 0, h: 0, ready: false,
  });
  const measureNavPill = useCallback((animate: boolean) => {
    const nav = navRef.current;
    if (!nav) return;
    const act = nav.querySelector<HTMLElement>('[data-nav-active="1"]');
    if (!act) {
      setNavPill((s) => (s.h === 0 ? s : { y: 0, x: 0, w: 0, h: 0, ready: false }));
      return;
    }
    setNavPill((prev) => ({
      x: act.offsetLeft,
      y: act.offsetTop,
      w: act.offsetWidth,
      h: act.offsetHeight,
      ready: animate && prev.h > 0,
    }));
  }, []);
  useLayoutEffect(() => {
    measureNavPill(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [view, param, navCollapsed, isDesktop, moreNavOpen]);
  useEffect(() => {
    const nav = navRef.current;
    if (!nav || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => measureNavPill(false));
    ro.observe(nav);
    return () => ro.disconnect();
  }, [measureNavPill]);

  /* Toast 对称退场 */
  const [closingToasts, setClosingToasts] = useState<Record<number, true>>({});
  const requestDismissToast = useCallback((id: number) => {
    const reduced = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduced) { dismissToast(id); return; }
    setClosingToasts((m) => (m[id] ? m : { ...m, [id]: true }));
    window.setTimeout(() => {
      dismissToast(id);
      setClosingToasts((m) => {
        if (!m[id]) return m;
        const next = { ...m };
        delete next[id];
        return next;
      });
    }, 155);
  }, []);

  const lastOpenSeq = useRef(busState.openSeq);
  useEffect(() => {
    if (busState.openSeq !== lastOpenSeq.current) {
      lastOpenSeq.current = busState.openSeq;
      if (isDesktop && showAssistantPanel && activeCollapsed) {
        setActiveCollapsed(false);
      }
    }
  }, [busState.openSeq, isDesktop, showAssistantPanel, activeCollapsed, setActiveCollapsed]);

  const minMainWidth = onCanvasDetail ? 420 : 360;
  const minPanelWidth = onCanvasDetail ? 280 : 260;
  const maxPanelCap = onCanvasDetail ? 560 : 800;
  /* 窄桌面屏（768..960px）在节点画布页自动收起左侧主导航，并在极窄时收起 Agent 面板以保住 >=420px 画布宽度 */
  const navEffCollapsed = navCollapsed || (isDesktop && onCanvasDetail && workspaceWidth < 960);
  const navMax = Math.max(
    140,
    Math.min(360, workspaceWidth - minMainWidth - (isDesktop && showAssistantPanel ? (activeCollapsed ? 52 : panelSize ?? 392) : 0)),
  );
  const navWidth = navEffCollapsed ? 54 : navSize === null ? 172 : Math.min(navMax, Math.max(140, navSize));
  const availableForPanel = Math.max(0, workspaceWidth - navWidth - minMainWidth);
  const panelEffCollapsed =
    activeCollapsed || (isDesktop && onCanvasDetail && availableForPanel < minPanelWidth);
  const panelMax = Math.min(maxPanelCap, Math.max(onCanvasDetail ? minPanelWidth : 260, availableForPanel));
  const rawPanelWidth = panelSize === null ? 392 : Math.max(minPanelWidth, panelSize);
  const panelWidth = panelEffCollapsed ? 52 : Math.min(panelMax, Math.max(Math.min(minPanelWidth, panelMax), rawPanelWidth));

  /* 助手面板挂在工单详情页与节点画布详情页（左侧可折叠面板）：离开即卸载，
     画布页按 cid 隔离 key，切换画布 A→B 时同步清零会话/流状态避免跨画布串联 */
  const panelKey = onCanvasDetail ? `canvas:${param}` : onJobDetail ? "job-dock" : "dock";
  const panelNode = (
    <Suspense fallback={<div className="flex h-full items-center justify-center text-ink4"><DelayedSpinner size={18} /></div>}>
      <ChatView
        key={panelKey}
        visible={!panelEffCollapsed}
        navigate={navigate}
        onOpenJob={(j) => navigate("jobs", j)}
        onToggleCollapsed={isDesktop ? toggleActiveCollapsed : undefined} />
    </Suspense>
  );

  return (
    <PageTitle title={routeTitle(view, param, route.sub)}>
    <div ref={workspaceRef} className={`flex h-full bg-bg pt-[env(safe-area-inset-top)] ${isDesktop ? "flex-row" : "flex-col"}`}>

      <aside style={{ width: navWidth, display: isDesktop ? undefined : "none" }} className="panel-resizable glass-sidebar relative hidden shrink-0 flex-col border-r border-line transition-[width] duration-200 ease-out md:flex">
        <ResizeHandle edge="right" label="导航栏宽度" min={54} max={navMax}
          onResizeStart={() => () => { setNavSize(navSize); setNavCollapsed(navCollapsed); }}
          onResize={size => {
            setNavCollapsed(size <= 110);
            if (size > 110) setNavSize(Math.max(140, size));
          }}
          onReset={() => { setNavSize(null); setNavCollapsed(false); }} />
        <div className={`flex h-[54px] border-b border-line items-center ${navEffCollapsed ? "flex-col justify-center gap-0.5 px-0" : "gap-2.5 px-3"}`}>
          <Logo className="h-7 w-7 shrink-0 rounded-[8px] ring-1 ring-line" />
          {!navEffCollapsed ? (
            <>
              <div className="min-w-0 flex-1 leading-tight">
                <div className="truncate text-[14px] font-bold tracking-[-0.02em] text-ink font-brand">admuse studio</div>
                <div className="truncate text-[10px] text-ink4">video agent workbench</div>
              </div>
              <button onClick={toggleNav} title="收起导航（图标模式）"
                className="flex h-6 w-6 shrink-0 items-center justify-center rounded-lg text-ink4 transition hover:bg-press hover:text-ink">
                <Icon name="chevron" size={13} className="-rotate-90" />
              </button>
            </>
          ) : (
            <button onClick={toggleNav} title="展开导航"
              className="flex h-4 items-center justify-center text-ink4 transition hover:text-ink">
              <Icon name="chevron" size={11} className="rotate-90" />
            </button>
          )}
        </div>
        <nav ref={navRef} className="relative flex-1 space-y-0.5 overflow-auto p-2">
          {navPill.h > 0 && (
            <span
              aria-hidden
              className="pointer-events-none absolute left-0 top-0 rounded-[10px] bg-accs"
              style={{
                width: navPill.w,
                height: navPill.h,
                transform: `translate3d(${navPill.x}px, ${navPill.y}px, 0)`,
                transition: navPill.ready
                  ? "transform 260ms cubic-bezier(0.32, 0.72, 0, 1), width 260ms cubic-bezier(0.32, 0.72, 0, 1), height 260ms cubic-bezier(0.32, 0.72, 0, 1)"
                  : "none",
              }}
            />
          )}

          <NavItem active={view === "chat"} pillOwned={navPill.h > 0} icon="chat" label="对话" iconOnly={navEffCollapsed} to={["chat"]}
            badge={busState.running > 0 ? busState.running : undefined}
            badgeTip={{ onEnter: (el) => showLoadTip(el), onLeave: hideLoadTip, onTap: (el) => showLoadTip(el, true) }}
            pulse={busState.live} />
          {navCanJobs && <NavItem active={view === "jobs" && !param} pillOwned={navPill.h > 0} icon="film" label="工单" iconOnly={navEffCollapsed} to={["jobs"]} />}

          {navEffCollapsed ? (
            <div className="mx-2.5 my-2 border-t border-line" />
          ) : (
            <div className="cursor-default px-3 pb-1 pt-4 text-[10.5px] font-semibold tracking-[0.06em] text-ink4">资产库</div>
          )}
          <NavItem active={view === "samples" && !param} pillOwned={navPill.h > 0} icon="book" label="样本" iconOnly={navEffCollapsed} to={["samples"]} />
          <NavItem active={view === "personas"} pillOwned={navPill.h > 0} icon="user" label="人设" title="一人一档 · 两张参考图" iconOnly={navEffCollapsed} to={["personas"]} />
          <NavItem active={view === "fx"} pillOwned={navPill.h > 0} icon="sparkle" label="特效" title="特效 · 花字库" iconOnly={navEffCollapsed} to={["fx"]} />
          <NavItem active={view === "sfx"} pillOwned={navPill.h > 0} icon="speaker" label="音效" iconOnly={navEffCollapsed} to={["sfx"]} />
          <NavItem active={view === "bgm"} pillOwned={navPill.h > 0} icon="music" label="BGM" title="BGM 库" iconOnly={navEffCollapsed} to={["bgm"]} />
          <NavItem active={view === "skills"} pillOwned={navPill.h > 0} icon="sparkle" label="技能" title="技能管理：上传 / 新建 / 编辑 SKILL.md" iconOnly={navEffCollapsed} to={["skills"]} />

          {navCanCanvas && (navEffCollapsed ? (
            <>
              <div className="mx-2.5 my-2 border-t border-line" />
              <button
                type="button"
                onClick={() => setMoreNavOpen((o) => !o)}
                aria-expanded={moreNavOpen}
                title="更多"
                className="flex w-full items-center justify-center rounded-[10px] py-1.5 text-ink4 transition hover:bg-raise hover:text-ink2">
                <Icon name="more" size={15} />
              </button>
              {moreNavOpen && (
                <NavItem active={view === "canvas"} pillOwned={navPill.h > 0} icon="canvas" label="画布" title="无限画布" iconOnly to={["canvas"]} />
              )}
            </>
          ) : (
            <div className="pt-2">
              <button
                type="button"
                onClick={() => setMoreNavOpen((o) => !o)}
                aria-expanded={moreNavOpen}
                className="flex w-full items-center justify-between rounded-[8px] px-3 py-1.5 text-[11px] font-medium text-ink4 transition hover:bg-raise hover:text-ink2">
                <span>更多</span>
                <Icon name="chevron" size={11} className={`transition-transform duration-150 ${moreNavOpen ? "rotate-180" : ""}`} />
              </button>
              {moreNavOpen && (
                <div className="mt-0.5 space-y-0.5">
                  <NavItem active={view === "canvas"} pillOwned={navPill.h > 0} icon="canvas" label="画布" title="无限画布" iconOnly={false} to={["canvas"]} />
                </div>
              )}
            </div>
          ))}
        </nav>
        <div className={`border-t border-line ${navEffCollapsed ? "space-y-1.5 px-1.5 py-2" : "space-y-1.5 p-2"}`}>
          {!pwa.isStandalone && !pwa.dismissed && !navEffCollapsed && (
            <div
              role="button"
              tabIndex={0}
              onClick={() => { dismissPwaBanner(); handleDesktopInstall(false); }}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  dismissPwaBanner();
                  handleDesktopInstall(false);
                }
              }}
              className="group cursor-pointer rounded-[11px] border border-acc/20 bg-accs/60 px-2.5 py-2 transition hover:border-acc/40 hover:bg-accs">
              <div className="flex items-center gap-1.5">
                <Icon name="monitor" size={13} className="shrink-0 text-acc" />
                <span className="min-w-0 flex-1 truncate text-[12px] font-semibold leading-4 text-accd">安装桌面应用</span>
                <button
                  type="button"
                  aria-label="收起安装提示"
                  title="关闭后可在个人设置里随时打开"
                  onClick={(e) => { e.stopPropagation(); dismissPwaBanner(); }}
                  className="flex h-4 w-4 shrink-0 items-center justify-center rounded-full text-ink4 transition hover:bg-press hover:text-ink2">
                  <Icon name="close" size={10} />
                </button>
              </div>
              <div className="mt-0.5 truncate text-[10.5px] leading-4 text-ink3">
                {pwa.canInstall ? "一键安装 · 独立窗口运行" : "固定到程序坞或桌面"}
              </div>
            </div>
          )}


          <button onClick={openLogin}
            title="设置：模型、通知与外观"
            className={`flex w-full items-center gap-2.5 rounded-[10px] py-1.5 text-[13px] transition hover:bg-raise ${navEffCollapsed ? "justify-center" : "px-2.5"}`}>
            {userName ? (
              <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-accs text-[11px] font-semibold text-accd">
                {userName.slice(0, 1).toUpperCase()}
              </span>
            ) : (
              <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-press text-ink4">
                <Icon name="user" size={14} />
              </span>
            )}
            {!navEffCollapsed && (
              <>
                <span className={`min-w-0 flex-1 truncate text-left ${userName ? "font-medium text-ink" : "text-ink3"}`}>
                  {userName || "设置"}
                </span>
                <Icon name="sliders" size={13.5} className="shrink-0 text-ink4" />
              </>
            )}
          </button>
        </div>
      </aside>


      {isDesktop && showAssistantPanel && (() => {
        const canvasBusy = onCanvasDetail && Boolean(busState.canvasAgentBusy?.cid === param && busState.canvasAgentBusy.busy);
        const railLive = busState.live || canvasBusy;
        const canvasSelCount = onCanvasDetail && busState.canvasSelection.cid === param ? busState.canvasSelection.items.length : 0;
        const railBadge = onCanvasDetail ? canvasSelCount : busState.running;
        return (
        <div style={{ width: panelWidth }} className="panel-resizable relative min-w-0 flex-none border-r border-line bg-card transition-[width] duration-200 ease-out">
          <ResizeHandle edge="right" label={onCanvasDetail ? "Agent 面板宽度" : "助手对话宽度"} min={52} max={panelMax}
            onResizeStart={() => () => { setPanelSize(panelSize); setActiveCollapsed(activeCollapsed); }}
            onResize={size => {
              setActiveCollapsed(size <= 160);
              if (size > 160) setPanelSize(Math.max(minPanelWidth, size));
            }}
            onReset={() => { setPanelSize(null); setActiveCollapsed(false); }} />
          <div className={`h-full w-full ${panelEffCollapsed ? "hidden" : ""}`}>{panelNode}</div>
          {panelEffCollapsed && (
            <button onClick={toggleActiveCollapsed} title={onCanvasDetail ? "展开 Agent 面板 (⌘J)" : "展开助手面板"}
              className="group flex h-full w-full flex-col items-center gap-3 py-4 transition hover:bg-raise/60">
              <span className={`relative flex h-9 w-9 items-center justify-center rounded-[10px] transition ${railLive ? "bg-accs text-accd" : "bg-raise text-ink3 group-hover:text-ink"}`}>
                <Icon name={onCanvasDetail ? "sparkles" : "chat"} size={17} />
                {railLive && <span className="fab-dot absolute -right-0.5 -top-0.5 h-2.5 w-2.5 rounded-full border-2 border-card bg-acc" />}
                {railBadge > 0 && !railLive && (
                  <span className="absolute -right-1.5 -top-1.5 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-acc px-0.5 font-mono text-[9px] font-medium text-white">
                    {railBadge}
                  </span>
                )}
              </span>
              <span className="text-[10px] font-medium text-ink4 [writing-mode:vertical-lr]">{onCanvasDetail ? "Agent" : "助手"}</span>
            </button>
          )}
        </div>
        );
      })()}

      {/* 工单画布（桌面 + 移动） */}
      <main className="flex min-h-0 min-w-0 flex-1 flex-col bg-bg">
        {conn.offline && (
          <div role="status" aria-live="polite"
            className="flex shrink-0 flex-wrap items-center gap-2.5 border-b border-warn/25 bg-warns/90 px-3.5 py-2 text-[12.5px] leading-5 text-ink backdrop-blur-md">
            <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-warn/20 text-warnd">
              <Icon name="alert" size={12} />
            </span>
            <div className="min-w-0 flex-1">
              <span className="font-semibold text-warnd">无法连接 studio 服务</span>
              <span className="ml-1.5 text-ink2">
                请确认后端服务在运行，恢复后将自动重连{conn.fromCache ? "（当前展示上次离线快照）" : "（当前为本地离线视图）"}
              </span>
            </div>
            <Button size="sm" variant="secondary" icon="replay" disabled={conn.checking}
              className="shrink-0" onClick={() => void probeIntranet(false)}>
              {conn.checking ? "重连中…" : "立即重连"}
            </Button>
          </div>
        )}
        <div key={view === "chat" ? "main-chat" : `main-net-${netRev}`} className="min-h-0 min-w-0 flex-1">
        <Suspense fallback={<div className="flex h-full items-center justify-center text-ink4"><DelayedSpinner size={18} /></div>}>
        <BootReady />
        {view === "chat" && (


          <ChatView sid={route.param} agentTaskId={route.sub === "agents" ? route.sub2 : undefined}
            draftText={replicaDraft?.text} draftSeq={replicaDraft?.seq}
            draftSelect={replicaDraft?.select} draftModel={replicaDraft?.model}
            onConsumeDraft={(seq) => setReplicaDraft((cur) => (cur && cur.seq === seq ? undefined : cur))}
            navigate={navigate}
            onOpenJob={(j) => navigate("jobs", j)} canvasFollow={false} />
        )}
        {viewCanJobs && view === "jobs" && !param && <JobsView navigate={navigate} />}
        {view === "jobs" && param && !sampleIdOf(param) && <JobDetail key={param} job={param} navigate={navigate} />}

        {/* 样本页对所有账号开放；无工单编辑权限时只读（写接口服务端拒绝） */}
        {view === "samples" && !param && <SamplesView navigate={navigate} />}
        {view === "samples" && param && <JobDetail key={param} job={sampleToken(param)} navigate={navigate} />}

        {view === "fx" && <AssetsView key="v-fx" navigate={navigate} tab="fx" />}
        {view === "sfx" && <AssetsView key="v-sfx" navigate={navigate} tab="sfx" />}
        {view === "bgm" && <AssetsView key="v-bgm" navigate={navigate} tab="bgm" />}
        {view === "assets" && <AssetsView navigate={navigate} />}
        {/* 人设库（#/personas[/:id]）：两图卡片，:id 直达档案弹层 */}
        {view === "personas" && <PersonasView openId={param} navigate={navigate} />}
        {view === "skills" && <SkillsView />}
        {viewCanCanvas && view === "canvas" && <NodeCanvasView cid={param} navigate={navigate} />}
        </Suspense>
        </div>
      </main>


      {!isDesktop && (
        <>
          {!onJobDetail && !onCanvasDetail && !pwa.isStandalone && !pwa.dismissed && (pwa.canInstall || pwa.isIos) && (
            <div className="glass-bar flex shrink-0 items-center gap-2.5 border-t border-line px-3.5 py-2">
              <Logo className="h-7 w-7 shrink-0 rounded-[8px] ring-1 ring-line" />
              <div className="min-w-0 flex-1">
                <div className="truncate text-[12.5px] font-semibold tracking-[-0.01em] leading-4 text-ink">添加到主屏幕</div>
                <div className="truncate text-[11px] leading-4 text-ink4">独立全屏运行，随时跟进视频生产进度</div>
              </div>
              <Button variant="primary" size="sm" className="rounded-full px-3"
                onClick={() => { dismissPwaBanner(); if (pwa.canInstall) void promptPwaInstall(); else openLogin(); }}>
                {pwa.canInstall ? "安装" : "步骤"}
              </Button>
              <button type="button" aria-label="不再提示安装" title="关闭提示" onClick={dismissPwaBanner}
                className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-ink4 transition hover:bg-press hover:text-ink2">
                <Icon name="close" size={13} />
              </button>
            </div>
          )}

          <nav
            className="glass-bar flex shrink-0 items-stretch border-t border-line"
            style={{ height: "calc(50px + env(safe-area-inset-bottom))", paddingBottom: "env(safe-area-inset-bottom)" }}>
            {/* iOS 5 栏底导：样本与技能收进「资产」总入口宫格，不再 7 栏挤满屏 */}
            <TabItem active={view === "chat"} icon="chat" label="对话" to={["chat"]}
              badge={busState.running > 0 ? busState.running : undefined} badgeZero
              longPress={(el) => showLoadTip(el, true)} pulse={busState.live} />
            {navCanJobs && <TabItem active={view === "jobs"} icon="film" label="工单" to={["jobs"]} />}
            <TabItem active={view === "assets" || view === "samples" || view === "skills" || view === "fx" || view === "sfx" || view === "bgm"
              || view === "personas" || view === "canvas"} icon="box" label="资产" to={["assets"]} />
            <TabItem active={false} icon="user" label="设置" onClick={openLogin}
              avatar={userName ? userName.slice(0, 1).toUpperCase() : undefined} />
          </nav>

          {showAssistantPanel && (
            <Suspense fallback={null}>
              <MobileAssistant navigate={navigate} onOpenJob={(j) => navigate("jobs", j)} />
            </Suspense>
          )}
        </>
      )}


      {loginOpen && (
        <Modal title="设置"
          subtitle={authUser ? `当前用户：${authUser}` : "本地工作台"}
          onClose={() => setLoginOpen(false)}
          footer={
            <Button variant="secondary" size="sm" onClick={() => setLoginOpen(false)}>关闭</Button>
          }>
          <div className="space-y-2.5">
            <div className="flex items-center justify-between gap-3 rounded-2xl border border-line bg-raise/60 px-3.5 py-2">
              <span className="text-[12.5px] text-ink3">外观主题</span>
              <ThemeSwitch />
            </div>

            <Suspense fallback={<div className="flex justify-center py-4 text-ink4"><DelayedSpinner size={16} /></div>}>
              <ModelSettings />
            </Suspense>

            {navCanCanvas && (
              <div className="flex flex-wrap gap-1.5">
                <a href="#/canvas" onClick={() => setLoginOpen(false)}
                  title="画布：无限节点画布工作台"
                  className="inline-flex items-center gap-1.5 rounded-full border border-line bg-raise/60 px-2.5 py-1 text-[11.5px] font-medium text-ink2 transition hover:border-acc/40 hover:text-accd">
                  <Icon name="canvas" size={12.5} className="shrink-0 text-acc" />画布
                </a>
              </div>
            )}

            <div className="rounded-2xl border border-line bg-raise/60">
              <NotifyChannelRow
                icon="bell"
                title="浏览器通知"
                channel="browser"
                enabled={notify.browser.enabled}
                scenes={notify.browser.scenes}
                subtitle={
                  !notify.browser.enabled
                    ? "桌面弹窗、提示音与标签页闪烁"
                    : notify.requesting
                      ? "请在浏览器权限提示中点「允许」…"
                      : !Object.values(notify.browser.scenes).some(Boolean)
                        ? "请在下方点选需要提醒的场景"
                        : !notify.secureContext
                          ? "提示音与标题闪烁已开启 · 弹窗需 HTTPS"
                          : notify.osReady
                            ? "系统弹窗与提示音已就绪"
                            : notify.permission === "denied"
                              ? "弹窗权限已拦截 · 保留提示音与标题闪烁"
                              : "提示音已开启 · 点右侧「授权」开启桌面弹窗"
                }
                testLabel={
                  notify.secureContext && notify.supported && notify.permission === "default" && !notify.requesting
                    ? "授权"
                    : "测试"
                }
                onToggle={() => toggleNotifyChannel("browser")}
                onTest={() => sendTestNotification(0)}
              />
            </div>

            {pwa.updateReady && (
              <button
                onClick={() => { setLoginOpen(false); applyPwaUpdate(); }}
                className="flex w-full items-center gap-3 rounded-2xl border border-acc/35 bg-accs px-3.5 py-2.5 text-left transition hover:border-acc">
                <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-[10px] bg-card text-acc shadow-xs">
                  <Icon name="replay" size={15} />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-[13px] font-semibold leading-5 text-ink">发现新版本已就绪</span>
                  <span className="block truncate text-[11px] leading-4 text-ink3">点击刷新即可切换到最新版本</span>
                </span>
                <span className="shrink-0 rounded-full bg-acc px-2.5 py-0.5 text-[11.5px] font-medium text-white">刷新</span>
              </button>
            )}

            {!pwa.isStandalone && (
              <button
                type="button"
                onClick={() => handleDesktopInstall(true)}
                className="flex w-full items-center gap-3 rounded-2xl border border-line bg-raise/60 px-3.5 py-2.5 text-left transition hover:bg-card">
                <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-[10px] bg-accs text-acc">
                  <Icon name={pwa.canInstall ? "download" : "monitor"} size={15} />
                </span>
                <span className="min-w-0 flex-1">
                  <span className="block text-[13px] font-medium leading-5 text-ink">安装 admuse studio 应用</span>
                  <span className="block truncate text-[11px] leading-4 text-ink4">独立窗口运行，无地址栏干扰</span>
                </span>
                <span className="shrink-0 rounded-full bg-accs px-2.5 py-0.5 text-[11.5px] font-semibold text-accd">
                  {pwa.canInstall ? "安装" : "查看步骤"}
                </span>
              </button>
            )}
          </div>
        </Modal>
      )}

      {installGuideOpen && (
        <Modal
          title="安装 admuse studio 桌面应用"
          subtitle="独立桌面窗口 · 固定到程序坞或任务栏"
          onClose={() => setInstallGuideOpen(false)}
          footer={
            pwa.canInstall ? (
              <>
                <Button variant="primary" size="sm" icon="download"
                  onClick={() => { setInstallGuideOpen(false); void promptPwaInstall(); }}>
                  立即一键安装
                </Button>
                <Button variant="secondary" size="sm" onClick={() => setInstallGuideOpen(false)}>关闭</Button>
              </>
            ) : (
              <Button variant="secondary" size="sm" onClick={() => setInstallGuideOpen(false)}>知道了</Button>
            )
          }>
          <div className="space-y-3">
            <div className="flex items-center gap-3 rounded-2xl bg-raise/70 px-3.5 py-3">
              <Logo className="h-10 w-10 shrink-0 rounded-[10px] ring-1 ring-line" />
              <div className="min-w-0 flex-1">
                <div className="truncate text-[14px] font-semibold text-ink">admuse studio · 桌面工作台</div>
                <div className="truncate text-[11.5px] text-ink4">无浏览器地址栏干扰 · Cmd/Alt+Tab 独立切换 · 对话完成系统提醒</div>
              </div>
            </div>

            <div className="space-y-2 rounded-2xl border border-line bg-raise/50 px-3.5 py-3 text-[12.5px] leading-5 text-ink2">
              {pwa.isIos ? (
                <>
                  <div className="font-semibold text-ink">Safari 添加到主屏幕</div>
                  <p>在 Safari 顶部工具栏点 <strong>分享按钮</strong>，选择 <strong>「添加到主屏幕」</strong> 并点击 <strong>「添加」</strong>，即可全屏独立运行。</p>
                </>
              ) : pwa.desktopBrowser === "safari" ? (
                <>
                  <div className="font-semibold text-ink">macOS Safari 安装步骤</div>
                  <p>1. 点击屏幕顶部菜单栏 <strong>「文件」→「添加到程序坞…」</strong>（或点工具栏右侧 <strong>分享按钮 →「添加到程序坞」</strong>）。</p>
                  <p>2. 确认名称为「admuse studio」后点击 <strong>「添加」</strong>，即可从程序坞（Dock）或启动台独立打开。</p>
                </>
              ) : pwa.desktopBrowser === "edge" ? (
                <>
                  <div className="font-semibold text-ink">Microsoft Edge 安装步骤</div>
                  {pwa.secureContext ? (
                    <p>点击地址栏右侧 <strong>「应用可用」安装图标</strong>，或点右上角 <strong>「⋯」→「应用」→「将此站点作为应用安装」</strong>（若已安装过，点地址栏右侧「在应用中打开」即可）。</p>
                  ) : (
                    <p>点击右上角 <strong>「⋯」→「应用」→「将此站点作为应用安装」</strong>，即可作为无地址栏独立桌面窗口运行。</p>
                  )}
                </>
              ) : pwa.desktopBrowser === "firefox" ? (
                <>
                  <div className="font-semibold text-ink">浏览器兼容提示</div>
                  <p>Firefox 桌面版暂不支持原生 PWA 独立窗口安装。建议使用 <strong>Chrome、Edge 或 macOS Safari</strong> 打开当前页面进行安装。</p>
                </>
              ) : (
                <>
                  <div className="font-semibold text-ink">Chrome / Chromium 安装步骤</div>
                  {pwa.secureContext ? (
                    <>
                      <p>1. 点击浏览器地址栏右侧的 <strong>安装图标</strong>（显示器带向下箭头），或点击右上角 <strong>「⋮」→「投放、保存和分享」→「安装页面为应用…」</strong>。</p>
                      <p>2. 若此前已安装过 admuse studio，地址栏右侧会显示 <strong>「在应用中打开」</strong>，点击即可直接切到桌面应用（也可在系统启动台或 <code className="rounded bg-press px-1 py-0.5 text-[11.5px]">chrome://apps</code> 中打开）。</p>
                    </>
                  ) : (
                    <>
                      <p>1. 当前通过 HTTP 地址访问，浏览器不会自动弹出安装器；请点击右上角 <strong>「⋮」→「投放、保存和分享」→「创建快捷方式…」</strong>。</p>
                      <p>2. 勾选弹窗中的 <strong>「在窗口中打开」</strong> 后点击创建，即可固定到程序坞或任务栏独立窗口运行。</p>
                    </>
                  )}
                </>
              )}
            </div>
          </div>
        </Modal>
      )}

      {busState.toasts.length > 0 && (
        <div
          className="pointer-events-none fixed inset-x-3 z-[80] flex flex-col items-center gap-2 md:inset-x-auto md:bottom-5 md:right-5 md:items-end"
          style={!isDesktop ? { bottom: "calc(58px + env(safe-area-inset-bottom))" } : undefined}>
          {busState.toasts.map((t) => (
            <div key={t.id} role="status"
              className={`${closingToasts[t.id] ? "toast-out" : "toast-in"} glass-pop pointer-events-auto flex max-w-[min(420px,100%)] items-center gap-2.5 rounded-2xl border border-line px-4 py-2.5 text-[13px] text-ink shadow-pop`}>
              <span className="min-w-0 flex-1">{t.msg}</span>
              {t.action && (
                <button type="button"
                  onClick={() => { requestDismissToast(t.id); t.action!.fn(); }}
                  className="shrink-0 rounded-full bg-accs px-2.5 py-1 text-[12px] font-semibold text-accd transition hover:bg-acc hover:text-white">
                  {t.action.label}
                </button>
              )}
              <button type="button" aria-label="关闭提示" onClick={() => requestDismissToast(t.id)}
                className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-ink4 transition hover:bg-press hover:text-ink2">
                <Icon name="close" size={12} />
              </button>
            </div>
          ))}
        </div>
      )}

      {loadTip && <InstanceLoadTip pos={loadTip} running={busState.running} models={activeModels} runs={groupRuns} />}

      {busState.confirmModal && (
        <ConfirmDialog
          {...busState.confirmModal}
          onConfirm={() => resolveConfirm(true)}
          onCancel={() => resolveConfirm(false)}
        />
      )}
    </div>
    </PageTitle>
  );
}

/* 触摸长按：不新增点击区域，普通点按仍是正常导航；按下 500ms 才展开实例面板。
   拖动 / 松开 / 移出都取消，避免滑动列表时误触。 */
function useLongPress(action?: (anchor: HTMLElement) => void) {
  const timer = useRef(0);
  const fired = useRef(false);
  const origin = useRef({ x: 0, y: 0 });
  useEffect(() => () => { if (timer.current) window.clearTimeout(timer.current); }, []);
  const stop = () => { if (timer.current) { window.clearTimeout(timer.current); timer.current = 0; } };
  if (!action) return {};
  return {
    onPointerDown: (e: { pointerType?: string; clientX: number; clientY: number; currentTarget: HTMLElement }) => {
      if (e.pointerType === "mouse") return;
      origin.current = { x: e.clientX, y: e.clientY };
      fired.current = false;
      stop();
      /* currentTarget 在事件分发结束后会被清空，先留下引用再启用定时器 */
      const anchor = e.currentTarget;
      timer.current = window.setTimeout(() => { fired.current = true; action(anchor); }, 500);
    },
    onPointerMove: (e: { clientX: number; clientY: number }) => {
      if (timer.current && (Math.abs(e.clientX - origin.current.x) > 8 || Math.abs(e.clientY - origin.current.y) > 8)) stop();
    },
    onPointerUp: stop,
    onPointerLeave: stop,
    onPointerCancel: stop,
    /* 长按已经展开过：跟着来的那次 click 不跳页（否则会马上离开当前页） */
    onClickCapture: (e: { preventDefault: () => void; stopPropagation: () => void }) => {
      if (!fired.current) return;
      fired.current = false;
      e.preventDefault();
      e.stopPropagation();
    },
    onContextMenu: (e: { preventDefault: () => void }) => {
      if (fired.current || timer.current) e.preventDefault();
    },
  };
}

/* 真锚点（href=#/view）：Ctrl/Cmd+click、中键开新标签，普通点击走 hash 原生导航 */
function NavItem({ active, pillOwned, icon, label, badge, pulse, to, title, iconOnly, badgeTip }: {
  active: boolean; pillOwned?: boolean; icon: string; label: string; badge?: number; pulse?: boolean;
  to: [string, string?]; title?: string; iconOnly?: boolean;
  /* 鼠标悬停展开实例面板；触屏按住（长按）展开。数字为 0 也留一个淡色 0 作提示 */
  badgeTip?: { onEnter: (anchor: HTMLElement) => void; onLeave: () => void; onTap: (anchor: HTMLElement) => void };
}) {
  const count = badge != null && badge > 0 ? badge : null;
  const badgeHover = badgeTip ? {
    onPointerEnter: (e: { pointerType: string; currentTarget: HTMLElement }) => {
      if (e.pointerType === "mouse") badgeTip.onEnter(e.currentTarget);
    },
    onPointerLeave: (e: { pointerType: string }) => {
      if (e.pointerType === "mouse") badgeTip.onLeave();
    },
  } : {};
  const longPress = useLongPress(badgeTip?.onTap);
  const badgeNode = (iconOnly: boolean) => (count != null || badgeTip) ? (
    <span {...badgeHover}
      className={iconOnly
        ? `absolute -right-1 -top-1 flex h-3.5 min-w-[14px] items-center justify-center rounded-full px-0.5 font-mono text-[9px] font-medium ${count != null ? "bg-acc text-white" : "bg-press text-ink4"}`
        : `flex h-[18px] min-w-[18px] items-center justify-center rounded-full px-1 font-mono text-[10px] font-semibold ${count != null ? "bg-acc text-white" : "bg-press text-ink4"}`}>
      {count ?? 0}
    </span>
  ) : null;
  return (
    <a
      {...longPress}
      href={hashPath(to[0], to[1])}
      title={title || label}
      data-nav-active={active ? "1" : undefined}
      className={`relative flex w-full items-center rounded-[10px] py-2 text-[13px] transition duration-150 ${
        iconOnly ? "justify-center" : "gap-2.5 px-3"} ${
        active ? `${pillOwned ? "" : "bg-accs "}font-semibold text-accd` : "text-ink3 hover:bg-raise hover:text-ink"}`}>
      <Icon name={icon} size={16} className={active ? "text-acc" : "text-ink4"} />
      {!iconOnly && <span className="flex-1 text-left tracking-[-0.01em]">{label}</span>}
      {iconOnly ? (
        <>
          {pulse && <span className="fab-dot absolute -right-0.5 -top-0.5 h-2 w-2 rounded-full border-2 border-card bg-acc" />}
          {badgeNode(true)}
        </>
      ) : (
        <>
          {pulse && <span className="fab-dot h-1.5 w-1.5 rounded-full bg-acc" />}
          {badgeNode(false)}
        </>
      )}
    </a>
  );
}

/* 对话角标悬浮面板：只读两个现成口径 —— 在跑会话按模型（/api/agent/active）与
   在跑会话按分组（/api/sessions 的运行中范围）。纯展示，不拦鼠标（pointer-events-none）。 */
function InstanceLoadTip({ pos, running, models, runs }: {
  pos: { left: number; top?: number; bottom?: number }; running: number; runs: [string, number][] | null;
  models: Record<string, number> | null;
}) {
  const modelRows = Object.entries(models || {})
    .map(([name, n]) => [name.replace(/^user:[^:]+:/, ""), n] as [string, number])
    .sort((a, b) => b[1] - a[1]);
  /* 面板高度要稳（靠左侧栏定位），多模型时只列前 5 个，其余归一行计数 */
  const shown = modelRows.slice(0, 5);
  const rest = modelRows.slice(5).reduce((sum, [, n]) => sum + n, 0);
  const figure = "select-text cursor-text font-mono text-ink2";
  return (
    <div role="tooltip" aria-label="实例运行情况：在跑会话按模型与按分组"
      className="pointer-events-none fixed z-[60] w-[218px] rounded-2xl border border-line bg-card p-3 text-left shadow-pop"
      style={{ left: pos.left, top: pos.top, bottom: pos.bottom }}>
      <div className="mb-1.5 flex items-baseline justify-between gap-2">
        <span className="text-[11px] font-medium tracking-wide text-ink3">实例运行情况</span>
      </div>
      <div className="flex items-baseline justify-between gap-2 py-[3px]">
        <span className="text-[11px] leading-5 text-ink4">在跑会话</span>
        <span className={`${figure} text-[12px] leading-5`}>{running}</span>
      </div>
      {modelRows.length === 0
        ? <div className="pb-[3px] pl-2 text-[10px] leading-4 text-ink4">此刻没有会话在跑</div>
        : shown.map(([name, n]) => (
          <div key={name} className="flex items-baseline justify-between gap-2 py-[2px] pl-2">
            <span className="truncate text-[11px] leading-5 text-ink4" title={name}>{name}</span>
            <span className={`${figure} text-[11px] leading-5`}>{n}</span>
          </div>
        ))}
      {rest > 0 && (
        <div className="py-[2px] pl-2 text-[10px] leading-4 text-ink4">另有 {modelRows.length - shown.length} 个模型共 {rest} 个会话</div>
      )}
      <div className="mt-1.5 border-t border-line pt-1.5">
        <div className="pb-[2px] text-[10px] leading-4 text-ink4">按分组</div>
        {runs
          ? runs.map(([label, n]) => (
            <div key={label} className="flex items-baseline justify-between gap-2 py-[2px] pl-2">
              <span className="text-[11px] leading-5 text-ink4">{label}</span>
              <span className={`${figure} text-[11px] leading-5`}>{n}</span>
            </div>
          ))
          : <div className="pb-[3px] pl-2 text-[10px] leading-4 text-ink4">读取中…</div>}
      </div>
    </div>
  );
}

/* iOS TabBar 项：纯线性图标 + 10px 标签，无胶囊底块，轻触微缩放 */
function TabItem({ active, icon, label, to, badge, pulse, onClick, avatar, badgeZero, longPress }: {
  active: boolean; icon: string; label: string; to?: [string, string?];
  badge?: number; pulse?: boolean; onClick?: () => void; avatar?: string;
  /* 触屏没有悬停：按住这项（长按）弹出侧栏那个实例面板；普通点按仍是正常跳页 */
  badgeZero?: boolean; longPress?: (anchor: HTMLElement) => void;
}) {
  const count = badge != null && badge > 0 ? badge : null;
  const press = useLongPress(longPress);
  const body = (
    <>
      <span className="relative flex h-[24px] w-[28px] items-center justify-center">
        {avatar
          ? <span className={`flex h-[21px] w-[21px] items-center justify-center rounded-full text-[11px] font-semibold leading-none transition ${active ? "bg-acc text-white" : "bg-press text-ink3"}`}>{avatar}</span>
          : <Icon name={icon} size={21} className={`transition ${active ? "text-acc" : "text-ink4"}`} />}
        {pulse && <span className="fab-dot absolute right-0 top-0 h-1.5 w-1.5 rounded-full bg-acc" />}
        {(count != null || badgeZero) && (
          <span className={`absolute -right-1.5 -top-1 flex h-4 min-w-[16px] items-center justify-center rounded-full border-2 border-card px-0.5 font-mono text-[9px] font-semibold ${count != null ? "bg-acc text-white" : "bg-press text-ink4"}`}>
            {count ?? 0}
          </span>
        )}
      </span>
      <span className={`max-w-full truncate text-[10px] leading-[12px] tracking-[-0.01em] transition ${active ? "font-semibold text-acc" : "text-ink4"}`}>{label}</span>
    </>
  );
  const cls = "flex min-w-0 flex-1 flex-col items-center justify-center gap-[3px] outline-none transition-transform duration-150 active:scale-[0.92]";
  if (onClick) {
    return (
      <button type="button" {...press} onClick={onClick} title={label} aria-label={label} className={cls}>
        {body}
      </button>
    );
  }
  return (
    <a {...press} href={hashPath(to![0], to![1])} title={label} className={cls}>
      {body}
    </a>
  );
}
