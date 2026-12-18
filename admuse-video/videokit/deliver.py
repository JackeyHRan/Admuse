"""deliver.py —— 成片发布与工单目录规范（展示文件系统）"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from contextvars import copy_context
from datetime import datetime
from pathlib import Path

from .observability import span
from .process import child_env, cpu_threads, ffmpeg_args

JOB_DIR_REL = Path('production') / 'jobs'
JOB_GROUPS = ('front', 'batch', 'api')


def slug_of(project) -> str:
    """展示 slug：显式 Project.slug 优先，否则 title 净化。"""
    raw = getattr(project, 'slug', '') or project.title or project.job
    s = re.sub(r'[^0-9A-Za-z\u4e00-\u9fff_-]+', '-', raw).strip('-')
    return s or project.job


def version_key(run: Path | None, slug: str) -> str:
    """版本键 V<YYMMDD-HHMMSS>-<slug>。run 目录名 = YYYYMMDD-HHMMSS-PID。"""
    if run is not None:
        m = re.search(r'(\d{8})-(\d{6})-', run.name)
        if m:
            return f'V{m.group(1)[2:]}-{m.group(2)}-{slug}'
    now = datetime.now()
    return f'V{now:%y%m%d}-{now:%H%M%S}-{slug}'


def build_srt(subs: list[dict], fps: int = 24.0) -> str:
    """tl.subs（start/end 单位=帧）→ SRT。"""
    def _ts(f: float) -> str:
        ms = max(0, int(f * 1000 / fps))
        h, ms = divmod(ms, 3600000)
        m, ms = divmod(ms, 60000)
        s, ms = divmod(ms, 1000)
        return f'{h:02d}:{m:02d}:{s:02d},{ms:03d}'
    out, n = [], 0
    for srt in subs:
        n += 1
        out.append(f"{n}\n{_ts(srt['start'])} --> {_ts(srt['end'])}\n{srt['text']}\n")
    return '\n'.join(out)


def _shot_text(project, shot_id: str) -> str:
    """镜头口播文本（native 在 Shot.text；机内切在 Cut.text 拼接）。"""
    for sh in project.shots:
        if sh.id == shot_id:
            if getattr(sh, 'text', ''):
                return sh.text
            return ' '.join(c.text for c in getattr(sh, 'cuts', ()) if getattr(c, 'text', ''))
    return ''


def _bgm_meta(file_path: str, repo_root: Path) -> dict:
    """Look up BGM display metadata by ID or media filename."""
    info = {'name': Path(file_path).stem}
    try:
        from .lookup import connect_bgm
        base = Path(file_path).name
        with closing(connect_bgm(repo_root)) as con:
            row = con.execute('SELECT * FROM bgm_files '
                              'WHERE bgm_id = ? OR file_path LIKE ? OR name = ?',
                              (file_path, f'%/{base}', base)).fetchone()
        if row:
            row = dict(row)
            info.update(name=row['name'] or info['name'], mood=row['mood'] or '',
                        artist=row.get('artist') or '', duration=row['duration'])
    except Exception:                                  # noqa: BLE001
        pass
    return info


def _md5(p: Path) -> str:
    h = hashlib.md5()
    with open(p, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _clip_cache(job_dir: Path, key: str) -> dict[str, list[Path]]:
    """既有版本同镜头片段索引（新版本优先）：重渲只改一两个镜头时，
    未变镜头的片段内容逐字节相同（同 base 同帧区间切出）——直接硬链接
    既有文件，不再整份拷贝（实测跨版本 53% 字节是重复副本）。"""
    cache: dict[str, list[Path]] = {}
    vroot = job_dir / 'clips'
    if not vroot.is_dir():
        return cache
    for vdir in sorted(vroot.iterdir(), key=lambda p: p.name, reverse=True):
        if vdir.name == key or not vdir.is_dir():
            continue
        for f in vdir.glob('*.mp4'):
            cache.setdefault(f.stem, []).append(f)
    return cache


def _dedup_or_move(tmp: Path, dst: Path, candidates: list[Path]) -> None:
    """tmp 与既有片段内容一致 → 硬链接既有文件（零新增空间，inode 共享）；
    不一致（本镜头重抽/改过）→ tmp 落为正式片段。"""
    try:
        sz = tmp.stat().st_size
        h: str | None = None
        for c in candidates:
            try:
                if c.stat().st_size != sz:
                    continue
                if h is None:
                    h = _md5(tmp)
                if _md5(c) == h:
                    dst.unlink(missing_ok=True)
                    os.link(c, dst)
                    tmp.unlink(missing_ok=True)
                    return
            except OSError:                            # noqa: PERF203 —— 跨设备/竞态逐个跳过
                continue
        tmp.replace(dst)
    except OSError:
        # 去重失败兑底：直接落盘（publish 不能因优化挂掉）
        try:
            tmp.replace(dst)
        except OSError:
            pass


def _extract_clip(base: Path, start: int, end: int, fps: int, dst: Path,
                  candidates: list[Path] | None = None) -> None:
    """旧 run / 非硬切的兜底：严格抽取 base 的半开帧窗，不用毫秒舍入定位。"""
    from .media import FFMPEG, probe

    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() and dst.stat().st_size > 0:      # 幂等：重发不重切
        return
    if not (0 <= start < end and fps > 0):
        raise ValueError(f'片段帧窗无效：[{start}, {end}) / {fps}fps')
    tmp = dst.with_name(f'.tmp-{dst.name}')
    try:
        args = ['-y', '-loglevel', 'error', '-i', str(base), '-map', '0:v:0',
                '-vf', f'trim=start_frame={start}:end_frame={end},setpts=PTS-STARTPTS',
                '-frames:v', str(end - start), '-r', str(fps), '-an',
                '-c:v', 'libx264', '-crf', '18', '-preset', 'veryfast', str(tmp)]
        subprocess.run([FFMPEG, *ffmpeg_args(args, threads=1)],
                       check=True, env=child_env())
        got = probe(tmp)
        if (got.video_frames != end - start or not math.isfinite(got.fps)
                or abs(got.fps - fps) > 1e-6):
            raise RuntimeError(f'片段 {dst.name} 与时间轴不符：应为 {end - start} 帧 / {fps}fps，'
                               f'实际 {got.video_frames} 帧 / {got.fps:g}fps')
        _dedup_or_move(tmp, dst, candidates or [])
    finally:
        tmp.unlink(missing_ok=True)


def _clean_clip_index(project, run: Path, tl: dict) -> dict[str, Path]:
    """仅消费本 run 的完整硬切账本；任何结构/帧窗不兼容都走 base 兜底。

    timeline.json 目前不序列化 views/cuts，因此还要检查 project 与转场来源图层，
    防止同 run 重渲推镜/转场时误用遗留的 clips.json。不会改写或补建索引。
    """
    try:
        meta = getattr(project, 'meta', None) or {}
        if meta.get('views') or tl.get('views') or (tl.get('meta') or {}).get('views'):
            return {}
        if (any(getattr(sh, 'transition_out', '') for sh in project.shots)
                or tl.get('transitions')
                or any(sh.get('transition_out') or sh.get('trans_out')
                       for sh in [*tl.get('shots', []), *(tl.get('cuts') or [])])
                or any(str(layer.get('id', '')).startswith('transition.')
                       for layer in (tl.get('visual_layers') or []))):
            return {}
        root = run.resolve(strict=True)
        cuts = root / 'cuts'
        if not cuts.is_dir():
            return {}  # 后续 resolve 必须仍在 cuts 内，目录本身的符号链接也不能逃逸。
        index_path = (cuts / 'clips.json').resolve(strict=True)
        if not index_path.is_relative_to(cuts):
            return {}
        index = json.loads(index_path.read_text(encoding='utf-8'))
        fps = index['fps']
        if (type(fps) not in (int, float) or not math.isfinite(fps) or fps <= 0
                or fps != tl['fps']
                or any(type(index[k]) is not int or index[k] <= 0 or index[k] != tl[k]
                       for k in ('width', 'height'))):
            return {}
        shots = {}
        for sh in tl.get('shots', []):
            if type(sh['start']) is not int or type(sh['end']) is not int:
                return {}
            if sh['end'] <= sh['start']:
                continue  # B-roll 不占主轴，不在硬切索引里。
            if sh['id'] in shots or sh['start'] < 0:
                return {}
            shots[sh['id']] = (sh['start'], sh['end'])
        clips = index['clips']
        if not isinstance(clips, list) or len(clips) != len(shots):
            return {}
        found, cursor = {}, 0
        for clip in clips:
            sid, start, end, file = (clip[k] for k in ('id', 'start', 'end', 'file'))
            if (not isinstance(sid, str) or sid in found
                    or type(start) is not int or type(end) is not int
                    or start != cursor or end <= start or shots.get(sid) != (start, end)
                    or not isinstance(file, str) or file != f'cut_{sid}.mp4'
                    or Path(file).name != file or '\\' in file):
                return {}
            src = (cuts / file).resolve(strict=True)
            if not src.is_relative_to(cuts) or not src.is_file() or src.stat().st_size == 0:
                return {}
            found[sid], cursor = src, end
        return found if cursor == tl['total_frames'] else {}
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RuntimeError):
        return {}  # 缺失、旧格式、坏索引和逃逸路径均不阻断发布。


def _reuse_clean_clip(src: Path, start: int, end: int, tl: dict, dst: Path,
                     candidates: list[Path]) -> bool:
    """实测 clean cut 规格后直接发布；跨文件系统硬链接失败就复制。"""
    from .media import MediaError, probe

    if dst.exists() and dst.stat().st_size > 0:
        return True  # 已发布版本保持原样，连优化校验也不重做。
    tmp = dst.with_name(f'.tmp-{dst.name}')
    try:
        got = probe(src)
        if (not got.has_video or got.has_audio or got.video_frames != end - start
                or not math.isfinite(got.fps) or abs(got.fps - tl['fps']) > 1e-6
                or (got.width, got.height) != (tl['width'], tl['height'])):
            return False
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp.unlink(missing_ok=True)
        try:
            os.link(src, tmp)
        except OSError:
            shutil.copy2(src, tmp)
        _dedup_or_move(tmp, dst, candidates)
        return dst.exists() and dst.stat().st_size > 0
    except (OSError, MediaError, ValueError, TypeError, KeyError):
        return False
    finally:
        tmp.unlink(missing_ok=True)


@contextmanager
def _publish_span(run: Path, name: str, log):
    """观测只追加到 run/profile.jsonl，不改变交付目录或版本数据。"""
    clock = time.monotonic()
    status = '失败'
    try:
        with span(run, name, 'render'):
            yield
        status = '完成'
    finally:
        log(f'[deliver] {name}{status}，耗时 {time.monotonic() - clock:.2f} 秒')


def _copy_raw_clip(src: str | Path | None, dst: Path, candidates: list[Path] | None = None) -> bool:
    """B-roll 原始片段：vault 生成源 → clips/<key>/<id>.mp4"""
    if not src:
        return False
    src = Path(src)
    if not src.exists():
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() and dst.stat().st_size > 1024:
        return False
    # 内容与既有片段一致（同一 vault take 原样引用）→ 硬链接，不重拷
    for c in candidates or []:
        try:
            if c.stat().st_size == src.stat().st_size and _md5(c) == _md5(src):
                dst.unlink(missing_ok=True)
                os.link(c, dst)
                return True
        except OSError:
            continue
    shutil.copy2(src, dst)
    return True


def _copy_once(src: str | Path, dst: Path) -> bool:
    src = Path(src)
    if not src.exists():
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists():
        shutil.copy2(src, dst)
    return True


def _load_manifest(p: Path) -> dict:
    if p.exists():
        try:
            return json.loads(p.read_text(encoding='utf-8'))
        except Exception:                              # noqa: BLE001
            pass
    return {'versions': []}


def _ci_find(parent: Path, job: str) -> Path | None:
    """parent 下大小写不敏感精确查找（精确名未命中后调用；查询本身全小写也照扫，
    目录可能是大写 J510）。"""
    jlow = job.lower()
    try:
        # 先比名字再 stat：工单根目录上千个条目，逐个 is_dir 在共享盘上要好几秒
        for name in sorted(os.listdir(parent), key=lambda n: (n != job, n)):
            if name.lower() == jlow and (parent / name).is_dir():
                return parent / name
    except OSError:
        pass
    return None


def _job_like(d: Path) -> bool:
    """目录名是工单号形态（J<数字> / vk-日期-4hex，与 _find_job_dir 同口径）"""
    return bool(re.fullmatch(r'J\d+(?:[.\-]\w+)?|vk-\d{6}-\d{4}-\w{4}(?:-v\d+)?', d.name))


def _find_job_dir(repo_root: Path, job: str) -> Path | None:
    """job → 工单目录（分组感知，与 studio server.store.job_dir 同口径）"""
    base = repo_root / JOB_DIR_REL
    ci = _ci_find(base, job)
    if ci is not None:
        return ci
    try:
        with os.scandir(base) as entries:
            subs = [Path(e.path) for e in entries
                    if not re.fullmatch(r'J\d+(?:[.\-]\w+)?|vk-\d{6}-\d{4}-\w{4}', e.name) and e.is_dir()]
    except OSError:
        subs = []
    for g in sorted(subs):
        c2 = _ci_find(g, job)
        if c2 is not None:
            return c2
    return None


def _in_job_dir(source: Path, job_dir: Path) -> bool:
    """原生输入是否属于该工单：路径包含 **或** 同一物理目录（inode）。
    沙箱内同一工单目录可能挂载两份（仓内词法路径 + 仓库外真实路径），
    resolve 后是两个不同路径，包含判定会误杀，inode 比较不受影响。"""
    sp, jp = source.resolve(), job_dir.resolve()
    if sp.is_relative_to(jp):
        return True
    try:
        return os.path.samefile(sp.parent, jp)
    except OSError:
        return False


def publish(project, run: Path, master: Path, repo_root: str | Path,
            log=print, canvas: Path | None = None) -> Path | None:
    """把一次渲染发布进工单目录（规范布局 + manifest）。

    样本画布发布进样本目录自己：同名工单在测试和正式之间共用，样本的成片不能写过去。"""
    with _publish_span(Path(run), '发布交付', log):
        return _publish(project, Path(run), Path(master), repo_root, log=log, canvas=canvas)


def _publish(project, run: Path, master: Path, repo_root: str | Path,
             log=print, canvas: Path | None = None) -> Path | None:
    from .host import publish as publish_artifact
    with span(run, '项目交付目录发布（含主片复制）', 'publish'):
        hosted = publish_artifact(project, Path(run), Path(master))
    if hosted is not None:
        log('[deliver] 成片已保存到项目交付目录。')
        return hosted
    repo_root = Path(repo_root)
    from .samples import sample_of
    sample = sample_of(canvas) if canvas is not None else None
    job_dir = Path(canvas).parent if sample else _find_job_dir(repo_root, project.job)
    if job_dir is None:
        log(f'[deliver] 没有找到工单目录 {JOB_DIR_REL / project.job}，成片只留在渲染目录，'
            f'未发布到工单、未触发上传 → 正式作品请先用 vk new 建标准工单再渲染')
        return None
    source_path = getattr(project, 'source_path', None)
    if source_path is not None and not sample:
        sp = Path(source_path)
        if sp.parent.name == project.job and _job_like(sp.parent):
            # 原生输入所在目录就是工单目录：直接用它（沙箱内同一工单目录可能挂两份，
            # 按 repo_root 重搜会拿到只读挂载 → EROFS；输入所在挂载必可写）
            job_dir = sp.parent
        elif not _in_job_dir(sp, job_dir):
            log('[deliver] 这个 HTML 页面不在工单目录里，只导出成片，不发布到同名工单、未触发上传'
                ' → 正式作品请把页面放进 production/jobs/<工单号>/ 再渲染')
            return None
    if job_dir.name != project.job and not sample:
        log(f'[deliver] 工单号 {project.job} 与工单目录 {job_dir.name} 大小写不同，按目录名 {job_dir.name} 发布，无需操作')
        project.job = job_dir.name
    tl = json.loads((Path(run) / 'timeline.json').read_text(encoding='utf-8'))
    key = version_key(Path(run), slug_of(project))
    master_rel = f'output/{key}.mp4'
    clips_rel = f'clips/{key}'

    # 1) 成片（版本键命名；-o 指到别处时也镜像一份规范位置）
    m_dst = job_dir / master_rel
    with _publish_span(run, '主片复制', log):
        if not m_dst.exists() or m_dst.stat().st_size == 0:
            m_dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(master, m_dst)
    # 2) 字幕（与版本配套；Shot.subs=False 的内嵌字幕抑制窗口（subtitle 事件
    #    data['suppress']）里的行不显示在片上 → 不进配套 srt，保持屏内/文件一致）
    with _publish_span(run, '字幕发布', log):
        _subs = list(tl.get('subs', []))
        _sub_ev = next((e for e in tl.get('events', []) if e.get('id') == 'subtitle'), None)
        _sup_wins = [tuple(w) for w in ((_sub_ev or {}).get('data', {}).get('suppress') or [])]
        if _sup_wins:
            _subs = [s for s in _subs
                     if sum(max(0, min(s['end'], b) - max(s['start'], a))
                            for a, b in _sup_wins) < 0.7 * max(1, s['end'] - s['start'])]
        (job_dir / 'output' / f'{key}.srt').write_text(build_srt(_subs, tl['fps']),
                                                encoding='utf-8')
    # 3) 硬切优先复用本 run 已编码的 clean cut，其他情况严格切 base 帧窗。
    #    B 段不占主时间轴 → 给原始生成源；保留既有跨版本内容去重行为。
    base = Path(run) / 'base.mp4'
    shots = tl.get('shots', [])
    with _publish_span(run, '镜头发布', log):
        clips_cache = _clip_cache(job_dir, key)
        clean_clips = _clean_clip_index(project, run, tl)

        def _one(sh: dict) -> str:
            with span(run, '镜头片段发布', 'publish', unit=sh['id']):
                dst = job_dir / clips_rel / f"{sh['id']}.mp4"
                cand = clips_cache.get(sh['id']) or []
                if dst.exists() and dst.stat().st_size > 0:
                    return 'existing'
                if sh.get('end', 0) - sh.get('start', 0) > 0:
                    src = clean_clips.get(sh['id'])
                    if src and _reuse_clean_clip(src, sh['start'], sh['end'], tl, dst, cand):
                        return 'clean'
                    _extract_clip(base, sh['start'], sh['end'], tl['fps'], dst, cand)
                    return 'encoded'
                # broll 叠窗段：切原始生成源（vault take），不切 0 帧空壳。
                _copy_raw_clip(sh.get('src'), dst, cand)
                return 'raw'

        modes = []
        if base.exists() or clean_clips:
            workers = max(1, min(len(shots), cpu_threads()))
            with ThreadPoolExecutor(max_workers=workers) as ex:
                futs = [ex.submit(copy_context().run, _one, sh) for sh in shots]
                modes = [f.result() for f in futs]
        log(f'[deliver] 镜头片段：{modes.count("clean")} 个直接复用已编码片段，'
            f'{modes.count("encoded")} 个按帧窗切片，{modes.count("existing")} 个保持已有文件'
            f'，{modes.count("raw")} 个使用原始生成源')
    # 4) BGM / 音效（工单级，平铺原名，已存在不覆盖）
    with _publish_span(run, '配乐与音效发布', log):
        bgm_entries, sfx_entries = [], []
        for b in tl.get('bgm', []):
            dst = job_dir / '音乐' / Path(b['file']).name
            if _copy_once(b['file'], dst):
                bgm_entries.append({**_bgm_meta(b['file'], repo_root),
                                    'file': f"音乐/{dst.name}"})
        seen = set()
        for s in tl.get('sfx', []):
            dst = job_dir / 'sfx' / Path(s['file']).name
            if dst.name in seen:
                continue
            seen.add(dst.name)
            if _copy_once(s['file'], dst):
                sfx_entries.append({'file': f"sfx/{dst.name}", 'name': dst.stem})

    man_path = job_dir / 'manifest.json'
    man = _load_manifest(man_path)
    ver = [v for v in man.get('versions', []) if v['key'] != key]
    ver.append({'key': key,
                'master': master_rel, 'srt': f'output/{key}.srt', 'clips': clips_rel,
                'frames': tl['total_frames'], 'seconds': round(tl['total_seconds'], 3),
                'visual_layers': tl.get('visual_layers', []), 'fps': tl['fps'],
                'size_bytes': m_dst.stat().st_size, 'run': Path(run).name,
                'published_at': datetime.now().isoformat(timespec='seconds')})
    man.update({
        'job': project.job, 'title': project.title, 'slug': slug_of(project),
        'spec': 'docs/job-layout.md',
        'updated': datetime.now().isoformat(timespec='seconds'),
        'size': {'width': tl['width'], 'height': tl['height'], 'fps': tl['fps']},
        'master': master_rel,
        'versions': ver,
        'shots': [{'id': sh['id'], 'text': _shot_text(project, sh['id']),
                   'clip': f"{clips_rel}/{sh['id']}.mp4",
                   'duration_s': round((sh['end'] - sh['start']) / tl['fps'], 3)}
                  for sh in shots if _shot_text(project, sh['id'])],   # 无口播段（尾静帧/纯画面）不进镜头索引（契约 shots=口播镜头，片段照切）
        'bgm': bgm_entries or man.get('bgm', []),
        'sfx': sfx_entries or man.get('sfx', []),
    })
    with _publish_span(run, '发布登记保存', log):
        man_path.write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding='utf-8')
    try:
        shown = job_dir.relative_to(repo_root)
    except ValueError:
        shown = job_dir
    subs_note = f'字幕 output/{key}.srt、' if _subs else ''
    log(f'[deliver] 已发布到工单目录 {shown}：成片 {master_rel}、{subs_note}'
        f'{len(shots)} 个镜头片段（另登记 BGM {len(bgm_entries)} 条、音效 {len(sfx_entries)} 条）')
    return man_path


__all__ = ['slug_of', 'version_key', 'build_srt', 'publish', 'JOB_DIR_REL', 'delivery_enabled']
