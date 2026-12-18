#!/usr/bin/env python3
"""复现一条样本：生成素材 → 落回画布要的路径 → 渲页面 → 渲成片。

用法（在仓库根目录跑）：
    python3 admuse-video/samples/tools/reproduce.py <样本号或画布路径> [--out 工作目录] [--wait 900] [--dry-run]

它会：
  1. 把样本目录整份拷到工作目录（不动仓库里的样本，页面源码改坏了也不影响）；
  2. vk submit + vk collect 生成画布要的图片和镜头；
  3. 画布里有 CONFORMED / PAGE_MEDIA 时，跑 prepare_sample.py 把结果落回画布要的路径；
  4. code/<页>/index.html 逐个渲成 assets/code/<页>.mp4（页面型样本的中间产物）；
  5. vk render 出成片，打印成片绝对路径、时长、分辨率。

改内容就在工作目录里改：改页面源码 code/<页>/index.html，或改画布里的 prompt / 文案 / 花字，
再跑同一条命令即可（已生成的素材会复用，改过的才重抽）。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]        # 仓库根
SAMPLES = Path(__file__).resolve().parents[1]
CANVAS = SAMPLES / 'canvas'


def vk_bin() -> list[str]:
    env = os.environ.get('VK_BIN')
    if env:
        cand = Path(env)
        return [str(cand if cand.is_absolute() else (ROOT / cand))]
    local = ROOT / 'scripts' / 'vk'
    if local.exists():
        return [str(local)]
    found = shutil.which('vk')
    if found:
        return [found]
    return [sys.executable, '-m', 'videokit']


def run(cmd: list[str], cwd: Path, dry: bool, *, capture: bool = False) -> str:
    line = ' '.join(str(c) for c in cmd)
    if dry:
        print(f'  [dry] {line}')
        return ''
    if not capture:
        print(f'  $ {line}', flush=True)
        subprocess.run(cmd, cwd=cwd, check=False)
        return ''
    proc = subprocess.run(cmd, cwd=cwd, check=False, text=True, capture_output=True)
    sys.stdout.write(proc.stdout)
    if proc.returncode:
        sys.stderr.write(proc.stderr)
    return proc.stdout


def resolve(sample: str) -> tuple[str, Path]:
    """样本号或画布路径 → (样本号, 画布所在目录)。"""
    p = Path(sample)
    if p.suffix == '.py' and p.exists():
        return p.parent.name, p.parent.resolve()
    sid = p.name
    d = CANVAS / sid
    if not d.is_dir():
        raise SystemExit(f'找不到样本：{sid}（看 admuse-video/samples/canvas/ 下的目录名）')
    return sid, d.resolve()


def needs_layout(canvas: Path) -> bool:
    text = canvas.read_text(encoding='utf-8')
    return bool(re.search(r'^(CONFORMED|PAGE_MEDIA)\s*=\s*\{', text, re.M))


def page_dirs(work: Path) -> list[Path]:
    return sorted(p.parent for p in work.glob('code/*/index.html'))


def probe(video: Path) -> str:
    ffprobe = shutil.which('ffprobe')
    if not ffprobe or not video.exists():
        return ''
    dur = subprocess.run([ffprobe, '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(video)],
                         text=True, capture_output=True).stdout.strip()
    size = subprocess.run([ffprobe, '-v', 'error', '-select_streams', 'v',
                           '-show_entries', 'stream=width,height', '-of', 'csv=p=0:s=x', str(video)],
                          text=True, capture_output=True).stdout.strip()
    if dur and size:
        return f'{float(dur):.1f} 秒 / {size}'
    return ''


def find_output(work: Path, sid: str) -> Path | None:
    runs = sorted(work.glob(f'.vk/{sid}/runs/*/{sid}.mp4'), key=lambda p: p.stat().st_mtime)
    return runs[-1] if runs else None


def main() -> int:
    ap = argparse.ArgumentParser(description='复现一条样本并出成片')
    ap.add_argument('sample', help='样本号（如 vk-261204-0114-5a0e）或画布 .py 路径')
    ap.add_argument('--out', default='', help='工作目录，默认 .vk-runs/<样本号>')
    ap.add_argument('--wait', type=int, default=900, help='等生成的最长秒数，默认 900')
    ap.add_argument('--dry-run', action='store_true', help='只打印步骤，不真的跑')
    ap.add_argument('--refresh', action='store_true', help='素材全重抽（默认只补缺的和改过的）')
    args = ap.parse_args()

    sid, src = resolve(args.sample)
    work = Path(args.out).resolve() if args.out else (ROOT / '.vk-runs' / sid)
    canvas = work / f'{sid}.py'
    vk = vk_bin()

    print(f'样本 {sid}\n  源码 {src}\n  工作目录 {work}')
    if not args.dry_run:
        work.mkdir(parents=True, exist_ok=True)
        for item in src.iterdir():
            dst = work / item.name
            if item.is_dir():
                shutil.copytree(item, dst, dirs_exist_ok=True)
            else:
                shutil.copy2(item, dst)
    else:
        work.mkdir(parents=True, exist_ok=True)
        for item in src.iterdir():
            dst = work / item.name
            if item.is_dir():
                shutil.copytree(item, dst, dirs_exist_ok=True)
            else:
                shutil.copy2(item, dst)

    pages = page_dirs(work)

    def render_pages(tag: str) -> None:
        if not pages:
            return
        print(f'[页面 {tag}] 渲 {len(pages)} 个页面')
        for page in pages:
            out = work / 'assets' / 'code' / f'{page.name}.mp4'
            out.parent.mkdir(parents=True, exist_ok=True)
            run(vk + ['render', str(page / 'index.html'), '-o', str(out)] + (['--skip-guards'] if False else []),
                work, args.dry_run)

    print('[1/5] 先渲页面（画布要的中间片，缺就现渲）')
    render_pages('初次')

    print('[2/5] 生成素材')
    subs = ['--shots', 'all', '--force'] if args.refresh else []
    run(vk + ['submit', str(canvas)] + subs, work, args.dry_run)
    run(vk + ['collect', str(canvas), '--wait', str(args.wait)], work, args.dry_run)

    print('[3/5] 把结果落回画布要的路径')
    if needs_layout(canvas) or args.dry_run:
        run([sys.executable, str(SAMPLES / 'tools' / 'prepare_sample.py'), str(canvas)], work, args.dry_run)
    else:
        print('  画布没有 CONFORMED / PAGE_MEDIA，跳过')

    print('[4/5] 再渲一遍页面（页面要用到刚生成的底片/人像/商品图）')
    if pages:
        render_pages('重渲')
    else:
        print('  这条没有页面')

    print('[5/5] 渲成片')
    run(vk + ['render', str(canvas)], work, args.dry_run)

    if args.dry_run:
        print('\n[dry] 结束。真的跑就去掉 --dry-run')
        return 0
    video = find_output(work, sid)
    if not video:
        print('\n没找到成片，看上面的报错改完再跑一次。')
        return 1
    info = probe(video)
    print(f'\n成片：{video}')
    if info:
        print(f'      {info}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
