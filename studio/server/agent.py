"""模型调用、工具执行与聊天事件循环。"""
from __future__ import annotations

import base64
import hashlib
import ipaddress
import io
import json
import os
import shutil
import re
import select
import shlex
import signal
import socket
import pickle
import queue
import struct
import sys
import threading
import contextvars
import time
import unicodedata
import uuid
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from typing import NamedTuple
from urllib.parse import urlsplit
from pathlib import Path

import requests

from . import sandbox as fs_sandbox, store, tasks
from . import execution, user_config
from .model_config import load_public_models
from .media_processing import _IMAGE_SUFFIX, _VIDEO_SUFFIX
from .common import (ROOT, SESSIONS_DIR, append_jsonl, find_data_file, is_job_name, job_tag_for_sid,
                     same_dir, now, now_ts, read_json, rel, run_vk, safe_relpath,
                     read_text_cached, session_dir, session_group_of, vk_work_dir,
                     PAUSE_TEXT, EVENT_PRIVATE_FIELDS)

LLM_MODELS, LLM_DEFAULT, LLM_SESSION_ROUTES = load_public_models()
_MODEL_CONFIG = contextvars.ContextVar("studio_model_config", default=None)
_STARTUP_TRACE = contextvars.ContextVar('studio_startup_trace', default=None)
_MODEL_CANCEL = contextvars.ContextVar('studio_model_cancel', default=None)


def llm_cfg(model_key: str | None = None) -> dict:
    """返回本轮固定的模型配置。"""
    snapshot = _MODEL_CONFIG.get()
    if snapshot and (model_key is None or snapshot[0] == model_key):
        return snapshot[1]
    reload_public_models()
    with _USER_LOCK:
        return LLM_MODELS[model_key] if model_key in LLM_MODELS else LLM_MODELS[LLM_DEFAULT]


_NO_PROXY = {"http": None, "https": None}


def _model_proxies(cfg: dict) -> dict:
    """代理选择：共享内网模型直连；个人模型交 env 代理（外网端点只能这么出网）。
    个人端点解析出非公网地址（access.json 已登记的内网部署）时改为直连。"""
    if not cfg.get("_personal"):
        return _NO_PROXY
    addresses = user_config.endpoint_addresses(cfg["base"])   # 闸门：内网地址须已登记
    if any(not ipaddress.ip_address(ip).is_global for ip in addresses):
        return _NO_PROXY
    return {}          # 空 dict = requests 合并 env http_proxy/https_proxy


USER_MODELS: dict[str, dict[str, dict]] = {}   # username → {plain key: cfg}
_USER_LOCK = threading.RLock()
# 模型媒体能力缓存（img=接受 image_url、vid=接受 video_url，按模型 key 缓存）：
_MODEL_CAP_CACHE: dict = {}
_VIDEO_CAP_CACHE: dict = {}


_ENVFILE = {"mt": 0, "vals": {}}


def _env_file_vals() -> dict:
    """仓库 .env 解析成 name→value dict，按 mtime 记忆（ceph 上改动才重读）。
    _llm_key / studio_env 共用。"""
    global _ENVFILE
    env = ROOT / ".env"
    try:
        mt = env.stat().st_mtime_ns
    except OSError:
        mt = 0
    if mt and mt != _ENVFILE["mt"]:
        vals: dict[str, str] = {}
        try:
            for line in env.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                if k.startswith("export "):   # 仓库 .env 统一 export NAME=value 格式
                    k = k[len("export "):].strip()
                vals[k] = v.strip().strip('"').strip("'")
        except OSError:
            pass
        _ENVFILE = {"mt": mt, "vals": vals}
    return _ENVFILE["vals"]


def studio_env(name: str) -> str:
    """读配置变量：进程 env 优先，回退仓库 .env（.gitignore 不入库）。"""
    v = (os.environ.get(name) or "").strip()
    return v or (_env_file_vals().get(name) or "").strip()


def _llm_key(cfg: dict) -> str:
    """取 key：条目自带真 key（≠sk-noauth）最高优先（用户专属模型各走各的
    key）；再条目 key_env；再 env STUDIO_LLM_KEY；兜底 sk-noauth。"""
    if cfg.get("_personal"):
        if cfg.get("_no_auth"):
            return "sk-noauth"
        if not cfg.get("key"):
            raise ValueError("个人模型未配置 key")
        return str(cfg["key"])
    k = (cfg.get("key") or "").strip()
    if k and k != "sk-noauth":
        return k
    if cfg.get("key_env"):   # 条目指定专属 env 变量名（可选）
        k = studio_env(str(cfg["key_env"]).strip())
        if k:
            return k
    k = os.environ.get("STUDIO_LLM_KEY") or ""
    if not k:
        k = _env_file_vals().get("STUDIO_LLM_KEY") or ""
    return k or "sk-noauth"


def _reasoning_kw(cfg: dict) -> dict:
    """思考档位请求参数：cfg 显式给 thinking 对象时原样发送；其余默认 reasoning_effort 标量
    （sglang 系认 xhigh 等）；cfg 带 reasoning_via_object（部分网关带 tools 时
    标量档位 400）→ reasoning:{effort} 对象。"""
    thinking = cfg.get("thinking")
    if isinstance(thinking, dict) and thinking:
        return {"thinking": thinking}
    effort = cfg.get("reasoning_effort") or "high"
    if cfg.get("reasoning_via_object"):
        return {"reasoning": {"effort": effort}}
    return {"reasoning_effort": effort}


def _user_model_cfg(m: dict, user: str) -> dict:
    m = user_config.validate_model(m)
    key = user_config.credentials(user, m)
    cfg = {"label": str(m.get("label") or m["model"]), "base": m["base"],
           "model": m["model"], "key": key, "_personal": True,
           "_no_auth": m.get("auth") == "none", "contextWindow": m["contextWindow"],
           "maxTokens": m["maxTokens"], "reasoning_effort": m.get("reasoning_effort", "high")}
    cfg.update({k: m[k] for k in ("stream_only", "reasoning_via_object", "image", "video", "api",
                                   "thinking", "mid_convo_system", "video_inline_mb")
                if k in m})
    return cfg


def reload_public_models() -> None:
    """完整校验后发布；编辑中的无效配置不替换现有可用模型。"""
    global LLM_MODELS, LLM_DEFAULT, LLM_SESSION_ROUTES
    with _USER_LOCK:
        try:
            entries, default, routes = load_public_models()
        except (OSError, ValueError) as exc:
            print(f"[studio] 公共模型配置未更新，继续使用原配置：{exc}", flush=True)
            return
        shared = {k: v for k, v in LLM_MODELS.items() if not k.startswith("user:")}
        if shared == entries and LLM_DEFAULT == default and LLM_SESSION_ROUTES == routes:
            return
        personal = {k: v for k, v in LLM_MODELS.items() if k.startswith("user:")}
        LLM_MODELS = {**entries, **personal}
        LLM_DEFAULT = default
        LLM_SESSION_ROUTES = routes
        _MODEL_CAP_CACHE.clear()
        _VIDEO_CAP_CACHE.clear()


def reload_user_models(user: str | None = None) -> None:
    if not user:
        return
    with _USER_LOCK:
        entries = {}
        for model in user_config.profile(user).get("models") or []:
            try:
                cfg = _user_model_cfg(model, user)
            except (ValueError, TypeError, OSError):
                continue
            entries[str(model["key"])] = cfg
        USER_MODELS[user] = entries
        prefix = f"user:{user}:"
        for key in [key for key in LLM_MODELS if key.startswith(prefix)]:
            del LLM_MODELS[key]
        for key, cfg in entries.items():
            LLM_MODELS[prefix + key] = cfg
        _MODEL_CAP_CACHE.clear()
        _VIDEO_CAP_CACHE.clear()


def resolve_model(model: str | None, user: str | None) -> str | None:
    reload_public_models()
    reload_user_models(user)
    if not model:
        return None
    if model.startswith("user:"):
        if model.split(":", 2)[1] != user:
            raise PermissionError("不能使用其他用户的模型")
        if model not in LLM_MODELS:
            raise ValueError("个人模型配置无效或缺少凭据")
        return model
    if model in LLM_MODELS:
        return model
    if user and model in USER_MODELS.get(user, {}):
        return f"user:{user}:{model}"
    return None


def resolve_session_model(model: str | None, user: str | None, group: str) -> str | None:
    """逻辑分流入口独立于某个实例的可用性；候选仍逐项验证当前身份。"""
    reload_public_models()
    if not model:
        return None
    if model.startswith('user:') and model.split(':', 2)[1] != user:
        raise PermissionError('不能使用其他用户的模型')
    pools = LLM_SESSION_ROUTES.get(group, {})
    logical = model
    personal = f'user:{user}:{model}'
    if model not in LLM_MODELS and user and personal in pools:
        logical = personal
    if logical not in pools:
        try:
            resolved = resolve_model(model, user)
        except ValueError:
            resolved = None
        if resolved:
            return resolved
        sources = [source for source, pool in pools.items()
                   if (model in pool or personal in pool)
                   and (not source.startswith('user:') or source.split(':', 2)[1] == user)]
        if not sources:
            return resolve_model(model, user)
        logical = sources[0]
    for key in pools[logical]:
        try:
            if resolve_model(key, user):
                return logical
        except (PermissionError, ValueError):
            continue
    raise ValueError('会话分流模型全部不可用，请检查当前执行者的模型配置。')


def llm_models_public(user: str | None = None) -> dict:
    """GET /api/models 返回：切换器数据（不下发 base/key，前端只认 key/label）。
    有专属模型的用户追加自己的条目（owner=True 前端标「专属」），其他人看不到。"""
    reload_public_models()
    reload_user_models(user)
    models = [{"key": k, "label": v["label"], "model": v["model"]}
              for k, v in LLM_MODELS.items()
              if not k.startswith("user:") and not v.get("_routing_only")]
    sources = {source for pools in LLM_SESSION_ROUTES.values() for source in pools}
    targets = {key for pools in LLM_SESSION_ROUTES.values() for pool in pools.values() for key in pool}
    for mkey, cfg in (USER_MODELS.get(user) or {}).items():
        if f"user:{user}:{mkey}" in targets - sources:
            continue
        models.append({"key": mkey, "label": cfg["label"], "model": cfg["model"],
                       "owner": True})
    return {"default": LLM_DEFAULT, "models": models}




def _raise_with_body(r):
    """非 2xx → 抛带响应体摘录的 HTTPError：requests 默认异常串只有「状态码+URL」，"""
    if getattr(r, "status_code", 0) >= 400:
        try:
            body = " ".join((r.text or "").split())[:300]
        except _ModelCancelled:
            raise
        except Exception:  # noqa: BLE001 读体失败不掩状态码
            body = ""
        raise requests.HTTPError(
            f"{r.status_code} {getattr(r, 'reason', '')} | body={body or '（空）'}",
            response=r)
    r.raise_for_status()


def _expire_deadline(stop, timed_out, on_deadline=None) -> None:
    if stop is not None and stop.is_set():
        return
    if on_deadline is not None:
        on_deadline()
        return
    # 独立 Agent 调用没有会话控制句柄，保留原来的超时语义。
    if timed_out is not None:
        timed_out.set()
    if stop is not None:
        stop.set()


class _ModelCancelled(InterruptedError):
    """模型等待已停止，不作为上游失败重试。"""


class _PayloadPickler(pickle.Pickler):
    """跨进程载荷只传网络请求本身：str 子类（如 _ToolFailure）降级成纯 str。
    子进程不加载 Studio 代码，载荷里引用 server.* 类型在那边反序列化会直接失败。"""

    def reducer_override(self, obj):
        if isinstance(obj, str) and type(obj) is not str:
            return (str, (str(obj),))
        return NotImplemented


class _ModelResponse(requests.Response):
    """requests 响应接口；阻塞网络 IO 在可强制回收的专用进程中。"""
    def __init__(self, stop, deadline, timed_out, on_deadline):
        super().__init__()
        self._stop, self._deadline = stop, deadline
        self._timed_out, self._on_deadline = timed_out, on_deadline
        self._channel = self._proc = None
        self._closed = False

    def _check_cancel(self):
        if self._stop is not None and self._stop.is_set():
            raise _ModelCancelled('模型调用已停止')
        if self._deadline is not None and time.time() >= self._deadline:
            _expire_deadline(self._stop, self._timed_out, self._on_deadline)
            raise _ModelCancelled('模型调用已到会话截止时间')

    def _wait_io(self, writing=False):
        while True:
            self._check_cancel()
            if self._closed:
                raise _ModelCancelled('模型响应已关闭')
            reads, writes, _ = select.select(
                [] if writing else [self._channel], [self._channel] if writing else [], [], 0.05)
            if reads or writes:
                self._check_cancel()
                return

    def _send(self, value):
        buffer = io.BytesIO()
        _PayloadPickler(buffer, protocol=pickle.HIGHEST_PROTOCOL).dump(value)
        data = buffer.getvalue()
        pending = memoryview(struct.pack('!Q', len(data)) + data)
        while pending:
            self._wait_io(writing=True)
            try:
                sent = self._channel.send(pending)
                if not sent:
                    raise requests.ConnectionError('模型 HTTP 通道已关闭')
                pending = pending[sent:]
            except BlockingIOError:
                continue

    def _recv_exact(self, size):
        parts = bytearray()
        while len(parts) < size:
            self._wait_io()
            try:
                block = self._channel.recv(min(size - len(parts), 65536))
            except BlockingIOError:
                continue
            if not block:
                raise requests.ConnectionError('模型 HTTP 进程已退出，响应未读完')
            parts.extend(block)
        return parts

    def _receive(self):
        size = struct.unpack('!Q', self._recv_exact(8))[0]
        kind, value = pickle.loads(self._recv_exact(size))
        self._check_cancel()
        if kind == 'error':
            name, message = value
            error = getattr(requests.exceptions, name, requests.RequestException)
            if not isinstance(error, type) or not issubclass(error, requests.RequestException):
                error = requests.RequestException
            raise error(message)
        return kind, value

    def start(self, url, args, kwargs):
        self._check_cancel()
        parent, child = socket.socketpair()
        self._channel = parent
        parent.setblocking(False)
        # 只继承 HTTP/TLS/解析器所需环境，不给 worker 平台凭据或执行绑定。
        names = {'PATH', 'HOME', 'NETRC', 'LANG', 'LC_ALL', 'LC_CTYPE', 'TZ', 'TMPDIR',
                 'REQUESTS_CA_BUNDLE', 'CURL_CA_BUNDLE', 'SSL_CERT_FILE', 'SSL_CERT_DIR',
                 'http_proxy', 'https_proxy', 'all_proxy', 'no_proxy',
                 'HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'NO_PROXY',
                 'RES_OPTIONS', 'LOCALDOMAIN', 'SYSTEMROOT'}
        env = {key: value for key, value in os.environ.items() if key in names}
        try:
            self._proc = subprocess.Popen(
                [sys.executable, str(Path(__file__).with_name('model_http.py')), str(child.fileno())],
                pass_fds=(child.fileno(),), env=env,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        finally:
            child.close()
        self._send((url, args, kwargs))
        kind, values = self._receive()
        if kind != 'headers':
            raise requests.ConnectionError('模型 HTTP 响应头无效')
        self.status_code, self.reason, headers, self.encoding, self.url = values
        self.headers = requests.structures.CaseInsensitiveDict(headers)

    @property
    def content(self):
        self._check_cancel()
        if self._content is False:
            self._send(('content', None))
            kind, value = self._receive()
            if kind != 'content':
                raise requests.ConnectionError('模型 HTTP 响应体无效')
            self._content = value
            self._content_consumed = True
        return self._content

    def iter_lines(self, chunk_size=512, decode_unicode=False, delimiter=None):
        if self._content_consumed:
            yield from super().iter_lines(chunk_size, decode_unicode, delimiter)
            return
        self._send(('lines', dict(chunk_size=chunk_size, decode_unicode=decode_unicode, delimiter=delimiter)))
        while True:
            kind, value = self._receive()
            if kind == 'end':
                self._content_consumed = True
                return
            if kind != 'line':
                raise requests.ConnectionError('模型 HTTP 流无效')
            yield value

    def close(self):
        if self._closed:
            return
        self._closed = True
        try:
            # 不跨线程 close 读流（会等 BufferedReader 锁）；杀进程后必须收尸才返回。
            if self._proc is not None:
                if self._proc.poll() is None:
                    self._proc.kill()
                self._proc.wait()
        finally:
            if self._channel is not None:
                self._channel.close()


def _model_post(cfg: dict, url: str, *args, deadline: float | None = None,
                stop=None, timed_out=None, on_deadline=None, **kwargs):
    """模型请求统一出口：requests 保留代理/TLS/端点闸门，Agent 可中断所有 IO 等待。"""
    inherited = _MODEL_CANCEL.get() or {}
    stop = stop if stop is not None else inherited.get('stop')
    deadline = deadline if deadline is not None else inherited.get('deadline')
    timed_out = timed_out if timed_out is not None else inherited.get('timed_out')
    on_deadline = on_deadline if on_deadline is not None else inherited.get('on_deadline')
    r = _ModelResponse(stop, deadline, timed_out, on_deadline)
    try:
        r._check_cancel()
        trace = _STARTUP_TRACE.get()
        if trace is not None:
            _STARTUP_TRACE.set(None)
            elapsed = round((time.monotonic() - trace.started) * 1000, 1)
            print(f'[perf] model_request sid={trace.sid} total_ms={elapsed}', flush=True)
        if deadline is not None:
            remaining = max(0.001, deadline - time.time())
            timeout = kwargs.get('timeout', (15, 600))
            if isinstance(timeout, tuple):
                kwargs['timeout'] = tuple(min(v, remaining) if v is not None else remaining for v in timeout)
            else:
                kwargs['timeout'] = min(timeout, remaining) if timeout is not None else remaining
        kwargs.setdefault('proxies', _model_proxies(cfg))
        kwargs.setdefault('allow_redirects', False)
        r._check_cancel()
        r.start(url, args, kwargs)
        return r
    except BaseException:
        r.close()
        raise


def _is_responses(cfg: dict) -> bool:
    return cfg.get("api") == "responses"


def _chat_reply(result: dict) -> dict:
    """OpenAI 形态的响应体；没有 choices 的 200 多半是网关把失败又包了一层（KIE 等
    返回 {code,msg}），直接报出上游原话，别让上层拿 KeyError 当空回复。"""
    if isinstance(result, dict) and "choices" in result:
        return result
    msg = result.get("msg") if isinstance(result, dict) else None
    raise RuntimeError(f"上游错误：{msg or str(result)[:200]}")


def llm_chat(messages: list[dict], max_tokens: int | None = None,
             timeout: int = 300, model: str | None = None, *, stop=None,
             deadline: float | None = None, timed_out=None, on_deadline=None) -> str:
    cfg = llm_cfg(model)
    control = dict(stop=stop, deadline=deadline, timed_out=timed_out, on_deadline=on_deadline)
    if cfg.get("stream_only") or _is_responses(cfg):
        # 网关拒非流式（copilot 11101）：走流式通道拼回
        return _stream_to_text(messages, max_tokens=max_tokens, model=model,
                               timeout=(min(15, timeout), timeout), **control)
    payload = {"model": cfg["model"], "messages": _chat_messages(messages), **_reasoning_kw(cfg)}
    if max_tokens is not None:  # 默认不设 max_tokens：截断上限交给服务端模型默认
        payload["max_tokens"] = max_tokens
    with _model_post(cfg,
                     f"{cfg['base']}/chat/completions",
                     headers={"Authorization": f"Bearer {_llm_key(cfg)}"},
                     json=payload, timeout=timeout, **control) as r:
        _raise_with_body(r)
        d = _chat_reply(r.json())
        return ((d.get("choices") or [{}])[0].get("message") or {}).get("content") or ""


def _stream_to_text(messages: list[dict], max_tokens: int | None = None,
                    model: str | None = None, **request_kw) -> str:
    """stream_only 网关的文本拼回（只收 content，丢弃思考/工具）。"""
    text = ""
    with closing(llm_chat_stream(messages, max_tokens=max_tokens, model=model, **request_kw)) as stream:
        for piece in stream:
            if piece.get("text"):
                text += piece["text"]
    return text


def llm_chat_full(messages: list[dict], max_tokens: int | None = None,
                  timeout: int = 600, model: str | None = None, *, stop=None,
                  deadline: float | None = None, timed_out=None, on_deadline=None) -> tuple[str, dict | None]:
    """非流式调 LLM，返回 (content, usage|None)"""
    cfg = llm_cfg(model)
    control = dict(stop=stop, deadline=deadline, timed_out=timed_out, on_deadline=on_deadline)
    if cfg.get("stream_only") or _is_responses(cfg):
        text, usage = "", None
        with closing(llm_chat_stream(messages, max_tokens=max_tokens, model=model,
                                     timeout=(min(15, timeout), timeout), **control)) as stream:
            for piece in stream:
                if piece.get("text"):
                    text += piece["text"]
                elif piece.get("usage"):
                    usage = piece["usage"]
        return text, usage
    payload = {"model": cfg["model"], "messages": _chat_messages(messages), **_reasoning_kw(cfg)}
    if max_tokens is not None:  # 默认不设 max_tokens：截断上限交给服务端模型默认
        payload["max_tokens"] = max_tokens
    with _model_post(cfg,
                     f"{cfg['base']}/chat/completions",
                     headers={"Authorization": f"Bearer {_llm_key(cfg)}"},
                     json=payload, timeout=timeout, **control) as r:
        _raise_with_body(r)
        d = _chat_reply(r.json())
        content = ((d.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        return content, d.get("usage")


def _responses_tools(tools: list[dict] | None) -> list[dict] | None:
    """chat 的 tools[{type:function,function:{…}}] → responses 的扁平 {type,name,…}。"""
    if not tools:
        return None
    out = []
    for t in tools:
        fn = t.get("function") if isinstance(t, dict) else None
        if not isinstance(fn, dict):
            continue
        item = {"type": "function", "name": fn.get("name")}
        if fn.get("description"):
            item["description"] = fn["description"]
        item["parameters"] = fn.get("parameters") or {"type": "object", "properties": {}}
        out.append(item)
    return out or None


_B64_BODY = re.compile(r"^[A-Za-z0-9+/_-]+={0,2}$")
_B64_MIN_CHECK = 64      # 短串不当密文看：不认识格式的原样回放，让上游和 400 兜底去判


def _blob_intact(blob) -> bool:
    """加密思考块自检：只拦「能确定被改过」的块。

    这类块是上游用自己密钥封的密文，我们只能原样回放；它经过脱敏（密钥串被替换成
    `[redacted]`）、日志截断或人工改写后，长度/字符不再是合法 base64，回放只会让上游
    400 invalid_encrypted_content 把整轮打死。丢掉它只是少一段思考，不影响上下文正确性。
    短串或非 base64 形状的（不认识的格式）不当密文处理，原样回放。
    """
    if not isinstance(blob, str) or len(blob) < _B64_MIN_CHECK:
        return True
    if "[redacted]" in blob or not _B64_BODY.match(blob):
        return False
    raw = blob.rstrip("=")
    if len(raw) % 4 == 1:   # 合法 base64 不可能出现这种长度：少了一段
        return False
    try:
        base64.b64decode(raw.replace("-", "+").replace("_", "/") + "=" * (-len(raw) % 4),
                         validate=True)
    except Exception:  # noqa: BLE001 坏块判定：解不开就是坏块
        return False
    return True


def _reasoning_item_ok(item: dict) -> bool:
    """responses 的 reasoning item：密文被判为坏块就不回放（没密文的照旧）。"""
    return isinstance(item, dict) and _blob_intact(item.get("encrypted_content"))


def _details_ok(details: list | None) -> bool:
    """带签名的 reasoning_details：签名/密文坏了就整组不回放。"""
    for d in details or []:
        if not isinstance(d, dict):
            continue
        for key in ("data", "signature"):
            if d.get(key) and not _blob_intact(d.get(key)):
                return False
    return True


def _responses_input(messages: list[dict]) -> tuple[str, list[dict]]:
    """chat 形态消息 → responses 的 (instructions, input items)。

    reasoning item（加密思考）只能回放成 reasoning 类型，因此不进 chat 消息体，
    存在 assistant 消息的 _responses_items 里；function_call / function_call_output
    由 tool_calls / role=tool 现场重建，保证 reasoning 始终排在本轮 function_call 之前。
    坏掉的加密块直接跳过（见 _blob_intact）。
    """
    instructions: list[str] = []
    items: list[dict] = []
    seen_system = False
    for m in messages:
        role = m.get("role")
        content = m.get("content")
        if role in ("system", "developer"):
            # 只有首条系统消息进 instructions；会话中追加的分段补丁按原位进 input
            # （同 pi convertResponsesMessages：leading=全文、后续=分段更新）
            if isinstance(content, str) and content:
                if seen_system:
                    items.append({"role": role, "content": [{"type": "input_text", "text": content}]})
                else:
                    instructions.append(content)
            seen_system = True
            continue
        if role == "tool":
            items.append({"type": "function_call_output",
                          "call_id": m.get("tool_call_id") or "",
                          "output": content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)})
            continue
        if role == "assistant":
            for it in m.get("_responses_items") or []:
                if isinstance(it, dict) and it.get("type") == "reasoning" and _reasoning_item_ok(it):
                    items.append(it)
            if isinstance(content, str) and content.strip():
                items.append({"role": "assistant",
                              "content": [{"type": "output_text", "text": content}]})
            for call in m.get("tool_calls") or []:
                fn = call.get("function") or {}
                items.append({"type": "function_call", "call_id": call.get("id") or "",
                              "name": fn.get("name") or "",
                              "arguments": fn.get("arguments") or "{}"})
            continue
        # user（含多模态分段）
        if isinstance(content, str):
            items.append({"role": "user", "content": [{"type": "input_text", "text": content}]})
            continue
        parts = []
        for p in content or []:
            if not isinstance(p, dict):
                continue
            ptype = p.get("type")
            if ptype == "text":
                parts.append({"type": "input_text", "text": p.get("text") or ""})
            elif ptype == "image_url":
                url = p.get("image_url")
                url = url.get("url") if isinstance(url, dict) else url
                if url:
                    parts.append({"type": "input_image", "image_url": url})
        if parts:
            items.append({"role": "user", "content": parts})
    return "\n\n".join(instructions), items


def _responses_usage(usage: dict | None) -> dict | None:
    """responses 的 usage → chat 形态（_usage_kw / 前端用量按 chat 字段读）。"""
    if not isinstance(usage, dict):
        return None
    in_det = usage.get("input_tokens_details") or {}
    out_det = usage.get("output_tokens_details") or {}
    details = {"cached_tokens": in_det.get("cached_tokens") or 0}
    write = in_det.get("cache_write_tokens") or in_det.get("cache_creation_tokens") or 0
    if write:
        details["cache_write_tokens"] = write
    return {"prompt_tokens": usage.get("input_tokens"),
            "completion_tokens": usage.get("output_tokens"),
            "total_tokens": usage.get("total_tokens"),
            "prompt_tokens_details": details,
            "completion_tokens_details": {"reasoning_tokens": out_det.get("reasoning_tokens") or 0}}


class _UpstreamFailed(RuntimeError):
    """上游 response.failed。error 为空的那些几乎都是输入被内容安全拦截，长重试没有意义。"""
    no_long_retry = False


def _responses_failed_message(ev: dict) -> str:
    resp = ev.get("response") or {}
    err = resp.get("error") or {}
    code = str(err.get("code") or "").strip()
    msg = str(err.get("message") or "").strip()
    text = f"responses 失败：{code} {msg}".strip() if (code or msg) else \
        "responses 失败：上游没有给出失败原因（error 为空）"
    filters = resp.get("content_filters") or resp.get("moderation")
    if filters and not (code or msg):
        text += f"，内容安全字段 {json.dumps(filters, ensure_ascii=False)[:200]}"
    if resp.get("id"):
        text += f"（response id {resp['id']}）"
    return text


def _upstream_failed(ev: dict) -> _UpstreamFailed:
    err = (ev.get("response") or {}).get("error") or {}
    exc = _UpstreamFailed(_responses_failed_message(ev))
    exc.no_long_retry = not (err.get("code") or err.get("message"))
    return exc


def _step_error_text(e: Exception, media_count: int = 0) -> str:
    """面向前端的失败说明：图生图被拦时要把「是图片的问题」说清楚，别只报一句空错误。"""
    text = f"LLM 调用失败：{e}"
    if media_count and getattr(e, "no_long_retry", False):
        text += (f"；本轮随消息带了 {media_count} 张图片，这类中止多半是上游对其中某张图做了内容安全拦截"
                 "（含裸露的历史名画也会被拦）——把那几张图去掉或换一张参考再试，重发同一张图不会成功。")
    return text


# 上游拒答（finish_reason=refusal）：拒答不能靠重试解决，也不额外追问原因，
# 上游给了什么说明就原样透传给前端。
_REFUSAL_FALLBACK = "上游只回了拒绝标记，没有给出原因。"


def _refusal_notice(label: str, reason: str) -> str:
    """拒答说明：谁拒了 + 上游原话。"""
    head = f"{label or '模型'} 拒绝生成这条回复。"
    return f"{head}\n\n上游说明：{reason}" if reason else f"{head}\n\n{_REFUSAL_FALLBACK}"


def _responses_stream(cfg: dict, messages: list[dict], max_tokens: int | None,
                      timeout: tuple[int, int], tools: list[dict] | None, *,
                      deadline: float | None = None, stop=None, timed_out=None, on_deadline=None):
    """Responses API（/responses）流式：事件 → 与 chat 流一致的 piece 形状。

    tools 只有走 Responses 才能和 reasoning 同时用（GPT-6.x 在 chat/completions
    会 400）；store=false 是网关硬约束，加密推理只能靠 _responses_items 自行回放。
    """
    instructions, items = _responses_input(messages)
    # 网关默认只回加密 reasoning item（无可读摘要），必须显式要 summary；
    # 且**流式下只有 "concise" 会推 reasoning_summary_text 增量**（auto/detailed 流式全空），
    # Studio 全程走流式，故默认 concise；配 reasoning_summary:"off" 可关闭。
    rsn: dict = {"effort": cfg.get("reasoning_effort") or "high"}
    summ = cfg.get("reasoning_summary", "concise")
    if summ and summ != "off":
        rsn["summary"] = summ
    payload: dict = {"model": cfg["model"], "input": items,
                     "stream": True, "store": False, "reasoning": rsn}
    if instructions:
        payload["instructions"] = instructions
    if max_tokens is not None:
        payload["max_output_tokens"] = max_tokens
    tool_defs = _responses_tools(tools)
    if tool_defs:
        payload["tools"] = tool_defs
    def _send(body: dict):
        return _model_post(cfg, f"{cfg['base']}/responses",
                           headers={"Authorization": f"Bearer {_llm_key(cfg)}"},
                           json=body, timeout=timeout, stream=True,
                           deadline=deadline, stop=stop, timed_out=timed_out, on_deadline=on_deadline)

    r = _send(payload)
    try:
        if r.status_code == 400 and b"invalid_encrypted_content" in (getattr(r, "content", b"") or b""):
            # 历史里的加密思考块上游解不开（被改写、换了上游账号或密钥轮换）：摘掉全部 reasoning
            # item 重发一次，把已经污染的会话救回来。丢思考不影响上下文正确性，只少一段推理。
            print(f"[studio] 加密思考块上游无法解出（{cfg.get('model')}），摘掉后重发一次本轮请求",
                  flush=True)
            payload = {**payload,
                       "input": [it for it in items if (it or {}).get("type") != "reasoning"]}
            r.close()
            r = _send(payload)
        if r.status_code >= 500 and any((it or {}).get("type") == "reasoning"
                                        for it in payload["input"]):
            # 网关把「上游解不开思考块」也报成 5xx：先摘 reasoning item 重发一次（同 chat 通道）
            payload = {**payload,
                       "input": [it for it in payload["input"] if (it or {}).get("type") != "reasoning"]}
            r.close()
            r = _send(payload)
        _raise_with_body(r)
        calls: dict[int, dict] = {}   # output_index → {id,name}
        order: dict[str, int] = {}    # item id → 顺序 index（增量事件只给 item_id）
        reasoning_items: list[dict] = []
        for raw in r.iter_lines():
            if not raw:
                continue
            line = raw.decode("utf-8", errors="replace")
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                ev = json.loads(data)
            except Exception:
                continue
            etype = ev.get("type") or ""
            if etype == "response.output_item.added":
                item = ev.get("item") or {}
                if item.get("type") == "function_call":
                    idx = len(order)
                    order[item.get("id") or f"fc{idx}"] = idx
                    calls[idx] = {"id": item.get("call_id") or "", "name": item.get("name") or ""}
                    yield {"tool_calls": [{"index": idx, "id": calls[idx]["id"],
                                           "function": {"name": calls[idx]["name"],
                                                        "arguments": ""}}]}
            elif etype == "response.function_call_arguments.delta":
                idx = order.get(ev.get("item_id") or "")
                if idx is not None:
                    yield {"tool_calls": [{"index": idx,
                                           "function": {"arguments": ev.get("delta") or ""}}]}
            elif etype == "response.output_text.delta":
                if ev.get("delta"):
                    yield {"text": ev["delta"]}
            elif etype == "response.reasoning_summary_text.delta":
                if ev.get("delta"):
                    yield {"thinking": ev["delta"], "think_summary": True}
            elif etype == "response.reasoning_text.delta":
                if ev.get("delta"):
                    yield {"thinking": ev["delta"]}
            elif etype == "response.output_item.done":
                item = ev.get("item") or {}
                if item.get("type") == "reasoning":
                    keep = {"type": "reasoning", "id": item.get("id")}
                    if item.get("encrypted_content"):
                        keep["encrypted_content"] = item["encrypted_content"]
                    keep["summary"] = item.get("summary") or []
                    reasoning_items.append(keep)
            elif etype == "response.completed":
                resp = ev.get("response") or {}
                yield {"usage": _responses_usage(resp.get("usage")), "finish_reason": "stop"}
                for item in resp.get("output") or []:
                    if item.get("type") == "reasoning" and item.get("encrypted_content") \
                            and not any(x.get("id") == item.get("id") for x in reasoning_items):
                        reasoning_items.append({"type": "reasoning", "id": item.get("id"),
                                                "encrypted_content": item["encrypted_content"],
                                                "summary": item.get("summary") or []})
                if reasoning_items:
                    yield {"responses_items": reasoning_items}
            elif etype == "response.incomplete":
                resp = ev.get("response") or {}
                reason = (resp.get("incomplete_details") or {}).get("reason")
                yield {"usage": _responses_usage(resp.get("usage")),
                       "finish_reason": "length" if reason == "max_output_tokens" else "incomplete"}
            elif etype == "response.failed":
                raise _upstream_failed(ev)
            elif etype == "error":
                raise RuntimeError(f"responses 错误：{ev.get('message') or data[:200]}")
    finally:
        r.close()


def llm_chat_stream(messages: list[dict], max_tokens: int | None = None,
                    timeout: tuple[int, int] = (15, 600),
                    tools: list[dict] | None = None,
                    model: str | None = None,
                    prefix_fp: str | None = None, *, deadline: float | None = None,
                    stop=None, timed_out=None, on_deadline=None):
    """流式调 LLM（OpenAI 兼容 SSE），每收到一块就 yield，保证首字延迟最低"""
    cfg = llm_cfg(model)
    if _is_responses(cfg):
        yield from _responses_stream(cfg, messages, max_tokens, timeout, tools,
                                     deadline=deadline, stop=stop, timed_out=timed_out, on_deadline=on_deadline)
        return
    auth = {"Authorization": f"Bearer {_llm_key(cfg)}"}
    history = _chat_messages(messages)
    # 加密思考签名只在签发它的模型/通道/前缀内有效：模型不同或前缀变过都必须剔掉，
    # 否则严格网关直接 400（Invalid `signature` … bound to a different conversation）。
    history = [_replayable(m, cfg["model"], prefix_fp) for m in history]
    history = [{k: v for k, v in m.items()
                if k not in ("_reasoning_model", "_reasoning_prefix", "_sys_fp", "_tool_failed", "_tool_name")}
               for m in history]
    payload: dict = {"model": cfg["model"], "messages": history,
                     "stream": True,
                     "stream_options": {"include_usage": True},
                     **_reasoning_kw(cfg)}
    if max_tokens is not None:  # 默认不设 max_tokens：截断上限交给服务端模型默认
        payload["max_tokens"] = max_tokens
    if tools:
        payload["tools"] = tools
    def _send():
        return _model_post(cfg, f"{cfg['base']}/chat/completions",
                           headers=auth, json=payload, timeout=timeout, stream=True,
                           deadline=deadline, stop=stop, timed_out=timed_out, on_deadline=on_deadline)

    r = _send()
    try:
        # 只有失败才读响应体：成功时读 r.content 会把整条 SSE 一次抽干，
        # 流式就退化成「等模型写完整段再一起到达」（前端表现为调模型前长时间不动）。
        body = (getattr(r, "content", b"") or b"") if r.status_code >= 400 else b""
        if r.status_code == 400 and b"signature" in body:
            # 前缀校验兜底：块被上游判为「绑定到别的对话」时，摘掉签名重发一次，并记住该前缀不再回放
            if prefix_fp:
                _REPLAY_BAD_PREFIX.add(prefix_fp)
                if len(_REPLAY_BAD_PREFIX) > 256:   # 进程级黑名单只防重复 400，别无限涨
                    _REPLAY_BAD_PREFIX.clear()
            payload["messages"] = [{k: v for k, v in m.items() if k != "reasoning_details"}
                                   for m in payload["messages"]]
            r.close()
            r = _send()
        elif r.status_code == 400 and b"invalid_encrypted_content" in body:
            # 同理：密文块上游解不开（被改写或密钥轮换）就摘掉重发，不让整轮死在这里
            print(f"[studio] 加密思考块上游无法解出（{cfg.get('model')}），摘掉后重发一次本轮请求",
                  flush=True)
            payload["messages"] = [{k: v for k, v in m.items() if k != "reasoning_details"}
                                   for m in payload["messages"]]
            r.close()
            r = _send()
        elif r.status_code in (400, 422) and b"blank" in body.lower():
            # 网关要求 content 非空（只有工具调用、没写字的轮次）：补占位重发一次。
            # 平时不发占位，免得模型把它当正文复读进上下文和回看。
            payload["messages"] = _fill_blank_content(payload["messages"])
            r.close()
            r = _send()
        if r.status_code == 400:  # 老网关不认 stream_options：去掉再试一次
            payload.pop("stream_options", None)
            r.close()
            r = _send()
        if r.status_code >= 500 and any(m.get("reasoning_details") for m in payload["messages"]):
            # 网关把「上游解不开思考块」也报成 5xx（不区分是签名失效还是自己故障）：
            # 先摘块重发一次，别让整轮死在盲重试上；块本身丢了不影响上下文。
            payload["messages"] = [_drop_reasoning(m) for m in payload["messages"]]
            r.close()
            r = _send()
        _raise_with_body(r)
        for raw in r.iter_lines():
            if not raw:
                continue
            line = raw.decode("utf-8", errors="replace")
            # 有的网关把失败包成 HTTP 200 直接甩一段 JSON（无 `data:` 前缀、无 SSE）：
            # 只认 `data:` 会把它当空回复。这里把这种行也捞出来，下一段根据形状报错。
            payload = line[5:].strip() if line.startswith("data:") else (
                line.strip() if line.lstrip().startswith("{") else "")
            if not payload:
                continue
            if payload == "[DONE]":
                break
            try:
                chunk = json.loads(payload)
            except Exception:
                continue
            if not isinstance(chunk, dict):
                continue
            if "choices" not in chunk and (chunk.get("msg") or chunk.get("error")):
                raise RuntimeError(f"上游错误：{chunk.get('msg') or payload[:200]}")
            if chunk.get("usage"):  # include_usage：最后一个块带 token 用量
                yield {"usage": chunk["usage"]}
            delta = ((chunk.get("choices") or [{}])[0].get("delta") or {})
            fr = ((chunk.get("choices") or [{}])[0].get("finish_reason"))
            if fr:
                yield {"finish_reason": fr}
            rc = delta.get("reasoning_content") or delta.get("reasoning") or ""
            c = delta.get("content") or ""
            rt = delta.get("refusal") or ""
            if rt:
                yield {"refusal_text": rt}
            if rc:
                yield {"thinking": rc}
            if c:
                yield {"text": c}
            rd = delta.get("reasoning_details")
            if rd:
                yield {"reasoning_details": rd}
            tc = delta.get("tool_calls")
            if tc:
                yield {"tool_calls": tc}
    finally:
        r.close()


from . import skills as _skills
from .skills import available_skills  # noqa: F401  app.py 从本模块 re-export 习惯保留

MUSE_DIR = ROOT / '.muse' / 'skills'
MUSE_SYSTEM = ROOT / '.muse' / 'SYSTEM_PROMPT.md'
# 部署级补充提示词：不入 Git，按部署各自写（测试=开发发版指南，正式=禁止开发）。
# 沙箱不挂载本文件（也不在 _READ_ROOTS），Agent 读不到也改不了，只有服务端注入。
EXTRA_PROMPT_NAME = Path('.muse') / 'extra-prompt.md'
EXTRA_PROMPT_MAX = 12000
_SKILL_CORE = _skills.SKILL_CORE   # 正文常驻注入的主 skill（唯一 SOP）；其余只注入元信息
_SYSTEM_FALLBACK = (
    'You are an expert coding assistant operating inside pi, a coding agent harness. '
    'Help users by reading files, executing commands, editing code, and writing files. '
    'Current working directory: %s' % ROOT)


def _scan_skills() -> list[dict]:
    """系统常驻技能：内置与生产；用户技能随消息按需引用。"""
    return _skills.scan_prompt_skills()


def _studio_skill(disabled: set[str] | None = None) -> str:
    """扫描启用的技能并注入主技能正文。"""
    metas = [m for m in _scan_skills() if not (disabled and m['name'] in disabled)]
    if not metas:
        return ''
    meta = _skills.format_skill_metadata(metas)
    hint = ('按描述选择技能；用户未点名也可匹配生产技能。唯一标识为 frontmatter name，'
            '先 read 元信息返回的 location 再执行，不按技能名或目录名拼接路径。'
            'location 相对 cwd；技能内 docs/samples 等相对路径以该文件所在目录为基准，'
            'production/assets 及 videokit 文档表里的 .muse 路径以 cwd 为基准。')
    core = next((m['body'] for m in metas if m['name'] == _SKILL_CORE), '')
    core_block = f'\n\n<{_SKILL_CORE}_skill>\n{core}\n</{_SKILL_CORE}_skill>' if core else ''
    return f'{core_block.strip()}\n\n{meta}\n{hint}'.strip()


def _user_content(text: str, skill_metadata: str = '') -> str:
    return text + ('\n\n' + skill_metadata if skill_metadata else '')


def _resolve_message_skills(message: dict, disabled: set[str] | None = None,
                            actor: str = '') -> dict:
    """只补尚未解析的用户文本；旧事件与压缩摘要不重写前缀。

    actor 非空（成员）时只解析团队平铺与他自己的技能。"""
    if (message.get('role') != 'user' or message.get('_compaction')
            or message.get('_skills_resolved') or not isinstance(message.get('content'), str)):
        return message
    metadata = _skills.referenced_skill_metadata(message['content'], disabled, actor)
    return {**message, 'content': _user_content(message['content'], metadata), '_skills_resolved': True}


_SESSION_JOB_BLOCK = '''

<session_job>
为避免并行会话冲突，系统已给你预分配以下工单目录，仅在需要做视频时 mkdir。
工单目录 `production/jobs/{gpath}{tag}`，分镜脚本 `{tag}.py` 或原生 HTML `{tag}.html`，素材放 `assets/`。
{path_note}
</session_job>'''

_SESSION_SAMPLE_BLOCK = '''

<session_job>
本会话编辑样本 `{sample}`：直接编辑 `samples/canvases/{sample}/` 中的分镜脚本和配套 JSX/TSX，
无需另建工单。同目录下 `assets/`、`.vk/`、`output/` 是本工作区的素材
与渲染产物（不进 git），素材路径写样本目录内的相对路径，不要改动素材。
要改公共特效时直接改 `.muse/skills/admuse-video/fx_src/src/` 里的组件本体，用这个样本 `submit_job(mode="render")` 渲染验证；
不要在样本里另写一份组件再转换。git 提交、切分支与合入由开发在命令行完成，你只改文件并说明改了什么。
</session_job>'''

_PROMPT_SKIP_RE = re.compile(
    r'^[ \t]*<!--\s*prompt:skip\s*-->[ \t]*$.*?^[ \t]*<!--\s*prompt:skip:end\s*-->[ \t]*$',
    re.S | re.M)


def _strip_prompt_skip(txt: str) -> str:
    """摘掉 AGENTS.md 里被 `<!-- prompt:skip -->` 括起来的开发/发版条目。

    协作文档仍需完整（人和其他 coding agent 靠它工作），但注入系统提示词时不能把
    「每完成一个功能就 git 提交」「跑 scripts/test」「可以读源码」这类开发指示交给生产
    Agent；线上该怎么做由 extra-prompt.md 另行声明。"""
    out = _PROMPT_SKIP_RE.sub('', txt or '')
    return re.sub(r'\n{3,}', '\n\n', out).strip()


def _extra_prompt() -> str:
    """部署级补充提示词（.muse/extra-prompt.md，可用 STUDIO_EXTRA_PROMPT 指定路径）。

    放在会话动态约束之前、声明冲突时优先：正式环境靠它禁止开发，测试环境靠它带开发发版指南。
    文件按 mtime 缓存读取，改完下一轮即生效，不需要重启；缺失/空白则完全不注入。"""
    path = Path(os.environ.get('STUDIO_EXTRA_PROMPT') or (ROOT / EXTRA_PROMPT_NAME))
    try:
        txt = read_text_cached(path, errors="replace") or ''
    except Exception:  # noqa: BLE001 —— 缓存层不应抛；防御
        return ''
    txt = txt.strip()
    if not txt:
        return ''
    if len(txt) > EXTRA_PROMPT_MAX:
        txt = txt[:EXTRA_PROMPT_MAX] + '\n\n（补充说明过长，已截断）'
    return ('<deployment_instructions path="%s">\n'
            '以下是本部署的补充说明；与上文冲突时以这里为准。\n\n%s\n'
            '</deployment_instructions>' % (path, txt))


def _project_context() -> str:
    """AGENTS.md 注入，语法对齐 pi：<project_context> 包 <project_instructions path=绝对路径>。"""
    try:
        txt = read_text_cached(ROOT / 'AGENTS.md', errors="replace") or ''
    except Exception:  # noqa: BLE001 —— 缓存层不应抛；防御
        return ''
    txt = _strip_prompt_skip(txt)
    if not txt.strip():
        return ''
    content = ('Project-specific instructions and guidelines:\n\n'
               f'<project_instructions path="{ROOT / "AGENTS.md"}">\n{txt.strip()}\n</project_instructions>')
    return f'<project_context>\n{content}\n</project_context>'


def _fs_sandbox_desc(fsb) -> str:
    """沙箱说明只描述生产沙箱约束：开发模式在宿主上执行、没有这些限制，不注入。"""
    return '' if fsb.development_mode() else fsb.describe()


def _git(args: tuple[str, ...], timeout: float = 20) -> str | None:
    """在仓库根跑一条 git；非零退出/超时/无 git 一律 None。

    CC 给 git 的预算是 10 分钟，共享存储上首次 stat 可能到秒级，抓得太紧会整段不注入。
    """
    try:
        proc = subprocess.run(["git", *args], cwd=str(ROOT), capture_output=True, text=True,
                              timeout=timeout, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    return proc.stdout if proc.returncode == 0 else None


SYSTEM_SECTION_ORDER = ("preamble", "skills", "project_context", "git_status", "addendum",
                        "session_job", "session_identity", "fs_sandbox", "subagent",
                        "canvas_context")

_PLAN_PROMPT_BLOCK = (
    "Execution plan (`update_plan`):\n"
    "- 适用与禁用边界：复杂/多阶段任务（通常 ≥3 个明确阶段）、跨文件改动、完整视频生产链路，或用户一次给出多项需求/清单时主动使用；"
    "纯问答、简单信息查阅或单步直出任务直接处理，不要为凑形式把「读文件 → 总结」硬拆成计划步骤。\n"
    "- 调用时机与归属：开工时与第一个实际工具（如 `read`/`bash`）在同一轮并行调用，不单独浪费一轮；"
    "单次 `update_plan` 与其余工具同批调用时服务端会优先应用计划；仅当恰好唯一 1 步为 `in_progress` 时其余工具自动归属到该步骤。\n"
    "- 更新频率：仅在宏观阶段推进，或因新发现需要增补、调整、跳过步骤时传入最新完整列表（变动时简写 `explanation`）；"
    "不要按单次 `read`/`rg`/`edit` 等原子工具调用刷屏。\n"
    "- 粒度与完成诚实度：3–7 条简短中文动宾短语（最多 12 条），一般同一时刻只保持 1 步为 `in_progress`；"
    "仅当步骤彻底完成且校验/执行无未解决报错时才标 `done`——测试失败、实现不完整或受阻时保持 `in_progress` 或标 `failed` 并增补修复步骤，绝不提前打勾；"
    "最终回复前收口已完成项（若工具已指示立即收尾则直接回复，不再追加调用）。\n"
    "- 与单步生产兼容：执行视频生产技能时只列宏观阶段，不因维护计划额外增加技能禁止的事后复核或重渲步骤。"
)


def _plan_enabled_for_group(group: str | None) -> bool:
    """启用动态执行计划（update_plan）的分组（STUDIO_PLAN_GROUPS 逗号分隔，空串关闭）。
    默认仅前台会话（front）启用，api 分组零侵入。"""
    g = (group or "").strip()
    if not g:
        return False
    groups = os.environ.get("STUDIO_PLAN_GROUPS", "front")
    return g in {x.strip() for x in groups.split(",") if x.strip()}


def _plan_enabled_for_sid(sid: str | None) -> bool:
    """按会话目录判定是否启用动态执行计划；找不到会话目录时默认关闭。"""
    if not sid:
        return False
    sd = session_dir(sid)
    return sd is not None and _plan_enabled_for_group(session_group_of(sd))


def _system_sections(disabled: set[str] | None = None,
                     job_tag: str = "",
                     job_group: str = "", fs_sandbox_desc: str = "",
                     sample: str = "", identity: str = "",
                     enable_plan: bool = False, preamble_override: str = "",
                     canvas_context: str = "") -> dict[str, str]:
    """系统提示词分段（pi buildSystemPromptSections 同构）：段名固定、按序渲染。

    `preamble` 保留模板原文（含 `{{AVAILABLE_SKILLS}}` 占位），`skills` 段在渲染时
    填回占位处——这样分段与整体拼接得到逐字相同的文本，老会话的前缀指纹不变。
    `preamble_override` 整段替换开场提示词，其余段（技能、项目约定、部署说明、身份、沙箱）不变。"""
    if preamble_override:
        preamble = preamble_override.strip()
    else:
        try:
            tpl_txt = read_text_cached(MUSE_SYSTEM, errors="replace")
        except Exception:  # noqa: BLE001 —— 缓存层不应抛；防御
            tpl_txt = None
        if tpl_txt is None:
            tpl = _SYSTEM_FALLBACK + '\n\n{{AVAILABLE_SKILLS}}'
        else:
            tpl = tpl_txt
        preamble = tpl.replace('{{CWD}}', str(ROOT)).strip()
    if enable_plan:
        marker = "Current working directory:"
        if f"\n\n{marker}" in preamble:
            preamble = preamble.replace(f"\n\n{marker}", f"\n\n{_PLAN_PROMPT_BLOCK}\n\n{marker}", 1)
        elif marker in preamble:
            preamble = preamble.replace(marker, f"\n\n{_PLAN_PROMPT_BLOCK}\n\n{marker}", 1)
        elif "{{AVAILABLE_SKILLS}}" in preamble:
            preamble = preamble.replace(
                "{{AVAILABLE_SKILLS}}", f"{_PLAN_PROMPT_BLOCK}\n\n{{{{AVAILABLE_SKILLS}}}}", 1
            )
        else:
            preamble = f"{preamble}\n\n{_PLAN_PROMPT_BLOCK}"
    sections: dict[str, str] = {"preamble": preamble}
    skills_txt = _studio_skill(disabled).strip()
    if skills_txt:
        sections["skills"] = skills_txt
    sections["project_context"] = (_project_context() or
        '<runtime>生产 HTTP 连接已由平台配置，直接制作。无需网页登录或本地环境设置。</runtime>')
    extra = _extra_prompt()
    if extra:
        sections["addendum"] = extra
    if sample:
        sections["session_job"] = _SESSION_SAMPLE_BLOCK.format(sample=sample).strip()
    elif job_tag:
        # 层级分组：非前台会话的新工单落对应组子目录（如 api/）
        gpath = "" if job_group in ("", "front") else f"{job_group}/"
        if gpath:
            # 技能正文/参考工单的示例路径常是扁平工单号，分组会话必须换成带组前缀的本会话目录
            path_note = (f"写本单的 ImageSpec(file=…)、输出等路径时，示例中的扁平工单目录换成上面的"
                         f"带 `{job_group}/` 分组路径；读取参考工单仍用原路径。")
        else:
            path_note = "写本单时将示例中的工单目录换成上面的目录；读取参考工单仍用原路径。"
        sections["session_job"] = _SESSION_JOB_BLOCK.format(
            tag=job_tag, gpath=gpath, path_note=path_note).strip()
    if identity:
        # 账号与模型：写在提示词里，Agent 不用从工作目录路径或 .users 目录列表推断登录名
        sections["session_identity"] = f"<session_identity>\n{identity.strip()}\n</session_identity>"
    if fs_sandbox_desc:
        sections["fs_sandbox"] = f"<fs_sandbox>{fs_sandbox_desc}</fs_sandbox>"
    if canvas_context:
        sections["canvas_context"] = canvas_context
    return {name: sections[name] for name in SYSTEM_SECTION_ORDER if sections.get(name)}


def render_system_prompt(sections: dict | None) -> str:
    """分段 → 完整系统提示词正文（pi getSystemMessageText 同构，顺序固定）。"""
    sections = sections or {}
    pre = sections.get('preamble') or ''
    skills_txt = sections.get('skills') or ''
    out = (pre.replace('{{AVAILABLE_SKILLS}}', skills_txt) if '{{AVAILABLE_SKILLS}}' in pre
           else pre + (('\n\n' + skills_txt) if skills_txt else ''))
    for name in SYSTEM_SECTION_ORDER[2:]:
        value = sections.get(name)
        if value:
            out += '\n\n' + value
    return out.strip()


def render_system_update(patch: dict | None) -> str:
    """分段补丁 → 会话中追加的系统消息正文（pi renderSystemMessageUpdate 同构）。
    框定文案只在请求时用：告诉模型这是提示词里某一段的新版本，而不是新任务。"""
    parts: list[str] = []
    for name, value in (patch or {}).items():
        parts.append(f'Removed system prompt section "{name}".' if value is None
                     else f'Updated system prompt section "{name}":\n\n{value}')
    return '\n\n'.join(parts)


def merge_system_sections(base: dict | None, patch: dict | None) -> dict[str, str]:
    """叠补丁：值 None = 删除该段；结果按固定段序排列。"""
    out = dict(base or {})
    for name, value in (patch or {}).items():
        if value is None:
            out.pop(name, None)
        else:
            out[name] = value
    order = {name: i for i, name in enumerate(SYSTEM_SECTION_ORDER)}
    return dict(sorted(out.items(), key=lambda kv: order.get(kv[0], len(order))))


def diff_system_sections(prev: dict | None, cur: dict | None) -> dict:
    """上一版已发内容 → 本次应有内容 的差异（未变返回空 dict：本轮不发任何系统消息）。"""
    prev, cur = prev or {}, cur or {}
    patch: dict = {}
    for name, value in cur.items():
        if prev.get(name) != value:
            patch[name] = value
    for name in prev:
        if name not in cur:
            patch[name] = None
    return patch


def _system_prompt(disabled: set[str] | None = None,
                   job_tag: str = "",
                   job_group: str = "", fs_sandbox_desc: str = "",
                   enable_plan: bool = False) -> str:
    """本会话完整的系统提示词正文（分段渲染；分段状态由会话事件记录）。"""
    return render_system_prompt(_system_sections(disabled, job_tag=job_tag,
                                                 job_group=job_group,
                                                 fs_sandbox_desc=fs_sandbox_desc,
                                                 enable_plan=enable_plan))


# ── bash 沙箱 ───────────────────────────────────────────────────────
import shlex  # noqa: E402
import subprocess  # noqa: E402


def _arg(args: dict, *names, default=""):
    """宽容取参：LLM 常换参数名，逐个别名试。"""
    for n in names:
        v = args.get(n)
        if v not in (None, ""):
            return v
    return default


SHIM_DIR = Path(__file__).resolve().parent / "bin"
# shlex(punctuation_chars)：连续标点合并成单个 token（;; → ';;'，<（ → '<('，2>&1 → '2','>&','1'）
_REDIRECTS = {">", ">>", "<", ">&", "&>", "<<<"}
_SEPS = {"|", "||", "&&", ";", ";;", "&"}
_CTRL_INLINE = {"do", "then", "else", "elif", "while", "if", "!", "time"}  # 下一 token 是命令头
_CTRL_END = {"done", "fi", "esac", "break", "continue"}                    # 后无命令（break/continue 可带光数字参，见 _check_segment 专支）
# 参数区终止符：命令头的参数扫到这里停。裸 ( ) 不进——find \\( \\' 转义括号、
# 数组等场景里它们是数据；裸 ( 只在段首（子 shell）才由主循环按结构处理
_ARG_STOP = _REDIRECTS | {"<<", "<(", ">(", "for", "case", *_CTRL_INLINE, *_CTRL_END}
_FD_RE = re.compile(r"\d{1,2}")
_ASSIGN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")


def _clean_args(toks: list[str]) -> list[str]:
    """参数区剥结构 token（重定向+目标、FD 号、括号），留下真实参数。"""
    out: list[str] = []
    skip_next = False
    for t in toks:
        if skip_next:
            skip_next = False
            continue
        if t in _REDIRECTS:
            skip_next = True
            continue
        if t in ("<(", ">(", "(", ")") or _FD_RE.fullmatch(t):
            continue
        out.append(t)
    return out


def _vk_takeover_why(sub: str) -> str:
    """vk 远端任务类写命令接管文案（_check_head vk / python3 -m videokit 两处共用）。"""
    return (f"「vk {sub}」在本环境被接管：远端任务类写操作一律走 submit_job 工具"
            f"（同步等待，前端实时展示逐镜进度/日志/产物）。"
            f"参数全覆盖：data_file=<分镜脚本.py>（或 job=<工单目录>/<工单号>）、"
            f"mode=full|generate|render、shots=\"S07\"（单/多镜抽卡）、"
            f"images=\"场景名\"（单/多张图重抽）、images_only=true、"
            f"shots/images 点名即重抽（提示词没改也换一版）；force=true 只用于整单重抽"
            f"（shots=\"all\"）的确认，重抽部分对象不用传。"
            f"bash 里的 vk 跑只读命令（lookup/explain/check/takes/preview/jobs/render status/pick）"
            f"和不进任务链的裸生成：vk raw、裸配音 vk tts --text/--ref/--voice。")


# 本地静态服：bash 里起 http.server 只为了给 headless 浏览器打开本地 HTML 截图，
# 脚本退出后这个后台进程不回收，端口和进程常年留在机器上（实测累积过几十个）。
_LOCAL_SERVER_MODULES = {"http.server", "SimpleHTTPServer"}
_LOCAL_SERVER_WHY = "命令被拦截：请使用 publish-web 技能发布静态网页。"


def _local_server_module(args: list[str]) -> bool:
    """python 参数里 -m 指定的模块是否本地静态服（-m http.server / -mhttp.server 两种写法）。"""
    for i, t in enumerate(args):
        if t == "-m" and i + 1 < len(args):
            module = args[i + 1]
        elif t.startswith("-m") and len(t) > 2:
            module = t[2:]
        else:
            continue
        if module in _LOCAL_SERVER_MODULES:
            return True
    return False


# 裸合成（给参考音频/人设 + 文案直接出一句）不建分镜脚本、不写任务台账，和 vk raw 同类，
# 允许在 bash 里直接跑；分镜脚本配音（vk tts <工单>.py）才是任务链的一步
_TTS_BARE_FLAGS = ("--ref", "--voice", "--text", "--text-file")


def _tts_bare(args: list[str]) -> bool:
    """tts 参数里带裸合成旗标（含 --text=… 写法）。"""
    return any(t == flag or t.startswith(flag + "=")
               for t in args for flag in _TTS_BARE_FLAGS)


def _vk_write_sub(args: list[str]) -> str | None:
    """vk/videokit 子命令是否远端任务类写操作；命中返回接管 sub 名（render submit/wait 归一）。"""
    sub = args[0] if args else ""
    if sub == "tts" and _tts_bare(args[1:]):
        return None
    subs = {"submit", "collect", "tts"}
    if sub == "render" and len(args) > 1 and args[1] in ("submit", "wait"):
        return "render " + args[1]
    return sub if sub in subs else None


# wrapper 命令头：自身不干活，后面跟的才是真命令（沙箱把 scripts/vk 挂进来，本地 clone
# 写法常带 ./scripts/vk 与 timeout 前缀，少了这层就整条漏查）
_WRAPPER_HEADS = {"timeout", "nohup", "sudo", "exec", "xargs", "nice", "setsid"}
# python / python3 / python3.12 是同一个解释器家族（沙箱 VK_PY 是带小版本的绝对路径）
_PYTHON_HEAD = re.compile(r"python(?:\d+(?:\.\d+)?)?$")
# wrapper 自身带取值的旗标（值不能当命令头）；timeout 另有 DURATION，见 _wrapped_index
_WRAPPER_VALUE_OPTS = {
    "timeout": {"-s", "-k", "--signal", "--kill-after"},
    "sudo": {"-u", "-g", "-p", "-C", "-T", "-r", "-t"},
    "xargs": {"-a", "-d", "-E", "-I", "-L", "-n", "-P", "-s"},
    "nice": {"-n", "--adjustment"},
}
_SHELL_HEADS = {"bash", "sh", "zsh", "dash", "ash"}
# 同一个旗标在不同 wrapper 里取值类型不同（timeout -s SIGNAL / xargs -s SIZE）；
# 纯数字取值里的个位数已被 _clean_args 当 FD 号剥掉，不能再多吃一个 token
_WRAPPER_NUM_OPTS = {
    "timeout": {"-k", "--kill-after"},
    "xargs": {"-n", "-P", "-L", "-l", "-s", "-d"},
    "nice": {"-n", "--adjustment"},
}
_DURATION_RE = re.compile(r"\d+(?:\.\d+)?[smhd]?")


def _head_name(head: str) -> str:
    """命令头归一：./scripts/vk、/…/bin/vk 与裸 vk 同查（沙箱专挂 scripts/vk 当入口）。"""
    return head.rsplit("/", 1)[-1] if "/" in head else head


def _wrapped_index(name: str, args: list[str]) -> int:
    """wrapper 之后真命令的位置：跳过旗标（含取值）与 timeout 的 DURATION。"""
    valued = _WRAPPER_VALUE_OPTS.get(name, set())
    numeric = _WRAPPER_NUM_OPTS.get(name, set())
    k = 0
    while k < len(args) and args[k].startswith("-") and args[k] != "-":
        flag = args[k]
        k += 1
        if flag in valued and k < len(args):
            if flag not in numeric or _DURATION_RE.fullmatch(args[k]):
                k += 1
    if name == "timeout" and k < len(args) and _DURATION_RE.fullmatch(args[k]):
        k += 1
    return k


def _check_head(head: str, args: list[str], heads: list[tuple[str, list[str]]] | None = None,
                takeover_only: bool = False):
    """单命令头 + 其参数（已 _clean_args）查一遍；None = 放行"""
    if heads is not None:
        heads.append((head, args))
    name = _head_name(head)
    if name in _WRAPPER_HEADS:
        k = _wrapped_index(name, args)
        if k >= len(args):
            return None             # 没有子命令（如 timeout 3 tail -f）：wrapper 自己不算
        return _check_head(args[k], _clean_args(args[k + 1:]), heads,
                           takeover_only=takeover_only)
    if name in _SHELL_HEADS:
        # bash -lc '…' 的脚本文本是数据，交给字符串递归重新分词
        for k, t in enumerate(args):
            if t.startswith("-") and not t.startswith("--") and "c" in t[1:]:
                return _command_guard(args[k + 1]) if k + 1 < len(args) else None
        return None
    if _PYTHON_HEAD.match(name):
        if _local_server_module(args):
            return _LOCAL_SERVER_WHY
        # python3 -m videokit <sub> 与 vk shim 逐字等价（bin/vk 就是 PYTHONPATH+exec），
        # 是接管的真旁路——同规则同查
        if "-m" in args:
            k = args.index("-m")
            if k + 1 < len(args) and args[k + 1] == "videokit":
                sub = _vk_write_sub(args[k + 2:])
                if sub:
                    return _vk_takeover_why(sub)
        return None
    if name == "vk":
        if "-h" in args or "--help" in args:
            return None  # help 只读；
        sub = _vk_write_sub(args)
        if sub:
            return _vk_takeover_why(sub)
        return None
    if name in ("env", "command"):
        # env/command 可执行任意后续命令 → 首个裸参数当新命令头递归查
        for k, t in enumerate(args):
            if t.startswith("-") or _ASSIGN_RE.match(t):
                continue
            return _check_head(t, _clean_args(args[k + 1:]), heads,
                               takeover_only=takeover_only)
        return None
    return None


def _check_segment(seg: list[str], heads: list[tuple[str, list[str]]] | None = None,
                   takeover_only: bool = False) -> str | None:
    """命令段 token 流扫描，逐个命令头检查（尽力而为，非安全边界）"""
    i, n = 0, len(seg)
    while i < n:
        t = seg[i]
        if t == "<<":
            # heredoc：<<[−] 标记 + 正文（正文到下一个相同标记 token 为止，全是数据）
            j = i + 1
            if j < n and seg[j] == "-":
                j += 1
            marker = seg[j] if j < n else None
            if marker is None:
                i += 1
                continue
            k = j + 1
            while k < n and seg[k] != marker:
                k += 1
            i = k + 1
            continue
        if t in _REDIRECTS:
            i += 2  # 运算符 + 目标（目标越界由全局重定向规则查过）
            continue
        if t in ("<(", ">("):
            i += 1  # 内部命令走新的命令头位置
            continue
        if t in ("(", ")", "{", "}") or _FD_RE.fullmatch(t):
            i += 1  # {} 花括号组同 () 子壳：内部命令已被顶层 ; 切成独立段
            continue
        if t == "[":
            # test 表达式 [ -f x ] / [ ! -f x ]：括号内整体是数据——! 不当前置否定、
            # -f 不当命令头
            i += 1
            while i < n and seg[i] != "]":
                i += 1
            i += 1  # 跳掉 ]（没有 ] 就吃到段尾）
            continue
        if t in ("break", "continue"):
            i += 1
            if i < n and seg[i].isdigit():  # break 2 / continue 1
                i += 1
            continue
        if t in _CTRL_END:
            i += 1
            continue
        if t == "for":
            i += 2  # for VAR
            if i < n and seg[i] == "in":
                break  # WORDS 列表到段尾都是数据
            continue
        if t == "case":
            j = i + 1
            while j < n and seg[j] != "in":
                j += 1
            i = j + 1
            continue
        if t in _CTRL_INLINE or _ASSIGN_RE.match(t):
            i += 1  # 下一 token 是命令头 / 赋值前缀
            continue
        # case 模式词：非旗标裸词且紧跟 )（如 `b) cmd2`）→ 跳过模式进命令。
        # 必须紧邻——避免把 `diff <(curl x) a` 里进程替换前的命令误当模式词
        if (not t.startswith("-")
                and i + 1 < n and seg[i + 1] == ")"):
            i += 2
            continue
        reason = _check_head(t, _clean_args(seg[i + 1:]), heads,
                             takeover_only=takeover_only)
        if reason:
            return reason
        i += 1
        while i < n and seg[i] not in _ARG_STOP:
            i += 1
    return None


_SUBST_RO_HEADS = {
    "cat", "seq", "wc", "head", "tail", "echo", "printf", "basename", "dirname",
    "ls", "stat", "file", "du", "find", "grep", "rg", "sort", "uniq", "cut",
    "tr", "paste", "jq", "awk", "date", "test", "[",
}


def _subst_ok(inner: str) -> bool:
    """$(...) 内层形态检查（_cmd_segments 归一 / _has_scan_cmd 用）：只读命令
    （管道/||/;/控制流形态均可，逐段结构检查），命令头全在 _SUBST_RO_HEADS，
    嵌套 $() 与反引号仍禁。"""
    if re.search(r"\$\(|`", inner):
        return False  # 嵌套替换 / 反引号：不放
    segs = _cmd_segments(inner)
    if segs is None:
        return False
    for seg in segs:
        if not seg:
            continue
        heads: list[tuple[str, list[str]]] = []
        if _check_segment(seg, heads=heads):
            return False
        for h, _a in heads:
            if h not in _SUBST_RO_HEADS:
                return False
    return True


_CANVAS_BASH_WRITE_RE = re.compile(
    r"(?:>>?|\b(?:tee|rm|mv|cp|unlink|truncate|touch|mkdir|rmdir|chmod|chown|python3?|perl|ruby|node)\b|sed\s+-i)"
)
_CANVAS_BASH_STATE_RE = re.compile(
    r"(?:production/studio/canvases|studio/canvases|canvases/[^\s'\"`;|&]+/(?:canvas\.json|canvas\.lock|batch\.lock))"
)


def _canvas_bash_guard(cmd: str) -> str | None:
    """拦截 bash 对服务端私有节点画布状态目录的读写（含开发模式）。"""
    if _CANVAS_BASH_STATE_RE.search(cmd):
        return "节点画布数据由服务端管理，请用 canvas_* 工具"
    for m in re.finditer(r"\$\(([^)]*)\)", cmd):
        if (why := _canvas_bash_guard(m.group(1))):
            return why
    for m in re.finditer(r"`([^`]*)`", cmd):
        if (why := _canvas_bash_guard(m.group(1))):
            return why
    return None


def _command_guard(cmd: str) -> str | None:
    """bash 命令接管/拦截检查（生产任务路由，不是执行权限边界）：
    vk 远端任务类写命令 → 接管文案；本地静态服 → 拦截文案。"""
    if (why := _canvas_bash_guard(cmd)):
        return why
    # 命令替换内层递归：$(...) 里 vk 不在外层命令头位置（被当成外层 head 的参数区
    # 吞掉），结构解析查不到——先把内层逐个递归查
    for m in re.finditer(r"\$\(([^)]*)\)", cmd):
        if (why := _command_guard(m.group(1))):
            return why
    for m in re.finditer(r"`([^`]*)`", cmd):
        if (why := _command_guard(m.group(1))):
            return why
    segments = _cmd_segments(cmd)
    if segments is None:
        return None  # 解析不了不接管（引号不闭合等）
    for seg in segments:
        if not seg:
            continue
        if (why := _check_segment(seg, takeover_only=True)):
            return why
    return None


def _cmd_segments(cmd: str, *, lines: bool = False) -> list[list[str]] | None:
    """shlex tokenize（引号感知）+ 顶层分隔符（| || && ; ;; &）切命令段；None = 解析失败"""
    def _norm(m: re.Match) -> str:
        inner = m.group(1).strip()
        cm = re.fullmatch(r"cat\s+(\S+)", inner)
        if cm:
            return cm.group(1).strip().strip("\"'")
        return "__SUBST__" if _subst_ok(inner) else m.group(0)
    cmd = re.sub(r"\$\(([^)]*)\)", _norm, cmd)
    try:
        lex = shlex.shlex(cmd, posix=True, punctuation_chars="();<>|&\n" if lines else True)
        if lines:
            lex.whitespace = " \t\r"
        lex.whitespace_split = True
        lex.commenters = ""
        toks = list(lex)
    except ValueError:
        return None
    segments: list[list[str]] = [[]]
    for t in toks:
        if t in _SEPS or (lines and "\n" in t and all(c in ";|&\n" for c in t)):
            segments.append([])
        else:
            segments[-1].append(t)
    return segments


_SCAN_ALWAYS = {"find", "du", "rg", "fd", "fdfind", "tree"}


def _is_scan_head(head: str, args: list[str]) -> bool:
    """命令头是否文件扫描类（find/fd/du/rg、grep -r/-R、ls -R）"""
    head = _head_name(head)
    if head in _SCAN_ALWAYS:
        return True
    if head == "grep":
        return any(t in ("--recursive", "--dereference-recursive")
                   or (t.startswith("-") and not t.startswith("--") and ("r" in t or "R" in t))
                   for t in args)
    if head == "ls":
        # ls -r 是逆序，递归是大写 R（注意区分，防把逆序误判成递归）
        return any(t == "--recursive" or (t.startswith("-") and "R" in t) for t in args)
    return head == "git" and bool(args) and args[0] in {"grep", "ls-files"}


BASH_OUTPUT_CHARS = 30_000
_SUBSTITUTION = re.compile(r"\$\(([^()]*)\)|`([^`]*)`")


def _substitutions(source: str):
    """逐个产出命令里 $(...) / 反引号 的内层命令（单引号内不展开）。"""
    quote = ""
    index = 0
    while index < len(source):
        char = source[index]
        if char == "\\" and quote != "'":
            index += 2
            continue
        if char in ("'", '"') and quote in ("", char):
            quote = "" if quote else char
        elif quote != "'" and char in ("$", "`") and (match := _SUBSTITUTION.match(source, index)):
            yield match.group(1) or match.group(2) or ""
            index = match.end()
            continue
        index += 1


def _human_size(size: int) -> str:
    kb = size / 1024
    if kb < 1:
        return f"{size} bytes"
    if kb < 1024:
        return f"{kb:.1f}".removesuffix(".0") + "KB"
    mb = kb / 1024
    if mb < 1024:
        return f"{mb:.1f}".removesuffix(".0") + "MB"
    return f"{mb / 1024:.1f}".removesuffix(".0") + "GB"


def _has_scan_cmd(cmd: str, depth: int = 0) -> bool:
    """是否含文件扫描类命令头（使用命令结构解析，尽力而为）。"""
    # $(...)/反引号/bash -c 的内层不在外层命令头位置，单独递归查
    if depth > 8:
        return False
    for command in _substitutions(cmd):
        if _has_scan_cmd(command, depth + 1):
            return True
    segments = _cmd_segments(cmd, lines=True)
    if segments is None:
        return False
    for seg in segments:
        if not seg:
            continue
        heads: list[tuple[str, list[str]]] = []
        _check_segment(seg, heads=heads)
        for h, a in heads:
            if _is_scan_head(h, a):
                return True
            if _head_name(h) in _SHELL_HEADS:
                for k, t in enumerate(a):
                    if (t.startswith("-") and not t.startswith("--") and "c" in t[1:]
                            and k + 1 < len(a) and _has_scan_cmd(a[k + 1], depth + 1)):
                        return True
    return False


def _bash_timeout(raw, cmd: str) -> tuple[float | None, bool]:
    """解析 bash timeout；扫描类命令在共享存储上元数据很慢，强制 ≤15s（显式传更大也截断）。
    返回 (timeout, 是否扫描封顶)；非法值抛 ValueError。"""
    timeout = None
    if raw is not None:
        timeout = float(raw)
        if not timeout > 0 or timeout == float("inf"):
            raise ValueError(raw)
        timeout = min(timeout, _BASH_HARD_CAP_S)
    if _has_scan_cmd(cmd):
        return min(timeout or _SCAN_TIMEOUT_S, _SCAN_TIMEOUT_S), True
    return timeout, False


def _scan_timeout_hint() -> str:
    """扫描超时引导：只推荐本机实际可用的 rg/fd（Debian 系 fd 名为 fdfind）。"""
    tools = [t for t in ("rg", "fd" if shutil.which("fd") else "fdfind") if shutil.which(t)]
    use = f"；全文/文件名搜索改用 {'/'.join(tools)}" if tools else ""
    return (f"（文件扫描类命令强制 {_SCAN_TIMEOUT_S}s 上限，传更大 timeout 无效。"
            f"请收窄搜索范围：起点具体到工单/子目录、加 -maxdepth/-d，或用 ls 逐层手动查找"
            f"{use}；找工单/会话/人设/样本用 vk lookup）")


# bash 工具：参数/返回/截断/超时语义完全对齐 pi agent（dist/core/tools/bash.js + truncate.js）
BASH_MAX_LINES = 2000
BASH_MAX_BYTES = 50 * 1024
# 服务器侧硬上限：防止僵死线程永久占用（pi 无上限，这里是 web 服务自保，正常碰不到）
_BASH_HARD_CAP_S = 3600
_SCAN_TIMEOUT_S = 15


def _fmt_size(b: int) -> str:
    if b < 1024:
        return f"{b}B"
    if b < 1024 * 1024:
        return f"{b / 1024:.1f}KB"
    return f"{b / (1024 * 1024):.1f}MB"


def _truncate_tail(content: str) -> tuple[str, dict]:
    """pi truncateTail 的 Python 移植：从尾部保留，2000 行 / 50KB 谁先到谁赢"""
    total_bytes = len(content.encode("utf-8"))
    lines = content.split("\n")
    if content.endswith("\n"):
        lines.pop()
    total_lines = len(lines)
    base = dict(totalLines=total_lines, totalBytes=total_bytes,
                maxLines=BASH_MAX_LINES, maxBytes=BASH_MAX_BYTES)
    if total_lines <= BASH_MAX_LINES and total_bytes <= BASH_MAX_BYTES:
        return content, {**base, "truncated": False, "truncatedBy": None,
                         "outputLines": total_lines, "outputBytes": total_bytes,
                         "lastLinePartial": False, "lastLineBytes": 0}
    out: list[str] = []
    out_bytes = 0
    truncated_by = "lines"
    last_partial = False
    i = len(lines) - 1
    while i >= 0 and len(out) < BASH_MAX_LINES:
        line = lines[i]
        lb = len(line.encode("utf-8")) + (1 if out else 0)  # +1 newline
        if out_bytes + lb > BASH_MAX_BYTES:
            truncated_by = "bytes"
            if not out:  # 最后一行自己超限：取尾部（对齐 UTF-8 边界）
                raw = line.encode("utf-8")
                cut = raw[len(raw) - BASH_MAX_BYTES:]
                while cut and (cut[0] & 0xC0) == 0x80:
                    cut = cut[1:]
                partial = cut.decode("utf-8", errors="replace")
                out.insert(0, partial)
                out_bytes = len(partial.encode("utf-8"))
                last_partial = True
            break
        out.insert(0, line)
        out_bytes += lb
        i -= 1
    if len(out) >= BASH_MAX_LINES and out_bytes <= BASH_MAX_BYTES:
        truncated_by = "lines"
    return "\n".join(out), {**base, "truncated": True, "truncatedBy": truncated_by,
                            "outputLines": len(out), "outputBytes": out_bytes,
                            "lastLinePartial": last_partial,
                            "lastLineBytes": len(lines[-1].encode("utf-8")) if lines else 0}


def _save_full_output(text: str, temp_root=None) -> str:
    """截断时的全量输出落临时文件（pi 语义，前缀 pi-bash），返回真实路径。

    文件落在本执行的临时目录（清理随执行），该目录在沙盒的 /tmp 视图内，
    Agent 按返回的路径可直接读到；不要改写路径。
    """
    import tempfile
    fd, path = tempfile.mkstemp(prefix="pi-bash-", suffix=".log", dir=temp_root)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def _format_bash_output(raw: str, temp_root=None) -> str:
    """pi formatOutput：截断时追加 [Showing lines X-Y of Z. Full output: path] 提示。"""
    text, t = _truncate_tail(raw)
    if not t["truncated"]:
        return text or "(no output)"
    path = _save_full_output(raw, temp_root)
    start = t["totalLines"] - t["outputLines"] + 1
    end = t["totalLines"]
    if t["lastLinePartial"]:
        text += (f"\n\n[Showing last {_fmt_size(t['outputBytes'])} of line {end} "
                 f"(line is {_fmt_size(t['lastLineBytes'])}). Full output: {path}]")
    elif t["truncatedBy"] == "lines":
        text += f"\n\n[Showing lines {start}-{end} of {end}. Full output: {path}]"
    else:
        text += (f"\n\n[Showing lines {start}-{end} of {end} "
                 f"({_fmt_size(BASH_MAX_BYTES)} limit). Full output: {path}]")
    return text


class _ToolFailure(str):
    """失败仍用原文回传模型，对话事件另带结构化标记。"""


def tool_bash(args: dict, ctx: dict, on_output=None) -> str:
    outcome = ctx.get("_bash_outcome")
    if outcome is not None:
        outcome.update(failed=True)
    cmd = str(args.get("command") or "").strip()
    if not cmd:
        return _ToolFailure("command 不能为空")
    sb = ctx.get("fsb")
    development = sb is not None and sb.development_mode()
    if (why := _canvas_bash_guard(cmd)):
        return _ToolFailure(why)
    if not development and (why := _command_guard(cmd)):
        return _ToolFailure(why)
    stop_ev = ctx.get("stop")  # 前端「停止」按钮：置位后立即杀掉正在跑的命令，不等自然结束
    try:
        timeout, scan_capped = _bash_timeout(args.get("timeout"), cmd)
    except (TypeError, ValueError):
        return _ToolFailure("Invalid timeout: must be a finite number of seconds")
    sb = ctx.get("fsb")
    if sb is None:
        return _ToolFailure("[权限不足] 缺少执行上下文")
    # 调度包装直接用 argv；仅启动一个 bash，保留 heredoc/多行/引号语义。
    run_command = []
    if not development and shutil.which("nice"):
        run_command += ["nice", "-n", "10"]
    if not development and shutil.which("ionice"):
        run_command += ["ionice", "-c2", "-n7"]
    run_command += ["bash", "-c", cmd]
    from . import services
    bridge = services.serve(sb)
    entered = False
    guard_read = guard_write = None
    try:
        socket_path = bridge.__enter__()
        entered = True
        env = sb.environment(socket_path)
        run_argv = sb.limited_argv(run_command, socket_path)
        if outcome is not None:
            guard_read, guard_write = os.pipe()
            supervisor = Path(__file__).with_name("bin") / "shell_supervisor.py"
            run_argv = [sys.executable, "-I", str(supervisor), str(guard_read), *run_argv]
        proc = subprocess.Popen(
            run_argv, cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, errors="replace", env=env, start_new_session=True,
            stdin=subprocess.DEVNULL, pass_fds=(guard_read,) if guard_read is not None else ())
    except BaseException:
        if guard_write is not None:
            os.close(guard_write)
        if entered:
            bridge.__exit__(None, None, None)
        raise
    finally:
        if guard_read is not None:
            os.close(guard_read)
    flag = {"timed_out": False, "stopped": False, "output_limit": False}

    def _kill_tree(sig: int) -> None:
        """杀整棵进程组（pi killProcessTree 语义；start_new_session 下子孙同组）。"""
        try:
            os.killpg(proc.pid, sig)
        except Exception:  # noqa: BLE001 进程组已不存在
            try:
                (proc.kill if sig == signal.SIGKILL else proc.terminate)()
            except Exception:  # noqa: BLE001
                pass

    kill_at = 0.0  # 第一个终止信号发出的时刻；5s 还没收尾就补 SIGKILL

    def _terminate(reason: str) -> None:
        """用户停止立即杀进程组；超时先 TERM，5s 后升级 KILL。"""
        nonlocal kill_at
        flag[reason] = True
        if reason in ('stopped', 'output_limit') or scan_capped:
            kill_at = kill_at or time.monotonic()
            _kill_tree(signal.SIGKILL)
        elif not kill_at:
            kill_at = time.monotonic()
            _kill_tree(signal.SIGTERM)
        elif time.monotonic() - kill_at >= 5:
            _kill_tree(signal.SIGKILL)

    started = time.monotonic()
    eff_timeout = timeout if timeout is not None else _BASH_HARD_CAP_S
    deadline = started + eff_timeout
    # 固定大小读取，防止无换行输出撑大宿主内存。
    _COLLECT_CAP = 20 * 1024 * 1024
    chunks: list[str] = []
    retained = 0
    col_len = 0
    capping = False
    redact_stream = None

    def publish(raw):
        nonlocal retained
        if not raw:
            return
        if redact_stream is None:
            chunks.append(raw)
        elif retained <= BASH_OUTPUT_CHARS:
            prefix = raw[:BASH_OUTPUT_CHARS + 1 - retained]
            chunks.append(prefix)
            retained += len(prefix)
        if on_output:
            try:
                on_output(raw)
            except Exception:
                pass

    try:
        assert proc.stdout is not None
        import codecs
        decoder = codecs.getincrementaldecoder('utf-8')(errors='replace')
        # 只能在「命令退出」或「管道 EOF」时收口，不能等 EOF：命令退出后它的后台
        # 子孙仍可能握着 stdout 不放（无写端关闭、也无数据），死等读会卡死整轮会话。
        fd = proc.stdout.fileno()
        next_quota = time.monotonic() + 15
        exited_at = None
        while True:
            if stop_ev is not None and stop_ev.is_set():
                _terminate('stopped')
            elif time.monotonic() >= deadline:
                _terminate('timed_out')
            elif not kill_at and time.monotonic() >= next_quota:
                next_quota = time.monotonic() + 15
                try:
                    sb.check_quota()
                except (PermissionError, OSError):
                    kill_at = time.monotonic()
                    flag["stopped"] = True
                    _kill_tree(signal.SIGKILL)
            if proc.poll() is None:
                exited_at = None
            elif exited_at is None:
                exited_at = time.monotonic()
            elif time.monotonic() - exited_at >= 2:
                break  # 命令已退出，残留写端不会再收，留 2s 给后台子孙的输出后收口
            if not select.select([fd], [], [], 0.2)[0]:
                continue
            block = os.read(fd, 8192)
            if not block:
                break  # EOF：管道写端全部关闭
            if capping:
                continue  # 已发过超限标记：只抽干管道
            raw = decoder.decode(block, final=flag["output_limit"])
            publish(redact_stream.feed(raw, final=flag["output_limit"]) if redact_stream else raw)
            col_len += len(block)
            if flag["output_limit"]:
                capping = True
                marker = "\n[output truncated: exceeded 5GB disk cap; command killed]\n"
                chunks.append(marker)
                if on_output:
                    try:
                        on_output(marker)
                    except Exception:
                        pass
                _terminate('output_limit')
            elif col_len > _COLLECT_CAP:
                capping = True
                if on_output:
                    try:
                        on_output("\n…(输出超 20MB，实时流止于此，完整结果见命令完成后的折叠块)\n")
                    except Exception:  # noqa: BLE001
                        pass
        if redact_stream and not capping:
            publish(redact_stream.feed(decoder.decode(b"", final=True), final=True))
    except Exception as e:  # noqa: BLE001
        _kill_tree(signal.SIGKILL)
        proc.poll()
        return _ToolFailure(f"[error] {e}")
    finally:
        try:
            bridge.__exit__(None, None, None)
        finally:
            if guard_write is not None:
                try:
                    proc.wait(timeout=.25)
                except subprocess.TimeoutExpired:
                    pass
                _kill_tree(signal.SIGKILL)
                os.close(guard_write)
            elif proc.poll() is None:
                _kill_tree(signal.SIGKILL)
            proc.wait()  # 已发 KILL 的进程也须真正退出后才交回 Agent
            if proc.stdout is not None:
                proc.stdout.close()
    if outcome is not None:
        outcome.update(exit_code=proc.returncode, stopped=flag["stopped"],
                       timed_out=flag["timed_out"], output_limit=flag["output_limit"],
                       failed=flag["stopped"] or flag["timed_out"] or flag["output_limit"] or proc.returncode != 0)
    out = "".join(chunks)
    text = _format_bash_output(out or "", sb.tmp)
    if flag["output_limit"]:
        return _ToolFailure(text)
    if flag["stopped"]:
        return f"{text}\n\n[用户停止：正在执行的命令已被终止，未跑完]".strip()
    if flag["timed_out"]:
        secs = eff_timeout
        hint = f"\n{_scan_timeout_hint()}" if scan_capped else ""
        return _ToolFailure(f"{text}\n\nCommand timed out after {secs:g} seconds{hint}".strip())
    code = proc.returncode
    if code not in (0, None):
        return _ToolFailure(f"{text}\n\nCommand exited with code {code}".strip())
    return text

# ── read / write / edit（参数/返回/截断/报错文案完全对齐 pi）──────────
READ_MAX_LINES = 2000
READ_MAX_BYTES = 50 * 1024


def _fmt_size(b: int) -> str:
    if b < 1024:
        return f"{b}B"
    if b < 1024 * 1024:
        return f"{b / 1024:.1f}KB"
    return f"{b / (1024 * 1024):.1f}MB"


def _truncate_head(content: str, *, max_lines=READ_MAX_LINES, max_bytes=READ_MAX_BYTES) -> dict:
    """pi truncateHead 移植：头部保留，2000 行 / 50KB 谁先到谁赢，不切半行"""
    total_bytes = len(content.encode("utf-8"))
    lines = content.split("\n")
    if content.endswith("\n"):
        lines.pop()
    total_lines = len(lines)
    if total_lines <= max_lines and total_bytes <= max_bytes:
        return {"content": content, "truncated": False, "truncatedBy": None,
                "totalLines": total_lines, "outputLines": total_lines,
                "firstLineExceedsLimit": False}
    first_bytes = len(lines[0].encode("utf-8")) if lines else 0
    if first_bytes > max_bytes:
        return {"content": "", "truncated": True, "truncatedBy": "bytes",
                "totalLines": total_lines, "outputLines": 0,
                "firstLineExceedsLimit": True}
    out: list[str] = []
    out_bytes = 0
    truncated_by = "lines"
    for i, line in enumerate(lines):
        if i >= max_lines:
            break
        lb = len(line.encode("utf-8")) + (1 if i > 0 else 0)
        if out_bytes + lb > max_bytes:
            truncated_by = "bytes"
            break
        out.append(line)
        out_bytes += lb
    return {"content": "\n".join(out), "truncated": True,
            "truncatedBy": truncated_by, "totalLines": total_lines,
            "outputLines": len(out), "firstLineExceedsLimit": False}


def _sb_ctx(ctx: dict | None) -> object | None:
    """FS 沙箱上下文 → fsb；未启用时 None"""
    return (ctx or {}).get("fsb")


def _skill_default_target(raw: str, sb) -> tuple[str, str]:
    """新建技能默认写进自己的个人技能目录。

    三种“没指定归属”的写法都归位到 .muse/skills-user/.users/<登录名>/<技能名>/…：
    团队平铺层 skills-user/<技能名>/…、别人目录 .users/<某人>/<技能名>/…（含从工作
    目录路径猜出来的机器账号名）、以及任何隐藏目录。已经存在的团队技能或同事技能
    不搬家（那是明确改它），显式写 skills-prod/ 也不动。归位发生在路径校验之前，
    所以成员沙箱同样落到自己的可写目录；开发模式没有挂载，靠这里兜住默认位置。
    """
    login = getattr(sb, "skills_login", "") or ""
    text = str(raw or "").strip()
    if not login or not text:
        return raw, ""
    if Path(text).is_absolute():
        # 软链部署下 Agent 常写真实路径（如正式 clone 的 .muse/skills-user），先折回词法
        from .common import fold_root_link
        try:
            parts = fold_root_link(Path(text)).relative_to(ROOT).parts
        except ValueError:
            return raw, ""
    else:
        parts = Path(text[2:] if text.startswith("./") else text).parts
    if len(parts) < 4 or parts[:2] != (".muse", "skills-user"):
        return raw, ""
    from . import skills as _skills_lib
    rest = parts[2:]
    if rest[0] == ".users":
        if len(rest) < 4:                                   # .users/<某人>/[<技能名>]：不是文件
            return raw, ""
        owner, skill, tail = rest[1], rest[2], rest[3:]
        if owner == login:                                  # 已经是自己的目录
            return raw, ""
        if (_skills_lib.USER_DIR / ".users" / owner / skill).exists():
            return raw, ""                                  # 改同事的既有技能：不搬家
    else:
        if rest[0].startswith("."):                         # .cache/.trash 等内部目录
            return raw, ""
        skill, tail = rest[0], rest[1:]
        if (_skills_lib.USER_DIR / skill).exists():
            return raw, ""                                  # 团队已有同名技能：改它，不搬家
    return ("/.muse/skills-user/.users/" + "/".join((login, skill) + tail))[1:], \
           "（新建技能没指定归属，已落到你自己的技能目录）"


def _short_path(p: Path) -> str:
    try:
        return str(p.relative_to(ROOT))
    except ValueError:
        return str(p)


def _resolve_repo_path(args: dict, *names, sb=None, write: bool = True) -> tuple[Path | None, str]:
    raw = str(_arg(args, *names) or "").strip()
    if not raw:
        return None, "path 不能为空"
    if sb is None:
        return None, "[权限不足] 缺少执行上下文"
    try:
        return sb.resolve(raw, write=write), ""
    except (ValueError, PermissionError, OSError) as e:
        return None, f"[权限不足] {e}"


def _model_supports_images(model_key: str | None = None) -> bool:
    """查询模型图片输入能力。"""
    snapshot = _MODEL_CONFIG.get()
    if snapshot and (model_key is None or snapshot[0] == model_key):
        return bool(snapshot[1].get('image'))
    reload_public_models()
    key = model_key if model_key in LLM_MODELS else LLM_DEFAULT
    if key not in _MODEL_CAP_CACHE:
        _MODEL_CAP_CACHE[key] = bool(LLM_MODELS[key].get("image"))
    return _MODEL_CAP_CACHE[key]


def _model_supports_videos(model_key: str | None = None) -> bool:
    """查当前模型是否支持视频输入"""
    snapshot = _MODEL_CONFIG.get()
    if snapshot and (model_key is None or snapshot[0] == model_key):
        return bool(snapshot[1].get('video', snapshot[1].get('image')))
    reload_public_models()
    key = model_key if model_key in LLM_MODELS else LLM_DEFAULT
    if key not in _VIDEO_CAP_CACHE:
        cap = LLM_MODELS[key].get("video")
        if cap is None:
            cap = _model_supports_images(key)
        _VIDEO_CAP_CACHE[key] = bool(cap)
    return _VIDEO_CAP_CACHE[key]


def _video_inline_limit(model_key: str | None = None) -> int | None:
    """当前模型的视频原片内联上限（字节）；未配置 video_inline_mb 返回 None（用默认 4.5MB 口径）。"""
    snapshot = _MODEL_CONFIG.get()
    if snapshot and (model_key is None or snapshot[0] == model_key):
        cfg = snapshot[1]
    else:
        reload_public_models()
        key = model_key if model_key in LLM_MODELS else LLM_DEFAULT
        cfg = LLM_MODELS.get(key) or {}
    mb = cfg.get("video_inline_mb")
    try:
        return int(mb) * 1024 * 1024 if mb else None
    except (TypeError, ValueError):
        return None


def _file_v(p: Path) -> str | None:
    """文件版本令牌 = md5(ino|mtime_ns|size)[:16]"""
    try:
        st = p.stat()
    except OSError:
        return None
    return hashlib.md5(f"{st.st_ino}|{st.st_mtime_ns}|{st.st_size}".encode()).hexdigest()[:16]


def _read_media_info(args: dict, ctx: dict | None = None) -> tuple[str | None, str | None, str | None, str | None]:
    """read 目标若是已存在的图片/视频 → (图片路径, 图片版本令牌, 视频路径, 视频令牌)"""
    try:
        return _read_media_info_inner(args, ctx)
    except Exception:
        return None, None, None, None


def _read_media_info_inner(args: dict, ctx: dict | None) -> tuple[str | None, str | None, str | None, str | None]:
    p, err = _resolve_repo_path(args, "path", "file", sb=ctx["fsb"], write=False)
    if err or p is None or _is_canvas_state_path(p) or not p.is_file():
        return None, None, None, None
    v = _file_v(p)
    s = p.suffix.lower()
    if s in _IMAGE_SUFFIX:
        return rel(p), v, None, None
    if s in _VIDEO_SUFFIX:
        return None, None, rel(p), v
    return None, None, None, None


def _isolated_media(kind: str, path: Path, ctx: dict, max_b64: int | None = None):
    args = ["__media__", kind, str(path)] + ([str(int(max_b64))] if max_b64 else [])
    code, output = run_vk(args, sandbox=ctx["fsb"], timeout=600)
    if code:
        detail = user_config.redact(output[-800:], ctx.get("user", ""))
        print(f"[studio] 媒体处理失败 kind={kind} exit={code}: {detail}", flush=True)
        raise RuntimeError(f"媒体处理进程未完成（退出码 {code}），请重试读取；原因已记录到服务日志")
    line = next((line for line in reversed(output.splitlines()) if line.startswith("STUDIO_MEDIA=")), "")
    if not line:
        raise RuntimeError("媒体处理进程没有返回有效结果，请重试读取；不是图片体积问题")
    value = json.loads(line.partition("=")[2])
    if value is None:
        return None
    return base64.b64decode(value[0]), value[1], value[2]


def _read_image(p: Path, ctx: dict) -> str:
    """读图：返回文本 note；另在 ctx["_read_image"] 存 {path, mime?, b64?}——"""
    suffix = p.suffix.lower()
    ext = suffix.lstrip(".")
    if suffix in (".jpg", ".jpeg"):
        ext = "jpeg"
    lines = [f"Read image file [{ext}]"]
    info: dict = {"path": rel(p), "v": _file_v(p)}
    if _model_supports_images(ctx.get("model")):
        failed = False
        try:
            proc = _isolated_media("image", p, ctx)
        except Exception as e:  # noqa: BLE001 读文件失败不炸 agent 轮
            proc = None
            failed = True
            reason = str(e) if isinstance(e, RuntimeError) else type(e).__name__
            lines.append(f"[图片未发送：图片处理失败，{reason}；原图仍可在对话中查看。]")
        if proc is None and not failed:
            lines.append("[图片未随本轮请求发送（解码失败或超体积上限）；"
                         "原图已在前端对话流展示，用户可直接查看。]")
        elif proc is not None:
            data, mime, hints = proc
            info["mime"], info["b64"] = mime, base64.b64encode(data).decode()
            lines.extend(hints)
    else:
        lines.append("[Current model does not support images. The image will be omitted from this request.]")
        lines.append("（图片仍会展示在前端对话流——用户可直接查看原图，无需打开文件。）")
    ctx["_read_image"] = info
    return "\n".join(lines)


def _read_video(p: Path, ctx: dict) -> str:
    """读视频：返回文本 note；另在 ctx["_read_video"] 存 {path, mime?, b64?}——"""
    suffix = p.suffix.lower()
    lines = [f"Read video file [{suffix.lstrip('.')}]"]
    info: dict = {"path": rel(p), "v": _file_v(p)}
    if _model_supports_videos(ctx.get("model")):  # 视频能力由当前模型配置决定；共享网关接受 video_url
        failed = False
        try:
            proc = _isolated_media("video", p, ctx, _video_inline_limit(ctx.get("model")))
        except Exception as e:  # noqa: BLE001 读文件失败不炸 agent 轮
            proc = None
            failed = True
            reason = str(e) if isinstance(e, RuntimeError) else type(e).__name__
            lines.append(f"[视频未发送：视频处理失败，{reason}；原片仍可在对话中查看。]")
        if proc is None and not failed:
            lines.append("[视频未随本轮请求发送（解码失败或超体积上限）；"
                         "原片已在前端对话流展示，用户可直接播放查看。]")
        elif proc is not None:
            data, mime, hints = proc
            info["mime"], info["b64"] = mime, base64.b64encode(data).decode()
            lines.extend(hints)
    else:
        lines.append("[Current model does not support video. The video will be omitted from this request.]")
        lines.append("（视频仍会展示在前端对话流——用户可直接播放原片，无需打开文件。）")
    ctx["_read_video"] = info
    return "\n".join(lines)


def tool_read(args: dict, ctx: dict) -> str:
    p, err = _resolve_repo_path(args, "path", "file", sb=ctx["fsb"], write=False)
    if err:
        return _ToolFailure(err)
    if _is_canvas_state_path(p):
        return _ToolFailure("节点画布数据由服务端管理，请用 canvas_* 工具")
    if not p.exists():
        return _ToolFailure(f"File does not exist. Note: your current working directory is {ROOT}.")
    if p.is_dir():
        return _ToolFailure(f"EISDIR: illegal operation on a directory, read '{args.get('path')}'")
    if p.suffix.lower() in _IMAGE_SUFFIX:
        return _read_image(ctx["fsb"].preview_path(p), ctx)
    if p.suffix.lower() in _VIDEO_SUFFIX:
        return _read_video(ctx["fsb"].preview_path(p), ctx)
    read_cap = 8 * 1024 * 1024
    with ctx["fsb"].open_file(p) as stream:
        data = stream.read(read_cap + 1)
    if len(data) > read_cap:
        try:
            actual = p.stat().st_size
        except OSError:
            actual = len(data)
        return _ToolFailure(
            f"File content ({_human_size(actual)}) exceeds maximum allowed size "
            f"({_human_size(read_cap)}). Use offset and limit parameters to read "
            "specific portions of the file, or search for specific content instead of reading the whole file.")
    text = data.decode('utf-8', errors='replace')
    all_lines = text.split("\n")
    total_file_lines = len(all_lines)
    offset = args.get("offset")
    limit = args.get("limit")
    try:
        start = max(0, int(offset) - 1) if offset else 0
    except (TypeError, ValueError):
        return _ToolFailure("offset must be a 1-based line number")
    if start >= total_file_lines:
        return (f"<system-reminder>Warning: the file exists but is shorter than the "
                f"provided offset ({offset}). The file has {total_file_lines} lines."
                f"</system-reminder>")
    user_limited = None
    if limit is not None:
        try:
            end = min(start + max(0, int(limit)), total_file_lines)
        except (TypeError, ValueError):
            end = total_file_lines
        selected = "\n".join(all_lines[start:end])
        user_limited = end - start
    else:
        selected = "\n".join(all_lines[start:])
    byte_limit = READ_MAX_BYTES
    t = _truncate_head(selected)
    start_display = start + 1
    if t["firstLineExceedsLimit"]:
        size = _fmt_size(len(all_lines[start].encode("utf-8")))
        return _ToolFailure(f"[Line {start_display} is {size}, exceeds {_fmt_size(byte_limit)} limit. "
                            f"Use bash: sed -n '{start_display}p' {args.get('path')} | head -c {byte_limit}]")
    output = t["content"]
    if t["truncated"]:
        end_display = start_display + t["outputLines"] - 1
        next_offset = end_display + 1
        if t["truncatedBy"] == "lines":
            return (output + f"\n\n[Showing lines {start_display}-{end_display} of "
                    f"{total_file_lines}. Use offset={next_offset} to continue.]")
        return (output + f"\n\n[Showing lines {start_display}-{end_display} of "
                f"{total_file_lines} ({_fmt_size(byte_limit)} limit). Use offset={next_offset} to continue.]")
    if user_limited is not None and start + user_limited < total_file_lines:
        remaining = total_file_lines - (start + user_limited)
        next_offset = start + user_limited + 1
        return f"{output}\n\n[{remaining} more lines in file. Use offset={next_offset} to continue.]"
    return output


def _is_canvas_state_path(p: Path) -> bool:
    canvases_lex = ROOT / "production" / "studio" / "canvases"
    try:
        if p == canvases_lex or p.is_relative_to(canvases_lex):
            return True
    except ValueError:
        pass
    try:
        canvases_real = canvases_lex.resolve()
        p_real = p.resolve()
        return p_real == canvases_real or p_real.is_relative_to(canvases_real)
    except (OSError, ValueError):
        return False


def tool_write(args: dict, ctx: dict) -> str:
    _sb = _sb_ctx(ctx)
    target, note = _skill_default_target(_arg(args, "path", "file"), _sb)
    p, err = _resolve_repo_path({"path": target} if note else args, "path", "file", sb=_sb)
    if err:
        return _ToolFailure(err)
    if _is_canvas_state_path(p):
        return _ToolFailure("节点画布数据由服务端管理，请用 canvas_* 工具")
    content = args.get("content")
    if content is None:
        return _ToolFailure("content 不能为空")
    content = str(content)
    try:
        _skills.validate_skill_write(p, content)
    except ValueError as error:
        return _ToolFailure(f"[write error] {error}")
    data = content.encode("utf-8")
    with _sb.open_file(p, "wb") as stream:
        stream.write(data)
    return f"Successfully wrote to {_short_path(p)}{note}"


def _normalize_lf(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _detect_line_ending(content: str) -> str:
    crlf, lf = content.find("\r\n"), content.find("\n")
    if lf == -1 or crlf == -1:
        return "\n"
    return "\r\n" if crlf < lf else "\n"


_FUZZ_MAP = {  # 智能引号/Unicode 破折号/特殊空格 → ASCII（pi normalizeForFuzzyMatch）
    "\u2018": "'", "\u2019": "'", "\u201A": "'", "\u201B": "'",
    "\u201C": '"', "\u201D": '"', "\u201E": '"', "\u201F": '"',
    "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-",
    "\u2014": "-", "\u2015": "-", "\u2212": "-",
    "\u00A0": " ", "\u202F": " ", "\u205F": " ", "\u3000": " ",
    **{chr(c): " " for c in range(0x2002, 0x200B)},
}


def _normalize_fuzzy(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    for k, v in _FUZZ_MAP.items():
        text = text.replace(k, v)
    return text


def _fuzzy_find(content: str, old: str) -> tuple[bool, int, int, bool]:
    """(found, index, matchLength, usedFuzzy)；先精确后模糊（pi fuzzyFindText）。"""
    i = content.find(old)
    if i != -1:
        return True, i, len(old), False
    fc, fo = _normalize_fuzzy(content), _normalize_fuzzy(old)
    j = fc.find(fo)
    if j == -1:
        return False, -1, 0, False
    return True, j, len(fo), True


def _count_occurrences(content: str, old: str) -> int:
    return _normalize_fuzzy(content).split(_normalize_fuzzy(old)).__len__() - 1


def _apply_edits(content: str, edits: list[dict], path: str) -> str:
    """pi applyEditsToNormalizedContent：全部 oldText 对同一原文匹配（非增量），
    反向应用保持偏移稳定；任何一处用到模糊匹配则整表在模糊归一空间完成，
    再按行把未触及行块从原内容贴回（保持原字节）。"""
    norm = [{"oldText": _normalize_lf(e.get("oldText") or ""),
             "newText": _normalize_lf(e.get("newText") or "")} for e in edits]
    n = len(norm)
    for i, e in enumerate(norm):
        if not e["oldText"]:
            raise ValueError(f"edits[{i}].oldText must not be empty in {path}." if n > 1
                             else f"oldText must not be empty in {path}.")
    matches = [_fuzzy_find(content, e["oldText"]) for e in norm]
    if any(m[3] for m in matches):
        base = _normalize_fuzzy(content)
    else:
        base = content
    resolved: list[tuple[int, int, int, str]] = []
    for i, e in enumerate(norm):
        found, idx, length, _fz = _fuzzy_find(base, e["oldText"])
        if not found:
            raise ValueError(f"Could not find edits[{i}] in {path}. The oldText must match "
                             "exactly including all whitespace and newlines." if n > 1 else
                             f"Could not find the exact text in {path}. The old text must match "
                             "exactly including all whitespace and newlines.")
        occ = _count_occurrences(base, e["oldText"])
        if occ > 1:
            raise ValueError(f"Found {occ} occurrences of edits[{i}] in {path}. Each oldText "
                             "must be unique. Please provide more context to make it unique."
                             if n > 1 else
                             f"Found {occ} occurrences of the text in {path}. The text must be "
                             "unique. Please provide more context to make it unique.")
        resolved.append((i, idx, length, e["newText"]))
    resolved.sort(key=lambda x: x[1])
    for a, b in zip(resolved, resolved[1:]):
        if a[1] + a[2] > b[1]:
            raise ValueError(f"edits[{a[0]}] and edits[{b[0]}] overlap in {path}. "
                             "Merge them into one edit or target disjoint regions.")
    new_content = base
    for _i, idx, length, rep in reversed(resolved):
        new_content = new_content[:idx] + rep + new_content[idx + length:]
    if new_content == content:
        raise ValueError(f"No changes made to {path}. The replacement produced identical "
                         "content. This might indicate an issue with special characters "
                         "or the text not existing as expected." if n == 1 else
                         f"No changes made to {path}. The replacements produced identical content.")
    return new_content


_EDIT_KEY_ALIASES = {
    "oldtext": "oldText", "old_text": "oldText", "old_string": "oldText", "old": "oldText",
    "newtext": "newText", "new_text": "newText", "new_string": "newText", "new": "newText",
}


def _norm_edit_item(e: dict) -> dict:
    """单个 edit 项的键名别名归一（oldText/newText 之外的惯用名 → 标准键）。"""
    out = dict(e)
    for k in list(out):
        nk = _EDIT_KEY_ALIASES.get(str(k).strip().lower())
        if not nk or nk == str(k):
            continue  # 非别名键 / 已是标准键：不动
        if nk not in out:
            out[nk] = out.pop(k)
        else:
            out.pop(k)  # 标准键已在：别名只是冗余，丢弃防脏键漏进下游
    return out


def _flat_old_new(args: dict) -> tuple[str, str] | None:
    """扁平顶层 oldText/newText（含别名）→ (old, new)，任一缺失返回 None。"""
    old = next((args[k] for k in ("oldText", "old_text", "old_string", "old")
                if isinstance(args.get(k), str)), None)
    new = next((args[k] for k in ("newText", "new_text", "new_string", "new")
                if isinstance(args.get(k), str)), None)
    return (old, new) if old is not None and new is not None else None


def _prepare_edit_args(args: dict) -> dict:
    """pi prepareEditArguments：容忍 edits 传成 JSON 字符串 / 单对象 / 扁平 oldText /"""
    args = dict(args)
    edits = args.get("edits")
    if isinstance(edits, str):
        try:
            parsed = json.loads(edits)
            if isinstance(parsed, list):
                args["edits"] = parsed
            elif isinstance(parsed, dict) and "oldText" in parsed:
                args["edits"] = [parsed]
        except Exception:
            pass
    elif isinstance(edits, dict) and "oldText" in edits:
        args["edits"] = [edits]
    if isinstance(args.get("edits"), list):
        args["edits"] = [_norm_edit_item(e) if isinstance(e, dict) else e
                         for e in args["edits"]]
    flat = _flat_old_new(args)
    if flat:
        lst = list(args.get("edits") or [])
        lst.append({"oldText": flat[0], "newText": flat[1]})
        args["edits"] = [e for e in lst if isinstance(e, dict)]
    return args


def tool_edit(args: dict, ctx: dict) -> str:
    args = _prepare_edit_args(args)
    _sb = _sb_ctx(ctx)
    p, err = _resolve_repo_path(args, "path", "file", sb=_sb)
    if err:
        return _ToolFailure(err)
    if _is_canvas_state_path(p):
        return _ToolFailure("节点画布数据由服务端管理，请用 canvas_* 工具")
    edits = args.get("edits")
    if not isinstance(edits, list) or not edits:
        return _ToolFailure("Edit tool input is invalid. edits must contain at least one replacement.")
    record = None
    try:
        with ctx["fsb"].open_file(p) as stream:
            data = stream.read()
    except FileNotFoundError:
        return _ToolFailure(f"Could not edit file: {args.get('path')}. Error code: ENOENT.")
    raw = data.decode("utf-8", errors="replace")
    bom = "\ufeff" if raw.startswith("\ufeff") else ""
    content = raw[1:] if bom else raw
    ending = _detect_line_ending(content)
    normalized = _normalize_lf(content)
    try:
        new_content = _apply_edits(normalized, edits, str(args.get("path")))
    except ValueError as e:
        return _ToolFailure(str(e))
    final = bom + (new_content.replace("\n", "\r\n") if ending == "\r\n" else new_content)
    with _sb.open_file(p, "wb") as stream:
        stream.write(final.encode("utf-8"))
    return f"Successfully replaced {len(edits)} block(s) in {args.get('path')}."


# ── 接线工具（bash 做不到的：后台任务链 + 前端进度）───────────────────
def _resolve_df(args: dict) -> tuple[Path, str | None]:
    """分镜脚本宽容解析"""
    raw = _arg(args, "data_file", "data", "path", "file", "job", "job_dir", "workdir")
    if raw in (None, ""):
        got = ", ".join(f"{k}={args[k]!r}" for k in args) or "（无参数）"
        return (Path(), "未收到分镜脚本：应传 data_file=<分镜脚本.py>（也接受 job="
                f"<工单目录> 或 <工单号>，自动找 j*.py / vk-*.py）。本次收到参数：{got}")
    try:
        p = safe_relpath(str(raw))
    except ValueError as e:
        return (Path(), f"[路径越界] {e}")
    if p.is_dir():
        df = find_data_file(p)
        if df is None:
            return (Path(), f"{rel(p)} 里没找到分镜脚本（j*.py / vk-*.py）——"
                    "传 data_file=<分镜脚本.py> 最稳")
        return df, None
    if p.exists():
        return p, None
    cand = store.job_dir(str(raw).strip("/ "))
    df = find_data_file(cand)
    if df is None:
        return (Path(), f"分镜脚本不存在：{raw}——传 data_file=<分镜脚本.py>（仓库根相对路径），"
                "或 job=<工单目录>（自动找 j*.py / vk-*.py）")
    return df, None


def _agent_log_digest(lines: list[str]) -> str:
    """生成日志行列表 → Agent 摘要（≤ 2500 字，不切半行）"""
    NOISE = ("[collect] 还在跑", "[collect] 仍缺素材", "[norm]", "[asr]",
             "[stderr]", "[queue]", "[ocrscan] 扫描")
    SIG = ("[ok]", "[fail]", "[waiting]", "[start]", "[changed]", "[skip]",
           "[reuse]", "[retry]", "[plan]", "[review]", "[耗时]", "[submit] 失败", "✘", "✔")
    out: list[str] = []
    last_ledger = ""
    last_cps: list[str] = []
    for ln in lines:
        if ln.startswith(NOISE):
            continue
        if ln.startswith("[collect] 共 "):     # vk net_summary_line 总览
            last_ledger = ln
            continue
        if ln.startswith(("· ", "~ ")):
            last_cps.append(ln)
            continue
        if ln.startswith(SIG) or ln.lstrip().startswith(SIG):
            if "Traceback (most recent call last):" in ln:
                ln = ln.split("Traceback (most recent call last):")[0].rstrip()
            out.append(ln)
    if last_ledger:
        out.append(last_ledger)
    out.extend(last_cps[-12:])
    # 反向截 2500 字，不切半行（截断丢头不丢尾——尾是终态，头才是旧轮噪音）
    total = 0
    keep: list[str] = []
    for ln in reversed(out):
        c = len(ln) + 1
        if total + c > 2500 and keep:
            break
        keep.append(ln)
        total += c
    return "\n".join(reversed(keep))


def _submit_out_digest(submit_out: str) -> str:
    """vk submit stdout → Agent 摘要：留 [changed]/[skip]/[reuse]/[review]/[fail]
    与逐项状态、总览行（哪些镜沿用/重新生成/新提交都在这里），丢 [cps] 等明细行；兜底取尾部。"""
    keep: list[str] = []
    for ln in submit_out.splitlines():
        s = ln.strip()
        if not s:
            continue
        if s.startswith(("[changed]", "[skip]", "[reuse]", "[review]", "[fail]", "[耗时]",
                         "已提交生成", "排队", "失败", "暂缓", "等待",
                         "[submit] 共 ", "[submit] 已提交", "[submit] 失败",
                         "[submit] 排队", "[submit] 等待", "[submit] 没有新任务")):
            keep.append(s)
    text = "\n".join(keep)
    return (text or submit_out)[-800:]


def _submit_result(status: str, /, **fields) -> str:
    result = json.dumps({"status": status, **fields}, ensure_ascii=False)
    if status in ("done", "stopped", "waiting_stopped", "wait_timeout"):
        return result
    return _ToolFailure(result)


def tool_submit_job(args: dict, ctx: dict, on_output=None, on_job=None, on_task=None) -> str:
    """提交分镜脚本并等待生产链，将进度推送到会话。"""
    mode = str(_arg(args, "mode") or "full").strip().lower()
    if mode not in ("full", "generate", "render"):
        return _ToolFailure(f"mode 只支持 full / generate / render（当前：{mode!r}）")
    df, err = _resolve_df(args)
    if err:
        return _ToolFailure(err)
    try:
        df = ctx["fsb"].resolve(df, write=True)
    except PermissionError as e:
        return _ToolFailure(f"[权限不足] {e}")
    job = store.job_key(df.parent)
    jd = store.job_dir(job)
    jobs_scope = jd.is_dir() and same_dir(jd, df.parent)
    if jobs_scope:
        store.note_job(jd)   # 新工单即时可见（不等 NFS 目录 mtime 缓存过期）
    if not jobs_scope:
        if on_output:
            try:
                on_output(f"[提示] 分镜脚本（{rel(df)}）的工单页不可用：工单目录 {rel(df.parent)} "
                          "不在 production/jobs/（平铺根或其分组子目录）下，浮卡不发出；生成/渲染照常；"
                          "要浮卡就把分镜脚本挪进 production/jobs/<目录名>/ 再提。\n")
            except Exception:  # noqa: BLE001 前端断开不影响提交
                pass
    elif on_job:
        try:
            on_job(job)
        except Exception:  # noqa: BLE001 前端断开不影响提交
            pass
    shots = [s.strip() for s in re.split(r"[,，\s]+", str(args.get("shots") or "")) if s.strip()]
    images = [s.strip() for s in re.split(r"[,，\s]+", str(args.get("images") or "")) if s.strip()]
    images_only = bool(args.get("images_only"))
    force = bool(args.get("force"))
    sids = [ctx.get("sid")] if ctx.get("sid") else []

    def _say(line: str) -> None:
        if on_output and line:
            try:
                on_output(line)
            except Exception:  # noqa: BLE001 前端断开不影响等待
                pass

    def _fire_task(t: dict) -> None:
        # 后台任务一启动就推 task 事件：对话里立即可见可轮询的任务进度卡
        # （排队/生成中/完成/失败 + 逐镜计数；刷新页面后卡片照常轮询任务文件）
        if not on_task:
            return
        try:
            on_task(t)
        except Exception:  # noqa: BLE001
            pass

    kind = 'render' if mode == 'render' or df.suffix.lower() in ('.html', '.htm') else 'generate'
    options = {'shots_scope': shots, 'render': mode == 'full'} if kind == 'generate' else {}
    existing = tasks.production_task(job, df, sids, kind, options)
    if existing:
        if force:
            return _submit_result("production_busy", job=job, msg="原生产任务尚未结束，不能强制重抽；请先停止原任务")
        if existing.get('status') in ('queued', 'running') and not tasks.is_active(existing['id']):
            if kind == 'generate':
                existing = tasks.start_generate(job, df, render=mode == 'full', tts=True, shots=shots,
                    session_ids=sids, reuse_tid=existing['id'], execution_id=ctx['fsb'].id, borrowed=True)
            else:
                existing = tasks.start_render(job, df, session_ids=sids, reuse_tid=existing['id'],
                    execution_id=ctx['fsb'].id, borrowed=True)
        _fire_task(existing)
        _say('[submit] 沿用原生产任务，继续等待；不会重复下单或启动另一条渲染链。\n')
        return _wait_chain(ctx, job, existing['id'] if kind == 'generate' else None,
                           existing['id'] if kind == 'render' else None, _say, df=df)

    if mode == "render":
        # 现成素材和纯色画面没有生成记录；素材完整性由受控渲染 worker 校验。
        _say(f"[render] 直接渲染 {rel(df)}（不另行生成素材）…\n")
        rt = tasks.start_render(job, df, session_ids=sids, execution_id=ctx["fsb"].id, borrowed=True)
        _fire_task(rt)
        return _wait_chain(ctx, job, None, rt["id"], _say, df=df)

    native_page = df.suffix.lower() in (".html", ".htm")
    if native_page:
        # 原生 HTML 页面无生成段/台账（vk check 只吃 Python 分镜脚本）：直接渲染。
        _say("[native] 原生页面无生成段，跳过 check/submit 直接渲染…\n")
        rt = tasks.start_render(job, df, session_ids=sids, execution_id=ctx["fsb"].id, borrowed=True)
        _fire_task(rt)
        return _wait_chain(ctx, job, None, rt["id"], _say, df=df)
    _say(f"[check] vk check {rel(df)} …\n")
    stop_ev = ctx.get("stop")
    code, out = run_vk(["check", str(df)], timeout=300, stop_ev=stop_ev, sandbox=ctx["fsb"])
    if code == 125:
        return _submit_result("stopped", job=job, msg="用户停止：check 阶段已终止")
    if code != 0:
        return _submit_result("check_failed", output=out[-4000:],
                              msg="分镜脚本检查没通过：把 output 里「必须修改」的问题按「怎么改」改完，再重新调用本工具")
    sub = ["submit", str(df)]
    if shots:
        sub += ["--shots", ",".join(shots)]
    if images:
        sub += ["--images", ",".join(images)]
    if images_only:
        sub.append("--images-only")
    if force:
        sub.append("--force")
    scope = f"（仅 {','.join(shots)}）" if shots else ""
    _say(f"[check] 检查通过\n[submit] vk submit {scope}"
         f"{' --images-only' if images_only else ''}"
         f"{' --images ' + ','.join(images) if images else ''}"
         f"{' --force' if force else ''} …\n")
    code, out = run_vk(sub, timeout=1200, stop_ev=stop_ev, sandbox=ctx["fsb"])
    if code == 125:
        return _submit_result("stopped", job=job, output=out[-1500:],
                              msg="用户停止了提交；已提交生成的镜头都有记录，"
                                  "之后重新提交会接着跑（已生成好的镜头不会重新生成）")
    if code != 0:
        if '[force] 强制重新生成必须指定' in out or '整单重抽要显式确认' in out:
            return _submit_result("submit_blocked", job=job, output=out[-4000:],
                                  msg="vk 没有提交。重抽部分对象直接点名：shots（镜头 id）或 images（图片 name），点名即重抽；"
                                      "force=true 只在整单重抽时作确认（shots=\"all\" / images=\"all\"）。"
                                      "按 output 里的可选清单补参数后重新调用")
        return _submit_result("submit_failed", msg="提交生成失败，原因见 output", output=out[-4000:])
    gt = tasks.start_generate(job, df, render=(mode == "full"), session_ids=sids,
                              tts=True, shots=shots, execution_id=ctx["fsb"].id, borrowed=True)
    _fire_task(gt)
    tail = "生成、渲染、发布全部完成" if mode == "full" else "生成完成（不渲染）"
    _say(f"[submit] 已入队，后台任务 {gt['id']}，等待 {tail}…\n")
    # submit 的 stdout 透传给 Agent：「已有 S01（--force 重抽）」「已存在跳过」「复用」
    # 这类行只在 vk submit 的 stdout 里，Agent 靠它判断哪些镜是旧卡
    return _wait_chain(ctx, job, gt["id"], None, _say, submit_out=out, df=df)


def _wait_chain(ctx: dict, job: str, gen_tid: str | None, render_tid: str | None,
                _say, submit_out: str = "", df: Path | None = None) -> str:
    """同步等待后台任务链（生成→链式渲染 / 或纯渲染），终态后汇总交回 Agent"""
    gen_log: list[str] = []       # 本次等待期流到的生成日志行（去重，终态随 JSON 回给 Agent）
    gen_ev_after = 0              # generate 任务 events 游标（逐行转发，不重复发）

    def _ret(obj: dict) -> str:
        if gen_log:
            obj["log"] = _agent_log_digest(gen_log)
        if submit_out and submit_out.strip():
            obj["submit_output"] = _submit_out_digest(submit_out)
        return _submit_result(obj.pop("status"), **obj)

    last_body = ""
    t0 = time.time()
    last_beat = 0.0
    deadline = t0 + _SUBMIT_WAIT_CAP_S
    while True:
        if ctx.get("stop") is not None and ctx["stop"].is_set():
            return _ret({"status": "waiting_stopped", "job": job,
                               "generate_task": gen_tid, "render_task": render_tid,
                               "msg": ("会话已超时，已结束本轮等待；后台任务的状态请以任务卡为准"
                                       if ctx.get('timed_out_ev') is not None and ctx['timed_out_ev'].is_set()
                                       else "本轮已停止；生成/渲染状态以任务卡为准")})
        # 真实生成日志逐行流给工具卡（vk 驱动轮的 [ok]/[fail]/[block]/[unblock] 等），
        # 同步收录进 gen_log，终态随 JSON 回给 Agent
        if gen_tid:
            try:
                for ev in tasks.task_events(gen_tid, after=gen_ev_after):
                    gen_ev_after += 1
                    line = str(ev.get("line") or "")
                    if not line or line.startswith(("▶ ", "↻ ", "⊘ ")):
                        continue        # 任务级启停行（「▶ 镜头生成 · Jxxx」）不进生成日志
                    gen_log.append(line)
                    _say(line + "\n")
            except Exception:  # noqa: BLE001 前端断开/事件读失败不影响等待
                pass
        g = tasks.get_task(gen_tid) if gen_tid else None
        if g and not render_tid:
            try:
                render_tid = (g.get("result") or {}).get("render_task") or render_tid
            except Exception:  # noqa: BLE001
                pass
        r = tasks.get_task(render_tid) if render_tid else None
        if (gen_tid and g is None) or (render_tid and r is None):
            return _ret({'status': 'production_interrupted', 'job': job,
                         'msg': '本机任务状态已丢失，请重新提交；已生成素材会复用，渲染可能需要重跑'})
        if g is None and r is None:
            body = "[进度] 0% 等待后台任务启动"
        elif g is not None and r is not None:
            g_stage = "生成完成" if "已转渲染" in str(g.get("stage", "")) else g.get("stage", "")
            body = (f"[进度] {max(g.get('progress', 0), r.get('progress', 0)):.0f}% "
                    f"生成 {g_stage} → 渲染 {r.get('stage', '')}")
        elif r is not None:
            body = f"[进度] {r.get('progress', 0):.0f}% {r.get('stage', '')}"
        else:
            body = f"[进度] {g.get('progress', 0):.0f}% {g.get('stage', '')}"
        now_ts_ = time.time()
        # 只在「阶段/百分比变化」或「20s 心跳」时出一行（已等待时长随心跳刷新；
        # 判重只用不带时长的 body，否则 4s 轮询每圈都出一行）
        if body != last_body or now_ts_ - last_beat > 20:
            waited = int(now_ts_ - t0)
            line = body + (f"（已等 {waited // 60} 分 {waited % 60:02d} 秒）" if waited >= 60
                           else f"（已等 {waited} 秒）")
            _say(line + "\n")
            last_body = body
            last_beat = now_ts_
        g_done = (g is None) or g.get("status") in ("done", "failed")
        r_done = bool(r) and r.get("status") in ("done", "failed")
        if g_done and (r_done or not render_tid):
            break  # 全链终态；生成终态但无链式渲染任务（异常路径）也交下方汇总
        if time.time() > deadline:
            return _ret({"status": "wait_timeout", "job": job,
                               "generate_task": gen_tid, "render_task": render_tid,
                               "msg": f"等待超过 {_SUBMIT_WAIT_CAP_S // 60} 分钟，"
                                      "后台任务仍在继续，完成后成片卡片会回传会话；"
                                      "想看生成进度可用 vk jobs"})
        time.sleep(_CHAIN_POLL_S)

    if g and g.get("status") == "failed":
        err = g.get("error") or ""
        first = next((ln for ln in err.splitlines() if ln.strip()), "")
        return _ret({"status": "failed", "job": job, "generate_task": gen_tid,
                           "error": err[:6000],
                           "msg": f"工单 {job} 生成失败：{first[:120]}"})
    if r and r.get("status") == "failed":
        err = r.get("error") or ""
        if df is not None and "── render.log" not in err:
            # 旧任务文件（升级前 800 字符截断/重启恢复的旧任务）：从 render.log
            # 重新补全 guard 报告，保证 Agent 拿到的 error 恒带真实 [ERROR] 行
            err = tasks._render_fail_detail(df, err[:1500])
        return _ret({"status": "render_failed", "job": job, "render_task": render_tid,
                           "error": err[:6000],
                           "msg": f"工单 {job} 渲染失败——error 里已有完整检查报告"
                                  f"（「必须修改」的问题和「怎么改」），按它改分镜脚本后"
                                  f"直接重新调用本工具，不必再跑 vk render status 找错"})
    if gen_tid and not render_tid:
        # 只生成（mode=generate）：汇报生成概况，何时渲染交回 Agent 决定
        detail = (g.get("result") or {}) if g else {}
        return _ret({"status": "done", "job": job, "generate_task": gen_tid,
                           "collected": detail.get("ledger", ""),
                           "msg": f"工单 {job} 生成完成（未渲染）{': ' + detail.get('ledger') if detail.get('ledger') else ''}；"
                                  "可用 vk takes 查看每个镜头的生成版本、vk pick 换用其他版本，确认后调本工具 mode=render 出片"})
    delivery = (r or {}).get("result") or {}
    master = delivery.get("master")
    msg = f"工单 {job} 渲染+发布完成"
    if master:
        msg += f"，成片：{master}。{_STOP_AFTER_RENDER}"
    return _ret({"status": "done", "job": job, "master": master,
                 "seconds": delivery.get("seconds"), "size": delivery.get("size"), "msg": msg})


_SUBMIT_WAIT_CAP_S = 5400  # 同步等待上限 90 分钟（超时后台链继续，不丢任务）
_CHAIN_POLL_S = 4.0         # 等待后台任务链的轮询间隔
_STOP_AFTER_RENDER = "成片已交付，本轮任务到此完成。用一两句话回复成片位置、时长和尺寸，然后结束。不要再调用任何工具"


_PLAN_MAX_STEPS = 12
_PLAN_TITLE_MAX = 80
_PLAN_NOTE_MAX = 120
_PLAN_EXPLANATION_MAX = 160
_PLAN_TITLE_PREFIX_RE = re.compile(
    r"^\s*(?:(?:\d+|第[一二三四五六七八九十\d]+步?)\s*[.、:：)\]]\s*|[-*•]\s+)"
)
_PLAN_STATUS_ALIASES = {
    "pending": "pending",
    "todo": "pending",
    "waiting": "pending",
    "queued": "pending",
    "not_started": "pending",
    "in_progress": "in_progress",
    "inprogress": "in_progress",
    "running": "in_progress",
    "active": "in_progress",
    "doing": "in_progress",
    "working": "in_progress",
    "current": "in_progress",
    "done": "done",
    "completed": "done",
    "complete": "done",
    "finished": "done",
    "success": "done",
    "ok": "done",
    "failed": "failed",
    "fail": "failed",
    "error": "failed",
    "err": "failed",
    "blocked": "failed",
    "skipped": "skipped",
    "skip": "skipped",
    "cancelled": "skipped",
    "canceled": "skipped",
}


def _clean_plan_text(raw, limit: int) -> str:
    if raw is None or isinstance(raw, (bool, dict, list)):
        return ""
    text = re.sub(r"\s+", " ", str(raw)).strip()
    return text[:limit] if len(text) > limit else text


def _norm_plan_status(raw) -> str:
    if not isinstance(raw, str):
        return "pending"
    key = re.sub(r"[\s\-]+", "_", raw.strip().lower())
    return _PLAN_STATUS_ALIASES.get(key, "pending")


def _validate_plan_status(raw) -> str | None:
    if not isinstance(raw, str):
        return None
    stripped = raw.strip()
    if not stripped:
        return None
    key = re.sub(r"[\s\-]+", "_", stripped.lower())
    return _PLAN_STATUS_ALIASES.get(key)


def _norm_plan_title(title: str) -> str:
    base = _PLAN_TITLE_PREFIX_RE.sub("", title.strip())
    base = re.sub(r"\s+", " ", base).strip().rstrip("。.!！?？;；:：")
    return (base or title.strip()).lower()


def _parse_plan_steps(args: dict) -> tuple[list[tuple[str, str, str, str]], str | None]:
    """原子校验并解析 update_plan 的 steps，返回 (items, error_message)。
    保留合法状态别名与 JSON 字符串容错，但不静默丢弃或降级任何无效项。"""
    if not isinstance(args, dict):
        return [], "未更新计划：参数格式无效，请传入包含 steps 数组的对象。"
    raw = args.get("steps")
    if raw is None and "plan" in args:
        raw = args.get("plan")
    for _ in range(2):
        if not isinstance(raw, str):
            break
        txt = raw.strip()
        if not txt:
            return [], (
                "未更新计划：steps 不能为空，请提供至少 1 个包含非空 title 的步骤对象"
                "（如 [{\"title\": \"调研代码\", \"status\": \"in_progress\"}]）。"
            )
        try:
            raw = json.loads(txt)
        except Exception:
            return [], "未更新计划：steps 不是合法的 JSON 数组，请检查格式后重试。"
    if isinstance(raw, dict):
        if isinstance(raw.get("steps"), list):
            raw = raw["steps"]
        elif any(k in raw for k in ("title", "step", "text", "name", "content")):
            raw = [raw]
        else:
            return [], "未更新计划：steps 对象缺少有效的步骤列表，请传入步骤数组。"
    if not isinstance(raw, list) or not raw:
        return [], (
            "未更新计划：steps 不能为空，请提供至少 1 个包含非空 title 的步骤对象"
            "（如 [{\"title\": \"调研代码\", \"status\": \"in_progress\"}]）。"
        )
    if len(raw) > _PLAN_MAX_STEPS:
        return [], (
            f"未更新计划：步骤数（{len(raw)}）超过上限（最多 {_PLAN_MAX_STEPS} 步），"
            "请合并为更宏观的阶段后重试。"
        )
    out: list[tuple[str, str, str, str]] = []
    seen_explicit_ids: set[str] = set()
    for idx, item in enumerate(raw, 1):
        if isinstance(item, str):
            stripped = item.strip()
            if stripped.startswith("{") and stripped.endswith("}"):
                try:
                    decoded = json.loads(stripped)
                except Exception:
                    return [], f"未更新计划：第 {idx} 步 JSON 解析失败，请检查格式。"
                if isinstance(decoded, dict):
                    item = decoded
                else:
                    return [], f"未更新计划：第 {idx} 步格式无效（期望步骤对象，实际为 {type(decoded).__name__}）。"
        if isinstance(item, str):
            title = _clean_plan_text(item, _PLAN_TITLE_MAX)
            if not title:
                return [], f"未更新计划：第 {idx} 步的 title 不能为空。"
            out.append(("", title, "pending", ""))
        elif isinstance(item, dict):
            title_key = next(
                (k for k in ("title", "step", "text", "name", "content")
                 if k in item and item[k] is not None and item[k] != ""),
                None,
            )
            if title_key is None:
                return [], f"未更新计划：第 {idx} 步缺少有效 title（不能为空）。"
            raw_title = item[title_key]
            if not isinstance(raw_title, str):
                return [], (
                    f"未更新计划：第 {idx} 步的 {title_key} 必须是字符串"
                    f"（实际为 {type(raw_title).__name__}）。"
                )
            title = _clean_plan_text(raw_title, _PLAN_TITLE_MAX)
            if not title:
                return [], f"未更新计划：第 {idx} 步缺少有效 title（不能为空）。"
            raw_id_val = item.get("id")
            if raw_id_val is None:
                raw_id = ""
            elif isinstance(raw_id_val, bool):
                return [], f"未更新计划：第 {idx} 步的 id 必须是字符串（实际为 bool）。"
            elif isinstance(raw_id_val, int):
                if raw_id_val <= 0:
                    return [], f"未更新计划：第 {idx} 步的 id 无效（{raw_id_val!r}）。"
                raw_id = f"s{raw_id_val}"
            elif isinstance(raw_id_val, str):
                raw_id = _clean_plan_text(raw_id_val, 32)
            else:
                return [], (
                    f"未更新计划：第 {idx} 步的 id 必须是字符串"
                    f"（实际为 {type(raw_id_val).__name__}）。"
                )
            if raw_id:
                if raw_id in seen_explicit_ids:
                    return [], (
                        f"未更新计划：第 {idx} 步的 id「{raw_id}」与前面步骤重复，"
                        "请确保每步 id 唯一或省略由服务端自动分配。"
                    )
                seen_explicit_ids.add(raw_id)
            if "status" in item:
                raw_status = item["status"]
                has_status = True
            elif "state" in item:
                raw_status = item["state"]
                has_status = True
            else:
                raw_status = None
                has_status = False
            if not has_status:
                status = "pending"
            else:
                status = _validate_plan_status(raw_status)
                if status is None:
                    return [], (
                        f"未更新计划：第 {idx} 步「{title}」的状态 {raw_status!r} 无效，"
                        "允许值：pending / in_progress / done / failed / skipped。"
                    )
            raw_note = item.get("note") if "note" in item else item.get("detail")
            if raw_note is None:
                note = ""
            elif not isinstance(raw_note, str):
                return [], (
                    f"未更新计划：第 {idx} 步的 note 必须是字符串"
                    f"（实际为 {type(raw_note).__name__}）。"
                )
            else:
                note = _clean_plan_text(raw_note, _PLAN_NOTE_MAX)
            out.append((raw_id, title, status, note))
        else:
            return [], f"未更新计划：第 {idx} 步格式无效（期望步骤对象，实际为 {type(item).__name__}）。"
    return out, None


def _new_plan_state() -> dict:
    return {
        "rev": 0,
        "next_id": 1,
        "known_ids": set(),
        "id_by_norm": {},
        "title_by_id": {},
        "last_status_by_id": {},
        "added_ids": set(),
        "started_at": {},
        "dur_ms": {},
        "steps": [],
        "explanation": "",
        "updated_at": 0.0,
    }


def _bump_plan_next_id(state: dict, sid_str: str) -> None:
    m = re.fullmatch(r"s(\d+)", sid_str)
    if m:
        num = int(m.group(1))
        if num >= state["next_id"]:
            state["next_id"] = num + 1


def _is_turn_boundary_user(ev: dict) -> bool:
    """真正开启新一轮的用户消息（引导 steering 仍属当前轮，不切断计划）。"""
    return isinstance(ev, dict) and ev.get("type") == "user" and ev.get("kind") != "steering"


def _event_plan_snapshot(ev: dict) -> dict | None:
    """从规范 plan 事件或成功的 update_plan tool(done) 回执提取计划快照。"""
    if not isinstance(ev, dict):
        return None
    t = ev.get("type")
    if t == "plan":
        return ev if isinstance(ev.get("steps"), list) and ev.get("steps") else None
    if t == "tool" and ev.get("status") == "done" and not ev.get("failed"):
        snap = ev.get("plan_snapshot")
        if (isinstance(snap, dict) and isinstance(snap.get("steps"), list)
                and snap.get("steps")):
            return snap
    return None


def _active_plan_attribution(ctx: dict | None) -> dict:
    """本轮已建立计划（rev > 0）时返回归属字段：
    - 恰好唯一 1 个 in_progress → {"plan_rev": rev, "plan_step_id": sid}
    - 0 个或 >=2 个 in_progress → {"plan_rev": rev, "plan_step_id": None}（显式落 JSON null）
    - 本轮尚未建立计划（rev == 0）→ {}
    """
    if not isinstance(ctx, dict):
        return {}
    state = ctx.get("_plan_state")
    if not isinstance(state, dict):
        return {}
    rev = state.get("rev")
    steps = state.get("steps")
    if not (isinstance(rev, int) and not isinstance(rev, bool) and rev > 0 and isinstance(steps, list)):
        return {}
    active_ids = [
        str(s.get("id")) for s in steps
        if isinstance(s, dict) and s.get("status") == "in_progress" and s.get("id")
    ]
    if len(active_ids) != 1:
        return {"plan_rev": rev, "plan_step_id": None}
    return {"plan_rev": rev, "plan_step_id": active_ids[0]}


def _init_plan_state(sid: str | None) -> dict:
    """从当前轮已落盘的 plan 事件或成功回执的 plan_snapshot 恢复状态。
    steering 引导事件不切断当前轮边界；正常新轮次在 user 之后无计划，直接返回空态。"""
    state = _new_plan_state()
    if not sid:
        return state
    try:
        events = load_events(sid)
    except Exception:  # noqa: BLE001
        return state
    last_user = max((i for i, e in enumerate(events) if _is_turn_boundary_user(e)), default=-1)
    for ev in events[last_user + 1:]:
        snap = _event_plan_snapshot(ev)
        if snap is None:
            continue
        steps = snap.get("steps")
        if not isinstance(steps, list) or not steps:
            continue
        rev = snap.get("rev")
        valid_rev = isinstance(rev, int) and not isinstance(rev, bool) and rev > 0
        if valid_rev:
            if rev <= state["rev"]:
                continue
            next_rev = rev
        else:
            next_rev = state["rev"] + 1
        ev_t = snap.get("updated_at") if isinstance(snap.get("updated_at"), (int, float)) else ev.get("ts")
        ev_ts = float(ev_t) if isinstance(ev_t, (int, float)) else now_ts()
        prev_status_by_id = {
            x["id"]: x["status"] for x in state["steps"] if isinstance(x, dict) and x.get("id")
        }
        restored: list[dict] = []
        for idx, s in enumerate(steps):
            if not isinstance(s, dict):
                continue
            title = _clean_plan_text(s.get("title"), _PLAN_TITLE_MAX)
            if not title:
                continue
            step_id = _clean_plan_text(s.get("id"), 32) or f"s{idx + 1}"
            _bump_plan_next_id(state, step_id)
            norm = _norm_plan_title(title)
            state["known_ids"].add(step_id)
            state["id_by_norm"][norm] = step_id
            state["title_by_id"][step_id] = norm
            if s.get("added") is True:
                state["added_ids"].add(step_id)
            status = _norm_plan_status(s.get("status"))
            state["last_status_by_id"][step_id] = status
            if status == "in_progress":
                if prev_status_by_id.get(step_id) != "in_progress":
                    state["started_at"][step_id] = ev_ts
                else:
                    state["started_at"].setdefault(step_id, ev_ts)
                state["dur_ms"].pop(step_id, None)
            elif status in ("pending", "skipped"):
                state["started_at"].pop(step_id, None)
                state["dur_ms"].pop(step_id, None)
            dur = s.get("dur_ms")
            if isinstance(dur, int) and not isinstance(dur, bool) and dur >= 0:
                state["dur_ms"][step_id] = dur
            entry: dict = {"id": step_id, "title": title, "status": status}
            note = _clean_plan_text(s.get("note"), _PLAN_NOTE_MAX)
            if note:
                entry["note"] = note
            if step_id in state["added_ids"]:
                entry["added"] = True
            if status in ("done", "failed") and step_id in state["dur_ms"]:
                entry["dur_ms"] = int(state["dur_ms"][step_id])
            restored.append(entry)
        if restored:
            state["rev"] = next_rev
            state["steps"] = restored
            state["explanation"] = _clean_plan_text(snap.get("explanation"), _PLAN_EXPLANATION_MAX)
            state["updated_at"] = round(ev_ts, 3)
    return state


def _plan_snapshot_from_ctx(ctx: dict | None) -> dict | None:
    if not isinstance(ctx, dict):
        return None
    state = ctx.get("_plan_state")
    if not isinstance(state, dict) or not state.get("steps"):
        return None
    snap: dict = {"rev": int(state.get("rev") or 1), "steps": list(state["steps"])}
    if state.get("explanation"):
        snap["explanation"] = str(state["explanation"])
    return snap


def _plan_has_open_steps(plan: dict | None) -> bool:
    if not isinstance(plan, dict):
        return False
    return any(
        isinstance(s, dict) and str(s.get("status") or "pending") not in ("done", "skipped")
        for s in (plan.get("steps") or [])
    )


_PLAN_TERMINAL_ASSISTANT_TEXTS = (
    "（已停止）",
    "（已暂停）",
    "（本轮工具调用已达上限，先到这里。你可以让我继续。）",
    PAUSE_TEXT,
)

_UNSET = object()


def _is_terminal_assistant_event(ev: dict) -> bool:
    if ev.get("type") != "assistant":
        return False
    if ev.get("final") or ev.get("refusal") or ev.get("stop_reason"):
        return True
    return (ev.get("text") or "").strip() in _PLAN_TERMINAL_ASSISTANT_TEXTS


def _turn_events_terminal(turn_events: list[dict]) -> bool:
    """判断本轮事件序列是否已产生终答、停止、暂停、拒答或报错。"""
    for ev in reversed(turn_events):
        t = ev.get("type")
        if t == "error":
            return True
        if t == "assistant":
            return _is_terminal_assistant_event(ev)
        if t in ("tool", "plan", "user"):
            return False
    return False


def _latest_active_plan(region_events: list[dict], previous_details: dict | None = None,
                        ctx_plan=_UNSET) -> dict | None:
    """取当前轮仍未全部完成的活跃执行计划（全完成、已终态或跨轮均返回 None）。
    ctx_plan=_UNSET 允许从历史推断；显式传入 None 表示当前明确无活跃计划，绝不回溯旧计划。"""
    if ctx_plan is not _UNSET:
        if ctx_plan is None:
            return None
        rec = C.compact_plan_record(ctx_plan)
        return rec if (rec and _plan_has_open_steps(rec)) else None

    last_user_idx = max(
        (i for i, e in enumerate(region_events) if _is_turn_boundary_user(e)),
        default=-1,
    )
    turn_events = region_events[last_user_idx + 1:]
    if _turn_events_terminal(turn_events):
        return None

    best_plan: dict | None = None
    best_rev = -1
    for ev in turn_events:
        snap = _event_plan_snapshot(ev)
        if snap is None:
            continue
        cand = C.compact_plan_record(snap)
        if not cand:
            continue
        cand_rev = cand.get("rev")
        if isinstance(cand_rev, int) and cand_rev > 0:
            if cand_rev >= best_rev:
                best_rev = cand_rev
                best_plan = cand
        elif best_rev < 0:
            best_plan = cand
    if best_plan is not None:
        return best_plan if _plan_has_open_steps(best_plan) else None

    # 仅在当前区未跨越新用户轮次且尚未终态时，沿用同轮前一次压缩保存的未完计划
    if last_user_idx == -1:
        prev_plan = C.compact_plan_record((previous_details or {}).get("latestPlan"))
        if prev_plan and _plan_has_open_steps(prev_plan):
            return prev_plan
    return None


def tool_update_plan(args: dict, ctx: dict, on_plan=None) -> str:
    """静默即时更新当前任务的宏观执行计划快照，返回极简中文确认。
    整份快照原子校验并构建通过后才提交内存态；任一项无效直接拒收且不改旧态。"""
    parsed_items, err = _parse_plan_steps(args)
    if err:
        return _ToolFailure(err)
    raw_expl = args.get("explanation") if "explanation" in args else args.get("reason")
    if raw_expl is not None and not isinstance(raw_expl, str):
        return _ToolFailure(
            f"未更新计划：explanation 必须是字符串（实际为 {type(raw_expl).__name__}）。"
        )
    explanation = _clean_plan_text(raw_expl, _PLAN_EXPLANATION_MAX)
    prev_state = ctx.get("_plan_state")
    if not isinstance(prev_state, dict):
        prev_state = _new_plan_state()

    prev_title_by_id: dict[str, str] = dict(prev_state.get("title_by_id") or {})
    prev_last_status_by_id: dict[str, str] = dict(prev_state.get("last_status_by_id") or {})
    for s in (prev_state.get("steps") or []):
        if isinstance(s, dict) and s.get("id"):
            sid_k = str(s["id"])
            if s.get("title"):
                prev_title_by_id.setdefault(sid_k, _norm_plan_title(str(s["title"])))
            if s.get("status"):
                prev_last_status_by_id.setdefault(sid_k, str(s["status"]))

    next_state = {
        "rev": int(prev_state.get("rev") or 0),
        "next_id": int(prev_state.get("next_id") or 1),
        "known_ids": set(prev_state.get("known_ids") or ()),
        "id_by_norm": dict(prev_state.get("id_by_norm") or {}),
        "title_by_id": dict(prev_title_by_id),
        "last_status_by_id": dict(prev_last_status_by_id),
        "added_ids": set(prev_state.get("added_ids") or ()),
        "started_at": dict(prev_state.get("started_at") or {}),
        "dur_ms": dict(prev_state.get("dur_ms") or {}),
        "steps": [],
        "explanation": "",
        "updated_at": float(prev_state.get("updated_at") or 0.0),
    }

    had_prev = next_state["rev"] > 0
    now_t = now_ts()
    used_ids: set[str] = set()
    norm_assigned: set[str] = set()
    prev_known: set[str] = set(next_state["known_ids"])
    prev_by_norm: dict[str, str] = dict(next_state["id_by_norm"])
    prev_status_by_id: dict[str, str] = {
        s["id"]: s["status"]
        for s in (prev_state.get("steps") or [])
        if isinstance(s, dict) and s.get("id")
    }

    def _is_reused_closed_mismatch(raw_id: str, norm: str) -> bool:
        return (
            bool(raw_id)
            and prev_last_status_by_id.get(raw_id) in ("done", "skipped")
            and bool(prev_title_by_id.get(raw_id))
            and prev_title_by_id.get(raw_id) != norm
        )

    reserved_ids: set[str] = {
        raw_id for raw_id, title, _, _ in parsed_items
        if raw_id and not _is_reused_closed_mismatch(raw_id, _norm_plan_title(title))
    }

    def _alloc_id() -> str:
        while True:
            cand = f"s{next_state['next_id']}"
            next_state["next_id"] += 1
            if cand not in next_state["known_ids"] and cand not in used_ids and cand not in reserved_ids:
                return cand

    out_steps: list[dict] = []
    for raw_id, title, status, note in parsed_items:
        norm = _norm_plan_title(title)
        carry_from: str | None = None
        reused_closed_mismatch = _is_reused_closed_mismatch(raw_id, norm)
        if raw_id and raw_id not in used_ids and not reused_closed_mismatch:
            step_id = raw_id
            _bump_plan_next_id(next_state, step_id)
            if step_id not in prev_known and norm in prev_by_norm:
                carry_from = prev_by_norm[norm]
            is_new = had_prev and (step_id not in prev_known) and (carry_from is None)
        else:
            matched = prev_by_norm.get(norm)
            if matched and matched not in used_ids:
                step_id = matched
                is_new = False
            else:
                step_id = _alloc_id()
                is_new = had_prev
        used_ids.add(step_id)

        prev_status = prev_status_by_id.get(carry_from or step_id)
        if carry_from and carry_from != step_id:
            if carry_from in next_state["started_at"] and step_id not in next_state["started_at"]:
                next_state["started_at"][step_id] = next_state["started_at"][carry_from]
            if carry_from in next_state["dur_ms"] and step_id not in next_state["dur_ms"]:
                next_state["dur_ms"][step_id] = next_state["dur_ms"][carry_from]
            if carry_from in next_state["added_ids"]:
                next_state["added_ids"].add(step_id)

        next_state["known_ids"].add(step_id)
        next_state["title_by_id"][step_id] = norm
        next_state["last_status_by_id"][step_id] = status
        if norm not in norm_assigned:
            next_state["id_by_norm"][norm] = step_id
            norm_assigned.add(norm)
        if is_new:
            next_state["added_ids"].add(step_id)

        if status == "in_progress":
            # 从非 in_progress 进入 in_progress（含重开 done/failed）时重置起点，不把停顿计入耗时
            if prev_status != "in_progress":
                next_state["started_at"][step_id] = now_t
            else:
                next_state["started_at"].setdefault(step_id, now_t)
            next_state["dur_ms"].pop(step_id, None)
        elif status in ("done", "failed"):
            if step_id not in next_state["dur_ms"] and step_id in next_state["started_at"]:
                next_state["dur_ms"][step_id] = max(
                    0, int(round((now_t - next_state["started_at"][step_id]) * 1000))
                )
        else:
            next_state["started_at"].pop(step_id, None)
            next_state["dur_ms"].pop(step_id, None)

        step_obj: dict = {"id": step_id, "title": title, "status": status}
        if note:
            step_obj["note"] = note
        if step_id in next_state["added_ids"]:
            step_obj["added"] = True
        if status in ("done", "failed") and step_id in next_state["dur_ms"]:
            step_obj["dur_ms"] = int(next_state["dur_ms"][step_id])
        out_steps.append(step_obj)

    next_state["rev"] += 1
    next_state["steps"] = out_steps
    next_state["explanation"] = explanation
    next_state["updated_at"] = round(now_t, 3)

    event_payload: dict = {
        "rev": int(next_state["rev"]),
        "steps": out_steps,
        "updated_at": float(next_state["updated_at"]),
    }
    if explanation:
        event_payload["explanation"] = explanation

    # 校验与快照构建全部通过后再提交内存态
    ctx["_plan_state"] = next_state
    if callable(on_plan):
        on_plan(event_payload)
    else:
        ctx["_pending_plan_event"] = event_payload

    total = len(out_steps)
    done_cnt = sum(1 for s in out_steps if s["status"] == "done")
    failed_cnt = sum(1 for s in out_steps if s["status"] == "failed")
    skipped_cnt = sum(1 for s in out_steps if s["status"] == "skipped")
    active_titles = [s["title"] for s in out_steps if s["status"] == "in_progress"]
    parts = [f"第 {next_state['rev']} 版", f"已完成 {done_cnt}/{total}"]
    if failed_cnt:
        parts.append(f"受阻 {failed_cnt}")
    if skipped_cnt:
        parts.append(f"跳过 {skipped_cnt}")
    if active_titles:
        shown = "、".join(active_titles[:2])
        if len(active_titles) > 2:
            shown += f" 等 {len(active_titles)} 项"
        parts.append(f"进行中：{shown}")
    all_done = (done_cnt + skipped_cnt == total) and not failed_cnt
    tail = "全部步骤已完成。" if all_done else "继续执行即可。"
    return f"计划已更新（{'，'.join(parts)}）。{tail}"


TOOLS = {
    "bash": tool_bash,
    "read": tool_read,
    "write": tool_write,
    "edit": tool_edit,
    "submit_job": tool_submit_job,
    "update_plan": tool_update_plan,
}
# bash 需要传 ctx（签名区分）；接线工具另外会在事件流回填任务卡
_CTX_SIG = {"submit_job", "bash", "write", "edit", "read", "update_plan"}


# ── 压缩（context compaction，逻辑/prompt 严格复制 pi，见 compaction.py）──────
from . import compaction as C  # noqa: E402  （放在 LLM 配置之后：llm_cfg 在模块级已就绪）


def load_events(sid: str) -> list[dict]:
    """读会话事件流（全文走文本缓存）：每轮 agent 的 pre_turn_compact 与
    build_context_history 各读一次同一文件（单会话最大 1MB），文件未变时
    第二遍零 IO。"""
    p = (session_dir(sid) or SESSIONS_DIR / sid) / "events.jsonl"
    txt = read_text_cached(p)
    if not txt:
        return []
    out = []
    for line in txt.splitlines():
        if not line.strip():
            continue
        try:
            out.append(json.loads(line))
        except Exception:  # noqa: BLE001
            pass
    return out


def gateway_cache_write(usage: dict | None) -> int:
    """缓存写（新写入 prompt cache 的输入 token）在网关上的各种写法，缺省 0。
    new-api 系网关回 `prompt_tokens_details.cache_write_tokens`，部分原生协议回
    `cache_creation_input_tokens`（新版塞在 prompt_tokens_details 里）；都认，用于成本估算。
    注意 prompt_tokens 已包含缓存读写两块，缓存写不能重复当新增输入计费。"""
    if not isinstance(usage, dict):
        return 0
    det = usage.get("prompt_tokens_details")
    det = det if isinstance(det, dict) else {}
    for value in (det.get("cache_write_tokens"), det.get("cache_creation_tokens"),
                  det.get("cache_creation_input_tokens"),
                  usage.get("cache_write_tokens"), usage.get("cache_creation_input_tokens")):
        if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
            return int(value)
    return 0


def pi_usage_from_gateway(usage: dict | None) -> dict | None:
    """网关 usage（OpenAI 格式）→ pi usage 分量（input=非缓存输入, cacheRead=缓存命中,
    cacheWrite=缓存写量, totalTokens=prompt+completion）。pi 的阈值/cache rate 算法都吃这个形状。"""
    if not usage:
        return None
    prompt = usage.get("prompt_tokens") or 0
    completion = usage.get("completion_tokens") or 0
    det = usage.get("prompt_tokens_details")
    cached = det.get("cached_tokens") if isinstance(det, dict) else None
    cached = cached or 0
    write = gateway_cache_write(usage)
    return {"input": max(0, prompt - cached - write), "output": completion,
            "cacheRead": cached, "cacheWrite": write,
            "totalTokens": usage.get("total_tokens") or prompt + completion}


def _event_batch_id(ev: dict) -> str | None:
    bid = ev.get("batch_id")
    return bid if isinstance(bid, str) and bid else None


def _is_legacy_step_start(ev: dict) -> bool:
    """无 batch_id 的历史日志里，用于识别新一轮孤儿工具步起点的步骤级元数据。"""
    return bool(
        ev.get("prompt_tokens") is not None
        or ev.get("llm_ms") is not None
        or ev.get("ttft_ms") is not None
        or ev.get("llm_ended_at") is not None
        or ev.get("thinking")
        or ev.get("responses_items")
        or ev.get("reasoning_details")
    )


def _sort_batch_tool_indices(events: list[dict], indices: list[int]) -> list[int]:
    """按持久化的 batch_order（原始模型 tool_calls 槽位）恢复同批调用顺序。"""
    def _key(pair: tuple[int, int]) -> tuple[int, int, int]:
        pos, idx = pair
        bo = events[idx].get("batch_order")
        if isinstance(bo, int) and not isinstance(bo, bool) and bo >= 0:
            return (0, bo, pos)
        return (1, pos, pos)
    return [idx for _, idx in sorted(enumerate(indices), key=_key)]


def _parse_event_items(events: list[dict]) -> list[tuple]:
    """统一批次解析器（events_to_messages / _region_to_history / _event_map_for_messages 共用）。

    输出有序项：
    - ("system", idx)
    - ("user", idx)
    - ("assistant_batch", asst_idx_or_None, first_ev_idx, sorted_tool_done_indices, meta_indices)

    保证：
    1. 同 batch_id 的 tool(done)（含重启补写回执 settled=True）归回原批次，按 batch_order 排回原始顺序；
    2. 无 batch_id 的历史旧回执不跨 system/error/running/新步元数据/settled 边界错误合并。
    """
    n = len(events)
    batch_assts: dict[str, list[int]] = {}
    batch_dones: dict[str, list[int]] = {}
    batch_runnings: dict[str, list[int]] = {}
    for idx, ev in enumerate(events):
        bid = _event_batch_id(ev)
        if bid is None:
            continue
        t = ev.get("type")
        if t == "assistant":
            batch_assts.setdefault(bid, []).append(idx)
        elif t == "tool":
            if ev.get("status") == "done":
                batch_dones.setdefault(bid, []).append(idx)
            elif ev.get("status") == "running":
                batch_runnings.setdefault(bid, []).append(idx)

    items: list[tuple] = []
    consumed: set[int] = set()
    i = 0
    while i < n:
        if i in consumed:
            i += 1
            continue
        e = events[i]
        t = e.get("type")
        if t == "system" and isinstance(e.get("sections"), dict):
            items.append(("system", i))
            consumed.add(i)
            i += 1
        elif t == "user":
            items.append(("user", i))
            consumed.add(i)
            i += 1
        elif t == "assistant":
            bid = _event_batch_id(e)
            if bid is not None:
                dones = [k for k in batch_dones.get(bid, ()) if k not in consumed]
                runnings = [k for k in batch_runnings.get(bid, ()) if k not in consumed]
                consumed.add(i)
                consumed.update(dones)
                consumed.update(runnings)
                sorted_dones = _sort_batch_tool_indices(events, dones)
                meta_indices = sorted({i, *runnings, *dones})
                items.append(("assistant_batch", i, i, sorted_dones, meta_indices))
                i += 1
            else:
                consumed.add(i)
                tool_idx: list[int] = []
                meta: list[int] = [i]
                j = i + 1
                while j < n:
                    if j in consumed:
                        j += 1
                        continue
                    ej = events[j]
                    tj = ej.get("type")
                    if tj == "tool" and ej.get("status") == "done":
                        if _event_batch_id(ej) is not None or _is_legacy_step_start(ej):
                            break
                        if ej.get("settled") and tool_idx:
                            break
                        tool_idx.append(j)
                        meta.append(j)
                        consumed.add(j)
                        j += 1
                    elif tj == "tool" and ej.get("status") == "running":
                        if _event_batch_id(ej) is not None:
                            break
                        if tool_idx and _is_legacy_step_start(ej):
                            break
                        # 若后续已有工具且下一条匹配 done 带新步元数据或 batch_id，说明是下一步起点
                        if tool_idx:
                            next_done = None
                            for k in range(j + 1, n):
                                ek = events[k]
                                tk = ek.get("type")
                                if tk == "tool" and ek.get("status") == "done":
                                    next_done = ek
                                    break
                                if tk in ("user", "assistant", "error", "system", "compaction"):
                                    break
                            if next_done is not None and (
                                _event_batch_id(next_done) is not None
                                or _is_legacy_step_start(next_done)
                                or next_done.get("settled")
                            ):
                                break
                        meta.append(j)
                        consumed.add(j)
                        j += 1
                    elif tj in ("task", "product", "delta", "plan"):
                        j += 1
                    else:
                        break
                items.append(("assistant_batch", i, i, tool_idx, meta))
                i += 1
        elif t == "tool" and e.get("status") == "running":
            bid = _event_batch_id(e)
            if bid is not None and not any(k not in consumed for k in batch_assts.get(bid, ())):
                dones = [k for k in batch_dones.get(bid, ()) if k not in consumed]
                if dones:
                    runnings = [k for k in batch_runnings.get(bid, ()) if k not in consumed]
                    consumed.update(dones)
                    consumed.update(runnings)
                    all_idx = sorted(set(dones) | set(runnings))
                    sorted_dones = _sort_batch_tool_indices(events, dones)
                    items.append(("assistant_batch", None, all_idx[0], sorted_dones, all_idx))
            i += 1
        elif t == "tool" and e.get("status") == "done":
            bid = _event_batch_id(e)
            if bid is not None:
                dones = [k for k in batch_dones.get(bid, ()) if k not in consumed]
                runnings = [k for k in batch_runnings.get(bid, ()) if k not in consumed]
                consumed.update(dones)
                consumed.update(runnings)
                all_idx = sorted(set(dones) | set(runnings))
                sorted_dones = _sort_batch_tool_indices(events, dones)
                items.append(("assistant_batch", None, all_idx[0], sorted_dones, all_idx))
                i += 1
            else:
                start = i
                while (
                    start > 0
                    and (start - 1) not in consumed
                    and events[start - 1].get("type") == "tool"
                    and events[start - 1].get("status") == "running"
                    and _event_batch_id(events[start - 1]) is None
                ):
                    start -= 1
                runnings = list(range(start, i))
                tool_idx = [i]
                consumed.add(i)
                consumed.update(runnings)
                j = i + 1
                while j < n:
                    if j in consumed:
                        j += 1
                        continue
                    ej = events[j]
                    tj = ej.get("type")
                    if tj == "tool" and ej.get("status") == "done":
                        if (
                            _event_batch_id(ej) is not None
                            or _is_legacy_step_start(ej)
                            or ej.get("settled")
                            or e.get("settled")
                        ):
                            break
                        tool_idx.append(j)
                        consumed.add(j)
                        j += 1
                    elif tj in ("task", "product", "delta", "plan"):
                        j += 1
                    else:
                        break
                all_idx = runnings + tool_idx
                items.append(("assistant_batch", None, all_idx[0], tool_idx, all_idx))
                i += 1
        else:
            i += 1
    return items


def _event_call_id(ev: dict, index: int) -> str:
    """优先复用持久化的原始 call_id（剔除网关不允许字符），缺失时回退 _hist_call_id。"""
    cid = ev.get("call_id")
    if isinstance(cid, str):
        safe = re.sub(r"[^0-9A-Za-z_-]", "", cid.strip())
        if safe:
            return safe
    return _hist_call_id(ev.get("ts"), index)


def _batch_call_ids(events: list[dict], tool_indices: list[int]) -> list[str]:
    """生成批次内唯一且保真的 tool_call_id 列表。"""
    out: list[str] = []
    seen: set[str] = set()
    for pos, ti in enumerate(tool_indices):
        base = _event_call_id(events[ti], ti)
        cid = base
        if cid in seen:
            cid = f"{base}_{pos}"
        seen.add(cid)
        out.append(cid)
    return out


def events_to_messages(events: list[dict]) -> tuple[list[dict], list[int | None]]:
    """events.jsonl → pi 格式消息列表 + 消息→事件下标映射（跨轮压缩/估算的输入）"""
    msgs: list[dict] = []
    mapping: list[int | None] = []
    for item in _parse_event_items(events):
        kind = item[0]
        if kind == "user":
            idx = item[1]
            e = events[idx]
            um: dict = {"role": "user", "content": _user_content(
                e.get("text") or "(附件)", e.get("skill_metadata") or '')}
            if e.get("kind") == "steering":
                um["_steering"] = True
                um["kind"] = "steering"
            msgs.append(um)
            mapping.append(idx)
        elif kind == "assistant_batch":
            _, asst_idx, first_ev_idx, tool_idx, meta_indices = item
            asst_ev = events[asst_idx] if asst_idx is not None else None
            blocks: list[dict] = []
            th = (asst_ev.get("thinking") if asst_ev is not None else None) or next(
                (events[mi].get("thinking") for mi in meta_indices if events[mi].get("thinking")),
                None,
            )
            if th:
                blocks.append({"type": "thinking", "thinking": th})
            if asst_ev is not None and asst_ev.get("text"):
                blocks.append({"type": "text", "text": asst_ev["text"]})
            for ti in tool_idx:
                blocks.append({"type": "toolCall", "name": events[ti].get("name") or "bash",
                               "arguments": events[ti].get("args") or {}})
            if blocks:
                usage_ev = next(
                    (events[mi] for mi in meta_indices if events[mi].get("prompt_tokens") is not None),
                    None,
                )
                # 「（已停止）」= 用户中止（pi stopReason aborted）：usage 不参与估算
                m: dict = {"role": "assistant", "content": blocks,
                           "aborted": bool(asst_ev and asst_ev.get("text") == "（已停止）")}
                # 网关 usage → pi usage（last_assistant_usage_info/should_compact 吃这个形状）
                if usage_ev is not None:
                    cached = usage_ev.get("cached_tokens") or 0
                    write = usage_ev.get("cache_write_tokens") or 0
                    m["usage"] = {"input": max(0, (usage_ev.get("prompt_tokens") or 0) - cached - write),
                                  "output": usage_ev.get("completion_tokens") or 0,
                                  "cacheRead": cached, "cacheWrite": write}
                msgs.append(m)
                mapping.append(first_ev_idx)
            for ti in tool_idx:
                msgs.append({"role": "toolResult", "content": events[ti].get("result") or ""})
                mapping.append(ti)
    return msgs, mapping


def openai_to_pi(m: dict) -> dict:
    """工作消息（OpenAI 格式）→ pi 格式（轮内压缩用；_thinking 键承载思考块）。"""
    role = m.get("role")
    if role == "user":
        c = m.get("content")
        is_steering = bool(m.get("_steering") or m.get("kind") == "steering")
        extra = {
            **({"_compaction": True} if m.get("_compaction") else {}),
            **({"_steering": True, "kind": "steering"} if is_steering else {}),
        }
        if isinstance(c, str):
            return {"role": "user", "content": c, **extra}
        blocks = []
        for b in c or []:
            if isinstance(b, dict) and b.get("type") == "text":
                blocks.append({"type": "text", "text": b.get("text") or ""})
            elif isinstance(b, dict) and b.get("type") in ("image_url", "video_url"):
                blocks.append({"type": "image"})  # 估算按 pi 的 image 块口径（4800 字符）
        return {"role": "user", "content": blocks, **extra}
    if role == "assistant":
        blocks = []
        if m.get("_thinking"):
            blocks.append({"type": "thinking", "thinking": m["_thinking"]})
        if m.get("content"):
            blocks.append({"type": "text", "text": m["content"]})
        for tc in m.get("tool_calls") or []:
            fn = tc.get("function") or {}
            try:
                args = json.loads(fn.get("arguments") or "{}")
                if not isinstance(args, dict):
                    args = {}
            except Exception:  # noqa: BLE001
                args = {}
            blocks.append({"type": "toolCall", "name": fn.get("name") or "bash",
                           "arguments": args})
        return {"role": "assistant", "content": blocks}
    if role == "tool":
        return {"role": "toolResult", "content": m.get("content") or ""}
    if role in ("system", "developer"):
        return {"role": "system", "content": m.get("content") or ""}
    return {"role": "user", "content": ""}


def _event_map_for_messages(events: list[dict], context_msgs: list[dict]) -> list[int | None]:
    """轮内压缩：工作消息（system 之后的 LLM 上下文）→ events.jsonl 事件下标映射。
    与 _parse_event_items 共用批次解析：assistant(tool_calls) 映射到批次首个事件下标，
    后续每条 role="tool" 映射到对应 tool(done) 下标，绝不重复消费导致保留区丢锚点。"""
    parsed = [it for it in _parse_event_items(events) if it[0] != "system"]
    n_items = len(parsed)
    item_i = 0

    def _item_max_ts(it: tuple) -> float:
        if it[0] == "user":
            return float(events[it[1]].get("ts") or 0)
        return max((float(events[k].get("ts") or 0) for k in it[4]), default=0.0)

    anchor_ts = None
    for m in context_msgs:
        if m.get("_ev_ts") is not None:
            anchor_ts = float(m["_ev_ts"])
            break
    if anchor_ts is not None:
        for idx in range(n_items):
            if _item_max_ts(parsed[idx]) >= anchor_ts:
                item_i = idx
                break

    mapping: list[int | None] = []
    pending_tools: list[tuple[int, dict]] = []
    for m in context_msgs:
        role = m.get("role")
        n_tc = len(m.get("tool_calls") or [])
        if role == "user":
            pending_tools = []
            if m.get("_compaction") or not isinstance(m.get("content"), str):
                mapping.append(None)
            else:
                if item_i < n_items and parsed[item_i][0] == "user":
                    mapping.append(parsed[item_i][1])
                    item_i += 1
                else:
                    mapping.append(None)
        elif role == "assistant":
            pending_tools = []
            if n_tc > 0:
                if item_i < n_items and parsed[item_i][0] == "assistant_batch":
                    _, asst_idx, first_ev_idx, tool_idx, meta_indices = parsed[item_i]
                    matched_tools = list(tool_idx)
                    if asst_idx is None and len(matched_tools) > n_tc:
                        rem = matched_tools[n_tc:]
                        matched_tools = matched_tools[:n_tc]
                        parsed[item_i] = ("assistant_batch", None, rem[0], rem, rem)
                    else:
                        item_i += 1
                        # 无 batch_id 的遗留多工具批次若因 running 被拆开，按 n_tc 补足同批工具
                        while (
                            asst_idx is None
                            and len(matched_tools) < n_tc
                            and item_i < n_items
                            and parsed[item_i][0] == "assistant_batch"
                            and parsed[item_i][1] is None
                            and matched_tools
                            and _event_batch_id(events[matched_tools[0]]) is None
                            and parsed[item_i][3]
                            and _event_batch_id(events[parsed[item_i][3][0]]) is None
                        ):
                            need = n_tc - len(matched_tools)
                            extra_tools = list(parsed[item_i][3])
                            if len(extra_tools) > need:
                                matched_tools.extend(extra_tools[:need])
                                rem = extra_tools[need:]
                                parsed[item_i] = ("assistant_batch", None, rem[0], rem, rem)
                            else:
                                matched_tools.extend(extra_tools)
                                item_i += 1
                    mapping.append(first_ev_idx)
                    pending_tools = [(ti, events[ti]) for ti in matched_tools]
                else:
                    mapping.append(None)
            else:
                while (
                    item_i < n_items
                    and parsed[item_i][0] == "assistant_batch"
                    and parsed[item_i][1] is None
                ):
                    item_i += 1
                if item_i < n_items and parsed[item_i][0] == "assistant_batch" and parsed[item_i][1] is not None:
                    mapping.append(parsed[item_i][1])
                    item_i += 1
                else:
                    mapping.append(None)
        else:  # tool
            tc_id = m.get("tool_call_id") or ""
            hit_pos = None
            if tc_id and pending_tools:
                for pos, (ti, tev) in enumerate(pending_tools):
                    if (
                        (tev.get("call_id") and tev.get("call_id") == tc_id)
                        or _event_call_id(tev, ti) == tc_id
                        or _hist_call_id(tev.get("ts"), ti) == tc_id
                    ):
                        hit_pos = pos
                        break
            if hit_pos is not None:
                ti, _ = pending_tools.pop(hit_pos)
                mapping.append(ti)
            elif pending_tools:
                ti, _ = pending_tools.pop(0)
                mapping.append(ti)
            else:
                mapping.append(None)
    return mapping


def _resolve_kept_boundary(ev_map: list[int | None], cut: int, context: list[dict],
                           events: list[dict]) -> tuple[str, float | None, float | None]:
    """解析压缩保留区边界，返回 (kept_mode, kept_from_ts, first_kept_ts)。

    明确区分三种语义：
    - "none"：压缩前无保留区（cut 位于末尾或仅剩不可映射的合成消息）；
    - "all"：当前 region 全部事件均位于保留区（first_anchor == 0 或映射兜底全保留）；
    - "anchor"：保留区从 events[first_anchor] 开始，kept_from_ts 指向其前一事件 ts。
    """
    n_context = len(context)
    if cut >= n_context:
        return "none", None, None

    first_anchor: int | None = None
    for i in range(cut, n_context):
        a = ev_map[i] if i < len(ev_map) else None
        if a is not None and 0 <= a < len(events):
            if first_anchor is None or a < first_anchor:
                first_anchor = a

    if first_anchor is not None:
        fkts = events[first_anchor].get("ts")
        if first_anchor == 0:
            kts = (float(fkts) - 1e-6) if isinstance(fkts, (int, float)) else None
            return "all", kts, (float(fkts) if isinstance(fkts, (int, float)) else None)
        prev_ts = events[first_anchor - 1].get("ts")
        if isinstance(prev_ts, (int, float)) and (not isinstance(fkts, (int, float)) or prev_ts < fkts):
            kts = float(prev_ts)
        elif isinstance(fkts, (int, float)):
            kts = float(fkts) - 1e-6
        else:
            kts = None
        return "anchor", kts, (float(fkts) if isinstance(fkts, (int, float)) else None)

    # 保留区全无锚点：若是纯合成消息（如仅媒体 user/_compaction），则无落盘保留区；
    # 若包含普通对话消息，则说明锚点缺失，兜底保留上一个已映射总结事件之后的全部事件。
    has_mappable_kept = any(
        not m.get("_compaction")
        and not (m.get("role") == "user" and not isinstance(m.get("content"), str))
        for m in context[cut:]
    )
    if not has_mappable_kept:
        return "none", None, None

    last_sum = max(
        (ev_map[i] for i in range(min(cut, len(ev_map)))
         if ev_map[i] is not None and 0 <= ev_map[i] < len(events)),
        default=None,
    )
    if last_sum is not None:
        if last_sum + 1 < len(events):
            fkts = events[last_sum + 1].get("ts")
            prev_ts = events[last_sum].get("ts")
            if isinstance(prev_ts, (int, float)) and (not isinstance(fkts, (int, float)) or prev_ts < fkts):
                kts = float(prev_ts)
            elif isinstance(fkts, (int, float)):
                kts = float(fkts) - 1e-6
            else:
                kts = None
            return "anchor", kts, (float(fkts) if isinstance(fkts, (int, float)) else None)
        return "none", None, None
    if events:
        fkts = events[0].get("ts")
        kts = (float(fkts) - 1e-6) if isinstance(fkts, (int, float)) else None
        return "all", kts, (float(fkts) if isinstance(fkts, (int, float)) else None)
    return "none", None, None


def _kept_from_ts(ev_map: list[int | None], cut: int, n_context: int,
                  events: list[dict]) -> float | None:
    """kept_from_ts = 保留区第一个事件之前的最后一个事件的 ts（pi firstKeptEntryId 的 ts 版）。"""
    dummy_ctx = [{"role": "assistant", "content": ""}] * n_context
    _, kts, _ = _resolve_kept_boundary(ev_map, cut, dummy_ctx, events)
    return kts


def _summarize_chat(prompt_text: str, max_tokens: int, model_key: str | None,
                    stop_ev: threading.Event | None) -> tuple[str, dict | None]:
    """压缩摘要的 LLM 调用：system=SUMMARIZATION_SYSTEM_PROMPT + 单条 user（pi 的
    buildSummarizationContext 同形），无工具。沿用 agent 轮同款 5/10/15s+30s×3 重试；
    stop 置位则中断（pi 的 abortController 语义）。"""
    msgs = [{"role": "system", "content": C.SUMMARIZATION_SYSTEM_PROMPT},
            {"role": "user", "content": prompt_text}]
    last_err = ""
    for attempt in range(len(_RETRY_DELAYS) + 1):
        if stop_ev is not None and stop_ev.is_set():
            raise _ModelCancelled('压缩已停止')
        try:
            text, usage = llm_chat_full(msgs, max_tokens=max_tokens, model=model_key, stop=stop_ev)
            if stop_ev is not None and stop_ev.is_set():
                raise _ModelCancelled('压缩已停止')
            if text.strip():
                return text, usage
            last_err = "模型返回为空"
        except _ModelCancelled:
            raise
        except Exception as e:  # noqa: BLE001
            last_err = f"{type(e).__name__}: {e}"
        if attempt == len(_RETRY_DELAYS):
            raise RuntimeError(f"压缩摘要调用失败：{last_err}")
        if not _retry_wait(_RETRY_DELAYS[attempt], stop_ev):
            raise InterruptedError("压缩已停止")
    raise RuntimeError("unreachable")


def run_compaction(context: list[dict], ev_map: list[int | None], region_events: list[dict],
                   model_key: str | None, stop_ev: threading.Event | None,
                   emit_compaction, *, latest_plan=_UNSET,
                   previous_compaction: dict | None = None,
                   include_active_plan: bool = False) -> dict | None:
    """执行一次 pi 压缩（自动阈值/手动共用同一路径）"""
    # 上次压缩的文件追踪与计划 details（pi：从上次 compaction.details 滚动并入）
    previous_details = (previous_compaction.get("details")
                        if isinstance(previous_compaction, dict) else None)
    if previous_details is None:
        for e in reversed(region_events):
            if e.get("type") == "compaction":
                previous_details = e.get("details")
                break
    prep = C.prepare_compaction(context, C.DEFAULT_COMPACTION_SETTINGS, previous_details)
    if not prep:
        return None
    cfg = llm_cfg(model_key)
    max_model_tokens = cfg.get("maxTokens") or 65536

    def llm_fn(prompt_text: str, max_tokens: int) -> tuple[str, dict | None]:
        return _summarize_chat(prompt_text, max_tokens, model_key, stop_ev)

    active_plan = (_latest_active_plan(region_events, previous_details, latest_plan)
                   if include_active_plan else None)
    summary, details = C.compact(prep, llm_fn, max_model_tokens, latest_plan=active_plan)
    if stop_ev is not None and stop_ev.is_set():
        raise _ModelCancelled('压缩已停止，未保存摘要')
    cut = prep["cut"]["firstKeptEntryIndex"]
    kept_mode, kept_from_ts, first_kept_ts = _resolve_kept_boundary(ev_map, cut, context, region_events)
    emit_kw: dict = {
        "summary": summary,
        "tokens_before": prep["tokensBefore"],
        "kept_from_ts": kept_from_ts,
        "kept_mode": kept_mode,
        "details": details,
        "model": cfg.get("model"),
        "summary_chars": len(summary),
    }
    if first_kept_ts is not None:
        emit_kw["first_kept_ts"] = first_kept_ts
    emit_compaction("compaction", **emit_kw)
    return {"summary": summary, "cut": cut, "tokens_before": prep["tokensBefore"],
            "usage": None, "details": details, "kept_from_ts": kept_from_ts,
            "kept_mode": kept_mode, "first_kept_ts": first_kept_ts}


def _latest_compaction_region(events: list[dict]) -> tuple[list[dict], dict | None]:
    """（最新压缩事件之后的）当前上下文区 + 最近压缩事件（或 None）。
    区 = 保留区（kept_mode / kept_from_ts / first_kept_ts 界定）+ 压缩事件之后的全部。"""
    ci = None
    for i in range(len(events) - 1, -1, -1):
        if events[i].get("type") == "compaction":
            ci = i
            break
    if ci is None:
        return events, None
    c = events[ci]
    kept_mode = c.get("kept_mode")
    kts = c.get("kept_from_ts")
    fkts = c.get("first_kept_ts")
    kept: list[dict] = []
    if kept_mode == "none":
        kept = []
    elif kept_mode == "all":
        if fkts is not None:
            for i in range(ci):
                if events[i].get("type") != "compaction" and (events[i].get("ts") or 0) >= fkts:
                    kept = [e for e in events[i:ci] if e.get("type") != "compaction"]
                    break
        else:
            kept = [e for e in events[:ci] if e.get("type") != "compaction"]
    elif kts is not None:
        # 严格 >：kept_from_ts 是被总结的最后一个事件的 ts，它本身不进保留区
        for i in range(ci):
            if events[i].get("type") != "compaction" and (events[i].get("ts") or 0) > kts:
                kept = [e for e in events[i:ci] if e.get("type") != "compaction"]
                break
    elif fkts is not None:
        for i in range(ci):
            if events[i].get("type") != "compaction" and (events[i].get("ts") or 0) >= fkts:
                kept = [e for e in events[i:ci] if e.get("type") != "compaction"]
                break
    return kept + events[ci + 1:], c


def _compaction_context(region: list[dict], previous: dict | None, *,
                        strip_plan: bool = False) -> tuple[list[dict], list[int | None]]:
    """当前 LLM 上下文的 pi 格式消息（含首条旧摘要条目，pi buildSessionContext 同构）
    + context 下标→region 事件下标映射。"""
    msgs, ev_map = events_to_messages(region)
    if previous is not None:
        raw_summary = previous.get("summary") or ""
        if strip_plan:
            raw_summary = C.strip_plan_section(raw_summary) or ""
        msgs = [{"role": "user", "_compaction": True,
                 "content": C.COMPACTION_SUMMARY_PREFIX + raw_summary
                 + C.COMPACTION_SUMMARY_SUFFIX}] + msgs
        ev_map = [None] + ev_map
    return msgs, ev_map


def _hist_call_id(ts, index: int | None = None) -> str:
    """历史事件时间戳 → 工具调用 id。落盘事件只存 float ts（带小数点），
    而部分网关要求 tool_use.id 匹配 ^[a-zA-Z0-9_-]+$ 且同轮唯一，小数点会让整轮
    请求 400（content.0.tool_use.id）；这里剔掉非法字符（保留全部数字，仍唯一）。

    事件没有 ts（脏数据）时剔完是空串，多个这样的调用会撞成重复 id——按事件下标兜一个
    稳定唯一的 id，与有 ts 的一样每轮重建结果一致。"""
    safe = re.sub(r"[^0-9A-Za-z_-]", "", "" if ts is None else str(ts))
    if safe:
        return "hist-" + safe
    return "hist-at-" + str(index) if index is not None else "hist-at-unknown"


def _system_message_of(e: dict) -> dict:
    """系统提示词事件 → 历史里的系统消息（content 用落盘正文，分段状态供下轮算差分）。"""
    return {"role": "system", "content": e.get("content") or "",
            "_sections": e.get("sections") or {},
            "_system_parts": e.get("parts") or "update",
            "_ev_ts": e.get("ts")}


def _region_to_history(region: list[dict]) -> list[dict]:
    """事件区 → 跨轮历史消息（OpenAI 格式，_send_messages 会剔掉内部键）"""
    msgs: list[dict] = []
    for item in _parse_event_items(region):
        kind = item[0]
        if kind == "system":
            msgs.append(_system_message_of(region[item[1]]))
        elif kind == "user":
            e = region[item[1]]
            um: dict = {"role": "user", "content": _user_content(
                e.get("text") or "(附件)", e.get("skill_metadata") or ''),
                "_ev_ts": e.get("ts"), "_skills_resolved": True}
            if e.get("kind") == "steering":
                um["_steering"] = True
            msgs.append(um)
        elif kind == "assistant_batch":
            _, asst_idx, first_ev_idx, tool_idx, meta_indices = item
            if asst_idx is not None:
                e = region[asst_idx]
                text = e.get("text") or ""
                th = e.get("thinking")
                # 摘要（think_channel=summary）是展示物料，不回发成 reasoning_content；
                # 老事件没有 think_channel 时按 reasoning_content 处理（当时只有这一路）
                if th and e.get("think_channel") in (None, "reasoning_content"):
                    m: dict = {"role": "assistant", "content": text,
                               "reasoning_content": th, "_ev_ts": e.get("ts")}
                else:
                    m = {"role": "assistant", "content": text, "_ev_ts": e.get("ts")}
                if e.get("responses_items"):
                    m["_responses_items"] = e["responses_items"]
                if e.get("reasoning_details"):
                    m["reasoning_details"] = e["reasoning_details"]
                    if e.get("reasoning_prefix"):
                        m["_reasoning_prefix"] = e["reasoning_prefix"]
                    if e.get("reasoning_model"):
                        m["_reasoning_model"] = e["reasoning_model"]
                for mi in meta_indices:
                    if mi == asst_idx:
                        continue
                    ej = region[mi]
                    if ej.get("responses_items") and "_responses_items" not in m:
                        m["_responses_items"] = ej["responses_items"]
            else:
                first_ev = region[first_ev_idx]
                m = {"role": "assistant", "content": "", "_ev_ts": first_ev.get("ts")}
                for mi in meta_indices:
                    ej = region[mi]
                    if ej.get("responses_items"):
                        m["_responses_items"] = ej["responses_items"]
                    if ej.get("reasoning_details"):
                        m["reasoning_details"] = ej["reasoning_details"]
                        if ej.get("reasoning_prefix"):
                            m["_reasoning_prefix"] = ej["reasoning_prefix"]
                        if ej.get("reasoning_model"):
                            m["_reasoning_model"] = ej["reasoning_model"]
                th = next((region[mi].get("thinking") for mi in meta_indices
                           if region[mi].get("thinking")
                           and region[mi].get("think_channel") in (None, "reasoning_content")),
                          None)
                if th:
                    m["reasoning_content"] = th
            cids = _batch_call_ids(region, tool_idx) if tool_idx else []
            if tool_idx:
                m["tool_calls"] = [
                    {"id": cid, "type": "function",
                     "function": {"name": region[ti].get("name") or "bash",
                                  "arguments": json.dumps(region[ti].get("args") or {},
                                                          ensure_ascii=False)}}
                    for ti, cid in zip(tool_idx, cids)]
            msgs.append(m)
            for ti, cid in zip(tool_idx, cids):
                te = region[ti]
                snapshot = te.get("plan_snapshot") or {}
                msgs.append({"role": "tool", "tool_call_id": cid,
                             "content": te.get("result") or "", "_ev_ts": te.get("ts"),
                             "_tool_failed": bool(te.get("failed")), "_tool_name": te.get("name")})
    return msgs


def build_context_history(sid: str, exclude_ts: float | set | None = None, *,
                          include_active_plan: bool | None = None) -> tuple[list[dict], str | None]:
    """组跨轮历史（pi buildContextEntries 同构，完整 messages）"""
    all_events = load_events(sid)
    excluded = (
        set() if exclude_ts is None
        else (exclude_ts if isinstance(exclude_ts, set) else {exclude_ts})
    )
    events = [e for e in all_events if e.get("ts") not in excluded] if excluded else all_events
    region, previous = _latest_compaction_region(events)
    prev = _region_to_history(region)
    if previous is None:
        return prev, None
    # 压缩把中间轮次换成了摘要：摘要之前的思考块签名绑在被替换掉的对话前缀上，
    # 回放时上游判废（网关表现为 5xx），所以这一段不再回传。
    cut = previous.get("ts")
    prev = [_drop_reasoning(m) if (_ev_ts := m.get("_ev_ts")) is None or cut is None
            or _ev_ts < cut else m for m in prev]
    raw_summary = previous.get("summary") or ""
    if include_active_plan is not None:
        allow_plan = bool(include_active_plan)
    else:
        sd = session_dir(sid)
        allow_plan = (_plan_enabled_for_group(session_group_of(sd))
                      if sd is not None else _plan_enabled_for_group("front"))
    comp_idx_all = next((idx for idx in range(len(all_events) - 1, -1, -1)
                         if all_events[idx] is previous
                         or (all_events[idx].get("type") == "compaction"
                             and all_events[idx].get("ts") == cut)), -1)
    comp_idx_ev = next((idx for idx in range(len(events) - 1, -1, -1)
                        if events[idx] is previous), -1)
    post_all = all_events[comp_idx_all + 1:] if comp_idx_all >= 0 else []
    post_ev = events[comp_idx_ev + 1:] if comp_idx_ev >= 0 else []
    has_new_turn = any(_is_turn_boundary_user(e) for e in post_all)
    if not allow_plan or has_new_turn or _turn_events_terminal(post_ev):
        raw_summary = C.strip_plan_section(raw_summary) or ""
    summary = C.COMPACTION_SUMMARY_PREFIX + raw_summary + C.COMPACTION_SUMMARY_SUFFIX
    return prev, summary


_RETRY_STOP_REASONS = ("paused", "stopped", "timeout", "output_limit", "step_limit")


def retry_tail_ts(sid: str) -> set:
    """重试前要从上下文剔除的尾部事件 ts（pi _prepareRetry 同构：失败/中止/拒答/上限的尾事件）"""
    drop: set = set()
    for e in reversed(load_events(sid)):
        t = e.get("type")
        if t == "error":
            drop.add(e.get("ts"))
        elif t == "assistant" and (
            e.get("refusal") is True
            or e.get("stop_reason") in _RETRY_STOP_REASONS
            or (e.get("text") or "").strip() in (
                "（已停止）", "（已暂停）",
                "（本轮工具调用已达上限，先到这里。你可以让我继续。）",
                PAUSE_TEXT,
            )
        ):
            drop.add(e.get("ts"))
        else:
            break
    return drop


RESTART_TOOL_NOTE = (
    "[后端刚刚重启：该工具调用在重启发生时还在旧进程里执行，结果未能取回。"
    "如果这是「重启后端」类命令，重启已生效——当前进程就是新进程。"
    "请继续任务，先核实当前状态（如发一次健康检查请求），不要重复执行同一条重启命令。]")


def _tool_call_key(e: dict) -> str:
    """工具调用去重键（与前端 toolKey 同口径：name+args 稳定序列化）。"""
    return (f"{e.get('name') or ''}|{json.dumps(e.get('args') or {}, sort_keys=True, ensure_ascii=False)}")


def settle_restart_tools(sid: str) -> list[dict]:
    """给悬空的 tool running 事件补落盘合成 done（result=RESTART_TOOL_NOTE）"""
    events = load_events(sid)
    linked = None
    added: list[dict] = []
    for i, e in enumerate(events):
        if e.get("type") != "tool" or e.get("status") != "running":
            continue
        cid = e.get("call_id")
        has_cid = isinstance(cid, str) and bool(cid)
        k = _tool_call_key(e)
        dangling = not any(
            x.get("type") == "tool" and x.get("status") == "done" and (
                (has_cid and x.get("call_id") == cid and x.get("batch_id") == e.get("batch_id"))
                or ((not has_cid or not x.get("call_id")) and _tool_call_key(x) == k)
            )
            for x in events[i + 1:])
        if dangling:
            recovered = {}
            settled_ev = {"ts": now_ts(), "type": "tool",
                          "name": e.get("name") or "bash", "args": e.get("args") or {},
                          "status": "done", "result": (
                              '[后端已重启：原生产任务保留，再次调用相同 submit_job 会接续原任务，'
                              '不要修改分镜脚本或强制重新生成；若提交结果未知，先按返回信息核实再重提。]'
                              if e.get('name') == 'submit_job' else RESTART_TOOL_NOTE),
                          **({"settled": True, "failed": False} if not recovered else recovered)}
            for field in ("batch_id", "call_id", "batch_order", "plan_rev", "plan_step_id"):
                if field in e and (field == "plan_step_id" or e[field] is not None):
                    settled_ev[field] = e[field]
            added.append(settled_ev)
    if added:
        p = (session_dir(sid) or SESSIONS_DIR / sid) / "events.jsonl"
        for ev in added:
            append_jsonl(p, ev)
        print(f"[studio] 悬空工具结算：{sid} 补 {len(added)} 条合成 done（重启提示）", flush=True)
    return added


def pre_turn_compact(sid: str, model_key: str | None, emit,
                     exclude_ts: float | set | None = None, *,
                     include_active_plan: bool = False) -> bool:
    """pi _checkCompaction 的 pre-prompt 路径（发消息前检查上一条 assistant 的 usage）"""
    settings = C.DEFAULT_COMPACTION_SETTINGS
    if not settings["enabled"]:
        return False
    events = [e for e in load_events(sid)
              if exclude_ts is None or e.get("ts") not in (exclude_ts if isinstance(exclude_ts, set) else {exclude_ts})]
    region, previous = _latest_compaction_region(events)
    plan_enabled = include_active_plan and _plan_enabled_for_sid(sid)
    context, ev_map = _compaction_context(region, previous, strip_plan=not plan_enabled)
    if not any(m.get("role") != "user" or not m.get("_compaction") for m in context):
        return False  # 只有摘要没有新内容，无可压缩
    window = llm_cfg(model_key).get("contextWindow") or 262144
    # 阈值判定（pi 同款：最后有效 usage 优先，stale 则跳过；无 usage 才用纯估算）
    # 阈值 = contextWindow - 48k（C.COMPACT_RESERVE_TOKENS 常量）
    info = C.last_assistant_usage_info(context)
    if info:
        usage, idx = info
        ev_i = ev_map[idx]
        usage_ts = region[ev_i].get("ts") if ev_i is not None and ev_i < len(region) else None
        if previous is not None and usage_ts is not None and usage_ts <= (previous.get("ts") or 0):
            return False  # stale usage：pi 直接 return false（不压缩）
        context_tokens = C.calculate_context_tokens(usage)
    else:
        context_tokens = C.estimate_context_tokens(context)["tokens"]
    if not C.should_compact(context_tokens, window, settings):
        return False
    res = run_compaction(context, ev_map, region, model_key, None, emit,
                         previous_compaction=previous,
                         include_active_plan=plan_enabled)
    return res is not None


def compact_session(sid: str, model_key: str | None, emit, *, focus: str = "") -> dict:
    """手动压缩（前端「压缩上下文」按钮 / pi 的 /compact）：不查阈值，直接压。
    会话无上下文可总结时返回 {ok:False, reason}。"""
    events = load_events(sid)
    region, previous = _latest_compaction_region(events)
    plan_enabled = _plan_enabled_for_sid(sid)
    context, ev_map = _compaction_context(region, previous, strip_plan=not plan_enabled)
    if len(context) <= (1 if previous is not None else 0):
        return {"ok": False, "reason": "没有可总结的上下文（压缩后太短了，再聊几句再压）"}
    res = run_compaction(context, ev_map, region, model_key, None, emit,
                         previous_compaction=previous,
                         include_active_plan=plan_enabled)
    if not res:
        return {"ok": False, "reason": "可总结内容为空（最近对话都在 20k 保留窗口内）"}
    return {"ok": True, "tokens_before": res["tokens_before"],
            "summary_chars": len(res["summary"]), "kept_from_ts": res["kept_from_ts"]}


def _fn(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties,
                       "required": required}}}


_EDIT_ITEM = {
    "type": "object",
    "properties": {
        "oldText": {"type": "string",
                    "description": "Exact text for one targeted replacement. It must be unique "
                                   "in the original file and must not overlap with any other "
                                   "edits[].oldText in the same call."},
        "newText": {"type": "string",
                    "description": "Replacement text for this targeted edit."},
    },
    "required": ["oldText", "newText"],
}

_PLAN_STEP_ITEM = {
    "type": "object",
    "properties": {
        "id": {"type": "string",
               "description": "可选稳定步骤编号（如 s1、s2）；省略时服务端按标题自动复用或分配"},
        "title": {"type": "string",
                  "description": "简短中文动宾短语描述该宏观阶段（≤80字）"},
        "status": {"type": "string",
                   "enum": ["pending", "in_progress", "done", "failed", "skipped"],
                   "description": "步骤状态：pending 待办 / in_progress 进行中 / done 已完成 / failed 受阻 / skipped 跳过"},
        "note": {"type": "string",
                 "description": "可选简短说明（≤120字，如关键发现、受阻原因或补充备注）"},
    },
    "required": ["title", "status"],
}

TOOL_SCHEMAS = [
    _fn("read",
        "Read the contents of a file. Supports text files, images (jpg, png, gif, webp, bmp), "
        "and videos (mp4, mov, webm, mkv, avi). Images and videos are sent as attachments for "
        "you to see directly (videos are silent; use ASR for spoken text). For text files, "
        "output is truncated to 2000 lines or 50KB (whichever is hit first). Use offset/limit "
        "for large files. When you need the full file, continue with offset until complete.",
        {"path": {"type": "string",
                  "description": "Path to the file to read (relative or absolute)"},
         "offset": {"type": "number",
                    "description": "Line number to start reading from (1-indexed)"},
         "limit": {"type": "number",
                   "description": "Maximum number of lines to read"}},
        ["path"]),
    _fn("bash",
        "Execute a bash command in the current working directory. Returns stdout and stderr. "
        "Output is truncated to last 2000 lines or 50KB (whichever is hit first). If "
        "truncated, full output is saved to a temp file. Optionally provide a timeout in "
        "seconds. File-scan commands (find/du/rg/fd/tree/grep -r/ls -R) are capped.",
        {"description": {"type": "string",
                         "description": "中文短语解释，向非技术背景用户展示"},
         "command": {"type": "string", "description": "Shell command to execute"},
         "timeout": {"type": "number",
                     "description": "Timeout in seconds (optional, no default timeout)"}},
        ["description", "command"]),
    _fn("edit",
        "Edit a single file using exact text replacement. Every edits[].oldText must match a "
        "unique, non-overlapping region of the original file. If two changes affect the same "
        "block or nearby lines, merge them into one edit instead of emitting overlapping "
        "edits. Do not include large unchanged regions just to connect distant changes.",
        {"path": {"type": "string",
                  "description": "Path to the file to edit (relative or absolute)"},
         "edits": {"type": "array", "items": _EDIT_ITEM,
                   "description": "One or more targeted replacements. Each edit is matched "
                                  "against the original file, not incrementally. Do not include "
                                  "overlapping or nested edits. If two changes touch the same "
                                  "block or nearby lines, merge them into one edit instead."}},
        ["path", "edits"]),
    _fn("write",
        "Write content to a file. Creates the file if it doesn't exist, overwrites if it "
        "does. Automatically creates parent directories. For SKILL.md, the YAML frontmatter "
        "name must exactly match the immediate parent directory name.",
        {"path": {"type": "string",
                  "description": "Path to the file to write (relative or absolute)"},
         "content": {"type": "string", "description": "Content to write to the file"}},
        ["path", "content"]),
    _fn("submit_job",
        "提交分镜脚本（.py）或原生 HTML 页面到生产链（mode 三选一，同步等待全链完成才返回，进度实时回传工具卡）。"
        "data_file 支持分镜脚本 .py 或原生 HTML 页面（index.html；页面无生成段，"
        "mode=full/generate 自动转渲染，mode=render 不需要生成记录）。"
        "注意：分镜脚本是工单里的渲染输入文件，不是右侧节点画布；节点画布上的节点用 canvas_* 工具处理。"
        "mode=full（默认）：检查分镜脚本 → 提交生成 → 等生成完成 → 渲染 → 发布，一次跑完；"
        "mode=generate：只生成不渲染，完成后可用 vk takes 查看生成版本、vk pick 换用其他版本；"
        "mode=render：不另行生成素材，直接渲染分镜脚本（现成 source、纯色或已生成素材均可，无需生成记录；内置检查照常执行）。"
        "检查不通过会原样返回检查报告，按报告改文件后重新调用即可。"
        "失败时 error 字段已含完整报错（渲染失败含 render.log 里的检查报告：「必须修改」的问题和「怎么改」），"
        "照 error 修文件重调即可，不必再跑 vk render status / cat render.log 二次找错。",
        {"data_file": {"type": "string",
                       "description": "分镜脚本仓库根相对路径，如 production/jobs/J210/j210.py。"
                                      "分镜脚本放仓库内任意目录都可提交（job=所在目录名）；"
                                      "工单浮卡/工单页对 production/jobs/ 下的工单可用（平铺根或其分组"
                                      "子目录），新工单建议放 "
                                      "production/jobs/<工单号>/<工单号>.py"},
         "job": {"type": "string",
                 "description": "可选：传工单目录（如 production/jobs/J210/）或工单号（如 J210）"
                                "代替 data_file，自动找目录里的 j*.py / vk-*.py（取 mtime 新的）；"
                                "也可直接传分镜脚本路径，与 data_file 等价"},
         "mode": {"type": "string", "enum": ["full", "generate", "render"],
                  "description": "full=生成+渲染全链（默认）；generate=只生成不渲染；render=只渲染已生成好的工单"},
         "shots": {"type": "string",
                   "description": "逗号分隔镜头 id（可选，如 \"S07\" 或 \"S02,S03,S06\"）——只重新生成这些镜头，其余镜头沿用已生成的结果。改了部分镜头的台词/画面后务必传它，避免全部重新生成浪费额度"},
         "images_only": {"type": "boolean",
                         "description": "true=只补图（定妆/场景/分镜图）不抽视频段（可选）"},
         "images": {"type": "string",
                    "description": "逗号分隔图片 name（可选，如 \"STREET\" 或 \"STREET,PROD\"）——只重抽这些图片；"
                                   "点名即重抽（提示词没改也换一版）"},
         "force": {"type": "boolean", "default": False,
                   "description": "默认 false：重抽部分对象直接用 shots/images 点名（点名即重抽），改了分镜脚本内容也会自动重抽受影响对象。"
                                  "仅当整单都要重抽（shots=\"all\" / images=\"all\"）时传 true 作确认；"
                                  "不带范围的 force=true 会被 vk 拦下并返回可选清单"},
         },
        []),   # data_file / job 二选一（job 为宽容别名），不设 required——缺参时由工具回显「收到的参数」引导
    _fn("update_plan",
        "记录并更新多步骤任务的执行计划（每次传入完整最新步骤列表）。"
        "复杂/多阶段任务开工时调用，单步或纯信息问答跳过；"
        "开始某步前标为 in_progress，彻底完成且无未解决报错时才标 done。",
        {"steps": {"type": "array", "items": _PLAN_STEP_ITEM,
                   "description": "完整步骤列表（建议 3–7 步，最多 12 步）"},
         "explanation": {"type": "string",
                         "description": "可选：本次调整、增补或重排计划的原因说明（≤160字）"}},
        ["steps"]),
]


def _tool_schema_name(schema: dict) -> str:
    fn = schema.get("function") if isinstance(schema, dict) else None
    return str(fn.get("name") or "") if isinstance(fn, dict) else ""


def _tools_for_group(group: str | None) -> list[dict]:
    """按会话分组返回下发给模型的工具 schema 列表。"""
    enable_plan = _plan_enabled_for_group(group)
    return [
        t for t in TOOL_SCHEMAS
        if _tool_schema_name(t) != "update_plan" or enable_plan
    ]

STEERING_MODE = "one-at-a-time"
FOLLOWUP_MODE = "one-at-a-time"


def drain_queue(q: dict, lock, kind: str, *, batch: bool = False) -> list[str]:
    """按模式出队（pi PendingMessageQueue.drain 同构）：one-at-a-time 出 1 条、
    all 全出。q = {"steering": […], "followUp": […]}（app._QUEUES[sid]），
    lock = app._QUEUES_LOCK（入队线程与本线程共一把锁）。"""
    mode = STEERING_MODE if kind == "steering" else FOLLOWUP_MODE
    with lock:
        lst = q.get(kind)
        if not lst:
            return []
        if batch or mode == "all":
            out = lst[:]
            lst.clear()
        else:
            out = [lst.pop(0)]
    return out


THINK_OPEN = "<" + "think" + ">"  # 兼容 content 内嵌思考标签的模型
THINK_CLOSE = "<" + "/" + "think" + ">"


def _split_think(c: str) -> tuple[str, str]:
    """把 content 里的  think 标签剥离 → (thinking, 正文)。未闭合时全部算 thinking。"""
    if THINK_OPEN not in c:
        return "", c
    pre, rest = c.split(THINK_OPEN, 1)
    if THINK_CLOSE in rest:
        th, post = rest.split(THINK_CLOSE, 1)
        return th, pre + post
    return rest, pre


def _args_complete(raw) -> bool:
    """工具参数是否已收全：空串按无参调用处理，只有能解析成对象的才算完整。"""
    if isinstance(raw, dict):
        return True
    if not raw:
        return True
    try:
        return isinstance(json.loads(raw), dict)
    except ValueError:
        return False


def _collapse_full_repeats(text: str) -> str:
    """LLM 重复回环防护（模型瞬时回环故障：同一句话连出多遍落盘进历史，"""
    t = text.strip()
    if len(t) < 16:
        return text
    n = 2
    while n * 8 <= len(t):
        if len(t) % n == 0:
            cand = t[:len(t) // n]
            if cand * n == t:
                return cand if cand.strip() else text
        n += 1
    lines = t.split("\n")
    if len(lines) >= 2 and len(lines[0]) >= 8 and all(l == lines[0] for l in lines):
        return lines[0]
    return text


# 前缀指纹 → 已知回放会被上游拒绝（400 Invalid `signature`），本进程内不再发块
_REPLAY_BAD_PREFIX: set[str] = set()


def _prefix_fingerprint(system: str, tools: list[dict] | None) -> str:
    """思考块的有效前缀：部分推理服务只在 system/tools/该块之前的会话都没变时才认它。
    这里对 system + tools 取指纹；会话增量天然是追加的，压缩/改提示词会变前缀。"""
    blob = (system or "") + "\x00" + json.dumps(tools or [], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def stamp_system_fps(messages: list[dict], tools: list[dict] | None) -> str:
    """给每条消息打「此刻系统提示词前缀」的指纹，返回最后一条消息之后的指纹。

    系统提示词改成「首条全量 + 后续分段补丁」以后，同一段历史里也可能有多条系统消息；
    一条思考块只要求**它之前**的系统消息不变，所以指纹逐条累计，而不是全局一个值。
    只有一条首条 system 时，结果与改造前逐字一致（sha256(system + tools)）。"""
    parts: list[str] = []
    fp = _prefix_fingerprint("", tools)
    for m in messages:
        if m.get("role") in ("system", "developer"):
            parts.append(m.get("content") or "")
            fp = _prefix_fingerprint("\x00".join(parts), tools)
        m["_sys_fp"] = fp
    return fp


def fold_system_sections(messages: list[dict]) -> tuple[dict, bool]:
    """历史里已有的系统消息 → (当前分段状态, 是否已有基线)。
    `_system_parts == "full"` 的消息重置基线（会话首轮 / 压缩后的检查点）。"""
    state: dict = {}
    seen = False
    for m in messages:
        if m.get("role") not in ("system", "developer"):
            continue
        secs = m.get("_sections")
        if not isinstance(secs, dict):
            continue
        reset = not seen or m.get("_system_parts") == "full"
        state = merge_system_sections({} if reset else state, secs)
        seen = True
    return state, seen


def prepare_system_messages(history: list[dict], sections: dict, *,
                            mid_convo: bool, tools: list[dict] | None
                            ) -> tuple[list[dict], str, dict | None]:
    """把本轮的系统提示词拼进上下文（pi _prepareRun + resolveTranscript 同构）。

    返回 (messages, 前缀指纹, 要落盘的系统事件|None)。分段没变时既不落事件也不发新消息；
    变了只发差异段。mid_convo=False（模型只认首条 system）时折叠成首条，与改造前逐字一致。"""
    prev, seen = fold_system_sections(history)
    patch = diff_system_sections(prev, sections) if seen else dict(sections)
    merged = merge_system_sections(prev, patch)
    event: dict | None = None
    if patch:
        parts = "update" if seen else "full"
        # 落盘正文随发送形态：折叠路径放整篇（下次续聊直接用），追加路径只放差异段
        event = {"parts": parts, "sections": patch,
                 "content": render_system_prompt(merged) if (parts == "full" or not mid_convo)
                 else render_system_update(patch)}
    if mid_convo:
        out = list(history)
        if event:
            msg = {"role": "system", "content": event["content"],
                   "_sections": event["sections"], "_system_parts": event["parts"]}
            if event["parts"] == "full":
                out.insert(0, msg)   # 老会话续聊：历史里还没有系统消息，首条全量放最前
            else:
                out.append(msg)      # 分段补丁追加在最后（只影响之后的回复）
        return out, stamp_system_fps(out, tools), event
    out = [{"role": "system", "content": render_system_prompt(merged),
            "_sections": merged, "_system_parts": "full"}] + [
        m for m in history if m.get("role") not in ("system", "developer")]
    return out, stamp_system_fps(out, tools), event


def _drop_reasoning(m: dict) -> dict:
    """剔掉加密思考块（reasoning_details、Responses 的 reasoning item）。
    签名/密文绑在对话前缀上，前缀被压缩改写后回放只会让上游判废。"""
    return {k: v for k, v in m.items() if k not in (
        "reasoning_details", "_reasoning_prefix", "_reasoning_model", "_responses_items")}


def _replayable(m: dict, model: str, prefix_fp: str | None) -> dict:
    """同模型、且（给了指纹时）前缀一致才原样回传加密思考块，否则剔掉。
    消息自带的 `_sys_fp`（它之前的系统消息指纹）优先于本轮整体指纹；
    密文本身被改写/截断时也剔除（见 _blob_intact）。"""
    keep = m.get("_reasoning_model") == model
    fp = m.get("_sys_fp") or prefix_fp
    if keep and fp is not None:
        keep = m.get("_reasoning_prefix") == fp and fp not in _REPLAY_BAD_PREFIX
    if keep and not _details_ok(m.get("reasoning_details")):
        keep = False
    if keep:
        return m
    return {k: v for k, v in m.items() if k != "reasoning_details"}


def _details_kw(details: list[dict] | None, model: str | None,
                prefix_fp: str | None = None) -> dict:
    """assistant 消息上的加密思考块 + 签发模型（切模型时据此判断还能不能回传）。"""
    if not details:
        return {}
    kw = {"reasoning_details": details, "_reasoning_model": llm_cfg(model)["model"]}
    if prefix_fp:
        kw["_reasoning_prefix"] = prefix_fp
    return kw


def _details_event_kw(details: list[dict] | None, model: str | None,
                      prefix_fp: str | None = None) -> dict:
    """落事件时带上签发模型（历史重建靠它决定能不能继续回传）。"""
    if not details:
        return {}
    kw = {"reasoning_details": details, "reasoning_model": llm_cfg(model)["model"]}
    if prefix_fp:
        kw["reasoning_prefix"] = prefix_fp
    return kw


def _merge_reasoning_details(acc: list[dict], frag: list) -> None:
    """合并流式加密思考增量到 acc：按 (format, index) 就地覆盖，新块追加。
    网关可能每帧送整段也可能分开送，按块覆盖两种都会收敛到完整集合（顺序不变）。"""
    for item in frag or []:
        if not isinstance(item, dict):
            continue
        key = (item.get("format"), item.get("index"))
        for i, old in enumerate(acc):
            if (old.get("format"), old.get("index")) == key:
                acc[i] = item
                break
        else:
            acc.append(item)


def _send_messages(messages: list[dict]) -> list[dict]:
    """发给网关前剔掉内部键（_thinking=轮内思考缓存，_think_channel=思考通道，
    _sections/_system_parts=系统提示词分段状态；_sys_fp 留给 _replayable 用）。"""
    out = []
    for index, m in enumerate(messages):
        n = {k: v for k, v in m.items()
             if k not in ("_thinking", "_think_channel", "_compaction", "_ev_ts",
                          "_skills_resolved", "_sections", "_system_parts",
                          "_steering", "_batch_id", "_media_attachment")}
        th = m.get("_thinking")
        if th and m.get("role") == "assistant" and m.get("_think_channel") == "reasoning_content":
            n["reasoning_content"] = th
        out.append(n)
    return out


# 纯工具调用轮（模型直接调工具、没写字）的 content 占位：缺失/null/空串在部分网关
# （KIE 的 -openai 渠道）会整轮判成「Message content is blank」拒掉。
# 只在网关真报这个错时才补（见 llm_chat_stream 的兜底重发）：平时把它塞进历史，
# 模型会照着复读，反而多出一条「正文只有零宽空格」的助手消息。
_TOOL_CALL_ONLY = "\u200b"
# 零宽字符：只出现在占位/排版里，不是正文（老会话历史、模型复读都可能带出来）。
_INVISIBLE = str.maketrans("", "", "\u200b\u200c\u200d\u2060\ufeff")


def _strip_invisible(s: str) -> str:
    """去掉零宽占位字符，保留其余正文原样。"""
    if not s or not any(c in s for c in "\u200b\u200c\u200d\u2060\ufeff"):
        return s or ""
    return s.translate(_INVISIBLE)


def _fill_blank_content(messages: list[dict]) -> list[dict]:
    """给「只有工具调用、没有正文」的 assistant 轮补零宽占位（部分网关拒空 content）。

    只在上游真报 blank 错时用作重发补偿，平时的历史不带占位。"""
    out = []
    for n in messages:
        if (n.get("role") == "assistant" and n.get("tool_calls")
                and isinstance(n.get("content"), str) and not n["content"].strip()):
            n = {**n, "content": _TOOL_CALL_ONLY}
        out.append(n)
    return out


def _chat_messages(messages: list[dict]) -> list[dict]:
    """chat/completions 请求体：再剔掉 Responses 专属的 reasoning item（它只能在 /responses 回放）
    与消息内部键。空正文的纯工具调用轮不补占位（按需补见 llm_chat_stream 兜底）；
    老会话历史里残留的零宽占位也在这里清掉，不再教模型复读。"""
    out = [{k: v for k, v in m.items()
            if k not in ("_responses_items", "_sections", "_system_parts", "_sys_fp")}
           for m in messages]
    for n in out:
        if (n.get("role") == "assistant" and n.get("tool_calls")
                and isinstance(n.get("content"), str) and not _strip_invisible(n["content"]).strip()):
            n["content"] = ""
    return out


class StepResult(NamedTuple):
    """一步 LLM 产出：_stream_step 的返回契约，run_agent 按字段取用。

    新增字段追加到末尾并带默认值，替身（测试里的假 _stream_step）不必逐个跟着改。
    """
    content: str
    thinking: str
    calls: list[dict]
    usage: dict | None
    stopped: bool
    timing: dict
    think_channel: str | None
    resp_items: list[dict] | None = None   # /responses 的加密 reasoning item（下轮回放）
    resp_details: list[dict] | None = None  # 网关加密思考块 reasoning_details（下轮原样回传）
    finish_reason: str | None = None
    refusal_text: str = ""


def _agent_output_limit(model: str | None) -> int | None:
    # 未配置上限时不发参数，由模型服务按剩余上下文决定。
    return llm_cfg(model).get("maxTokens")


def _canonical_share_paths(text: str) -> str:
    """保留模型输出中的路径。"""
    return text


class _ThinkTagStream:
    """增量解析首对 think 标签；已流出的闭标签前缀不回撤。"""

    def __init__(self) -> None:
        self.started = False
        self.closed = False
        self.tail = ""

    @staticmethod
    def _tag_tail(text: str, tag: str) -> str:
        for size in range(min(len(text), len(tag) - 1), 0, -1):
            if text.endswith(tag[:size]):
                return text[-size:]
        return ""

    def feed(self, text: str) -> str:
        if self.closed:
            return ""
        data = self.tail + text if self.tail else text
        emitted_prefix = len(self.tail) if self.started else 0
        if not self.started:
            opening = data.find(THINK_OPEN)
            if opening < 0:
                self.tail = self._tag_tail(data, THINK_OPEN)
                return ""
            self.started = True
            data = data[opening + len(THINK_OPEN):]
        closing = data.find(THINK_CLOSE)
        if closing >= 0:
            self.closed = True
            self.tail = ""
            return data[emitted_prefix:closing] if closing > emitted_prefix else ""
        self.tail = self._tag_tail(data, THINK_CLOSE)
        return data[emitted_prefix:]


def _fragment_tail(parts: list[str], size: int) -> str:
    """只读取末尾所需片段，开销与返回的 delta 大小成正比。"""
    if size <= 0:
        return ""
    tail: list[str] = []
    for part in reversed(parts):
        if len(part) >= size:
            tail.append(part[-size:])
            break
        tail.append(part)
        size -= len(part)
    return "".join(reversed(tail))


def _stream_step(messages: list[dict], emit, model: str | None = None,
                 stop=None, tools: list[dict] | None = None,
                 prefix_fp: str | None = None, *, deadline: float | None = None,
                 timed_out=None, on_deadline=None) -> StepResult:
    """流式跑一步 LLM：边收边 emit delta 事件（persist=False，不落盘）"""
    content_parts: list[str] = []
    rc_think_parts: list[str] = []   # reasoning_content 通道累计
    c_think_parts: list[str] = []    # content 内嵌思考的已增长片段
    think_tags = _ThinkTagStream()
    rc_think_size = c_think_size = shown_think = 0
    resp_items: list[dict] = []   # Responses API 的加密 reasoning item（下轮回放用）
    resp_details: list[dict] = []  # 加密思考块 reasoning_details（下轮原样回传）
    usage: dict | None = None  # include_usage 块：本步 token 用量（最后一块为准）
    saw_summary = False   # 思考来自网关摘要（responses reasoning.summary）而非原始 CoT
    calls: dict[int, dict] = {}   # index → {id, name, args: 片段列表}
    finish_reason: str | None = None
    refusal_parts: list[str] = []
    stopped = False
    t0 = time.monotonic()
    ttft_ms: int | None = None   # 首 token 耗时：第一个内容增量（思考/正文/工具调用）到达时点
    def expired() -> bool:
        if deadline is None or time.time() < deadline:
            return False
        _expire_deadline(stop, timed_out, on_deadline)
        return True

    request_kw = {'stop': stop}
    if deadline is not None:
        request_kw.update(deadline=deadline, timed_out=timed_out)
        if on_deadline is not None:
            request_kw['on_deadline'] = on_deadline
        remaining = deadline - time.time()
        if remaining > 0:
            request_kw["timeout"] = (min(15, remaining), min(600, remaining))
    effective_tools = TOOL_SCHEMAS if tools is None else tools
    plan_allowed = any(_tool_schema_name(t) == "update_plan" for t in effective_tools)
    stopped = (stop is not None and stop.is_set()) or expired()
    stream = None if stopped else llm_chat_stream(
        _send_messages(messages), tools=effective_tools,
        max_tokens=_agent_output_limit(model),
        model=model, prefix_fp=prefix_fp, **request_kw)
    try:
        for piece in stream or ():
            if expired() or (stop is not None and stop.is_set()):
                stopped = True
                break
            if ttft_ms is None and (piece.get("thinking") or piece.get("text") or piece.get("tool_calls")):
                ttft_ms = int((time.monotonic() - t0) * 1000)
            if piece.get("usage"):
                usage = piece["usage"]
            if piece.get("responses_items"):
                resp_items = piece["responses_items"]
            if piece.get("reasoning_details"):
                _merge_reasoning_details(resp_details, piece["reasoning_details"])
            if piece.get("finish_reason"):
                finish_reason = piece["finish_reason"]
            if piece.get("refusal_text"):
                refusal_parts.append(piece["refusal_text"])
            if piece.get("thinking"):
                rc_think_parts.append(piece["thinking"])
                rc_think_size += len(piece["thinking"])
                if piece.get("think_summary"):
                    saw_summary = True
            text_delta = piece.get("text") or ""
            if text_delta:
                content_parts.append(text_delta)
                think_delta = think_tags.feed(text_delta)
                if think_delta:
                    c_think_parts.append(think_delta)
                    c_think_size += len(think_delta)
            for frag in piece.get("tool_calls") or []:
                idx = frag.get("index") or 0
                tc = calls.setdefault(idx, {"id": "", "name": "", "args": []})
                if frag.get("id"):
                    tc["id"] = frag["id"]
                fn = frag.get("function") or {}
                if fn.get("name"):
                    tc["name"] = fn["name"]
                if fn.get("arguments"):
                    tc["args"].append(fn["arguments"])
                    # 参数 JSON 逐字进直播流（前端按工具名 + 已到达的字段边收边显），
                    # 整段收完后被解析好的 tool 事件（running/done）替换；
                    # 禁用计划态下模型幻觉吐出的 update_plan 原始参数直接静音。
                    if not (tc["name"] == "update_plan" and not plan_allowed):
                        emit("delta", persist=False, kind="tool_raw", text=fn["arguments"],
                             name=tc["name"] or None)
            think_size = rc_think_size + c_think_size
            if think_size > shown_think:
                # 混流按 reasoning_content + 内嵌思考的长度游标取后缀，不拼累计全文。
                delta_size = think_size - shown_think
                c_tail_size = min(c_think_size, delta_size)
                emit("delta", persist=False, kind="thinking",
                     text=(_fragment_tail(rc_think_parts, delta_size - c_tail_size)
                           + _fragment_tail(c_think_parts, c_tail_size)))
                shown_think = think_size
            if text_delta:
                emit("delta", persist=False, kind="text", text=text_delta)
    except _ModelCancelled:
        stopped = True
    finally:
        if stream is not None:
            stream.close()
    stopped = stopped or (stop is not None and stop.is_set()) or expired()
    ordered = [{"id": calls[i]["id"], "name": calls[i]["name"],
                "args": _canonical_share_paths("".join(calls[i]["args"]))}
               for i in sorted(calls)]
    content = _canonical_share_paths("".join(content_parts))
    rc_think = "".join(rc_think_parts)
    c_think = "".join(c_think_parts)
    timing = {"ttft_ms": ttft_ms, "llm_ms": int((time.monotonic() - t0) * 1000)}
    has_c_think = bool(c_think.strip())
    think_channel = ("content" if has_c_think else "reasoning_content" if rc_think.strip()
                     else None)
    if saw_summary and not has_c_think:
        think_channel = "summary"
    return StepResult(content, _canonical_share_paths(rc_think + c_think), ordered, usage,
                      stopped, timing, think_channel, resp_items or None, resp_details or None,
                      finish_reason, "".join(refusal_parts))


def _usage_kw(usage: dict | None, model: str | None = None) -> dict:
    """把网关 usage 块拍平成落盘事件字段；拿不到时返回空 dict（事件不带这两个字段）。
    model：本轮模型注册表 key（qwen/glm）→ 展开成实际模型 id（如 qwen3.8-27b-uncensored）
    随 assistant 事件落盘，前端在 token 用量旁展示本条回复用的是哪个模型。"""
    out: dict = {}
    if model:
        out["model"] = llm_cfg(model)["model"]
    if not usage:
        return out
    if usage.get("prompt_tokens") is not None:
        out["prompt_tokens"] = usage["prompt_tokens"]
    if usage.get("completion_tokens") is not None:
        out["completion_tokens"] = usage["completion_tokens"]
    det = usage.get("prompt_tokens_details")
    if isinstance(det, dict) and det.get("cached_tokens") is not None:
        out["cached_tokens"] = det["cached_tokens"]
    write = gateway_cache_write(usage)
    if write:
        out["cache_write_tokens"] = write
    return out


# LLM 步骤失败（调用异常 / 模型返回为空）的自动重试：最多 6 次，间隔 5/10/15s + 30s×3
_RETRY_DELAYS = (5, 10, 15, 30, 30, 30)


def _retry_wait(seconds: float, stop_ev) -> bool:
    """重试前等待：分片 sleep 期间随时响应「停止」；返回 False = 用户已停止。"""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if stop_ev is not None and stop_ev.is_set():
            return False
        time.sleep(min(0.5, max(0.0, deadline - time.monotonic())))
    return stop_ev is None or not stop_ev.is_set()


def _maybe_auto_compact(messages: list[dict], usage: dict, ctx: dict, emit, *,
                        include_active_plan: bool | None = None) -> None:
    """轮内 pi 自动压缩（阈值）：每个带 usage 的 LLM 步骤后检查（pi _checkCompaction"""
    settings = C.DEFAULT_COMPACTION_SETTINGS
    if not settings["enabled"]:
        return
    model_key = ctx.get("model")
    window = llm_cfg(model_key).get("contextWindow") or 262144
    u = pi_usage_from_gateway(usage)
    if not u or not C.should_compact(C.calculate_context_tokens(u), window, settings):
        return
    stop_ev = ctx.get("stop")
    if stop_ev is not None and stop_ev.is_set():
        return
    sid = ctx["sid"]
    if include_active_plan is None:
        fsb = ctx.get("fsb")
        include_active_plan = (_plan_enabled_for_group(getattr(fsb, "group", None))
                               if fsb is not None else False)
    try:
        events = load_events(sid)
        region, previous = _latest_compaction_region(events)
        # 工作上下文（system 之外）→ pi 格式；旧摘要消息（_compaction，已在 messages 首条）
        # 对应上次 compaction 事件，ev_map 里为 None
        context_msgs = [m for m in messages if m.get("role") not in ("system", "developer")]
        context = [openai_to_pi(m) for m in context_msgs]
        ev_map = _event_map_for_messages(region, context_msgs)
        emit("delta", persist=False, kind="compact_start", text="正在压缩上下文…")
        res = run_compaction(context, ev_map, region, model_key, stop_ev, emit,
                             latest_plan=_plan_snapshot_from_ctx(ctx) if include_active_plan else None,
                             previous_compaction=previous,
                             include_active_plan=include_active_plan)
        if not res:
            return
        # 压缩改写对话前缀后，之前签发的思考块全部失效，保留下来也不回传（见 _drop_reasoning）
        kept = [_drop_reasoning(m) for m in context_msgs[res["cut"]:]]
        # 系统消息（首条全量 + 分段补丁）原位保留，前缀与压缩前一致
        sys_msgs = [m for m in messages if m.get("role") in ("system", "developer")]
        messages[:] = sys_msgs + [C.compaction_summary_message(res["summary"])] + kept
        emit("delta", persist=False, kind="compact_done",
             text=f"上下文已压缩（摘要 {len(res['summary'])} 字，压缩前 {res['tokens_before']} tok）")
    except _ModelCancelled:
        return
    except Exception as e:  # noqa: BLE001
        print(f"[studio] 自动压缩失败 sid={sid}: {type(e).__name__}: {e}", flush=True)
        emit("delta", persist=False, kind="compact_error",
             text=f"上下文压缩失败（继续用原上下文）：{e}")


def _is_context_overflow(error: Exception) -> bool:
    response = getattr(error, "response", None)
    if response is not None and response.status_code not in (400, 413, 422):
        return False
    detail = (response.text[:4096] if response is not None else str(error)).lower()
    return any(phrase in detail for phrase in (
        "context_length_exceeded", "maximum context length", "context window exceeded",
        "prompt is too long", "input is too long for the model", "model_context_window_exceeded",
    ))


_BASH_SKIP_DIRS = {"__pycache__", "node_modules", "runs", "审核", "output"}
_BASH_SKIP_SUFFIXES = {".pyc", ".pyo", ".pyd", ".so", ".lock", ".pid"}
_BASH_SCAN_MAX_ENTRIES = 600
_BASH_SCAN_MAX_FILES = 400
_BASH_SCAN_BUDGET_S = 0.25
_BASH_FILES_LIMIT = 80
_BASH_LOW_PRI_DIRS = {
    "assets", "static", "dist", "build", "frames", "keyframes", "shots",
    "thumbs", "thumbnails", "images", "img", "fonts", "css", "js", "vendor", "lib",
}
_HTML_SUFFIXES = {".html", ".htm"}
_DOC_SUFFIXES = {".md", ".pdf", ".csv", ".tsv", ".xlsx", ".xls", ".docx", ".pptx", ".zip"}
_AV_SUFFIXES = {".mp4", ".webm", ".mov", ".mkv", ".mp3", ".wav", ".m4a", ".flac", ".ogg"}
_IMG_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"}
_CODE_SUFFIXES = {".py", ".srt", ".vtt", ".json", ".yaml", ".yml", ".sql", ".sh"}
_JOB_REF_RE = re.compile(
    r"production/jobs/(?:(api)/)?(J\d+(?:[.\-]\w+)?|vk-\d{6}-\d{4}-[0-9a-f]{4}(?:-v\d+)?)"
)
_REPO_FILE_REF_RE = re.compile(
    r"(?:production/(?:studio/sessions/[^\s\"'<>|;&()`]+/work|jobs)|samples|learning|assets|data|\.muse/skills(?:-user|-prod|-wip)?|docs)/[^\s\"'<>|;&()`]+?\.[A-Za-z0-9]{1,8}"
)


def _new_scan_budget(stop_ev=None) -> dict:
    return {
        "entries": 0,
        "max_entries": _BASH_SCAN_MAX_ENTRIES,
        "deadline": time.monotonic() + _BASH_SCAN_BUDGET_S,
        "stop": stop_ev,
        "aborted": False,
    }


def _scan_exceeded(budget: dict) -> bool:
    stop = budget.get("stop")
    if stop is not None and stop.is_set():
        return True
    if budget["entries"] >= budget["max_entries"]:
        return True
    if time.monotonic() >= budget["deadline"]:
        return True
    return False


def _scan_bash_dir(root_dir: Path, out: dict[str, tuple[int, int]], budget: dict, *,
                   is_work: bool = False, max_depth: int = 4, cap: int = _BASH_SCAN_MAX_FILES) -> None:
    """BFS 浅层扫描工作目录，受总条目配额、墙钟预算与 stop_ev 中断控制。"""
    if _scan_exceeded(budget):
        budget["aborted"] = True
        return
    try:
        if not root_dir.is_dir():
            return
    except OSError:
        return
    queue: deque[tuple[Path, int]] = deque([(root_dir, 0)])
    while queue and len(out) < cap:
        if _scan_exceeded(budget):
            budget["aborted"] = True
            return
        cur, depth = queue.popleft()
        subdirs: list[Path] = []
        try:
            with os.scandir(cur) as entries:
                for entry in entries:
                    if _scan_exceeded(budget):
                        budget["aborted"] = True
                        return
                    budget["entries"] += 1
                    name = entry.name
                    if not name or name.startswith("."):
                        continue
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            if name in _BASH_SKIP_DIRS or (is_work and name == "previews"):
                                continue
                            if depth + 1 < max_depth:
                                subdirs.append(Path(entry.path))
                            continue
                        if not entry.is_file(follow_symlinks=False):
                            continue
                        if Path(name).suffix.lower() in _BASH_SKIP_SUFFIXES:
                            continue
                        st = entry.stat(follow_symlinks=False)
                        r = rel(Path(entry.path))
                        out[r] = (st.st_mtime_ns, st.st_size)
                        if len(out) >= cap:
                            budget["aborted"] = True
                            return
                    except (OSError, ValueError):
                        continue
        except OSError:
            continue
        if subdirs:
            # 普通页面目录优先于 assets/frames 等批量子资源目录，防主 HTML 被资源配额挤掉
            subdirs.sort(key=lambda p: (p.name.lower() in _BASH_LOW_PRI_DIRS, p.name))
            queue.extend((sd, depth + 1) for sd in subdirs)


def _bash_target_dirs_and_files(sb, text: str) -> tuple[list[tuple[Path, bool]], list[Path]]:
    """提取 bash 命令涉及的会话 work 目录、绑定单号工单目录与显式仓内文件路径。"""
    dirs: list[tuple[Path, bool]] = []
    seen_dirs: set[str] = set()

    def _add_dir(d: Path | None, is_work: bool) -> None:
        if d is None:
            return
        try:
            r = rel(d)
        except (OSError, ValueError):
            return
        if r not in seen_dirs:
            seen_dirs.add(r)
            dirs.append((d, is_work))

    if sb is not None:
        _add_dir(getattr(sb, "work", None), True)
        job_path = getattr(sb, "job", None)
        if job_path is not None and (is_job_name(job_path.name) or bool(getattr(sb, "sample", ""))):
            _add_dir(job_path, False)

    job_count = 0
    for m in _JOB_REF_RE.finditer(text or ""):
        group, job = m.group(1), m.group(2)
        jd = (ROOT / "production" / "jobs" / group / job) if group else (ROOT / "production" / "jobs" / job)
        before = len(seen_dirs)
        _add_dir(jd, False)
        if len(seen_dirs) > before:
            job_count += 1
            if job_count >= 3:
                break

    files: list[Path] = []
    seen_files: set[str] = set()
    for m in _REPO_FILE_REF_RE.finditer(text or ""):
        raw_p = m.group(0).rstrip(".,;:!?")
        try:
            p = safe_relpath(raw_p)
            r = rel(p)
        except (OSError, ValueError):
            continue
        if r not in seen_files:
            seen_files.add(r)
            files.append(p)
            if len(files) >= 20:
                break
    return dirs, files


def _snapshot_bash_targets(sb, cmd: str, *,
                           stop_ev=None) -> tuple[dict[str, tuple[int, int]], set[str], set[str], bool]:
    """bash 执行前记录 work/绑定工单/引用文件的快照，受预算与停止信号控制。"""
    if stop_ev is not None and stop_ev.is_set():
        return {}, set(), set(), True
    try:
        budget = _new_scan_budget(stop_ev)
        dirs, files = _bash_target_dirs_and_files(sb, cmd)
        pre: dict[str, tuple[int, int]] = {}
        watched_dir_rels: set[str] = set()
        watched_file_rels: set[str] = set()
        for d, is_work in dirs:
            if _scan_exceeded(budget):
                budget["aborted"] = True
                break
            try:
                watched_dir_rels.add(rel(d))
            except (OSError, ValueError):
                continue
            _scan_bash_dir(d, pre, budget, is_work=is_work, max_depth=4 if is_work else 3)
        for f in files:
            if _scan_exceeded(budget):
                budget["aborted"] = True
                break
            budget["entries"] += 1
            try:
                rf = rel(f)
            except (OSError, ValueError):
                continue
            watched_file_rels.add(rf)
            if rf in pre:
                continue
            try:
                if f.is_symlink() or not f.is_file() or f.suffix.lower() in _BASH_SKIP_SUFFIXES:
                    continue
                st = f.stat(follow_symlinks=False)
                pre[rf] = (st.st_mtime_ns, st.st_size)
            except OSError:
                continue
        return pre, watched_dir_rels, watched_file_rels, bool(budget["aborted"])
    except Exception:  # noqa: BLE001
        return {}, set(), set(), True


def _bash_file_priority_key(rp: str, explicit_rels: set[str]) -> tuple[int, int, str]:
    """产物截断排序键：显式输出目标 > 主 HTML > 设计稿/顶层分镜脚本 > 文档 > 视听 > 主图 > 脚本 > 附属资源。"""
    parts = rp.lower().split("/")
    name = parts[-1]
    suffix = Path(name).suffix.lower()
    in_low_pri = any(seg in _BASH_LOW_PRI_DIRS for seg in parts[:-1])
    is_top_canvas = (
        suffix == ".py"
        and (
            (len(parts) == 4 and parts[:2] == ["production", "jobs"])
            or (len(parts) == 5 and parts[:2] == ["production", "jobs"] and parts[2] == "api")
            or (len(parts) == 4 and parts[:2] == ["samples", "canvases"])
        )
    )
    if rp in explicit_rels:
        rank = 0
    elif name in ("index.html", "index.htm") or (suffix in _HTML_SUFFIXES and not in_low_pri):
        rank = 1
    elif suffix in _HTML_SUFFIXES or name in ("design.md", "JOB.md") or is_top_canvas:
        rank = 2
    elif not in_low_pri and suffix in _DOC_SUFFIXES:
        rank = 3
    elif not in_low_pri and suffix in _AV_SUFFIXES:
        rank = 4
    elif not in_low_pri and suffix in _IMG_SUFFIXES:
        rank = 5
    elif not in_low_pri and suffix in _CODE_SUFFIXES:
        rank = 6
    else:
        rank = 7
    return (rank, len(parts) - 1, rp)


def _diff_bash_targets(sb, cmd: str, result: str,
                       pre: tuple[dict[str, tuple[int, int]], set[str], set[str], bool],
                       t_start_ns: int, *, stop_ev=None) -> tuple[list[dict[str, str]], int, bool]:
    """对比 bash 前后快照，按交付重要性排序并保留上限内的仓内产物。"""
    if stop_ev is not None and stop_ev.is_set():
        return [], 0, False
    try:
        pre_map, watched_dir_rels, watched_file_rels, pre_aborted = pre
        budget = _new_scan_budget(stop_ev)
        combined = f"{cmd}\n{(result or '')[:8000]}"
        dirs, files = _bash_target_dirs_and_files(sb, combined)
        post: dict[str, tuple[int, int]] = {}
        for d, is_work in dirs:
            if _scan_exceeded(budget):
                budget["aborted"] = True
                break
            _scan_bash_dir(d, post, budget, is_work=is_work, max_depth=4 if is_work else 3)
        post_explicit_rels: set[str] = set()
        for f in files:
            if stop_ev is not None and stop_ev.is_set():
                return [], 0, False
            if _scan_exceeded(budget):
                budget["aborted"] = True
                break
            budget["entries"] += 1
            try:
                if f.name.startswith(".") or f.is_symlink() or not f.is_file():
                    continue
                if f.suffix.lower() in _BASH_SKIP_SUFFIXES:
                    continue
                rf = rel(f)
                post_explicit_rels.add(rf)
                if rf not in post:
                    st = f.stat(follow_symlinks=False)
                    post[rf] = (st.st_mtime_ns, st.st_size)
            except (OSError, ValueError):
                continue

        if stop_ev is not None and stop_ev.is_set():
            return [], 0, False

        def _in_watched_dir(rp: str) -> bool:
            return any(rp == d or rp.startswith(d + "/") for d in watched_dir_rels)

        changed: list[dict[str, str]] = []
        for rp in sorted(post):
            mt, sz = post[rp]
            if _in_watched_dir(rp) or rp in watched_file_rels:
                if rp in pre_map:
                    if pre_map[rp] != (mt, sz):
                        op = "edit"
                    else:
                        continue
                elif not pre_aborted or mt >= t_start_ns - 500_000_000:
                    op = "write"
                else:
                    continue
            elif mt >= t_start_ns - 1_000_000_000:
                op = "write"
            else:
                continue
            changed.append({"path": rp, "op": op})

        changed.sort(key=lambda item: _bash_file_priority_key(item["path"], post_explicit_rels))
        total = len(changed)
        truncated = bool(budget["aborted"]) or total > _BASH_FILES_LIMIT
        return changed[:_BASH_FILES_LIMIT], total, truncated
    except Exception as e:  # noqa: BLE001 —— 产物追踪失败不能覆盖 bash 执行结果
        print(f"[studio] bash 产物扫描失败: {type(e).__name__}", flush=True)
        return [], 0, True


def _identity_text(fsb, model_key: str | None) -> str:
    """前台会话的身份段：登录名、个人技能目录、当前模型。

    分组会话（api/子 agent）不注入。"""
    login = str(getattr(fsb, 'skills_login', '') or '')
    if not login or getattr(fsb, 'group', 'front') != 'front':
        return ''
    cfg = llm_cfg(model_key)
    model = str(cfg.get('model') or cfg.get('label') or '')
    lines = [f'登录名：{login}',
             f'个人技能目录：.muse/skills-user/.users/{login}/（新建技能只写这里）']
    if model:
        lines.append(f'当前模型：{model}')
    return '\n'.join(lines)


def _run_agent(history: list[dict], ctx: dict, emit) -> None:
    """执行模型与工具循环，发送事件并保存回合结果。"""
    # 本会话关闭的 skill（前端「技能开关」按会话配置，随消息下发并落会话 meta.json）
    ds = ctx.get("disabled_skills")
    disabled = {str(x) for x in ds} if isinstance(ds, (list, tuple, set)) else None
    # 工单与分组取自本次执行绑定（沙箱指向的工单目录）；会话 meta 不参与执行范围判定
    _fsb = ctx["fsb"]
    skill_actor = getattr(_fsb, 'skill_scope', '')   # 成员只解析团队平铺与自己的技能
    job_tag, _g = _fsb.job_tag, _fsb.group
    _fsb.ensure_job_dir()
    ctx["fsb"] = _fsb
    from . import canvas_agent
    canvas_binding = canvas_agent.resolve_binding(ctx.get("sid") or "", _fsb)
    prompt_started = time.monotonic()
    profile = ctx.get("agent_profile") or ""
    enable_plan = not profile and _plan_enabled_for_group(_g)
    sections = _system_sections(disabled, job_tag=job_tag,
                                job_group=_g, fs_sandbox_desc=_fs_sandbox_desc(_fsb),
                                sample=_fsb.sample, identity=_identity_text(_fsb, ctx.get("model")),
                                enable_plan=enable_plan,
                                preamble_override="",
                                canvas_context=canvas_binding.system_section() if canvas_binding else "")
    tools = _tools_for_group(_g)
    if canvas_binding:
        tools = tools + canvas_agent.TOOL_SCHEMAS
    if profile:
        role = {"Explore": "只读调研，返回相关位置与发现。", "Plan": "只读分析，返回可执行的实施方案。",
                "general-purpose": "执行委派任务，汇报实际结果和证据。"}[profile]
        sections["subagent"] = ("你是当前工单的子 Agent，只有本次委派的对话上下文。"
                               f"{role}最终回复直接交还给父 Agent。")
    allowed_tools = {_tool_schema_name(tool) for tool in tools}

    def sync_task_plan(*, model_context=False):
        pass

    if enable_plan:
        if "_plan_state" not in ctx or ctx.get("_plan_state") is None:
            ctx["_plan_state"] = _init_plan_state(ctx.get("sid"))
    else:
        ctx["_plan_state"] = None
        sanitized_history = []
        for message in history:
            if message.get("_compaction") and isinstance(message.get("content"), str):
                stripped = C.strip_plan_section(message["content"])
                if stripped != message["content"]:
                    message = {**message, "content": stripped}
            sanitized_history.append(message)
        history = sanitized_history
    # 系统提示词只发差异：首轮发全量，之后哪段变了发哪段（模型不支持会话中 system 时折叠成首条）
    mid_convo = bool(llm_cfg(ctx.get("model")).get("mid_convo_system"))
    messages, prefix_fp, system_event = prepare_system_messages(
        [_resolve_message_skills(message, disabled, skill_actor) for message in history],
        sections, mid_convo=mid_convo, tools=tools)
    if system_event:
        emit("system", **system_event, **{})
    stop_ev = ctx.get("stop")  # threading.Event：前端点「停止」后置位，步骤边界生效
    model = ctx.get("model")  # 本轮模型 key（前端按消息切，一轮内固定）
    # Steer/Follow Up 由普通会话入口提供；直接调用 Agent 时可不传。
    # 交付 = 落盘 user 事件 + 注入轮内上下文。
    queues = ctx.get("queues") if isinstance(ctx.get("queues"), dict) else None
    q_lock = ctx.get("queues_lock")
    pause_ev = ctx.get("pause_ev")
    pause_text = str(ctx.get("pause_text") or "（已暂停）")
    deadline = ctx.get("deadline")
    timed_out = ctx.get("timed_out_ev")
    on_deadline = ctx.get("on_deadline")

    def _hold_text() -> str | None:
        """步骤边界的挂起检查：stop（终止）优先，其次 pause（暂停）。返回收尾文案。"""
        if deadline is not None and time.time() >= deadline and not (stop_ev is not None and stop_ev.is_set()):
            _expire_deadline(stop_ev, timed_out, on_deadline)
            return "（已停止）"
        if stop_ev is not None and stop_ev.is_set():
            return "（已停止）"
        if pause_ev is not None and pause_ev.is_set():
            return pause_text
        return None

    def _emit_hold(text: str) -> None:
        emit('assistant', text=text,
             stop_reason='paused' if pause_ev is not None and pause_ev.is_set()
             and not (stop_ev is not None and stop_ev.is_set()) else 'stopped')

    def _poll_deliver(kind: str, *, new_turn: bool = False) -> list[str]:
        """出队并交付（pi runLoop：getSteeringMessages/getFollowUpMessages + 注入）"""
        if not queues or q_lock is None:
            return []
        texts = drain_queue(queues, q_lock, kind, batch=False)
        if not texts:
            return []
        steered = kind == "steering"
        ev_extra = {"kind": "steering"} if steered else {}
        for t in texts:
            metadata = _skills.referenced_skill_metadata(t, disabled, skill_actor)
            ev = emit("user", text=t, skill_metadata=metadata, **ev_extra)
            um = {"role": "user", "content": _user_content(t, metadata),
                  "_ev_ts": ev["ts"], "_skills_resolved": True}
            if steered:
                um["_steering"] = True
            messages.append(um)
        emit("queue_update", persist=False,
             steering=list(queues.get("steering") or []),
             followUp=list(queues.get("followUp") or []))
        return texts

    startup = ctx.get('startup')
    startup_ms = None
    if startup:
        startup.phases['system_prompt'] = round((time.monotonic() - prompt_started) * 1000, 1)
        startup_ms = startup.finish()
    t_prev_end = time.monotonic()  # 上一次 LLM 流结束/回合起点：算步骤间隙（非推理开销）用
    # pi runLoop 起跑点轮询 steering（「user may have typed while waiting」：
    # 起跑前排队的引导消息先于首个 LLM 调用交付）
    _poll_deliver("steering")
    if not profile and _g == "front" and not _hold_text():
        from videokit.host_cli import first_start_guide

        guide = first_start_guide(ROOT)
        if guide:
            # Keep onboarding out of the persisted transcript and later turns.
            first = messages[0]
            messages[0] = {**first, "content": first["content"] + "\n\n" + guide}
            prefix_fp = stamp_system_fps(messages, tools)
    step = 0
    output_continuations = 0
    overflow_retried = False
    while True:
        seen_this_step: dict[str, str] = {}
        seen_native_data: dict[str, dict] = {}
        step_media: list[dict] = []
        _t = _hold_text()
        if _t:
            _emit_hold(_t)
            return
        for attempt in range(len(_RETRY_DELAYS) + 1):
            _t = _hold_text()
            if _t:
                _emit_hold(_t)
                return
            last = attempt == len(_RETRY_DELAYS)
            try:
                sync_task_plan(model_context=True)
                t_step = time.monotonic()
                if profile:
                    emit("agent_phase", name="model")
                gap_ms = int((t_step - t_prev_end) * 1000)  # 间隙：上次 LLM 流结束→本次调用前（工具执行+消息/媒体组装等非推理开销）
                budget_kw = {"deadline": deadline, "timed_out": timed_out} if deadline is not None else {}
                if deadline is not None and on_deadline is not None:
                    budget_kw['on_deadline'] = on_deadline
                res = _stream_step(messages, emit, model, stop_ev, tools=tools, prefix_fp=prefix_fp, **budget_kw)
                sync_task_plan()
                t_prev_end = time.monotonic()
                content, thinking, calls = res.content, res.thinking, res.calls
                usage, stopped, step_t = res.usage, res.stopped, res.timing
                if profile and usage:
                    totals = ctx.setdefault("_usage_totals", {"subagent_tokens": 0, "tool_uses": 0})
                    totals["subagent_tokens"] += (usage.get("prompt_tokens") or 0) + (usage.get("completion_tokens") or 0)
                    totals["tool_uses"] += len(calls)
                think_channel = res.think_channel
                resp_items, resp_details = res.resp_items, res.resp_details
                finish_reason, refusal_text = res.finish_reason, res.refusal_text
            except Exception as e:  # noqa: BLE001
                _t = _hold_text()
                if _t:
                    _emit_hold(_t)
                    return
                # 内容安全类中止（response.failed 且上游不给原因）重试只会再等一轮，只给一次快速重试
                if last or (getattr(e, "no_long_retry", False) and attempt >= 1):
                    emit("error", text=_step_error_text(e, len(step_media)))
                    return
                if not _retry_wait(_RETRY_DELAYS[attempt], stop_ev):
                    _t = _hold_text()
                    _emit_hold(_t or "（已停止）")
                    return
                emit("delta", persist=False, kind="retry",
                     text=f"LLM 调用失败（{e}）——{_RETRY_DELAYS[attempt]}s 后自动重试 {attempt + 1}/{len(_RETRY_DELAYS)}")
                continue
            step_timing = {"ttft_ms": step_t["ttft_ms"], "llm_ms": step_t["llm_ms"], "overhead_ms": gap_ms}
            if step == 0 and startup_ms is not None:
                step_timing['startup_ms'] = startup_ms
            if stopped or (stop_ev is not None and stop_ev.is_set()):
                _t = _hold_text()
                _emit_hold(_t or "（已停止）")
                return
            if finish_reason == "length":
                # 截断不等于空回复；不能重试同一轮或执行不完整的工具参数。
                partial = _split_think(content)[1].strip()
                notice = ("本次模型输出已达到长度上限，本轮已停止，未执行本次截断的工具调用。"
                          "思考、正文和工具参数共用输出预算；模型服务也可能有更低的上限。"
                          "如需继续，请发送新消息。")
                emit("assistant", text=f"{partial}\n\n{notice}" if partial else notice,
                     thinking=thinking.strip() or None, think_channel=think_channel,
                     stop_reason="output_limit", **_usage_kw(usage, model), **step_timing)
                return
            if finish_reason == "refusal":   # 模型侧拒答：重试只会重复拒答，上游说明原样透传
                emit("assistant",
                     text=_refusal_notice(llm_cfg(model).get("label") or "模型",
                                          refusal_text.strip()),
                     thinking=thinking.strip() or None, think_channel=think_channel,
                     refusal=True, final=True, **_usage_kw(usage, model), **step_timing)
                return
            if calls:
                break
            text = _strip_invisible(_collapse_full_repeats(_split_think(content)[1].strip())).strip()
            if text:
                break
            if last:
                emit("error", text=f"模型返回为空，请重试（已自动重试 {len(_RETRY_DELAYS)} 次）。")
                return
            if not _retry_wait(_RETRY_DELAYS[attempt], stop_ev):
                _t = _hold_text()
                _emit_hold(_t or "（已停止）")
                return
            emit("delta", persist=False, kind="retry",
                 text=f"模型返回为空——{_RETRY_DELAYS[attempt]}s 后自动重试 {attempt + 1}/{len(_RETRY_DELAYS)}")
        if not calls:
            final_ev = emit("assistant", text=text, thinking=thinking.strip() or None,
                            think_channel=think_channel, final=True, responses_items=resp_items,
                            **_details_event_kw(resp_details, model, prefix_fp),
                            **_usage_kw(usage, model), **step_timing)
            final_msg = {"role": "assistant", "content": text,
                         "_thinking": thinking.strip() or None,
                         "_think_channel": think_channel,
                         "_responses_items": resp_items,
                         **_details_kw(resp_details, model, prefix_fp)}
            if isinstance(final_ev, dict) and final_ev.get("ts") is not None:
                final_msg["_ev_ts"] = final_ev["ts"]
            messages.append(final_msg)
            wake_for_task = False
            if _poll_deliver("steering", new_turn=True):
                continue
            if _poll_deliver("followUp"):
                ctx["_plan_state"] = _new_plan_state() if enable_plan else None
                continue
            if wake_for_task:
                continue
            return
        # 工具调用前的正文若已流式展示过，落盘成 assistant 消息，回看不丢
        # （只有零宽占位不算正文：这一步照旧挂在首个 tool 事件上）
        pre = _strip_invisible(_collapse_full_repeats(_split_think(content)[1].strip())).strip()
        batch_id = f"b{step}_{uuid.uuid4().hex[:8]}"
        asst_ev = None
        if pre:
            asst_ev = emit("assistant", text=pre, thinking=thinking.strip() or None,
                           think_channel=think_channel, responses_items=resp_items,
                           batch_id=batch_id,
                           **_details_event_kw(resp_details, model, prefix_fp),
                           **_usage_kw(usage, model), **step_timing)
        call_specs = [
            (orig_idx, c, c["name"] or "bash", c["id"] or f"call_{step}_{orig_idx}")
            for orig_idx, c in enumerate(calls)
        ]
        asst_msg = {"role": "assistant", "content": _strip_invisible(_collapse_full_repeats(content or "")),
                    "_thinking": thinking.strip() or None,  # 轮内压缩的思考块来源（_send_messages 按 _think_channel 回发：字段或 content 原样）
                    "_think_channel": think_channel,
                    "_responses_items": resp_items,
                    "_batch_id": batch_id,
                    **_details_kw(resp_details, model, prefix_fp),
                    "tool_calls": [{"id": call_id,
                                    "type": "function",
                                    "function": {"name": name,
                                                 "arguments": c["args"] or "{}"}}
                                   for _, c, name, call_id in call_specs]}
        if isinstance(asst_ev, dict) and asst_ev.get("ts") is not None:
            asst_msg["_ev_ts"] = asst_ev["ts"]
        messages.append(asst_msg)
        # 本步没有正文、因此没有 assistant 事件时，思考与加密 reasoning 挂在首个 tool 事件上：
        # 否则工具调用前的思考在回看里被吞掉（前端只能看到工具行）。
        step_extras: dict = {}
        if not pre:
            step_extras.update(_usage_kw(usage, model))
            step_extras.update(step_timing, llm_ended_at=time.time())
            if resp_items:
                step_extras["responses_items"] = resp_items
            if resp_details:
                step_extras.update(_details_event_kw(resp_details, model, prefix_fp))
            if thinking.strip():
                step_extras["thinking"] = thinking.strip()
                step_extras["think_channel"] = think_channel
        # 同批仅含 1 个 update_plan（或无既有计划且普通工具排在首个 update_plan 之前）时，
        # 仅将首个 update_plan 提至最前以确立归属；同批多次 update_plan 穿插工具时保持原序，
        # 确保每个工具归属到它紧前的那版计划；完成后按原始 tool_calls 顺序追加 tool 消息。
        plan_indices = [i for i, s in enumerate(call_specs) if s[2] == "update_plan"]
        cur_rev = int((ctx.get("_plan_state") or {}).get("rev") or 0) if enable_plan else 0
        if enable_plan and (
            len(plan_indices) == 1
            or (len(plan_indices) >= 2 and plan_indices[0] > 0 and cur_rev == 0)
        ):
            p0 = plan_indices[0]
            exec_specs = [call_specs[p0]] + [s for i, s in enumerate(call_specs) if i != p0]
        else:
            exec_specs = call_specs
        tool_results_by_idx: dict[int, tuple[str, str, float | None]] = {}
        attachments_by_idx: dict[int, list[dict]] = {}
        running_timestamps = []
        read_room = None

        def call_args(c: dict, name: str) -> dict:
            try:
                args = json.loads(c["args"] or "{}")
                if not isinstance(args, dict):
                    args = {}
            except Exception:
                args = {}
            return args

        skill_bodies = {}

        def execute_tool(exec_idx, spec):
            orig_idx, c, name, call_id = spec
            if _hold_text():
                return
            args = call_args(c, name)
            tool_ctx = ctx
            plan_attr_kw = {} if (not enable_plan or name == "update_plan") else _active_plan_attribution(ctx)
            extra_kw = step_extras if exec_idx == 0 else {}
            skip_running = (not enable_plan and name == "update_plan")
            # 同 step 内同参重复调用去重（glm 偶发同一命令连发两次，白烧预算；
            # 只去同一步内的重复——vk collect --wait 超时后跨步重跑是铁律允许的，不受影响）
            # 描述只用于展示，同一条命令换个说法不应再次执行。
            exec_args = json.dumps({k: v for k, v in args.items() if k != "description"},
                                   sort_keys=True) if name == "bash" else c["args"] or "{}"
            dup_key = f"{name}\x00{exec_args}"
            if dup_key in seen_this_step:
                previous = seen_this_step[dup_key]
                result = previous + "\n（同参数重复调用，回放上一次结果，未重复执行）"
                dup_im, dup_im_v, dup_vd, dup_vd_v = (
                    _read_media_info(args, ctx) if name == "read" else (None,) * 4)
                if not skip_running:
                    emit("tool", name=name, args=args, status="running",
                         batch_id=batch_id, call_id=call_id, batch_order=orig_idx,
                         image=dup_im, image_v=dup_im_v, video=dup_vd, video_v=dup_vd_v,
                         **plan_attr_kw)
                done_ev = emit("tool", name=name, args=args, status="done", dur_ms=0,
                               batch_id=batch_id, call_id=call_id, batch_order=orig_idx,
                               result=result, failed=isinstance(previous, _ToolFailure),
                               image=dup_im, image_v=dup_im_v, video=dup_vd, video_v=dup_vd_v,
                               **seen_native_data.get(dup_key, {}), **plan_attr_kw, **extra_kw)
                tool_results_by_idx[orig_idx] = (
                    call_id, result, done_ev.get("ts") if isinstance(done_ev, dict) else None
                )
                return
            pre_im, pre_im_v, pre_vd, pre_vd_v = (
                _read_media_info(args, ctx) if name == "read" else (None,) * 4)
            if not skip_running:
                running = emit("tool", name=name, args=args, status="running",
                               batch_id=batch_id, call_id=call_id, batch_order=orig_idx,
                               image=pre_im, image_v=pre_im_v, video=pre_vd, video_v=pre_vd_v,
                               **plan_attr_kw)
                if isinstance(running, dict) and running.get("ts") is not None:
                    running_timestamps.append(running["ts"])

            # 工具输出实时流：bash 逐行推（长命令一眼看清卡在哪一步）；
            # 其他工具执行快，结果一次性推。前端展示完由 done 事件折叠成历史行。
            def _out_delta(chunk: str) -> None:
                if chunk:
                    emit("delta", persist=False, kind="tool_out", text=chunk, call_id=call_id)

            t_tool = time.monotonic()  # 每个工具调用独立计时（含内部流式输出/等待后台任务）

            # submit_job 的工单浮卡/任务卡提前到「工具开始执行」时发（不等全链跑完 90 分钟）；
            # 已提前发过的，工具结束后不再重发（防双卡）
            early_job = {"v": False}

            def _early_job(job_id: str) -> None:
                if early_job["v"]:
                    return
                early_job["v"] = True
                emit("product", kind="job", job=job_id,
                     title=f"工单 {job_id}", url=f"#/jobs/{job_id}")

            def _early_task(t: dict) -> None:
                # 带 job（detail.job）：前端钉住条/产物卡按工单聚合，不再靠标题正则猜
                emit("task", task_id=t["id"], title=t.get("title") or t["id"],
                     job=(t.get("detail") or {}).get("job"))

            tool_files: list[dict[str, str]] = []
            tool_files_total = 0
            tool_files_truncated = False
            decision = None
            tool_data = {}
            try:
                pending_guidance = ()
                decision = None
                if pending_guidance:
                    result = _ToolFailure("Read the new project instructions for this directory, then retry if appropriate.")
                elif decision:
                    result = _ToolFailure(decision.reason)
                elif name == "bash":
                    bash_t0_ns = time.time_ns()
                    bash_pre = _snapshot_bash_targets(
                        ctx.get("fsb"), str(args.get("command") or ""), stop_ev=stop_ev)
                    result = tool_bash(args, ctx, on_output=_out_delta)
                    tool_files, tool_files_total, tool_files_truncated = _diff_bash_targets(
                        ctx.get("fsb"), str(args.get("command") or ""), result, bash_pre, bash_t0_ns,
                        stop_ev=stop_ev)
                elif name == "submit_job":
                    # 同步等待全链：阶段/进度经 _out_delta 实时流进工具卡；
                    # 后台任务一启动，任务进度卡（逐镜计数）就进对话
                    result = tool_submit_job(args, ctx, on_output=_out_delta,
                                             on_job=_early_job, on_task=_early_task)
                elif name == "update_plan":
                    ctx.pop("_pending_plan_event", None)
                    if not enable_plan:
                        result = _ToolFailure("当前会话未启用 update_plan 工具，请直接继续执行任务。")
                    else:
                        result = tool_update_plan(args, ctx)
                elif canvas_binding and name in canvas_agent.TOOL_NAMES:
                    try:
                        result = canvas_agent.run_tool(
                            name, args, binding=canvas_binding, call_id=call_id,
                            emit=emit, stop_ev=stop_ev,
                        )
                    except canvas_agent.CanvasToolError as e:
                        result = _ToolFailure(str(e))
                    _out_delta(result)
                elif name in TOOLS:
                    result = (TOOLS[name](args, tool_ctx) if name in _CTX_SIG
                              else TOOLS[name](args))
                    _out_delta(result)
                    if name in ("write", "edit") and not isinstance(result, _ToolFailure):
                        try:
                            _wp, _err = _resolve_repo_path(args, "path", "file", sb=ctx.get("fsb"), write=False)
                            if not _err and _wp is not None:
                                tool_files = [{"path": rel(_wp), "op": name}]
                        except Exception:  # noqa: BLE001
                            pass
                else:
                    avail = sorted(k for k in TOOLS if enable_plan or k != "update_plan")
                    result = _ToolFailure(f"未知工具 {name}，可用：{avail}")
                    _out_delta(result)
            except Exception as e:  # noqa: BLE001 —— 工具崩了要回喂 LLM 让它换路，不能断流
                result = _ToolFailure(f"[工具 {name} 执行出错：{type(e).__name__}: {e}]（可换工具或换参数重试）")
                _out_delta(result)
            # 读媒体：tool_read 已把 {path, mime?, b64?} 存进 ctx——path 随事件 image/video
            # 字段给前端（/media 展示原图/原片），b64 进本步媒体队列（拼 user 媒体消息发给 LLM）
            read_img = tool_ctx.pop("_read_image", None) if name == "read" else None
            read_vid = tool_ctx.pop("_read_video", None) if name == "read" else None
            is_failed = isinstance(result, _ToolFailure)
            plan_ev = ctx.pop("_pending_plan_event", None) if (enable_plan and name == "update_plan") else None
            if is_failed:
                plan_ev = None
            event_tool_data = {}
            done_ev = emit("tool", name=name, args=args, status="done",
                           batch_id=batch_id, call_id=call_id, batch_order=orig_idx,
                           dur_ms=int((time.monotonic() - t_tool) * 1000),
                           result=result, failed=is_failed,
                           image=(read_img or {}).get("path"), image_v=(read_img or {}).get("v"),
                           video=(read_vid or {}).get("path"), video_v=(read_vid or {}).get("v"),
                           **({"files": tool_files} if tool_files else {}),
                           **({"files_total": tool_files_total} if tool_files_total > len(tool_files) else {}),
                           **({"files_truncated": True} if tool_files_truncated else {}),
                           **({"plan_snapshot": plan_ev} if plan_ev else {}),
                           **event_tool_data,
                           **plan_attr_kw,
                           **extra_kw)
            if plan_ev:
                emit("plan", **plan_ev)
            if read_img and read_img.get("b64"):
                block = {"type": "image_url",
                         "image_url": {"url": f"data:{read_img['mime']};base64,{read_img['b64']}"}}
                step_media.append(block)
            if read_vid and read_vid.get("b64"):
                step_media.append({"type": "video_url",
                                   "video_url": {"url": f"data:{read_vid['mime']};base64,{read_vid['b64']}"}})
            seen_this_step[dup_key] = result
            if event_tool_data:
                seen_native_data[dup_key] = event_tool_data
            # 任务类工具：同时给前端发 task 事件，前端开始轮询进度
            if name == "submit_job":
                try:
                    parsed = json.loads(result)
                    if parsed.get("task_id"):
                        emit("task", task_id=parsed["task_id"],
                             title=parsed.get("msg", parsed.get("task_id")),
                             job=parsed.get("job"))
                    if parsed.get("job") and not early_job["v"]:
                        emit("product", kind="job", job=parsed["job"],
                             title=f"工单 {parsed['job']}",
                             url=f"#/jobs/{parsed['job']}")
                except Exception:
                    pass
            tool_results_by_idx[orig_idx] = (
                call_id, result, done_ev.get("ts") if isinstance(done_ev, dict) else None
            )
        # The provider groups independent shell/search calls in one batch. Preserve model
        # result order while publishing each call's start, output and result independently.
        parallel_keys = set()
        if len(parallel_keys) == len(exec_specs) and parallel_keys:
            with ThreadPoolExecutor(max_workers=min(4, len(exec_specs)), thread_name_prefix="cc-tools") as pool:
                futures = [pool.submit(contextvars.copy_context().run, execute_tool, i, spec)
                           for i, spec in enumerate(exec_specs)]
                for future in futures:
                    future.result()
        else:
            for i, spec in enumerate(exec_specs):
                execute_tool(i, spec)
        if len(tool_results_by_idx) != len(call_specs):
            _emit_hold(_hold_text() or "（已停止）")
            return
        for orig_idx in range(len(call_specs)):
            cid, res_text, done_ts = tool_results_by_idx[orig_idx]
            tmsg = {"role": "tool", "tool_call_id": cid, "content": res_text,
                    "_tool_failed": isinstance(res_text, _ToolFailure), "_tool_name": call_specs[orig_idx][2]}
            if done_ts is not None:
                tmsg["_ev_ts"] = done_ts
            if orig_idx in attachments_by_idx:
                tmsg["content"] = [{"type": "text", "text": res_text}, *attachments_by_idx[orig_idx]]
            messages.append(tmsg)
        if step_media:
            messages.append({"role": "user", "_media_attachment": True,
                             "content": [{"type": "text",
                                          "text": "Attached media (image/video) from tool result:"},
                                         *step_media]})
        if usage and calls and not profile:
            _maybe_auto_compact(messages, usage, ctx, emit, include_active_plan=enable_plan)
        _poll_deliver("steering")
        step += 1
    emit("assistant", text="（本轮工具调用已达上限，先到这里。你可以让我继续。）", stop_reason="step_limit")


def run_agent(history: list[dict], ctx: dict, emit) -> None:
    from .perf import StartupTrace
    startup = ctx.get('startup') or StartupTrace(ctx.get('sid') or '')
    ctx['startup'] = startup
    phase_started = time.monotonic()
    actor = execution.require_user(ctx.get("user"))
    ctx["user"] = actor
    identifier = ctx.get("execution_id")
    if identifier:
        sb = fs_sandbox.FsSandbox.from_execution(identifier)
        if sb.user != actor:
            raise PermissionError("执行身份不匹配")
    else:
        sid = ctx.get("sid") or ""
        sd = session_dir(sid)
        meta = read_json(sd / "meta.json") if sd else {}
        meta = meta or {}
        group = session_group_of(sd) if sd else "front"
        eff_auth_method = str(ctx.get("auth_method") or execution.CURRENT_AUTH_METHOD.get() or "").strip().lower()
        parent = execution.load(ctx["parent_execution"]) if ctx.get("parent_execution") else None
        if parent and parent["user"] != actor:
            raise PermissionError("子 Agent 执行身份不匹配")
        parent_auth = str((parent or {}).get("auth_method") or "").strip().lower()
        from . import permissions as _perms
        can_team_job = _perms.can(actor, "jobs", auth_method=eff_auth_method)
        is_restricted_front = (
            group == "front"
            and eff_auth_method not in ("service", "local")
            and not execution._is_service(actor, eff_auth_method)
            and not can_team_job
        )
        parent_can_team = _perms.can(actor, "jobs", auth_method=parent_auth)
        is_restricted_delegated = (
            parent is not None
            and parent_auth not in ("service", "local")
            and not (parent_auth != "token" and execution._is_service(actor, ""))
            and not parent_can_team
        )
        meta_job = str(meta.get("job") or "").strip()
        if meta_job and (is_restricted_front or is_restricted_delegated):
            from . import canvas_projects as _cp
            if not _cp.verify_session_job_access(sid, meta_job, actor):
                raise PermissionError(f"普通账号无权访问会话绑定的工单：{meta_job}")
        own_tag = job_tag_for_sid(sid) if sid else ""
        meta_tag = str(meta.get("job_tag") or "").strip()
        if is_restricted_front and meta_tag and own_tag and meta_tag != own_tag:
            from . import canvas_projects as _cp
            if not _cp.actor_owns_job(meta_tag, actor):
                meta_tag = own_tag
        job = meta_job or meta_tag or own_tag or ""
        if not job:
            from .common import new_sid
            job = job_tag_for_sid(new_sid())
        gdir = "" if group in ("", "front") else group   # 非前台会话的新工单落同名分组子目录
        path = store.job_dir(job) if meta_job else ROOT / "production" / "jobs" / gdir / job
        sb = execution.for_file(path / (job + ".py"), user=actor, sid=sid,
                                network=parent.get("network", True) if parent else True,
                                bwrap=True if parent else bool(meta.get("bwrap", True)),
                                auth_method=("execution" if parent else (ctx.get("auth_method") or "")))
    startup.phases['execution'] = round((time.monotonic() - phase_started) * 1000, 1)
    phase_started = time.monotonic()
    ctx["fsb"] = sb
    execution.save_binding("turn", ctx.get("sid") or sb.id, sb.id)
    saved_model = sb.record.get('model')
    if saved_model:
        ctx['model'] = saved_model['key']
        config = saved_model['config']
    else:
        with _USER_LOCK:
            requested_model = ctx.get('model')
            resolved_model = resolve_model(requested_model, actor)
            if requested_model and resolved_model is None:
                execution.finish(sb.id, 'failed')
                raise ValueError('所选模型配置已不可用，请重新选择模型后发起。')
            ctx['model'] = resolved_model or LLM_DEFAULT
            config = dict(LLM_MODELS[ctx['model']])
        config.setdefault('image', False)
        config.setdefault('video', config.get('image'))
        execution.save_model(sb.id, ctx['model'], config)
    on_model_config = ctx.get('on_model_config')
    if callable(on_model_config):
        on_model_config(ctx['model'], config['base'])
    token = execution.CURRENT_USER.set(actor)
    model_token = _MODEL_CONFIG.set((ctx['model'], config))
    startup_token = _STARTUP_TRACE.set(startup)
    cancel_token = _MODEL_CANCEL.set(dict(stop=ctx.get('stop'), deadline=ctx.get('deadline'),
                                         timed_out=ctx.get('timed_out_ev'), on_deadline=ctx.get('on_deadline')))
    def safe_emit(type_, **kwargs):
        return emit(type_, **user_config.redact(kwargs, actor))
    # 仅服务端 emitter 函数标记可信脱敏边界；不读取 ctx 或客户端参数。
    event_emit = emit if getattr(emit, '_redacts_events', False) is True else safe_emit
    startup.phases['model_and_binding'] = round((time.monotonic() - phase_started) * 1000, 1)
    try:
        with execution.job_lease(sb.job, sb.id, 'chat'):
            _run_agent(history, ctx, event_emit)
        execution.finish(sb.id, "done")
    except BaseException:
        execution.finish(sb.id, "failed")
        raise
    finally:
        _MODEL_CANCEL.reset(cancel_token)
        _STARTUP_TRACE.reset(startup_token)
        _MODEL_CONFIG.reset(model_token)
        execution.CURRENT_USER.reset(token)
