"""生产执行的文件、环境与 OS 边界。"""
from __future__ import annotations

import hashlib
import math
import os
import secrets
import shlex
import stat
import shutil
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from videokit import cpuslot
from videokit.process import child_env

from . import execution, user_config
from .common import ROOT, CODE_DIR, SERVER_DIR, VIDEOKIT_DIR, PY, canonical_path, root_aliases, rel, tree_attr

_BWRAP_MODE: str | None = None
_CPU_SLOTS = cpuslot.load_slots()


def _sandbox_available() -> bool:
    """bwrap 可用性探测一次（结果缓存）；不可用时退回进程内隔离（ulimit + 只读路径校验）。"""
    return bool(shutil.which('bwrap')) and _bwrap_mode() != 'none'


def _local_execution() -> bool:
    """没有 bwrap（或者在 macOS 上）就在宿主直接执行。

    强制隔离的设置：STUDIO_SANDBOX=require 会在 bwrap 不可用时拒绝执行；默认 auto 则降级为
    「同一用户、ulimit 限制、文件读写仍走 FsSandbox 校验」，只适合单人本机部署。
    """
    forced = os.environ.get('STUDIO_SANDBOX', 'auto').strip().lower()
    available = sys.platform != 'darwin' and _sandbox_available()
    if forced == 'require' and not available:
        raise RuntimeError('STUDIO_SANDBOX=require 但 bwrap 不可用（安装 bubblewrap 后重试）')
    if forced == 'off':
        return True
    return not available


def _probe_argv(mode: str) -> list[str]:
    # bwrap 按参数顺序挂载：根 bind 在前，/proc 后挂避免被遮蔽。
    if mode == 'userns':
        return ['bwrap', '--unshare-user', '--unshare-pid', '--cap-drop', 'ALL',
                '--ro-bind', '/', '/', '--proc', '/proc', '--dev', '/dev', '--', '/bin/true']
    if mode == 'sysadmin':
        # 容器内 userns 挂 /proc 被禁时：宿主 CAP_SYS_ADMIN 完成挂载，
        # setpriv 在 exec 前清零全部 capabilities（探测已含清零后的 /bin/true）。
        return ['bwrap', '--unshare-pid', '--cap-drop', 'ALL',
                '--cap-add', 'cap_sys_admin', '--cap-add', 'cap_setpcap',
                '--ro-bind', '/', '/', '--proc', '/proc', '--dev', '/dev', '--',
                'setpriv', '--no-new-privs', '--bounding-set=-all',
                '--inh-caps=-all', '--ambient-caps=-all', '--', '/bin/true']
    # procless：/proc 完全不可用，部分工具（chrome 等）可能降级或失败。
    return ['bwrap', '--unshare-pid', '--cap-drop', 'ALL',
            '--ro-bind', '/', '/', '--dev', '/dev', '--', '/bin/true']


def _bwrap_mode() -> str:
    """探测一次并缓存本宿主可用的 bwrap 形态：userns > sysadmin > procless。"""
    global _BWRAP_MODE
    if _BWRAP_MODE is None:
        for mode in ('userns', 'sysadmin', 'procless'):
            try:
                probe = subprocess.run(_probe_argv(mode), stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL, timeout=10)
            except OSError:
                continue
            if probe.returncode == 0:
                _BWRAP_MODE = mode
                break
        else:
            _BWRAP_MODE = 'none'
    return _BWRAP_MODE


def ensure_dir(path: Path, mode: int = 0o700) -> None:
    """cephfs 兼容的目录确保：刚创建的目录短暂 getattr 不可见（mkdir 报 EEXIST
    且 is_dir 假阴性），此时以 lstat 为准，短重试后仍是异常才抛。"""
    try:
        path.mkdir(parents=True, exist_ok=True, mode=mode)
        return
    except FileExistsError:
        pass
    for _ in range(3):
        try:
            if stat.S_ISDIR(os.lstat(path).st_mode):
                return
        except OSError:
            pass
        time.sleep(0.05)
    if stat.S_ISDIR(os.lstat(path).st_mode):
        return
    raise FileExistsError(f'{path} 已存在且不是目录')


def gpu_devices() -> list[Path]:
    """宿主上的 GPU 设备节点：`--dev /dev` 装配的是空 devtmpfs，nvidia/dri 节点
    必须在它之后单独绑定，否则沙箱内 nvidia-smi、CUDA、torch 都报「找不到驱动」。"""
    paths = sorted(Path('/dev').glob('nvidia*'))
    if Path('/dev/dri').is_dir():
        paths += sorted(Path('/dev/dri').glob('*'))
    return paths


_SECRET_NAMES = {'.env', '.git', '.aws', '.codex', '.ssh', '.pi', '.studio-private', '.rpc-private',
                 'users.json', 'access.json', 'openviking.json', 'tai_notify.json', 'credentials', 'user-settings', 'id_rsa', 'id_ed25519'}
TMP_ROOT = Path('/tmp')
# 沙箱 /tmp 挂的是会话级临时目录：同一会话的多个工具调用共享一份，会话删除即清。
# 不能用宿主 /tmp，也不能用每次执行一个新的 tmpfs（每个 bash 调用看不到上一个的文件）。
SESSION_TMP_ROOT = Path(os.environ.get('STUDIO_SESSION_TMP', '/tmp/studio'))
# 字节码缓存放本机盘：沙箱不写字节码，否则每条 vk 都要从共享盘逐个读 .pyc（缺了还要现编译）。
# 宿主预热、沙箱只读挂载；不能放 /tmp——沙箱可写，一个执行就能给其他执行的 vk 投毒。
PYCACHE = Path(os.environ.get('STUDIO_PYCACHE') or Path.home() / '.cache' / 'muse-studio' / 'pycache')
_WARM_IMPORTS = ("import importlib, pkgutil, videokit\n"
                 "for m in pkgutil.walk_packages(videokit.__path__, 'videokit.'):\n"
                 "    if not m.name.endswith('__main__'):\n"
                 "        try:\n"
                 "            importlib.import_module(m.name)\n"
                 "        except BaseException:\n"
                 "            pass\n")


def warm_pycache() -> None:
    """把 videokit 全部子模块连同它们用到的标准库/三方库编译进 PYCACHE（服务启动时后台跑）。
    源码改了而缓存没跟上时解释器按源码时间戳判失效、现编译，只慢不错。"""
    PYCACHE.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault('PYTHONPYCACHEPREFIX', str(PYCACHE))   # 宿主上的 vk 子进程也用
    env = dict(os.environ, PYTHONPATH=f'{VIDEOKIT_DIR}:{CODE_DIR}')
    env.pop('PYTHONDONTWRITEBYTECODE', None)
    subprocess.run([PY, '-X', f'pycache_prefix={PYCACHE}', '-c', _WARM_IMPORTS], env=env,
                   cwd=str(PYCACHE), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=600, check=False)


# 这些宿主目录在沙箱内原样可见，浏览器路径可以直接沿用，不需要再挂一层
_CHROME_PASSTHROUGH = ('/usr', '/bin', '/lib', '/lib64')


def _chrome_candidates():
    """宿主上可能存在的 chrome 可执行文件（沙箱与本地执行同一份口径）。

    不使用共享 /tmp 中的包装脚本，避免把宿主临时区作为工具目录挂载。
    """
    configured = os.environ.get('VK_CHROME')
    if configured and not Path(configured).resolve().is_relative_to(TMP_ROOT):
        yield Path(configured)
    yield Path('/opt/chrome-headless-shell/chrome-headless-shell-linux64/chrome-headless-shell')
    yield Path('/opt/studio-chrome/chrome-headless-shell')
    for root in ('/opt/studio-chrome', '/opt/chrome-headless-shell'):
        try:
            yield from sorted(Path(root).glob('*/chrome-headless-shell'))
        except OSError:
            pass
    for cache in (Path.home() / '.cache/ms-playwright', Path.home() / 'Library/Caches/ms-playwright'):
        try:
            yield from sorted(cache.glob('chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell'),
                              reverse=True)
        except OSError:
            pass
    for name in ('chrome-headless-shell', 'chromium', 'google-chrome-stable', 'google-chrome'):
        found = shutil.which(name)
        if found:
            yield Path(found)


def sandbox_chrome() -> tuple[str | None, tuple[Path, Path] | None]:
    """沙箱内 VK_CHROME 与需要挂载的宿主目录（源路径 → 沙箱内同一路径）。

    浏览器可执行文件名与位置都不固定（Playwright 缓存、发行版 chromium、镜像里多一层目录），
    而且常见安装点是包了一层 shell 脚本：脚本里写死了 .real 的绝对路径。所以按宿主真实
    路径原位挂载，env 也用宿主路径——改名换到 /opt/studio-chrome 会让脚本里的绝对路径失效。
    宿主看不到浏览器（只在运行时镜像内）时返回 None，由 videokit 在沙箱内自行探测。
    """
    for path in _chrome_candidates():
        try:
            if path.resolve().is_relative_to(TMP_ROOT) or not (path.is_file() and os.access(path, os.X_OK)):
                continue
        except OSError:
            continue
        text = str(path)
        if any(text == root or text.startswith(root + '/') for root in _CHROME_PASSTHROUGH):
            return text, None
        return text, (path.parent, path.parent)
    return None, None


def _node_runtime() -> Path | None:
    """宿主 node 运行时（MG 生产链需要 node+npm）；只暴露 bin 与 npm/corepack
    自身模块树，不挂 pi harness 及其他全局包。"""
    candidates = []
    if os.environ.get('STUDIO_NODE_HOME'):
        candidates.append(Path(os.environ['STUDIO_NODE_HOME']))
    which = shutil.which('node')
    if which:
        candidates.append(Path(which).resolve().parent.parent)
    for base in candidates:
        try:
            if (base / 'bin' / 'node').is_file() and (base / 'lib' / 'node_modules' / 'npm').is_dir():
                return base
        except OSError:
            pass
    return None


# 技能库：Agent 生产时读写、右侧预览也要能打开（页面可保存的只有用户/生产两个库）
SKILL_ROOTS = ('.muse/skills', '.muse/skills-prod', '.muse/skills-user', '.muse/skills-wip')

_READ_ROOTS = ['assets', 'samples', 'learning', 'rules', 'data', 'production/jobs',
               'runtime/fonts', 'third_party',
               'AGENTS.md', 'README.md', 'docs',
               *SKILL_ROOTS]

# 成员范围（执行记录的 space=member）下，工单根换成空壳，只挂当前单
JOBS_ROOT_REL = 'production/jobs'

_SHARED_WRITE_ROOTS = ('learning',)


def is_owner_user(user: str | None) -> bool:
    return bool(user and user_config.owner(user))


def fs_sandbox_enabled() -> bool:
    return True


def cgroup_v2_available(base: Path) -> bool:
    """普通文件的写入成功不能证明内核资源限制生效。"""
    try:
        path = base.resolve()
        mounts = []
        for line in Path('/proc/self/mountinfo').read_text().splitlines():
            fields = line.split()
            separator = fields.index('-')
            mount = Path(fields[4].replace('\\040', ' ').replace('\\134', '\\'))
            if path.is_relative_to(mount):
                mounts.append((len(mount.parts), fields[separator + 1]))
        if not mounts or max(mounts)[1] != 'cgroup2':
            return False
        controllers = set((base / 'cgroup.controllers').read_text().split())
        return {'cpu', 'memory', 'pids'} <= controllers
    except (OSError, ValueError, IndexError):
        return False


def _sensitive_parts(path: Path) -> bool:
    return (any(part in _SECRET_NAMES or part.startswith('.env.') for part in path.parts)
            or path.suffix.lower() in {'.pem', '.key', '.p12', '.pfx'})


def sensitive(path: Path) -> bool:
    return _sensitive_parts(path) or path.resolve().is_relative_to(user_config.PRIVATE_ROOT.resolve())


class FileConflictError(RuntimeError):
    """乐观并发写冲突：磁盘文件的 mtime 或 sha256 与调用方基准不一致。"""

    def __init__(self, message: str, *, mtime: float | None = None, sha256: str = ''):
        super().__init__(message)
        self.mtime = mtime
        self.sha256 = sha256


class FsSandbox:
    def __init__(self, user: str, sid: str, job_tag: str = '', group: str = 'front', *, execution_id: str = ''):
        if execution_id:
            self.record = execution.load(execution_id)
        else:
            base = ROOT / 'production' / 'jobs'
            job = base / job_tag if group == 'front' else base / group / job_tag
            execution_id = execution.create(user, sid, job)
            self.record = execution.load(execution_id)
        self.id = execution_id
        self.file_bindings = {}
        self.user = self.record['user']
        self.sid = self.record['sid']
        from .common import fold_root_link
        # record 里的 job 是 resolve 后的绝对路径；软链部署（workspace → 其他仓库）下
        # 统一折回词法：argv RW 绑定、VK_JOB_ROOT/VK_CACHE_ROOT、rw_paths 同侧，
        # 否则沙箱内环境变量指向未被绑定的绝对路径，vk 写暂存 ENOENT
        self.job = fold_root_link(Path(self.record['job']))
        self.job_tag = self.job.name
        self.sample = str(self.record.get('sample') or '')
        self.group = self.job.parent.name if self.job.parent.name in ('api',) else 'front'
        self.tmp = Path(os.environ.get('STUDIO_EXECUTION_TMP', '/tmp/studio-executions')) / self.id
        ensure_dir(self.tmp)
        # 沙箱 /tmp 与 TMPDIR 同源：会话级目录，同一会话的多个工具调用/多次执行共享
        self.session_tmp = self.tmp
        if self.sid:
            self.session_tmp = SESSION_TMP_ROOT / self.sid
            ensure_dir(self.session_tmp)
        self.work = self.tmp / 'work' if self.record.get('purpose') in ('catalog', 'inspect') else execution.drafts(self.sid) if self.sid else self.job / 'work'
        ensure_dir(self.work)
        if self.record.get('purpose') not in ('catalog', 'inspect'):
            ensure_dir(self.job, mode=0o755)
        # 可读区由静态策略决定，不做存在性过滤：根未部署或 getattr 抖动时，
        # 引用其下路径应走「文件不存在」而不是「不在可读区」
        # 软链只转换路径语义，不授予整棵目标目录的访问权限。
        # 成员范围：工单只挂本单，可读区不再包含整个工单根（argv 会用 tmpfs 空壳代替）
        self.member_scope = bool(self.record.get('space') == 'member' and execution.member_job_scope())
        fold = lambda p: fold_root_link(p)
        self._readonly = [fold((ROOT / p).resolve()) for p in _READ_ROOTS
                          if not (self.member_scope and p == JOBS_ROOT_REL)]
        self._readonly.extend([fold(self.work.resolve()), fold(self.job.resolve())])
        self._readonly.extend(fold(Path(p).resolve()) for p in self.record.get('resources', []))
        self.uploads = ROOT / "production/studio/uploads" / self.sid
        if self.sid and self.uploads.is_dir():
            self._readonly.append(self.uploads)
        own_profile = user_config.profile_dir(self.user)
        if own_profile.exists():
            self._readonly.append(own_profile)
        # 技能：本人目录可写（会话里能建技能、改自己的技能）；团队成员范围还要遮住
        # 其他人的人目录——团队平铺技能与生产技能仍是只读。
        from . import skills as skills_lib
        self.skills_login = skills_lib.owner_name(self.user)
        self.skills_own = fold(skills_lib.personal_root(self.user)) if self.skills_login else None
        self.skill_scope = self.skills_login if self.member_scope else ''
        # 个人技能都在 skills-user/.users/ 下：成员整层遮空，只把自己的目录绑回来
        self._skill_masks = ([fold(skills_lib.users_root())]
                             if self.member_scope and self.skills_own is not None else [])

    @classmethod
    def from_execution(cls, identifier: str):
        return cls('', '', execution_id=identifier)

    def bind_media(self, path: Path, fd: int) -> None:
        media_file(str(path))
        self.file_bindings[path] = fd
        self._readonly.append(path)

    def ensure_job_dir(self) -> None:
        ensure_dir(self.job, mode=0o755)

    def rw_paths(self) -> list[Path]:
        from .common import fold_root_link
        paths = [self.work, self.tmp] if self.record.get('purpose') in ('catalog', 'inspect') else [self.job, self.work, self.tmp]
        paths.append(self.session_tmp)
        if self.skills_own is not None:
            if self.member_scope or self.group == 'front':
                ensure_dir(self.skills_own)   # 前台会话首次进入就能在会话里建技能
            if self.skills_own.is_dir():
                paths.append(self.skills_own)
        paths.extend(ROOT / rel for rel in _SHARED_WRITE_ROOTS)
        # 与 _readonly 同侧：折回仓库词法路径，避免穿链接的 canonical 展开破坏比较
        unique = dict.fromkeys(fold_root_link(p) for p in paths)
        return list(unique)

    def development_mode(self) -> bool:
        record = execution.load(self.id)
        return not record.get('bwrap', True)

    def uses_bwrap(self) -> bool:
        """当前执行是否实际经 bwrap 隔离挂载（与 argv() 的判定完全一致）。"""
        return (not self.development_mode()) and (not _local_execution())

    def _trusted_workspace_anchor(self, base: Path) -> tuple[Path, tuple[str, ...]]:
        """将当前执行的工作区根目录锚定到已验证的部署根，返回 (受信根真实路径, 需逐段 O_NOFOLLOW 打开的相对分量)。"""
        from .common import fold_root_link, root_link_targets
        folded = fold_root_link(Path(os.path.normpath(str(base))))
        for link, target in sorted(root_link_targets().items(), key=lambda kv: len(kv[0].parts), reverse=True):
            if folded.is_relative_to(link):
                return target, folded.relative_to(link).parts
        if folded.is_relative_to(ROOT):
            return ROOT.resolve(), folded.relative_to(ROOT).parts
        tmp_candidates = [
            SESSION_TMP_ROOT,
            Path(os.environ.get('STUDIO_SESSION_TMP', str(SESSION_TMP_ROOT))),
            Path(os.environ.get('STUDIO_EXECUTION_TMP', '/tmp/studio-executions')),
        ]
        for tmp_root in tmp_candidates:
            lex = Path(os.path.normpath(str(tmp_root)))
            real = tmp_root.resolve()
            if folded.is_relative_to(lex):
                return real, folded.relative_to(lex).parts
            if folded.is_relative_to(real):
                return real, folded.relative_to(real).parts
        raise PermissionError('工作区根目录不在受信任的部署边界内')

    def _normalize_workspace_path(self, path: Path) -> Path:
        """仅按已验证部署根归一化路径前缀（不解析未知子路径软链，兼顾镜像软链与 macOS /tmp）。"""
        from .common import fold_root_link
        folded = fold_root_link(Path(os.path.normpath(str(path))))
        tmp_candidates = [
            SESSION_TMP_ROOT,
            Path(os.environ.get('STUDIO_SESSION_TMP', str(SESSION_TMP_ROOT))),
            Path(os.environ.get('STUDIO_EXECUTION_TMP', '/tmp/studio-executions')),
        ]
        for tmp_root in tmp_candidates:
            lex = Path(os.path.normpath(str(tmp_root)))
            real = tmp_root.resolve()
            if folded.is_relative_to(lex):
                return real / folded.relative_to(lex)
            if folded.is_relative_to(real):
                return folded
        return folded

    def read_workspace_file(
        self,
        raw_path: str | Path,
        *,
        max_bytes: int,
        suffixes: tuple[str, ...] = (),
        label: str = '文件',
    ) -> tuple[bytes, str]:
        """将路径严格限定在当前执行的工作区（work/job/tmp/session_tmp）内，
        按实际 bwrap 挂载状态翻译沙箱 /tmp，拒绝敏感路径，并从已验证部署根起逐段 O_NOFOLLOW 读取普通文件。"""
        execution.load(self.id)
        if not isinstance(raw_path, (str, Path)):
            raise ValueError(f'缺少{label}路径参数')
        raw = str(raw_path).strip()
        if not raw:
            raise ValueError(f'缺少{label}路径参数')
        if any(ord(c) < 32 or ord(c) == 127 for c in raw):
            raise ValueError(f'{label}路径包含非法控制字符')
        raw_posix = raw.replace('\\', '/')
        if '..' in [seg for seg in raw_posix.split('/') if seg]:
            raise PermissionError(f'{label}路径不允许包含上级目录跳转（..）')

        p = Path(raw)
        if not p.is_absolute():
            p = ROOT / p
        p = Path(os.path.normpath(str(p)))

        raw_roots: list[Path] = []
        for attr in ('work', 'job', 'tmp', 'session_tmp'):
            r = getattr(self, attr, None)
            if r is not None:
                raw_roots.append(Path(os.path.normpath(str(r))))
        norm_roots = [(r, self._normalize_workspace_path(r)) for r in raw_roots]

        # 仅在实际经 bwrap 挂载了 --bind session_tmp /tmp 时，把沙箱视角 /tmp/<rel> 翻译到 session_tmp
        if self.uses_bwrap() and p.is_relative_to(TMP_ROOT):
            p_cand = self._normalize_workspace_path(p)
            if not any(p_cand.is_relative_to(rn) for _, rn in norm_roots):
                p = Path(os.path.normpath(str(self.session_tmp))) / p.relative_to(TMP_ROOT)

        p_norm = self._normalize_workspace_path(p)
        if _sensitive_parts(p) or _sensitive_parts(p_norm) or sensitive(p):
            raise PermissionError(f'敏感路径不允许作为{label}输入')

        matched = [(r, rn) for r, rn in norm_roots if p_norm.is_relative_to(rn)]
        if not matched:
            raise PermissionError(f'{label}必须位于当前会话工作目录内，不允许从外部目录读取')

        base_raw, base_norm = max(matched, key=lambda item: len(item[1].parts))
        if _sensitive_parts(base_raw) or sensitive(base_raw):
            raise PermissionError('工作区根目录异常')

        file_parts = p_norm.relative_to(base_norm).parts
        if not file_parts or any(seg in ('', '.', '..') for seg in file_parts):
            raise ValueError(f'{label}路径必须是具体文件，不能是目录')
        filename = file_parts[-1]
        if suffixes and not filename.lower().endswith(suffixes):
            raise ValueError(f'{label}格式必须是 {"/".join(suffixes)}')

        anchor_dir, base_parts = self._trusted_workspace_anchor(base_raw)
        if _sensitive_parts(anchor_dir):
            raise PermissionError('工作区根目录异常')

        try:
            parent_fd = os.open(str(anchor_dir), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        except FileNotFoundError:
            raise LookupError('当前会话工作目录不存在') from None
        except OSError as exc:
            raise PermissionError(f'工作区根目录不允许软链接或无法访问：{exc}') from None

        try:
            for idx, seg in enumerate((*base_parts, *file_parts[:-1])):
                try:
                    nxt = os.open(seg, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd)
                except FileNotFoundError:
                    if idx < len(base_parts):
                        raise LookupError('当前会话工作目录不存在') from None
                    raise LookupError(f'找不到{label}所在目录：{seg}') from None
                except OSError as exc:
                    raise PermissionError(f'{label}路径不允许软链接或非法目录：{exc}') from None
                os.close(parent_fd)
                parent_fd = nxt
            try:
                fd = os.open(filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent_fd)
            except FileNotFoundError:
                raise LookupError(f'找不到{label}：{filename}') from None
            except OSError as exc:
                raise PermissionError(f'{label}不允许软链接或无法打开：{exc}') from None
        finally:
            os.close(parent_fd)

        try:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                raise PermissionError(f'{label}必须是普通文件，不允许软链接或特殊文件')
            with os.fdopen(fd, 'rb') as stream:
                fd = -1
                data = stream.read(max_bytes + 1)
        finally:
            if fd >= 0:
                os.close(fd)

        return data, filename

    def resolve(self, raw: str | Path, *, write: bool = False) -> Path:
        execution.load(self.id)
        text = str(raw)
        p = Path(text)
        from .common import fold_root_link
        if self.development_mode():
            # 已验证的前台开发执行不做区检查，但路径语义仍与受限模式一致：
            # 直接 resolve 会把镜像软链（production/assets/data）展成另一个实例的
            # 物理路径，vk 据此认仓库根就会读错实例（人设图/素材串库）。
            return fold_root_link(canonical_path(p if p.is_absolute() else ROOT / p))
        if not p.is_absolute():
            p = ROOT / p
        p = canonical_path(p)
        # 镜像链接真源折回仓库词法路径再比对可读区；
        # 否则穿链接的 canonical 路径会误判为仓外路径拒绝
        p = fold_root_link(p)
        if self.member_scope and any(p.is_relative_to(mask) for mask in self._skill_masks) \
                and not (self.skills_own is not None and p.is_relative_to(self.skills_own)):
            raise PermissionError('同事的个人技能不可访问；当前账号只能用自己的技能目录')
        allowed = self._allowed(p, write)
        if sensitive(p) and not p.is_relative_to(user_config.profile_dir(self.user)):
            raise PermissionError('敏感路径不可访问')
        # 基根已折回词法且 canonical，比较时不再 resolve，避免宿主侧穿链接重新展开
        if not any(p.is_relative_to(base) for base in allowed):
            raise PermissionError(
                f'路径不在当前执行的{"可写区" if write else "可读区"}: {p}{self._deny_hint(p, write)}')
        return p

    def _allowed(self, p: Path, write: bool) -> list[Path]:
        roots = self.rw_paths() if write else self._readonly + self.rw_paths()
        return roots

    def _deny_hint(self, p: Path, write: bool) -> str:
        """拒绝信息补充存在性事实，避免「不在可读区」掩盖「路径不存在」。"""
        try:
            if not p.exists():
                return '（路径不存在）'
        except OSError:
            pass
        return ''

    def check_writable(self, path: Path) -> str | None:
        try:
            self.resolve(path, write=True)
        except (ValueError, PermissionError) as e:
            return str(e)
        return None

    @contextmanager
    def open_file(self, path: str | Path, mode: str = 'rb'):
        write = any(c in mode for c in 'wax+')
        p = self.resolve(path, write=write)
        if self.development_mode():
            if write:
                p.parent.mkdir(parents=True, exist_ok=True)
            with p.open(mode) as stream:
                yield stream
            return
        roots = self._allowed(p, write)
        base = max((b for b in roots if p.is_relative_to(b)), key=lambda b: len(b.parts))
        if base.is_file():
            base = base.parent
        parts = p.relative_to(base).parts
        if not parts:
            raise IsADirectoryError(str(p))
        # 基根是可信目录且软链部署下本身是链接：realpath 解析基根后再逐层
        # O_NOFOLLOW 打开，防替换语义对文件部件保留
        parent = os.open(os.path.realpath(base), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            for part in parts[:-1]:
                if write:
                    try:
                        os.mkdir(part, 0o700, dir_fd=parent)
                    except FileExistsError:
                        pass
                child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
                os.close(parent)
                parent = child
            flags = os.O_NOFOLLOW | os.O_NONBLOCK | (os.O_WRONLY | os.O_CREAT if write else os.O_RDONLY)
            fd = os.open(parts[-1], flags, 0o600, dir_fd=parent)
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                os.close(fd)
                raise PermissionError('只允许普通文件')
            if write:
                os.ftruncate(fd, 0)
        finally:
            os.close(parent)
        with os.fdopen(fd, mode) as f:
            yield f

    def write_atomic(self, path: str | Path, data: bytes, *,
                     base_mtime: float | int | None = None,
                     base_sha256: str = '', base_absent: bool = False) -> dict:
        """经 dir_fd + O_NOFOLLOW 校验基线并原子替换目标文件（不原地 truncate）。"""
        p = self.resolve(path, write=True)
        if self.development_mode():
            # 开发模式与 resolve/open_file 一样不做区域限制：仓库外的兄弟目录也要能写。
            # 以目标最近的已存在父目录为基准，叶子文件仍经 dir_fd + O_NOFOLLOW 落盘。
            base = p.parent
            while base.parent != base:
                try:
                    if base.is_dir():
                        break
                except OSError:
                    pass
                base = base.parent
            parts = p.relative_to(base).parts
        else:
            roots = self._allowed(p, write=True)
            base = max((b for b in roots if p.is_relative_to(b)), key=lambda b: len(b.parts))
            if base.is_file():
                base = base.parent
            parts = p.relative_to(base).parts
        if not parts:
            raise IsADirectoryError(str(p))
        expected_mt: float | None = None
        if base_mtime is not None and base_mtime != '':
            expected_mt = float(base_mtime)
            if not math.isfinite(expected_mt) or expected_mt < 0:
                raise ValueError('无效的 base_mtime')
        expected_sha = str(base_sha256 or '').strip().lower()
        parent = os.open(os.path.realpath(base), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        tmp = ''
        try:
            for part in parts[:-1]:
                try:
                    os.mkdir(part, 0o755, dir_fd=parent)
                except FileExistsError:
                    pass
                child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
                os.close(parent)
                parent = child
            existing_mode = 0o600 if base_absent else 0o644
            try:
                cur_fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
            except FileNotFoundError:
                cur_fd = None
            if cur_fd is None and expected_sha:
                raise FileConflictError('画布文件已不存在，请刷新后再保存')
            base_version = None
            if cur_fd is not None:
                try:
                    if base_absent:
                        raise FileConflictError('文件已被其他操作创建，请重新读取')
                    st = os.fstat(cur_fd)
                    if not stat.S_ISREG(st.st_mode):
                        raise PermissionError('只允许普通文件')
                    existing_mode = st.st_mode & 0o777
                    cur_sha = ''
                    need_sha = bool(expected_sha) or (
                        expected_mt is not None and (expected_mt == 0 or abs(st.st_mtime - expected_mt) > 1e-6))
                    if need_sha:
                        with os.fdopen(os.dup(cur_fd), 'rb') as rf:
                            cur_sha = hashlib.sha256(rf.read()).hexdigest()
                    if expected_mt is not None and (expected_mt == 0 or abs(st.st_mtime - expected_mt) > 1e-6):
                        raise FileConflictError('画布已被其他窗口或对话修改，请刷新后再保存',
                                                mtime=st.st_mtime, sha256=cur_sha)
                    if expected_sha and cur_sha != expected_sha:
                        raise FileConflictError('画布内容已被其他窗口或对话修改，请刷新后再保存',
                                                mtime=st.st_mtime, sha256=cur_sha)
                    if expected_sha:
                        base_version = (st.st_ino, st.st_ctime_ns, st.st_mtime_ns, st.st_size)
                finally:
                    os.close(cur_fd)
            tmp = f'.{parts[-1]}.tmp.{os.getpid()}.{secrets.token_hex(6)}'
            wfd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, existing_mode, dir_fd=parent)
            try:
                os.fchmod(wfd, existing_mode)
            except OSError:
                pass
            with os.fdopen(wfd, 'wb') as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            if base_absent:
                try:
                    os.link(tmp, parts[-1], src_dir_fd=parent, dst_dir_fd=parent, follow_symlinks=False)
                except FileExistsError as exc:
                    raise FileConflictError('文件已被其他操作创建，请重新读取') from exc
                os.unlink(tmp, dir_fd=parent)
            else:
                if base_version is not None:
                    try:
                        current = os.stat(parts[-1], dir_fd=parent, follow_symlinks=False)
                    except FileNotFoundError as exc:
                        raise FileConflictError('文件在保存过程中已被移除') from exc
                    if (current.st_ino, current.st_ctime_ns, current.st_mtime_ns, current.st_size) != base_version:
                        raise FileConflictError('文件在保存过程中已被修改')
                os.replace(tmp, parts[-1], src_dir_fd=parent, dst_dir_fd=parent)
            tmp = ''
            st_after = os.stat(parts[-1], dir_fd=parent)
            return {
                'mtime': st_after.st_mtime,
                'size': len(data),
                'sha256': hashlib.sha256(data).hexdigest(),
            }
        finally:
            if tmp:
                try:
                    os.unlink(tmp, dir_fd=parent)
                except OSError:
                    pass
            os.close(parent)

    def preview_path(self, path: Path) -> Path:
        p = self.resolve(path)
        key = hashlib.sha256((str(p) + str(p.stat().st_mtime_ns)).encode()).hexdigest()[:24]
        dst = self.work / 'previews' / f'{key}{p.suffix}'
        with self.open_file(p) as src, self.open_file(dst, 'wb') as out:
            shutil.copyfileobj(src, out)
        return dst

    def _skill_env(self) -> dict:
        """前台会话的登录名与个人技能目录：写死给 Agent，避免它从工作目录路径里猜用户名。"""
        if self.group != 'front' or self.skills_own is None:
            return {}
        return {'VK_LOGIN': self.skills_login, 'VK_SKILLS_HOME': str(self.skills_own)}

    def environment(self, socket_path: str | Path | None = None) -> dict:
        if self.development_mode():
            env = dict(os.environ)
            env.update({'STUDIO_ROOT': str(ROOT),
                        'STUDIO_MODEL_DEFAULT': self.record.get('model', {}).get('key', 'qwen'),
                        'VK_PY': PY, 'VK_HOME': str(VIDEOKIT_DIR), 'PYTHONPATH': str(VIDEOKIT_DIR) + ':' + str(CODE_DIR),
                        'PATH': str(SERVER_DIR / 'bin') + ':' + env.get('PATH', ''),
                        'VK_ISOLATED': '0', 'VK_JOB_ROOT': str(self.job),
                        **self._skill_env(),
                        'VK_SERVICE_SOCKET': str(socket_path or ''), 'STUDIO_SERVICE_SOCKET': str(socket_path or ''),
                        'PYTHONPYCACHEPREFIX': str(PYCACHE)})
            from .services import bridge_environment
            env.update(bridge_environment(socket_path))
            return child_env(env)
        env = {k: os.environ[k] for k in ('LANG', 'LC_ALL', 'TZ',
                                          'http_proxy', 'https_proxy', 'no_proxy',
                                          'HTTP_PROXY', 'HTTPS_PROXY', 'NO_PROXY')
               if k in os.environ}
        # 出网代理透传：宿主靠代理上外网（star-proxy 等），沙箱剥掉代理变量后
        # 外网全部 ENETUNREACH（内网域名直连不受影响）。
        # NODE_USE_ENV_PROXY：Node 内置 fetch/undici 默认不认代理环境变量，
        # 显式开启（Node ≥22.15 支持），否则 npx/SDK 类工具静默失败
        env.update({'NODE_USE_ENV_PROXY': '1'})
        cache = self.tmp / 'cache' if self.record.get('purpose') in ('catalog', 'inspect') else self.job / '.vk' / 'cache'
        node = _node_runtime()
        node_bin = f':{node / "bin"}' if node else ''
        env.update({'PATH': f'{SERVER_DIR / "bin"}:/usr/local/bin:/usr/bin:/bin{node_bin}',
                    'HOME': str(self.tmp / 'home'), 'TMPDIR': str(self.session_tmp),
                    'VK_CACHE_ROOT': str(self.tmp / 'cache') if self.record.get('purpose') in ('catalog', 'inspect') else str(cache), 'VK_JOB_ROOT': str(self.job),
                    'VK_JOB_SCOPE': 'current' if self.member_scope else '',
                    'XDG_CACHE_HOME': str(self.tmp / 'cache'), 'OMP_NUM_THREADS': '1', 'TERM': 'dumb',
                    'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONNOUSERSITE': '1', 'PYTHONSAFEPATH': '1', 'PYTHONPATH': str(VIDEOKIT_DIR) + ':' + str(CODE_DIR),
                    'VK_PY': PY, 'VK_HOME': str(VIDEOKIT_DIR), **self._skill_env(),
                    'VK_SERVICE_SOCKET': '/run/studio-service.sock', 'VK_ISOLATED': '1',
                    'STUDIO_SERVICE_SOCKET': '/run/studio-service.sock', 'STUDIO_ROOT': str(ROOT),
                    'STUDIO_MODEL_DEFAULT': self.record.get('model', {}).get('key', 'qwen')})
        # ASR 后端开关属于部署配置：沙箱白名单不带它，videokit 在 VK_SERVICE_SOCKET 下
        # 也不读根 .env，不透传就只能走默认腾讯云。直连调试地址 VK_ASR_QWEN3_URL
        # 刻意不带（它绕过网关，只用于本地调试）。
        for key in ('VK_ASR_PROVIDER', 'VK_ASR_BACKEND', 'VK_ASR_QWEN3_PROVIDER',
                    'VK_ASR_QWEN3_TIMEOUT', 'VK_ASR_DOUBAO_PROVIDER',
                    'VK_ASR_DOUBAO_SPEAKER_MODE', 'VK_ASR_DOUBAO_TIMEOUT'):
            if os.environ.get(key):
                env[key] = os.environ[key]
        # BYO selection/defaults are deployment metadata; provider keys stay on the host bridge.
        from videokit.providers import byo
        env.update(byo.worker_environment())
        for key in ('VK_LORA', 'VK_LORA_SCALE'):
            if key in os.environ:
                env[key] = os.environ[key]
        # 远程 Blender 渲染机的调用密钥属于部署配置，沙箱不读根 .env，
        # 不透传会让 blender-remote 技能在沙箱会话里一律 401（开发模式继承宿主环境，才显得「有的能跑」）。
        if os.environ.get('BLENDER_API_KEY'):
            env['BLENDER_API_KEY'] = os.environ['BLENDER_API_KEY']
        from .services import media_config_path
        media_config = media_config_path(socket_path)
        if media_config:
            env['VK_MEDIA_CONFIG'] = str(media_config) if _local_execution() else '/run/vk-media.json'
        # 卡号可见性跟随宿主分配（容器按 NVIDIA_VISIBLE_DEVICES 划卡），
        # 不透传等于把宿主划分的卡全部放开
        for key in ('CUDA_VISIBLE_DEVICES', 'NVIDIA_VISIBLE_DEVICES'):
            if os.environ.get(key):
                env[key] = os.environ[key]
        if PYCACHE.is_dir():
            env['PYTHONPYCACHEPREFIX'] = str(PYCACHE)
        chrome_path, _ = sandbox_chrome()
        if chrome_path:
            env['VK_CHROME'] = chrome_path
        if _local_execution():
            # 本机执行没有 bind-mount，临时区与服务桥使用真实路径；
            # 服务桥 socket 也用真实路径（沙箱不能挂到 /run）
            env.update({'HOME': str(self.tmp / 'home'), 'TMPDIR': str(self.session_tmp),
                        'XDG_CACHE_HOME': str(self.tmp / 'cache')})
            env['PATH'] = f'{SERVER_DIR / "bin"}:{Path(PY).parent}:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin'
            if socket_path:
                env['VK_SERVICE_SOCKET'] = str(socket_path)
                env['STUDIO_SERVICE_SOCKET'] = str(socket_path)
            from videokit.render.chrome import find_chrome
            try:
                env['VK_CHROME'] = str(find_chrome())
            except FileNotFoundError:
                env.pop('VK_CHROME', None)
        for p in (self.tmp / 'home', self.tmp / 'cache', cache):
            p.mkdir(parents=True, exist_ok=True)
        from .services import bridge_environment
        env.update(bridge_environment(socket_path))
        return child_env(env)

    def argv(self, command: list[str], socket_path: Path | None = None) -> list[str]:
        if self.development_mode():
            return list(command)
        if _local_execution():
            # 显式本机开发模式；不可作为对外执行边界。
            return list(command)
        mode = _bwrap_mode()
        if mode == 'none':
            raise RuntimeError('bwrap 在当前宿主不可用，拒绝在宿主执行')
        argv = ['bwrap']
        if mode == 'userns':
            argv += ['--unshare-user']
        argv += ['--unshare-pid', '--unshare-ipc',
                 '--unshare-uts', '--new-session', '--cap-drop', 'ALL', '--die-with-parent']
        if mode == 'sysadmin':
            # 挂 /proc 需要的能力仅在 bwrap 装配期保留；命令经 setpriv 清零后执行。
            argv += ['--cap-add', 'cap_sys_admin', '--cap-add', 'cap_setpcap']
        if mode != 'procless':
            argv += ['--proc', '/proc']
        # /tmp 挂会话级临时目录（不是宿主 /tmp）：多个工具调用共享同一目录，
        # 会话删除时清空；与 TMPDIR 同源，避免每次 bash 调用都是新的空 /tmp。
        argv += ['--dev', '/dev', '--tmpfs', '/dev/shm',
                 '--bind', str(self.session_tmp.resolve()), '/tmp']
        for device in gpu_devices():
            argv += ['--dev-bind', str(device), str(device)]
        if not self.record.get('network', True):
            # 网络开关（执行记录 network 字段，缺省开）：关 = 隔离网络栈；
            # 开 = 共享宿主网络（可达内网/回环服务，回环服务身份由各服务自行验证）
            argv += ['--unshare-net']
        for directory in ('/usr', '/bin', '/lib', '/lib64'):
            if Path(directory).exists():
                argv += ['--ro-bind', directory, directory]
        # machine-id：onnxruntime 遥测读不到它时回退跑 sh `blkid; hostname`，
        # 而沙箱 PATH 不含 /usr/sbin，OCR 每次都会打一行 blkid not found。
        for file in ('/etc/resolv.conf', '/etc/hosts', '/etc/nsswitch.conf', '/etc/ld.so.cache',
                     '/etc/machine-id'):
            if Path(file).exists():
                argv += ['--ro-bind', file, file]
        if Path('/etc/alternatives').exists():
            # Debian alternatives 符号链接（libblas/ffmpeg 等的 so 链接目标在这）
            argv += ['--ro-bind', '/etc/alternatives', '/etc/alternatives']
        if Path('/etc/fonts').exists():
            # chrome/fontconfig 必需（缺了启动即退/字型渲染失败）
            argv += ['--ro-bind', '/etc/fonts', '/etc/fonts']
        if Path('/etc/ssl/certs').exists():
            argv += ['--ro-bind', '/etc/ssl/certs', '/etc/ssl/certs']
        from .common import root_links
        for rel in _READ_ROOTS:
            if rel in _SHARED_WRITE_ROOTS:
                continue  # 共享可写根随 rw_paths 统一挂载。
            if self.member_scope and rel == JOBS_ROOT_REL:
                # 成员范围：工单根先挂空壳，本单随后随 rw_paths 绑定进来；
                # bwrap 在空壳里会自动建多级挂载点，分组工单与样本单同理。
                argv += ['--tmpfs', str(ROOT / rel)]
                continue
            source = ROOT / rel
            if not source.exists():
                continue
            # 只读根内的受信镜像链接（如 assets/products → 其他工作区同名路径）：
            # 整目录 bind 会让链接在沙箱内悬空（目标绝对路径不在沙箱视图）。
            # 改为 tmpfs 遮罩 + 逐 child 装配：真 child bind 本体，镜像链接把真源
            # bind 到词法路径（链接本体不进沙箱），沙箱内路径语义与宿主一致。
            links = {link for link in root_links() if link != source and link.is_relative_to(source)}
            if not links:
                argv += ['--ro-bind', str(source.resolve()), str(source)]
                continue
            argv += ['--tmpfs', str(source)]
            try:
                children = sorted(source.iterdir())
            except OSError:
                children = []
            for child in children:
                if child.is_symlink():
                    if child in links:
                        target = child.resolve()
                        if not sensitive(child) and (target.is_dir() or target.is_file()):
                            argv += ['--ro-bind', str(target), str(child)]
                    # 非受信链接不进沙箱
                    continue
                if child.is_dir():
                    argv += ['--ro-bind', str(child), str(child)]
                elif child.is_file() and not sensitive(child):
                    argv += ['--ro-bind', str(child), str(child)]
            argv += ['--remount-ro', str(source)]
        # 成员范围：先把同事的人目录遮成空壳，再让本人在 rw_paths 里可写绑定回来。
        for mask in self._skill_masks:
            argv += ['--tmpfs', str(mask)]
        # `.agents/skills/<name>` 是 Git 提供的相对软链入口，文档与大量 SKILL.md 都
        # 按它写路径；沙箱只挂 .muse 真源，这里把每个镜像软链的目标挂到词法路径
        agents = ROOT / '.agents' / 'skills'
        try:
            agent_entries = sorted(agents.iterdir()) if agents.is_dir() else []
        except OSError:
            agent_entries = []
        for entry in agent_entries:
            if not entry.is_symlink() or sensitive(entry):
                continue
            try:
                target = entry.resolve()
            except OSError:
                continue
            if target.is_dir() and target.is_relative_to(ROOT):
                argv += ['--ro-bind', str(target), str(entry)]
        # Studio 代码整目录一次只读挂载：沙箱内只用到 PATH 里的 bin/（vk、rm、ffmpeg），
        # 逐文件绑定会为每次执行多出近百个挂载点，且文件被替换时整条命令失败。
        # 代码不在工作区内：server 包（含 bin/）与 videokit 源码只读挂到原路径。
        for code in (SERVER_DIR, VIDEOKIT_DIR):
            if code.is_dir() and not code.resolve().is_relative_to(ROOT):
                argv += ['--ro-bind', str(code.resolve()), str(code)]
            elif code == SERVER_DIR and code.is_dir():
                argv += ['--ro-bind', str(code), str(code)]
        node = _node_runtime()
        if node:
            for rel in ('bin', 'lib/node_modules/npm', 'lib/node_modules/corepack'):
                source = node / rel
                if source.exists():
                    argv += ['--ro-bind', str(source), str(source)]
        for rel in ('.muse/SYSTEM_PROMPT.md', 'AGENTS.md'):
            if (ROOT / rel).exists():
                argv += ['--ro-bind', str(ROOT / rel), str(ROOT / rel)]
        # 本地 clone 入口兼容：只挂 scripts/vk 单文件，脚本内部回退到 PATH 里的 vk（.venv 不进沙箱）
        vk_entry = ROOT / 'scripts' / 'vk'
        if vk_entry.is_file():
            argv += ['--ro-bind', str(vk_entry.resolve()), str(vk_entry)]
        if self.sid and self.uploads.is_dir():
            argv += ['--ro-bind', str(self.uploads), str(self.uploads)]
        _, chrome_mount = sandbox_chrome()
        if chrome_mount:
            argv += ['--ro-bind', str(chrome_mount[0]), str(chrome_mount[1])]
        own_profile = user_config.profile_dir(self.user)
        if own_profile.is_dir():
            argv += ['--ro-bind', str(own_profile), str(own_profile)]
        writable = self.rw_paths()
        for directory in writable:
            argv += ['--bind', str(directory.resolve()), str(directory)]
        # 只读绑定必须在可写目录之后，不能被父目录的 RW 挂载覆盖。
        for file in self.record.get('resources', []):
            p = Path(file)
            if p.is_file() and not sensitive(p):
                argv += ['--ro-bind', str(p), str(p)]
        for destination, fd in self.file_bindings.items():
            argv += ['--ro-bind-data', str(fd), str(destination)]
        if PYCACHE.is_dir():
            argv += ['--ro-bind', str(PYCACHE), str(PYCACHE)]
        private = user_config.PRIVATE_ROOT.resolve()
        masks = set()
        for i, option in enumerate(argv):
            if option not in ('--ro-bind', '--bind'):
                continue
            source, destination = Path(argv[i + 1]).resolve(), Path(argv[i + 2])
            if source.is_relative_to(private):
                masks.add(destination)
            elif private.is_relative_to(source):
                masks.add(destination / private.relative_to(source))
        for mask in sorted(masks):
            argv += ['--tmpfs', str(mask), '--remount-ro', str(mask)]
        if socket_path:
            argv += ['--ro-bind', str(socket_path), '/run/studio-service.sock']
            from .services import media_config_path
            media_config = media_config_path(socket_path)
            if media_config:
                argv += ['--ro-bind', str(media_config), '/run/vk-media.json']
        for alias in root_aliases():
            argv += ['--symlink', str(ROOT), str(alias)]
        if mode == 'sysadmin':
            command = ['setpriv', '--no-new-privs', '--bounding-set=-all',
                       '--inh-caps=-all', '--ambient-caps=-all', '--', *command]
        argv += ['--remount-ro', '/', '--chdir', str(ROOT), '--', *command]
        return argv

    def limited_argv(self, command: list[str], socket_path=None) -> list[str]:
        development = self.development_mode()
        if _local_execution():
            if development:
                return list(command)
            # 本机开发保留 ulimit；不提供 OS 隔离和整树资源限制。
            limits = ('ulimit -n 1024; ulimit -c 0; ulimit -u 1024; ulimit -f 8388608; '
                      'exec ' + shlex.join(self.argv(command, socket_path)))
            return ['bash', '-c', limits]
        cores = cpuslot.choose(_CPU_SLOTS)
        if cores:
            command = ['taskset', '-c', cores, *command]
        if development:
            # 开发权限只豁免文件隔离，不豁免计算预算。
            argv = list(command)
        else:
            if not shutil.which('prlimit'):
                raise RuntimeError('prlimit 不可用，拒绝无资源限制执行')
            argv = ['prlimit', '--nofile=1024:1024', '--core=0:0', '--nproc=512:512',
                    '--as=' + str(128 * 1024 ** 3), '--fsize=' + str(4 * 1024 ** 3), '--',
                    *self.argv(command, socket_path)]
        base = os.environ.get('STUDIO_CGROUP_ROOT', '/sys/fs/cgroup/studio')
        if base == 'off':
            # 未委派 cgroup 时只保留亲和性及普通模式的 bwrap/prlimit；
            # 自行重绑核的第三方程序不受八核硬配额保护。
            return argv
        base = Path(base)
        if not cgroup_v2_available(base):
            raise RuntimeError('执行服务需要真实且可委派的 cgroup v2（CPU/memory/pids），'
                               '或显式 STUDIO_CGROUP_ROOT=off 关闭资源配额')
        directory = base / self.id
        try:
            directory.mkdir(parents=True, exist_ok=True)
            limits = [('cpu.max', '800000 100000')]
            if not development:
                limits += [('memory.max', str(24 * 1024 ** 3)), ('pids.max', '512')]
            for name, value in limits:
                fd = os.open(directory / name, os.O_WRONLY | os.O_NOFOLLOW)
                with os.fdopen(fd, 'w') as stream:
                    stream.write(value)
        except OSError as e:
            raise RuntimeError('执行服务需要可委派的 cgroup v2 目录（STUDIO_CGROUP_ROOT）') from e
        return [PY, "-I", str(SERVER_DIR / 'process_limiter.py'), str(directory), *argv]

    def check_quota(self) -> None:
        if self.development_mode():
            return
        total, count = 0, 0
        pending = []
        # 共享 learning不计入单次执行的工作区配额。
        from .common import fold_root_link
        shared = {fold_root_link(ROOT / rel) for rel in _SHARED_WRITE_ROOTS}
        roots = sorted(set(self.rw_paths()) - shared, key=lambda p: len(p.parts))
        counted = []
        for root in roots:
            if any(root.is_relative_to(parent) for parent in counted):
                continue
            counted.append(root)
            # ceph 目录自带递归字节数/文件数，一次读出；本机盘才逐个统计
            size, files = tree_attr(root, 'rbytes'), tree_attr(root, 'rfiles')
            if size is None or files is None:
                pending.append(root)
                continue
            total, count = total + size, count + files
        if total > 16 * 1024 ** 3 or count > 50000:
            raise PermissionError('当前执行工作区超过容量或文件数量限制')
        while pending:
            root = pending.pop()
            try:
                with os.scandir(root) as entries:
                    for entry in entries:
                        try:
                            if entry.is_dir(follow_symlinks=False):
                                pending.append(Path(entry.path))
                                continue
                            info = entry.stat(follow_symlinks=False)
                            # 与不跟随链接的 os.walk 一致：目录链接不计入文件数。
                            if entry.is_symlink() and entry.is_dir():
                                continue
                        except FileNotFoundError:
                            continue
                        total += info.st_size
                        count += 1
                        if total > 16 * 1024 ** 3 or count > 50000:
                            raise PermissionError('当前执行工作区超过容量或文件数量限制')
            except FileNotFoundError:
                continue

    def wrap(self, command: str) -> str:
        return shlex.join(self.argv(['bash', '-c', command]))

    def describe(self) -> str:
        target = '本样本目录' if self.sample else '本单目录'
        job = '' if self.record.get('purpose') in ('catalog', 'inspect') else f'{target} {rel(self.job)}、'
        work = str(self.work) if self.work.is_relative_to(self.tmp) else rel(self.work)
        scope = ('当前账号只能访问本单目录，其他人的工单与自己的历史工单都不在沙箱里，'
                 '不要尝试读取其他工单目录；需要旧素材就让用户重新提供。'
                 '技能：团队与生产技能只读，同事的个人技能不在沙箱里。'
                 if self.member_scope else '')
        own_skill = (f'、自己的技能目录 {rel(self.skills_own)}/（登录名就是 {self.skills_login}，'
                     '个人技能只写这里，不要从工作目录或其他路径推断登录名）'
                     if self.group == 'front' and self.skills_own is not None else '')
        return (f'系统、代码、技能、模型配置、公共特效与其他共享资源只读；'
                f'可写{job}草稿 {work}、临时区 {self.session_tmp}{own_skill} 和 learning'
                '（团队共享的经验与策略，修改时保留他人内容）。'
                f'{scope}'
                '临时区就是沙箱里的 /tmp，也是 $TMPDIR：同一会话的多个工具调用共享，'
                '会话删除时清空；宿主 /tmp 与其他会话的临时区不可访问。'
                '不要写 sessions 控制文件、共享资产库或其他工单；'
                '新建人物、场景和素材留在本单。密钥由服务端使用，不查环境或配置文件。')


def make_for_session(sid: str, meta: dict, job_tag: str = '', group: str = 'front', *, user: str = '', execution_id: str = '') -> FsSandbox:
    return FsSandbox(user=execution.require_user(user) if not execution_id else '', sid=sid,
                     job_tag=job_tag, group=group, execution_id=execution_id)



def media_file(raw: str) -> Path:
    from .common import fold_root_link, safe_relpath
    # 目录软链部署（如 workspace 指向共享仓库）下，canonical 路径在仓库外：
    # 先折回 ROOT 词法路径，与下面的词法受信根同口径比对
    path = fold_root_link(safe_relpath(raw))
    persona_root = ROOT / 'data/personas_v2'
    # 参考音色与两图一样是展示素材；档案 JSON 和其他文件仍不开放
    if path.is_relative_to(persona_root) and path.suffix.lower() not in {'.png', '.jpg', '.jpeg', '.webp', '.wav'}:
        raise PermissionError('新人设媒体入口只允许两图与参考音色音频，不开放data内档案或配置')
    roots = [persona_root, ROOT / 'production/jobs', ROOT / 'assets', ROOT / 'runtime/fonts', ROOT / 'samples/canvases',
             ROOT / 'production/studio/uploads',
             ROOT / 'production/studio/sessions',
             # 技能正文与脚本是 Agent 在本轮写入/修改的文件，右侧预览要能直接打开
             *(ROOT / p for p in SKILL_ROOTS)]
    if sensitive(path) or not any(path.is_relative_to(p) for p in roots):
        raise PermissionError('文件不在生产资源区')
    if path.is_relative_to(ROOT / 'production/studio/sessions') and 'work' not in path.relative_to(ROOT / 'production/studio/sessions').parts:
        raise PermissionError('会话控制文件不可下载')
    return path


# 页面可保存的文本类型：二进制/媒体/PDF 不在预览面板里改
_EDIT_SUFFIXES = {'.md', '.markdown', '.txt', '.json', '.jsonl', '.yaml', '.yml', '.toml', '.ini',
                  '.py', '.sh', '.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs', '.css', '.scss',
                  '.sql', '.html', '.htm', '.csv', '.tsv', '.srt', '.vtt', '.log', '.xml'}
# 可编辑目录：Agent 写文本的地方（工单、样本画布、用户/生产技能）。
# assets、人设、字体、上传区、会话控制文件仍然只读。
_EDIT_ROOTS = ('production/jobs', 'samples/canvases', '.muse/skills-user', '.muse/skills-prod')
_MAX_EDIT_BYTES = 1024 * 1024


def editable_file(raw: str) -> Path:
    """右侧预览「编辑」的写入目标：可读区白名单 + 文本后缀 + 可编辑目录。"""
    path = media_file(raw)
    if path.suffix.lower() not in _EDIT_SUFFIXES:
        raise PermissionError('只支持编辑文本文件')
    if not any(path.is_relative_to(ROOT / p) for p in _EDIT_ROOTS):
        raise PermissionError('这个目录不支持在页面上编辑')
    return path


def trusted_base(path: Path) -> tuple[Path, tuple[str, ...]]:
    """真实路径 → (所属受信根, 根内路径分量)。
    目录软链部署下真实位置可能在仓库外：只认仓库根与 ROOT 下受信目录软链的解析目标。"""
    from .common import root_link_targets
    real = path.resolve()
    bases = [ROOT.resolve()] + list(root_link_targets().values())
    try:
        base = max((b for b in bases if real.is_relative_to(b)), key=lambda b: len(b.parts))
    except ValueError as e:
        raise PermissionError('文件不在生产资源区') from e
    return base, real.relative_to(base).parts


def save_text(raw: str, content: str, seen_mtime: int | None = None) -> dict:
    """预览面板保存文本：从受信根逐段 O_NOFOLLOW 打开，写临时文件后原子替换。
    seen_mtime 是编辑开始时浏览器拿到的 mtime，磁盘变了说明文件被别处重写过。"""
    path = editable_file(raw)
    data = str(content).encode('utf-8')
    if len(data) > _MAX_EDIT_BYTES:
        raise ValueError('文件超过 1MB，请下载后改或用上传')
    base, parts = trusted_base(path)
    if not parts:
        raise ValueError('不能保存到目录')
    parent = os.open(os.path.realpath(base), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    tmp = ''
    try:
        for part in parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            os.close(parent)
            parent = child
        info = os.stat(parts[-1], dir_fd=parent)
        if not stat.S_ISREG(info.st_mode):
            raise PermissionError('只允许保存普通文件')
        if seen_mtime and int(info.st_mtime) != int(seen_mtime):
            raise ValueError('文件已被改动（可能 Agent 刚重写过），请重新打开预览再编辑')
        tmp = '.save-' + hashlib.sha1(os.fspath(path).encode() + os.urandom(8)).hexdigest()[:16]
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, parts[-1], src_dir_fd=parent, dst_dir_fd=parent)
        tmp = ''
        mtime = int(os.stat(parts[-1], dir_fd=parent).st_mtime)
        return {'path': rel(path), 'mtime': mtime, 'size': len(data)}
    finally:
        if tmp:
            try:
                os.unlink(tmp, dir_fd=parent)
            except OSError:
                pass
        os.close(parent)
