"""HTTP 耗时统计与慢请求分析；默认仅计时，pyinstrument 按显式采样率启用。"""
from __future__ import annotations

import json
import functools
import inspect
from contextlib import contextmanager
import os
import random
import re
import threading
import time
import traceback
from collections import deque
from pathlib import Path
from queue import Full, Queue

from .common import now, now_ts


def accepts_gzip(value: str) -> bool:
    qualities = {}
    for item in value.lower().split(','):
        coding, *params = item.strip().split(';')
        coding = coding.strip()
        quality = 1.0
        for param in params:
            if param.strip().startswith('q='):
                try:
                    quality = float(param.strip()[2:])
                except ValueError:
                    quality = 0.0
        qualities[coding] = quality
    return 0 < qualities.get('gzip', qualities.get('*', 0)) <= 1

try:
    from pyinstrument import Profiler
except Exception:  # noqa: BLE001 未安装 pyinstrument → 降级纯计时
    Profiler = None

SLOW_MS = max(0.0, float(os.environ.get("STUDIO_PERF_SLOW_MS", "100")))
PROFILE_MS = max(0.0, float(os.environ.get("STUDIO_PERF_PROFILE_MS", "1000")))
SAMPLE_RATE = min(1.0, max(0.0, float(os.environ.get("STUDIO_PERF_SAMPLE_RATE", "0"))))
KEEP_PROFILES = max(1, int(os.environ.get("STUDIO_PERF_KEEP_PROFILES", "100")))

PERF_DIR = Path(os.environ.get("STUDIO_PERF_DIR", "/dockerdata/studio-perf"))
PROFILE_DIR = PERF_DIR / "profiles"
SLOW_LOG = PERF_DIR / "slow.jsonl"

# ── 进程内聚合统计（所有请求都记，含快请求；事件循环单线程读写，锁只防 /api/perf）──
_STATS: dict[str, dict] = {}
_RECENT: deque = deque(maxlen=300)      # 最近慢/异常请求条目（新在右）
_STATS_LOCK = threading.Lock()
_DROPPED = {"n": 0}                     # 写盘队列满被丢的条数（只在洪峰出现）

_UNSAFE = re.compile(r"[^\w.-]+")
_ROUTE_CACHE: dict = {}                 # (method, raw_path) 缺路由时的兜底名（404 等无 route 键）


def _endpoint_label(endpoint) -> str:
    if endpoint is None:
        return ""
    return f"{getattr(endpoint, '__module__', '')}.{getattr(endpoint, '__qualname__', '')}"


def _route_name(scope: dict, method: str, path: str) -> str:
    """endpoint 归类名：FastAPI/starlette 路由匹配后会把 route 对象留在 scope
    （带 {sid} / {path:path} 等模板），同类请求归到一行；404/未匹配兜底 raw path。"""
    route = scope.get("route")
    name = getattr(route, "path", None)
    if name:
        return f"{method} {name}"
    key = (method, path)
    hit = _ROUTE_CACHE.get(key)
    if hit is None:
        ep = _endpoint_label(scope.get("endpoint"))
        hit = f"{method} {path}" + (f" [{ep}]" if ep else "")
        if len(_ROUTE_CACHE) < 4096:
            _ROUTE_CACHE[key] = hit
    return hit


def _new_profiler():
    """HTTP 与同步线程按同一配置独立采样；关闭采样时不生成随机数。"""
    if Profiler is None or SAMPLE_RATE <= 0:
        return None
    if SAMPLE_RATE < 1 and random.random() >= SAMPLE_RATE:
        return None
    try:
        return Profiler(async_mode="enabled", interval=0.005)
    except Exception:  # noqa: BLE001 profiler 起不来也不影响服务
        return None


def _safe_stop(prof) -> object | None:
    """停 profiler 并取回 session（取不到返回 None；绝不抛异常打断响应路径）。"""
    if prof is None:
        return None
    try:
        prof.stop()
        return prof.last_session
    except Exception:  # noqa: BLE001
        return None


def _record(route: str, st: dict, dur_ms: float, ttfb_ms: float,
            slow: bool, err: str | None) -> None:
    with _STATS_LOCK:
        s = _STATS.get(route)
        if s is None:
            s = _STATS[route] = {"route": route, "count": 0, "err": 0,
                                 "total_ms": 0.0, "max_ms": 0.0,
                                 "max_ttfb_ms": 0.0, "slow": 0,
                                 "last_ms": 0.0, "last_ts": ""}
        s["count"] += 1
        s["total_ms"] += dur_ms
        s["last_ms"] = dur_ms
        s["last_ts"] = now()
        if dur_ms > s["max_ms"]:
            s["max_ms"] = dur_ms
        if ttfb_ms > s["max_ttfb_ms"]:
            s["max_ttfb_ms"] = ttfb_ms
        if slow:
            s["slow"] += 1
        if err:
            s["err"] += 1


def snapshot() -> dict:
    """/api/perf 数据源：配置 + per-endpoint 聚合（按 max 耗时降序）+ 最近慢请求。"""
    with _STATS_LOCK:
        endpoints = []
        for s in _STATS.values():
            n = s["count"] or 1
            endpoints.append({**s, "avg_ms": round(s["total_ms"] / n, 1)})
        endpoints.sort(key=lambda x: x["max_ms"], reverse=True)
        recent = list(_RECENT)[-100:][::-1]
    return {"slow_ms": SLOW_MS, "profile_ms": PROFILE_MS,
            "pyinstrument": Profiler is not None, "sample_rate": SAMPLE_RATE,
            "dropped": _DROPPED["n"], "endpoints": endpoints, "recent": recent}


def reset_stats() -> dict:
    """清空进程内聚合与 recent（slow.jsonl / profile 文件保留）。"""
    with _STATS_LOCK:
        _STATS.clear()
        _RECENT.clear()
    return {"ok": True}


# ── 慢请求落盘（后台单线程：jsonl append + profile 渲染都在这，不占事件循环）────
_Q: Queue = Queue(maxsize=1000)
_Q_THREAD_STARTED = False
_Q_LOCK = threading.Lock()


def _prune_profiles() -> None:
    files = sorted(PROFILE_DIR.glob("*.html"))
    for f in files[:-KEEP_PROFILES]:
        try:
            f.unlink(missing_ok=True)
            f.with_suffix(".txt").unlink(missing_ok=True)
        except OSError:
            pass


def _write_entry(entry: dict) -> None:
    PERF_DIR.mkdir(parents=True, exist_ok=True)
    session = entry.pop("_session", None)
    prof_ref = entry.pop("_profile_wanted", False)
    if prof_ref and session is not None:
        base = (f"{now_ts():.0f}_{_UNSAFE.sub('-', entry['route'])[:48]}"
                f"_{entry['dur_ms']:.0f}ms")
        try:
            from pyinstrument.renderers import ConsoleRenderer, HTMLRenderer
            PROFILE_DIR.mkdir(parents=True, exist_ok=True)
            txt = ConsoleRenderer(unicode=True).render(session)   # 终端可直接看的火焰树
            (PROFILE_DIR / f"{base}.txt").write_text(txt, encoding="utf-8")
            (PROFILE_DIR / f"{base}.html").write_text(
                HTMLRenderer().render(session), encoding="utf-8")
            entry["profile"] = f"{base}.html"
            _prune_profiles()
        except Exception:  # noqa: BLE001 渲染失败不丢日志条目
            traceback.print_exc()
    with SLOW_LOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _writer_loop() -> None:
    while True:
        entry = _Q.get()
        try:
            _write_entry(entry)
        except Exception:  # noqa: BLE001 写线程永不死
            traceback.print_exc()


def _enqueue(entry: dict) -> None:
    global _Q_THREAD_STARTED
    with _Q_LOCK:
        if not _Q_THREAD_STARTED:
            threading.Thread(target=_writer_loop, daemon=True,
                             name="studio-perf").start()
            _Q_THREAD_STARTED = True
    try:
        _Q.put_nowait(entry)
    except Full:
        _DROPPED["n"] += 1


class StartupTrace:
    """跨 HTTP 工作线程与 Agent 线程的启动阶段计时；不记录消息或凭据。"""

    def __init__(self, sid: str = ''):
        self.sid = sid
        self.started = time.monotonic()
        self.phases = {}

    @contextmanager
    def phase(self, name: str):
        started = time.monotonic()
        try:
            yield
        finally:
            self.phases[name] = round((time.monotonic() - started) * 1000, 1)

    def finish(self) -> float:
        elapsed = round((time.monotonic() - self.started) * 1000, 1)
        print(f"[perf] chat_startup sid={self.sid} total_ms={elapsed} "
              f"phases={json.dumps(self.phases)}", flush=True)
        return elapsed


def profile_sync(label: str):
    """同步函数默认仅计时，达到 PROFILE_MS 即记日志；概率采样在执行线程内进行。"""
    def decorate(fn):
        @functools.wraps(fn)
        def wrapped(*args, **kwargs):
            started = time.perf_counter()
            prof = _new_profiler()
            if prof is not None:
                try:
                    prof.start()
                except Exception:
                    prof = None
            try:
                return fn(*args, **kwargs)
            finally:
                elapsed = (time.perf_counter() - started) * 1000
                session = _safe_stop(prof)
                if elapsed >= PROFILE_MS:
                    try:
                        _enqueue({'ts': now(), 'route': label, 'dur_ms': round(elapsed, 1),
                                  'kind': 'sync', '_session': session,
                                  '_profile_wanted': session is not None})
                    except Exception:
                        traceback.print_exc()
        wrapped.__signature__ = inspect.signature(fn, eval_str=True)
        return wrapped
    return decorate


class PerfMiddleware:
    """纯 ASGI 耗时打点（注册位：strip 前缀之下、静态缓存/gzip 之上——路径已归一，
    且 gzip 压缩/缓存头成本都在计时内；执行序 strip → perf → static → gzip → 路由）。"""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        method = scope.get("method", "?").upper()
        path = scope.get("path", "")
        t0 = time.perf_counter()
        st = {"ttfb": None, "stream": False, "status": 0, "bytes": 0,
              "prof": _new_profiler()}
        if st["prof"] is not None:
            try:
                st["prof"].start()
            except Exception:  # noqa: BLE001
                st["prof"] = None

        async def inner_send(message):
            mt = message["type"]
            if mt == "http.response.start":
                st["status"] = message.get("status", 0)
                headers = dict(message.get("headers", []))
                content_type = headers.get(b"content-type", b"").split(b";", 1)[0].strip().lower()
                st["stream"] = content_type in (b"application/x-ndjson", b"application/ndjson", b"text/event-stream")
            elif mt == "http.response.body":
                t = time.perf_counter()
                if st["ttfb"] is None:
                    st["ttfb"] = t - t0
                    if st["stream"]:
                        # 流式（chat ndjson / live）：profile 只留首字节前阶段
                        st["_session"] = _safe_stop(st["prof"])
                        st["prof"] = None
                st["bytes"] += len(message.get("body") or b"")
            await send(message)

        exc: BaseException | None = None
        try:
            await self.app(scope, receive, inner_send)
        except BaseException as e:  # noqa: BLE001 含客户端断开的 CancelledError，记完再抛
            exc = e
            raise
        finally:
            _finish(scope, st, method, path, t0, exc)


def _finish(scope: dict, st: dict, method: str, path: str,
            t0: float, exc: BaseException | None) -> None:
    t1 = time.perf_counter()
    dur_ms = (t1 - t0) * 1000.0
    ttfb_ms = st["ttfb"] * 1000.0 if st["ttfb"] is not None else dur_ms
    session = st.get("_session")
    if session is None:
        session = _safe_stop(st["prof"])
    route = _route_name(scope, method, path)
    err = None
    if exc is not None:
        err = f"{type(exc).__name__}: {exc}"
        if type(exc).__name__ == "CancelledError":
            err = "client disconnected (CancelledError)"
    try:
        err = err[:300] if err else None
        # 慢判定：流式看 TTFB（整轮时长无意义），非流式看总耗时；异常无条件算
        slow = err is not None or (
            ttfb_ms >= SLOW_MS if st["stream"] else dur_ms >= SLOW_MS)
        _record(route, st, dur_ms, ttfb_ms, slow, err)
        if not slow:
            return
        want_profile = session is not None and (
            (ttfb_ms if st["stream"] else dur_ms) >= PROFILE_MS)
        entry = {"ts": now(), "method": method, "path": path, "route": route,
                 "status": st["status"], "dur_ms": round(dur_ms, 1),
                 "ttfb_ms": round(ttfb_ms, 1), "stream": st["stream"],
                 "bytes": st["bytes"], "err": err, "profile": None,
                 "_session": session if want_profile else None,
                 "_profile_wanted": want_profile}
        with _STATS_LOCK:
            _RECENT.append({k: v for k, v in entry.items()
                            if not k.startswith("_")})
        _enqueue(entry)
        # 控制台只报 ≥1s / 异常（100ms–1s 的走 jsonl，不刷屏）
        if err is not None or dur_ms >= 1000.0 or ttfb_ms >= 1000.0:
            print(f"[perf] SLOW {max(dur_ms, ttfb_ms):.0f}ms "
                  f"(ttfb {ttfb_ms:.0f}ms{' stream' if st['stream'] else ''}) "
                  f"{method} {path} → {st['status']}"
                  f"{(' ! ' + err) if err else ''}", flush=True)
    except Exception:  # noqa: BLE001 打点自身绝不影响响应
        traceback.print_exc()
