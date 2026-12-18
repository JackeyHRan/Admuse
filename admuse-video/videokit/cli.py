"""videokit.cli —— 唯一入口（Agent 只跑这个，不写脚本）"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

from .parallel import pmap
from .process import child_env


def _load_dotenv() -> None:
    """启动时加载仓库根 .env（KEY=VALUE，容忍 export 前缀/引号/注释）；
    只补缺不覆盖——真实环境变量优先。零依赖，不走 python-dotenv。"""
    if os.environ.get('VK_ISOLATED') == '1':
        return
    from .host import workspace_root
    explicit = workspace_root()
    candidates = (explicit / '.env',) if explicit else (Path.cwd() / '.env', _repo_root() / '.env')
    for candidate in dict.fromkeys(candidates):
        try:
            lines = candidate.read_text(encoding='utf-8').splitlines()
        except OSError:
            continue
        for line in lines:
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            if line.startswith('export '):
                line = line[7:].strip()
            key, sep, value = line.partition('=')
            if not sep:
                continue
            key, value = key.strip(), value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


def _studio_root() -> Path | None:
    """执行绑定注入的工作区根（STUDIO_ROOT）。Studio 服务端给每个执行进程都设了它
    （sandbox.environment()），本地 clone 由 scripts/vk 导出——所以这里不是人工维护的
    配置，而是“这次跑在哪个实例”的确定答案。只认里面有 .muse 的目录：宿主机上残留
    的旧值、或路径已失效时忽略，退到下面的路径判断。"""
    raw = os.environ.get('STUDIO_ROOT', '').strip()
    if not raw:
        return None
    root = Path(raw)
    return root if root.is_absolute() and (root / '.muse').is_dir() else None


def _lexical_repo_root(start: Path) -> Path | None:
    """按字面路径向上找 .muse（不跟软链）。production/assets 可能是软链，
    一上来就 resolve 会把仓库根认成另一套实例，所以字面优先。"""
    d = Path(os.path.abspath(start))
    for _ in range(12):
        if (d / '.muse').is_dir() or (d / 'production' / 'jobs').is_dir():
            return d
        if d.parent == d:
            return None
        d = d.parent
    return None


def _repo_root(start: Path | None = None) -> Path:
    """仓库根（决定 data/、assets/、人设库、工单台账查哪个实例）。

    优先用执行绑定显式给的工作区根（STUDIO_ROOT）；没有才从 start 向上找 .muse，
    先按字面路径、再跟软链，最后用 vk 包所在仓库根，cwd 只当兜底。

    包根兜底必须优先于 cwd：cwd 可能是包根（沙箱内 worker），它没有 data/
    与 production/，曾经导致 BGM resolve / publish 全部静默落空。

    字面路径优先的原因见 _lexical_repo_root；这也是这次人设图读错库的根因——
    开发模式把路径 canonical 化后，仓库根被认成了另一个实例。"""
    from .host import workspace_root
    explicit = workspace_root()
    if explicit is not None:
        return explicit
    bound = _studio_root()
    if bound is not None:
        if start is not None:
            local = _lexical_repo_root(start)
            if local is not None and local != bound:
                print(f'[vk] 注意：{start} 在另一个工作区 {local}，'
                      f'素材/人设/工单按当前工作区 {bound} 取', file=sys.stderr)
        return bound
    literal = _lexical_repo_root(start or Path.cwd())
    if literal is not None:
        return literal
    d = (start or Path(__file__)).resolve()
    for _ in range(12):
        if (d / '.muse').is_dir() or (d / 'production' / 'jobs').is_dir():
            return d
        d = d.parent
    pkg_root = Path(__file__).resolve().parent.parent   # vk 包根
    for _ in range(6):
        if (pkg_root / '.muse').is_dir():
            return pkg_root
        pkg_root = pkg_root.parent
    return Path.cwd()


def _work_dir(project, data_path: Path, override: str | None) -> Path:
    if override:
        return Path(override)
    env = os.environ.get('VK_WORK')
    if env:
        return Path(env) / project.job
    # 状态目录随画布文件走：画布文件名 == job（小写）时维持 .vk/<job>（历史兼容）；
    # 同工单多画布文件（如 j061gt.py GT 对齐版）按画布文件名隔离，防 ASR/takes 缓存串卡
    stem = data_path.stem
    key = project.job if stem.lower() == project.job.lower() else stem
    return data_path.resolve().parent / '.vk' / key


def _rel(p) -> str:
    """仓库内路径显示成仓库相对路径（输出短、可直接粘贴）；仓库外保持原样。"""
    try:
        return str(Path(p).resolve().relative_to(_repo_root(Path(p))))
    except (ValueError, OSError):
        return str(p)


def _load(data_path: str) -> tuple:
    from .story import load_project
    p = Path(data_path)
    if not p.exists():
        raise SystemExit(f'画布文件不存在：{p}')
    return load_project(p), p


def _runner(project, data_path: Path, args):
    from .gen.runner import Runner
    root = _repo_root(data_path)
    work = _work_dir(project, data_path, getattr(args, 'work', None))
    return Runner(project, repo_root=root, work=work,
                  dry_run=getattr(args, 'dry_run', False)), root, work


# ══════════════════════════════════════════════════════════════════════════
def cmd_ocrscan(args) -> int:
    """内嵌字幕扫描：每个 talk take 抽帧 OCR，与口播文案模糊比对（≥0.85 判命中）"""
    from .render.ocr import check_project
    project, path = _load(args.data)
    work = _work_dir(project, path, getattr(args, 'work', None))
    _inject_sources(project, _runner(project, path, args)[0])
    rep = check_project(project, _repo_root(path), work)
    return 3 if rep['hits'] else 0


def cmd_subtitle(args) -> int:
    """公共本地字幕处理，不提交生成、不调用模型擦除。"""
    from . import subtitles
    if args.action == 'detect':
        try:
            ranges = json.loads(Path(args.ranges).read_text()) if args.ranges else None
        except (ValueError, OSError):
            from .model import DataError
            raise DataError('处理区间文件不存在或不是有效 JSON；格式应为 [[start,end],…] 秒区间') from None
        plan = subtitles.detect(args.source, ranges=ranges, whole_clip=args.whole_clip,
                                output=args.out, sample_fps=args.sample_fps, max_samples=args.max_samples,
                                ocr_width=args.ocr_width, roi_top=args.roi_top, asr=args.asr)
        print(f'[subtitle] 检测计划：{args.out}，可信擦除窗口 {len(plan["regions"])} 个，'
              f'保留不确定文字 {len(plan["retained"])} 处')
        tracking = plan.get('temporal_refinement', [])
        good = sum(r['status'] == 'tracked' for r in tracking)
        if tracking:
            print(f'[subtitle] 可信行带逐帧字形跟踪 {good}/{len(tracking)}；'
                  '原声区间不扫描，不把整条底部持续填充')
            if good < len(tracking):
                print('[subtitle] 提示：部分字体无法可靠跟踪，仍用保守采样窗口，可能有首尾漏字；请换窗口或提高采样密度')
        return 0 if plan['regions'] else 3
    if args.action == 'erase':
        plan = subtitles.load_plan(args.plan)
        if not plan.get('temporal_refinement'):
            print('[subtitle] 提示：这是旧采样计划，未做逐帧字形跟踪；若有闪字，请对同一素材重新detect并使用新计划')
        out = subtitles.erase(args.source, plan, output=args.out)
        print(f'[subtitle] 局部边界填充完成：{out}；尺寸、帧数保持，音轨原样复制')
        return 0
    region = subtitles.region_from_plan(args.plan, span=args.span)
    print(json.dumps(list(region)))
    return 0


def cmd_new(args) -> int:
    job = args.job
    if not job:
        import secrets
        from datetime import datetime
        job = f'vk-{datetime.now():%y%m%d-%H%M}-{secrets.token_hex(2)}'
    if not args.out and not re.fullmatch(r'vk-\d{6}-\d{4}-[0-9a-f]{4}(?:-v\d+)?', job):
        raise SystemExit('新工单使用 vk-YYMMDD-HHMM-四位hex；运行 vk new 自动创建。指定文件位置用 --out。')
    from .host import jobs_root
    dst = Path(args.out) if args.out else jobs_root(_repo_root()) / job / f'{job.lower()}.py'
    if dst.exists():
        raise SystemExit(f'{dst} 已存在；请先读取再修改。')
    (dst.parent / 'assets').mkdir(parents=True, exist_ok=True)
    print(f'已准备任务目录：{dst.parent}\n画布待写入：{dst}\n'
          f'下一步：直接在此路径写入完整画布，然后 vk check "{dst}"')
    return 0


def _fx_placeholder(typ: type | tuple[type, ...]) -> str:
    """按字段类型给一个可粘贴的占位值。"""
    if isinstance(typ, tuple):
        typ = typ[0]
    return {str: "'…'", int: '0', float: '0.0', bool: 'True',
            list: '[…]', dict: '{…}'}.get(typ, "'…'")


def _fx_required(sp) -> str:
    """必填字段串（索引行用；无必填给 '-'）。"""
    req = [n for n, v in sp.schema.items() if v[1]]
    return ','.join(req) if req else '-'


def _fx_index_line(k: str) -> str:
    from .fx.registry import spec
    sp = spec(k)
    flag = '全屏 ' if sp.fullscreen else ''
    brief = sp.doc.split('；')[0].split('：')[0].split('（')[0]
    return f'  {k:<14} {sp.layer:<8}{flag:<4}必填 {_fx_required(sp):<24} {brief}'


def _explain_prompt(args) -> int:
    """画布每镜最终发给视频模型的提示词（只拼装，不下单）。"""
    from .gen.prompts import PromptError, build_prompt
    if not args.kind:
        print('用法：vk explain prompt <画布.py> [--shot S01]')
        return 1
    project, _path = _load(args.kind)
    shots = [s for s in project.shots if not s.source and s.kind != 'blank']
    if args.shot:
        shots = [s for s in shots if s.id == args.shot]
        if not shots:
            print(f'镜头 {args.shot} 不存在，或它用现成素材、不需要生成')
            return 1
    for s in shots:
        try:
            text = build_prompt(project, s)
        except PromptError as e:
            print(f'镜头 {s.id}：提示词拼不出来 —— {e}')
            continue
        if args.shot:
            print(text)
        else:
            print(f'{s.id:<8} {project.voice_mode(s):<9} {len(text.split()):>4} 词  '
                  f'{text.split("detailed_description:")[-1].strip()[:60]}…')
    if not args.shot:
        print('看某一镜的完整提示词：vk explain prompt <画布.py> --shot <镜头id>')
    return 0


def cmd_explain(args) -> int:
    """字段契约速查（真源实时生成不漂移）"""
    if getattr(args, 'domain', 'fx') == 'prompt':
        return _explain_prompt(args)
    if getattr(args, 'domain', 'fx') == 'data':
        from .schema_doc import classes, render_class, render_full, render_index
        if not args.kind:
            if getattr(args, 'full', False):
                print('\n\n'.join(render_full(c) for c in classes()))
            else:
                print(render_index())
            return 0
        try:
            print(render_full(args.kind) if getattr(args, 'full', False)
                  else render_class(args.kind))
        except KeyError as e:
            print(e.args[0])
            return 1
        return 0
    import random as _random
    from .fx.registry import ALIASES, spec, schema_table, categories, visible_fields, listed
    # 索引只列 Agent 默认可见的（未下架、未标 unlisted）；详情仍可 vk explain fx <kind> 查
    cats = {cid: (label, desc, tuple(k for k in ks if listed(k)))
            for cid, (label, desc, ks) in categories().items()}
    cat = getattr(args, 'cat', None)
    if getattr(args, 'list', False) or cat == 'all':
        for cid, (label, desc, _) in cats.items():
            print(f'{cid:<16} {label}：{desc}')
        return 0
    if cat:
        if cat not in cats:
            print(f'未知分类 {cat!r}（可用：' +
                  '、'.join(f'{cid}={v[0]}' for cid, v in cats.items()) + '）')
            return 1
        label, desc, ks = cats[cat]
        # 均匀曝光：同类内 kind 顺序每次调用随机洗牌（消除注册序/字母序带来的选型锚定）
        ks = list(ks)
        _random.shuffle(ks)
        print(f'【{label}】{desc}（详情：vk explain fx <kind>）')
        for k in ks:
            print(_fx_index_line(k))
        if not ks:
            print('  （该类特效暂不进索引：已下架或还在试接入；旧工单与样本仍可编译渲染，详情仍可 vk explain fx <kind> 查）')
        return 0
    if not args.kind:
        live = {cid: v for cid, v in cats.items() if v[2]}   # 全类下架的分类不占索引位
        total = sum(len(v[2]) for v in live.values())
        print(f'特效资产索引（{total} kind / {len(live)} 类；字段契约：vk explain fx <kind>；'
              f'只看一类：vk explain fx --cat <id>）')
        # 均匀曝光：分类与类内 kind 顺序每次调用随机洗牌——索引是全量清单，
        # 洗牌只改展示序不改内容；选型偏置（总挑第一个/眼熟的）由此打散
        cat_ids = list(live)
        _random.shuffle(cat_ids)
        for cid in cat_ids:
            label, desc, ks = live[cid]
            ks = list(ks)
            _random.shuffle(ks)
            print(f'\n【{label}】({cid}) {desc}')
            for k in ks:
                print(_fx_index_line(k))
        return 0
    sp = spec(args.kind)          # 未注册会 KeyError → 用友好报错包一层
    if args.kind in ALIASES:      # 下架/改名旧名：详情照旧可查，但明确指向现行名
        print(f'  旧名：{args.kind} 已下架，现行名是 {ALIASES[args.kind]!r}；'
              f'新工单请写 kind={ALIASES[args.kind]!r}（旧画布仍可编可渲）')
    ch = f"TSX 通道（原版组件）{sp.tsx}"
    print(f'═ {args.kind} ─ {sp.doc}')
    print(f'  通道: {ch} ｜ 层: {sp.layer}' + (' ｜ 全屏' if sp.fullscreen else ''))
    if sp.needs_assets:
        print(f'  资产字段（compile 自动转 file://）: {list(sp.needs_assets)}')
    if sp.beats:
        print(f'  内部节拍（锚点可用）: {list(sp.beats)}')
    # 均匀曝光：契约字段行每次调用随机洗牌（行自带 字段名/类型/必填/说明，自描述不碍查找），
    # 防填 data 时被固定表头前几行锚定、靠后字段长期低曝光；可粘贴示例 data 序与表同序。
    fields = visible_fields(sp)       # 下线字段不进表也不进示例（新工单看不到入口）
    _random.shuffle(fields)
    print(schema_table(args.kind, items=fields))
    data = ', '.join(f"'{n}': {_fx_placeholder(v[0])}" for n, v in fields)
    print('  可粘贴示例（占位值自己换）：')
    print(f"    Fx(id='xxx', kind='{args.kind}',")
    print(f"       start=word('S01', '词'), duration=Seconds(2.0),")
    print(f'       data={{{data}}}),')
    return 0


def cmd_check(args) -> int:
    from .guards import run_static_guards
    project, path = _load(args.data)
    root = _repo_root(path)
    rep = run_static_guards(project, repo_root=root, data_path=path)
    print(f'{project.job} · {project.title}')
    n_shots, n_talk = len(project.shots), len(project.talk_shots())
    bits = [f'镜头 {n_shots} 个' + (f'（口播 {n_talk} 个）' if 0 < n_talk < n_shots else ''),
            f'图片 {len(project.images)} 张' if project.images else '',
            f'特效 {len(project.fx)} 个' if project.fx else '',
            f'音效 {len(project.sfx)} 个' if project.sfx else '']
    print('  ' + '，'.join(b for b in bits if b))
    print(rep.render(verbose=getattr(args, 'verbose', False)))
    return 0 if rep.ok else 1


# ── 生成·异步三步（submit / jobs / collect）────────────────────────────
_ISOLATED_NEXT_STEP = {
    'submit': '宿主提供的任务工具（生成、渲染、发布一次做完）',
    'collect': '宿主提供的任务工具，它会自己取回生成结果；只想看进度用 vk jobs（只读）',
    'tts': '宿主提供的任务工具，它会自动合成配音',
}


def _refuse_isolated_remote(sub: str) -> None:
    """隔离沙箱内拒绝远端任务类命令：它们是宿主任务链的动作，在 bash 里直接跑会绕开
    任务卡/逐镜进度/收货与成片回传（不是安全边界，只防跑错路）。任务链自己经 run_vk
    注入 VK_TASK_CHAIN=1，不受影响。"""
    if os.environ.get('VK_ISOLATED') == '1' and os.environ.get('VK_TASK_CHAIN') != '1':
        raise SystemExit(
            f'vk {sub}：当前在宿主的隔离环境里（VK_ISOLATED=1），这条命令要交给宿主任务来跑；'
            '在 bash 里直接跑不会显示在任务卡上，也拿不到生成结果和成片回传。\n'
            f'  → 下一步：用 {_ISOLATED_NEXT_STEP[sub]}')


def _scope_list(raw: str | list[str] | None) -> list[str] | None:
    """--images / --shots 的点名列表（逗号、中文逗号、空白都算分隔）；空=没点名。"""
    values = [raw] if isinstance(raw, str) else (raw or [])
    return list(dict.fromkeys(x for value in values for x in re.split(r'[,，\s]+', value) if x)) or None


def _force_help(project, data: str) -> str:
    """--force 未点名时的可选清单（只列 id）+ 用法。重生成计费，范围只能靠点名表达。"""
    imgs = [im.name for im in project.images]
    shots = [s.id for s in project.shots if s.kind != 'blank']
    sourced = [s.id for s in project.shots if s.kind != 'blank' and s.source]
    out = ['[force] 强制重新生成必须指定要重生成哪些图片或镜头，这次没指定，已停止提交'
           '（没有下单、没有产生费用）。', '']

    if imgs:
        out += [f'可以强制重新生成的图片（{len(imgs)} 张）：', '  ' + '、'.join(imgs)]
    else:
        out.append('这张画布没有要生成的图片。')
    if shots:
        out += [f'可以强制重新生成的镜头（{len(shots)} 段）：', '  ' + '、'.join(shots)]
        if sourced:
            out.append('  用现成素材的段（强制重生成会丢掉素材）：' + '、'.join(sourced))
    else:
        out.append('这张画布没有要生成的镜头。')

    eg_img = f'--images {imgs[0]}' if imgs else '--images 场景名'
    eg_shot = f'--shots {shots[0]}' if shots else '--shots S01'
    out += ['', '重抽按张、按段计费，点名就会重生成（内容没改也换一版）：',
            f'  换一个视频镜头的随机结果：vk submit {data} {eg_shot}',
            f'  只重抽一张图：vk submit {data} {eg_img}',
            f'  图和镜头一起换：vk submit {data} {eg_img} {eg_shot}',
            f'  确认整单都要重抽：vk submit {data} --force --shots all --images all',
            '  先看某个对象已经出过哪些版本：vk takes <画布> <镜头 id>（图片加 --images <图名>）',
            '  完整的参数说明：vk submit --help',
            '不加 --force 时，改过的画布内容会自动重抽受影响的对象，没改的继续沿用。']
    return '\n'.join(out)


def _submit_scope(project, args) -> tuple[str | None, list[str] | None, list[str] | None]:
    """解析点名范围 → (报错文本, 图片名, 镜头 id)；报错非空时不许提交。

    --force 不点名等于把整单重新买一遍，只能靠点名表达范围：没点名就返回可选清单和
    用法，不猜意图、不默认全量。点名写错同样拦下（以前是静默忽略）。"""
    img_names = _scope_list(getattr(args, 'images', None))
    shot_ids = _scope_list(getattr(args, 'shots', None))
    all_imgs = [im.name for im in project.images]
    all_shots = [s.id for s in project.shots if s.kind != 'blank']
    if img_names == ['all'] or shot_ids == ['all']:
        if not args.force:
            return ('[submit] 整单重抽要显式确认：加 --force（如 --force --shots all）。\n'
                    '  只重抽部分对象直接点名 id 就行（点名即重抽）：--shots S12、--images STREET。'), None, None
    if img_names == ['all']:
        img_names = list(all_imgs)
    if shot_ids == ['all']:
        shot_ids = list(all_shots)
    if args.force and not img_names and not shot_ids:
        return _force_help(project, getattr(args, 'data', '') or '画布.py'), None, None
    if args.shots_only and img_names:
        return ('[submit] --shots-only 表示只抽视频、不补图，但这次点名了图片 '
                + '、'.join(img_names) + '。\n'
                '  图和镜头都要重生成：去掉 --shots-only；只补这几张图：去掉 --shots-only 和 --shots。'), None, None
    if args.images_only and shot_ids:
        return ('[submit] --images-only 表示只补图、不抽视频，但这次点名了镜头 '
                + '、'.join(shot_ids) + '。\n'
                '  图和镜头都要重生成：去掉 --images-only；只重抽这些镜头：去掉 --images-only 和 --images。'), None, None
    unknown = [n for n in img_names or [] if n not in set(all_imgs)]
    if unknown:
        return ('[submit] 画布里没有这些图片：' + '、'.join(unknown)
                + ('。可选：' + '、'.join(all_imgs) if all_imgs else '（这张画布没有图片）') + '。'), None, None
    blank = {s.id for s in project.shots if s.kind == 'blank'}
    unknown_shots = [i for i in shot_ids or [] if i not in set(all_shots)]
    if unknown_shots:
        hits = [i for i in unknown_shots if i in blank]
        rest = [i for i in unknown_shots if i not in blank]
        msg = []
        if hits:
            msg.append('、'.join(hits) + ' 是纯色保持段（kind="blank"），编译期合成，不需要生成')
        if rest:
            msg.append('画布里没有这些镜头：' + '、'.join(rest)
                       + ('。可选：' + '、'.join(all_shots) if all_shots else '（这张画布没有可生成镜头）'))
        return '[submit] ' + '；'.join(msg) + '。', None, None
    return None, img_names, shot_ids


def _not_regenerated(project, r, img_names, shot_ids, recs) -> list[str]:
    """点名了但这次没有重生成的对象 → 一句原因 + 下一步（否则「没反应」只能靠猜）。"""
    planned = {(t.kind, t.slot) for t in recs}
    imgs = {im.name: im for im in project.images}
    shots = {s.id: s for s in project.shots}
    ledger = getattr(r, 'ledger', None)

    def busy(name: str, kind: str) -> bool:
        try:
            return bool(ledger and ledger.slot_busy(name, kind))
        except Exception:  # noqa: BLE001 只影响提示文本
            return False

    out: list[str] = []
    for name in img_names or []:
        if ('image', name) in planned:
            continue
        im = imgs.get(name)
        if busy(name, 'image'):
            out.append(f'图片 {name} 正在生成中，这次不重复下单；等它完成（vk jobs）后再说 '
                       f'--images {name} 就会换一版')
        elif im is not None and im.file:
            out.append(f'图片 {name} 用的是直引文件（file={im.file}），文件没变就继续用当前文件；'
                       f'要换图得换文件内容或改成生成图')
        else:
            out.append(f'图片 {name} 没有重生成，它可能还在等依赖的图片；看 vk jobs 确认状态')
    for sid in shot_ids or []:
        if ('video', sid) in planned:
            continue
        s = shots.get(sid)
        if busy(sid, 'video'):
            out.append(f'镜头 {sid} 正在生成中，这次不重复下单；等它完成（vk jobs）后再说 '
                       f'--shots {sid} 就会换一版')
        elif s is not None and s.source:
            out.append(f'镜头 {sid} 用的是现成素材（source={s.source}），没有重生成；'
                       f'要重生成得先去掉画布里的 source')
        else:
            out.append(f'镜头 {sid} 没有重生成；看 vk jobs 确认状态')
    return out


def _ensure_tts(project, path: Path, root: Path, work: Path, *, log=print) -> None:
    """下单前把配音补齐：tts_ref 段要拿它当参考音，tts 段整条音轨就是它。

    幂等（台词、音色、逐句响度没变就复用已有文件），所以每个入口无脑调一次即可；
    以前只有 Studio 的任务链会先跑 vk tts，命令行/工具直接下单就会撞「配音还没合成」。
    """
    from .gen.tts import ensure_takes
    if not project.tts_beats():
        return
    takes, made = ensure_takes(project, work, repo_root=root,
                               asr_dir=_asr_dir(path, work), log=log)
    if made:
        head = '、'.join(made[:4]) + (f' 等 {len(made)} 句' if len(made) > 4 else '')
        log(f'[tts] 先补齐配音（{head}）：生成要用它当参考音/音轨')


def cmd_submit(args) -> int:
    """只下单不等待：任务写进 <work>/jobs/ledger.json 后立即返回。"""
    _refuse_isolated_remote('submit')
    project, path = _load(args.data)
    r, root, work = _runner(project, path, args)
    scope_err, img_names, shot_ids = _submit_scope(project, args)
    if scope_err:
        print(scope_err)
        return 2
    if args.force:
        all_imgs = [im.name for im in project.images]
        all_shots = [s.id for s in project.shots if s.kind != 'blank']
        parts = []
        if img_names:
            parts.append('图片全部（%d 张）' % len(img_names) if set(img_names) == set(all_imgs)
                         else '图片 ' + '、'.join(img_names))
        if shot_ids:
            parts.append('镜头全部（%d 段）' % len(shot_ids) if set(shot_ids) == set(all_shots)
                         else '镜头 ' + '、'.join(shot_ids))
        print('[force] 重抽已确认：' + '；'.join(parts) + ' 会重新生成（内容没改也换一版）')
    elif img_names or shot_ids:
        scope = []
        if img_names:
            scope.append('图片 ' + '、'.join(img_names))
        if shot_ids:
            scope.append('镜头 ' + '、'.join(shot_ids))
        print('[submit] 点名即重抽：' + '；'.join(scope)
              + ' 会重新生成（内容没改也换一版），其余对象按画布改动判断')
    print(f'[submit] 工单 {project.job}：开始提交生成')
    recs = []
    image_plan = [] if args.shots_only else r._plan_images_raw(img_names, force=args.force)
    video_plan = [] if args.images_only else r.plan_video(shot_ids, force=args.force)
    kinds = ['image'] if args.images_only else ['video'] if args.shots_only else None
    r.confirm_generation(image_plan, video_plan, kinds=kinds)
    if not args.shots_only:
        # 点名即重抽（runner 里 names 非空 = 重抽意图）；没点名就只按画布改动重抽
        recs += r.submit_images(names=img_names, force=args.force, plan=image_plan)
    if not args.images_only:
        _ensure_tts(project, path, root, work)
        recs += r.submit_shots(shot_ids, force=args.force, plan=video_plan)
    for line in _not_regenerated(project, r, img_names, shot_ids, recs):
        print(f'[submit] {line}')
    if not recs:
        if img_names or shot_ids:
            print(f'[submit] 没有新任务：点名的对象这次都没重生成，原因见上 → 看进度：vk jobs {path}')
        else:
            print(f'[submit] 没有新任务：所有镜头和图片都已有生成结果、画布内容没改；'
                  f'要重抽就点名 --shots/--images（点名即重抽）→ 看进度：vk jobs {path}')
    _warn_vault_orphans(r, project)
    if not recs:
        return 0
    if getattr(args, 'dry_run', False):
        for t in recs:
            if t.status == 'failed':
                print('  ' + _submit_row(t))
        print(f'[submit] 演练（--dry-run）：只拼了 {len(recs)} 项的提示词，没有真正提交生成')
        return 1 if any(t.status == 'failed' for t in recs) else 0
    for t in recs:
        print('  ' + _submit_row(t))
    pend = r.ledger.pending()
    print(f'[submit] {r.net_summary_line()}（工单汇总，本次有 {len(recs)} 项提交记录）')
    if pend:
        print(f'[submit] 已提交，还有 {len(pend)} 项还没完成（生成中或在排队/等待）'
              f' → 看进度：vk jobs {path}；取回结果：vk collect {path} --wait 600')
    else:
        print(f'[submit] 已提交，没有还在生成的任务 → 下一步：vk collect {path}')
    return 1 if any(t.status == 'failed' for t in recs) else 0


def _submit_row(t) -> str:
    """submit 逐项结果行（行首状态词供 Studio 摘要过滤：已提交生成 / 排队 / 失败 …）"""
    from .gen.runner import explain_error
    who = f'{"图片" if t.kind == "image" else "镜头"} {t.slot}'
    if t.status == 'failed':
        return f'失败 {who}（第 {t.attempt} 次尝试）：{explain_error(t.error)}'
    if t.status == 'queued' and t.kind == 'image':
        return f'已加入计划 {who}（运行 vk collect 时生成）'
    if t.status == 'queued':
        return f'排队 {who}：生成服务暂时没有空闲机器，vk collect 时自动重新提交（不是失败）'
    if t.status == 'blocked' and t.error:
        return f'暂缓 {who}：{t.error}'
    if t.status == 'blocked':
        return f'等待 {who}：在等它依赖的图片（{" ".join(t.deps)}）生成完，之后自动开始'
    if t.status == 'fetched':
        return f'已生成 {who}'
    return f'已提交生成 {who}（第 {t.attempt} 次尝试）'


def _ratio(text: str) -> float:
    num, _, den = text.partition('/')
    try:
        return float(num) / float(den) if den else float(num)
    except (ValueError, ZeroDivisionError):
        raise argparse.ArgumentTypeError(f'{text} 不是数字或分数（如 0.96、120/125）')


def cmd_beats(args) -> int:
    """音乐节拍/电平分析：时间口径与原生页面 DEMO.audio 相同，可直接写成页面能引入的 JS。"""
    import json as _json
    from dataclasses import asdict
    from . import beats as B
    from .render.audio import decode_source
    from .render.native import audio_source, is_bgm_id
    for name in ('at', 'from_', 'dur', 'duration'):
        v = getattr(args, name)
        if v is not None and v < 0:
            raise SystemExit(f'vk beats：--{name.rstrip("_")} 不能是负数')
    if args.rate <= 0:
        raise SystemExit('vk beats：--rate 必须是正数（与 DEMO.audio 的 rate 相同）')
    root = _repo_root()
    source = audio_source(args.src, Path.cwd(), root)
    if source is None:
        raise SystemExit(f'vk beats：BGM 编号 {args.src} 没有登记 → 用 vk lookup bgm 查准编号')
    if not source.startswith(('http://', 'https://')) and not Path(source).is_file():
        raise SystemExit(f'vk beats：找不到音频文件 {args.src}')
    try:
        samples = decode_source(source, sr=B.SR, channels=1, start=args.from_ or None,
                                duration=args.dur * args.rate if args.dur else None)
        result = B.analyze(samples, at=args.at, rate=args.rate, fps=args.fps, duration=args.duration)
    except Exception as error:  # noqa: BLE001 —— 下载/解码/分析失败都按素材问题报
        raise SystemExit(f'vk beats：分析 {args.src} 失败：{error}')
    if args.json:
        print(_json.dumps(asdict(result), ensure_ascii=False))
    else:
        shown = args.src if is_bgm_id(args.src) or len(args.src) < 60 else '…' + args.src[-50:]
        print(f'[beats] {shown}：成片里约 {result.bpm:g} BPM（每拍 {60 / result.bpm:.3f} 秒），'
              f'第 {result.start:g}–{result.end:g} 秒共 {len(result.beats)} 拍、{len(result.downbeats)} 个小节强拍')
        print(f'  前 8 拍：{", ".join(f"{t:.3f}" for t in result.beats[:8])}')
        if args.rate == 1 and abs(result.bpm - round(result.bpm)) > 0.05:
            print(f'  想卡整数速度可在 DEMO.audio 里写 rate: {round(result.bpm)}/{result.bpm:g}，再用同样的 --rate 重新分析')
    if args.js:
        out = Path(args.js)
        B.write_js(result, out, args.name)
        print(f'[beats] 已写入 {_rel(out.resolve())}：页面里用 <script src="assets/{out.name}"></script> 这样的相对页面路径引入后读 window.{args.name}'
              f'（beats/downbeats/strength 是成片秒数，level 是逐帧电平 0–1）')
    return 0


def cmd_jobs(args) -> int:
    """任务台账 + 后端实时状态。退出码：0=全部终态，1=仍有未终态任务。"""
    project, path = _load(args.data)
    r, _, _ = _runner(project, path, args)
    rows = r.jobs_status(refresh=not args.offline)
    if not rows:
        print(f'[jobs] 还没有生成记录（还没运行过 vk submit {path}）')
        return 0
    from .gen.runner import explain_error
    print(f'[jobs] {r.net_summary_line()}')
    print('  每次尝试的明细（对象 / 第几次 / 状态 / 已过分钟 / 说明）：')
    for x in rows:
        who = f'{"图片" if x["kind"] == "image" else "镜头"} {x["slot"]}'
        state = _JOB_STATE.get(x['status'], x['status'])
        live = ('查询失败' if x['live'].startswith('query-fail')
                else _LIVE_STATE.get(x['live'], x['live']))
        if live and live != state:
            state += f'（服务端：{live}）'
        note = ('生成完成' if x['status'] == 'collected'
                else explain_error(x['error']).splitlines()[0] if x['error'] else '')
        print(f'  {who:<14} 第 {x["attempt"]} 次  {state:<8} {x["age_min"]:>6} 分钟  {note}')
    pend = [x for x in rows if x['status'] not in ('collected', 'failed')]
    n_bad = sum(1 for x in rows if x['status'] == 'failed')
    que = [x['slot'] for x in rows if x['status'] == 'queued' and x['kind'] == 'video']
    blk = [x for x in rows if x['status'] == 'blocked']
    if que:
        print(f'[jobs] 排队：{len(que)} 个镜头在等生成服务空出机器（不是失败），'
              f'vk collect 时自动重新提交：{" ".join(que)}')
    if blk:
        print(f'[jobs] 等待：{len(blk)} 项在等它们依赖的图片：'
              + '；'.join(f"{x['slot']}" + (f"（{x['error']}）" if x['error'] else '')
                         for x in blk))
    if pend:
        print(f'[jobs] 还有 {len(pend)} 项没完成 → 取回结果：vk collect {path} --wait 600')
    bad = [x['slot'] for x in r.net_status()['rows'] if x['net'] == '需处理']
    if bad:
        print(f'[jobs] 失败：{len(bad)} 项需要处理（{" ".join(bad)}）→ 下一步：看上表的原因，'
              f'改好画布后重新运行 vk submit {path}（会自动开始新的一次尝试）')
    elif n_bad:
        print(f'[jobs] 之前有 {n_bad} 次尝试失败，都已重新生成或在自动重试，无需处理')
    return 1 if pend else 0


_JOB_STATE = {'queued': '排队中', 'blocked': '等依赖', 'submitted': '生成中',
              'pending': '待提交',
              'running': '生成中', 'fetched': '已下载', 'collected': '已完成',
              'failed': '失败'}
_LIVE_STATE = {'processing': '生成中', 'queued': '排队中', 'pending': '排队中',
               'running': '生成中', 'in_progress': '生成中', 'completed': '已完成',
               'failed': '失败', 'deleted': '已删除'}


def cmd_collect(args) -> int:
    """收货：查后端状态，completed 的拉回 → 后处理 → 入库。幂等，可反复跑。"""
    _refuse_isolated_remote('collect')
    project, path = _load(args.data)
    r, _, _ = _runner(project, path, args)
    if args.wait:
        print(f'[collect] 正在等待生成结果（最多 {args.wait} 秒，每 10 秒查一次）...')
        r.wait_collect(timeout=float(args.wait))
    else:
        r.collect()
    print(f'[collect] {r.net_summary_line()}（工单汇总）')
    rows = r.jobs_status(refresh=False)
    pend = [x for x in rows if x['status'] not in ('collected', 'failed')]
    bad = [x for x in r.net_status()['rows'] if x['net'] == '需处理']
    if pend:
        print(f'[collect] 还在跑：'
              + ' '.join(f'{"图片" if x["kind"] == "image" else "镜头"} {x["slot"]}' for x in pend)
              + f' → 稍后再运行本命令，或 vk collect {path} --wait 600 等它们完成')
    st = r.status()
    if st['pending']:
        print(f'[collect] 仍缺素材：镜头 {" ".join(st["pending"])} 还没有可用的视频')
    if pend or st['pending']:
        print('[collect] 口播核对和画面自带字幕检查尚未完成；素材就绪后会执行，渲染前也必须完成')
        return 1
    with r._timing(f'工单 {project.job}', '生成后口播与画面检查'):
        checks_ok = _post_checks(project, r, args)
    if bad or not checks_ok:
        print('[collect] 生成结果已保留，但仍有生成问题或必检未完成，不能直接渲染；请按上面的提示处理')
        return 1
    print('[collect] 全部就位：所有镜头都有可用的视频，口播核对和画面自带字幕检查已完成'
          ' → 下一步：vk render submit 渲染成片（想先看时间轴用 vk compile）')
    return 0


def _post_checks(project, r, args) -> bool:
    """按固定顺序输出检查，避免线程重定向 stdout 丢失或串报告。"""
    ok = True
    for label, fn, values in (
            ('口播核对', _report_asr_check, (project, r)),
            ('画面自带字幕检查', cmd_ocrscan, (args,))):
        try:
            fn(*values)
        except Exception as exc:
            ok = False
            print(f'[collect] {label}未完成，生成结果已保留，但不能当作检查通过'
                  f' → 修复后重跑 vk collect：{type(exc).__name__}: {exc}')
    return ok


def _asr_check_source(project, r, sh) -> Path | None:
    """复用画布的媒体解析；ASR 结果文件不是可识别的音视频。"""
    from .pipeline.compile import _resolve_source
    from .model import is_url_source
    from . import media
    source = sh.source or r.resolve_sources().get(sh.id)
    if not source:
        return None
    if is_url_source(source):
        # 只要声音：抽 16k 单声道音轨（不下载整片，也不做 720×1280@24 视频归一化）
        return media.fetch_url_audio_track(source, Path(r.ledger.work) / 'sources',
                                           start=sh.start, end=sh.end, log=print)
    return _resolve_source(source, project, r.repo_root)


def _report_asr_check(project, r) -> None:
    """报告 ASR 转写差异，不判定实际错读；字幕与词锚绑定由渲染检查。"""
    from .asr.pinyin import analyze, is_homophone_any_reading
    from .gen.tts import load_takes
    paths = r.asr_paths()
    work = r.ledger.work
    takes = load_takes(project, work, repo_root=r.repo_root) if project.tts_beats() else {}
    print('[saycheck] 比对 ASR 转写与脚本，仅供字幕绑定参考；文本差异不代表实际错读。')
    checked = differing = miss = homo = erhua = 0
    for sh in project.spoken_shots():
        src = None
        if project.voice_mode(sh) == 'tts_broll':
            beats = project.beats_of(sh.id)
            missing = [b.id for b in beats
                       if b.id not in takes or not takes[b.id].asr_text]
            if missing:
                print(f'[saycheck] 镜头 {sh.id} 的配音缺回听识别结果，口播核对未完成。')
                miss += 1
                continue
            got = ''.join(takes[b.id].asr_text for b in beats)
            p = None
        else:
            p = paths.get(sh.id)
        if project.voice_mode(sh) != 'tts_broll':
            if not p:
                p = Path(work) / 'asr' / f'{sh.id}.asr.json'
                try:
                    src = _asr_check_source(project, r, sh)
                    if src is not None:
                        p.parent.mkdir(parents=True, exist_ok=True)
                        r._asr(src, p, overwrite=p.exists() and src.stat().st_mtime > p.stat().st_mtime)
                except Exception as exc:
                    print(f'[saycheck] 镜头 {sh.id} 自动语音识别未完成：{exc}')
                    miss += 1
                    continue
                if not p.exists():
                    print(f'[saycheck] 镜头 {sh.id} 没有可用的语音识别结果，口播核对未完成；请取回素材后重试。')
                    miss += 1
                    continue
            try:
                d = json.loads(Path(p).read_text(encoding='utf-8'))
                got = ''.join(s.get('text', '') for s in (d.get('segments') or []))
            except Exception as e:
                print(f'  ! 镜头 {sh.id} 的语音识别结果读不出来（{type(e).__name__}: {e}）')
                miss += 1
                continue
        checked += 1
        rep = analyze(sh.id, project.text_of(sh), got)
        attn = []
        swaps = []
        for x in rep.divergences:
            if x.verdict == 'erhua':            # 儿化：孤「儿」插/删，读音正常（pinyin.analyze 已判）
                erhua += 1
            elif x.auto_writeback or (x.verdict == 'diff'
                                      and is_homophone_any_reading(x.script, x.asr)):
                homo += 1                           # 同音抖动：含多音字（的/地、弹/贪）
                swaps.append(f'{x.asr}→{x.script}')
            else:
                attn.append(x)
        if attn:
            differing += 1
            for x in attn:
                print(f'  · 镜头 {sh.id}：{x.description}，忽略文本差异。')
        elif swaps:
            print(f'  · 镜头 {sh.id}：只有同音字或等值数字写法差异（{" ".join(swaps)}），不用重新生成')
    print(f'[saycheck] 已比对 {checked} 个镜头：{differing} 个镜头有 ASR 转写差异，'
          f'{miss} 个镜头缺语音识别结果（已忽略同音字或等值数字写法 {homo} 处、儿化音 {erhua} 处）。')
    if miss:
        raise RuntimeError(f'{miss} 个镜头的语音识别或口播核对未完成，请补做后重试')
    print('[saycheck] 忽略 ASR 文本差异，继续渲染、交付；仅字幕或词锚无法绑定时由渲染报错。')


def _warn_vault_orphans(r, project) -> None:
    """vault 里有卡但画布文件没这个 shot → 重排 id 的味道，当场提醒（显式命名的机械保证）。"""
    try:
        rep = r.vault.crosscheck(project)
    except Exception:                                    # noqa: BLE001 —— 对账失败不挡下单
        return
    for row in rep['orphan_video']:
        if row['takes']:
            print(f"  ⚠ 镜头 {row['slot']} 已有 {row['takes']} 个生成结果，但画布里已经没有这个镜头 id"
                  f"（改过镜头编号？）—— 旧结果仍按原 id 保存着；把画布改回原 id 才能继续用它们，"
                  f"或运行 vk vault <画布> 查看对账")


def cmd_vault(args) -> int:
    """vault ↔ 画布文件对账 + 旧布局归并。孤儿槽（vault 有卡、数据没这 shot）= 重排 id 的味道。"""
    project, path = _load(args.data)
    r, _, work = _runner(project, path, args)
    if args.migrate:
        moved = r.vault.migrate('video') + r.vault.migrate('image')
        if moved:
            print(f'[vault] 已把旧目录结构里的 {len(moved)} 个文件整理成新结构（移动，不复制）：')
            for m in moved:
                print(f'  {m}')
        else:
            print('[vault] 没有需要整理的旧目录结构')
    rep = r.vault.crosscheck(project)
    print(f'[vault] 工单 {project.job}：核对生成结果和画布里的 id 是否对得上')
    for kind, rows, label in (('video', rep['video'], '镜头'),
                              ('image', rep['image'], '图片')):
        if not rows and not (kind == 'video' and rep['pending_video']):
            continue
        print(f'  {label}：')
        for x in rows:
            mark = '✓' if x['in_data'] else '⚠'
            extra = ''
            if not x['in_data']:
                extra = '  ← 画布里没有这个 id（改过编号？改回原 id，或确认不要这些结果）'
            elif x['takes'] == 0:
                extra = '  ← 只有记录，没有生成结果文件'
            print(f"    {mark} {x['slot']:<16} 生成结果 {x['takes']} 个，"
                  f"当前使用 {x['active'][:8] if x['active'] else '-'}{extra}")
        for sid in rep['pending_video']:
            print(f'    ·  {sid:<16} 还没有生成结果 ← 待生成（vk submit <画布> --shots {sid}）')
    if rep['orphan_video'] or rep['orphan_image']:
        print('  提示：镜头 id 用有意义的名字（S04b/hook2/…），中间加镜头就插一行新 id，'
              '不要给已有镜头重新编号（生成结果和词锚都按 id 对应）')
    return 0


def cmd_takes(args) -> int:
    project, path = _load(args.data)
    r, _, work = _runner(project, path, args)
    kind = 'image' if args.images else 'video'
    names = [args.slot] if args.slot else None
    slots = [slot for slot in r.vault.slots(kind)
             if (not names or slot.name in names) and slot.takes()]
    if not slots:
        print(f'没有可用的{"图片" if args.images else "视频"}生成结果'
              + (f'（{args.slot}）' if args.slot else ''))
    for slot in slots:
        act = slot.active()
        print(f'\n{slot.name}（{len(slot.takes())} 个生成结果，当前使用 '
              f'{act.tid[:12] if act else "-"}；→ 标记的是当前使用的）')
        for t in slot.takes():
            mark = '→' if act and t.tid == act.tid else ' '
            frames = t.meta.get('frames')
            extra = f'{frames / project.render.fps:.1f} 秒' if frames else ''
            sc = f'评分 {t.score}' if t.score is not None else ''
            print(f'  {mark} {t.tid[:12]} 第 {t.attempt} 次尝试 seed={t.seed} '
                  f'{extra} {sc} {" ".join(t.tags)} {t.note}'.rstrip())
            print(f'      {_rel(t.file)}')
    return 0


def cmd_pick(args) -> int:
    project, path = _load(args.data)
    r, _, _ = _runner(project, path, args)
    kind = 'image' if args.images else 'video'
    t = r.vault.slot(args.slot, kind).activate(args.take)
    print(f'{args.slot} 已改用生成结果 {t.tid[:12]}（第 {t.attempt} 次尝试，seed={t.seed}）\n'
          f'  {_rel(t.file)}\n'
          f'重新渲染（vk render submit）即生效，不用改画布文件')
    return 0


def cmd_score(args) -> int:
    project, path = _load(args.data)
    r, _, _ = _runner(project, path, args)
    kind = 'image' if args.images else 'video'
    t = r.vault.slot(args.slot, kind).annotate(
        args.take, score=args.value, tags=args.tag or None, note=args.note)
    print(f'{args.slot}/{t.tid[:12]} score={t.score} tags={t.tags} note={t.note}')
    return 0


def cmd_adopt(args) -> int:
    project, path = _load(args.data)
    r, _, _ = _runner(project, path, args)
    mapping = {}
    for item in args.pairs:
        if '=' not in item:
            raise SystemExit(f'参数要写成 SLOT=路径，收到 {item!r}')
        k, v = item.split('=', 1)
        mapping[k] = v
    res = r.adopt(mapping, kind='image' if args.images else 'video')
    return 1 if any(not x.ok for x in res) else 0


def _sentence_lines(data: dict) -> list[str]:
    """「几秒到几秒是哪句话」列表（JSON 里的 sentences），并行转写时按镜头顺序统一打印。"""
    sents = data.get('sentences') or []
    if not sents:
        return ['[asr] 该 JSON 是旧版（无句子级分句），加 --force 重跑即可带上'] if data.get('segments') else []
    lines = []
    if data.get('speakers'):
        lines.append('ASR 断句位置和说话人分离仅供参考，请以实际语义为准判断每句话的说话人。')
    lines.append(f'[asr] 句子（{len(sents)} 条）：')
    for s in sents:
        start, end = float(s['start']), float(s['end'])
        speaker = f'说话人 {s["speaker"]}  ' if s.get('speaker') else ''
        lines.append(f'   {start:>7.2f} → {end:>7.2f}  ({end - start:>5.2f}s)  {speaker}{s["text"]}')
    return lines


def _asr_media(src: str, *, force: bool, out: str | None, engine: str | None = None,
               provider: str | None = None, speaker_mode: str | None = None) -> int:
    """任意本地媒体 / http(s) URL → 带时间戳的 ASR sidecar。"""
    from . import media
    from .asr.tencent import ensure_asr
    from .model import is_url_source
    if is_url_source(src):
        root = Path(os.environ.get('VK_CACHE_ROOT') or 'runtime/asr')
        # 只抽音轨：远程视频动辄几十 MB，识别只需要声音
        p = media.fetch_url_audio_track(src, root / 'media', log=print)
        dest = Path(out) if out else root / 'asr' / f'{p.stem}.asr.json'
    else:
        p = Path(src).expanduser()
        p = p if p.is_absolute() else (Path.cwd() / p).resolve()
        if not p.exists():
            print(f'[asr] 找不到媒体：{p}')
            return 1
        dest = Path(out) if out else p.with_suffix('.asr.json')
    try:
        status = ensure_asr(p, dest, overwrite=force, engine=engine, provider=provider,
                            speaker_mode=speaker_mode, log=print)
    except Exception as e:                                   # noqa: BLE001
        print(f'[asr] {p.name} 失败：{e}')
        return 1
    try:
        data = json.loads(Path(dest).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        data = {}
    secs = (data.get('audio_duration') or 0) / 1000.0
    units = {'sentence': '句', 'mixed': '段'}.get(data.get('timing_granularity'), '词')
    count = len(data.get('segments') or [])
    print(f'[asr] {p.name}（{secs:.3f}s，{count} {units}，{status}）→ {dest}')
    if status == 'cached' and (provider or speaker_mode):
        print(f'素材 {p.name} 沿用了已有识别结果（{data.get("backend", "服务未知")}）；'
              '若要改用指定服务或说话人模式，请加 --force 重新识别。')
    if data.get('engine_switched_from'):
        print(f'[asr] 这段是英文内容，{data["engine_switched_from"]} 会把英文识别成近似中文音'
              f' → 已改用 {data.get("engine")} 重新识别')
    text = (data.get('text') or '').strip()
    if text:
        print(f'[asr] 文本：{text}')
    for line in _sentence_lines(data):
        print(line)
    return 0


def cmd_asr(args) -> int:
    """带时间戳的 ASR：画布 shot（take / 直引 / 远程 URL），或者任意媒体文件、URL。

    不需要画布：vk asr <视频|音频|URL> [-o 输出.json]（落 <媒体名>.asr.json 或缓存目录）
    """
    from .asr import provider as selected_provider
    selected_provider(args.provider)
    if Path(str(args.data)).suffix.lower() != '.py':
        if args.shots:
            print('[asr] 媒体/URL 模式不接受 shots（shots 只用于画布）')
            return 1
        return _asr_media(str(args.data), force=args.force, out=args.out, engine=args.engine,
                          provider=args.provider, speaker_mode=args.speaker_mode)
    if args.out:
        print('[asr] 画布模式的落点固定在 .vk/<work>/asr/<shot>.asr.json；-o 只用于媒体/URL 模式')
        return 1
    if args.engine:
        print('[asr] 画布模式的引擎跟画布的口播语种走；--engine 只用于媒体/URL 模式')
        return 1
    project, path = _load(args.data)
    r, _, work = _runner(project, path, args)
    want = set(args.shots) if args.shots else None
    if want:
        # 显式点名 = 就要这一段：不限 talk 镜（无台词的直引/生成段也转写）
        unknown = want - {s.id for s in project.shots}
        if unknown:
            print(f'[asr] 画布里没有这些镜：{", ".join(sorted(unknown))}')
            return 1
        targets = [s for s in project.shots if s.id in want]
    else:
        targets = project.talk_shots()
    if not targets:
        print('[asr] 没有可转写的镜（talk 镜为空；点名某镜：vk asr <画布> S01）')
        return 0
    def one(s) -> tuple[int, list[str]]:
        """转写一个镜头；返回 (退出码, 要打印的行)——各镜互不相干，并发跑，输出按镜头顺序打。"""
        if s.source:
            from . import media
            from .model import is_url_source
            from .pipeline.compile import _resolve_source
            p = _resolve_source(s.source, project, r.repo_root)
            if p is None:
                if is_url_source(s.source):
                    # 远程素材：临时物料化（同 compile 口径；work=共享 .vk/<job> 缓存复用；
                    # start/end 截取窗口同传，ASR 只转写窗口内）
                    p = media.fetch_url_source(
                        s.source, Path(work) / 'sources', fps=project.render.fps,
                        size=(project.render.width, project.render.height),
                        start=s.start, end=s.end, log=print)
                else:
                    p = Path(s.source)
                    p = p if p.is_absolute() else r.assets / s.source
            out = work / 'asr' / f'{s.id}.asr.json'
            if out.exists() and not args.force:
                return 0, [f'[asr] {s.id} 已有（--force 重跑）']
            out.parent.mkdir(parents=True, exist_ok=True)
            try:
                r._asr(p, out, overwrite=args.force, provider=args.provider,
                       speaker_mode=args.speaker_mode)  # noqa: SLF001
            except Exception as e:                               # noqa: BLE001
                return 1, [f'[asr] {s.id} 失败：{e}']
            lines = [f'[asr] {s.id} → {out}']
            try:
                lines += _sentence_lines(json.loads(Path(out).read_text(encoding='utf-8')))
            except (OSError, ValueError):
                pass
            return 0, lines
        act = r.vault.slot(s.id, 'video').active()
        if not act:
            return 0, [f'[asr] {s.id} 还没有素材，跳过']
        out = act.sidecar('clip.asr.json')
        if out.exists() and not args.force:
            return 0, [f'[asr] {s.id} 已有（--force 重跑）']
        try:
            r._asr(Path(act.file), out, overwrite=args.force, provider=args.provider,
                   speaker_mode=args.speaker_mode)  # noqa: SLF001
        except Exception as e:                                   # noqa: BLE001
            return 1, [f'[asr] {s.id} 失败：{e}']
        return 0, [f'[asr] {s.id} → {out}']

    rc = 0
    for item in pmap(one, targets, on_error='ignore'):
        if isinstance(item, BaseException):
            print(f'[asr] 转写失败：{item}')
            rc = 1
            continue
        code, lines = item
        rc = max(rc, code)
        for line in lines:
            print(line)
    return rc


def cmd_compile(args) -> int:
    from .pipeline.compile import compile_project
    from .gen.tts import load_takes
    from .guards import run_timeline_guards
    from .guards.base import Report
    from .guards.static import check_fx_bounds
    project, path = _load(args.data)
    # 先拦住设计坐标就出画的 FX，避免 compile 到一半才因别的错误炸掉、
    # 或者白跑 TTS/切镜后才发现浮卡 top 写到了画幅外。
    bounds = Report(check_fx_bounds(project))
    if not bounds.ok:
        print(bounds.render())
        return 1
    r, root, work = _runner(project, path, args)
    _inject_sources(project, r)
    _ensure_tts(project, path, root, work)
    tl = compile_project(project, repo_root=root, work=work,
                         asr_dir=_asr_dir(path, work), takes=load_takes(project, work, repo_root=root),
                         asr_sidecars=r.asr_paths())
    out = work / 'timeline.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(tl.to_json(), ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'[compile] 时间轴已生成：共 {tl.total_frames} 帧（{tl.total_seconds:.1f} 秒），'
          f'字幕 {len(tl.subs)} 行，特效/音效等事件 {len(tl.events)} 个')
    print(f'[compile] 已保存到 {_rel(out)}')
    for w in tl.warnings:
        print(f'  建议检查：{w}')
    rep = run_timeline_guards(project, tl)
    print(rep.render())
    return 0 if rep.ok else 1


_RENDER_ACTIONS = ('submit', 'status', 'wait', '_worker')


def cmd_render(args) -> int:
    """渲染成片，默认等待完成；可显式提交后台渲染。"""
    act = args.action
    if act not in _RENDER_ACTIONS:
        if args.data:
            raise SystemExit(f'vk render：位置参数多了（{act} {args.data}）—— '
                             f'用法 vk render submit|status|wait <data.py> [N]')
        act, args.data = 'submit', act          # 裸命令：vk render <data.py> = submit
    if not args.data:
        raise SystemExit('vk render：缺输入文件 —— vk render submit <data.py|index.html>')
    path = Path(args.data)
    native = path.suffix.lower() in ('.html', '.htm')
    if native:
        from .render.native import NativeDocument
        from .deliver import JOB_DIR_REL, JOB_GROUPS
        if not path.is_file():
            raise SystemExit(f'原生页面不存在：{path}')
        root = _repo_root(path)
        source = path.resolve()
        job = source.parent.name
        base = (root / JOB_DIR_REL).resolve()
        if source.is_relative_to(base):
            parts = source.relative_to(base).parts
            index = 1 if parts[0] in JOB_GROUPS else 0
            if len(parts) > index+1:
                job = parts[index]
        project = NativeDocument(job, path.stem, source_path=source)
        work = _work_dir(project, path, args.work)
    else:
        if getattr(args, 'audio', None) or getattr(args, 'workers', None):
            raise SystemExit('--audio/--workers 用于 HTML 输入；画布请使用自身的音轨与 RenderPlan')
        project, path = _load(args.data)
        r, root, work = _runner(project, path, args)
        _inject_sources(project, r)
    out = Path(args.out) if args.out else (work / f'{project.job}.mp4')
    if act == 'status':
        return _render_status(work, _render_run(args), verbose=getattr(args, 'verbose', False))
    if act == 'wait':
        if not args.wait_s:
            raise SystemExit('vk render wait 需要 秒数：vk render wait <data.py> 300')
        return _render_wait(work, args.wait_s, _render_run(args),
                            verbose=getattr(args, 'verbose', False))
    if act == '_worker':
        if not args.run:
            raise SystemExit('_worker 需要 --run <run 目录>')
        from .cpuslot import bind, unbind
        cores = bind(f'render:{Path(args.run).name}')
        # Studio 隔离 worker 继承服务端绑核；本地 worker 独立随机选择，允许撞槽。
        print('[render] 渲染开始', flush=True)
        try:
            return _render_worker(project, path, root, work, Path(args.run), out,
                                  keep=args.keep, skip_guards=args.skip_guards,
                                  audio=Path(args.audio).resolve() if getattr(args, 'audio', None) else None,
                                  workers=getattr(args, 'workers', None))
        finally:
            unbind(cores)
    return _render_submit(project, path, args, work, out, root)


def _render_run(args) -> Path | None:
    """status/wait 的 --run 指定；不指定则用最近一次提交的 run。"""
    return Path(args.run) if getattr(args, 'run', None) else None


# ── 渲染（默认前台；后台可用 status / wait）─────────────────────────
def _render_env() -> dict:
    """worker 子进程环境：保证 `python3 -m videokit` 可导入（同仓根入 sys.path）。"""
    pkg_root = str(Path(__file__).resolve().parent.parent)      # .../skills-wip/videokit
    env = child_env()
    env['PYTHONPATH'] = pkg_root
    return env


def _render_submit(project, path: Path, args, work: Path, out: Path, root: Path) -> int:
    from .gen.jobs import (render_log_file, render_pid_file, render_result_file,
                           pid_alive, read_pid, new_render_run, latest_render_run)
    from .media import MediaError, require_writable
    # 隔离沙箱内派不出守护进程：命令一返回，整个 PID 命名空间被回收，worker 随即被杀，
    # 只留一个空 run 目录。跑不起来就别开 run，直接给出能跑的那条路。
    background = args.background
    if os.environ.get('VK_ISOLATED') == '1' and background:
        raise SystemExit(
            'vk render：当前在隔离沙箱内（VK_ISOLATED=1），异步 submit 的 worker 会随即被杀，'
            '成片不会出。\n'
            '  宿主提供任务工具时用它渲染；\n'
            '  同步渲染：vk render submit <入口>')
    # 同工作空间已有在跑的渲染 → 只提醒不拦截：run 目录互相隔离，可并行
    #（多 Session 各自出片/出变体是合法需求，互不干扰）
    work = Path(work).resolve()
    # 输出预检在开跑之前：成片拷回时才发现写不进（只读盘 / 沙箱 ro-bind）要白跑一整趟渲染
    try:
        require_writable(Path(out) if args.out else work / f'{project.job}.mp4')
    except MediaError as exc:
        raise SystemExit(f'vk render：{exc}') from exc
    prev = latest_render_run(work)
    if prev is not None:
        pid = read_pid(prev)
        if pid is not None and pid_alive(pid) and not render_result_file(prev).exists():
            print('[render] 注意：这个工单已经有一次渲染在进行，本次会另外开一次，两次互不影响')
    run = new_render_run(work)
    # 默认输出也进 run 目录：两个 Session 并行渲染不会写同一个成片文件
    if not args.out:
        out = run / out.name
    argv = [sys.executable, '-u', '-m', 'videokit', 'render', '_worker', str(Path(path).resolve()),
            '--run', str(run), '--work', str(Path(work).resolve()),
            '--out', str(Path(out).resolve())]     # 默认 out 也显式传：worker 侧不再自算，保证落在 run 里
    if args.keep:
        argv.append('--keep')
    if args.skip_guards:
        argv.append('--skip-guards')
    if getattr(args, 'audio', None):
        argv += ['--audio', str(Path(args.audio).resolve())]
    if getattr(args, 'workers', None) is not None:
        argv += ['--workers', str(args.workers)]
    env = _render_env()
    env['VK_WORKSPACE_ROOT'] = str(root.resolve())
    logf = render_log_file(run)
    with logf.open('w') as stream:
        try:
            proc = subprocess.Popen(argv, stdout=stream, stderr=subprocess.STDOUT,
                                    start_new_session=background,
                                    cwd=str(Path(__file__).resolve().parent.parent), env=env)
        except OSError as exc:
            render_result_file(run).write_text(json.dumps(
                {'ok': False, 'error': f'无法启动渲染进程：{exc}'}), encoding='utf-8')
            return _render_status(work, run, verbose=args.verbose)
    render_pid_file(run).write_text(f'{proc.pid}\n')
    mode = '后台' if background else '前台'
    print(f'[render] {mode}渲染已启动 run={run.name} pid={proc.pid}', flush=True)
    print(f'  渲染日志：{_rel(logf)}')
    print(f'  成片将保存到：{_rel(out)}', flush=True)
    if not background:
        proc.wait()
        return _render_status(work, run, verbose=args.verbose)
    print(f'  → vk render wait {path} 600 等待完成，或用 vk render status {path} 查看进度')
    return 0


def _guard_report(logf: Path) -> tuple[list[str], str] | None:
    """从 render.log 抽渲染前检查的报告块（「检查通过/检查不通过」行到 traceback 前）"""
    from .guards.base import FAIL_HEAD, PASS_HEAD
    if not logf.exists():
        return None
    try:
        lines = logf.read_text(encoding='utf-8', errors='replace').splitlines()
    except OSError:
        return None
    for i in range(len(lines) - 1, -1, -1):
        if lines[i].startswith((FAIL_HEAD, PASS_HEAD)):
            block = lines[i:]
            for j, ln in enumerate(block):
                if ln.startswith('Traceback (most recent call last):'):
                    block = block[:j]
                    break
            return block, ('fail' if block and block[0].startswith(FAIL_HEAD) else 'pass')
    return None


def _print_fail_log(logf: Path, verbose: bool = False) -> None:
    """失败现场：默认打渲染前检查的报告（含怎么改）；--verbose 打全日志尾。
    非检查类失败（无报告行 / 检查通过后崩溃）兜底最后 30 行。"""
    rep = _guard_report(logf) if not verbose else None
    if rep is not None and rep[1] == 'fail':
        for ln in rep[0]:
            print(f'  | {ln}')
        print(f'  | （以上是渲染前检查的报告；完整报错加 --verbose 或看 {_rel(logf)}）')
    else:
        _tail(logf, n=100 if verbose else 30)


_EXC_HEAD = re.compile(r'^[A-Za-z_][\w.]*(?:Error|Exception):\s*')


def _render_status(work: Path, run: Path | None = None, verbose: bool = False) -> int:
    """退出码：0=成功 1=失败 2=进行中 3=未提交。默认看最近一次提交的 run。"""
    from .gen.jobs import (render_log_file, render_result_file, pid_alive,
                           read_pid, latest_render_run)
    run = run or latest_render_run(work)
    if run is None:
        print('[render] 这个工单还没有提交过渲染 → 下一步：vk render submit <画布>'
              + (f'（工作目录 {work}）' if verbose else ''))
        return 3
    tag = f'render:{run.name}' if verbose else 'render'
    res_f = render_result_file(run)
    if res_f.exists():
        d = json.loads(res_f.read_text(encoding='utf-8'))
        if d.get('ok'):
            secs = d.get('seconds')
            length = (f'（{float(secs):.1f} 秒）' if isinstance(secs, (int, float))
                      else f'（{d["frames"]} 帧）' if d.get('frames') else '')
            print(f'[{tag}] 成功 → {_rel(d["out"])}{length}')
            if d.get('export') and d['export'] != d['out']:
                print(f'  [render] 原始导出：{_rel(d["export"])}')
            if d.get('unpublished'):
                print('  [deliver] 本次仅导出。要登记 Studio 版本，请将画布和素材放在 '
                      'production/jobs/<工单号>/，并在同一工作区重新渲染。')
            if d.get('publish_error'):
                print(f'  [deliver] 发布到工单目录失败：{d["publish_error"]}')
            elif d.get('manifest'):
                print(f'  [deliver] 交付清单：{_rel(d["manifest"])}')
            elif not d.get('unpublished'):
                print('  [deliver] 作品不在标准工单目录里，只保留在渲染目录；'
                      '要发布交付清单，请把作品放进工单目录（vk new 创建）')
            for k, v in (d.get('stages') or {}).items():
                print(f'  {k}：{v}')
            print('成片制作结束。用一两句话回复成片位置，然后结束本轮。')
            return 0
        err = _EXC_HEAD.sub('', str(d.get('error') or '原因不明'))
        print(f'[{tag}] 渲染失败：{err}')
        _print_fail_log(render_log_file(run), verbose)
        return 1
    pid = read_pid(run)
    if pid is not None and pid_alive(pid):
        print(f'[{tag}] 还在渲染中' + (f'（pid={pid}，工作目录 {work}）' if verbose else '')
              + ' → 稍后再查：vk render status <画布>，或 vk render wait <画布> 600 等它完成。'
                '日志末尾：')
        _tail(render_log_file(run), n=5)
        return 2
    if pid is not None:
        logf = render_log_file(run)
        started = logf.exists() and '[render] 渲染开始' in logf.read_text(encoding='utf-8', errors='replace')
        if started:
            print(f'[{tag}] 渲染进程意外退出，未写入结果。')
            _print_fail_log(logf, verbose)
        else:
            print(f'[{tag}] 渲染进程启动失败。请检查 Python 环境（含 PYTHONPATH）及 VideoKit 安装，'
                  f'使用默认前台方式重试。启动日志：{_rel(logf)}（--verbose 显示日志尾）')
            if verbose:
                _tail(logf, n=100)
        return 1
    print(f'[{tag}] 没有正在进行的渲染，也没有渲染结果'
          + (f'（工作目录 {work}）' if verbose else '')
          + ' → 下一步：vk render submit <画布> 重新提交')
    return 3


def _render_wait(work: Path, wait_s: int, run: Path | None = None, verbose: bool = False) -> int:
    """阻塞等后台渲染结束（间隔 5s，遵守等待纪律：同时查结果文件与进程存活）。"""
    from .gen.jobs import pid_alive, read_pid
    if run is None:
        from .gen.jobs import latest_render_run
        run = latest_render_run(work)
        if run is None:
            print('[render] 这个工单还没有提交过渲染 → 下一步：vk render submit <画布>')
            return 3
    deadline = time.monotonic() + wait_s
    while True:
        rc = _render_status(work, run, verbose=verbose)
        if rc in (0, 1, 3):
            return rc
        if time.monotonic() >= deadline:
            print(f'[render] 等了 {wait_s} 秒还在渲染（不是失败）→ 稍后再运行 vk render wait 或 vk render status')
            return 2
        # 进程死了又没写结果文件 → _render_status 会报异常退出（返回 1）
        pid = read_pid(run)
        if pid is None or not pid_alive(pid):
            return _render_status(work, run, verbose=verbose)
        time.sleep(5)


def _prune_run_intermediates(run: Path, *, keep_frames: bool = False, log=print) -> None:
    """渲染成功并发布后清 run 中间产物：run 只留台账小件（timeline.json /"""
    keep = {'timeline.json', 'render.log', 'render.pid', 'render.result.json', 'delivery.json',
            'profile.jsonl'}
    freed = 0
    for p in run.iterdir():
        if p.name in keep:
            continue
        if keep_frames and p.name == 'frames':
            continue          # --keep 显式要求留逐帧 PNG 现场照留
        try:
            freed += p.stat().st_size if p.is_file() else 0
            if p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
            else:
                p.unlink(missing_ok=True)
        except OSError:
            pass
    log(f'[render] 已清理渲染临时文件（释放约 {freed / 1e6:.0f}MB），'
        f'保留时间轴、日志和结果{"、逐帧图片" if keep_frames else ""}')


def _render_worker(project, path: Path, root: Path, work: Path, run: Path, out: Path, *,
                   keep: bool, skip_guards: bool, audio: Path | None = None, workers: int | None = None) -> int:
    """渲染进程结束前写入 run/render.result.json。"""
    from .asr.tencent import write_json_atomic
    from .pipeline.render import render_project
    from .gen.tts import load_takes
    from .gen.jobs import render_result_file
    import traceback
    try:
        if path.suffix.lower() in ('.html', '.htm'):
            from .render.native import render_html
            res = render_html(path, work=run, out=out, document=project, audio=audio,
                              workers=workers, keep_frames=keep, repo_root=root)
        else:
            r, _, _ = _runner(project, path, {})
            _ensure_tts(project, path, root, work)
            _report_asr_check(project, r)
            res = render_project(project, repo_root=root, work=run,
                                 asr_dir=_asr_dir(path, work),
                                 takes=load_takes(project, work, repo_root=root),
                                 asr_sidecars=r.asr_paths(), out=out,
                                 keep_frames=keep, skip_guards=skip_guards,
                                 state_dir=work)
        print(res.summary())
        record = {'ok': True, 'run': run.name, 'out': str(res.out), 'frames': res.total_frames,
                  'seconds': res.seconds, 'stages': res.stages}
        try:                                   # 发布到工单目录（交付清单 + 成片规范位置）
            from .deliver import publish
            man = publish(project, run=run, master=res.out, repo_root=root, log=print, canvas=path)
            if man:
                print(f'  [deliver] 交付清单：{_rel(man)}')
                record['manifest'] = str(man)
                record['export'] = str(res.out)
                record['out'] = str((man.parent / json.loads(man.read_text())['master']).resolve())
                # 发布到账才清中间产物；发布失败保留 base 供重发发布
                _prune_run_intermediates(run, keep_frames=keep, log=print)
            else:
                record['unpublished'] = True
        except Exception as e:                 # noqa: BLE001 —— 发布失败不挡成片
            record['publish_error'] = f'{type(e).__name__}: {e}'
            print(f'  [deliver] 发布到工单目录失败（成片已渲染好，不受影响）：'
                  f'{type(e).__name__}: {e}')
        write_json_atomic(render_result_file(run), record)
        return 0
    except Exception as e:                                   # noqa: BLE001
        traceback.print_exc()
        write_json_atomic(render_result_file(run),
                          {'ok': False, 'run': run.name, 'error': f'{type(e).__name__}: {e}'})
        return 1


def _tail(logf: Path, n: int = 10) -> None:
    if not logf.exists():
        return
    lines = logf.read_text(encoding='utf-8', errors='replace').splitlines()
    for ln in lines[-n:]:
        print(f'  | {ln}')


def cmd_tts(args) -> int:
    """合成配音：画布里的配音段，或给预置音色 + 文案直接出一句。"""
    if args.text or args.text_file:
        return _tts_bare(args)
    # 隔离沙箱只拦画布配音（任务链的一步）；裸合成不建画布、不写任务台账，可以直接跑
    _refuse_isolated_remote('tts')
    if not args.data:
        print('vk tts 有两种用法：\n'
              '  画布配音：vk tts 画布.py [S01 S02-2]\n'
              '  单句配音：vk tts --voice-type <实际音色ID> --text "要说的文案" -o 输出.wav\n'
              '            （音色从当前环境目录选择；文案也可用 --text-file）')
        return 2
    from .gen.tts import ensure_takes
    project, path = _load(args.data)
    _, root, work = _runner(project, path, args)
    if not project.tts_beats():
        print('[tts] 这个片子没有用配音的镜头（都是 voice=native，由视频模型自己出声），不需要合成配音')
        return 0
    print(f'[tts] 配音输出目录：{_rel(work / "tts")}')
    takes, made = ensure_takes(project, work, repo_root=root, asr_dir=_asr_dir(path, work),
                               only=set(args.shots) if args.shots else None,
                               force=args.force, verify=not args.no_verify, verbose=True)
    print(f'[tts] 新合成 {len(made)} 句配音')
    if takes:
        from .timeline.layout import cps_report
        bad = [r for r in cps_report(project, takes)
               if r.get('flag') or r.get('asr_mismatch')]
        if bad:
            print(f'[tts] {len(bad)} 句配音需要注意：')
            for r in bad:
                note = r.get('flag', '') or ''
                if 'asr_mismatch' in r:
                    note += f' 回听不一致：想要「{r["asr_mismatch"]["want"]}」，'\
                            f'实际听成「{r["asr_mismatch"]["got"]}」'
                print(f'  台词 {r["id"]}：{r["cps"]:.1f} 字/秒 {note}'.rstrip())
    return 0


def _tts_bare(args) -> int:
    """裸合成：预置音色 + 文案 → 一句配音，不建画布、不排轴。"""
    from .gen.tts import TtsEngine
    from .model import Voice, VoiceBeat

    text = (args.text or '').strip()
    if args.text_file:
        file = Path(args.text_file)
        if not file.is_file():
            print(f'vk tts：文案文件不存在：{file}')
            return 2
        text = file.read_text(encoding='utf-8').strip()
    if not text:
        print('vk tts：缺少要合成的文案（--text 或 --text-file）')
        return 2

    from .gen.tts import default_engine
    from .providers import byo
    engine = args.engine or default_engine()
    if engine in byo.tts_names():
        try:
            args.engine = engine
            return byo.tts_cli(args)
        except Exception as error:
            print(f'[tts] {error}')
            return 1
    if not args.voice_type:
        print('vk tts：缺少 --voice-type（MiniMax 的 voice_id，如 male-qn-qingse；'
              '火山引擎用 BV701_streaming 这类音色 ID）')
        return 2
    try:
        voice = Voice(key='bare', engine=engine, voice_type=args.voice_type,
                      speed=args.speed, atempo=args.atempo)
    except Exception as error:                            # noqa: BLE001  参数不合规直接说清楚
        print(f'vk tts：{error}')
        return 2

    tag = 'tts'
    digest = hashlib.sha256(text.encode()).hexdigest()[:8]
    out = Path(args.out) if args.out else Path.cwd() / 'tts' / f'{tag}-{digest}.wav'
    if not out.is_absolute():
        out = (Path.cwd() / out).resolve()
    root = _repo_root(Path.cwd())
    if args.force:
        os.environ['VK_TTS_REFRESH'] = uuid.uuid4().hex
    try:
        tts = TtsEngine(repo_root=root, work=out.parent, log=print)
        print(f'[tts] 文案（{len(text)} 字）：{text}')
        take = tts.synth_line(VoiceBeat(id='bare', speaker=voice.key, text=text), voice, out,
                              verify=not args.no_verify)
    except Exception as error:                            # noqa: BLE001  合成失败照实说
        from .gen.tts import TtsVerificationError
        if isinstance(error, TtsVerificationError):
            print(f'[tts] {error}')
            return 1
        print(f'[tts] 合成失败：{error}')
        return 1
    print(f'[tts] 输出：{out}（{take.seconds:.2f}s，{take.cps:.1f} 字/秒，{take.engine}）')
    if take.asr_text:
        same = re.sub(r'\W', '', take.asr_text) == re.sub(r'\W', '', text)
        print(f'[tts] 回听：{take.asr_text}' + ('' if same else '（与文案不一致，检查文案里的生僻字/数字）'))
    return 0


def _asr_dir(path: Path, work: Path) -> Path:
    """ASR 目录：画布文件旁的 asr/ 优先（手工放的），否则 work/asr（工具产的）。"""
    side = path.resolve().parent / 'asr'
    return side if side.is_dir() else (work / 'asr')


def _inject_sources(project, runner) -> None:
    """把 vault 的 active take 填进 Shot.source + ASR 缓存目录（编译只认 source）。"""
    srcs = runner.resolve_sources()
    # 记下哪些镜头的 source 是生成结果回填的：渲染期要据此区分「直引素材带着原声」
    # 与「生成画面的无台词段默认静音」，已记过的不重复判（同一进程里可能回填多次）。
    generated = {str(x) for x in (project.meta.get('vk_gen_shots') or ())}
    for s in project.shots:
        if s.id in generated or s.source:
            continue                      # 写字面 source 的直引素材不算生成结果
        if s.id in srcs:
            s.source = srcs[s.id]
            generated.add(s.id)
    project.meta['vk_gen_shots'] = sorted(generated)
    # 生成图清单：Fx data 里 'img:图名' 等 vault 引用由 compile 消费
    project.meta['vk_images'] = {
        im.name: p for im in project.images
        if (p := runner.vault.active_path(im.name, 'image'))
    }
    asr_dir = runner.work / 'asr'
    asr_dir.mkdir(parents=True, exist_ok=True)
    for sid, p in runner.asr_paths().items():
        dst = asr_dir / f'{sid}.asr.json'
        if not dst.exists() or dst.stat().st_mtime < Path(p).stat().st_mtime:
            import shutil
            shutil.copy2(p, dst)


# 无词清单语义的 BGM 抽样上限：库从 51 条长到 230 条（mysql 批量导入）后，
# 旧行为 limit=100 单次输出 ~14K 字，日观测 79 次 113 万字全是清单 dump——改每次随机给 25 条。
_BGM_LIST_CAP = 25


def _sample_bgm_list(rows: list[dict], cap: int = _BGM_LIST_CAP) -> list[dict]:
    """无词清单抽样：按 mood 轮转分层，每层内随机，mood 家族顺序也洗"""
    import random
    by_mood: dict[str, list[dict]] = {}
    for r in rows:
        by_mood.setdefault(r.get('mood') or '(未标)', []).append(r)
    for g in by_mood.values():
        random.shuffle(g)
    moods = list(by_mood)
    random.shuffle(moods)
    out: list[dict] = []
    while moods and len(out) < cap:
        for m in list(moods):
            g = by_mood[m]
            if not g:  # 该族抽干
                moods.remove(m)
                continue
            out.append(g.pop(0))
            if len(out) >= cap:
                break
    return out


def _shuffle_within_tiers(rows: list[dict]) -> list[dict]:
    """均匀曝光：同相关档（hit 数）内随机洗牌，档间次序（命中多=相关高）保持"""
    import itertools
    import random
    tiers = [list(g) for _, g in itertools.groupby(rows, key=lambda r: r['hit'])]
    for g in tiers:
        random.shuffle(g)
    return [r for g in tiers for r in g]


def cmd_lookup(args) -> int:
    """资产库检索：查得着打印结果（退出码 0），查不着提示并返回 1。"""
    from . import lookup as L
    root = _repo_root(Path(__file__))
    from .host import library_root
    if args.table not in ('session', 'job', 'font'):
        root = library_root(root)
    get = getattr(args, 'get', None)
    if args.table == 'fx':
        from .fx.examples import find_example, render_example
        try:
            result = find_example(root, args.kind, job_id=args.job or '', scan=args.scan)
        except (KeyError, ValueError) as e:
            print(f'特效案例查询未执行：{e.args[0]}')
            return 2
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=1))
        else:
            print('\n'.join(render_example(result)))
        return 0 if result['found'] else 1
    if args.table == 'font':
        return _lookup_font(root, args, get)
    if args.table in ('session', 'job'):
        return _lookup_entry(root, args, args.table)
    if args.table == 'sample':
        return _lookup_sample(root, args, get)
    if args.table == 'persona':
        try:
            from .persona_cli import lookup
        except ImportError:
            raise SystemExit('当前环境没有本地人设库，请使用平台人物查询或本次提供的参考图。') from None
        return lookup(root, args)
    if args.table == 'bgm':
        from contextlib import closing
        with closing(L.connect_bgm(root)) as bgm:
            if get:
                rows = [r for r in L.search_bgm(bgm, root, [], limit=10**9) if r['bgm_id'] == get]
            elif not args.terms and not args.mood and args.min_dur is None and args.max_dur is None:
                rows = _sample_bgm_list(L.search_bgm(bgm, root, [], limit=10**9),
                                        max(args.limit, _BGM_LIST_CAP))
            else:
                rows = L.search_bgm(bgm, root, args.terms, mood=args.mood, min_dur=args.min_dur,
                                    max_dur=args.max_dur, limit=args.limit)
                rows = _shuffle_within_tiers(rows)
        return _lookup_out(rows, L.render_bgm, args)
    db = root / 'data' / 'library.db'
    if args.table == 'stats':
        from contextlib import closing, ExitStack
        with ExitStack() as stack:
            con = stack.enter_context(closing(L.connect(db))) if db.is_file() else None
            hot = L.hot_db(root)
            hot_con = stack.enter_context(closing(L.connect(hot))) if hot.is_file() else None
            bgm = stack.enter_context(closing(L.connect_bgm(root)))
            print('\n'.join(L.stats(con, hot_con, bgm=bgm)))
        _lookup_hint()
        return 0
    con = L.connect(db)
    if args.table == 'sfx':
        if get:
            rows = [r for r in L.search_sfx(con, root, [], limit=10**9) if r['sfx_id'] == get]
            return _lookup_out(rows, L.render_sfx, args)
        if not args.terms and not args.cat:
            # 清单语义：无关键词给分类概览（全量平铺 599 条没意义）
            for ln in L.sfx_overview(con):
                print(ln)
            _lookup_hint()
            return 0
        limit = args.limit if args.terms else max(args.limit, 200)  # 无词看类 = 清单，默认放大
        rows = L.search_sfx(con, root, args.terms, category=args.cat, limit=limit)
        return _lookup_out(rows, L.render_sfx, args)
    if args.table == 'hot':
        con_hot = L.connect(L.hot_db(root))
        if get:
            r = con_hot.execute('SELECT * FROM topics WHERE topic_id=?', (get,)).fetchone()
            rows = [] if r is None else [L.topic_view(dict(r), root)]
        else:
            rows = L.search_topics(con_hot, root, args.terms, verdicts=args.verdict,
                                   fresh_days=args.fresh, include_blocked=args.blocked,
                                   platform=args.platform, tag=args.tag,
                                   entry_type=args.entry_type, collect_date=args.date,
                                   order=args.order, limit=args.limit)
        return _lookup_out(rows, L.render_topics, args)
    if args.table == 'prod':
        if not get and not args.query:
            raise SystemExit('用法：vk lookup prod <关键词> ｜ vk lookup prod --get <商品 id>'
                             '（查本地 data/library.db 的商品表）')
        if get:
            rows = L.search_products(con, root, str(get), limit=5)
        else:
            rows = L.search_products(con, root, args.query, limit=args.limit)
        if args.json:
            print(json.dumps(rows, ensure_ascii=False, indent=1, default=str))
            return 0
        if not rows:
            print('[lookup] 没查到 —— 放宽关键词/过滤条件再试（vk lookup stats 看库里有什么）',
                  file=_hint_stream(args))
            return 1
        if args.get or args.full:
            for r in rows:
                for ln in L.render_product_full(r):
                    print(ln)
                print()
        else:
            for ln in L.render_products(rows):
                print(ln)
        _lookup_hint(len(rows))
        return 0
    return 2


def _json_mode(args) -> bool:
    """`--json` 时 stdout 只准有机器可读 JSON：人类提示/报错改走 stderr，管道解析才不会被噎。"""
    return bool(getattr(args, 'json', False))


def _hint_stream(args):
    """提示行流向：`--json` 走 stderr，否则走 stdout。"""
    return sys.stderr if _json_mode(args) else sys.stdout


# ── vk fetch 落盘口径 ─────────────────────────────────────────────────────────
# 一次调用只下载一次：目标已存在直接报错（不缓存、不复用旧文件、不覆盖），
# 也不许落到共享临时目录（同机多个会话共用一个 /tmp，同名文件会被别人的下载顶掉，
# 下一次就把别人的素材当成本次结果 —— 实测踩过：成片后段拼进了另一支广告）。
_SHARED_TMP_DIRS = ('/tmp', '/var/tmp', '/dev/shm', '/run', '/var/run', '/var/lock')
_VIDEO_SUFFIXES = ('.mp4', '.mov', '.m4v', '.webm', '.mkv', '.avi')


def shared_tmp_dir_hit(dest, repo_root, extra_dirs=()) -> str | None:
    """落盘路径落在共享临时目录且不在本仓库内 → 返回命中的目录，否则 None。"""
    d = Path(dest).expanduser()
    try:
        d = d.resolve()
        root = Path(repo_root).resolve()
    except OSError:
        return None
    try:
        d.relative_to(root)
        return None                     # 仓库内（本地 clone 可能整个落在 /tmp 下）
    except ValueError:
        pass
    for raw in (*_SHARED_TMP_DIRS, *extra_dirs):
        if not raw:
            continue
        base = Path(raw).expanduser()
        try:
            base = base.resolve()
        except OSError:
            base = Path(raw)
        if d == base or base in d.parents:
            return str(base)
    return None


def url_sha256(url: str) -> str | None:
    """在投素材链接带 sha256=… 签名时取出该值（用来核对下载内容就是这个链接的文件）。"""
    m = re.search(r'[?&]sha256=([0-9a-fA-F]{64})(?:&|$)', str(url))
    return m.group(1).lower() if m else None


def file_sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def fetch_dest_problem(dest, repo_root, extra_dirs=()) -> str | None:
    """vk fetch 落盘前检查：返回中文报错（含怎么改），可以用返回 None。"""
    hit = shared_tmp_dir_hit(dest, repo_root, extra_dirs)
    if hit:
        from .host import jobs_root
        example = jobs_root(Path(repo_root)) / '<job>' / 'assets' / '<name>.mp4'
        return (f'✗ 不下载到共享临时目录（{hit}）：同机多个会话共用一个目录，'
                f'同名文件会被别人的下载顶掉，再下一次就把别人的素材当成本次结果。\n'
                f'  → 落到本单目录：vk fetch <url> -o {example}')
    if Path(dest).exists():
        return (f'✗ 目标文件已存在：{dest}\n'
                f'  vk fetch 只做一次性下载（不缓存、不复用、不覆盖）——复用会把旧文件'
                f'当成本次下载结果。\n'
                f'  → 换个新文件名重新下；确认旧文件没用就先删掉再下。')
    return None


def _fetch_specs_note(path) -> str:
    """下载后回读规格：让调用方一眼看出拿到的到底是哪支片（防「下到了别的素材」）。"""
    if Path(path).suffix.lower() not in _VIDEO_SUFFIXES:
        return ''
    try:
        from . import media
        mi = media.probe(Path(path))
    except Exception:  # noqa: BLE001 —— 探规格失败不影响已经下好的文件
        return ''
    bits = []
    if mi.width and mi.height:
        bits.append(f'{mi.width}×{mi.height}')
    if mi.duration:
        bits.append(f'{mi.duration:.1f}s')
    if mi.fps:
        bits.append(f'{mi.fps:g}fps')
    bits.append('有声音' if mi.has_audio else '无声音')
    return '  ·  ' + '  '.join(bits)


def cmd_fetch(args) -> int:
    """vk fetch：URL → 本地文件（每次真下：目标已存在报错、不缓存、不覆盖、不落共享临时目录）。
    截取模式：--start/--end（配 --fps/--size 归一化）→ 输出片段可直接
    Shot(source=…) 直引；源片 fps 必须 == RenderPlan.fps（默认 24 传 --fps 24）。"""
    from . import fetch as P
    from .media import _ext_from_url
    root = _repo_root(Path(__file__))
    urls = args.urls
    if getattr(args, 'force', False):
        raise SystemExit('--force 已取消：vk fetch 不覆盖已有文件 → 换个新文件名重新下；'
                         '旧文件确认没用就先删掉')
    if args.out and len(urls) > 1:
        raise SystemExit('用法：vk fetch <url> -o 文件 ｜ 多个 URL 用 --dir 目录')
    clip = any(v is not None for v in (args.start, args.end, args.fps, args.size))
    if clip and len(urls) > 1:
        raise SystemExit('--start/--end/--fps/--size 只支持单 URL（多 URL 纯下载）')
    extra_dirs = (os.environ.get('TMPDIR', ''),)
    plan = []
    for i, u in enumerate(urls):
        if not u.startswith(('http://', 'https://')):
            raise SystemExit(f'只支持 http(s) URL：{u}')
        base = P.safe_name(u.split('?')[0].split('#')[0].rsplit('/', 1)[-1]) or f'img_{i}'
        if args.out:
            dest = Path(args.out)
        elif args.dir:
            dest = Path(args.dir) / f"{base}{_ext_from_url(u)}"
        else:
            dest = Path(f"{base}{_ext_from_url(u)}")
        plan.append((u, dest))
    # 先整批检查再下载：避免下到一半才发现某个路径不合规
    bad = [(dest, msg) for u, dest in plan
           if (msg := fetch_dest_problem(dest, root, extra_dirs))]
    if bad:
        for dest, msg in bad:
            print(msg, file=sys.stderr)
        return 1
    saved = []
    for u, dest in plan:
        try:
            if clip:
                p = P.fetch_clip(u, dest, start=args.start or 0.0, end=args.end,
                                 fps=args.fps, size=args.size, force=True,
                                 snap=args.snap, snap_window=args.snap_window,
                                 snap_thr=args.snap_threshold)
            else:
                p = P.download_image(u, dest, force=True)
        except Exception as e:  # noqa: BLE001
            for junk in Path(dest).parent.glob(Path(dest).name + '.part*'):
                junk.unlink(missing_ok=True)
            print(f'✗ {u}\n  {e}', file=sys.stderr)
            return 1
        want = None if (clip or args.no_sha_check) else url_sha256(u)
        if want:
            got = file_sha256(p)
            if got != want:
                Path(p).unlink(missing_ok=True)
                print(f'✗ 下载内容与链接签名不一致，已删除：{dest}\n'
                      f'  链接签名 {want}\n  实际内容 {got}\n'
                      f'  → 说明拿回来的不是这条链接的文件（多半是代理/服务端串了别的文件），'
                      f'重下一次；还不一致就换一条素材，不要拿它出片。', file=sys.stderr)
                return 1
        saved.append(p)
    for p in saved:
        try:
            rel = p.relative_to(root.resolve())
        except ValueError:
            rel = p
        size = p.stat().st_size // 1024
        note = _fetch_specs_note(p)
        print(f'{rel}  （{p}，{size}KB）{note}' if rel != p else f'{p}  （{size}KB）{note}')
    return 0


def cmd_probe(args) -> int:
    """vk probe：只读探远程素材规格（画幅/时长/帧率/音轨），不下载整片。

    选在投广告原片（看是不是 9:16、多长）用它：ffprobe 靠 Range 只取文件目录，
    """
    from . import media
    import json as _json
    rows = []
    bad = 0
    for u in args.urls:
        if not u.startswith(('http://', 'https://')):
            raise SystemExit(f'只支持 http(s) URL：{u}')
        try:
            mi = media.probe_url(u, timeout=args.timeout)
        except Exception as e:  # noqa: BLE001
            bad += 1
            print(f'✗ {u.split("?")[0][-60:]}\n  {e}', file=sys.stderr)
            rows.append({'url': u, 'error': str(e)})
            continue
        w, h = mi.width, mi.height
        ratio = ''
        if w and h:
            import math
            g = math.gcd(w, h) or 1
            ratio = f'{w // g}:{h // g}'
        rows.append({'url': u, 'width': w, 'height': h, 'ratio': ratio,
                     'fps': round(mi.fps, 3), 'duration_s': round(mi.duration, 3),
                     'has_audio': mi.has_audio})
        if not args.json:
            tail = u.split('?')[0][-46:]
            audio = '有声音' if mi.has_audio else '无声音'
            print(f'{w}×{h}（{ratio or "比例未知"}）  {mi.duration:.2f}s  '
                  f'{mi.fps:g}fps  {audio}  …{tail}')
    if args.json:
        print(_json.dumps(rows, ensure_ascii=False, indent=1))
    return 1 if bad and bad == len(rows) else 0


def _lookup_sample(root: Path, args, get: str | None) -> int:
    """vk lookup sample：skill 内嵌样本清单（samples/index/*.json + samples/canvas/<id>/）。"""
    from . import lookup as L
    if get:
        rows = L.search_samples(sample_id=get)
        if not rows:
            # Accept exact public tags and names. Never execute an arbitrary
            # first match when the term is a shared category or a duplicate.
            rows = L.search_samples(name_or_tag=get)
        if len(rows) != 1:
            reason = '匹配多个样本，请改用唯一标签或完整名称' if rows else '找不到该标签或样本名称'
            print(f'[lookup] {reason}（vk lookup sample 看全量清单）', file=_hint_stream(args))
            return 1
        row = rows[0]
        row['shot_media'] = None
        code = Path(row['code'])
        if row['code_exists'] and code.suffix == '.py':
            from .samples import inspect_shot_media, sample_dir, skill_root
            from .story import load_project
            # 只装载随库提供的画布；索引不能把详情查询变成执行任意路径的入口。
            sample_path = sample_dir(skill_root().resolve(), row['id'])
            if Path(row['id']).name == row['id'] and code.resolve().parent == sample_path:
                try:
                    project = load_project(code)
                except Exception:  # noqa: BLE001 - inspect a broken canvas with vk check
                    pass
                else:
                    row['shot_media'] = inspect_shot_media(
                        project, repo_root=_repo_root(code), work=_work_dir(project, code, None))
        if args.json:
            print(json.dumps(row, ensure_ascii=False, indent=1))
        else:
            print('\n'.join(L.render_sample_full(row)))
        return 0
    tag, fx = getattr(args, 'tag', None), getattr(args, 'fx', None)
    rows = L.search_samples(args.terms, tag=tag, fx=fx)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
        return 0
    if not rows:
        print('[lookup] 没查到样本 —— 放宽关键词/--tag/--fx 再试（vk lookup sample 看全量清单）',
              file=_hint_stream(args))
        return 1
    # 清单语义：样本数量由人维护、可控，无词全量不截断
    shown = rows if (not args.terms and not tag and not fx) else rows[:args.limit]
    for ln in L.render_samples(shown):
        print(ln)
    print(f'[lookup] {len(rows)} 条　--get 标签或完整名称 查看详情 ｜ --json 获取源码路径')
    return 0


def _lookup_entry(root: Path, args, kind: str) -> int:
    """vk lookup session|job：给定 id 走受限探测（≤6 次 stat），不扫树。

    无参/clips → 列清单（readdir 取名字，不逐项 stat）；--grep 按标题过滤（有界读 meta）。"""
    from . import lookup as L
    ref = L.clean_ref(getattr(args, 'ref', None) or getattr(args, 'get', None) or '')
    label = '会话' if kind == L.EntryKind.SESSION else '工单'
    only_current = os.environ.get('VK_JOB_SCOPE') == 'current'
    current = Path(os.environ.get('VK_JOB_ROOT') or '').name
    if only_current and kind == L.EntryKind.JOB:
        # 当前账号只挂了本单：不引导扫清单/分组，直接指向本单
        if not ref:
            print(f'当前账号只能查看本单：{current}。其他人的工单与自己的历史工单都不在当前沙箱里，'
                  f'不要 find/rg 扫 production/jobs。', file=_hint_stream(args))
            print(f'用 `vk lookup job {current}` 看本单目录与文件；需要旧单素材就让用户重新提供。',
                  file=_hint_stream(args))
            return 1
        if ref != current:
            print(f'当前账号只能查看本单：{current}，看不了 {ref}。其他人的工单与自己的历史工单'
                  f'都不在当前沙箱里，需要旧单素材就让用户重新提供。', file=_hint_stream(args))
            return 1
    if only_current and kind == L.EntryKind.SESSION:
        print('当前账号只能使用本会话：其他会话目录不对当前账号开放，不要尝试查找。',
              file=_hint_stream(args))
        return 1
    if not ref and not args.grep:
        # id 必填：无 id/无 grep 不给大清单，改发用法 + 目录组织说明
        for ln in L.entry_overview(root, kind):
            print(ln)
        return 1
    if ref and not args.grep:
        hit = L.resolve_entry(root, kind, ref)
        if hit is not None:
            if args.json:
                print(json.dumps(hit, ensure_ascii=False, indent=1, default=str))
                return 0
            for ln in L.render_entry_full(hit):
                print(ln)
            return 0
        rows = L.list_entries(root, kind, match=ref, limit=args.limit)
        if rows:
            print(f'[lookup] 没有 id 精确命中 {ref}，名字含该片段的{label}：')
            for ln in L.render_entries(rows, kind):
                print(ln)
            print(f'[lookup] 用完整 id 再跑一次可拿目录：vk lookup {kind} <id>')
            return 0
        print(f'[lookup] 没有这个{label}：{ref}', file=_hint_stream(args))
        print(f'[lookup] 不要 find/rg 扫整个工作区（大量目录会让查询变慢）。'
              f'id 认不准就 `vk lookup {kind} [片段]` 列清单，或 `--grep 词` 按标题找。',
              file=_hint_stream(args))
        return 1
    rows = L.list_entries(root, kind, group=args.group or '', match=ref, grep=args.grep or '',
                          limit=args.limit, scan=0 if args.all else args.scan)
    if not rows:
        print(f'[lookup] 没列到{label}（分组 {args.group or "全部"}，grep={args.grep or "-"}）',
              file=_hint_stream(args))
        return 1
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1, default=str))
        return 0
    for ln in L.render_entries(rows, kind):
        print(ln)
    _lookup_hint(len(rows))
    return 0


def _lookup_font(root: Path, args, get: str | None) -> int:
    """字体检索（包内标准字体与工作区授权扩展，文件型，不碰 db）。"""
    from . import lookup as L
    if get:
        allrows = L.search_fonts(root)
        hit = next((r for r in allrows
                    if r['file'] == get or Path(r['file']).stem == get), None)
        return _lookup_out([] if hit is None else [hit], L.render_fonts, args)
    rows = L.search_fonts(root, args.terms)
    return _lookup_out(rows, L.render_fonts, args)


def _lookup_out(rows, render, args) -> int:
    from . import lookup as L
    if not rows:
        print('[lookup] 没查到 —— 放宽关键词/过滤条件再试（vk lookup stats 看库里有什么）',
              file=_hint_stream(args))
        return 1
    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1, default=str))
        return 0
    if args.get or args.full:
        for r in rows:
            for ln in L.render_full(r):
                print(ln)
            print()
    else:
        for ln in render(rows):
            print(ln)
    _lookup_hint(len(rows))
    return 0


def _lookup_hint(n: int | None = None, file=None) -> None:
    tail = f'{n} 条' if n is not None else ''
    print(f'[lookup] {tail}{"　" if tail else ""}--json 机器可读 ｜ --get ID 全字段 ｜ '
          f'--full 不截断 ｜ vk lookup stats 总览', file=file or sys.stdout)


def cmd_raw(args) -> int:
    """裸生成（不建画布文件）：vk raw video|image|guide —— prompt 原样直送后端"""
    from .gen import rawgen
    from .gen.backends import BackendBusy, BackendError
    root = _repo_root()
    if args.raw_cmd == 'guide':
        print(rawgen.guide_text(root))
        return 0
    try:
        if args.raw_cmd == 'video':
            res = rawgen.gen_video(
                prompt=args.prompt, prompt_file=args.prompt_file,
                refs=args.refs or [], first_frame=args.first_frame,
                last_frame=args.last_frame, audio_refs=args.audio_ref or [],
                video_refs=args.video_ref or [], seconds=args.seconds,
                aspect=args.aspect, seed=args.seed, backend=args.backend,
                resolution=args.resolution, steps=args.steps, short_edge=args.short_edge, out=args.out,
                repo_root=root, max_wait=args.max_wait, dry_run=args.dry_run,
                strip_video_ref_audio=args.strip_video_ref_audio,
                edit=args.edit,
                output_format=args.output_format)
        else:
            res = rawgen.gen_image(
                prompt=args.prompt, prompt_file=args.prompt_file,
                refs=args.refs or [], size=args.size, quality=args.quality,
                model=args.model, out=args.out, repo_root=root,
                timeout=args.timeout, dry_run=args.dry_run)
    except (BackendError, BackendBusy) as e:
        print(f'[raw] {e}', file=sys.stderr)
        return 1
    return 0 if res.get('ok') else 1


def cmd_fonts(args) -> int:
    from .fonts import REQUIRED_FONTS
    from .fonts_install import FontInstallError, all_font_names, install_fonts
    log = None if args.json else (lambda line: print(f'[fonts] {line}', flush=True))
    try:
        result = install_fonts(
            _repo_root(), all_fonts=args.all, force=args.force, dest=args.dest,
            source=args.source, base_url=args.base_url, log=log)
    except FontInstallError as error:
        if args.json:
            print(json.dumps({'ok': False, 'error': str(error)}, ensure_ascii=False))
        else:
            print(f'[fonts] {error}', file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps({**result, 'ok': True}, ensure_ascii=False, indent=2))
        return 0
    installed = len(result['downloaded'])
    print(f'[fonts] {installed} 个已安装，{len(result["present"])} 个已存在；'
          f'目录 {result["target"]}')
    if len(result['requested']) == len(REQUIRED_FONTS) and not args.all:
        remaining = len(all_font_names()) - len(REQUIRED_FONTS)
        if remaining:
            print(f'[fonts] 渲染必需的 {len(REQUIRED_FONTS)} 款已齐；'
                  f'其余 {remaining} 款可选字体用 vk fonts install --all 获取。')
    return 0


def cmd_doctor(args) -> int:
    from .doctor import run_doctor
    return run_doctor(verbose=args.verbose)


def cmd_preview(args) -> int:
    """窗口预览：只渲染某个锚点附近的一小段，秒级迭代特效设计"""
    import re
    if Path(args.data).suffix.lower() in ('.html', '.htm'):
        from .render.native import missing_audio, preview_html
        path = Path(args.data).resolve()
        if args.fx or args.list or args.no_subs:
            raise SystemExit('HTML 预览使用 --at 秒数（可用逗号写多个）或 --sheet N 与 -o 截图.png；字幕和组件由页面控制')
        try:
            times = [float(x) for x in str(args.at).split(',') if x.strip()] if args.at else None
        except ValueError:
            raise SystemExit('HTML 预览的 --at 写秒数，多个用逗号隔开，例如 --at 0.5,3,12.5')
        if times and args.sheet:
            raise SystemExit('HTML 预览的 --at 与 --sheet 二选一：指定时刻用 --at，全片均匀抽 N 帧用 --sheet N')
        if not 0 <= args.sheet <= 48 or (times and len(times) > 48):
            raise SystemExit('HTML 预览一次最多拼 48 帧 → 减少 --at 的时刻或 --sheet 的帧数')
        out = Path(args.out) if args.out else path.parent / '.vk' / path.stem / 'preview.png'
        if out.suffix.lower() != '.png':
            raise SystemExit('HTML 预览输出应为 .png；导出视频用 vk render submit')
        out, spec, frames = preview_html(path, out, times, sheet=args.sheet)
        kind = f'{len(frames)} 帧拼板' if len(frames) > 1 or args.sheet else '预览图'
        print(f'[native] {kind}已生成：{_rel(out)}')
        if spec.audio:
            missing = missing_audio(spec, path.parent, _repo_root(path))
            note = f'，其中 {len(missing)} 个文件找不到：{"、".join(missing[:5])} → 渲染前改正路径' if missing else ''
            print(f'[native] 页面声明了 {len(spec.audio)} 段声音，渲染成片时自动混音（预览图不含声音）{note}')
        return 0
    from .pipeline.compile import compile_project
    from .gen.tts import load_takes
    from .pipeline.preview import list_targets, parse_at, render_preview
    project, path = _load(args.data)
    r, root, work = _runner(project, path, args)
    _inject_sources(project, r)
    logs: list[str] = []
    tl = compile_project(project, repo_root=root, work=work,
                         asr_dir=_asr_dir(path, work), takes=load_takes(project, work, repo_root=root),
                         asr_sidecars=r.asr_paths(), log=logs.append)
    if args.list:
        list_targets(project, tl)
        for w in tl.warnings:
            print(f'  建议检查：{w}')
        return 0
    at = parse_at(args.at)
    fx_filter = None
    if args.fx:
        fx_filter = set() if args.fx.strip().lower() == 'none' else \
            {x.strip() for x in args.fx.split(',') if x.strip()}
        if not fx_filter:
            fx_filter = None
    slug = re.sub(r'[^\w.-]+', '_', args.at).strip('_') or 'preview'
    out = Path(args.out) if args.out else (work / 'preview' / f'{slug}.mp4')
    res = render_preview(project, tl, repo_root=root, work=work, out=out, at=at,
                         dur=args.dur, fx_filter=fx_filter, subs=not args.no_subs,
                         sheet=args.sheet)
    print(res.summary())
    for w in tl.warnings:
        print(f'  建议检查：{w}')
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser('vk', description='videokit —— 数据驱动的视频生产工具包')
    sub = ap.add_subparsers(dest='cmd', required=True)
    from .host import engine_version
    from .gen.defaults import DEFAULT_IMAGE_MODEL, DEFAULT_VIDEO_MODEL, IMAGE_MODELS
    from .providers import byo
    ap.add_argument('--version', action='version', version=engine_version())

    def add(name, fn, help_):
        s = sub.add_parser(name, help=help_)
        s.set_defaults(func=fn)
        return s

    from .host_cli import doc_command, capabilities_command, first_start_command, template_command
    add('first-start', first_start_command, '仅在当前工作区首次启动时输出设置指南')
    s = add('doc', doc_command, '读取当前版本的引擎文档或样本源码')
    s.add_argument('name', nargs='?')
    s.add_argument('--skill', choices=('videokit',))
    s.add_argument('--list', action='store_true')
    s = add('template', template_command, '将当前版本的原生 HTML 模板与 helper 写入本单')
    s.add_argument('name', choices=('native-code', 'native-three'))
    s.add_argument('--output', required=True)
    s = add('capabilities', capabilities_command, '查看宿主版本和实际可用能力')
    s.add_argument('--json', action='store_true')
    s.add_argument('--probe', action='store_true', help=argparse.SUPPRESS)
    try:
        from .persona_cli import add_parser as add_persona_parser
    except ImportError:
        pass  # 精简发布不带本地人设维护；平台 lookup persona 不依赖此模块。
    else:
        add_persona_parser(sub)
    from .host_cli import providers_command
    s = add('providers', providers_command,
            '供应商配置：vk providers check 检查 TokenHub / BYO 密钥是否就绪（不发任何请求、不计费）')
    s.add_argument('action', choices=['check'], nargs='?', default='check')
    s.add_argument('--json', action='store_true')

    s = add('new', cmd_new, '分配画布路径并准备目录，不创建画布文件')
    s.add_argument('job', nargs='?', help='vk-YYMMDD-HHMM-四位hex；省略时自动命名，指定文件位置用 --out'); s.add_argument('--title'); s.add_argument('--out', help='显式指定文件；标准工单目录之外只导出本地，不自动上传')
    s.add_argument('--force', action='store_true', help='兼容旧参数，不覆盖已有文件')

    s = add('explain', cmd_explain,
            '字段契约速查（实时生成）：vk explain fx 特效分类索引 ｜ vk explain data 画布文件字段契约'
            ' ｜ vk explain prompt <画布.py> 每镜最终提示词')
    s.add_argument('domain', nargs='?', default='fx',
                   help='fx=特效 ｜ data=画布文件顶层块（Project/Shot/ImageSpec…）｜ prompt=画布每镜最终提示词')
    s.add_argument('kind', nargs='?', help='特效 kind 名、数据类名或画布文件；省略则列全部')
    s.add_argument('--shot', help='（prompt）只看这一镜的完整提示词')
    s.add_argument('--cat', help='（fx）只列某一分类；all 列分类 ID')
    s.add_argument('--list', action='store_true', help='（fx）列出分类 ID 与说明')
    s.add_argument('--full', action='store_true', help='（data）附完整 docstring（字段语义/约束）')

    s = add('ocrscan', cmd_ocrscan, '内嵌字幕扫描（talk take OCR vs 文案 ≥0.85 判命中；命中提示关 subs）')
    s.add_argument('data')
    s.add_argument('--work')

    s = add('subtitle', cmd_subtitle, '公共字幕：下方定位、局部非神经擦除、原位字幕区域')
    subtitle_sub = s.add_subparsers(dest='action', required=True)
    d = subtitle_sub.add_parser('detect', help='轻量 OCR 检测，输出绑定当前素材的计划')
    d.add_argument('source', help='本地视频文件')
    d.add_argument('-o', '--out', required=True, help='新的检测计划 JSON，不覆盖已有文件')
    d.add_argument('--asr', help='当前片段的 ASR JSON，sentences 的 start/end 单位为秒')
    scope = d.add_mutually_exclusive_group(required=True)
    scope.add_argument('--ranges', help='JSON 文件：只含需要处理的 [[start,end],…] 秒区间，原声区间不填')
    scope.add_argument('--whole-clip', action='store_true', help='明确确认整个输入片段均需要处理；混合原声整片不要使用')
    d.add_argument('--sample-fps', type=float, default=1.0, help='每秒采样帧数，低配默认 1；受总帧数预算限制')
    d.add_argument('--max-samples', type=int, default=120, help='OCR 总帧数上限，默认 120；超预算降低采样密度')
    d.add_argument('--ocr-width', type=int, default=512, help='识别缩放宽度，默认 512；不改变擦除输出尺寸')
    d.add_argument('--roi-top', type=float, default=.45, help='下方识别区域起点，默认 0.45')
    e = subtitle_sub.add_parser('erase', help='按计划的局部框，从外边缘向中心填充；不改音轨')
    e.add_argument('source', help='检测过的同一文件')
    e.add_argument('--plan', required=True)
    e.add_argument('-o', '--out', required=True, help='新的 .mp4 文件，不覆盖原片')
    r = subtitle_sub.add_parser('region', help='输出 Shot.subtitle_region 使用的归一化原位区域')
    r.add_argument('--plan', required=True)
    r.add_argument('--span', nargs=2, type=float, help='混合整片计划：取其中一个已选定区间的原位区域')

    s = add('check', cmd_check, '检查画布文件（提交生成前先跑）')
    s.add_argument('data')
    s.add_argument('-v', '--verbose', action='store_true',
                   help='每条问题附上规则代号和出处（排查检查规则本身时用）')

    s = add('submit', cmd_submit, '提交生成，不等结果（异步生成第 1 步；看进度 vk jobs，取回结果 vk collect）')
    s.add_argument('data')
    s.add_argument('--shots', action='append', help='只跑这些段（可重复传入或用逗号分隔）；点名即重抽（提示词没改也重生成），'
                                    'all=整单（需加 --force）')
    s.add_argument('--images', action='append', help='只跑这些图片（可重复传入或用逗号分隔，填 ImageSpec.name）；'
                                    '点名即重抽（提示词没改也重生成），all=整单（需加 --force）')
    s.add_argument('--images-only', action='store_true')
    s.add_argument('--shots-only', action='store_true')
    s.add_argument('--skip-text-gate', action='store_true', help=argparse.SUPPRESS)  # 兼容旧调用
    s.add_argument('--force', action='store_true',
                   help='整单重抽（--shots all / --images all）时的确认开关；只点名部分对象不用加'
                        '（点名即重抽）；不点名会被拦下并列出可选清单')
    s.add_argument('--dry-run', action='store_true')
    s.add_argument('--work')

    s = add('jobs', cmd_jobs, '看生成进度（退出码 0=全部结束 1=还有没完成的）')
    s.add_argument('data')
    s.add_argument('--offline', action='store_true', help='不向生成服务查询，只看本地生成记录')
    s.add_argument('--work')

    s = add('beats', cmd_beats, '音乐节拍与逐帧电平分析（原生代码视频卡点/画波形；时间口径同 DEMO.audio）')
    s.add_argument('src', help='音频文件、远程地址或 BGM 编号（vk lookup bgm 返回的 bgm_…）')
    s.add_argument('--at', type=float, default=0.0, help='这段声音在成片第几秒响起（同 DEMO.audio.at）')
    s.add_argument('--from', dest='from_', type=float, default=0.0, help='从素材第几秒开始取（同 DEMO.audio.from）')
    s.add_argument('--dur', type=float, help='在成片里占多长（秒，同 DEMO.audio.dur）；不写取到素材结尾')
    s.add_argument('--rate', type=_ratio, default=1.0, help='变速倍数（同 DEMO.audio.rate），可写分数如 120/125')
    s.add_argument('--fps', type=int, default=30, help='逐帧电平用的帧率，写页面的 DEMO.fps')
    s.add_argument('--duration', type=float, help='成片总时长（DEMO.duration），超出部分不输出')
    s.add_argument('--js', help='写成页面可引入的 JS 文件，如 assets/beats.js')
    s.add_argument('--name', default='VK_BEATS', help='JS 里的全局变量名（默认 VK_BEATS）')
    s.add_argument('--json', action='store_true', help='输出完整 JSON')

    s = add('collect', cmd_collect, '取回生成结果（异步生成第 3 步，可反复运行）')
    s.add_argument('data')
    s.add_argument('--wait', type=int, metavar='N', help='最多等 N 秒（每 10 秒查一次），直到全部完成')
    s.add_argument('--work')

    s = add('takes', cmd_takes, '看每个镜头/图片的所有生成结果版本')
    s.add_argument('data'); s.add_argument('slot', nargs='?')
    s.add_argument('--images', action='store_true'); s.add_argument('--work')

    s = add('pick', cmd_pick, '改用某个生成结果版本（采纳或回退）')
    s.add_argument('data'); s.add_argument('slot'); s.add_argument('take')
    s.add_argument('--images', action='store_true'); s.add_argument('--work')

    s = add('score', cmd_score, '给生成结果打分/贴标签')
    s.add_argument('data'); s.add_argument('slot'); s.add_argument('take')
    s.add_argument('value', type=float)
    s.add_argument('--tag', action='append'); s.add_argument('--note', default=None)
    s.add_argument('--images', action='store_true'); s.add_argument('--work')

    s = add('vault', cmd_vault, '核对生成结果和画布里的镜头 id 是否对得上（对不上多半是改过编号）')
    s.add_argument('data')
    s.add_argument('--migrate', action='store_true', help='旧布局（每 take 一个子目录）归并成平铺（幂等，move 不复制）')
    s.add_argument('--work')

    s = add('adopt', cmd_adopt, '采纳外部素材（SLOT=路径）')
    s.add_argument('data'); s.add_argument('pairs', nargs='+')
    s.add_argument('--images', action='store_true'); s.add_argument('--work')

    s = add('asr', cmd_asr, '语音转写：画布 shot（take/直引/URL）或任意媒体文件、URL')
    s.add_argument('data', help='画布 .py ｜ 本地媒体文件 ｜ 公共 http(s) 媒体 URL')
    s.add_argument('shots', nargs='*', help='只转写这些镜（仅画布模式）')
    s.add_argument('-o', '--out', help='输出 JSON（仅媒体/URL 模式；缺省落 <媒体名>.asr.json）')
    s.add_argument('--engine', help=argparse.SUPPRESS)
    s.add_argument('--provider', choices=('tokenhub', 'tencent', *byo.asr_names()),
                   help='选择 ASR provider（默认按部署配置；可用项见 vk capabilities）')
    s.add_argument('--speaker-mode', choices=('on', 'off'),
                   help='说话人分离（腾讯 16k_zh / 16k_zh_large 引擎）')
    s.add_argument('--force', action='store_true'); s.add_argument('--work')

    s = add('compile', cmd_compile, '编译时间轴（不渲染）')
    s.add_argument('data'); s.add_argument('--work')

    s = add('tts', cmd_tts, '合成配音：画布配音段，或给预置音色 ID + 文案直接出一句')
    s.add_argument('data', nargs='?', help='画布文件（画布模式）')
    s.add_argument('shots', nargs='*',
                   help='只合成这些镜头的配音：写镜头 id（S02）或其中某一句（S02-2）')
    s.add_argument('--text', help='裸合成：要合成的文案')
    s.add_argument('--text-file', help='裸合成：文案文件')
    s.add_argument('--engine', choices=('minimax', 'volcano', *byo.tts_names()),
                   help='minimax=TokenHub；volcano=火山；其他引擎由显式 BYO bundle 提供')
    s.add_argument('--ref', help='BYO 音色复刻的本地参考音频')
    s.add_argument('--ref-text', help='参考音频逐字稿；缺省读取同名 .txt，不隐式调用 ASR')
    s.add_argument('--voice', help='人设编号（是否支持由 BYO bundle 决定）')
    s.add_argument('--language', default='Chinese', help='BYO 配音语言（默认 Chinese）')
    s.add_argument('--voice-type', help='音色 ID：MiniMax voice_id（如 male-qn-qingse）'
                                        '或火山音色（如 BV701_streaming）')
    s.add_argument('--speed', type=float, default=1.0, help='引擎内语速（0.8-1.3）')
    s.add_argument('--atempo', type=float, default=1.0, help='合成后变速（0.8-1.25）')
    s.add_argument('-o', '--out', help='裸合成输出 wav（缺省 tts/<音色>-<文案指纹>.wav）')
    s.add_argument('--force', action='store_true', help='已有也重抽')
    s.add_argument('--no-verify', action='store_true', help='跳过 ASR 回读')
    s.add_argument('--work')

    s = add('render', cmd_render, '渲染成片（默认前台；--background 后台运行，可用 status / wait N）')
    s.add_argument('action', nargs='?', help='submit（默认，可省略）/ status / wait / _worker（内部）')
    s.add_argument('data', nargs='?', help='Python 画布或原生 HTML 页面')
    s.add_argument('wait_s', nargs='?', type=int, metavar='N', help='wait 的阻塞秒数')
    s.add_argument('-o', '--out')
    mode = s.add_mutually_exclusive_group()
    mode.add_argument('--background', action='store_true', help='后台渲染，提交后立即返回')
    mode.add_argument('--foreground', dest='background', action='store_false', help='前台渲染，等待成片（默认）')
    s.add_argument('--keep', action='store_true', help='保留中间帧')
    s.add_argument('--skip-guards', action='store_true', help='跳过渲染前检查，强行出片')
    s.add_argument('--run', help=argparse.SUPPRESS)   # status/wait 指定 run；worker 收 run 目录
    s.add_argument('-v', '--verbose', action='store_true',
                   help='显示渲染编号/进程号；失败时打完整日志尾（默认只打渲染前检查的报告和修改方法）')
    s.add_argument('--work')
    s.add_argument('--audio', help='HTML：已混好的整条音轨；页面声明了 DEMO.audio 时不要再传')
    s.add_argument('--workers', type=int, help='HTML：并行 Chrome 数（默认按容器核数与内存自动，显式值会被夹到本机预算）')

    s = add('raw', cmd_raw, '单次生成（不建画布）：vk raw video|image|guide，使用默认模型，先 vk raw guide')
    rawsub = s.add_subparsers(dest='raw_cmd', required=True)

    p = rawsub.add_parser('video', help='单次视频生成（默认 H3，同步等待）')
    p.add_argument('--prompt', help='提示词（原样提交，不套模板；按 H3 指南写）')
    p.add_argument('--prompt-file', help='从文件读提示词（多行；与 --prompt 二选一）')
    p.add_argument('--refs', nargs='*', default=[], metavar='IMG',
                   help='参考图（→ ref2va；顺序 = <Picture N> 编号，1 基）')
    p.add_argument('--first-frame', metavar='IMG', help='首帧锚（→ fl2va，frame_index=0；输出画幅跟随输入图）')
    p.add_argument('--last-frame', metavar='IMG', help='末帧锚（→ fl2va，frame_index=-1）')
    p.add_argument('--audio-ref', nargs='*', default=[], metavar='WAV',
                   help='参考音频（音色/节奏等；不占 Picture 号）')
    p.add_argument('--video-ref', nargs='*', default=[], metavar='MP4',
                   help='参考视频（动作/运镜/风格/剪辑源；≤3 段、每段 2-15s、总 ≤15s；'
                        '自动裁窗/吸 32 倍尺寸/24fps）')
    p.add_argument('--strip-video-ref-audio', action='store_true',
                   help='剥掉参考视频自带音轨（默认保留；带音轨会被 1:1 复用进成片）')
    p.add_argument('--seconds', type=float, default=10.0,
                   help='请求时长秒（不超过 15 秒）')
    p.add_argument('--aspect', default='9:16',
                   help='画幅（16:9/9:16/1:1/4:3/3:4/21:9；fl2va 自动改 auto）')
    p.add_argument('--seed', type=int, default=None, help='生成随机种子')
    p.add_argument('--backend', default=DEFAULT_VIDEO_MODEL, choices=['h3', 'sd25', 'sd20-fast'],
                   help='视频模型：h3（TokenHub MiniMax H3，默认）/ sd25、sd20-fast（Seedance，BYO 方舟密钥）')
    p.add_argument('--resolution', default='720p', choices=['480p', '720p', '1080p'],
                   help=argparse.SUPPRESS)
    p.add_argument('--edit', action='store_true', help=argparse.SUPPRESS)
    p.add_argument('--output-format', choices=['mp4', 'mov'], default=None,
                   help=argparse.SUPPRESS)
    p.add_argument('--steps', type=int, default=50, help=argparse.SUPPRESS)
    p.add_argument('--short-edge', type=int, default=768, help=argparse.SUPPRESS)
    p.add_argument('--max-wait', type=int, default=1800, help='轮询超时秒（默认 1800，同 GenPlan.poll_timeout 口径）')
    p.add_argument('-o', '--out', help='输出 mp4（默认 cwd 下 vk-raw-video-<时间戳>.mp4）')
    p.add_argument('--dry-run', action='store_true', help='只打印下单体与 prompt（不下单）')

    p = rawsub.add_parser('image', help='裸生图（环境默认模型；--refs = 编辑参考图）')
    p.add_argument('--prompt', help='提示词（原样提交）')
    p.add_argument('--prompt-file', help='从文件读提示词')
    p.add_argument('--refs', nargs='*', default=[], metavar='IMG', help='参考图（i2i 编辑）')
    p.add_argument('--size', default='768x1376',
                   help='请求尺寸（竖 768x1376 / 横 1376x768 / 方 1024x1024；'
                        '实际输出由默认模型决定，全表 vk doc generation-params）')
    p.add_argument('--quality', default='high', choices=['low', 'medium', 'high'])
    p.add_argument('--model', default=DEFAULT_IMAGE_MODEL,
                   help='图片模型（默认 ' + DEFAULT_IMAGE_MODEL + '，可选：'
                        + '、'.join(m['model'] for m in IMAGE_MODELS) + '）')
    p.add_argument('--timeout', type=float, default=600.0, help='单次下单超时秒（429 限流自动重试）')
    p.add_argument('-o', '--out', help='输出 png（默认 cwd 下 vk-raw-image-<时间戳>.png）')
    p.add_argument('--dry-run', action='store_true', help='只打印下单参数与 prompt（不下单）')

    p = rawsub.add_parser('guide', help='官方 MiniMax H3 提示词指南摘要（权威全文路径在文末；vk raw video 的 prompt 口径）')

    s = add('doctor', cmd_doctor, '环境自检（本地依赖 + 供应商配置；不发生成请求、不计费）')
    s.add_argument('-v', '--verbose', action='store_true')
    s.add_argument('--offline', action='store_true', help='兼容旧参数（自检本来就不联网）')

    s = add('fonts', cmd_fonts, '字体：从 COS 下载并校验标准字体（默认只装渲染必需的 5 款）')
    fonts_sub = s.add_subparsers(dest='action', required=True)
    p = fonts_sub.add_parser('install', help='下载或复制字体到当前工作区的 runtime/fonts')
    p.add_argument('--all', action='store_true', help='安装清单里的全部字体（默认仅渲染必需的 5 款）')
    p.add_argument('--force', action='store_true', help='覆盖已存在的文件（默认跳过校验通过的文件）')
    p.add_argument('--dest', help='安装目录（默认 <工作区>/runtime/fonts）')
    p.add_argument('--source', help='从本地字体目录复制，不联网（也可设 VK_FONT_SOURCE_DIR）')
    p.add_argument('--base-url', help='覆盖 COS 镜像根地址（也可设 VK_FONT_BASE_URL）')
    p.add_argument('--json', action='store_true', help='输出机器可读结果')

    s = add('lookup', cmd_lookup, '资产库检索（data/library.db：sfx/BGM/热点/商品；样本、字体、人设）')
    lk = s.add_subparsers(dest='table', required=True)

    def _lk_common(p, get_help='按 id 精确取一条，全字段展示'):
        p.add_argument('--json', action='store_true', help='输出 JSON（全字段，不截断）')
        p.add_argument('--full', action='store_true', help='文本输出也不截断长字段')
        p.add_argument('--get', help=get_help)
        p.add_argument('--limit', type=int, default=12, help='最多几条（默认 12）')

    p = lk.add_parser('stats', help='总览：各表规模 + 类别/判定/批次分布')



    p = lk.add_parser('sfx', help='查音效（名称/描述/类别/标签关键词）')
    p.add_argument('terms', nargs='*', help='关键词（多词 OR，命中多者靠前）')
    p.add_argument('--cat', help='按 category 过滤')
    _lk_common(p)

    p = lk.add_parser('bgm', help='查 BGM（名称/描述/mood/艺术家）')
    p.add_argument('terms', nargs='*')
    p.add_argument('--mood', help='按 mood 过滤')
    p.add_argument('--min-dur', type=float, help='最短时长秒（配整片 BGM 常用）')
    p.add_argument('--max-dur', type=float)
    _lk_common(p)

    p = lk.add_parser('persona', help='查人设：一人一档、两张图；只查当前人设库')
    p.add_argument('terms', nargs='*', help='关键词，多词任一命中即返回、命中多者靠前；厨房/街景/直播等中文场景词'
                   '也能命中英文场景描述，阿姨/大叔/中年男/中老年等按性别年龄匹配')
    p.add_argument('--view', choices=['ref_sheet', 'full_scene'], default='ref_sheet')
    p.add_argument('--occupation', default='', help='按职业精确过滤，不是镜头分工')
    p.add_argument('--age-band', choices=('少年', '青年', '中年', '老年'), default='')
    p.add_argument('--ethnicity', choices=('东亚', '东南亚', '南亚', '中东', '欧美', '非裔', '拉美', '混血'), default='')
    p.add_argument('--gender', default='')
    p.add_argument('--age-min', type=int)
    p.add_argument('--age-max', type=int)
    p.add_argument('--status', choices=['active', 'retired', 'all'], default='active')
    _lk_common(p)

    p = lk.add_parser('sample', help='查 skill 内嵌样本库（无词=全量清单）')
    p.add_argument('terms', nargs='*', help='按样本名称或标签搜关键词')
    p.add_argument('--tag', help='精确匹配标签（如 美妆个护、家居日用、通用；行业枚举见 vk doc asset-search）')
    p.add_argument('--fx', help='只看画布用到这个特效 kind 的样本（特效开发找集成测试样本）')
    _lk_common(p, '按唯一标签或样本完整名称查详情，加 --json 获取源码路径')

    p = lk.add_parser('session', help='定位会话：会话 id 必填，只探测几次 stat（不扫树）；无 id 打印用法与目录组织')
    p.add_argument('ref', nargs='?', help='会话 id（可粘 URL/文件名，大小写与尾缀自动清理）')
    p.add_argument('--group', help='只看某分组（工单根下的子目录名）')
    p.add_argument('--grep', help='按会话标题关键词过滤（有界：默认只读最近 --scan 条的 meta）')
    p.add_argument('--scan', type=int, default=400, help='--grep 最多读多少条 meta（默认 400，配合 --all 扫全量）')
    p.add_argument('--all', action='store_true', help='--grep 扫全量（慢，慎用）')
    _lk_common(p)

    p = lk.add_parser('job', help='定位工单：工单号必填，只探测几次 stat（不扫树）；无 id 打印用法与目录组织')
    p.add_argument('ref', nargs='?', help='工单号（如 vk-261009-2039-0031）')
    p.add_argument('--group', help='只看某分组（工单根下的子目录名）')
    p.add_argument('--grep', help='按工单标题（JOB.md / DESIGN.md 首标题）过滤，有界读')
    p.add_argument('--scan', type=int, default=200, help='--grep 最多读多少条标题（默认 200，配合 --all 扫全量）')
    p.add_argument('--all', action='store_true', help='--grep 扫全量（慢，慎用）')
    _lk_common(p)

    p = lk.add_parser('fx', help='找一个实际使用公共特效的已发布工单和干净镜头片段，给出复制步骤')
    p.add_argument('kind', help='公共特效名称（kind，如 popword；兼容旧别名）')
    p.add_argument('--job', help='只查指定参考工单，不查其他工单')
    p.add_argument('--scan', type=int, default=200, help='最多检查最近多少个工单（1～200，命中即停）')
    p.add_argument('--json', action='store_true', help='只输出机器可读结果')

    p = lk.add_parser('hot', help='查热点（assets/trends；默认剔红线排除、按实时热度排）')
    p.add_argument('terms', nargs='*')
    p.add_argument('--verdict', action='append', help='按判定过滤，可多次（如 强推荐/可用/备选）')
    p.add_argument('--fresh', type=int, metavar='D', help='只看最近 D 天采集的（窗口期核对）')
    p.add_argument('--blocked', action='store_true', help='连红线排除的也查')
    p.add_argument('--platform', help='按平台过滤（如 抖音/微博/百度/知乎/B站/小红书）')
    p.add_argument('--tag', help='按场景标签过滤（如 美食/穿搭美妆/宠物/生活场景）')
    p.add_argument('--entry-type', help='按词条类型过滤（热搜词条/视频内容/社区提问/资讯文章/影视片单/音频热榜）')
    p.add_argument('--date', help='按采集日期过滤（YYYY-MM-DD）')
    p.add_argument('--order', choices=['live', 'hot', 'ad', 'resonance'], default='live',
                   help='排序：live=实时热度（平台水位加权×时间衰减，默认） hot=热值百分位 '
                        'ad=广告适配分 resonance=共鸣分')
    _lk_common(p)

    p = lk.add_parser('prod', help='查商品（本地 data/library.db 商品表：关键词或 --get <id>）')
    p.add_argument('query', nargs='?', help='关键词')
    _lk_common(p)

    s = add('fetch', cmd_fetch,
            '下载公共媒体 URL → 本地文件（目标已存在报错、不缓存/不复用/不覆盖、不落共享临时目录；'
            'links 带 sha256=… 时校验内容；--start/--end 截取+归一化+切点吸附）')
    s.add_argument('urls', nargs='+', help='公共 http(s) 媒体 URL，可多个')
    s.add_argument('-o', '--out', help='单个 URL 的落盘路径（多 URL 用 --dir；写本单 assets/）')
    s.add_argument('--dir', help='落盘目录（多 URL 用；文件名取 URL basename 安全化；写本单 assets/）')
    s.add_argument('--no-sha-check', action='store_true',
                   help='跳过下载内容与链接 sha256 签名的核对（仅当确认对方服务端会改码）')
    s.add_argument('--force', action='store_true', help='已取消（fetch 不覆盖已有文件，换新文件名）')
    s.add_argument('--start', type=float, default=None,
                   help='截取起点秒（与 --end 搭配出片段）')
    s.add_argument('--end', type=float, default=None, help='截取终点秒（缺省=到片尾）')
    s.add_argument('--fps', type=int, default=None,
                   help='输出帧率（Shot(source=) 直引必须 == RenderPlan.fps，默认 24 传 --fps 24）')
    s.add_argument('--size', default=None, help='输出分辨率 WxH（如 720x1280，与 RenderPlan 一致渲染期不再缩放）')
    s.add_argument('--snap', choices=['both', 'in', 'out', 'none'], default='both',
                   help='切点吸附：切入/切出点先做局部 1s 分镜检测，自动吸到阈值内最近的硬切（；默认 both）')
    s.add_argument('--snap-window', type=float, default=1.0,
                   help='局部分镜检测窗口单边秒数（默认 1.0，即切点 ±1s 内找切点）')
    s.add_argument('--snap-threshold', type=float, default=0.5,
                   help='吸附阈值秒数：切点距离阈值内才吸附（默认 0.5；阈值内无切点保持原切点）')

    s = add('probe', cmd_probe, '只读探公共媒体规格（画幅/时长/帧率/音轨），不下载整片')
    s.add_argument('urls', nargs='+', help='公共 http(s) 媒体 URL，可多个（逐个快速探测）')
    s.add_argument('--json', action='store_true', help='输出 JSON（脚本里筛 9:16 用）')
    s.add_argument('--timeout', type=float, default=30.0, help='单条探测超时秒（默认 30）')

    p = lk.add_parser('font', help='查字体（包内标准字体与工作区授权扩展）')
    p.add_argument('terms', nargs='*', help='关键词（文件名/font-family/用途包含即命中）')
    _lk_common(p)

    s = add('preview', cmd_preview, '窗口预览：渲染某锚点附近一小段（特效迭代用；--at 用锚点，不收帧号）')
    s.add_argument('data')
    s.add_argument('--at', help='画布：锚点表达式 S05（整段）/ S05@2.5（段首+2.5s）/ '
                                'S05:奖励（词锚）/ S05:奖励#2@0.3 / S05:end@-0.5；'
                                'HTML：秒数，逗号写多个则出拼板（如 0.5,3,12.5）')
    s.add_argument('--dur', type=float, default=4.0,
                   help='窗口时长秒（点锚默认 4；0=单帧 PNG；整段锚忽略此项）')
    s.add_argument('--fx', help="只叠这些特效（fx id 或 kind，逗号分隔）；'none'=全不叠（看纯画面）")
    s.add_argument('--no-subs', action='store_true', help='关字幕层')
    s.add_argument('--sheet', type=int, default=0, help='另出 N 帧拼板 PNG（直接看图迭代）；HTML：全片均匀抽 N 帧')
    s.add_argument('-o', '--out')
    s.add_argument('--list', action='store_true', help='列出全部段/特效的实测时刻（挑 --at 用，不算时间）')
    s.add_argument('--work')

    return ap


def main(argv: list[str] | None = None) -> int:
    _load_dotenv()
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print('\n已中断')
        return 130
    except SystemExit:
        raise
    except Exception as e:                                   # noqa: BLE001
        if isinstance(e, ModuleNotFoundError) and e.name and not e.name.startswith('videokit'):
            print(f'\n本地 videokit 缺少依赖 {e.name}。请在仓库根按 README 的「安装」一节装好依赖，'
                  '然后重试同一条命令。', file=sys.stderr)
            return 127
        from .model import DataError
        from .gen.prompts import PromptError
        from .pipeline.preview import PreviewError
        from .render.chrome import RenderError
        if isinstance(e, (DataError, PromptError, PreviewError)):
            print(f'\n画布或参数写法有问题（不是工具故障），按下面的提示修改后重试：\n{e}',
                  file=sys.stderr)
            return 2
        if isinstance(e, RenderError):
            print(f'\n渲染没有完成：{e}', file=sys.stderr)
            return 1
        raise


if __name__ == '__main__':
    sys.exit(main())
