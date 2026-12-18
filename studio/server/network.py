"""服务端代取素材时验证并固定连接地址（SSRF 闸门：解析地址须为公网、重定向受限）。

模型请求不经本模块：个人端点要外网代理，连接交给 requests，见 agent._model_post。
"""
from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
from urllib.parse import urlsplit

import requests

from . import user_config


class _Raw:
    def __init__(self, response, connection):
        self.response, self.connection = response, connection

    def stream(self, amount, decode_content=True):
        while True:
            chunk = self.response.read1(amount)
            if not chunk:
                break
            yield chunk

    def read(self, amount=-1, **kwargs):
        return self.response.read(None if amount == -1 else amount)

    def close(self):
        self.response.close()
        self.connection.close()

    def release_conn(self):
        self.close()


def request(method: str, url: str, *, headers=None, body=None, timeout=120, personal=False, redirects=0):
    parsed = urlsplit(url)
    if personal:
        addresses = user_config.endpoint_addresses(url)
    else:
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError('无效的素材 URL')
        addresses = sorted({r[4][0] for r in socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == 'https' else 80), type=socket.SOCK_STREAM)})
        if not addresses or any(not ipaddress.ip_address(ip).is_global for ip in addresses):
            raise ValueError('素材 URL 指向受保护网络')
    port = parsed.port or (443 if parsed.scheme == 'https' else 80)
    connection = http.client.HTTPConnection(parsed.hostname, port, timeout=timeout)
    sock = socket.create_connection((addresses[0], port), timeout=timeout)
    if parsed.scheme == 'https':
        sock = ssl.create_default_context().wrap_socket(sock, server_hostname=parsed.hostname)
    connection.sock = sock
    outgoing = {k: v for k, v in (headers or {}).items() if k.lower() not in ('host', 'cookie', 'proxy-authorization', 'accept-encoding')}
    outgoing['Host'] = parsed.netloc
    outgoing['Accept-Encoding'] = 'identity'
    try:
        connection.request(method, parsed.path or '/' if not parsed.query else (parsed.path or '/') + '?' + parsed.query,
                           body=body, headers=outgoing)
        raw = connection.getresponse()
        if 300 <= raw.status < 400:
            if personal or method != 'GET' or redirects >= 3 or not raw.getheader('Location'):
                raise ValueError('请求端点不允许重定向')
            from urllib.parse import urljoin
            location = urljoin(url, raw.getheader('Location'))
            raw.close()
            connection.close()
            return request('GET', location, timeout=timeout, redirects=redirects + 1)
        if raw.getheader('Content-Encoding', 'identity') not in ('', 'identity'):
            raise ValueError('端点未遵守内容编码约定')
        response = requests.Response()
        response.status_code = raw.status
        response.reason = raw.reason
        response.headers = requests.structures.CaseInsensitiveDict(raw.getheaders())
        response.encoding = requests.utils.get_encoding_from_headers(response.headers)
        response.url = url
        response.raw = _Raw(raw, connection)
        return response
    except BaseException:
        connection.close()
        raise
