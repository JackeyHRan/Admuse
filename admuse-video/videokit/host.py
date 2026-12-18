"""安装包资源与运行目录；未配置时保留源码工作区布局。"""
from __future__ import annotations

import json
import os
import re
import shutil
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

HOST_API = 1
DOC_NAMES = {
    # 旧名 → 现名（兼容旧命令）
    'effect-layout': 'fx-layout', 'asset-lookup': 'asset-search', 'generation': 'generation-params',
    'audio-modes': 'voice-modes', 'custom-effects': 'custom-fx', 'native-video': 'native-code-video',
    'INDEX': 'index',
}


def engine_version() -> str:
    metadata = Path(__file__).resolve().parent.parent / 'pyproject.toml'
    if metadata.is_file():
        matched = re.search(r'^version\s*=\s*["\']([^"\']+)', metadata.read_text(), re.MULTILINE)
        if matched:
            return matched.group(1)
    try:
        return version('admuse-video-agent')
    except PackageNotFoundError:
        return 'unknown'


def resource_root() -> Path:
    packaged = Path(__file__).resolve().parent / '_resources'
    return packaged if packaged.is_dir() else Path(__file__).resolve().parent.parent


def configured_path(key: str) -> Path | None:
    raw = os.environ.get(key, '').strip()
    if not raw:
        return None
    path = Path(raw)
    if not path.is_absolute():
        raise ValueError(f'{key} 必须是绝对路径。')
    return path.resolve()


def workspace_root() -> Path | None:
    return configured_path('VK_WORKSPACE_ROOT')


def library_root(fallback: Path) -> Path:
    return configured_path('VK_LIBRARY_ROOT') or fallback


def jobs_root(root: Path) -> Path:
    configured = configured_path('VK_JOBS_DIR')
    if configured is not None:
        return configured
    return root / 'production/jobs'


def sessions_root(root: Path) -> Path:
    return configured_path('VK_SESSIONS_DIR') or root / 'production/studio/sessions'


def sample_parts(*, index: bool = False) -> tuple[str, str]:
    return ('samples', 'index' if index else 'canvas')


def artifacts_dir() -> Path | None:
    target = configured_path('VK_ARTIFACTS_DIR')
    workspace = workspace_root()
    if target and workspace and not target.is_relative_to(workspace):
        raise ValueError('交付目录必须位于当前项目工作区。')
    return target


def publish(project, run: Path, master: Path) -> Path | None:
    target = artifacts_dir()
    if target is None:
        return None
    if not master.is_file() or not master.stat().st_size:
        raise RuntimeError('渲染结果为空，无法交付视频。')
    target.mkdir(parents=True, exist_ok=True)
    master = master.resolve()
    run = run.resolve()
    slug = re.sub(r'[^A-Za-z0-9_-]+', '-', str(project.job)).strip('-') or 'video'
    name = f'{slug[:64]}-{run.name}.mp4'
    destination = target / name
    if destination != master:
        pending = destination.with_name(f'.{destination.name}.tmp')
        try:
            shutil.copyfile(master, pending)
            pending.replace(destination)
        finally:
            pending.unlink(missing_ok=True)
    manifest = target / f'{Path(name).stem}.json'
    manifest.write_text(json.dumps({
        'master': os.path.relpath(destination, manifest.parent),
        'run': run.name,
    }, indent=2), encoding='utf-8')
    return manifest


def capabilities(*, probe: bool = False) -> dict:
    """本地能力 + 已配置的生成通道（只看配置，不联网）。"""
    from .lookup import BGM_STARTER
    from .providers import config
    base = workspace_root() or Path(os.environ.get('STUDIO_ROOT', Path.cwd()))
    library = library_root(base)
    available = {'render.video', 'subtitle.detect', 'subtitle.erase', 'subtitle.restore'}
    if (resource_root() / 'samples' / 'index').is_dir():
        available.add('library.sample')
    if (library / 'data/personas_v2').is_dir():
        available.add('library.persona')
    local_library = (library / 'data/library.db').is_file()
    if local_library:
        available.add('library.sfx')
    if local_library or BGM_STARTER.is_file():
        available.add('library.bgm')
    channels = config.summary()
    ok = {name for name, row in channels.items() if row['configured']}
    backends = set()
    if 'tokenhub' in ok:
        available.update({'image.generate', 'video.generate', 'tts'})
        backends.update({'tokenhub', 'h3'})
    if 'seedance' in ok:
        available.add('video.generate')
        backends.update({'sd25', 'sd20-fast'})
    if 'openai_image' in ok:
        available.add('image.generate')
        backends.add('openai')
    if 'kling' in ok:
        available.add('image.generate')
        backends.add('kling')
    if 'volcano_tts' in ok:
        available.add('tts')
    from .providers import byo
    available.update(byo.capabilities(ok))
    adapter = byo.selected()
    if adapter and adapter.CHANNEL['name'] in ok:
        backends.add(adapter.CHANNEL['name'])
    from .asr import provider as asr_provider
    selected_asr = asr_provider()
    if {'tokenhub': 'tokenhub', 'tencent': 'tencent_asr'}.get(selected_asr) in ok:
        available.add('asr')
    from .gen.defaults import model_catalog
    note = ('以上按本机配置推断，不联网；模型是否已开通要在第一次调用时确认。'
            '缺什么运行 vk providers check。')
    return {'version': engine_version(), 'provider': config.mode(), 'capabilities': sorted(available),
            'providers': sorted(ok), 'authorization': 'local-config', 'note': note,
            'models': model_catalog(sorted(backends))}


def read_doc(name: str, *, skill: str | None = None) -> str:
    requested = Path(name)
    if requested.is_absolute() or '..' in requested.parts:
        raise ValueError('文档名称必须是文档库内的相对路径。')
    if skill:
        if skill != 'videokit' or requested.parts[:2] != ('samples', 'canvas'):
            raise ValueError('生产技能请从技能入口读取；此命令只读取引擎文档与样本源码。')
        root = resource_root()
    else:
        root = resource_root() / 'docs'
        requested = requested.with_name(DOC_NAMES.get(requested.stem, requested.stem) + requested.suffix)
        if not requested.suffix:
            requested = requested.with_suffix('.md')
    candidate = (root / requested).resolve()
    suffixes = ('.py', '.jsx', '.tsx', '.json') if skill else ('.md', '.txt')
    if not candidate.is_relative_to(root.resolve()) or candidate.suffix not in suffixes:
        raise ValueError('只能读取引擎文档或样本源码。')
    if not candidate.is_file():
        raise ValueError(f'没有找到文档 {name}；运行 vk doc --list 查看文档名称。')
    text = candidate.read_text(encoding='utf-8')
    return text


def export_template(name: str, destination: str) -> Path:
    source = resource_root() / 'examples' / name
    target = Path(destination).resolve()
    workspace = workspace_root()
    if name not in ('native-code', 'native-three') or (workspace and not target.is_relative_to(workspace)):
        raise ValueError('请选择内置模板，并写入当前项目目录。')
    files = [p for p in sorted(source.rglob('*')) if p.is_file()]
    if not files:
        raise ValueError('当前安装包缺少模板，请联系环境管理员。')
    if any((target / p.relative_to(source)).exists() for p in files):
        raise ValueError('模板目标含已有文件，请换一个目录。')
    for path in files:
        output = target / path.relative_to(source)
        output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, output)
    return target / 'index.html'
