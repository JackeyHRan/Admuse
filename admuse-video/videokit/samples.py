"""样本 = git 跟踪的画布源码 + 本工作区自己的素材。

* 源码 `samples/canvas/<id>/`（`<id>.py` + 配套 `*.jsx|tsx`）进 git，是 Agent 参考、样本页
  展示与重新渲染用的同一份。
* 素材（抽卡、配音、ASR、`assets/` 等）和渲染产物（`output/`、`clips/`、`manifest.json`）放在同一
  目录但不进 git：测试与正式各一份工作区，各有各的素材与成片，测试里渲染不会碰到线上。
  素材由 `prepare()` 从来源工单（或另一个工作区）补齐：媒体走 `rsync -aruvP --link-dest`，
  同盘时直接硬链接不占双份空间，跨盘自动退回复制。
* 画布引用素材一律写样本目录内的相对路径（`assets/x.png`），不写 `production/jobs/...`：
  工单目录测试和正式共用，引用它等于让共享目录决定样本长什么样。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

SOURCE_SUFFIXES = ('.py', '.jsx', '.tsx')        # 只有这些进 git
INDEX_PARTS = ('samples', 'index')
SAMPLE_PARTS = ('samples', 'canvas')
JOB_GROUPS = ('api', 'batch')

# 素材里只有大块二进制走硬链接；JSON 台账要改写绝对路径，必须是独立副本
_LINK_SUFFIXES = {'.mp4', '.mov', '.webm', '.mkv', '.wav', '.mp3', '.m4a', '.aac', '.flac', '.ogg',
                  '.png', '.jpg', '.jpeg', '.webp', '.gif', '.bmp'}
# 来源工单里不属于素材的东西：渲染产物、人工核验、草稿与缓存（文档与源码另按后缀排除）
_JOB_SKIP = {'__pycache__', 'work', 'output', 'manifest.json', 'review.json', '.Trash'}
_DOC_SUFFIXES = ('.md', '.txt', '.zip', '.html')
# .vk/<key>/ 下渲染、预览与打包缓存都能重建，不搬
_STATE_SKIP = {'runs', 'tmp', 'cache', 'preview', 'probe_frames', 'timeline.json',
               'scene_fit.html', 'scene_guard.html', 'fx_bundle.js', 'fx_bundle.hash',
               'vk_jobfx_entry.tsx'}
# 从另一个工作区搬时连渲染产物一起搬（推广测试里验收过的那一版），只跳过缓存和草稿
_WORKSPACE_SKIP = {'__pycache__', 'work'}
_WORKSPACE_STATE_SKIP = {'tmp', 'cache'}

_JOB_LITERAL = re.compile(r"""(?<![\w/])(?P<q>[fFrRbBuU]{0,2}['"`])production/""")


def skill_root() -> Path:
    """安装后的 skill 根：源码仓库、wheel 和 npx 安装都由 resource_root() 定位。"""
    from .host import resource_root
    return resource_root()


def index_dir(root: Path | str) -> Path:
    from .host import sample_parts
    return Path(root).joinpath(*sample_parts(index=True))


def sample_dir(root: Path | str, sample_id: str) -> Path:
    from .host import sample_parts
    return Path(root).joinpath(*sample_parts()) / sample_id


def sample_of(path: Path | str) -> str | None:
    """路径属于哪个样本目录（`…/samples/canvas/<id>/…`）；不在样本目录里返回 None。"""
    p = Path(os.path.abspath(path))
    for d in (p, *p.parents):
        if (d.parent.parent.name, d.parent.name) == SAMPLE_PARTS:
            return d.name
    return None


def source_files(folder: Path | str) -> list[str]:
    folder = Path(folder)
    if not folder.is_dir():
        return []
    return sorted(f.name for f in folder.iterdir() if f.is_file() and f.suffix in SOURCE_SUFFIXES)


def load_entries(root: Path | str) -> list[dict]:
    """样本索引（一个样本一个 JSON）；坏文件跳过，不让一条样本拖垮清单。"""
    base = index_dir(root)
    out: list[dict] = []
    if not base.is_dir():
        return out
    for f in sorted(base.iterdir()):
        if not f.is_file() or f.suffix.lower() != '.json':
            continue
        try:
            entry = json.loads(f.read_text(encoding='utf-8'))
        except Exception:      # noqa: BLE001
            continue
        if isinstance(entry, dict):
            entry.setdefault('id', f.stem)
            out.append({**entry, '_index': f})
    return out


def entry_of(root: Path | str, sample_id: str) -> dict | None:
    return next((e for e in load_entries(root) if str(e.get('id')) == sample_id), None)


def canvas_of(root: Path | str, entry: dict) -> Path:
    code = str(entry.get('code') or '')
    if code:
        return Path(root) / code
    sid = str(entry.get('id'))
    return sample_dir(root, sid) / f'{sid}.py'


# ── 画布引用：只能指向样本目录自己 ───────────────────────────────────

def localize(text: str, job_id: str) -> str:
    """把指向来源工单目录的路径字面量改成样本目录内的相对路径。

    `'production/jobs/<id>/assets/a.png'`、`f'production/jobs/{JOB}/assets'`、分组工单
    `'production/jobs/<id>/…'` 都改成 `'assets/…'`；vk 按「画布所在目录」解析相对路径。
    """
    groups = '|'.join(JOB_GROUPS)
    job = re.escape(job_id)
    pattern = re.compile(rf"""(?P<p>[fFrR]{{0,2}})(?P<q>['"])production/jobs/(?:(?:{groups})/)?(?:{job}|\{{JOB\}})/"""
                         rf"""(?P<body>[^'"\n]*)(?P=q)""")

    def local(m: re.Match) -> str:
        prefix = m.group('p') if '{' in m.group('body') else m.group('p').replace('f', '').replace('F', '')
        return f"{prefix}{m.group('q')}{m.group('body')}{m.group('q')}"
    return pattern.sub(local, text)


def job_refs(text: str) -> list[tuple[int, str]]:
    """源码里仍以 `production/` 开头的路径字面量（行号, 行）——注释与文档字符串里的说明不算。"""
    out: list[tuple[int, str]] = []
    in_doc = False
    for no, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        quotes = stripped.count('"""') + stripped.count("'''")
        if in_doc or stripped.startswith(('#', '//', '*')):
            in_doc = in_doc != bool(quotes % 2)
            continue
        if quotes % 2:
            in_doc = True
            continue
        if _JOB_LITERAL.search(line):
            out.append((no, stripped))
    return out


# ── 素材：每个工作区自己补齐 ─────────────────────────────────────────

def _job_dir(root: Path, entry: dict) -> Path | None:
    job = str(entry.get('job') or '')
    d = root / job if job else None
    return d if d is not None and d.is_dir() else None


def _version_clip_dirs(job_dir: Path) -> set[str]:
    """manifest 里登记的逐版本片段目录（`clips/<版本>`）是渲染产物，不是素材。"""
    try:
        man = json.loads((job_dir / 'manifest.json').read_text(encoding='utf-8'))
    except Exception:          # noqa: BLE001
        return set()
    return {str(v.get('clips')) for v in man.get('versions', []) if v.get('clips')}


def _job_media(job_dir: Path) -> list[Path]:
    """来源工单里属于样本素材的文件（相对 job_dir）。"""
    clips = _version_clip_dirs(job_dir)
    out: list[Path] = []
    for item in sorted(job_dir.iterdir()):
        name = item.name
        if name in _JOB_SKIP or (item.is_file() and (item.suffix in SOURCE_SUFFIXES
                                                       or item.suffix in _DOC_SUFFIXES
                                                       or '.bak' in name)):
            continue
        if name == '.vk':
            for key in sorted(item.iterdir()):
                if key.is_dir() and key.name not in _STATE_SKIP:
                    out += _walk(key, job_dir, _STATE_SKIP)
            continue
        if name == 'clips' and item.is_dir():
            for sub in sorted(item.iterdir()):
                if f'clips/{sub.name}' not in clips:
                    out += [sub.relative_to(job_dir)] if sub.is_file() else _walk(sub, job_dir, set())
            continue
        out += [item.relative_to(job_dir)] if item.is_file() else _walk(item, job_dir, set())
    return out


def _workspace_media(src: Path) -> list[Path]:
    out: list[Path] = []
    for item in sorted(src.iterdir()):
        if item.name in _WORKSPACE_SKIP or (item.is_file() and item.suffix in SOURCE_SUFFIXES):
            continue
        if item.name == '.vk':
            for key in sorted(item.iterdir()):
                if key.is_dir() and key.name not in _WORKSPACE_STATE_SKIP:
                    out += _walk(key, src, _WORKSPACE_STATE_SKIP)
            continue
        out += [item.relative_to(src)] if item.is_file() else _walk(item, src, set())
    return out


def _walk(folder: Path, base: Path, skip_top: set[str]) -> list[Path]:
    out: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(folder):
        if Path(dirpath) == folder:
            dirnames[:] = [d for d in dirnames if d not in skip_top]
            filenames = [f for f in filenames if f not in skip_top]
        dirnames[:] = [d for d in dirnames if d != '__pycache__']
        out += [(Path(dirpath) / f).relative_to(base) for f in sorted(filenames)
                if not f.endswith(('.lock', '.tmp')) and f != '.lock']
    return out


def _path_rewriter(sample_id: str, dst: Path, extra: list[str]):
    """台账里的绝对路径指向原工单（甚至别的仓库），搬过来后要指向本样本目录。"""
    groups = '|'.join(JOB_GROUPS)
    pats = [re.compile(rf'^/.*?/production/jobs/(?:(?:{groups})/)?{re.escape(sample_id)}(?=/|$)')]
    pats += [re.compile(rf'^{re.escape(p)}(?=/|$)') for p in extra]
    target = str(dst).replace('\\', '\\\\')

    def one(value: str) -> str:
        for p in pats:
            value = p.sub(target, value, count=1)
        return value

    def walk(node):
        if isinstance(node, str):
            return one(node)
        if isinstance(node, list):
            return [walk(v) for v in node]
        if isinstance(node, dict):
            return {one(k): walk(v) for k, v in node.items()}
        return node

    def rewrite(text: str) -> str:
        try:
            data = json.loads(text)
        except ValueError:
            return text
        new = walk(data)
        return text if new == data else json.dumps(new, ensure_ascii=False, indent=1)
    return rewrite


def _same_file(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def _up_to_date(a: Path, b: Path) -> bool:
    """跟 rsync 的快速判定一致：同一个 inode，或 size+mtime 相同，就当没变。"""
    if _same_file(a, b):
        return True
    try:
        sa, sb = a.stat(), b.stat()
    except OSError:
        return False
    return sa.st_size == sb.st_size and int(sa.st_mtime) == int(sb.st_mtime)


# rsync 统一入口：同一次搬运用 --link-dest 指回源目录，size+mtime 一致的文件直接硬链接
_RSYNC = ('rsync', '-aruvP')


def _rsync(src: Path, dst: Path, rels: list[Path], *, link_dest: Path,
           verbose: bool = False) -> str:
    """把 rels 里的文件从 src 搬到 dst；返回 rsync 的原始输出（失败时拼进报错）。"""
    if shutil.which(_RSYNC[0]) is None:
        raise RuntimeError(f'补齐样本素材需要 {_RSYNC[0]}：请先安装 rsync（本机没有，无法把素材搬进样本目录）')
    dst.mkdir(parents=True, exist_ok=True)
    cmd = [*_RSYNC, '--files-from=-', '--from0', f'--link-dest={link_dest}', f'{src}/', f'{dst}/']
    payload = b'\0'.join(str(r).encode('utf-8', 'surrogateescape') for r in rels)
    proc = subprocess.run(cmd, input=payload, capture_output=True)
    out = (proc.stdout + proc.stderr).decode('utf-8', 'replace')
    if verbose:
        print(out, end='')
    if proc.returncode != 0:
        raise RuntimeError(f'rsync 搬运素材失败（退出码 {proc.returncode}）：{out.strip()[-400:]}')
    return out


def _place_json(src: Path, dst: Path, rewrite, write: bool) -> str:
    """台账 JSON 要改写绝对路径，逻辑与搬运无关：内容没变就是 skip。"""
    text = src.read_text(encoding='utf-8', errors='replace')
    new = rewrite(text)
    if dst.exists() and dst.read_text(encoding='utf-8', errors='replace') == new:
        return 'skip'
    if write:
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_name(f'.{dst.name}.tmp.{os.getpid()}')
        tmp.write_text(new, encoding='utf-8')
        shutil.copystat(src, tmp)
        os.replace(tmp, dst)
    return 'copy'


def _prepare_counts(src: Path, dst: Path, rels: list[Path], rewrite, *,
                    overwrite: bool, write: bool, verbose: bool = False) -> dict:
    """已存在的跳过；JSON 改写后复制；其余交给 rsync 一次搬完（跨盘自动退回复制）。"""
    counts = {'link': 0, 'copy': 0, 'skip': 0}
    need: list[Path] = []
    for rel in rels:
        s_file, d_file = src / rel, dst / rel
        if d_file.exists() and (not overwrite or _up_to_date(s_file, d_file)):
            counts['skip'] += 1
        elif s_file.suffix == '.json':
            counts[_place_json(s_file, d_file, rewrite, write)] += 1
        else:
            need.append(rel)
    if need and write:
        # --link-dest 的相对路径按目标目录解释，必须给绝对路径，否则同盘也不会硬链接
        src_abs = Path(os.path.abspath(src))
        _rsync(src_abs, Path(os.path.abspath(dst)), need, link_dest=src_abs, verbose=verbose)
    for rel in need:
        if write:
            counts['link' if _same_file(src / rel, dst / rel) else 'copy'] += 1
        else:      # 预览：媒体跨界统一说「硬链接」，实际跨盘 rsync 会退回复制
            counts['link' if (src / rel).suffix.lower() in _LINK_SUFFIXES else 'copy'] += 1
    return counts


def prepare(root: Path | str, ids: list[str] | None = None, *,
            source_root: Path | str | None = None, write: bool = False) -> list[dict]:
    """补齐样本素材（不碰 git 跟踪的源码）。

    默认从索引登记的来源工单补：只加缺的文件，已有的（包括本工作区新生成的抽卡与台账）不覆盖。
    `source_root` 指另一个工作区（如正式环境从测试环境取验收过的那一版）：同名样本目录的素材
    与渲染产物整体镜像过来，覆盖不同的文件，不删多余文件。
    """
    root = Path(os.path.abspath(root))      # 台账里写的是绝对路径：相对根会随 worker 的工作目录失效
    source_root = Path(os.path.abspath(source_root)) if source_root is not None else None
    wanted = set(ids or ())
    out: list[dict] = []
    for entry in load_entries(root):
        sid = str(entry['id'])
        if wanted and sid not in wanted:
            continue
        dst = sample_dir(root, sid)
        if source_root is not None:
            src = sample_dir(source_root, sid)
            if not src.is_dir():
                out.append({'id': sid, 'skipped': f'{src} 不存在'})
                continue
            files = _workspace_media(src)
            extra = sorted({str(src), str(src.resolve())}, key=len, reverse=True)
        else:
            src = _job_dir(root, entry)
            if src is None:
                out.append({'id': sid, 'skipped': f"来源工单 {entry.get('job') or '(未登记)'} 不存在"})
                continue
            files = _job_media(src)
            extra = sorted({str(src), str(src.resolve())}, key=len, reverse=True)
        counts = _prepare_counts(src, dst, files, _path_rewriter(sid, dst, extra),
                                overwrite=source_root is not None, write=write)
        out.append({'id': sid, 'source': str(src), **counts, 'skipped': ''})
    return out


_DOCSTRING = re.compile(r'(?s)""".*?"""' r"|'''.*?'''")
_BLOCK_COMMENT = re.compile(r'(?s)/\*.*?\*/')
_LINE_COMMENT = re.compile(r'(?m)(?<!:)//[^\n]*')
_STRING_LITERAL = re.compile(r"""['"]([^'"\n{}]+)['"]""")
# 只有这些目录里的文件是样本自己要补的素材；BGM/sfx/人设按名字查共享库，不算
_SAMPLE_MEDIA_DIRS = ('assets/', '旁白/', 'clips/')


def _without_comments(text: str) -> str:
    """去掉文档字符串与注释：里面的示例路径不代表画布真的读这个文件。"""
    text = _BLOCK_COMMENT.sub('', _DOCSTRING.sub('', text))
    return _LINE_COMMENT.sub('', text)


def missing_media(folder: Path | str) -> list[str]:
    """画布引用的样本目录内素材里，哪些还没补到这个工作区。

    只认源码里写死的 `assets/…`、`旁白/…`、`clips/…` 路径；共享库（assets/、runtime/）和
    按名字查库的素材（BGM、音效、人设）不归此项检查。返回空列表不代表镜头已有素材。
    """
    folder = Path(folder)
    missing: set[str] = set()
    for name in source_files(folder):
        try:
            text = _without_comments((folder / name).read_text(encoding='utf-8'))
        except OSError:
            continue
        for m in _STRING_LITERAL.finditer(text):
            path = m.group(1).strip()
            if not path.startswith(_SAMPLE_MEDIA_DIRS):
                continue
            if not (folder / path).exists():
                missing.add(path)
    return sorted(missing)


def inspect_shot_media(project, *, repo_root: Path, work: Path) -> dict:
    """只读检查镜头素材，不下载、不探测媒体内容，也不运行编译。"""
    from .gen.vault import Vault
    from .model import asset_candidates, is_url_source

    vault = Vault(work / 'vault')
    pending, missing, remote = [], {}, []
    for shot in project.shots:
        if shot.kind == 'blank':
            continue
        if shot.source:
            if is_url_source(shot.source):
                remote.append(shot.id)
                continue
            candidates = asset_candidates(shot.source, repo_root=repo_root,
                                          assets_root=project.assets_root,
                                          data_dir=project.meta.get('_data_dir', ''))
            local = next((p for p in candidates if p.exists()), None)
            if local is None or not local.is_file():
                missing[shot.id] = shot.source
            continue
        try:
            take = vault.slot(shot.id, create=False).active()
            if take is None or not Path(take.file).is_file():
                pending.append(shot.id)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            pending.append(shot.id)
    return {'pending': pending, 'missing': missing, 'remote': remote}


# ── 体检 ─────────────────────────────────────────────────────────────

def inspect_entry(root: Path | str, entry: dict) -> dict:
    root = Path(root)
    sid = str(entry.get('id'))
    code = canvas_of(root, entry)
    folder = code.parent
    refs = []
    for name in source_files(folder):
        try:
            text = (folder / name).read_text(encoding='utf-8')
        except OSError:
            continue
        refs += [f'{name}:{no}: {line}' for no, line in job_refs(text)]
    problems = []
    if not code.is_file():
        problems.append(f'主画布 {code.relative_to(root) if code.is_relative_to(root) else code} 不存在')
    elif folder != sample_dir(root, sid):
        problems.append('索引 code 必须指向 samples/canvas/<样本ID>/ 里的画布')
    if refs:
        problems.append('画布仍引用 production/ 下的共享目录，素材路径要改成样本目录内的相对路径')
    missing = missing_media(folder)
    return {
        'id': sid,
        'code': code.relative_to(root).as_posix() if code.is_relative_to(root) else str(code),
        'code_exists': code.is_file(),
        'files': source_files(folder),
        'job': str(entry.get('job') or ''),
        'media': not missing,  # 仅指固定路径；不代表镜头素材已齐
        'missing': missing,
        'job_refs': refs,
        'problems': problems,
        'index': str(entry.get('_index') or ''),
    }


def inspect_all(root: Path | str) -> list[dict]:
    return [inspect_entry(root, e) for e in load_entries(root)]


def render_report(rows: list[dict]) -> list[str]:
    lines: list[str] = []
    for r in rows:
        mark = '✗' if r['problems'] else ('✅' if r['media'] else '△')
        state = ('有问题' if r['problems'] else '未发现缺失的固定素材路径' if r['media']
                 else '固定素材路径缺少本地文件')
        lines.append(f"{r['id']:<24} {mark} {state}  源码 {r['code']}")
        for p in r['problems']:
            lines.append(f"{'':<24} {p}")
        for p in r.get('missing') or []:
            lines.append(f"{'':<24} 缺素材 {p}")
        for ref in r['job_refs'][:5]:
            lines.append(f"{'':<24}   {ref}")
    return lines


# ── 新样本：从工单收入 ───────────────────────────────────────────────

def _job_ref(root: Path, job_dir: Path) -> str:
    """来源工单写成相对 root 的路径（只用于追溯），不在 root 内则保留原样。

    不用 resolve()：workspace 可能是软链，跟随软链会
    resolve 到 root 之外，索引就记成绝对路径了。
    """
    try:
        return job_dir.absolute().relative_to(root.absolute()).as_posix()
    except ValueError:
        return str(job_dir)


def adopt(root: Path | str, job_dir: Path | str, *, note: str = '', tags: list[str] | None = None,
          write: bool = False) -> dict:
    """把一个工单收成样本：源码复制进 git 跟踪目录并改成相对路径、写索引、补齐素材。

    只认以工单号开头的源码文件（integrate.py / probe.py 这类一次性脚本不收）。
    收完要像改其他代码一样提交，合入 main 才在正式环境出现。
    """
    root = Path(root)
    job_dir = Path(job_dir)
    sid = job_dir.name
    dst = sample_dir(root, sid)
    names = [n for n in source_files(job_dir) if n.startswith(sid)]
    if not names:
        raise ValueError(f'工单 {job_dir} 里没有以 {sid} 开头的画布源码')
    main = f'{sid}.py' if f'{sid}.py' in names else next((n for n in names if n.endswith('.py')), '')
    if not main:
        raise ValueError(f'工单 {job_dir} 里没有 Python 画布')
    index = index_dir(root) / f'{sid}.json'
    if dst.exists() and source_files(dst) or index.exists():
        raise ValueError(f'样本 {sid} 已存在：改样本请直接改 {dst.relative_to(root)} 里的源码')
    entry = {
        'id': sid,
        'job': _job_ref(root, job_dir),
        'note': note.strip(),
        'created': datetime.now().strftime('%Y-%m-%d'),
        'tags': [t for t in (tags or []) if t],
        'code': '/'.join((*SAMPLE_PARTS, sid, main)),
    }
    if write:
        dst.mkdir(parents=True, exist_ok=True)
        for name in names:
            text = (job_dir / name).read_text(encoding='utf-8')
            (dst / name).write_text(localize(text, sid), encoding='utf-8')
        index.parent.mkdir(parents=True, exist_ok=True)
        index.write_text(json.dumps(entry, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return {**entry, 'files': names}
