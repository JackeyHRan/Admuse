"""实例内会话控制；执行状态留在内存，历史与恢复沿用会话事件。"""
from __future__ import annotations

import fcntl
import threading
import time
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable

from . import user_config
from .common import read_json, session_dir, session_group_of, write_json, PAUSE_TEXT


class ForeignInstance(Exception):
    """批次/任务属于其他实例（会话已改为可跨实例接管，不再用此异常）。"""


_INSTANCE_IDS: dict[str, str] = {}
_INSTANCE_LOCK = threading.Lock()


def instance_id() -> str:
    # 实例标识进程内不变；当前执行者授权仍逐次真实检查。
    directory = user_config.PRIVATE_ROOT
    key = str(directory)
    with _INSTANCE_LOCK:
        if key in _INSTANCE_IDS:
            return _INSTANCE_IDS[key]
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        with (directory / 'instance_id').open('a+') as file:
            fcntl.flock(file, fcntl.LOCK_EX)
            file.seek(0)
            identifier = file.read().strip()
            if not identifier:
                identifier = uuid.uuid4().hex
                file.write(identifier)
                file.flush()
        _INSTANCE_IDS[key] = identifier
        return identifier


def require_owner(owner: str) -> None:
    if owner and owner != instance_id():
        raise ForeignInstance('此任务属于其他 Studio 实例，请在创建它的实例操作')


def claim_session(sid: str) -> None:
    """起轮时把会话的执行实例改绑到本实例（发消息/重试/重启续跑都经过这里）。

    会话数据是全团队共享的，谁看得到就能操作：不按「创建它的实例」拒绝，
    只把执行归属记成当前实例，重启恢复仍只恢复本实例执行过的会话。
    跨实例同时跑一轮由 MySQL 会话锁与在飞标记拦（见 app._claim_turn），
    不在这里做静态归属判定。"""
    directory = session_dir(sid)
    if directory is None:
        return
    path = directory / 'meta.json'
    meta = read_json(path, strict=True) or {}
    if meta.get('instance') == instance_id():
        return
    meta['instance'] = instance_id()
    write_json(path, meta)


def owns_session(sid: str) -> bool:
    directory = session_dir(sid)
    meta = read_json(directory / 'meta.json', strict=True) if directory else {}
    return bool(meta) and meta.get('instance') == instance_id()


@dataclass
class Turn:
    stop: threading.Event = field(default_factory=threading.Event)
    pause: threading.Event = field(default_factory=threading.Event)
    done: threading.Event = field(default_factory=threading.Event)
    outcome: str = 'interrupted'
    recover_on_shutdown: bool = False
    suspending: threading.Event = field(default_factory=threading.Event)
    timed_out: threading.Event = field(default_factory=threading.Event)
    # 到点但成片已发布：直接停轮次，对外报「已完成」（不再等它自己收尾）
    delivered: threading.Event = field(default_factory=threading.Event)
    deadline_timer: threading.Timer | None = None
    deadline: float | None = None
    published: Callable[[], bool] | None = None
    on_delivery: Callable[[], None] | None = None
    deadline_lock: threading.RLock = field(default_factory=threading.RLock)
    # API 调用方失联判定（可选）：起轮（含重启恢复）即开始计时，每次查询进度续期
    caller_lease: float | None = None
    caller_seen: float | None = None
    lease_timer: threading.Timer | None = None
    abandoned: threading.Event = field(default_factory=threading.Event)

    def is_set(self) -> bool:
        """并发额度排队可被暂停或停止中断。"""
        return self.stop.is_set() or self.pause.is_set()


_TURNS: dict[str, Turn] = {}
_LOCK = threading.RLock()
_STATUS: OrderedDict[str, str] = OrderedDict()
_STATUS_LIMIT = 10000
_PROCESS = uuid.uuid4().hex


def publish_status(sid: str, value: str) -> None:
    with _LOCK:
        _STATUS[sid] = value
        _STATUS.move_to_end(sid)
        while len(_STATUS) > _STATUS_LIMIT:
            _STATUS.popitem(last=False)


def status(sid: str) -> dict:
    """纯内存探针；未见过的会话不是已完成，也不探测磁盘。"""
    with _LOCK:
        turn = _TURNS.get(sid)
        if turn is None:
            value = _STATUS.get(sid, 'unknown')
        else:
            value = 'completed' if turn.delivered.is_set() else 'timeout' if turn.timed_out.is_set() else 'running'
    return {'id': sid, 'state': value, 'generation': _PROCESS,
            'terminal': value in ('completed', 'failed', 'stopped', 'paused', 'interrupted', 'timeout')}


def restore_status(sid: str, *, force: bool = False) -> None:
    """只在详情冷读/恢复复核时从既有历史重建，不在轮询路径读文件。"""
    with _LOCK:
        previous = _STATUS.get(sid)
        if sid in _TURNS or previous == 'running' or (previous is not None and not force):
            return
    from .common import turn_marker_path
    from .runtime import recover_running
    marker = turn_marker_path(sid)
    if marker and marker.is_file():
        from .agent import load_events
        value = ('completed' if deadline_delivered(load_events(sid))
                 else 'recovering' if recover_running() else 'interrupted')
    else:
        value = state(sid)
    with _LOCK:
        if sid not in _TURNS and _STATUS.get(sid) == previous:
            publish_status(sid, value)


def session_deadline(sid: str) -> float | None:
    """api 分组会话的总时限（STUDIO_API_SESSION_TIMEOUT_S，未设置则不限时）。"""
    from .runtime import api_session_timeout_s
    limit = api_session_timeout_s()
    directory = session_dir(sid)
    if limit is None or directory is None or session_group_of(directory) != 'api':
        return None
    meta = read_json(directory / 'meta.json', strict=True) or {}
    created = datetime.fromisoformat(meta['created']).timestamp()
    return created + limit


def caller_lease(sid: str) -> float | None:
    """api 分组调用方失联判定（STUDIO_API_CALLER_LEASE_S，未设置则不判定）。"""
    from .runtime import api_caller_lease_s
    lease = api_caller_lease_s()
    directory = session_dir(sid)
    if lease is None or directory is None or session_group_of(directory) != 'api':
        return None
    return lease


def caller_poll(sid: str) -> None:
    with _LOCK:
        turn = _TURNS.get(sid)
        if turn is not None and turn.caller_lease is not None:
            turn.caller_seen = time.monotonic()


def _arm_lease(sid: str, turn: Turn, delay: float) -> None:
    timer = threading.Timer(delay, lambda: _check_lease(sid, turn))
    timer.daemon = True
    turn.lease_timer = timer
    timer.start()


def _check_lease(sid: str, turn: Turn) -> None:
    with turn.deadline_lock, _LOCK:
        if _TURNS.get(sid) is not turn or turn.lease_timer is None or turn.stop.is_set():
            return
        idle = time.monotonic() - turn.caller_seen
        if idle < turn.caller_lease:
            _arm_lease(sid, turn, turn.caller_lease - idle)
            return
        turn.lease_timer = None
        turn.abandoned.set()
        turn.outcome = 'stopped'
        turn.stop.set()


def _delivered(published: Callable[[], bool] | None) -> bool:
    """成片是否已发布；探针失败按「未发布」处理，不让它影响超时判定。"""
    if published is None:
        return False
    try:
        return bool(published())
    except Exception:
        return False


def expire(sid: str, turn: Turn) -> None:
    """定时器与 Agent 到期边界共用判定；置停止信号前必须复核发布。"""
    # 同轮判定串行，读任务文件时不占用全局会话锁。
    with turn.deadline_lock:
        with _LOCK:
            if _TURNS.get(sid) is not turn or turn.deadline_timer is None or turn.stop.is_set():
                return
        delivered = _delivered(turn.published)
        with _LOCK:
            if _TURNS.get(sid) is not turn or turn.deadline_timer is None or turn.stop.is_set():
                return
        if delivered and turn.on_delivery is not None:
            try:
                turn.on_delivery()
            except Exception:
                import logging
                logging.getLogger(__name__).exception('会话截止完成事件未保存，不能报告完成')
                delivered = False
        with _LOCK:
            if _TURNS.get(sid) is not turn or turn.deadline_timer is None:
                return
            # 截止完成已持久化后，即使手动停止并发到达也不能改报失败/停止。
            if turn.stop.is_set() and not delivered:
                return
            if delivered:
                turn.delivered.set()
                turn.outcome = 'completed'
            else:
                turn.timed_out.set()
                turn.outcome = 'timeout'
            turn.stop.set()


def register(sid: str, stop: threading.Event, *, deadline: float | None = None,
             published: Callable[[], bool] | None = None,
             on_delivery: Callable[[], None] | None = None,
             lease: float | None = None) -> Turn:
    with _LOCK:
        if sid in _TURNS:
            raise RuntimeError('会话已有执行中的轮次')
        turn = Turn(stop=stop, deadline=deadline, published=published, on_delivery=on_delivery,
                    caller_lease=lease)
        _TURNS[sid] = turn
        publish_status(sid, 'running')
        if lease is not None:
            turn.caller_seen = time.monotonic()
            try:
                _arm_lease(sid, turn, lease)
            except BaseException:
                finish(sid, turn)
                raise
        if deadline is not None:
            remaining_s = max(0.0, deadline - time.time())
            timer = threading.Timer(remaining_s, lambda: expire(sid, turn))
            timer.daemon = True
            turn.deadline_timer = timer
            if remaining_s <= 0:
                expire(sid, turn)
            else:
                try:
                    timer.start()
                except BaseException:
                    finish(sid, turn)
                    raise
        return turn


def cancel_deadline(turn: Turn) -> None:
    with turn.deadline_lock, _LOCK:
        if turn.deadline_timer is not None:
            turn.deadline_timer.cancel()
            turn.deadline_timer = None


def active(sid: str) -> Turn | None:
    with _LOCK:
        return _TURNS.get(sid)


def suspend_turns() -> None:
    with _LOCK:
        for turn in _TURNS.values():
            if turn.recover_on_shutdown and turn.outcome == 'interrupted' and not turn.is_set():
                turn.suspending.set()
                turn.stop.set()


def finish(sid: str, turn: Turn) -> None:
    with turn.deadline_lock, _LOCK:
        cancel_deadline(turn)
        if turn.lease_timer is not None:
            turn.lease_timer.cancel()
            turn.lease_timer = None
        if turn.timed_out.is_set() and not turn.delivered.is_set():
            turn.outcome = 'timeout'
        if _TURNS.get(sid) is turn:
            _TURNS.pop(sid)
            publish_status(sid, turn.outcome)
        turn.done.set()


def pause(sid: str) -> bool:
    turn = active(sid)
    if turn:
        turn.pause.set()
    return turn is not None


def stop(sid: str) -> bool:
    turn = active(sid)
    if turn:
        with _LOCK:
            if _TURNS.get(sid) is turn:
                turn.stop.set()
    # 停止不领取工单租约，也不等待当前模型/渲染步骤完成。
    from . import canvas_projects, tasks
    stopped_tasks = tasks.stop_session_tasks(sid)
    stopped_canvas = canvas_projects.stop_session_work(sid)
    return turn is not None or bool(stopped_tasks) or bool(stopped_canvas)


def state(sid: str) -> str:
    turn = active(sid)
    if turn:
        return 'completed' if turn.delivered.is_set() else 'timeout' if turn.timed_out.is_set() else 'running'
    from .agent import load_events
    return state_of_events(load_events(sid))


def deadline_delivered(events: list[dict]) -> bool:
    """截止完成不被晚到工具/任务事件覆盖；新用户轮次不借上一轮结果。"""
    for event in reversed(events):
        if event.get('type') == 'user':
            break
        if (event.get('type') == 'assistant' and event.get('final')
                and event.get('delivery_deadline') is True):
            return True
    return False


def state_of_events(events: list[dict]) -> str:
    """只看已落盘历史的终态判定（不含本进程内存里的执行中轮次）。"""
    if deadline_delivered(events):
        return 'completed'
    for event in reversed(events):
        kind = event.get('type')
        if kind == 'assistant':
            reason = event.get('stop_reason')
            if reason in ('paused', 'stopped', 'timeout'):
                return reason
            text = str(event.get('text') or '').strip()
            if text == PAUSE_TEXT:
                return 'paused'
            if text == '（已停止）':
                return 'stopped'
            return 'completed' if event.get('final') else 'interrupted'
        if kind == 'error':
            return 'failed'
        if kind in ('user', 'tool'):
            return 'interrupted'
    return 'empty'


def can_continue(sid: str) -> bool:
    return state(sid) in ('paused', 'interrupted')
