"""只读 HTML 源预览与本单静态资源 capability；不加载或执行生产代码。"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import stat
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote

from starlette.responses import FileResponse

from . import common, media_access, sandbox, store

MAX_HTML_BYTES = 2 * 1024 * 1024
MAX_SECONDS = 900
_DOMAIN = b'studio-html-preview:v1\x00'

# 显式白名单，不使用宿主 MIME 数据库或开放任意 text/application 文件。
STATIC_MIMES = {
    '.js': 'text/javascript', '.mjs': 'text/javascript', '.css': 'text/css',
    '.json': 'application/json', '.wasm': 'application/wasm',
    '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg',
    '.gif': 'image/gif', '.webp': 'image/webp', '.avif': 'image/avif',
    '.svg': 'image/svg+xml', '.ico': 'image/vnd.microsoft.icon',
    '.bmp': 'image/bmp', '.apng': 'image/apng',
    '.mp4': 'video/mp4', '.m4v': 'video/mp4', '.webm': 'video/webm',
    '.mov': 'video/quicktime', '.ogv': 'video/ogg',
    '.mp3': 'audio/mpeg', '.wav': 'audio/wav', '.ogg': 'audio/ogg',
    '.oga': 'audio/ogg', '.opus': 'audio/ogg', '.m4a': 'audio/mp4',
    '.aac': 'audio/aac', '.flac': 'audio/flac',
    '.woff': 'font/woff', '.woff2': 'font/woff2', '.ttf': 'font/ttf',
    '.otf': 'font/otf', '.eot': 'application/vnd.ms-fontobject',
    '.glb': 'model/gltf-binary', '.gltf': 'model/gltf+json',
    '.bin': 'application/octet-stream', '.ktx': 'image/ktx', '.ktx2': 'image/ktx2',
    '.vtt': 'text/vtt',
}
RESPONSE_HEADERS = {
    'Access-Control-Allow-Origin': '*',
    'X-Content-Type-Options': 'nosniff',
    'Referrer-Policy': 'no-referrer',
    'Cache-Control': 'private, no-store',
    # SVG/JSON/JS 直接导航也不能变成有身份的同源文档。
    'Content-Security-Policy': "default-src 'none'; sandbox allow-scripts; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
}
_PRIVATE_NAMES = {
    'private', 'secrets', 'credentials', 'user-settings', 'users.json', 'access.json',
    'media-signing.json', 'rpc.json', 'rpc-accounts.json', 'providers.json',
    'openviking.json', 'tai_notify.json', 'dev_mode_users.txt', 'id_rsa', 'id_ed25519',
}


class ResourceResponse(FileResponse):
    """Range 错误/断开同样释放描述符，且保留安全头。"""
    def __init__(self, fd: int, mime: str, *, headers: dict[str, str] | None = None):
        self.fd = fd
        self.security_headers = RESPONSE_HEADERS if headers is None else headers
        fd_root = '/proc/self/fd' if Path('/proc/self/fd').is_dir() else '/dev/fd'
        super().__init__(f'{fd_root}/{fd}', media_type=mime, stat_result=os.fstat(fd),
                         headers=self.security_headers)

    async def __call__(self, scope, receive, send):
        async def secured_send(message):
            if message['type'] == 'http.response.start':
                secured = {key.lower().encode(): value.encode() for key, value in self.security_headers.items()}
                message['headers'] = [(k, v) for k, v in message['headers'] if k.lower() not in secured]
                message['headers'].extend(secured.items())
            await send(message)
        try:
            await super().__call__(scope, receive, secured_send)
        finally:
            os.close(self.fd)


class PreviewError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def _parts(raw: str) -> tuple[str, ...]:
    # ASGI 已解码一次；残留 % 一律拒绝，防二次解码及不同代理的路径解释差异。
    if not isinstance(raw, str) or not raw or any(c in raw for c in '\\%:?#') or any(ord(c) < 32 or ord(c) == 127 for c in raw):
        raise PermissionError('资源路径无效')
    parts = tuple(raw.split('/'))
    if any(not p or p.startswith('.') or p.lower() in _PRIVATE_NAMES for p in parts):
        raise PermissionError('隐藏、私有或越界路径不可预览')
    return parts


def _job_directory(raw: str) -> Path:
    parts = _parts(raw)
    if (len(parts) not in (3, 4) or parts[:2] != ('production', 'jobs')
            or not common.is_job_name(parts[-1])
            or (len(parts) == 4 and (common.is_job_name(parts[2])
                                    or parts[2] != common.ARCHIVE_GROUP
                                    and common.parse_group(parts[2]) == common.SESSION_GROUP_FRONT))):
        raise PermissionError('capability 不属于合法工单目录')
    directory = common.ROOT.joinpath(*parts)
    if sandbox.sensitive(directory):
        raise PermissionError('私有目录不可预览')
    return directory


@contextmanager
def _job_fd(directory: Path):
    raw = directory.relative_to(common.ROOT).as_posix()
    _job_directory(raw)
    production = common.ROOT / 'production'
    # 仅兼容现有受信顶层 workspace 部署链接；jobs/分组/素材链接全部 O_NOFOLLOW。
    if production.is_symlink() and production not in common.root_links():
        raise PermissionError('生产目录链接不受信')
    fd = os.open(production.resolve(), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in directory.relative_to(production).parts:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def _open_file(directory: Path, job_fd: int, resource: str) -> tuple[Path, int]:
    parts = _parts(resource)
    path = directory.joinpath(*parts)
    if sandbox.sensitive(path):
        raise PermissionError('敏感文件不可预览')
    parent = os.dup(job_fd)
    fd = None
    try:
        for part in parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            os.close(parent)
            parent = child
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise PermissionError('只允许普通生产文件')
        # open_media 会 canonicalize 路径，不能单靠它拒绝本单内链接。
        # 对照已固定在本单下的描述符，防路径检查后被替换，再只使用固定描述符。
        _, media_fd = media_access.open_media(str(path))
        try:
            media_info = os.fstat(media_fd)
            if (info.st_dev, info.st_ino) != (media_info.st_dev, media_info.st_ino):
                raise PermissionError('预览文件在读取时发生替换')
        finally:
            os.close(media_fd)
        result = fd
        fd = None
        return path, result
    finally:
        if fd is not None:
            os.close(fd)
        os.close(parent)


def static_file(raw: str, host: str) -> ResourceResponse:
    """鉴权路由的工单静态文件；HTML 不执行脚本，素材仍按请求身份读取。"""
    try:
        parts = _parts(raw)
        if len(parts) < 4 or parts[:2] != ('production', 'jobs'):
            raise PermissionError('不是工单文件路径')
        boundary = 3 if common.is_job_name(parts[2]) else 4
        directory = _job_directory('/'.join(parts[:boundary]))
        resource = '/'.join(parts[boundary:])
        suffix = Path(resource).suffix.lower()
        mime = 'text/html' if suffix in ('.html', '.htm') else STATIC_MIMES.get(suffix)
        if not mime:
            raise PermissionError('不是允许的静态文件类型')
        headers = dict(RESPONSE_HEADERS)
        headers.pop('Access-Control-Allow-Origin')
        if mime == 'text/html':
            job_path = directory.relative_to(common.ROOT).as_posix() + '/'
            roots = ' '.join(host + quote(prefix + '/' + job_path, safe='/')
                             for prefix in dict.fromkeys(('', common.STUDIO_URL_PREFIX, '/studio')))
            # 保留同源只为相对素材携带登录态；sandbox 与 script-src 双重禁脚本。
            headers['Content-Security-Policy'] = '; '.join((
                "sandbox allow-same-origin", "default-src 'none'", "script-src 'none'",
                f"style-src 'unsafe-inline' {roots}", f'img-src {roots} data: blob:',
                f'media-src {roots} data: blob:', f'font-src {roots} data: blob:',
                "connect-src 'none'", "frame-src 'none'", "object-src 'none'",
                "base-uri 'none'", "form-action 'none'", "frame-ancestors 'self'",
            ))
        with _job_fd(directory) as job_fd:
            _, fd = _open_file(directory, job_fd, resource)
    except FileNotFoundError:
        raise PreviewError(404, '工单静态文件不存在') from None
    except (ValueError, PermissionError, OSError):
        raise PreviewError(403, '仅支持工单内 HTML 和静态素材，不允许隐藏路径、敏感文件、源码或软链接') from None
    try:
        return ResourceResponse(fd, mime, headers=headers)
    except BaseException:
        os.close(fd)
        raise


def _encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b'=').decode('ascii')


def issue(directory: Path, seconds: int = MAX_SECONDS) -> tuple[str, int]:
    raw = directory.relative_to(common.ROOT).as_posix()
    _job_directory(raw)
    expires = int(time.time()) + max(1, min(int(seconds), MAX_SECONDS))
    payload = json.dumps({'job': raw, 'expires': expires}, ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    key = media_access._key(True)
    if not key:
        raise PermissionError('预览签名不可用')
    signature = hmac.new(key.encode(), _DOMAIN + payload, hashlib.sha256).hexdigest()
    return _encode(payload) + '.' + signature, expires


def verify(cap: str) -> tuple[Path, int]:
    try:
        if not isinstance(cap, str) or len(cap) > 2048 or not re.fullmatch(r'[A-Za-z0-9_-]+\.[0-9a-f]{64}', cap):
            raise ValueError('invalid capability')
        encoded, signature = cap.split('.')
        payload = base64.b64decode(encoded + '=' * (-len(encoded) % 4), altchars=b'-_', validate=True)
        if _encode(payload) != encoded:
            raise ValueError('noncanonical capability')
        key = media_access._key()
        if not key or not hmac.compare_digest(hmac.new(key.encode(), _DOMAIN + payload, hashlib.sha256).hexdigest(), signature):
            raise ValueError('invalid signature')
        data = json.loads(payload)
        if not isinstance(data, dict) or set(data) != {'job', 'expires'} or type(data['expires']) is not int:
            raise ValueError('invalid payload')
        expires = data['expires']
        if not int(time.time()) <= expires <= int(time.time()) + MAX_SECONDS:
            raise ValueError('expired capability')
        return _job_directory(data['job']), expires
    except (ValueError, TypeError, KeyError, OSError, PermissionError):
        raise PreviewError(403, '预览资源凭证无效或已过期，请重新打开 HTML 预览') from None


def source_path(directory: Path, job: str) -> Path | None:
    """确定性识别顶层入口；无源 None，歧义 PreviewError(409)，不读内容。"""
    if not common.is_job_name(job) or directory.name != job:
        raise PermissionError('工单目录不匹配')
    names = []
    with _job_fd(directory) as job_fd:
        for name in (job + '.html', 'index.html'):
            try:
                info = os.stat(name, dir_fd=job_fd, follow_symlinks=False)
            except FileNotFoundError:
                continue
            if stat.S_ISREG(info.st_mode) or stat.S_ISLNK(info.st_mode):
                # 确定性入口若被替换成链接，不静默回退；真实预览会拒绝 403。
                return directory / name
        for name in os.listdir(job_fd):
            if Path(name).suffix.lower() == '.html' and not name.startswith('.'):
                info = os.stat(name, dir_fd=job_fd, follow_symlinks=False)
                if stat.S_ISREG(info.st_mode):
                    names.append(name)
    if len(names) > 1:
        raise PreviewError(409, '该工单有多个顶层 HTML，无法确定预览入口：' + '、'.join(sorted(names)) + '。请使用 <工单号>.html 或 index.html')
    source = names[0] if names else None
    return directory / source if source else None


def preview(job: str, file: str = '') -> dict:
    try:
        if not common.is_job_name(job):
            raise PreviewError(400, '工单号无效')
        directory = store.job_dir(job)
        _job_directory(directory.relative_to(common.ROOT).as_posix())
        if directory.name != job:
            raise PermissionError('工单目录不匹配')
        raw_file = (file or '').strip()
        if raw_file:
            parts = _parts(raw_file)
            if Path(parts[-1]).suffix.lower() not in ('.html', '.htm'):
                raise PreviewError(400, '只支持预览 .html/.htm 文件')
            rel_in_job = '/'.join(parts)
            sub = '/'.join(quote(p, safe='-._~') for p in parts[:-1])
        else:
            source = source_path(directory, job)
            if source is None:
                raise PreviewError(404, '该工单没有可预览的 HTML，请在工单目录放置 <工单号>.html 或 index.html；工单外字体/CDN 资源需放入本单')
            rel_in_job = source.name
            sub = ''
        with _job_fd(directory) as job_fd:
            path, fd = _open_file(directory, job_fd, rel_in_job)
            with os.fdopen(fd, 'rb') as stream:
                if os.fstat(stream.fileno()).st_size > MAX_HTML_BYTES:
                    raise PreviewError(413, 'HTML 超过 2MB，无法预览')
                content = stream.read(MAX_HTML_BYTES + 1)
                if len(content) > MAX_HTML_BYTES:
                    raise PreviewError(413, 'HTML 超过 2MB，无法预览')
            try:
                text = content.decode('utf-8-sig')
            except UnicodeDecodeError:
                raise PreviewError(422, 'HTML 必须使用 UTF-8 编码') from None
            cap, expires = issue(directory)
            base_url = common.STUDIO_URL_PREFIX + '/media-html/' + cap + '/' + (sub + '/' if sub else '')
            return {'path': path.relative_to(common.ROOT).as_posix(), 'content': text,
                    'base_url': base_url, 'expires': expires}
    except PreviewError:
        raise
    except FileNotFoundError:
        raise PreviewError(404, '工单或 HTML 文件不存在') from None
    except (ValueError, PermissionError, OSError):
        raise PreviewError(403, 'HTML 路径不可预览：不允许软链接、敏感文件或工单外路径') from None


def open_resource(cap: str, resource: str) -> tuple[Path, int, str]:
    directory, _ = verify(cap)  # 登录身份不能代替 capability。
    try:
        _parts(resource)
        mime = STATIC_MIMES.get(Path(resource).suffix.lower())
        if not mime:
            raise PermissionError('不是允许的静态资源类型')
        with _job_fd(directory) as job_fd:
            path, fd = _open_file(directory, job_fd, resource)
        return path, fd, mime
    except FileNotFoundError:
        raise PreviewError(404, '本单预览资源不存在；工单外字体/CDN 资源需放入本单') from None
    except (ValueError, PermissionError, OSError):
        raise PreviewError(403, '预览仅支持本单静态资源，不允许 HTML、代码、隐藏路径、私有文件或软链接；工单外字体/CDN 资源需放入本单') from None
