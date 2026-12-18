"""网页「添加至样本」：把一个工单收成样本。

源码与索引交给 videokit 的 samples 模块（adopt 复制画布源码、把 `production/…` 路径改写成样本内
相对路径并写索引；prepare 用硬链接补齐素材）。成片与发布清单是渲染产物，prepare 按设计跳过，
这里单独搬一份，样本卡片才有封面、画幅和时长。

样本源码是 git 跟踪的代码，收进来仍是代码变更：要照常提交，合入 main 才会出现在正式环境。
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import threading
from datetime import datetime
from pathlib import Path

from . import store
from .common import ROOT, VIDEOKIT_DIR, is_job_name, write_json

#: 样本索引与源码目录（与 videokit.samples 同口径）
INDEX_PARTS = ('samples', 'index')
SAMPLE_PARTS = ('samples', 'canvases')
#: 原生页面画布的入口名：没有 Python 画布的工单按它收样本
HTML_ENTRIES = ('index.html',)

_LOCK = threading.Lock()
_ACTIVE_LOCK = threading.Lock()
_ACTIVE: set[str] = set()


def _process_start(pid: int) -> str:
    try:
        return Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()[19]
    except (OSError, IndexError):
        return ''


def _adoption_path(job: str) -> Path:
    # 运行状态只留本工作区，不混入 git 跟踪的样本索引。
    return ROOT.joinpath(*INDEX_PARTS, '.adoptions', f'{job}.json')


def _adoption_record(job: str, state: str, error: str = '') -> None:
    write_json(_adoption_path(job), {'state': state, 'error': error,
                                   'pid': os.getpid(), 'process_start': _process_start(os.getpid())})


def status(job: str) -> dict:
    """只读添加状态；索引已创建不代表素材搬运已结束。"""
    if not is_job_name(job) or store.sample_id_of(job):
        raise LookupError(f'工单名不合法：{job}')
    with _ACTIVE_LOCK:
        if job in _ACTIVE:
            return {'state': 'adding', 'error': ''}
    index = ROOT.joinpath(*INDEX_PARTS) / f'{job}.json'
    dst = ROOT.joinpath(*SAMPLE_PARTS) / job
    marker = _adoption_path(job)
    try:
        record = json.loads(marker.read_text(encoding='utf-8')) if marker.is_file() else {}
        if not isinstance(record, dict):
            raise ValueError('添加状态记录无效')
        if record.get('state') == 'adding':
            pid = int(record.get('pid') or 0)
            start = record.get('process_start')
            with _ACTIVE_LOCK:
                active = job in _ACTIVE
            alive = active or bool(start and pid != os.getpid() and _process_start(pid) == start)
            return {'state': 'adding' if alive else 'failed',
                    'error': '' if alive else '添加过程已中断，尚未确认完成'}
        if record.get('state') == 'failed':
            return {'state': 'failed', 'error': record.get('error') or '添加未完成'}
        if not index.is_file() and not dst.exists():
            return {'state': 'not_added', 'error': ''}
        entry = json.loads(index.read_text(encoding='utf-8'))
        if not isinstance(entry, dict):
            raise ValueError('索引无效')
        code = ROOT / str(entry.get('code') or '')
        # 兼容没有添加记录的旧样本，以源码、成片及引用素材是否齐全为准。
        if not code.is_file() or not code.resolve().is_relative_to(dst.resolve()):
            raise ValueError('样本源码缺失')
        mf = _manifest(dst)
        film = _final(dst, mf)
        if film is None or not film.resolve().is_relative_to(dst.resolve()):
            raise ValueError('样本成片尚未就绪')
        if _lib().missing_media(dst):
            raise ValueError('样本素材尚未补齐')
        return {'state': 'added', 'error': ''}
    except (OSError, ValueError, TypeError, AttributeError) as e:
        return {'state': 'failed', 'error': str(e) or '样本尚未完整添加'}


def _lib():
    """videokit 的 samples 模块（与 store 同一套 sys.path 处理）。"""
    if str(VIDEOKIT_DIR) not in sys.path:
        sys.path.insert(0, str(VIDEOKIT_DIR))
    from videokit import samples
    return samples


def _manifest(d: Path) -> dict:
    try:
        mf = json.loads((d / 'manifest.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return mf if isinstance(mf, dict) else {}


def _final(d: Path, mf: dict) -> Path | None:
    """工单的成片：清单登记的 master 优先，没有清单取 output/ 里最新的 mp4。"""
    master = d / mf['master'] if mf.get('master') else None
    if master is not None and master.is_file():
        return master
    try:
        films = [p for p in (d / 'output').iterdir() if p.is_file() and p.suffix.lower() == '.mp4']
    except OSError:
        return None
    return max(films, key=lambda p: (p.stat().st_mtime_ns, p.stat().st_size), default=None)


def _copy(src: Path, dst: Path) -> None:
    """同盘硬链接，跨盘退回复制（样本目录和工单常在同一块盘上，不该占双份空间）。"""
    if dst.exists() and dst.stat().st_size == src.stat().st_size:
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def _rel_film(job_dir: Path, dst: Path, mf: dict) -> str | None:
    """把成片搬进样本目录，返回样本内的相对路径。"""
    film = _final(job_dir, mf)
    if film is None:
        return None
    rel = film.relative_to(job_dir).as_posix()
    _copy(film, dst / rel)
    srt = job_dir / mf['srt'] if isinstance(mf.get('srt'), str) and mf.get('srt') else None
    if srt is not None and srt.is_file():
        _copy(srt, dst / mf['srt'])
    if mf and not (dst / 'manifest.json').exists():
        # 清单是样本卡片读画幅/时长/版本的唯一来源，原样带过来（路径都是相对工单目录的）
        (dst / 'manifest.json').write_text(json.dumps(mf, ensure_ascii=False, indent=1) + '\n',
                                           encoding='utf-8')
    return rel


def _html_canvas(job_dir: Path) -> str:
    """没有 Python 画布时的原生页面入口（视频类工单常这么写）。"""
    for name in HTML_ENTRIES:
        if (job_dir / name).is_file():
            return name
    pages = sorted(p.name for p in job_dir.iterdir() if p.is_file() and p.suffix.lower() == '.html')
    return pages[0] if len(pages) == 1 else ''


def _adopt_html(job_dir: Path, sid: str, *, note: str, tags: list[str]) -> dict:
    """原生页面工单：把入口页与同目录脚本复制进样本目录，再写索引（与 samples.adopt 同格式）。"""
    main = _html_canvas(job_dir)
    if not main:
        raise ValueError('工单里没有画布源码（既没有 Python 画布，也没有唯一的 index.html）')
    dst = ROOT.joinpath(*SAMPLE_PARTS) / sid
    index = ROOT.joinpath(*INDEX_PARTS) / f'{sid}.json'
    if dst.exists() or index.exists():
        raise ValueError(f'样本 {sid} 已存在')
    dst.mkdir(parents=True, exist_ok=True)
    names = [main] + sorted(p.name for p in job_dir.iterdir()
                            if p.is_file() and p.suffix.lower() in ('.js', '.jsx', '.tsx', '.css')
                            and p.name not in ('anim.js', 'media.js'))
    for name in names:
        (dst / name).write_text(_lib().localize((job_dir / name).read_text(encoding='utf-8'), sid),
                                encoding='utf-8')
    entry = {
        'id': sid,
        'job': job_dir.absolute().relative_to(ROOT.absolute()).as_posix(),
        'note': note.strip(),
        'created': datetime.now().strftime('%Y-%m-%d'),
        'tags': [t for t in tags if t],
        'code': '/'.join((*SAMPLE_PARTS, sid, main)),
    }
    index.parent.mkdir(parents=True, exist_ok=True)
    index.write_text(json.dumps(entry, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return {**entry, 'files': names}


def adopt(job: str, *, note: str = '', tags: list[str] | None = None) -> dict:
    """工单 → 样本：源码+索引+素材+成片。

    返回 {id, job, code, files, note, tags, final, size, seconds, existed, warnings}；
    已是样本时返回 existed=True 的原样（不覆盖已有源码，按钮上点两次也不会坏事）；
    工单不存在抛 LookupError，样本名被占但目录残缺、工单没有成片抛 ValueError。
    """
    if not is_job_name(job):
        raise LookupError(f'工单名不合法：{job}')
    if store.sample_id_of(job):
        raise ValueError('这已经是一条样本了，不用再收')
    job_dir = store.job_dir(job)
    if not job_dir.is_dir():
        raise LookupError(f'工单 {job} 不存在')
    sid = job_dir.name
    index = ROOT.joinpath(*INDEX_PARTS) / f'{sid}.json'
    dst = ROOT.joinpath(*SAMPLE_PARTS) / sid
    mf = _manifest(job_dir)
    with _ACTIVE_LOCK:
        if job in _ACTIVE:
            raise ValueError('这条成片正在添加，页面会自动更新状态')
        _ACTIVE.add(job)
    recorded = False
    try:
        warnings: list[str] = []
        with _LOCK:
            if dst.is_dir() or index.is_file():
                return _existing(job_dir, sid, dst, index, mf)
            if _final(job_dir, mf) is None:
                raise ValueError('这单还没有成片：先渲染出片，再把成片加进样本库')
            _adoption_record(job, 'adding')
            recorded = True
            lib = _lib()
            try:
                entry = lib.adopt(ROOT, job_dir, note=note, tags=tags or [], write=True)
            except ValueError as e:
                if 'Python 画布' not in str(e):
                    raise
                entry = _adopt_html(job_dir, sid, note=note, tags=tags or [])
            dst = (ROOT / entry['code']).parent
            final = _rel_film(job_dir, dst, mf)
            # 保持原有素材搬运范围及同步添加流程。
            try:
                lib.prepare(ROOT, [sid], write=True)
            except Exception as e:                       # noqa: BLE001
                warnings.append(f'素材没补齐：{str(e)[:160]}')

        store.note_job(dst)
        _adoption_record(job, 'failed' if warnings else 'added', '; '.join(warnings))
        return {**_summary(entry, dst, mf, final), 'existed': False, 'warnings': warnings}
    except Exception as e:
        if recorded:
            _adoption_record(job, 'failed', str(e)[:200])
        raise
    finally:
        with _ACTIVE_LOCK:
            _ACTIVE.discard(job)


def _summary(entry: dict, dst: Path, mf: dict, final: str | None) -> dict:
    """接口返回：样本页要的东西都齐（工单名、源码路径、画幅、时长）。"""
    size = mf.get('size') if isinstance(mf.get('size'), dict) else {}
    latest = max((v for v in (mf.get('versions') or []) if isinstance(v, dict)),
                 key=lambda v: str(v.get('key') or ''), default={})
    return {
        'id': entry['id'],
        'job': store.sample_token(entry['id']),      # 打开样本页用的工单名
        'code': entry['code'],
        'files': entry.get('files') or [],
        'note': entry.get('note') or '',
        'tags': entry.get('tags') or [],
        'final': final,
        'size': {'width': size.get('width'), 'height': size.get('height')}
                if size.get('width') and size.get('height') else None,
        'seconds': latest.get('seconds'),
    }


def _existing(job_dir: Path, sid: str, dst: Path, index: Path, mf: dict) -> dict:
    """已经是样本：按已有索引回报，不重写源码（改样本要改那几份 git 跟踪的文件）。"""
    if not dst.is_dir() or not index.is_file():
        raise ValueError(f'样本名 {sid} 已被占用（样本库里有目录或索引，但两者不齐），先清理再收')
    try:
        entry = json.loads(index.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        entry = {}
    entry = {'id': sid, 'code': f"{'/'.join(SAMPLE_PARTS)}/{sid}",
             'files': sorted(p.name for p in dst.iterdir() if p.is_file()), **entry}
    film = _final(job_dir, mf)
    final = film.relative_to(job_dir).as_posix() if film is not None else None
    if final is not None and not (dst / final).exists():
        final = None                                 # 样本目录里还没搬成片：不谎报
    return {**_summary(entry, dst, mf, final), 'existed': True,
            'warnings': [f'样本库里已有 {sid}，没有覆盖']}
