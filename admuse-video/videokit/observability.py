"""生成和渲染的结构化耗时记录；只记名称与时间，不记录请求、凭据或素材内容。"""
from __future__ import annotations

import json
import os
import time
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from uuid import uuid4

_CURRENT_SPAN = ContextVar('videokit_profile_span', default=None)


@contextmanager
def span_context(work: Path, unit: str = ''):
    """嵌套关联按工作区和执行上下文隔离；线程池中的并行镜头不会互为父子。"""
    key = str(Path(work).absolute())
    previous = _CURRENT_SPAN.get()
    parent = previous[1] if previous and previous[0] == key else None
    if parent and unit and parent['unit'].startswith(unit + '（第 ') and parent['unit'].endswith(' 次尝试）'):
        unit = parent['unit']
    trace = {'span_id': uuid4().hex, 'parent_span_id': parent['span_id'] if parent else '', 'unit': unit}
    token = _CURRENT_SPAN.set((key, trace))
    try:
        yield trace
    finally:
        _CURRENT_SPAN.reset(token)


def record_span(work: Path, name: str, category: str, start: float, end: float,
                *, unit: str = '', status: str = 'ok', span_id: str = '', parent_span_id: str = '') -> None:
    try:
        work = Path(work)
        work.mkdir(parents=True, exist_ok=True)
        row = {'type': 'span', 'name': name[:160], 'category': category,
               'unit': unit[:100], 'start': start, 'end': end, 'status': status}
        if span_id:
            row.update(span_id=span_id, parent_span_id=parent_span_id)
        data = (json.dumps(row, ensure_ascii=False) + '\n').encode()
        fd = os.open(work / 'profile.jsonl', os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
        try:
            os.write(fd, data)
        finally:
            os.close(fd)
    except OSError:
        pass  # 观测失败不改变生产结果。


@contextmanager
def span(work: Path, name: str, category: str, *, unit: str = ''):
    start = time.time()
    clock = time.monotonic()
    status = 'failed'
    with span_context(work, unit) as trace:
        try:
            yield
            status = 'ok'
        finally:
            record_span(work, name, category, start, start + time.monotonic() - clock, status=status, **trace)
