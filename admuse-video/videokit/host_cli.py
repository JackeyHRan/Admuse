"""宿主公共 CLI：文档、能力与资源读取。"""
from __future__ import annotations

import json
from pathlib import Path

from . import host


def doc_command(args) -> int:
    if args.list or not args.name:
        root = (host.library_root(host.workspace_root() or Path.cwd()) / 'samples/canvas'
                if args.skill == 'videokit' else host.resource_root() / 'docs')
        names = [str(p.relative_to(root)) for p in sorted(root.rglob('*.md'))]
        print('\n'.join(str(Path(name).with_name(host.DOC_NAMES.get(Path(name).stem, Path(name).stem) + '.md'))
                        if not args.skill else name for name in names))
    else:
        print(host.read_doc(args.name, skill=args.skill))
    return 0


def first_start_guide(workspace: Path) -> str:
    marker = workspace / '.vk' / 'first-start-shown'
    if marker.exists():
        return ''
    marker.parent.mkdir(parents=True, exist_ok=True)
    try:
        marker.touch(exist_ok=False)
    except FileExistsError:
        return ''
    try:
        return host.read_doc('first-start')
    except (OSError, ValueError):
        marker.unlink()
        raise


def first_start_command(args) -> int:
    guide = first_start_guide(host.workspace_root() or Path.cwd())
    if guide:
        print(guide, end='')
    return 0


def template_command(args) -> int:
    print(host.export_template(args.name, args.output))
    return 0


def capabilities_command(args) -> int:
    result = host.capabilities(probe=args.probe)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f'videokit {result["version"]}。')
        labels = {'render.video': '视频渲染', 'subtitle.detect': '字幕位置检测',
                  'subtitle.erase': '分段局部字幕擦除', 'subtitle.restore': '原位回贴字幕',
                  'library.sample': '样本检索',
                  'library.persona': '人设检索', 'library.bgm': '配乐检索', 'library.sfx': '音效检索',
                  'image.generate': '图片生成', 'video.generate': '视频生成', 'music.generate': '音乐生成',
                  'asr': '语音转写', 'asr.speakers': '转写说话人区分', 'tts': '配音', 'tts.voices': '音色检索'}
        print('当前环境的能力：' + '、'.join(labels.get(value, value) for value in result['capabilities']) + '。')
        print(result['note'])
        models = result.get('models')
        if models:
            from .gen.defaults import describe_models
            print('\n' + '\n'.join(describe_models(models)))
    return 0


def providers_command(args) -> int:
    """vk providers check：列出每个供应商通道是否配置好（只读环境变量与配置文件，零请求零计费）。"""
    from .providers import config
    rows = config.summary()
    mode = config.mode()
    from .providers import byo
    adapter = byo.selected()
    selected = adapter.CHANNEL['name'] if adapter else None
    if getattr(args, 'json', False):
        print(json.dumps({'mode': mode, 'byo_provider': selected, 'channels': rows}, ensure_ascii=False, indent=2))
    else:
        print(f'供应商模式：{mode}（VK_PROVIDER_MODE=tokenhub|byo；配置文件 {config.config_path()}）')
        if selected:
            print(f'BYO provider：{selected}（显式选择；失败不会自动回退 TokenHub）')
        for name, row in rows.items():
            mark = '✓' if row['configured'] else '✗'
            line = f'  {mark} {name:<13} {row["label"]}'
            if row['configured'] and row['base_url']:
                line += f'  → {row["base_url"]}'
            print(line)
            if not row['configured']:
                print(f'      缺：{", ".join(row["missing"])}')
                print(f'      {row["hint"]}')
        print('说明：这里只检查本地配置。用 thcli endpoint list 查看服务计费状态，'
              '开通步骤见 vk doc tokenhub。')
    need = 'tokenhub' if mode == 'tokenhub' else selected
    return 0 if need is None or rows[need]['configured'] else 1
