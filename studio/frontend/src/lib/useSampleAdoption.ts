import { useCallback, useEffect, useRef, useState } from "react";
import { adoptSample, sampleAdoptionStatus, type SampleAdoptionStatus } from "./api";
import { toast } from "./assistantBus";
import { hashPath } from "@/components/ui";

export type SampleButtonState = "checking" | "idle" | "busy" | "done" | "failed" | "unavailable";
const buttonState: Record<SampleAdoptionStatus["state"], SampleButtonState> = {
  not_added: "idle", adding: "busy", added: "done", failed: "failed",
};

export function useSampleAdoption(jobs: string[], visible: boolean) {
  const [states, setStates] = useState<Record<string, SampleButtonState>>({});
  const current = useRef(states);
  const epochs = useRef<Record<string, number>>({});
  const requests = useRef<Record<string, number>>({});
  const refreshRef = useRef<(all?: boolean) => void>(() => {});
  const submitting = useRef(new Set<string>());
  const key = [...new Set(jobs)].sort().join("\n");
  const update = useCallback((job: string, state: SampleButtonState) => {
    if (current.current[job] === state) return;
    current.current = { ...current.current, [job]: state };
    setStates(current.current);
  }, []);

  const check = useCallback(async (job: string, signal?: AbortSignal) => {
    const epoch = epochs.current[job] || 0;
    const request = requests.current[job] = (requests.current[job] || 0) + 1;
    const fresh = () => !signal?.aborted && epoch === (epochs.current[job] || 0)
      && request === requests.current[job];
    const ctl = new AbortController();
    const cancel = () => ctl.abort();
    if (signal?.aborted) ctl.abort();
    signal?.addEventListener("abort", cancel, { once: true });
    const timeout = window.setTimeout(cancel, 15_000);
    try {
      const result = await sampleAdoptionStatus(job, ctl.signal);
      if (fresh()) {
        // POST 刚发出而后台尚未接到时，旧的“未添加”不能覆盖本地点击态。
        if (!(result.state === "not_added" && submitting.current.has(job))) {
          update(job, buttonState[result.state]);
        }
      }
      return result;
    } catch (err) {
      if (fresh() && !submitting.current.has(job)) {
        update(job, "unavailable");
      }
      throw err;
    } finally {
      window.clearTimeout(timeout);
      signal?.removeEventListener("abort", cancel);
    }
  }, [update]);

  useEffect(() => {
    if (!visible || !key) return;
    const jobs = key.split("\n");
    const ctl = new AbortController();
    const inFlight = new Set<string>();
    const refresh = (all = false) => {
      if (document.hidden) return;
      for (const job of jobs) {
        const state = current.current[job];
        if (inFlight.has(job) || (!all && state && !["checking", "busy", "unavailable"].includes(state))) continue;
        inFlight.add(job);
        if (!state) update(job, "checking");
        void check(job, ctl.signal).catch(() => {}).finally(() => inFlight.delete(job));
      }
    };
    refreshRef.current = refresh;
    refresh(true);
    return () => {
      ctl.abort();
      refreshRef.current = () => {};
    };
  }, [key, visible, check, update]);

  const add = useCallback(async (job: string) => {
    const state = current.current[job];
    if (state === "done") return true;
    if (!state || ["checking", "busy", "unavailable"].includes(state) || submitting.current.has(job)) return false;
    epochs.current[job] = (epochs.current[job] || 0) + 1;
    submitting.current.add(job);
    update(job, "busy");
    let error: unknown;
    try {
      await adoptSample(job);
    } catch (err) {
      error = err;
    } finally {
      submitting.current.delete(job);
      epochs.current[job] = (epochs.current[job] || 0) + 1;
    }
    try {
      const result = await check(job);
      if (result.state === "added") {
        toast(`已添加至样本：${job}`, {
          label: "打开样本", fn: () => { window.location.hash = hashPath("jobs", `sample-${job}`); },
        });
        return true;
      } else if (result.state !== "adding") {
        toast(`添加至样本未完成：${result.error || String(error || "请稍后重试")}`);
      }
    } catch {
      toast("暂时无法确认添加结果，页面会自动核对，无需再次点击");
    }
    return false;
  }, [check, update]);

  // 借用对话页已有的五秒状态刷新，不再创建独立轮询器。
  const refresh = useCallback((all = false) => refreshRef.current(all), []);
  return { states, add, refresh };
}
