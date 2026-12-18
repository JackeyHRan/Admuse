"""Provider registry: which backend serves each model.

`config.mode()` picks the default family:

* **tokenhub** (default) – image `minimax-image-h3`, video `minimax-video-h3` (GenPlan backend
  `'h3'`), TTS `minimax-speech-*`, all with `TOKENHUB_API_KEY_PERSONAL`.
* **byo** – your own vendor keys: OpenAI-compatible images (`OPENAI_API_KEY`), Kling images
  (`KLING_ACCESS_KEY`/`KLING_SECRET_KEY`), Seedance video on Volcengine Ark (`ARK_API_KEY`).

Seedance (`GenPlan(backend='sd25'|'sd20-fast')`) and explicit image model names (`gpt-image-*`,
`kling-*`) always route to their BYO backends regardless of the mode.
"""
from __future__ import annotations

from . import config, byo

VIDEO_BACKENDS = ('h3', 'sd25', 'sd20-fast')


def mode() -> str:
    return config.mode()


def video_backend(model: str, **kwargs):
    custom = byo.backend('video', model, **kwargs)
    if custom is not None:
        return custom
    if model == 'h3':
        from .tokenhub import TokenHubVideo
        return TokenHubVideo(**kwargs)
    if model in ('sd25', 'sd20-fast'):
        from ..gen.backends import SeedanceBackend
        kwargs.pop('steps', None)
        kwargs.pop('short_edge', None)
        kwargs.pop('avoid', None)
        return SeedanceBackend(model_key=model, **kwargs)
    raise ValueError(f'unknown video backend {model!r}; choose one of {", ".join(VIDEO_BACKENDS)}')


def image_kind(model: str) -> str:
    """Image model name → backend family: 'tokenhub' | 'openai' | 'kling'."""
    want = str(model or '').strip().lower()
    adapter = byo.selected()
    if adapter and any(str(row['model']).lower() == want for row in adapter.IMAGE_MODELS):
        return adapter.CHANNEL['name']
    if want.startswith(('gpt', 'dall')):
        return 'openai'
    if want.startswith('kling'):
        return 'kling'
    if want.startswith('minimax-image') or want == config.HY_IMAGE_35:
        return 'tokenhub'
    if mode() == 'byo':
        return 'openai'
    return 'tokenhub'


def image_backend(model: str, *, repo_root=None, log=print):
    custom = byo.backend('image', model, repo_root=repo_root, log=log)
    if custom is not None:
        return custom
    kind = image_kind(model)
    if kind == 'openai':
        from ..gen.backends import OpenAIImageBackend
        return OpenAIImageBackend(repo_root=repo_root, log=log)
    if kind == 'kling':
        from ..gen.backends import KlingImageBackend
        return KlingImageBackend(repo_root=repo_root, log=log)
    from .tokenhub import TokenHubImage
    return TokenHubImage(repo_root=repo_root, log=log)


__all__ = ['mode', 'video_backend', 'image_backend', 'image_kind', 'VIDEO_BACKENDS']
