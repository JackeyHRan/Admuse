"""videokit.fx.tsx.build —— TSX 通道 bundle 构建（esbuild 打包原版组件 + 垫片 → IIFE）"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
from pathlib import Path

from ...process import child_env
from ..registry import FXLAYER, NODE_ROOT, PKG_ROOT, TSX_ROOT


def _project_root(repo_root: Path) -> Path:
    return PKG_ROOT / 'node'   # node 工具链（package.json + esbuild/react）随 vk 包走


def _esbuild(repo_root: Path) -> Path:
    p = _project_root(repo_root) / 'node_modules' / '.bin' / 'esbuild'
    if not p.exists():
        raise FileNotFoundError(
            f'找不到特效打包工具 esbuild：{p} → 这是安装问题：按 README 的「安装」一节装好依赖，'
            f'或 npm --prefix <videokit 包根>/node ci')
    return p


def _source_closure(repo_root: Path, job_fx: list[dict] | None = None) -> list[Path]:
    """bundle 输入闭包（哈希用）：fxlayer/ 全量 + 原版组件 src/ 全量 tsx/ts + 两份 package.json"""
    pr = _project_root(repo_root)
    out: list[Path] = []
    for d in (FXLAYER, TSX_ROOT):   # vk 包 fx_src/（源码真源）
        for pat in ('*.tsx', '*.ts'):
            out += sorted(d.rglob(pat))
    out += [pr / 'package.json', pr / 'node_modules' / 'react' / 'package.json']
    for j in job_fx or []:
        p = Path(j['module'])
        if p.exists():
            out.append(p)
    return out


def _closure_hash(files: list[Path]) -> str:
    h = hashlib.sha256()
    for p in sorted(files, key=str):
        if not p.exists():
            continue
        h.update(p.relative_to(p.anchor).as_posix().encode())
        h.update(p.read_bytes())
    return h.hexdigest()[:16]


def gen_jobfx_entry(work: str | Path, job_fx: list[dict] | None) -> Path:
    """生成 work/vk_jobfx_entry.tsx（vk-entry 经 --alias:vk-job-fx import）"""
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    p = work / 'vk_jobfx_entry.tsx'
    job_fx = job_fx or []
    lines = [
        '// videokit 自动生成（工单级自定义特效入口），勿手改；真源 = 画布文件同目录的 .jsx/.tsx',
    ]
    for i, j in enumerate(job_fx):
        lines.append(f'import * as M{i} from {json.dumps(str(Path(j["module"]).resolve()))};')
    lines.append('export const JOB_FX: Record<string, any> = {')
    for i, j in enumerate(job_fx):
        lines.append(f'  [{json.dumps(j["kind"])}]: M{i}.{j["export"]},')
    lines.append('};')
    lines.append('export const JOB_FX_COUNT = ' + str(len(job_fx)) + ';')
    if job_fx:
        lines.append('// ' + ' | '.join(f'{j["kind"]}←{Path(j["module"]).name}::{j["export"]}'
                                        for j in job_fx))
    p.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return p


def build_fx_bundle(repo_root: str | Path, work: str | Path, *,
                    job_fx: list[dict] | None = None, log=print) -> Path:
    """构建（或复用缓存）TSX bundle"""
    repo_root = Path(repo_root).resolve()
    work = Path(work).resolve()
    work.mkdir(parents=True, exist_ok=True)
    pr = _project_root(repo_root)
    entry = FXLAYER / 'vk-entry.tsx'
    out = work / 'fx_bundle.js'
    stamp = work / 'fx_bundle.hash'

    job_entry = gen_jobfx_entry(work, job_fx)
    files = _source_closure(repo_root, job_fx) + [job_entry]
    digest = _closure_hash(files)
    if out.exists() and stamp.exists() and stamp.read_text().strip() == digest:
        return out
    log(f'[fx] 打包特效组件（{len(files)} 个源文件，'
        f'含工单自定义特效 {len(job_fx or [])} 个）…')
    cmd = [
        str(_esbuild(repo_root)), str(entry),
        '--bundle', '--format=iife',
        f'--alias:vk-fx={FXLAYER / "shim.tsx"}',
        f'--alias:vk-job-fx={job_entry}',
        '--loader:.tsx=tsx', '--loader:.ts=ts', '--loader:.json=json',
        '--loader:.jsx=jsx',
        '--jsx=transform',
        '--define:process.env.NODE_ENV="production"',
        '--target=chrome110', '--minify',
        f'--outfile={out}',
    ]
    r = subprocess.run(cmd, cwd=pr, capture_output=True, timeout=180,
                       env=child_env({**os.environ,
                                      'NODE_PATH': str(pr / 'node_modules')}))
    if r.returncode != 0:
        raise RuntimeError(f'特效组件代码打包失败（esbuild 退出码 {r.returncode}），多半是工单自定义特效的代码有语法错误'
                           f' → 按下面报错里的文件和行号修改：\n{_log_text(r.stderr)[-3000:]}')
    stamp.write_text(digest)
    log(f'[fx] 特效组件打包完成（{out.stat().st_size // 1024} KB）')
    return out


def _log_text(raw: bytes | None) -> str:
    """esbuild 的进度/报错行含相对路径，路径里有中文时它按字节截断，会出现半个汉字；
    严格 UTF-8 解码会抛 UnicodeDecodeError，把「打包成功」误判成失败。"""
    return (raw or b'').decode('utf-8', 'replace')


def fxlayer_path(repo_root: str | Path) -> Path:
    return FXLAYER   #：fxlayer 已迁入 vk 包（绝对路径）；repo_root 保留兼容签名


__all__ = ['build_fx_bundle', 'fxlayer_path']
