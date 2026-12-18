"""videokit.gen.tts —— 配音后端（预置音色）

* `minimax`（默认）：TokenHub MiniMax 语音合成，`voice_type` 填 MiniMax voice_id
  （如 `male-qn-qingse`、`female-shaonv`），只需 `TOKENHUB_API_KEY_PERSONAL`。
* `volcano`（BYO）：火山引擎语音合成，`voice_type` 填火山音色（如 `BV701_streaming`），
  需要 `VOLC_TTS_APPID` / `VOLC_TTS_TOKEN`（可选 `VOLC_TTS_CLUSTER`，默认 volcano_tts）。

画布 `Voice(engine=...)` 省略时用 `VK_TTS_ENGINE`，再缺省为 minimax。
"""
from __future__ import annotations

import base64
import hashlib
import os
import json
import re
import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .. import media
from ..model import Voice, VoiceBeat
from ..parallel import pmap, workers

SR = 24000
ENGINES = ('minimax', 'volcano')


class TtsError(RuntimeError):
    pass


class TtsVerificationError(TtsError):
    pass


def default_engine() -> str:
    engine = (os.environ.get('VK_TTS_ENGINE') or 'minimax').strip().lower()
    return engine if engine in ENGINES else 'minimax'


@dataclass
class TtsTake:
    """一句合成结果（时长是**实测**的）。"""
    line_id: str
    file: str
    seconds: float
    engine: str
    voice_key: str
    seed: int = 0
    cps: float = 0.0                  # 实测语速（字/秒）—— 偏快偏慢的唯一客观指标
    f0: float = 0.0                   # 基频中位数（音高漂移检测；用它发现 238Hz 偏高）
    asr_text: str = ''                # 回读文本（逐字验字用）
    meta: dict = field(default_factory=dict)


def _refresh_tag() -> str:
    """按需强制重合成：设了 VK_TTS_REFRESH 就让它进回执指纹，不设时指纹完全不变。"""
    return os.environ.get('VK_TTS_REFRESH', '')


# ══════════════════════════════════════════════════════════════════════
class VolcanoTTS:
    """火山引擎语音合成（BYO：VOLC_TTS_APPID / VOLC_TTS_TOKEN）。"""
    name = 'volcano'

    def __init__(self, *, repo_root=None, log=print):
        self.repo_root, self.log = repo_root, log

    def synth(self, text: str, voice: Voice, out: Path) -> Path:
        from ..providers import config, http
        from .receipts import perform
        out = Path(out)
        try:
            appid, token = config.require('volcano_tts')
        except config.ProviderConfigError as error:
            raise TtsError(str(error)) from error
        cluster = os.environ.get('VOLC_TTS_CLUSTER') or 'volcano_tts'
        payload = {'app': {'cluster': cluster},
                   'user': {'uid': 'videokit'},
                   'audio': {'voice_type': voice.voice_type, 'encoding': 'mp3', 'speed_ratio': voice.speed},
                   'request': {'text': text, 'text_type': 'plain', 'operation': 'query'}}
        if _refresh_tag():
            payload['refresh'] = _refresh_tag()

        def submit():
            request = {k: v for k, v in payload.items() if k != 'refresh'}
            request = dict(request, app=dict(request['app'], appid=appid, token=token),
                           request=dict(request['request'], reqid=uuid.uuid4().hex))
            with http.Session() as session:
                result = session.post(config.base_url('volcano_tts').rstrip('/') + '/api/v1/tts',
                                      json=request, timeout=90,
                                      headers={'Authorization': f'Bearer;{token}'})
            if result.status_code >= 400:
                raise TtsError(f'火山 TTS {result.status_code}: {result.text[:300]}')
            value = result.json()
            if value.get('code') != 3000:
                raise TtsError(f'火山 TTS 拒绝请求：{value.get("code")} {value.get("message", "")}')
            return base64.b64decode(value['data'])

        content = perform('tts:' + str(out.resolve()), payload, submit, root=self.repo_root)
        out.parent.mkdir(parents=True, exist_ok=True)
        mp3 = out.with_suffix('.raw.mp3')
        mp3.write_bytes(content)
        media.ff(['-i', str(mp3), '-ar', str(SR), '-ac', '1', str(out)])
        mp3.unlink(missing_ok=True)
        return out


def reference_stamp(repo_root, voice: Voice) -> str:
    """预置音色没有外部参考文件，指纹为空（保留接口：台账兼容）。"""
    return ''


class TtsEngine:
    """统一门面：按 voice.engine 选后端，再变速 + 响度均衡 + 实测回读。"""

    def __init__(self, *, repo_root: str | Path, work: str | Path,
                 line_eq_dbfs: float = -5.5, limiter: float = 0.63,
                 log: Callable = print):
        self.repo_root = Path(repo_root)
        self.work = Path(work)
        self.log = log
        self.eq_dbfs = line_eq_dbfs
        self.limiter = limiter
        from ..providers.tokenhub import TokenHubTTS
        self._backends = {'volcano': VolcanoTTS(repo_root=self.repo_root, log=log),
                          'minimax': TokenHubTTS(repo_root=self.repo_root, log=log)}

    def ref_stamp(self, voice: Voice) -> str:
        return reference_stamp(self.repo_root, voice)

    @staticmethod
    def fingerprint(line: VoiceBeat, voice: Voice, *, line_eq_dbfs: float,
                    limiter: float, ref_stamp: str = '') -> str:
        """仅影响声音的输入参与缓存；字幕高亮与排轴留白不触发重合成。"""
        payload = {'text': line.text, 'engine': voice.engine, 'voice_type': voice.voice_type,
                   'speed': voice.speed, 'atempo': voice.atempo,
                   'line_eq_dbfs': line_eq_dbfs, 'limiter': limiter,
                   'ref_stamp': ref_stamp}
        return hashlib.sha256(json.dumps(payload, sort_keys=True,
                                         ensure_ascii=False).encode()).hexdigest()

    def backend(self, voice: Voice):
        engine = voice.engine or default_engine()
        if engine not in self._backends:
            raise TtsError(f'配音引擎只支持 {" / ".join(ENGINES)}，实际：{engine!r}')
        return self._backends[engine]

    def synth_line(self, line: VoiceBeat, voice: Voice, out: Path, *,
                   verify: bool = True, trim: bool = True,
                   asr_cache: Path | None = None, lang: str | None = None) -> TtsTake:
        """合成一句 → 变速 → 去首尾静音 → 均衡 → 实测 → 可选 ASR 回读

        asr_cache 给了就把回读结果落成字级时间戳（compile 阶段直接复用同一份），
        同一段配音不会在 tts 和 compile 里各识别一遍。
        """
        raw = out.with_suffix('.raw.wav')
        backend = self.backend(voice)
        backend.synth(line.text, voice, raw)
        cur = raw
        if abs(voice.atempo - 1.0) > 1e-3:
            sped = out.with_suffix('.tempo.wav')
            media.ff(['-i', str(cur), '-af', f'atempo={voice.atempo:.4f}',
                      '-ar', str(SR), '-ac', '1', str(sped)])
            cur = sped
        if trim:
            cut = out.with_suffix('.trim.wav')
            if self._trim_silence(cur, cut):
                cur = cut
        self._normalize(cur, out)
        for t in (raw, out.with_suffix('.tempo.wav'), out.with_suffix('.trim.wav')):
            if t != out:
                t.unlink(missing_ok=True)

        sec = media.probe(out).duration
        n = len(re.sub(r'[^\u4e00-\u9fffa-zA-Z0-9]', '', line.text))
        take = TtsTake(line_id=line.id, file=str(out), seconds=round(sec, 3),
                       engine=voice.engine, voice_key=voice.key, seed=voice.seed,
                       cps=round(n / sec, 2) if sec > 0 else 0.0,
                       f0=self._f0(out),
                       meta={'atempo': voice.atempo, 'speed': voice.speed, 'chars': n})
        if verify:
            take.asr_text = self._asr_text(out, cache=asr_cache, lang=lang)
        return take

    def _trim_silence(self, src: Path, dst: Path, *, thresh: float = 0.012,
                      keep: float = 0.06) -> bool:
        """去掉首尾静音，两端各留 keep 秒（人声起落不要被切秃）。"""
        try:
            import numpy as np
            x = media.decode_f32(src, sr=SR, channels=1).reshape(-1)
            if x.size == 0:
                return False
            loud = np.abs(x) > thresh
            if not loud.any():
                return False
            k = int(keep * SR)
            a = max(0, int(np.argmax(loud)) - k)
            b = min(len(x), len(x) - int(np.argmax(loud[::-1])) + k)
            if b - a < int(0.1 * SR) or (a == 0 and b == len(x)):
                return False
            media.write_wav(dst, x[a:b].reshape(-1, 1), sr=SR)
            return True
        except ImportError:
            return False

    # ── 响度均衡（eq_line：抹平引擎间电平差 + 首尾淡入淡出防叠峰）──
    def _normalize(self, src: Path, dst: Path) -> None:
        target = 10 ** (self.eq_dbfs / 20)
        try:
            import numpy as np
            data = media.decode_f32(src, sr=SR, channels=1).reshape(-1)
            voiced = data[np.abs(data) > 0.02]
            if len(voiced):
                rms = float(np.sqrt(np.mean(voiced ** 2)))
                if rms > 1e-6:
                    data = data * (target / rms)
            fi, fo = int(0.040 * SR), int(0.120 * SR)
            if len(data) > fi + fo:
                data[:fi] *= np.linspace(0, 1, fi)
                data[-fo:] *= np.linspace(1, 0, fo)
            pk = float(np.max(np.abs(data))) if len(data) else 0.0
            if pk > 0.98:
                data = data * (0.98 / pk)
            tmp = dst.with_suffix('.eq.wav')
            media.write_wav(tmp, data.reshape(-1, 1), sr=SR)
            # alimiter 压爆破音（lookahead），给整体响度留头寸
            media.ff(['-i', str(tmp),
                      '-af', f'alimiter=limit={self.limiter}:level=0:attack=1:release=100',
                      '-ar', str(SR), '-ac', '1', str(dst)])
            tmp.unlink(missing_ok=True)
        except ImportError:
            media.ff(['-i', str(src), '-af',
                      f'alimiter=limit={self.limiter}:level=0:attack=1:release=100',
                      '-ar', str(SR), '-ac', '1', str(dst)])

    def _f0(self, p: Path) -> float:
        """基频中位数（音高漂移检测）。无 numpy/scipy 就返回 0。"""
        try:
            import numpy as np
            x = media.decode_f32(p, sr=16000, channels=1).reshape(-1)
            if len(x) < 4096:
                return 0.0
            vals = []
            for i in range(0, len(x) - 2048, 2048):
                w = x[i:i + 2048]
                if float(np.sqrt(np.mean(w ** 2))) < 0.02:
                    continue
                c = np.correlate(w, w, 'full')[2047:]
                lo, hi = 16000 // 400, 16000 // 70     # 70-400Hz
                if hi >= len(c):
                    continue
                k = int(np.argmax(c[lo:hi])) + lo
                if c[k] > 0:
                    vals.append(16000 / k)
            return round(float(np.median(vals)), 1) if vals else 0.0
        except Exception:                                  # noqa: BLE001
            return 0.0

    def _asr_text(self, p: Path, *, cache: Path | None = None, lang: str | None = None) -> str:
        """回读全文（best-effort：没配置 ASR 就跳过，返回空串）。
        与 compile 走同一入口和缓存，提交/渲染阶段命中缓存不再重识别。
        """
        try:
            from ..asr.words import WordStream, transcribe
            from ..model import asr_engine
            segs = transcribe(p, cache=cache, engine=asr_engine(lang or 'zh'))
            return WordStream.from_asr('probe', segs).text
        except Exception:                                  # noqa: BLE001
            return ''

    # ── 长 take 切段（短句逐段合成偏快偏高 → 连起来讲再切）──
    def split_long(self, long_wav: Path, lines: list[VoiceBeat], asr: dict,
                   out_dir: Path) -> list[TtsTake]:
        """按字级 ASR 在**相邻句自然气口中点**切开长 take"""
        from ..asr.words import WordStream
        st = WordStream.from_asr('long', asr)
        chars = [w for w in st.words]
        out: list[TtsTake] = []
        cursor = 0
        bounds: list[tuple[float, float]] = []
        for ln in lines:
            body = re.sub(r'[^\u4e00-\u9fffa-zA-Z0-9]', '', ln.text)
            if not body:
                bounds.append((0.0, 0.0))
                continue
            # 在 cursor 之后找这句的字序列
            start_i = cursor
            for i in range(cursor, len(chars)):
                if chars[i].text == body[0]:
                    start_i = i
                    break
            end_i = min(len(chars) - 1, start_i + len(body) - 1)
            bounds.append((chars[start_i].start, chars[end_i].end))
            cursor = end_i + 1
        total = media.probe(long_wav).duration
        for i, (ln, (a, b)) in enumerate(zip(lines, bounds)):
            lo = 0.0 if i == 0 else (bounds[i - 1][1] + a) / 2      # 气口中点
            hi = total if i == len(lines) - 1 else (b + bounds[i + 1][0]) / 2
            dst = out_dir / f'{ln.id}.wav'
            dst.parent.mkdir(parents=True, exist_ok=True)
            media.ff(['-i', str(long_wav), '-ss', f'{max(0.0, lo):.4f}',
                      '-to', f'{min(total, hi):.4f}', '-ar', str(SR), '-ac', '1', str(dst)])
            sec = media.probe(dst).duration
            n = len(re.sub(r'[^\u4e00-\u9fffa-zA-Z0-9]', '', ln.text))
            out.append(TtsTake(line_id=ln.id, file=str(dst), seconds=round(sec, 3),
                               engine='volcano', voice_key='long',
                               cps=round(n / sec, 2) if sec else 0.0, f0=self._f0(dst),
                               meta={'from_long': str(long_wav), 'cut': [lo, hi]}))
        return out


# ══════════════════════════════════════════════════════════════════════
# 配音台账：tts 段的成片音轨、tts_ref 段的参考音都从这里取（时长是真源）
def takes_file(work) -> Path:
    return Path(work) / 'tts' / 'takes.json'


def load_takes(project, work, *, repo_root: Path) -> dict:
    """读回配音实测台账；台词/音色/逐句响度变了、或文件被删掉的句子自动丢弃。"""
    f = takes_file(work)
    if not f.exists():
        return {}
    d = json.loads(f.read_text(encoding='utf-8'))
    current = {ln.id: ln for ln in project.tts_beats()}
    out = {}
    for k, v in d.items():
        ln = current.get(k)
        if ln is None or not Path(v['file']).is_file():
            continue
        fp = v.get('meta', {}).get('fingerprint')
        if fp and fp != TtsEngine.fingerprint(
                ln, project.voice_of(ln.speaker), line_eq_dbfs=project.tts.line_eq_dbfs,
                limiter=project.tts.limiter,
                ref_stamp=reference_stamp(repo_root, project.voice_of(ln.speaker))):
            continue
        out[k] = TtsTake(**v)
    return out


def save_takes(takes: dict, work) -> None:
    from dataclasses import asdict
    f = takes_file(work)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({k: asdict(v) for k, v in takes.items()},
                            ensure_ascii=False, indent=1), encoding='utf-8')


def ensure_takes(project, work, *, repo_root: Path, asr_dir: Path | None = None,
                 only: set[str] | None = None, force: bool = False, verify: bool = True,
                 verbose: bool = False, log: Callable = print) -> tuple[dict, list[str]]:
    """把缺的/过期的配音补齐：tts_ref 段要拿它当参考音，tts 段整条音轨就是它。

    幂等：台词、音色、逐句响度、参考音色都没变就复用已有文件，一句都不重合成。
    返回 (takes, 本次新合成的 line id 列表)。
    """
    lines = project.tts_beats()
    if not lines:
        return {}, []
    eng = TtsEngine(repo_root=repo_root, work=work, line_eq_dbfs=project.tts.line_eq_dbfs,
                    limiter=project.tts.limiter)
    out_dir = Path(work) / 'tts'
    takes = load_takes(project, work, repo_root=repo_root)
    todo: list[VoiceBeat] = []
    for ln in lines:
        if only and ln.id not in only and ln.shot not in only:
            continue
        voice = project.voice_of(ln.speaker)
        fingerprint = eng.fingerprint(ln, voice, line_eq_dbfs=project.tts.line_eq_dbfs,
                                      ref_stamp=eng.ref_stamp(voice),
                                      limiter=project.tts.limiter)
        old = takes.get(ln.id)
        if (out_dir / f'{ln.id}.wav').exists() and old is not None and not force \
                and old.meta.get('fingerprint') == fingerprint:
            if verbose:
                log(f'  台词 {ln.id} 的内容和音色未变，复用已有配音')
            continue
        todo.append(ln)
    if not todo:
        return takes, []
    done: list[str] = []
    lock = threading.Lock()

    def one(ln: VoiceBeat) -> None:
        """合成一句（各句互不相干，并发跑；结果直接落进共享台账）"""
        dst = out_dir / f'{ln.id}.wav'
        voice = project.voice_of(ln.speaker)
        fingerprint = eng.fingerprint(ln, voice, line_eq_dbfs=project.tts.line_eq_dbfs,
                                      ref_stamp=eng.ref_stamp(voice),
                                      limiter=project.tts.limiter)
        # 声音要变：先作废旧的字级识别与对口型参考（不然后面的字幕/参考音还是旧那条）；
        # 回读会把新的字级识别写回同一个缓存文件，渲染直接用，不再识别第二遍
        if asr_dir is not None:
            (Path(asr_dir) / f'{ln.id}.tts.asr.json').unlink(missing_ok=True)
        if ln.shot:
            (out_dir / f'{ln.shot}.ref.wav').unlink(missing_ok=True)
        t = eng.synth_line(ln, voice, dst, verify=verify,
                           asr_cache=(Path(asr_dir) / f'{ln.id}.tts.asr.json') if asr_dir else None,
                           lang=project.lang)
        t.meta['fingerprint'] = fingerprint
        with lock:                       # 台账逐句落盘：中途被打断也不丢已合成的句子
            takes[ln.id] = t
            save_takes(takes, work)
            done.append(ln.id)
            log(f'  台词 {ln.id}：{t.seconds:.1f} 秒，{t.cps:.1f} 字/秒，音高 {t.f0:.0f}Hz'
                + ('，回听一致' if t.asr_text and _plain(t.asr_text) == _plain(ln.text)
                   else f'，回听不一致：听成「{t.asr_text}」' if t.asr_text else ''))

    width = min(len(todo), workers())
    if width > 1:
        log(f'[tts] {len(todo)} 句配音分 {width} 路并行合成')
    pmap(one, todo, width=width)
    finished = set(done)
    made = [ln.id for ln in todo if ln.id in finished]
    if made:
        save_takes(takes, work)
        log(f'[tts] 新合成 {len(made)} 句配音')
    return takes, made


def _plain(t: str) -> str:
    return re.sub(r'[^\u4e00-\u9fffa-zA-Z0-9]', '', t or '')


__all__ = ['TtsEngine', 'TtsTake', 'VolcanoTTS', 'TtsError', 'default_engine',
           'takes_file', 'load_takes', 'save_takes', 'ensure_takes']
