"""videokit.asr.tencent —— 腾讯云「录音识别极速版」（flash）后端，BYO 密钥直连。

    TENCENTCLOUD_SECRET_ID / TENCENTCLOUD_SECRET_KEY / TENCENT_ASR_APPID
    （控制台 → 语音识别 → 开通「录音文件识别极速版」；按调用计费）

接口：POST https://asr.cloud.tencent.com/asr/flash/v1/<appid>?<params>，HMAC-SHA1 签名，
文档 https://cloud.tencent.com/document/product/1093/52097 。
"""
from __future__ import annotations

import base64
import hmac
import json
import hashlib
import os
import subprocess
import tempfile
import time
from pathlib import Path
from .pinyin import norm

try:                                    # media 只用得到 FFMPEG / ff
    from .. import media
except ImportError:                     # 允许被独立复制出去用
    media = None

MAX_BODY = 5 * 1024 * 1024
TIMEOUT = 120


class TencentAsrError(RuntimeError):
    pass


class NoAudioError(TencentAsrError):
    """素材里没有音轨（图片、纯静音片段）：不是识别服务的问题，换哪家都识别不出东西。"""


def available():
    from ..providers import config
    return config.configured('tencent_asr')


def engine_default():
    return os.environ.get('VK_ASR_ENGINE', '16k_zh_large')


def _signed_request(params: dict) -> tuple[str, dict]:
    """flash 接口签名：HMAC-SHA1( 'POST' + host/path?sorted_query ) → base64，放 Authorization。"""
    from ..providers import config
    secret_id, secret_key, appid = config.require('tencent_asr')
    base = config.base_url('tencent_asr').rstrip('/')
    host = base.split('://', 1)[-1]
    query = dict(params, secretid=secret_id, timestamp=str(int(time.time())))
    ordered = '&'.join(f'{k}={query[k]}' for k in sorted(query))
    path = f'/asr/flash/v1/{appid}'
    sign = base64.b64encode(hmac.new(secret_key.encode(), f'POST{host}{path}?{ordered}'.encode(),
                                     hashlib.sha1).digest()).decode()
    return f'{base}{path}?{ordered}', {'Authorization': sign,
                                        'Content-Type': 'application/octet-stream'}


def flash_recognize(data: bytes, voice_format='mp3', *, engine=None, timeout=TIMEOUT, **kwargs):
    from ..providers import config, http
    if len(data) > MAX_BODY:
        raise TencentAsrError('语音识别失败：音频超过服务端大小上限 → 截短素材后重试')
    params = {'engine_type': engine or engine_default(), 'voice_format': voice_format,
              'speaker_diarization': '0', 'filter_dirty': '0', 'filter_modal': '0', 'filter_punc': '0',
              'convert_num_mode': '0', 'word_info': '2', 'first_channel_only': '1',
              'reinforce_hotword': '0', 'sentence_max_length': '0'}
    params.update(kwargs)
    try:
        url, headers = _signed_request(params)
    except config.ProviderConfigError as error:
        raise TencentAsrError(str(error)) from error
    with http.Session() as session:
        result = session.post(url, data=data, headers=headers, timeout=timeout)
    if result.status_code >= 400:
        raise TencentAsrError(f'语音识别 HTTP {result.status_code}：{result.text[:300]}')
    value = result.json()
    if value.get('code') or value.get('status', 0) not in (0, None):
        raise TencentAsrError('语音识别服务拒绝了请求：' + str(value.get('message', '')))
    return value


def _sentence_words(sent: dict) -> list[dict]:
    """句内词 → [{text, start, end}]（秒，已折算成绝对时间；纯标点丢弃）。

    时间基准（实测 16k_zh_large / 16k_zh / 8k_zh 一致，别混用）：
      · `sentence_list[].start_time/end_time` 是**绝对**时间，且把句中静音算进去；
      · `word_list[].start_time/end_time` 恒**相对该句 start_time**
        （句首常带静音，词的相对值可以落进句区间，不能按数值猜成绝对时间）。
    """
    off = sent.get('start_time', 0) or 0
    out = []
    for w in sent.get('word_list') or []:
        t = (w.get('word') or '').strip()
        if not t or not norm(t):
            continue
        out.append({'text': t,
                    'start': (off + (w.get('start_time', 0) or 0)) / 1000.0,
                    'end': (off + (w.get('end_time', 0) or 0)) / 1000.0})
    return out


def to_segments(resp: dict, *, speakers=False) -> tuple[str, list[dict]]:
    """flash_result → (全文, qwen 兼容 segments)"""
    fr = (resp.get('flash_result') or [{}])[0]
    text = fr.get('text', '')
    segs: list[dict] = []
    for sent in fr.get('sentence_list') or []:
        words = _sentence_words(sent)
        tag = {'speaker': sent['speaker_id']} if speakers and sent.get('speaker_id') is not None else {}
        if not words:                          # 无词：整句兜底
            segs.append({'text': sent.get('text', ''),
                         'start': (sent.get('start_time', 0) or 0) / 1000.0,
                         'end': (sent.get('end_time', 0) or 0) / 1000.0, **tag})
            continue
        segs.extend({**word, **tag} for word in words)
    return text, segs


def to_sentences(resp: dict, *, speakers=False) -> list[dict]:
    """flash_result → 句子级 [{start, end, text}]：几秒到几秒是哪句话。

    优先按词序把标点全文对回词上（时间精确到该句首末词）；对不齐时回落到
    服务端整句，并把起止收紧到句内词的跨度（避免把句中静音算进句子）。
    """
    from . import sentences as split
    fr = (resp.get('flash_result') or [{}])[0]
    listed = fr.get('sentence_list') or []
    if speakers:
        out = []
        for sent in listed:
            tag = {'speaker': sent['speaker_id']} if sent.get('speaker_id') is not None else {}
            own = split.from_words(sent.get('text') or '', _sentence_words(sent))
            if own is None:
                own = service_sentences({'flash_result': [{'sentence_list': [sent]}]})
            out.extend({**item, **tag} for item in own)
        return out
    words = [w for sent in listed for w in _sentence_words(sent)]
    aligned = split.from_words(fr.get('text') or '', words)
    if aligned is not None:
        return aligned
    out = []
    for sent in listed:
        text = (sent.get('text') or '').strip()
        if not text:
            continue
        own = _sentence_words(sent)
        out.append({'start': round(own[0]['start'] if own else (sent.get('start_time', 0) or 0) / 1000.0, 3),
                    'end': round(own[-1]['end'] if own else (sent.get('end_time', 0) or 0) / 1000.0, 3),
                    'text': text})
    return out


def service_sentences(resp: dict, *, speakers=False) -> list[dict]:
    """服务端原样句子（绝对时间，含句中静音；一句里可能并了多个标点分句）。

    与 `to_sentences`（收紧到词、按标点+停顿细分）并存：核对/复盘用这份，
    要「几秒到几秒是哪句话」用 to_sentences。
    """
    fr = (resp.get('flash_result') or [{}])[0]
    return [{'start': round((sent.get('start_time', 0) or 0) / 1000.0, 3),
             'end': round((sent.get('end_time', 0) or 0) / 1000.0, 3),
             'text': (sent.get('text') or '').strip(),
             **({'speaker': sent['speaker_id']} if speakers and sent.get('speaker_id') is not None else {})}
            for sent in (fr.get('sentence_list') or []) if (sent.get('text') or '').strip()]


def _latin_dominant(text: str, *, ratio: float = 0.6, least: int = 8) -> bool:
    """全文以拉丁字母为主 → 英文（等）口播。

    默认引擎 16k_zh_large 是中文大模型：遇到英文口播会按拼音近似出字（实测一段带货口播
    `most unnatural light` 被识别成 `MOS and naturalal light`），词和句都不可用。
    """
    letters = [c for c in text or '' if c.isalpha()]
    if len(letters) < least:
        return False
    return sum(1 for c in letters if c.isascii()) / len(letters) >= ratio


def asr_segments(path: str | Path, *, engine: str | None = None,
                 request_id=None, state_root=None, speaker_diarization=False) -> dict:
    """媒体文件 → qwen 兼容信封 dict（见模块 docstring 的格式契约）。

    不给 engine 且识别结果以拉丁字母为主时自动换英文引擎重跑（只多花这一次请求）；
    显式给了 engine（画布按 project.lang）就完全听调用方。
    """
    if not available():
        from ..providers import config
        raise TencentAsrError('语音识别不可用：' + config.missing_message('tencent_asr')
                              + ' → 运行 vk providers check 查看配置')
    data, fmt = extract_audio(path)
    used = engine or engine_default()
    speakers = speaker_diarization and used in ('16k_zh', '16k_zh_large')
    resp = flash_recognize(data, fmt, engine=used, speaker_diarization='1' if speakers else '0')
    text, segs = to_segments(resp, speakers=speakers)
    switched_from = None
    if engine is None and not used.startswith('16k_en') and _latin_dominant(text):
        switched_from, used = used, '16k_en'
        speakers = False
        resp = flash_recognize(data, fmt, engine=used)
        text, segs = to_segments(resp)
    env = {'backend': 'tencent-flash', 'engine': used,
           'text': text,
           'audio_duration': resp.get('audio_duration'),
           'sentences': to_sentences(resp, speakers=speakers),
           'service_sentences': service_sentences(resp, speakers=speakers),
           'segments': segs}
    if speakers:
        env['speakers'] = [{'id': speaker} for speaker in dict.fromkeys(
            segment['speaker'] for segment in segs if 'speaker' in segment)]
    if switched_from:
        env['engine_switched_from'] = switched_from
    return env


def asr_text(path: str | Path) -> str:
    """只要全文（tts 回读等轻量场景）。"""
    return asr_segments(path).get('text', '')


def _is_16k_mono(path: Path) -> bool:
    """是否已经是 16k 单声道；探测失败就当不是，走转码。"""
    if media is None:
        return False
    try:
        info = media.probe(path)
    except Exception:                                     # noqa: BLE001
        return False
    return int(getattr(info, 'sample_rate', 0) or 0) == 16000 and int(getattr(info, 'channels', 0) or 0) == 1


MP3_BITRATE = '64k'


def _is_16k_mono_mp3(path: Path) -> bool:
    return path.suffix.lower() == '.mp3' and _is_16k_mono(path)


def extract_audio(path: str | Path, *, fmt: str = 'mp3') -> tuple[bytes, str]:
    """抽 16k 单声道 mp3（64k，一分钟 0.5MB）送识别。

    识别只认采样率和声道，编码用最小的那个：一分钟 0.5MB，句级时间与无损编码一致。
    已经是 16k 单声道 mp3 的直接复用，其余素材一律转码。
    """
    path = Path(path)
    if fmt == 'mp3' and _is_16k_mono_mp3(path):
        return path.read_bytes(), 'mp3'
    if media is None:
        raise TencentAsrError('无法从素材中抽取音频（媒体处理模块不可用）→ 这是安装问题，请联系开发')
    try:
        if not media.probe(path).has_audio:
            raise NoAudioError(f'素材里没有音轨（{path.name}）：图片或静音片段不需要转写，'
                               f'换识别服务也识别不出内容')
    except NoAudioError:
        raise
    except Exception:                                     # noqa: BLE001  探不出来就交给 ffmpeg
        pass
    codec = ['-c:a', 'pcm_s16le'] if fmt == 'wav' else ['-c:a', 'libmp3lame', '-b:a', MP3_BITRATE]
    with tempfile.TemporaryDirectory(prefix='vk-asr-') as tmp:
        out = Path(tmp) / f'audio.{fmt}'
        p = subprocess.run([media.FFMPEG, '-y', '-v', 'error', '-i', str(path), '-vn',
                            '-ac', '1', '-ar', '16000', *codec, '-f', fmt, str(out)],
                           capture_output=True, env=media.child_env())
        if p.returncode != 0:
            stderr = (p.stderr or b'').decode(errors='replace')[-600:]
            if 'does not contain any stream' in stderr or 'matches no streams' in stderr:
                raise NoAudioError(f'素材里没有音轨（{path.name}）：图片或静音片段不需要转写，'
                                   f'换识别服务也识别不出内容')
            raise TencentAsrError(f'从素材抽音频失败（ffmpeg 退出码 {p.returncode}）：{stderr}')
        return out.read_bytes(), fmt


def write_json_atomic(path: str | Path, data) -> None:
    """原子写 JSON：先写同目录 tmp 再 os.replace（崩溃/并发都不留半截文件）。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f'.tmp{os.getpid()}')
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def ensure_asr(media_path: str | Path, out: str | Path, *, overwrite: bool = False,
               engine: str | None = None, provider: str | None = None,
               speaker_mode: str | None = None, log=None) -> str:
    """已有结果不重算；返回实际后端或 cached。"""
    out = Path(out)
    if out.exists() and not overwrite:
        return 'cached'
    from . import asr_segments
    # 强制识别的同一次尝试随旧输出版本确定；中断重跑不会换付费任务。
    attempt = f'{out.absolute()}:{out.stat().st_mtime_ns if out.exists() else "empty"}' if overwrite else None
    env = asr_segments(media_path, engine=engine, provider_choice=provider,
                       speaker_mode=speaker_mode, state_root=out.parent,
                       request_id=attempt, log=log)
    write_json_atomic(out, env)
    return env['backend']
