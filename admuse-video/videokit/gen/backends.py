"""videokit.gen.backends —— generation backend contract + BYO backends.

* Seedance video on Volcengine Ark (`ARK_API_KEY`)
* Kling image (`KLING_ACCESS_KEY` / `KLING_SECRET_KEY`)
* OpenAI-compatible image (`OPENAI_API_KEY` / `OPENAI_BASE_URL`)

The default TokenHub adapters live in `videokit.providers.tokenhub`; backend selection always
goes through `videokit.providers.video_backend` / `.image_backend`.
"""
from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import mimetypes
import os
import random
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlsplit

from ..providers import config as _config
from ..providers import http as service
from .receipts import persistent_submission


class BackendError(RuntimeError):
    """status 是上游 HTTP 状态码（能拿到时）：4xx 是明确拒绝，没有生成也没有计费。"""

    def __init__(self, message: str, *, status: int | None = None):
        super().__init__(message)
        self.status = status


class SubmissionUnknown(BackendError):
    """提交已结束但远端结果未知；不得作为限流或基础设施故障自动重下。"""


class BackendBusy(BackendError):
    """实例忙 / 无空闲实例（409/503 重试耗尽）——**等待型**错误：
    后端不排队，排队只在我们这一侧：任务转台账 queued，
    由 collect 轮询自动重下，不是终态失败。"""


@dataclass
class Job:
    """一个已提交的生成任务。"""
    backend: str
    slot: str
    request: dict
    jid: str = ''
    endpoint: str = ''               # 历史字段（多实例后端的实例地址）；现有后端留空
    submitted: float = field(default_factory=time.time)
    result: dict = field(default_factory=dict)      # 同步后端（图片）直接带结果
    seed: Optional[int] = None
    prompt: str = ''
    refs: list[str] = field(default_factory=list)

    @property
    def elapsed(self) -> float:
        return time.time() - self.submitted


def data_url(path: str | Path) -> str:
    p = Path(path)
    mime = mimetypes.guess_type(str(p))[0] or 'application/octet-stream'
    return f'data:{mime};base64,{base64.b64encode(p.read_bytes()).decode()}'


def _image_dims(uri: str) -> tuple[int, int] | None:
    """条件图 uri → (宽, 高)；读不到返回 None（调用方自行回退）"""
    try:
        from PIL import Image, ImageOps
        if uri.startswith('data:'):
            raw = base64.b64decode(uri.partition(',')[2])
            img = Image.open(io.BytesIO(raw))
        elif uri.startswith(('http://', 'https://')):
            import requests
            r = service.download(uri, stream=False, timeout=15)
            r.raise_for_status()
            img = Image.open(io.BytesIO(r.content))
        else:
            img = Image.open(uri)
        img = ImageOps.exif_transpose(img)
        w, h = img.size
        return (int(w), int(h)) if w and h else None
    except Exception:                            # noqa: BLE001 —— 读不到就回退
        return None


_STANDARD_ASPECTS: tuple[tuple[str, float], ...] = (
    ('21:9', 21 / 9), ('16:9', 16 / 9), ('4:3', 4 / 3),
    ('1:1', 1.0), ('3:4', 3 / 4), ('9:16', 9 / 16),
)


def fl2va_keyframe_aspect(conditions: list[dict] | None) -> str | None:
    """fl2va 输出画幅 = 首帧锚图的宽高比；与标准档位精确一致（|log diff|<0.005，如 1792x768→21:9）
    时归并到标准标签，否则保持 gcd 约简的显式 'W:H'。"""
    if not conditions:
        return None
    kfs = [c for c in conditions
           if isinstance(c, dict) and c.get('role') == 'keyframe'
           and c.get('type') == 'image']
    first = next((c for c in kfs if c.get('frame_index') == 0),
                 kfs[0] if kfs else None)
    if not first:
        return None
    dims = _image_dims(str(first.get('uri', '')))
    if not dims:
        return None
    want = math.log(dims[0] / dims[1])
    label, ratio = min(_STANDARD_ASPECTS, key=lambda row: abs(math.log(row[1]) - want))
    if abs(math.log(ratio) - want) < 0.005:
        return label
    g = math.gcd(*dims) or 1
    return f'{dims[0] // g}:{dims[1] // g}'


def _extract_task_id(data: Any) -> Optional[str]:
    """seedance 下单响应的任务 id 容错提取：id/task_id，响应可能包 data/task/result 壳。"""
    if isinstance(data, dict):
        for key in ('id', 'task_id'):
            v = data.get(key)
            if isinstance(v, str) and v.strip():
                return v.strip()
        for key in ('data', 'task', 'result'):
            found = _extract_task_id(data.get(key))
            if found:
                return found
    elif isinstance(data, list):
        for item in data:
            found = _extract_task_id(item)
            if found:
                return found
    return None


def _extract_status(data: Any) -> Optional[str]:
    """seedance 查询响应的状态容错提取：status/state（大小写不敏感），同样剥壳。"""
    if isinstance(data, dict):
        for key in ('status', 'state'):
            v = data.get(key)
            if isinstance(v, str) and v.strip():
                return v.strip().lower()
        for key in ('data', 'task', 'result'):
            found = _extract_status(data.get(key))
            if found:
                return found
    elif isinstance(data, list):
        for item in data:
            found = _extract_status(item)
            if found:
                return found
    return None


def _looks_like_video_url(v: Any) -> bool:
    return (isinstance(v, str) and v.startswith(('http://', 'https://'))
            and any(t in v.lower() for t in ('.mp4', '.mov', '.m4v', '.webm', '/content', '/video')))


def _extract_video_url(data: Any) -> Optional[str]:
    """seedance 查询响应里的产物视频 URL（content.video_url 为主，形态多变一律递归找）。"""
    if isinstance(data, dict):
        for v in data.values():
            if _looks_like_video_url(v):
                return v
            found = _extract_video_url(v)
            if found:
                return found
    elif isinstance(data, list):
        for item in data:
            found = _extract_video_url(item)
            if found:
                return found
    return None


def _retry_after(r: Any, default: float) -> float:
    """429 退避秒数：Retry-After 头 → 响应体 'try again in Ns' → 默认值。"""
    v = (getattr(r, 'headers', {}).get('Retry-After') or '').strip()
    if v.isdigit():
        return max(float(v), 1.0)
    m = re.search(r'try again in\s+(\d+)s', getattr(r, 'text', '') or '', re.IGNORECASE)
    if m:
        return max(float(m.group(1)) + 1.0, 1.0)
    return default



def _strip_media(body: dict) -> dict:
    """下单体快照：base64 换成 <media:mime,len>（保留 role/frame_index/task 等可复现结构，不撑爆磁盘）。"""
    out = json.loads(json.dumps(body))
    for c in out.get('conditions', []):
        if not isinstance(c, dict):
            continue
        u = c.get('uri', '')
        if isinstance(u, str) and u.startswith('data:'):
            head = u.split(',', 1)[0]
            c['uri'] = f'<{head},{len(u)}B>'
    for item in out.get('content', []):
        if not isinstance(item, dict):
            continue
        for key in ('image_url', 'audio_url', 'video_url'):
            box = item.get(key)
            if isinstance(box, dict):
                u = box.get('url', '')
                if isinstance(u, str) and u.startswith('data:'):
                    head = u.split(',', 1)[0]
                    box['url'] = f'<{head},{len(u)}B>'
    return out


# ── OpenAI 兼容生图（BYO：OPENAI_API_KEY / OPENAI_BASE_URL）──────────────────
class OpenAIImageBackend:
    """OpenAI Images API（或兼容网关）：无参考图走 /images/generations，有参考图走 /images/edits。"""

    name = 'openai-image'
    CHANNEL = 'openai_image'
    RATE_LIMIT_RETRIES = 10
    RATE_LIMIT_WAIT = 10.0

    def __init__(self, *, repo_root: str | Path | None = None, log=print):
        self.log = log
        self.repo_root = Path(repo_root) if repo_root else None

    @staticmethod
    def default_model() -> str:
        return _config.setting('openai_image', 'image_model', 'OPENAI_IMAGE_MODEL', 'gpt-image-1')

    def _post(self, path: str, *, slot: str, timeout: float, **kwargs) -> Any:
        last: Any = None
        for attempt in range(self.RATE_LIMIT_RETRIES + 1):
            try:
                last = service.native(self.CHANNEL, path, method='POST', timeout=timeout, **kwargs)
            except _config.ProviderConfigError as error:
                raise BackendError(str(error), status=401) from error
            except Exception as error:               # noqa: BLE001 —— 结果未知
                raise SubmissionUnknown(f'{slot} 生图请求连接中断：{type(error).__name__}: {error}') from error
            if last.status_code == 429:
                wait = _retry_after(last, self.RATE_LIMIT_WAIT)
                self.log(f'[image] 图片 {slot}：生图服务限流，{wait:.0f} 秒后重试')
                time.sleep(wait)
                continue
            return last
        raise BackendBusy(f'{slot} 生图 429 限流重试耗尽：{(last.text or "")[:200]}')

    @persistent_submission
    def submit(self, *, slot: str, prompt: str, size: str = '1024x1536',
               quality: str = 'high', model: str = '',
               images: list[str] | None = None, timeout: float = 600.0, request_id: str | None = None) -> Job:
        model = model if model and model.lower().startswith(('gpt', 'dall')) else self.default_model()
        body: dict[str, Any] = {'model': model, 'prompt': prompt, 'size': size, 'quality': quality, 'n': 1}
        if images:
            files = []
            for i, ref in enumerate(images):
                if str(ref).startswith('data:'):
                    head_, _, b64 = str(ref).partition(',')
                    mime = head_[5:].split(';', 1)[0] or 'image/png'
                    data = base64.b64decode(b64)
                else:
                    data = Path(ref).read_bytes()
                    mime = mimetypes.guess_type(str(ref))[0] or 'image/png'
                files.append(('image[]', (f'ref{i}{mimetypes.guess_extension(mime) or ".png"}', data, mime)))
            r = self._post('/images/edits', slot=slot, timeout=timeout,
                           data={k: str(v) for k, v in body.items()}, files=files)
        else:
            r = self._post('/images/generations', slot=slot, timeout=timeout, json=body)
        if r.status_code >= 400:
            raise BackendError(f'{slot} 生图失败 {r.status_code}: {r.text[:300]}', status=r.status_code)
        d = r.json()
        if not d.get('data'):
            raise BackendError(f'{slot} 生图返回空 data：{str(d)[:300]}')
        self.log(f'[image] 图片 {slot} 已生成（{model} {size}）')
        return Job(backend=self.name, slot=slot, jid=str(d.get('id', '') or d.get('created', '')),
                   request=dict(body), result=d, prompt=prompt, refs=list(images or []))

    def status(self, job: Job) -> dict:
        return {'status': 'completed'}

    def fetch(self, job: Job, dst: str | Path) -> Path:
        return save_image_result(job.result['data'][0], dst, slot=job.slot)


def save_image_result(item: dict, dst: str | Path, *, slot: str) -> Path:
    """`{'b64_json': …}` 或 `{'url': …}` → 立即落盘（供应商 URL 12–24 小时过期）。"""
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if item.get('b64_json'):
        dst.write_bytes(base64.b64decode(item['b64_json']))
        return dst
    url = str(item.get('url') or '')
    if not url:
        raise BackendError(f'{slot} 生图结果既没有 b64_json 也没有 url')
    download_to(url, dst, slot=slot)
    return dst


def download_to(url: str, dst: str | Path, *, slot: str, timeout: float = 600) -> Path:
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    part = dst.with_suffix(dst.suffix + '.part')
    with service.download(url, timeout=timeout) as response:
        status = int(getattr(response, 'status_code', 200) or 200)
        if status >= 400:
            raise BackendError(f'{slot} 下载产物失败 HTTP {status}：{url[:120]}')
        with part.open('wb') as stream:
            for chunk in response.iter_content(1024 * 1024):
                if chunk:
                    stream.write(chunk)
    part.replace(dst)
    return dst


# ── Kling 生图（BYO：KLING_ACCESS_KEY / KLING_SECRET_KEY，官方开放平台）─────────
KLING_RATIOS = (('9:16', 9 / 16), ('3:4', 3 / 4), ('2:3', 2 / 3), ('1:1', 1.0),
                ('4:3', 4 / 3), ('3:2', 3 / 2), ('16:9', 16 / 9), ('21:9', 21 / 9))


def kling_image_aspect(size: str) -> str:
    """请求尺寸 → 可灵宽高比：按对数比例取最近的一档。"""
    match = re.fullmatch(r'\s*(\d+)\s*[xX×]\s*(\d+)\s*', str(size))
    if not match or any(int(value) <= 0 for value in match.groups()):
        raise BackendError(f'可灵生图尺寸须为正整数 宽x高，实际：{size!r}', status=400)
    want = math.log(int(match.group(1)) / int(match.group(2)))
    return min(KLING_RATIOS, key=lambda row: abs(math.log(row[1]) - want))[0]


def _kling_reference(value: str | Path) -> str:
    text = str(value)
    if text.startswith(('http://', 'https://')):
        return text
    if text.startswith('data:'):
        return text.partition(',')[2]
    path = Path(text)
    if not path.is_file():
        raise BackendError(f'参考图既不是公开 URL 也不是存在的文件：{text}')
    return base64.b64encode(path.read_bytes()).decode()


class KlingImageBackend:
    """可灵生图（异步任务）：POST /v1/images/generations，GET /v1/images/generations/{id}。

    只取第一张参考图（官方接口单图参考）；多张参考图时其余忽略并提示。"""

    name = 'kling'
    CHANNEL = 'kling'
    PATH = '/v1/images/generations'
    SUCCESS = frozenset({'succeed', 'succeeded', 'success'})
    FAILED = frozenset({'failed', 'error'})
    POLL_INTERVAL = 3.0
    POLL_TIMEOUT = 900.0

    def __init__(self, *, repo_root: str | Path | None = None, log=print):
        self.log = log
        self.repo_root = repo_root

    @staticmethod
    def default_model() -> str:
        return _config.setting('kling', 'image_model', 'KLING_IMAGE_MODEL', 'kling-v2-1')

    def _call(self, method: str, path: str, **kwargs):
        try:
            return service.native(self.CHANNEL, path, method=method, timeout=120, **kwargs)
        except _config.ProviderConfigError as error:
            raise BackendError(str(error), status=401) from error

    @persistent_submission
    def submit(self, *, slot: str, prompt: str, size: str = '768x1376',
               quality: str = 'high', model: str = '', images: list[str] | None = None,
               timeout: float = 600.0, request_id: str | None = None) -> Job:
        model_name = model if model and model.lower().startswith('kling') else self.default_model()
        body: dict[str, Any] = {'model_name': model_name, 'prompt': prompt, 'n': 1,
                                'aspect_ratio': kling_image_aspect(size)}
        refs = [str(p) for p in images or ()]
        if refs:
            body['image'] = _kling_reference(refs[0])
            if len(refs) > 1:
                self.log(f'[image] 图片 {slot}：可灵只接一张参考图，其余 {len(refs) - 1} 张忽略')
        try:
            r = self._call('POST', self.PATH, json=body)
        except BackendError:
            raise
        except Exception as e:                      # noqa: BLE001
            raise SubmissionUnknown(f'{slot} 可灵下单连接中断：{type(e).__name__}: {e}') from e
        payload = r.json() if r.headers.get('content-type', '').startswith('application/json') else {}
        code = int(payload.get('code') or 0)
        if r.status_code == 429 or code in (1302, 1303):
            raise BackendBusy(f'{slot} 可灵限流：{payload.get("message") or r.text[:200]}')
        if r.status_code >= 400 or code:
            raise BackendError(f'{slot} 可灵下单失败（HTTP {r.status_code}，code {code}）：'
                               f'{payload.get("message") or r.text[:200]}', status=r.status_code if r.status_code >= 400 else 400)
        jid = str((payload.get('data') or {}).get('task_id') or '')
        if not jid:
            raise BackendError(f'{slot} 可灵下单没有返回任务 id：{str(payload)[:300]}')
        self.log(f'[image] 图片 {slot} 已提交可灵生成（{body["aspect_ratio"]}）')
        req = {k: v for k, v in body.items() if k != 'image'}
        return Job(backend=self.name, slot=slot, jid=jid, request={**req, 'model': model_name,
                   'settings': {'aspect_ratio': body['aspect_ratio']}}, prompt=prompt, refs=refs)

    def _task(self, job: Job) -> dict:
        try:
            r = self._call('GET', f'{self.PATH}/{job.jid}')
            if r.status_code >= 400:
                return {}
            return (r.json() or {}).get('data') or {}
        except BackendError:
            raise
        except Exception:                           # noqa: BLE001 —— 网络抖动按进行中
            return {}

    def status(self, job: Job) -> dict:
        raw = str(self._task(job).get('task_status') or '').lower()
        if raw in self.SUCCESS:
            return {'status': 'completed', 'raw_status': raw}
        if raw in self.FAILED:
            return {'status': 'failed', 'raw_status': raw}
        return {'status': 'processing', 'raw_status': raw}

    def fetch(self, job: Job, dst: str | Path) -> Path:
        deadline = time.time() + self.POLL_TIMEOUT
        while True:
            task = self._task(job)
            raw = str(task.get('task_status') or '').lower()
            if raw in self.SUCCESS:
                break
            if raw in self.FAILED:
                raise BackendError(f'{job.slot} 可灵生图失败：{task.get("task_status_msg") or raw}')
            if time.time() >= deadline:
                raise BackendBusy(f'{job.slot} 可灵生图 {self.POLL_TIMEOUT:.0f} 秒还没出图，下次收集时接着取')
            time.sleep(self.POLL_INTERVAL)
        images = ((task.get('task_result') or {}).get('images') or [])
        if not images or not images[0].get('url'):
            raise BackendError(f'{job.slot} 可灵任务成功但没有产物 URL')
        download_to(images[0]['url'], dst, slot=job.slot)
        self.log(f'[image] 图片 {job.slot} 已生成（可灵）')
        return Path(dst)


class SeedanceBackend:
    """Seedance 视频生成（BYO：火山方舟 Ark，ARK_API_KEY）。

参考图以 base64 data URL 直传；参考音频/视频需要公网 http(s) URL（Ark 不收内联音视频）。
模型 ID 用 ARK_SEEDANCE_MODEL / ARK_SEEDANCE_FAST_MODEL 配置（方舟控制台的模型或推理接入点 ID）。"""

    name = 'sd25'                  # 类级默认后端名（实例按 model_key 覆盖）
    MODEL = 'Seedance-2.5'         # 类级默认模型名（实例按 model_key 覆盖）
    MODELS = {'sd20-fast': 'Seedance-2.0-Fast',
              'sd25': 'Seedance-2.5'}        # GenPlan.backend → 展示名
    MODEL_ENVS = {'sd20-fast': ('ARK_SEEDANCE_FAST_MODEL', 'doubao-seedance-2-0-fast-260128'),
                  'sd25': ('ARK_SEEDANCE_MODEL', 'doubao-seedance-2-0-260128')}

    @property
    def API(self):
        try:
            return service.provider_url('seedance')
        except _config.ProviderConfigError as error:
            raise BackendError(str(error), status=401) from error
    CREATE_PATH = '/api/v3/contents/generations/tasks'
    SUCCESS = frozenset({'succeeded', 'success', 'completed', 'done', 'finished'})
    FAILED = frozenset({'failed', 'error', 'cancelled', 'canceled', 'timeout'})
    # fail fast 的审核错误码（重试无意义，改 prompt / 换参考图才是修法）
    BLOCK_CODES = ('SensitiveContentDetected', 'PrivacyInformation')

    def __init__(self, *, model_key: str = 'sd25', resolution: str = '720p',
                 repo_root: str | Path | None = None, cache_path: str | Path | None = None,
                 log=print):
        if model_key not in self.MODELS:
            raise BackendError(
                f'SeedanceBackend.model_key 只能 ' + '/'.join(repr(k) for k in self.MODELS)
                + f'，实际：{model_key!r}')
        self.name = model_key                   # 台账 Job.backend：'sd20-fast'/'sd25' 分列不混
        env, default = self.MODEL_ENVS[model_key]
        self.model = _config.setting('seedance', model_key.replace('-', '_') + '_model', env, default)
        self.resolution = resolution
        self.repo_root = repo_root
        self.log = log
        self._requests = None

    # ── 依赖 / 配置 ──
    @property
    def requests(self):
        if self._requests is None:
            try:
                import requests
            except ImportError as e:
                raise BackendError('缺 requests —— pip install requests') from e
            self._requests = service.Session()
        return self._requests

    @property
    def headers(self):
        try:
            return {**service.auth_headers('seedance'), 'Content-Type': 'application/json'}
        except _config.ProviderConfigError as error:
            raise BackendError(str(error), status=401) from error

    @staticmethod
    def _blocked(text: str) -> bool:
        return any(c in text for c in SeedanceBackend.BLOCK_CODES)


    def _content(self, conditions: list[dict], *, slot: str) -> list[dict]:
        """vk 条件（data URL / 本地路径）→ 方舟 content 条目（text 由 submit 拼在最前）。

        顺序即 prompt 里 <Picture N> 的序（与 runner._conditions 同源），不重排。"""
        out: list[dict] = []
        for c in conditions or []:
            uri = str(c.get('uri', ''))
            ctype = c.get('type', 'image')
            if uri.startswith(('http://', 'https://', 'asset://')):
                url = uri
            elif ctype != 'image':
                raise BackendError(
                    f'{slot} Seedance（方舟）的参考{"音频" if ctype == "audio" else "视频"}需要公网 http(s) URL，'
                    '不收本地文件或内联数据：先把素材放到可公开访问的地址，再在画布里写 URL', status=400)
            elif uri.startswith('data:'):
                url = uri
            else:
                p = Path(uri)
                if not p.exists():
                    raise BackendError(f'{slot} 条件媒体既不是 URL 也不是存在的文件：{uri}')
                url = data_url(p)
            if ctype == 'image':
                out.append({'type': 'image_url', 'image_url': {'url': url},
                            'role': 'reference_image'})
            elif ctype == 'audio':
                out.append({'type': 'audio_url', 'audio_url': {'url': url},
                            'role': 'reference_audio'})
            elif ctype == 'video':
                out.append({'type': 'video_url', 'video_url': {'url': url},
                            'role': 'reference_video'})
            else:
                raise BackendError(f'{slot} 未知条件类型：{ctype}')
        return out

    @staticmethod
    def _variant(prompt: str, seed: int | None) -> str:
        """sd25 无 seed：同 prompt 可能拿到同一结果（实证），重抽必换 wording。
        seed 本就按 attempt 递变，转成 take 序号后缀，让 attempt≥2 的下单文本不逐字相同。"""
        if seed is None:
            return prompt
        return f'{prompt}\n\n(alternative take #{seed % 89 + 1})'

    EDIT_TASK_TYPE = 'edit'
    OUTPUT_FORMATS = ('mp4', 'mov')
    EDIT_MODELS = frozenset({'sd25'})           # 方舟视频编辑只在 Seedance 2.5 上

    @staticmethod
    def _clamp_seconds(seconds: float) -> int:
        return min(15, max(4, math.ceil(float(seconds))))   # 后端硬约束 4-15s

    @classmethod
    def _clamp_note(cls, seconds: float) -> str:
        dur = cls._clamp_seconds(seconds)
        if float(seconds) < 4:
            return f'；计划 {seconds:.1f} 秒低于下限 4 秒，按 4 秒生成，剪辑时按实际长度用'
        if float(seconds) > 15:
            return f'；计划 {seconds:.1f} 秒超过上限 15 秒，按 {dur} 秒生成'
        return ''

    def request_body(self, content: list[dict], *, seconds: float, aspect: str | None,
                     edit: bool = False, output_format: str | None = None,
                     slot: str = '') -> dict:
        """方舟下单体（纯函数，便于单测）。

        edit=True → 视频编辑模式：omni_reference_task_type=edit、duration=-1、
        ratio=adaptive（时长/画幅跟原片），content 里必须恰好一段 reference_video。"""
        if output_format is not None and output_format not in self.OUTPUT_FORMATS:
            raise BackendError(f'{slot} output_format 只能 mp4/mov，实际：{output_format!r}')
        if edit:
            if self.name not in self.EDIT_MODELS:
                raise BackendError(f'{slot} 视频编辑只支持 sd25（Seedance 2.5），当前 {self.name}')
            nvid = sum(1 for c in content if c.get('role') == 'reference_video')
            if nvid != 1:
                raise BackendError(f'{slot} 视频编辑需要恰好 1 段原视频，实际 {nvid} 段')
            if any(c.get('role') == 'reference_audio' for c in content):
                raise BackendError(f'{slot} 视频编辑不接参考音频（声音跟原片走）')
            body = {'model': self.model, 'content': content, 'duration': -1,
                    'resolution': self.resolution, 'ratio': 'adaptive',
                    'omni_reference_task_type': self.EDIT_TASK_TYPE}
        else:
            body = {'model': self.model, 'content': content,
                    'duration': self._clamp_seconds(seconds),
                    'resolution': self.resolution, 'ratio': aspect or '9:16'}
        if output_format:
            body['output_format'] = output_format
        return body

    # ── 下单 / 查状态 / 取产物 ──
    @persistent_submission
    def submit(self, *, slot: str, prompt: str, conditions: list[dict], seconds: float,
               aspect: str = '9:16', seed: int | None = None, retries: int = 5,
               refs: list[str] | None = None, extra: dict | None = None,
               debias: bool = True, request_id: str | None = None,
               edit: bool = False, output_format: str | None = None) -> Job:
        # debias：仅内部 h3 后端用过的帧桶偏差抵消；Seedance duration 是整数秒，忽略
        # edit：方舟视频编辑模式（omni_reference_task_type=edit），时长/画幅跟原片（-1/adaptive）
        if extra:
            self.log(f'[{self.name}] 镜头 {slot}：这些参数当前后端用不到，已忽略：{sorted(extra)}')
        if edit:
            # 编辑指令要逐字送达：不加换运后缀（英文尾巴会稀释「仅修改…」的约束）
            content = [{'type': 'text', 'text': prompt}]
        else:
            content = [{'type': 'text', 'text': self._variant(prompt, seed)}]
        content += self._content(conditions, slot=slot)
        body = self.request_body(content, seconds=seconds, aspect=aspect, edit=edit,
                                 output_format=output_format, slot=slot)
        dur = body['duration']
        note = '' if edit else self._clamp_note(seconds)
        last = ''
        import requests as _rq
        for attempt in range(1, retries + 1):
            try:
                r = self.requests.post(f'{self.API}{self.CREATE_PATH}', json=body,
                                       headers=self.headers, timeout=120)
            except _rq.exceptions.RequestException as e:
                last = f'network: {type(e).__name__}: {e}'
                self.log(f'[submit] 镜头 {slot}：提交时网络出错，重试（{attempt}/{retries}）')
                if attempt < retries:
                    time.sleep(2)
                    continue
                break
            if r.status_code < 400:
                try:
                    d = r.json()
                except ValueError:
                    raise BackendError(f'{slot} 下单响应非 JSON：{r.text[:200]}')
                jid = _extract_task_id(d)
                if not jid:
                    raise BackendError(f'{slot} 下单响应无任务 id：'
                                       f'{json.dumps(d, ensure_ascii=False)[:300]}')
                what = '视频编辑，时长与画幅跟原片' if edit else f'{dur} 秒'
                self.log(f'[submit] 镜头 {slot} 已提交生成（{self.name}，{what}，'
                         f'{self.resolution}{note}）')
                return Job(backend=self.name, slot=slot, jid=jid,
                           request=_strip_media(body), seed=seed, prompt=prompt,
                           refs=list(refs or []), result=d)
            last = f'{r.status_code}: {r.text[:300]}'
            if self._blocked(r.text):                     # 审核拦截：重试无意义，fail fast
                raise BackendError(
                    f'{slot} {self.name} 审核拦截（改提示词或换参考图后重新生成）：{last}')
            if r.status_code == 429:
                wait = _retry_after(r, 65.0)
                self.log(f'[submit] 镜头 {slot}：生成服务限流，{wait:.0f} 秒后重试（{attempt}/{retries}）')
                time.sleep(wait)
                continue
            raise BackendError(f'{slot} {self.name} 下单失败 {last}', status=r.status_code)   # 4xx 参数/合规错
        raise BackendBusy(f'{slot} {self.name} 限流/网络异常重试耗尽 {last}')

    def status(self, job: Job) -> dict:
        try:
            r = self.requests.get(f'{self.API}{self.CREATE_PATH}/{job.jid}',
                                  headers=self.headers, timeout=60)
        except Exception as e:                            # noqa: BLE001 —— 网络抖动按进行中处理
            self.log(f'[status] 镜头 {job.slot}：查询进度时网络出错，当作仍在生成，稍后再查')
            return {'status': 'processing'}
        if r.status_code == 404:
            return {'status': 'failed',
                    'error': f'任务 {job.jid} 不存在（404，可能被网关清理）——重新 submit'}
        if r.status_code >= 400:                          # 429/5xx：不失败不卡死，下轮 collect 再看
            self.log(f'[status] 镜头 {job.slot}：查询进度时服务返回 {r.status_code}，当作仍在生成，稍后再查')
            return {'status': 'processing'}
        try:
            d = r.json()
        except ValueError:
            return {'status': 'processing'}
        raw = _extract_status(d) or 'unknown'
        if raw in self.SUCCESS:
            return {'status': 'completed', 'raw_status': raw}
        if raw in self.FAILED:
            return {'status': 'failed', 'raw_status': raw,
                    'error': json.dumps(d, ensure_ascii=False)[:300]}
        return {'status': 'processing', 'raw_status': raw}

    def fetch(self, job: Job, dst: str | Path, *, variant: int | None = None) -> Path:
        r = self.requests.get(f'{self.API}{self.CREATE_PATH}/{job.jid}',
                              headers=self.headers, timeout=60)
        if r.status_code >= 400:
            raise BackendError(f'{job.slot} 查询产物失败 HTTP {r.status_code}: {r.text[:200]}')
        try:
            url = _extract_video_url(r.json())
        except ValueError as e:
            raise BackendError(f'{job.slot} 产物查询响应非 JSON：{r.text[:200]}') from e
        if not url:
            raise BackendError(f'{job.slot} 任务成功但提取不到视频 URL：{r.text[:300]}')
        dst = Path(dst)
        dst.parent.mkdir(parents=True, exist_ok=True)
        part = dst.with_suffix(dst.suffix + '.part')
        part.unlink(missing_ok=True)
        return download_to(url, dst, slot=job.slot)


__all__ = ['SeedanceBackend', 'OpenAIImageBackend', 'KlingImageBackend', 'Job', 'BackendError',
           'BackendBusy', 'SubmissionUnknown', 'data_url', 'download_to', 'save_image_result',
           'fl2va_keyframe_aspect', 'kling_image_aspect', '_image_dims', '_strip_media']
