"""videokit.asr.words —— 字级 ASR 结果的读取、规范化与对齐"""
from __future__ import annotations

import difflib
import json
import re
from dataclasses import dataclass, field
from itertools import groupby
from pathlib import Path

from .cn2an import normalize_with_offsets
from .pinyin import analyze, norm


class AsrError(RuntimeError):
    pass


@dataclass(frozen=True)
class Word:
    text: str
    start: float
    end: float


@dataclass
class WordStream:
    """一个 shot 的字级 ASR 流（规范化到单字粒度）。"""
    shot: str
    words: list[Word]
    raw_text: str | None = None  # 核对使用原文，字级定位仍用去标点流。

    @property
    def text(self) -> str:
        return ''.join(w.text for w in self.words)

    @property
    def comparison_text(self) -> str:
        return self.raw_text if self.raw_text is not None else self.text

    def __len__(self) -> int:
        return len(self.words)

    @classmethod
    def from_asr(cls, shot: str, segments: list[dict]) -> 'WordStream':
        """ASR segments（qwen 兼容信封格式）→ 单字流。

        segment 可能是多字符（'AI'、'2.0'）；按字符均分时间保证单字可寻址。
        """
        ws: list[Word] = []
        for seg in segments:
            t = norm(seg.get('text', ''))
            if not t:
                continue
            a, b = float(seg['start']), float(seg['end'])
            if len(t) == 1:
                ws.append(Word(t, a, b))
            else:
                # 多字符：英文/数字块按字符均分（保持单调）
                step = (b - a) / len(t)
                for i, ch in enumerate(t):
                    ws.append(Word(ch, a + i * step, a + (i + 1) * step))
        return cls(shot=shot, words=ws, raw_text=''.join(seg.get('text', '') for seg in segments))

    def apply_lut(self, pairs: list[tuple[str, str]]) -> 'WordStream':
        """同音回写：把 ASR 串里的 old 替换成 new，时间戳按 difflib 分摊"""
        ch = [w.text for w in self.words]
        tm = [(w.start, w.end) for w in self.words]
        raw = self.comparison_text
        for old, new in pairs:
            o, n = norm(old), norm(new)
            if not o or not n:
                continue
            s = ''.join(ch).find(o)
            values = normalize_with_offsets(old)[0] + normalize_with_offsets(new)[0]
            found = None
            if any(c.isdigit() for c in values):
                # 同音量词也须完整回写，不能替换 199元 或 三十三只 的末尾。
                _, mapping = normalize_with_offsets(raw)
                boundaries = {edge for span, _ in groupby(mapping) for edge in span}
                found = next((match.span() for match in re.finditer(re.escape(old), raw)
                              if match.start() in boundaries and match.end() in boundaries), None)
                s = len(norm(raw[:found[0]])) if found else -1
            if s < 0:
                continue
            positions = [i for i, char in enumerate(raw) for _ in norm(char)]
            raw_start, raw_end = found if found else (positions[s], positions[s + len(o) - 1] + 1)
            stamps: list[tuple[float, float]] = []
            for tag, a, b, c, d in difflib.SequenceMatcher(None, o, n, autojunk=False).get_opcodes():
                if tag == 'equal':
                    stamps += [tm[s + a + k] for k in range(b - a)]
                elif tag == 'replace':
                    span = max(1, d - c)
                    stamps += [tm[s + a + min(b - a - 1, (b - a) * k // span)] for k in range(d - c)]
                elif tag == 'insert':
                    stamps += [stamps[-1] if stamps else tm[s]] * (d - c)
                # delete: 不产生新字
            if len(stamps) != len(n):
                raise AsrError(f'镜头 {self.shot} 的同音替换「{old}」→「{new}」无法分配逐字时间'
                               f'（算出 {len(stamps)} 个，应为 {len(n)} 个）→ 这是工具内部问题，请把此报错转给开发排查')
            ch = ch[:s] + list(n) + ch[s + len(o):]
            tm = tm[:s] + stamps + tm[s + len(o):]
            raw = raw[:raw_start] + new + raw[raw_end:]
        return WordStream(self.shot, [Word(c, a, b) for c, (a, b) in zip(ch, tm)], raw_text=raw)


@dataclass
class Alignment:
    """文案字 → ASR 字 的索引映射。"""
    shot: str
    script: str                      # 规范化后的文案
    stream: WordStream
    index: dict[int, int] = field(default_factory=dict)   # 文案字位 → ASR 字位
    unmatched: list[tuple[int, int, str]] = field(default_factory=list)

    def time_of_char(self, i: int) -> tuple[float, float]:
        """文案第 i 个字的源片时间（起, 止）。"""
        if not self.stream.words:
            return (0.0, 0.0)
        j = self.index.get(i)
        if j is None:
            # 缺失：取最近的已对齐字（单调兜底）
            keys = sorted(self.index)
            if not keys:
                return (0.0, 0.0)
            k = min(keys, key=lambda k: abs(k - i))
            j = self.index[k]
        j = min(max(0, j), len(self.stream.words) - 1)
        w = self.stream.words[j]
        return (w.start, w.end)

    def find_word(self, text: str, occurrence: int = 1) -> tuple[float, float]:
        """在文案里找第 occurrence 次出现的 text，返回其源片时间窗"""
        t = norm(text)
        if not t:
            raise AsrError(f'镜头 {self.shot} 的特效锚点 word() 没写词 → 填上文案里的一个词')
        pos, hit = -1, 0
        while hit < occurrence:
            pos = self.script.find(t, pos + 1)
            if pos < 0:
                raise AsrError(
                    f'镜头 {self.shot} 的文案里找不到第 {occurrence} 次出现的锚点词「{text}」'
                    f'（文案：{self.script[:60]}…）→ 改成文案里确实出现的词，或调小出现次数')
            hit += 1
        a, _ = self.time_of_char(pos)
        _, b = self.time_of_char(pos + len(t) - 1)
        return (a, max(b, a + 0.05))

    @property
    def first_time(self) -> float:
        return self.stream.words[0].start if self.stream.words else 0.0

    @property
    def last_time(self) -> float:
        return self.stream.words[-1].end if self.stream.words else 0.0


def align(shot: str, script_text: str, stream: WordStream, *, max_insert: int = 24) -> Alignment:
    """把文案对齐到 ASR 字流"""
    target, asr = norm(script_text), stream.text
    al = Alignment(shot=shot, script=target, stream=stream)
    for tag, a, b, c, d in difflib.SequenceMatcher(None, target, asr, autojunk=False).get_opcodes():
        if tag == 'equal':
            for i, j in zip(range(a, b), range(c, d)):
                al.index[i] = j
        elif tag == 'replace':
            if b - a == d - c:
                for i, j in zip(range(a, b), range(c, d)):
                    al.index[i] = j
            elif b - a <= 8 and d - c <= max(14, b - a + 8):
                span = max(1, b - a)
                for i in range(a, b):
                    al.index[i] = min(d - 1, c + (d - c) * (i - a + 1) // (span + 1))
                al.unmatched.append((a, b, f'{target[a:b]}≠{asr[c:d]}'))
            else:
                raise AsrError(
                    f'镜头 {shot} 实际说的话和文案有一大段对不上：文案是「{target[a:b]}」，'
                    f'语音识别听到的是「{asr[c:d]}」。这不是同音字的小偏差，字幕和特效无法对齐'
                    f' → 下一步：用手术剪（surgical_cuts）剪掉说错的部分，或改说法后重新生成这个镜头')
        elif tag == 'insert':
            ins = asr[c:d]
            if len(ins) > max_insert and ins not in asr[max(0, c - 2 * len(ins)):c]:
                raise AsrError(f'镜头 {shot} 的语音识别比文案多出 {len(ins)} 个字（疑似人物重复说话或说了文案外的内容）：'
                               f'「{ins[:40]}」→ 用手术剪（surgical_cuts）剪掉多出的部分，或重新生成这个镜头')
        elif tag == 'delete':
            for i in range(a, b):
                al.index[i] = min(c, max(0, len(asr) - 1))
            al.unmatched.append((a, b, f'漏读 {target[a:b]}'))
    return al


# ══════════════════════════════════════════════════════════════════════════
def load_asr_json(path: str | Path) -> list[dict]:
    """读 ASR 输出（list 或 dict 两种形状都吃）。"""
    d = json.loads(Path(path).read_text(encoding='utf-8'))
    if isinstance(d, list):
        d = d[0]
    segs = d.get('segments') or []
    if not segs:
        raise AsrError(f'语音识别结果里没有逐字时间戳：{path} → 删除该文件后用 vk asr 重新识别')
    return segs


def asr_plain_text(path: str | Path) -> str:
    """ASR 结果里的整段文本（list 或 dict 形状都吃）；只取文字，不要求逐字时间戳。"""
    d = json.loads(Path(path).read_text(encoding='utf-8'))
    if isinstance(d, list):
        d = d[0] if d else {}
    text = d.get('text') if isinstance(d, dict) else None
    if isinstance(text, str) and text.strip():
        return text.strip()
    sentences = d.get('sentences') if isinstance(d, dict) else None
    parts = [s.get('text') for s in sentences or [] if isinstance(s, dict)]
    return ''.join(t for t in parts if isinstance(t, str)).strip()


def _cache_identity(media: str | Path, engine: str | None) -> dict:
    from . import provider
    from ..render.cache import source_key
    source = source_key(media)
    selected = provider()
    identity = {'version': 2, 'source': {'sha256': source['sha256'], 'size': source['size']},
                'transport': 'direct', 'provider': selected}
    if selected == 'tokenhub':
        from .tokenhub import MODEL
        identity['engine'] = engine
        identity['model'] = MODEL
    else:
        from .tencent import engine_default
        identity['engine'] = engine or engine_default()
        from ..providers import byo, config
        if selected in byo.asr_names():
            adapter = byo.asr_adapter(selected)
            identity['transport'] = 'byo'
            identity['model'] = selected
            identity['endpoint'] = config.base_url(adapter.CHANNEL['name'], required=False)
    return identity


def cache_is_current(media: str | Path, cache: str | Path, *, engine: str | None = None) -> bool:
    """识别身份只跟原始音频来源走，不跟画幅、剪辑规划或渲染派生文件走。"""
    source, cache = Path(media), Path(cache)
    if not cache.is_file():
        return False
    try:
        data = json.loads(cache.read_text(encoding='utf-8'))
        entry = data[0] if isinstance(data, list) and data else data
        identity = entry.get('_vk_asr_source') if isinstance(entry, dict) else None
        if identity is not None:
            return identity == _cache_identity(source, engine)
        # 未标记的手工/旧识别结果只与原始素材比较；采用后补上来源身份。
        stat = source.stat()
        return cache.stat().st_mtime_ns >= max(stat.st_mtime_ns, stat.st_ctime_ns)
    except (OSError, ValueError, TypeError):
        return False


def write_asr_cache(media: str | Path, cache: str | Path, data, *, engine: str | None = None) -> None:
    from .tencent import write_json_atomic
    identity = _cache_identity(media, engine)
    entry = data[0] if isinstance(data, list) and data else data
    if isinstance(entry, dict):
        entry = {**entry, '_vk_asr_source': identity}
        data = [entry, *data[1:]] if isinstance(data, list) else entry
    cache = Path(cache)
    try:
        if json.loads(cache.read_text(encoding='utf-8')) == data:
            return
    except (OSError, ValueError):
        pass
    write_json_atomic(cache, data)


def transcribe(media: str | Path, *, cache: str | Path | None = None,
               engine: str | None = None) -> list[dict]:
    """转写带时间戳的文本（幂等），服务由 VK_ASR_PROVIDER 选择。"""
    if cache and cache_is_current(media, cache, engine=engine):
        segments = load_asr_json(cache)
        data = json.loads(Path(cache).read_text(encoding='utf-8'))
        entry = data[0] if isinstance(data, list) and data else data
        if isinstance(entry, dict) and '_vk_asr_source' not in entry:
            try:
                write_asr_cache(media, cache, data, engine=engine)
            except OSError:
                pass  # 只读的手工结果仍可复用，不要求改写用户输入。
        return segments
    from . import asr_segments, tencent
    identity = _cache_identity(media, engine)
    try:
        env = asr_segments(media, engine=engine, state_root=Path(cache).parent if cache else None)
    except tencent.NoAudioError as e:                    # 图片/静音片段：不归咎服务，不劝重试
        raise AsrError(str(e)) from e
    except Exception as e:                               # noqa: BLE001
        raise AsrError(f'语音识别失败：{e} → 稍后重试；反复失败请联系管理员检查语音识别服务') from e
    if _cache_identity(media, engine) != identity:
        raise AsrError('原片在语音识别期间被修改，未保存该次结果；请等待原片稳定后重新识别。')
    if cache:
        write_asr_cache(media, cache, env, engine=engine)
    return env['segments']


def homophone_report(shot: str, script_text: str, stream: WordStream, *, near_writeback: bool = False):
    """便捷：对一个 shot 做拼音同音判定（需求 7 与字幕回写的接缝）。"""
    return analyze(shot, script_text, stream.comparison_text, near_writeback=near_writeback)


__all__ = ['Word', 'WordStream', 'Alignment', 'align', 'load_asr_json', 'transcribe', 'asr_plain_text',
           'homophone_report', 'AsrError', 'cache_is_current', 'write_asr_cache']
