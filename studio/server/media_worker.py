"""在隔离进程内解码和压缩媒体。"""
from __future__ import annotations

import base64
import json
import sys
from pathlib import Path


def main():
    kind, filename = sys.argv[1:3]
    # 第三个参数可给视频原片上限（字节），模型配置了 video_inline_mb 时传入
    limit = int(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[3] else None
    path = Path(filename)
    if kind == 'persona_voice':
        import subprocess
        import tempfile
        from videokit.process import child_env
        if path.stat().st_size > 20 * 1024 * 1024:
            raise ValueError('参考音色超过20MB')
        with tempfile.TemporaryDirectory(prefix='persona-voice-worker-') as folder:
            target = Path(folder) / 'voice.wav'
            subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(path), '-t', '21', '-ac', '1',
                            '-ar', '24000', '-c:a', 'pcm_s16le', str(target)],
                           check=True, env=child_env(), timeout=60, stdout=subprocess.DEVNULL)
            probe = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                                    '-of', 'json', str(target)], check=True, env=child_env(), timeout=10,
                                   capture_output=True, text=True)
            seconds = float(json.loads(probe.stdout)['format']['duration'])
            print('STUDIO_VOICE=' + json.dumps([base64.b64encode(target.read_bytes()).decode(), seconds]))
        return
    from .media_processing import _process_image_bytes, _process_video_bytes
    if path.stat().st_size > 512 * 1024 * 1024:
        raise ValueError('媒体过大')
    raw = path.read_bytes()
    result = (_process_image_bytes(raw, path.suffix.lower()) if kind == 'image'
              else _process_video_bytes(raw, path.suffix.lower(), limit))
    if result is None:
        print('STUDIO_MEDIA=null')
    else:
        data, mime, hints = result
        print('STUDIO_MEDIA=' + json.dumps([base64.b64encode(data).decode(), mime, hints]))


if __name__ == '__main__':
    main()
