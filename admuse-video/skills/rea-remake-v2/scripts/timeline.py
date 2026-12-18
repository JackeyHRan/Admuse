"""原片绝对边界到成片整数帧的映射，以及原速素材裁切。"""
from fractions import Fraction
import json
from pathlib import Path
import subprocess


def frame_at(seconds, fps):
    return round(Fraction(str(seconds)) * Fraction(str(fps)))


def budget(window, fps):
    a, b = (frame_at(t, fps) for t in window)
    if a < 0 or b <= a:
        raise ValueError(f'原片窗口 {window} 在 {fps}fps 下不足一帧；先确认切点或成片帧率')
    return [a, b]


def timing(windows, fps):
    parts = [{'member': m, 'frames': budget(w, fps)} for m, w in windows.items()]
    return {'frames': [parts[0]['frames'][0], parts[-1]['frames'][1]], 'parts': parts}


def probe(path):
    r = subprocess.run(['ffprobe', '-v', 'error', '-count_frames', '-show_streams',
                        '-show_format', '-of', 'json', str(path)], capture_output=True, text=True, check=True)
    data = json.loads(r.stdout)
    videos = [s for s in data['streams'] if s['codec_type'] == 'video']
    if len(videos) != 1:
        raise ValueError(f'须有一个视频流：{path}')
    v = videos[0]
    n = int(v.get('nb_read_frames') or 0)
    rate = Fraction(v['avg_frame_rate'])
    if n <= 0 or rate <= 0:
        raise ValueError(f'须是可完整解码的视频：{path}')
    return {'width': v['width'], 'height': v['height'], 'fps': float(rate), 'frames': n,
            'duration': float(v.get('duration') or data['format'].get('duration') or n / rate),
            'audio': any(s['codec_type'] == 'audio' for s in data['streams'])}


def exact(info, spec, frames, label):
    if (any(abs(info[k] - spec[k]) > .001 for k in ('width', 'height', 'fps'))
            or info['frames'] != frames or abs(info['duration'] - frames / spec['fps']) > .001):
        raise ValueError(f'{label} 须为 {spec["width"]}×{spec["height"]}@{spec["fps"]}、'
                         f'{frames} 帧；实际 {info}。按任务裁切/归一后交回，不变速或补帧')


def crop(source, out, spec, picks, lengths):
    """picks 是按目标 fps 归一后的视频局部起帧；每段原速裁切后硬切拼接，一次编码。"""
    out = Path(out)
    if out.exists() or out.with_suffix('.timeline.json').exists():
        raise ValueError(f'输出已存在，不覆盖：{out}')
    if len(picks) != len(lengths) or not picks or any(type(x) is not int or x < 0 for x in picks):
        raise ValueError('取段起帧须是非负整数且与成员一一对应')
    out.parent.mkdir(parents=True, exist_ok=True)
    # 在与正式裁切相同的 fps 规则下实测可用帧，不根据请求秒数猜长度。
    scan = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-i', str(source), '-an',
                           '-vf', f'setpts=PTS-STARTPTS,fps={spec["fps"]}', '-f', 'null', '-', '-progress', 'pipe:1'],
                          capture_output=True, text=True, check=True)
    counts = [int(l.split('=', 1)[1]) for l in scan.stdout.splitlines() if l.startswith('frame=')]
    available = counts[-1] if counts else 0
    if any(a + n > available for a, n in zip(picks, lengths)):
        raise ValueError(f'素材归一后只有 {available} 帧，裁不出完整动作区间；不补帧或变速')
    info = probe(source)
    graph, labels = [], []
    count = len(picks)
    graph.append(f'[0:v]setpts=PTS-STARTPTS,fps={spec["fps"]},'
                 f'scale={spec["width"]}:{spec["height"]}:force_original_aspect_ratio=increase,'
                 f'crop={spec["width"]}:{spec["height"]},setsar=1,split={count}'
                 + ''.join(f'[vin{i}]' for i in range(count)))
    if info['audio']:
        graph.append(f'[0:a]asetpts=PTS-STARTPTS,asplit={count}' + ''.join(f'[ain{i}]' for i in range(count)))
    for i, (start, n) in enumerate(zip(picks, lengths)):
        graph.append(f'[vin{i}]trim=start_frame={start}:end_frame={start+n},setpts=PTS-STARTPTS[v{i}]')
        labels.append(f'[v{i}]')
        if info['audio']:
            graph.append(f'[ain{i}]atrim=start={start/spec["fps"]:.9f}:end={(start+n)/spec["fps"]:.9f},'
                         f'asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo[a{i}]')
            labels.append(f'[a{i}]')
    graph.append(''.join(labels) + f'concat=n={count}:v=1:a={int(info["audio"])}[v]'
                 + ('[a]' if info['audio'] else ''))
    argv = ['ffmpeg', '-v', 'error', '-nostdin', '-n', '-i', str(source), '-filter_complex', ';'.join(graph),
            '-map', '[v]', '-c:v', 'libx264', '-crf', '16', '-pix_fmt', 'yuv420p']
    argv += ['-map', '[a]', '-c:a', 'aac', '-b:a', '192k'] if info['audio'] else ['-an']
    subprocess.run(argv + [str(out)], check=True)
    result = probe(out)
    exact(result, spec, sum(lengths), '裁切结果')
    return result
