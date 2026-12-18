"""个人模型配置与服务私有凭据。"""
from __future__ import annotations

import fcntl
import copy
import threading
import hashlib
import ipaddress
import json
import os
import re
import secrets
import socket
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

from .common import ROOT
from .runtime import auth_required

# 私有根可能经宿主软链/别名配置（逻辑 PWD 形）：折 canonical 后与 ROOT 派生路径同源，
# 沙箱的可读区与敏感路径判定才不会被同一目录的两份字符串误导。
PRIVATE_ROOT = Path(os.environ.get('STUDIO_PRIVATE_ROOT', str(ROOT / '.studio-private'))).resolve()
SETTINGS_ROOT = ROOT / 'production' / 'studio' / 'user-settings'
LEGACY_FILE = Path(__file__).parent / 'users.json'
_USER_RE = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}')
_CONFIG_MEMO = {}
_CONFIG_LOCK = threading.Lock()
_ENV_MEMO = {"fingerprint": None, "values": {}}
_MODEL_RE = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,95}')


def user_id(user: str) -> str:
    if not isinstance(user, str) or not _USER_RE.fullmatch(user):
        raise ValueError('无效的可信用户标识')
    return user


def atomic_json(path: Path, value: dict, mode: int = 0o600) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.is_symlink() or any(p.is_symlink() for p in path.parents if p != ROOT.parent):
        # 仅检查配置目录内的链接。
        base = PRIVATE_ROOT if path.is_relative_to(PRIVATE_ROOT) else SETTINGS_ROOT
        for parent in [path, *path.parents]:
            if parent == base.parent:
                break
            if parent.is_symlink():
                raise ValueError('配置路径不允许软链接')
    fd, tmp = tempfile.mkstemp(prefix='.config-', dir=path.parent)
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(value, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def read_config(path: Path, max_bytes: int = 1024 * 1024) -> dict:
    import stat
    try:
        info = os.stat(path, follow_symlinks=False)
    except FileNotFoundError:
        return {}
    if not stat.S_ISREG(info.st_mode) or info.st_size > max_bytes:
        raise ValueError('无效的配置文件')
    fingerprint = (info.st_ino, info.st_mtime_ns, info.st_size)
    with _CONFIG_LOCK:
        cached = _CONFIG_MEMO.get(str(path))
        if cached and cached[0] == fingerprint:
            return copy.deepcopy(cached[1])
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'r', encoding='utf-8') as f:
        text = f.read(max_bytes + 1)
        if len(text.encode()) > max_bytes:
            raise ValueError('配置文件过大')
        value = json.loads(text)
    if not isinstance(value, dict):
        raise ValueError('配置必须是对象')
    with _CONFIG_LOCK:
        if fingerprint[2] <= 2 * 1024 * 1024:
            if len(_CONFIG_MEMO) >= 64:
                _CONFIG_MEMO.clear()
            _CONFIG_MEMO[str(path)] = (fingerprint, value)
    return copy.deepcopy(value)


@contextmanager
def config_lock(name: str):
    PRIVATE_ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(PRIVATE_ROOT / f'.{name}.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def profile_dir(user: str) -> Path:
    return SETTINGS_ROOT / user_id(user)


def _credentials(user: str) -> Path:
    return PRIVATE_ROOT / 'credentials' / f'{user_id(user)}.json'


def migrate() -> None:
    for name, value in read_config(PRIVATE_ROOT / 'providers.json').items():
        if isinstance(value, str):
            os.environ.setdefault(name, value)
    marker = PRIVATE_ROOT / 'config-ready.json'
    if marker.is_file():
        return
    with config_lock('migration'):
        if marker.is_file():
            return
        raw = read_config(LEGACY_FILE)
        for user, spec in raw.items():
            if user.startswith('_') or not isinstance(spec, dict):
                continue
            user_id(user)
            models, credentials = [], {}
            for model in spec.get('models') or []:
                if not isinstance(model, dict):
                    continue
                m = dict(model)
                key = str(m.pop('api_key', '') or '')
                key_env = str(m.pop('api_key_env', '') or '')
                if key_env and not key:
                    key = os.environ.get(key_env, '')
                    if not key:
                        key = provider_env(key_env)
                m.pop('key_env', None)
                mkey = str(m.get('key') or m.get('model') or '')
                if not _MODEL_RE.fullmatch(mkey):
                    mkey = 'model-' + hashlib.sha256(mkey.encode()).hexdigest()[:16]
                m['key'] = mkey
                if key and key != 'sk-noauth':
                    m['credential_ref'] = mkey
                    credentials[mkey] = {'key': key, 'base': str(m.get('base') or '').rstrip('/')}
                else:
                    m['auth'] = 'none' if key == 'sk-noauth' else 'required'
                models.append(m)
            if not _credentials(user).exists():
                atomic_json(_credentials(user), credentials)
            dst = profile_dir(user) / 'models.json'
            if not dst.exists():
                atomic_json(dst, {'models': models})
        access = PRIVATE_ROOT / 'access.json'
        if not access.exists():
            atomic_json(access, {'owners': list((raw.get('_tiers') or {}).get('owner') or []), 'disabled': [],
                                'model_endpoints': sorted({str(m.get('base') or '').rstrip('/') for name,spec in raw.items() if not name.startswith('_') and isinstance(spec, dict) for m in spec.get('models', []) if isinstance(m, dict) and m.get('base')}),
                                'resources': []})
        atomic_json(marker, {'ready': True})
        if LEGACY_FILE.exists():
            LEGACY_FILE.unlink()


def active(user: str) -> bool:
    if not user:
        return False
    try:
        uid = user_id(user).lower()
        disabled = {str(x).strip().lower() for x in (read_config(PRIVATE_ROOT / 'access.json').get('disabled') or []) if str(x).strip()}
        return uid not in disabled
    except (ValueError, OSError):
        return False


_INITIAL_PRIVATE_ROOT = PRIVATE_ROOT
DEV_MODE_FILE = PRIVATE_ROOT / 'dev_mode_users.txt'
_DEV_MODE_MEMO = {"path": None, "fp": None, "value": (frozenset(), frozenset())}
_DEV_MODE_LOCK = threading.Lock()


def _dev_mode_file() -> Path:
    """兼容测试 monkeypatch PRIVATE_ROOT 或直接替换 DEV_MODE_FILE。"""
    if DEV_MODE_FILE != _INITIAL_PRIVATE_ROOT / 'dev_mode_users.txt':
        return DEV_MODE_FILE
    return PRIVATE_ROOT / 'dev_mode_users.txt'


def _read_dev_mode_file() -> tuple[frozenset, frozenset]:
    """读 dev_mode_users.txt：一行一用户=授权，-用户=主动关闭，# 注释。
    mtime+size 缓存；返回 (授权集, 关闭集)。"""
    global _DEV_MODE_MEMO
    path = _dev_mode_file()
    try:
        info = path.stat()
        fp = (info.st_ino, info.st_mtime_ns, info.st_size)
    except OSError:
        fp = None
    with _DEV_MODE_LOCK:
        if path != _DEV_MODE_MEMO["path"] or fp != _DEV_MODE_MEMO["fp"]:
            allowed, off = set(), set()
            try:
                for line in path.read_text(encoding='utf-8').splitlines():
                    line = line.strip()
                    if not line or line.startswith('#'):
                        continue
                    if line.startswith('-'):
                        name = line[1:].strip().lower()
                        if name:
                            off.add(name)
                    else:
                        allowed.add(line.lower())
            except OSError:
                allowed, off = set(), set()
            _DEV_MODE_MEMO = {"path": path, "fp": fp, "value": (frozenset(allowed), frozenset(off))}
        return _DEV_MODE_MEMO["value"]


def dev_mode_lists() -> tuple[list[str], list[str]]:
    """返回 (已授权开发模式的账号列表, 主动暂停开发模式的账号列表)。"""
    allowed, off = _read_dev_mode_file()
    return sorted(allowed), sorted(off & allowed)


def bwrap_optional(user: str) -> bool:
    """私有名单授予用户级开发开关，执行入口另校验前台会话范围。"""
    if not user:
        return False
    try:
        allowed, _off = _read_dev_mode_file()
        uid = user_id(user).lower()
        local = (not auth_required()
                 and os.environ.get('STUDIO_HOST', '127.0.0.1') in ('127.0.0.1', 'localhost', '::1')
                 and uid == local_user().lower())
        return local or uid in allowed
    except ValueError:
        return False


def dev_mode_paused(user: str) -> bool:
    """该用户是否在开发授权名单内且主动关闭了开发开关（用于预览普通成员视角）。"""
    if not user:
        return False
    try:
        _allowed, off = _read_dev_mode_file()
        return bwrap_optional(user) and user_id(user).lower() in off
    except ValueError:
        return False


def dev_mode(user: str) -> bool:
    """用户级开发模式（全局开关，无会话级开关）：授权名单内默认开启，
    主动关闭者记 -用户名 行。开启仅允许前台会话使用宿主执行，其他分组始终受限。"""
    if not bwrap_optional(user):
        return False
    _allowed, off = _read_dev_mode_file()
    return user_id(user).lower() not in off


def _write_dev_mode_lines(target: Path, lines: list[str]) -> None:
    global _DEV_MODE_MEMO
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, tmp = tempfile.mkstemp(prefix='.devmode-', dir=target.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines) + ('\n' if lines else ''))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    with _DEV_MODE_LOCK:
        _DEV_MODE_MEMO["fp"] = None


@contextmanager
def _shared_file_lock(target: Path):
    """在共享目标文件真身旁持稳定锁：多实例经软链指向同一份名单时共用同一把锁。"""
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock_path = target.parent / f'.{target.name}.lock'
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)


def set_dev_mode(user: str, enabled: bool) -> None:
    """改自己的全局开发开关；重写 dev_mode_users.txt（开=移除 -行，关=追加）。
    经 resolve() 在共享真身旁加锁并原子写，避免多实例并发覆盖。"""
    if not bwrap_optional(user):
        raise PermissionError('开发模式需要管理员名单授权，且仅适用于前台会话')
    uid = user_id(user).lower()
    target = _dev_mode_file().resolve()
    with _shared_file_lock(target):
        try:
            lines = target.read_text(encoding='utf-8').splitlines()
        except OSError:
            lines = []
        # 持锁后再核对一次授权：防止管理员刚撤销授权时被个人开关写回旧快照
        if not any(l.strip().lower() == uid for l in lines):
            raise PermissionError('开发模式需要管理员名单授权，且仅适用于前台会话')
        marker = f'-{uid}'
        if enabled:
            lines = [l for l in lines if l.strip().lower() != marker]
        elif not any(l.strip().lower() == marker for l in lines):
            lines.append(marker)
        _write_dev_mode_lines(target, lines)


def set_dev_mode_access(user: str, *, authorized: bool | None = None, paused: bool | None = None) -> None:
    """管理员维护 dev_mode_users.txt 的授权与暂停标记（保留注释行、共享真身锁与软链共享）。"""
    uid = user_id(user).lower()
    marker = f'-{uid}'
    target = _dev_mode_file().resolve()
    with _shared_file_lock(target):
        try:
            lines = target.read_text(encoding='utf-8').splitlines()
        except OSError:
            lines = []
        has_auth = any(l.strip().lower() == uid for l in lines)
        if authorized is False:
            lines = [l for l in lines if l.strip().lower() not in (uid, marker)]
        else:
            if authorized is True and not has_auth:
                lines.append(uid)
                has_auth = True
            if paused is True and has_auth:
                if not any(l.strip().lower() == marker for l in lines):
                    lines.append(marker)
            elif paused is False:
                lines = [l for l in lines if l.strip().lower() != marker]
        _write_dev_mode_lines(target, lines)


def owner(user: str) -> bool:
    if not user:
        return False
    try:
        uid = user_id(user).lower()
        owners = {str(x).strip().lower() for x in (read_config(PRIVATE_ROOT / 'access.json').get('owners') or []) if str(x).strip()}
        return uid in owners and active(user)
    except (ValueError, OSError):
        return False



def profile(user: str) -> dict:
    d = profile_dir(user)
    if d.is_symlink():
        raise ValueError('配置目录不允许软链接')
    return read_config(d / 'models.json') or {'models': []}


def credentials(user: str, model: dict) -> str:
    if model.get('auth') == 'none':
        return ''
    ref = str(model.get('credential_ref') or '')
    cred = read_config(_credentials(user)).get(ref) or {}
    if not cred.get('key') or cred.get('base') != str(model.get('base') or '').rstrip('/'):
        raise ValueError('个人模型缺少匹配的凭据，请重新配置 key')
    return str(cred['key'])


def validate_model(model: dict) -> dict:
    allowed = {'key', 'label', 'base', 'model', 'contextWindow', 'maxTokens', 'reasoning_effort',
               'stream_only', 'reasoning_via_object', 'image', 'video', 'credential_ref', 'auth',
               'api', 'thinking', 'mid_convo_system', 'video_inline_mb'}
    if set(model) - allowed:
        raise ValueError('模型配置包含未允许的字段')
    m = dict(model)
    if not _MODEL_RE.fullmatch(str(m.get('key') or '')) or not str(m.get('model') or '').strip():
        raise ValueError('模型 key 或 model 无效')
    url = urlsplit(str(m.get('base') or ''))
    if url.scheme not in ('https', 'http') or not url.hostname or url.username or url.password or url.query or url.fragment:
        raise ValueError('无效的模型端点')
    from urllib.parse import unquote
    if any(part in ('.', '..') for part in unquote(url.path).split('/')) or '\\' in url.path:
        raise ValueError('端点路径无效')
    m['base'] = str(m['base']).rstrip('/')
    if m.get('video_inline_mb') is not None:
        try:
            mb = int(m['video_inline_mb'])
        except (TypeError, ValueError):
            raise ValueError('video_inline_mb 必须是整数（单位 MB）')
        if not 1 <= mb <= 512:
            raise ValueError('video_inline_mb 超出范围（1–512 MB）')
        m['video_inline_mb'] = mb
    for field, default, cap in [('contextWindow', 200000, 2000000), ('maxTokens', 32768, 262144)]:
        value = int(m.get(field) or default)
        if not 1 <= value <= cap:
            raise ValueError(f'{field} 超出范围')
        m[field] = value
    if m.get('auth', 'required') not in ('none', 'required'):
        raise ValueError('auth 仅支持 required 或 none')
    if m.get('api', 'chat') not in ('chat', 'responses', 'gemini'):
        raise ValueError('api 仅支持 chat、responses 或 gemini')
    th = m.get('thinking')
    if th is not None:
        if not isinstance(th, dict) or set(th) - {'type', 'budget_tokens', 'display'}:
            raise ValueError('thinking 仅支持 type/budget_tokens/display')
        th = copy.deepcopy(th)
        if th.get('type') not in ('adaptive', 'enabled'):
            raise ValueError('thinking.type 仅支持 adaptive 或 enabled')
        if th['type'] == 'enabled':
            try:
                budget = int(th.get('budget_tokens') or 0)
            except (TypeError, ValueError):
                raise ValueError('thinking.budget_tokens 无效')
            if budget < 1024:
                raise ValueError('thinking.budget_tokens 至少 1024')
            th['budget_tokens'] = budget
        else:
            th.pop('budget_tokens', None)
        if th.get('display') not in (None, 'summarized', 'omitted'):
            raise ValueError('thinking.display 仅支持 summarized 或 omitted')
        m['thinking'] = th
    return m


def save_profile(user: str, value: dict) -> dict:
    """整份模型列表落盘；只留仍被引用的凭据。"""
    if set(value) != {'models'} or not isinstance(value['models'], list) or len(value['models']) > 32:
        raise ValueError('配置只允许 models，最多 32 个模型')
    with config_lock('user-' + user_id(user)):
        old = read_config(_credentials(user))
        models = []
        seen = set()
        for entry in value['models']:
            m = dict(entry)
            key = m.pop('api_key', None)
            m.pop('credential_configured', None)
            m = validate_model(m)
            if m['key'] in seen:
                raise ValueError('模型 key 重复')
            seen.add(m['key'])
            if key is not None:
                if not isinstance(key, str) or len(key) > 8192:
                    raise ValueError('无效的 key')
                if key:
                    m['credential_ref'] = m['key']
                    old[m['key']] = {'key': key, 'base': m['base']}
                else:
                    old.pop(m['key'], None)
                    m.pop('credential_ref', None)
            elif m.get('credential_ref'):
                credentials(user, m)
            models.append(m)
        # 清理不再被引用的凭据：按模型 key 或 credential_ref 两种引用都算（一条凭据
        # 可以被非同名的模型共用，如 m1 引用 m1n），只按 key 清会把在用的删掉。
        refs = seen | {str(m['credential_ref']) for m in models if m.get('credential_ref')}
        atomic_json(_credentials(user), {k: v for k, v in old.items() if k in refs})
        _REDACT_KEYS.pop(user, None)
        atomic_json(profile_dir(user) / 'models.json', {'models': models})
    return public_profile(user)


def public_profile(user: str) -> dict:
    value = {'models': [validate_model(m) for m in profile(user).get('models') or []]}
    for m in value.get('models') or []:
        try:
            m['credential_configured'] = bool(credentials(user, m)) or m.get('auth') == 'none'
        except ValueError:
            m['credential_configured'] = False
    return value


def endpoint_addresses(base: str) -> list[str]:
    url = urlsplit(base)
    host = url.hostname
    if url.scheme not in ('https', 'http') or not host or url.username or url.password:
        raise ValueError('无效的端点')
    configured = read_config(PRIVATE_ROOT / 'access.json').get('model_endpoints', [])
    registered = any(base.startswith(str(endpoint).rstrip('/') + '/') or base == str(endpoint).rstrip('/') for endpoint in configured)
    addresses = sorted({r[4][0] for r in socket.getaddrinfo(host, url.port or (443 if url.scheme == 'https' else 80), type=socket.SOCK_STREAM)})
    if not addresses or (not registered and any(not ipaddress.ip_address(ip).is_global for ip in addresses)):
        raise ValueError('模型端点指向未授权网络')
    return addresses


def service_identity(headers) -> str | None:
    configured = provider_env('STUDIO_SERVICE_TOKEN')
    supplied = str(headers.get('authorization') or '').removeprefix('Bearer ')
    if configured and secrets.compare_digest(configured, supplied):
        return provider_env('STUDIO_SERVICE_USER') or 'studio-api'
    return None


def studio_token_identity(headers) -> str | None:
    """ADMUSE_STUDIO_TOKEN（可选）：远程访问用的 Bearer 令牌，命中即视为本机唯一用户。"""
    configured = provider_env('ADMUSE_STUDIO_TOKEN')
    supplied = str(headers.get('authorization') or '').removeprefix('Bearer ').strip()
    if configured and supplied and secrets.compare_digest(configured, supplied):
        return local_user()
    return None


def local_user() -> str:
    """单用户自托管的默认身份（ADMUSE_STUDIO_USER，缺省 local）。"""
    name = (os.environ.get('ADMUSE_STUDIO_USER') or 'local').strip()
    return name if _USER_RE.fullmatch(name) else 'local'


def api_identity(headers) -> str | None:
    """服务凭证或 Studio 访问令牌（脚本/CLI 调用方统一入口）。"""
    return service_identity(headers) or studio_token_identity(headers)


def provider_env(name: str) -> str:
    if os.environ.get(name):
        return os.environ[name]
    value = read_config(PRIVATE_ROOT / 'providers.json').get(name)
    if value:
        return str(value)
    path = ROOT / '.env'
    try:
        info = os.stat(path)
    except OSError:
        return ''
    fingerprint = (info.st_ino, info.st_mtime_ns, info.st_size)
    with _CONFIG_LOCK:
        if _ENV_MEMO['fingerprint'] != fingerprint:
            values = {}
            for line in path.read_text().splitlines():
                line = line.strip().removeprefix('export ')
                if line and not line.startswith('#') and '=' in line:
                    key, value = line.split('=', 1)
                    values[key.strip()] = value.strip().strip('"').strip("'")
            _ENV_MEMO.update(fingerprint=fingerprint, values=values)
        return str(_ENV_MEMO['values'].get(name) or '')


# 只存不透写的事件字段：上游加密思考块（回放时要逐字节一致，见 agent._blob_intact）
_OPAQUE_EVENT_KEYS = frozenset({'responses_items', '_responses_items', 'reasoning_details'})


# redact 在逐 token 的直播热路径上：密钥列表按用户缓存，避免每片都 stat 共享盘上的配置
# （实测每次约 36 次 stat，并发时整个进程出字被卡在几百片每秒）。本进程改凭据即时失效，外部改动最多晚 TTL 生效。
_REDACT_TTL = 10.0
_REDACT_KEYS: dict[str, tuple[float, tuple[str, ...]]] = {}


def _redaction_keys(user: str) -> tuple[str, ...]:
    now = time.monotonic()
    cached = _REDACT_KEYS.get(user)
    if cached and now - cached[0] < _REDACT_TTL:
        return cached[1]
    keys = []
    for name in ('STUDIO_LLM_KEY', 'STUDIO_SERVICE_TOKEN', 'ADMUSE_STUDIO_TOKEN',
                 'TOKENHUB_API_KEY_PERSONAL', 'OPENAI_API_KEY', 'ARK_API_KEY', 'MINIMAX_API_KEY',
                 'KLING_ACCESS_KEY', 'KLING_SECRET_KEY', 'TENCENTCLOUD_SECRET_KEY'):
        key = provider_env(name)
        if len(key) >= 6:
            keys.append(key)
    if user:
        for credential in read_config(_credentials(user)).values():
            key = credential.get('key', '') if isinstance(credential, dict) else ''
            if len(key) >= 6:
                keys.append(key)
    _REDACT_KEYS[user] = (now, tuple(keys))
    return _REDACT_KEYS[user][1]


_REDACT_FIELDS = ("api_key", "secret_key", "password", "paas_token")
_QUOTED_FIELDS = tuple(left + field + right for field in _REDACT_FIELDS
                       for left in ('"', "'") for right in ('"', "'"))
_FIELD_WIDTH = max(map(len, _QUOTED_FIELDS))
_FIELD_NAME = re.compile("|".join(map(re.escape, _QUOTED_FIELDS)), re.I)
_TOKEN = re.compile(r"sk-[A-Za-z0-9_-]{16,}")
_TOKEN_SUFFIX = re.compile(r"(?:s|sk|sk-[A-Za-z0-9_-]{0,15})\Z")
_TOKEN_TAIL = re.compile(r"[A-Za-z0-9_-]*")
_QUOTE = re.compile(r"""["']""")
_FIELD_VALUE = re.compile(
    r"""(["'](?:%s)["']\s*:\s*)["'][^"']*["']""" % "|".join(_REDACT_FIELDS), re.I)


def _partial_suffix(text, patterns):
    """Length of the longest suffix that could start a match in the next chunk."""
    longest = 0
    for pattern in patterns:
        for length in range(min(len(text), len(pattern) - 1), longest, -1):
            if text.endswith(pattern[:length]):
                longest = length
                break
    return longest


class OutputRedactor:
    """Apply Bash stdout redaction before previews, file writes and live delivery."""

    def __init__(self, user):
        self.keys = tuple(dict.fromkeys(_redaction_keys(user)))
        self.pending_keys = [""] * len(self.keys)
        self.token_prefix = self.field_prefix = ""
        self.in_token = False
        self.field_state = "name"

    def feed(self, text, *, final=False):
        for index, key in enumerate(self.keys):
            text = (self.pending_keys[index] + text).replace(key, "[redacted]")
            keep = 0 if final else _partial_suffix(text, (key,))
            self.pending_keys[index] = text[-keep:] if keep else ""
            if keep:
                text = text[:-keep]
        text = self.token_prefix + text
        if self.in_token:
            text = text[_TOKEN_TAIL.match(text).end():]
            self.in_token = not text
        parts = []
        start = 0
        for match in _TOKEN.finditer(text):
            parts.extend((text[start:match.start()], "[redacted]"))
            start = match.end()
            self.in_token = start == len(text)
        tail = text[start:]
        prefix = _TOKEN_SUFFIX.search(tail) if not final else None
        self.token_prefix = prefix[0] if prefix else ""
        parts.append(tail[:prefix.start()] if prefix else tail)
        return self._fields("".join(parts), final)

    def _fields(self, text, final):
        text = self.field_prefix + text
        self.field_prefix = ""
        out = []
        pos = 0
        while pos < len(text):
            if self.field_state == "name":
                match = _FIELD_NAME.search(text, pos)
                if not match:
                    tail = text[pos:]
                    keep = 0 if final else _partial_suffix(tail[-_FIELD_WIDTH:].lower(), _QUOTED_FIELDS)
                    self.field_prefix = tail[-keep:] if keep else ""
                    out.append(tail[:-keep] if keep else tail)
                    break
                out.append(text[pos:match.end()])
                pos = match.end()
                self.field_state = "colon"
            elif self.field_state == "value":
                match = _QUOTE.search(text, pos)
                if not match:
                    break
                pos = match.end()
                self.field_state = "name"
            else:
                start = pos
                while pos < len(text) and text[pos].isspace():
                    pos += 1
                out.append(text[start:pos])
                if pos == len(text):
                    break
                if self.field_state == "colon" and text[pos] == ":":
                    out.append(":")
                    pos += 1
                    self.field_state = "quote"
                elif self.field_state == "quote" and text[pos] in ('"', "'"):
                    out.append('"[redacted]"')
                    pos += 1
                    self.field_state = "value"
                else:
                    self.field_state = "name"
        return "".join(out)


def redact(value, user: str = ''):
    keys = _redaction_keys(user)
    def clean(item):
        if isinstance(item, dict):
            out = {}
            for k, v in item.items():
                name = str(k).lower()
                # 上游加密的思考块（Responses 的 reasoning item、thinking 密文）只能逐字节回放，
                # 改写一个字符上游就解不开（400 invalid_encrypted_content）；它们本身不含明文密钥。
                if str(k) in _OPAQUE_EVENT_KEYS or name in ('encrypted_content', 'signature'):
                    out[k] = v
                elif name in ('api_key', 'secret_key', 'password', 'authorization', 'paas_token'):
                    out[k] = '[redacted]'
                else:
                    out[k] = clean(v)
            return out
        if isinstance(item, list):
            return [clean(v) for v in item]
        if isinstance(item, str):
            for key in keys:
                item = item.replace(key, '[redacted]')
            item = _TOKEN.sub('[redacted]', item)
            return _FIELD_VALUE.sub(r'\1"[redacted]"', item)
        return item
    return clean(value)


if __name__ == '__main__':
    migrate()
