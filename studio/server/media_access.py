"""生产媒体的描述符访问与限时分享。"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import stat
import time
from pathlib import Path

from . import sandbox, user_config
from .common import ROOT


# 文件头 → 真实图片格式：扩展名不可信（仓库里有 PNG 存成 .jpg 的图，按扩展名申报 image/jpeg
# 会让带 nosniff 的响应在浏览器侧解码失败）
_IMAGE_MAGIC = ((b'\x89PNG\r\n\x1a\n', 'image/png'), (b'\xff\xd8\xff', 'image/jpeg'),
                (b'GIF87a', 'image/gif'), (b'GIF89a', 'image/gif'), (b'BM', 'image/bmp'))


def sniff_image_mime(fd: int) -> str:
    """读文件头判断真实图片格式；不是已知图片返回空串。"""
    try:
        head = os.pread(fd, 32, 0)
    except OSError:
        return ''
    for magic, mime in _IMAGE_MAGIC:
        if head.startswith(magic):
            return mime
    if head[:4] == b'RIFF' and head[8:12] == b'WEBP':
        return 'image/webp'
    return ''


def open_media(raw: str) -> tuple[Path, int]:
    path = sandbox.media_file(raw)
    # 目录软链部署下真实位置可能在仓库外：从路径所属受信根（仓库根或根下目录软链
    # 的解析目标）逐段 O_NOFOLLOW 打开，软链组件不可穿越
    base, parts = sandbox.trusted_base(path)
    parent = os.open(base, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in parts[:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            os.close(parent)
            parent = child
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            raise PermissionError('只允许生产文件')
        return path, fd
    finally:
        os.close(parent)


def _key(create=False):
    path = user_config.PRIVATE_ROOT / 'media-signing.json'
    if create:
        with user_config.config_lock('media-signing'):
            if not path.exists():
                user_config.atomic_json(path, {'key': secrets.token_hex(32)})
    return str(user_config.read_config(path).get('key') or '')


def _message(path, expires):
    info = os.stat(path, follow_symlinks=False)
    return f'{path.relative_to(ROOT)}:{expires}:{info.st_ino}:{info.st_mtime_ns}:{info.st_size}'.encode()


def issue(raw: str, seconds=900):
    path = sandbox.media_file(raw)
    expires = int(time.time()) + max(30, min(int(seconds), 3600))
    signature = hmac.new(_key(True).encode(), _message(path, expires), hashlib.sha256).hexdigest()
    from urllib.parse import urlencode
    return {'url': '/media?' + urlencode({'f': str(path.relative_to(ROOT)), 'expires': expires, 'sig': signature}), 'expires': expires}


def verify(raw: str, expires: str, signature: str) -> bool:
    try:
        stamp = int(expires)
        if not int(time.time()) <= stamp <= int(time.time()) + 3600:
            return False
        key = _key()
        if not key:
            return False
        path = sandbox.media_file(raw)
        expected = hmac.new(key.encode(), _message(path, stamp), hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature)
    except (ValueError, OSError, PermissionError):
        return False
