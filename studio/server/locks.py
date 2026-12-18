"""进程内锁占位：单实例自托管部署不需要跨实例互斥。

保留原接口（hold_task/hold_session/hold_job、NO_LOCK、LockBusy、LockUnavailable），
所有 hold_* 直接返回 NO_LOCK；重复执行的判据仍是任务/会话的实例归属与在飞标记。
"""
from __future__ import annotations


class LockBusy(Exception):
    """锁被其他实例持有（单实例部署下不会出现）。"""


class LockUnavailable(Exception):
    """锁服务不可用（单实例部署下不会出现）。"""


class NoLock:
    """无锁占位句柄：owner 恒真，release 空操作。"""

    degraded = False

    def owner(self) -> bool:
        return True

    def release(self) -> None:
        return None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.release()
        return False


NO_LOCK = NoLock()


def hold_task(tid: str):
    return NO_LOCK


def hold_session(sid: str):
    return NO_LOCK


def hold_job(job: str):
    return NO_LOCK
