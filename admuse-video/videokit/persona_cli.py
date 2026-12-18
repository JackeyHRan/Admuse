"""人设CLI：直接读写工作区 data/personas_v2/ 下的本地人设库。"""
from __future__ import annotations
import json
import os
import sys
from pathlib import Path

from .model import VOICE_LANGS
from .personas import (AGE_BANDS, ETHNICITIES, TAG_FIELDS, PersonaLibrary, create_pair, result_view,
                       similar_personas, validate_spec)


def local_library(root: Path) -> PersonaLibrary:
    return PersonaLibrary(root)


def fetch_exact(root: Path, identifier: str, *, view: str | None = None) -> dict | None:
    """精确读一条档案；无 view 时保留 _local_images/_local_voice，输出视图时由 result_view 移除。"""
    if not identifier:
        return None
    data = local_library(root).get(identifier)
    if data and view is not None:
        data = result_view(data, view)
    if data is not None and (not isinstance(data, dict) or data.get('id') != identifier):
        raise ValueError(f'人设 {identifier} 的档案编号或格式不符')
    return data


def output(data, as_json):
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        rows = data if isinstance(data, list) else [data]
        for d in rows:
            print(f"{d['id']}  {d['name']}  [{d['status']}]  {d.get('age_band', '')} · {d.get('occupation', '')}")
            print('  纯角色参考：' + d['images']['ref_sheet'])
            print('  口播场景参考：' + d['images']['full_scene'])
            ref = d.get('reference_voice')
            print('  当前图片：' + d['file'])
            if ref:
                print(f"  参考音色：{ref['file']}（{ref['seconds']:g}s，{ref['language']}）")
                print('  音色文本：' + ref['text'])
            if d['status'] == 'retired':
                print('  已停用：不进入默认检索，已有引用不受影响。')
    return 0 if data else 1


def _lookup(root: Path, args):
    options = dict(occupation=args.occupation or '', age_band=args.age_band or '',
                   ethnicity=args.ethnicity or '', gender=args.gender or '', age_min=args.age_min,
                   age_max=args.age_max, status=args.status, limit=args.limit)
    if args.get:
        data = fetch_exact(root, args.get, view=args.view)
    else:
        library = local_library(root)
        data = []
        for d in library.search(terms=args.terms, **options):
            library._verify(d['id'], d)
            data.append(result_view(d, args.view))
    if not data:
        print('[]' if args.json else '没有符合条件的人设；放宽条件或用 vk persona create 补缺。')
        return 1
    rc = output(data, args.json)
    if not args.get and len(data) >= args.limit:
        print(f'只列出前 {args.limit} 位，库里可能还有更多符合条件的人设；用外观/气质关键词加 --gender、--age-min/--age-max、'
              '--occupation 缩小范围，或加大 --limit 再看，不要只凭这一页判断“库里没有”。',
              file=sys.stderr if args.json else sys.stdout)
    return rc


def lookup(root: Path, args):
    try:
        return _lookup(root, args)
    except (ValueError, PermissionError, OSError) as error:
        print(f'人设检索未完成：{error}', file=sys.stderr)
        return 2


def similar_existing(root: Path, spec: dict) -> list[dict]:
    """按同性别、人种、年龄段拉取可用角色，再比气质设定与职业。"""
    filters = dict(gender=spec['gender'], ethnicity=spec['ethnicity'], age_band=spec['age_band'],
                   status='active', limit=200)
    candidates, offset = [], 0
    while True:
        page = local_library(root).search(**filters, offset=offset)
        candidates.extend(page)
        if len(page) < filters['limit']:
            return similar_personas(spec, candidates)
        offset += filters['limit']


def report_similar(name: str, hits: list[dict], as_json: bool) -> int:
    advice = ('先用 vk lookup persona --get <编号> --view full_scene --json 看图，合适就直接复用这位；'
              '确认都不合适（例如本片要露出特定外貌特征、同一画面需要另一张脸）时，在原命令末尾加 --force 再建。')
    if as_json:
        keys = ('id', 'name', 'gender', 'age', 'occupation', 'archetype', 'outfit', 'scene',
                'similarity', 'similar_reason')
        print(json.dumps({'created': False, 'similar': [{k: d.get(k) for k in keys} for d in hits],
                          'next': advice}, ensure_ascii=False, indent=2))
    lines = [f'没有新建「{name}」：人设库里已有很像的角色，应直接复用。']
    for d in hits:
        lines.append(f"  {d['id']}  {d['name']}（{d.get('gender', '')} {d.get('age') or ''}岁 · "
                     f"{d.get('occupation', '')}）{d.get('archetype', '')}")
        lines.append(f"    相似之处：{d['similar_reason']}")
    lines.append(advice)
    print('\n'.join(lines), file=sys.stderr)
    return 3


def _command(args):
    from .cli import _repo_root
    root = _repo_root()
    if args.action == 'create':
        job_text = args.job or os.environ.get('VK_JOB_ROOT')
        if not job_text:
            raise ValueError('创建人设须提供 --job（当前工单目录）')
        job = Path(job_text)
        if not job.is_absolute():
            job = root / job
        spec = {k: getattr(args, k) for k in ('name', 'desc', 'scene', 'voice_desc', 'age', 'gender', 'type', *TAG_FIELDS)}
        if not args.force:
            hits = similar_existing(root, validate_spec(spec))
            if hits:
                return report_similar(spec['name'], hits, args.json)
        publish = lambda spec, images: local_library(root).import_pair(spec, images, source=job)
        from .gen.rawgen import gen_image
        def generate(**kwargs):
            return gen_image(**kwargs, log=lambda text: print(text, file=sys.stderr))
        d = create_pair(root, job, spec, ref_sheet=args.ref_sheet, full_scene=args.full_scene,
                        reference=args.reference, publish=publish, generate=generate)
        return output(result_view(d, args.view), args.json)
    library = local_library(root)
    if args.action == 'tag':
        tags = {k: getattr(args, k) for k in TAG_FIELDS}
        d = library.update_tags(args.id, tags, args.note, expected_hash=args.expected_hash)
    elif args.action == 'voice':
        if getattr(args, 'clear', False):
            return output(result_view(library.clear_reference_voice(args.id), args.view), args.json)
        if not args.audio or not args.text:
            raise ValueError('设置参考音色须同时给 --audio 与 --text（逐字对应的文本）')
        audio = Path(args.audio)
        if not audio.is_absolute():
            audio = root / audio
        d = library.set_reference_voice(args.id, audio, args.text, language=args.language)
    else:
        d = library.set_status(args.id, args.status, args.note)
    return output(result_view(d, args.view), args.json)


def command(args):
    try:
        return _command(args)
    except (ValueError, PermissionError, OSError) as error:
        print(f'人设操作未完成：{error}', file=sys.stderr)
        return 2


def add_tag_arguments(parser):
    parser.add_argument('--archetype', required=True, help='身份设定+气质/风格一句话')
    parser.add_argument('--age-band', choices=AGE_BANDS, required=True)
    parser.add_argument('--ethnicity', choices=('', *ETHNICITIES), default='', help='人必填；非人留空，按设定不凭面孔猜')
    parser.add_argument('--occupation', default='', help='人必填；未知填未设定，不用主讲/街头/男性代替')
    parser.add_argument('--outfit', required=True, help='默认穿着；非人无装饰填无')


def add_parser(parent):
    p = parent.add_parser('persona', help='创建人设：一人一档，两图自动入库；原图复用只补缺图')
    sub = p.add_subparsers(dest='action', required=True)
    create = sub.add_parser('create', help='补缺并自动入库，入库即可用；返回编号和可引用图片路径')
    create.add_argument('--name', required=True)
    create.add_argument('--desc', required=True, help='外观短描述，建议具体身份+发型+服装')
    create.add_argument('--scene', required=True, help='人物所在口播环境')
    create.add_argument('--voice-desc', default='', help='需要口播时填写音色文本，不生成音频')
    create.add_argument('--type', default='human', help='human、animal、plant或具体物种')
    add_tag_arguments(create)
    create.add_argument('--gender', default='')
    create.add_argument('--age', type=int)
    create.add_argument('--job', help='当前工单目录（缺省读 VK_JOB_ROOT）')
    create.add_argument('--reference', default='', help='工单内旧身份图，补图时锁身份')
    create.add_argument('--ref-sheet', default='', help='工单内已有大脸/正面/斜背面板，原字节复用')
    create.add_argument('--full-scene', default='', help='工单内已有带人环境图，原字节复用')
    create.add_argument('--force', action='store_true',
                        help='库里已有相似角色时默认不新建并列出候选；看过候选确认不能复用时才加')
    status = sub.add_parser('status', help='改可用/停用')
    status.add_argument('id')
    status.add_argument('--status', choices=['active', 'retired'], required=True)
    status.add_argument('--note', required=True, help='改动的原因，例如两张图不合格或已重新核对')
    tag = sub.add_parser('tag', help='补齐/修正五个标签，不改变图片')
    tag.add_argument('id')
    add_tag_arguments(tag)
    tag.add_argument('--note', required=True, help='标注依据，职业无依据填未设定')
    tag.add_argument('--expected-hash', default='', help='查询返回的metadata_hash；并发修改时拒绝覆盖')
    voice = sub.add_parser('voice', help='给已有角色挂参考音色：一段人声 + 与它逐字对应的文本')
    voice.add_argument('id')
    voice.add_argument('--audio', help='音频文件；3–20s，会转成 24kHz 单声道')
    voice.add_argument('--text', help='这段音频的逐字稿（必须与音频内容一致）')
    voice.add_argument('--language', default='Chinese', choices=VOICE_LANGS)
    voice.add_argument('--clear', action='store_true', help='删掉参考音色')
    for s in (create, status, tag, voice):
        s.add_argument('--view', choices=['ref_sheet', 'full_scene'], default='ref_sheet')
        s.add_argument('--json', action='store_true')
        s.set_defaults(func=command)
