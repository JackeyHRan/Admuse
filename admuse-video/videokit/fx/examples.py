"""公共特效实际使用案例：有界读取已发布记录，不执行画布、不连接数据库。"""
from __future__ import annotations

import json
import os
import re
import shlex
import stat
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .registry import spec

MAX_JOBS = 200
BATCH_SIZE = 8
_SAFE_NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]*\Z')


def _file(base: Path, value: str) -> Path | None:
    """只接受范围内普通文件；记录里的路径不扩大读取范围。"""
    p = Path(value)
    if not p.is_absolute():
        p = base / p
    try:
        relative = p.relative_to(base)
        if not relative.parts or any(x in ('.', '..') or x.startswith('.') and x != '.vk'
                                     for x in relative.parts):
            return None
        current = base
        for part in relative.parts:
            current /= part
            if current.is_symlink():
                return None
        if not p.resolve().is_relative_to(base.resolve()):
            return None
        return p if stat.S_ISREG(p.stat().st_mode) else None
    except (OSError, ValueError):
        return None


def _json(base: Path, value: str, max_bytes: int = 16_000_000) -> dict:
    p = _file(base, value)
    if p is None:
        return {}
    try:
        directory = os.open(base, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            parts = p.relative_to(base).parts
            for part in parts[:-1]:
                child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=directory)
                os.close(directory)
                directory = child
            fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
        finally:
            os.close(directory)
        with os.fdopen(fd, 'r', encoding='utf-8') as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                return {}
            text = stream.read(max_bytes + 1)
        if len(text) > max_bytes:
            return {}
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else {}
    except (OSError, UnicodeError, ValueError):
        return {}


def _window(start: int, end: int, total: int, fps: int) -> tuple[int, int] | None:
    if not 0 <= start < end <= total or end - start > 15 * fps:
        return None
    length = min(total, 15 * fps, max(5 * fps, end - start + fps))
    left = min(max(0, end - length, start - fps // 2), total - length)
    return left, left + length


def _case(root: Path, job: Path, target) -> dict | None:
    if job.is_symlink():
        return None
    man = _json(job, 'manifest.json', 1_000_000)
    versions = man.get('versions')
    if not isinstance(versions, list) or not versions or not isinstance(versions[-1], dict):
        return None
    version = versions[-1]
    run = str(version.get('run') or '')
    if not _SAFE_NAME.fullmatch(run) or run == 'LATEST':
        return None
    master = _file(job, str(version.get('master') or ''))
    if master is None or master.suffix.lower() != '.mp4':
        return None
    # 常见工作区先直取；仅缺失时枚举本单工作区，不借其他 run。
    timeline = f'.vk/{job.name}/runs/{run}/timeline.json'
    tl = _json(job, timeline)
    if not tl:
        try:
            if (job / '.vk').is_symlink():
                return None
            names = sorted(os.listdir(job / '.vk'))[:16]
        except OSError:
            return None
        for name in names:
            if not _SAFE_NAME.fullmatch(name) or name == job.name:
                continue
            timeline = f'.vk/{name}/runs/{run}/timeline.json'
            tl = _json(job, timeline)
            if tl:
                break
    if not tl:
        return None
    try:
        fps, width, height = (int(tl[k]) for k in ('fps', 'width', 'height'))
        if fps not in (24, 25, 30, 50, 60) or (width, height) not in (
                (720, 1280), (1280, 720), (1080, 1920), (1920, 1080)):
            return None
        events, shots = tl['events'], tl['shots']
        custom = {j['kind'] for j in (tl.get('vkfx') or {}).get('job_fx', [])}
        if not isinstance(events, list) or not isinstance(shots, list):
            return None
        for event in events:
            kind = event['kind']
            if kind in custom:
                continue
            try:
                actual = spec(kind)
            except KeyError:
                continue
            if actual.tsx != target.tsx:
                continue
            start, end = int(event['start']), int(event['end'])
            for shot in shots:
                sid = str(shot['id'])
                if not _SAFE_NAME.fullmatch(sid):
                    continue
                first, last = int(shot['start']), int(shot['end'])
                if not first <= start < end <= last:
                    continue
                window = _window(start - first, end - first, last - first, fps)
                if window is None:
                    continue
                clip = _file(job, str(Path(str(version.get('clips') or '')) / f'{sid}.mp4'))
                if clip is not None and clip.suffix.lower() != '.mp4':
                    clip = None
                source_kind = 'published_shot'
                source_offset = 0
                if clip is None:
                    # 原始源片仅接受单段保留且不变速；复杂剪辑不猜源窗口。
                    fm = shot.get('framemap') or {}
                    runs = fm.get('kept_runs') or []
                    if fm.get('speed') != 1 or len(runs) != 1 or runs[0][1] - runs[0][0] != last - first:
                        continue
                    clip = _file(job, str(shot.get('src') or ''))
                    if clip is None or clip.suffix.lower() != '.mp4':
                        continue
                    source_kind, source_offset = 'raw_shot', int(runs[0][0])
                left, right = window
                data = event.get('data') or {}
                # 不回显编译器注入的内部字段，仅给组件的输入。
                data = {k: v for k, v in data.items() if k in actual.schema}
                rel = lambda p: p.relative_to(root).as_posix()
                return {
                    'kind': target.kind, 'used_kind': kind, 'component': target.tsx,
                    'component_source': rel(target.tsx_path), 'expose': target.expose,
                    'job_id': job.name, 'job_path': rel(job), 'version': version.get('key', ''),
                    'run': run, 'timeline': rel(job / timeline), 'master': rel(master),
                    'shot_id': sid, 'shot_clip': rel(clip), 'source_kind': source_kind,
                    'fps': fps, 'width': width, 'height': height,
                    'source_start': (source_offset + left) / fps,
                    'source_end': (source_offset + right) / fps,
                    'seconds': (right - left) / fps,
                    'reference_start': (first + left) / fps,
                    'reference_end': (first + right) / fps,
                    'event': {'id': event['id'], 'layer': event.get('layer') or actual.layer,
                              'start': (start - first - left) / fps,
                              'duration': (end - start) / fps, 'data': data},
                    'scene_note': '干净主画面片段，不含后期字幕、花字、B-roll/小窗叠层或独立混音。',
                }
    except (KeyError, TypeError, ValueError, IndexError):
        return None
    return None


def find_example(root: Path, kind: str, *, job_id: str = '', scan: int = MAX_JOBS) -> dict:
    """最多检查 scan 个最近工单，每批八个；第一条可用案例即返回。"""
    target = spec(kind)
    if not target.tsx or target.tsx_path is None:
        raise ValueError(f'特效 {kind} 没有可复制的公共组件，请选择 vk explain fx 列出的组件。')
    if not 1 <= scan <= MAX_JOBS:
        raise ValueError(f'最多检查工单数量必须在 1～{MAX_JOBS} 之间。')
    base = root / 'production' / 'jobs'
    if job_id:
        from ..lookup import EntryKind, clean_ref, resolve_entry
        found = resolve_entry(root, EntryKind.JOB, clean_ref(job_id))
        jobs = [root / found['path']] if found else []
    else:
        group = base
        try:
            names = sorted((n for n in os.listdir(group)
                            if re.fullmatch(r'vk-\d{6}-\d{4}-[0-9a-f]{4}(?:-v\d+)?', n)), reverse=True)
        except OSError:
            names = []
        jobs = [group / n for n in names[:scan]]
    checked = 0
    with ThreadPoolExecutor(max_workers=BATCH_SIZE) as pool:
        for i in range(0, len(jobs), BATCH_SIZE):
            batch = jobs[i:i + BATCH_SIZE]
            results = list(pool.map(lambda job: _case(root, job, target), batch))
            checked += len(batch)
            hit = next((r for r in results if r), None)
            if hit:
                return {'found': True, 'checked_jobs': checked, **hit}
    return {'found': False, 'kind': target.kind, 'component': target.tsx,
            'component_source': target.tsx_path.relative_to(root).as_posix(),
            'checked_jobs': checked,
            'next': ('当前账号只能查看本单，扫不到其他工单的历史镜头；用中性背景和公共组件演示数据出首片，'
                     '或请用户提供参考图。'
                     if os.environ.get('VK_JOB_SCOPE') == 'current' and not job_id else
                     '没有找到可直接复制的已发布镜头；停止扩搜，用中性背景和公共组件演示数据出首片，或请用户指定参考工单。')}


def render_example(result: dict) -> list[str]:
    if not result['found']:
        return [f"特效 {result['kind']} 已检查 {result['checked_jobs']} 个工单。{result['next']}",
                f"组件源码：{result['component_source']}（{result['component']}）。"]
    e = result['event']
    q = shlex.quote
    command = (f"mkdir -p \"$JOB/assets\" && ffmpeg -v error -y -ss {result['source_start']:.6f} "
               f"-i {q(result['shot_clip'])} -t {result['seconds']:.6f} "
               f"-vf 'scale={result['width']}:{result['height']},setsar=1' -r {result['fps']} "
               '-an -c:v libx264 -preset veryfast -crf 18 -pix_fmt yuv420p "$JOB/assets/background.mp4"')
    return [
        f"特效 {result['kind']} 已找到可复制案例：工单 {result['job_id']}，镜头 {result['shot_id']}。无需再找工单或统计用量。",
        f"组件源码：{result['component_source']}，导出 {result['component'].split('::')[1]}。只读这份文件及实际依赖，转成本单 JSX。",
        f"版本：{result['version']}；时间轴：{result['timeline']}。已核对事件与片段，无需再次查目录或读取整份画布。",
        f"镜头片段：{result['shot_clip']}。{result['scene_note']}",
        f"原成片对照：{result['master']}，{result['reference_start']:.3f}～{result['reference_end']:.3f} 秒；不要作为新特效背景。",
        f"本单画幅：{result['width']}×{result['height']}，{result['fps']} 帧/秒，短片 {result['seconds']:.3f} 秒。",
        '下一步 1：把 JOB 设为当前会话指定的工单目录，然后直接截取（静音，不生成素材）：',
        command,
        '下一步 2：写本单独立 JSX 和单镜画布，候选 kind 用 draft' + result['kind'] + '，tsx 绑定本单模块；',
        f"  镜头 source='background.mp4'，assets_root 写 $JOB/assets 的仓库相对路径，voice='silent'，字幕关闭。",
        f"  特效 start=shot_at('S01', offset={e['start']!r})，duration=Seconds({e['duration']!r})，layer={e['layer']!r}，data={e['data']!r}。",
        '下一步 3：vk render submit 本单画布 + vk render wait；不重建台词/字幕/BGM，不另跑 OCR、ASR。渲染器内置检查照常执行，失败只修本次明确报错。',
    ]
