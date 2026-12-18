"""Temporary source-RPC BYO bundle. No internal address, SDK or credential is bundled.

All source-RPC discovery, H3, Flare and Qwen protocols live here. Remove the rpc
entry from byo.BUNDLES and this file to detach it without changing the core pipeline.
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import random
from pathlib import Path
from urllib.parse import quote, urlsplit

CHANNEL = dict(name='rpc', label='Source RPC (temporary BYO: H3 / Flare / Qwen)',
               key_envs=('VK_RPC_TOKEN',), url_env='VK_RPC_URL',
               hint='Set VK_PROVIDER_MODE=byo, VK_BYO_PROVIDER=rpc, VK_RPC_URL and VK_RPC_TOKEN.')
DEFAULTS = {'image': 'GPT-Image-2.5-Flare', 'video': 'h3', 'asr': 'qwen3'}
IMAGE_MODELS = ({'model': 'GPT-Image-2.5-Flare', 'backend': 'rpc', 'label': 'GPT Image Flare (RPC BYO)'},)
VIDEO_MODELS = ({'model': 'h3', 'backend': 'rpc', 'label': 'MiniMax H3 (RPC BYO)'},)
ASR_NAMES = ('qwen3',)
TTS_NAMES = ('qwen3',)
CAPABILITIES = {'image.generate', 'video.generate', 'tts', 'asr'}


def channel_status():
    if os.environ.get('VK_SERVICE_SOCKET', '').strip():
        return {'missing': [], 'base_url': 'studio-rpc-bridge'}
    return None


def _validate_base(base):
    from . import config
    parsed = urlsplit(base)
    if (parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.query or parsed.fragment):
        raise config.ProviderConfigError('VK_RPC_URL must be an HTTP(S) base URL without credentials/query/fragment.')
    return base


def _connection():
    from . import config
    socket = os.environ.get('VK_SERVICE_SOCKET', '').strip()
    if socket:
        return 'http+unix://' + quote(socket, safe=''), ''
    config.require('rpc')
    base = _validate_base(config.base_url('rpc'))
    return base, config.credential('rpc')


def worker_environment():
    from . import config
    base = config.base_url('rpc', required=False)
    return {'VK_RPC_URL': _validate_base(base)} if base else {}


def bridge_connection():
    return _connection()


def _check_job(job):
    from ..gen.backends import BackendError
    context = job.request.get('_vk_provider')
    if context is not None and context != receipt_context():
        raise BackendError('Saved task belongs to another RPC gateway; restore its original provider configuration.', status=400)


def _route(provider: str, endpoint: str) -> str:
    """Only signed routes returned by this gateway, never arbitrary credential destinations."""
    prefix = '/providers/' + provider + '/'
    parts = urlsplit(endpoint)
    if (parts.scheme or parts.netloc or parts.query or parts.fragment or not endpoint.startswith(prefix)
            or not endpoint[len(prefix):] or '/' in endpoint[len(prefix):]
            or '..' in endpoint or '%' in endpoint):
        from ..gen.backends import BackendError
        raise BackendError('RPC discovery returned an invalid provider route')
    return endpoint.rstrip('/')


def _request(path, *, method='GET', timeout=120, **kwargs):
    from . import config, http
    from ..gen.backends import BackendBusy, BackendError, SubmissionUnknown
    try:
        base, token = _connection()
    except config.ProviderConfigError as error:
        raise BackendError(str(error), status=401) from error
    if base.startswith('http+unix://'):
        try:
            import requests_unixsocket
        except ImportError as error:
            raise BackendError('RPC Studio bridge requires pip install "admuse-video-agent[rpc]"', status=400) from error
        session = requests_unixsocket.Session()
    else:
        session = http.Session()
    session.trust_env = False
    headers = {'Authorization': 'Bearer ' + token} if token else {}
    headers.update(kwargs.pop('headers', {}))
    try:
        try:
            response = session.request(method, base + path, headers=headers,
                                       timeout=timeout, allow_redirects=False, **kwargs)
        except Exception as error:
            if method == 'POST':
                raise SubmissionUnknown('RPC submission outcome unknown; no automatic retry.') from error
            raise BackendError('RPC query failed: ' + type(error).__name__) from error
        status = response.status_code
        if status == 429 or status == 409:
            response.close()
            raise BackendBusy(f'RPC request explicitly rejected as busy (HTTP {status})')
        if status >= 500 and method == 'POST':
            response.close()
            raise SubmissionUnknown(f'RPC submission returned HTTP {status}; no automatic retry.')
        if status >= 300:
            response.close()
            raise BackendError(f'RPC request rejected (HTTP {status}); check gateway authorization/provider configuration.',
                               status=status)
        return response
    finally:
        session.close()


def endpoints(provider: str) -> list[str]:
    with _request('/v1/providers/' + quote(provider, safe=''), timeout=30) as response:
        value = response.json()
    routes = value.get('endpoints') if isinstance(value, dict) else None
    if not isinstance(routes, list) or not routes:
        from ..gen.backends import BackendBusy
        raise BackendBusy(f'RPC provider {provider} has no available instances')
    return [_route(provider, route) for route in routes]


def _json(path, *, method='GET', **kwargs):
    from ..gen.backends import BackendError, SubmissionUnknown
    with _request(path, method=method, **kwargs) as response:
        try:
            value = response.json()
        except ValueError as error:
            cls = SubmissionUnknown if method == 'POST' else BackendError
            raise cls('RPC returned invalid JSON') from error
    if not isinstance(value, dict):
        cls = SubmissionUnknown if method == 'POST' else BackendError
        raise cls('RPC returned a non-object result')
    return value


def _media(value):
    from ..gen.backends import data_url, BackendError
    text = str(value)
    if text.startswith(('data:', 'https://', 'http://')):
        return text
    if not Path(text).is_file():
        raise BackendError('Reference media does not exist', status=400)
    return data_url(text)


class RPCVideo:
    name = 'rpc-h3'
    MODEL = 'MiniMaxAI/MiniMax-H3'

    def __init__(self, *, repo_root=None, log=print, steps=50, short_edge=768, avoid=(), **ignored):
        self.repo_root, self.log = repo_root, log
        self.steps, self.short_edge = steps, short_edge
        self.avoid = set(avoid)

    def build_request(self, *, prompt, conditions, seconds, aspect='9:16', seed=None, debias=True, **ignored):
        from ..gen.backends import BackendError, fl2va_keyframe_aspect
        conditions = [dict(c, uri=_media(c['uri'])) for c in conditions or []]
        keyframes = [c for c in conditions if c.get('role') == 'keyframe']
        if keyframes and len(keyframes) != len(conditions):
            raise BackendError('Keyframes cannot be mixed with reference media', status=400)
        for c in conditions:
            if c['type'] not in ('image', 'video', 'audio'):
                raise BackendError('Unsupported reference media type', status=400)
            if c.get('role') != 'keyframe':
                c['role'] = 'reference'
        if not math.isfinite(float(seconds)) or not 0 < float(seconds) <= 15:
            raise BackendError('H3 seconds must be >0 and <=15', status=400)
        duration = max(1, math.ceil(float(seconds) - (0.59 if debias else 0)))
        body = {'model': self.MODEL, 'prompt': prompt, 'seconds': duration,
                'task': 'fl2va' if keyframes else 'ref2va' if conditions else 't2va',
                'conditions': conditions,
                'target': {'short_edge': self.short_edge,
                           'aspect_ratio': fl2va_keyframe_aspect(conditions) or 'auto' if keyframes else aspect,
                           'duration_seconds': duration},
                'num_outputs_per_prompt': 1, 'num_inference_steps': self.steps,
                'quality': 'high', 'flow_shift': 12.0, 'audio_flow_shift': 3.0}
        if seed is not None:
            body['seed'] = seed
        return body

    def request_body(self, prompt, conditions, *, seconds, aspect, slot=''):
        return self.build_request(prompt=prompt, conditions=conditions, seconds=seconds, aspect=aspect)

    def idle_endpoint(self):
        from ..gen.backends import BackendBusy, BackendError
        routes = endpoints('h3')
        random.shuffle(routes)
        for route in routes:
            if route in self.avoid:
                continue
            try:
                value = _json(route + '/v1/videos', params={'order': 'desc', 'limit': 10}, timeout=10)
            except BackendError as error:
                if error.status in (401, 403):
                    raise
                continue
            if not any(t.get('status') in ('queued', 'processing', 'running') for t in value.get('data', [])):
                return route
        raise BackendBusy('RPC H3 has no idle instance; retry later through the local ledger')

    # Decorator is applied below, keeping module import independent of config initialization.
    def submit(self, *, slot, prompt, conditions, seconds, aspect='9:16', seed=None,
               retries=5, refs=None, extra=None, debias=True, request_id=None):
        from ..gen.backends import Job, SubmissionUnknown, _strip_media
        body = self.build_request(prompt=prompt, conditions=conditions, seconds=seconds,
                                  aspect=aspect, seed=seed, debias=debias)
        if extra:
            body.update({k: extra[k] for k in ('keep_original_ref_audio',) if k in extra})
        route = self.idle_endpoint()
        value = _json(route + '/v1/videos', method='POST', json=body, timeout=300)
        jid = value.get('id')
        if not isinstance(jid, str) or not jid:
            raise SubmissionUnknown('RPC H3 accepted request but returned no task id; do not resubmit blindly.')
        self.log(f'[submit] {slot}: RPC H3 task {jid}')
        return Job(backend=self.name, slot=slot, jid=jid, endpoint=route, request={**_strip_media(body), '_vk_provider': receipt_context()},
                   seed=seed, prompt=prompt, refs=list(refs or []), result=value)

    def status(self, job):
        from ..gen.backends import BackendError
        try:
            _check_job(job)
            value = _json(_route('h3', job.endpoint) + '/v1/videos/' + quote(job.jid, safe=''), timeout=30)
        except BackendError as error:
            if error.status in (400, 401, 403, 404):
                return {'status': 'failed', 'error': str(error)}
            return {'status': 'processing'}
        status = value.get('status')
        if status in ('queued', 'running', 'processing'):
            return {**value, 'status': 'processing'}
        if status in ('succeeded', 'success'):
            return {**value, 'status': 'completed'}
        return value

    def fetch(self, job, dst, *, variant=None):
        _check_job(job)
        path = _route('h3', job.endpoint) + '/v1/videos/' + quote(job.jid, safe='') + '/content'
        with _request(path, timeout=300, params={'variant': variant} if variant is not None else None) as response:
            content = response.content
        dst = Path(dst)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(content)
        return dst


class RPCImage:
    name = 'rpc-image'

    def __init__(self, *, repo_root=None, log=print):
        self.repo_root, self.log = repo_root, log

    def submit(self, *, slot, prompt, size='768x1376', quality='high', model='', images=None,
               timeout=600, request_id=None):
        from ..gen.backends import Job, SubmissionUnknown
        canonical = DEFAULTS['image'] if not model or model.lower() == 'gpt-image-2.5-flare' else model
        body = {'model': canonical, 'prompt': prompt, 'size': size, 'quality': quality, 'n': 1}
        if images:
            refs = [_media(ref) for ref in images]
            body['image'] = refs[0] if len(refs) == 1 else refs
        route = endpoints('nextoken')[0]
        value = _json(route + '/v1/images/generations', method='POST', timeout=timeout, json=body)
        if not value.get('data'):
            raise SubmissionUnknown('RPC image accepted request but returned no image; do not resubmit blindly.')
        return Job(backend=self.name, slot=slot, jid=str(value.get('id') or ''), endpoint=route,
                   request={**{k: v for k, v in body.items() if k != 'image'}, '_vk_provider': receipt_context()},
                   result=value, prompt=prompt, refs=list(images or []))

    def status(self, job):
        return {'status': 'completed'}

    def fetch(self, job, dst):
        from ..gen.backends import save_image_result
        return save_image_result(job.result['data'][0], dst, slot=job.slot)


def receipt_context():
    from . import config
    gateway = os.environ.get('VK_PROVIDER_GATEWAY_URL', '') if os.environ.get('VK_SERVICE_SOCKET') else ''
    base = gateway or config.base_url('rpc', required=False)
    return {'bundle': 'rpc', 'base_url': _validate_base(base) if base else 'studio-rpc-bridge'}


RPCVideo.receipt_context = staticmethod(receipt_context)
RPCImage.receipt_context = staticmethod(receipt_context)


def image_backend(model, **kwargs):
    return RPCImage(**kwargs) if model.lower() == 'gpt-image-2.5-flare' else None


def _require_selected():
    from . import byo, config
    adapter = byo.selected()
    if adapter is None or adapter.CHANNEL['name'] != 'rpc':
        raise config.ProviderConfigError('Saved RPC tasks require VK_PROVIDER_MODE=byo and VK_BYO_PROVIDER=rpc.')


def restore_backend(name, request, endpoint, **kwargs):
    if name == 'h3' and (endpoint.startswith('/providers/h3/') or request.get('_vk_provider', {}).get('bundle') == 'rpc'):
        _require_selected()
        return RPCVideo(**kwargs)
    return None


def video_backend(model, **kwargs):
    return RPCVideo(**kwargs) if model in ('h3', 'rpc-h3') else None


def asr_segments(path, *, engine=None, speaker_mode=None, request_id=None, state_root=None, **ignored):
    from ..asr import tencent
    from ..gen.backends import BackendError
    if speaker_mode not in (None, 'off'):
        raise BackendError('Qwen3 ASR does not provide speaker diarization', status=400)
    audio, fmt = tencent.extract_audio(path)
    params = {'engine_type': engine or tencent.engine_default(), 'voice_format': fmt,
              'word_info': '2', 'first_channel_only': '1', 'filter_punc': '0',
              'speaker_diarization': '0', 'convert_num_mode': '0'}
    def submit():
        route = endpoints('qwen3asr')[0]
        return _json(route + '/asr/flash/v1/default', method='POST', params=params, data=audio,
                     headers={'Content-Type': 'application/octet-stream'}, timeout=120)
    from ..gen.receipts import perform
    payload = {'provider': receipt_context(), 'params': params,
               'audio_sha256': hashlib.sha256(audio).hexdigest()}
    identity = request_id or hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    value = perform('rpc-asr:' + str(identity), payload, submit, root=state_root)
    if value.get('code') not in (0, None) or value.get('status') not in (0, None):
        raise BackendError('Qwen3 ASR rejected audio: ' + str(value.get('message') or value.get('code'))[:200])
    if not isinstance(value.get('audio_duration'), (int, float)) or value['audio_duration'] <= 0:
        raise BackendError('Qwen3 ASR returned invalid duration')
    flash = value.get('flash_result')
    if not isinstance(flash, list) or not flash or not isinstance(flash[0].get('text'), str):
        raise BackendError('Qwen3 ASR returned invalid flash_result')
    for sentence in flash[0].get('sentence_list') or []:
        start, end = sentence.get('start_time'), sentence.get('end_time')
        if not isinstance(start, (int, float)) or not isinstance(end, (int, float)) or not 0 <= start <= end <= value['audio_duration'] + 250:
            raise BackendError('Qwen3 ASR returned invalid sentence timestamps')
        for word in sentence.get('word_list') or []:
            ws, we = word.get('start_time'), word.get('end_time')
            if not isinstance(ws, (int, float)) or not isinstance(we, (int, float)) or not -250 <= ws <= we <= end - start + 250:
                raise BackendError('Qwen3 ASR returned invalid relative word timestamps')
    text, segments = tencent.to_segments(value)
    return {'backend': 'rpc-qwen3-asr', 'engine': engine or tencent.engine_default(), 'text': text,
            'audio_duration': value['audio_duration'], 'sentences': tencent.to_sentences(value),
            'service_sentences': tencent.service_sentences(value), 'segments': segments}


def tts_cli(args):
    """Clone from explicit local reference; deliberately no hidden ASR or paid fallback."""
    from .. import media
    from ..gen.backends import BackendError
    from ..gen.receipts import perform
    from ..gen.tts import SR
    text = (args.text or '').strip()
    if args.text_file:
        text = Path(args.text_file).read_text(encoding='utf-8').strip()
    if not text:
        raise BackendError('Qwen3 TTS requires --text or --text-file', status=400)
    if not args.ref:
        raise BackendError('Qwen3 TTS requires --ref local.wav; persona lookup is not bundled. '
                           'Export a persona reference to a local file first.', status=400)
    ref = Path(args.ref).resolve()
    if not ref.is_file():
        raise BackendError('Qwen3 TTS reference file does not exist', status=400)
    script = (args.ref_text or '').strip()
    if not script and ref.with_suffix('.txt').is_file():
        script = ref.with_suffix('.txt').read_text(encoding='utf-8').strip()
    if not script:
        raise BackendError('Qwen3 TTS requires --ref-text or a same-name .txt transcript; no implicit ASR.', status=400)
    if float(args.speed) != 1:
        raise BackendError('Qwen3 TTS does not support --speed; use --atempo for output speed.', status=400)
    if not 0.8 <= float(args.atempo) <= 1.25:
        raise BackendError('--atempo must be 0.8–1.25', status=400)
    out = Path(args.out or ('tts/qwen3-' + hashlib.sha256(text.encode()).hexdigest()[:8] + '.wav')).resolve()
    audio = ref.read_bytes()
    body = {'input': text, 'language': args.language or 'Chinese',
            'ref_audio': _media(ref), 'ref_text': script, 'response_format': 'wav'}
    _connection()  # Validate credentials/transport without using an ephemeral socket as cache identity.
    payload = {'provider': 'rpc-qwen3-tts', 'context': receipt_context(), 'input': text, 'language': body['language'],
               'ref_text': script, 'ref_sha256': hashlib.sha256(audio).hexdigest(), 'atempo': args.atempo}
    if args.force:
        import uuid
        payload['refresh'] = uuid.uuid4().hex
    def submit():
        route = endpoints('qwen3tts')[0]
        with _request(route + '/v1/audio/speech', method='POST', json=body, timeout=1200) as response:
            data = response.content
        if not data.startswith(b'RIFF') or data[8:12] != b'WAVE':
            raise BackendError('Qwen3 TTS returned no valid WAV')
        return data
    content = perform('rpc-tts:' + str(out), payload, submit, root=out.parent)
    out.parent.mkdir(parents=True, exist_ok=True)
    raw = out.with_suffix('.rpc-raw.wav')
    raw.write_bytes(content)
    filters = ['-af', f'atempo={float(args.atempo)}'] if float(args.atempo) != 1 else []
    media.ff(['-i', str(raw), *filters, '-ar', str(SR), '-ac', '1', str(out)])
    raw.unlink(missing_ok=True)
    print(f'[tts] RPC Qwen3: {out} ({media.probe(out).duration:.2f}s)')
    if not args.no_verify:
        result = asr_segments(out)
        print('[tts] 回听：' + result['text'])
    return 0


def decorate():
    from ..gen.receipts import persistent_submission
    RPCVideo.submit = persistent_submission(RPCVideo.submit)
    RPCImage.submit = persistent_submission(RPCImage.submit)


decorate()
