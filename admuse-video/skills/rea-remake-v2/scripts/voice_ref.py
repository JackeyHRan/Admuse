"""参考音色：从原片切一段人声给 qwen3 复刻，逐字稿一律交给工具对切出来的音频识别。

为什么要有这条命令：qwen3 复刻吃「参考人声 + 它说的话」两份输入。手工切音频、再手抄
原片整句当逐字稿时，一旦窗口比那句短（或切掉了尾巴），模型会把逐字稿里多出来、但参考
音频没念到的字当成没说完的话，**每句合成结果开头都把它补一遍**（复刻里常见的句首重复就是这样来的）。逐字稿唯一的真源只能是切出来的这段音频本身，所以这里只产出
wav，不产出 txt，还会清掉同目录遗留的手写 txt。

窗口起止吸附到原片词边界，不切半个字；不足最短时长时向两侧按整词扩。切完两端各补
0.2 秒静音：硬切到词头的参考音频会让模型在**每句合成的开头先吐一段启动噪声**（呼一口、咂一
下嘴那种），在参考音频前面有自然静音时就不会。

用法（工作区根执行）：
    python3 "$SKILL_DIR/scripts/voice_ref.py" cut \
        --source ${JOB_DIR}/rea/platform/<hash>/original.wav \
        --window 10.9 12.6 \
        --out ${JOB_DIR}/assets/voice/NARR_ref.wav
有这个人的人声分离轨就 --source 分离轨；--asr 默认找 <source>.asr.json，找不到现场识别一次。
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

MIN_SECONDS = 1.2
PAUSE = 0.08          # 词间静音 ≥ 这个值当作停顿，参考音频在停顿处起止才不截断句子
MAX_EXTEND = 0.5      # 为了对齐停顿，两端各自最多多切这么长
PAD = 0.2             # 参考音频两端各留的静音：不留就会被模型学成每句开头的启动噪声
SR = 24000
REF_SCRIPT_SUFFIX = '.txt'


def words_of(doc) -> list[tuple[float, float, str]]:
    """ASR 的逐词时间轴 → [(start, end, text)]，丢掉空词、按时间排序。"""
    segs = doc.get('segments') or []
    if not segs:
        raise ValueError('ASR 结果里没有逐词时间轴（segments），换一份带词时间的识别结果')
    words = [(float(s['start']), float(s['end']), str(s.get('text') or '').strip())
             for s in segs if str(s.get('text') or '').strip()]
    if not words:
        raise ValueError('ASR 结果里没有可用的人声，换一句有人说话的原片台词')
    return sorted(words)


def snap(window, words, min_seconds: float = MIN_SECONDS,
         pause: float = PAUSE, max_extend: float = MAX_EXTEND) -> tuple[float, float]:
    """把窗口两端吸附到词边界，再向外对齐到最近的停顿（不切半个字、不截断半句话）。"""
    start, end = float(window[0]), float(window[1])
    if end <= start:
        raise ValueError(f'参考窗口 {window} 起止反了')
    covered = [i for i, (a, b, _t) in enumerate(words) if b > start and a < end]
    if not covered:
        raise ValueError(f'参考窗口 {window} 里没有人声；换一句这个人实际在说的话')
    lo, hi = covered[0], covered[-1]
    eps = 1e-6

    def gap(a, b):            # b 词首 − a 词尾
        return round(words[b][0] - words[a][1], 6)

    while lo > 0 and gap(lo - 1, lo) < pause - eps and words[lo - 1][0] >= start - max_extend:
        lo -= 1
    while hi + 1 < len(words) and gap(hi, hi + 1) < pause - eps and words[hi + 1][1] <= end + max_extend:
        hi += 1
    while words[hi][1] - words[lo][0] < min_seconds:
        grew = False
        if hi + 1 < len(words):
            hi += 1
            grew = True
        if words[hi][1] - words[lo][0] < min_seconds and lo > 0:
            lo -= 1
            grew = True
        if not grew:
            break
    return words[lo][0], words[hi][1]


def words_in(window, words) -> str:
    start, end = window
    return ''.join(t for a, b, t in words if b > start and a < end)


def asr_doc(source: Path) -> dict:
    side = source.with_name(source.name + '.asr.json')
    if side.is_file():
        return json.loads(side.read_text(encoding='utf-8'))
    audio = source
    tmp = None
    if source.suffix.lower() not in ('.wav', '.mp3', '.m4a', '.flac'):
        tmp = Path(tempfile.mkdtemp()) / 'source.wav'
        subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(source), '-vn', '-ac', '1',
                        '-ar', str(SR), str(tmp)], check=True)
        audio = tmp
    r = subprocess.run(['vk', 'asr', str(audio)], capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f'[voice_ref] 识别原片人声失败：{r.stderr.strip() or r.stdout.strip()}')
    out = audio.with_name(audio.name + '.asr.json')
    if not out.is_file():
        raise SystemExit(f'[voice_ref] 识别没有落出逐词时间轴：{out}')
    return json.loads(out.read_text(encoding='utf-8'))


def cut(source: Path, start: float, end: float, out: Path, pad: float = PAD) -> None:
    """按词边界取段，两端补静音。硬切的参考音频会让合成结果每句开头先冒一段噪声。"""
    out.parent.mkdir(parents=True, exist_ok=True)
    ms = int(round(pad * 1000))
    total = end - start + 2 * pad
    cmd = ['ffmpeg', '-v', 'error', '-y', '-ss', f'{start:.3f}', '-to', f'{end:.3f}',
           '-i', str(source), '-vn', '-ac', '1', '-ar', str(SR)]
    if ms > 0:
        cmd += ['-af', f'adelay={ms}:all=1,apad=pad_dur={pad:.3f}', '-t', f'{total:.3f}']
    cmd.append(str(out))
    subprocess.run(cmd, check=True)
    side = out.with_suffix(REF_SCRIPT_SUFFIX)
    if side.is_file():                      # 手写逐字稿一律作废，让工具对这段音频重新识别
        side.unlink()


def norm(text: str) -> str:
    return re.sub(r'[^\u4e00-\u9fffA-Za-z0-9]', '', text or '').lower()


def spoken(audio: Path) -> str:
    """一段音频实际说了什么（已有 asr 侧车就复用，没有就识别一次）。"""
    side = audio.with_name(audio.name + '.asr.json')
    if side.is_file():
        doc = json.loads(side.read_text(encoding='utf-8'))
        if doc.get('text'):
            return doc['text']
    r = subprocess.run(['vk', 'asr', str(audio)], capture_output=True, text=True)
    if r.returncode != 0:
        return ''
    return next((l.split('文本：', 1)[1].strip() for l in r.stdout.splitlines() if '文本：' in l), '')


def audit(jobs) -> int:
    """扫已有工单：手写逐字稿与参考音频实际内容不一致的，列出来给修。"""
    bad = 0
    for job in jobs:
        voice_dir = Path(job) / 'assets' / 'voice'
        if not voice_dir.is_dir():
            continue
        for wav in sorted(voice_dir.glob('*.wav')):
            side = wav.with_suffix(REF_SCRIPT_SUFFIX)
            if not side.is_file():
                continue                    # 没手写逐字稿 = 工具自己识别，没问题
            said, wrote = norm(spoken(wav)), norm(side.read_text(encoding='utf-8'))
            if not said or said == wrote:
                continue
            bad += 1
            extra = wrote[len(said):] if wrote.startswith(said) else ''
            note = (f'参考音频没有「{extra}」，合成会把它们补到每句开头' if extra
                    else '逐字稿与参考音频说的不一致')
            print(f'[voice_ref] {job} {wav.name}：{note}')
            print(f'           音频说：{said}\n           逐字稿：{wrote}')
    print(f'[voice_ref] 共 {bad} 条参考音频需要重切（用 cut 重切会自动作废手写逐字稿）')
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description='切 qwen3 参考音色音频（窗口按词边界，不产出逐字稿）')
    sub = ap.add_subparsers(dest='cmd', required=True)
    c = sub.add_parser('cut', help='从原片/分离轨切一段参考人声')
    c.add_argument('--source', required=True, type=Path)
    c.add_argument('--window', required=True, nargs=2, type=float, help='编排里的 clone.window 起 止')
    c.add_argument('--out', required=True, type=Path, help='${JOB_DIR}/assets/voice/<人物>_ref.wav')
    c.add_argument('--asr', type=Path, default=None, help='原片 ASR JSON；缺省找 <source>.asr.json 或现场识别')
    c.add_argument('--min', type=float, default=MIN_SECONDS, help=f'最短时长，缺省 {MIN_SECONDS}s')
    c.add_argument('--pad', type=float, default=PAD, help=f'两端补的静音，缺省 {PAD}s（别设 0）')
    au = sub.add_parser('audit', help='扫已有工单：手写逐字稿与参考音频对不上的列出来')
    au.add_argument('jobs', nargs='+', type=Path, help='工单目录（可多个，也可给 glob 展开后的列表）')
    a = ap.parse_args(argv)

    if a.cmd == 'audit':
        return audit(a.jobs)
    if not a.source.is_file():
        print(f'[voice_ref] 找不到原片音频：{a.source}', file=sys.stderr)
        return 2
    doc = json.loads(a.asr.read_text(encoding='utf-8')) if a.asr else asr_doc(a.source)
    words = words_of(doc)
    start, end = snap(a.window, words, a.min)
    cut(a.source, start, end, a.out, a.pad)
    text = words_in((start, end), words)
    print(f'[voice_ref] 参考音频 → {a.out}')
    print(f'[voice_ref] 窗口 {a.window[0]:.2f}–{a.window[1]:.2f}s 吸附到词边界 '
          f'{start:.2f}–{end:.2f}s（{end - start:.2f}s），两端各留 {a.pad:.2f}s 静音')
    print(f'[voice_ref] 这段音频里说的：{text}')
    print('[voice_ref] 逐字稿不写：画布 Voice 只给 ref_audio，工具会对这段音频自行识别')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
