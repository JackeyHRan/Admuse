"""Select an ASR provider and return VideoKit's transcript envelope."""
from __future__ import annotations

import os


def provider(choice: str | None = None) -> str:
    from ..providers import byo
    raw = (choice or os.environ.get('VK_ASR_PROVIDER') or '').strip().lower() or byo.default('asr', 'tokenhub')
    name = 'tencent' if raw == 'tencent-flash' else raw
    choices = ('tokenhub', 'tencent', *byo.asr_names())
    if name not in choices:
        raise ValueError(f'语音识别服务「{raw}」不支持；可选 {" / ".join(choices)}。')
    return name


def asr_segments(path, *, engine=None, provider_choice=None, speaker_mode=None,
                 request_id=None, state_root=None, log=None) -> dict:
    name = provider(provider_choice)
    from ..providers import byo
    if name in byo.asr_names():
        return byo.asr_adapter(name).asr_segments(path, engine=engine, speaker_mode=speaker_mode,
                                                 request_id=request_id, state_root=state_root, log=log)
    if name == 'tokenhub':
        from . import tokenhub
        if speaker_mode not in (None, 'off'):
            raise ValueError('TokenHub ASR 不提供说话人分离。需要分离时用 --provider tencent。')
        return tokenhub.asr_segments(path, engine=engine)
    from . import tencent
    return tencent.asr_segments(path, engine=engine,
                                speaker_diarization=speaker_mode not in (None, 'off'))
