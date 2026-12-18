"""videokit.render.face —— PiP 活体小窗的人脸定位（复用 face-detect skill）"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from ..process import child_env

# 兜底矩形（中近景口播的典型构图：人脸居中略偏上）。检测失败时用。
DEFAULT_FACE = (384.0, 430.0, 300.0, 400.0)

# 可选的人脸定位脚本（不随包发布）：VK_FACE_LOCATE 指向一个 face_locate.py；
# 没有就用兜底矩形，PiP 小窗照常渲染。
import os as _os
_FACE_LOCATE = Path(_os.environ.get('VK_FACE_LOCATE') or '/nonexistent/face_locate.py')


def _load_cache(work: Path) -> dict:
    p = work / 'face_cache.json'
    if p.exists():
        try:
            return json.loads(p.read_text())
        except Exception:
            return {}
    return {}


def _save_cache(work: Path, cache: dict) -> None:
    try:
        (work / 'face_cache.json').write_text(json.dumps(cache, ensure_ascii=False, indent=0))
    except Exception:
        pass  # 缓存写失败不影响渲染


def face_rect(video: str | Path, t: float, work: Path, *, log=print) -> tuple[float, float, float, float] | None:
    """返回 (cx, cy, w, h)（video 像素坐标）；检测不可用/无脸 → None（调用方定兜底：
   起不再强制 DEFAULT_FACE——pip 自动几何用「无检出=该段不跟」口径，
    兜底矩形会把窗框到没人脸上）。"""
    cache = _load_cache(work)
    key = f'{Path(video).name}@{round(float(t), 2)}'
    if key in cache:
        hit = cache[key]
        return (hit['cx'], hit['cy'], hit['w'], hit['h']) if hit else None
    rect = None
    try:
        r = subprocess.run(
            [sys.executable, str(_FACE_LOCATE), str(video), f'{float(t):.3f}'],
            capture_output=True, text=True, errors='replace', timeout=180, env=child_env(),
        )
        if r.returncode == 0:
            # stdout 末行是 JSON（前面可能有 onnxruntime 的 UserWarning 行）
            line = [ln for ln in r.stdout.strip().splitlines() if ln.strip().startswith('[')]
            if line:
                out = json.loads(line[-1])
                face = out[0].get('face') if out else None
                if face and face.get('score', 0) >= 0.5:
                    rect = (face['cx'], face['cy'], face['w'], face['h'])
    except Exception as e:  # 依赖缺失/超时 —— 降级，不致命
        log(f'[face] 人脸检测不可用（{type(e).__name__}），画中画不跟随人脸')
    if rect:  # miss 不缓存 —— 换时间点重试可能检出（缓存只存命中）
        cache[key] = {'cx': rect[0], 'cy': rect[1], 'w': rect[2], 'h': rect[3]}
        _save_cache(work, cache)
    _save_cache(work, cache)
    if rect:
        log(f'[face] {Path(video).name} 第 {float(t):.2f} 秒检测到人脸：中心 ({rect[0]:.0f}, {rect[1]:.0f})，'
            f'大小 {rect[2]:.0f}×{rect[3]:.0f}')
    else:
        log(f'[face] {Path(video).name} 第 {float(t):.2f} 秒没检测到人脸')
    return rect


__all__ = ['face_rect', 'DEFAULT_FACE']
