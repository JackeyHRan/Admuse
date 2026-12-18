"""Host deployment mode, independent of operating system and request metadata."""
import math
import os


def local_development():
    mode = os.environ.get('STUDIO_MODE', 'local-dev')
    if mode not in ('hosted', 'local-dev'):
        raise RuntimeError('STUDIO_MODE must be hosted or local-dev')
    return mode == 'local-dev'


def recover_running():
    """本实例是否负责「拉起还在运行的会话/任务」（重启恢复）。

    开启时只标记和恢复本实例的普通会话及生产任务；关闭时不写恢复标记、
    不自动恢复，也不接管其他实例。
    """
    return os.environ.get('STUDIO_RECOVER_RUNNING', '').strip().lower() in ('1', 'true', 'yes', 'on')


def _positive_seconds(name: str, default: str) -> float:
    try:
        seconds = float(os.environ.get(name, default))
    except ValueError:
        raise ValueError(f'{name} 必须为正有限秒数') from None
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError(f'{name} 必须为正有限秒数')
    return seconds


def api_session_timeout_s() -> float | None:
    """api 分组会话总时限（可选）；未设置返回 None。"""
    if not os.environ.get('STUDIO_API_SESSION_TIMEOUT_S'):
        return None
    return _positive_seconds('STUDIO_API_SESSION_TIMEOUT_S', '0')


def api_caller_lease_s() -> float | None:
    """api 调用方超过这个时长没查询进度就判定失联、停掉本轮（可选）；未设置返回 None。"""
    if not os.environ.get('STUDIO_API_CALLER_LEASE_S'):
        return None
    return _positive_seconds('STUDIO_API_CALLER_LEASE_S', '0')


def auth_required():
    """需要 Bearer 令牌：设置了 ADMUSE_STUDIO_TOKEN、hosted 模式或 STUDIO_AUTH_REQUIRED=1。"""
    return (bool(os.environ.get('ADMUSE_STUDIO_TOKEN')) or not local_development()
            or os.environ.get('STUDIO_AUTH_REQUIRED') == '1')
