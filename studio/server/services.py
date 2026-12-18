"""Execution-bound HTTP bridge (optional).

Sandboxed `vk` processes reach an explicitly configured upstream through this per-execution
unix socket, so provider keys never enter isolated workers. Studio-specific RPC configuration
takes priority; otherwise a selected BYO bundle may supply the host connection.
Each execution freezes its upstream and exports only the non-secret logical gateway identity.
"""
from __future__ import annotations

import os
import json
import asyncio
import socketserver
import tempfile
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit

import requests

from . import execution, user_config

MAX_BODY = 64 * 1024 * 1024
# 单沙箱并发转发上限：远高于 vk 波内并发（max_parallel=20），仅作失控熔断兜底。
# 真正的排队发生在上游网关，桥不长时间占位。
BRIDGE_SLOTS = int(os.environ.get('STUDIO_BRIDGE_SLOTS', '1024'))
BRIDGE_WAIT_S = int(os.environ.get('STUDIO_BRIDGE_WAIT_S', '30'))  # 超时回 429 而不是断连
HOP_HEADERS = {'connection', 'keep-alive', 'proxy-authenticate', 'proxy-authorization', 'te',
               'trailer', 'transfer-encoding', 'upgrade', 'host', 'content-length'}


def connection():
    value = user_config.read_config(user_config.PRIVATE_ROOT / 'rpc.json')
    url = os.environ.get('STUDIO_RPC_URL') or value.get('url', '')
    credential = os.environ.get('STUDIO_RPC_TOKEN') or value.get('token', '')
    if not url and not credential:
        from videokit.providers import byo
        selected = byo.bridge_connection()
        if selected:
            url, credential = selected
    parsed = urlsplit(url)
    if parsed.scheme not in ('https', 'http') or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or not credential:
        raise RuntimeError('Studio requires an explicit RPC URL and registered service credential')
    return url.rstrip('/'), credential


def _body(handler):
    if handler.headers.get('Transfer-Encoding', '').lower() == 'chunked':
        body = bytearray()
        while True:
            line = handler.rfile.readline(128)
            size = int(line.split(b';')[0].strip(), 16)
            if len(body) + size > MAX_BODY:
                raise ValueError('Request too large')
            if not size:
                while handler.rfile.readline(8192).strip():
                    pass
                break
            data = handler.rfile.read(size)
            if len(data) != size or handler.rfile.read(2) != b'\r\n':
                raise ValueError('Incomplete request')
            body.extend(data)
        return bytes(body)
    size = int(handler.headers.get('Content-Length') or 0)
    if not 0 <= size <= MAX_BODY:
        raise ValueError('Request too large')
    body = handler.rfile.read(size)
    if len(body) != size:
        raise ValueError('Incomplete request')
    return body


def media_config_path(socket_path: str | Path | None) -> Path | None:
    if socket_path:
        path = Path(socket_path).with_name('media.json')
        if path.is_file():
            return path
    return None


def bridge_environment(socket_path):
    """Export the frozen logical gateway, not credentials or ephemeral socket identity."""
    if not socket_path:
        return {}
    path = Path(socket_path).with_name('gateway.json')
    if not path.is_file():
        return {}
    value = json.loads(path.read_text(encoding='utf-8'))
    return {'VK_PROVIDER_GATEWAY_URL': value['base_url']}


@contextmanager
def serve(sandbox):
    execution.load(sandbox.id)
    try:
        upstream = connection()
    except RuntimeError:
        upstream = None  # Local-only executions still work without a media connection.
    media_config = None
    directory = Path(tempfile.mkdtemp(prefix='studio-rpc-'))
    path = directory / 's.sock'
    media_path = directory / 'media.json'
    if upstream:
        gateway = directory / 'gateway.json'
        gateway.write_text(json.dumps({'base_url': upstream[0]}), encoding='utf-8')
        gateway.chmod(0o400)
    if media_config:
        # 只导出校验过的路由字段，不挂宿主原文件或它所在的配置目录。
        media_path.write_text(json.dumps(media_config), encoding='utf-8')
        media_path.chmod(0o400)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'
        def log_message(self, *args):
            pass

        def forward(self):
            started = False
            acquired = False
            try:
                record = execution.load(sandbox.id)
                if record.get('purpose') in ('catalog', 'inspect'):
                    raise PermissionError('Read-only execution cannot access production services')
                if self.path.startswith('/studio-api/'):
                    acquired = self.server.slots.acquire(timeout=BRIDGE_WAIT_S)
                    if not acquired:
                        self.send_error(429, 'Studio bridge busy')
                        return
                    body = _body(self)
                    from .app import app
                    scope = {'type': 'http', 'asgi': {'version': '3.0'}, 'http_version': '1.1',
                             'method': self.command, 'scheme': 'http',
                             'path': self.path.removeprefix('/studio-api').split('?', 1)[0],
                             'raw_path': self.path.removeprefix('/studio-api').split('?', 1)[0].encode(),
                             'query_string': self.path.partition('?')[2].encode(),
                             'root_path': '', 'headers': [(b'content-type', b'application/json')],
                             'server': ('studio', 0), 'client': ('unix', 0),
                             'studio_execution': sandbox.id}
                    sent = False
                    disconnected = asyncio.Event()
                    async def receive():
                        nonlocal sent
                        if not sent:
                            sent = True
                            return {'type': 'http.request', 'body': body, 'more_body': False}
                        await disconnected.wait()
                        return {'type': 'http.disconnect'}
                    async def send(message):
                        nonlocal started
                        if message['type'] == 'http.response.start':
                            self.send_response(message['status'])
                            for key, value in message.get('headers', []):
                                if key.decode().lower() not in HOP_HEADERS:
                                    self.send_header(key.decode(), value.decode())
                            self.send_header('Connection', 'close')
                            self.end_headers()
                            started = True
                        elif message['type'] == 'http.response.body':
                            self.wfile.write(message.get('body', b''))
                            self.wfile.flush()
                            if not message.get('more_body', False):
                                disconnected.set()
                    asyncio.run(app(scope, receive, send))
                    return
                if not self.path.startswith(('/providers/', '/v1/providers/', '/v1/fetch', '/v1/capabilities')) or self.path.startswith('//'):
                    raise PermissionError('Only native production routes are available to workers')
                body = _body(self)
                # 在 worker 线程内阻塞等槽位（不能放 process_request，会卡死 accept 循环）；
                # 超时回 429 让客户端退避重试，绝不直接断连（断连=客户端收到裸 RST）。
                acquired = self.server.slots.acquire(timeout=BRIDGE_WAIT_S)
                if not acquired:
                    payload = b'{"detail":"Studio bridge busy; retry later"}'
                    self.send_response(429)
                    self.send_header('Content-Type', 'application/json')
                    self.send_header('Content-Length', str(len(payload)))
                    self.send_header('Retry-After', '5')
                    self.send_header('Connection', 'close')
                    self.end_headers()
                    self.wfile.write(payload)
                    return
                if upstream is None:
                    raise RuntimeError('Production gateway is not configured')
                base, credential = upstream
                headers = {key: value for key, value in self.headers.items()
                           if key.lower() not in HOP_HEADERS | {'authorization', 'cookie'} and not key.lower().startswith('x-muse-')}
                headers.update({'Authorization': 'Bearer ' + credential, 'X-Muse-Actor': record['user'],
                                'X-Muse-Execution': sandbox.id, 'X-Muse-Workspace': sandbox.job.name,
                                'X-Muse-Group': sandbox.group,
                                'Accept-Encoding': 'identity'})
                with requests.request(self.command, base + self.path, headers=headers, data=body,
                                      timeout=(10, 1000), allow_redirects=False, stream=True) as result:
                    self.send_response(result.status_code)
                    for key, value in result.headers.items():
                        if key.lower() not in HOP_HEADERS:
                            self.send_header(key, value)
                    self.send_header('Connection', 'close')
                    self.end_headers()
                    started = True
                    self.close_connection = True
                    size = 0
                    for chunk in result.iter_content(1024 * 1024):
                        size += len(chunk)
                        if size > 128 * 1024 * 1024:
                            raise ValueError('Response too large')
                        self.wfile.write(chunk)
            except PermissionError:
                if not started:
                    self.send_error(403, 'Execution authorization denied')
            except Exception:
                if not started:
                    self.send_error(502, 'Production gateway unavailable')
            finally:
                self.close_connection = True
                if acquired:
                    self.server.slots.release()

        do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = do_HEAD = do_OPTIONS = forward

    class Server(socketserver.ThreadingUnixStreamServer):
        daemon_threads = True
        # 并发突发（多工单 × 波内 20 线程同时建连）下 socketserver 默认
        # backlog=5 会溢出，connect() 返回 EAGAIN → 客户端 BlockingIOError(11)。
        request_queue_size = 128
        def __init__(self, *args):
            self.slots = threading.BoundedSemaphore(BRIDGE_SLOTS)
            super().__init__(*args)
        def process_request(self, request, address):
            request.settimeout(1000)
            super().process_request(request, address)

    server = Server(str(path), Handler)
    os.chmod(path, 0o600)
    # 标准库默认 500ms 轮询会拖慢短命令收尾；沿用原循环，限定为 50ms。
    thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05},
                              daemon=True, name='studio-rpc-bridge')
    thread.start()
    try:
        yield path
    finally:
        server.shutdown()
        server.server_close()
        path.unlink(missing_ok=True)
        media_path.unlink(missing_ok=True)
        directory.rmdir()
