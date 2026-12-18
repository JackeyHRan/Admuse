"""Shared font resources for the CLI, renderer and host previews."""
from __future__ import annotations

from pathlib import Path

from .host import resource_root

DEFAULT_FONT = 'NotoSansSC.ttf'
SCENE_STATIC_FONTS = ('NotoSansSC-Bold.otf', 'SourceHanSansSC-Heavy.otf',
                      'SourceHanSerifSC-Bold.otf', 'MaShanZheng-Regular.ttf')
REQUIRED_FONTS = (DEFAULT_FONT, *SCENE_STATIC_FONTS)

FONT_EXTENSIONS = {'.ttf', '.otf', '.ttc', '.woff', '.woff2'}


def bundled_font_dir() -> Path:
    return resource_root() / 'fonts'


def _font_in(directory: Path, name: str) -> Path | None:
    path = directory / name
    if path.is_file() and path.resolve().is_relative_to(directory.resolve()):
        return path
    return None


def font_files(repo_root: str | Path | None = None) -> dict[str, Path]:
    """Workspace overrides are optional; bundled fonts need no workspace setup."""
    directories = [bundled_font_dir()]
    if repo_root is not None:
        directories.append(Path(repo_root) / 'runtime/fonts')
    files: dict[str, Path] = {}
    for directory in directories:
        if directory.is_dir():
            files.update({p.name: p for p in sorted(directory.iterdir())
                          if p.suffix.lower() in FONT_EXTENSIONS and _font_in(directory, p.name)})
    return files


def font_file(name: str, repo_root: str | Path | None = None) -> Path:
    if Path(name).name != name or Path(name).suffix.lower() not in FONT_EXTENSIONS:
        raise ValueError('字体名称必须是字体文件名；运行 vk lookup font 查看可用字体。')
    if repo_root is not None:
        override = _font_in(Path(repo_root) / 'runtime/fonts', name)
        if override is not None:
            return override
    bundled = _font_in(bundled_font_dir(), name)
    if bundled is not None:
        return bundled
    directory = Path(repo_root) / 'runtime/fonts' if repo_root is not None else bundled_font_dir()
    raise FileNotFoundError(
        f'字体 {name} 不存在。运行 vk fonts install 下载渲染必需字体（--all 装全部），'
        f'或手动把字体放进 {directory}（包内目录：{bundled_font_dir()}）。')


def resolve_font(value: str | Path, repo_root: str | Path | None = None) -> Path:
    """Accept filenames and existing explicit paths, including legacy canvases."""
    path = Path(value)
    if path.is_absolute():
        return path
    if repo_root is not None and (Path(repo_root) / path).is_file():
        return Path(repo_root) / path
    if path.is_file():
        return path
    if len(path.parts) == 1 or (path.parts[:2] == ('runtime', 'fonts') and len(path.parts) == 3):
        return font_file(path.name, repo_root)
    return (Path(repo_root) if repo_root is not None else Path.cwd()) / path
