"""Anonymous public assets: pinned DNS, standard HTTP decoding, no credentials."""
from __future__ import annotations

import ipaddress
import os
import socket
from urllib.parse import urljoin, urlsplit, urlunsplit

import requests


class _TLSHost(requests.adapters.HTTPAdapter):
    def __init__(self, hostname):
        self.hostname = hostname
        super().__init__()

    def init_poolmanager(self, connections, maxsize, block=False, **kwargs):
        super().init_poolmanager(connections, maxsize, block=block,
                                 server_hostname=self.hostname, assert_hostname=self.hostname, **kwargs)


def _target(url):
    if any(ord(c) < 32 or ord(c) == 127 for c in url):
        raise ValueError('公共素材 URL 含控制字符')
    parsed = urlsplit(url)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('公共素材需要不含用户名/密码的 HTTP(S) URL')
    hostname = parsed.hostname.encode('idna').decode('ascii')
    port = parsed.port or (443 if parsed.scheme == 'https' else 80)
    addresses = {row[4][0] for row in socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)}
    if not addresses or any(not ipaddress.ip_address(ip).is_global for ip in addresses):
        raise ValueError('公共素材 URL 指向受保护网络')
    address = sorted(addresses, key=lambda ip: (':' in ip, ip))[0]
    host = f'[{address}]' if ':' in address else address
    pinned = urlunsplit((parsed.scheme, f'{host}:{port}', parsed.path or '/', parsed.query, ''))
    return pinned, hostname, parsed.netloc


def get(url: str, *, stream: bool = True, timeout=600):
    for hop in range(6):
        pinned, hostname, host_header = _target(url)
        session = requests.Session()
        session.trust_env = False
        session.verify = os.environ.get('REQUESTS_CA_BUNDLE') or os.environ.get('CURL_CA_BUNDLE') or True
        if pinned.startswith('https://'):
            session.mount('https://', _TLSHost(hostname))
        try:
            response = session.get(pinned, headers={'Host': host_header}, timeout=timeout,
                                   allow_redirects=False, stream=stream)
        except BaseException:
            session.close()
            raise
        if response.status_code in (301, 302, 303, 307, 308) and response.headers.get('Location'):
            target = urljoin(url, response.headers['Location'])
            response.close()
            session.close()
            if hop == 5:
                raise ValueError('公共素材重定向次数过多')
            url = target
            continue
        response.url = url
        original_close = response.close

        def close(response_close=original_close, transport=session):
            try:
                response_close()
            finally:
                transport.close()

        response.close = close
        return response
    raise ValueError('公共素材重定向次数过多')
