"""Local persona store: one JSON record + media files per persona under `data/personas_v2/<NP…>/`.

Same surface as the old database store so `personas.PersonaLibrary` stays unchanged:
records live in `<base>/<id>/persona.json`, media in `<base>/<id>/<view>-<sha256><ext>`,
and the record's `images[view]` / `reference_voice.file` hold workspace-relative paths.
Writes are atomic (temp file + rename) and serialized by an advisory lock on `<base>/.lock`.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

RECORD = 'persona.json'
_ID = re.compile(r'NP\d{6}')
_SHA = re.compile(r'[a-f0-9]{64}')
MAX_BYTES = 20 * 1024 * 1024
VIEWS = ('ref_sheet', 'full_scene', 'voice')


class PersonaDatabaseError(OSError):
    """The local persona store cannot be read or written."""


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.tmp-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


class PersonaStore:
    def __init__(self, base: Path):
        self.base = Path(base)
        self.local = threading.local()

    # ── transactions: a process-wide file lock; nested transactions are refused ──
    @contextmanager
    def transaction(self, *, allocation=False):
        if getattr(self.local, 'lock', None) is not None:
            raise RuntimeError('人设事务不能嵌套')
        self.base.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.base / '.lock', os.O_CREAT | os.O_RDWR, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            self.local.lock = fd
            yield
        finally:
            self.local.lock = None
            os.close(fd)

    def _path(self, identifier: str) -> Path:
        if not _ID.fullmatch(identifier):
            raise ValueError('人设编号格式为NP加六位数字')
        return self.base / identifier / RECORD

    def _load(self, path: Path):
        try:
            doc = json.loads(path.read_text(encoding='utf-8'))
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as error:
            raise PersonaDatabaseError(f'人设档案读取失败：{path}（{error}）') from error
        if not isinstance(doc, dict) or doc.get('id') != path.parent.name or doc.get('schema_version') != 1:
            raise ValueError(f'人设档案编号或格式不符：{path}')
        return doc

    def get(self, identifier: str, *, for_update=False):
        if for_update and getattr(self.local, 'lock', None) is None:
            raise RuntimeError('锁定人设档案须在事务内执行')
        return self._load(self._path(identifier))

    def records(self):
        if not self.base.is_dir():
            return []
        out = []
        for folder in sorted(self.base.iterdir()):
            if _ID.fullmatch(folder.name) and (folder / RECORD).is_file():
                doc = self._load(folder / RECORD)
                if doc:
                    out.append(doc)
        return out

    def count(self):
        return len(self.records())

    @staticmethod
    def _match(doc, filters, age_min, age_max, status):
        if status != 'all' and doc.get('status') != status:
            return False
        for field, value in filters.items():
            if field not in ('occupation', 'age_band', 'ethnicity', 'gender'):
                raise ValueError('人设筛选字段无效')
            if value and doc.get(field) != value:
                return False
        age = doc.get('age')
        if age_min is not None and (age is None or age < age_min):
            return False
        if age_max is not None and (age is None or age > age_max):
            return False
        return True

    def search(self, *, filters, age_min, age_max, status, limit, offset=0):
        rows = [d for d in self.records() if self._match(d, filters, age_min, age_max, status)]
        return rows[offset:offset + limit]

    def search_fields(self, fields, *, filters, age_min, age_max, status):
        rows = [d for d in self.records() if self._match(d, filters, age_min, age_max, status)]
        return [{**{f: d.get(f) for f in fields}, 'id': d['id']} for d in rows]

    def get_many(self, identifiers):
        found = [self._load(self._path(i)) for i in identifiers]
        return [d for d in found if d]

    def find(self, field, value):
        if field not in ('content_hash', 'source_alias'):
            raise ValueError('人设检索字段无效')
        return next((d for d in self.records() if d.get(field) == value), None)

    def next_number(self):
        numbers = [int(p.name[2:]) for p in self.base.iterdir() if _ID.fullmatch(p.name)] \
            if self.base.is_dir() else []
        return max(numbers, default=0) + 1

    def save(self, doc, *, insert=False):
        if getattr(self.local, 'lock', None) is None:
            raise RuntimeError('写入人设档案须在事务内执行')
        if (not isinstance(doc, dict) or doc.get('schema_version') != 1
                or doc.get('status') not in ('active', 'retired')
                or any(key.startswith('_local_') for key in doc)):
            raise ValueError('人设写入必须是完整档案，不接受运行时缓存字段')
        path = self._path(doc['id'])
        if insert and path.exists():
            raise ValueError(f'人设 {doc["id"]} 已存在')
        if not insert and not path.exists():
            raise ValueError(f'人设 {doc["id"]} 不存在')
        _atomic_write(path, json.dumps(doc, ensure_ascii=False, indent=1).encode('utf-8'))


class PersonaMedia:
    """Media live next to the record; `images[view]` stores the workspace-relative path."""

    def __init__(self, base: Path, *, root: Path):
        self.base = Path(base)
        self.root = Path(root)

    def _target(self, identifier: str, view: str, digest: str, suffix: str) -> Path:
        if not _ID.fullmatch(identifier) or view not in VIEWS:
            raise ValueError('人设媒体编号或用途无效')
        if not _SHA.fullmatch(digest):
            raise ValueError('人设媒体缺少有效内容摘要')
        folder = self.base / identifier
        if folder.is_symlink():
            raise PermissionError('人设媒体目录不能使用软链')
        return folder / f'{view}-{digest}{suffix.lower()}'

    def resolve(self, identifier: str, view: str, ref: str, digest: str, *, refresh=False) -> Path:
        path = Path(ref)
        if not path.is_absolute():
            path = self.root / path
        expected = self._target(identifier, view, digest, path.suffix)
        if path.resolve() != expected.resolve():
            raise ValueError(f'人设媒体路径不在档案目录内：{ref}')
        if not path.is_file() or path.stat().st_size > MAX_BYTES:
            raise ValueError(f'人设媒体文件缺失：{ref}')
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f'人设媒体与档案内容摘要不符：{ref}')
        return path

    def upload(self, identifier: str, view: str, source: Path, digest: str) -> str:
        data = Path(source).read_bytes()
        if len(data) > MAX_BYTES or hashlib.sha256(data).hexdigest() != digest:
            raise ValueError('来源媒体在写入期间改变或超过20MB')
        target = self._target(identifier, view, digest, Path(source).suffix)
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        try:
            return str(target.relative_to(self.root))
        except ValueError:
            return str(target)
