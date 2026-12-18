import { Component, type ReactNode } from "react";
import { Button } from "@/components/ui";
import { isChunkLoadError, reloadOnce } from "@/lib/chunkReload";

/* 兜底：渲染或动态加载失败时整页不再空白——能自动刷新就刷一次，否则给出可点的提示 */
export default class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error) {
    if (isChunkLoadError(error)) reloadOnce();
  }

  render() {
    if (!this.state.error) return this.props.children;
    const stale = isChunkLoadError(this.state.error);
    return (
      <div className="studio-ambient-canvas relative flex h-dvh w-full items-center justify-center bg-bg p-6">
        <div className="panel-breathe max-w-[520px] rounded-[20px] border border-line bg-card/95 p-6 text-center shadow-lift backdrop-blur-sm">
          <div className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-2xl bg-raise text-ink2">
            <span className="text-[18px] font-semibold">!</span>
          </div>
          <div className="text-[16px] font-semibold tracking-[-0.01em] text-ink">{stale ? "页面已更新" : "这个页面打不开了"}</div>
          <div className="mt-2 text-[13px] leading-6 text-ink3">
            {stale
              ? "服务端刚发布过新版本，当前标签还在用旧文件。刷新一次就能回到最新版本。"
              : "渲染时出错了，刷新重试；如果一直这样，把下面的报错发给开发。"}
          </div>
          <Button variant="primary" className="mt-4" icon="replay"
            onClick={() => window.location.reload()}>
            刷新页面
          </Button>
          <details className="mt-4 rounded-xl bg-bg/60 p-2.5 text-left text-[12px] text-ink4">
            <summary className="cursor-pointer select-none font-medium text-ink3">报错详情</summary>
            <pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap break-all font-mono select-text cursor-text">{String(this.state.error?.stack || this.state.error)}</pre>
          </details>
        </div>
      </div>
    );
  }
}
