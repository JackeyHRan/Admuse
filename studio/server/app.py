"""Studio HTTP API、聊天直播与静态资源服务。"""
from __future__ import annotations

import csv
import io
import json
import os
import random
import re
import shutil
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from itertools import batched
from functools import wraps
import hashlib
import tempfile
import zlib
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from urllib.parse import quote

import requests

from fastapi import FastAPI, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, UploadFile as StarletteUploadFile

from . import execution, fxscene, html_preview, media_access, permissions, sample_adopt, sandbox, session_media, user_config
from . import locks, session_runtime
from .live import LiveHub, SlowSubscriber
from . import agent, canvas_agent, canvas_projects, fxpreview, model_config, perf, session_title, skills, store, tasks, thumbs
from .agent import available_skills, llm_models_public, run_agent
from .common import (ARCHIVE_GROUP, run_vk, FRONTEND_DIST, ROOT, SESSIONS_DIR, UPLOADS_DIR, ensure_dirs, VIDEOKIT_DIR,
                     EVENT_PRIVATE_FIELDS,
                     is_job_name, job_download_name, job_tag_for_sid, new_sid, now, now_ts,
                     read_json, rel, safe_relpath, write_json, append_jsonl, invalidate_path,
                     SID_RE, read_text_cached, data_file_title, pool_closed_error,
                     SESSION_GROUP_FRONT, forbid_session_dir, forget_session_dir, iter_session_dirs,
                     new_session_dir, parse_group, remember_session_dir, session_dir,
                     session_group_of, session_gate, session_gate_bypass, gate_saturated,
                     account_gate,
                     PAUSE_TEXT,
                     sample_id_of, sample_token, clear_turn_marker, mark_turn_running, turn_marker_path,
                     _session_forbidden)
from . import common


class GZipMiddleware:
    """逐块压缩文本响应，保留媒体的 Range 与长度语义。"""

    #: 二进制/已压缩内容类型前缀：gzip 收益≈0 还白占事件循环 CPU → 一律透传
    _BINARY_SKIP = ("video/", "audio/", "image/", "font/",
                    "application/octet-stream", "application/zip", "application/wasm",
                    "application/gzip", "application/x-tar", "application/pdf")
    #: 无响应体的状态码（304 条件请求 / 204）：按 content-type 判二进制会漏掉它们
    #: （304 常不带 content-type），压缩空体会追加 gzip 空帧，uvicorn 对无体响应按
    #: content-length=0 校验 → RuntimeError: Response content longer than Content-Length
    _NO_BODY_STATUS = frozenset({204, 304})

    def __init__(self, app, minimum_size: int = 512):
        self.app = app
        self.minimum_size = minimum_size

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") == "HEAD":
            await self.app(scope, receive, send)
            return
        encoding = Headers(scope=scope).get('accept-encoding', '')
        if not perf.accepts_gzip(encoding):
            await self.app(scope, receive, send)
            return
        st: dict = {"start": None, "z": None, "decided": False, "passthrough": False}

        async def inner_send(message):
            if message["type"] != "http.response.body":
                st["start"] = message
                h = Headers(raw=message["headers"])
                cl = h.get("content-length")
                ct = h.get("content-type", "").lower()
                if (message.get("status") in self._NO_BODY_STATUS
                        or cl is not None and int(cl) < self.minimum_size
                        or "content-encoding" in h
                        or ct.startswith(("text/event-stream", "application/x-ndjson", "application/ndjson"))
                        or ct.startswith(self._BINARY_SKIP)):
                    # 无体/小响应/已编码/SSE/二进制媒体：不改头直发
                    st["passthrough"] = True
                    await send(message)
                return
            if st["passthrough"]:
                await send(message)
                return
            if not st["decided"]:
                st["decided"] = True
                st["z"] = zlib.compressobj(zlib.Z_DEFAULT_COMPRESSION, zlib.DEFLATED,
                                           16 + zlib.MAX_WBITS)  # 16+MAX_WBITS = gzip 头
                m = dict(st["start"])
                m["headers"] = [(k, v) for k, v in st["start"]["headers"]
                                if k.lower() != b"content-length"]
                m["headers"].append((b"content-encoding", b"gzip"))
                m["headers"].append((b"vary", b"Accept-Encoding"))
                st["start"] = m
                await send(m)
            body = message.get("body", b"")
            more = message.get("more_body", False)
            def compress():
                return st["z"].compress(body) + st["z"].flush(zlib.Z_SYNC_FLUSH if more else zlib.Z_FINISH)
            data = await run_in_threadpool(compress) if len(body) >= 64 * 1024 else compress()
            await send({"type": "http.response.body", "body": data, "more_body": more})

        await self.app(scope, receive, inner_send)


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    """启动时在后台恢复任务并预热列表。"""
    from .runtime import local_development, recover_running
    from .common import root_links
    # 执行沙箱的服务桥变量只属于子进程。服务进程被从带这些变量的 shell 拉起时，
    # 自己取素材会连到早已失效的 socket（机审下载 Connection refused），启动即清掉。
    dropped = [name for name in ('VK_SERVICE_SOCKET', 'STUDIO_SERVICE_SOCKET') if os.environ.pop(name, None)]
    if dropped:
        print(f"[studio] 已清理继承的执行沙箱服务桥：{', '.join(dropped)}", flush=True)
    local_development()
    # 进程固定的共享软链映射在就绪前初始化，首访不承担公共路径发现。
    await run_in_threadpool(root_links)
    try:   # 必须在事件循环线程上调（anyio 按当前 task 的 limiter）
        import anyio.to_thread as _at
        _at.current_default_thread_limiter().total_tokens = 64
    except Exception:  # noqa: BLE001
        pass

    if not recover_running():
        print("[studio] STUDIO_RECOVER_RUNNING 未开：本实例不恢复在跑的会话/任务，也不写在飞标记", flush=True)

    def _recover() -> None:
        recovered = tasks.recover_orphans(native_only=not recover_running())
        if recovered:
            print(f"[studio] 重启恢复：{len(recovered)} 个中断任务重新入池: "
                  + ", ".join(t["id"] for t in recovered), flush=True)
        if recover_running():
            recover_chat_turns_bg()

    def _prewarm() -> None:
        try:
            skills.available_skills()
            skills.production_strategies()
        except Exception:
            traceback.print_exc()
        for fn in (store.fx_list, store.sfx_list, store.bgm_list,
                   store.samples_list, store.jobs_list,
                   tasks.list_tasks):
            try:
                fn()
            except Exception:  # noqa: BLE001 预热失败不致命，首次请求再试
                pass
        try:
            store.jobs_list(0, "")
        except Exception:  # noqa: BLE001
            traceback.print_exc()

    def _warm_canvas_jobs() -> None:
        """画布「带入/展开工单」列表要逐条摘要近百条快照 + 几百个自定义命名工单目录，
        共享盘上首次十几秒。单独一条线程先跑：排在 _prewarm 全量扫描后面的话，
        重启后刚打开弹窗的人还是会碰上这段冷的。"""
        try:
            canvas_projects.list_accessible_jobs("", False, limit=24)
        except Exception:  # noqa: BLE001 预热失败不致命，首次请求再算
            pass

    threading.Thread(target=_warm_canvas_jobs, daemon=True, name="canvas-jobs-warm").start()

    threading.Thread(target=_prewarm, daemon=True, name="studio-prewarm").start()
    # 独立线程：要导入整个 videokit（几秒），不挡上面的看板/会话预热
    threading.Thread(target=sandbox.warm_pycache, daemon=True, name="pycache-warm").start()
    threading.Thread(target=_recover, daemon=True, name="studio-recover").start()
    threading.Thread(target=_snap_loop, daemon=True, name="sessions-snap").start()
    threading.Thread(target=_cleanup_loop, daemon=True, name="execution-cleanup").start()
    try:
        yield
    finally:
        if recover_running():
            session_runtime.suspend_turns()


app = FastAPI(title="admuse-video-agent Studio", docs_url="/api/docs", lifespan=_lifespan)
ensure_dirs()


@app.exception_handler(PermissionError)
async def permission_denied(request: Request, error: PermissionError):
    return JSONResponse({'detail': str(error)}, status_code=403)


@app.exception_handler(locks.LockBusy)
async def lock_busy(request: Request, error: locks.LockBusy):
    return JSONResponse({'detail': str(error)}, status_code=409)


@app.exception_handler(session_runtime.ForeignInstance)
async def foreign_instance(request: Request, error: session_runtime.ForeignInstance):
    return JSONResponse({'detail': str(error)}, status_code=409)


@app.exception_handler(locks.LockUnavailable)
async def lock_unavailable(request: Request, error: locks.LockUnavailable):
    return JSONResponse({'detail': str(error)}, status_code=503)


@app.middleware("http")
async def static_cache_headers(request, call_next):
    """Vite 哈希名静态资源 → 长期缓存（内容哈希不变则永不过期）；SPA 入口 → no-cache"""
    resp = await call_next(request)
    p = request.url.path
    if p.startswith("/assets/"):
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    elif p in ("/", "/index.html", "/sw.js", "/manifest.json"):
        resp.headers.setdefault("Cache-Control", "no-cache")
    elif p.rsplit(".", 1)[-1].lower() in ("png", "svg", "ico", "webp"):
        # favicon/og-cover 等 public 图片：显式短缓存（squid 前置代理，避免启发式缓存导致换图不生效）
        resp.headers.setdefault("Cache-Control", "public, max-age=3600")
    return resp

app.add_middleware(perf.PerfMiddleware)


# 停止信号：sid → Event。前端点「停止」后置位，run_agent 在步骤边界（每步 LLM 前 / 每次工具后）检查
_STOP: dict[str, threading.Event] = {}


_LIVE: dict[str, LiveHub] = {}

#: 会话列表的伪分组：跨全部分组只看这一轮还在跑的会话（与导航角标同为进程内 LiveHub 口径）
SCOPE_RUNNING = "running"

_LIVE_LOCK = threading.Lock()
_IDLE_SESSION_ACTIONS: dict[str, str] = {}

_QUEUES: dict[str, dict] = {}
_QUEUES_LOCK = threading.Lock()


def _queue_handle(sid: str) -> dict:
    with _QUEUES_LOCK:
        return _QUEUES.setdefault(sid, {"steering": [], "followUp": [], "changed": threading.Event()})


def _publish_queue_update(sid: str) -> None:
    """pi queue_update 事件（队列一变就发全量余量）：走活跃 hub 广播（不落盘——
    刷新后前端用 GET /api/chat/{sid}/queue 对账；交付后的 user 事件才是落盘事实）。"""
    hub = _active_hub(sid)
    if hub is None:
        return
    q = _queue_handle(sid)
    with _QUEUES_LOCK:
        payload = {"steering": list(q["steering"]), "followUp": list(q["followUp"])}
    hub.publish({"ts": now_ts(), "type": "queue_update",
                 "_persist": False, **payload})


def _drain_queue(sid: str, *, closing: LiveHub | None = None) -> tuple[list[str], list[str]]:
    """全取并清空（pi clear_queue 语义，worker 延续/回收用）。"""
    q = _queue_handle(sid)
    with _QUEUES_LOCK:
        steering, follow = q["steering"], q["followUp"]
        q["steering"], q["followUp"] = [], []
        if closing and not steering and not follow:
            closing.queue_closed = True
    if steering or follow:
        _publish_queue_update(sid)
    return steering, follow


def _active_hub(sid: str) -> LiveHub | None:
    """取该会话进行中的 hub；已结束的顺手清掉。"""
    with _LIVE_LOCK:
        hub = _LIVE.get(sid)
        if hub is not None and hub.done:
            _LIVE.pop(sid, None)
            hub = None
        return hub


def active_session_count() -> int:
    """内存探针：当前在跑的 agent 会话数（前台 API + 量产批次 slot 会话）"""
    with _LIVE_LOCK:
        return sum(1 for h in _LIVE.values() if not h.done)


def active_sessions_by_model() -> dict[str, int]:
    """内存探针：在跑会话按模型分布（只看进程内 LiveHub，不读盘）。"""
    with _LIVE_LOCK:
        models = [h.model or "unknown" for h in _LIVE.values() if not h.done]
    out: dict[str, int] = {}
    for model in models:
        out[model] = out.get(model, 0) + 1
    return out


def _endpoint_sessions_locked(exclude_sid: str | None = None) -> dict[str, int]:
    counts: dict[str, int] = {}
    for sid, hub in _LIVE.items():
        if sid != exclude_sid and not hub.done and hub.model_endpoint:
            endpoint = hub.model_endpoint
            counts[endpoint] = counts.get(endpoint, 0) + 1
    return counts


def active_sessions_by_endpoint() -> dict[str, int]:
    """按已选型端点汇总活跃会话，公共和个人模型同机合计；只读内存。"""
    with _LIVE_LOCK:
        return _endpoint_sessions_locked()


def _set_turn_model(sid: str, hub: LiveHub, model: str, base: str) -> None:
    endpoint = common.session_endpoint(base)
    with _LIVE_LOCK:
        if _LIVE.get(sid) is hub and not hub.done:
            hub.model = model
            hub.model_endpoint = endpoint


def _peer_endpoint_sessions() -> dict[str, int]:
    """仅首次分流按需取其他 Studio 的内存计数，不递归、不缓存。"""
    peers = [url.strip().rstrip('/')
             for url in os.environ.get('STUDIO_MODEL_LOAD_PEERS', '').split(',') if url.strip()]
    if not peers:
        return {}
    counts: dict[str, int] = {}
    try:
        seen = {session_runtime._PROCESS}
        token = user_config.provider_env('STUDIO_SERVICE_TOKEN')
        if not token:
            raise ValueError('服务凭证未配置')
    except (OSError, ValueError) as error:
        print(f'[studio] 其他 Studio 的实例负载无法查询，本次按本实例会话数选型（{type(error).__name__}）。', flush=True)
        return {}
    with requests.Session() as client:
        client.trust_env = False
        for peer in peers:
            try:
                response = client.get(peer + '/api/agent/active',
                                      headers={'Authorization': 'Bearer ' + token},
                                      timeout=(0.2, 0.3), allow_redirects=False)
                response.raise_for_status()
                data = response.json()
                if (not isinstance(data, dict) or not isinstance(data.get('endpoints'), dict)
                        or not isinstance(data.get('generation'), str)):
                    raise ValueError('对端尚未提供端点会话数')
                if data['generation'] in seen:
                    continue
                seen.add(data['generation'])
                for endpoint, count in data['endpoints'].items():
                    if type(count) is int and count >= 0:
                        counts[endpoint] = counts.get(endpoint, 0) + count
            except (requests.RequestException, ValueError) as error:
                print(f'[studio] 其他 Studio 的实例负载读取失败，本次仅使用可读实例的会话数选型（{type(error).__name__}）。', flush=True)
    return counts


def _least_loaded_session_model(sid: str, candidates: list[str], preferred: str | None) -> str:
    """新会话最少端点优先，已有选择不变；锁内占位避免本进程并发撞同台。"""
    with agent._USER_LOCK:
        endpoints = {key: common.session_endpoint((agent.LLM_MODELS.get(key) or {}).get('base') or '')
                     for key in candidates}
    if not all(endpoints.values()):
        raise HTTPException(400, '会话分流模型配置已不可用，请检查当前执行者的模型配置。')
    peers = (_peer_endpoint_sessions()
             if preferred not in candidates and len(set(endpoints.values())) > 1 else {})
    with _LIVE_LOCK:
        if preferred in candidates:
            model = preferred
        else:
            counts = _endpoint_sessions_locked(exclude_sid=sid)
            loads = {endpoint: counts.get(endpoint, 0) + peers.get(endpoint, 0)
                     for endpoint in set(endpoints.values())}
            minimum = min(loads.values())
            endpoint = random.choice([endpoint for endpoint, load in loads.items() if load == minimum])
            model = next(key for key in candidates if endpoints[key] == endpoint)
        hub = _LIVE.get(sid)
        if hub is not None and not hub.done:
            hub.model = model
            hub.model_endpoint = endpoints[model]
    return model


@app.middleware("http")
async def strip_studio_prefix(request, call_next):
    """部署前缀与根入口共用 API 和鉴权。

    前缀缺尾斜杠时先归一化：前端构建用的是相对资源路径，停在 `/studio` 会让
    `./assets/...` 解析到站点根，反代那里没有这些静态文件（404 白屏）。
    """
    from .common import STUDIO_URL_PREFIX, studio_path
    path = request.scope.get('path', '')
    if path and path in (STUDIO_URL_PREFIX, '/studio'):
        return RedirectResponse(str(request.url.replace(path=path + '/')), status_code=302)
    request.scope['path'] = studio_path(path)
    return await call_next(request)


def auth_required() -> bool:
    from .runtime import auth_required as required
    return required()


# ── 路由级子权限校验 ───────────────────────────────────────────────────
#
# 子权限统一由 server/permissions.py 从 .studio-private/access.json 与
# dev_mode_users.txt 求值；默认策略与历史开发模式口径一致，管理员可在个人设置
# 的「权限管控」面板按子权限或按人全局调整。
_MEMBER_SESSION = re.compile(
    r'/api/(?:sessions|chat|upload|upload-chunk)/([0-9A-Za-z][0-9A-Za-z_-]*)(?:/.*)?\Z')


def session_owned_by(sid: str, actor: str) -> bool:
    """会话是否由该执行者发起：读会话 meta 的创建者，不认客户端参数。"""
    if not sid or not actor or not SID_RE.fullmatch(sid):
        return False
    directory = session_dir(sid)
    if directory is None:
        return False
    return str((read_json(directory / 'meta.json') or {}).get('user') or '').strip() == actor


def route_permission_denial(method: str, path: str, actor: str, auth_method: str) -> str | None:
    """按统一子权限策略校验 HTTP 路由访问；放行返回 None，拒绝返回中文原因。"""
    if path == '/api/admin' or path.startswith('/api/admin/'):
        if auth_method not in ('token', 'local') or not user_config.owner(actor):
            return '只有系统管理员可以访问权限管控'
        return None
    if auth_method == 'service':
        return None
    if (path == '/api/canvas' or path.startswith('/api/canvas/')
            or path == '/api/canvas-jobs' or path == '/api/canvas-library'):
        if not permissions.can(actor, 'canvas', auth_method=auth_method):
            return '当前账号没有节点画布权限'
        return None
    if path == '/api/jobs' or (method != 'GET' and (path.startswith('/api/jobs/') or path == '/api/pick')):
        if not permissions.can(actor, 'jobs', auth_method=auth_method):
            return '工单库列表与工单/样本写操作需要工单编辑权限'
        return None
    if method != 'GET' and path == '/api/file':
        if (not permissions.can(actor, 'jobs', auth_method=auth_method)
                and not permissions.can(actor, 'skills_manage', auth_method=auth_method)):
            return '样本与工单文件对当前账号只读，页面上不能编辑'
        return None
    match = _MEMBER_SESSION.fullmatch(path)
    if (match and not permissions.can(actor, 'sessions_team', auth_method=auth_method)
            and not session_owned_by(match[1], actor)):
        return '只能查看自己发起的会话'
    return None


#: 文档请求里带扩展名的路径（/favicon.ico、/og-cover.png 等）按静态资源处理，不做准入页面
_DOC_EXT = re.compile(r"\.[A-Za-z0-9]{1,8}$")


def document_request(path: str, method: str) -> bool:
    """页面文档请求（SPA 入口与前端路由兜底）；静态资源与接口不走页面准入。"""
    if method not in ("GET", "HEAD"):
        return False
    if path in ("/", "/index.html"):
        return True
    if path.startswith('/production/jobs/'):
        return path.lower().endswith(('.html', '.htm'))
    if path.startswith(("/api/", "/media", "/assets/", "/fonts/")):
        return False
    return not _DOC_EXT.search(path)


def _bind_identity(request, actor: str, auth_method: str):
    request.state.auth_user = actor
    request.state.auth_method = auth_method
    request.state.execution_user = actor
    return execution.CURRENT_USER.set(actor), execution.CURRENT_AUTH_METHOD.set(auth_method)


@app.middleware("http")
async def auth_middleware(request, call_next):
    """身份：本机单用户默认（ADMUSE_STUDIO_USER，缺省 local）；设置 ADMUSE_STUDIO_TOKEN
    （或 STUDIO_AUTH_REQUIRED=1 / STUDIO_MODE=hosted）后，远程访问必须带
    `Authorization: Bearer <token>`，页面可用 `?token=` 首次登录（写入 HttpOnly cookie）。"""
    from .common import studio_path
    path = studio_path(request.scope.get("path", ""))
    document = document_request(path, request.method)
    job_static = path == '/production/jobs' or path.startswith('/production/jobs/')
    if not path.startswith(("/api/", "/media")) and not document and not job_static:
        return await call_next(request)
    if path == '/media-html' or path.startswith('/media-html/'):
        # 仅 GET 资源路由免身份；路由必须独立验证 capability，登录不能绕过。
        if request.method != 'GET':
            return JSONResponse({'detail': '预览资源仅支持 GET'}, status_code=405,
                                headers={**html_preview.RESPONSE_HEADERS, 'Allow': 'GET'})
        if not re.fullmatch(r'/media-html/[^/]+/.*', path):
            return JSONResponse({'detail': '预览资源路由无效'}, status_code=404,
                                headers=html_preview.RESPONSE_HEADERS)
        return await call_next(request)
    if path == "/media" and media_access.verify(request.query_params.get("f", ""), request.query_params.get("expires", ""), request.query_params.get("sig", "")):
        return await call_next(request)
    if path == '/api/health' or path == '/api/ping':
        return await call_next(request)
    delegated = request.scope.get('studio_execution')
    if delegated:
        try:
            record = execution.load(delegated)
            if record.get('purpose') != 'production' or record.get('finished'):
                raise PermissionError('Inactive execution cannot access Studio services')
            allowed = (request.method == 'GET' and path in ('/api/me', '/api/models', '/api/sessions')
                       or request.method == 'POST' and path == '/api/sessions'
                       or request.method == 'GET' and path == '/api/personas'
                       or request.method == 'POST' and path in ('/api/personas/import', '/api/personas/status',
                                                                 '/api/personas/tags', '/api/personas/voice'))
            # 会话号有多种：yymmdd-hhmm-x4（工单目录名 = vk-<sid>）、vk-yymmdd-hhmm-x4、
            # yymmdd-hhmm-12hex；按字符集取号，不把鉴权绑在某一种号位格式上。
            match = re.fullmatch(r'/api/(sessions|chat)/([0-9A-Za-z][0-9A-Za-z_-]*)(?:/(status|live|retry|stop|pause|steer|follow-up|queue))?', path)
            if match:
                kind, _sid, action = match.groups()
                # 委托只能以当前执行身份调用会话操作，不能继承创建者权限。
                allowed = (kind == 'sessions' and request.method == 'GET' and action in (None, 'status')
                           or kind == 'chat' and request.method == 'POST'
                           and action in (None, 'retry', 'stop', 'pause', 'steer', 'follow-up')
                           or kind == 'chat' and request.method == 'GET' and action in ('live', 'queue'))
            if not allowed:
                raise PermissionError('Unsupported Studio service operation')
            actor = record['user']
        except (PermissionError, ValueError):
            return JSONResponse({'detail': 'Studio 执行授权拒绝'}, status_code=403)
        token, auth_token = _bind_identity(request, actor, 'execution')
        parent_token = execution.CURRENT_PARENT.set(delegated)
        try:
            return await call_next(request)
        finally:
            execution.CURRENT_PARENT.reset(parent_token)
            execution.CURRENT_AUTH_METHOD.reset(auth_token)
            execution.CURRENT_USER.reset(token)
    set_cookie = None
    if not auth_required():
        actor, auth_method = user_config.local_user(), 'local'
    else:
        service_user = user_config.service_identity(request.headers)
        token_user = None if service_user else user_config.studio_token_identity(request.headers)
        if not service_user and not token_user:
            cookie = request.cookies.get('admuse_studio_token') or ''
            query = request.query_params.get('token') or '' if document else ''
            supplied = cookie or query
            if supplied:
                token_user = user_config.studio_token_identity({'authorization': 'Bearer ' + supplied})
                if token_user and query and not cookie:
                    set_cookie = query
        actor = service_user or token_user
        if not actor:
            if document:
                return HTMLResponse('<!doctype html><meta charset="utf-8"><title>Studio</title>'
                                    '<p>需要访问令牌：在地址后加 <code>?token=&lt;ADMUSE_STUDIO_TOKEN&gt;</code> 打开。</p>',
                                    status_code=401)
            return JSONResponse({"detail": "需要 Authorization: Bearer <ADMUSE_STUDIO_TOKEN>"}, status_code=401)
        auth_method = 'service' if service_user else 'token'
    if not user_config.active(actor):
        return JSONResponse({"detail": "账号已被停用"}, status_code=403)
    if path.startswith("/api/"):
        denial = route_permission_denial(request.method, path, actor, auth_method)
        if denial:
            return JSONResponse({"detail": denial}, status_code=403)
    request.state.restricted = auth_method not in ('service', 'local') and not user_config.dev_mode(actor)
    token, auth_token = _bind_identity(request, actor, auth_method)
    try:
        response = await call_next(request)
    finally:
        execution.CURRENT_AUTH_METHOD.reset(auth_token)
        execution.CURRENT_USER.reset(token)
    if set_cookie:
        response.set_cookie('admuse_studio_token', set_cookie, httponly=True, samesite='strict')
    return response


VIDEO_EXT = {".mp4", ".mov", ".webm", ".mkv", ".avi"}
DOC_EXT = {".md", ".txt", ".pdf", ".docx", ".doc", ".json"}
IMG_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif"}


_EVSCAN: dict[str, dict] = {}          # sid → 扫描状态 key/off/users/jobs/last/tail/text_src/text_lc
_EVSCAN_LOCK = threading.Lock()
_SEARCH_MSG_MAX = 4000
_SEARCH_TEXT_MAX = 24000
_SEARCH_HEAD_KEEP = 6000
_MD_INLINE_RE = re.compile(r"[*`~]+|__+")
_MD_LINE_PREFIX_RE = re.compile(r"(?m)^\s*(?:#{1,6}\s+|>\s*|[-*+]\s+)")
_WS_RE = re.compile(r"\s+")


def _clean_conv_line(s: str, limit: int = _SEARCH_MSG_MAX) -> str:
    if not s:
        return ""
    cleaned = _MD_LINE_PREFIX_RE.sub("", s)
    cleaned = _MD_INLINE_RE.sub("", cleaned)
    cleaned = _WS_RE.sub(" ", cleaned).strip()
    return cleaned[:limit] if len(cleaned) > limit else cleaned


def _scan_session_events(sid: str) -> dict:
    d = session_dir(sid)
    p = (d / "events.jsonl") if d else (SESSIONS_DIR / sid / "events.jsonl")
    try:
        st = p.stat()
    except OSError:
        st = None
    with _EVSCAN_LOCK:
        s = _EVSCAN.get(sid)
    if st is None:
        ns = {"key": None, "off": 0, "users": 0, "jobs": [], "last": None,
              "tail": b"", "text_src": "", "text_lc": ""}
        with _EVSCAN_LOCK:
            _EVSCAN[sid] = ns
        return ns
    ino, mt, size = st.st_ino, st.st_mtime_ns, st.st_size
    if s is not None and s["key"] == (ino, mt, size):
        return s
    # 增量条件：同 inode 且已扫偏移不超当前大小（缩量=被原地截断，兜底全扫）
    grew = (s is not None and s["key"] is not None and s["key"][0] == ino
            and s["off"] <= size)
    users = s["users"] if grew else 0
    jobs = list(s["jobs"]) if grew else []
    last = s["last"] if grew else None
    tail = s["tail"] if grew else b""
    off = s["off"] if grew else 0
    text_src = str(s.get("text_src") or "") if grew else ""
    text_lc = str(s.get("text_lc") or "") if grew else ""
    new_chunks: list[str] = []
    try:
        with p.open("rb") as f:
            f.seek(off)
            data = tail + f.read()
    except OSError:
        data = tail
    def _touch(j: str):
        nonlocal last
        if j:
            last = j
            if j not in jobs:
                jobs.append(j)
    for raw in data.split(b"\n")[:-1]:        # 末段可能是半行 → 留作下轮 tail
        off += len(raw) + 1
        if not raw.strip():
            continue
        line = raw.decode("utf-8", "replace")
        if '"type": "user"' in line or '"type":"user"' in line:
            try:
                e = json.loads(line)
            except Exception:
                continue
            if e.get("type") != "user":
                continue
            users += 1
            for j in _extract_job_ids(e.get("text") or ""):
                _touch(j)
            for r in (e.get("refs") or []):
                if isinstance(r, str):
                    for j in _extract_job_ids(r):
                        _touch(j)
            parts = []
            for r in (e.get("refs") or []):
                if isinstance(r, str) and r.strip():
                    parts.append(r.strip())
            if isinstance(e.get("text"), str) and e["text"].strip():
                parts.append(e["text"].strip())
            for a in (e.get("attachments") or []):
                if isinstance(a, dict) and isinstance(a.get("name"), str) and a["name"].strip():
                    parts.append(a["name"].strip())
            line_txt = _clean_conv_line(" ".join(parts))
            if line_txt:
                new_chunks.append(line_txt)
        elif '"type": "assistant"' in line or '"type":"assistant"' in line:
            try:
                e = json.loads(line)
            except Exception:
                continue
            if e.get("type") != "assistant":
                continue
            raw_txt = e.get("text")
            if isinstance(raw_txt, str):
                stripped = raw_txt.strip()
                if stripped and stripped != "（已停止）":
                    line_txt = _clean_conv_line(stripped)
                    if line_txt:
                        new_chunks.append(line_txt)
        elif ('"type": "product"' in line or '"type":"product"' in line
              or '"type": "task"' in line or '"type":"task"' in line):
            try:
                e = json.loads(line)
            except Exception:
                continue
            if e.get("type") not in ("product", "task"):
                continue
            _touch(e.get("job") or "")
            if e.get("type") == "product":
                p_txt = _clean_conv_line(
                    " ".join(x for x in (str(e.get("title") or "").strip(),
                                         str(e.get("text") or "").strip()) if x),
                    limit=500,
                )
                if p_txt:
                    new_chunks.append(p_txt)
        elif '"name": "write"' in line or '"name": "edit"' in line:
            try:
                e = json.loads(line)
            except Exception:
                continue
            m = _DESIGN_PATH_RE.search((e.get("args") or {}).get("path") or "")
            if m:
                _touch(m.group(1))
    if new_chunks:
        joined = "\n".join(new_chunks)
        text_src = f"{text_src}\n{joined}" if text_src else joined
        if len(text_src) > _SEARCH_TEXT_MAX:
            head = text_src[:_SEARCH_HEAD_KEEP]
            tail_budget = _SEARCH_TEXT_MAX - _SEARCH_HEAD_KEEP - 1
            tail_part = text_src[-tail_budget:]
            nl = tail_part.find("\n")
            if 0 <= nl < len(tail_part) - 1:
                tail_part = tail_part[nl + 1:]
            text_src = f"{head}\n{tail_part}" if head else tail_part
        text_lc = text_src.lower()
    ns = {"key": (ino, mt, size), "off": off, "users": users, "jobs": jobs,
          "last": last, "tail": data.split(b"\n")[-1],
          "text_src": text_src, "text_lc": text_lc}
    with _EVSCAN_LOCK:
        _EVSCAN[sid] = ns
    return ns


def _session_meta(sid: str) -> dict | None:
    """会话 meta + 消息数（列表每 5s 拉一次）"""
    d = session_dir(sid)
    m = read_json(d / "meta.json", strict=True) if d else None
    if m:
        # 目录名是 sid 唯一真相源：老/手工建的 meta 可能没 id 字段，
        # 缺 id 会让前端会话行 s.id=undefined（undefined===undefined 误判为改名中 → 崩溃）
        m.setdefault("id", sid)
        m["group"] = session_group_of(d)
        m["messages"] = _scan_session_events(sid)["users"]
    return m


def _touch_session(sid: str, title: str | None = None,
                   group: str = SESSION_GROUP_FRONT, user: str | None = None,
                   job: str | None = None, bwrap: bool | None = None,
                   canvas_id: str | None = None,
                   title_from: str = "user") -> dict:
    # 已有会话按原目录走（group 只对新建会话生效：front=平铺根，其余=sessions/<group>/）
    d = session_dir(sid)
    created = d is None
    if created:
        d = new_session_dir(sid, group)
    meta = read_json(d / "meta.json") or {"id": sid, "created": now()}
    if created:
        meta['instance'] = session_runtime.instance_id()
    meta.setdefault("job_tag", job_tag_for_sid(sid))  # 会话静态工单号（并发防撞号，注入系统提示词）
    if user:
        meta.setdefault("user", str(user)[:60])
    if job:
        meta.setdefault("job", str(job)[:60])
    if canvas_id:
        meta.setdefault("canvas_id", str(canvas_id)[:64])
    actor = str(user or execution.CURRENT_USER.get() or "")
    development = session_group_of(d) == SESSION_GROUP_FRONT and user_config.dev_mode(actor)
    meta["bwrap"] = not development or (bool(bwrap) if bwrap is not None else False)
    meta["updated"] = now()
    if title:
        meta["title"] = title[:60]
        meta["title_from"] = title_from      # user=用户改名，message=首条消息占位，model=模型取名
    elif "title" not in meta:
        meta["title"] = "新对话"
    write_json(d / "meta.json", meta)
    if created and actor and meta.get("job_tag"):
        try:
            execution.save_job_owner(str(meta["job_tag"]), actor)
        except (PermissionError, OSError):
            pass
    _refresh_session(sid)   # 快照增量（首条消息自动标题/更新时间立刻反映在侧栏）
    return meta


# 工单引用识别：只认「确实在指某张单」的写法，正文里的示例编号不算。
#   1) 明确写法 @工单:J210、production/jobs/[分组/]J210/ —— 用户已经指明是工单，直接认；
#   2) 裸 vk-YYMMDD-HHMM-xxxx —— 系统分配的机器号，不会出现在文案里，直接认；
#   3) 裸 J210 —— 短号本身有歧义（提示词里的工单示例卡 J01/J99 也是这个形状），
#      只认系统分配形态（J + 至少 3 位数字，`next_job_id` 从 J001 起）且目录真实存在。
_JOB_REF_RE = re.compile(
    r"@工单\s*[:：]\s*(?P<at>J\d[\w.\-]*|vk-\d{6}-\d{4}-[0-9a-f]{4}(?:-v\d+)?)"
    r"|production/jobs/(?:[^/\s]+/)?(?P<path>J\d[\w.\-]*|vk-\d{6}-\d{4}-[0-9a-f]{4}(?:-v\d+)?)(?=/)"
)
_BARE_VK_JOB_RE = re.compile(r"(?:sample-)?vk-\d{6}-\d{4}-[0-9a-f]{4}(?:-v\d+)?")
_BARE_JOB_RE = re.compile(r"(?<![\w.\-])J\d{3,}(?:[.\-]\w+)?(?![\w\-])")
_SAMPLE_REF_TAIL_RE = re.compile(r"样本[:：]\s*$")
_DESIGN_PATH_RE = re.compile(r"production/jobs/(?:[^/]+/)?([^/]+)/(DESIGN\.md|工单\.md)$", re.I)
_SESSION_JOB_CACHE: dict[str, tuple[float, list, str | None]] = {}


def _job_exists(job: str) -> bool:
    try:
        return store.job_dir(job).is_dir()
    except OSError:
        return False


def _extract_job_ids(txt: str) -> list[str]:
    """会话正文里点到的工单/样本（首现顺序去重）。

    明确写法与机器号无条件算；裸短号 J210 核验目录存在才算，避免把提示词里的
    示例编号（J01/J02/J03/J99）绑成工单、让会话的「工单」入口指到空单。
    `@样本:<id>` 记成样本名 sample-<id>：样本 id 就是来源工单号，裸号会被当成
    production/jobs 下那张同名工单，会话的「工单」入口就会跳到生产工单而不是样本页。
    """
    txt = txt or ""
    hits: list[tuple[int, str]] = []
    covered: list[tuple[int, int]] = []
    for m in _JOB_REF_RE.finditer(txt):
        hits.append((m.start(), m.group("at") or m.group("path")))
        covered.append((m.start(), m.end()))

    def _covered_at(i: int) -> bool:
        return any(a <= i < b for a, b in covered)

    for m in _BARE_VK_JOB_RE.finditer(txt):
        if not _covered_at(m.start()):
            hits.append((m.start(), m.group(0)))
    for m in _BARE_JOB_RE.finditer(txt):
        if not _covered_at(m.start()) and _job_exists(m.group(0)):
            hits.append((m.start(), m.group(0)))
    out: list[str] = []
    for pos, tok in sorted(hits):
        j = tok
        if j.startswith(("vk-", "sample-vk-")) and _SAMPLE_REF_TAIL_RE.search(txt[max(0, pos - 6):pos]):
            j = sample_token(sample_id_of(tok) or tok)
        if j not in out:
            out.append(j)
    return out


def _scan_session_jobs(d, bound: str = "") -> tuple[list[str], str | None]:
    """该会话触碰过的工单号（首现顺序去重）+ 最后触碰的工单。

    绑定了样本的会话（meta.job = sample-<id>）里手打的裸样本号指的就是这条样本，
    统一收成 sample-<id>，否则「工单」入口会落到同名的生产工单而不是样本页。
    """
    s = _scan_session_events(d.name)
    sid = sample_id_of(bound or str((_session_meta(d.name) or {}).get("job") or ""))
    if not sid:
        return list(s["jobs"]), s["last"]
    tok = sample_token(sid)
    jobs: list[str] = []
    for j in s["jobs"]:
        j = tok if j == sid else j
        if j not in jobs:
            jobs.append(j)
    return jobs, (tok if s["last"] == sid else s["last"])


def session_jobs(d) -> list[str]:
    return _scan_session_jobs(d)[0]


def session_last_job(d) -> str | None:
    """该会话最后触碰的工单（会话切走/切回时画布跟随用，「这个会话现在在干什么单」）"""
    return _scan_session_jobs(d)[1]


def _session_query_tokens(q: str) -> list[str]:
    if not q:
        return []
    return [t.lower() for t in q.strip().split() if t][:8]


def _session_matches_query(sid: str, m: dict, tokens: list[str]) -> bool:
    if not tokens:
        return True
    with _EVSCAN_LOCK:
        ev = _EVSCAN.get(sid)
    if ev is None:
        ev = _scan_session_events(sid)
    title_lc = str(m.get("title") or "").lower()
    jobs_lc = " ".join(str(j) for j in (m.get("jobs") or [])).lower()
    slot_lc = str(m.get("slot") or "").lower()
    sid_lc = sid.lower()
    text_lc = ev.get("text_lc") or ""
    for tok in tokens:
        if (tok not in title_lc and tok not in text_lc
                and tok not in jobs_lc and tok not in sid_lc and tok not in slot_lc):
            return False
    return True


def _session_search_snippet(sid: str, tokens: list[str]) -> str | None:
    if not tokens:
        return None
    with _EVSCAN_LOCK:
        ev = _EVSCAN.get(sid)
    text_src = (ev or {}).get("text_src") or ""
    text_lc = (ev or {}).get("text_lc") or ""
    if not text_src or not text_lc:
        return None
    best_idx = -1
    for tok in tokens:
        idx = text_lc.find(tok)
        if idx != -1 and (best_idx == -1 or idx < best_idx):
            best_idx = idx
    if best_idx == -1:
        return None
    line_start = text_src.rfind("\n", 0, best_idx) + 1
    line_end = text_src.find("\n", best_idx)
    if line_end == -1:
        line_end = len(text_src)
    line = text_src[line_start:line_end]
    pos = best_idx - line_start
    if len(line) <= 72:
        return line
    start = max(0, pos - 24)
    end = min(len(line), start + 72)
    if end - start < 72:
        start = max(0, end - 72)
    frag = line[start:end].strip()
    if start > 0:
        frag = "…" + frag
    if end < len(line):
        frag = frag + "…"
    return frag


@app.get("/api/sessions")
def api_sessions(request: Request, limit: int = 0, before: str = "", include: str = "",
                 group: str = "", user: str = "", q: str = ""):
    """现有会话快照先按分组（或「运行中」跨分组范围）、关键词、发起人筛选，再计数和分页；请求内不补建历史条目。"""
    user = (studio_user(request) or "__me__") if user == "__me__" else user.strip()
    member_only = not has_perm(request, "sessions_team")
    if member_only:
        user = str(studio_user(request) or "")
    tokens = _session_query_tokens(q)
    running = group == SCOPE_RUNNING
    if group and group != "all" and not running:
        try:
            group = parse_group(group)
        except ValueError as e:
            raise HTTPException(400, str(e))
    rows = _SESS_INDEX.get("rows") or []
    if group and group != "all" and not running:
        rows = [r for r in rows if r[2] == group]
    base = []
    members: dict[str, int] = {}
    for sid, mt, _g, _d in rows:
        hit = _SESSION_ENTRY.get(sid)
        if not hit or not hit[1] or (limit <= 0 and hit[0] != mt):
            continue
        m = hit[1]
        if running and _active_hub(sid) is None:
            continue
        if limit > 0 and not group and m.get("hidden"):
            continue  # 未指定分组的旧调用方仍默认排除批次会话。
        if tokens and not _session_matches_query(sid, m, tokens):
            continue
        creator = str(m.get("user") or "").strip()
        if creator and (not member_only or creator == user):
            # 普通成员只统计自己，别人的会话数与名字不进「成员」列表。
            members[creator] = members.get(creator, 0) + 1
        if not user or creator == user:
            base.append(m)
    base.sort(key=lambda m: (m.get("updated") or "", m["id"]), reverse=True)
    total = len(base)
    win = [m for m in base if not before or (m.get("updated") or "") < before]
    items = [dict(m) for m in (win[:limit] if limit > 0 else base)]
    if limit > 0 and include:
        inc = _build_include_entry(include)
        if (inc is not None and (running or not group or group == "all" or inc.get("group") == group)
                and (not running or _active_hub(include) is not None)
                and (not tokens or _session_matches_query(include, inc, tokens))
                and (not user or str(inc.get("user") or "").strip() == user)
                and all(m.get("id") != include for m in items)):
            items = ([dict(inc)] + items) if not before else (items + [dict(inc)])
    for m in items:
        m["live"] = _active_hub(m["id"]) is not None
        if tokens:
            snip = _session_search_snippet(m["id"], tokens)
            if snip:
                m["snippet"] = snip
    if limit <= 0:
        return Response(content=json.dumps(items, ensure_ascii=False),
                        media_type="application/json")
    return Response(content=json.dumps(
        {"items": items, "has_more": len(win) > limit, "total": total,
         "members": sorted(members.items(), key=lambda item: (-item[1], item[0]))},
        ensure_ascii=False), media_type="application/json")


_SES_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="sess-io")
_SESSION_ENTRY: dict[str, tuple[tuple[float, float], dict]] = {}   # sid → ((meta mt, events mt), 条目)
_SESS_INDEX: dict = {"ready": False, "rows": []}   # rows: [sid, (mt_meta, mt_ev), group, dir] mtime 倒序
_INDEX_LOCK = threading.Lock()
_INDEX_PATCH_LOCK = threading.RLock()   # rows 读改写串行化：补丁与全量扫描收尾互不吞行
_SESSION_GENERATIONS: dict[tuple[str, str], int] = {}
_SNAP_BUILD_HEAD = 120        # 每轮 bg 保证刷新的头部窗口条目数
_SNAP_BUILD_TAIL = 240        # 每轮补全的未构建条目数（长尾，只为工单关联口径）
# 会话快照周期（秒）：只影响跨实例/外部写入的可见延迟，本实例写入靠 _mark_session_dirty 立即复核。
_SNAP_PERIOD_S = float(os.environ.get('STUDIO_SNAP_PERIOD_S') or 120)
_SNAP_PERIOD_IDLE_S = _SNAP_PERIOD_S * 6     # 存储回收在跑时降频，别和删除抢共享盘


def _entry_mtime_of(d) -> tuple[float, float, str] | None:
    """(meta mtime, events mtime, 目录路径)——含路径分量：迁移搬家后
    rename 不改 mtime，路径变了也要使缓存条目失效重建。"""
    try:
        mt_meta = (d / "meta.json").stat().st_mtime
    except FileNotFoundError:
        return None
    try:
        mt_ev = (d / "events.jsonl").stat().st_mtime
    except FileNotFoundError:
        mt_ev = 0.0
    return mt_meta, mt_ev, str(d)


def _entry_mtime(sid: str) -> tuple[float, float, str] | None:
    d = session_dir(sid)
    if d is None:
        return None
    return _entry_mtime_of(d)


def _build_entry(sid: str, mt: tuple[float, float]) -> dict | None:
    key = (str(SESSIONS_DIR), sid)
    with _INDEX_PATCH_LOCK:
        generation = _SESSION_GENERATIONS.get(key, 0)
    m = _session_meta(sid)
    if not m:
        return None
    d = session_dir(sid)
    m["group"] = session_group_of(d) if d else SESSION_GROUP_FRONT
    bound = str(m.get("job") or "").strip()
    jobs, last = _scan_session_jobs(d, bound) if d else ([], None)
    # 建会话时记录的绑定工单（发起上下文）并入关联列表（去重置顶）：首条消息还没提到
    # 该单时，会话列表 chip / 工单页「本工单」关联也能立刻看到对应工单
    if bound and bound not in jobs:
        jobs = [bound] + jobs
    m["jobs"], m["last_job"] = jobs, last
    with _INDEX_PATCH_LOCK:
        if generation != _SESSION_GENERATIONS.get(key, 0) or session_dir(sid) is None:
            return None
        _SESSION_ENTRY[sid] = (mt, m)
    return m


def _index_pass(group: str = "") -> None:
    """后台/冷启动发现指定组，发布时保留扫描期间写入和删除补丁。"""
    with _INDEX_PATCH_LOCK:
        generations = dict(_SESSION_GENERATIONS)
    def _one(t):
        sid, g, d = t
        return (sid, g, d, _entry_mtime_of(d))
    scanned_rows = []
    discovered = list(iter_session_dirs(group)) if group else list(iter_session_dirs())
    discovered.sort(key=lambda item: (len(item[0]) > 12, item[0]), reverse=True)
    cold = not (_SESS_INDEX["ready"] or group in _SESS_INDEX.get("groups_ready", ()))
    for sid, g, d, mt in (row for batch in batched(discovered, 25) for row in _SES_POOL.map(_one, batch)):
        if mt is not None:
            scanned_rows.append((sid, mt, g, d))
            if cold and len(scanned_rows) <= 25:
                with _INDEX_PATCH_LOCK:
                    key = (str(SESSIONS_DIR), sid)
                    if generations.get(key, 0) != _SESSION_GENERATIONS.get(key, 0) or _session_forbidden(sid):
                        continue
                    remember_session_dir(sid, d)
                    _patch_rows(sid, mt)
                _build_entries_for([(sid, mt)])
    scanned = {r[0] for r in scanned_rows}
    with _INDEX_PATCH_LOCK:
        missing = [r for r in _SESS_INDEX["rows"] if r[0] not in scanned
                   and (not group or r[2] == group)]
    for sid, _mt, g, d in missing:
        cur = session_dir(sid)
        if cur is None or session_group_of(cur) == ARCHIVE_GROUP:
            continue
        mt = _entry_mtime_of(cur)
        if mt is not None:
            scanned_rows.append((sid, mt, session_group_of(cur), cur))
    with _INDEX_PATCH_LOCK:
        current = {r[0]: r for r in _SESS_INDEX["rows"]}
        rows = {sid: row for sid, row in current.items() if group and row[2] != group}
        for row in scanned_rows:
            sid = row[0]
            key = (str(SESSIONS_DIR), sid)
            if generations.get(key, 0) != _SESSION_GENERATIONS.get(key, 0):
                if sid in current:
                    rows[sid] = current[sid]
                continue
            # A confirmed DELETE can precede a delayed directory listing.
            if not _session_forbidden(sid):
                remember_session_dir(sid, row[3])
                rows[sid] = row
        for sid, row in current.items():
            key = (str(SESSIONS_DIR), sid)
            if generations.get(key, 0) != _SESSION_GENERATIONS.get(key, 0):
                rows[sid] = row
        ordered = sorted(rows.values(), key=lambda r: r[1], reverse=True)
        _SESS_INDEX["rows"] = ordered
        if group:
            _SESS_INDEX.setdefault("groups_ready", set()).add(group)
        else:
            _SESS_INDEX["ready"] = True


def _ensure_session_index(group: str = "") -> None:
    if _SESS_INDEX["ready"] or group and group in _SESS_INDEX.get("groups_ready", ()):
        return
    if _INDEX_LOCK.locked():
        return
    if not _INDEX_LOCK.acquire(blocking=False):
        return
    try:
        if not _SESS_INDEX["ready"] and (not group or group not in _SESS_INDEX.get("groups_ready", ())):
            _index_pass(group)
            rows = _SESS_INDEX["rows"]
            cands = [(sid, mt) for sid, mt, g, _d in rows if not group or g == group]
            _build_entries_for(cands[:_SNAP_BUILD_HEAD])
    finally:
        _INDEX_LOCK.release()


def _build_entries_for(cands: list) -> None:
    """并行 8 路构建缺失/变化条目：(meta,events) mtime 都没变 → 复用
    _SESSION_ENTRY 缓存零 IO；变了才重建（meta 读 + events 增量扫描）。
    _build_entry 原子写 _SESSION_ENTRY（GIL 下 dict 赋值安全）。"""
    todo = [(sid, mt) for sid, mt in cands
            if (_SESSION_ENTRY.get(sid) or (None,))[0] != mt]
    if not todo:
        return
    def _one(pair):
        sid, mt = pair
        try:
            _build_entry(sid, mt)
        except Exception:  # noqa: BLE001 单条失败不拖垮窗口
            traceback.print_exc()
    list(_SES_POOL.map(_one, todo))


def _build_include_entry(sid: str) -> dict | None:
    """include 强捕条目：不在窗口内也构建出来（probeLive/画布跟随用）。
    缓存条目的 mtime 变了就地重建，千万别把建会话那一刻的空工单/零消息数一直返回。"""
    mt = _entry_mtime(sid)
    if mt is None:
        return None
    hit = _SESSION_ENTRY.get(sid)
    if hit is not None and hit[0] == mt:
        return hit[1]
    _build_entries_for([(sid, mt)])
    hit = _SESSION_ENTRY.get(sid)
    return hit[1] if hit and hit[0] == mt else None


def _patch_rows(sid: str, mt: tuple[float, float, str] | None) -> None:
    """增量补丁一行索引（补丁锁内读改写，并发补丁/扫描收尾互不吞行）。
    mt=None 删行；补丁无条件生效（含索引未就绪时——否则建会话只能等扫描兜底）。"""
    with _INDEX_PATCH_LOCK:
        rows = [r for r in _SESS_INDEX["rows"] if r[0] != sid]
        d = session_dir(sid) if mt is not None else None
        group = session_group_of(d) if d else SESSION_GROUP_FRONT
        if mt is not None and group != ARCHIVE_GROUP:     # 归档会话只按 id 打开，不进列表
            rows.append((sid, mt, group, d))
            rows.sort(key=lambda r: r[1], reverse=True)
        _SESS_INDEX["rows"] = rows


def _refresh_session(sid: str) -> None:
    """增量刷新单会话（新建/改名/首条消息/删除后调）：~3 次 stat + 单条目重建
    （ceph 上 ~20ms，写路径付得起）。同步补丁 mtime 索引行并重排——活跃会话
    立刻跳到索引头部，窗口请求不用等 bg 下轮重拍；与 in-flight 全量扫描的
    合并见 _index_pass（否则扫描收尾会用旧目录快照吞掉补丁）。"""
    key = (str(SESSIONS_DIR), sid)
    with _INDEX_PATCH_LOCK:
        generation = _SESSION_GENERATIONS.get(key, 0) + 1
        _SESSION_GENERATIONS[key] = generation
    mt = _entry_mtime(sid)
    if mt is not None:
        _build_entry(sid, mt)
    with _INDEX_PATCH_LOCK:
        if generation != _SESSION_GENERATIONS.get(key, 0):
            return
        if mt is None:
            _SESSION_ENTRY.pop(sid, None)
        _patch_rows(sid, mt)


def _sessions_snapshot() -> list[dict]:
    """全量口径（/api/jobs/{job}/sessions 工单关联用）：mtime 索引序组装**已
    构建**条目（bg 循环渐进补全，重启后头几分钟可能不齐）；不触发构建不排队。"""
    _ensure_session_index()
    out = []
    for sid, mt, _g, _d in _SESS_INDEX.get("rows") or []:
        hit = _SESSION_ENTRY.get(sid)
        if hit and hit[0] == mt and hit[1]:
            out.append(hit[1])
    return out


def _cleanup_loop() -> None:
    """过期执行的临时目录/cgroup 清理单开一线程：它要逐个 rmtree、还要读执行记录，
    跟 8s 一轮的会话索引刷新解耦，谁慢都不许拖住对方。清理本身只列本机临时目录，
    不扫共享盘（见 execution.cleanup）。"""
    while True:
        for clean in (tasks.cleanup, execution.maybe_cleanup):
            try:
                clean()
            except Exception:  # noqa: BLE001 清理失败不影响服务
                traceback.print_exc()
        time.sleep(300)


_SESSION_DIRTY: set[str] = set()
_SESSION_DIRTY_LOCK = threading.Lock()
_GROUP_DIR_MT: dict[str, int] = {}
_NOT_SESSION: set[str] = set()       # 前台根目录里的分组目录与杂项目录
_SNAP_HOT_S = 600                     # 最近 10 分钟有动静的会话每轮复核（兜住别的实例写入）
_SNAP_HOT_MAX = 50


def _mark_session_dirty(p: Path) -> None:
    if p.name in ("meta.json", "events.jsonl", "tasks.json"):
        with _SESSION_DIRTY_LOCK:
            _SESSION_DIRTY.add(p.parent.name)


common.WRITE_HOOKS.append(_mark_session_dirty)


def _recheck_session(sid: str) -> None:
    hit = _SESSION_ENTRY.get(sid)
    if hit is not None and hit[0] == _entry_mtime(sid):
        return
    _refresh_session(sid)


def _snap_group(group: str) -> None:
    """一轮增量：分组目录 mtime 变了才列一次名字认出新增/删除；之后只复核本进程写过的、
    最近 10 分钟活跃的会话。共享盘每次 stat 都是远程往返，几千个会话逐个 stat 一轮要几分钟。"""
    base = SESSIONS_DIR if group == SESSION_GROUP_FRONT else SESSIONS_DIR / group
    try:
        dir_mt = base.stat().st_mtime_ns
    except FileNotFoundError:
        return
    with _INDEX_PATCH_LOCK:
        rows = [r for r in _SESS_INDEX["rows"] if r[2] == group]
    known = {r[0] for r in rows}
    check: set[str] = set()
    if _GROUP_DIR_MT.get(group) != dir_mt:
        try:
            with os.scandir(base) as listing:
                names = {e.name: Path(e.path) for e in listing
                         if not e.name.startswith(".") and e.is_dir(follow_symlinks=False)}
        except OSError:
            return
        for name, d in names.items():
            if name in known or name in _NOT_SESSION or _session_forbidden(name):
                continue
            if (d / "meta.json").is_file():
                remember_session_dir(name, d)
                check.add(name)
            elif group == SESSION_GROUP_FRONT:
                _NOT_SESSION.add(name)
        check |= known - names.keys()
        _GROUP_DIR_MT[group] = dir_mt
    with _SESSION_DIRTY_LOCK:
        dirty = _SESSION_DIRTY & known
        _SESSION_DIRTY.difference_update(dirty)
        if len(_SESSION_DIRTY) > 5000:
            _SESSION_DIRTY.clear()           # 不是会话的同名文件攒多了：清掉，最近活跃的仍会被复核
    cutoff = time.time() - _SNAP_HOT_S
    hot = [r[0] for r in rows if max(r[1][0], r[1][1]) > cutoff][:_SNAP_HOT_MAX]
    list(_SES_POOL.map(_recheck_session, check | dirty | set(hot)))


def _snap_loop() -> None:
    """后台循环（8s）：① 增量维护 mtime 索引（_snap_group）；② 头部窗口条目
    刷新（变更重建，mtime 未变零 IO）+ 渐进补全未构建条目（每轮 60 条，
    mtime 倒序活跃优先）——几轮后全量补齐，工单关联端点回到完整口径。
    全量发现只在冷启动（_ensure_session_index / 预热）做一次。"""
    while True:
        try:
            for group in (SESSION_GROUP_FRONT, "api"):
                _ensure_session_index(group)
                with _INDEX_LOCK:
                    _snap_group(group)
                    rows = [r for r in _SESS_INDEX["rows"] if r[2] == group]
                    _build_entries_for([(sid, mt) for sid, mt, _g, _d in rows[:_SNAP_BUILD_HEAD]])
                    unbuilt = [(sid, mt) for sid, mt, _g, _d in rows if sid not in _SESSION_ENTRY]
                    _build_entries_for(unbuilt[:_SNAP_BUILD_TAIL])
        except Exception as e:  # noqa: BLE001 快照循环永不死（进程退出中除外）
            if pool_closed_error(e):
                return   # 解释器退出、线程池已关 → 停循环，不再每 8s 刷
                         # 'cannot schedule new futures after interpreter shutdown'
            traceback.print_exc()
        time.sleep(_SNAP_PERIOD_S)


def _requested_bwrap(body: dict) -> bool | None:
    """建会话时的执行模式请求：`bwrap` 为当前字段；旧会话级沙箱参数 `sandbox` 仍会被外部
    调用方透传，按同语义解释，避免静默忽略后误开开发模式。
    关闭沙箱仍需当前执行者的开发授权与前台会话范围。调用方全部改用 `bwrap` 后可删本兼容分支。"""
    for key in ("bwrap", "sandbox"):
        value = body.get(key)
        if isinstance(value, (bool, int)):
            return bool(value)
    return None


@app.post("/api/sessions")
@perf.profile_sync('chat.create_session')
def api_session_new(request: Request, body: dict = None):
    body = body or {}
    delegated = request.scope.get('studio_execution')
    delegated_rec = None
    if delegated:
        delegated_rec = execution.load(delegated)
        body = dict(body, group='api', bwrap=True)
    sid = new_sid()  # vk-yymmdd-hhmm-x4：会话目录与工单目录同名，按名即时间序
    try:
        group = parse_group(body.get("group"))
    except ValueError as e:
        raise HTTPException(400, str(e))
    if not delegated and not has_perm(request, "sessions_team") and group != SESSION_GROUP_FRONT:
        raise HTTPException(403, "当前账号只能创建前台会话")
    job_arg = str(body.get("job") or "").strip() or None
    canvas_id = str(body.get("canvas_id") or "").strip() or None
    if job_arg:
        if not (is_job_name(job_arg) or bool(sample_id_of(job_arg)) or canvas_projects._is_valid_job_id(job_arg)):
            raise HTTPException(400, "工单号无效")
        auth_method = str(getattr(request.state, "auth_method", "") or "").strip().lower()
        actor_raw = str(studio_user(request) or "").strip()
        parent_auth = str((delegated_rec or {}).get("auth_method") or "").strip().lower()
        is_priv_caller = (
            (not delegated and auth_method in ("service", "local"))
            or (bool(delegated) and (
                parent_auth in ("service", "local")
                or (parent_auth != "token" and execution._is_service(actor_raw, ""))
            ))
        )
        eff_check_auth = parent_auth if delegated else auth_method
        can_team_job = permissions.can(actor_raw, "jobs", auth_method=eff_check_auth)
        if not is_priv_caller and not can_team_job:
            actor = execution.require_user(studio_user(request))
            if sample_id_of(job_arg):
                raise HTTPException(403, "当前账号不能绑定样本工单")
            if not canvas_projects.actor_owns_job(job_arg, actor):
                raise HTTPException(403, "当前账号只能绑定自己创建的工单")
    if canvas_id:
        if not has_perm(request, "canvas"):
            raise HTTPException(403, "当前账号没有节点画布权限")
        if group != SESSION_GROUP_FRONT:
            raise HTTPException(400, "画布会话只支持前台分组")
        if job_arg:
            raise HTTPException(400, "会话不能同时绑定工单与画布")
        actor, restricted = _canvas_actor(request)
        try:
            canvas_projects.require_canvas_access(canvas_id, actor, restricted)
        except canvas_projects.CanvasError as e:
            return JSONResponse(e.payload, status_code=e.status)
    # 创建者仅用于追溯。
    # + 绑定工单（可选 body.job：工单页发起时前端随建会话传入）或绑定画布（可选 body.canvas_id）一并落 meta
    meta = _touch_session(sid, body.get("title"),
                   group=group, user=studio_user(request),
                   job=job_arg,
                   bwrap=_requested_bwrap(body), canvas_id=canvas_id)
    if job_arg and studio_user(request):
        try:
            execution.save_session_job(sid, studio_user(request), job_arg, group=group)
        except (PermissionError, OSError):
            pass
    if canvas_id:
        actor, restricted = _canvas_actor(request)
        try:
            canvas_projects.bind_session(canvas_id, sid, actor, restricted)
        except canvas_projects.CanvasError as e:
            sd_cleanup = session_dir(sid)
            if sd_cleanup is not None and sd_cleanup.is_dir():
                shutil.rmtree(sd_cleanup, ignore_errors=True)
            forbid_session_dir(sid)
            with _INDEX_PATCH_LOCK:
                _SESSION_ENTRY.pop(sid, None)
                _patch_rows(sid, None)
            return JSONResponse(e.payload, status_code=e.status)
    session_runtime.publish_status(sid, 'empty')
    return {**meta, 'group': group, 'messages': 0}


def session_published_render(sid: str) -> bool:
    """会话是否已发布成片：有 done 的 render 任务且带成片地址。

    只用于到点判定：成片已发布就说明活已经干完了，不该把整轮判成超时。"""
    directory = session_dir(sid)
    if directory is None:
        return False
    for task in tasks.session_tasks(sid):
        if task.get('type') != 'render' or task.get('status') != 'done':
            continue
        if (task.get('result') or {}).get('url'):
            return True
    return False


@app.get("/api/sessions/{sid}")
def api_session_get(sid: str, request: Request = None):
    d = session_dir(sid)
    if d is None or not d.is_dir():
        raise HTTPException(404)
    events = []
    txt = read_text_cached(d / "events.jsonl")
    if txt:
        for line in txt.splitlines():
            if line.strip():
                try:
                    events.append(json.loads(line))
                except Exception:
                    pass
    session_runtime.restore_status(sid)
    status = session_runtime.status(sid)
    control = session_runtime.active(sid)
    deadline_delivered = (control.delivered.is_set() if control
                          else session_runtime.deadline_delivered(events))
    if not control and status['state'] == 'completed' and not deadline_delivered:
        deadline = session_runtime.session_deadline(sid)
        deadline_delivered = deadline is not None and time.time() >= deadline
    # 先读终态再读任务，避免截止回调把旧的 running 任务快照误当成交付完成。
    tasks_now = tasks.session_tasks(sid)
    for task in tasks_now:
        if task.get('type') == 'agent':
            task.pop('activity', None)
    if (deadline_delivered and status['state'] == 'completed' and status.get('terminal') is True
            and session_group_of(d) == 'api' and request is not None
            and getattr(request.state, 'auth_method', None) == 'service'):
        # 兼容调用方等全部任务、取最后一次 render 的契约；不改后台任务真源。
        tasks_now = tasks.published_delivery_tasks(tasks_now)
    if not control:
        # 这一轮不在本进程里跑：没有结果行的工具事件不会再有人收口，就地给个终态，
        # 否则前端按 running 过滤掉，那条命令会从历史里整行消失。正在跑的那轮
        # 由直播行承载，不能提前标（会跟直播行重复且把它说成中断）。
        _mark_interrupted_tools(events)
    return {"meta": _build_include_entry(sid), "events": _merge_deltas(events), "tasks": tasks_now,
            "live": _active_hub(sid) is not None, "status": status}


def _mark_interrupted_tools(events: list[dict]) -> None:
    """没有对应结果行的 running 工具事件就地改成中断终态（不挪位置、不改磁盘）。"""
    pending: dict[tuple, int] = {}
    for i, ev in enumerate(events):
        if ev.get('type') != 'tool':
            continue
        key = (ev["call_id"],) if ev.get("call_id") else (
            ev.get("name"), json.dumps(ev.get("args"), sort_keys=True, ensure_ascii=False, default=str))
        if ev.get('status') == 'running':
            pending.setdefault(key, i)
        else:
            pending.pop(key, None)
    for i in pending.values():
        events[i] = {**events[i], 'status': 'interrupted', 'dur_ms': None,
                     'result': '（这一轮被中断，命令没有返回结果）'}


@app.get('/api/sessions/{sid}/status')
async def api_session_status(sid: str):
    if not SID_RE.fullmatch(sid):
        raise HTTPException(404, '会话不存在')
    session_runtime.caller_poll(sid)
    return JSONResponse(session_runtime.status(sid), headers={'Cache-Control': 'no-store'})


_REASONING_ITEM_TYPES = frozenset({"reasoning", "thinking", "redacted_thinking"})


def _has_reasoning(ev: dict) -> bool:
    """这一轮是否真的带回了思考块（明文或密文）。

    `responses_items` 是整轮内容块的封装，除思考外还装 text / tool_use：不返思考的轮次
    （DeepSeek 常见）同样有这个字段，凭字段存在就判「有加密思考」会误报。
    而 `reasoning_details` 只在思考块出现时才下发，有值即代表想过。"""
    items = ev.get("responses_items")
    if isinstance(items, list) and any(
            isinstance(it, dict) and str(it.get("type") or "") in _REASONING_ITEM_TYPES
            for it in items):
        return True
    return bool(ev.get("reasoning_details"))


def _for_client(ev: dict) -> dict:
    """事件出站（直播/列表）前的裁剪：加密推理只服务端回放（GPT 的 reasoning item、
    带签名的 reasoning_details），前端只需知道「这步确实想过但只有密文」。
    """
    out = ev
    private_fields = EVENT_PRIVATE_FIELDS
    if any(field in ev for field in private_fields):
        out = {k: v for k, v in ev.items() if k not in private_fields}
        # 本事件已有明文思考就不用再标：加密标记只表示「想过但这段只有密文」
        if _has_reasoning(ev) and not ev.get("thinking"):
            out["reasoning_encrypted"] = True
    return out


_DELTA_APPEND_KINDS = {"thinking", "tool_raw", "tool_out", ""}


def _merge_deltas(events: list[dict]) -> list[dict]:
    """合并历史中的连续增量，累计文本只在每段结束时拼接。"""
    out: list[dict] = []
    parts: list[str] = []
    for ev in events:
        prev = out[-1] if out else None
        kind = ev.get("kind", "")
        if (ev.get("type") == "delta" and prev is not None
                and prev.get("type") == "delta" and prev.get("kind", "") == kind
                and kind in _DELTA_APPEND_KINDS):
            if not parts:
                parts.append(prev.get("text") or "")
            parts.append(ev.get("text") or "")
            continue
        if parts:
            out[-1]["text"] = ''.join(parts)
            parts.clear()
        out.append(_for_client(dict(ev)))
    if parts:
        out[-1]["text"] = ''.join(parts)
    return out


def skills_scope(request: Request | None) -> str:
    """技能归属范围：无团队技能管理权限时只含团队平铺与本人技能，其余为空（全部）。

    只认服务端可信身份与子权限策略，客户端参数不作依据。"""
    return '' if has_perm(request, 'skills_manage') else str(studio_user(request) or '')


@app.get("/api/skills")
def api_skills(request: Request):
    """当前可用的 skill 清单（前端技能开关数据源；core=主 skill，正文常驻注入；
    kind=tool 能力技能 / kind=production 生产技能；source=builtin 平台 / prod 生产 / user 用户）。
    普通成员只含团队平铺技能与他自己的。"""
    return {"skills": available_skills(actor=skills_scope(request))}


@app.get("/api/skills/strategies")
def api_skill_strategies(request: Request):
    """生产策略清单（前端「先选策略」面板数据源）：只扫 .muse/skills-prod/
    （生产技能文件夹，不碰工具技能）+ .muse/skills-user/（带 strategy+template 的）。
    普通成员不展示用户技能。"""
    return {"strategies": skills.production_strategies(actor=skills_scope(request))}


@app.get("/api/skills/prod")
def api_skill_prod():
    """「技能」页数据源：只列 .muse/skills-prod/ 里的生产技能（快端点，不扫能力技能）。"""
    return {"skills": skills.list_prod_skills()}


@app.get("/api/skills/user")
def api_skill_user(request: Request):
    """「技能」页数据源：只列 .muse/skills-user/ 里用户上传的技能（可编辑可删；
    不进策略清单）。快端点，不扫平台管理的 .muse/skills/；普通成员不展示用户技能。"""
    return {"skills": skills.list_user_skills(actor=skills_scope(request))}


@app.post("/api/skills/upload")
async def api_skill_upload(file: UploadFile, request: Request):
    """技能唯一创建入口：上传 .zip 技能包，落 .muse/skills-user/<登录名>/<技能名>/。

    包内根目录或唯一顶层文件夹里要有 SKILL.md；一个包一个技能。"""
    owner = studio_user(request)
    if not owner:
        raise HTTPException(400, "上传技能需要登录身份")
    data = await file.read()
    try:
        # zip 解包在 ceph 上写几十个小文件，属重阻塞 I/O → 甩线程池，不占事件循环
        meta = await run_in_threadpool(skills.install_zip, data, file.filename or "", owner)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:  # noqa: BLE001 —— zip 损坏/磁盘错误等
        raise HTTPException(400, f"技能上传失败：{e}")
    return {"ok": True, "updated": bool(meta.get("updated")),
            "skill": {"name": meta["name"], "description": meta["description"],
                      "kind": meta["kind"], "source": meta["source"],
                      "owner": meta.get("owner") or ""}}


@app.delete("/api/skills/{name}")
def api_skill_delete(name: str, request: Request):
    """删 skill：成员只能删自己的；团队平铺与生产技能只有开发者能删。"""
    try:
        skills.remove_skill(name, skills_scope(request))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


# ── 技能文件管理（前端「技能」页：轻量文件管理器 + 文本编辑器）───────────


@app.get("/api/skills/{name}/zip")
def api_skill_zip(name: str, request: Request):
    """「技能」页「打包下载」：把整个技能目录打成一个 zip 返回（包内结构可直接再上传）。"""
    try:
        data = skills.export_skill_zip(name, skills_scope(request))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return Response(data, media_type="application/zip", headers={
        'Content-Disposition': f"attachment; filename*=UTF-8''{quote(name + '.zip')}",
        'Cache-Control': 'no-store'})


@app.get("/api/skills/{name}/files")
def api_skill_files(name: str, request: Request):
    """技能目录文件列表（相对路径 + 大小）。"""
    try:
        return {"files": skills.list_skill_files(name, skills_scope(request))}
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/skills/{name}/file")
def api_skill_file(name: str, path: str, request: Request):
    """读技能内一个文本文件（>300KB 拒读）。"""
    try:
        return skills.read_skill_file(name, path, skills_scope(request))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.put("/api/skills/{name}/file")
def api_skill_save_file(name: str, request: Request, body: dict = {}):
    """保存技能内一个文本文件；SKILL.md 保存时校验 frontmatter（不合规 400）。
    成员只能改自己目录里的技能。"""
    try:
        return skills.write_skill_file(name, str(body.get("path") or ""),
                                       str(body.get("content") or ""), skills_scope(request))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.patch("/api/sessions/{sid}")
def api_session_rename(sid: str, request: Request, body: dict = None):
    """会话改名。执行模式已改为用户级全局开发开关，不再按会话切。"""
    body = body or {}
    name = body.get("name")
    if not isinstance(name, str):
        raise HTTPException(400, "name is required")
    d = session_dir(sid)
    meta = read_json(d / "meta.json") if d else None
    if not meta:
        raise HTTPException(404, "会话不存在")
    name = name.strip()
    if name:
        meta["title"] = name[:60]
        meta["title_from"] = "user"     # 用户改名后不再让模型覆盖
    else:
        meta.pop("title", None)
        meta.pop("title_from", None)
        meta.pop("title_gen_at", None)  # 清空名字等于重置，下一条消息可以重新取名
    meta["updated"] = now()
    write_json(d / "meta.json", meta)
    _refresh_session(sid)   # 快照增量：改名立刻反映在侧栏
    return {"ok": True}


@app.post("/api/sessions/{sid}/truncate")
def api_session_truncate(sid: str, body: dict = None, request: Request = None):
    """回退编辑：从某条 user 消息（含）起删掉其后全部落盘事件。
    body: {ts: 该 user 事件的 ts}。只回退对话记录——已经实际造成的改动
    （生成的文件 / 工单 / 资产等）不在回退范围内，由调用方（前端警告框）告知用户。"""
    ts = (body or {}).get("ts")
    if not isinstance(ts, (int, float)):
        raise HTTPException(400, "ts is required")
    if _active_hub(sid) is not None:
        raise HTTPException(409, "该会话有进行中的轮次，请先点「停止」再回退编辑")
    d = session_dir(sid)
    ev_file = (d / "events.jsonl") if d else (SESSIONS_DIR / sid / "events.jsonl")
    if not ev_file.exists():
        raise HTTPException(404, "会话还没有消息记录")
    with _session_idle(sid, "回退编辑"):
        kept: list[str] = []
        found = False
        for line in ev_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            if not line.strip():
                continue
            if found:
                continue
            try:
                e = json.loads(line)
            except Exception:
                kept.append(line)
                continue
            if (e.get("type") == "user" and isinstance(e.get("ts"), (int, float))
                    and abs(e["ts"] - ts) < 0.001):
                found = True  # 这条及其后全部丢弃
                continue
            kept.append(line)
        if not found:
            raise HTTPException(404, "未找到要编辑的消息")
        tmp = ev_file.with_suffix(".jsonl.tmp")
        tmp.write_text("\n".join(kept) + ("\n" if kept else ""), encoding="utf-8")
        tmp.replace(ev_file)
    invalidate_path(ev_file)   # stat memo 即时失效：截断后重读不拿旧长度
    _touch_session(sid)
    return {"ok": True}


@app.post("/api/sessions/{sid}/compact")
def api_session_compact(sid: str, request: Request, body: dict = None):
    """空闲时生成并保存上下文摘要。"""
    if not SID_RE.fullmatch(sid):
        raise HTTPException(404, "会话不存在")
    if _active_hub(sid) is not None:
        raise HTTPException(409, "该会话有进行中的轮次，请先点「停止」再压缩")
    model = str((body or {}).get("model") or "").strip() or None
    focus = (body or {}).get("focus") or ""
    if not isinstance(focus, str) or len(focus) > 8000:
        raise HTTPException(400, "压缩重点必须是 8000 字以内的文本")
    d = session_dir(sid)
    if d is None or not (d / "events.jsonl").exists():
        raise HTTPException(400, "会话还没有消息记录")

    def emit(type_: str, **kw):
        ev = user_config.redact({"ts": now_ts(), "type": type_, **kw}, execution.CURRENT_USER.get())
        append_jsonl(d / "events.jsonl", ev)
        return ev

    try:
        with _session_idle(sid, "压缩"):
            model = _turn_model(sid, model, studio_user(request))
            r = agent.compact_session(sid, model, emit, focus=focus.strip())
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, f"压缩失败：{e}")
    if not r.get("ok"):
        raise HTTPException(400, r.get("reason") or "没有可压缩的内容")
    _touch_session(sid)
    return r


# 会话删除垃圾箱（在 sessions/ 树外，防 iter_session_dirs 把残骸当会话/分组扫出来；
# 调用时从 SESSIONS_DIR 现求值——测试把它 patch 到 tmp，不能 import 期定死）
def _sess_trash_dir() -> Path:
    return SESSIONS_DIR.parent / ".trash" / "sessions"


def _bg_rmtree_trash(d: Path) -> None:
    """后台慢删垃圾箱目录：失败留残骸，由 _sess_trash_sweep 兜底重试。"""
    try:
        shutil.rmtree(d)
    except Exception:  # noqa: BLE001 后台删除失败不致命：残骸留在垃圾箱等 sweep
        traceback.print_exc()


def _session_tmp_dir(sid: str) -> Path:
    return sandbox.SESSION_TMP_ROOT / sid


def _bg_rm_session_tmp(d: Path) -> None:
    """会话删除后清它的沙箱 /tmp（本机盘，仍走后台，别堵住删除接口）。"""
    try:
        shutil.rmtree(d)
    except OSError:
        traceback.print_exc()


def _sess_trash_sweep() -> None:
    """清垃圾箱里滞留超 1 天的残骸（后台 rmtree 中断/失败的兜底），尽力而为。"""
    try:
        tdir = _sess_trash_dir()
        if not tdir.is_dir():
            return
        cutoff = time.time() - 86400
        for p in tdir.iterdir():
            try:
                if p.stat().st_mtime < cutoff:
                    shutil.rmtree(p, ignore_errors=True)
            except OSError:
                pass
    except OSError:
        pass


@app.delete("/api/sessions/{sid}")
def api_session_del(sid: str, request: Request = None):
    if _active_hub(sid) is not None:
        raise HTTPException(409, "该会话还有进行中的轮次，请先点「停止」再删除")
    d = session_dir(sid)
    is_front = session_group_of(d) == SESSION_GROUP_FRONT
    if d is not None and d.is_dir():
        with _session_idle(sid, "删除"):
            trash = _sess_trash_dir() / f"{sid}.{int(time.time() * 1000):x}"
            try:
                trash.parent.mkdir(parents=True, exist_ok=True)
                os.replace(d, trash)
                threading.Thread(target=_bg_rmtree_trash, args=(trash,), daemon=True,
                                 name=f"sess-del-{sid}").start()
            except OSError:
                try:
                    shutil.rmtree(d)
                except OSError as e:
                    raise HTTPException(500, f"删除会话失败：{e}")
    # 墓碑代替裸 forget：文件系统 rename 后旧路径仍可 stat 数秒（可见性滞后），裸 forget
    # 的重探会把已删会话重新回填进索引 → 侧栏马上复活、点开是空壳。期内一律视为不存在。
    forbid_session_dir(sid)
    with _INDEX_PATCH_LOCK:
        key = (str(SESSIONS_DIR), sid)
        _SESSION_GENERATIONS[key] = _SESSION_GENERATIONS.get(key, 0) + 1
        _SESSION_ENTRY.pop(sid, None)
        _patch_rows(sid, None)
    with _EVSCAN_LOCK:
        _EVSCAN.pop(sid, None)
    if d is not None:
        invalidate_path(d / "meta.json")
        invalidate_path(d / "events.jsonl")
    stale_tmp = _session_tmp_dir(sid)
    if stale_tmp.is_dir():
        threading.Thread(target=_bg_rm_session_tmp, args=(stale_tmp,), daemon=True,
                         name=f"sess-tmp-{sid}").start()
    _sess_trash_sweep()
    return {"ok": True}


# ── 聊天（NDJSON 流式）────────────────────────────────────────────────
# 会话引用（前端把左侧会话行拖到对话区 = 正文插 @会话:<sid>）：
# sid 形态同 SID_RE，但这里要能从正文里连前缀一起捞，故单独一套（长形态放前面，先吃到完整 sid）；
# 前缀中英文都认（手打 @session:<sid> 等价）
_SESSION_ID_PATTERN = r"(?:(?:\d{6}-\d{4}-)?[0-9a-f]{12}|vk-\d{6}-\d{4}-[0-9a-f]{4}|\d{6}-\d{4}-[0-9a-f]{4})"
_SESSION_REF_RE = re.compile(r"@(?:会话|session)\s*[:：]\s*(" + _SESSION_ID_PATTERN + r")", re.I)


def _session_ref_hint(ident: str) -> str:
    """@会话:<sid> → 指向被引用会话的对话记录，让 agent 自己去读，而不是猜"""
    sid = (ident or "").lower()
    d = session_dir(sid) if sid else None
    meta = (read_json(d / "meta.json") if d else None) or {}
    if not meta:
        return f"@会话:{ident}（会话不存在或已删除，请向用户确认要引用哪个会话）"
    group = session_group_of(d) if d else SESSION_GROUP_FRONT
    gpath = "" if group == SESSION_GROUP_FRONT else f"{group}/"
    title = meta.get("title") or "新对话"
    owner = str(meta.get("user") or "").strip()
    try:
        rounds = _scan_session_events(sid)["users"]
    except Exception:
        rounds = 0
    return (f"@会话:{sid}「{title}」（用户引用/拖入的另一个会话"
            f"{'，发起人 ' + owner if owner else ''}，共 {rounds} 轮用户消息，"
            f"最后更新 {meta.get('updated') or '—'}。它的对话记录在 "
            f"production/studio/sessions/{gpath}{sid}/events.jsonl；"
            f"需要它的上下文、结论或产物时直接 read 该文件（很长就取末尾），不要凭空猜测）")


def _session_refs_in(text: str) -> list[str]:
    """正文里点到的会话引用（首现顺序去重）：`@会话:<sid>` / `@session:<sid>` → `@会话:<sid>`"""
    out: list[str] = []
    for m in _SESSION_REF_RE.finditer(text or ""):
        r = f"@会话:{m.group(1).lower()}"
        if r not in out:
            out.append(r)
    return out


def _ref_hint(r: str) -> str:
    """把 @引用 展开成给 agent 的提示"""
    m = _SESSION_REF_RE.match(r or "")
    if m:
        return _session_ref_hint(m.group(1))
    if r.startswith("@人设:NP"):
        identifier = r.split(':', 1)[1].strip().split()[0]
        if re.fullmatch(r'NP\d{6}', identifier):
            d = persona_api.library().get(identifier)
            if d:
                return (f"{r}（两图人设，状态：{d['status']}；"
                        f"纯角色参考：{d['images']['ref_sheet']}；口播场景参考：{d['images']['full_scene']}。"
                        f"用 vk lookup persona --get {identifier} --view full_scene --json "
                        "读取外观、场景与音色；纯角色图不代表剧情环境。非active须先检查批准。）")
    if r.startswith("@工单:"):
        m = re.match(r"\s*(J\d+|vk-\d{6}-\d{4}-[0-9a-f]{4}(?:-v\d+)?)\s*(.*)", r.split(":", 1)[1], re.S)
        job = (m.group(1).upper() if m and m.group(1)[0] in "Jj" else m.group(1)) if m else r.split(":", 1)[1].strip()
        extra = (m.group(2).strip() if m else "")
        jd = store.job_dir(job)
        gpath = "" if store.job_group(job) == "front" else f"{store.job_group(job)}/"
        mf = read_json(jd / "manifest.json")
        if mf:
            title = data_file_title(jd) or mf.get("title", "")
            hint = f"{r.split(':', 1)[0]}:{job}「{title}」（目录：production/jobs/{gpath}{job}，可 read 其 manifest.json / JOB.md 了解结构、分镜与资产）"
        elif jd.is_dir() and (store.find_data_file(jd) or (jd / ".vk" / job).is_dir()):
            hint = (f"@工单:{job}（**进行中工单**：成片尚未发布，无 manifest.json；"
                    f"画布文件：production/jobs/{gpath}{job}/，逐镜生成台账：{gpath}{job}/.vk/{job}/jobs/ledger.json，"
                    f"可直接 read 台账（每镜 status：queued 排队/submitted 生成中/collected 完成/failed 失败）向用户汇报进度）")
        else:
            hint = f"@工单:{job}（工单不存在或无 manifest.json，请先向用户确认）"
        if extra:
            hint += f"，引用元素：{extra}"
        return hint
    return r


@app.get("/api/models/config")
def api_model_config(request: Request):
    return user_config.public_profile(execution.require_user(studio_user(request)))


@app.put("/api/models/config")
def api_model_config_save(request: Request, body: dict):
    try:
        user = execution.require_user(studio_user(request))
        value = user_config.save_profile(user, body)
        agent.reload_user_models(user)
        return value
    except (ValueError, PermissionError) as e:
        raise HTTPException(400, str(e))


@app.get("/api/models")
def api_models(request: Request):
    """可切换的 LLM 模型（共享：自部署 sglang 双网关 qwen/glm + 当前用户的专属模型，"""
    return llm_models_public(studio_user(request))


def _make_emit(sid: str, hub, user: str = "", disabled_skills: list[str] | None = None):
    actor = user or execution.CURRENT_USER.get()
    """api_chat / api_chat_retry 共用的事件发射器：落盘 + 发布进直播总线"""
    scope = execution.restricted_actor(actor, sid)
    event_lock = threading.Lock()

    def emit(type_: str, persist: bool = True, **kw):
        if type_ == 'user' and 'skill_metadata' not in kw:
            kw['skill_metadata'] = skills.referenced_skill_metadata(
                kw.get('text') or '', set(disabled_skills or []), scope)
        with event_lock:
            ev = user_config.redact({"ts": now_ts(), "type": type_, **kw}, actor)
            if persist:
                d = session_dir(sid) or SESSIONS_DIR / sid
                append_jsonl(d / "events.jsonl", ev)
            hub.publish({**ev, "_persist": persist}, persisted=persist)
            return ev
    emit._redacts_events = True
    return emit


def _settle_dangling_tools(sid: str, hub) -> None:
    """起轮前结算悬空 tool running：旧进程若死在工具"""
    for ev in agent.settle_restart_tools(sid):
        hub.publish({**ev, "_persist": True}, persisted=True)


def _start_turn(sid: str, hub, history: list[dict],
                model: str | None, disabled_skills: list[str] | None, **options):
    try:
        return _start_turn_impl(sid, hub, history, model, disabled_skills, **options)
    except BaseException:
        control = getattr(hub, 'control', None)
        if control:
            session_runtime.finish(sid, control)
        _STOP.pop(sid, None)
        clear_turn_marker(sid)
        _discard_turn(sid, hub)
        raise


def _start_turn_impl(sid: str, hub, history: list[dict],
                model: str | None, disabled_skills: list[str] | None,
                *, stream: bool = True, startup: perf.StartupTrace | None = None):
    """api_chat / api_chat_retry 共用：起后台线程跑一轮 agent，返回流式响应"""
    session_runtime.claim_session(sid)
    actor = execution.CURRENT_USER.get()
    parent_execution = execution.CURRENT_PARENT.get()
    auth_method = execution.CURRENT_AUTH_METHOD.get()
    resume_id = ""
    if not actor:
        resume_id = execution.binding("turn", sid)
        resumed = execution.load(resume_id)
        actor = resumed["user"]
        auth_method = str(resumed.get("auth_method") or "")
    actor = execution.require_user(actor)
    saved = execution.load(resume_id).get('model') if resume_id else None
    model = saved['key'] if saved else (agent.resolve_model(model, actor) or agent.LLM_DEFAULT)
    model = _subagent_model(sid, model)
    config = saved['config'] if saved else agent.llm_cfg(model)
    _set_turn_model(sid, hub, model, config['base'])
    stop_ev = threading.Event()
    _STOP[sid] = stop_ev
    base_emit = _make_emit(sid, hub, user=actor, disabled_skills=disabled_skills)
    def deadline_delivery():
        base_emit('assistant', text='（已达交付时限，使用最新已发布成片，本轮结束）',
                  final=True, delivery_deadline=True)
    control = session_runtime.register(sid, stop_ev,
                                       deadline=session_runtime.session_deadline(sid),
                                       published=lambda: session_published_render(sid),
                                       on_delivery=deadline_delivery,
                                       lease=session_runtime.caller_lease(sid))
    hub.control = control
    timeout_emitted = False
    def emit(type_: str, **kw):
        nonlocal timeout_emitted
        if control.suspending.is_set():
            return {"ts": now_ts()}
        if kw.get('persist', True) and control.delivered.is_set() and type_ in ('assistant', 'error'):
            # 截止完成事件已由到期回调落盘，迟到收尾不重复覆盖。
            control.outcome = 'completed'
            return
        if kw.get('persist', True):
            if control.timed_out.is_set() and type_ in ('assistant', 'error'):
                type_ = 'assistant'
                kw.update(text='（会话已超时，本轮等待已结束；后台生产状态请以任务卡为准）', stop_reason='timeout', final=False)
            elif control.abandoned.is_set() and type_ in ('assistant', 'error'):
                type_ = 'assistant'
                kw.update(text=f'（调用方已 {control.caller_lease / 60:g} 分钟未查询进度，判定失联，本轮已停止以释放并发额度）',
                          stop_reason='stopped', final=False)
            timeout_emitted = type_ == 'assistant' and kw.get('stop_reason') == 'timeout'
            if type_ == 'error':
                control.outcome = 'failed'
            elif type_ == 'assistant':
                if kw.get('stop_reason') in ('paused', 'stopped', 'timeout'):
                    control.outcome = kw['stop_reason']
                elif kw.get('text') == PAUSE_TEXT:
                    control.outcome = 'paused'
                elif kw.get('text') == '（已停止）':
                    control.outcome = 'stopped'
                elif kw.get('final'):
                    control.outcome = 'completed'
        return base_emit(type_, **kw)
    emit._redacts_events = True
    if not stream:
        hub.retain_tail()
    queues = _queue_handle(sid)  # 队列住后端，ctx 引用传进 run_agent（对齐 pi PendingMessageQueue 在 core）
    _gate_sd = session_dir(sid)
    meta = read_json(_gate_sd / "meta.json") if _gate_sd else {}
    gate = session_gate(model)
    acc_gate = account_gate(actor)   # 账号级：不分分组，超限排队
    # 前台只登记真实总量、不排队；专属端点额度封的是独占算力，对所有分组生效
    gate_bypass = session_gate_bypass(_gate_sd) and not (gate is not None and gate.strict)
    mark_turn_running(sid, model, disabled_skills)

    def _run_once(history_once: list[dict], model_once: str | None) -> None:
        nonlocal startup
        trace, startup = startup, None
        agent.run_agent(history_once,
                        {"sid": sid, "stop": stop_ev, "suspending": control.suspending, "model": model_once, "user": actor, "auth_method": auth_method, "execution_id": resume_id, "parent_execution": parent_execution,
                         "pause_ev": control.pause, "pause_text": PAUSE_TEXT,
                         "deadline": control.deadline, "timed_out_ev": control.timed_out,
                         "on_deadline": lambda: session_runtime.expire(sid, control),
                         "on_model_config": lambda key, base: _set_turn_model(sid, hub, key, base),
                         "startup": trace,
                         "disabled_skills": disabled_skills, "queues": queues,
                         "queues_lock": _QUEUES_LOCK}, emit)

    def worker():
        held = False        # 后台：持有排队额度
        bypass_held = False  # 豁免组（前台）：持有计数（不限流，只让后台准入看见真实总量）
        account_held = False  # 账号级额度：按执行账号封并行度

        def _abort_queued() -> None:
            emit("delta", persist=False, kind="gate_abort", text="排队中已停止，本轮未开始")
            paused = control.pause.is_set() and not stop_ev.is_set()
            emit('assistant', text=PAUSE_TEXT if paused else '（已停止）',
                 stop_reason='paused' if paused else 'stopped')

        try:
            if acc_gate is not None:
                st = acc_gate.stats()
                if st["total"] >= st["limit"]:
                    emit("delta", persist=False, kind="gate_wait",
                         text=f"账号会话额度已满（{actor} 总量 {st['total']}/{st['limit']}），排队等待…")
                if not acc_gate.acquire(control):
                    _abort_queued()
                    return
                account_held = True
            if gate is not None:
                if gate_bypass:
                    gate.front_enter()
                    bypass_held = True
                else:
                    st = gate.stats()
                    if st["total"] >= st["limit"]:
                        emit("delta", persist=False, kind="gate_wait",
                             text=f"会话额度已满（{gate.key} 总量 {st['total']}/{st['limit']}），排队等待…")
                    if not gate.acquire(control):
                        _abort_queued()
                        return
                    held = True
            if control.pause.is_set():
                emit('assistant', text=PAUSE_TEXT, stop_reason='paused')
                return
            if stop_ev.is_set():
                emit('assistant', text='（已停止）', stop_reason='stopped')
                return
            _run_once(history, model)
            while not stop_ev.is_set() and not control.pause.is_set():
                steering, follow = _drain_queue(sid, closing=hub)
                if not steering and not follow:
                    break
                for t in steering:
                    emit("user", text=t, kind="steering")
                for t in follow:
                    emit("user", text=t)  # 后续消息作为新轮起点落盘 user 事件
                prev2, comp2 = agent.build_context_history(sid)
                h2 = ([{"role": "user", "_compaction": True,
                        "content": comp2}] if comp2 else []) + prev2
                _run_once(h2, model)
        except Exception as e:  # noqa: BLE001
            try:
                emit("error", text=str(e)[:500])
            except Exception:
                pass
        finally:
            session_runtime.cancel_deadline(control)
            if control.timed_out.is_set() and not control.delivered.is_set() and not timeout_emitted:
                try:
                    emit('assistant', text='（会话已超时，本轮等待已结束；后台生产状态请以任务卡为准）', stop_reason='timeout')
                except Exception:
                    traceback.print_exc()
            if gate is not None:
                if held:
                    gate.release()  # 额度随轮收尾释放（含 steer/followup 续轮共用同一次持有）
                if bypass_held:
                    gate.front_exit()  # 豁免组计数随轮收尾撤掉，总量回落可能解锁后台补位
            if acc_gate is not None and account_held:
                acc_gate.release()
            if _STOP.get(sid) is stop_ev:
                _STOP.pop(sid, None)
            if not control.suspending.is_set():
                clear_turn_marker(sid)
            else:
                control.outcome = "recovering"
            with _LIVE_LOCK:
                try:
                    hub.release_sql_lock()
                finally:
                    hub.close()
                    if _LIVE.get(sid) is hub:
                        _LIVE.pop(sid, None)
                    session_runtime.finish(sid, control)
            try:
                _refresh_session(sid)
            except Exception:
                pass

    th = threading.Thread(target=worker, daemon=True, name=f"turn-{sid}")
    try:
        th.start()
    except BaseException:
        session_runtime.finish(sid, control)
        _discard_turn(sid, hub)
        _STOP.pop(sid, None)
        clear_turn_marker(sid)
        raise
    if not stream:
        return control

    return _live_response(sid, hub, full=True)


def studio_user(request: Request | None) -> str | None:
    return getattr(request.state, "execution_user", None) if request is not None else None


def member_restricted(request: Request | None) -> bool:
    """当前请求是否普通成员（网页用户且开发模式关闭），只看自己发起的会话。

    只限令牌登录的网页成员：服务凭证、执行授权与本地单用户身份不受限。"""
    if request is None:
        return False
    return bool(getattr(request.state, 'restricted', False))


def has_perm(request: Request | None, perm_key: str) -> bool:
    """基于当前请求的可信执行者与认证方式判定指定子权限。"""
    if request is None:
        return False
    actor = str(studio_user(request) or "").strip()
    auth_method = str(getattr(request.state, "auth_method", "") or "").strip().lower()
    if auth_method == "execution":
        delegated = request.scope.get("studio_execution")
        if delegated:
            try:
                rec = execution.load(delegated)
                parent_auth = str(rec.get("auth_method") or "").strip().lower()
                if parent_auth in ("service", "local") or (
                    parent_auth != "token" and execution._is_service(actor, "")
                ):
                    return True
                auth_method = "token"
            except (PermissionError, ValueError):
                return False
    return permissions.can(actor, perm_key, auth_method=auth_method)


def _front_human_user(request: Request | None) -> str | None:
    if request is None:
        return None
    if getattr(request.state, "auth_method", None) not in ("token", "local"):
        return None
    user = str(studio_user(request) or "").strip()
    return user or None


@app.get("/api/me")
async def api_me(request: Request):
    """当前用户身份与权限（local=本机单用户；token=ADMUSE_STUDIO_TOKEN 远程访问）。"""
    front_user = _front_human_user(request)
    actor = str(studio_user(request) or "")
    auth_method = str(getattr(request.state, 'auth_method', None) or "")
    return {"user": studio_user(request),
            "auth": getattr(request.state, 'auth_method', None),
            "token_required": auth_required(),
            "is_admin": bool(front_user and user_config.owner(front_user)),
            "restricted": member_restricted(request),
            "development_allowed": user_config.bwrap_optional(actor),
            "dev_mode": user_config.dev_mode(actor),
            "permissions": permissions.effective_map(actor, auth_method=auth_method)}


@app.post("/api/dev-mode")
async def api_dev_mode(request: Request, body: dict = None):
    """全局开发开关（唯一开关，无会话级）：关闭后该用户所有会话都走 bwrap。
    Linux hosted 不开放；本地授权用户只能改自己的开关。"""
    user = str(studio_user(request) or "")
    if not user_config.bwrap_optional(user):
        raise HTTPException(status_code=403, detail='宿主开发模式仅限本地运行且需管理员授权')
    enabled = bool((body or {}).get('enabled'))
    user_config.set_dev_mode(user, enabled)
    return {"ok": True, "dev_mode": enabled}


# ── 全局权限管控（仅系统管理员 access.json.owners 可见与操作）──────────────


# ── 桌面宠物包与个人偏好同步 ─────────────────────────────────────────────


def _parse_turn_opts(body: dict, sid: str, user: str | None = None) -> tuple[str | None, list[str] | None]:
    """api_chat / api_chat_retry 共用：本轮模型 key（含用户专属模型解析）+ 禁用
    skill 名单（非法值落默认）。"""
    model = _turn_model(sid, str(body.get("model") or "").strip() or None, user)
    disabled_skills = body.get("disabled_skills")
    if not (isinstance(disabled_skills, list) and disabled_skills
            and all(isinstance(x, str) for x in disabled_skills)):
        disabled_skills = None
    return model, disabled_skills


@contextmanager
def _session_idle(sid: str, action: str):
    """改共享事件流前先确认没有另一个实例正在跑这一轮。

    会话不再按创建它的实例拒绝操作（见 session_runtime.claim_session），
    所以回退/压缩/删除这类不能并发写事件流的动作，改用 MySQL 会话锁判在飞：
    与发消息用同一把锁，进程死了连接断开自动释放，不会留下永久 409。
    锁持有到操作结束，避免刚判完空闲就被另一个实例起轮。"""
    with _LIVE_LOCK:
        live = _LIVE.get(sid)
        if live is not None and not live.done:
            raise HTTPException(409, f"该会话有进行中的轮次，请等本轮结束或点「停止」再{action}")
        if current := _IDLE_SESSION_ACTIONS.get(sid):
            raise HTTPException(409, f"该会话正在{current}，请稍后再{action}")
        _IDLE_SESSION_ACTIONS[sid] = action
    handle = None
    try:
        handle = locks.hold_session(sid)
        if handle is None:
            raise HTTPException(409, f"该会话正在另一个 Studio 实例执行，请等这一轮结束再{action}")
        yield
    finally:
        try:
            if handle is not None:
                handle.release()
        finally:
            with _LIVE_LOCK:
                _IDLE_SESSION_ACTIONS.pop(sid, None)


def _claim_turn(sid: str):
    """api_chat / api_chat_retry 共用：同一会话不允许并发 agent 轮（否则两轮同时写
    一个事件流）；成功则登记本轮 LiveHub。注意：_LIVE 锁内内联判断（非重入）。
    跨实例互斥：MySQL 会话锁——他实例在跑 → 409；锁服务不可用 → 占位锁，同实例仍互斥。"""
    with _LIVE_LOCK:
        if action := _IDLE_SESSION_ACTIONS.get(sid):
            raise HTTPException(409, f"该会话正在{action}，请等操作结束再发送")
        old = _LIVE.get(sid)
        if old is not None and not old.done:
            raise HTTPException(409, "该会话上一条消息还在处理中，请等它完成或点「停止」再发")
        sql_lock = locks.hold_session(sid)
        if sql_lock is None:
            raise HTTPException(409, "该会话正在另一个 Studio 实例执行，请等这一轮跑完或到那边点「停止」后再操作")
        # 持锁后再判：存储回收也持同一把锁归档，判完不会被移走
        d = session_dir(sid)
        if d is not None and session_group_of(d) == ARCHIVE_GROUP:
            sql_lock.release()
            raise HTTPException(409, "这个会话已归档：中间素材和成片已回收，只能查看对话记录，不能继续发消息")
        try:
            session_runtime.claim_session(sid)
        except BaseException:
            sql_lock.release()
            raise
        hub = LiveHub(project=_for_client)
        hub.sql_lock = sql_lock
        _LIVE[sid] = hub
        session_runtime.publish_status(sid, 'running')
        return hub


def _discard_turn(sid: str, hub) -> None:
    with _LIVE_LOCK:
        if _LIVE.get(sid) is hub:
            _LIVE.pop(sid, None)
        try:
            hub.release_sql_lock()
        finally:
            hub.close()
            if (_LIVE.get(sid) is None and session_runtime.active(sid) is None
                    and session_runtime.status(sid)['state'] == 'running'):
                session_runtime.publish_status(sid, 'interrupted')


def _discard_failed_turn_preparation(function):
    @wraps(function)
    def guarded(sid: str, body: dict, request: Request):
        request.state.turn_preparation_hub = None
        try:
            return function(sid, body, request)
        except BaseException:
            hub = request.state.turn_preparation_hub
            if hub is not None:
                _discard_turn(sid, hub)
            raise
    return guarded


def start_session_turn(sid: str, prompt: str, model: str | None = None):
    """批量调用与普通聊天共享起轮、事件、执行身份和收尾。"""
    execution.require_user()
    hub = _claim_turn(sid)
    try:
        model = _turn_model(sid, model, execution.require_user())
        emit = _make_emit(sid, hub, user=execution.require_user())
        ev = emit('user', text=prompt, attachments=[], refs=[])
        return _start_turn(sid, hub, [{'role': 'user', 'content': agent._user_content(prompt, ev['skill_metadata']),
                                     '_ev_ts': ev['ts'], '_skills_resolved': True}],
                           model, None, stream=False)
    except BaseException:
        _discard_turn(sid, hub)
        raise


_TERMINAL_ASSISTANT_TEXTS = ("（已停止）",
                             "（本轮工具调用已达上限，先到这里。你可以让我继续。）",
                             PAUSE_TEXT)


def _turn_tail_terminal(sid: str) -> tuple[bool, str]:
    """终态复核：事件流最后一条已落盘事件若是本轮收尾态 → 上轮其实已结束"""
    try:
        events = agent.load_events(sid)
    except Exception:  # noqa: BLE001 读失败按已结束处理（漏发好过误发）
        return True, "load_events 失败"
    if not events:
        return True, "事件流为空"
    if session_runtime.deadline_delivered(events):
        return True, "交付截止已完成，不重放返工"
    last = events[-1]
    t = last.get("type")
    if t == "error":
        return True, "尾部 error（上轮已失败收尾）"
    if t == "assistant" and (last.get("final") or last.get("refusal") or (last.get("text") or "").strip()
                             in _TERMINAL_ASSISTANT_TEXTS or last.get('stop_reason') in (
                                 'paused', 'stopped', 'timeout', 'output_limit', 'step_limit')):
        return True, "尾部 assistant 收尾（最终回复/已停止/达上限）"
    return False, ""


def _inject_canvas_turn_context_into_history(
    sid: str,
    history: list[dict],
    drop: set | float | None,
    actor: str,
    restricted: bool,
) -> None:
    """将画布实时上下文按 `_ev_ts` 精准注入历史中最后一条非压缩用户消息。"""
    sd = session_dir(sid)
    meta = (read_json(sd / "meta.json") if sd else None) or {}
    if not meta.get("canvas_id") or meta.get("job"):
        return
    target_msg = next(
        (m for m in reversed(history) if m.get("role") == "user" and not m.get("_compaction")),
        None,
    )
    if target_msg is None:
        return
    excluded = set() if drop is None else (drop if isinstance(drop, set) else {drop})
    evs = [e for e in agent.load_events(sid) if e.get("ts") not in excluded]
    target_ts = target_msg.get("_ev_ts")
    matched_u = None
    if target_ts is not None:
        matched_u = next(
            (e for e in reversed(evs) if e.get("type") == "user" and e.get("ts") == target_ts),
            None,
        )
    if matched_u is None:
        matched_u = next((e for e in reversed(evs) if e.get("type") == "user"), None)
    if matched_u is None:
        return
    cblock, _ = canvas_agent.prepare_turn_context(
        sid, actor, restricted,
        matched_u.get("canvas_context"),
        str(matched_u.get("text") or ""),
    )
    if cblock and isinstance(target_msg.get("content"), str):
        target_msg["content"] = f"{target_msg['content']}\n\n{cblock}" if target_msg["content"] else cblock


def _replay_turn_core(sid: str, marker: dict, note: str) -> bool:
    """会话轮重放核心（三入口共用）：悬空工具结算 → retry_tail_ts 清尾 →"""
    hub = _claim_turn(sid)  # 409 = 已有轮在跑/用户刚发消息 → 调用方处理
    try:
        emit = _make_emit(sid, hub)
        # 悬空工具结算（必须在组历史前）：重启死在工具执行中时，把「后端刚重启了」
        # 作为工具结果喂给模型，防重发同一重启命令造成无限重启循环
        _settle_dangling_tools(sid, hub)
        drop = agent.retry_tail_ts(sid)
        model = marker.get("model") if isinstance(marker.get("model"), str) else None
        ds = marker.get("disabled_skills")
        disabled_skills = (ds if isinstance(ds, list) and ds
                           and all(isinstance(x, str) for x in ds) else None)
        replay_actor = ""
        replay_auth = ""
        if execution.CURRENT_USER.get():
            replay_actor = execution.require_user()
            replay_auth = str(execution.CURRENT_AUTH_METHOD.get() or "").strip().lower()
            model = _turn_model(sid, model, replay_actor)
            try:
                agent.pre_turn_compact(sid, model, emit, exclude_ts=drop,
                                       include_active_plan=agent._plan_enabled_for_sid(sid))
            except Exception as e:
                emit('delta', persist=False, kind='compact_error', text=f'自动压缩失败（继续用原上下文）：{e}')
        else:
            private = execution.load(execution.binding('turn', sid))
            replay_actor = str(private.get('user') or '').strip()
            replay_auth = str(private.get('auth_method') or '').strip().lower()
            model = private.get('model', {}).get('key') or model
        prev, comp_summary = agent.build_context_history(sid, exclude_ts=drop)
        history = ([{"role": "user", "_compaction": True, "content": comp_summary}]
                   if comp_summary else []) + prev
        if not history:
            _discard_turn(sid, hub)
            return False
        if replay_actor:
            eff_replay_auth = replay_auth
            if not eff_replay_auth and execution._is_service(replay_actor, replay_auth):
                eff_replay_auth = "service"
            replay_restricted = not permissions.can(replay_actor, "canvas_team", auth_method=eff_replay_auth)
            try:
                if permissions.can(replay_actor, "canvas", auth_method=eff_replay_auth):
                    _inject_canvas_turn_context_into_history(sid, history, drop, replay_actor, replay_restricted)
            except (ValueError, canvas_projects.CanvasError) as ce:
                print(f"[studio] 会话续跑跳过画布上下文注入（{sid}）：{ce}", flush=True)
        if note:
            emit("delta", persist=False, kind="retry", text=note)
        _start_turn(sid, hub, history, model, disabled_skills, stream=False)
        return True
    except Exception:
        # 起轮失败：弹掉刚登记的 hub（_claim_turn 成功后才会走到这）
        _discard_turn(sid, hub)
        raise


def _recover_chat_turn_one(sid: str, marker: dict) -> bool:
    """复核并续跑一个带在飞标记的会话轮。返回是否真的发起了续跑。
    复核（尾部已终态则不重放）后走共享重放核心 _replay_turn_core。"""
    if not session_runtime.owns_session(sid):
        return False
    if marker.get('instance') not in (None, session_runtime.instance_id()):
        return False
    d = session_dir(sid)
    if d is None or not (d / "events.jsonl").is_file():
        clear_turn_marker(sid)  # 会话已删/无历史：只清标记
        return False
    terminal, why = _turn_tail_terminal(sid)
    if terminal:
        clear_turn_marker(sid)
        session_runtime.restore_status(sid, force=True)
        print(f"[studio] 会话续跑复核：{sid} 不续跑（{why}）", flush=True)
        return False
    try:
        ok = _replay_turn_core(sid, marker if isinstance(marker, dict) else {},
                               note="后端重启中断——已自动续跑上一轮")
    except PermissionError as error:
        # 绑定随执行记录失效/缺失时无法确认执行身份，重放也过不了权限校验；
        # 清标记避免每次重启都拿同一条失败记录刷 traceback。
        clear_turn_marker(sid)
        session_runtime.restore_status(sid, force=True)
        print(f"[studio] 会话续跑复核：{sid} 不续跑（{error}）", flush=True)
        return False
    except Exception:
        # 起轮失败仍待恢复，不能把旧产物当交付终态。
        if session_runtime.active(sid) is None:
            session_runtime.publish_status(sid, 'recovering')
        raise
    if ok:
        print(f"[studio] 会话续跑：{sid} 上轮被重启打断，已自动重放最后一次 LLM 调用", flush=True)
    else:
        clear_turn_marker(sid)
        print(f"[studio] 会话续跑复核：{sid} 不续跑（组不出上下文历史）", flush=True)
    return ok


def recover_chat_turns_bg() -> None:
    """后台发现运行标记后立即复核、启动续跑，不排序或人为错峰。
    仅恢复本实例会话；互斥、终态复核与并发额度仍走普通起轮入口。"""
    from .runtime import recover_running
    if not recover_running() or not SESSIONS_DIR.is_dir():
        return
    cutoff = time.time() - 86400  # 只恢复最近 24 小时仍有事件写入的标记

    def _marked(item):
        sid, _g, d = item
        if not (d / "turn_running.json").is_file():
            return None              # 先看标记：绝大多数会话没有在飞轮次，别为它们取时间戳
        try:
            # 以事件流最后一次写入为准：它同时覆盖 user、assistant 和工具事件，
            # 比 ceph 递归 rctime 更直接，也不依赖共享盘 xattr。
            return sid if (d / "events.jsonl").stat().st_mtime >= cutoff else None
        except OSError:
            return None

    resumed = total = 0
    print("[studio] 会话续跑：正在扫描运行标记，发现后立即复核并启动", flush=True)
    try:
        marked = (sid for batch in batched(iter_session_dirs(), 25)
                  for sid in _SES_POOL.map(_marked, batch) if sid)
        for sid in marked:
            total += 1
            try:
                marker = read_json(turn_marker_path(sid))
                if _recover_chat_turn_one(sid, marker if isinstance(marker, dict) else {}):
                    resumed += 1
            except HTTPException as e:
                if e.status_code == 503:
                    print(f"[studio] 会话续跑中止（锁服务不可用，fail-closed）：{e.detail}", flush=True)
                    return
                print(f"[studio] 会话续跑：{sid} 跳过（{e.detail}）", flush=True)
            except Exception:  # noqa: BLE001 单条失败不影响其余，保留可重试的标记
                traceback.print_exc()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return
    print(f"[studio] 会话续跑完成：{resumed}/{total} 已续跑", flush=True)


def _subagent_model(sid: str, model: str | None) -> str | None:
    """子 Agent 会话（group=api）只允许 deepseek / glm / qwen：无人值守批量并发下
    opus、GPT 系列思考长、单价高，还会拉长每轮占用。违反时直接拒，不静默换模型——
    调用方（batch_loop / 画布任务）看到报错才知道自己传错了。"""
    if not model:
        return model
    d = session_dir(sid)
    if d is None or session_group_of(d) != 'api':
        return model
    cfg = agent.llm_cfg(model)
    if model_config.subagent_model_allowed(cfg):
        return model
    raise HTTPException(400, f"子 Agent 会话只能用 deepseek / glm / qwen 系列模型，"
                             f"{cfg.get('label') or model} 不允许")


def _turn_model(sid: str, requested: str | None, user: str | None) -> str | None:
    """持有会话锁后选型并保存，压缩与起轮复用同一实际实例。"""
    directory = session_dir(sid)
    group = session_group_of(directory) if directory is not None else 'front'
    if group == 'front':
        model = agent.resolve_model(requested, user) or agent.LLM_DEFAULT
        return _least_loaded_session_model(sid, [model], model)
    try:
        model = agent.resolve_session_model(requested, user, group)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    meta = (read_json(directory / 'meta.json') or {}) if directory is not None else {}
    saved = str(meta.get('model') or '').strip()
    try:
        saved = agent.resolve_session_model(saved, user, group) if saved else None
    except (PermissionError, ValueError):
        saved = None  # 共享会话的创建者模型不授予当前执行者权限。
    if not requested:
        if group == 'api' and saved:
            model = saved
    model = model or agent.LLM_DEFAULT
    pool = agent.LLM_SESSION_ROUTES.get(group, {}).get(model)
    if pool:
        candidates = []
        for key in pool:
            try:
                resolved = agent.resolve_model(key, user)
            except (PermissionError, ValueError):
                continue
            if resolved:
                candidates.append(_subagent_model(sid, resolved))
        if not candidates:
            raise HTTPException(400, '会话分流模型全部不可用，请检查当前执行者的模型配置。')
        model = _least_loaded_session_model(sid, candidates, saved)
    else:
        model = _subagent_model(sid, model)
        model = _least_loaded_session_model(sid, [model], model)
    model = _subagent_model(sid, model)
    if directory is not None and group == 'api':
        meta['model'] = model
        meta['updated'] = now()
        write_json(directory / 'meta.json', meta)
        _refresh_session(sid)
    return model


@app.post("/api/chat/{sid}/retry")
@_discard_failed_turn_preparation
def api_chat_retry(sid: str, body: dict, request: Request):
    """重试上一轮（pi _prepareRetry 同构）：**不塞用户消息**，直接以落盘历史重放"""
    if not SID_RE.fullmatch(sid):
        raise HTTPException(404, "会话不存在")
    hub = _claim_turn(sid)
    request.state.turn_preparation_hub = hub
    try:
        model, disabled_skills = _parse_turn_opts(body or {}, sid, studio_user(request))
    except BaseException:
        _discard_turn(sid, hub)
        raise
    # 悬空工具结算（同 _recover_chat_turn_one）：上次被重启打断的工具调用在这里
    # 以「后端刚重启了，请继续」的工具结果进入上下文，模型不会重发同一重启命令
    _settle_dangling_tools(sid, hub)
    emit = _make_emit(sid, hub)
    drop = agent.retry_tail_ts(sid)
    # pi pre-prompt 压缩检查（与 api_chat 同位）：失败不阻断本轮
    try:
        agent.pre_turn_compact(sid, model, emit, exclude_ts=drop,
                               include_active_plan=agent._plan_enabled_for_sid(sid))
    except Exception as e:  # noqa: BLE001
        emit("delta", persist=False, kind="compact_error", text=f"自动压缩失败（继续用原上下文）：{e}")
    prev, comp_summary = agent.build_context_history(sid, exclude_ts=drop)
    history = ([{"role": "user", "_compaction": True, "content": comp_summary}] if comp_summary else []) + prev
    if not history:
        _discard_turn(sid, hub)
        raise HTTPException(400, "没有可重试的内容（会话还没有落盘的对话历史）")
    _retry_sd = session_dir(sid)
    _retry_meta = (read_json(_retry_sd / "meta.json") if _retry_sd else None) or {}
    if _retry_meta.get("canvas_id") and has_perm(request, "canvas"):
        _actor, _restricted = _canvas_actor(request)
        try:
            _inject_canvas_turn_context_into_history(sid, history, drop, _actor, _restricted)
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        except canvas_projects.CanvasError as e:
            raise HTTPException(e.status, str(e)) from None
    return _start_turn(sid, hub, history, model, disabled_skills)


@app.post("/api/chat/{sid}")
@_discard_failed_turn_preparation
@perf.profile_sync('chat.prepare_turn')
def api_chat(sid: str, body: dict, request: Request):
    startup = perf.StartupTrace(sid)
    if not SID_RE.fullmatch(sid):
        raise HTTPException(404, "会话不存在")
    text = (body.get("text") or "").strip()
    attachments = body.get("attachments") or []  # 已上传的文件名
    refs = body.get("refs") or []                # 兼容字段：前端引用已全部改为 @引用 纯文本插入正文，这里只承载下方从正文自动提取的 @工单
    # 本轮禁用的 skill（技能开关）：存前端浏览器，随消息下发；缺省/非法=全启用
    disabled_skills = body.get("disabled_skills")
    if not (isinstance(disabled_skills, list) and disabled_skills
            and all(isinstance(x, str) for x in disabled_skills)):
        disabled_skills = None
    # 正文里手打的 @工单：Jxxx / vk-* / @工单:Jxxx 也展开成引用（用户未必走 RefPicker；
    # 不展开的话 agent 拿不到 manifest 路径提示，得自己搜目录）。兼容全角冒号与大写 J 号。
    for m in re.finditer(r"@工单\s*[:：]?\s*(J\d+|vk-\d{6}-\d{4}-[0-9a-f]{4}(?:-v\d+)?)", text, re.I):
        jid = m.group(1)
        r = f"@工单:{jid.upper() if jid[0] in 'Jj' else jid.lower()}"
        if r not in refs:
            refs.append(r)
    # 会话引用（拖左侧会话行进来 / 手打 @会话:）：走同一条 refs 通道展开成「读该会话记录」的提示
    for r in _session_refs_in(text):
        if r not in refs:
            refs.append(r)
    if not text and not attachments:
        raise HTTPException(400, "empty message")

    with startup.phase('claim_turn'):
        hub = _claim_turn(sid)
        request.state.turn_preparation_hub = hub
    try:
        model = _turn_model(sid, str(body.get('model') or '').strip() or None, studio_user(request))
    except BaseException:
        _discard_turn(sid, hub)
        raise
    # 悬空工具结算（同 _recover_chat_turn_one）：若上次轮次被重启死在工具执行中，
    # 先补合成 done 再落本轮 user 事件——工具结果在事件流里位于 user 消息之前
    _settle_dangling_tools(sid, hub)

    # 标题只取最早一轮（首条消息/首个附件），后续对话不再覆盖；手动改名（PATCH）不受影响。
    # 建会话时落的默认「新对话」不算已有标题，首条消息仍要写入真实标题
    _sd = session_dir(sid)
    _meta_pre = (read_json(_sd / "meta.json") if _sd else None) or {}
    canvas_block = ""
    sanitized_canvas_ctx = None
    if _meta_pre.get("canvas_id") and has_perm(request, "canvas"):
        _c_actor, _c_restricted = _canvas_actor(request)
        try:
            canvas_block, sanitized_canvas_ctx = canvas_agent.prepare_turn_context(
                sid, _c_actor, _c_restricted, body.get("canvas_context"), text,
            )
        except ValueError as e:
            raise HTTPException(400, str(e)) from None
        except canvas_projects.CanvasError as e:
            raise HTTPException(e.status, str(e)) from None

    _cur_title = (_meta_pre.get("title") or "").strip()
    _has_title = bool(_cur_title) and _cur_title != "新对话"
    _touch_session(sid, title=(text[:40] if text else (attachments[0] if attachments else None))
                   if not _has_title else None,
                   user=studio_user(request),   # 老会话补记发起人（setdefault 不覆盖已有）
                   title_from="message")
    if not _has_title and _sd and session_group_of(_sd) == SESSION_GROUP_FRONT:
        # 首条消息先占住侧栏，随后让模型换成不到 12 字的中文短名（用户改名优先）。
        session_title.schedule(sid, text, model=model, on_done=_refresh_session)

    emit = _make_emit(sid, hub, disabled_skills=disabled_skills)

    # 记录用户消息（附件/引用/画布选中上下文一并落盘）
    att_meta = []
    updir = session_dir(sid) or SESSIONS_DIR / sid  # 上传统一放 uploads/<sid>/，这里只记录引用
    for a in attachments:
        p = safe_relpath(a) if not Path(a).is_absolute() else Path(a)
        att_meta.append({"name": p.name, "path": a,
                         "kind": ("video" if p.suffix.lower() in VIDEO_EXT
                                  else "image" if p.suffix.lower() in IMG_EXT
                                  else "doc")})
    user_ev = emit(
        "user", text=text, attachments=att_meta, refs=refs,
        **({"canvas_context": sanitized_canvas_ctx} if sanitized_canvas_ctx else {}),
    )  # 落盘 + 进直播总线（由 gen 回放发出）

    # 组 agent 输入：正文 + 附件说明 + 引用展开 + 画布实时上下文
    parts = [text] if text else []
    for r in refs:
        parts.append(f"[引用：{_ref_hint(r)}]")
    if canvas_block:
        parts.append(canvas_block)
    for a in att_meta:
        p = ROOT / a["path"]
        extra = ""
        if a["kind"] == "doc" and p.suffix.lower() != ".pdf":
            try:
                content = p.read_text(encoding="utf-8", errors="ignore")
                extra = "，正文前 2500 字：\n" + content[:2500]
            except Exception:
                pass
        elif a["kind"] == "video":
            extra = "（可让我「拆片」或作为参考）"
        parts.append(f"[附件 {a['kind']}：{a['path']}{extra}]")
    history = [{"role": "user", "content": agent._user_content(
        "\n\n".join(parts) if parts else "(用户上传了附件)", user_ev['skill_metadata']),
        "_ev_ts": user_ev["ts"], "_skills_resolved": True}]

    try:
        agent.pre_turn_compact(sid, model, emit, exclude_ts=user_ev["ts"], include_active_plan=False)
    except Exception as e:  # noqa: BLE001
        emit("delta", persist=False, kind="compact_error", text=f"自动压缩失败（继续用原上下文）：{e}")

    # 带最近会话历史（有压缩时 = 保留区+压缩后事件，并返回摘要；新轮次剥离旧摘要计划段）
    prev, comp_summary = agent.build_context_history(sid, exclude_ts=user_ev["ts"], include_active_plan=False)
    history = ([{"role": "user", "_compaction": True, "content": comp_summary}] if comp_summary else []) + prev + history

    startup.phases['http_prepare'] = round((time.monotonic() - startup.started) * 1000, 1)
    if body.get('stream') is False:
        _start_turn(sid, hub, history, model, disabled_skills, stream=False, startup=startup)
        return JSONResponse({'id': sid, 'accepted': True}, status_code=202)
    return _start_turn(sid, hub, history, model, disabled_skills, startup=startup)


@app.post("/api/chat/{sid}/stop")
def api_chat_stop(sid: str):
    """停止当前会话及本实例关联生产任务，不领取正在执行的工单租约。"""
    if not SID_RE.fullmatch(sid):
        raise HTTPException(404, "会话不存在")
    return {"ok": session_runtime.stop(sid)}


@app.post("/api/chat/{sid}/pause")
def api_chat_pause(sid: str):
    return {'ok': session_runtime.pause(sid)}


def _queue_enqueue(sid: str, kind: str, body: dict):
    if not SID_RE.fullmatch(sid):
        raise HTTPException(404, "会话不存在")
    text = str(body.get("text") or "").strip()
    if not text:
        raise HTTPException(400, "empty message")
    hub = _active_hub(sid)
    q = _queue_handle(sid)
    with _QUEUES_LOCK:
        if hub is None or hub.done or hub.queue_closed:
            raise HTTPException(409, "该会话没有进行中的轮次，请直接发送消息")
        q[kind].append(text)
        q["changed"].set()
        steering = list(q["steering"])
        follow = list(q["followUp"])
    _publish_queue_update(sid)  # pi queue_update：队列一变就发全量余量
    return {"ok": True, "steering": steering, "followUp": follow}


@app.post("/api/chat/{sid}/steer")
def api_chat_steer(sid: str, body: dict):
    """排队引导消息（pi steer：本轮当前步工具跑完后、下次 LLM 调用前交付）。"""
    return _queue_enqueue(sid, "steering", body or {})


@app.post("/api/chat/{sid}/follow-up")
def api_chat_follow_up(sid: str, body: dict):
    """排队后续消息（pi follow_up：本轮将停时交付，自动作为新消息继续跑）。"""
    return _queue_enqueue(sid, "followUp", body or {})


@app.post("/api/chat/{sid}/clear-queue")
def api_chat_clear_queue(sid: str):
    """清空两队列并返回被清文本（pi clear_queue：交互式 Esc 先清后停，
    客户端把返回文本恢复进编辑器）。"""
    if not SID_RE.fullmatch(sid):
        raise HTTPException(404, "会话不存在")
    steering, follow = _drain_queue(sid)
    return {"ok": True, "steering": steering, "followUp": follow}


@app.get("/api/chat/{sid}/queue")
def api_chat_queue(sid: str):
    """当前队列余量（pi get_state 的 steering/followUp 部分；前端刷新后对账）。"""
    if not SID_RE.fullmatch(sid):
        raise HTTPException(404, "会话不存在")
    q = _queue_handle(sid)
    with _QUEUES_LOCK:
        return {"ok": True, "steering": list(q["steering"]), "followUp": list(q["followUp"])}


def _live_response(sid: str, hub: LiveHub | None = None, *, full: bool = False):
    async def gen():
        current = hub if full else _active_hub(sid)
        if current is None:
            yield b'{"type":"idle"}\n'
            return
        items, sub = current.subscribe(full=full)
        try:
            yield b'{"type":"start"}\n' if full else b'{"type":"live"}\n'
            for offset in range(0, len(items), 64):
                batch = await run_in_threadpool(current.encode_replay, items[offset:offset + 64])
                for data in batch:
                    yield data
            items.clear()
            finished = False
            while not finished:
                try:
                    batch = await sub.get()
                except TimeoutError:
                    yield b': keepalive\n'
                    continue
                except SlowSubscriber:
                    # 不报告轮次完成；连接中断后客户端沿会话快照重新接直播。
                    raise RuntimeError('直播读取积压过多，请重新连接会话。') from None
                for data in batch:
                    if data is None:
                        finished = True
                        break
                    yield data
        finally:
            current.unsubscribe(sub)
            with _LIVE_LOCK:
                if current.done and _LIVE.get(sid) is current:
                    _LIVE.pop(sid, None)
        yield (json.dumps({"type": "done", "ts": now_ts()}) + '\n').encode()

    return StreamingResponse(gen(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/chat/{sid}/live")
def api_chat_live(sid: str):
    """重连该会话进行中的 agent 轮。"""
    return _live_response(sid)


@app.get("/api/tasks")
def api_tasks(job: str | None = None):
    """job 过滤：工单页只拉本工单的任务（任务终态触发画布刷新），不整表传输。"""
    return [task for task in tasks.list_tasks(job=job or None) if task["type"] not in tasks.NATIVE_TYPES]


@app.get("/api/tasks/{tid}")
def api_task(tid: str):
    t = tasks.get_task(tid)
    if not t or t["type"] in tasks.NATIVE_TYPES:
        raise HTTPException(404)
    return t


@app.get("/api/tasks/{tid}/events")
def api_task_events(tid: str, after: int = 0):
    if any(tid.startswith(f"{kind}-") for kind in tasks.NATIVE_TYPES):
        raise HTTPException(404)
    return tasks.task_events(tid, after)


@app.post("/api/tasks/recover")
def api_tasks_recover():
    """看门狗/手动：重扫卡在 queued/running 的任务并重新入池（与启动同一逻辑，幂等）。"""
    out = tasks.recover_orphans()
    return {"recovered": [t["id"] for t in out]}


@app.post("/api/tasks/{tid}/redrive")
def api_task_redrive(tid: str, reason: str = ""):
    """看门狗：驱动线程停滞（后端活着但任务长时间无进展）→ 旧卡 failed + 同参重发新任务。"""
    t = tasks.get_task(tid)
    if not t or t["type"] in tasks.NATIVE_TYPES:
        raise HTTPException(404)
    nt = tasks.redrive_task(t, reason=reason)
    if nt is None:
        raise HTTPException(409, "任务不在可重驱状态（已终态/参数缺失）")
    return nt


# ── 上传 ──────────────────────────────────────────────────────────────
def _dedup_path(updir: Path, name: str) -> Path:
    """同名去重（粘贴截图常都叫 image.png，覆盖会丢历史附件）：image.png → image-1.png → …"""
    p = updir / name
    if not p.exists():
        return p
    stem, suf = p.stem, p.suffix
    n = 1
    while (updir / f"{stem}-{n}{suf}").exists():
        n += 1
    return updir / f"{stem}-{n}{suf}"


def _write_upload(updir: Path, name: str, fsrc) -> tuple[Path, str]:
    """同步落盘（跑在线程池，见 api_upload 注释）：目录创建 + 同名去重 + ceph 写。"""
    updir.mkdir(parents=True, exist_ok=True)
    p = _dedup_path(updir, name)
    with p.open("wb") as f:
        shutil.copyfileobj(fsrc, f)
    invalidate_path(p)
    return p, p.name


@app.post("/api/upload/{sid}")
async def api_upload(sid: str, file: UploadFile):
    if not SID_RE.fullmatch(sid):
        raise HTTPException(404, "会话不存在")
    name = re.sub(r"[^\w.\-\u4e00-\u9fff]", "_", file.filename or "file.bin")
    p, name = await run_in_threadpool(_write_upload, UPLOADS_DIR / sid, name, file.file)
    kind = ("video" if p.suffix.lower() in VIDEO_EXT
            else "image" if p.suffix.lower() in IMG_EXT
            else "doc" if p.suffix.lower() in DOC_EXT else "file")
    return {"name": name, "path": rel(p), "kind": kind,
            "size": p.stat().st_size}


CHUNK_MAX = 16 * 1024 * 1024            # 单片上限（客户端默认 8MB 切片）
UPLOAD_ID_RE = re.compile(r"[\w-]{8,64}")
MAX_UPLOAD_SIZE = 2 * 1024 ** 3         # 单文件 2GB 封顶


def _gc_stale_chunks(sid: str) -> None:
    """孤儿分片目录清理（断网/关页面没传完的，保留 1h）。"""
    root = UPLOADS_DIR / sid / ".chunks"
    try:
        entries = [e for e in root.iterdir() if e.is_dir()]
    except OSError:
        return
    now = time.time()
    for e in entries:
        try:
            if now - e.stat().st_mtime > 3600:
                shutil.rmtree(e, ignore_errors=True)
        except OSError:
            pass


def _save_chunk(updir: Path, upload_id: str, idx: int, data: bytes) -> None:
    cdir = updir / ".chunks" / upload_id
    cdir.mkdir(parents=True, exist_ok=True)
    with (cdir / f"{idx:05d}.part").open("wb") as f:
        f.write(data)


def _try_finish(updir: Path, upload_id: str, total: int,
                final_name: str) -> dict | None:
    """收齐 → 顺序拼成最终文件（同名去重与单发上传同口径）；未收齐返回 None。
    幂等：拼合后 .meta.json 留档，重复收到最后一片（客户端超时重试）直接回同一份
    最终信息，不重拼不报错；分片目录由 _gc_stale_chunks 统一清（1h）。"""
    cdir = updir / ".chunks" / upload_id
    meta = cdir / ".meta.json"
    try:
        return json.loads(meta.read_text(encoding="utf8"))
    except (OSError, ValueError):
        pass
    # 收齐检查：一次 listdir 判全部（比逐片 stat 便宜一个量级，ceph 上更明显）
    try:
        entries = set(os.listdir(cdir))
    except OSError:
        return None
    if any(f"{i:05d}.part" not in entries for i in range(total)):
        return None
    parts = [cdir / f"{i:05d}.part" for i in range(total)]
    size = sum(p.stat().st_size for p in parts)
    if size > MAX_UPLOAD_SIZE:
        raise HTTPException(413, "文件超过 2GB 上限")
    tmp = updir / f".part-{upload_id}"
    try:
        with tmp.open("wb") as out:
            for p in parts:
                with p.open("rb") as src:
                    shutil.copyfileobj(src, out, 1024 * 1024)
        final = _dedup_path(updir, final_name)
        tmp.replace(final)
        invalidate_path(final)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    kind = ("video" if final.suffix.lower() in VIDEO_EXT
            else "image" if final.suffix.lower() in IMG_EXT
            else "doc" if final.suffix.lower() in DOC_EXT else "file")
    info = {"name": final.name, "path": rel(final), "kind": kind, "size": size}
    meta.write_text(json.dumps(info, ensure_ascii=False), encoding="utf8")
    invalidate_path(meta)
    return info


@app.post("/api/upload-chunk/{sid}")
async def api_upload_chunk(sid: str, request: Request):
    """分片上传（背景见上方注释）。表单字段：upload_id / chunk_index / total_chunks /
    final_name / part（文件）。每片存盘后检查收齐：收齐（乱序/重发皆可）即拼合并
    返回与 /api/upload/{sid} 同构的最终文件信息；未收齐回 {"chunk": idx}。"""
    if not SID_RE.fullmatch(sid):
        raise HTTPException(404, "会话不存在")
    form = await request.form()
    upload_id = str(form.get("upload_id") or "")
    if not UPLOAD_ID_RE.fullmatch(upload_id):
        raise HTTPException(400, "upload_id 非法")
    try:
        idx = int(form["chunk_index"])
        total = int(form["total_chunks"])
    except (KeyError, ValueError, TypeError):
        raise HTTPException(400, "chunk_index/total_chunks 需为整数")
    if not (2 <= total <= 8192) or not (0 <= idx < total):
        raise HTTPException(400, "chunk_index/total_chunks 非法")
    final_name = re.sub(r"[^\w.\-\u4e00-\u9fff]", "_",
                        str(form.get("final_name") or "file.bin"))
    part = form.get("part")
    # 手动 request.form() 解析出的文件是 starlette 原生 UploadFile；FastAPI 依赖注入
    # 才会包成 fastapi 子类（0.136 两者不同类，isinstance 要双查）
    if not isinstance(part, (StarletteUploadFile, UploadFile)):
        raise HTTPException(400, "缺少 part（文件）")
    data = await part.read()
    if not data or len(data) > CHUNK_MAX:
        raise HTTPException(400, f"分片为空或超过 {CHUNK_MAX // 1024 // 1024}MB")
    updir = UPLOADS_DIR / sid
    # 写 ceph 与孤儿 GC 都是阻塞 I/O，跑线程池（同 api_upload 口径）
    await run_in_threadpool(_save_chunk, updir, upload_id, idx, data)
    if idx == 0:
        # 只在首个分片时顺手 GC，且 .chunks 目录多才扫（避免每片都列 ceph 目录）
        def _maybe_gc() -> None:
            try:
                if len(list((updir / ".chunks").iterdir())) > 10:
                    _gc_stale_chunks(sid)
            except OSError:
                pass
        await run_in_threadpool(_maybe_gc)
    # 收齐即拼合（幂等：.meta.json 在 → 直接回最终信息；乱序/重发都不怕）
    info = await run_in_threadpool(_try_finish, updir, upload_id, total, final_name)
    if info is not None:
        return info
    return {"chunk": idx}


_asr_mod = None


def _get_asr_module():
    global _asr_mod
    if _asr_mod is None:
        import sys
        vk = str(VIDEOKIT_DIR)
        if vk not in sys.path:
            sys.path.insert(0, vk)
        from videokit import asr
        _asr_mod = asr
    return _asr_mod


@app.post("/api/asr")
async def api_asr(file: UploadFile):
    """语音识别：上传音频（浏览器 MediaRecorder 录音 webm/m4a/ogg，或任意音视频文件）→"""
    data = await file.read()
    if not data:
        raise HTTPException(400, "音频文件为空")
    if len(data) > 20 * 1024 * 1024:
        raise HTTPException(400, "音频超过 20MB 上限（缩短录音重试）")
    suffix = Path(file.filename or "rec.webm").suffix[:8] or ".webm"
    fd, tmp = tempfile.mkstemp(prefix="studio-asr-", suffix=suffix)
    os.close(fd)
    tmp = Path(tmp)
    tmp.write_bytes(data)
    try:
        try:
            # 网络 + ffmpeg 抽取都是秒级阻塞 I/O，走线程池（同 api_upload 口径）
            env = await run_in_threadpool(_get_asr_module().asr_segments, tmp)
        except Exception as e:                       # noqa: BLE001 统一识别后端与 ffmpeg 错误
            raise HTTPException(502, f"语音识别失败：{e}")
    finally:
        tmp.unlink(missing_ok=True)
    text = (env.get("text") or "").strip()
    return {"text": text, "segments": env.get("segments") or [],
            "duration": env.get("audio_duration")}


# ── 资产 / 样本 / 工单 ────────────────────────────────────────────────
@app.get("/api/fx")
def api_fx():
    return store.fx_list()


@app.get("/api/fx/{kind}")
def api_fx_detail(kind: str):
    return {"kind": kind, "detail": store.fx_detail(kind)}


# ── 特效实时预览（TSX bundle + 合成 VK_TL → scene.html）──────────────
@app.get("/api/fx-bundle.js")
def api_fx_bundle():
    p, _h = fxpreview.ensure_bundle()
    return FileResponse(p, media_type="application/javascript",
                        headers={"Cache-Control": "public, max-age=3600"})


@app.get("/api/fx-preview/{kind}", response_class=HTMLResponse)
def api_fx_preview(kind: str, static: int = 0, bg: str = "bars", crop: str = ""):
    """bg = bars|dark|light|none；crop = "x,y,w,h"（画布 px）只显示该区域——卡片按缩略图裁切框悬停播放。"""
    box = None
    if crop:
        try:
            box = tuple(int(v) for v in crop.split(","))
        except ValueError:
            raise HTTPException(400, "crop 应为 x,y,w,h 整数")
        if len(box) != 4 or box[2] <= 0 or box[3] <= 0:
            raise HTTPException(400, "crop 应为 x,y,w,h 且宽高为正")
    try:
        html = fxpreview.scene_html(kind, static_frame=(
            fxpreview.DEMO_STATIC.get(kind, fxpreview.STATIC_FRAME) if static else None), bg=bg, crop=box)
    except Exception as e:      # 组件源码写坏时 esbuild 打包失败：把原因直接画进预览框，不是白屏
        import html as _html
        msg = _html.escape(f"特效打包失败：{e}")
        return HTMLResponse(
            f"<body style='margin:0;background:#2b2f36;color:#f0c9b0;font:12px/1.6 system-ui;padding:10px;"
            f"white-space:pre-wrap;word-break:break-all'>{msg}</body>", status_code=500)
    if html is None:
        raise HTTPException(404, f"特效 {kind} 无预览")
    return HTMLResponse(html)


@app.get("/api/fx-thumb/{kind}")
def api_fx_thumb(kind: str):
    """资产架缩略图（定格帧按内容裁切的透明 WebP；URL 带 ?v=口径哈希，可长缓存）。"""
    f = fxpreview.thumb_file(kind)
    if f is None:
        raise HTTPException(404, f"特效 {kind} 暂无缩略图")
    return FileResponse(f, media_type="image/webp",
                        headers={"Cache-Control": "public, max-age=31536000, immutable"})


@app.get("/api/sfx")
def api_sfx():
    return store.sfx_list()


@app.get("/api/bgm")
def api_bgm():
    return store.bgm_list()


from . import personas as persona_api
from .creative_guide import router as creative_guide_router
app.include_router(persona_api.router)
app.include_router(creative_guide_router)


@app.get("/api/samples")
def api_samples():
    """样本库：git 跟踪的样本源码 + 本工作区成片封面。

    收入新样本走成片卡的「添加至样本」（POST /api/jobs/{job}/adopt-sample）。
    """
    return store.samples_list()


@app.get("/api/samples/{name}/skills")
def api_sample_creation_skills(name: str, request: Request):
    if not is_job_name(name) or not store._samples_lib().entry_of(ROOT, name):
        raise HTTPException(404, "样本不存在")
    actor = skills_scope(request)
    if not has_perm(request, "skills_manage") and not skills.owner_name(actor):
        raise HTTPException(403, "需要有效登录身份")
    return JSONResponse({'skills': skills.sample_creation_skills(name, actor=actor)},
                        headers={'Cache-Control': 'private, no-store'})


@app.get("/api/samples/{name}")
def api_sample(name: str):
    d = store.sample_detail(name)
    if not d:
        raise HTTPException(404)
    return d


@app.get("/api/jobs/{job}/adopt-sample")
def api_job_sample_adoption_status(job: str):
    """成片卡刷新后恢复真实添加状态；只读，不触发素材搬运。"""
    try:
        return JSONResponse(sample_adopt.status(job), headers={'Cache-Control': 'private, no-store'})
    except LookupError as e:
        raise HTTPException(404, str(e))


@app.post("/api/jobs/{job}/adopt-sample")
async def api_job_adopt_sample(job: str, request: Request):
    """成片卡「添加至样本」：把这个工单收成样本（源码+索引+素材+成片）。

    源码与索引是 git 跟踪的代码，收进来仍是代码变更，要照常提交才进正式环境。
    可带 {"note": "…", "tags": ["…"]} 补说明与分类，不带就留空。
    """
    try:
        body = await request.json()
    except Exception:                       # noqa: BLE001 —— 空 body 直接收
        body = {}
    if not isinstance(body, dict):
        body = {}
    note = str(body.get('note') or '')
    tags = [str(t).strip() for t in (body.get('tags') or []) if str(t).strip()]
    try:
        return await run_in_threadpool(sample_adopt.adopt, job, note=note, tags=tags)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(409, str(e))
    except OSError as e:
        raise HTTPException(500, f'写样本目录失败：{e}')


@app.get("/api/jobs")
def api_jobs(limit: int = 120, group: str = "", offset: int = 0,
             q: str = "", published_only: bool = False):
    """工单列表快照；工单页以 published_only 仅查询有成片地址的已发布工单。"""
    if group:
        try:
            group = parse_group(group)
        except ValueError as e:
            raise HTTPException(400, str(e))
    data = store.jobs_browse(limit, group, offset=offset, q=q, published_only=published_only)
    jobs = [dict(j) for j in data["items"]]
    return Response(content=json.dumps(jobs, ensure_ascii=False),
                    media_type="application/json",
                    headers={"X-Total-Count": str(data["total"])})


@app.get("/api/jobs/{job}")
def api_job(job: str, preview_only: bool = False):
    d = store.job_preview(job) if preview_only else store.job_detail(job)
    if not d:
        raise HTTPException(404)
    return JSONResponse(d) if preview_only else d


@app.get('/api/jobs/{job}/html-preview')
def api_job_html_preview(job: str, file: str = ''):
    try:
        data = html_preview.preview(job, file=file)
    except html_preview.PreviewError as e:
        raise HTTPException(e.status, e.detail)
    return JSONResponse(data, headers={'Cache-Control': 'private, no-store',
                                       'X-Content-Type-Options': 'nosniff',
                                       'Referrer-Policy': 'no-referrer'})


# ── 成片图形层（元素级拾取）：按版本重建渲染时的场景页，供工单页量元素框 ──────────
_FX_LAYERS_HEADERS = {'Cache-Control': 'private, no-store',
                      'X-Content-Type-Options': 'nosniff',
                      'Referrer-Policy': 'no-referrer'}


@app.get('/api/jobs/{job}/fx-layers')
def api_job_fx_layers(job: str, run: str = ''):
    """这一版成片的可拾取元素清单；不可用时给原因，前端退回框选。"""
    if not common.is_job_name(job):
        raise HTTPException(400, '工单号无效')
    data = fxscene.meta(job, run)
    return JSONResponse(data, headers=_FX_LAYERS_HEADERS)


@app.get('/api/jobs/{job}/fx-boxes')
def api_job_fx_boxes(job: str, run: str = '', frames: str = ''):
    """按帧取元素方框（服务端 headless Chrome 量出来的真实 DOM 盒）。

    以前是在用户浏览器里用沙箱 iframe 重建场景页量的，但公司网关会给跨域请求
    （沙箱页是不透明源，模块/字体都是 CORS 请求）回 302，整层加载不起来。
    挪到服务端量，页面从磁盘打开，没有跨域这件事。
    """
    if not common.is_job_name(job):
        raise HTTPException(400, '工单号无效')
    want: list[int] = []
    for part in (frames or '').split(','):
        part = part.strip()
        if part.isdigit() and len(want) < 24:
            want.append(int(part))
    try:
        data = fxscene.measure(job, run, want)
    except fxscene.SceneError as error:
        return JSONResponse({'ok': False, 'detail': error.reason}, status_code=409,
                            headers=_FX_LAYERS_HEADERS)
    except fxscene.BrowserUnavailable as error:
        return JSONResponse({'ok': False, 'detail': f'服务端浏览器不可用：{error}'}, status_code=503,
                            headers=_FX_LAYERS_HEADERS)
    return JSONResponse({'ok': True, **data}, headers=_FX_LAYERS_HEADERS)


@app.get("/api/jobs/{job}/sessions")
def api_job_sessions(job: str, q: str = ""):
    """工单关联的会话（多对多的工单侧）：工单页「发送到对话」默认展示这些会话，"""
    tokens = _session_query_tokens(q)
    out = []
    for m in _sessions_snapshot():
        if job not in (m.get("jobs") or []):
            continue
        if tokens and not _session_matches_query(m["id"], m, tokens):
            continue
        m = dict(m)
        m["live"] = _active_hub(m["id"]) is not None
        if tokens:
            snip = _session_search_snippet(m["id"], tokens)
            if snip:
                m["snippet"] = snip
        out.append(m)
    return {"job": job, "sessions": out}


@app.get('/api/jobs/{job}/session-media')
def api_job_session_media(job: str, request: Request, kind: str, offset: int = 0, limit: int = 48):
    related = [m for m in _sessions_snapshot()
               if job in (m.get('jobs') or []) or m.get('job_tag') == job]
    if not has_perm(request, 'sessions_team'):
        actor = studio_user(request)
        related = [m for m in related if m.get('user') == actor]
    try:
        data = session_media.list_media(job, related, kind, offset, limit)
    except FileNotFoundError:
        raise HTTPException(404, '工单不存在')
    except ValueError as e:
        raise HTTPException(400, str(e))
    return JSONResponse(data, headers={'Cache-Control': 'private, no-store'})


@app.get("/api/jobs/{job}/design")
def api_job_design(job: str):
    """工单设计稿（DESIGN.md/jobs.md）轻量直出：对话里的工单设计卡展开用，
    不拉整个 job_detail（时间轴/候选卡等重字段）。"""
    d = store.job_dir(job)
    if not d.is_dir():
        raise HTTPException(404)
    path, content = store._design_md(d)
    if not path:
        raise HTTPException(404, "该工单还没有设计稿（DESIGN.md）")
    mtime = (d / ("DESIGN.md" if path.endswith("DESIGN.md") else "JOB.md")).stat().st_mtime
    return {"path": path, "content": content, "mtime": mtime}


@app.get("/api/jobs/{job}/geninfo")
def api_job_geninfo(job: str):
    """生成信息（提示词+参考图，画布文件直出，无需已生成）：分镜浮卡/图片卡用。"""
    d = store.job_dir(job)
    if not d.is_dir():
        raise HTTPException(404)
    g = store.job_geninfo(d, job)
    if g is None:
        raise HTTPException(404, "no data file")
    return g


@app.get("/api/jobs/{job}/canvas")
def api_job_canvas(job: str):
    """工单画布文件（j*.py / vk-*.py）直读：工单页「画布」编辑器用。
    返回仓库相对路径 + 内容 + mtime + sha256（保存时回传做并发冲突检测）。"""
    d = store.job_dir(job)
    if not d.is_dir():
        raise HTTPException(404)
    df = store.find_data_file(d)
    if not df or not df.is_file():
        raise HTTPException(404, "no canvas file")
    try:
        with df.open("rb") as f:
            st = os.fstat(f.fileno())
            raw = f.read()
        return {"path": rel(df), "content": raw.decode("utf-8"),
                "mtime": st.st_mtime, "size": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest()}
    except OSError as e:
        raise HTTPException(500, f"read canvas failed: {e}")


@app.put("/api/jobs/{job}/canvas")
def api_job_canvas_save(job: str, body: dict = {}):
    content = body.get("content")
    if not isinstance(content, str):
        raise HTTPException(400, "画布内容无效或过大")
    data = content.encode("utf-8")
    if len(data) > 2 * 1024 * 1024:
        raise HTTPException(400, "画布内容无效或过大")
    d = store.job_dir(job)
    df = store.find_data_file(d) or d / (job + ".py")
    base_mtime = body.get("base_mtime")
    base_sha256 = str(body.get("base_sha256") or "").strip()
    try:
        sb = execution.for_file(df)
        def _save():
            return sb.write_atomic(df, data, base_mtime=base_mtime, base_sha256=base_sha256)
        result = execution.leased(_save, sb, 'canvas')()
        invalidate_path(df)
        store.note_job(d)
        return {"ok": True, "mtime": result["mtime"], "size": result["size"],
                "sha256": result["sha256"]}
    except (sandbox.FileConflictError, PermissionError, ValueError, OSError) as e:
        raise HTTPException(409, str(e))


# ── 独立节点画布 API（业务逻辑归 server/canvas_projects.py）───────────────

def _canvas_enqueue_follow_up(sid: str, text: str, actor: str) -> None:
    if not SID_RE.fullmatch(sid) or not session_owned_by(sid, actor):
        raise canvas_projects.SessionNotActiveError(sid)
    hub = _active_hub(sid)
    q = _queue_handle(sid)
    with _QUEUES_LOCK:
        if hub is None or hub.done or hub.queue_closed:
            raise canvas_projects.SessionNotActiveError(sid)
        q["followUp"].append(text)
        q["changed"].set()
    _publish_queue_update(sid)


def _canvas_create_session(actor: str, job_id: str | None, title: str) -> str:
    sid = new_sid()
    _touch_session(sid, title, group=SESSION_GROUP_FRONT, user=actor, job=job_id or None, bwrap=None)
    if job_id:
        try:
            execution.save_session_job(sid, actor, job_id, group=SESSION_GROUP_FRONT)
        except (PermissionError, OSError):
            pass
    session_runtime.publish_status(sid, 'empty')
    return sid


def _canvas_append_session_note(sid: str, text: str, actor: str) -> None:
    if not SID_RE.fullmatch(sid) or not session_owned_by(sid, actor):
        return
    d = session_dir(sid)
    if d is None or not d.is_dir():
        return
    ev = user_config.redact({"ts": now_ts(), "type": "canvas_sync", "by": actor, "text": text}, actor)
    append_jsonl(d / "events.jsonl", ev)
    _refresh_session(sid)


canvas_projects.configure(
    sessions_snapshot=_sessions_snapshot,
    session_owned_by=session_owned_by,
    active_hub=_active_hub,
    enqueue_follow_up=_canvas_enqueue_follow_up,
    create_session=_canvas_create_session,
    append_session_note=_canvas_append_session_note,
    session_meta=_session_meta,
)


def _canvas_actor(request: Request) -> tuple[str, bool]:
    actor = execution.require_user(studio_user(request))
    return actor, not has_perm(request, "canvas_team")


def _canvas_run(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except canvas_projects.CanvasError as e:
        return JSONResponse(e.payload, status_code=e.status)


@app.get("/api/canvas")
def api_canvas_list(request: Request):
    actor, restricted = _canvas_actor(request)
    return _canvas_run(canvas_projects.list_canvases, actor, restricted)


@app.post("/api/canvas")
def api_canvas_create(request: Request, body: dict = None):
    actor, _restricted = _canvas_actor(request)
    return _canvas_run(canvas_projects.create_canvas, actor, body or {})


@app.get("/api/canvas-jobs")
def api_canvas_jobs(request: Request, q: str = "", limit: int = 24):
    actor, restricted = _canvas_actor(request)
    return _canvas_run(canvas_projects.list_accessible_jobs, actor, restricted, q=q, limit=limit)


@app.get("/api/canvas-library")
def api_canvas_library(request: Request, kind: str = "persona", q: str = "", limit: int = 24):
    _canvas_actor(request)
    return _canvas_run(canvas_projects.query_canvas_library, kind, q=q, limit=limit)


@app.get("/api/canvas/{cid}")
def api_canvas_get(cid: str, request: Request):
    actor, restricted = _canvas_actor(request)
    return _canvas_run(canvas_projects.get_canvas, cid, actor, restricted)


@app.put("/api/canvas/{cid}")
def api_canvas_save(cid: str, request: Request, body: dict = None):
    actor, restricted = _canvas_actor(request)
    return _canvas_run(canvas_projects.save_canvas, cid, actor, restricted, body or {})


@app.delete("/api/canvas/{cid}")
def api_canvas_delete(cid: str, request: Request):
    actor, restricted = _canvas_actor(request)
    return _canvas_run(canvas_projects.delete_canvas, cid, actor, restricted)


@app.post("/api/canvas/{cid}/upload")
async def api_canvas_upload(cid: str, request: Request, file: UploadFile):
    actor, restricted = _canvas_actor(request)
    try:
        canvas_projects.require_canvas_access(cid, actor, restricted)
    except canvas_projects.CanvasError as e:
        return JSONResponse(e.payload, status_code=e.status)
    buf = bytearray()
    cap = canvas_projects.MAX_UPLOAD_BYTES
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        buf.extend(chunk)
        if len(buf) > cap:
            return JSONResponse({"detail": "图片大小不能超过 25MB"}, status_code=413)
    return await run_in_threadpool(
        _canvas_run, canvas_projects.save_uploaded_image, cid, actor, restricted, bytes(buf)
    )


@app.post("/api/canvas/{cid}/upload-audio")
async def api_canvas_upload_audio(cid: str, request: Request, file: UploadFile):
    actor, restricted = _canvas_actor(request)
    try:
        canvas_projects.require_canvas_access(cid, actor, restricted)
    except canvas_projects.CanvasError as e:
        return JSONResponse(e.payload, status_code=e.status)
    buf = bytearray()
    cap = canvas_projects.MAX_AUDIO_UPLOAD_BYTES
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        buf.extend(chunk)
        if len(buf) > cap:
            return JSONResponse({"detail": "音频大小不能超过 40MB"}, status_code=413)
    return await run_in_threadpool(
        _canvas_run,
        canvas_projects.save_uploaded_audio,
        cid,
        actor,
        restricted,
        bytes(buf),
        str(file.filename or ""),
    )


@app.post("/api/canvas/{cid}/cache-audio")
def api_canvas_cache_audio(cid: str, request: Request, body: dict = None):
    actor, restricted = _canvas_actor(request)
    return _canvas_run(canvas_projects.cache_remote_audio, cid, actor, restricted, body or {})


@app.post("/api/canvas/{cid}/extract-frame")
def api_canvas_extract_frame(cid: str, request: Request, body: dict = None):
    actor, restricted = _canvas_actor(request)
    return _canvas_run(canvas_projects.extract_frame, cid, actor, restricted, body or {})


@app.post("/api/canvas/{cid}/import-job")
def api_canvas_import_job(cid: str, request: Request, body: dict = None):
    actor, restricted = _canvas_actor(request)
    return _canvas_run(canvas_projects.import_job, cid, actor, restricted, body or {})


@app.post("/api/canvas/{cid}/expand-job")
def api_canvas_expand_job(cid: str, request: Request, body: dict = None):
    actor, restricted = _canvas_actor(request)
    return _canvas_run(canvas_projects.expand_job, cid, actor, restricted, body or {})


@app.post("/api/canvas/{cid}/batch-generate")
def api_canvas_batch_generate(cid: str, request: Request, body: dict = None):
    actor, restricted = _canvas_actor(request)
    return _canvas_run(canvas_projects.batch_generate, cid, actor, restricted, body or {})


@app.post("/api/canvas/{cid}/nodes/{nid}/apply")
def api_canvas_node_apply(cid: str, nid: str, request: Request, body: dict = None):
    actor, restricted = _canvas_actor(request)
    return _canvas_run(canvas_projects.apply_node, cid, nid, actor, restricted, body or {})


@app.post("/api/canvas/{cid}/nodes/{nid}/generate")
def api_canvas_node_generate(cid: str, nid: str, request: Request, body: dict = None):
    actor, restricted = _canvas_actor(request)
    return _canvas_run(canvas_projects.generate_node, cid, nid, actor, restricted, body or {})


@app.post("/api/canvas/{cid}/nodes/{nid}/pick")
def api_canvas_node_pick(cid: str, nid: str, request: Request, body: dict = None):
    actor, restricted = _canvas_actor(request)
    return _canvas_run(canvas_projects.pick_node_take, cid, nid, actor, restricted, body or {})


@app.post("/api/canvas/{cid}/nodes/{nid}/open-chat")
def api_canvas_node_open_chat(cid: str, nid: str, request: Request, body: dict = None):
    actor, restricted = _canvas_actor(request)
    return _canvas_run(canvas_projects.open_node_chat, cid, nid, actor, restricted)


@app.get("/api/canvas/{cid}/status")
def api_canvas_status(cid: str, request: Request):
    actor, restricted = _canvas_actor(request)
    return _canvas_run(canvas_projects.get_canvas_status, cid, actor, restricted)


@app.get("/api/canvas/{cid}/sessions")
def api_canvas_sessions(cid: str, request: Request):
    actor, restricted = _canvas_actor(request)
    return _canvas_run(canvas_projects.list_canvas_sessions, cid, actor, restricted)


@app.get("/api/canvas/{cid}/rev")
def api_canvas_rev(cid: str, request: Request):
    actor, restricted = _canvas_actor(request)
    return _canvas_run(canvas_projects.canvas_rev, cid, actor, restricted)


@app.post("/api/jobs/{job}/canvas/check")
def api_job_canvas_check(job: str):
    """对盘上画布文件跑 vk check（静态 guard）：编辑器「校验」按钮用，
    不触发任何生成。def（非 async）= FastAPI 自动放线程池，不堵事件循环。"""
    from .common import run_vk
    d = store.job_dir(job)
    df = store.find_data_file(d)
    if not df or not df.is_file():
        raise HTTPException(404, "no canvas file")
    code, out = run_vk(["check", str(df)], timeout=300)
    return {"ok": code == 0, "code": code, "output": out[-8000:]}


@app.post("/api/pick")
def api_pick(body: dict):
    """抽卡采纳：{job, slot, tid} → vk pick。"""
    from .common import run_vk
    job = body.get("job", "")
    d = store.job_dir(job)   # 双布局（平铺根/分组子目录）
    data_file = store.find_data_file(d)
    if not data_file:
        raise HTTPException(404, "no data file")
    code, out = run_vk(["pick", str(data_file), body.get("slot", ""), body.get("tid", "")],
                       timeout=120)
    if code == 0:
        store.note_job(d)
    return {"ok": code == 0, "output": out[-1000:]}


@app.delete("/api/jobs/{job}")
def api_job_delete(job: str):
    """删除工单：不物理删——整个工单目录 mv 到"""
    if not is_job_name(job):
        raise HTTPException(404)
    d = store.job_dir(job)
    if not d.is_dir():
        raise HTTPException(404)
    trash = store.JOBS_DIR / ".Trash"
    trash.mkdir(exist_ok=True)
    dest = trash / job
    if dest.exists() or dest.is_symlink():
        dest = trash / f"{job}.{now_ts():.0f}"
    try:
        shutil.move(str(d), str(dest))
    except OSError as e:
        raise HTTPException(500, f"移入回收站失败：{e}")
    store.forget_job(job)
    invalidate_path(d)
    return {"ok": True, "moved_to": rel(dest)}


@app.get("/api/ping")
def api_ping():
    """零 IO 存活探针（看门狗及 deploy/restart-test-studio.sh / deploy/restart-studio.sh 就绪探测用；
    /api/overview 要扫 6 个目录，ceph 冷缓存下 ~4s，探针会误判后端死）。"""
    return {"ok": True}


@app.get("/api/health")
def api_health():
    """外部探活/健康检查端点：零 IO 恒定快（口径同 /api/ping）"""
    return {"ok": True}


@app.get("/api/agent/active")
def api_agent_active(request: Request):
    """在跑的 agent 会话数：纯内存；普通账号不公开个人模型的私有端点。"""
    from .common import session_gate_stats
    endpoints = active_sessions_by_endpoint()
    if getattr(request.state, 'auth_method', None) != 'service':
        with agent._USER_LOCK:
            public = {common.session_endpoint(config.get('base') or '')
                      for key, config in agent.LLM_MODELS.items() if not key.startswith('user:')}
        endpoints = {endpoint: count for endpoint, count in endpoints.items() if endpoint in public}
    return {"active": active_session_count(), "models": active_sessions_by_model(),
            "endpoints": endpoints, "generation": session_runtime._PROCESS,
            "gates": session_gate_stats()}


# ── 请求耗时打点（server/perf.py）─────────────────────────────────────
@app.get("/api/perf")
def api_perf():
    """全站请求耗时看板：per-endpoint 聚合（count/avg/max/max_ttfb/slow，按 max 降序）
    + 最近 100 条慢/异常请求。慢请求明细与 pyinstrument 火焰图落本机盘
    /dockerdata/studio-perf/（slow.jsonl + profiles/*.html），排查见 docs/guide/perf.md。"""
    return perf.snapshot()


@app.post("/api/perf/reset")
def api_perf_reset():
    """清空进程内聚合统计与 recent（slow.jsonl / profile 文件保留）。"""
    return perf.reset_stats()


@app.get("/api/overview")
def api_overview():
    return {
        "jobs": len(store.jobs_list()),
        "samples": len(store.samples_list()),
        "fx": len(store.fx_list()),
        "sfx": len(store.sfx_list()),
        "bgm": len(store.bgm_list()),
        "personas": persona_api.library().count(),
    }


@app.api_route('/production/jobs/{resource:path}', methods=['GET', 'HEAD'])
def api_job_static(request: Request, resource: str):
    try:
        return html_preview.static_file('production/jobs/' + resource, request.url.netloc)
    except html_preview.PreviewError as e:
        return JSONResponse({'detail': e.detail}, status_code=e.status,
                            headers=html_preview.RESPONSE_HEADERS)


@app.get('/media-html/{cap}/{resource:path}')
def api_html_resource(cap: str, resource: str):
    try:
        _, fd, mime = html_preview.open_resource(cap, resource)
    except html_preview.PreviewError as e:
        return JSONResponse({'detail': e.detail}, status_code=e.status,
                            headers=html_preview.RESPONSE_HEADERS)
    try:
        return html_preview.ResourceResponse(fd, mime)
    except BaseException:
        os.close(fd)
        raise


def _cached_file(request: Request, path: Path, mime: str, *, versioned: bool = False) -> Response:
    """私有缓存区里的派生文件（缩略图等）：ETag 走 304，并启用私有浏览器短/长缓存。"""
    try:
        st = path.stat()
    except OSError:
        raise HTTPException(404)
    etag = '"%s"' % hashlib.md5(f"{st.st_mtime_ns}-{st.st_size}".encode()).hexdigest()
    cache_ctl = ("private, max-age=86400, stale-while-revalidate=604800"
                 if versioned else "private, max-age=300, stale-while-revalidate=3600")
    headers = {"ETag": etag, "Cache-Control": cache_ctl, "X-Content-Type-Options": "nosniff"}
    if etag in (request.headers.get("if-none-match") or ""):
        return Response(status_code=304, headers=headers)
    return FileResponse(path, media_type=mime, stat_result=st, headers=headers)


@app.get("/api/file-probe")
def api_file_probe(f: str, bases: str = ""):
    """候选路径存在性单次探测（复用 open_media 同一权限边界，返回 200 避免浏览器控制台 404 刷屏）。"""
    cands = [f]
    if bases and not f.startswith("/"):
        for b in bases.split("\n")[:8]:
            if b:
                cands.append(b + f)
    for cand in cands[:9]:
        try:
            _, fd = media_access.open_media(cand)
            os.close(fd)
            return {"hit": cand}
        except (ValueError, PermissionError, OSError):
            continue
    return {"hit": None}


@app.get("/media")
def api_media(request: Request, f: str, v: str = "", expires: str = "", sig: str = "",
              thumb: str = ""):
    try:
        p, fd = media_access.open_media(f)
    except (ValueError, PermissionError, OSError):
        raise HTTPException(404)
    fd_root = '/proc/self/fd' if Path('/proc/self/fd').is_dir() else '/dev/fd'
    mime = _guess_mime(p)
    if mime == 'application/octet-stream':
        mime = media_access.sniff_image_mime(fd) or mime
    if thumb and (mime.startswith('video/') or mime.startswith('image/')):
        # 网格卡片取小图（thumb=<宽>）：跳过原图头字节嗅探并用已有 fd 的 stat，避免多余 Ceph I/O
        try:
            src_st = os.fstat(fd)
        finally:
            os.close(fd)
        shot = (thumbs.poster(p, thumb, stat_result=src_st)
                if mime.startswith('video/')
                else thumbs.image_thumb(p, thumb, stat_result=src_st))
        if shot is None:
            raise HTTPException(404)
        return _cached_file(request, shot, 'image/jpeg', versioned=bool(v))
    if mime.startswith('image/'):
        # 图片按真实字节申报（PNG 存成 .jpg 时扩展名会说成 image/jpeg）
        mime = media_access.sniff_image_mime(fd) or mime
    resp = FileResponse(f"{fd_root}/{fd}", media_type=mime,
                        filename=p.name, stat_result=os.fstat(fd), background=BackgroundTask(os.close, fd),
                        headers={"Content-Disposition": "attachment" if p.suffix.lower() in (".html", ".htm", ".js", ".svg") else _media_disposition(p),
                                 "Cache-Control": "private, no-cache", "X-Content-Type-Options": "nosniff"})
    # 不带 thumb 时只出原文件：靠 ETag 让浏览器复验时走 304，
    # 图多的页面重渲染就不会把几 MB 原图整份重下。
    etag = resp.headers.get("etag") or ""
    if etag and etag in (request.headers.get("if-none-match") or ""):
        resp.background = None    # 304 没有响应体，background 不会执行，fd 这里自己关
        os.close(fd)
        return Response(status_code=304, headers={"ETag": etag, "Cache-Control": "private, no-cache"})
    return resp


@app.post("/api/media-link")
def api_media_link(request: Request, body: dict):
    execution.require_user(studio_user(request))
    try:
        return media_access.issue(str(body.get("file") or ""), body.get("seconds", 900))
    except (ValueError, PermissionError, OSError):
        raise HTTPException(400, "资源不可分享")


@app.put("/api/file")
def api_file_save(request: Request, body: dict = {}):
    """右侧预览面板保存文本文件（md/py/json 等）：与 /media 同一套可写白名单。
    技能包内的文件再走技能保存，SKILL.md 仍校验 frontmatter、新内容立即生效。"""
    body = body or {}
    content = body.get("content")
    if not isinstance(content, str):
        raise HTTPException(400, "content 必须是字符串")
    raw = str(body.get("file") or "")
    seen = body.get("mtime")
    seen_mtime = int(seen) if isinstance(seen, (int, float)) else None
    try:
        path = sandbox.editable_file(raw)
    except PermissionError as e:
        raise HTTPException(400, str(e))
    except (ValueError, OSError):
        raise HTTPException(400, "这个文件不支持在页面上编辑")
    try:
        skill = skills.skill_file_of(path)
        if skill:
            if not has_perm(request, "skills_manage"):
                raise HTTPException(403, "页面编辑技能文件需要团队技能管理权限")
            out = skills.write_skill_file_at(*skill, content)
            return {"ok": True, "path": raw, "mtime": int(path.stat().st_mtime), "size": out.get("size", 0)}
        if not has_perm(request, "jobs"):
            raise HTTPException(403, "样本与工单文件编辑需要工单编辑权限")
        return {"ok": True, **sandbox.save_text(raw, content, seen_mtime)}
    except ValueError as e:
        raise HTTPException(409, str(e))
    except (PermissionError, OSError) as e:
        raise HTTPException(400, str(e))


_JOBS_ROOT_S: str | None = None


def _job_from_parts(parts) -> str | None:
    """production/jobs/ 下的相对路径分量 → 工单号（与 store.job_dir 的层级口径同构）"""
    if len(parts) >= 2 and parts[0] and parts[1]:
        if is_job_name(parts[0]):
            return parts[0]
        if len(parts) >= 3 and parts[1] and is_job_name(parts[1]):
            return parts[1]
    return None


def _job_of(p: Path) -> str | None:
    """媒体文件落在 production/jobs/<JOB>/（或分组子目录 production/jobs/<组>/<JOB>/）下"""
    global _JOBS_ROOT_S
    jobs_root = ROOT / "production" / "jobs"
    if _JOBS_ROOT_S is None:
        try:
            _JOBS_ROOT_S = str(jobs_root.resolve()) + "/"
        except OSError:
            _JOBS_ROOT_S = str(jobs_root) + "/"
    if p.is_absolute() and ".." not in p.parts:
        s = str(p)
        if s.startswith(_JOBS_ROOT_S):
            return _job_from_parts(s[len(_JOBS_ROOT_S):].split("/"))
    try:
        parts = p.resolve().relative_to(jobs_root.resolve()).parts
        return _job_from_parts(list(parts))
    except (ValueError, OSError):
        return None


def _media_disposition(p: Path) -> str:
    """下载文件名——"""
    name = p.name
    job = _job_of(p)
    if job:
        name = job_download_name(job, p) or f"{job}{p.suffix.lower()}"
    return f"attachment; filename*=UTF-8''{quote(name)}"


def _guess_mime(p: Path) -> str:
    return {".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime",
            ".mp3": "audio/mpeg", ".wav": "audio/wav", ".ogg": "audio/ogg",
            ".m4a": "audio/mp4", ".aac": "audio/aac", ".flac": "audio/flac",
            ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
            ".webp": "image/webp", ".gif": "image/gif",
            ".srt": "text/plain", ".md": "text/markdown"}.get(p.suffix.lower(),
                                                              "application/octet-stream")


# Font resolution is shared with vk; only registered font files are exposed.
@app.get("/fonts/{name}")
def api_font(name: str):
    from videokit.fonts import font_file
    try:
        path = font_file(name, ROOT)
    except (ValueError, FileNotFoundError):
        raise HTTPException(404, "没有找到字体文件")
    return FileResponse(path, headers={"Cache-Control": "public, max-age=604800, stale-while-revalidate=86400"})


_HASHED_ASSET_RE = re.compile(r"-[A-Za-z0-9_-]{6,}\.[A-Za-z0-9]+$")


class _ImmutableStaticFiles(StaticFiles):
    async def get_response(self, path: str, scope):
        resp = await super().get_response(path, scope)
        if resp.status_code in (200, 304):
            resp.headers["Cache-Control"] = (
                "public, max-age=31536000, immutable"
                if _HASHED_ASSET_RE.search(path)
                else "public, max-age=3600"
            )
        return resp


# ── 静态前端 ──────────────────────────────────────────────────────────
if FRONTEND_DIST.exists():
    app.mount("/assets", _ImmutableStaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    # 锁名不能叫 _INDEX_LOCK：那是上方会话索引的模块级锁，这里重绑定会让
    # _snap_loop/_ensure_session_index 同步到错误的锁上
    _SPA_CACHE: dict = {"key": None, "body": b"", "checked": 0.0}
    _SPA_TTL = 5.0
    _SPA_LOCK = threading.Lock()

    def _index_body() -> bytes:
        now_m = time.monotonic()
        with _SPA_LOCK:
            if _SPA_CACHE["key"] is not None and now_m - _SPA_CACHE["checked"] < _SPA_TTL:
                return _SPA_CACHE["body"]
            try:
                st = (FRONTEND_DIST / "index.html").stat()
                key = (st.st_ino, st.st_mtime_ns, st.st_size)
            except OSError:
                key = None
            if key is not None and _SPA_CACHE["key"] != key:
                try:
                    _SPA_CACHE["body"] = (FRONTEND_DIST / "index.html").read_bytes()
                except OSError:
                    key = None          # 读失败不认新 key，下轮重试
                else:
                    _SPA_CACHE["key"] = key
            _SPA_CACHE["checked"] = now_m
            return _SPA_CACHE["body"] if _SPA_CACHE["key"] is not None else b""

    def _index_response():
        body = _index_body()
        if not body:
            raise HTTPException(404, "前端未构建")
        return Response(body, media_type="text/html",
                        headers={"Cache-Control": "no-cache"})

    @app.get("/")
    def index():
        return _index_response()

    @app.get("/{path:path}")
    def spa(path: str):
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, f"API route not found: /{path}")
        cand = FRONTEND_DIST / path
        if not cand.resolve().is_relative_to(FRONTEND_DIST.resolve()):
            raise HTTPException(403, 'Static path outside frontend')
        if cand.is_file():
            return FileResponse(cand)
        return _index_response()
