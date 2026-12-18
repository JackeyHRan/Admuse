"""admuse-video-agent wheel and source-distribution rules (blocks secrets and private hosts)."""
from pathlib import Path
import hashlib
import ipaddress
import json
import re
import shutil

from setuptools import setup
from setuptools.command.build_py import build_py
from setuptools.command.egg_info import egg_info
from setuptools.command.sdist import sdist

ENGINE_ROOT = Path(__file__).resolve().parent
NODE_FILES = {'package.json', 'package-lock.json', '.npmrc'}
EXCLUDED_DIRS = {
    '__pycache__', '.cache', '.pytest_cache', '.mypy_cache', '.ruff_cache',
    '.git', '.venv', 'venv', 'node_modules', 'build', 'dist', 'runtime',
    'private', 'media', 'cache', 'caches',
    '.vk', 'work', 'data', 'logs', 'output', 'clips',
}
EXCLUDED_NAMES = {
    '.pypirc', '.ds_store', '.gitignore', 'credentials.json', 'providers.json', 'providers.toml',
}
EXCLUDED_SUFFIXES = {
    '.pyc', '.pyo', '.token', '.pem', '.key', '.p12', '.pfx', '.log', '.db',
    '.sqlite', '.sqlite3', '.mp4', '.mov', '.webm', '.mkv', '.avi', '.mp3',
    '.wav', '.m4a', '.ogg', '.flac', '.tmp', '.bak',
}


_CONTENT_RULES = (
    ('private IP address', re.compile(
        r'(?<![\w.])(?:10\.(?:\d{1,3}\.){2}\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}'
        r'|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}|169\.254\.\d{1,3}\.\d{1,3})(?![\w.])')),
    ('private IPv6 address', re.compile(r'\[(?:f[cd][0-9a-f]{2}|fe[89ab][0-9a-f]):[0-9a-f:]+\]', re.I)),
    ('private key', re.compile(r'-----BEGIN (?:RSA |EC |OPENSSH |DSA |ENCRYPTED )?PRIVATE KEY-----')),
    ('literal access key', re.compile(r'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|\bAKID[A-Za-z0-9]{28,}\b')),
    ('literal bearer credential', re.compile(r'\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}')),
    ('URL credentials', re.compile(r'https?://[^/{}<>\s\x27\x22]+:[^/{}<>\s\x27\x22]+@', re.I)),
)
_SECRET_LITERAL = re.compile(
    r'''(?ix)(?<![\w]) ["']? (?:[A-Z0-9_]+_)?
        (?:api[_-]?key|access[_-]?key(?:[_-]?id)?|secret[_-]?key|secret[_-]?id|
           secret[_-]?access[_-]?key|auth[_-]?token|token|secret|password|passwd|client[_-]?secret)
        ["']? \s*[:=]\s* (?P<quote>["']) (?P<value>[^"'\r\n]{16,}) (?P=quote)''')
_IP_URL = re.compile(r'\bhttps?://(?P<host>\d{1,3}(?:\.\d{1,3}){3}|\[[0-9a-f:]+\])(?=[:/\s"\x27]|$)', re.I)


def validate_content(path, data):
    """Reject concrete deployment data; errors never repeat the matched value."""
    path = Path(path)
    if path.suffix.lower() in {'.ttf', '.otf', '.ttc', '.woff', '.woff2'}:
        manifest = json.loads((ENGINE_ROOT / 'fonts/manifest.json').read_text())
        record = manifest['files'].get(path.name)
        if not record or hashlib.sha256(data).hexdigest() != record['sha256']:
            raise ValueError(f'{path}: font is not in the reviewed resource manifest')
        if data[:4] not in {b'OTTO', b'\x00\x01\x00\x00', b'ttcf', b'wOFF', b'wOF2'}:
            raise ValueError(f'{path}: invalid font header')
        return
    text = data.decode('utf-8', errors='replace') if isinstance(data, bytes) else data
    for category, pattern in _CONTENT_RULES:
        match = pattern.search(text)
        if match:
            line = text.count('\n', 0, match.start()) + 1
            raise ValueError(f'{path}:{line}: package contains {category}')
    for match in _IP_URL.finditer(text):
        try:
            address = ipaddress.ip_address(match.group('host').strip('[]'))
        except ValueError:
            continue
        if not address.is_loopback:
            line = text.count('\n', 0, match.start()) + 1
            raise ValueError(f'{path}:{line}: package contains a literal IP service URL')
    for match in _SECRET_LITERAL.finditer(text):
        value = match.group('value').strip()
        if (re.fullmatch(r'\$\{[A-Za-z_][A-Za-z0-9_]*\}|[A-Z_][A-Z0-9_]*', value)
                or re.search(r'[{}<>…]', value)
                or re.match(r'(?i)(?:example|placeholder|dummy|test[-_]|your[-_ ])', value)):
            continue
        if len(set(value)) >= 8:
            line = text.count('\n', 0, match.start()) + 1
            raise ValueError(f'{path}:{line}: package contains a literal credential')


def validate_source_files():
    manifest = json.loads((ENGINE_ROOT / 'fonts/manifest.json').read_text())
    for name, record in manifest['files'].items():
        if Path(name).name != name or Path(record['license_file']).name != record['license_file']:
            raise ValueError('Font manifest paths must be filenames')
        font = ENGINE_ROOT / 'fonts' / name
        license_file = ENGINE_ROOT / 'fonts' / record['license_file']
        if font.is_symlink() or license_file.is_symlink() or not license_file.is_file():
            raise ValueError(f'fonts/{name}: license is missing')
        # Font binaries are optional in the wheel: vk fonts install downloads the
        # reviewed pack from COS at first use. If a binary is present, validate_content
        # below still checks it against the manifest digest.
    for path in source_files():
        validate_content(path.relative_to(ENGINE_ROOT), path.read_bytes())


def allowed(path):
    path = Path(path)
    parts = {part.lower() for part in path.parts}
    name = path.name.lower()
    # 样本只发源码/索引；素材由使用方自备，不能借 samples/ 混进包
    if path.parts[:1] == ('samples',) and 'assets' in path.parts:
        return False
    return (not parts.intersection(EXCLUDED_DIRS)
            and name not in EXCLUDED_NAMES
            and not name.startswith(('.env', '.credentials'))
            and path.suffix.lower() not in EXCLUDED_SUFFIXES)


def package_files():
    for path in sorted((ENGINE_ROOT / 'videokit').rglob('*')):
        relative = path.relative_to(ENGINE_ROOT)
        if path.is_file() and not path.is_symlink() and allowed(relative):
            if '_resources' not in relative.parts:
                yield path


def resource_files():
    yield ENGINE_ROOT / 'SKILL.md'
    for name in ('docs', 'fonts', 'fx_src', 'examples/native-code', 'examples/native-three',
                 'samples', 'skills'):
        for path in sorted((ENGINE_ROOT / name).rglob('*')):
            if (path.is_file() and not path.is_symlink()
                    and allowed(path.relative_to(ENGINE_ROOT))):
                yield path
    for name in sorted(NODE_FILES):
        path = ENGINE_ROOT / 'node' / name
        if path.is_file() and not path.is_symlink():
            if name == '.npmrc':
                for line in path.read_text(encoding='utf-8').splitlines():
                    key, _, value = line.partition('=')
                    if re.search(r'auth|password|username|token', key, re.I):
                        if not re.fullmatch(r'\s*\$\{[A-Za-z_][A-Za-z0-9_]*\}\s*', value):
                            raise ValueError('node/.npmrc must not contain credentials')
            yield path


def source_files():
    yield from package_files()
    yield from resource_files()
    for name in ('pyproject.toml', 'setup.py', 'MANIFEST.in'):
        yield ENGINE_ROOT / name


class BuildPy(build_py):
    def find_package_modules(self, package, package_dir):
        return [item for item in super().find_package_modules(package, package_dir)
                if allowed(Path(item[2]).absolute().relative_to(ENGINE_ROOT))]

    def run(self):
        if not self.editable_mode:
            validate_source_files()
        super().run()
        if self.editable_mode:
            return
        target = Path(self.build_lib) / 'videokit'
        # A reused build directory must not reintroduce excluded files.
        for path in sorted(target.rglob('*'), reverse=True):
            if not allowed(path.relative_to(target)):
                if path.is_dir():
                    shutil.rmtree(path)
                else:
                    path.unlink()
        for path in package_files():
            if path.suffix == '.py':
                continue
            dest = target / path.relative_to(ENGINE_ROOT / 'videokit')
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest)
        resources = target / '_resources'
        if resources.exists():
            shutil.rmtree(resources)
        for path in resource_files():
            dest = resources / path.relative_to(ENGINE_ROOT)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest)
        for path in target.rglob('*'):
            if path.is_file():
                validate_content(path.relative_to(target), path.read_bytes())

    def get_source_files(self):
        return [str(path.relative_to(Path.cwd())) for path in source_files()]


class EggInfo(egg_info):
    def find_sources(self):
        super().find_sources()
        root = Path.cwd()
        files = {str(path.relative_to(root)) for path in source_files()}
        info = Path(self.egg_info)
        for path in info.glob('*'):
            if path.is_file() and path.absolute().is_relative_to(root):
                files.add(str(path.absolute().relative_to(root)))
        self.filelist.files = sorted(files)
        (info / 'SOURCES.txt').write_text('\n'.join(self.filelist.files) + '\n', encoding='utf-8')


class SourceDist(sdist):
    def make_release_tree(self, base_dir, files):
        validate_source_files()
        super().make_release_tree(base_dir, files)
        for path in Path(base_dir).rglob('*'):
            if path.is_file() and not allowed(path.relative_to(base_dir)):
                path.unlink()
            elif path.is_file():
                validate_content(path.relative_to(base_dir), path.read_bytes())


if __name__ == '__main__':
    setup()
