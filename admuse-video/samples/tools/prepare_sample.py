#!/usr/bin/env python3
"""把生成结果落回样本要用的文件路径（替代内部 rea 的 conform 步骤）。

样本=模板：提示词写在画布（镜头 `cuts`/`action`、`ImageSpec.prompt`）里，用户跑
`vk submit` → `vk collect --wait` 之后，用本工具把 `.vk/<画布>/vault/` 里的生成结果
落到画布和页面真正读取的路径上：

1. **conform**：画布里 `CONFORMED = {'S01': 240}` 声明的镜头，把生成 take 按
   「帧数 / 项目 fps、项目宽高」重采样到 `assets/conformed/<镜号>.mp4`
   （内部 rea 流水线原本由 `execution.py conform` 产出这一步）。
2. **页面媒体**：画布里 `PAGE_MEDIA = {'code/C01/bg.mp4': 'S01'}` 声明的槽位
   （值也可以写成镜头号列表 `['S01','S02']`，按顺序拼成一条长底片），
   把对应镜头（或图片）的生成结果拷到页面读取的相对路径；视频按页面的
   `window.DEMO` 尺寸/时长规范，页面 `<video muted>` 统一去掉音轨。
3. **页面专用底片**：画布里 `PAGE_CLIPS = {'code/P1/model_a.mp4': {...}}` 声明的、
   只有页面内部要用、不进成片时间线的视频，按提示词现场生成（`vk raw video`），
   缓存在 `assets/page_clips/`，再按页面 `window.DEMO` 规范落盘。

用法（仓库根运行，和 vk 同一个工作区）：

    vk submit admuse-video/samples/canvas/<id>/<id>.py
    vk collect --wait admuse-video/samples/canvas/<id>/<id>.py
    python3 admuse-video/samples/tools/prepare_sample.py admuse-video/samples/canvas/<id>/<id>.py
    vk render submit admuse-video/samples/canvas/<id>/<id>.py -o <out.mp4>

只读生成结果、只写样本目录内被 git 忽略的路径（`assets/`、`code/**/*.mp4`）。
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

VIDEO_SUFFIXES = ('.mp4', '.mov', '.webm', '.mkv')
IMAGE_SUFFIXES = ('.png', '.jpg', '.jpeg', '.webp')


# ---------------------------------------------------------------- 载入画布

def load_canvas(path: Path):
    """按路径执行画布模块，返回 (PROJECT, 模块全局)。"""
    spec = importlib.util.spec_from_file_location(f'_sample_{path.stem}', path)
    if spec is None or spec.loader is None:
        raise SystemExit(f'无法读取画布：{path}')
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    project = getattr(mod, 'PROJECT', None)
    if project is None:
        raise SystemExit(f'画布里没有 PROJECT：{path}')
    return project, mod


def vault_root(canvas: Path) -> Path:
    return canvas.parent / '.vk' / canvas.stem / 'vault'


def active_take(slot: str, kind: str, canvas: Path) -> Path | None:
    """取某个槽位当前激活的生成结果（vk 的 slot.json 里记着 active tid）。"""
    folder = vault_root(canvas) / ('images' if kind == 'image' else 'shots') / slot
    slot_json = folder / 'slot.json'
    if not slot_json.exists():
        return None
    data = json.loads(slot_json.read_text(encoding='utf-8'))
    active = data.get('active')
    for take in data.get('takes') or []:
        if take.get('tid') == active:
            f = Path(take.get('file') or '')
            return f if f.exists() else None
    return None


# ---------------------------------------------------------------- 媒体处理

def run(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        tail = (proc.stderr or '').strip().splitlines()[-3:]
        raise SystemExit(f'命令失败：{" ".join(cmd[:3])} …\n' + '\n'.join(tail))


def probe(path: Path) -> dict:
    proc = subprocess.run(
        ['ffprobe', '-v', 'error', '-select_streams', 'v:0',
         '-show_entries', 'stream=width,height:format=duration', '-of', 'json', str(path)],
        capture_output=True, text=True)
    info = json.loads(proc.stdout or '{}')
    stream = (info.get('streams') or [{}])[0]
    return {'width': stream.get('width') or 0, 'height': stream.get('height') or 0,
            'duration': float((info.get('format') or {}).get('duration') or 0)}


def join_videos(parts: list[Path], dst: Path) -> None:
    """按顺序把多段镜头拼成一条（页面底片要覆盖整条时间线时用）。"""
    listing = dst.with_suffix('.txt')
    listing.write_text(''.join(f"file '{p.as_posix()}'\n" for p in parts), encoding='utf-8')
    run(['ffmpeg', '-v', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', str(listing),
         '-c', 'copy', str(dst)])


def fit_video(src: Path, dst: Path, width: int, height: int, fps: float,
              seconds: float | None, *, keep_audio: bool) -> None:
    """把生成结果规范到目标尺寸/时长。"""
    dst.parent.mkdir(parents=True, exist_ok=True)
    vf = (f'scale={width}:{height}:force_original_aspect_ratio=decrease,'
          f'pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1')
    cmd = ['ffmpeg', '-v', 'error', '-y', '-i', str(src)]
    if seconds:
        cmd += ['-t', f'{seconds:.3f}']
    cmd += ['-vf', vf, '-r', f'{fps:g}', '-c:v', 'libx264', '-preset', 'medium', '-crf', '18']
    cmd += ['-c:a', 'aac', '-b:a', '128k'] if keep_audio else ['-an']
    cmd += [str(dst)]
    run(cmd)


def copy_image(src: Path, dst: Path, width: int = 0, height: int = 0) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not width or not height:
        shutil.copy2(src, dst)
        return
    run(['ffmpeg', '-v', 'error', '-y', '-i', str(src), '-vf',
         f'scale={width}:{height}:force_original_aspect_ratio=decrease,'
         f'pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1',
         '-frames:v', '1', str(dst)])


def page_demo(page_dir: Path) -> dict:
    """读页面自己声明的 window.DEMO（尺寸/帧率/时长）。"""
    demo = {}
    for f in sorted(page_dir.glob('*.html')) + sorted(page_dir.glob('*.js')):
        text = f.read_text(encoding='utf-8', errors='replace')
        m = re.search(r'window\.DEMO\s*=\s*\{([^}]*)\}', text)
        if not m:
            continue
        body = m.group(1)
        for key in ('width', 'height', 'fps', 'duration'):
            km = re.search(rf'{key}\s*:\s*([0-9.]+)', body)
            if km:
                demo[key] = float(km.group(1))
        if demo:
            break
    return demo


def sync_fonts(sample_dir: Path, dry_run: bool = False) -> list[str]:
    """页面里 @font-face 引用的字体，从仓库字体目录（runtime/fonts、admuse-video/fonts）补齐到引用路径。"""
    done = []
    pat = re.compile(r"""url\(\s*['"]?([^'")]+\.(?:ttf|otf|woff2?))""")
    font_dirs = []
    for base in [sample_dir, *sample_dir.parents]:
        font_dirs += [base / 'runtime' / 'fonts', base / 'videokit' / 'fonts']
        if (base / 'videokit' / 'samples').is_dir():
            break
    # 工作目录可能不在仓库里（拷到 /tmp 或别的盘），字体再从工具自身位置找一遍
    repo = Path(__file__).resolve().parents[3]
    font_dirs += [repo / 'runtime' / 'fonts', repo / 'videokit' / 'fonts']
    font_dirs = [d for i, d in enumerate(font_dirs) if d.is_dir() and d not in font_dirs[:i]]
    for page in [p for p in sample_dir.rglob('*') if p.suffix in ('.html', '.css', '.js')
                 and '.vk/' not in p.as_posix()]:
        text = page.read_text(encoding='utf-8', errors='replace')
        for ref in pat.findall(text):
            if ref.startswith(('http://', 'https://', 'data:')):
                continue
            target = (page.parent / ref).resolve()
            if target.exists():
                continue
            name = Path(ref).name
            for folder in font_dirs:
                cand = folder / name
                if cand.exists():
                    done.append(f'{target.relative_to(sample_dir)} ← {cand.name}')
                    if not dry_run:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(cand, target)
                    break
    return done



# ---------------------------------------------------------------- 页面专用底片

def vk_bin() -> str:
    """优先用工作区里的 scripts/vk，其次用 PATH 上的 vk。"""
    here = Path(__file__).resolve()
    for parent in here.parents:
        cand = parent / 'scripts' / 'vk'
        if cand.exists():
            return str(cand)
    return 'vk'


def make_clip(rel: str, spec: dict, cache_dir: Path, *, dry_run: bool, refresh: bool) -> Path:
    """按提示词生成一段页面专用底片，缓存在 cache_dir 下（同一槽位复用）。"""
    prompt = spec.get('prompt') if isinstance(spec, dict) else str(spec)
    if not prompt:
        raise SystemExit(f'PAGE_CLIPS[{rel!r}] 缺 prompt')
    seconds = float((spec or {}).get('seconds') or 5.0)
    aspect = (spec or {}).get('aspect') or '16:9'
    slug = re.sub(r'[^0-9A-Za-z]+', '-', Path(rel).with_suffix('').as_posix()).strip('-')
    out = cache_dir / f'{slug}.mp4'
    if out.exists() and not refresh:
        return out
    if dry_run:
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    run([vk_bin(), 'raw', 'video', '--prompt', prompt, '--seconds', f'{seconds:g}',
         '--aspect', aspect, '-o', str(out)])
    return out


# ---------------------------------------------------------------- 主流程

def main() -> int:
    ap = argparse.ArgumentParser(description='把生成结果落回样本要用的文件路径')
    ap.add_argument('canvas', help='样本画布 .py 路径')
    ap.add_argument('--dry-run', action='store_true', help='只打印计划，不写文件')
    ap.add_argument('--refresh-clips', action='store_true',
                    help='页面专用底片不用缓存，重新生成一版')
    args = ap.parse_args()

    canvas = Path(args.canvas).resolve()
    sample_dir = canvas.parent
    project, mod = load_canvas(canvas)
    conformed = dict(getattr(mod, 'CONFORMED', {}) or {})
    page_media = dict(getattr(mod, 'PAGE_MEDIA', {}) or {})
    page_clips = dict(getattr(mod, 'PAGE_CLIPS', {}) or {})
    fps = float(getattr(project.render, 'fps', 24) or 24)
    width = int(getattr(project.render, 'width', 0) or 0)
    height = int(getattr(project.render, 'height', 0) or 0)
    shots = {s.id: s for s in project.shots}
    images = {i.name: i for i in (project.images or ())}

    done, skipped = [], []

    # 0. 页面字体：HTML 里 @font-face 引用的字体，从仓库字体目录补齐
    for line in sync_fonts(sample_dir, dry_run=args.dry_run):
        done.append(line)

    # 1. conform：镜头 take → assets/conformed/<SID>.mp4
    for sid, frames in conformed.items():
        shot = shots.get(sid)
        if shot is None:
            skipped.append(f'{sid}: 画布里没有这个镜头')
            continue
        target_rel = shot.source or f'assets/conformed/{sid}.mp4'
        target = (sample_dir / target_rel).resolve()
        if not str(target_rel).replace('\\', '/').startswith(('assets/', 'conformed/')):
            # source 指向页面产物之类的，不属于 conform 目标
            skipped.append(f'{sid}: source={target_rel} 不是 conform 路径')
            continue
        take = active_take(sid, 'video', canvas)
        if take is None:
            skipped.append(f'{sid}: vault 里还没有生成结果（先 vk submit / vk collect）')
            continue
        seconds = round(float(frames) / fps, 3)
        keep_audio = (getattr(shot, 'voice', 'silent') or 'silent') != 'silent'
        if args.dry_run:
            done.append(f'{target_rel} ← {take.name}（{seconds}s / {width}x{height}）')
            continue
        fit_video(take, target, width or probe(take)['width'], height or probe(take)['height'],
                  fps, seconds, keep_audio=keep_audio)
        done.append(f'{target_rel} ← {take.name}（{seconds}s）')

    # 1.5 页面专用底片：PAGE_CLIPS 里声明的、不进成片时间线的视频，按提示词生成
    for rel, spec in page_clips.items():
        dst = (sample_dir / rel).resolve()
        demo_dir = dst.parent
        demo = page_demo(demo_dir)
        w, h = int(demo.get('width') or 0), int(demo.get('height') or 0)
        secs = demo.get('duration') or (spec or {}).get('seconds')
        fps_page = demo.get('fps') or fps
        if args.dry_run:
            done.append(f'{rel} ← 生成页面底片（页面 {w}x{h} / {secs}）')
            continue
        clip = make_clip(rel, spec, sample_dir / 'assets' / 'page_clips',
                         dry_run=args.dry_run, refresh=args.refresh_clips)
        fit_video(clip, dst, w or probe(clip)['width'], h or probe(clip)['height'],
                  fps_page, secs, keep_audio=False)
        done.append(f'{rel} ← 生成页面底片（{secs or "原长"}s）')

    # 2. 页面媒体：PAGE_MEDIA 里的槽位 → 页面读取的相对路径
    for rel, src in page_media.items():
        dst = (sample_dir / rel).resolve()
        if dst.suffix.lower() in VIDEO_SUFFIXES:
            seq = list(src) if isinstance(src, (list, tuple)) else [src]
            takes = [active_take(sid, 'video', canvas) if sid in shots else None for sid in seq]
            missing = [sid for sid, tk in zip(seq, takes) if tk is None]
            if missing:
                skipped.append(f'{rel}: 镜头 {"、".join(missing)} 还没有生成结果')
                continue
            take = takes[0]
            demo = page_demo(dst.parent)
            w, h = int(demo.get('width') or 0), int(demo.get('height') or 0)
            secs = demo.get('duration') or None
            fps_page = demo.get('fps') or fps
            if args.dry_run:
                done.append(f'{rel} ← 镜头 {src} 的 {take.name}（页面 {w}x{h} / {secs}）')
                continue
            source = take
            if len(takes) > 1:
                source = sample_dir / 'assets' / 'page_clips' / (Path(rel).stem + '-seq.mp4')
                if not args.dry_run:
                    source.parent.mkdir(parents=True, exist_ok=True)
                    join_videos(takes, source)
            fit_video(source, dst, w or probe(source)['width'], h or probe(source)['height'],
                      fps_page, secs, keep_audio=False)
            label = '、'.join(seq) if len(seq) > 1 else src
            done.append(f'{rel} ← 镜头 {label}（{secs or "原长"}s）')
        elif dst.suffix.lower() in IMAGE_SUFFIXES:
            take = active_take(src, 'image', canvas)
            if take is None:
                skipped.append(f'{rel}: 图片 {src} 还没有生成结果')
                continue
            if args.dry_run:
                done.append(f'{rel} ← 图片 {src} 的 {take.name}')
                continue
            copy_image(take, dst)
            done.append(f'{rel} ← 图片 {src}')
        else:
            skipped.append(f'{rel}: 不认识的后缀（只处理图/视频）')

    if not conformed and not page_media and not page_clips and not done:
        print('画布里没有 CONFORMED / PAGE_MEDIA 声明，无需落盘。')
        return 0

    for line in done:
        print(f'[ok]   {line}')
    for line in skipped:
        print(f'[skip] {line}')
    if not done:
        print('什么都没写：确认已经跑过 vk submit / vk collect --wait。')
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
