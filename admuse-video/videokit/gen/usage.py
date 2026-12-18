"""videokit.gen.usage —— 工单生成用量（只读台账、抽卡仓库、提交回执与渲染时间线，不执行画布）"""
from __future__ import annotations

import json
import os
from pathlib import Path

IMAGE_BACKENDS = ('tokenhub-image', 'openai', 'kling')
CALL_LOG = 'calls.jsonl'


def _read(path: Path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def receipts_dir(work: Path) -> Path:
    """提交回执目录：默认在工单工作区的 `.vk/cache/requests`（VK_CACHE_ROOT 可整体外置）。"""
    root = os.environ.get('VK_CACHE_ROOT')
    return (Path(root) if root else work.parent / 'cache') / 'requests'


def image_requests(work: str | Path, tasks: list[dict] | None = None) -> dict:
    """按模型计数；回执优先，缺回执的历史收货任务补入，不重复计算。

    accepted 是已受理并拿到图，unknown 是提交中断而结果不明，rejected 不计费。
    每个模型组另带 refs（已接受的参考图/主体总数）与 refs_known（参考数量可查的
    张数）：参考输入是否计费由模型决定，计价方不能只看张数。
    只认领本工单的画布请求或工单目录内的裸生图输出；共享缓存不串单。
    老回执无模型时从同一台账任务补全；无证据的模型保留空值。
    """
    work = Path(work)
    ledger = {}
    for task in tasks or []:
        if task.get('kind') != 'image':
            continue
        backend = str(task.get('backend') or '')
        identity = f"{backend}:{work.name}:image:{task.get('slot')}:{task.get('attempt') or 1}"
        ledger[identity] = {'identity': identity, 'backend': backend,
                            'model': str((task.get('request') or {}).get('model') or ''),
                            'refs': len(task.get('refs') or ()),
                            'state': 'done' if task.get('status') == 'collected' else ''}
    states = {}
    try:
        lines = (receipts_dir(work) / CALL_LOG).read_text(encoding='utf-8').splitlines()
    except OSError:
        lines = []
    for line in lines:
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if not isinstance(record, dict):
            continue
        identity = str(record.get('identity') or '')
        backend, _, scope = identity.partition(':')
        if backend not in IMAGE_BACKENDS:
            continue
        canvas = scope.startswith(work.name + ':image:')
        output = Path(scope)
        raw = bool(scope) and output.is_absolute() and output.resolve().is_relative_to(work.parent.parent.resolve())
        if not canvas and not raw:
            continue
        previous = states.get(identity) or ledger.get(identity) or {}
        states[identity] = {**record, 'backend': backend,
                            'model': str(record.get('model') or previous.get('model') or ''),
                            'refs': ledger.get(identity, {}).get('refs')}
    for identity, record in ledger.items():
        if identity not in states and record['state'] == 'done':
            states[identity] = record
    if not states:
        return {}
    counts = {'accepted': 0, 'unknown': 0, 'rejected': 0}
    groups = {}
    for record in states.values():
        field = {'done': 'accepted', 'submitting': 'unknown', 'rejected': 'rejected'}.get(record.get('state'))
        if not field:
            continue
        key = record['backend'], record['model']
        group = groups.setdefault(key, {'backend': key[0], 'model': key[1],
                                        'accepted': 0, 'unknown': 0, 'rejected': 0,
                                        'refs': 0, 'refs_known': 0})
        group[field] += 1
        counts[field] += 1
        refs = record.get('refs')
        if isinstance(refs, int) and not isinstance(refs, bool):
            group['refs'] += refs
            group['refs_known'] += 1
    return {**counts, 'by_model': list(groups.values())}


def _timeline(work: Path, run: str | None) -> dict | None:
    if not run:
        try:
            run = (work / 'runs' / 'LATEST').read_text(encoding='utf-8').strip()
        except OSError:
            return None
    data = _read(work / 'runs' / run / 'timeline.json') if run else None
    return data if isinstance(data, dict) else None


def narration(timeline: dict | None) -> str:
    """成片口播 = 字幕行（字幕是口播原文的唯一真源）；检出内嵌字幕而关掉后期字幕时取被抑制的那份。"""
    if not timeline:
        return ''
    subs = timeline.get('subs') or timeline.get('subs_suppressed') or []
    return '\n'.join(str(s.get('text') or '').strip() for s in subs
                     if isinstance(s, dict) and str(s.get('text') or '').strip())


def job_usage(work: str | Path, run: str | None = None) -> dict:
    """work = 工单的 `.vk/<job>` 工作区；run 缺省取最近一次渲染。

    生成数 = 台账里收货成功的任务；用到 = 成片时间线引用的镜头卡 + 图片槽当前选用的卡，
    且只算台账里真生成的卡（资产直引不算生成）。浪费比例 = 生成数 ÷ 用到数。
    图片另给 accepted/unknown/rejected（提交回执口径，按张计费用的真实生成量）。
    """
    work = Path(work)
    ledger = _read(work / 'jobs' / 'ledger.json')
    tasks = ledger.get('tasks') if isinstance(ledger, dict) else None
    tasks = [t for t in (tasks or {}).values() if isinstance(t, dict)]
    out: dict = {'ledger': ledger is not None}
    takes: dict[str, set[str]] = {'video': set(), 'image': set()}
    for kind in ('video', 'image'):
        mine = [t for t in tasks if t.get('kind') == kind]
        done = [t for t in mine if t.get('status') == 'collected']
        takes[kind] = {str(t.get('take_tid')) for t in done if t.get('take_tid')}
        out[kind] = {'submitted': len(mine), 'collected': len(done),
                     'failed': sum(1 for t in mine if t.get('status') == 'failed'),
                     'retried': sum(1 for t in mine if int(t.get('attempt') or 1) > 1)}
    out['video']['seconds'] = round(sum(float(t.get('seconds') or 0) for t in tasks
                                        if t.get('kind') == 'video' and t.get('status') == 'collected'), 2)
    out['image'].update(image_requests(work, tasks))

    timeline = _timeline(work, run)
    shots = (timeline or {}).get('shots') or []
    used_video = {Path(str(s.get('src') or '')).stem for s in shots if isinstance(s, dict)}
    out['video']['used'] = len(used_video & takes['video'])
    used_image = set()
    images = work / 'vault' / 'images'
    if images.is_dir():
        for slot in images.iterdir():
            meta = _read(slot / 'slot.json')
            if isinstance(meta, dict) and meta.get('active'):
                used_image.add(str(meta['active']))
    out['image']['used'] = len(used_image & takes['image'])
    out['rendered'] = timeline is not None
    out['seconds'] = (timeline or {}).get('total_seconds')
    out['narration'] = narration(timeline)
    return out


__all__ = ['job_usage', 'narration', 'image_requests', 'receipts_dir']
