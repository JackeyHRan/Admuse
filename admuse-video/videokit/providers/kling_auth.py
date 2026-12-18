"""Kling open-platform auth: short-lived HS256 JWT from KLING_ACCESS_KEY / KLING_SECRET_KEY."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time

from . import config


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode()


def bearer(ttl: int = 1800) -> str:
    config.require('kling')
    access = config.secret('kling', 'KLING_ACCESS_KEY')
    secret = config.secret('kling', 'KLING_SECRET_KEY')
    now = int(time.time())
    header = _b64(json.dumps({'alg': 'HS256', 'typ': 'JWT'}, separators=(',', ':')).encode())
    payload = _b64(json.dumps({'iss': access, 'exp': now + ttl, 'nbf': now - 5},
                              separators=(',', ':')).encode())
    signing = f'{header}.{payload}'.encode()
    signature = _b64(hmac.new(secret.encode(), signing, hashlib.sha256).digest())
    return f'{header}.{payload}.{signature}'
