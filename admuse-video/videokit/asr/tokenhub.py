"""Tencent Cloud TokenHub Hy-ASR with estimated character timestamps."""
from __future__ import annotations

import base64
import re
from pathlib import Path

from ..providers import config, http
from .pinyin import WORD_CHARS
from .tencent import extract_audio

MODEL = 'hy-asr-3.0-preview'
MAX_AUDIO_BYTES = 75_000_000
_CHAR_WITH_PUNCTUATION = re.compile(rf'[^{WORD_CHARS}]*[{WORD_CHARS}][^{WORD_CHARS}]*')


def _estimate_character_segments(sentence: dict) -> list[dict]:
    """均分句内时长，保留相邻标点以供字幕和数字核对。"""
    characters = _CHAR_WITH_PUNCTUATION.findall(sentence['text'])
    if not characters:
        return []
    start, end = sentence['start'], sentence['end']
    duration_per_char = (end - start) / len(characters)
    boundaries = [start + i * duration_per_char for i in range(len(characters))] + [end]
    return [
        {'text': text, 'start': begin, 'end': finish}
        for text, begin, finish in zip(characters, boundaries, boundaries[1:])
    ]


def asr_segments(path: str | Path, *, engine: str | None = None) -> dict:
    config.require('tokenhub')
    audio, fmt = extract_audio(path)
    if len(audio) > MAX_AUDIO_BYTES:
        raise ValueError('TokenHub ASR 的音频超过 75 MB，请截短素材后重试。')
    payload = {'model': MODEL, 'data': base64.b64encode(audio).decode('ascii'),
               'voice_encode_format': fmt}
    if engine and engine.startswith('16k_'):
        payload['source'] = engine.removeprefix('16k_').split('_', 1)[0]
    with http.native('tokenhub', '/wand/asrproxy/sync_transcribe', method='POST',
                     timeout=120, json=payload) as response:
        http.raise_for_tokenhub(response, what=f'TokenHub ASR ({MODEL})')
        try:
            result = response.json()
        except ValueError as error:
            raise http.ProviderHTTPError('TokenHub ASR 返回了无效的 JSON。') from error
    if result.get('status') != 'completed':
        error = result.get('error') or {}
        detail = error.get('message_zh') or error.get('message') or result.get('status')
        request_id = result.get('request_id') or result.get('id')
        raise http.ProviderHTTPError(f'TokenHub ASR 未完成（{request_id}）：{detail}')
    output = result['output']
    sentences = [
        {'text': sentence['text'], 'start': sentence['begin_ms'] / 1000.0,
         'end': sentence['end_ms'] / 1000.0}
        for sentence in output.get('sentences') or [] if sentence['text'].strip()
    ]
    segments = [segment for sentence in sentences for segment in _estimate_character_segments(sentence)]
    return {'backend': 'tokenhub', 'engine': MODEL, 'language': output.get('source') or payload.get('source'),
            'text': output.get('text') or '', 'audio_duration': output.get('duration_ms'),
            'timing_granularity': 'estimated_character', 'sentences': sentences,
            'service_sentences': sentences, 'segments': segments}
