"""Install the reviewed font pack from COS, a mirror or a local directory."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable

from .fonts import REQUIRED_FONTS, bundled_font_dir

BASE_URL_ENV = 'VK_FONT_BASE_URL'
SOURCE_DIR_ENV = 'VK_FONT_SOURCE_DIR'


class FontInstallError(RuntimeError):
    """A font could not be installed; the message is safe to show to users."""


@dataclass
class FontResult:
    name: str
    status: str                 # present | downloaded | copied
    path: Path
    bytes: int


def load_manifest() -> dict:
    path = bundled_font_dir() / 'manifest.json'
    try:
        manifest = json.loads(path.read_text(encoding='utf-8'))
    except OSError as error:
        raise FontInstallError(f'读不到字体清单 {path}：{error}') from error
    except ValueError as error:
        raise FontInstallError(f'字体清单不是合法 JSON：{path}：{error}') from error
    if not isinstance(manifest.get('files'), dict) or not manifest['files']:
        raise FontInstallError(f'字体清单没有 files：{path}')
    return manifest


def all_font_names(manifest: dict | None = None) -> tuple[str, ...]:
    return tuple((manifest or load_manifest())['files'])


def _record(manifest: dict, name: str) -> dict:
    try:
        return manifest['files'][name]
    except KeyError as error:
        raise FontInstallError(f'字体清单里没有 {name}') from error


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def verify_font(path: Path, record: dict) -> bool:
    """A file is usable only when both the reviewed size and digest match."""
    try:
        if path.stat().st_size != int(record['bytes']):
            return False
        return _sha256(path) == record['sha256']
    except OSError:
        return False


def default_target(workspace: Path) -> Path:
    return Path(workspace) / 'runtime' / 'fonts'


def _base_url(manifest: dict, override: str | None) -> str:
    base = (override or os.environ.get(BASE_URL_ENV) or manifest.get('base_url') or '').strip()
    if not base:
        raise FontInstallError(
            f'字体清单没有 base_url，也没有设置 {BASE_URL_ENV}；'
            '请用 --base-url 或 --source 指定字体来源。')
    return base.rstrip('/') + '/'


def _url_for(manifest: dict, name: str, base_url: str | None) -> str:
    record = _record(manifest, name)
    url = str(record.get('url') or '').strip()
    return url or (_base_url(manifest, base_url) + name)


def _human_size(size: int) -> str:
    return f'{size / 1024 / 1024:.1f} MB'


def _download(name: str, url: str, record: dict, target: Path,
              log: Callable[[str], None] | None) -> Path:
    import requests
    temp = Path(target) / f'.{name}.{os.getpid()}.part'
    if log:
        log(f'下载 {name}（{_human_size(int(record["bytes"]))}）…')
    try:
        with requests.get(url, stream=True, timeout=(15, 180)) as response:
            response.raise_for_status()
            with temp.open('wb') as handle:
                for chunk in response.iter_content(chunk_size=256 * 1024):
                    if chunk:
                        handle.write(chunk)
        if not verify_font(temp, record):
            raise FontInstallError(
                f'下载的 {name} 校验失败（大小或 sha256 与 {bundled_font_dir() / "manifest.json"} 不符）。'
                f'已删除临时文件；请重试，或从 {url} 手动下载后放进 {target}。')
        os.replace(temp, Path(target) / name)
        return Path(target) / name
    except FontInstallError:
        temp.unlink(missing_ok=True)
        raise
    except Exception as error:                          # requests / OSError / timeout
        temp.unlink(missing_ok=True)
        raise FontInstallError(
            f'下载 {name} 失败：{error}。地址：{url}。'
            f'可检查网络后重试，或手动下载放进 {target}。') from error


def _copy_license(license_file: str, source: Path, target: Path) -> Path:
    dest = Path(target) / license_file
    temp = Path(target) / f'.{license_file}.{os.getpid()}.part'
    try:
        shutil.copyfile(source, temp)
        os.replace(temp, dest)
        return dest
    except Exception as error:
        temp.unlink(missing_ok=True)
        raise FontInstallError(f'复制字体许可证 {license_file} 失败：{error}') from error


def _copy(name: str, source: Path, record: dict, target: Path,
          log: Callable[[str], None] | None) -> Path:
    origin = source / name
    if not origin.is_file():
        raise FontInstallError(f'本地字体源 {source} 里没有 {name}')
    temp = Path(target) / f'.{name}.{os.getpid()}.part'
    if log:
        log(f'复制 {name}（{_human_size(int(record["bytes"]))}）…')
    try:
        shutil.copyfile(origin, temp)
        if not verify_font(temp, record):
            raise FontInstallError(
                f'本地字体源里的 {origin} 校验失败（大小或 sha256 与清单不符）；'
                '请换同款原版字体，或去掉 --source 从 COS 下载。')
        os.replace(temp, Path(target) / name)
        return Path(target) / name
    except FontInstallError:
        temp.unlink(missing_ok=True)
        raise
    except Exception as error:
        temp.unlink(missing_ok=True)
        raise FontInstallError(f'复制 {name} 失败：{error}。源：{origin}') from error


def install_fonts(workspace: str | Path, *, names: Iterable[str] | None = None,
                  all_fonts: bool = False, force: bool = False,
                  dest: str | Path | None = None, source: str | Path | None = None,
                  base_url: str | None = None,
                  log: Callable[[str], None] | None = None) -> dict:
    """Install required fonts (default) or the full reviewed pack into ``dest``.

    ``workspace`` decides the default target, ``<workspace>/runtime/fonts``.
    The source precedence is ``source`` argument, ``VK_FONT_SOURCE_DIR``,
    per-font URL, ``base_url`` argument, ``VK_FONT_BASE_URL`` and manifest.
    """
    manifest = load_manifest()
    if names is None:
        names = all_font_names(manifest) if all_fonts else REQUIRED_FONTS
    names = tuple(dict.fromkeys(names))
    unknown = [name for name in names if name not in manifest['files']]
    if unknown:
        raise FontInstallError(f'字体清单里没有：{", ".join(unknown)}')

    target = Path(dest).expanduser() if dest else default_target(Path(workspace))
    target = target.resolve()
    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise FontInstallError(f'建不了字体目录 {target}：{error}；可用 --dest 指定可写目录。') from error
    if not os.access(target, os.W_OK):
        raise FontInstallError(f'字体目录不可写：{target}；可用 --dest 指定可写目录。')

    local_source = Path(source).expanduser().resolve() if source else None
    env_source = os.environ.get(SOURCE_DIR_ENV, '').strip()
    if local_source is None and env_source:
        local_source = Path(env_source).expanduser().resolve()
    if local_source is not None and not local_source.is_dir():
        raise FontInstallError(f'本地字体源不是目录：{local_source}')
    if local_source is not None:
        missing = [name for name in names if not (local_source / name).is_file()]
        if missing:
            scope = f'--all 需要清单里的全部 {len(names)} 款' if all_fonts else '渲染必需的字体'
            raise FontInstallError(
                f'本地字体源 {local_source} 缺 {len(missing)} 款（{scope}）：'
                f'{", ".join(missing)}。请补全后用 --source 重试，'
                '或去掉 --source 从 COS 下载。')

    licenses: dict[str, Path] = {}
    for name in names:
        license_file = str(_record(manifest, name).get('license_file') or '').strip()
        if license_file:
            license_source = bundled_font_dir() / license_file
            if not license_source.is_file():
                raise FontInstallError(f'字体许可证缺失：{license_source}（清单里的 {name}）')
            licenses[license_file] = license_source

    results: list[FontResult] = []
    for name in names:
        record = _record(manifest, name)
        path = target / name
        if path.is_file() and not force:
            if verify_font(path, record):
                results.append(FontResult(name, 'present', path, int(record['bytes'])))
                if log:
                    log(f'已就绪 {name}')
                continue
            raise FontInstallError(
                f'{path} 已存在但校验不通过（可能被替换或下载不完整）。'
                '确认要覆盖时加 --force，或用 --dest 指定其他目录。')
        if local_source is not None:
            installed = _copy(name, local_source, record, target, log)
            status = 'copied'
        else:
            installed = _download(name, _url_for(manifest, name, base_url), record, target, log)
            status = 'downloaded'
        results.append(FontResult(name, status, installed, int(record['bytes'])))

    for license_file, license_source in licenses.items():
        _copy_license(license_file, license_source, target)

    return {
        'version': manifest.get('version'),
        'target': str(target),
        'source': str(local_source) if local_source is not None else _base_url(manifest, base_url),
        'requested': list(names),
        'files': [{'name': r.name, 'status': r.status, 'path': str(r.path), 'bytes': r.bytes}
                  for r in results],
        'downloaded': [r.name for r in results if r.status != 'present'],
        'present': [r.name for r in results if r.status == 'present'],
        'licenses': sorted(licenses),
    }
