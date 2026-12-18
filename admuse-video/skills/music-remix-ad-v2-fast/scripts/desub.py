"""Validate user-reviewed subtitle-free sources before rendering a music remix."""
import json
import math
import subprocess
from pathlib import Path


def video_signature(path):
    fields = 'width,height,avg_frame_rate,nb_read_frames'
    data = subprocess.check_output(['ffprobe', '-v', 'error', '-select_streams', 'v:0',
                                    '-count_frames', '-show_entries', f'stream={fields}',
                                    '-of', 'json', str(path)], text=True)
    stream = json.loads(data)['streams'][0]
    return tuple(stream[key] for key in fields.split(','))


def review(job, names):
    """Only accept explicitly reviewed clean footage; never erase or upload media here."""
    src = Path(job) / 'assets/src'
    path = src / 'desub/index.json'
    if not path.is_file():
        raise ValueError(f'缺 {path}：请核对原字幕并登记每条用到的原片，见 SKILL.md')
    entries = json.loads(path.read_text(encoding='utf-8'))
    dirty = {}
    for name in sorted(set(names)):
        entry = entries.get(name) or {}
        status = entry.get('status')
        if status not in {'no_subtitles', 'cleaned'}:
            raise ValueError(f'{name} 未确认无口播字幕，也没有已复核的净版')
        band = entry.get('sub_band')
        if band is not None and (not isinstance(band, list) or len(band) != 2 or
                                 not all(isinstance(x, (int, float)) for x in band) or not 0 <= band[0] < band[1] <= 1):
            raise ValueError(f'{name} 的 sub_band 应是两个 0–1 之间的上下沿坐标')
        spans = entry.get('dirty', [])
        if not isinstance(spans, list) or any(
            not isinstance(span, list) or len(span) != 2 or
            not all(isinstance(t, (int, float)) and math.isfinite(t) for t in span) or not 0 <= span[0] < span[1]
            for span in spans
        ):
            raise ValueError(f'{name} 的 dirty 应为按秒登记的不可用区间列表')
        if status == 'cleaned':
            original, cleaned = src / f'{name}.mp4', src / 'desub' / f'{name}.mp4'
            if not cleaned.is_file() or video_signature(cleaned) != video_signature(original):
                raise ValueError(f'{name} 净版缺失，或画幅、帧率、帧数与原片不一致')
        dirty[name] = spans
    return dirty
