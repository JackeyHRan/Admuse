"""videokit.gen.vault —— 抽卡仓库（需求 6：多抽全留 + 回溯/对比/回滚）"""
from __future__ import annotations

import hashlib
import json
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterator, Optional


def sha_file(path: str | Path, n: int = 12) -> str:
    h = hashlib.sha1()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()[:n]


_META_CACHE: dict[str, tuple[tuple[int, int], dict]] = {}
_META_CACHE_MAX = 8192


def _cached_json(p: Path) -> Optional[dict]:
    """按 mtime 指纹读 JSON；不存在/读失败回 None（调用方自兑默认值）。"""
    try:
        st = p.stat()
        key = (st.st_mtime_ns, st.st_size)
    except OSError:
        return None
    k = str(p)
    hit = _META_CACHE.get(k)
    if hit is not None and hit[0] == key:
        return hit[1]
    try:
        v = json.loads(p.read_text(encoding='utf-8'))
    except Exception:
        return None
    if len(_META_CACHE) >= _META_CACHE_MAX:
        _META_CACHE.clear()   # 有界：超限整体重建一次
    _META_CACHE[k] = (key, v)
    return v


def _main_suffix(kind: str) -> str:
    return '.mp4' if kind == 'video' else '.png'


def _main_prefix(kind: str) -> str:
    return 'clip' if kind == 'video' else 'img'


def _side_name(key: str, tid: str) -> str:
    """sidecar 逻辑名 → 平铺文件名。'clip.asr.json'→'<tid>.asr.json'；'board.jpg'→'<tid>.board.jpg'。"""
    if key.startswith('clip.'):
        return f'{tid}.{key[len("clip."):]}'
    return f'{tid}.{key}'


def _resolve_main(root: Path, kind: str, rec: dict) -> str:
    """take 主产物路径解析：记录路径 → 平铺 → 旧布局目录（旧工作空间零迁移可读）。"""
    tid = rec['tid']
    rec_file = rec.get('file') or ''
    cands: list[Path] = []
    if rec_file:
        cands.append(Path(rec_file))
    ext = Path(rec_file).suffix if (rec_file and Path(rec_file).suffix) else _main_suffix(kind)
    cands.append(root / f'{tid}{ext}')
    cands.append(root / tid / f'{_main_prefix(kind)}{ext}')
    for c in cands:
        try:
            if c.exists():
                return str(c)
        except OSError:
            continue
    return rec_file or str(cands[0])


@dataclass
class Take:
    """一次抽卡的结果（不可变：产物落盘后只允许改 note/score/tags）。"""
    tid: str                          # 内容哈希（=平铺文件名主干）
    slot: str
    kind: str                         # 'video' | 'image'
    file: str                         # 主产物绝对路径
    created: float
    seed: Optional[int] = None
    attempt: int = 1
    prompt: str = ''
    refs: list[str] = field(default_factory=list)
    request: dict = field(default_factory=dict)   # 原样下单体（可复现）
    meta: dict = field(default_factory=dict)      # 实测：frames/fps/duration/av_delta…
    score: Optional[float] = None                 # 人工/自动评分（对比用）
    tags: list[str] = field(default_factory=list)
    note: str = ''

    @property
    def dir(self) -> Path:
        """所在 slot 目录（平铺布局下主产物与 sidecar 同级；旧布局下=旧 take 目录）。"""
        p = Path(self.file)
        return p.parent

    def sidecar(self, key: str) -> Path:
        """同 take 的附属产物（逻辑名 'clip.asr.json' / 'board.jpg'）。

        平铺优先、旧目录兜底；都没有时返回平铺规范路径（供「不存在」判断）。
        """
        root = self.dir
        if root.name == self.tid:                # 旧布局：file 在 <tid>/ 里
            old = root / key
            if old.exists():
                return old
            return old
        flat = root / _side_name(key, self.tid)
        if flat.exists():
            return flat
        old = root / self.tid / key
        if old.exists():
            return old
        return flat

    def to_json(self) -> dict:
        return dict(self.__dict__)

    @classmethod
    def from_json(cls, d: dict) -> 'Take':
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


class Slot:
    """一格（= 一个 shot 或一张图）的 take 栈 + 活动指针。目录只建一次，卡片平铺。"""

    def __init__(self, root: Path, name: str, kind: str, *, create: bool = True):
        self.root = root
        self.name = name
        self.kind = kind
        if create:
            self.root.mkdir(parents=True, exist_ok=True)

    # ── 持久化 ──
    @property
    def _meta_path(self) -> Path:
        return self.root / 'slot.json'

    def _load(self) -> dict:
        d = _cached_json(self._meta_path)
        if d is not None:
            return d
        return {'name': self.name, 'kind': self.kind, 'active': None, 'takes': []}

    def _save(self, d: dict) -> None:
        tmp = self._meta_path.with_suffix('.json.tmp')
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding='utf-8')
        tmp.replace(self._meta_path)          # 原子替换：崩在半路也不会留坏指针

    # ── 查询 ──
    def takes(self) -> list[Take]:
        out = []
        for raw in self._load()['takes']:
            t = Take.from_json(raw)
            t.file = _resolve_main(self.root, self.kind, raw)
            out.append(t)
        return out

    def take(self, tid: str) -> Take:
        for t in self.takes():
            if t.tid.startswith(tid):
                return t
        raise KeyError(f'{self.name} 没有编号为 {tid!r} 的生成结果（vk takes <画布> {self.name} 看列表）')

    def active(self) -> Optional[Take]:
        d = self._load()
        if not d.get('active'):
            return None
        try:
            return self.take(d['active'])
        except KeyError:
            return None

    def next_attempt(self) -> int:
        ts = self.takes()
        return (max((t.attempt for t in ts), default=0) + 1) if ts else 1

    def legacy_takes(self) -> list[str]:
        """旧布局（每 take 一个子目录）里还没归并的 take 目录名。"""
        if not self.root.is_dir():
            return []
        out = []
        for d in self.root.iterdir():
            if not d.is_dir():
                continue
            names = [f.name for f in d.iterdir()]
            if 'take.json' in names or any(Path(n).stem in ('clip', 'img') for n in names):
                out.append(d.name)
        return sorted(out)

    # ── 写入 ──
    def add(self, src: str | Path, *, seed: int | None = None, attempt: int | None = None,
            prompt: str = '', refs: list[str] | None = None, request: dict | None = None,
            meta: dict | None = None, sidecars: dict[str, str | Path] | None = None,
            activate: bool = True, move: bool = False) -> Take:
        """收一张卡"""
        src = Path(src)
        if not src.exists() or src.stat().st_size == 0:
            raise FileNotFoundError(f'生成结果文件不存在或是空文件：{src}')
        tid = sha_file(src)
        tdir_old = self.root / tid
        main = self.root / f'{tid}{src.suffix}'
        d = self._load()
        existing = next((t for t in d['takes'] if t['tid'] == tid), None)
        if existing is None:
            if move:
                shutil.move(str(src), main)
            else:
                shutil.copy2(src, main)
            t = Take(tid=tid, slot=self.name, kind=self.kind, file=str(main),
                     created=time.time(), seed=seed,
                     attempt=attempt if attempt is not None else self.next_attempt(),
                     prompt=prompt, refs=list(refs or []), request=request or {},
                     meta=meta or {})
            d['takes'].append(t.to_json())
        else:
            t = Take.from_json(existing)
            if not main.exists() and tdir_old.is_dir():
                # 旧布局已有同内容产物 → 顺手归并进平铺（move，不占地翻倍）
                old_main = next((f for f in tdir_old.iterdir()
                                 if f.stem in ('clip', 'img')), None)
                if old_main is not None:
                    shutil.move(str(old_main), main)
            t.file = _resolve_main(self.root, self.kind, {'tid': tid, 'file': str(main)})
            t.meta.update(meta or {})
            if prompt and not t.prompt:
                t.prompt = prompt
            if request and not t.request:
                t.request = request
            if refs and not t.refs:
                t.refs = list(refs)
            existing.update(t.to_json())
        for suffix, p in (sidecars or {}).items():
            # sidecars 只收**文件**；元数据（数字/列表）混进来会 Path() 崩
            # （实测：post_errors 列表混进 side → 收货阶段 TypeError，素材白跑）
            if not isinstance(p, (str, Path)):
                continue
            p = Path(p)
            if not p.exists():
                continue
            dst = self.root / _side_name(suffix, tid)
            if dst.exists():
                continue
            if move:
                shutil.move(str(p), dst)
            else:
                shutil.copy2(p, dst)
        if activate or not d.get('active'):
            d['active'] = tid
        self._save(d)
        return t

    def activate(self, tid: str) -> Take:
        """pick / rollback 都走这里 —— 只改指针，产物不动（可逆、秒级）。"""
        t = self.take(tid)
        d = self._load()
        d['active'] = t.tid
        d.setdefault('history', []).append({'at': time.time(), 'active': t.tid})
        self._save(d)
        return t

    def annotate(self, tid: str, *, score: float | None = None,
                 tags: list[str] | None = None, note: str | None = None) -> Take:
        d = self._load()
        for raw in d['takes']:
            if raw['tid'].startswith(tid):
                if score is not None:
                    raw['score'] = score
                if tags is not None:
                    raw['tags'] = tags
                if note is not None:
                    raw['note'] = note
                self._save(d)
                t = Take.from_json(raw)
                t.file = _resolve_main(self.root, self.kind, raw)
                return t
        raise KeyError(f'{self.name} 没有编号为 {tid!r} 的生成结果')

    # ── 旧布局归并（幂等；move 不复制）──
    def migrate(self) -> list[str]:
        """把旧布局 <root>/<tid>/ 平铺进 <root>/。返回迁移记录（人读）。"""
        moved: list[str] = []
        d = self._load()
        changed = False
        for tid in self.legacy_takes():
            ldir = self.root / tid
            # take.json 先于 sidecar 处理：记录不在 slot.json 时从这里导入
            rec = next((t for t in d['takes'] if t['tid'] == tid), None)
            tj_path = ldir / 'take.json'
            if rec is None and tj_path.exists():
                try:
                    tj = json.loads(tj_path.read_text(encoding='utf-8'))
                except (OSError, json.JSONDecodeError):
                    tj = None
                if tj is not None:
                    tj.setdefault('tid', tid)
                    tj.setdefault('slot', self.name)
                    tj.setdefault('kind', self.kind)
                    tj.setdefault('created', time.time())
                    tj.setdefault('file', '')             # 缺路径时 _resolve_main 按平铺/旧目录兜底
                    d['takes'].append(tj)
                    rec = tj
                    changed = True
            old_main = next((f for f in ldir.iterdir() if f.stem in ('clip', 'img')), None)
            if old_main is not None:
                new_main = self.root / f'{tid}{old_main.suffix}'
                if new_main.exists():
                    old_main.unlink()
                else:
                    shutil.move(str(old_main), new_main)
                    moved.append(f'{self.name}/{tid}/{old_main.name} → {new_main.name}')
                if rec is not None:
                    rec['file'] = str(new_main)
                    changed = True
            for f in sorted(ldir.iterdir()):
                if f.name == 'take.json':
                    f.unlink()
                    continue
                if rec is None:
                    f.unlink()                 # 没有 take 记录孤悬的 sidecar（异常残留）
                    continue
                dst = self.root / _side_name(f.name, tid)
                if dst.exists():
                    f.unlink()
                else:
                    shutil.move(str(f), dst)
                    moved.append(f'{self.name}/{tid}/{f.name} → {dst.name}')
            if not any(ldir.iterdir()):
                ldir.rmdir()
        if changed:
            if not d.get('active') and d['takes']:
                d['active'] = d['takes'][-1]['tid']    # 丢指针时指向最后收的卡（可 pick 回退）
            self._save(d)
        return moved


class Vault:
    """整个工单的抽卡仓库。"""

    def __init__(self, root: str | Path):
        self.root = Path(root)

    def slot(self, name: str, kind: str = 'video', *, create: bool = True) -> Slot:
        sub = 'shots' if kind == 'video' else 'images'
        return Slot(self.root / sub / _safe(name), name, kind, create=create)

    def slots(self, kind: str = 'video') -> Iterator[Slot]:
        sub = self.root / ('shots' if kind == 'video' else 'images')
        if not sub.exists():
            return
        for d in sorted(sub.iterdir()):
            if (d / 'slot.json').exists():
                meta = _cached_json(d / 'slot.json')
                if not isinstance(meta, dict) or 'name' not in meta:
                    continue
                yield Slot(d, meta['name'], meta['kind'])

    def active_path(self, name: str, kind: str = 'video') -> Optional[str]:
        t = self.slot(name, kind).active()
        return t.file if t else None

    def resolve_ref(self, ref: str, *, assets_root: Path | None = None,
                    repo_root: Path | None = None, data_dir: str = '') -> str:
        """把 'persona:角色名' / 'scene:场景名' / 裸路径 解析成真实文件路径"""
        if ':' in ref and ref.split(':', 1)[0] in ('persona', 'scene', 'prop'):
            name = ref.split(':', 1)[1]
            p = self.active_path(name, 'image')
            if not p:
                raise FileNotFoundError(
                    f'图 {ref!r} 还没入库（还没生成完成）—— 用 vk jobs 看这张图是否生成失败；'
                    f'正常流程会先生成好图片，再生成依赖它的镜头')
            return p
        from ..model import asset_candidates
        root = repo_root if repo_root is not None else (
            assets_root if assets_root is not None else Path('.'))
        rel = ''
        if assets_root is not None and repo_root is not None:
            try:
                rel = str(assets_root.relative_to(repo_root))
            except ValueError:
                rel = ''
        cands = asset_candidates(ref, repo_root=root, assets_root=rel, data_dir=data_dir)
        if assets_root is not None:
            cands = [assets_root / ref, *cands]
        for c in cands:
            if Path(c).exists():
                return str(c)
        raise FileNotFoundError(
            f'参考图不存在：{ref}\n  查过：' + '\n        '.join(str(c) for c in cands))

    # ── 报表（对比/回溯用）──
    def summary(self, kind: str = 'video') -> list[dict]:
        out = []
        for s in self.slots(kind):
            ts = s.takes()
            act = s.active()
            out.append({
                'slot': s.name, 'takes': len(ts),
                'active': act.tid if act else None,
                'active_seed': act.seed if act else None,
                'scores': {t.tid: t.score for t in ts if t.score is not None},
                'frames': (act.meta.get('frames') if act else None),
            })
        return out

    # ── vault ↔ 画布文件对账（显式镜头命名的机械保证）──
    def crosscheck(self, project) -> dict:
        """vault 里有卡但画布文件没这个 shot（孤儿=重排 id 的味道）/ 数据有段但 vault 没卡。"""
        data_shots = {s.id for s in project.shots}
        data_imgs = {i.name for i in project.images}

        def rows(kind: str, data_names: set) -> list[dict]:
            out = []
            for s in self.slots(kind):
                act = s.active()
                out.append({'slot': s.name, 'takes': len(s.takes()),
                            'active': act.tid if act else None,
                            'in_data': s.name in data_names})
            return out

        vid = rows('video', data_shots)
        img = rows('image', data_imgs)
        return {
            'video': vid, 'image': img,
            'orphan_video': [r for r in vid if not r['in_data']],
            'orphan_image': [r for r in img if not r['in_data']],
            'pending_video': sorted(data_shots - {r['slot'] for r in vid}),
        }

    def migrate(self, kind: str = 'video') -> list[str]:
        """旧布局平铺归并（幂等）"""
        moved: list[str] = []
        sub = self.root / ('shots' if kind == 'video' else 'images')
        if not sub.is_dir():
            return moved
        for d in sorted(sub.iterdir()):
            if not d.is_dir():
                continue
            if (d / 'slot.json').exists():
                meta = json.loads((d / 'slot.json').read_text(encoding='utf-8'))
                s = Slot(d, meta['name'], meta['kind'])
            elif any(x.is_dir() and
                     ((x / 'take.json').exists() or
                      any(f.stem in ('clip', 'img') for f in x.iterdir()))
                     for x in d.iterdir()):
                s = Slot(d, d.name, kind)          # 目录名=槽名（slot.json 丢失，从旧布局找回）
            else:
                continue
            moved += s.migrate()
        return moved


def _safe(name: str) -> str:
    return ''.join(c if (c.isalnum() or c in '_-.') else '_' for c in name)


__all__ = ['Vault', 'Slot', 'Take', 'sha_file']
