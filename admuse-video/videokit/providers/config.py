"""Provider configuration: which upstream each channel talks to, and with which key.

Resolution order for every value: environment variable → user config file
(`~/.config/admuse-video/providers.toml`, override with `VK_PROVIDERS_FILE`) → built-in default.

Two modes:

* **tokenhub** (default): image, video, TTS and ASR use Tencent Cloud TokenHub with a single
  key read from `TOKENHUB_API_KEY_PERSONAL` (never from the config file).
* **byo**: bring your own vendor keys (Seedance on Volcengine Ark, Kling, any OpenAI-compatible
  image endpoint, Volcengine TTS, Tencent Cloud ASR). Each channel is configured
  independently; unconfigured channels simply aren't available.

Nothing in this module makes network calls.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

TOKENHUB_KEY_ENV = 'TOKENHUB_API_KEY_PERSONAL'
HY_IMAGE_35 = 'hy-image-v3.5-preview'
TOKENHUB_KEY_URL = 'https://console.cloud.tencent.com/tokenhub/apikey?regionId=1'
TOKENHUB_BASE = 'https://tokenhub.tencentmaas.com/v1'
MODES = ('tokenhub', 'byo')


class ProviderConfigError(RuntimeError):
    """A channel is not configured; the message tells the user exactly what to set."""


@dataclass(frozen=True)
class ChannelSpec:
    """Static description of one channel (no secrets)."""
    name: str
    label: str
    key_envs: tuple[str, ...] = ()          # env vars holding credentials (all required)
    url_env: str = ''                      # env var overriding the base URL
    default_url: str = ''
    file_keys: bool = True                 # may credentials come from the config file?
    hint: str = ''
    models: dict = field(default_factory=dict)


CHANNELS: dict[str, ChannelSpec] = {spec.name: spec for spec in (
    ChannelSpec('tokenhub', 'Tencent Cloud TokenHub (image / video / TTS / ASR)',
                key_envs=(TOKENHUB_KEY_ENV,), url_env='TOKENHUB_BASE_URL', default_url=TOKENHUB_BASE,
                file_keys=False,
                hint=(f'Set {TOKENHUB_KEY_ENV} for this process. '
                      'For TokenHub CLI setup and billing, see vk doc tokenhub.'),
                models={'image': 'minimax-image-h3', 'video': 'minimax-video-h3',
                        'tts': 'minimax-speech-2.8-hd'}),
    ChannelSpec('seedance', 'Seedance video on Volcengine Ark (BYO)',
                key_envs=('ARK_API_KEY',), url_env='ARK_BASE_URL',
                default_url='https://ark.cn-beijing.volces.com',
                hint='Export ARK_API_KEY (Volcengine Ark console → API Key). Model IDs: '
                     'ARK_SEEDANCE_MODEL / ARK_SEEDANCE_FAST_MODEL (your endpoint or model ID).'),
    ChannelSpec('kling', 'Kling image (BYO)',
                key_envs=('KLING_ACCESS_KEY', 'KLING_SECRET_KEY'), url_env='KLING_BASE_URL',
                default_url='https://api-beijing.klingai.com',
                hint='Export KLING_ACCESS_KEY and KLING_SECRET_KEY from the Kling developer console.'),
    ChannelSpec('openai_image', 'OpenAI-compatible image endpoint (BYO)',
                key_envs=('OPENAI_API_KEY',), url_env='OPENAI_BASE_URL',
                default_url='https://api.openai.com/v1',
                hint='Export OPENAI_API_KEY (and OPENAI_BASE_URL for a compatible gateway). '
                     'Model: OPENAI_IMAGE_MODEL (default gpt-image-1).'),
    ChannelSpec('volcano_tts', 'Volcengine TTS (BYO)',
                key_envs=('VOLC_TTS_APPID', 'VOLC_TTS_TOKEN'), url_env='VOLC_TTS_URL',
                default_url='https://openspeech.bytedance.com',
                hint='Export VOLC_TTS_APPID and VOLC_TTS_TOKEN (Volcengine 语音技术 console); '
                     'VOLC_TTS_CLUSTER defaults to volcano_tts.'),
    ChannelSpec('tencent_asr', 'Tencent Cloud flash ASR (BYO)',
                key_envs=('TENCENTCLOUD_SECRET_ID', 'TENCENTCLOUD_SECRET_KEY', 'TENCENT_ASR_APPID'),
                url_env='TENCENT_ASR_URL', default_url='https://asr.cloud.tencent.com',
                hint='Export TENCENTCLOUD_SECRET_ID, TENCENTCLOUD_SECRET_KEY and TENCENT_ASR_APPID '
                     '(Tencent Cloud console → 语音识别, 录音文件识别极速版 enabled).'),
)}

# Optional BYO metadata is registered in one place; no network or secrets at import.
from . import byo
CHANNELS.update(byo.channels(ChannelSpec))


def config_path() -> Path:
    raw = os.environ.get('VK_PROVIDERS_FILE', '').strip()
    if raw:
        return Path(raw).expanduser()
    base = os.environ.get('XDG_CONFIG_HOME', '').strip() or str(Path.home() / '.config')
    return Path(base) / 'admuse-video' / 'providers.toml'


_FILE_CACHE: tuple[tuple[str, int, int], dict] | None = None


def file_config() -> dict:
    """Parsed providers.toml (empty when absent). Cached by path, mtime_ns and size."""
    global _FILE_CACHE
    path = config_path()
    try:
        stat = path.stat()
        stamp = (str(path.resolve()), stat.st_mtime_ns, stat.st_size)
    except OSError:
        return {}
    if _FILE_CACHE and _FILE_CACHE[0] == stamp:
        return _FILE_CACHE[1]
    try:
        import tomllib
    except ImportError:  # Python 3.10, supported by the package
        import tomli as tomllib
    try:
        data = tomllib.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError) as error:
        raise ProviderConfigError(f'{path}: cannot parse providers config ({error})') from None
    if not isinstance(data, dict):
        data = {}
    _FILE_CACHE = (stamp, data)
    return data


def _section(name: str) -> dict:
    value = file_config().get(name)
    return value if isinstance(value, dict) else {}


def setting(channel: str, key: str, env: str = '', default: str = '') -> str:
    """One non-secret setting: env → `[channel] key` in providers.toml → default."""
    if env:
        value = os.environ.get(env, '').strip()
        if value:
            return value
    value = _section(channel).get(key)
    if value not in (None, ''):
        return str(value).strip()
    return default


def mode() -> str:
    value = (os.environ.get('VK_PROVIDER_MODE') or str(file_config().get('mode') or '') or 'tokenhub')
    value = value.strip().lower()
    if value not in MODES:
        raise ProviderConfigError(f'VK_PROVIDER_MODE must be one of {"/".join(MODES)}, got {value!r}')
    return value


def _spec(channel: str) -> ChannelSpec:
    try:
        return CHANNELS[channel]
    except KeyError:
        raise ProviderConfigError(f'unknown provider channel {channel!r}') from None


def secret(channel: str, env: str) -> str:
    """A credential value: environment first; the config file only if the channel allows it."""
    value = os.environ.get(env, '').strip()
    if value:
        return value
    spec = _spec(channel)
    if spec.file_keys:
        section = _section(channel)
        value = section.get(env) or section.get(env.lower())
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ''


def missing(channel: str) -> list[str]:
    spec = _spec(channel)
    status = byo.channel_status(channel)
    if status is not None:
        return status['missing']
    out = [env for env in spec.key_envs if not secret(channel, env)]
    if not spec.default_url and not base_url(channel, required=False):
        out.append(spec.url_env)
    return out


def configured(channel: str) -> bool:
    try:
        return not missing(channel)
    except ProviderConfigError:
        return False


def missing_message(channel: str) -> str:
    spec = _spec(channel)
    gaps = missing(channel)
    return f'{spec.label} is not configured: missing {", ".join(gaps)}. {spec.hint}' if gaps else ''


def require(channel: str) -> tuple[str, ...]:
    """Raise with setup guidance if any credential is missing; return the credentials in order."""
    message = missing_message(channel)
    if message:
        raise ProviderConfigError(message)
    return tuple(secret(channel, env) for env in _spec(channel).key_envs)


def credential(channel: str) -> str:
    """The primary credential of a channel (first key env). Raises with setup guidance."""
    require(channel)
    spec = _spec(channel)
    return secret(channel, spec.key_envs[0]) if spec.key_envs else ''


def base_url(channel: str, *, required: bool = True) -> str:
    spec = _spec(channel)
    value = setting(channel, 'base_url', spec.url_env, spec.default_url)
    if not value and required:
        raise ProviderConfigError(f'{spec.label} is not configured: set {spec.url_env}. {spec.hint}')
    return value.rstrip('/')


def model(channel: str, kind: str, env: str = '') -> str:
    spec = _spec(channel)
    return setting(channel, f'{kind}_model', env, spec.models.get(kind, ''))


def summary() -> dict:
    """Per-channel status for `vk providers check` (never includes secret values)."""
    rows = {}
    for name, spec in CHANNELS.items():
        try:
            gaps = missing(name)
            status = byo.channel_status(name)
            url = status['base_url'] if status is not None else base_url(name, required=False)
        except ProviderConfigError as error:
            gaps, url = [str(error)], ''
        rows[name] = {'label': spec.label, 'configured': not gaps, 'missing': gaps,
                      'base_url': url.split(',')[0] + (' …' if ',' in url else '') if url else '',
                      'hint': '' if not gaps else spec.hint}
    return rows
