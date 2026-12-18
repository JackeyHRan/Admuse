"""有界并发跑一批互不相干的远端调用（配音合成、语音识别）。

这类活单次只要几百毫秒到几秒，串行时墙钟全花在等网络：38 句配音串行约两分钟，
四路并发就降到半分钟上下。并发度默认 4（VK_PARALLEL 可覆盖，钳在 1–8）：
provider 侧都是有状态服务，一次开几十路既不更快，也容易被限流。
"""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor

DEFAULT_WORKERS = 4
MAX_WORKERS = 8


def workers(default: int = DEFAULT_WORKERS) -> int:
    """本机并发度：VK_PARALLEL 优先，非法值退回默认。"""
    try:
        value = int(os.environ.get('VK_PARALLEL', '') or default)
    except ValueError:
        value = default
    return max(1, min(MAX_WORKERS, value))


def pmap(fn, items, *, width: int | None = None, on_error: str = 'raise') -> list:
    """按输入顺序返回每个条目的结果；单条任务之间没有共享状态。

    on_error='raise'：任一异常直接上抛（其余在跑的收尾后退出）；
    on_error='ignore'：异常当作结果放进列表，由调用方自己决定怎么降级。
    """
    items = list(items)
    if not items:
        return []
    count = min(len(items), width or workers())
    if count <= 1:
        if on_error == 'ignore':
            def safe(item):
                try:
                    return fn(item)
                except Exception as error:                    # noqa: BLE001  交给调用方处置
                    return error
            return [safe(item) for item in items]
        return [fn(item) for item in items]
    out: list = [None] * len(items)
    with ThreadPoolExecutor(max_workers=count) as pool:
        futures = [pool.submit(fn, item) for item in items]
        for index, future in enumerate(futures):
            try:
                out[index] = future.result()
            except Exception as error:                        # noqa: BLE001
                if on_error != 'ignore':
                    for rest in futures:
                        rest.cancel()
                    raise
                out[index] = error
    return out
