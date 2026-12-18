"""缓存版本只允许非负整数或 vN；未知旧格式视为未版本化。"""
from __future__ import annotations

import re


def version_number(value) -> int:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    match = re.fullmatch(r'v?(\d+)', str(value or ''))
    return int(match[1]) if match else 0


def needs_refresh(current, cached) -> bool:
    return version_number(current) > version_number(cached)
