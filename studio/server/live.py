"""线程生产、异步订阅的会话直播；慢消费者不阻塞模型读流。"""
from __future__ import annotations

import asyncio
import json
import threading
from collections import deque


class SlowSubscriber(Exception):
    """订阅积压超过预算，断开后由会话快照与直播重连对账。"""


class Subscription:
    MAX_BYTES = 8 * 1024 * 1024
    MAX_EVENTS = 4096

    def __init__(self):
        self.loop = asyncio.get_running_loop()
        self.ready = asyncio.Event()
        self.lock = threading.Lock()
        self.pending: deque[bytes | None] = deque()
        self.size = 0
        self.notified = False
        self.closed = False
        self.overflow = False

    def put(self, data: bytes | None) -> None:
        wake = False
        with self.lock:
            if self.closed:
                return
            size = len(data) if data else 0
            if self.size + size > self.MAX_BYTES or len(self.pending) >= self.MAX_EVENTS:
                self.overflow = self.closed = True
                self.pending.clear()
                self.size = 0
            else:
                self.pending.append(data)
                self.size += size
                if data is None:
                    self.closed = True
            if not self.notified:
                self.notified = wake = True
        if wake:
            try:
                self.loop.call_soon_threadsafe(self.ready.set)
            except RuntimeError:
                self.close()

    async def get(self) -> list[bytes | None]:
        while True:
            with self.lock:
                if self.overflow:
                    raise SlowSubscriber()
                if self.pending:
                    batch = [self.pending.popleft() for _ in range(min(64, len(self.pending)))]
                    self.size -= sum(len(data) for data in batch if data)
                    return batch
                self.notified = False
                self.ready.clear()
            await asyncio.wait_for(self.ready.wait(), timeout=15)

    def close(self) -> None:
        with self.lock:
            self.closed = True
            self.pending.clear()
            self.size = 0


class _ReplayEvent:
    def __init__(self, event: dict, persisted: bool = False):
        self.event = event
        self.persisted = persisted
        self.parts = [event.get('text') or ''] if event.get('type') == 'delta' else None
        self.size = len(self.parts[0]) if self.parts else 0
        self.encoded: bytes | None = None

    def append(self, event: dict) -> bool:
        if (self.parts is None or event.get('type') != 'delta' or self.size >= 16384
                or {key: value for key, value in self.event.items() if key not in ('ts', 'text')}
                != {key: value for key, value in event.items() if key not in ('ts', 'text')}
                or self.event.get('kind') not in ('thinking', 'text', 'tool_raw', 'tool_out', '')):
            return False
        text = event.get('text') or ''
        self.parts.append(text)
        self.size += len(text)
        self.encoded = None
        return True

    def snapshot(self) -> _ReplayEvent:
        copy = _ReplayEvent(self.event, self.persisted)
        copy.parts = list(self.parts) if self.parts is not None else None
        copy.size = self.size
        copy.encoded = self.encoded
        return copy

    def encode(self, project) -> bytes:
        if self.encoded is None:
            event = {**self.event, 'text': ''.join(self.parts)} if self.parts is not None else self.event
            self.encoded = (json.dumps(project(event), ensure_ascii=False) + '\n').encode('utf-8')
        return self.encoded


class LiveHub:
    """重放保留本轮落盘事件与当前步骤，已完成步骤不保留逐片增量。"""

    def __init__(self, project=lambda event: event):
        self.queue_closed = False
        self.lock = threading.Lock()
        self.buffer: list[_ReplayEvent] = []
        self.history: list[_ReplayEvent] = []
        self.project = project
        self.model = ''
        self.model_endpoint = ''
        self.subs: list[Subscription] = []
        self.done = False
        self.last_persisted = -1
        self.last_running = -1
        self.full_replay = True
        self.sql_lock = None

    def release_sql_lock(self) -> None:
        if self.sql_lock is not None:
            try:
                self.sql_lock.release()
            finally:
                self.sql_lock = None

    def _trim(self) -> None:
        if self.full_replay:
            return
        start = max(0, self.last_persisted)
        if 0 <= self.last_running < start:
            start = self.last_running
        if start:
            self.history.extend(event for event in self.buffer[:start] if event.persisted)
            del self.buffer[:start]
            self.last_persisted -= start
            if self.last_running >= 0:
                self.last_running -= start

    def retain_tail(self) -> None:
        with self.lock:
            self.full_replay = False
            self._trim()

    def publish(self, event: dict, persisted: bool = False) -> None:
        with self.lock:
            if self.done:
                return
            replay = _ReplayEvent(event, persisted)
            running = event.get('type') == 'tool' and event.get('status') == 'running'
            if persisted or running or not self.buffer or not self.buffer[-1].append(event):
                self.buffer.append(replay)
            index = len(self.buffer) - 1
            if running:
                self.last_running = index
            if persisted:
                self.last_persisted = index
                if event.get('type') == 'tool' and event.get('status') == 'done':
                    self.last_running = -1
                self._trim()
            if self.subs:
                data = replay.encode(self.project)
                for sub in self.subs:
                    sub.put(data)

    def subscribe(self, full: bool = False) -> tuple[list[_ReplayEvent], Subscription]:
        sub = Subscription()
        with self.lock:
            start = 0 if full else max(0, self.last_persisted)
            if not full and 0 <= self.last_running < start:
                start = self.last_running
            items = [event.snapshot() for event in self.history]
            items.extend(event.snapshot() for event in self.buffer[:start] if event.persisted)
            items.extend(event.snapshot() for event in self.buffer[start:])
            if self.done:
                sub.put(None)
            else:
                self.subs.append(sub)
            if full:
                self.full_replay = False
                self._trim()
        return items, sub

    def encode_replay(self, items: list[_ReplayEvent]) -> list[bytes]:
        return [event.encode(self.project) for event in items]

    def unsubscribe(self, sub: Subscription) -> None:
        with self.lock:
            if sub in self.subs:
                self.subs.remove(sub)
            sub.close()

    def close(self) -> None:
        with self.lock:
            self.done = True
            subs, self.subs = self.subs, []
            for sub in subs:
                sub.put(None)
