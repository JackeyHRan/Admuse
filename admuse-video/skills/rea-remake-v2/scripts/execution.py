#!/usr/bin/env python3
"""从正式路由与合并后脚本派生任务，登记实际交回，核对最终画布；不执行任何生成路由。

  execution.py draft routes.json --canvas job.py -o execution.json
  execution.py plan execution.json -o tasks.json
  execution.py background execution.json --task code:C01
  execution.py receive execution.json --task gen:S01 --file actual.mp4
  execution.py receive execution.json --task edit:S04 --file assets/edit/S04.mp4
  execution.py receive execution.json --task code:C01 --file C01.mp4 --entry C01/index.html
  execution.py receive execution.json --task bgm:M01 --file assets/music/M01.meta.json \
      --url <远程地址> --measure assets/music/M01.measure.json
  execution.py fail execution.json --task code:C01 --reason '渲染未完成'
  execution.py check execution.json

路径均为工作区根相对路径或绝对路径。画布使用公开的 PROJECT/model 数据契约。
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, is_dataclass
import hashlib
import json
import math
from pathlib import Path
import runpy
import subprocess
import sys

import route_table as routes
import timeline

SCHEMA = 'rea-remake-v2.execution/4'
MUSIC_ONESHOT_S = 90.0     # 一条配乐最多按这么长下单；成片更长时靠 BGM 轨循环铺满
PREFIX = {'material': 'material:', 'ref': 'edit:'}   # 其余生成路由与承载镜头为 gen:
PRODUCED = tuple(PREFIX.values()) + ('gen:',)   # 主时间轴底片任务前缀


def anchor_of(doc, t, edge, ownership=None):
    """原片事件锚到实际执行单元；合并后不引用已消失的成员 Shot。"""
    ownership = ownership or {s['id']: s['id'] for s in doc['shots']}
    shot = next((s for s in doc['shots'] if s['start'] - 1e-6 <= t <= s['end'] + 1e-6), None)
    require(shot is not None, f'{t:.3f}s 不在任何原片镜头范围内：先按 route_table check 修配乐段窗口')
    sid = ownership[shot['id']]
    members = [s for s in doc['shots'] if ownership[s['id']] == sid]
    boundary = members[0]['start'] if edge == 'start' else members[-1]['end']
    return {'shot': sid, 'edge': edge, 'offset': round(t - boundary, 3)}


def task_id(route, sid):
    return PREFIX.get(route, 'gen:') + sid


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def write(path, value):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def plain(value):
    if is_dataclass(value):
        return plain(asdict(value))
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    return value


def digest(value):
    return hashlib.sha256(json.dumps(plain(value), sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def fingerprint(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1 << 20), b''):
            h.update(block)
    return h.hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_project(path):
    # 本作业可信 Python 数据文件，与 vk 读取画布一样支持变量、循环与 dataclass。
    from videokit.model import Project
    project = runpy.run_path(str(Path(path).resolve())).get('PROJECT')
    require(isinstance(project, Project), '画布须导出 videokit.model.Project 类型的 PROJECT')
    return project


def local(path, project=None, canvas=None):
    require(isinstance(path, str) and path and '://' not in path, '交回素材须是实际本地文件，不是 URL 或素材编号')
    p = Path(path)
    roots = [Path(project.assets_root)] if project and project.assets_root else []
    roots += [Path.cwd(), Path(canvas).resolve().parent] if canvas else [Path.cwd()]
    candidates = [p] if p.is_absolute() else [root / p for root in roots]
    result = next((x.resolve() for x in candidates if x.is_file()), None)
    require(result is not None, f'文件不存在：{path}')
    return result


probe = timeline.probe


def draft(route_path, canvas, out):
    require(not Path(out).exists(), '执行记录已存在，直接调整 units 或交回记录，不覆盖它')
    doc = read(route_path)
    errors, _, _, _ = routes.validate(doc)
    require(not errors, '\n'.join(errors))
    units = []
    for index, shot in enumerate(doc['shots']):
        item = shot['main']
        if (units and item['route'] == 'code'
              and doc['shots'][index - 1]['main'].get('page') == item.get('page')
              and doc['shots'][index - 1]['main'].get('route') == 'code'):
            units[-1]['members'].append(shot['id'])
        else:
            units.append({'id': shot['id'], 'members': [shot['id']], 'carrier': False})
    write(out, {'schema': SCHEMA, 'routes': str(route_path), 'canvas': str(canvas),
                'orchestration': str(Path(out).parent / 'orchestration.json'),
                'units': units, 'outputs': {}})


def route_tasks(execution):
    require(execution.get('schema') == SCHEMA, f'执行记录 schema 须为 {SCHEMA}')
    doc = read(execution['routes'])
    errors, _, groups, summaries = routes.validate(doc)
    require(not errors, '\n'.join(errors))
    # 防止删掉镜头后重新连时间轴来伪造完整覆盖；工具边界须仍在正式路由中。
    bd = read(doc['breakdown'])
    original = [(s['index'], s['start'], s['end']) for s in bd['shots']]
    current = [(s['index'], s['start'], s['end']) for s in doc['shots']]
    require(original == current, '正式路由须保留拆解的全部原片镜头与边界，不删行、不重划时间')
    shots = {s['id']: s for s in doc['shots']}
    main = [s['id'] for s in doc['shots']]
    units = execution['units']
    require([m for u in units for m in u['members']] == main, 'units 须按原片顺序一次且仅一次覆盖所有主画面成员')
    require(len({u['id'] for u in units}) == len(units), '执行单元 id 重复')
    result, ownership = {}, {}
    for unit in units:
        members = unit['members']
        require(members and unit['id'] == members[0], '执行单元 id 必须取首个原片镜头 id，不另编 U 编号')
        selected = [shots[m] for m in members]
        indexes = [s['index'] for s in selected]
        require(indexes == list(range(indexes[0], indexes[-1] + 1)), f"{unit['id']} 只能合并连续镜头，不跨过其他路由")
        kinds = {s['main']['route'] for s in selected}
        require(len(kinds) == 1, f"{unit['id']} 不能把不同主画面路由合成一个生成任务")
        kind = next(iter(kinds))
        channels = {s['voice'] for s in selected}
        require(len(channels) == 1,
                f"{unit['id']} 合并的镜头人声通道不同（{'、'.join(routes.VOICE_LABELS.get(c, str(c)) for c in sorted(channels))}）："
                '一个生成镜头只有一条人声通道，拆到不同单元')
        require(isinstance(unit.get('carrier'), bool), f"{unit['id']} carrier 须是布尔值")
        require(kind == 'code' or not unit['carrier'], '只有 code 主画面能登记时间轴/人声承载镜头')
        if kind == 'code':
            require(len({s['main']['page'] for s in selected}) == 1, '代码主画面合并须属于同一页面')
        for m in members:
            ownership[m] = unit['id']
        if kind in routes.GENERATED or unit['carrier'] or kind == 'material':
            tid = task_id(kind, unit['id'])
            result[tid] = {'id': tid, 'route': kind, 'role': 'carrier' if unit['carrier'] else 'main',
                           'members': members, 'shot': unit['id'], 'items': [s['main'] for s in selected],
                           'channel': next(iter(channels))}
            result[tid]['voices'] = routes.voices_in(doc, selected[0]['start'], selected[-1]['end'])
            if kind == 'ref':
                result[tid].update(window=[selected[0]['start'], selected[-1]['end']],
                                   replace=sorted({x for s in selected for x in s['main']['replace']}),
                                   source=doc['source']['path'], edit_models=doc['edit_models'])
    code = []
    for shot in doc['shots']:
        entries = [(shot['id'], 'main', shot['main'], [shot['start'], shot['end']])]
        entries += [(o['id'], 'overlay', o, o['window']) for o in shot.get('overlays') or []]
        for iid, role, item, span in entries:
            if item['route'] == 'code':
                code.append((item['page'], span[0], span[1], iid))
            elif role == 'overlay':
                tid = task_id(item['route'], iid)
                result[tid] = {'id': tid, 'route': item['route'], 'role': role, 'members': [iid],
                               'shot': iid, 'host': ownership[shot['id']], 'items': [item]}
    ranges = routes.code_page_ranges(doc, code)
    coverage_sets = {}
    for page, (a, b) in ranges.items():
        require(page and '/' not in page and '\\' not in page and page not in ('.', '..'), 'page 须是目录名而不是路径')
        coverage = [u for u in units if any(shots[m]['start'] < b and shots[m]['end'] > a for m in u['members'])]
        require(coverage, f'代码页 {page} 覆盖不到主镜头')
        first = min(shots[m]['start'] for u in coverage for m in u['members'])
        last = max(shots[m]['end'] for u in coverage for m in u['members'])
        standalone = all(shots[u['members'][0]]['main']['route'] == 'code' and not u['carrier'] for u in coverage)
        require(not standalone or len(coverage) == 1, f'独立代码页 {page} 须合成一个主时间轴单元')
        require(standalone or all(any(p + u['id'] in result for p in PRODUCED) for u in coverage),
                f'代码页 {page} 的混合覆盖含无底片代码段，为该段登记 carrier')
        ids = [u['id'] for u in coverage]
        coverage_sets[page] = set(ids)
        tid = 'code:' + page
        result[tid] = {'id': tid, 'route': 'code', 'role': 'page', 'page': page,
                       'members': [c[3] for c in code if c[0] == page],
                       'items': [item for s in doc['shots'] for item in [s['main'], *s.get('overlays', [])]
                                 if item.get('route') == 'code' and item.get('page') == page],
                       'coverage': ids, 'standalone': standalone, 'window': [first, last],
                       'tier': summaries[page]['tier'], 'groups': {g: groups[g] for g in summaries[page]['groups']}}
    pages = list(coverage_sets)
    for i, page in enumerate(pages):
        for other in pages[i + 1:]:
            require(not coverage_sets[page] & coverage_sets[other], f'{page} 与 {other} 覆盖同一实际 Shot，先在 routes.json 合页再分发')
    captions = {g['id']: g['route'] for g in doc['captions']['groups']}
    for seg in (doc.get('music') or {}).get('segments') or []:
        start, end = float(seg['window'][0]), float(seg['window'][1])
        result['bgm:' + seg['id']] = {
            'id': 'bgm:' + seg['id'], 'route': 'bgm', 'role': 'music', 'segment': seg['id'],
            'window': [start, end], 'shots': list(seg.get('shots') or []),
            'segment_s': round(end - start, 3),
            # ACE-Step 尾部会留 7–22% 静音且不可控：按下单时长多要 1.5 倍加 2 秒；
            # 成片比一整曲长时靠循环铺满，不把下单时长拉到几分钟
            'duration': math.ceil(min(round(end - start, 3), MUSIC_ONESHOT_S) * 1.5 + 2),
            'level_dbfs': seg.get('level_dbfs'),
            'style': seg.get('style'), 'bpm': seg.get('bpm'),
            'anchor': [anchor_of(doc, start, 'start', ownership), anchor_of(doc, end, 'end', ownership)]}
    windows = {s['id']: [s['start'], s['end']] for s in doc['shots']}
    windows.update({o['id']: o['window'] for s in doc['shots'] for o in s.get('overlays', [])})
    for task in result.values():
        task['spec'] = doc['spec']
        if task['role'] != 'music':
            selected = ({m: windows[m] for u in units if u['id'] in task['coverage'] for m in u['members']}
                        if task['role'] == 'page' else {m: windows[m] for m in task['members']})
            task['timing'] = timeline.timing(selected, doc['spec']['fps'])
        task['captions'] = captions
        task['signature'] = digest(task)
    return result


def tasks(execution):
    from orchestration import bind
    require(execution.get('orchestration'), '执行记录须绑定目标编排；缺失时先完成 orchestration，不分发无脚本任务')
    return bind(execution, route_tasks(execution))


def shot_map(project):
    return {s.id: s for s in project.shots}


def media_for_shot(sid, project, execution):
    require(sid in shot_map(project), f'画布缺 Shot {sid}')
    shot = shot_map(project)[sid]
    return local(shot.source, project, execution['canvas'])


def intent(shot, project):
    fields = plain(shot)
    # 采用版本落为 source 不改变生成意图；剪辑设置另在页面依赖中记录。
    for key in ('source', 'start', 'end', 'mute', 'subs', 'transition_out', 'transition_frames',
                'note', 'tags', 'subtitle_region', 'hl_spans'):
        fields.pop(key, None)
    return digest({'shot': fields, 'images': project.images, 'cast': project.cast, 'gen': project.gen})


def spoken_by(shot):
    if shot.cuts:
        return {c.speaker or shot.speaker for c in shot.cuts if c.text}
    return {shot.speaker} if shot.text else set()


def voice_contract(task, shot):
    """主时间轴的目标台词契约；叠层画面不承载另一段人声。"""
    if task['role'] == 'overlay':
        if 'dialogue' in task:
            require(not spoken_by(shot), f"{task['id']} 叠层不另承载台词")
        return
    channel = task.get('channel')
    if channel:
        actual = shot.voice or ('native' if (shot.text or shot.cuts) else 'silent')   # 不写 voice 时按口播原文推断
        require(actual == channel,
                f"{task['id']} 画布 voice 要照路由表写 {channel}"
                f"（{routes.VOICE_LABELS.get(channel)}），现在写 {actual}")
    used = spoken_by(shot)
    require(used == set(task['voices']),
            f"{task['id']} 台词说话人 {sorted(used)} 与任务说话人 {task['voices']} 不一致；"
            '按目标脚本逐句写 Cut.speaker，每个说话人一个 Cast')
    if 'dialogue' in task:
        actual = ([(c.speaker or shot.speaker, c.text, bool(c.vo)) for c in shot.cuts if c.text]
                  if shot.cuts else [(shot.speaker, shot.text, False)] if shot.text else [])
        expected = [(line['speaker'], line['text'], line['vo']) for line in task['dialogue']]
        require(actual == expected, f"{task['id']} 台词/说话人/旁白形式与编排脚本不一致")


def reference_contract(task, shot):
    require(not shot.video_refs, f"{task['id']} 拆解复刻按文字与人设重写，不挂参考视频")
    require(len(task['members']) == 1 or len(shot.cuts) == len(task['members']),
            f"{task['id']} 合并后须用 cuts 保留每个原片成员的机位与台词")
    if len(task['members']) > 1:
        require(all(c.duration is not None and c.duration > 0 for c in shot.cuts),
                f"{task['id']} 合并 cuts 须显式写生成阶段每个机位的时长；实际切点另由选段证据核对")


def unchanged_playback(project):
    edit = project.edit
    require(not edit.trim_edges and not edit.trim_breath and not edit.surgical_cuts and edit.tail_policy == 'source'
            and edit.speed == 1 and not edit.speed_target and not edit.speed_per_shot
            and not any(s.transition_out or s.start is not None or s.end is not None for s in project.shots),
            '硬时间轴不使用隐式剪辑、变速、source 窗口或镜头转场；先按任务原速取段固化为 source，转场走代码路由')


def played_seconds(shot, info, project):
    unchanged_playback(project)
    return info['frames'] / project.render.fps


def dependency(task, execution, project):
    clips = []
    for sid in task['coverage']:
        path = media_for_shot(sid, project, execution)
        clips.append({'shot': sid, 'file': str(path), 'sha256': fingerprint(path),
                      'seconds': played_seconds(shot_map(project)[sid], probe(path), project)})
    return {'clips': clips, 'spec': task['spec']}


def background(task, execution, project):
    require(task['route'] == 'code' and not task['standalone'], '只有有底片的代码页需要准备 background')
    # 底片依赖必须先真实交回，不能从未完成的生成意图猜版本或长度。
    available = tasks(execution)
    for sid in task['coverage']:
        key = next(p + sid for p in PRODUCED if p + sid in available)
        verify_output(available[key], execution, project)
    dep = dependency(task, execution, project)
    root = Path(execution['canvas']).parent / 'assets/code' / task['page']
    root.mkdir(parents=True, exist_ok=True)
    target = root / 'bg.mp4'
    require(not target.exists(), f'底片已存在：{target}；输入变化时移走本页旧底片及 inputs.json，再准备，不覆盖采用版本')
    argv = ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-n']
    filters, concat = [], []
    for n, clip in enumerate(dep['clips']):
        argv += ['-i', clip['file']]
        info, seconds = probe(clip['file']), clip['seconds']
        spec = task['spec']
        filters.append(f'[{n}:v]setpts=PTS-STARTPTS,fps={spec["fps"]},'
                       f'scale={spec["width"]}:{spec["height"]}:force_original_aspect_ratio=increase,'
                       f'crop={spec["width"]}:{spec["height"]},setsar=1[v{n}]')
        if info['audio']:
            filters.append(f'[{n}:a]asetpts=PTS-STARTPTS,'
                           f'aresample=48000,aformat=channel_layouts=stereo,apad,atrim=duration={seconds}[a{n}]')
        else:
            filters.append(f'anullsrc=r=48000:cl=stereo,atrim=duration={seconds}[a{n}]')
        concat.append(f'[v{n}][a{n}]')
    filters.append(''.join(concat) + f'concat=n={len(concat)}:v=1:a=1[v][a]')
    argv += ['-filter_complex', ';'.join(filters), '-map', '[v]', '-map', '[a]', '-c:v', 'libx264',
             '-crf', '16', '-c:a', 'aac', str(target)]
    subprocess.run(argv, check=True)
    write(root / 'inputs.json', {'task_signature': task['signature'], 'dependency': dep,
                                'bg_sha256': fingerprint(target)})
    print(f'底片已准备：{target}；有台词时继续用 vk asr 取得 bg.asr.json')


def verify_page_inputs(task, execution, project):
    if task['standalone']:
        return None
    root = Path(execution['canvas']).parent / 'assets/code' / task['page']
    meta = read(root / 'inputs.json')
    dep = dependency(task, execution, project)
    require(meta['task_signature'] == task['signature'] and meta['dependency'] == dep,
            f"{task['id']} 底片输入或剪辑已变，重新准备本页底片、词时间与页面")
    bg = root / 'bg.mp4'
    require(meta['bg_sha256'] == fingerprint(bg), f"{task['id']} bg.mp4 与准备记录不一致")
    if any(spoken_by(shot_map(project)[sid]) for sid in task['coverage']):
        require((root / 'bg.asr.json').is_file(), f"{task['id']} 缺本页底片的词时间 bg.asr.json")
        meta['asr_sha256'] = fingerprint(root / 'bg.asr.json')
    return meta


def page_evidence(task, execution):
    """精修页的交回证据：本页拆解与同帧对照，产物和判定按 routes/code-precise.md 的「交回」。"""
    out = Path(execution['routes']).resolve().parent / 'vb' / task['page']
    breakdown = out / 'breakdown.json'
    require(breakdown.is_file(),
            f"{task['id']} 是精修页，缺本页拆解 {breakdown}：先按 routes/code-precise.md 把拆解与对照做完")
    doc = read(breakdown)
    require(doc.get('scenes') and doc.get('effects'),
            f'{breakdown} 没有场景或效果事件：本页动效参数要来自这份拆解')
    timeline_page = out / 'timeline.html'
    require(timeline_page.is_file(), f'缺 {timeline_page}：拆解完要渲染时间线页留档')
    check = out / 'check'
    shots = sorted(p.name for p in check.rglob('*') if p.suffix in ('.png', '.jpg')) if check.is_dir() else []
    require(shots, f'{check} 里没有同帧对照图：本页每个状态要和原片同一时刻对上，图统一放这里')
    return {'breakdown': str(breakdown), 'breakdown_sha256': fingerprint(breakdown),
            'timeline': str(timeline_page), 'timeline_sha256': fingerprint(timeline_page),
            'checks': shots}


def selection_inputs(task, selection):
    require([p.get('member') for p in selection['parts']] == [p['member'] for p in task['timing']['parts']],
            '选段须按任务顺序覆盖每个原片成员')
    source = local(selection['source'])
    parts, previous_end = [], 0
    for pick, target in zip(selection['parts'], task['timing']['parts']):
        start = pick.get('start_frame')
        length = target['frames'][1] - target['frames'][0]
        require(type(start) is int and start >= previous_end, '起帧须用输出局部整数帧，按顺序取段且不重复素材')
        previous_end = start + length
        require(isinstance(pick.get('observation'), str) and pick['observation'].strip(),
                '逐成员记录动作完成、构图/机位、边界和声画核对结果；不能只写时长够了')
        evidence = {}
        for key in ('reference_evidence', 'output_evidence'):
            path = local(pick[key])
            require(path.suffix.lower() in ('.png', '.jpg', '.jpeg', '.webp'), '选段证据须为实际连续帧拼图文件')
            evidence[key] = {'file': str(path), 'sha256': fingerprint(path)}
        parts.append({**pick, **evidence, 'end_frame': start + length, 'target_frames': target['frames']})
    maps = []
    for name in selection.get('maps', []):
        path = local(name)
        mapping = read(path)
        require(mapping.get('kind') in ('align', 'window') and mapping.get('source_frames', 0) > 0,
                'ref 映射须为执行器实际输出的 align/window JSON')
        maps.append({'file': str(path), 'sha256': fingerprint(path)})
    require(task['route'] != 'ref' or maps, 'ref 须留存实际输入/裁回映射；映射只定位，实际动作和切点仍须看图')
    return {'source': str(source), 'source_sha256': fingerprint(source), 'parts': parts, 'maps': maps}


def conform(task, execution, selection_file, out):
    require(task['role'] != 'music', '配乐不走视频取段')
    selection_file = str(local(str(selection_file)))
    selection = read(selection_file)
    inputs = selection_inputs(task, selection)
    require(inputs['source_sha256'] != fingerprint(local(read(execution['routes'])['source']['path'])),
            '不能把原片当作复刻素材裁切')
    raw_info = probe(inputs['source'])
    if task['id'].startswith('gen:'):
        require(4 - .05 <= raw_info['duration'] <= 15 + .05, '生成原始素材须为 4–15 秒；不是成片占用时长')
    lengths = [p['end_frame'] - p['start_frame'] for p in inputs['parts']]
    info = timeline.crop(inputs['source'], out, task['spec'],
                         [p['start_frame'] for p in inputs['parts']], lengths)
    write(Path(out).with_suffix('.timeline.json'), {'task_signature': task['signature'], 'inputs': inputs,
          'selection_file': str(local(selection_file)), 'selection_sha256': fingerprint(selection_file),
          'output_sha256': fingerprint(out), 'info': info})
    print(f'原速取段完成：{out}；{sum(lengths)} 帧，逐成员硬切；采用并 receive 后才算交回')


def verify_selection(task, path):
    meta_path = path.with_suffix('.timeline.json')
    meta = read(meta_path)
    require(meta['task_signature'] == task['signature'] and meta['output_sha256'] == fingerprint(path),
            f"{task['id']} 裁切记录与当前任务/产物不一致")
    selection_file = local(meta['selection_file'])
    require(meta['selection_sha256'] == fingerprint(selection_file)
            and meta['inputs'] == selection_inputs(task, read(selection_file)),
            f"{task['id']} 选段证据或原素材已变")
    return {'file': str(meta_path), 'sha256': fingerprint(meta_path)}


MEASURE_FIELDS = ('bpm', 'segment_s', 'effective_s')


def measure_of(task, path):
    """配乐生成后的实测记录：速度、有效音乐长度，以及与原片的音色差距。"""
    data = read(path)
    require(data.get('task_signature') == task['signature'],
            f"{task['id']} 的实测记录不是这一版任务测的（段长或风格已变），重新生成并重测")
    missing = [k for k in MEASURE_FIELDS if k not in data]
    require(not missing, f"{task['id']} 实测记录缺 {missing}：写 bpm、segment_s、effective_s")
    require(float(data['effective_s']) >= min(float(data['segment_s']), MUSIC_ONESHOT_S) - .05,
            f"{task['id']} 有效音乐 {data['effective_s']}s 短于可用长度 "
            f"{min(float(data['segment_s']), MUSIC_ONESHOT_S):g}s：成片这段会留空档，按更长的 duration 重新生成")
    return {'file': str(local(path)), 'sha256': fingerprint(local(path))}


def receive(task, execution, project, file, entry=None, issue='', url=None, measure=None):
    if task.get('role') == 'music':
        require(isinstance(url, str) and url.startswith(('http://', 'https://')),
                f"{task['id']} 要交回生成的远程音频地址（--url）：平台渲染不读本地音频")
        require(measure, f"{task['id']} 要交回实测记录（--measure）：速度、有效长度与音色差距交付时要用")
        record = {'state': 'completed', 'task_signature': task['signature'], 'url': url, 'issue': issue,
                  'measure': measure_of(task, measure)}
        if file:   # 生成元数据留档，便于核对模型与时长
            meta = local(file)
            record.update(file=str(meta), sha256=fingerprint(meta))
        execution['outputs'][task['id']] = record
        return
    path = local(file)
    info = probe(path)
    sha = fingerprint(path)
    require(sha != fingerprint(local(read(execution['routes'])['source']['path'])), '不能把参考原片或其原样副本作为复刻交回')
    record = {'state': 'completed', 'task_signature': task['signature'], 'file': str(path),
              'sha256': sha, 'issue': issue}
    length = task['timing']['frames'][1] - task['timing']['frames'][0]
    timeline.exact(info, task['spec'], length, task['id'])
    if task['id'].startswith(('gen:', 'edit:')):
        record['selection'] = verify_selection(task, path)
    if task['role'] == 'page':
        require(entry and Path(entry).suffix == '.html', '代码页须同时交回实际 HTML 源码和渲染视频')
        html = local(entry)
        require(all(sha != r.get('sha256') for tid, r in execution['outputs'].items() if not tid.startswith('code:')),
                '不能把生成底片或真实素材原样登记为代码页视频；须交回对应 HTML 的实际渲染产物')
        record.update(entry=str(html), entry_sha256=fingerprint(html),
                      page_inputs=verify_page_inputs(task, execution, project))
        if task['tier'] == 'precise':
            record['page_evidence'] = page_evidence(task, execution)
        spec = task['spec']
        require(all(abs(info[k] - spec[k]) < .01 for k in ('width', 'height', 'fps')) and not info['audio'],
                '代码页须为成片宽高、帧率的无音轨视频')
    elif task['id'].startswith('edit:'):
        if 'dialogue' in task:
            voice_contract(task, shot_map(project)[task['shot']])
    elif task['id'].startswith('gen:'):
        shot = shot_map(project).get(task['shot'])
        require(shot is not None, f"画布缺生成意图 Shot {task['shot']}")
        if task['route'] == 'replica':
            reference_contract(task, shot)
        voice_contract(task, shot)
        record['intent'] = intent(shot, project)
    execution['outputs'][task['id']] = record


def verify_output(task, execution, project):
    record = execution['outputs'].get(task['id'])
    require(record and record.get('state') == 'completed', f"{task['id']} 未完成或执行失败；不能组装出片")
    require(record.get('task_signature') == task['signature'], f"{task['id']} 路由/成员/页面输入已变，重新按当前任务交回")
    if task.get('role') == 'music':
        require(record.get('url'), f"{task['id']} 没有交回远程音频地址")
        held = record.get('measure') or {}
        require(held.get('sha256') == fingerprint(local(held.get('file', ''))),
                f"{task['id']} 实测记录已改，重新交回")
        return
    path = local(record['file'])
    require(record['sha256'] == fingerprint(path), f"{task['id']} 交回文件已变，重新登记实际采用产物")
    if task['id'].startswith(('gen:', 'edit:')):
        require(record.get('selection') == verify_selection(task, path), f"{task['id']} 选段证据已变，重新取段交回")
    if task['role'] == 'page':
        require(record['entry_sha256'] == fingerprint(local(record['entry'])), f"{task['id']} 源码已改但未交回对应渲染产物")
        require(record['page_inputs'] == verify_page_inputs(task, execution, project), f"{task['id']} 页面输入已变")
        if task['tier'] == 'precise':
            require(record.get('page_evidence') == page_evidence(task, execution),
                    f"{task['id']} 精修页的拆解或对照已变：重新拆解、重出页面并重新交回")
    else:
        shot = shot_map(project).get(task['shot'])
        require(shot is not None, f"画布缺 Shot {task['shot']}")
        require(media_for_shot(task['shot'], project, execution) == path, f"{task['id']} 交回产物未在对应 Shot.source 采用")
        if task['id'].startswith('edit:') and 'dialogue' in task:
            voice_contract(task, shot)
        if task['id'].startswith('gen:'):
            require(record['intent'] == intent(shot, project), f"{task['id']} 生成意图已改但未交回对应产物")
            if task['route'] == 'replica':
                reference_contract(task, shot)
            voice_contract(task, shot)
    return path


def check_loudness(project, execution):
    """成片响度对齐原片：画布 AudioPlan 的 loudnorm_i 要和路由表里原片的实测响度一致。"""
    doc = read(execution['routes'])
    lo = doc.get('loudness') or {}
    require('has_audio' in lo, '路由表缺 loudness.has_audio：重新 draft，成片响度按原片实测归一')
    target = lo.get('target')
    if not lo['has_audio']:
        return          # 原片没有音轨：成片也不该有声音，不比对响度
    require(target is not None, '路由表缺 loudness.target：重新 draft，成片响度按原片实测归一')
    mine = float(getattr(project.audio, 'loudnorm_i', -7.5))
    require(abs(mine - float(target)) <= 1,
            f'画布 AudioPlan(loudnorm_i={mine:g}) 要照原片响度写 {target} LUFS：'
            '默认 -7.5 LUFS 会把成片推得比原片响 7–8 dB，BGM 听着就冲')


def check_music(project, execution, planned):
    """一段配乐一条 BGM 段：地址和起止锚点要对得上交回记录。"""
    doc = read(execution['routes'])
    segs = (doc.get('music') or {}).get('segments') or []
    cues = list(project.audio.bgm)
    require(len(cues) == len(segs),
            f'画布 BGM 段 {len(cues)} 条，路由表 {len(segs)} 段：一段配乐一条 BgmCue，没有配乐就一条都不写')
    used = []
    for seg in segs:
        tid = 'bgm:' + seg['id']
        task, record = planned[tid], execution['outputs'][tid]
        (a0, a1) = task['anchor']
        hit = [c for c in cues if c not in used and str(c.asset) == record['url']]
        require(len(hit) == 1, f"{tid} 画布里没有用它交回的地址做 BGM 段：asset 要等于交回地址")
        cue = hit[0]
        used.append(cue)
        require(getattr(cue.start, 'shot', None) == a0['shot']
                and abs(float(getattr(cue.start, 'offset', 0)) - a0['offset']) <= .15,
                f"{tid} 起点要落在 {a0['shot']} 段首后 {a0['offset']:.2f}s（原片 {seg['window'][0]:.2f}s）")
        require(getattr(cue.end, 'shot', None) == a1['shot']
                and abs(float(getattr(cue.end, 'offset', 0)) - a1['offset']) <= .15,
                f"{tid} 终点要落在 {a1['shot']} 段尾前 {a1['offset']:.2f}s（原片 {seg['window'][1]:.2f}s）")
        require(cue.loop is not False,
                f'{tid} 要开循环：全片只生成一条（上限 {MUSIC_ONESHOT_S:g}s 一次），比成片短时靠循环铺满')
        require(abs(float(cue.level_dbfs) - float(seg['level_dbfs'])) <= .5,
                f"{tid} 画布 level_dbfs={cue.level_dbfs} 要照路由表的 {seg['level_dbfs']} 写："
                '这一条 BGM 的响度按原片伴奏量出来的值垫，乱写会把口播压住')


def check(execution, project):
    planned = tasks(execution)
    require(not set(execution['outputs']) - set(planned), '交回记录含已不在当前路由中的任务，明确清理旧记录再组装')
    by_shot, fx = shot_map(project), {f.id: f for f in project.fx}
    require(len(by_shot) == len(project.shots) and len(fx) == len(project.fx), '画布 Shot/Fx id 重复')
    overlay_shots = {f.data.get('shot') for f in project.fx if f.kind == 'broll' and f.data.get('shot')}
    require([s.id for s in project.shots if s.id not in overlay_shots] == [u['id'] for u in execution['units']],
            '最终主时间轴的镜头与 units 顺序/成员不一致，存在漏镜、增镜或跨路由替换')
    expected_shots = {u['id'] for u in execution['units']} | {t['shot'] for t in planned.values() if t['role'] == 'overlay'}
    require(set(by_shot) == expected_shots, '画布有未派生的生成/素材镜头，或缺叠层镜头')
    page_fx = {t['page'] for t in planned.values() if t['role'] == 'page' and not t['standalone']}
    overlay_fx = {t['shot'] for t in planned.values() if t['role'] == 'overlay'}
    require({f.id for f in project.fx if f.kind == 'broll'} == page_fx | overlay_fx,
            '画布含未派生的覆盖素材或缺路由叠层，不能用额外 broll 遮掉已规划内容')
    doc = read(execution['routes'])
    spec = doc['spec']
    require(all(getattr(project.render, k) == v for k, v in spec.items()), '画布成片规格与正式路由不一致')
    unchanged_playback(project)
    routes_of = {g['route'] for g in doc['captions']['groups']}
    silent = any(t.get('audio', {}).get('speech') == 'silent' for t in planned.values())
    if silent:
        require(not project.audio.keep_source_audio and not any(spoken_by(s) for s in project.shots),
                '无人声编排须关源音轨且全部镜头不写台词；环境/动作音按独立音效处理')
    scripted = any(t.get('dialogue') for t in planned.values())
    platform = 'platform' in routes_of and not silent and scripted
    if platform:
        suppressed = {line['text'] for t in planned.values() for line in t.get('dialogue', [])
                      if t['captions'].get(line['caption']) != 'platform'}
        require(suppressed <= set(project.subtitle.suppress), '非平台字幕的目标台词须 suppress，避免底部重复出字')
    require(project.subtitle.enabled == platform, '默认字幕开关与正式字幕路由不一致：有字幕组走 platform 才开')
    for shot in project.shots:
        require(shot.subs == platform, f'{shot.id} 须显式指定后期字幕开关，不能让 source 默认自带字幕判断覆盖路由决策')
    verified = {tid: verify_output(task, execution, project) for tid, task in planned.items()}
    total_frames = 0
    for unit in execution['units']:
        owner = next(t for t in planned.values() if (t['role'] == 'page' and t['standalone']
                     and t['coverage'] == [unit['id']]) or (t['role'] in ('main', 'carrier') and t['shot'] == unit['id']))
        a, b = owner['timing']['frames']
        require(a == total_frames, f"{unit['id']} 成片帧区间不连续")
        info = probe(media_for_shot(unit['id'], project, execution))
        timeline.exact(info, spec, b - a, unit['id'])
        total_frames = b
    require(total_frames == timeline.frame_at(doc['source']['duration'], spec['fps']), '全片总帧数与原片目标时间轴不一致')
    for task in planned.values():
        path = verified[task['id']]
        if task['role'] == 'page':
            if task['standalone']:
                require(media_for_shot(task['coverage'][0], project, execution) == path,
                        f"{task['id']} 独立代码页没有放入主时间轴")
            else:
                f = fx.get(task['page'])
                require(f and f.kind == 'broll' and local(f.data.get('src'), project, execution['canvas']) == path,
                        f"{task['id']} 代码产物没有被同名页面特效采用，生成底片不等于代码完成")
                require(getattr(f.start, 'shot', None) == task['coverage'][0] and getattr(f.start, 'edge', None) == 'start'
                        and getattr(f.end, 'shot', None) == task['coverage'][-1] and getattr(f.end, 'edge', None) == 'end'
                        and f.duration is None and not f.data.get('offset'),
                        f"{task['id']} 没有按完整实际 Shot 边界覆盖")
        elif task['role'] == 'overlay':
            matches = [f for f in project.fx if f.kind == 'broll' and f.data.get('shot') == task['shot']]
            require(len(matches) == 1 and matches[0].id == task['shot']
                    and getattr(matches[0].start, 'shot', None) == task['host'],
                    f"{task['id']} 叠层未且仅一次挂到派生的承托镜头")
            a, b = task['timing']['frames']
            require(matches[0].end is None and matches[0].duration is not None
                    and abs(float(matches[0].duration) - (b - a) / spec['fps']) < .001
                    and not matches[0].data.get('offset'),
                    f"{task['id']} 叠层须从交回 source 的 0 开始，按准确成员预算覆盖")
    check_music(project, execution, planned)
    check_loudness(project, execution)
    print(f'组装前核对通过：{len(planned)} 项实际交回；主镜头与代码覆盖一致')
    for tid, output in execution['outputs'].items():
        if output.get('issue'):
            print(f'已完成产物的剩余偏差 {tid}：{output["issue"]}')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='command', required=True)
    d = sub.add_parser('draft'); d.add_argument('routes'); d.add_argument('--canvas', required=True); d.add_argument('-o', required=True)
    p = sub.add_parser('plan'); p.add_argument('execution'); p.add_argument('-o', required=True)
    b = sub.add_parser('background'); b.add_argument('execution'); b.add_argument('--task', required=True)
    t = sub.add_parser('conform'); t.add_argument('execution'); t.add_argument('--task', required=True)
    t.add_argument('--selection', required=True); t.add_argument('--out', required=True)
    r = sub.add_parser('receive'); r.add_argument('execution'); r.add_argument('--task', required=True)
    r.add_argument('--file', help='交回文件；配乐可省略，改用 --url 登记远程音频地址')
    r.add_argument('--url', help='配乐交回的远程音频地址（平台渲染不读本地音频）')
    r.add_argument('--measure', help='配乐生成后的实测记录 json（bpm / segment_s / effective_s）')
    r.add_argument('--entry'); r.add_argument('--issue', default='')
    f = sub.add_parser('fail'); f.add_argument('execution'); f.add_argument('--task', required=True); f.add_argument('--reason', required=True)
    c = sub.add_parser('check'); c.add_argument('execution')
    args = ap.parse_args(argv)
    try:
        if args.command == 'draft':
            draft(args.routes, args.canvas, args.o)
            return 0
        execution = read(args.execution)
        planned = tasks(execution)
        if args.command == 'plan':
            write(args.o, {'schema': 'rea-remake-v2.tasks/1', 'tasks': planned})
            print(f'已从正式路由与单元映射派生 {len(planned)} 项任务：{args.o}')
            return 0
        if args.command == 'fail':
            require(args.task in planned, '任务不在当前派生清单中')
            execution['outputs'][args.task] = {'state': 'failed', 'reason': args.reason}
            write(args.execution, execution)
            return 0
        if args.command == 'conform':
            require(args.task in planned, '任务不在当前派生清单中')
            conform(planned[args.task], execution, args.selection, args.out)
            return 0
        project = load_project(execution['canvas'])
        if args.command == 'check':
            check(execution, project)
        else:
            require(args.task in planned, '任务不在当前派生清单中')
            if args.command == 'background':
                background(planned[args.task], execution, project)
            else:
                receive(planned[args.task], execution, project, args.file, args.entry, args.issue,
                        args.url, args.measure)
                write(args.execution, execution)
                print(f'实际交回已登记：{args.task}')
        return 0
    except (ValueError, OSError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        print(f'未通过：{exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
