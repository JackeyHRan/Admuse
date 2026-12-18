"""隔离进程内的画布展示数据。"""
from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path


def encode(value):
    if dataclasses.is_dataclass(value):
        return {'$record': {f.name: encode(getattr(value, f.name)) for f in dataclasses.fields(value)}, '$type': type(value).__name__}
    if isinstance(value, dict):
        return {str(k): encode(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [encode(v) for v in value]
    if isinstance(value, Path):
        return str(value)
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def main():
    from videokit.story import load_project
    from videokit.gen.prompts import build_prompt
    project = load_project(sys.argv[1])
    encoded = encode(project)
    try:
        encoded['$record']['_video_aspect'] = project.video_aspect()
    except Exception:
        encoded['$record']['_video_aspect'] = None
    for shot, data in zip(project.shots, encoded['$record']['shots']):
        try:
            data['$record']['_full_prompt'] = build_prompt(project, shot, strict=False)
        except Exception:
            data['$record']['_full_prompt'] = shot.prompt or shot.action or ''
    print('STUDIO_PROJECT=' + json.dumps(encoded, ensure_ascii=False))


if __name__ == '__main__':
    main()
