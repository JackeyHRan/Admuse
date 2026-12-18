"""Studio 路径、持久化与进程辅助函数。"""
from __future__ import annotations

import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
import uuid
from collections import OrderedDict, deque
from copy import copy, deepcopy
from pathlib import Path
from urllib.parse import urlsplit

# 代码与工作区分离：代码在包目录，作品/会话/素材都在工作区（`python -m server --workspace`）。
CODE_DIR = Path(__file__).resolve().parents[1]      # studio/（server 包的上级）
SERVER_DIR = CODE_DIR / "server"
ROOT = Path(os.environ.get("STUDIO_WORKSPACE") or Path.cwd() / "workspace").resolve()   # 工作区根
_ROOT_S = str(ROOT) + "/"
STUDIO_DIR = ROOT / "production" / "studio"
SESSIONS_DIR = STUDIO_DIR / "sessions"
JOBS_DIR = ROOT / "production" / "jobs"
UPLOADS_DIR = STUDIO_DIR / "uploads"
# 事件出站或写进别的记录前必须剔除的私有字段：加密推理原文与服务端文件状态。
EVENT_PRIVATE_FIELDS = ("responses_items", "reasoning_details")
# 控制状态按部署隔离，不放共享盘，也不挂进生产沙箱。
_TASK_NAMESPACE = hashlib.sha256(str(Path(os.environ.get('STUDIO_PRIVATE_ROOT', ROOT / '.studio-private')).resolve()).encode()).hexdigest()[:16]
TASKS_DIR = Path('/tmp/studio-tasks') / _TASK_NAMESPACE
CORE_SKILL_NAME = "admuse-video"


def _videokit_dir() -> Path:
    configured = os.environ.get("STUDIO_VIDEOKIT_DIR")
    if configured:
        return Path(configured).resolve()
    skills = ROOT / ".muse" / "skills"
    for parent in (CODE_DIR.parent, skills):
        for name in (CORE_SKILL_NAME, "videokit"):
            candidate = parent / name
            if (candidate / "videokit" / "__init__.py").is_file():
                return candidate
    return skills / CORE_SKILL_NAME


VIDEOKIT_DIR = _videokit_dir()
# vk 子进程输出（base64 媒体走 stdout）的单流捕获上限；大视频原片透传时
# 一条 30MB 视频的 base64 约 40MB，余量留到 64MB。
CAPTURE_MAX_BYTES = 64 * 1024 * 1024
FRONTEND_DIST = CODE_DIR / "frontend" / "dist"
STUDIO_URL_PREFIX = os.environ.get('STUDIO_URL_PREFIX', '/studio').rstrip('/')
if STUDIO_URL_PREFIX and not re.fullmatch(r'(?:/[A-Za-z0-9_-]+)+', STUDIO_URL_PREFIX):
    raise ValueError('STUDIO_URL_PREFIX must be a local URL path')


def studio_path(path: str) -> str:
    for prefix in dict.fromkeys((STUDIO_URL_PREFIX, '/studio')):
        if prefix and path == prefix:
            return '/'
        if prefix and path.startswith(prefix + '/'):
            return path[len(prefix):]
    return path

PY = sys.executable or "python3.12"   # 沙箱 PATH 不含 venv，worker/vk 必须用绝对路径解释器


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def now_ts() -> float:
    return time.time()


def tree_attr(p: Path, name: str) -> float | None:
    """ceph 目录递归统计（rctime 最近改动时间 / rbytes 字节数 / rfiles 文件数）：一次元数据操作，
    不用遍历子树。非 ceph 盘（本机开发、测试临时目录）与没有 getxattr 的平台返回 None，
    调用方按“不知道”处理。"""
    getxattr = getattr(os, 'getxattr', None)
    if getxattr is None:
        return None
    try:
        return float(getxattr(p, 'ceph.dir.' + name))
    except (OSError, ValueError):
        return None


def pool_closed_error(exc: BaseException) -> bool:
    """判断线程池是否已经拒绝新任务。"""
    return isinstance(exc, RuntimeError) and "cannot schedule new futures" in str(exc)


def new_sid() -> str:
    """新会话 id：yymmdd-hhmm-x4（时间前缀保证按名有序，随机 4 位 hex 撞号时重试）。
    调用方按十六进制字符集校验会话号，号位本身不能带非 hex 前缀；工单目录名 = vk-<sid>。"""
    bases = [SESSIONS_DIR, JOBS_DIR]
    groups = (*SESSION_GROUPS, ARCHIVE_GROUP)
    while True:
        sid = f"{time.strftime('%y%m%d-%H%M')}-{uuid.uuid4().hex[:4]}"
        names = (sid, "vk-" + sid)
        if not (any((b / n).exists() for b in bases for n in names)
                or any((b / g / n).exists() for b in bases for g in groups for n in names)):
            return sid


SID_RE = re.compile(r"vk-\d{6}-\d{4}-[0-9a-f]{4}|\d{6}-\d{4}-[0-9a-f]{4}|(\d{6}-\d{4}-)?[0-9a-f]{12}")


SESSION_GROUP_FRONT = "front"
SESSION_GROUPS = ("front", "api")
# 存储回收归档的会话与工单（sessions/legacy/、jobs/legacy/）：只按 id 打开，扫描与列表都不进
ARCHIVE_GROUP = "legacy"


def parse_group(g, *, default: str = SESSION_GROUP_FRONT) -> str:
    """group 参数 → 规范化组名；ai_hook 作为 api 来源，不创建独立目录。"""
    if g in (None, ""):
        return default
    g = "api" if g == "ai_hook" else str(g)
    if g not in SESSION_GROUPS:
        raise ValueError(f"group 只支持 {'/'.join(SESSION_GROUPS)}（当前：{g!r}）")
    return g


def ensure_dirs() -> None:
    """初始化工作区和随包的 Admuse Video 技能入口。"""
    for d in (STUDIO_DIR, SESSIONS_DIR, UPLOADS_DIR, JOBS_DIR, ROOT / ".muse" / "skills-user"):
        d.mkdir(parents=True, exist_ok=True)
    skill = ROOT / ".muse" / "skills" / CORE_SKILL_NAME
    if VIDEOKIT_DIR != skill and not skill.exists() and not skill.is_symlink():
        skill.parent.mkdir(parents=True, exist_ok=True)
        try:
            skill.symlink_to(VIDEOKIT_DIR, target_is_directory=True)
        except OSError:
            pass
    TASKS_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)


_GROUP_CACHE: dict[str, tuple[int, list]] = {}   # base → (base mtime_ns, 分组子目录列表)
_GROUP_CACHE_LOCK = threading.Lock()


def _group_subdirs(base: Path, is_leaf) -> list[Path]:
    """base 一级子目录中「非叶子」者 = 分组目录。按 base mtime 记忆
    （分组集合只在建/删分组目录时变；叶子判断 is_leaf(目录)->bool 由调用方给）。"""
    try:
        key = base.stat().st_mtime_ns
    except OSError:
        return []
    with _GROUP_CACHE_LOCK:
        hit = _GROUP_CACHE.get(str(base))
    if hit is not None and hit[0] == key:
        return hit[1]
    try:
        # scandir 直接拿目录项的 d_type，不逐项 stat：工单根目录上千个条目，
        # iterdir()+is_dir() 在共享盘上要一秒多，这里只要几十毫秒（统计重算每次都要用它定位工单目录）。
        with os.scandir(base) as entries:
            out = [Path(entry.path) for entry in entries
                   if entry.is_dir() and not is_leaf(Path(entry.path))]
    except OSError:
        out = []
    with _GROUP_CACHE_LOCK:
        _GROUP_CACHE[str(base)] = (key, out)
    return out


def _session_is_leaf(d: Path) -> bool:
    return (d / "meta.json").is_file()


_SESSION_DIR_INDEX: dict[str, tuple[str, Path]] = {}   # sid → (SESSIONS_DIR 基路径, 目录)（扫描循环/建会话写路径维护，
                                                        #  探测兜底也回填；基路径分量让测试间目录切换后旧条目自动失效）
_SESSION_DIR_LOCK = threading.Lock()

# 删除墓碑：dop-fuse 上 rename 返回后旧路径仍可 stat 数秒（可见性滞后），
# 删除后的重探会把已删会话当成存在 → 侧栏复活。墓碑期内 sid 一律视为不存在；
# TTL 远大于滞后窗口，显式重建（new_session_dir）即刻解除。
_SESSION_DEL_TOMBSTONES: dict[str, float] = {}
_SESSION_TOMBSTONE_TTL = 60.0


def remember_session_dir(sid: str, d: Path) -> None:
    with _SESSION_DIR_LOCK:
        if sid in _SESSION_DEL_TOMBSTONES:
            return
        _SESSION_DIR_INDEX[sid] = (str(SESSIONS_DIR), d)


def forget_session_dir(sid: str) -> None:
    with _SESSION_DIR_LOCK:
        _SESSION_DIR_INDEX.pop(sid, None)


def forbid_session_dir(sid: str) -> None:
    """删除会话时调用：墓碑期内探测/扫描/回填都把该 sid 视为不存在。"""
    with _SESSION_DIR_LOCK:
        _SESSION_DIR_INDEX.pop(sid, None)
        _SESSION_DEL_TOMBSTONES[sid] = time.time() + _SESSION_TOMBSTONE_TTL


def _session_forbidden(sid: str) -> bool:
    with _SESSION_DIR_LOCK:
        exp = _SESSION_DEL_TOMBSTONES.get(sid)
        if exp is None:
            return False
        if exp < time.time():
            _SESSION_DEL_TOMBSTONES.pop(sid, None)
            return False
        return True


def _session_allow(sid: str) -> None:
    with _SESSION_DIR_LOCK:
        _SESSION_DEL_TOMBSTONES.pop(sid, None)


_SID_JUNK_RE = re.compile(r"[?#].*$")


def clean_sid(sid: str) -> str:
    """去除 URL 尾缀并拒绝无效的会话目录名。"""
    s = _SID_JUNK_RE.sub("", str(sid or "")).strip()
    if not s or len(s) > 128 or "/" in s or "\\" in s:
        return ""
    return s


def probe_session_dir(sid: str) -> Path | None:
    """平铺根 → 各分组子目录逐层探测（1~N 次 stat，仅在索引未命中时付）。"""
    sid = clean_sid(sid)
    if not sid or _session_forbidden(sid):
        return None
    d = SESSIONS_DIR / sid
    if _session_is_leaf(d):
        return d
    # 分组是既有契约，缺失 sid 只探四个路径；新建叶子不应触发根目录全扫。
    for group in (*SESSION_GROUPS, ARCHIVE_GROUP):
        if group == SESSION_GROUP_FRONT:
            continue
        c = SESSIONS_DIR / group / sid
        if _session_is_leaf(c):
            return c
    return None


def session_dir(sid: str) -> Path | None:
    """sid → 会话目录（层级感知）。索引优先；未命中探测回填；
    缓存路径失效（迁移/删除/换根）时重探并更新。"""
    if _session_forbidden(sid):
        forget_session_dir(sid)
        return None
    base = str(SESSIONS_DIR)
    with _SESSION_DIR_LOCK:
        hit = _SESSION_DIR_INDEX.get(sid)
    if hit is not None:
        if hit[0] == base and (hit[1] / "meta.json").is_file():
            return hit[1]
        forget_session_dir(sid)          # 缓存失效（目录被移走/删除/换根）→ 重探
    d = probe_session_dir(sid)
    if d is not None:
        remember_session_dir(sid, d)
    return d


def new_session_dir(sid: str, group: str = SESSION_GROUP_FRONT) -> Path:
    """建会话目录：group=front → 平铺根（历史布局）；其余 → sessions/<group>/<sid>/"""
    group = parse_group(group)
    sid = clean_sid(sid)
    if not sid:
        raise ValueError("非法会话 id：空/超长/含查询串或路径分隔符")
    base = SESSIONS_DIR if group == SESSION_GROUP_FRONT else SESSIONS_DIR / group
    d = base / sid
    d.mkdir(parents=True, exist_ok=True)
    _session_allow(sid)   # 显式重建同 sid（测试/恢复）时解除删除墓碑
    remember_session_dir(sid, d)
    return d


def session_group_of(d: Path) -> str:
    """会话目录 → 分组名（平铺根 = front）。目录多由 SESSIONS_DIR 拼出，先按字面路径算，
    算不出才 resolve（resolve 对每一级父目录各做一次 lstat）。"""
    try:
        rel = d.relative_to(SESSIONS_DIR)
    except ValueError:
        try:
            rel = d.resolve().relative_to(SESSIONS_DIR.resolve())
        except (ValueError, OSError):
            return SESSION_GROUP_FRONT
    return rel.parts[0] if len(rel.parts) > 1 else SESSION_GROUP_FRONT


_SESSION_GATE_BYPASS_GROUPS = (SESSION_GROUP_FRONT,)


def session_gate_bypass(d: Path | None) -> bool:
    """会话闸豁免组：前台会话不受公共模型额度排队限制，只登记真实总量
    （后台子 Agent 的准入仍看得见它们占用的并发）。专属端点额度封的是
    独占算力，对所有分组硬生效，见 session_gate 的 strict。"""
    return d is not None and session_group_of(d) in _SESSION_GATE_BYPASS_GROUPS


def _subdirs(base: Path) -> list[os.DirEntry]:
    with os.scandir(base) as entries:
        return [e for e in entries if not e.name.startswith(".") and e.is_dir()]


def iter_session_dirs(group: str = ""):
    """按现有分组发现会话；前台扫描不进入 API 子树。IO 失败不发布空集合。
    用目录项自带的类型、不逐个 stat：分组目录下只有会话，前台根目录里会话名形态的也直接认；
    缺 meta.json 的目录由调用方跳过（读 mtime / meta 时自然落空）。"""
    if group and group != SESSION_GROUP_FRONT:
        try:
            children = _subdirs(SESSIONS_DIR / parse_group(group))
        except FileNotFoundError:
            return
        for e in children:
            if not _session_forbidden(e.name):
                yield e.name, group, Path(e.path)
        return
    try:
        tops = _subdirs(SESSIONS_DIR)
    except FileNotFoundError:
        return
    for e in tops:
        d = Path(e.path)
        if e.name == ARCHIVE_GROUP:
            continue
        if e.name not in SESSION_GROUPS and (SID_RE.fullmatch(e.name) or _session_is_leaf(d)):
            if not _session_forbidden(e.name):
                yield e.name, SESSION_GROUP_FRONT, d
        elif not group:
            grouped = e.name in SESSION_GROUPS
            for c in _subdirs(d):
                if (grouped or _session_is_leaf(Path(c.path))) and not _session_forbidden(c.name):
                    yield c.name, e.name, Path(c.path)


_ROOT_ALIASES = None


def same_dir(a: Path, b: Path) -> bool:
    """同目录判定：软链部署（production/assets 指向仓库外）下，沙箱 canonical 路径与
    仓内词法路径并存，字符串/Path 相等会误判不同目录；inode 比较不受影响。"""
    try:
        return a.exists() and b.exists() and os.path.samefile(a, b)
    except OSError:
        return False


def canonical_path(path: Path) -> Path:
    global _ROOT_ALIASES
    full = path.resolve()
    if _ROOT_ALIASES is None:
        aliases = []
        for raw in filter(None, os.environ.get("STUDIO_ROOT_ALIASES", "").split(os.pathsep)):
            short = Path(raw)
            try:
                if short != ROOT and short.samefile(ROOT):
                    aliases.append(short)
            except OSError:
                pass
        _ROOT_ALIASES = aliases
    for alias in _ROOT_ALIASES:
        if full.is_relative_to(alias):
            return (ROOT / full.relative_to(alias)).resolve()
    return full


def root_aliases() -> list[Path]:
    canonical_path(ROOT)
    return list(_ROOT_ALIASES or [])


_ROOT_LINKS: list[Path] | None = None   # ROOT 下的受信目录软链（词法路径），如共享部署的 production/assets
_ROOT_LINK_TARGETS: dict[Path, Path] = {}   # 同一批软链的解析目标（与 root_links 同生命周期）


def _readlink(child: Path) -> Path | None:
    """软链目标（相对 link 父目录）；非软链返回 None。ceph getattr 假阴性抖动重试。"""
    import errno
    import time as _time
    for _ in range(3):
        try:
            return child.parent / os.readlink(child)
        except OSError as e:
            if e.errno == errno.EINVAL:
                return None             # 非软链，确定
            _time.sleep(0.05)
        except ValueError:
            return None
    return None


def _link_is_dir(target: Path) -> bool:
    import time as _time
    for _ in range(3):
        try:
            return target.resolve().is_dir()
        except OSError:
            _time.sleep(0.05)
    return False


def _link_is_file(target: Path) -> bool:
    import time as _time
    for _ in range(3):
        try:
            return target.resolve().is_file()
        except OSError:
            _time.sleep(0.05)
    return False


def _mirror_target(child: Path, target: Path) -> bool:
    """一级资产目录下的嵌套软链只信同名镜像：目标路径必须以链接的仓库相对路径结尾
    （如 assets/products → <其他工作区>/assets/products）。任意目标一律不信，
    防止仓库内软链成为 /media 指向仓库外任意文件的入口。"""
    try:
        rel = child.relative_to(ROOT)
    except ValueError:
        return False
    try:
        resolved = target.resolve()
    except OSError:
        return False
    return resolved.parts[-len(rel.parts):] == rel.parts


def root_links() -> list[Path]:
    global _ROOT_LINKS
    if _ROOT_LINKS is None:
        import time as _time
        links: list[Path] = []
        try:
            children = sorted(ROOT.iterdir())
        except OSError:
            children = []
        for child in children:
            target = _readlink(child)
            if target is not None:
                if _link_is_dir(target):
                    links.append(child)
                continue
            try:
                if not child.is_dir():
                    continue
                grandchildren = sorted(child.iterdir())
            except OSError:
                continue
            for grand in grandchildren:
                gtarget = _readlink(grand)
                if gtarget is None:
                    continue
                # 文件级镜像链（data/library.db → <共享工作区>/data/library.db）同样要收：
                # 否则整目录 ro-bind 进沙箱后链接悬空，vk lookup 报「资产库不存在」
                if not (_link_is_dir(gtarget) or _link_is_file(gtarget)):
                    continue
                if _mirror_target(grand, gtarget):
                    links.append(grand)
        links.sort(key=lambda p: len(p.parts), reverse=True)
        _ROOT_LINK_TARGETS.clear()
        for link in links:
            try:
                _ROOT_LINK_TARGETS[link] = link.resolve()
            except OSError:
                continue
        _ROOT_LINKS = links
    return _ROOT_LINKS


def root_link_targets() -> dict[Path, Path]:
    """受信目录软链 → 解析后的真实路径（与 root_links 同时算好）。

    对外引用与 /media 每条请求都要折一次软链；在本机盘上 realpath 无所谓，但部署盘与
    assets 若是网络盘软链，每次调用都要重新走一遍链路（几十个 readlink/lstat），并随技能/图
    数量线性放大。软链指向在进程生命周期内不变，解析一次即可。"""
    root_links()
    return _ROOT_LINK_TARGETS


def fold_root_link(path: Path) -> Path:
    """canonical 路径若经 ROOT 下目录软链落在仓库外，折回 ROOT 词法路径；
    用于对外引用（rel/媒体链）与仓库内包含性检查；无软链部署下恒等。"""
    for link, target in root_link_targets().items():
        try:
            if path.is_relative_to(target):
                return link / path.relative_to(target)
        except ValueError:
            continue
    return path


def safe_relpath(p: str) -> Path:
    full = fold_root_link(canonical_path(ROOT / Path(p)))
    if not full.is_relative_to(ROOT):
        raise ValueError(f"path outside repo: {p}")
    from .sandbox import sensitive
    if sensitive(full):
        raise ValueError("sensitive path")
    return full


def rel(abs_path: Path | str) -> str:
    path = Path(abs_path)
    path = fold_root_link(canonical_path(path if path.is_absolute() else ROOT / path))
    from .sandbox import sensitive
    if sensitive(path):
        raise ValueError("sensitive path")
    return str(path.relative_to(ROOT))


_RCACHE_MAX_ENTRIES = 1024
_RCACHE_MAX_BYTES = 64 * 1024 * 1024   # 上限兜底（7MB 级 标签-逐镜.jsonl 也能进几条）
_CACHE_MISS = object()


def file_fingerprint(st) -> tuple[int, int, int, int, int]:
    return st.st_dev, st.st_ino, st.st_mtime_ns, st.st_ctime_ns, st.st_size


def _cache_path(p: Path) -> Path:
    p = Path(p)
    return p if p.is_absolute() else Path.cwd() / p


class _ReadFailure:
    def __init__(self, error: Exception):
        self.error = error.with_traceback(None)


def _cached_bytes(value) -> int:
    total = 0
    pending = [value]
    while pending:
        item = pending.pop()
        total += sys.getsizeof(item)
        if isinstance(item, dict):
            pending.extend(item.keys())
            pending.extend(item.values())
        elif isinstance(item, list):
            pending.extend(item)
        elif isinstance(item, _ReadFailure):
            pending.extend((item.error, getattr(item.error, "doc", ""),
                            getattr(item.error, "object", b"")))
    return total


class _ReadFlight:
    def __init__(self):
        self.done = threading.Event()
        self.invalidated = False
        self.signature = None
        self.value = _CACHE_MISS


class _ReadCache:
    """指纹验证的内容 LRU；同文件/格式冷读合并，不缓存可变的调用方对象。"""

    def __init__(self, max_entries: int, max_bytes: int):
        self.max_entries = max_entries
        self.max_bytes = max_bytes
        self.lock = threading.RLock()
        self.order = OrderedDict()
        self.flights = {}
        self.bytes = 0

    def _drop(self, key) -> None:
        old = self.order.pop(key, None)
        if old is not None:
            self.bytes -= old[2]

    def get(self, key: tuple[Path, str], st):
        with self.lock:
            hit = self.order.get(key)
            if hit is None:
                return _CACHE_MISS
            if hit[0] != file_fingerprint(st):
                self._drop(key)
                return _CACHE_MISS
            self.order.move_to_end(key)
            return hit[1]

    def put(self, key: tuple[Path, str], st, value, nbytes: int | None = None) -> None:
        nbytes = _cached_bytes(value) if nbytes is None else nbytes
        with self.lock:
            self._drop(key)
            if self.max_entries <= 0 or nbytes > self.max_bytes:
                return
            self.order[key] = (file_fingerprint(st), value, nbytes)
            self.bytes += nbytes
            while len(self.order) > self.max_entries or self.bytes > self.max_bytes:
                self._drop(next(iter(self.order)))

    def invalidate(self, p: Path) -> None:
        with self.lock:
            for key in list(self.order):
                if key[0] == p:
                    self._drop(key)
            for key, flight in self.flights.items():
                if key[0] == p:
                    flight.invalidated = True

    def read(self, p: Path, tag: str, decode):
        key = (p, tag)
        while True:
            try:
                st = p.stat()
            except OSError as exc:
                return _ReadFailure(exc)
            with self.lock:
                value = self.get(key, st)
                if value is not _CACHE_MISS:
                    return value
                flight = self.flights.get(key)
                owner = flight is None
                if owner:
                    flight = _ReadFlight()
                    self.flights[key] = flight
            if owner:
                break
            flight.done.wait()
            current = _stat_of(p)
            if (not flight.invalidated and current is not None
                    and flight.signature == file_fingerprint(current)):
                return flight.value

        value = _CACHE_MISS
        stable = None
        try:
            for _ in range(3):
                with p.open("rb") as f:
                    before = os.fstat(f.fileno())
                    data = f.read()
                    after = os.fstat(f.fileno())
                try:
                    value = decode(data)
                except Exception as exc:
                    value = _ReadFailure(exc)
                try:
                    current = p.stat()
                except FileNotFoundError:
                    current = None
                if (file_fingerprint(before) == file_fingerprint(after)
                        and current is not None
                        and file_fingerprint(after) == file_fingerprint(current)):
                    stable = after
                    break
                # 连续替换时仍可返回完整的旧快照，但不能用错指纹回填缓存。
        except OSError as exc:
            value = _ReadFailure(exc)
        finally:
            with self.lock:
                if stable is not None and not flight.invalidated:
                    self.put(key, stable, value)
                    flight.signature = file_fingerprint(stable)
                flight.value = value
                self.flights.pop(key, None)
                flight.done.set()
        return value


_read_cache = _ReadCache(_RCACHE_MAX_ENTRIES, _RCACHE_MAX_BYTES)

_STAT_MEMO_TTL = float(os.environ.get("STUDIO_STAT_MEMO_S", "4.0"))
_STAT_MEMO_MAX = 16384
_STAT_MEMO: "OrderedDict[tuple[Path, bool], tuple[float, os.stat_result | None]]" = OrderedDict()
_STAT_MEMO_LOCK = threading.Lock()
_STAT_MEMO_GENERATION = 0
_ROOT_PREFIX = str(ROOT) + os.sep


def _stat_memo_scoped(p: Path) -> bool:
    return p.is_absolute() and (p == ROOT or str(p).startswith(_ROOT_PREFIX))


def stat_cached(p: Path, *, follow_symlinks: bool = True):
    """仅展示用的短期元数据快照；权限、链接检查和执行入口必须用真实 stat。"""
    p = _cache_path(p)
    if _STAT_MEMO_TTL <= 0 or not _stat_memo_scoped(p):
        return p.stat(follow_symlinks=follow_symlinks)
    key = (p, follow_symlinks)
    with _STAT_MEMO_LOCK:
        generation = _STAT_MEMO_GENERATION
        hit = _STAT_MEMO.get(key)
        if hit is not None and time.monotonic() - hit[0] < _STAT_MEMO_TTL:
            _STAT_MEMO.move_to_end(key)
            if hit[1] is None:
                raise FileNotFoundError(2, "No such file or directory", str(p))
            return hit[1]
    try:
        st = p.stat(follow_symlinks=follow_symlinks)
    except FileNotFoundError:
        st = None
    with _STAT_MEMO_LOCK:
        if generation == _STAT_MEMO_GENERATION:
            _STAT_MEMO[key] = (time.monotonic(), st)
            _STAT_MEMO.move_to_end(key)
            while len(_STAT_MEMO) > _STAT_MEMO_MAX:
                _STAT_MEMO.popitem(last=False)
    if st is None:
        raise FileNotFoundError(2, "No such file or directory", str(p))
    return st


def invalidate_path(p: Path) -> None:
    """写入/删除后清除显式元数据与内容缓存，阻止失效前的在途读回填。"""
    global _STAT_MEMO_GENERATION
    p = _cache_path(p)
    with _STAT_MEMO_LOCK:
        _STAT_MEMO_GENERATION += 1
        for target in (p, p.parent):
            _STAT_MEMO.pop((target, True), None)
            _STAT_MEMO.pop((target, False), None)
    _read_cache.invalidate(p)


def _stat_of(p: Path):
    try:
        return p.stat()
    except OSError:
        return None


def read_json(p: Path, default=None, *, strict: bool = False):
    """返回独立 JSON 对象；strict 时除缺文件外的 IO/解析错误向调用方传播。"""
    value = _read_cache.read(_cache_path(p), "json",
                             lambda data: json.loads(data.decode("utf-8")))
    if isinstance(value, _ReadFailure):
        if strict and not isinstance(value.error, FileNotFoundError):
            raise copy(value.error).with_traceback(None)
        return default
    return deepcopy(value)


def read_text_cached(p: Path, errors: str = "ignore") -> str | None:
    """真实指纹验证的文本缓存；追加中的文件返回快照，读失败返回 None。"""
    value = _read_cache.read(_cache_path(p), f"txt:{errors}",
                             lambda data: data.decode("utf-8", errors=errors)
                             .replace("\r\n", "\n").replace("\r", "\n"))
    return None if isinstance(value, _ReadFailure) else value


def _ensure_parent(p: Path) -> None:
    """父目录存在性记忆：同一目录进程内只 mkdir 一次（ceph 上 mkdir(exist_ok)
    每次都是 MDS 往返；append_jsonl/write_json 是每事件/每更新都走的热点）。"""
    parent = p.parent
    if parent in _DIRS_OK:
        return
    parent.mkdir(parents=True, exist_ok=True)
    _DIRS_OK.add(parent)


_DIRS_OK: set[Path] = set()
_DIRS_LOCK = threading.Lock()
# 写入通知：会话索引据此只复核本进程写过的会话，不用定时把几千个会话逐个 stat 一遍
WRITE_HOOKS: list = []


def _notify_write(p: Path) -> None:
    invalidate_path(p)
    for hook in WRITE_HOOKS:
        hook(p)


def write_json(p: Path, obj) -> None:
    """原子写（tmp + os.replace）：并发读者要么见旧文件要么见新文件，不读半截
    （后台任务状态更新与 /api/tasks 轮询读并发，非原子写会读到空/半截 JSON）。"""
    _ensure_parent(p)
    tmp = p.with_name(f".{p.name}.tmp.{os.getpid()}.{threading.get_ident()}")
    try:
        tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
        try:
            os.chmod(tmp, os.stat(p).st_mode & 0o777)   # 覆盖写时保留原文件权限
        except OSError:
            pass
        os.replace(tmp, p)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    _notify_write(p)


def turn_marker_path(sid: str) -> Path:
    """会话在飞标记：重启续跑（recover_chat_turns_bg）据此拉起被打断的轮次。"""
    return (session_dir(sid) or SESSIONS_DIR / sid) / "turn_running.json"


def mark_turn_running(sid: str, model=None, disabled_skills=None) -> None:
    """仅启用恢复的实例写标记；恢复必须同时验证会话实例归属。"""
    from . import runtime
    if not runtime.recover_running():
        return
    try:
        from .session_runtime import instance_id
        write_json(turn_marker_path(sid),
                   {"model": model, "disabled_skills": disabled_skills,
                    "instance": instance_id(), "started": now_ts()})
    except OSError:
        pass  # 标记写失败只影响重启续跑，不阻断本轮


def clear_turn_marker(sid: str) -> None:
    try:
        turn_marker_path(sid).unlink(missing_ok=True)
    except OSError:
        pass


def append_jsonl(p: Path, obj) -> None:
    _ensure_parent(p)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")
    _notify_write(p)


def chain_env(sandbox, socket_path) -> dict:
    """任务链调 vk 的环境：多一个 VK_TASK_CHAIN 标记，videokit 据此在隔离沙箱内允许
    submit/collect/tts。Agent 的 bash 用 sandbox.environment()，不带这个标记。"""
    env = sandbox.environment(socket_path)
    env['VK_TASK_CHAIN'] = '1'
    return env


def run_vk(args: list[str], timeout: int = 600,
           stop_ev: threading.Event | None = None, sandbox=None) -> tuple[int, str]:
    """运行 vk 并返回退出码和输出；支持终止进程组。"""
    from . import execution, services
    bridge = None
    bridge_open = False
    try:
        if sandbox is None:
            data = next((Path(arg) for arg in args if str(arg).endswith(".py")), None)
            if data is None:
                if args[:2] != ["explain", "fx"]:
                    raise PermissionError("需要绑定执行上下文")
                sandbox = execution.catalog()
            else:
                sandbox = execution.for_file(safe_relpath(str(data)))
        bridge = services.serve(sandbox)
        socket_path = bridge.__enter__()
        env = chain_env(sandbox, socket_path)
        bridge_open = True
        worker = [PY, "-m", "server.canvas_worker", args[1]] if args[0] == "__inspect__" else [PY, "-m", "server.media_worker", *args[1:]] if args[0] == "__media__" else [PY, "-m", "videokit", *args]
        cmd = sandbox.limited_argv(worker, socket_path)
        proc = subprocess.Popen(cmd, cwd=ROOT, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, env=env,
                                start_new_session=True, stdin=subprocess.DEVNULL,
                                pass_fds=tuple(sandbox.file_bindings.values()))
    except Exception as e:
        if bridge_open:
            bridge.__exit__(None, None, None)
        if sandbox and sandbox.record.get('purpose') in ('catalog', 'inspect'):
            execution.finish(sandbox.id, 'failed')
        return 1, f"[error] {e}"

    def _kill_tree(sig: int) -> None:
        try:
            os.killpg(proc.pid, sig)
        except Exception:  # noqa: BLE001 进程组已不存在
            try:
                (proc.kill if sig == signal.SIGKILL else proc.terminate)()
            except Exception:  # noqa: BLE001
                pass

    done = threading.Event()

    def _watch_stop() -> None:
        while not done.is_set():
            if stop_ev.is_set():
                _kill_tree(signal.SIGKILL)
                return
            done.wait(0.1)

    def _watch_quota() -> None:
        # 文件系统检查可能阻塞，不能挡住用户停止信号。
        while not done.is_set():
            try:
                sandbox.check_quota()
            except (PermissionError, OSError):
                if not done.is_set():
                    _kill_tree(signal.SIGKILL)
                return
            done.wait(15)
    if stop_ev is not None:
        threading.Thread(target=_watch_stop, daemon=True).start()
    threading.Thread(target=_watch_quota, daemon=True).start()
    try:
        captured = [bytearray(), bytearray()]
        def drain(pipe, bucket):
            while chunk := pipe.read(65536):
                remaining = CAPTURE_MAX_BYTES - len(bucket)
                if remaining > 0:
                    bucket.extend(chunk[:remaining])
        readers = [threading.Thread(target=drain, args=(pipe, bucket), daemon=True)
                   for pipe, bucket in zip((proc.stdout, proc.stderr), captured)]
        for thread in readers:
            thread.start()
        proc.wait(timeout=timeout)
        for thread in readers:
            thread.join(timeout=5)
        out, err = (part.decode('utf-8', errors='replace') for part in captured)
    except subprocess.TimeoutExpired:
        _kill_tree(signal.SIGKILL)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            pass
        for reader in readers:
            reader.join(timeout=5)
        out, err = (part.decode('utf-8', errors='replace') for part in captured)
        done.set()
        bridge.__exit__(None, None, None)
        if sandbox.record.get('purpose') in ('catalog', 'inspect'):
            execution.finish(sandbox.id, 'failed')
        return 124, (f"[timeout] {' '.join(args)}\n" + (out or "")[-2000:]).strip()
    except Exception as e:
        _kill_tree(signal.SIGKILL)
        done.set()
        bridge.__exit__(None, None, None)
        if sandbox.record.get('purpose') in ('catalog', 'inspect'):
            execution.finish(sandbox.id, 'failed')
        return 1, f"[error] {e}"
    done.set()
    bridge.__exit__(None, None, None)
    if sandbox.record.get("purpose") in ("catalog", "inspect"):
        execution.finish(sandbox.id, "done" if proc.returncode == 0 else "failed")
    if stop_ev is not None and stop_ev.is_set():
        return 125, (f"[stopped] 用户停止：{' '.join(args)} 已被终止\n" + (out or "")[-2000:]).strip()
    if (err or "").strip():
        out = (out or "") + "\n" + "\n".join(
            f"[stderr] {ln}" for ln in err.strip().splitlines())
    return proc.returncode, out.strip()


def next_job_id() -> str:
    """取未占用的 J<NNN>"""
    jobs_dir = ROOT / "production" / "jobs"
    used: set[int] = set()

    def _scan(d: Path) -> None:
        for c in d.iterdir():
            m = re.fullmatch(r"J(\d+)", c.name)
            if m:
                used.add(int(m.group(1)))

    try:
        _scan(jobs_dir)
        for g in _group_subdirs(jobs_dir, lambda c: bool(re.fullmatch(r"J(\d+)", c.name))):
            try:
                _scan(g)
            except OSError:
                pass
    except OSError:
        pass
    n = max(used, default=0) + 1
    while f"J{n:03d}" in {f"J{x:03d}" for x in used}:
        n += 1
    return f"J{n:03d}"


VK_JOB_RE = re.compile(r"vk-\d{6}-\d{4}-[0-9a-f]{4}(?:-v\d+)?")


def is_job_name(name: str) -> bool:
    """工单目录名合法性：常规 J<NNN>（含 J061.1 / J061-2 子号）或会话预分配 vk 单。"""
    return bool(re.fullmatch(r"J\d+(?:[.\-]\w+)?", name or "")
                or (VK_JOB_RE.fullmatch(name or "")))


SAMPLE_PREFIX = "sample-"   # 样本在工单接口里的名字：样本 id 就是来源工单号，加前缀才不会撞上那张工单


def samples_dir() -> Path:
    return ROOT / "samples" / "canvases"


def sample_token(sample_id: str) -> str:
    return SAMPLE_PREFIX + sample_id


def sample_id_of(job: str) -> str | None:
    """`sample-<样本id>` → 样本 id；不是样本名返回 None。"""
    if not (job or "").startswith(SAMPLE_PREFIX):
        return None
    sid = job[len(SAMPLE_PREFIX):]
    return sid if is_job_name(sid) else None


def sample_of_dir(d: Path) -> str | None:
    """目录（或其下文件）属于哪个样本：`samples/canvases/<id>/`。"""
    try:
        rel = Path(d).resolve().relative_to(samples_dir().resolve()).parts
    except (ValueError, OSError):
        return None
    return rel[0] if rel and is_job_name(rel[0]) else None


def job_tag_for_sid(sid: str) -> str:
    """会话静态工单号：新会话（yyMMdd-HHMM-x4）加 vk- 前缀；历史上已是 vk- 号位的会话
    直接同名；更早的会话（yyMMdd-HHMM-12hex）按时间前缀 + 随机段前 4 位折算。"""
    sid = sid or ""
    if VK_JOB_RE.fullmatch(sid):
        return sid
    if re.fullmatch(r"\d{6}-\d{4}-[0-9a-f]{4}", sid):
        return "vk-" + sid
    m = re.fullmatch(r"(\d{6})-(\d{4})-([0-9a-f]{12})", sid)
    return f"vk-{m.group(1)}-{m.group(2)}-{m.group(3)[:4]}" if m else ""


_DF_CACHE: dict[str, tuple[int, list[Path]]] = {}   # job_dir → (dir mtime_ns, 候选分镜脚本)
_DF_CACHE_LOCK = threading.Lock()


def find_data_file(job_dir: Path) -> Path | None:
    """工单分镜脚本：J 单 = j*.py，vk 单 = vk-*.py（vk new 默认 <job小写>.py）"""
    try:
        mt = job_dir.stat().st_mtime_ns
    except OSError:
        return None
    with _DF_CACHE_LOCK:
        hit = _DF_CACHE.get(str(job_dir))
    if hit is not None and hit[0] == mt:
        cands = hit[1]
    else:
        cands = [*job_dir.glob("j*.py"), *job_dir.glob("vk-*.py")]
        if not cands:
            for exact_name in (f"{job_dir.name}.py", f"{job_dir.name.lower()}.py"):
                exact = job_dir / exact_name
                if exact.is_file():
                    cands.append(exact)
                    break
        with _DF_CACHE_LOCK:
            if len(_DF_CACHE) > 512:  # 有界：工单数增长后整体重建一次
                _DF_CACHE.clear()
            _DF_CACHE[str(job_dir)] = (mt, cands)
    if not cands:
        return None
    try:
        return max(cands, key=lambda p: p.stat().st_mtime)
    except OSError:
        return cands[0]


_DATA_TITLE_RE = re.compile(r"^\s*title\s*=\s*(['\"])(.*?)\1\s*,?\s*$", re.M)


def data_file_title(job_dir: Path) -> str:
    """工单分镜脚本的 title= 字段 = 展示标题唯一真源"""
    df = find_data_file(job_dir)
    if df is None:
        return ""
    text = read_text_cached(df, errors="replace")
    if text is None:
        return ""
    m = _DATA_TITLE_RE.search(text)
    return m.group(2).strip() if m else ""


_VKWD_CACHE: dict[tuple, Path] = {}


def vk_work_dir(job_dir: Path, job: str, data_file: Path | None) -> Path:
    """vk 工作态目录 .vk/<key>——与 videokit/cli.py::_work_dir 同源规则"""
    stem = data_file.stem if data_file else ""
    if data_file and stem.lower() != job.lower():
        return job_dir / ".vk" / stem
    vk_root = job_dir / ".vk"
    try:
        vk_mt = vk_root.stat().st_mtime_ns
    except OSError:
        vk_mt = 0
    key = (str(job_dir), job, stem, vk_mt)
    hit = _VKWD_CACHE.get(key)
    if hit is not None:
        return hit
    cands = [job_dir / ".vk" / job]
    if data_file:
        cands += [job_dir / ".vk" / stem, job_dir / ".vk" / stem.upper()]
    cands.append(job_dir / ".vk" / job.upper())
    out = cands[0]
    for c in cands:
        if c.is_dir():
            out = c
            break
    if len(_VKWD_CACHE) > 512:
        _VKWD_CACHE.clear()
    _VKWD_CACHE[key] = out
    return out


_SLUG_UNSAFE = re.compile(r'[\\/:*?"<>|\s·]+')


def slugify_filename(s: str) -> str:
    """任意标题 → 文件名安全段：不友好字符（/ : * ? \" < > | 空格 · 等）→ -，去首尾 -。"""
    return _SLUG_UNSAFE.sub("-", (s or "").strip()).strip("-")


def job_download_name(job: str, p: Path) -> str | None:
    """工单媒体下载规范名：<job>-<slug><后缀>（后缀取 p 实际扩展名，缺省 mp4）"""
    try:
        from . import store  # 函数内导入：store 顶层 import common，模块级会循环
        d = store.job_dir(job)
    except Exception:  # noqa: BLE001 store 不可用时退回平铺根
        d = ROOT / "production" / "jobs" / job
    mf = read_json(d / "manifest.json") or {}
    slug = slugify_filename(mf.get("slug") or mf.get("title") or "")
    if not slug:
        return None
    return f"{job}-{slug}{(p.suffix or '.mp4').lower()}"


PAUSE_TEXT = "⏸ 已暂停"

_SESSION_GATE_LIMITS = {"glm": 10, "dpsk": 20, "qwen": 20}
# 账号级会话额度的内置默认：同一账号同时在跑的会话数上限，所有分组一致生效
_SESSION_ACCOUNT_LIMIT = 24
_SESSION_LIMITS_FILE = "session-limits.json"
_ACCOUNT_KEY_RE = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}')
_BAD_LIMIT = object()


def _limit_value(value):
    """配额值：正整数=上限；None/0/空=明确不限；其他=无效条目（跳过）。"""
    if value is None or value == "" or value == 0:
        return None
    return value if type(value) is int and value > 0 else _BAD_LIMIT


def session_endpoint(base: str) -> str:
    """模型端点归一成 host:port：同一台机器上不同账号的专属模型共用一份额度。"""
    raw = str(base or "").strip()
    if not raw:
        return ""
    url = urlsplit(raw if "://" in raw else "http://" + raw)
    try:
        port = url.port or (443 if url.scheme == "https" else 80)
    except ValueError:
        return ""
    return f"{url.hostname}:{port}" if url.hostname else ""


def _session_gate_limits() -> tuple[dict[str, int | None], dict[str, int], dict[str, int | None]]:
    """会话额度：公共模型按注册表 key（内置默认 + 环境变量 + 私有配置覆盖），
    专属模型按端点——端点额度由管理员在私有根配置，能封住所有账号对该机器的并发；
    账号额度按执行身份，未单列的账号落 `default`。
    私有配置按文件指纹热读；无效条目跳过，配额配错不能挡住起轮。"""
    models: dict[str, int | None] = dict(_SESSION_GATE_LIMITS)
    endpoints: dict[str, int] = {}
    accounts: dict[str, int | None] = {"default": _SESSION_ACCOUNT_LIMIT}
    for key in list(models):
        raw = (os.environ.get(f"STUDIO_SESSION_LIMIT_{key.upper()}") or "").strip()
        if raw:
            try:
                models[key] = max(1, int(raw))
            except ValueError:
                pass  # 非法 env 按内置默认
    from . import user_config   # 函数内导入：user_config 顶层依赖 common
    try:
        config = user_config.read_config(user_config.PRIVATE_ROOT / _SESSION_LIMITS_FILE)
    except (OSError, ValueError):
        config = {}
    for key, raw in (config.get("models") if isinstance(config.get("models"), dict) else {}).items():
        limit = _limit_value(raw)
        if limit is not _BAD_LIMIT:
            models[str(key)] = limit
    for key, raw in (config.get("endpoints") if isinstance(config.get("endpoints"), dict) else {}).items():
        limit, endpoint = _limit_value(raw), session_endpoint(str(key))
        if endpoint and isinstance(limit, int):
            endpoints[endpoint] = limit
    for key, raw in (config.get("accounts") if isinstance(config.get("accounts"), dict) else {}).items():
        account, limit = str(key).strip(), _limit_value(raw)
        if account and limit is not _BAD_LIMIT and (account == "default" or _ACCOUNT_KEY_RE.fullmatch(account)):
            accounts[account] = limit
    return models, endpoints, accounts


class ModelSessionGate:
    """FIFO 会话闸（共享总量口径）：后台 acquire() 阻塞直到轮到本票且
    strict=专属端点额度，对所有分组生效（前台也要排队）；否则豁免组
    只登记计数、不排队。"""

    def __init__(self, key: str, limit: int, strict: bool = False):
        self.key = key
        self.limit = limit
        self.strict = strict
        self._cond = threading.Condition()
        self._active = 0    # 后台在飞（排到额度的）
        self._front = 0     # 前台在飞（不计额度但占真实并发，后台准入看得见）
        self._waiters: deque[int] = deque()
        self._ticket = 0

    def stats(self) -> dict:
        with self._cond:
            return {"limit": self.limit, "active": self._active, "front": self._front,
                    "total": self._active + self._front, "waiting": len(self._waiters)}

    def front_enter(self) -> None:
        """豁免组（前台）会话登记：永不阻塞。只加计数——总量变差不用唤醒后台 waiter
        （准入条件只会更不满足），front_exit 时才 notify。"""
        with self._cond:
            self._front += 1

    def front_exit(self) -> None:
        with self._cond:
            self._front = max(0, self._front - 1)
            self._cond.notify_all()  # 总量回落，可能解锁后台队头

    def acquire(self, stop_ev=None) -> bool:
        """后台拿票排队；返回 True=拿到额度（用完必须 release），False=排队中停止。
        准入看真实总量：active+front < limit——前台把总量顶过限后，即使有
        后台轮结束腾出坑，队头也不放行（停止补位），直到总量回落。"""
        with self._cond:
            self._ticket += 1
            tok = self._ticket
            self._waiters.append(tok)
            granted = False
            try:
                while True:
                    if (self._waiters and self._waiters[0] == tok
                            and self._active + self._front < self.limit):
                        self._waiters.popleft()
                        self._active += 1
                        granted = True
                        break
                    if stop_ev is not None and stop_ev.is_set():
                        try:
                            self._waiters.remove(tok)
                        except ValueError:
                            pass
                        break
                    self._cond.wait(1.0)
            finally:
                # 拿到额度或弃票退出都要唤醒：拿到是让下一位看到额度变化前的
                # 队列重排，弃票是让队头后移立即生效（不用等 1s tick）
                self._cond.notify_all()
            return granted

    def release(self) -> None:
        with self._cond:
            self._active = max(0, self._active - 1)
            self._cond.notify_all()


_GATES: dict[str, ModelSessionGate] = {}
_GATES_LOCK = threading.Lock()


def session_gate(model_key: str | None) -> "ModelSessionGate | None":
    """按模型配置取会话闸：公共模型用注册表 key，专属模型用它占用的端点
    （同机不同账号的模型共用一份额度）。没有配额的模型返回 None=不限。
    model_key 传 None → 当前公共配置的默认模型。"""
    from . import agent
    if model_key is None:
        agent.reload_public_models()
        model_key = agent.LLM_DEFAULT
    if model_key.startswith("user:") and model_key not in agent.LLM_MODELS:
        agent.reload_user_models(model_key.split(":", 2)[1])
    models, endpoints, _ = _session_gate_limits()
    key, limit, strict = "", None, False
    if model_key in models:
        key, limit = model_key, models[model_key]
    else:
        endpoint = session_endpoint((agent.LLM_MODELS.get(model_key) or {}).get("base") or "")
        if endpoint in endpoints:
            key, limit, strict = f"endpoint:{endpoint}", endpoints[endpoint], True
    return _gate_for(key, limit, strict)


def account_gate(account: str | None) -> "ModelSessionGate | None":
    """按执行账号取会话闸：同一账号同时在跑的会话数封顶，所有分组一致生效
    （前台也排队，账号额度管的是一个账号自己的并行度，不是算力）。
    额度来自 session-limits.json 的 accounts，未单列的账号落 default；
    没配额度返回 None=不限。"""
    account = str(account or "").strip()
    if not account or not _ACCOUNT_KEY_RE.fullmatch(account):
        return None
    _, _, accounts = _session_gate_limits()
    return _gate_for(f"account:{account}", accounts.get(account, accounts.get("default")), False)


def _gate_for(key: str, limit: int | None, strict: bool) -> "ModelSessionGate | None":
    """取（或建）一把闸：额度热更新沿用同一把闸，在跑的会话按新口径放行。"""
    if not key or not limit:
        return None
    with _GATES_LOCK:
        gate = _GATES.get(key)
        if gate is None:
            return _GATES.setdefault(key, ModelSessionGate(key, limit, strict=strict))
        gate.limit, gate.strict = limit, strict
        return gate


def session_gate_stats() -> dict:
    """已在跑会话的各模型闸快照（/api/agent/active 用）：active=在飞、waiting=排队。"""
    with _GATES_LOCK:
        return {k: g.stats() for k, g in _GATES.items()}


def gate_saturated(model_key: str | None) -> bool:
    """纯内存判断：该模型（或其端点）当前是否已到会话额度上限。
    只读进程内的模型注册表与已建的闸，不读盘、不新建闸——还没建闸视为没配额。
    派发重抽用它做候选过滤，不能因额度探测多一次磁盘访问。"""
    if not model_key:
        return False
    from . import agent
    candidates = [model_key]
    endpoint = session_endpoint((agent.LLM_MODELS.get(model_key) or {}).get("base") or "")
    if endpoint:
        candidates.append(f"endpoint:{endpoint}")
    with _GATES_LOCK:
        gate = next((_GATES[key] for key in candidates if key in _GATES), None)
        if gate is None:
            return False
        stats = gate.stats()
    return stats["total"] >= stats["limit"]
