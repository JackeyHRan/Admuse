#!/usr/bin/env python3
"""把一段生成配乐的实测值写成交回要用的记录：有效音乐长度、音色差距、任务签名。

  music_measure.py --execution rea/execution.json --task bgm:M01 \
      --file assets/music/M01.mp3 --bpm 126.03

速度不自己算：用 `vk beats` 实测后从 `--bpm` 传进来。这里只量它还缺的三样——
尾部静音之后剩多少有效音乐（ACE-Step 会留 7–22%）、音色离原片多远、段落有没有起伏。
输出默认写到音频同目录的 <名>.measure.json。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

import numpy as np

SR, N_FFT, HOP = 22050, 2048, 512
SILENCE_DB, SILENCE_S = 45.0, 0.3      # 与 bgm 插槽的尾部静音判据一致
GAP_S = 0.25                           # 尾部连着几小段静音算一次收尾


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def duration_of(path):
    out = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                          '-of', 'csv=p=0', str(path)], check=True, capture_output=True, text=True).stdout
    return float(out.strip())


def tail_silences(path):
    """ffmpeg 静音检测给出的 [起, 止] 对；尾部那几段连起来就是收尾静音。"""
    out = subprocess.run(['ffmpeg', '-v', 'info', '-i', str(path), '-af',
                          f'silencedetect=noise=-{SILENCE_DB:g}dB:d={SILENCE_S:g}', '-f', 'null', '-'],
                         capture_output=True, text=True).stderr
    starts = [float(x) for x in re.findall(r'silence_start: ([\d.]+)', out)]
    ends = [float(x) for x in re.findall(r'silence_end: ([\d.]+)', out)]
    return list(zip(starts, ends))


def effective_of(path):
    """有效音乐长度：从最后一段静音往回合并，得到音乐结束的位置。"""
    dur = duration_of(path)
    pairs = tail_silences(path)
    if not pairs or pairs[-1][1] < dur - .1:     # 尾巴还有声音：整段都是有效音乐
        return round(dur, 2)
    start = pairs[-1][0]
    for prev in reversed(pairs[:-1]):
        if start - prev[1] > GAP_S:
            break
        start = prev[0]
    return round(start, 2)


def decode(path):
    raw = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-ac', '1', '-ar', str(SR),
                          '-f', 'f32le', '-'], check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.float32)


def timbre_of(x, sections=None):
    n = 1 + (len(x) - N_FFT) // HOP
    idx = np.arange(N_FFT)[None, :] + HOP * np.arange(n)[:, None]
    spec = np.abs(np.fft.rfft(x[idx] * np.hanning(N_FFT), axis=1))
    freqs = np.fft.rfftfreq(N_FFT, 1 / SR)
    power = (spec ** 2).mean(axis=0)
    total = power.sum() + 1e-12
    frame_db = 10 * np.log10((spec ** 2).mean(axis=1) + 1e-12)
    base = float(frame_db.mean())
    lifts = []
    for a, b in sections or []:
        i0, i1 = int(a * SR / HOP), int(b * SR / HOP)
        if i1 > i0 and i1 <= len(frame_db):
            lifts.append(round(float(frame_db[i0:i1].mean()) - base, 1))
    return {'centroid_hz': round(float((freqs * power).sum() / total), 1),
            'low_share': round(float(power[freqs < 150].sum() / total), 3),
            'crest_db': round(float(np.percentile(frame_db, 99) - np.median(frame_db)), 1),
            'sections_db': lifts}


def main(argv=None):
    p = argparse.ArgumentParser(description='写一段生成配乐的实测记录')
    p.add_argument('--execution', required=True, help='本作业 rea/execution.json')
    p.add_argument('--task', required=True, help='配乐任务 id，例如 bgm:M01')
    p.add_argument('--file', required=True, help='bgmgen 落盘的音频文件')
    p.add_argument('--bpm', type=float, help='vk beats 实测的速度；拆解判无节拍时不传，记录里留 null')
    p.add_argument('-o', help='输出路径，默认与音频同目录同名')
    args = p.parse_args(argv)

    import execution as ex
    record = read(args.execution)
    task = ex.tasks(record).get(args.task)
    if not task or task.get('role') != 'music':
        raise ValueError(f'{args.task} 不是当前的配乐任务：先核对 execution.json 里的派生任务')
    routes = read(record['routes'])
    seg = next((m for m in (routes.get('music') or {}).get('segments') or []
                if 'bgm:' + m['id'] == args.task), {})
    stats = {'task': args.task, 'task_signature': task['signature'], 'bpm': args.bpm,
             'segment_s': task['segment_s'], 'requested_s': task['duration'],
             'effective_s': effective_of(args.file), 'bpm_target': seg.get('bpm'),
             'key': seg.get('key'), 'level_dbfs': seg.get('level_dbfs'),
             **timbre_of(decode(args.file), seg.get('sections'))}
    out = Path(args.o) if args.o else Path(args.file).with_suffix('.measure.json')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(stats, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    gap = '' if not (args.bpm and stats['bpm_target']) else \
        f"，目标 {stats['bpm_target']}，差 {abs(args.bpm - stats['bpm_target']):.1f}"
    print(f"速度 {args.bpm if args.bpm else '无节拍'}{gap}｜有效 {stats['effective_s']}s / 段长 {stats['segment_s']}s"
          f"｜质心 {stats['centroid_hz']}Hz｜低频 {stats['low_share']:.0%}｜段落 {stats['sections_db']}")
    print(f"交付电平 {stats['level_dbfs']} dBFS（原片伴奏实测的中位对齐到成片里，画布照这个写）")
    print(f'实测记录：{out}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
