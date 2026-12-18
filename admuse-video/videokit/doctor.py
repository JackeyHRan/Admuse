"""videokit.doctor —— 环境自检"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from .process import child_env

from .cli import _repo_root
REPO_ROOT = _repo_root()


@dataclass
class Check:
    name: str
    ok: bool
    detail: str = ''
    fix: str = ''
    fatal: bool = True          # False = 缺了只影响部分功能
    optional: bool = False     # 当前通道之外的配置状态


def _run(cmd: list[str], timeout: float = 20.0) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                           errors='replace', env=child_env())
        return r.returncode, (r.stdout or '') + (r.stderr or '')
    except FileNotFoundError:
        return 127, 'not found'
    except subprocess.TimeoutExpired:
        return 124, 'timeout'


# ── 渲染链 ────────────────────────────────────────────────────────────
def check_ffmpeg() -> Check:
    code, out = _run(['ffmpeg', '-version'])
    if code != 0:
        return Check('ffmpeg', False, 'ffmpeg 不可用',
                     fix='apt install ffmpeg（或把静态包放进 PATH）')
    m = re.search(r'ffmpeg version (\S+)', out)
    ver = m.group(1) if m else '?'
    major = 0
    mm = re.match(r'(\d+)', ver)
    if mm:
        major = int(mm.group(1))
    note = f'{ver}'
    if major and major < 5:
        note += '（<5：用 -vsync cfr，没有 -fps_mode；video.py 已按此写）'
    return Check('ffmpeg', True, note)


def check_encoders() -> Check:
    code, out = _run(['ffmpeg', '-hide_banner', '-encoders'])
    if code != 0:
        return Check('编码器', False, '查不到编码器列表', fix='先修 ffmpeg')
    need = ['libx264', 'aac']
    miss = [n for n in need if n not in out]
    if miss:
        return Check('编码器', False, f'缺 {miss}',
                     fix='换带 libx264/aac 的 ffmpeg 构建（成片编码必需）')
    return Check('编码器', True, 'libx264 + aac')


def check_filters() -> Check:
    """音画自检用到的滤镜（缺了只降级，不致命）。"""
    code, out = _run(['ffmpeg', '-hide_banner', '-filters'])
    if code != 0:
        return Check('滤镜', False, '查不到滤镜列表', fix='先修 ffmpeg', fatal=False)
    want = {'loudnorm': '成片响度归一', 'atempo': 'TTS 变速',
            'alimiter': '人声限幅', 'signalstats': '出片黑屏探测'}
    miss = {k: v for k, v in want.items() if k not in out}
    if miss:
        return Check('滤镜', False,
                     '缺 ' + '、'.join(f'{k}({v})' for k, v in miss.items()),
                     fix='这些缺了会跳过对应检查/处理；换完整 ffmpeg 构建可恢复',
                     fatal=False)
    return Check('滤镜', True, 'loudnorm/atempo/alimiter/signalstats 齐')


def check_chrome() -> Check:
    from .render.chrome import find_chrome
    try:
        exe = find_chrome()
    except Exception as e:                                # noqa: BLE001
        return Check('chrome', False, str(e),
                     fix='装 chrome-headless-shell，或设 VK_CHROME=/path/to/shell')
    code, out = _run([str(exe), '--version'])
    if code != 0:
        return Check('chrome', False, f'{exe} 起不来：{out.strip()[:120]}',
                     fix='多半是缺系统库（libnss3/libatk/libgbm 等）：'
                         'ldd 一下看缺哪个；表现会是 CDP 连接超时')
    return Check('chrome', True, out.strip().splitlines()[0] if out.strip() else str(exe))


def check_chrome_render() -> Check:
    """真渲一帧带中文的页面 —— 版本号查不出缺库，也查不出字体"""
    import base64
    import tempfile
    html = """<!doctype html><meta charset="utf-8">
<body style="margin:0;background:#123">
<div id="vk-stage" style="color:#fff;font-size:28px">中文渲染自检 OK</div>
<script>window.TOTAL_FRAMES=1;window.seek=function(f){};</script>
</body>"""
    try:
        from .render.chrome import ChromeTab
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / 'probe.html'
            f.write_text(html, encoding='utf-8')
            with ChromeTab(200, 80) as t:
                t.open(f, timeout=40)
                out = Path(d) / 'probe.png'
                t.shoot(0, out)
                n = out.stat().st_size if out.exists() else 0
        if n < 200:
            return Check('chrome 截图', False, f'截出来只有 {n} 字节',
                         fix='渲染进程起来了但画不出东西：查 --disable-gpu 与 /dev/shm 大小')
        return Check('chrome 截图', True, f'{n} 字节 PNG（含中文字形）')
    except Exception as e:                                # noqa: BLE001
        return Check('chrome 截图', False, f'{type(e).__name__}: {e}',
                     fix='CDP 连不上多半是缺系统库（ldd 看 libnss3/libgbm）'
                         '或 /dev/shm 太小（--disable-dev-shm-usage）')


def check_fonts() -> Check:
    from .fonts import DEFAULT_FONT, REQUIRED_FONTS, font_files
    available = font_files(REPO_ROOT)
    missing = [name for name in REQUIRED_FONTS if name not in available]
    target = REPO_ROOT / 'runtime/fonts'
    if missing:
        return Check('中文字体', False,
                     f'缺少 {len(missing)}/{len(REQUIRED_FONTS)} 个渲染必需字体：{", ".join(missing)}',
                     fix=f'运行 vk fonts install（从 COS 下载约 79 MB 到 {target}；'
                         '离线可用 --source 指定已备好的字体目录）。')
    optional = len([name for name in available if name not in REQUIRED_FONTS])
    extra = f'；另有 {optional} 款可选字体' if optional else ''
    return Check('中文字体', True,
                 f'{len(REQUIRED_FONTS)} 个渲染必需字体齐全（{available[DEFAULT_FONT].parent}）{extra}')


def check_ocr() -> Check:
    try:
        from rapidocr_onnxruntime import RapidOCR
        return Check('内嵌字幕 OCR', True, 'RapidOCR / ONNX Runtime 可用')
    except ImportError as error:
        return Check('内嵌字幕 OCR', False, str(error), fatal=False,
                     fix="pip install rapidocr_onnxruntime onnxruntime（或重新 pip install admuse-video-agent）")


def check_node_tools() -> Check:
    from .fx.tsx import build_fx_bundle
    import tempfile
    if not shutil.which('node'):
        return Check('特效构建', False, 'Node.js 不在 PATH', fix='安装 Node.js ≥18 与 npm')
    try:
        with tempfile.TemporaryDirectory(prefix='vk-doctor-fx-') as folder:
            build_fx_bundle(REPO_ROOT, folder, log=lambda *_: None)
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        return Check('特效构建', False, str(error),
                     fix='npm --prefix <videokit 包根>/node ci；检查 esbuild 与 react 是否安装完整')
    return Check('特效构建', True, 'esbuild + React 实际打包通过')


# ── 生成链（只看配置，不发任何请求、不计费）─────────────────────────────
def check_providers() -> list[Check]:
    """每条生成链路的密钥是否就绪；缺了就说清楚设哪个环境变量、去哪里开通。"""
    from .providers import byo, config
    try:
        mode = config.mode()
        adapter = byo.selected()
        rows = config.summary()
    except config.ProviderConfigError as exc:
        return [Check('当前生成通道', False, str(exc), fatal=False)]
    channel = 'tokenhub' if mode == 'tokenhub' else (
        adapter.CHANNEL['name'] if adapter else 'seedance')
    row = rows[channel]
    label = mode if mode == channel else f'{mode}/{channel}'
    ready = row['configured']
    detail = f'{label} 已配置' if ready else f'{label} 缺 {", ".join(row["missing"])}'
    out = [Check('当前生成通道', ready, detail, fix=row['hint'], fatal=False)]
    for name, entry in rows.items():
        if name == channel:
            continue
        detail = f'{entry["label"]} 已配置' if entry['configured'] else (
            f'{entry["label"]} 未配置（缺 {", ".join(entry["missing"])}）')
        out.append(Check(f'可选供应商 {name}', entry['configured'], detail, fatal=False, optional=True))
    return out


# ── 资产 ──────────────────────────────────────────────────────────────
def check_assets() -> Check:
    import sqlite3
    from contextlib import closing
    from .lookup import connect_bgm
    try:
        with closing(connect_bgm(REPO_ROOT)) as bgm:
            count = bgm.execute('SELECT COUNT(*) FROM bgm_files').fetchone()[0]
    except (OSError, sqlite3.Error) as error:
        return Check('素材库', False, f'BGM 库读取失败：{error}', fatal=False)
    if not (REPO_ROOT / 'assets/sfx-library').is_dir():
        return Check('素材库', False, f'BGM {count} 首；可选音效库未配置',
                     fix='需要内置音效检索时配置音效库，也可使用本单音效文件', fatal=False)
    return Check('素材库', True, f'BGM {count} 首；音效库已配置', fatal=False)


def check_fx_sources() -> Check:
    """注册表与组件一一对应：TSX 特效的源文件都在。"""
    from .fx.registry import REGISTRY, check_tsx_assets
    no_tsx = sorted(k for k, sp in REGISTRY.items() if not sp.tsx)
    if no_tsx:
        return Check('特效源码', False, f'{no_tsx} 没登记 tsx 组件',
                     fix='补 tsx= 登记或删注册')
    errs = check_tsx_assets(REPO_ROOT)
    if errs:
        return Check('特效源码', False, f'{len(REGISTRY)} 种；问题：{errs[:3]}',
                     fix='补 TSX 源文件或修正 registry tsx= 路径')
    return Check('特效源码', True, f'{len(REGISTRY)} 种 / TSX 全在')


def check_py() -> Check:
    v = sys.version_info
    ok = (v.major, v.minor) >= (3, 10)          # 需要 X | Y 类型语法
    return Check('Python', ok, f'{v.major}.{v.minor}.{v.micro}',
                 fix='' if ok else '需要 ≥3.10（类型标注用了 X | Y）')


def check_numpy() -> Check:
    try:
        import numpy
        return Check('numpy', True, numpy.__version__)
    except ImportError:
        return Check('numpy', False, '没装',
                     fix='pip install numpy（音频重建/峰值对位必需）')


CHECKS: list[tuple[str, Callable[[], Check]]] = [
    ('py', check_py),
    ('numpy', check_numpy),
    ('ffmpeg', check_ffmpeg),
    ('encoders', check_encoders),
    ('filters', check_filters),
    ('chrome', check_chrome),
    ('chrome_render', check_chrome_render),
    ('fonts', check_fonts),
    ('ocr', check_ocr),
    ('fx', check_fx_sources),
    ('node_tools', check_node_tools),
    ('assets', check_assets),
]


def run_doctor(*, verbose: bool = False, check_backends: bool = True,
               log: Callable = print) -> int:
    results: list[Check] = []
    for key, fn in CHECKS:
        try:
            results.append(fn())
        except Exception as e:                            # noqa: BLE001
            # doctor 自己崩掉最糟：本来是来查环境的
            results.append(Check(getattr(fn, '__name__', '?'), False,
                                 f'检查本身出错 {type(e).__name__}: {e}', fatal=False))
    if check_backends:
        results.extend(check_providers())

    bad_fatal = [c for c in results if not c.ok and c.fatal]
    bad_soft = [c for c in results if not c.ok and not c.fatal and not c.optional]
    for c in results:
        mark = 'OK  ' if c.ok else ('INFO' if c.optional else 'FAIL' if c.fatal else 'WARN')
        log(f'  [{mark}] {c.name:<14} {c.detail}')
        if not c.ok and c.fix:
            log(f'           修法：{c.fix}')
    n = len(results)
    if bad_fatal:
        log(f'\n不能出片：{len(bad_fatal)} 项必需依赖缺失'
            f'（{", ".join(c.name for c in bad_fatal)}）')
        return 1
    if bad_soft:
        log(f'\n可以出片，但 {len(bad_soft)} 项能力受限'
            f'（{", ".join(c.name for c in bad_soft)}）；共 {n} 项检查')
        return 0
    log(f'\n全部就绪（{n} 项检查）')
    return 0


__all__ = ['run_doctor', 'Check', 'CHECKS']
