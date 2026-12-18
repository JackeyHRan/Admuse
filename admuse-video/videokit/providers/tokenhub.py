"""Tencent Cloud TokenHub adapters (default provider mode).

One key for everything: `TOKENHUB_API_KEY_PERSONAL` (environment only). Every model used must be
enabled through the TokenHub CLI. See `vk doc tokenhub` for setup.

* `TokenHubImage`  – MiniMax H3-Image, synchronous. `/v1/wand/minimax-image/generation`
  (text-to-image) or `/edits` (1–16 reference images as data URLs / public URLs).
  Hy-Image 3.5 uses `/v1/wand/hunyuan-image/v35-generation` for both input modes.
* `TokenHubVideo`  – MiniMax H3 video, asynchronous submit + poll on
  `/v1/wand/minimax-video-v2/...`. vk conditions map to `content[]`: reference images/videos/
  audios → reference mode; keyframes → first_frame / last_frame. The model generates its own
  audio track (native audio).
* `TokenHubTTS`    – MiniMax speech, `/v1/wand/minimax-tts/sync_tts` (hex audio).

Result URLs expire (12–24 h), so every result is downloaded as soon as the task succeeds.
Reference docs: https://cloud.tencent.com/document/product/1823/140911 (image),
/135737 (video), /135796 (TTS).
"""
from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Any

from ..gen.receipts import persistent_submission
from . import config as _config
from . import http

CHANNEL = 'tokenhub'

VIDEO_RATIOS = ('21:9', '16:9', '4:3', '1:1', '3:4', '9:16')
VIDEO_STATUS = {'succeeded': 'completed', 'failed': 'failed', 'cancelled': 'failed',
                'queued': 'processing', 'running': 'processing'}


def _err(error: Exception, *, status: int | None = None):
    from ..gen.backends import BackendError
    return BackendError(str(error), status=status if status is not None else getattr(error, 'status', None))


def _call(path: str, *, method: str = 'POST', what: str, timeout: float = 120, **kwargs):
    """POST/GET a TokenHub path; config errors → BackendError(401) (nothing was billed)."""
    from ..gen.backends import BackendBusy, BackendError, SubmissionUnknown
    try:
        response = http.native(CHANNEL, path, method=method, timeout=timeout, **kwargs)
    except _config.ProviderConfigError as error:
        raise BackendError(str(error), status=401) from error
    except Exception as error:                      # noqa: BLE001 — outcome unknown
        if method == 'POST':
            raise SubmissionUnknown(f'{what}: connection lost ({type(error).__name__}: {error})') from error
        raise
    if response.status_code == 429:
        raise BackendBusy(f'{what}: TokenHub rate limit (429): {response.text[:200]}')
    try:
        http.raise_for_tokenhub(response, what=what)
    except http.ProviderHTTPError as error:
        raise BackendError(str(error), status=error.status) from error
    try:
        return response.json()
    except ValueError as error:
        raise BackendError(f'{what}: TokenHub returned non-JSON: {response.text[:200]}') from error


def media_url(value: str | Path, *, default_mime: str = 'application/octet-stream') -> str:
    """Local path / data URL / public URL → something TokenHub accepts (URL or data URI)."""
    from ..gen.backends import BackendError, data_url
    text = str(value)
    if text.startswith(('http://', 'https://', 'data:')):
        return text
    path = Path(text)
    if not path.is_file():
        raise BackendError(f'reference media is neither a URL nor an existing file: {text}', status=400)
    return data_url(path)


# ── image ─────────────────────────────────────────────────────────────────────
class TokenHubImage:
    """Synchronous MiniMax and Hunyuan image generation on TokenHub."""

    name = 'tokenhub-image'
    CHANNEL = CHANNEL

    def __init__(self, *, repo_root: str | Path | None = None, log=print):
        self.repo_root = Path(repo_root) if repo_root else None
        self.log = log

    @staticmethod
    def default_model() -> str:
        return _config.model(CHANNEL, 'image', 'TOKENHUB_IMAGE_MODEL')

    @staticmethod
    def normalize_size(size: str) -> str:
        """H3-Image needs area ≥ 655,360 px and aspect 1:3–3:1; scale small sizes up."""
        try:
            w, h = (int(v) for v in str(size).lower().replace('×', 'x').split('x'))
        except ValueError:
            return '1536x2720'
        if w <= 0 or h <= 0:
            return '1536x2720'
        area = w * h
        if area < 655_360:
            k = math.sqrt(655_360 / area)
            w, h = math.ceil(w * k / 16) * 16, math.ceil(h * k / 16) * 16
        return f'{w}x{h}'

    def _submit_hunyuan(self, *, slot: str, prompt: str, size: str, model_id: str,
                        refs: list[str], timeout: float):
        from ..gen.backends import BackendError, Job

        try:
            width, height = (int(value) for value in str(size).lower().replace('×', 'x').split('x'))
        except ValueError:
            width = height = 0
        if not (256 <= width <= 8192 and 256 <= height <= 8192
                and width * height <= 4096 ** 2):
            raise BackendError(f'image {slot}: Hy-Image 3.5 requires width and height in 256–8192 '
                               'and at most 16,777,216 pixels', status=400)
        if len(refs) > 20:
            raise BackendError(f'image {slot}: Hy-Image 3.5 accepts at most 20 reference images', status=400)

        content = [{'type': 'text', 'text': prompt}]
        content.extend({'type': 'image_url', 'image_url': {'url': media_url(ref)}} for ref in refs)
        normalized_size = f'{width}x{height}'
        data = _call('/wand/hunyuan-image/v35-generation', what=f'image {slot}', timeout=timeout,
                     json={'model': model_id, 'size': normalized_size,
                           'messages': [{'role': 'user', 'content': content}]})
        choice = (data.get('choices') or [{}])[0]
        image = (choice.get('delta') or {}).get('image') or {}
        url = str(image.get('url') or '')
        request_id = str(data.get('request_id') or data.get('id') or '')
        if not url:
            error = data.get('error') or {}
            reason = error.get('message') or choice.get('finish_reason') or 'missing image URL'
            raise BackendError(f'image {slot}: Hy-Image 3.5 returned no image '
                               f'(request {request_id or "unknown"}): {str(reason)[:300]}')

        self.log(f'[image] 图片 {slot} 已生成（{model_id} {normalized_size}）')
        return Job(backend=self.name, slot=slot, jid=request_id,
                   request={'model': model_id, 'size': normalized_size, 'requested_size': size,
                            'ref_count': len(refs)},
                   result={'data': [{'url': url}]}, prompt=prompt, refs=refs)

    @persistent_submission
    def submit(self, *, slot: str, prompt: str, size: str = '768x1376', quality: str = 'high',
               model: str = '', images: list[str] | None = None, timeout: float = 600.0,
               request_id: str | None = None):
        from ..gen.backends import BackendError, Job
        requested_model = (model or '').strip().lower()
        model_id = (requested_model if requested_model == _config.HY_IMAGE_35
                    or requested_model.startswith('minimax-image') else self.default_model())
        refs = [str(ref) for ref in images or ()]
        if model_id == _config.HY_IMAGE_35:
            return self._submit_hunyuan(slot=slot, prompt=prompt, size=size, model_id=model_id,
                                        refs=refs, timeout=timeout)
        body: dict[str, Any] = {'model': model_id, 'prompt': prompt, 'n': 1,
                                'size': self.normalize_size(size), 'output_format': 'png',
                                'response_format': 'url'}
        path = '/wand/minimax-image/generation'
        if refs:
            body['images'] = [{'image_url': media_url(r)} for r in refs[:16]]
            path = '/wand/minimax-image/edits'
            if len(refs) > 16:
                self.log(f'[image] {slot}: H3-Image takes at most 16 reference images; extra ones ignored')

        data = _call(path, json=body, what=f'image {slot}', timeout=timeout)
        if not data.get('data'):
            raise BackendError(f'image {slot}: TokenHub returned no data: {str(data)[:300]}')
        snapshot = {k: v for k, v in body.items() if k != 'images'}
        snapshot['ref_count'] = len(refs)
        self.log(f'[image] 图片 {slot} 已生成（{model_id} {body["size"]}）')
        return Job(backend=self.name, slot=slot, jid=str(data.get('request_id') or data.get('created') or ''),
                   request={**snapshot, 'requested_size': size}, result=data, prompt=prompt, refs=refs)

    def status(self, job) -> dict:
        return {'status': 'completed'}

    def fetch(self, job, dst: str | Path) -> Path:
        from ..gen.backends import save_image_result
        return save_image_result(job.result['data'][0], dst, slot=job.slot)


# ── video ─────────────────────────────────────────────────────────────────────
class TokenHubVideo:
    """MiniMax H3 video on TokenHub (async). Registered as GenPlan(backend='h3')."""

    name = 'h3'
    CHANNEL = CHANNEL
    SUBMIT = '/wand/minimax-video-v2/generation'
    TASK = '/wand/minimax-video-v2/tasks/{}'

    def __init__(self, *, resolution: str = '768P', repo_root: str | Path | None = None,
                 log=print, **_ignored):
        self.repo_root = repo_root
        self.log = log
        res = str(resolution or '').upper()
        self.resolution = res if res in ('768P', '2K', '480P') else '768P'

    @property
    def MODEL(self) -> str:                                   # noqa: N802 — backend contract name
        return _config.model(CHANNEL, 'video', 'TOKENHUB_VIDEO_MODEL')

    model = MODEL

    @staticmethod
    def clamp_seconds(seconds: float) -> int:
        return min(15, max(4, math.ceil(float(seconds))))

    def content(self, prompt: str, conditions: list[dict], *, slot: str) -> list[dict]:
        from ..gen.backends import BackendError
        items: list[dict] = [{'type': 'text', 'text': prompt}]
        keyframes = [c for c in conditions or [] if c.get('role') == 'keyframe']
        if keyframes and len(keyframes) != len(conditions or []):
            raise BackendError(f'{slot}: first/last-frame mode cannot be mixed with reference media',
                               status=400)
        counts = {'image': 0, 'video': 0, 'audio': 0}
        for c in conditions or []:
            kind = c.get('type', 'image')
            url = media_url(c.get('uri', ''))
            if c.get('role') == 'keyframe':
                role = 'last_frame' if c.get('frame_index') == -1 else 'first_frame'
                items.append({'type': 'image_url', 'image_url': {'url': url}, 'role': role})
                continue
            if kind not in counts:
                raise BackendError(f'{slot}: unknown condition type {kind!r}', status=400)
            counts[kind] += 1
            items.append({'type': f'{kind}_url', f'{kind}_url': {'url': url},
                          'role': f'reference_{kind}'})
        if counts['image'] > 9 or counts['video'] > 3 or counts['audio'] > 3 or sum(counts.values()) > 12:
            raise BackendError(f'{slot}: MiniMax H3 reference mode allows ≤9 images, ≤3 videos, '
                               f'≤3 audios (≤12 total); got {counts}', status=400)
        return items

    def request_body(self, prompt: str, conditions: list[dict], *, seconds: float,
                     aspect: str | None, slot: str = '') -> dict:
        body: dict[str, Any] = {'model': self.MODEL,
                                'content': self.content(prompt, conditions, slot=slot),
                                'resolution': self.resolution,
                                'duration': self.clamp_seconds(seconds)}
        keyframe = any(c.get('role') == 'keyframe' for c in conditions or [])
        if not keyframe:
            body['ratio'] = aspect if aspect in VIDEO_RATIOS else '9:16'
        return body

    # kept for `vk raw video --dry-run`
    def build_request(self, *, prompt: str, conditions: list[dict], seconds: float,
                      aspect: str = '9:16', **_ignored) -> dict:
        return self.request_body(prompt, conditions, seconds=seconds, aspect=aspect, slot='raw')

    @persistent_submission
    def submit(self, *, slot: str, prompt: str, conditions: list[dict], seconds: float,
               aspect: str = '9:16', seed: int | None = None, retries: int = 5,
               refs: list[str] | None = None, extra: dict | None = None,
               debias: bool = True, request_id: str | None = None):
        from ..gen.backends import BackendError, Job, _strip_media
        extra = dict(extra or {})
        if extra.pop('keep_original_ref_audio', None):
            self.log(f'[h3] 镜头 {slot}：TokenHub 的 MiniMax H3 不支持原样复用参考音频，'
                     '参考音频只作声音参考，成片音轨由模型重新生成')
        # H3 on TokenHub takes no seed: vary the wording per attempt so retakes differ.
        text = prompt if seed is None else f'{prompt}\n\n(alternative take #{seed % 89 + 1})'
        body = self.request_body(text, conditions, seconds=seconds, aspect=aspect, slot=slot)

        data = _call(self.SUBMIT, json=body, what=f'video {slot}', timeout=300)
        jid = str(data.get('task_id') or '')
        if not jid:
            raise BackendError(f'video {slot}: TokenHub returned no task_id: {str(data)[:300]}')
        # stale-detection keys the runner records next to the request (not sent upstream)
        request = {**_strip_media(body), **{k: v for k, v in extra.items()
                                            if k in ('audio_ref', 'video_refs', 'ref_scale')}}
        job = Job(backend=self.name, slot=slot, jid=jid, request=request,
                  seed=seed, prompt=prompt, refs=list(refs or []), result=data)
        if float(seconds) != body['duration']:
            note = f'（计划 {float(seconds):.1f} 秒，按 {body["duration"]} 秒生成，剪辑时按实际长度用）'
        else:
            note = ''
        self.log(f'[submit] 镜头 {slot} 已提交生成（{self.MODEL}，{body["duration"]} 秒，'
                 f'{self.resolution}）{note}')
        return job

    def _task(self, job) -> dict:
        data = _call(self.TASK.format(job.jid), method='GET', what=f'video {job.slot}', timeout=60)
        return data.get('task') or {}

    def status(self, job) -> dict:
        try:
            task = self._task(job)
        except Exception as error:                  # noqa: BLE001 — network blips = still running
            status = getattr(error, 'status', None)
            if status in (400, 404):
                return {'status': 'failed', 'error': str(error)}
            self.log(f'[status] 镜头 {job.slot}：查询进度时出错，当作仍在生成，稍后再查')
            return {'status': 'processing'}
        raw = str(task.get('status') or '').lower()
        out = {'status': VIDEO_STATUS.get(raw, 'processing'), 'raw_status': raw}
        if out['status'] == 'failed':
            out['error'] = json.dumps(task.get('error') or {}, ensure_ascii=False)[:300]
        return out

    def fetch(self, job, dst: str | Path, *, variant: int | None = None) -> Path:
        from ..gen.backends import BackendError, download_to
        task = self._task(job)
        url = ((task.get('content') or {}).get('url') or '')
        if not url:
            raise BackendError(f'{job.slot}: task succeeded but has no video URL: {str(task)[:300]}')
        return download_to(url, dst, slot=job.slot)


# ── TTS ───────────────────────────────────────────────────────────────────────
class TokenHubTTS:
    """MiniMax speech on TokenHub: `Voice(engine='minimax', voice_type='<MiniMax voice_id>')`."""

    name = 'minimax'
    PATH = '/wand/minimax-tts/sync_tts'

    def __init__(self, *, repo_root=None, log=print):
        self.repo_root, self.log = repo_root, log

    @staticmethod
    def default_model() -> str:
        return _config.model(CHANNEL, 'tts', 'TOKENHUB_TTS_MODEL')

    def synth(self, text: str, voice, out: Path) -> Path:
        from .. import media
        from ..gen.receipts import perform
        from ..gen.tts import SR, TtsError, _refresh_tag
        out = Path(out)
        body = {'model': self.default_model(), 'text': text, 'stream': False,
                'voice_setting': {'voice_id': voice.voice_type, 'speed': float(voice.speed),
                                  'vol': 1, 'pitch': 0},
                'audio_setting': {'sample_rate': 32000, 'bitrate': 128000, 'format': 'mp3',
                                  'channel': 1},
                'output_format': 'hex'}
        payload = dict(body)
        if _refresh_tag():
            payload['refresh'] = _refresh_tag()

        def go():
            try:
                data = _call(self.PATH, json=body, what='tts', timeout=120)
            except Exception as error:              # noqa: BLE001
                raise TtsError(str(error)) from error
            base = data.get('base_resp') or {}
            if base.get('status_code') not in (None, 0):
                raise TtsError(f'TokenHub TTS rejected: {base.get("status_msg") or base}')
            audio = (data.get('data') or {}).get('audio') or ''
            if not audio:
                raise TtsError('TokenHub TTS returned no audio')
            if audio.startswith(('http://', 'https://')):
                with http.download(audio, stream=False, timeout=120) as r:
                    r.raise_for_status()
                    return r.content
            return bytes.fromhex(audio)

        content = perform('tts:' + str(out.resolve()), payload, go, root=self.repo_root)
        out.parent.mkdir(parents=True, exist_ok=True)
        mp3 = out.with_suffix('.raw.mp3')
        mp3.write_bytes(content)
        media.ff(['-i', str(mp3), '-ar', str(SR), '-ac', '1', str(out)])
        mp3.unlink(missing_ok=True)
        return out


__all__ = ['TokenHubImage', 'TokenHubVideo', 'TokenHubTTS', 'media_url']
