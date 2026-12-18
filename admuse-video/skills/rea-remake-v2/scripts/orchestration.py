#!/usr/bin/env python3
"""镜头合并后的脚本编排；不修改路由，不调用生成或渲染。

  orchestration.py draft execution.json --request-file request.txt -o orchestration.json
  # agent 填完 brief、共享输入、台词和各任务脚本
  orchestration.py check execution.json
  orchestration.py table execution.json > script-plan.md
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
import re
import sys

SCHEMA = 'rea-remake-v2.orchestration/1'
VOICE_NAMES = {'native': '画内开口（视频模型出声）', 'tts_broll': '画外旁白（配音合成）', 'silent': '无人声'}
SPEAKING = re.compile(r'\b(speaks?|speaking|talks?|talking|mouths?|says|saying|lip[- ]?sync)\b|开口|说话|说台词', re.I)
NEGATED = re.compile(r"(\b(not|no|never|without)|n't|不|没|未|别)\s*$", re.I)


def says(text):
    """这句画面描述有没有让人开口；否定写法（不出声、says nothing）不算。"""
    text = text or ''
    for m in SPEAKING.finditer(text):
        if NEGATED.search(text[:m.start()]) or re.match(r"\s*(nothing|no\b|wordless)", text[m.end():], re.I):
            continue
        return m
    return None


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def text(value, label):
    require(isinstance(value, str) and value.strip(), f'{label} 须写具体内容')


def snapshot(execution):
    return digest({'routes': read(execution['routes']), 'units': execution['units']})


def draft(execution, planned, request):
    """空字段是待编排，不复制原片描述冒充目标脚本。"""
    text(request, '初始需求')
    scripts = {}
    for tid, task in planned.items():
        if task['role'] == 'music':
            continue
        script = {'purpose': '', 'continuity': {'in': '', 'out': ''}, 'route_notes': '',
                  'beats': [{'member': m, 'picture': '', 'action': '', 'camera': '', 'assets': []}
                            for m in task['members']]}
        if task['route'] == 'ref':
            script['replacements'] = []
        if task['route'] == 'code' and task['role'] == 'page':
            script['components'] = [{'element': e['id'], 'content': '', 'assets': []}
                                    for item in task['items'] for e in item['elements']]
        scripts[tid] = script
    channels = [s.get('voice') for s in read(execution['routes'])['shots']]
    return {'schema': SCHEMA, 'input_signature': snapshot(execution),
            'brief': {'request': request, 'goal': '', 'preserve': [], 'changes': []},
            'assets': {}, 'audio': {'speech': 'silent' if set(channels) == {'silent'} else 'scripted',
                                   'music': '', 'sfx': ''}, 'dialogue': [], 'scripts': scripts}


def bind(execution, planned):
    """校验并把目标脚本附到结构任务；原片分析与目标内容各保留一份。"""
    doc = read(execution['orchestration'])
    require(doc.get('schema') == SCHEMA, f'编排 schema 须为 {SCHEMA}')
    require(doc.get('input_signature') == snapshot(execution),
            '正式路由或镜头合并已变；先确认变更授权，再重编排受影响的脚本，不继续旧任务')
    brief = doc['brief']
    text(brief.get('request'), '初始需求'); text(brief.get('goal'), '目标故事')
    for key in ('preserve', 'changes'):
        require(isinstance(brief.get(key), list), f'brief.{key} 须为列表')
        for value in brief[key]:
            text(value, f'brief.{key}')
    require(isinstance(doc.get('scripts'), dict), 'scripts 须按派生任务 id 登记')
    audio = doc['audio']
    require(audio.get('speech') in ('silent', 'scripted'), 'audio.speech 须为 silent 或 scripted')
    text(audio.get('music'), '全片配乐方向（不需要时写无）')
    text(audio.get('sfx'), '全片音效方向（不需要时写无）')
    assets = doc['assets']
    require(isinstance(assets, dict), 'assets 须按共享输入 id 登记')
    for aid, asset in assets.items():
        text(aid, '共享输入 id'); text(asset.get('kind'), f'{aid} 类型')
        text(asset.get('description'), f'{aid} 外观/事实说明')
        text(asset.get('source'), f'{aid} 实际文件或可核验来源')

    def references(ids, label):
        require(isinstance(ids, list) and all(isinstance(a, str) and a in assets for a in ids),
                f'{label} 引用了未登记的共享输入')
        return set(ids)

    route_doc = read(execution['routes'])
    main = {s['id']: s for s in route_doc['shots']}
    shot_voice = {sid: shot.get('voice') for sid, shot in main.items()}
    has_voice = any(v != 'silent' for v in shot_voice.values())
    require(audio['speech'] == ('scripted' if has_voice else 'silent'),
            '片级人声要和路由表的镜级通道一致：有画内开口或旁白镜写 scripted，全片无人声才写 silent')
    observed = (route_doc.get('speakers') or {}).get('turns') or []
    sp_map = (route_doc.get('speakers') or {}).get('map') or {}
    heard_by = {}   # 原片说话人 → 共享人物 id：音色一人一份

    def speaker_of(turn):
        """语段归谁：逐条改判优先，否则按声纹簇映射到的人。"""
        return turn.get('voice') or sp_map.get(turn.get('tool'))

    def clone_window(asset_id, asset):
        v = asset.get('voice')
        require(isinstance(v, dict), f'{asset_id} 的目标音色要写对象：{{"engine": "qwen3", "clone": {{"window": [起, 止]}}}}')
        require(v.get('engine') == 'qwen3', f'{asset_id} 的配音引擎写 qwen3')
        w = (v.get('clone') or {}).get('window')
        require(isinstance(w, list) and len(w) == 2 and all(isinstance(t, (int, float)) for t in w) and w[1] - w[0] >= 1.2,
                f'{asset_id} 的克隆参考要填原片里这个人一句台词的窗口（≥1.2 秒）')
        hits = [t for t in observed if min(w[1], t['end']) - max(w[0], t['start']) >= .5 * (w[1] - w[0])]
        who = sorted({speaker_of(t) for t in hits} - {None})
        require(len(who) == 1, f'{asset_id} 的克隆参考要落在同一个人的语段里（现在命中：{"、".join(who) or "没有台词"}）')
        require(heard_by.setdefault(who[0], asset_id) == asset_id,
                f'{who[0]} 的音色被 {heard_by[who[0]]} 和 {asset_id} 共用：一人一音色，不同人用不同的原片语段')
        return v

    for aid, asset in assets.items():   # 登记了音色的人物都要能落到原片某一个人的语段
        if asset.get('kind') == 'person' and asset.get('voice') is not None:
            clone_window(aid, asset)
    captions = {g['id']: g['route'] for g in route_doc['captions']['groups']}
    member_windows = {s['id']: [s['start'], s['end']] for s in route_doc['shots']}
    member_windows.update({o['id']: o['window'] for s in route_doc['shots'] for o in s.get('overlays', [])})
    dialogue = doc['dialogue']
    require(isinstance(dialogue, list), 'dialogue 须为列表')
    previous = -1
    for line in dialogue:
        member = line.get('member')
        require(member in main, '台词须属于原片主镜头成员，不挂叠层或新编号')
        w = line.get('window')
        shot = main[member]
        require(isinstance(w, list) and len(w) == 2 and all(isinstance(t, (int, float)) for t in w)
                and shot['start'] <= w[0] < w[1] <= shot['end'] and w[0] >= previous,
                '台词 window 须按顺序落在所属成员的原片窗口；它是事件映射依据，不是假定成片词时间')
        previous = w[0]
        speaker = assets.get(line.get('speaker')) or {}
        require(speaker.get('kind') == 'person', '台词 speaker 须为共享人物 id')
        clone_window(line['speaker'], speaker); text(line.get('text'), '目标台词')
        require(isinstance(line.get('vo'), bool), '台词 vo 须为布尔值')
        channel = shot_voice.get(member)
        require(channel != 'silent',
                f'{member} 的人声通道是无人声，不能承载台词；这镜要有人声就先在路由表把通道定成 native 或 tts_broll')
        require(line['vo'] is (channel == 'tts_broll'),
                f'{member} 的人声通道是{VOICE_NAMES.get(channel, "未定")}，这句台词的 vo 要写 '
                f'{"true（画外旁白）" if channel == "tts_broll" else "false（画内开口）"}')
        require(line.get('caption') is None or line['caption'] in captions, '台词 caption 须取正式字幕组或 null')
    scripted_tasks = {tid for tid, task in planned.items() if task['role'] != 'music'}
    require(set(doc['scripts']) == scripted_tasks, '脚本须一次且仅一次覆盖镜头合并后的全部派生视觉任务')
    result = copy.deepcopy(planned)
    for tid, task in result.items():
        if task['role'] == 'music':
            continue
        script = doc['scripts'][tid]
        require(not {'route', 'members', 'tier', 'page', 'coverage', 'carrier'} & set(script),
                f'{tid} 脚本不另定路由、成员、档位或覆盖')
        text(script.get('purpose'), f'{tid} 叙事作用'); text(script.get('route_notes'), f'{tid} 路由执行说明')
        for edge in ('in', 'out'):
            text(script['continuity'].get(edge), f'{tid} 衔接 {edge}')
        beats = script['beats']
        require([b['member'] for b in beats] == task['members'], f'{tid} beats 须保留合并后各成员的顺序与切点')
        used = set()
        for beat in beats:
            for key in ('picture', 'action', 'camera'):
                text(beat.get(key), f'{tid}/{beat["member"]} {key}（静止时明确写静止）')
            channel = shot_voice.get(beat['member'])
            said = says(beat.get('action'))
            require(not (said and channel != 'native'),
                    f'{tid}/{beat["member"]} 的人声通道是{VOICE_NAMES.get(channel, "未定")}，action 不能写开口'
                    f'（写成静默表演、注视或动作，人声由配音给），现在写了「{said.group(0) if said else ""}」')
            used |= references(beat.get('assets'), tid)
        if task['route'] == 'ref':
            replacements = script.get('replacements') or []
            require({r['target'] for r in replacements} == set(task['replace']),
                    f'{tid} 替换对象须与已定 replace 一致；多人同类对象分别列出')
            for replacement in replacements:
                text(replacement.get('original'), f'{tid} 原对象定位')
                used |= references([replacement.get('asset')], tid)
                require(assets[replacement['asset']]['kind'] == replacement['target'], f'{tid} 替换参考的类型不匹配')
        if task['route'] == 'code' and task['role'] == 'page':
            expected = [e['id'] for item in task['items'] for e in item['elements']]
            components = script.get('components') or []
            require([c['element'] for c in components] == expected, f'{tid} components 须覆盖原定全部元素，不漏动画组件')
            for component in components:
                require(isinstance(component.get('content'), str), f'{tid} 组件 content 须为文字；非文字组件可为空')
                used |= references(component.get('assets'), tid)
        owned = set(task['members']) if task['role'] not in ('page', 'overlay') else set()
        if task['role'] == 'page':
            owned = {m for u in execution['units'] if u['id'] in task['coverage'] for m in u['members']}
        lines = [line for line in dialogue if line['member'] in owned]
        require(not lines or not task.get('standalone'),
                f'{tid} 是无声视觉任务，不能承载台词；需说明与既定单元的冲突，不自行加声音任务')
        if task['role'] == 'page':
            for line in lines:
                if captions.get(line['caption']) == 'code':
                    require(any(item.get('caption') == line['caption'] and item['window'][0] <= line['window'][0]
                                and line['window'][1] <= item['window'][1] for item in task['items']),
                            f'{tid} 目标台词超出已定字幕叠层窗口；说明冲突，不扩覆盖')
        used |= {line['speaker'] for line in lines}
        task.update(brief=brief, script=script, dialogue=lines, assets={a: assets[a] for a in sorted(used)},
                    audio=audio.copy(), reference_windows={m: member_windows[m] for m in task['members']})
        task['reference_voices'] = task.get('voices', [])
        task['voices'] = sorted({line['speaker'] for line in lines})
        # 只把本任务引用的共享输入加入编排签名，不因无关输入改动使它失效。
        task['signature'] = digest({'routing': planned[tid]['signature'], 'script': script, 'dialogue': lines,
                                    'assets': task['assets'], 'speech': audio['speech']})
    return result


def table(doc, planned):
    print('# 合并后路由脚本\n')
    print(doc['brief']['request']); print('\n目标：' + doc['brief']['goal'])
    for key, label in [('preserve', '保留'), ('changes', '替换/改写')]:
        print(f'\n## {label}')
        for value in doc['brief'][key]:
            print('- ' + value)
    print('\n## 共享输入与声音\n')
    print('```json\n' + json.dumps({'assets': doc['assets'], 'audio': doc['audio']}, ensure_ascii=False, indent=2) + '\n```')
    for tid, task in planned.items():
        print(f'\n## {tid} · {task["route"]} · {task["role"]}\n')
        if task['role'] == 'music':
            print('配乐沿用正式路由的测量、窗口与风格，不另写目标脚本。')
            continue
        print('成员：' + ' / '.join(task['members']))
        if task['role'] == 'page':
            print(f'页面档位：{task["tier"]}；覆盖：' + ' / '.join(task['coverage']))
        print('```json\n' + json.dumps({'script': task['script'], 'dialogue': task['dialogue']},
                                         ensure_ascii=False, indent=2) + '\n```')


def main(argv=None):
    import execution as ex
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='command', required=True)
    d = sub.add_parser('draft'); d.add_argument('execution'); d.add_argument('--request-file', required=True); d.add_argument('-o', required=True)
    for command in ('check', 'table'):
        sub.add_parser(command).add_argument('execution')
    args = ap.parse_args(argv)
    try:
        execution = read(args.execution)
        planned = ex.route_tasks(execution)
        if args.command == 'draft':
            require(not Path(args.o).exists(), '编排已存在，读取后修改，不覆盖已执行版本')
            require(Path(execution['orchestration']).resolve() == Path(args.o).resolve(), '输出须为 execution.json 绑定的编排路径')
            ex.write(args.o, draft(execution, planned, Path(args.request_file).read_text(encoding='utf-8')))
            print(f'已起草 {len(planned)} 项合并后脚本；填完再 check：{args.o}')
        else:
            planned = bind(execution, planned)
            if args.command == 'table':
                table(read(execution['orchestration']), planned)
            else:
                print(f'脚本契约通过：{len(planned)} 项；还须人工核对需求、动作与跨路由衔接')
        return 0
    except (ValueError, OSError, KeyError, TypeError) as exc:
        print(f'未通过：{exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
