"""Model catalog: which model names canvases may use, and which backend serves each.

`GenPlan(backend=...)` names the video backend; `ImageSpec(model=...)` names an image model.
Both are resolved through `videokit.providers`, so this table is the single place that says
what a name means. Defaults can be overridden per install:

    TOKENHUB_VIDEO_MODEL / TOKENHUB_IMAGE_MODEL / TOKENHUB_TTS_MODEL
    ARK_SEEDANCE_MODEL / ARK_SEEDANCE_FAST_MODEL
    OPENAI_IMAGE_MODEL / KLING_IMAGE_MODEL
    VK_DEFAULT_IMAGE_MODEL / VK_DEFAULT_VIDEO_MODEL
"""
from __future__ import annotations

from ..providers import config, byo

IMAGE_MODELS = (
    {'model': 'minimax-image-h3', 'backend': 'tokenhub',
     'label': 'MiniMax H3-Image（TokenHub）', 'default': True},
    {'model': 'minimax-image-h3-highspeed', 'backend': 'tokenhub',
     'label': 'MiniMax H3-Image Highspeed（TokenHub）'},
    {'model': config.HY_IMAGE_35, 'backend': 'tokenhub',
     'label': '混元 Image 3.5 Preview（TokenHub）'},
    {'model': 'gpt-image-1', 'backend': 'openai', 'label': 'OpenAI-compatible image（BYO）'},
    {'model': 'kling-v2-1', 'backend': 'kling', 'label': '可灵生图（BYO）'},
)
VIDEO_MODELS = (
    {'model': 'h3', 'backend': 'h3', 'label': 'MiniMax H3 视频（TokenHub 默认）', 'default': True},
    {'model': 'Seedance-2.5', 'backend': 'sd25', 'label': 'Seedance 2.5（火山方舟，BYO）'},
    {'model': 'Seedance-2.0-Fast', 'backend': 'sd20-fast',
     'label': 'Seedance 2.0 Fast（火山方舟，BYO）'},
)


def _default(kind: str, env: str, fallback: str) -> str:
    value = config.setting(config.mode(), f'default_{kind}_model', env, '')
    return value or fallback


_image_fallback = (config.setting('openai_image', 'image_model', 'OPENAI_IMAGE_MODEL', 'gpt-image-1')
                   if config.mode() == 'byo' else config.model('tokenhub', 'image', 'TOKENHUB_IMAGE_MODEL'))
_video_fallback = 'sd25' if config.mode() == 'byo' else VIDEO_MODELS[0]['model']
DEFAULT_IMAGE_MODEL = _default('image', 'VK_DEFAULT_IMAGE_MODEL', byo.default('image', _image_fallback))
DEFAULT_VIDEO_MODEL = _default('video', 'VK_DEFAULT_VIDEO_MODEL', byo.default('video', _video_fallback))


def image_channel(model: str) -> str:
    """Image model name → backend family ('tokenhub' / 'openai' / 'kling')."""
    from ..providers import image_kind
    return image_kind(model or DEFAULT_IMAGE_MODEL)


def model_catalog(authorized: list[str] | tuple[str, ...] | None = None) -> dict:
    """Model ↔ backend table. `authorized` (backend names that are configured) marks rows."""
    allowed = None if authorized is None else {str(p) for p in authorized}

    custom_images, custom_videos = byo.catalog()
    custom_video_ids = {row['model'] for row in custom_videos}
    images = (*IMAGE_MODELS, *custom_images)
    videos = (*[row for row in VIDEO_MODELS if row['model'] not in custom_video_ids], *custom_videos)

    def rows(entries):
        return [{**entry, 'available': allowed is None or entry['backend'] in allowed}
                for entry in entries]

    return {'image': {'default': DEFAULT_IMAGE_MODEL,
                      'options': rows(images)},
            'video': {'default': DEFAULT_VIDEO_MODEL,
                      'options': rows(videos)},
            'note': ('没有配置的后端不会出现可用项；运行 vk providers check 查看缺什么。'
                     '画布省略模型时用默认模型。')}


def describe_models(catalog: dict) -> list[str]:
    """Human-readable catalog: one line per model, marking the default and unavailable rows."""
    lines: list[str] = []
    for key, label in (('image', '图片生成'), ('video', '视频生成')):
        block = catalog.get(key) or {}
        for index, entry in enumerate(block.get('options') or ()):
            marks = ''
            if entry.get('model') == block.get('default'):
                marks += '（默认）'
            if not entry.get('available', True):
                marks += '（未配置）'
            prefix = f'{label}：' if index == 0 else '　　　　'
            lines.append(f'{prefix}{entry["model"]}，{entry.get("label", entry["backend"])}{marks}')
    if catalog.get('note'):
        lines.append(catalog['note'])
    return lines
