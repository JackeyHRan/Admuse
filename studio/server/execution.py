"""可信执行授权与恢复记录。"""
from __future__ import annotations

import contextvars
import fcntl
import hashlib
import os
import re
import secrets
import threading
import functools
import time
from contextlib import contextmanager
from pathlib import Path

from . import user_config
from .common import ROOT, session_dir

CURRENT_USER = contextvars.ContextVar('studio_current_user', default='')
CURRENT_PARENT = contextvars.ContextVar('studio_parent_execution', default='')
CURRENT_AUTH_METHOD = contextvars.ContextVar('studio_current_auth_method', default='')
_LEASES = {}
_LEASE_LOCK = threading.Lock()


def require_user(user: str | None = None) -> str:
    actor = user or CURRENT_USER.get()
    if not user_config.active(actor):
        raise PermissionError('需要有效的执行身份')
    return user_config.user_id(actor)


def records_dir() -> Path:
    return user_config.PRIVATE_ROOT / 'executions'


def _host_development(user: str, sid: str, job: Path, purpose: str) -> bool:
    if purpose != 'production' or not sid or not user_config.dev_mode(user):
        return False
    from .common import session_group_of, samples_dir
    directory = session_dir(sid)
    if directory is None or session_group_of(directory) != 'front':
        return False
    return job.parent in ((ROOT / 'production' / 'jobs').resolve(), samples_dir().resolve())


def member_job_scope() -> bool:
    """成员只挂本单的开关；关掉时成员按整树挂载（等同旧行为）。"""
    return (os.environ.get('STUDIO_MEMBER_JOB_SCOPE') or '').strip().lower() not in ('0', 'off', 'false')


def restricted_actor(user: str, sid: str) -> str:
    """成员归属标识：前台会话且未开开发模式时返回登录名，其余返回空串（不限制）。

    技能可见范围与沙箱范围共用这一处判定：分组会话（api）、服务主体与
    开发者一律不受限，避免同一个人在不同入口看到不同技能集。"""
    actor = str(user or '').strip()
    if not actor or not sid or user_config.dev_mode(actor):
        return ''
    from .common import session_group_of
    directory = session_dir(sid)
    return actor if directory is not None and session_group_of(directory) == 'front' else ''


def _is_service(actor: str, auth_method: str = '') -> bool:
    eff = str(auth_method or CURRENT_AUTH_METHOD.get() or '').strip().lower()
    if eff == 'service':
        return True
    if eff in ('token', 'local', 'execution'):
        return False
    service_user = user_config.provider_env('STUDIO_SERVICE_USER') or 'studio-api'
    if actor == service_user:
        return True
    return False


def _space(user: str, sid: str, purpose: str, *, job: Path | None = None, auth_method: str = '') -> str:
    """沙箱挂载范围：member 只见本单、技能只挂自己与团队平铺；team 与开发者一致。

    「前台会话 + 未开开发模式」或「无会话（sid=''）且在平铺前台工单上的普通人身份生产执行」
    均为成员范围；分组会话（api）、样本、服务/RPC 主体与非生产用途恒为 team。
    范围在执行创建时固化，回合中途切换开发模式不会让同一执行时宽时窄。
    """
    if purpose != 'production' or not member_job_scope():
        return 'team'
    if restricted_actor(user, sid):
        return 'member'
    actor = str(user or '').strip()
    if not sid and actor and not user_config.dev_mode(actor) and not _is_service(actor, auth_method):
        if job is None:
            return 'member'
        jobs = (ROOT / 'production' / 'jobs').resolve()
        resolved = job.resolve()
        if resolved.is_relative_to(jobs) and len(resolved.relative_to(jobs).parts) == 1:
            return 'member'
    return 'team'


def create(user: str, sid: str, job: Path, *, purpose: str = 'production', network: bool = True, bwrap: bool = True, auth_method: str | None = None) -> str:
    actor = require_user(user)
    job = job.resolve()
    bwrap = bool(bwrap) or not _host_development(actor, sid, job, purpose)
    jobs = (ROOT / 'production' / 'jobs').resolve()
    from .common import is_job_name, samples_dir, session_group_of
    samples = samples_dir().resolve()
    is_safe_custom_inspect = (
        purpose == 'inspect'
        and job.name not in ('api', 'legacy')
        and bool(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{1,79}', job.name or ''))
    )
    sample = job.parent == samples and (is_job_name(job.name) or is_safe_custom_inspect)
    if not sample and (not job.is_relative_to(jobs) or job == jobs and purpose != 'catalog'):
        raise PermissionError('执行必须绑定工单')
    relative = () if sample else job.relative_to(jobs).parts
    # 分组白名单与 store.JOB_GROUPS 对齐（front=平铺根无前缀）
    if not sample and purpose != 'catalog' and (len(relative) not in (1, 2) or len(relative) == 2 and relative[0] != 'api'):
        raise PermissionError('工单路径无效')
    if purpose != 'catalog' and not is_job_name(job.name) and not (is_safe_custom_inspect and (sample or len(relative) == 1)):
        raise PermissionError('工单号无效')
    parent_id = CURRENT_PARENT.get()
    parent = load(parent_id) if parent_id else None
    if parent and parent['user'] != actor:
        raise PermissionError('子执行身份不匹配')
    eff_auth = str(auth_method if auth_method is not None else CURRENT_AUTH_METHOD.get() or '').strip().lower()
    if parent is not None:
        eff_auth = 'execution'
    sd = session_dir(sid) if sid else None
    sess_group = session_group_of(sd) if sd is not None else ''
    identifier = secrets.token_hex(16)
    user_config.atomic_json(records_dir() / f'{identifier}.json', {
        'id': identifier, 'user': actor, 'sid': sid, 'job': str(job),
        'sample': job.name if sample else '', 'purpose': purpose, 'revoked': False,
        'network': bool(network), 'bwrap': bool(bwrap),
        'space': _space(actor, sid, purpose, job=job, auth_method=eff_auth),
        'auth_method': eff_auth, 'session_group': sess_group,
        'resources': user_config.read_config(user_config.PRIVATE_ROOT / 'access.json').get('resources', []),
    })
    return identifier


def _derive(record: dict, *, drop: tuple[str, ...] = (), **overrides) -> str:
    """派生一条新执行记录：权限（沙箱开关、space、网络、资源）原样继承父执行，只改生命周期字段。"""
    child = secrets.token_hex(16)
    derived = {**record, 'id': child, **overrides}
    for key in drop:
        derived.pop(key, None)
    user_config.atomic_json(records_dir() / f'{child}.json', derived)
    return child


def fork_shell(identifier: str) -> str:
    """shell 任务独立计生命周期，权限与当前执行完全一致。"""
    record = load(identifier)
    if record.get("purpose") != "production" or record.get("finished"):
        raise PermissionError("本轮执行授权已结束。")
    return _derive(record, drop=("model",))


def load(identifier: str) -> dict:
    if len(identifier) != 32 or any(c not in '0123456789abcdef' for c in identifier):
        raise PermissionError('执行授权无效')
    record = user_config.read_config(records_dir() / f'{identifier}.json', max_bytes=16 * 1024 * 1024)
    if record.get('id') != identifier or record.get('revoked'):
        raise PermissionError('执行授权已失效')
    actor = require_user(record.get('user'))
    if not record.get('bwrap', True) and not _host_development(
            actor, str(record.get('sid') or ''), Path(record['job']).resolve(),
            str(record.get('purpose') or '')):
        raise PermissionError('宿主开发执行仅限管理员授权且开启开发模式的前台会话，请重新发起受限执行')
    return record


def save_model(identifier: str, key: str, config: dict) -> None:
    record = load(identifier)
    record['model'] = {'key': key, 'config': dict(config)}
    user_config.atomic_json(records_dir() / f'{identifier}.json', record)


def save_binding(kind: str, key: str, identifier: str) -> None:
    load(identifier)
    digest = hashlib.sha256(key.encode()).hexdigest()
    user_config.atomic_json(user_config.PRIVATE_ROOT / 'bindings' / kind / f'{digest}.json', {'execution': identifier})


def binding(kind: str, key: str) -> str:
    digest = hashlib.sha256(key.encode()).hexdigest()
    record = user_config.read_config(user_config.PRIVATE_ROOT / 'bindings' / kind / f'{digest}.json')
    identifier = str(record.get('execution') or '')
    load(identifier)
    return identifier


def save_actor(kind: str, key: str, user: str) -> None:
    digest = hashlib.sha256(key.encode()).hexdigest()
    path = user_config.PRIVATE_ROOT / 'actors' / kind / f'{digest}.json'
    record = user_config.read_config(path, max_bytes=16 * 1024 * 1024)
    record['user'] = require_user(user)
    user_config.atomic_json(path, record)


def actor_record(kind: str, key: str) -> dict:
    digest = hashlib.sha256(key.encode()).hexdigest()
    record = user_config.read_config(user_config.PRIVATE_ROOT / 'actors' / kind / f'{digest}.json', max_bytes=16 * 1024 * 1024)
    record['user'] = require_user(record.get('user') or '')
    return record


def actor_binding(kind: str, key: str) -> str:
    return actor_record(kind, key)['user']


def save_job_owner(job_id: str, user: str) -> None:
    jid = str(job_id or '').strip()
    if not jid:
        return
    save_actor('job_owner', jid, user)


def job_owner(job_id: str) -> str:
    jid = str(job_id or '').strip()
    if not jid:
        return ''
    try:
        return str(actor_record('job_owner', jid).get('user') or '').strip()
    except PermissionError:
        return ''


def save_session_job(sid: str, user: str, job_id: str, *, group: str = '') -> None:
    sid_s = str(sid or '').strip()
    jid = str(job_id or '').strip()
    if not sid_s or not jid:
        return
    actor = require_user(user)
    eff_group = str(group or '').strip()
    if not eff_group:
        from .common import session_group_of
        sd = session_dir(sid_s)
        eff_group = session_group_of(sd) if sd is not None else ''
    digest = hashlib.sha256(sid_s.encode()).hexdigest()
    path = user_config.PRIVATE_ROOT / 'actors' / 'session_job' / f'{digest}.json'
    user_config.atomic_json(path, {'user': actor, 'job': jid, 'group': eff_group})


def session_job_binding(sid: str, *, require_front: bool = False) -> tuple[str, str]:
    sid_s = str(sid or '').strip()
    if not sid_s:
        return '', ''
    digest = hashlib.sha256(sid_s.encode()).hexdigest()
    path = user_config.PRIVATE_ROOT / 'actors' / 'session_job' / f'{digest}.json'
    record = user_config.read_config(path, max_bytes=16 * 1024 * 1024)
    actor = str(record.get('user') or '').strip()
    jid = str(record.get('job') or '').strip()
    if not actor or not jid or not user_config.active(actor):
        return '', ''
    if require_front:
        rec_group = str(record.get('group') or '').strip()
        if rec_group and rec_group != 'front':
            return '', ''
        from .common import session_group_of
        sd = session_dir(sid_s)
        if sd is not None and session_group_of(sd) != 'front':
            return '', ''
        if not rec_group and sd is None:
            return '', ''
    return actor, jid


def for_file(path: Path, *, user: str | None = None, sid: str = '', purpose: str = 'production', network: bool = True, bwrap: bool = True, auth_method: str | None = None):
    from .sandbox import FsSandbox
    identifier = create(require_user(user), sid, path.resolve().parent, purpose=purpose, network=network, bwrap=bwrap, auth_method=auth_method)
    return FsSandbox.from_execution(identifier)


# 工单租约被占用时对外说的「正在干什么」：同一工单目录只允许一个执行，
# 撞上的可能是渲染/生成/会话回合/画布编辑里的任意一种（不只是渲染）。
LEASE_BUSY = {'render': '渲染中', 'generate': '镜头生成中', 'chat': '会话回合中',
              'canvas': '画布编辑中'}
LEASE_BUSY_DEFAULT = '其他任务'


def _busy_text(code: str) -> str:
    return LEASE_BUSY.get(str(code or ''), LEASE_BUSY_DEFAULT)


def _lease_holder(fd: int) -> str:
    """跨进程时从锁文件里读占用方写下的用途（读不到就按「其他任务」）。"""
    try:
        return os.pread(fd, 32, 0).decode('utf-8', 'ignore').strip()
    except OSError:
        return ''


def _lease_message(code: str) -> str:
    return f'工单还在{_busy_text(code)}，请稍后再试'


@contextmanager
def job_lease(path: Path, identifier: str, busy: str = ''):
    """同一工单目录互斥（跨线程 + 跨进程）。`busy` 说明本次占用在做什么，供占用提示用。"""
    path = path.resolve()
    if len(identifier) == 32 and all(c in '0123456789abcdef' for c in identifier):
        record = user_config.read_config(records_dir() / f'{identifier}.json', max_bytes=16 * 1024 * 1024)
        if record.get('job') == str(path):
            identifier = record.get('lease') or identifier
    key = hashlib.sha256(str(path).encode()).hexdigest()
    with _LEASE_LOCK:
        current = _LEASES.get(key)
        if current:
            if current['id'] != identifier:
                raise PermissionError(_lease_message(current.get('busy', '')))
            current['count'] += 1
        else:
            directory = user_config.PRIVATE_ROOT / 'leases'
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            fd = os.open(directory / f'{key}.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                holder = _lease_holder(fd)      # 另一进程占着：它自己写下的用途
                os.close(fd)
                raise PermissionError(_lease_message(holder))
            os.ftruncate(fd, 0)
            os.lseek(fd, 0, os.SEEK_SET)
            os.write(fd, str(busy or '').encode('utf-8'))
            _LEASES[key] = {'id': identifier, 'fd': fd, 'count': 1, 'busy': str(busy or '')}
    try:
        yield
    finally:
        with _LEASE_LOCK:
            current = _LEASES[key]
            current['count'] -= 1
            if not current['count']:
                os.close(current['fd'])
                del _LEASES[key]


def held(fn, sandbox, busy: str = ''):
    """只拿工单租约，不结束执行记录。

    任务借用某个回合的 sandbox（execution_id 来自 ctx['fsb']）跑生成/渲染时用它：
    那个 execution 归回合所有，由回合结束时 finish；任务结束时提前标记 finished
    会让同一回合后续的子 Agent 派生、媒体链接等 /studio-api 调用全部被判
    「子 Agent 执行授权拒绝」。"""
    @functools.wraps(fn)
    def run(*args, **kwargs):
        with job_lease(sandbox.job, sandbox.id, busy):
            return fn(*args, **kwargs)
    return run


def leased(fn, sandbox, busy: str = ''):
    @functools.wraps(fn)
    def run(*args, **kwargs):
        try:
            with job_lease(sandbox.job, sandbox.id, busy):
                result = fn(*args, **kwargs)
            finish(sandbox.id, 'done')
            return result
        except BaseException:
            finish(sandbox.id, 'failed')
            raise
    return run


def finish(identifier: str, status: str) -> None:
    record = user_config.read_config(records_dir() / f"{identifier}.json", max_bytes=16 * 1024 * 1024)
    if record.get("id") != identifier:
        raise PermissionError("执行记录无效")
    record['finished'] = time.time()
    record['status'] = status
    user_config.atomic_json(records_dir() / f'{identifier}.json', record)


def _job_busy(job: str) -> bool:
    """该工单目录上是否还有执行在跑（本进程持着租约，或别的进程持着锁文件）。

    租约本来就是「同一工单目录互斥」，所以探锁就是探占用：锁文件按工单哈希命名，
    不用扫目录。判断不了的时候按「在用」算，宁可不删。"""
    try:
        key = hashlib.sha256(str(Path(job).resolve()).encode()).hexdigest()
    except (OSError, ValueError, TypeError):
        return True
    with _LEASE_LOCK:
        if key in _LEASES:
            return True
    try:
        fd = os.open(user_config.PRIVATE_ROOT / 'leases' / f'{key}.lock', os.O_RDWR | os.O_NOFOLLOW)
    except OSError:
        return False                     # 没锁文件 = 这个工单从没被占用
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except OSError:
        return True
    else:
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    finally:
        os.close(fd)


def cleanup() -> None:
    """清掉过期执行的本机临时目录与 cgroup。

    只列举本机临时目录（`/tmp/studio-executions`，本地盘），**不扫共享盘**：
    旧实现在 `production/studio/tasks` 与 `.studio-private/executions` 上 glob 后逐条
    读 JSON（3.4 万 + 2 万文件、实测单文件 ~100ms，一轮近一小时），清理本身
    就成了压在 ceph 上的负担，还会把每 8s 一轮的会话索引刷新堵死。

    候选：临时目录 24 小时没动过（本机 stat）且执行记录文件也 24 小时没写过
    （共享盘 1 次 stat）；工单上还有租约的跳过（可能被任务借用）。每轮最多处理
    `_CLEANUP_BATCH` 个，按目录时间从旧到新，历史积压分轮排，不一次性砸盘。"""
    import shutil
    root = Path(os.environ.get('STUDIO_EXECUTION_TMP', '/tmp/studio-executions'))
    now = time.time()
    entries = []
    try:
        with os.scandir(root) as listing:
            for entry in listing:
                if len(entry.name) != 32:
                    continue
                try:
                    if not entry.is_dir(follow_symlinks=False):
                        continue
                    entries.append((entry.stat(follow_symlinks=False).st_mtime, entry.name))
                except OSError:
                    continue
    except OSError:
        return
    entries.sort()
    for mt, identifier in entries[:_CLEANUP_BATCH]:
        if now - mt < _CLEANUP_IDLE:
            break                        # 后面的更晚，本轮不用再看
        record_path = records_dir() / f'{identifier}.json'
        try:
            record_mt = record_path.stat().st_mtime
        except FileNotFoundError:
            record_mt = None             # 记录已不在 = 授权早删除，目录没人能再用
        except OSError:
            continue
        if record_mt is not None:
            if now - record_mt < _CLEANUP_IDLE:
                continue
            record = user_config.read_config(record_path, max_bytes=16 * 1024 * 1024)
            if record.get('id') != identifier:
                continue                 # 记录对不上：不动现场
            if record.get('job') and _job_busy(record['job']):
                continue                 # 工单还在跑（任务借用同一个 sandbox）
        shutil.rmtree(root / identifier, ignore_errors=True)
        group = Path(os.environ.get('STUDIO_CGROUP_ROOT', '/sys/fs/cgroup/studio')) / identifier
        try:
            group.rmdir()
        except OSError:
            pass
    _cleanup_session_tmp(now)


def _cleanup_session_tmp(now: float) -> None:
    """兜底回收沙箱 `/tmp`（`STUDIO_SESSION_TMP/<sid>`）。

    正常路径是删会话时当场清；这里只管服务停过、会话目录被其他方式删掉后
    留下的孤儿：目录静默 `_SESSION_TMP_IDLE` 就当无人使用。只列本机目录，
    一天最多跑一轮（执行目录清理是一小时一轮，没必要跟着刷）。
    """
    global _SESSION_TMP_AT
    if now - _SESSION_TMP_AT < _SESSION_TMP_EVERY:
        return
    _SESSION_TMP_AT = now
    import shutil
    from .sandbox import SESSION_TMP_ROOT
    try:
        with os.scandir(SESSION_TMP_ROOT) as listing:
            entries = [(e.stat(follow_symlinks=False).st_mtime, e.name) for e in listing
                       if e.is_dir(follow_symlinks=False)]
    except OSError:
        return
    for mt, name in entries:
        if now - mt >= _SESSION_TMP_IDLE:
            shutil.rmtree(SESSION_TMP_ROOT / name, ignore_errors=True)


def drafts(sid: str) -> Path:
    sd = session_dir(sid)
    if sd is None:
        raise PermissionError('会话不存在')
    return sd / 'work'


def catalog():
    from .sandbox import FsSandbox
    actor = CURRENT_USER.get() or "studio-catalog"
    identifier = create(actor, "", ROOT / "production/jobs", purpose="catalog")
    return FsSandbox.from_execution(identifier)


_CLEANUP_AT = 0.0
_CLEANUP_LOCK = threading.Lock()
_CLEANUP_IDLE = 86400          # 临时目录与执行记录都 1 天没动过才算候选
_CLEANUP_BATCH = 800           # 每轮最多处理多少个（历史积压分轮排，别一次扫一片）
_SESSION_TMP_AT = 0.0          # 会话 /tmp 兜底上次跑的时间（一天一轮）
_SESSION_TMP_EVERY = 86400     # 兜底扫描频率；只列本机目录，但仍不必跟着一小时一轮
_SESSION_TMP_IDLE = 3 * 86400   # 会话已删但 /tmp 残骸留下的兜底回收时间


def maybe_cleanup():
    """每小时清一次过期执行目录。任务/执行记录在共享盘上有数万条，一轮清理要读
    几十分钟；时间戳在**跑完**后再更新，慢清理结束后不会被立刻再排一遍。"""
    global _CLEANUP_AT
    if time.monotonic() - _CLEANUP_AT < 3600:
        return
    if not _CLEANUP_LOCK.acquire(blocking=False):
        return
    try:
        cleanup()
    finally:
        _CLEANUP_AT = time.monotonic()
        _CLEANUP_LOCK.release()
