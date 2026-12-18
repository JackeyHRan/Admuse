"""videokit.render.scene —— 场景页装配（fx 源码 + 数据 → scene.html）"""
from __future__ import annotations

import json
import urllib.parse
from pathlib import Path

from ..fonts import DEFAULT_FONT, SCENE_STATIC_FONTS, font_file, font_files, resolve_font


_HTML_TSX = """<!doctype html>
<meta charset="utf-8">
<title>videokit scene · {job} · tsx</title>
<!--
  本文件由 videokit 自动装配（TSX 通道），请勿手改。
  特效真源 = vk 包 fx_src/src 原版组件（fx/registry.py tsx 字段登记），
  bundle 由 esbuild 打包（含 react + 动画运行时 API 垫片 fxlayer/shim.tsx）。
  契约：window.seek(frame) 同步纯函数 / window.TOTAL_FRAMES / 透明背景。
  视频贴片（broll）走 ffmpeg insert（J240 收编）；垫片 OffthreadVideo 仅服务
  仍在 DOM 内的零散视频（渲染器等 window.__vkfxPending）。
-->
<style>
html,body{{margin:0;padding:0;width:{width}px;height:{height}px;overflow:hidden;background:transparent}}
*{{box-sizing:border-box}}
#vkfx{{position:relative;width:{width}px;height:{height}px}}
{font_css}
</style>
<body>
<div id="vkfx"></div>
<script>
window.VK_TL = {data};
window.VKFX_STATIC = {static_map};
window.VKFX_NO_VIDEO = {no_video};
window.TOTAL_FRAMES = {total};
window.__vkfxPending = 0;
</script>
<script>
/* TSX bundle（IIFE，执行即 boot 并 seek(0)） */
{bundle}
</script>
</body>
"""


def default_fonts(repo_root: Path | None = None) -> dict[str, str]:
    """Default Chinese typography is supplied by the engine, not the host OS."""
    return {'VKSans': str(font_file(DEFAULT_FONT, repo_root))}


def _resolve_font(p: str | Path, repo_root: Path | None) -> Path:
    return resolve_font(p, repo_root)


_NO_CJK_FONT = ('没有配置中文字体 VKSans，已停止渲染'
                ' → 下一步：在 RenderPlan.fonts 指定 VKSans，或省略 fonts 使用包内默认字体')


def _font_css(fonts: dict[str, str]) -> str:
    if 'VKSans' not in fonts:
        raise FileNotFoundError(_NO_CJK_FONT)
    out = []
    for family, path in fonts.items():
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f'字体文件不存在：{p} → 改正 RenderPlan.fonts 里的路径')
        out.append(f"@font-face{{font-family:'{family}';src:url('{p.resolve().as_uri()}');font-display:block}}")
    return '\n'.join(out)


def build_scene(dst: str | Path, *, timeline: dict, bundle_js: str | Path,
                fonts: dict[str, str] | None = None,
                repo_root: str | Path | None = None) -> Path:
    """写出 scene.html（TSX 通道，单通道 —— JS 装配分支已随 JS 通道退役）。"""
    vk = timeline.get('vkfx') or {}
    _fonts = {fam: _resolve_font(p, repo_root)
              for fam, p in (dict(fonts) if fonts else default_fonts(repo_root)).items()}
    if 'VKSans' not in _fonts:
        raise FileNotFoundError(_NO_CJK_FONT)
    _fonts = {fam: Path(p) for fam, p in _fonts.items()}
    if any(e.get('kind', '').startswith('pm') for e in timeline.get('events', [])):
        for family, filename in (('HeiB', 'NotoSansSC-Bold.otf'),
                                 ('VKSans', 'SourceHanSansSC-Heavy.otf')):
            if family not in (fonts or {}):
                _fonts[family] = font_file(filename, repo_root)
    _static = dict(vk.get('static') or {})
    _static.update({f'fonts/{name}': p.resolve().as_uri()
                    for name, p in font_files(repo_root).items()})
    _static.update({f'fonts/{_fam}': _p.resolve().as_uri()
                    for _fam, _p in _fonts.items()})   # RenderPlan 字体覆盖 compile 默认映射
    for name in SCENE_STATIC_FONTS:
        _static[f'fonts/{name}'] = font_file(name, repo_root).resolve().as_uri()
    # Normalize existing local URI mappings for staticFile('fonts/<name>').
    for _k in [k for k in _static if k.startswith('fonts/')]:
        try:
            _p = Path(urllib.parse.unquote(urllib.parse.urlparse(_static[_k]).path))
            if _p.exists():
                _static[_k] = _p.resolve().as_uri()
        except (ValueError, OSError):
            pass
    # VK_TL = 组件侧时间轴（与原版 manifest 同形：events + segments + subs + hideIn 顶层）
    vk_tl = {
        'job': timeline.get('job', '?'),
        'fps': timeline['fps'], 'width': timeline['width'], 'height': timeline['height'],
        'total_frames': timeline['total_frames'],
        'events': [e for e in timeline['events'] if e.get('kind') != 'broll'],
        'segments': vk.get('segments', []),
        'subs': vk.get('subs', []),
        'hideIn': vk.get('hideIn', []),
        'chapterFadeIn': vk.get('chapterFadeIn', 8),
        # 舞台引擎标记（VK-CH1）：'vk'=VKStage（JS 语义舞台）；缺省=原版舞台
        'engine': vk.get('engine', ''),
        #  去硬编码：字幕高亮词表不再内置 CaptionTrack，从数据层 highlight 透传（缺省=不高亮）
        'highlight': vk.get('highlight', []),
        # 工单级自定义特效：全屏件名单（classic 舞台压暗跟随；bundle 映射由 esbuild alias 注入）
        'jobFull': vk.get('jobFull', []),
    }
    vk_tl['brand'] = vk.get('brand', '')
    if 'aiBanner' in vk:
        vk_tl['aiBanner'] = vk['aiBanner']
    html = _HTML_TSX.format(
        job=timeline.get('job', '?'),
        width=timeline['width'], height=timeline['height'],
        font_css=_font_css(_fonts),   # RenderPlan 字体全局 @font-face：open 期 _await_fonts 就 load 完
        data=json.dumps(vk_tl, ensure_ascii=False, separators=(',', ':')),
        static_map=json.dumps(_static, ensure_ascii=False, separators=(',', ':')),
        no_video=int(vk.get('no_video', 0)),
        total=timeline['total_frames'],
        bundle=Path(bundle_js).read_text(encoding='utf-8'),
    )
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(html, encoding='utf-8')
    return dst


__all__ = ['build_scene', 'default_fonts']
