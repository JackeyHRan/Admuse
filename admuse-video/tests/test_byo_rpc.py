"""Offline contracts for the optional RPC BYO bundle.

Run: PYTHONPATH=admuse-video python -m pytest -q admuse-video/tests/test_byo_rpc.py
All credentials/media are synthetic. Unexpected network access fails immediately;
no dotenv, developer secret files, real model submissions, or ffmpeg are used.
"""
from __future__ import annotations

import base64
import importlib
import json
import os
import socket
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests
from PIL import Image

from videokit import asr, cli, providers
from videokit.gen.backends import BackendBusy, BackendError, Job, SubmissionUnknown
from videokit.providers import byo, config, http, rpc


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    # Never inherit the operator's live provider settings or home config.
    names = {key for key in os.environ if key.startswith(('VK_', 'TOKENHUB_', 'ARK_',
             'OPENAI_', 'KLING_', 'VOLC_', 'TENCENT', 'STUDIO_'))}
    names.update(env for spec in config.CHANNELS.values() for env in spec.key_envs)
    names.update(spec.url_env for spec in config.CHANNELS.values() if spec.url_env)
    for name in names:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('VK_PROVIDERS_FILE', str(tmp_path / 'absent.toml'))
    monkeypatch.setenv('VK_CACHE_ROOT', str(tmp_path / 'cache'))
    monkeypatch.setenv('VK_ISOLATED', '1')
    monkeypatch.setattr(config, '_FILE_CACHE', None)
    monkeypatch.chdir(tmp_path)

    def forbidden(*args, **kwargs):
        pytest.fail('Unexpected network access: use the fake transport')
    monkeypatch.setattr(requests.sessions.Session, 'request', forbidden)
    monkeypatch.setattr(socket.socket, 'connect', forbidden)
    monkeypatch.setattr(socket, 'create_connection', forbidden)


@pytest.fixture
def enabled(monkeypatch):
    monkeypatch.setenv('VK_PROVIDER_MODE', 'byo')
    monkeypatch.setenv('VK_BYO_PROVIDER', 'rpc')
    monkeypatch.setenv('VK_RPC_URL', 'https://rpc.example.invalid/gateway')
    monkeypatch.setenv('VK_RPC_TOKEN', 'synthetic-rpc-token')


class FakeResponse:
    def __init__(self, value=None, *, status=200, content=b''):
        self.value, self.status_code, self.content = value, status, content
        self.closed = False

    def json(self):
        if isinstance(self.value, Exception):
            raise self.value
        return self.value

    def close(self):
        self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


@pytest.fixture
def transport(monkeypatch):
    """Replace only the HTTP session; exercise real _request/_json logic."""
    calls, outcomes, sessions = [], [], []

    class FakeSession:
        def __init__(self):
            self.trust_env, self.closed = True, False
            sessions.append(self)

        def request(self, method, url, **kwargs):
            calls.append({'method': method, 'url': url, **kwargs})
            assert outcomes, f'Unplanned fake request: {method} {url}'
            outcome = outcomes.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        def close(self):
            self.closed = True

    monkeypatch.setattr(http, 'Session', FakeSession)
    return SimpleNamespace(calls=calls, outcomes=outcomes, sessions=sessions)


def response(value=None, **kwargs):
    return FakeResponse(value, **kwargs)


def video_queue(transport, result):
    transport.outcomes.extend([response({'endpoints': ['/providers/h3/signed-a']}),
                               response({'data': []}), result])


def flash_value():
    return {'code': 0, 'audio_duration': 5000, 'flash_result': [{
        'text': '你好。', 'sentence_list': [{'text': '你好。', 'start_time': 2000,
        'end_time': 4000, 'word_list': [
            {'word': '你', 'start_time': 100, 'end_time': 400},
            {'word': '好', 'start_time': 400, 'end_time': 900},
            {'word': '。', 'start_time': 900, 'end_time': 1000}]}]}]}


def asr_queue(transport, result):
    transport.outcomes.extend([response({'endpoints': ['/providers/qwen3asr/signed-a']}), result])


def fake_audio(monkeypatch):
    from videokit.asr import tencent
    monkeypatch.setattr(tencent, 'extract_audio', lambda path: (b'fake-audio-body', 'wav'))


def reload_defaults(monkeypatch):
    from videokit.gen import defaults
    for name in ('DEFAULT_IMAGE_MODEL', 'DEFAULT_VIDEO_MODEL'):
        monkeypatch.setattr(defaults, name, getattr(defaults, name))
    return importlib.reload(defaults)


@pytest.mark.parametrize('value', ['rpc', 'auto', 'bogus'])
def test_mode_must_be_explicit_valid_enum(monkeypatch, value):
    monkeypatch.setenv('VK_PROVIDER_MODE', value)
    with pytest.raises(config.ProviderConfigError, match='tokenhub/byo'):
        config.mode()


def test_rpc_requires_byo_mode_not_credential_autodetection(monkeypatch):
    monkeypatch.setenv('VK_RPC_TOKEN', 'synthetic')
    monkeypatch.setenv('VK_RPC_URL', 'https://rpc.example.invalid')
    assert config.mode() == 'tokenhub'
    assert byo.selected() is None
    monkeypatch.setenv('VK_BYO_PROVIDER', 'rpc')
    with pytest.raises(config.ProviderConfigError, match='VK_PROVIDER_MODE=byo'):
        byo.selected()
    with pytest.raises(config.ProviderConfigError):
        providers.video_backend('h3')


@pytest.mark.parametrize('selected', ['missing', 'rpc-typo'])
def test_invalid_bundle_never_falls_back(monkeypatch, selected):
    monkeypatch.setenv('VK_PROVIDER_MODE', 'byo')
    monkeypatch.setenv('VK_BYO_PROVIDER', selected)
    with pytest.raises(config.ProviderConfigError, match='Unknown BYO provider'):
        providers.image_backend('minimax-image-h3')
    with pytest.raises(config.ProviderConfigError):
        providers.video_backend('h3')
    with pytest.raises(config.ProviderConfigError):
        asr.provider()


def test_environment_over_toml_and_toml_over_defaults(monkeypatch, tmp_path):
    path = tmp_path / 'providers.toml'
    path.write_text('mode = "byo"\n[byo]\nprovider = "rpc"\n[rpc]\n'
                    'base_url = "https://file.example.invalid/base/"\n'
                    'vk_rpc_token = "file-synthetic-token"\n', encoding='utf-8')
    monkeypatch.setenv('VK_PROVIDERS_FILE', str(path))
    assert config.mode() == 'byo'
    assert byo.selected() is rpc
    assert config.base_url('rpc') == 'https://file.example.invalid/base'
    assert config.credential('rpc') == 'file-synthetic-token'
    monkeypatch.setenv('VK_RPC_URL', ' https://env.example.invalid/ ')
    monkeypatch.setenv('VK_RPC_TOKEN', ' env-synthetic-token ')
    assert config.base_url('rpc') == 'https://env.example.invalid'
    assert config.credential('rpc') == 'env-synthetic-token'
    monkeypatch.setenv('VK_PROVIDER_MODE', ' TOKENHUB ')
    assert config.mode() == 'tokenhub'
    with pytest.raises(config.ProviderConfigError):
        byo.selected()


def test_environment_bundle_selection_over_toml(monkeypatch, tmp_path):
    path = tmp_path / 'providers.toml'
    path.write_text('mode="byo"\n[byo]\nprovider="unknown-from-file"\n')
    monkeypatch.setenv('VK_PROVIDERS_FILE', str(path))
    monkeypatch.setenv('VK_BYO_PROVIDER', ' RPC ')
    assert byo.selected() is rpc


def test_switching_toml_with_equal_mtime_does_not_reuse_old_file(monkeypatch, tmp_path):
    a, b = tmp_path / 'a.toml', tmp_path / 'b.toml'
    a.write_text('mode="tokenhub"\n')
    b.write_text('mode="byo"\n')
    os.utime(a, (1000000000, 1000000000))
    os.utime(b, (1000000000, 1000000000))
    monkeypatch.setenv('VK_PROVIDERS_FILE', str(a))
    assert config.mode() == 'tokenhub'
    monkeypatch.setenv('VK_PROVIDERS_FILE', str(b))
    assert config.mode() == 'byo'


def test_rpc_missing_credentials_and_url_are_actionable(monkeypatch):
    assert set(config.missing('rpc')) == {'VK_RPC_TOKEN', 'VK_RPC_URL'}
    with pytest.raises(config.ProviderConfigError, match='VK_RPC_TOKEN.*VK_RPC_URL'):
        rpc._connection()


@pytest.mark.parametrize('url', ['ftp://host', 'https://user:pass@host', 'https://host/?token=x',
                                  'https://host/#fragment', 'https:///missing-host'])
def test_invalid_rpc_base_url_rejected_before_network(enabled, monkeypatch, url):
    monkeypatch.setenv('VK_RPC_URL', url)
    with pytest.raises(config.ProviderConfigError, match='HTTP'):
        rpc._connection()


def test_selected_rpc_routes_defaults_and_catalog(enabled, monkeypatch, tmp_path):
    from videokit.asr import words
    defaults = reload_defaults(monkeypatch)
    assert defaults.DEFAULT_IMAGE_MODEL == 'GPT-Image-2.5-Flare'
    assert defaults.DEFAULT_VIDEO_MODEL == 'h3'
    assert isinstance(providers.video_backend('h3'), rpc.RPCVideo)
    assert isinstance(providers.video_backend('rpc-h3'), rpc.RPCVideo)
    assert isinstance(providers.image_backend('GPT-Image-2.5-Flare'), rpc.RPCImage)
    assert providers.image_kind('gpt-image-2.5-flare') == 'rpc'
    assert asr.provider() == 'qwen3'
    catalog = defaults.model_catalog(['rpc'])
    assert next(row for row in catalog['video']['options'] if row['model'] == 'h3')['backend'] == 'rpc'
    assert next(row for row in catalog['image']['options'] if row['backend'] == 'rpc')['available']
    media = tmp_path / 'fake.wav'
    media.write_bytes(b'fake-audio')
    identity = words._cache_identity(media, None)
    assert identity['provider'] == identity['model'] == 'qwen3'
    assert identity['transport'] == 'byo'
    assert identity['endpoint'] == 'https://rpc.example.invalid/gateway'
    monkeypatch.setenv('VK_DEFAULT_IMAGE_MODEL', 'gpt-image-1')
    monkeypatch.setenv('VK_DEFAULT_VIDEO_MODEL', 'sd25')
    defaults = reload_defaults(monkeypatch)
    assert (defaults.DEFAULT_IMAGE_MODEL, defaults.DEFAULT_VIDEO_MODEL) == ('gpt-image-1', 'sd25')


@pytest.mark.parametrize('mode', ['tokenhub', 'byo'])
def test_original_tokenhub_and_direct_byo_routes_unchanged(monkeypatch, mode):
    from videokit.gen.backends import OpenAIImageBackend, KlingImageBackend, SeedanceBackend
    from videokit.providers.tokenhub import TokenHubImage, TokenHubVideo
    monkeypatch.setenv('VK_PROVIDER_MODE', mode)
    assert isinstance(providers.video_backend('h3'), TokenHubVideo)
    assert isinstance(providers.image_backend('minimax-image-h3'), TokenHubImage)
    assert isinstance(providers.image_backend('gpt-image-1'), OpenAIImageBackend)
    assert isinstance(providers.image_backend('kling-v2-1'), KlingImageBackend)
    assert isinstance(providers.video_backend('sd25'), SeedanceBackend)
    assert asr.provider() == 'tokenhub'
    assert asr.provider('tencent-flash') == 'tencent'
    defaults = reload_defaults(monkeypatch)
    assert defaults.DEFAULT_IMAGE_MODEL == ('gpt-image-1' if mode == 'byo' else 'minimax-image-h3')
    assert defaults.DEFAULT_VIDEO_MODEL == ('sd25' if mode == 'byo' else 'h3')


@pytest.mark.parametrize('choice', ['qwen-typo', 'fallback', 'rpc'])
def test_invalid_asr_choice_does_not_fallback(choice):
    with pytest.raises(ValueError, match='不支持'):
        asr.asr_segments('not-used.wav', provider_choice=choice)


def test_qwen_explicit_asr_requires_selected_bundle():
    with pytest.raises(config.ProviderConfigError, match='BYO bundle'):
        asr.asr_segments('not-used.wav', provider_choice='qwen3')


@pytest.mark.parametrize('seconds,debias,expected', [(5, True, 5), (5.5, True, 5),
                                                    (5.6, True, 6), (5.5, False, 6),
                                                    (0.1, True, 1), (15, True, 15)])
def test_h3_text_request_duration_seed(seconds, debias, expected):
    body = rpc.RPCVideo(steps=27, short_edge=512).build_request(
        prompt='test prompt', conditions=[], seconds=seconds, aspect='16:9', seed=0, debias=debias)
    assert body['task'] == 't2va'
    assert body['model'] == 'MiniMaxAI/MiniMax-H3'
    assert body['seconds'] == body['target']['duration_seconds'] == expected
    assert body['target']['aspect_ratio'] == '16:9'
    assert body['target']['short_edge'] == 512
    assert body['num_inference_steps'] == 27
    assert body['num_outputs_per_prompt'] == 1
    assert body['seed'] == 0
    assert 'seed' not in rpc.RPCVideo().build_request(prompt='p', conditions=[], seconds=3)


@pytest.mark.parametrize('seconds', [0, -1, 15.01, float('nan'), float('inf')])
def test_h3_rejects_invalid_duration(seconds):
    with pytest.raises(BackendError, match='seconds') as error:
        rpc.RPCVideo().build_request(prompt='p', conditions=[], seconds=seconds)
    assert error.value.status == 400


def test_h3_reference_and_keyframe_bodies(tmp_path):
    image = tmp_path / 'wide.png'
    Image.new('RGB', (160, 90), 'red').save(image)
    refs = [{'type': 'image', 'uri': str(image)},
            {'type': 'video', 'uri': 'data:video/mp4;base64,AA=='},
            {'type': 'audio', 'uri': 'data:audio/wav;base64,AA=='}]
    body = rpc.RPCVideo().build_request(prompt='p', conditions=refs, seconds=5)
    assert body['task'] == 'ref2va'
    assert all(c['role'] == 'reference' for c in body['conditions'])
    assert body['conditions'][0]['uri'].startswith('data:image/png;base64,')
    assert 'role' not in refs[0]  # Input is not mutated.
    frames = [{'type': 'image', 'role': 'keyframe', 'frame_index': 0, 'uri': str(image)}]
    body = rpc.RPCVideo().build_request(prompt='p', conditions=frames, seconds=5, aspect='9:16')
    assert body['task'] == 'fl2va'
    assert body['target']['aspect_ratio'] == '16:9'
    assert body['conditions'][0]['frame_index'] == 0
    with pytest.raises(BackendError, match='mixed'):
        rpc.RPCVideo().build_request(prompt='p', conditions=frames + refs, seconds=5)
    with pytest.raises(BackendError, match='Unsupported'):
        rpc.RPCVideo().build_request(prompt='p', conditions=[{'type': 'text', 'uri': 'data:,x'}], seconds=5)
    with pytest.raises(BackendError, match='does not exist'):
        rpc.RPCVideo().build_request(prompt='p', conditions=[{'type': 'image', 'uri': 'absent.png'}], seconds=5)


def test_h3_create_endpoint_persist_status_and_download(enabled, transport, tmp_path):
    backend = rpc.RPCVideo(repo_root=tmp_path, log=lambda text: None)
    video_queue(transport, response({'id': 'task/a', 'status': 'queued'}))
    job = backend.submit(slot='S01', prompt='p', conditions=[], seconds=5, seed=123,
                         request_id='request-h3', refs=['synthetic-ref'],
                         extra={'keep_original_ref_audio': True, 'forbidden-extra': 'x'})
    assert job.backend == 'rpc-h3'
    assert job.jid == 'task/a'
    assert job.endpoint == '/providers/h3/signed-a'
    assert job.seed == 123 and job.refs == ['synthetic-ref']
    post = transport.calls[-1]
    assert post['method'] == 'POST' and post['url'].endswith(job.endpoint + '/v1/videos')
    assert post['json']['keep_original_ref_audio'] is True
    assert 'forbidden-extra' not in post['json']
    stored = list((tmp_path / 'cache' / 'requests').glob('*.json'))
    assert len(stored) == 1
    receipt = json.loads(stored[0].read_text())
    assert receipt['state'] == 'done'
    assert receipt['value']['job']['endpoint'] == job.endpoint
    assert backend.submit(slot='S01', prompt='p', conditions=[], seconds=5, seed=123,
                          request_id='request-h3', refs=['synthetic-ref'],
                          extra={'keep_original_ref_audio': True, 'forbidden-extra': 'x'}).jid == job.jid
    assert len(transport.calls) == 3
    transport.outcomes.extend([response({'status': 'running'}), response({'status': 'succeeded'}),
                               response(content=b'fake-video-content')])
    assert backend.status(job)['status'] == 'processing'
    assert backend.status(job)['status'] == 'completed'
    dst = tmp_path / 'out' / 'result.mp4'
    assert backend.fetch(job, dst, variant='preview') == dst
    assert dst.read_bytes() == b'fake-video-content'
    assert transport.calls[-1]['url'].endswith('/task%2Fa/content')
    assert transport.calls[-1]['params'] == {'variant': 'preview'}
    assert all(s.closed and not s.trust_env for s in transport.sessions)


@pytest.mark.parametrize('status,expected', [(401, 'failed'), (404, 'failed'), (500, 'processing')])
def test_h3_status_query_errors_are_not_paid_retries(enabled, transport, status, expected):
    transport.outcomes.append(response(status=status))
    job = Job(backend='rpc-h3', slot='S', jid='t', endpoint='/providers/h3/signed-a', request={})
    assert rpc.RPCVideo().status(job)['status'] == expected
    assert len(transport.calls) == 1 and transport.calls[0]['method'] == 'GET'


@pytest.mark.parametrize('count', [0, 1, 2])
def test_flare_single_multi_reference_data_body(enabled, transport, tmp_path, count):
    paths = []
    for i in range(count):
        path = tmp_path / f'ref-{i}.png'
        Image.new('RGB', (4, 4), 'blue').save(path)
        paths.append(str(path))
    transport.outcomes.extend([response({'endpoints': ['/providers/nextoken/signed-a']}),
                               response({'id': 'image-task', 'data': [{'b64_json': 'AA=='}]})])
    job = rpc.RPCImage(repo_root=tmp_path).submit(slot='IMG', prompt='paint', images=paths,
                                                request_id='image-request')
    call = transport.calls[-1]
    body = call['json']
    assert body['model'] == 'GPT-Image-2.5-Flare'
    assert body['n'] == 1 and body['prompt'] == 'paint'
    assert call['method'] == 'POST'
    if count == 0:
        assert 'image' not in body
    else:
        values = [body['image']] if count == 1 else body['image']
        assert len(values) == count
        assert all(value.startswith('data:image/png;base64,') for value in values)
    assert 'image' not in job.request
    assert job.refs == paths


def test_flare_job_saves_signed_endpoint(enabled, transport):
    transport.outcomes.extend([response({'endpoints': ['/providers/nextoken/signed-a']}),
                               response({'id': 'image-task', 'data': [{'b64_json': 'AA=='}]})])
    job = rpc.RPCImage().submit(slot='IMG', prompt='p', request_id='flare-endpoint')
    assert job.endpoint == '/providers/nextoken/signed-a'


def test_flare_content_download_is_local_base64(enabled, transport, tmp_path):
    import io
    image = io.BytesIO()
    Image.new('RGB', (3, 2), 'green').save(image, format='PNG')
    job = Job(backend='rpc-image', slot='IMG', request={},
              result={'data': [{'b64_json': base64.b64encode(image.getvalue()).decode()}]})
    dst = rpc.RPCImage().fetch(job, tmp_path / 'out.png')
    assert Path(dst).is_file()
    with Image.open(dst) as result:
        assert result.size == (3, 2)
    assert not transport.calls


def test_qwen_asr_raw_body_query_and_relative_ms_envelope(enabled, transport, monkeypatch):
    fake_audio(monkeypatch)
    asr_queue(transport, response(flash_value()))
    result = asr.asr_segments('synthetic.wav', engine='16k_zh', provider_choice='qwen3')
    call = transport.calls[-1]
    assert call['url'].endswith('/providers/qwen3asr/signed-a/asr/flash/v1/default')
    assert call['method'] == 'POST'
    assert call['data'] == b'fake-audio-body' and 'json' not in call
    assert call['params'] == {'engine_type': '16k_zh', 'voice_format': 'wav', 'word_info': '2',
                              'first_channel_only': '1', 'filter_punc': '0',
                              'speaker_diarization': '0', 'convert_num_mode': '0'}
    assert call['headers']['Content-Type'] == 'application/octet-stream'
    assert result['backend'] == 'rpc-qwen3-asr' and result['audio_duration'] == 5000
    assert result['segments'] == [{'text': '你', 'start': 2.1, 'end': 2.4},
                                  {'text': '好', 'start': 2.4, 'end': 2.9}]
    assert result['service_sentences'] == [{'start': 2.0, 'end': 4.0, 'text': '你好。'}]
    assert result['text'] == '你好。' and result['sentences']


@pytest.mark.parametrize('case', ['duration', 'sentence', 'relative-word', 'rejected'])
def test_qwen_asr_rejects_malformed_envelope(enabled, transport, monkeypatch, case):
    fake_audio(monkeypatch)
    value = flash_value()
    if case == 'duration':
        value['audio_duration'] = 0
    elif case == 'sentence':
        value['flash_result'][0]['sentence_list'][0]['end_time'] = 9000
    elif case == 'relative-word':
        value['flash_result'][0]['sentence_list'][0]['word_list'][0]['end_time'] = 4000
    else:
        value['code'] = 123
    asr_queue(transport, response(value))
    with pytest.raises(BackendError):
        rpc.asr_segments('fake.wav')
    assert len(transport.calls) == 2


def test_qwen_diarization_rejected_without_network(enabled):
    with pytest.raises(BackendError, match='diarization'):
        rpc.asr_segments('fake.wav', speaker_mode='on')


def tts_args(tmp_path, **overrides):
    values = dict(engine='qwen3', text='测试配音', text_file=None, ref=None, ref_text=None,
                  language='Chinese', speed=1.0, atempo=1.0, out=str(tmp_path / 'tts.wav'),
                  force=False, no_verify=True, voice=None, voice_type=None)
    values.update(overrides)
    return SimpleNamespace(**values)


@pytest.mark.parametrize('case', ['missing-ref', 'missing-file', 'missing-transcript', 'speed', 'atempo'])
def test_qwen_tts_reference_validation_never_uses_hidden_asr(enabled, monkeypatch, tmp_path, case):
    ref = tmp_path / 'ref.wav'
    ref.write_bytes(b'RIFFxxxxWAVEfake')
    args = tts_args(tmp_path, ref=str(ref), ref_text='参考文本')
    if case == 'missing-ref':
        args.ref = None
    elif case == 'missing-file':
        args.ref = str(tmp_path / 'absent.wav')
    elif case == 'missing-transcript':
        args.ref_text = None
    elif case == 'speed':
        args.speed = 1.1
    else:
        args.atempo = 1.3
    monkeypatch.setattr(rpc, 'asr_segments', lambda *a, **k: pytest.fail('Hidden paid ASR'))
    with pytest.raises(BackendError) as error:
        rpc.tts_cli(args)
    assert error.value.status == 400


@pytest.mark.parametrize('sidecar', [False, True])
def test_qwen_tts_cli_ref_transcript_body_and_receipt(enabled, transport, monkeypatch, tmp_path, sidecar):
    from videokit import media
    from videokit.gen import tts
    ref = tmp_path / 'ref.wav'
    ref.write_bytes(b'RIFFxxxxWAVEfake-reference')
    if sidecar:
        ref.with_suffix('.txt').write_text('参考台词', encoding='utf-8')
    monkeypatch.setattr(tts, 'TtsEngine', lambda **kw: pytest.fail('Fallback TTS invoked'))
    monkeypatch.setattr(rpc, 'asr_segments', lambda *a, **kw: pytest.fail('Implicit ASR invoked'))
    filters = []
    def fake_ff(args):
        filters.append(args)
        Path(args[-1]).write_bytes(Path(args[1]).read_bytes())
    monkeypatch.setattr(media, 'ff', fake_ff)
    monkeypatch.setattr(media, 'probe', lambda path: SimpleNamespace(duration=1.0))
    transport.outcomes.extend([response({'endpoints': ['/providers/qwen3tts/signed-a']}),
                               response(content=b'RIFFxxxxWAVEfake-result')])
    argv = ['tts', '--engine', 'qwen3', '--text', '测试配音', '--ref', str(ref),
            '--atempo', '1.1', '--no-verify', '-o', str(tmp_path / 'tts.wav')]
    if not sidecar:
        argv.extend(['--ref-text', '参考台词'])
    assert cli.main(argv) == 0
    call = transport.calls[-1]
    body = dict(call['json'])
    reference = body.pop('ref_audio')
    assert reference.startswith('data:audio/')
    assert ';base64,' in reference
    assert base64.b64decode(reference.partition(',')[2]) == ref.read_bytes()
    assert body == {'input': '测试配音', 'language': 'Chinese',
                    'ref_text': '参考台词', 'response_format': 'wav'}
    assert call['url'].endswith('/providers/qwen3tts/signed-a/v1/audio/speech')
    assert 'atempo=1.1' in filters[-1]
    assert cli.main(argv) == 0
    assert len(transport.calls) == 2  # Persisted WAV receipt, no second model POST.
    assert (tmp_path / 'tts.wav').read_bytes() == b'RIFFxxxxWAVEfake-result'


def test_qwen_tts_unselected_bundle_and_typo_do_not_fallback(monkeypatch, tmp_path):
    from videokit.gen import tts
    monkeypatch.setattr(tts, 'TtsEngine', lambda **kw: pytest.fail('Fallback TTS invoked'))
    assert cli.main(['tts', '--engine', 'qwen3', '--text', 'x', '--voice-type', 'fake']) == 1
    with pytest.raises(SystemExit) as error:
        cli.build_parser().parse_args(['tts', '--engine', 'qwen-typo', '--text', 'x'])
    assert error.value.code == 2


@pytest.mark.parametrize('failure', ['timeout', 500, 503])
@pytest.mark.parametrize('kind', ['video', 'image', 'asr', 'tts'])
def test_unknown_post_never_reissued_with_persisted_request_receipt(
        enabled, transport, monkeypatch, tmp_path, failure, kind):
    failed = requests.exceptions.ReadTimeout('synthetic read timeout') if failure == 'timeout' else response(status=failure)
    if kind == 'video':
        video_queue(transport, failed)
        def submit():
            return rpc.RPCVideo(repo_root=tmp_path, log=lambda s: None).submit(
                slot='S', prompt='p', conditions=[], seconds=5, retries=5, request_id='unknown-request')
    elif kind == 'image':
        transport.outcomes.extend([response({'endpoints': ['/providers/nextoken/signed-a']}), failed])
        def submit():
            return rpc.RPCImage(repo_root=tmp_path).submit(slot='I', prompt='p', request_id='unknown-request')
    elif kind == 'asr':
        fake_audio(monkeypatch)
        asr_queue(transport, failed)
        def submit():
            return asr.asr_segments('fake.wav', provider_choice='qwen3',
                                    request_id='unknown-request', state_root=tmp_path)
    else:
        ref = tmp_path / 'ref.wav'
        ref.write_bytes(b'RIFFxxxxWAVEreference')
        args = tts_args(tmp_path, ref=str(ref), ref_text='参考台词')
        transport.outcomes.extend([response({'endpoints': ['/providers/qwen3tts/signed-a']}), failed])
        def submit():
            return rpc.tts_cli(args)
    with pytest.raises(SubmissionUnknown):
        submit()
    assert sum(c['method'] == 'POST' for c in transport.calls) == 1
    calls_before = len(transport.calls)
    with pytest.raises(SubmissionUnknown):
        submit()  # New backend object, same durable identity, simulates another CLI invocation.
    assert len(transport.calls) == calls_before
    receipts = list((tmp_path / 'cache' / 'requests').glob('*.json'))
    assert len(receipts) == 1
    assert json.loads(receipts[0].read_text())['state'] == 'submitting'
    assert all(s.closed for s in transport.sessions)


@pytest.mark.parametrize('status', [409, 429])
def test_explicit_busy_post_is_not_unknown_submission(enabled, transport, status):
    transport.outcomes.append(response(status=status))
    with pytest.raises(BackendBusy):
        rpc._json('/providers/h3/signed-a/v1/videos', method='POST', json={})
    assert len(transport.calls) == 1


@pytest.mark.parametrize('route', ['https://evil.example/providers/h3/key', '//evil.example/key',
                                   '/providers/nextoken/key', '/providers/h3/', '/providers/h3/a/b',
                                   '/providers/h3/../evil', '/providers/h3/%2e%2e',
                                   '/providers/h3/key?token=x', '/providers/h3/key#fragment'])
def test_signed_discovery_rejects_cross_domain_and_malformed_routes(enabled, transport, route):
    transport.outcomes.append(response({'endpoints': [route]}))
    with pytest.raises(BackendError, match='invalid provider route'):
        rpc.endpoints('h3')
    assert len(transport.calls) == 1
    assert transport.calls[0]['url'] == 'https://rpc.example.invalid/gateway/v1/providers/h3'
    assert transport.calls[0]['headers']['Authorization'] == 'Bearer synthetic-rpc-token'


def test_saved_external_endpoint_is_not_authorized(enabled, transport, tmp_path):
    job = Job(backend='rpc-h3', slot='S', request={}, jid='task',
              endpoint='https://evil.example/providers/h3/key')
    assert rpc.RPCVideo().status(job)['status'] == 'processing'
    with pytest.raises(BackendError, match='invalid provider route'):
        rpc.RPCVideo().fetch(job, tmp_path / 'no-download.mp4')
    assert not transport.calls


def test_redirect_never_forwards_gateway_authorization(enabled, transport):
    redirect = response(status=302)
    transport.outcomes.append(redirect)
    with pytest.raises(BackendError) as error:
        rpc._request('/v1/providers/h3')
    assert error.value.status == 302
    assert transport.calls[0]['allow_redirects'] is False
    assert len(transport.calls) == 1 and redirect.closed


@pytest.mark.parametrize('configured', [False, True])
def test_providers_check_json_has_no_network_and_no_secret(monkeypatch, capsys, configured):
    monkeypatch.setenv('VK_PROVIDER_MODE', 'byo')
    monkeypatch.setenv('VK_BYO_PROVIDER', 'rpc')
    if configured:
        monkeypatch.setenv('VK_RPC_URL', 'https://rpc.example.invalid')
        monkeypatch.setenv('VK_RPC_TOKEN', 'synthetic-secret-must-not-print')
    assert cli.main(['providers', 'check', '--json']) == (0 if configured else 1)
    output = capsys.readouterr().out
    value = json.loads(output)
    assert value['mode'] == 'byo' and value['byo_provider'] == 'rpc'
    assert value['channels']['rpc']['configured'] is configured
    assert 'synthetic-secret-must-not-print' not in output


def test_tokenhub_config_file_cannot_supply_personal_key(monkeypatch, tmp_path):
    path = tmp_path / 'providers.toml'
    path.write_text('[tokenhub]\nTOKENHUB_API_KEY_PERSONAL="fake-file-token"\n')
    monkeypatch.setenv('VK_PROVIDERS_FILE', str(path))
    assert config.secret('tokenhub', config.TOKENHUB_KEY_ENV) == ''
    assert not config.configured('tokenhub')
    monkeypatch.setenv(config.TOKENHUB_KEY_ENV, 'fake-env-token')
    assert config.credential('tokenhub') == 'fake-env-token'


def test_invalid_toml_reports_local_parse_error(monkeypatch, tmp_path):
    path = tmp_path / 'bad.toml'
    path.write_text('[broken\n')
    monkeypatch.setenv('VK_PROVIDERS_FILE', str(path))
    with pytest.raises(config.ProviderConfigError, match='cannot parse'):
        config.file_config()


def test_non_object_post_json_is_submission_unknown(enabled, transport):
    transport.outcomes.append(response(['malformed-but-possibly-accepted']))
    with pytest.raises(SubmissionUnknown):
        rpc._json('/providers/h3/signed-a/v1/videos', method='POST', json={})


def test_invalid_post_json_is_submission_unknown(enabled, transport):
    transport.outcomes.append(response(ValueError('invalid json')))
    with pytest.raises(SubmissionUnknown):
        rpc._json('/providers/h3/signed-a/v1/videos', method='POST', json={})


@pytest.mark.parametrize('kind', ['video', 'image'])
def test_success_without_task_or_image_is_not_safe_to_resubmit(enabled, transport, kind):
    if kind == 'video':
        video_queue(transport, response({'status': 'queued'}))
        with pytest.raises(SubmissionUnknown):
            rpc.RPCVideo().submit(slot='S', prompt='p', conditions=[], seconds=5)
    else:
        transport.outcomes.extend([response({'endpoints': ['/providers/nextoken/signed-a']}), response({})])
        with pytest.raises(SubmissionUnknown):
            rpc.RPCImage().submit(slot='I', prompt='p')
    assert sum(c['method'] == 'POST' for c in transport.calls) == 1


@pytest.mark.parametrize('kind', ['video', 'image'])
def test_receipts_are_scoped_to_logical_rpc_base(enabled, transport, monkeypatch, kind):
    def enqueue(task):
        if kind == 'video':
            video_queue(transport, response({'id': task}))
        else:
            transport.outcomes.extend([response({'endpoints': ['/providers/nextoken/signed-a']}),
                                       response({'id': task, 'data': [{'b64_json': 'AA=='}]})])
    def submit():
        if kind == 'video':
            return rpc.RPCVideo(log=lambda text: None).submit(
                slot='S', prompt='p', conditions=[], seconds=5, request_id='same-logical-request')
        return rpc.RPCImage().submit(slot='I', prompt='p', request_id='same-logical-request')
    enqueue('first-gateway')
    first = submit()
    assert first.jid == 'first-gateway'
    monkeypatch.setenv('VK_RPC_URL', 'https://second-rpc.example.invalid/gateway')
    enqueue('second-gateway')
    second = submit()
    assert second.jid == 'second-gateway'
    assert sum(call['method'] == 'POST' for call in transport.calls) == 2
    assert transport.calls[-1]['url'].startswith('https://second-rpc.example.invalid/')


def test_qwen_asr_success_receipt_reuses_envelope(enabled, transport, monkeypatch, tmp_path):
    fake_audio(monkeypatch)
    asr_queue(transport, response(flash_value()))
    first = asr.asr_segments('fake.wav', provider_choice='qwen3',
                             request_id='successful-asr', state_root=tmp_path)
    second = asr.asr_segments('fake.wav', provider_choice='qwen3',
                              request_id='successful-asr', state_root=tmp_path)
    assert first == second
    assert len(transport.calls) == 2
    receipts = list((tmp_path / 'cache' / 'requests').glob('*.json'))
    assert len(receipts) == 1 and json.loads(receipts[0].read_text())['state'] == 'done'


def test_original_explicit_asr_dispatch_still_calls_original_adapters(monkeypatch):
    from videokit.asr import tokenhub, tencent
    calls = []
    monkeypatch.setattr(tokenhub, 'asr_segments', lambda path, **kw: calls.append(('tokenhub', kw)) or {'text': 'a'})
    monkeypatch.setattr(tencent, 'asr_segments', lambda path, **kw: calls.append(('tencent', kw)) or {'text': 'b'})
    assert asr.asr_segments('fake.wav', provider_choice='tokenhub')['text'] == 'a'
    assert asr.asr_segments('fake.wav', provider_choice='tencent', speaker_mode='on')['text'] == 'b'
    assert calls == [('tokenhub', {'engine': None}),
                     ('tencent', {'engine': None, 'speaker_diarization': True})]


@pytest.mark.parametrize('kind', ['video', 'image'])
def test_explicit_4xx_rejection_may_safely_resubmit_same_request(enabled, transport, kind):
    def enqueue(result):
        if kind == 'video':
            video_queue(transport, result)
        else:
            transport.outcomes.extend([response({'endpoints': ['/providers/nextoken/signed-a']}), result])
    def submit():
        if kind == 'video':
            return rpc.RPCVideo(log=lambda text: None).submit(
                slot='S', prompt='p', conditions=[], seconds=5, request_id='rejected-request')
        return rpc.RPCImage().submit(slot='I', prompt='p', request_id='rejected-request')
    enqueue(response(status=400))
    with pytest.raises(BackendError) as error:
        submit()
    assert error.value.status == 400
    enqueue(response({'id': 'accepted', 'data': [{'b64_json': 'AA=='}]}))
    assert submit().jid == 'accepted'
    assert sum(call['method'] == 'POST' for call in transport.calls) == 2


def test_providers_check_rejects_invalid_selection_without_network(monkeypatch):
    monkeypatch.setenv('VK_PROVIDER_MODE', 'byo')
    monkeypatch.setenv('VK_BYO_PROVIDER', 'invalid-provider')
    with pytest.raises(config.ProviderConfigError, match='Unknown BYO provider'):
        cli.main(['providers', 'check', '--json'])


def test_removing_rpc_bundle_detaches_core_and_cli_without_rpc_import(monkeypatch):
    from videokit.gen.backends import OpenAIImageBackend
    from videokit.providers.tokenhub import TokenHubVideo
    monkeypatch.setattr(byo, 'BUNDLES', {})
    monkeypatch.setattr(byo, 'import_module', lambda name: pytest.fail(f'Removed bundle imported: {name}'))
    assert byo.channels(config.ChannelSpec) == {}
    assert byo.asr_names() == byo.tts_names() == ()
    assert byo.catalog() == ((), ())
    assert byo.channel_status('rpc') is None
    assert byo.bridge_connection() is None
    assert byo.worker_environment() == {'VK_PROVIDER_MODE': 'tokenhub'}
    assert asr.provider() == 'tokenhub'
    assert isinstance(providers.video_backend('h3'), TokenHubVideo)
    assert isinstance(providers.image_backend('gpt-image-1'), OpenAIImageBackend)
    defaults = reload_defaults(monkeypatch)
    assert defaults.DEFAULT_VIDEO_MODEL == 'h3'
    assert all(row['backend'] != 'rpc' for row in defaults.model_catalog()['image']['options'])
    parser = cli.build_parser()
    assert parser.parse_args(['tts', '--engine', 'minimax', '--text', 'x']).engine == 'minimax'
    with pytest.raises(SystemExit) as error:
        parser.parse_args(['tts', '--engine', 'qwen3', '--text', 'x'])
    assert error.value.code == 2
    monkeypatch.setenv('VK_PROVIDER_MODE', 'byo')
    monkeypatch.setenv('VK_BYO_PROVIDER', 'rpc')
    with pytest.raises(config.ProviderConfigError, match='Unknown BYO provider'):
        byo.selected()


@pytest.mark.parametrize('model', ['gpt-image-2.5-flare', 'GPT-IMAGE-2.5-FLARE', 'GPT-Image-2.5-Flare'])
def test_flare_model_aliases_use_case_sensitive_upstream_canonical(enabled, transport, model):
    transport.outcomes.extend([response({'endpoints': ['/providers/nextoken/signed-a']}),
                               response({'id': 'canonical-image', 'data': [{'b64_json': 'AA=='}]})])
    backend = providers.image_backend(model)
    assert isinstance(backend, rpc.RPCImage)
    job = backend.submit(slot='I', prompt='p', model=model)
    assert transport.calls[-1]['json']['model'] == 'GPT-Image-2.5-Flare'
    assert job.request['model'] == 'GPT-Image-2.5-Flare'
    assert job.request['_vk_provider'] == rpc.receipt_context()


def test_socket_bridge_is_ready_without_upstream_credentials(monkeypatch, capsys, tmp_path):
    from videokit import host
    from urllib.parse import quote
    socket_path = str(tmp_path / 'synthetic bridge.sock')
    monkeypatch.setenv('VK_PROVIDER_MODE', 'byo')
    monkeypatch.setenv('VK_BYO_PROVIDER', 'rpc')
    monkeypatch.setenv('VK_SERVICE_SOCKET', socket_path)
    assert not os.environ.get('VK_RPC_TOKEN') and not os.environ.get('VK_RPC_URL')
    assert byo.channel_status('rpc') == {'missing': [], 'base_url': 'studio-rpc-bridge'}
    assert config.missing('rpc') == [] and config.configured('rpc')
    assert byo.bridge_connection() == ('http+unix://' + quote(socket_path, safe=''), '')
    assert cli.main(['providers', 'check', '--json']) == 0
    check = json.loads(capsys.readouterr().out)
    assert check['channels']['rpc']['configured'] is True
    assert check['channels']['rpc']['base_url'] == 'studio-rpc-bridge'
    reload_defaults(monkeypatch)
    capabilities = host.capabilities()
    assert 'rpc' in capabilities['providers']
    assert {'image.generate', 'video.generate', 'asr', 'tts'} <= set(capabilities['capabilities'])
    assert capabilities['models']['image']['default'] == 'GPT-Image-2.5-Flare'
    assert next(row for row in capabilities['models']['video']['options']
                if row['model'] == 'h3')['available'] is True
    assert byo.worker_environment() == {'VK_PROVIDER_MODE': 'byo', 'VK_BYO_PROVIDER': 'rpc'}
    assert socket_path not in json.dumps(check)


def test_host_bridge_connection_keeps_token_out_of_worker_environment(enabled, monkeypatch):
    monkeypatch.setenv('VK_RPC_TOKEN', 'secret-host-only-token')
    assert byo.bridge_connection() == ('https://rpc.example.invalid/gateway', 'secret-host-only-token')
    env = byo.worker_environment()
    assert env == {'VK_PROVIDER_MODE': 'byo', 'VK_BYO_PROVIDER': 'rpc',
                   'VK_RPC_URL': 'https://rpc.example.invalid/gateway'}
    assert 'secret-host-only-token' not in json.dumps(env)


def test_worker_environment_from_toml_exports_only_non_secret_settings(monkeypatch, tmp_path):
    path = tmp_path / 'providers.toml'
    path.write_text('mode="byo"\n[byo]\nprovider="rpc"\n'
                    'default_image_model="gpt-image-2.5-flare"\n'
                    'default_video_model="h3"\n[rpc]\n'
                    'base_url="https://file-rpc.example.invalid/gateway/"\n'
                    'VK_RPC_TOKEN="secret-file-token"\n', encoding='utf-8')
    monkeypatch.setenv('VK_PROVIDERS_FILE', str(path))
    monkeypatch.setenv('VK_SERVICE_SOCKET', str(tmp_path / 'host-only.sock'))
    monkeypatch.setenv('VK_ASR_PROVIDER', 'qwen3')
    monkeypatch.setenv(config.TOKENHUB_KEY_ENV, 'secret-unrelated-token')
    env = byo.worker_environment()
    assert env == {'VK_PROVIDER_MODE': 'byo', 'VK_BYO_PROVIDER': 'rpc',
                   'VK_RPC_URL': 'https://file-rpc.example.invalid/gateway',
                   'VK_DEFAULT_IMAGE_MODEL': 'gpt-image-2.5-flare', 'VK_DEFAULT_VIDEO_MODEL': 'h3'}
    assert set(env).isdisjoint({'VK_RPC_TOKEN', config.TOKENHUB_KEY_ENV, 'VK_SERVICE_SOCKET'})
    assert 'secret-' not in json.dumps(env)
    assert 'host-only.sock' not in json.dumps(env)


@pytest.mark.parametrize('url', ['https://user:secret-url-token@rpc.example.invalid',
                                  'https://rpc.example.invalid/?token=secret-url-token',
                                  'https://rpc.example.invalid/#secret-url-token'])
def test_worker_environment_rejects_secret_bearing_rpc_urls(enabled, monkeypatch, url):
    monkeypatch.setenv('VK_RPC_URL', url)
    with pytest.raises(config.ProviderConfigError):
        byo.worker_environment()


@pytest.mark.parametrize('operation', ['status', 'fetch'])
def test_saved_h3_job_refuses_other_gateway_without_network(enabled, transport, monkeypatch, tmp_path, operation):
    job = Job(backend='rpc-h3', slot='S', jid='old-task', endpoint='/providers/h3/signed-a',
              request={'_vk_provider': rpc.receipt_context()})
    monkeypatch.setenv('VK_RPC_URL', 'https://other-rpc.example.invalid/gateway')
    backend = rpc.RPCVideo()
    if operation == 'status':
        result = backend.status(job)
        assert result['status'] == 'failed'
        assert 'another RPC gateway' in result['error']
    else:
        with pytest.raises(BackendError, match='another RPC gateway') as error:
            backend.fetch(job, tmp_path / 'must-not-exist.mp4')
        assert error.value.status == 400
        assert not (tmp_path / 'must-not-exist.mp4').exists()
    assert not transport.calls


def test_saved_h3_identity_is_local_only_and_token_rotation_remains_valid(enabled, transport, monkeypatch, tmp_path):
    video_queue(transport, response({'id': 'identity-task'}))
    job = rpc.RPCVideo(log=lambda text: None).submit(slot='S', prompt='p', conditions=[], seconds=5)
    assert job.request['_vk_provider'] == rpc.receipt_context()
    assert '_vk_provider' not in transport.calls[-1]['json']
    assert 'synthetic-rpc-token' not in json.dumps(job.request)
    monkeypatch.setenv('VK_RPC_TOKEN', 'rotated-synthetic-token')
    transport.outcomes.append(response({'status': 'succeeded'}))
    assert rpc.RPCVideo().status(job)['status'] == 'completed'
    assert transport.calls[-1]['headers']['Authorization'] == 'Bearer rotated-synthetic-token'


@pytest.mark.parametrize('failure', ['timeout', 500, 503])
def test_default_asr_without_request_id_has_durable_unknown_receipt(enabled, transport, monkeypatch, tmp_path, failure):
    fake_audio(monkeypatch)
    failed = requests.exceptions.ReadTimeout('synthetic timeout') if failure == 'timeout' else response(status=failure)
    asr_queue(transport, failed)
    with pytest.raises(SubmissionUnknown):
        rpc.asr_segments('fake.wav')
    before = len(transport.calls)
    with pytest.raises(SubmissionUnknown):
        rpc.asr_segments('fake.wav')
    assert len(transport.calls) == before
    assert sum(call['method'] == 'POST' for call in transport.calls) == 1
    receipts = list((tmp_path / 'cache' / 'requests').glob('*.json'))
    assert len(receipts) == 1
    assert json.loads(receipts[0].read_text())['state'] == 'submitting'


def test_tts_same_gateway_changed_bridge_socket_reuses_receipt(enabled, monkeypatch, tmp_path):
    from videokit import media
    ref = tmp_path / 'reference.wav'
    ref.write_bytes(b'RIFFxxxxWAVEreference')
    args = tts_args(tmp_path, ref=str(ref), ref_text='参考台词')
    monkeypatch.setenv('VK_SERVICE_SOCKET', str(tmp_path / 'first.sock'))
    monkeypatch.setenv('VK_PROVIDER_GATEWAY_URL', 'https://stable-gateway.example.invalid')
    calls = []
    def fake_request(path, *, method='GET', **kwargs):
        calls.append((method, path))
        if method == 'GET':
            return response({'endpoints': ['/providers/qwen3tts/signed-a']})
        return response(content=b'RIFFxxxxWAVEresult')
    monkeypatch.setattr(rpc, '_request', fake_request)
    monkeypatch.setattr(media, 'ff', lambda argv: Path(argv[-1]).write_bytes(Path(argv[1]).read_bytes()))
    monkeypatch.setattr(media, 'probe', lambda path: SimpleNamespace(duration=1.0))
    assert rpc.tts_cli(args) == 0
    monkeypatch.setenv('VK_SERVICE_SOCKET', str(tmp_path / 'second.sock'))
    assert rpc.tts_cli(args) == 0
    assert calls == [('GET', '/v1/providers/qwen3tts'), ('POST', '/providers/qwen3tts/signed-a/v1/audio/speech')]


def test_bridge_gateway_identity_overrides_stale_url_and_blocks_other_gateway(enabled, transport, monkeypatch, tmp_path):
    monkeypatch.setenv('VK_SERVICE_SOCKET', str(tmp_path / 'worker.sock'))
    monkeypatch.setenv('VK_PROVIDER_GATEWAY_URL', 'https://actual-gateway.example.invalid')
    context = rpc.receipt_context()
    assert context == {'bundle': 'rpc', 'base_url': 'https://actual-gateway.example.invalid'}
    job = Job(backend='rpc-h3', slot='S', jid='old', endpoint='/providers/h3/signed-a',
              request={'_vk_provider': context})
    monkeypatch.setenv('VK_PROVIDER_GATEWAY_URL', 'https://different-gateway.example.invalid')
    assert rpc.RPCVideo().status(job)['status'] == 'failed'
    with pytest.raises(BackendError, match='another RPC gateway'):
        rpc.RPCVideo().fetch(job, tmp_path / 'blocked.mp4')
    assert not transport.calls
    monkeypatch.delenv('VK_SERVICE_SOCKET')
    assert rpc.receipt_context()['base_url'] == 'https://rpc.example.invalid/gateway'


@pytest.mark.parametrize('marker', ['endpoint', 'request'])
def test_restore_legacy_h3_records_uses_rpc_not_tokenhub(enabled, marker):
    endpoint = '/providers/h3/signed-a' if marker == 'endpoint' else ''
    request = {'_vk_provider': rpc.receipt_context()} if marker == 'request' else {}
    restored = byo.restore_backend('h3', request=request, endpoint=endpoint, log=lambda text: None)
    assert isinstance(restored, rpc.RPCVideo)
    assert restored.name == 'rpc-h3'
    assert byo.restore_backend('h3', request={}, endpoint='') is None


def test_restore_legacy_rpc_record_without_bundle_selection_never_falls_back():
    with pytest.raises(config.ProviderConfigError):
        byo.restore_backend('h3', endpoint='/providers/h3/signed-a')
