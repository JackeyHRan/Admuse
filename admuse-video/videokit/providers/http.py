"""HTTP surface for provider calls (replaces the old gateway client).

* `Session()` – a requests session that never picks up ambient proxies/.netrc credentials
  unless `VK_HTTP_TRUST_ENV=1`.
* `credential(channel)` / `provider_url(channel)` – from `providers.config`.
* `native(channel, path, **kw)` – `base_url(channel) + path` with the channel's auth header.
* `download(url)` – anonymous public download (pinned DNS, refuses private networks), used for
  every generation result. Results from TokenHub/vendors expire in 12–24 h, so callers download
  right after a task succeeds.
"""
from __future__ import annotations

import os

import requests

from . import config


class ProviderHTTPError(RuntimeError):
    def __init__(self, message: str, *, status: int | None = None):
        super().__init__(message)
        self.status = status


def Session() -> requests.Session:                       # noqa: N802 — historical public name
    session = requests.Session()
    session.trust_env = os.environ.get('VK_HTTP_TRUST_ENV', '').strip() in ('1', 'true', 'yes')
    session.verify = os.environ.get('REQUESTS_CA_BUNDLE') or os.environ.get('CURL_CA_BUNDLE') or True
    return session


def credential(channel: str) -> str:
    return config.credential(channel)


def provider_url(channel: str) -> str:
    config.require(channel)
    return config.base_url(channel)


def auth_headers(channel: str) -> dict[str, str]:
    """Bearer auth for channels that use a single API key; empty when the channel has none."""
    if channel == 'kling':
        from .kling_auth import bearer
        return {'Authorization': 'Bearer ' + bearer()}
    spec = config.CHANNELS[channel]
    if not spec.key_envs:
        return {}
    return {'Authorization': 'Bearer ' + credential(channel)}


def native(channel: str, path: str, *, method: str = 'GET', headers: dict | None = None, **kwargs):
    """Call `<base_url>/<path>` of a configured channel with its auth header."""
    url = provider_url(channel) + '/' + path.lstrip('/')
    merged = {**auth_headers(channel), **(headers or {})}
    session = Session()
    try:
        response = session.request(method, url, headers=merged, **kwargs)
    except BaseException:
        session.close()
        raise
    close = response.close

    def cleanup():
        try:
            close()
        finally:
            session.close()
    response.close = cleanup
    return response


def download(url: str, *, stream: bool = True, timeout: float = 600, log=None, fallback=None):
    """Anonymous GET of a public result/asset URL (see `videokit.public_http`)."""
    from ..public_http import get
    try:
        return get(url, stream=stream, timeout=timeout)
    except (requests.ConnectionError, OSError) as error:
        if fallback is not None:
            return fallback(url, stream=stream, timeout=timeout)
        raise ProviderHTTPError(f'cannot download {url[:120]}: {type(error).__name__}: {error}') from error


def raise_for_tokenhub(response, *, what: str) -> None:
    """Turn a TokenHub error response into a readable message (402 = model not enabled)."""
    status = int(getattr(response, 'status_code', 0) or 0)
    if status < 400:
        return
    try:
        body = response.json()
    except ValueError:
        body = {}
    err = body.get('error') if isinstance(body, dict) else None
    code = str((err or {}).get('code') or (body.get('code') if isinstance(body, dict) else '') or '')
    message = str((err or {}).get('message_zh') or (err or {}).get('message')
                  or (body.get('message') if isinstance(body, dict) else '') or response.text[:300])
    if status == 402 or code in ('401007', '401008', '403004', '1103'):
        hint = ('Check the model service and billing with thcli endpoint list. '
                'See vk doc tokenhub for TokenHub CLI setup.')
    elif status == 401 or code.startswith('401'):
        hint = (f'the TokenHub key was rejected. Check {config.TOKENHUB_KEY_ENV}; keys are per site '
                '(Guangzhou vs. international host).')
    elif status == 403:
        hint = 'the key is not allowed to call this model (restricted key scope or IP allow-list).'
    elif status == 429:
        hint = 'rate limited or quota exhausted; retry later or raise the limit in the console.'
    else:
        hint = 'see the message above.'
    raise ProviderHTTPError(f'{what} failed (HTTP {status}, code {code or "-"}): {message[:300]} — {hint}',
                            status=status)
