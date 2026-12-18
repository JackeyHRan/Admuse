"""Optional BYO bundles: one registration, isolated protocol adapters.

Built-in vendor channels remain available without a bundle. Adding/removing a bundle
only requires changing BUNDLES and its module; callers use the hooks below.
Modules expose CHANNEL, DEFAULTS, IMAGE_MODELS, VIDEO_MODELS and optional factories.
Importing a bundle must not contact a service or load credentials.
"""
from __future__ import annotations

from importlib import import_module

BUNDLES = {'rpc': 'videokit.providers.rpc'}


def bundle(name: str):
    from .config import ProviderConfigError
    if name not in BUNDLES:
        raise ProviderConfigError(f'Unknown BYO provider {name!r}; choose {", ".join(BUNDLES)} '
                                  'or leave VK_BYO_PROVIDER unset for direct vendor channels.')
    return import_module(BUNDLES[name])


def selected():
    from . import config
    name = config.setting('byo', 'provider', 'VK_BYO_PROVIDER').lower()
    if not name:
        return None
    adapter = bundle(name)
    if config.mode() != 'byo':
        raise config.ProviderConfigError('VK_BYO_PROVIDER requires VK_PROVIDER_MODE=byo; '
                                        'unset it to use TokenHub.')
    return adapter


def channels(spec_class):
    """Register config metadata without network or environment-dependent defaults."""
    return {adapter.CHANNEL['name']: spec_class(**adapter.CHANNEL)
            for adapter in (bundle(name) for name in BUNDLES)}


def default(kind: str, fallback: str) -> str:
    adapter = selected()
    return adapter.DEFAULTS.get(kind, fallback) if adapter else fallback


def backend(kind: str, model: str, **kwargs):
    adapter = selected()
    factory = getattr(adapter, f'{kind}_backend', None) if adapter else None
    return factory(model, **kwargs) if factory else None


def asr_names() -> tuple[str, ...]:
    return tuple(name for key in BUNDLES for name in getattr(bundle(key), 'ASR_NAMES', ()))


def tts_names() -> tuple[str, ...]:
    return tuple(name for key in BUNDLES for name in getattr(bundle(key), 'TTS_NAMES', ()))


def asr_adapter(name: str):
    adapter = selected()
    if adapter and name in adapter.ASR_NAMES:
        return adapter
    from .config import ProviderConfigError
    raise ProviderConfigError(f'ASR {name!r} requires its BYO bundle; set VK_PROVIDER_MODE=byo '
                              'and VK_BYO_PROVIDER to the corresponding provider.')


def tts_cli(args):
    adapter = selected()
    if adapter and args.engine in adapter.TTS_NAMES:
        return adapter.tts_cli(args)
    from .config import ProviderConfigError
    raise ProviderConfigError(f'TTS {args.engine!r} requires its BYO bundle; set VK_PROVIDER_MODE=byo '
                              'and VK_BYO_PROVIDER to the corresponding provider.')


def restore_backend(name, request=None, endpoint='', **kwargs):
    """Optional legacy-job resolution; adapters own historical transport markers."""
    for key in BUNDLES:
        hook = getattr(bundle(key), 'restore_backend', None)
        if hook:
            value = hook(name, request or {}, endpoint, **kwargs)
            if value is not None:
                return value
    return None


def channel_status(name: str):
    """Optional local transport metadata, e.g. an authenticated Studio socket."""
    for key in BUNDLES:
        adapter = bundle(key)
        if adapter.CHANNEL['name'] == name:
            hook = getattr(adapter, 'channel_status', None)
            return hook() if hook else None
    return None


def bridge_connection():
    """Host-only optional transport connection; never exported to worker environment."""
    adapter = selected()
    hook = getattr(adapter, 'bridge_connection', None) if adapter else None
    return hook() if hook else None


def worker_environment() -> dict[str, str]:
    """Propagate selection/settings into workers, never provider credentials."""
    from . import config
    adapter = selected()
    env = {'VK_PROVIDER_MODE': config.mode()}
    if adapter:
        env['VK_BYO_PROVIDER'] = adapter.CHANNEL['name']
        hook = getattr(adapter, 'worker_environment', None)
        if hook:
            env.update(hook())
    for kind in ('image', 'video'):
        key = f'VK_DEFAULT_{kind.upper()}_MODEL'
        value = config.setting(config.mode(), f'default_{kind}_model', key)
        if value:
            env[key] = value
    return env


def catalog():
    adapter = selected()
    return (adapter.IMAGE_MODELS, adapter.VIDEO_MODELS) if adapter else ((), ())


def capabilities(channels: set[str]):
    adapter = selected()
    return adapter.CAPABILITIES if adapter and adapter.CHANNEL['name'] in channels else set()
