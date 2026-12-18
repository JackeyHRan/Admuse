"""videokit.gen.runner —— 生成编排（提交 → 收货 → 归一 → ASR → 拼板 → 入库）

收货阶段**只做加法**：归一音画、识别口播、出检查拼板。素材自带的音轨一律原样保存，
是否进成片由渲染期的 `mix_source_audio()` 决定（直引的外部素材跟镜头自己的 mute 走，
模型生成的无台词段默认不出声、`AudioPlan.keep_source_audio` 可保留同期声）——收货时抹掉
声音是一次性破坏，之后无法恢复，不能放在这里。
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import threading
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Iterable, Optional

from .. import media
from ..observability import record_span, span_context
from ..process import child_env
from ..model import (ImageSpec, Project, Shot, VideoRef, aspect_mismatch_reason,
                     resolve_duration_hint, shot_order_seconds)
from .backends import (BackendBusy, BackendError, Job, SeedanceBackend, _image_dims,
                       _strip_media, data_url, kling_image_aspect)
from . import defaults as _gen_defaults
from .jobs import Ledger, TaskRecord
from .redact import public_error, public_request
from .prompts import (build_image_prompt, build_prompt, shot_pictures,
                      shot_subjects)
from .vault import Take, Vault, sha_file


@dataclass
class GenResult:
    slot: str
    ok: bool
    take: Optional[Take] = None
    error: str = ''
    seconds: float = 0.0
    record: Optional[TaskRecord] = None   # 失败时带回台账记录，collect 据此判定自动重试


ACTIVE_STATES = {'queued', 'blocked', 'submitted', 'fetched', 'running'}
SNAPSHOT_VERSION = 2

# 确认卡单项标题：用画布里的可读标识（图片类型 + 名称 / 镜头 id）取代 object_ref 哈希。
# 只影响展示，不进提交流程与画布语法。
def heal_stale_status(status: str, *, kind: str, jid: str,
                      deps: Iterable[str]) -> tuple[str, str] | None:
    """台账里的历史状态（早期版本用 pending 表示「等依赖的图片」）不在状态机内，
    collect 哪个阶段都不会驱动它 → 生成循环只会空轮询到超时。返回（归类后的状态，
    给用户看的原因）；状态在状态机内返回 None。有 jid 视为已提交（先查结果），
    没 jid 视为未提交（重新排队），重下仍受提交回执保护，不会重复计费。"""
    if status in ACTIVE_STATES:
        return None
    if jid:
        return ('fetched' if kind == 'image' else 'submitted'), '在途，先查已有结果'
    if list(deps or ()):
        return 'blocked', '等依赖的图片就绪后再提交'
    return 'queued', '排队重新提交'


class Runner:
    """一个工单的生成编排器。"""

    # 自有集群故障换实例，固定短退避；按类别封顶，避免无限重下。
    INFRA_RETRY_BACKOFF_S = 10.0
    INFRA_CLASSES = (
        # (类别, 识别子串, 重试上限)
        ('capacity', ('no live replica', 'error_stage_id'), 6),
        ('oom', ('CUDA out of memory', 'OutOfMemory'), 4),
        ('conn', ('Connection closed by peer', 'Connection reset by peer',
                  'Connection aborted', 'Connection refused',
                  'ConnectionResetError'), 5),
        ('instance', ('实例不可达', '任务不存在（404', 'InternalServerError',
                      'Internal Server Error', 'ffprobe failed'), 5),
        # 模型在画面下方自己写了一行乱字（不是台词）：换种子重生成
        ('stray_text', ('画面下方出现模型自己写的文字',), 1),
    )

    @classmethod
    def infra_class(cls, error: str):
        """错误文案 → (类别, 重试上限, 退避序列)；非基础设施失败返回 None。

        供应商 5xx 的文案会变（`InternalServerError` / `Internal Server Error`，
        `no live replica` / `Connection closed by peer` …），分类器漏一种就等于
        把可重试报错当镜失败，逼 Agent 重画布。"""
        text = error or ''
        if 'SubmissionUnknown' in text:
            return None
        for name, patterns, cap in cls.INFRA_CLASSES:
            if any(p in text for p in patterns):
                return name, cap, (cls.INFRA_RETRY_BACKOFF_S,)
        return None
    INFRA_LABELS = {
        'capacity': '生成服务暂时没有空闲算力',
        'oom': '生成服务显存不足',
        'conn': '和生成服务的连接断了',
        'instance': '生成服务的机器出错或重启了',
        'stray_text': '画面下方出现模型自己写的乱字',
    }

    def __init__(self, project: Project, *, repo_root: str | Path, work: str | Path,
                 log: Callable = print, dry_run: bool = False):
        self.p = project
        self.repo_root = Path(repo_root)
        self.work = Path(work)
        self.work.mkdir(parents=True, exist_ok=True)
        self.vault = Vault(self.work / 'vault')
        self.assets = (self.repo_root / project.assets_root) if project.assets_root else self.repo_root
        self.log = log
        self.dry_run = dry_run
        self.ledger = Ledger(self.work)     # 异步任务台账（工作空间内，见 gen/jobs.py）
        self._asr_sem = threading.Semaphore(project.gen.asr_parallel)
        self._h3 = None
        self._images: dict[str, object] = {}   # backend family → instance
        self._seedances: dict[str, SeedanceBackend] = {}   # model_key → 实例（sd20-fast/sd25 分列）
        self._resolve_cps()

    @contextmanager
    def _timing(self, who: str, stage: str, *, quiet: bool = False):
        started = datetime.now().astimezone().isoformat(timespec='milliseconds')
        t0 = time.monotonic()
        started_ts = time.time()
        detail = {'result': ''}
        ended = False
        if not quiet:
            try:
                message = f'[耗时] {who} 开始{stage}（开始时间 {started}）。'
                if self.log is print:
                    self.log(message, flush=True)
                else:
                    self.log(message)
            except Exception:
                pass  # 诊断输出不能影响生成或掩盖业务异常。
        with span_context(self.work, who) as trace:
            try:
                yield detail
                ended = True
            finally:
                elapsed = time.monotonic() - t0
                finished = datetime.now().astimezone().isoformat(timespec='milliseconds')
                record_span(self.work, stage, 'generation', started_ts, started_ts + elapsed,
                            status='ok' if ended else 'failed', **trace)
                if not quiet or not ended or detail['result'] or elapsed >= 1.0:
                    outcome = '已结束' if ended else '异常终止'
                    result = f"，{detail['result']}" if detail['result'] else ''
                    try:
                        message = (f'[耗时] {who} {stage}{outcome}，耗时 {elapsed:.3f} 秒'
                                   f'（开始时间 {started}，结束时间 {finished}{result}）。')
                        if self.log is print:
                            self.log(message, flush=True)
                        else:
                            self.log(message)
                    except Exception:
                        pass

    def _resolve_cps(self) -> None:
        """CPS 模式：下单前把语速目标反解成下单时长（唯一入口， Runner 构造即生效）"""
        for s in self.p.shots:
            if s.cps:
                s.duration_hint = resolve_duration_hint(self.p, s)

    # ── 后端惰性构造 ──
    @property
    def h3(self):
        """MiniMax H3 视频（TokenHub）——GenPlan(backend='h3')。"""
        if self._h3 is None:
            from ..providers import video_backend
            self._h3 = video_backend('h3', repo_root=self.repo_root, log=self.log)
        return self._h3

    @property
    def sd25(self) -> SeedanceBackend:
        """Seedance-2.5 后端（仅 GenPlan(backend='sd25') 显式开启时用到）。"""
        return self.seedance('sd25')

    def seedance(self, key: str) -> SeedanceBackend:
        """Seedance 后端（GenPlan(backend='sd25'|'sd20-fast') 显式开启）：model_key → 模型名"""
        b = self._seedances.get(key)
        if b is None:
            from ..providers import video_backend
            b = video_backend(
                key, resolution=self.p.gen.resolution, repo_root=self.repo_root,
                cache_path=self.work / 'tmp' / f'{key}_assets.json', log=self.log)
            self._seedances[key] = b
        return b

    @property
    def vb(self):
        """当前视频后端（gen.backend 分派）：'h3' → TokenHub MiniMax H3，'sd25'/'sd20-fast' → Seedance。"""
        if self.p.gen.backend == 'h3':
            return self.h3
        return self.seedance(self.p.gen.backend)

    def _backend_of(self, name: str, request: dict | None = None, endpoint: str = ''):
        """恢复台账的原始后端；历史任务不能随当前部署的默认路由漂移。"""
        from ..providers import byo
        restored = byo.restore_backend(name, request, endpoint,
                                       repo_root=self.repo_root, log=self.log)
        if restored is not None:
            return restored
        if name in SeedanceBackend.MODELS:
            return self.seedance(name)
        if name != 'h3':
            from ..providers import video_backend
            return video_backend(name, repo_root=self.repo_root, log=self.log)
        # 无 bundle 标记的历史 h3 是 TokenHub，不经过当前 BYO 默认分派。
        from ..providers.tokenhub import TokenHubVideo
        return TokenHubVideo(repo_root=self.repo_root, log=self.log)

    def image_backend(self, model: str):
        """ImageSpec.model → 生图后端（按模型名分派，同一族复用一个实例）。"""
        from ..providers import image_backend, image_kind
        kind = image_kind(model)
        if kind not in self._images:
            self._images[kind] = image_backend(model, repo_root=self.repo_root, log=self.log)
        return self._images[kind]

    @staticmethod
    def _img_deps_of(refs) -> set[str]:
        """refs → 依赖的图 slot 名（persona:/scene:/prop: 前缀；裸路径/资产不在生成 DAG 内）。"""
        return {str(r).split(':', 1)[1] for r in (refs or [])
                if ':' in str(r) and str(r).split(':', 1)[0] in ('persona', 'scene', 'prop')}

    def _next_attempt(self, slot: str, kind: str) -> int:
        """下一 attempt 号：vault take 与台账（含 failed 终态）一起算。
        只看 vault 会让失败 attempt 复用同一 request_id → 本地回执重放旧死
        jid（远端任务已死），重投永远打不出去（b84a 事故）。"""
        vault_max = max((t.attempt for t in self.vault.slot(slot, kind).takes()), default=0)
        ledger_max = max((t.attempt for t in self.ledger.load().values()
                          if t.kind == kind and t.slot == slot), default=0)
        return max(vault_max, ledger_max) + 1

    def _dep_state(self, dep: str) -> tuple[str, str]:
        """依赖图 slot 现状：(ready|pending|failed|none, 根因error)。
        ready=vault 已入库；pending=台账在途（任一 attempt 未终态）；
        failed=最新 attempt 终态失败；none=未入库且台账无任务。"""
        if self.vault.active_path(dep, 'image'):
            return ('ready', '')
        recs = [t for t in self.ledger.load().values()
                if t.kind == 'image' and t.slot == dep]
        if recs:
            latest = max(recs, key=lambda t: t.attempt)
            if latest.status == 'failed':
                return ('failed', latest.error)
            return ('pending', '')
        return ('none', '')

    def _blocked_reason(self, deps: set[str]) -> tuple[bool, str]:
        """deps 未全就绪时：返回 (是否问题性被挡, 根因文案)。
        问题性 = 有依赖 failed 或 none（本轮不跑，要抛给 Agent）；
        纯在途等待 = 正常 blocked（文案留空，前端显「等依赖」，collect 解锁）。"""
        fail: list[tuple[str, str]] = []
        none: list[str] = []
        for d in sorted(deps):
            st, err = self._dep_state(d)
            if st == 'failed':
                fail.append((d, err))
            elif st == 'none':
                none.append(d)
        parts: list[str] = []
        if fail:
            parts.append('依赖的图片生成失败：' + '；'.join(
                f'{d}（{explain_error(err)[:160]}）' if err else d for d, err in fail))
        if none:
            parts.append('依赖的图片还没生成（未入库），也不在生成计划里：' + ' '.join(none)
                         + '（先在画布里补上这张图再提交）')
        return (bool(parts), '；'.join(parts))

    def _deps_ready(self, deps: set[str]) -> bool:
        """全部依赖图都已入库。"""
        return all(self._dep_state(d)[0] == 'ready' for d in deps)

    def _deps_of_task(self, t: TaskRecord) -> set[str]:
        """台账任务 → 依赖图 slot 集（deps 字段空时从画布文件重建，旧台账兼容）。"""
        if t.deps:
            return set(t.deps)
        if t.kind == 'image':
            im = next((x for x in self.p.images if x.name == t.slot), None)
            return self._img_deps_of(im.refs) if im else set()
        s = next((x for x in self.p.shots if x.id == t.slot), None)
        return self._img_deps_of([*shot_pictures(self.p, s)]) if s else set()

    def _ref_hashes_for(self, refs: Iterable[str]) -> list[dict[str, str]]:
        """参考图引用序列 → 有序内容指纹（不存原图字节，用于失配检测）。

        vault 命名图（persona:/scene:/prop:）记录活动 take 的 tid（内容哈希、零重读）；
        本地文件记录 SHA-256。"""
        out: list[dict[str, str]] = []
        for r in refs:
            ref_str = str(r)
            if ':' in ref_str and ref_str.split(':', 1)[0] in ('persona', 'scene', 'prop'):
                nm = ref_str.split(':', 1)[1]
                act = self.vault.slot(nm, 'image').active()
                out.append({'ref': ref_str, 'tid': act.tid if act else ''})
                continue
            if ref_str.startswith(('http://', 'https://', 'asset://')):
                out.append({'ref': ref_str, 'sha256': ''})
                continue
            if ref_str.startswith('data:'):
                out.append({'ref': '<data>', 'sha256': hashlib.sha256(ref_str.encode()).hexdigest()})
                continue
            try:
                p = Path(self._ref(ref_str))
            except FileNotFoundError:
                out.append({'ref': ref_str, 'sha256': ''})
                continue
            out.append({'ref': ref_str, 'sha256': _sha256_file(p) if p.is_file() else ''})
        return out

    def _shot_ref_hashes(self, s: Shot) -> list[dict[str, str]]:
        """镜头参考图与首/末帧图的有序角色+内容指纹 [{role, ref, tid|sha256}]。"""
        items: list[tuple[str, str]] = [('ref', str(r)) for r in s.refs]
        if s.first_frame:
            items.append(('first_frame', str(s.first_frame)))
        if s.last_frame:
            items.append(('last_frame', str(s.last_frame)))
        hashes = self._ref_hashes_for(ref for _, ref in items)
        return [{'role': role, **h} for (role, _), h in zip(items, hashes)]

    def _image_model_stale(self, im: ImageSpec, req: dict) -> bool:
        snap = req.get('requested_model') or req.get('model')
        if not snap:
            return False
        cur = im.model
        if str(snap) == str(cur):
            return False
        # 生产画布常省略 model（跟随环境 DEFAULT_IMAGE_MODEL）；运维切默认模型时不重画已入库图片。
        if bool(req.get('model_was_default')) and (im.model == _gen_defaults.DEFAULT_IMAGE_MODEL):
            return False
        return True

    def _image_size_stale(self, im: ImageSpec, req: dict) -> bool:
        if req.get('requested_size'):
            return str(req['requested_size']) != str(im.size)
        if req.get('size'):
            return str(req['size']) != str(im.size)
        settings = req.get('settings')
        if isinstance(settings, dict) and settings.get('aspect_ratio'):
            return kling_image_aspect(im.size) != str(settings['aspect_ratio'])
        return False

    def _image_quality_stale(self, im: ImageSpec, req: dict) -> bool:
        snap = req.get('quality')
        if not snap:
            return False
        return str(snap) != str(im.quality)

    def _image_refs_stale(self, im: ImageSpec, req: dict) -> bool:
        snap = req.get('ref_hashes')
        if not isinstance(snap, list):
            return False
        return self._ref_hashes_for(im.refs) != snap

    def _image_stale(self, im: ImageSpec, take: Take) -> bool:
        """生成图失配检测（「失配即重抽」）：仅对带 snapshot_v>=2 标记的新卡启用扩展比对，
        避免旧版本卡误判重抽。"""
        if self._provider_stale(take):
            return True
        if not take.prompt:
            return False
        try:
            if build_image_prompt(self.p, im.name) != take.prompt:
                return True
        except Exception:                                # noqa: BLE001
            pass
        req = take.request or {}
        if int(req.get('snapshot_v') or 0) < SNAPSHOT_VERSION:
            return False
        return (self._image_model_stale(im, req)
                or self._image_size_stale(im, req)
                or self._image_quality_stale(im, req)
                or self._image_refs_stale(im, req))

    def _plan_images_raw(self, names: Iterable[str] | None, *, force: bool) -> list[tuple[ImageSpec, int]]:
        """待生成的 (图, attempt) 列表（含 skip 判断与台账幂等去重）"""
        want = set(names) if names is not None else None
        force = force or want is not None   # 显式点名=重抽意图（与 plan_video 一致）
        todo = [im for im in self.p.images
                if want is None or im.name in want]
        # 依赖排序：i2i 的参考图先生成（persona → scene → prop 且 refs 在前）
        todo = _topo_images(todo)
        plan: list[tuple[ImageSpec, int]] = []
        for im in todo:
            slot = self.vault.slot(im.name, 'image')
            if im.file:
                from ..model import asset_candidates
                cands = asset_candidates(im.file, repo_root=self.repo_root,
                                         assets_root=self.p.assets_root,
                                         data_dir=self.p.meta.get('_data_dir', ''))
                src = next((c for c in cands if Path(c).exists()), None)
                if src is None:
                    raise FileNotFoundError(
                        f'图片 {im.name} 的 file 字段指向的现成图不存在：{im.file}\n'
                        f'  找过：{cands}（沉淀图路径见 assets/scenes/README.md）')
                act = slot.active()
                if act is not None and act.tid == sha_file(src):
                    self.log(f'[skip] 图片 {im.name} 直接使用现有文件，文件没变，无需处理')
                    continue
                if act is not None:
                    self.log(f'[changed] 图片 {im.name} 使用的现有文件内容变了（{im.file}），'
                             f'改用新文件')
                self.adopt({im.name: src}, kind='image', note=f'资产直引 {im.file}')
                continue
            act = slot.active()
            if act is not None and not force:
                if self._image_stale(im, act):
                    self.log(f'[changed] 图片 {im.name} 的画布内容改了（提示词/参考图/尺寸/模型），自动重新生成')
                else:
                    # 默认复用 vault 已有参考图资产（不再连带补抽图）
                    self.log(f'[skip] 图片 {im.name} 已生成过且画布内容没改，直接复用'
                             f'（同内容换一版：vk submit <画布> --images {im.name}）')
                    continue
            base = self._next_attempt(im.name, 'image')
            if not self.ledger.slot_busy(im.name, 'image'):
                plan.append((im, base))
        return plan

    def submit_images(self, names: Iterable[str] | None = None, *, force: bool = False,
                      plan: list[tuple[ImageSpec, int]] | None = None) -> list[TaskRecord]:
        """图任务**只计划入台账（queued）即返回**——生图是同步后端，但生成被拆到"""
        if plan is None:
            plan = self._plan_images_raw(names, force=force)
        if self.dry_run:
            out: list[TaskRecord] = []
            for im, a in plan:
                try:
                    prompt = build_image_prompt(self.p, im.name)
                    deps = sorted(self._img_deps_of(im.refs))
                    self.log(f'[dry] 图片 {im.name} 尺寸 {im.size}'
                             + (f'，依赖图片 {" ".join(deps)}' if deps else ''))
                except Exception as e:                       # noqa: BLE001
                    prompt = ''
                    self.log(f'[dry] 图片 {im.name} 提示词拼不出来：{explain_error(f"{type(e).__name__}: {e}")}')
                out.append(TaskRecord(tid=f'{im.name}.{a}', kind='image', slot=im.name,
                                      attempt=a, backend=self.image_backend(im.model).name, prompt=prompt))
            return out
        if not plan:
            return []
        self.log(f'[submit] {len(plan)} 张图片已加入生成计划（运行 vk collect 时生成，'
                 f'依赖的图片先生成，最多同时 {self.p.gen.image_parallel} 张）')
        out = []
        for im, a in plan:
            tid = f'{im.name}.{a}'
            deps = sorted(self._img_deps_of(im.refs))
            if deps and not self._deps_ready(set(deps)):
                problem, reason = self._blocked_reason(set(deps))
                rec = TaskRecord(tid=tid, kind='image', slot=im.name, attempt=a,
                                 backend=self.image_backend(im.model).name, status='blocked',
                                 error=reason if problem else '', deps=deps)
                if problem:
                    self.log(f'[plan] 图片 {im.name} 暂时不能生成：{reason}')
                else:
                    self.log(f'[plan] 图片 {im.name} 在等它依赖的图片（{" ".join(deps)}）'
                             f'生成完，之后自动开始')
            else:
                rec = TaskRecord(tid=tid, kind='image', slot=im.name, attempt=a,
                                 backend=self.image_backend(im.model).name, status='queued', deps=deps)
                self.log(f'[plan] 图片 {im.name} 已加入生成计划')
            self._save_task(rec)
            out.append(rec)
        return out

    def _submit_one_image(self, im: ImageSpec, *, attempt: int) -> TaskRecord:
        try:
            with self._timing(f'图片 {im.name}（第 {attempt} 次尝试）', '准备提示词和参考素材'):
                prompt = build_image_prompt(self.p, im.name)
                refs = [self._generation_ref(r) for r in im.refs]
            if self.dry_run:
                self.log(f'[dry] 图片 {im.name} 尺寸 {im.size}，参考图 {len(refs)} 张')
                return TaskRecord(tid=f'{im.name}.{attempt}', kind='image', slot=im.name,
                                  attempt=attempt, backend=self.image_backend(im.model).name, prompt=prompt)
            tmp = self.work / 'tmp' / f'{im.name}.{attempt}.png'
            tmp.parent.mkdir(parents=True, exist_ok=True)
            img_bk = self.image_backend(im.model)
            with self._timing(f'图片 {im.name}（第 {attempt} 次尝试）', '同步生成请求（含远端等待）'):
                job = img_bk.submit(slot=im.name, prompt=prompt, size=im.size,
                                    quality=im.quality, model=im.model, images=refs,
                                    request_id=f'{self.p.job}:image:{im.name}:{attempt}')
            with self._timing(f'图片 {im.name}（第 {attempt} 次尝试）', '下载生成结果'):
                img_bk.fetch(job, tmp)
            req = dict(job.request or {})
            req['snapshot_v'] = SNAPSHOT_VERSION
            req['requested_model'] = im.model
            req['model_was_default'] = (im.model == _gen_defaults.DEFAULT_IMAGE_MODEL)
            req.setdefault('requested_size', im.size)
            req['ref_hashes'] = self._ref_hashes_for(im.refs)
            return TaskRecord(tid=f'{im.name}.{attempt}', kind='image', slot=im.name,
                              attempt=attempt, backend=img_bk.name, status='fetched',
                              jid=job.jid, request=req, prompt=prompt,
                              refs=[str(r) for r in im.refs], ready=str(tmp))
        except BackendBusy as e:                    # 忙（限流/网关抖动重试耗尽）≠ 失败：转排队
            self.log(f'[queue] 图片 {im.name}：生成服务忙，已排队，下次 vk collect 时自动重试（不是失败）')
            return TaskRecord(tid=f'{im.name}.{attempt}', kind='image', slot=im.name,
                              attempt=attempt, backend=self.image_backend(im.model).name, status='queued',
                              prompt=prompt, error=f'实例忙/限流，已排队自动重试（{e}）')
        except Exception as e:                               # noqa: BLE001
            self.log(f'[fail] 图片 {im.name} 第 {attempt} 次尝试失败：'
                     f'{explain_error(f"{type(e).__name__}: {e}")}')
            return TaskRecord(tid=f'{im.name}.{attempt}', kind='image', slot=im.name,
                              attempt=attempt, backend=self.image_backend(im.model).name, status='failed',
                              error=f'{type(e).__name__}: {e}')

    def _collect_image(self, t: TaskRecord) -> GenResult:
        """fetched → vault 入库。"""
        t0 = time.time()
        slot = self.vault.slot(t.slot, 'image')
        try:
            with self._timing(f'图片 {t.slot}（第 {t.attempt} 次尝试）', '保存生成结果'):
                tmp = Path(t.ready)
                if not tmp.exists():
                    raise BackendError(f'生成好的图片临时文件丢了：{tmp}（重新运行 vk submit 再生成一次）')
                take = slot.add(tmp, prompt=t.prompt, refs=list(t.refs), attempt=t.attempt,
                                request=t.request,
                                meta={'bytes': tmp.stat().st_size},
                                activate=True, move=True)
                self._clean_tmp(t)
                t.status, t.collected, t.take_tid = 'collected', time.time(), take.tid
            t.error = ''                        # 清掉重下期间的提示性错误，成功即无错
            self.log(f'[ok] 图片 {t.slot} 生成完成（第 {t.attempt} 次尝试）')
            return GenResult(t.slot, True, take, seconds=time.time() - t0)
        except Exception as e:                               # noqa: BLE001
            t.status, t.error = 'failed', f'{type(e).__name__}: {e}'
            self.log(f'[fail] 图片 {t.slot} 第 {t.attempt} 次尝试失败：{explain_error(t.error)}')
            return GenResult(t.slot, False, None, t.error, time.time() - t0)

    def _shot_stale(self, s: Shot, take: Take) -> bool:
        """段失配检测（「失配即重抽」）：仅对带 snapshot_v>=2 标记的新卡启用扩展比对，
        避免旧版本卡误判重抽。"""
        if self._provider_stale(take):
            return True
        if not take.prompt:
            return False
        prompt_changed = False
        try:
            prompt_changed = build_prompt(self.p, s) != take.prompt
        except Exception:                                # noqa: BLE001
            prompt_changed = False
        if (prompt_changed
                or self._gen_backend_stale(take)
                or self._ref_scale_stale(take) or self._audio_ref_stale(s, take)
                or self._video_ref_stale(s, take)):
            return True
        req = take.request or {}
        if int(req.get('snapshot_v') or 0) < SNAPSHOT_VERSION:
            return False
        return (self._shot_duration_stale(s, take)
                or self._shot_aspect_stale(take)
                or self._shot_first_frame_mode_stale(s, take)
                or self._shot_refs_stale(s, take))

    def _shot_duration_stale(self, s: Shot, take: Take) -> bool:
        if self.p.voice_mode(s) == 'tts_ref':
            return False
        req = take.request or {}
        if 'order_seconds' not in req or req['order_seconds'] is None:
            return False
        return abs(float(req['order_seconds']) - float(shot_order_seconds(self.p, s))) > 1e-3

    def _shot_aspect_stale(self, take: Take) -> bool:
        snap = (take.request or {}).get('aspect')
        if not snap:
            return False
        return str(snap) != str(self.p.video_aspect())

    def _shot_first_frame_mode_stale(self, s: Shot, take: Take) -> bool:
        req = take.request or {}
        mode = getattr(s, 'first_frame_mode', 'auto')
        if req.get('first_frame_mode') and str(req['first_frame_mode']) != str(mode):
            return True
        task = req.get('task')
        if task:
            if mode == 'strict' and task != 'fl2va':
                return True
            if mode != 'strict' and task == 'fl2va':
                return True
        return False

    def _shot_refs_stale(self, s: Shot, take: Take) -> bool:
        snap = (take.request or {}).get('ref_hashes')
        if not isinstance(snap, list):
            return False
        return self._shot_ref_hashes(s) != snap

    def _provider_stale(self, take: Take) -> bool:
        """保留可用镜头，不因切换供应商自动重生成。"""
        return False

    def _gen_backend_stale(self, take: Take) -> bool:
        """take 下单快照的 model 与当前 gen.backend 的模型不一致 → stale"""
        m = (take.request or {}).get('model')
        if not m:
            return False
        vb = self.vb
        cur = getattr(vb, 'model', None) or getattr(vb, 'MODEL', '')
        known = {self.h3.MODEL, *SeedanceBackend.MODELS.values(),
                 *(b.model for b in self._seedances.values())}
        if m not in known:
            return False
        return m != cur

    def _ref_scale_stale(self, take: Take) -> bool:
        """take 下单快照的 ref_scale 与当前 gen.ref_scale 不一致 → stale"""
        cur = self.p.gen.ref_scale
        snap = (take.request or {}).get('ref_scale')
        if cur is None and snap is None:
            return False
        if cur is None or snap is None:
            return True
        return float(cur) != float(snap)

    def plan_video(self, ids: Iterable[str] | None = None, *, force: bool = False) -> list[tuple[Shot, int]]:
        """待生成 (shot, attempt) 列表（幂等：台账该 slot 在途不重复下单；
        失败 attempt 也占号 → 重提换新 request_id，不会被本地回执重放旧死 jid；
        每镜一次生成一张）"""
        want = set(ids) if ids is not None else None
        force = force or want is not None   # 显式点名=重抽意图（点名即重生成）
        todo: list[Shot] = []
        for s in self.p.shots:
            if s.kind == 'blank':
                continue                      # blank 纯色保持：编译期合成，不进生成
            if want is not None and s.id not in want:
                continue
            if force or not self._settled(s):
                todo.append(s)
                continue
            act = self.vault.slot(s.id, 'video').active()
            if act is not None and self._shot_stale(s, act):
                self.log(f'[changed] 镜头 {s.id} 的画布内容改了（提示词/参考图/生成配置），'
                         f'自动重新生成；想同内容换一版就点名 --shots {s.id}')
                todo.append(s)
        if not todo:
            self.log('[gen] 没有需要生成的镜头：都已有生成结果且画布内容没改，'
                     '或用 source 指定了现成素材（想同内容换一版就点名 --shots <镜号>）')
            return []
        plan = []
        for s in todo:
            if self.ledger.slot_busy(s.id, 'video'):
                continue                    # 在途（queued/blocked/submitted）：不重复计划
            plan.append((s, self._next_attempt(s.id, 'video')))
        return plan

    def submit_shots(self, ids: Iterable[str] | None = None, *, force: bool = False,
                     plan: list[tuple[Shot, int]] | None = None) -> list[TaskRecord]:
        """并发下单（不轮询不收货），任务写进台账后立即返回"""
        if plan is None:
            plan = self.plan_video(ids, force=force)
        if not plan:
            return []
        self.log(f'[submit] 提交 {len(plan)} 个镜头的视频生成'
                 f'（最多同时 {self.p.gen.max_parallel} 个）')
        # 确认卡只由调用方建一次：CLI 已按整单建过卡，这里再建就是第二张。
        out: list[TaskRecord] = []
        with ThreadPoolExecutor(max_workers=self.p.gen.max_parallel) as ex:
            futs = {ex.submit(self._enqueue_one_shot, s, attempt=a): (s.id, a) for s, a in plan}
            for f in as_completed(futs):
                rec = f.result()
                out.append(rec)
                if not self.dry_run:            # dry-run 只拼提示词不占台账
                    self._save_task(rec)
        bad = [r for r in out if r.status == 'failed']
        if bad:
            self.log(f'[submit] 失败：{len(bad)} 个镜头没能提交生成 —— '
                     + '；'.join(f'镜头 {r.slot}：{explain_error(r.error)}' for r in bad))
            if not self.dry_run:
                # 提交期的基础设施失败（500/实例不可达）也走重排队，不直接终态
                tasks = self.ledger.load()
                new = []
                for rec in bad:
                    self._maybe_infra_requeue(rec, rec.error, tasks)
                    new.extend(r for tid, r in tasks.items() if r.auto_retry)
                for rec in new:
                    if rec.tid not in {r.tid for r in out}:
                        self.ledger.upsert(rec)
        que = [r for r in out if r.status == 'queued']
        if que:
            self.log(f'[submit] 排队：{len(que)} 个镜头在等生成服务空出机器（不是失败），'
                     f'运行 vk collect 时自动重新提交：' + ' '.join(r.slot for r in que))
        blk = [r for r in out if r.status == 'blocked']
        if blk:
            self.log(f'[submit] 等待：{len(blk)} 个镜头在等它们依赖的图片生成完（不是失败），'
                     f'图片好了 vk collect 会自动开始：' + ' '.join(r.slot for r in blk))
        return out

    def _enqueue_one_shot(self, s: Shot, *, attempt: int) -> TaskRecord:
        """单段入队：依赖图就绪 → 提交；否则 → 台账 blocked（等待型非终态）。"""
        deps = sorted(self._img_deps_of([*shot_pictures(self.p, s)]))
        if deps and not self.dry_run and not self._deps_ready(set(deps)):
            problem, reason = self._blocked_reason(set(deps))
            if problem:
                self.log(f'[waiting] 镜头 {s.id} 暂时不能生成：{reason}'
                         f'（修好后 vk collect 会自动重新检查）')
            else:
                self.log(f'[waiting] 镜头 {s.id} 在等它依赖的图片（{" ".join(deps)}）生成完，'
                         f'之后自动开始')
            return TaskRecord(tid=f'{s.id}.{attempt}', kind='video', slot=s.id,
                              attempt=attempt, backend=self.p.gen.backend,
                              status='blocked', error=reason if problem else '',
                              deps=deps)
        return self._submit_one_shot(s, attempt=attempt)

    def _submit_one_shot(self, s: Shot, *, attempt: int) -> TaskRecord:
        try:
            with self._timing(f'镜头 {s.id}（第 {attempt} 次尝试）', '准备提示词和参考素材'):
                prompt = build_prompt(self.p, s)
                seed = s.seed if s.seed is not None else _seed_of(self.p.gen.seed_base, s.id, attempt)
                conds, extra = self._conditions(s)
                seconds = shot_order_seconds(self.p, s)
                if self.p.voice_mode(s) == 'tts_ref':
                    # 参考音就是刚合成的配音，用它实测长度兜住窗口（画布秒数只是预算）
                    seconds = self._fit_tts_seconds(s, seconds)
                debias = s.kind == 'talk'
                backend = self.p.gen.backend
            if self.dry_run:
                self.log(f'[dry] 镜头 {s.id} 计划生成 {float(seconds):.1f} 秒，'
                         f'参考条件 {len(conds)} 个，后端 {backend}（seed={seed}）')
                return TaskRecord(tid=f'{s.id}.{attempt}', kind='video', slot=s.id,
                                  attempt=attempt, backend=backend, seed=seed, prompt=prompt,
                                  seconds=seconds)
            with self._timing(f'镜头 {s.id}（第 {attempt} 次尝试）', '提交视频生成请求'):
                job = self.vb.submit(slot=s.id, prompt=prompt, conditions=conds, seconds=seconds,
                                     aspect=self.p.video_aspect(), seed=seed, extra=extra or None,
                                     refs=[*s.refs]
                                          + [x for x in (s.first_frame, s.last_frame) if x]
                                          + [getattr(v, 'asset', str(v)) for v in s.video_refs],
                                     debias=debias,
                                     request_id=f'{self.p.job}:video:{s.id}:{attempt}')
            req = dict(job.request or {})
            req['snapshot_v'] = SNAPSHOT_VERSION
            req.setdefault('aspect', self.p.video_aspect())
            req['order_seconds'] = round(float(shot_order_seconds(self.p, s)), 3)
            req.setdefault('seconds', round(float(seconds), 3))
            req['first_frame_mode'] = getattr(s, 'first_frame_mode', 'auto')
            if 'task' not in req:
                if any(c.get('role') == 'keyframe' for c in conds):
                    req['task'] = 'fl2va'
                elif any(c.get('role') == 'reference' for c in conds):
                    req['task'] = 'ref2va'
                else:
                    req['task'] = 't2va'
            if 'conditions' not in req and conds:
                req['conditions'] = _strip_media({'conditions': conds})['conditions']
            req['ref_hashes'] = self._shot_ref_hashes(s)
            return TaskRecord(tid=f'{s.id}.{attempt}', kind='video', slot=s.id,
                              attempt=attempt, backend=job.backend, jid=job.jid, endpoint=job.endpoint,
                              request=req, seed=seed, prompt=prompt,
                              refs=list(job.refs), seconds=seconds)
        except BackendBusy as e:                                # 忙 ≠ 失败：转内部排队
            self.log(f'[queue] 镜头 {s.id}（第 {attempt} 次尝试）：生成服务暂时没有空闲机器，'
                     f'已排队，下次 vk collect 时自动重新提交（不是失败）')
            return TaskRecord(tid=f'{s.id}.{attempt}', kind='video', slot=s.id,
                              attempt=attempt, backend=self.p.gen.backend, status='queued',
                              seed=seed, prompt=prompt, seconds=seconds,
                              error=f'实例忙，已排队自动重新提交（{e}）')
        except Exception as e:                               # noqa: BLE001
            self.log(f'[fail] 镜头 {s.id}（第 {attempt} 次尝试）没能提交生成：'
                     f'{explain_error(f"{type(e).__name__}: {e}")}')
            return TaskRecord(tid=f'{s.id}.{attempt}', kind='video', slot=s.id,
                              attempt=attempt, backend=self.p.gen.backend, status='failed',
                              error=f'{type(e).__name__}: {e}')

    def _resubmit_queued(self, t: TaskRecord) -> GenResult | None:
        """queued → 重下：从画布文件重建下单体再提交（台账只存快照，下单体以当前数据为准）"""
        if t.auto_retry and t.not_before:
            # 旧台账的递增退避在新驱动接手时按固定短间隔收敛。
            t.not_before = min(t.not_before, t.submitted + self.INFRA_RETRY_BACKOFF_S)
        if t.not_before and time.time() < t.not_before:
            return None                            # 退避期内，本轮不下单
        s = next((x for x in self.p.shots if x.id == t.slot), None)
        if s is None:
            t.status, t.error = 'failed', f'镜头 {t.slot} 已不在画布文件里，排队中的任务无法重新提交'
            self.log(f'[fail] {t.error}')
            return GenResult(t.slot, False, None, t.error)
        rec = self._submit_one_shot(s, attempt=t.attempt)
        if rec.status == 'submitted':
            t.jid, t.endpoint = rec.jid, rec.endpoint
            t.backend = rec.backend            # 重下可能换了后端（gen.backend 改过）
            t.request, t.prompt, t.refs = rec.request, rec.prompt, rec.refs
            t.seed, t.seconds = rec.seed, rec.seconds
            t.status, t.error = 'submitted', ''
            t.submitted = time.time()              # 排队时间不算生成时间
            t.ready_at = 0.0
            self.log(f'[queue] 镜头 {t.slot} 排到了，已提交生成（第 {t.attempt} 次尝试）')
        elif rec.status == 'queued':
            t.error = rec.error                    # 仍忙：保持 queued，下轮继续
        else:
            t.status, t.error = 'failed', rec.error
        return None                                # 重下本身不产 take，收货等下一轮

    def _settled(self, s: Shot) -> bool:
        if s.source:
            return True
        return self.vault.slot(s.id, 'video').active() is not None

    def _job_of(self, t: TaskRecord) -> Job:
        return Job(backend=t.backend, slot=t.slot, request=t.request, jid=t.jid,
                   endpoint=t.endpoint, submitted=t.submitted, seed=t.seed,
                   prompt=t.prompt, refs=list(t.refs))

    def _maybe_infra_requeue(self, t: TaskRecord, error: str,
                             tasks: dict[str, TaskRecord]) -> None:
        """终态失败若属基础设施故障（实例死亡/引擎自身错误）→ 换新 attempt 自动
        重排队（带退避）。封顶后保持终态，交 Agent 处理。只针对 video（图是同步
        后端，失败当场可重提，无在途窗口）。"""
        if t.kind != 'video' or t.status != 'failed':
            return
        cls = self.infra_class(error)
        if cls is None:
            return
        kind, cap, backoff = cls
        # 预算按 slot 累计（台账里同 slot 的最大 auto_retry），不随记录重置：
        # Agent 重跑 generate 不该把重试预算清零
        used = max([x.auto_retry for x in tasks.values()
                    if x.kind == 'video' and x.slot == t.slot] or [0])
        if used >= cap:
            self.log(f'[fail] 镜头 {t.slot} 已自动重试 {used}/{cap} 次仍失败：{explain_error(error)}；'
                     f'不再自动重试 → 下一步：稍后重新运行 vk submit')
            return
        base = self._next_attempt(t.slot, 'video')
        wait = backoff[0]
        nt = TaskRecord(tid=f'{t.slot}.{base}', kind='video', slot=t.slot,
                        attempt=base, backend=t.backend, status='queued',
                        deps=list(t.deps), auto_retry=used + 1,
                        not_before=time.time() + wait,
                        error=f'自动重试 {used + 1}/{cap} 次：{self.INFRA_LABELS[kind]}'
                              f'（{kind}），{wait:.0f} 秒后重新提交')
        tasks[nt.tid] = nt
        self.log(f'[retry] 镜头 {t.slot} {wait:.0f} 秒后自动重新提交'
                 f'（{self.INFRA_LABELS[kind]}，自动重试第 {used + 1}/{cap} 次），无需操作')

    def _collect_video(self, t: TaskRecord) -> GenResult | None:
        """查一次后端状态；completed 才收货"""
        t0 = time.time()
        try:
            bk = self._backend_of(t.backend, t.request, t.endpoint)  # 恢复原 provider/实例
            with self._timing(f'镜头 {t.slot}（第 {t.attempt} 次尝试）',
                              '查询远端生成状态', quiet=True) as timing:
                d = bk.status(self._job_of(t))
                st = d.get('status')
                timing['result'] = {'completed': '远端已生成完成',
                                    'failed': '远端生成失败',
                                    'deleted': '远端任务已删除'}.get(st, '')
            if st in ('failed', 'deleted'):
                raise BackendError(f'任务 {st}: {d.get("error")}')
            if st != 'completed':
                # 单任务超时（从下单起算，沿用 GenPlan.poll_timeout=1800s 硬规定）
                if time.time() - t.submitted > self.p.gen.poll_timeout:
                    t.status = 'failed'
                    t.error = (f'生成超时：等了 {_dur(self.p.gen.poll_timeout)}还没生成完'
                               f'（轮询超时 {self.p.gen.poll_timeout:.0f}s，jid={t.jid}）')
                    self.log(f'[fail] 镜头 {t.slot} 第 {t.attempt} 次尝试失败：{explain_error(t.error)}')
                    return GenResult(t.slot, False, None, t.error, record=t)
                return None                                  # 还在跑，下次 collect 再看
            if not t.ready_at:
                t.ready_at = time.time()
                record_span(self.work, '视频提交至观察到结果就绪（含远端排队与轮询间隔）',
                            'generation', t.submitted, t.ready_at,
                            unit=f'镜头 {t.slot}（第 {t.attempt} 次尝试）')
            tmp = self.work / 'tmp' / f'{t.slot}.{t.attempt}.mp4'
            tmp.parent.mkdir(parents=True, exist_ok=True)
            with self._timing(f'镜头 {t.slot}（第 {t.attempt} 次尝试）', '下载生成结果'):
                bk.fetch(self._job_of(t), tmp)
            return self._finish_shot(t, tmp, t0)
        except Exception as e:                               # noqa: BLE001
            if self._transient(e):
                # 网络抖动 ≠ 任务失败：远端任务多半还在跑，保在途下轮再看；
                # 但从下单起抖满 poll_timeout 仍查不到状态 → 判死，不无限在途
                if time.time() - t.submitted > self.p.gen.poll_timeout:
                    t.status = 'failed'
                    t.error = (f'生成超时：等了 {_dur(self.p.gen.poll_timeout)}一直查不到生成进度'
                               f'（轮询超时 {self.p.gen.poll_timeout:.0f}s，jid={t.jid}，'
                               f'末次：{type(e).__name__}: {e}）')
                    self.log(f'[fail] 镜头 {t.slot} 第 {t.attempt} 次尝试失败：{explain_error(t.error)}')
                    return GenResult(t.slot, False, None, t.error,
                                     time.time() - t0, record=t)
                self.log(f'[warn] 镜头 {t.slot} 查询生成进度时网络不稳，任务应该还在生成，'
                         f'下次再查（无需操作）')
                return None
            t.status, t.error = 'failed', f'{type(e).__name__}: {e}'
            self.log(f'[fail] 镜头 {t.slot} 第 {t.attempt} 次尝试失败：{explain_error(t.error)}')
            return GenResult(t.slot, False, None, t.error, time.time() - t0, record=t)

    @staticmethod
    def _transient(e: Exception) -> bool:
        """网络层瞬时错误（连接重置/读写超时等）：轮询/下载抖动不该打成任务失败。"""
        import requests
        return isinstance(e, requests.exceptions.RequestException)

    def _finish_shot(self, t: TaskRecord, tmp: Path, t0: float) -> GenResult:
        """收货固定流水线：归一 → ASR → 拼板 → 入库（顺序写死；素材音轨一律原样保留）。"""
        slot = self.vault.slot(t.slot, 'video')
        s = next(x for x in self.p.shots if x.id == t.slot)
        with self._timing(f'镜头 {t.slot}（第 {t.attempt} 次尝试）', '视频后处理'):
            side = self._postprocess(s, tmp)
        with self._timing(f'镜头 {t.slot}（第 {t.attempt} 次尝试）', '检查并保存生成结果'):
            mi = media.probe(tmp)
            take = slot.add(tmp, seed=t.seed, attempt=t.attempt, prompt=t.prompt,
                            refs=list(t.refs), request=t.request,
                            meta={'frames': media.frames_of(tmp, self.p.render.fps),
                                  'duration': mi.duration, 'fps': mi.fps,
                                  'seconds_ordered': t.seconds,
                                  'av_delta_ms': side.pop('av_delta_ms', None),
                                  'gen_seconds': round(time.time() - t.submitted, 1),
                                  'jid': t.jid, 'endpoint': t.endpoint,
                                  'post_errors': side.pop('post_errors', None)},
                            sidecars=side, activate=True, move=True)
            self._clean_tmp(t)
            t.status, t.collected, t.take_tid = 'collected', time.time(), take.tid
        t.error = ''                        # 清掉重下期间的提示性错误，成功即无错
        stray = self._stray_text(s, take)
        _cap = dict((n, c) for n, _p, c in self.INFRA_CLASSES)['stray_text']
        if stray and t.auto_retry >= _cap:
            self.log(f'[warn] 镜头 {t.slot} 已换种子重生成 {_cap} 次，画面下方仍有模型写的字'
                     f'（{"、".join(stray[:2])}），先用这一版；要换就 vk submit 点名该镜头')
            stray = []
        if stray:
            # 卡保留（可手动 pick），但不当作可用结果：失败入账，交给自动重试换种子
            slot.activate(self._fallback_tid(slot, take.tid) or take.tid)
            t.status = 'failed'
            t.error = f'画面下方出现模型自己写的文字「{"」「".join(stray[:2])}」，会和字幕叠在一起'
            self.log(f'[fail] 镜头 {t.slot} 第 {t.attempt} 次生成的画面下方有模型自己写的乱字'
                     f'（{"、".join(stray[:2])}），换种子重新生成')
            return GenResult(t.slot, False, None, t.error, time.time() - t0, record=t)
        frames = take.meta.get('frames') or 0
        length = f'{frames / self.p.render.fps:.1f} 秒，' if frames else ''
        self.log(f'[ok] 镜头 {t.slot} 生成完成（第 {t.attempt} 次尝试，{length}'
                 f'生成用时 {_dur(time.time() - t.submitted)}）')
        return GenResult(t.slot, True, take, seconds=time.time() - t0)

    def _clean_tmp(self, t: TaskRecord) -> None:
        """收货成功后清掉该任务的 tmp 残留（board/asr 等 sidecar 已 move 进 slot 目录"""
        tmpdir = self.work / 'tmp'
        if not tmpdir.is_dir():
            return
        try:
            for f in tmpdir.glob(f'{t.slot}.{t.attempt}.*'):
                f.unlink(missing_ok=True)
        except OSError:
            pass

    def collect(self, *, kinds: Iterable[str] | None = None) -> list[GenResult]:
        """对台账里未终态的任务各查/收一次（幂等，可反复跑）"""
        want_kinds = set(kinds) if kinds is not None else None
        with self._timing('生成收集轮次', '全部阶段（含等待执行锁）'), ExitStack() as stack:
            with self._timing('生成收集轮次', '等待执行锁'):
                stack.enter_context(self.ledger.lock())
            tasks = self.ledger.load()
            todo = {tid: t for tid, t in tasks.items()
                    if not t.done and (want_kinds is None or t.kind in want_kinds)}
            if not todo:
                return []
            # ⓪ 状态自愈：早期版本写进台账的 pending 等状态不会被下面任何阶段驱动，
            #    生成循环只会空轮询到超时。先按本意就地归类，再走正常阶段。
            for t in todo.values():
                healed = heal_stale_status(t.status, kind=t.kind, jid=t.jid, deps=t.deps)
                if healed is None:
                    continue
                t.status, note = healed
                t.error = ''
                self.log(f'[start] {_who(t.kind, t.slot)} 台账状态无法识别，已按「{note}」处理')
            # ① 解锁 blocked：依赖就绪 → queued（本轮就跑）；否则原地等待，
            #    问题性被挡（依赖失败/未计划）把根因刷进 error（卡死判定用）
            for t in todo.values():
                if t.status != 'blocked':
                    continue
                deps = self._deps_of_task(t)
                problem, reason = self._blocked_reason(deps) if deps else (False, '')
                if deps and self._deps_ready(deps):
                    t.status, t.error = 'queued', ''
                    self.log(f'[start] {_who(t.kind, t.slot)} 依赖的图片已就绪，本轮开始生成')
                elif problem and reason != t.error:
                    t.error = reason
                    self.log(f'[waiting] {_who(t.kind, t.slot)} 仍不能开始：{reason}')
            # collect 全程持有执行锁；这里的 running 来自已结束的上一轮。
            # 提交回执决定复用成功结果或报告未知结果，不用 namespace 内 PID 判活。
            for t in todo.values():
                if t.kind == 'image' and t.status == 'running':
                    t.status, t.pid = 'queued', 0
                    self.log(f'[reclaim] 图片 {t.slot} 上一轮已中断，正在恢复已保存的提交结果')
            # ③ queued 图任务 → 本轮就地跑；先 mark running + pid 落盘
            img_run = [t for t in todo.values()
                       if t.kind == 'image' and t.status == 'queued']
            out: list[GenResult] = []
            with self._timing('生成收集轮次', f'图片阶段（本轮生成 {len(img_run)} 张）'):
                if img_run:
                    for t in img_run:
                        t.status, t.pid = 'running', os.getpid()
                    self.ledger.save(tasks)
                    with ThreadPoolExecutor(max_workers=max(1, self.p.gen.image_parallel)) as ex:
                        for f in as_completed([ex.submit(self._run_image_task, t) for t in img_run]):
                            r = f.result()
                            if r is not None:
                                out.append(r)
            # ④ 段状态机（原有语义不动）：queued 重下 / submitted 查状态收货 /
            #    fetched 克底收货（崩在预取与入库之间的老窗口）
            queued = [t for t in todo.values() if t.status == 'queued' and t.kind == 'video']
            inflight = [t for t in todo.values() if t.status in ('submitted', 'fetched')]
            with self._timing('生成收集轮次', f'视频阶段和已有结果恢复（重提 {len(queued)} 个，查询或恢复 {len(inflight)} 个）'):
                with ThreadPoolExecutor(max_workers=max(1, self.p.gen.max_parallel)) as ex:
                    futs = [ex.submit(self._resubmit_queued, t) for t in queued]
                    futs += [ex.submit(self._collect_image if t.kind == 'image'
                                       else self._collect_video, t) for t in inflight]
                    for f in as_completed(futs):
                        r = f.result()
                        if r is not None:
                            out.append(r)
            # ⑤ 基础设施失败自动重试：终态失败里的实例死亡/引擎故障换新 attempt 重排队
            #   （带退避，封顶后保持终态；新记录随下方 save 一并入账）
            for r in out:
                if not r.ok and r.record is not None:
                    self._maybe_infra_requeue(r.record, r.error, tasks)
            self.ledger.save(tasks)                  # _collect_* / _resubmit_queued 原地改状态后统一落盘
        return out

    def _save_task(self, rec: TaskRecord) -> None:
        self.ledger.upsert(rec)

    def confirm_generation(self, images, videos, *, kinds=None) -> None:
        """提交前确认钩子；默认直接使用已配置的供应商凭据。"""
        return None

    def _run_image_task(self, t: TaskRecord) -> GenResult | None:
        """queued 图任务 → 就地生成（POST+预取）→ 就地收货入库"""
        im = next((x for x in self.p.images if x.name == t.slot), None)
        if im is None:
            t.status, t.error, t.pid = 'failed', f'图片 {t.slot} 已不在画布文件里，任务无法重跑', 0
            self.log(f'[fail] {t.error}')
            return GenResult(t.slot, False, None, t.error)
        rec = self._submit_one_image(im, attempt=t.attempt)
        if rec.status == 'queued':
            t.status, t.error, t.pid = 'queued', rec.error, 0   # 忙/限流：台账保排队，下轮重试
            return None
        if rec.status != 'fetched':
            t.status, t.error, t.pid = 'failed', rec.error, 0
            return GenResult(t.slot, False, None, t.error)
        t.jid, t.request, t.prompt, t.refs = rec.jid, rec.request, rec.prompt, rec.refs
        t.ready, t.status, t.error, t.pid = rec.ready, 'fetched', '', 0
        r = self._collect_image(t)                    # 就地入库：下一轮依赖它的任务才能解锁
        return r if r is not None else GenResult(t.slot, True, seconds=0.0)

    def wait_collect(self, *, kinds: Iterable[str] | None = None,
                     interval: float = 10.0, timeout: float | None = None) -> list[GenResult]:
        """阻塞收货：每 interval 秒 collect 一次，直到全部终态（或 timeout 秒到）。"""
        want_kinds = set(kinds) if kinds is not None else None
        got: list[GenResult] = []
        t_start = time.monotonic()
        while True:
            got += self.collect(kinds=want_kinds)
            pend = self.ledger.pending(want_kinds)
            if not pend:
                return got
            if timeout is not None and time.monotonic() - t_start > timeout:
                return got
            time.sleep(interval)

    def jobs_status(self, *, refresh: bool = True) -> list[dict]:
        """台账全貌（vk jobs）。video 任务顺手向后端查一次实时状态。"""
        rows = []
        for t in sorted(self.ledger.load().values(), key=lambda x: (x.kind, x.slot, x.attempt)):
            live = ''
            if refresh and t.kind == 'video' and not t.done and t.jid:
                try:
                    live = str(self._backend_of(t.backend, t.request, t.endpoint)
                               .status(self._job_of(t)).get('status', ''))
                except Exception as e:                    # noqa: BLE001
                    live = f'query-fail:{type(e).__name__}'
            rows.append({'tid': t.tid, 'kind': t.kind, 'slot': t.slot, 'attempt': t.attempt,
                         'backend': t.backend, 'status': t.status, 'live': live,
                         'error': public_error(t.error, t.request), 'take': t.take_tid, 'deps': list(t.deps),
                         'request': public_request(t.request or {}),
                         'age_min': round((time.time() - t.submitted) / 60, 1)})
        return rows

    def blocked_stuck(self) -> list[TaskRecord]:
        """台账里全部未终态任务是否都已问题性 blocked（依赖失败/未计划）——
        是则生成循环不该再空轮询到超时，直接抛错给 Agent（修数据重提幂等续跑）。
        返回这些被挡死的任务（error=根因）；空列表 = 还有在途/排队/纯等待任务。"""
        nonterm = [t for t in self.ledger.load().values() if not t.done]
        if not nonterm or not all(t.status == 'blocked' for t in nonterm):
            return []
        stuck = [t for t in nonterm
                 if t.error and ('失败' in t.error or '未入库' in t.error)]
        return stuck if stuck else []

    def status(self) -> dict:
        """每段素材的就位状态（gen 侧台账：pending / collected / failed）。"""
        pending: list[str] = []
        collected: list[str] = []
        for s in self.p.shots:
            if s.source or s.kind == 'blank':
                collected.append(s.id)          # 数据里指定了已有素材（blank 纯色保持=天然就位）
                continue
            act = self.vault.slot(s.id, 'video').active()
            (collected if act else pending).append(s.id)
        return {'pending': pending, 'collected': collected}

    _NET_ORDER = {'未下单': 0, '在途': 1, '等依赖': 2, '需处理': 3, 'ok': 4, 'extra': 5}

    def net_status(self) -> dict:
        """按 slot 的净值视图（Agent 主口径）：画布声明为分母，take 在手即就位；
        最新 attempt 决定在途/等依赖/需处理，历史失败只计数不进现状。
        台账里画布外的 slot（改名残留/防御）进 extra，不进分母。"""
        by_slot: dict[str, list[TaskRecord]] = {}
        for t in self.ledger.load().values():
            by_slot.setdefault(t.slot, []).append(t)

        def net_of(slot: str, kind: str) -> dict:
            recs = sorted(by_slot.pop(slot, []), key=lambda t: t.attempt)
            retries = sum(1 for t in recs if t.status == 'failed')
            if self.vault.slot(slot, kind).active():
                return {'slot': slot, 'kind': kind, 'net': 'ok', 'retries': retries, 'error': ''}
            if not recs:
                return {'slot': slot, 'kind': kind, 'net': '未下单', 'retries': 0, 'error': ''}
            latest = recs[-1]
            net = {'queued': '在途', 'submitted': '在途', 'fetched': '在途',
                   'running': '在途', 'generating': '在途',
                   'blocked': '等依赖'}.get(latest.status, '需处理')
            err = latest.error if net in ('需处理', '等依赖') else ''
            return {'slot': slot, 'kind': kind, 'net': net,
                    'retries': retries, 'error': (err or '')[:160]}

        rows: list[dict] = []
        for s in self.p.shots:
            if s.source or s.kind == 'blank':          # 指定素材/纯色：天然就位
                by_slot.pop(s.id, None)
                rows.append({'slot': s.id, 'kind': 'video', 'net': 'ok', 'retries': 0, 'error': ''})
                continue
            rows.append(net_of(s.id, 'video'))
        for im in self.p.images:
            if getattr(im, 'file', ''):                 # 直引素材：天然就位
                by_slot.pop(im.name, None)
                rows.append({'slot': im.name, 'kind': 'image', 'net': 'ok', 'retries': 0, 'error': ''})
                continue
            rows.append(net_of(im.name, 'image'))
        extra = sorted(by_slot)
        rows.sort(key=lambda r: self._NET_ORDER.get(r['net'], 9))
        summary: dict[str, int] = {}
        for r in rows:
            summary[r['net']] = summary.get(r['net'], 0) + 1
        summary['extra'] = len(extra)
        return {'rows': rows, 'extra_slots': extra, 'summary': summary}

    def net_summary_line(self) -> str:
        """一行进度汇总（CLI 输出头行）：画布声明的镜头+图片，按最新一次尝试计状态。"""
        net = self.net_status()
        s = net['summary']
        total = len(net['rows'])
        bad = [r['slot'] for r in net['rows'] if r['net'] == '需处理']
        parts = [f'{s.get("ok", 0)} 项已完成']
        for key, label in (('在途', '项生成中'), ('等依赖', '项在等待依赖的图片'),
                           ('未下单', '项还没提交')):
            if s.get(key):
                parts.append(f'{s[key]} {label}')
        if bad:
            parts.append(f'{len(bad)} 项失败需处理（{" ".join(bad[:12])}）')
        return f'共 {total} 项：' + '，'.join(parts)

    def _ref(self, ref: str) -> str:
        """参考图解析（统一入口，带仓库根 → 认仓库根相对路径）。"""
        return self.vault.resolve_ref(
            ref, assets_root=self.assets, repo_root=self.repo_root,
            data_dir=self.p.meta.get('_data_dir', ''))

    @property
    def _path_ref(self) -> bool:
        """参考素材是否直接给文件路径（否则内联成 data URL）：后端各自把路径转成 data URL。"""
        return True

    def _generation_ref(self, ref: str) -> str:
        return self._ref(ref)

    PROP_LONG_EDGE = 2048   # 商品图不缩小目标：长边 2048（= 引擎短边钳制上限，32px 网格吸附）

    def _image_kind_of(self, ref: str) -> Optional[str]:
        """'kind:NAME' 参考 → ImageSpec.kind（persona/scene/prop）；裸路径
        （first/last frame 锚）与未知名返回 None。"""
        if ':' not in ref:
            return None
        kind, name = ref.split(':', 1)
        if kind not in ('persona', 'scene', 'prop'):
            return None
        im = next((i for i in self.p.images if i.name == name), None)
        return im.kind if im else None

    def _prop_ref_scale(self, p: str) -> Optional[float]:
        """商品图「不缩小」模式的 ref_scale（per-condition 记录；TokenHub 按原图尺寸送）"""
        dims = _image_dims(str(p))
        if not dims:
            return None
        long_edge = max(dims)
        return 1.0 if long_edge >= self.PROP_LONG_EDGE else self.PROP_LONG_EDGE / long_edge

    # tts_ref 段的生成时长 = 配音实测长度 + 这段尾巴（给模型把末字收完、留半口气）
    TTS_REF_TAIL_PAD = 0.35
    H3_MAX_SECONDS = 15.0

    @classmethod
    def _tts_ref_seconds(cls, audio_seconds: float) -> float:
        """纯时长判定：完整配音加收尾余量，不采纳画布的时长/语速预算。"""
        import math
        dur = float(audio_seconds)
        if not math.isfinite(dur) or dur <= 0:
            raise BackendError('配音实测时长无效，不能据此提交视频生成')
        need = dur + float(cls.TTS_REF_TAIL_PAD)
        if need < 4.0:
            raise BackendError(
                f'配音实测 {dur:.2f} 秒，加收尾余量要 {need:.2f} 秒，低于单次生成下限 4 秒'
                ' → 合并相邻分镜或重新安排台词；不自动补到 4 秒，不拉慢配音')
        if need > float(cls.H3_MAX_SECONDS):
            raise BackendError(
                f'配音实测 {dur:.2f} 秒，加收尾余量要 {need:.2f} 秒，超过单次生成上限 '
                f'{float(cls.H3_MAX_SECONDS):.0f} 秒 → 在完整句子处拆成两镜，不截断或删减台词')
        return math.ceil(need * 2) / 2           # 先验证原始窗口合法，再向上取 0.5 秒刻度

    def _fit_tts_seconds(self, s: Shot, seconds: float) -> float:
        """合法计划窗口内跟随实际配音；计划或实测窗口过短都不自动补长。"""
        if not 4.0 <= float(seconds) <= float(self.H3_MAX_SECONDS):
            raise BackendError(
                f'镜头 {s.id} 计划生成 {float(seconds):.2f} 秒，不在单次生成的 4–15 秒范围内'
                ' → 调整分镜方案，不自动补长或截短')
        wav = self._tts_ref_wav(s)
        dur = media.probe(wav).duration
        try:
            fitted = self._tts_ref_seconds(dur)
        except BackendError as e:
            raise BackendError(f'镜头 {s.id} 的{e}') from e
        self.log(f'[tts_ref] 镜头 {s.id} 的配音实测 {dur:.2f} 秒，生成时长自动设为 {fitted:.1f} 秒'
                 f'（含收尾余量；忽略计划的 {float(seconds):.1f} 秒，不变速配音）')
        return fitted

    def _tts_ref_wav(self, s: Shot) -> Path:
        """tts_ref 段的参考音频 = 该段全部台词的 TTS wav（多条则按序拼一条）"""
        lines = self.p.beats_of(s.id)
        if not lines:
            raise BackendError(f'镜头 {s.id} 用配音作参考音（voice=tts_ref），但没有台词——写 Shot.text')
        wav = self.work / 'tts' / f'{s.id}.ref.wav'
        if not wav.exists():
            srcs = [self.work / 'tts' / f'{l.id}.wav' for l in lines]
            miss = [str(p) for p in srcs if not p.exists()]
            if miss:
                raise BackendError(f'镜头 {s.id} 的配音还没合成：{miss}（先运行 vk tts）')
            srcs = [p for p in srcs if p != wav]
            if len(srcs) == 1:
                shutil.copy2(srcs[0], wav)
            else:
                lst = self.work / 'tts' / f'{s.id}.ref.txt'
                lst.write_text(''.join(f"file '{p.resolve()}'\n" for p in srcs))
                subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'concat',
                                '-safe', '0', '-i', str(lst), '-c:a', 'pcm_s16le',
                                '-ar', '24000', str(wav)], check=True, env=child_env())
        return wav

    def _check_keyframe_aspect(self, s: Shot, path: str, *, label: str = '首帧图') -> None:
        """校验严格首/末帧图画幅比例与输出视频画幅一致（EXIF 纠偏后，≤2px 容差）。"""
        if str(path).startswith('asset://'):
            return
        dims = _image_dims(path)
        if dims is None:
            raise ValueError(
                f'镜头 {s.id} 的{label}无法读取图片尺寸（{path}），无法校验画幅比例；'
                f'请检查图片文件是否完整。')
        reason = aspect_mismatch_reason(dims, self.p.video_aspect(), shot_id=s.id, label=label)
        if reason:
            raise ValueError(reason)

    def _conditions(self, s: Shot) -> tuple[list[dict], dict]:
        conds: list[dict] = []
        extra: dict = {}
        if getattr(s, 'first_frame_mode', 'auto') == 'strict':
            if self.p.gen.backend != 'h3':
                raise ValueError(
                    f'镜头 {s.id} 开启了严格首帧模式，但当前视频模型 {self.p.gen.backend} 不支持严格首帧'
                    f'（仅 h3 支持）；请切换到 h3，或改为普通参考图连接。')
            if not s.first_frame:
                raise ValueError(
                    f'镜头 {s.id} 开启了严格首帧模式，但没有指定首帧图（first_frame）；'
                    f'请提供首帧图，或改用默认模式。')
            if s.refs or s.video_refs:
                raise ValueError(
                    f'镜头 {s.id} 开启了严格首帧模式，不能同时绑定普通参考图或参考视频；'
                    f'请改为普通参考图连接，或移除额外参考素材。')
            if (s.audio_ref is not None or self.p.gen.audio_ref is not None
                    or self.p.voice_mode(s) == 'tts_ref'):
                raise ValueError(
                    f'镜头 {s.id} 开启了严格首帧模式，不能同时使用参考音频或配音对口型；'
                    f'请改为普通参考图连接，或移除音频参考。')
            fp = self._ref(s.first_frame)
            self._check_keyframe_aspect(s, fp, label='首帧图')
            furi = self._generation_ref(s.first_frame)
            conds.append({'type': 'image', 'uri': furi if self._path_ref else data_url(fp),
                          'role': 'keyframe', 'frame_index': 0})
            if s.last_frame:
                lp = self._ref(s.last_frame)
                self._check_keyframe_aspect(s, lp, label='末帧图')
                luri = self._generation_ref(s.last_frame)
                conds.append({'type': 'image', 'uri': luri if self._path_ref else data_url(lp),
                              'role': 'keyframe', 'frame_index': -1})
            return conds, extra
        auto = self.p.gen.backend == 'h3' and self.p.gen.ref_scale is None
        for r in shot_pictures(self.p, s):
            p = self._ref(r)
            uri = self._generation_ref(r)
            cond = {'type': 'image', 'uri': uri if self._path_ref else data_url(p),
                    'role': 'reference'}
            if auto and self._image_kind_of(r) == 'prop':
                f = self._prop_ref_scale(p)
                if f is not None:
                    cond['ref_scale'] = f
            conds.append(cond)
        # 参考视频（Ref2VA <Video N>）：图片之后、音频之前——与 prompt 里
        # <Picture N>/<Video N>/<Audio N> 三套独立编号一一对应
        vpaths, vfps = self._video_ref_mp4(s)
        for p in vpaths:
            conds.append({'type': 'video', 'uri': p if self._path_ref else data_url(p),
                          'role': 'reference'})
        if vfps:
            extra['video_refs'] = ';'.join(vfps)
        rs = self.p.gen.ref_scale
        if rs is not None:
            extra['ref_scale'] = float(rs)
        ar = s.audio_ref or self.p.gen.audio_ref
        if ar is not None and self.p.voice_mode(s) == 'tts_ref':
            raise BackendError(
                f'镜头 {s.id} 同时配了 audio_ref 和 voice=tts_ref，两者互斥、只能选一个：tts_ref 的音轨就是'
                f'本段配音，不能再挂歌曲片段；对唱段改用 voice=native（或 silent）')
        if self.p.voice_mode(s) == 'tts_ref':
            wav = self._tts_ref_wav(s)
            conds.append({'type': 'audio', 'uri': wav if self._path_ref else data_url(wav),
                          'role': 'reference'})
            extra['keep_original_ref_audio'] = True
        elif self.p.voice_mode(s) == 'native':
            if ar is None:
                for a in self._voice_refs(s):
                    uri = a if isinstance(a, str) or self._path_ref else data_url(a)
                    conds.append({'type': 'audio', 'uri': str(uri), 'role': 'reference'})
        if ar is not None:
            uri, fp = self._audio_ref_wav(s)
            conds.append({'type': 'audio', 'uri': uri, 'role': 'reference'})
            extra['audio_ref'] = fp
        return conds, extra

    def _voice_refs(self, s: Shot) -> list[Path | str]:
        """本段出场角色（按 <Subject N> 出场顺序）各自的音色参考 wav"""
        out: list[Path | str] = []
        for sub in shot_subjects(self.p, s):
            c = getattr(sub, 'cast', None)
            rel = (getattr(c, 'voice_ref', '') or '') if c is not None else ''
            if not rel:
                continue
            if rel.startswith(('http://', 'https://')):
                if rel not in out:
                    out.append(rel)
                continue
            p = Path(rel) if Path(rel).is_absolute() else (self.repo_root / rel)
            if p.exists() and p not in out:
                out.append(p)
        return out

    # ── 参考视频（Ref2VA <Video N>，画布版 --video-ref）─────────────────
    def _video_ref_mp4(self, s: Shot) -> tuple[list[Path], list[str]]:
        """本镜参考视频 → (归一化 mp4 列表, 失配指纹列表)。

        归一化口径与 `vk raw video --video-ref` 同源（gen/videoref.py）：
        裁窗 → 尺寸吸 32 倍数 → 24fps → H.264（默认剥音轨）。
        条件顺序 = Shot.video_refs 顺序（<Video N> 1 基）。"""
        from . import videoref
        if not s.video_refs:
            return [], []
        out: list[Path] = []
        fps: list[str] = []
        for v in s.video_refs:
            vref = v if isinstance(v, VideoRef) else VideoRef(asset=str(v))
            try:
                p, fp = videoref.materialize(vref, repo_root=self.repo_root, log=self.log)
            except videoref.VideoRefError as e:
                raise BackendError(f'镜头 {s.id} 的参考视频不可用：{e}') from e
            out.append(p)
            fps.append(fp)
        return out, fps

    def _video_ref_stale(self, s: Shot, take: Take) -> bool:
        """take 下单快照的参考视频指纹与当前 Shot.video_refs 不一致 → stale。

        换视频/换窗口/改 keep_audio/素材内容变了都算失配。"""
        snap = (take.request or {}).get('video_refs') or ''
        if not s.video_refs:
            return bool(snap)
        try:
            _, fps = self._video_ref_mp4(s)
        except Exception:                                # noqa: BLE001
            return False    # 备料失败不判失配——提交期会给明确错误（文件不存在等）
        return snap != ';'.join(fps)

    # ── 画布版 --audio-ref（GenPlan.audio_ref 整单 / Shot.audio_ref 逐段覆盖）──
    def _audio_ref_wav(self, s: Shot) -> tuple[str, str]:
        """有效 audio_ref（Shot 覆盖 > GenPlan）→ (条件 uri, 失配指纹)"""
        import requests
        ar = s.audio_ref or self.p.gen.audio_ref
        assert ar is not None                            # 调用方（_conditions）已判空
        # 沙箱内仓库 runtime/ 只读：audio_ref 缓存走 VK_CACHE_ROOT（本单 .vk/cache），
        # 与 songplan/receipts 同口径；无环境变量时（本地 CLI）保持原路径
        cache = (Path(os.environ['VK_CACHE_ROOT']) / 'audioref'
                 if os.environ.get('VK_CACHE_ROOT')
                 else self.repo_root / 'runtime' / 'audioref')
        cache.mkdir(parents=True, exist_ok=True)
        a = str(ar.asset)
        if a.startswith(('http://', 'https://')):
            src = media.fetch_url_audio(a, cache, log=self.log)
        else:
            src = Path(a) if Path(a).is_absolute() else (self.repo_root / a)
            if not src.exists():
                raise BackendError(
                    f'镜头 {s.id} 的参考音频（audio_ref.asset）文件不存在：{src}'
                    '（相对路径按仓库根解析；或直接给 http(s) URL）')
        wav = cache / ('slice_' + hashlib.md5(
            f'{a}|{ar.start}|{ar.end}'.encode()).hexdigest()[:16] + '.wav')
        if not wav.exists():
            if ar.start is not None and ar.end is not None:
                # 快搜（-ss 输入侧）+ 显式时长（-t）——绝对/相对位置歧义根除
                cmd = ['ffmpeg', '-v', 'error', '-y',
                       '-ss', f'{float(ar.start):g}', '-i', str(src),
                       '-t', f'{float(ar.end) - float(ar.start):g}']
            elif ar.start is not None:
                cmd = ['ffmpeg', '-v', 'error', '-y',
                       '-ss', f'{float(ar.start):g}', '-i', str(src)]
            elif ar.end is not None:
                cmd = ['ffmpeg', '-v', 'error', '-y', '-i', str(src),
                       '-t', f'{float(ar.end):g}']
            else:
                cmd = ['ffmpeg', '-v', 'error', '-y', '-i', str(src)]
            cmd += ['-vn', '-ac', '1', '-ar', '24000', str(wav)]
            subprocess.run(cmd, check=True, env=child_env())
        uri = str(wav) if self._path_ref else data_url(wav)
        return uri, f'{a}|{ar.start}|{ar.end}|{sha_file(wav)}'

    def _audio_ref_stale(self, s: Shot, take: Take) -> bool:
        """take 下单快照的 audio_ref 指纹与当前有效 audio_ref（Shot 覆盖 > GenPlan）"""
        cur_on = s.audio_ref is not None or self.p.gen.audio_ref is not None
        snap = (take.request or {}).get('audio_ref')
        if not cur_on:
            return snap is not None
        try:
            _, fp = self._audio_ref_wav(s)
        except Exception:                                # noqa: BLE001
            return False    # 物化失败不判失配——提交期会给明确错误（文件不存在等）
        return snap != fp

    # ── 收货后处理 ────────────────────────────────────────────────
    def _postprocess(self, s: Shot, mp4: Path) -> dict:
        """归一 → ASR → 拼板。素材音轨原样保留，要不要出声由渲染期决定。"""
        side: dict = {}
        errs: list[str] = []
        if self.p.gen.normalize_av:
            with self._timing(f'镜头 {s.id}', '对齐音画'):
                side['av_delta_ms'] = self._normalize_av(mp4)
        if self.p.gen.auto_asr and s.kind == 'talk' and s.text:
            asr = mp4.with_suffix('.asr.json')
            try:
                with self._timing(f'镜头 {s.id}', '语音识别（含等待识别名额）'):
                    with self._asr_sem:            # 单 GPU 显存有限：识别并发封顶 2
                        self._asr(mp4, asr)
                side['clip.asr.json'] = asr
            except Exception as e:             # noqa: BLE001
                errs.append(f'asr: {e}')
                self.log(f'[warn] 镜头 {s.id} 的语音识别（ASR）没做成，视频已保留；'
                         f'稍后运行 vk asr 补做：{e}')
        if self.p.gen.auto_board:
            try:
                with self._timing(f'镜头 {s.id}', '生成检查拼板'):
                    board = self._board(mp4)
                if board and board.exists():
                    side['board.jpg'] = board
            except Exception as e:             # noqa: BLE001
                errs.append(f'board: {e}')
        if errs:
            side['post_errors'] = errs
        return side

    def _stray_text(self, s: Shot, take) -> list[str]:
        """有台词的生成镜头才查（后期会叠字幕的位置）；识别不可用时不拦。"""
        if not self.p.subtitle.enabled or s.subs is False or not self.p.text_of(s):
            return []
        try:
            from ..render.ocr import stray_captions
            with self._timing(f'镜头 {s.id}', '检查生成画面文字'):
                return stray_captions(take.file, self.p.text_of(s),
                                      keep=tuple(self.p.subtitle.known_phrases),
                                      log=lambda msg: self.log(f'[warn] 镜头 {s.id} {msg}'))
        except Exception as e:             # noqa: BLE001
            self.log(f'[warn] 镜头 {s.id} 画面乱字检查没做成，按无乱字处理：{e}')
            return []

    @staticmethod
    def _fallback_tid(slot, bad_tid: str) -> str | None:
        """被判乱字的卡不留作当前版本：退回该镜头之前的版本（没有就仍用它兜底）。"""
        prev = [t for t in slot.takes() if t.tid != bad_tid]
        return prev[-1].tid if prev else None

    def _normalize_av(self, mp4: Path) -> float | None:
        """H3 源片音频恒短 64-92ms → 补尾静音到视频长（视频流 copy，保帧映射）。"""
        v = media.stream_duration(mp4, 'v')
        a = media.stream_duration(mp4, 'a')
        if v is None or a is None:
            return None
        delta = (a - v) * 1000
        if abs(a - v) <= 0.005:
            return round(delta, 1)
        af = (f'apad=pad_dur={v - a:.4f}' if a < v
              else f'atrim=0:{v:.4f},asetpts=N/SR/TB')     # 禁 apad=pad_dur=0（会产出坏文件）
        tmp = mp4.with_suffix('.norm.mp4')
        media.ff(['-i', str(mp4), '-c:v', 'copy', '-af', af,
                   '-c:a', 'aac', '-b:a', '192k', str(tmp)])
        av = media.stream_duration(tmp, 'a')
        if av is None or abs(av - v) > 0.04:                # ≤1 AAC 帧 @32k 容差
            tmp.unlink(missing_ok=True)
            raise RuntimeError(f'{mp4.name} 音轨对齐后仍和画面不一样长（画面 {v}s，音轨 {av}s）')
        tmp.replace(mp4)
        return round(delta, 1)

    def _asr(self, mp4: Path, out: Path, *, overwrite: bool = False, provider: str | None = None,
             speaker_mode: str | None = None) -> str:
        """字级时间戳 ASR（幂等）：已有结果直接复用，不重复请求。"""
        from ..asr import tencent
        from ..model import asr_engine
        engine = asr_engine(self.p.lang)
        backend = tencent.ensure_asr(mp4, out, overwrite=overwrite, engine=engine,
                                     provider=provider, speaker_mode=speaker_mode, log=self.log)
        if backend == 'tencent':
            self.log(f'[asr] {mp4.name} 语音识别完成（腾讯极速版 {engine or "大模型"}）')
        return backend

    def _board(self, mp4: Path) -> Path | None:
        """三宫格目检拼板（看烧字/构图/脸一致）。"""
        n = media.frames_of(mp4, self.p.render.fps)
        if n < 3:
            return None
        out = mp4.with_suffix('.board.jpg')
        picks = [int(n * r) for r in (0.1, 0.5, 0.9)]
        tiles = []
        for i, f in enumerate(picks):
            t = mp4.with_suffix(f'.t{i}.jpg')
            media.ff(['-i', str(mp4), '-vf', f'select=eq(n\\,{f})', '-vsync', '0',
                       '-frames:v', '1', str(t)])
            tiles.append(t)
        if not all(t.exists() for t in tiles):
            return None
        args: list[str] = []
        for t in tiles:
            args += ['-i', str(t)]
        media.ff([*args, '-filter_complex', 'hstack=inputs=3', '-q:v', '3', str(out)])
        for t in tiles:
            t.unlink(missing_ok=True)
        return out

    def adopt(self, mapping: dict[str, str | Path], *, kind: str = 'video',
              note: str = 'adopted') -> list[GenResult]:
        out = []
        for name, path in mapping.items():
            p = Path(path)
            if not p.is_absolute():
                p = self.assets / p
            slot = self.vault.slot(name, kind)
            try:
                meta = {}
                if kind == 'video':
                    mi = media.probe(p)
                    meta = {'frames': media.frames_of(p, self.p.render.fps),
                            'duration': mi.duration, 'fps': mi.fps}
                side = {}
                for suf, dst in (('.asr.json', 'clip.asr.json'),):
                    if p.with_suffix(suf).exists():
                        side[dst] = p.with_suffix(suf)
                t = slot.add(p, attempt=slot.next_attempt(), meta=meta,
                             sidecars=side, activate=True)
                slot.annotate(t.tid, note=note)
                out.append(GenResult(name, True, t))
                frames = meta.get('frames')
                length = f'（{frames / self.p.render.fps:.1f} 秒）' if frames else ''
                self.log(f'[reuse] {_who(kind, name)} 直接使用现有文件 {p.name}{length}')
            except Exception as e:                           # noqa: BLE001
                out.append(GenResult(name, False, None, str(e)))
                self.log(f'[fail] {_who(kind, name)} 无法使用现有文件 {p.name}：{e}')
        return out

    # ══════════════════════════════════════════════════════════════
    def status(self) -> dict:
        """生成阶段全貌（Agent 判断「能不能进编译」就看这个）。"""
        shots = []
        for s in self.p.shots:
            slot = self.vault.slot(s.id, 'video')
            act = slot.active()
            shots.append({'id': s.id, 'kind': s.kind,
                          'source': s.source or (act.file if act else None),
                          'takes': len(slot.takes()),
                          'active': act.tid if act else None,
                          'frames': act.meta.get('frames') if act else None,
                          'has_asr': bool(act and act.sidecar('clip.asr.json').exists())
                                     if act else False,
                          'ready': bool(s.source or act or s.kind == 'blank')})
        images = [{'name': im.name, 'takes': len(self.vault.slot(im.name, 'image').takes()),
                   'ready': self.vault.active_path(im.name, 'image') is not None}
                  for im in self.p.images]
        ready = all(s['ready'] for s in shots)
        return {'job': self.p.job, 'ready': ready, 'shots': shots, 'images': images,
                'pending': [s['id'] for s in shots if not s['ready']]}

    def resolve_sources(self) -> dict[str, str]:
        """给编译阶段用：shot id → 实际文件路径（source 优先，其次 vault active）。"""
        out = {}
        for s in self.p.shots:
            if s.kind == 'blank':
                continue                      # blank 纯色保持：源片=编译期合成的 PNG，vault 旧 take 不算 source
            if s.source:
                p = Path(s.source)
                out[s.id] = str(p if p.is_absolute() else self.assets / s.source)
            else:
                act = self.vault.slot(s.id, 'video').active()
                if act:
                    out[s.id] = act.file
        return out

    def asr_paths(self) -> dict[str, str]:
        out = {}
        from ..model import asset_candidates
        for s in self.p.talk_shots():
            act = self.vault.slot(s.id, 'video').active()
            if not act or not act.sidecar('clip.asr.json').is_file():
                continue
            if s.source:
                candidates = asset_candidates(s.source, repo_root=self.repo_root,
                                              assets_root=self.p.assets_root,
                                              data_dir=self.p.meta.get('_data_dir', ''))
                try:
                    selected = next((p for p in candidates if p.is_file()), None)
                    if selected is None or not os.path.samefile(selected, act.file):
                        continue
                except OSError:
                    continue
            out[s.id] = str(act.sidecar('clip.asr.json'))
        return out


def _sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def _who(kind: str, slot: str) -> str:
    return f'{"图片" if kind == "image" else "镜头"} {slot}'


def _dur(seconds: float) -> str:
    """耗时 → 人话（秒 / 分钟）。"""
    seconds = max(0.0, float(seconds))
    return f'{seconds:.0f} 秒' if seconds < 120 else f'{seconds / 60:.0f} 分钟'


_EXC_HEAD = re.compile(r'^(?:[A-Za-z_][\w.]*(?:Error|Exception|Busy)):\s*')
_JSON_MSG = re.compile(r'["\']message["\']\s*:\s*["\']([^"\']{1,200})')
_MODERATION = re.compile(r'SensitiveContentDetected|PrivacyInformation|审核拦截|内容审核|'
                         r'ContentPolicy|content_policy', re.I)


def explain_error(error: str) -> str:
    """原始报错（异常类名 + 后端响应体）→ 一句给人看的原因。原文仍完整留在生成记录里，
    控制台只打这句。"""
    text = (error or '').strip()
    if not text:
        return '原因不明（生成记录里没有报错内容）'
    if text.startswith('生成超时：'):
        return text.split('（', 1)[0].replace('生成超时：', '') + '，判定超时'
    m = re.search(r'轮询超时 (\d+)s', text)
    if m:
        return f'等了 {_dur(float(m.group(1)))}还没生成完，判定超时'
    infra = Runner.infra_class(text)
    if infra is not None:
        code = re.search(r'\b(5\d\d)\b', text)
        return (Runner.INFRA_LABELS[infra[0]]
                + (f'（服务端 {code.group(1)}）' if code else ''))
    if 'PromptError' in text:
        body = _EXC_HEAD.sub('', text.split('PromptError', 1)[1].lstrip(': '))
        body = re.sub(r'^[^\n]*?(?:校验不通过|改完再提交)[^：\n]*：\s*', '', body)
        return '提示词没通过校验：' + re.sub(r'^-\s*', '', body)
    if _MODERATION.search(text):
        return '提示词或参考图没通过平台内容审核（审核拦截）→ 下一步：改写提示词或换参考图后重新提交'
    if 'BackendBusy' in text or '实例忙' in text or '提交忙' in text \
            or re.search(r'\b429\b', text):
        return '生成服务忙，已排队，会自动重新提交'
    if text.startswith('FileNotFoundError'):
        return '找不到需要的文件：' + _EXC_HEAD.sub('', text)
    m = _JSON_MSG.search(text)
    body = m.group(1) if m else _EXC_HEAD.sub('', text)
    body = re.sub(r'^任务 (failed|deleted):\s*', '', body)
    body = ' '.join(body.split())
    return body if len(body) <= 200 else body[:200] + '…'


def _seed_of(base: int, shot_id: str, attempt: int) -> int:
    """确定性 seed：同段同 attempt 必得同 seed（可复现），不同 attempt 必不同（换卡）。"""
    h = sum((i + 1) * ord(c) for i, c in enumerate(shot_id))
    return base + (h % 9000) + attempt * 10007


def _topo_images(images: list[ImageSpec]) -> list[ImageSpec]:
    """i2i 依赖排序：被引用的图先生成。"""
    by_name = {i.name: i for i in images}
    done: list[ImageSpec] = []
    seen: set[str] = set()

    def visit(im: ImageSpec, stack: tuple[str, ...] = ()) -> None:
        if im.name in seen:
            return
        if im.name in stack:
            raise ValueError(f'图的 i2i 引用成环：{" → ".join((*stack, im.name))}')
        for r in im.refs:
            if ':' in r:
                dep = by_name.get(r.split(':', 1)[1])
                if dep is not None:
                    visit(dep, (*stack, im.name))
        seen.add(im.name)
        done.append(im)

    for im in images:
        visit(im)
    return done


__all__ = ['Runner', 'GenResult', 'explain_error']
