"""统一人设HTTP入口，沿用Studio身份和execution-bound服务桥。"""
from __future__ import annotations

import base64
import copy
import json
import re
import stat
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit
from fastapi import APIRouter, HTTPException, Request, Body
from . import common, execution, user_config
from videokit.personas import ID_RE, PersonaLibrary, result_view

from videokit.persona_store import MAX_BYTES, PersonaDatabaseError  # local JSON store in the workspace


def cache_name(view: str, suffix: str) -> str:
    return f'{view}.local{suffix}'

router = APIRouter()

_CACHE_LOCK = threading.Lock()
_DOC_CACHE_TTL = 60.0
_DOC_CACHE_MAX = 2048
_VERIFIED_MEDIA_MAX = 4096
# 仅用于只读 HTTP 缩略图/媒体请求去重：写操作即时失效；vk 侧 PersonaLibrary._verify 仍实时全量校验
_DOC_CACHE: dict[tuple[str, str], tuple[float, dict]] = {}
_VERIFIED_MEDIA: dict[str, tuple[int, int, int, str]] = {}


def _cache_put_docs(docs: list[dict]) -> None:
    if not docs:
        return
    now = time.monotonic()
    root_key = str(common.ROOT)
    with _CACHE_LOCK:
        for d in docs:
            pid = d.get('id')
            if pid:
                _DOC_CACHE[(root_key, pid)] = (now, copy.deepcopy(d))
        while len(_DOC_CACHE) > _DOC_CACHE_MAX:
            _DOC_CACHE.pop(next(iter(_DOC_CACHE)))


def _get_doc_cached(lib: PersonaLibrary, identifier: str) -> dict | None:
    now = time.monotonic()
    key = (str(common.ROOT), identifier)
    with _CACHE_LOCK:
        hit = _DOC_CACHE.get(key)
        if hit is not None:
            ts, cached = hit
            if now - ts <= _DOC_CACHE_TTL:
                return copy.deepcopy(cached)
            _DOC_CACHE.pop(key, None)
    doc = _call(lib.store.get, identifier)
    if doc:
        _cache_put_docs([doc])
    return doc


def _invalidate_persona_cache(identifier: str | None = None) -> None:
    with _CACHE_LOCK:
        if not identifier:
            _DOC_CACHE.clear()
            _VERIFIED_MEDIA.clear()
            return
        for k in [k for k in _DOC_CACHE if k[1] == identifier]:
            _DOC_CACHE.pop(k, None)
        marker = f'/data/personas_v2/{identifier}/'
        for k in [k for k in _VERIFIED_MEDIA if marker in k]:
            _VERIFIED_MEDIA.pop(k, None)


def _resolve_media_fast(lib: PersonaLibrary, identifier: str, view: str, url: str, digest: str) -> Path:
    suffix = Path(urlsplit(url).path).suffix.lower()
    allowed = ('.wav',) if view == 'voice' else ('.png', '.jpg', '.jpeg', '.webp')
    if ID_RE.fullmatch(identifier) and view in ('ref_sheet', 'full_scene', 'voice') \
            and re.fullmatch(r'[0-9a-f]{64}', digest) and suffix in allowed:
        folder = lib.media.base / identifier
        if folder.is_symlink():
            raise HTTPException(403, '人设媒体目录不能使用软链')
        candidate = folder / cache_name(view, suffix)
        try:
            st = candidate.lstat()
        except OSError:
            st = None
        if st is not None:
            if stat.S_ISLNK(st.st_mode):
                raise HTTPException(403, '人设媒体缓存不能使用软链')
            if stat.S_ISREG(st.st_mode) and 0 < st.st_size <= MAX_BYTES:
                fp = (st.st_ino, st.st_mtime_ns, st.st_size, digest)
                with _CACHE_LOCK:
                    if _VERIFIED_MEDIA.get(str(candidate)) == fp:
                        return candidate
    path = _call(lib.media.resolve, identifier, view, url, digest)
    try:
        st = path.lstat()
        if stat.S_ISREG(st.st_mode) and 0 < st.st_size <= MAX_BYTES:
            fp = (st.st_ino, st.st_mtime_ns, st.st_size, digest)
            with _CACHE_LOCK:
                _VERIFIED_MEDIA[str(path)] = fp
                while len(_VERIFIED_MEDIA) > _VERIFIED_MEDIA_MAX:
                    _VERIFIED_MEDIA.pop(next(iter(_VERIFIED_MEDIA)))
    except OSError:
        pass
    return path


def library():
    """工作区人设库：档案与两图都存在工作区 data/ 下（本地 sqlite/JSON，不依赖外部数据库）。"""
    return PersonaLibrary(common.ROOT)


def _call(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except PermissionError as e:
        raise HTTPException(403, str(e)) from e
    except PersonaDatabaseError as e:
        raise HTTPException(503, str(e)) from e
    except (ValueError, OSError, KeyError) as e:
        raise HTTPException(400, str(e)) from e


def execution_source(request):
    eid = request.scope.get('studio_execution')
    if not eid:
        raise HTTPException(403, '图片入库必须来自有效的工单执行，浏览器不能传任意宿主文件路径')
    record = _call(execution.load, eid)
    if record.get('purpose') != 'production' or record.get('finished'):
        raise HTTPException(403, '人设写入要求有效的生产执行')
    job = Path(record['job']).resolve()
    if not job.is_relative_to((common.ROOT / 'production/jobs').resolve()):
        raise HTTPException(403, '人设来源不在生产工单内')
    return record['user'], job


@router.get('/api/personas')
def get_personas(q: str = '', get: str = '', occupation: str = '', age_band: str = '',
                 ethnicity: str = '', gender: str = '', age_min: int | None = None,
                 age_max: int | None = None, status: str = 'active', limit: int = 200,
                 offset: int = 0, view: str = 'ref_sheet', request: Request = None):
    if request is not None and 'role' in request.query_params:
        raise HTTPException(400, 'role已删除；职业用occupation，镜头分工由画布决定')
    lib = library()
    if get:
        d = _call(lib.get, get)
        if d:
            _cache_put_docs([d])
        return _call(result_view, d, view) if d else None
    rows = _call(lib.search, terms=q.split(), occupation=occupation, age_band=age_band,
                 ethnicity=ethnicity, gender=gender, age_min=age_min, age_max=age_max,
                 status=status, limit=limit, offset=offset)
    _cache_put_docs(rows)
    return [_call(result_view, d, view) for d in rows]


@router.get('/api/personas/{identifier}/media/{view}')
def persona_media(identifier: str, view: str, request: Request, thumb: str = '', v: str = ''):
    lib = library()
    doc = _get_doc_cached(lib, identifier)
    if not doc:
        raise HTTPException(404, '人设不存在')
    if view == 'voice':
        ref = doc.get('reference_voice') or {}
        if not ref:
            raise HTTPException(404, '人设没有参考音色')
        url, digest = ref['file'], ref['sha256']
    elif view in ('ref_sheet', 'full_scene'):
        url, digest = doc['images'][view], doc['image_info'][view]['sha256']
    else:
        raise HTTPException(404, '人设媒体类型无效')
    path = _resolve_media_fast(lib, identifier, view, url, digest)
    from .app import api_media
    relative = str(Path('data/personas_v2') / identifier / path.name)
    return api_media(request, relative, v=v or digest[:12], thumb=thumb)


@contextmanager
def source_copy(request: Request, value: str, job: Path, *, suffixes):
    from .sandbox import FsSandbox
    from videokit.personas import safe_file
    path = _call(safe_file, common.ROOT, value, job, suffixes=suffixes)
    box = FsSandbox.from_execution(request.scope['studio_execution'])
    with tempfile.TemporaryDirectory(prefix='persona-source-') as folder:
        copied = Path(folder) / ('source' + path.suffix.lower())
        with box.open_file(path) as source:
            raw = source.read(20 * 1024 * 1024 + 1)
        if len(raw) > 20 * 1024 * 1024:
            raise HTTPException(400, '人设媒体超过20MB')
        copied.write_bytes(raw)
        yield copied, box


@router.post('/api/personas/import')
def import_persona(request: Request, body: dict = Body(...)):
    actor, job = execution_source(request)
    if set(body) != {'spec', 'images'}:
        raise HTTPException(400, '只支持spec/images；不能自行分配编号、状态或库路径')
    if not isinstance(body['spec'], dict):
        raise HTTPException(400, 'spec须为对象')
    if body['spec'].get('source_alias'):
        raise HTTPException(403, '旧来源别名只由管理员迁移绑定，生产执行不能冒用旧编号')
    if not isinstance(body['images'], dict) or set(body['images']) != {'ref_sheet', 'full_scene'}:
        raise HTTPException(400, '必须提供两张人设图')
    from contextlib import ExitStack
    from videokit.personas import IMAGE_SUFFIXES
    with ExitStack() as stack:
        folder = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix='persona-import-')))
        images = {}
        for key, value in body['images'].items():
            copied, _ = stack.enter_context(source_copy(request, str(value), job, suffixes=IMAGE_SUFFIXES))
            target = folder / (key + copied.suffix)
            target.write_bytes(copied.read_bytes())
            images[key] = str(target)
        d = _call(library().import_pair, body['spec'], images, source=folder, actor=actor, origin=job)
    _invalidate_persona_cache(d.get('id'))
    return result_view(d)


def metadata_actor(request):
    if request.scope.get('studio_execution'):
        return execution_source(request)
    from . import permissions
    actor = str(getattr(request.state, 'execution_user', '') or '')
    auth_method = str(getattr(request.state, 'auth_method', '') or '')
    if not permissions.can(actor, 'personas_admin', auth_method=auth_method):
        raise HTTPException(403, '跨工单人设修改需要人设管理权限')
    return actor, None


def status_actor(request):
    """可用性状态是团队共享标记：登录用户就能改，改动记在 reviewed_by / review_note。

    执行桥内的 Agent 仍只能改本工单本拥有者的档案（与入库、标签同口径）。
    """
    if request.scope.get('studio_execution'):
        return execution_source(request)
    actor = str(getattr(request.state, 'execution_user', '') or '')
    if not user_config.active(actor):
        raise HTTPException(403, '需要已登录的 Studio 用户')
    return actor, None


@router.post('/api/personas/voice')
def voice_persona(request: Request, body: dict = Body(...)):
    """挂/删参考音色：音频必须来自当前工单内文件，文本必须是这段音频的逐字稿。"""
    from videokit.personas import AUDIO_SUFFIXES
    if set(body) == {'id', 'clear'} and body['clear']:
        actor, job = metadata_actor(request)
        d = _call(library().clear_reference_voice, str(body['id']), actor=actor, source=job)
        _invalidate_persona_cache(d.get('id'))
        return result_view(d)
    if set(body) - {'id', 'audio', 'text', 'language'} or not {'id', 'audio', 'text'} <= set(body):
        raise HTTPException(400, '只支持id/audio/text/language（或id/clear）')
    actor, job = execution_source(request)
    with source_copy(request, str(body['audio']), job, suffixes=AUDIO_SUFFIXES) as (audio, box):
        def convert(path):
            code, output = common.run_vk(['__media__', 'persona_voice', str(path)], sandbox=box, timeout=90)
            line = next((line for line in output.splitlines() if line.startswith('STUDIO_VOICE=')), '')
            if code or not line:
                raise ValueError('参考音色转换未完成，请检查音频后重试')
            content, seconds = json.loads(line.partition('=')[2])
            return base64.b64decode(content), seconds
        d = _call(library().set_reference_voice, str(body['id']), audio, str(body['text']),
                  language=str(body.get('language') or 'Chinese'), actor=actor, source=job, convert=convert)
    _invalidate_persona_cache(d.get('id'))
    return result_view(d)


@router.post('/api/personas/tags')
def tag_persona(request: Request, body: dict = Body(...)):
    actor, job = metadata_actor(request)
    if set(body) - {'id', 'tags', 'note', 'expected_hash'} or not {'id', 'tags', 'note'} <= set(body):
        raise HTTPException(400, '只支持id/tags/note/expected_hash，不能改编号、图片、状态或来源')
    d = _call(library().update_tags, str(body['id']), body['tags'], body['note'],
              actor=actor, source=job, expected_hash=body.get('expected_hash', ''))
    _invalidate_persona_cache(d.get('id'))
    return result_view(d)


@router.post('/api/personas/status')
def status_persona(request: Request, body: dict = Body(...)):
    if set(body) != {'id', 'status', 'note'}:
        raise HTTPException(400, '状态操作只支持id/status/note')
    actor, job = status_actor(request)
    d = _call(library().set_status, str(body['id']), str(body['status']), str(body['note']),
              actor=actor, source=job)
    _invalidate_persona_cache(d.get('id'))
    return result_view(d)
