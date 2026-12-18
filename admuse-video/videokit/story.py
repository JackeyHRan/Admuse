"""Python 画布加载与纯净性检查；不构成恶意代码隔离。"""
from __future__ import annotations

import ast
import difflib
import importlib.util
import re
import sys
from pathlib import Path
from traceback import walk_tb
from typing import Any

from .model import DataError, Project

# 允许 import 的模块（纯声明/纯计算）
ALLOWED_IMPORTS = {
    'videokit', 'videokit.model', 'dataclasses', 'typing', 'enum',
    'math', 're', 'textwrap', 'itertools', 'functools', 'collections',
}
# 明确禁止（给出可操作的替代方案）
BANNED_IMPORTS = {
    'os': '画布文件不该碰环境/路径 —— 路径用 assets_root + 相对路径，环境用 vk doctor',
    'sys': '画布文件不该碰解释器状态',
    'subprocess': '要跑外部命令 = 那是工具包的活（提 issue 加进 videokit）',
    'shutil': '文件搬运是工具包的活',
    'pathlib': '画布文件写相对路径字符串即可，解析由工具包做',
    'json': '要读外部 JSON = 那是 pipeline 的活；数据就写在画布文件里',
    'requests': '网络请求是 gen.backends 的活',
    'urllib': '网络请求是 gen.backends 的活',
    'socket': '画布文件不该联网',
    'importlib': '动态导入 = 隐形逻辑',
    'glob': '通配文件 = 隐形依赖；把文件名写明',
    'random': '随机 = 不可复现；要随机用 seed 字段（工具包按 seed 确定性派生）',
    'time': '时间 = 不可复现（同一份数据两次跑出不同结果）',
    'datetime': '时间 = 不可复现',
}
# 分片文件名前缀：主画布文件同目录（或 src/ 子目录）下的 vkpart_*.py 由
# load_project 按文件名顺序自动装载，主文件用 from vkpart_xx import … 取用。
PART_PREFIX = 'vkpart_'

BANNED_CALLS = {
    'open': '读写文件是工具包的活',
    'exec': '禁止动态执行',
    'eval': '禁止动态执行',
    '__import__': '禁止动态导入',
    'compile': '禁止动态执行',
    'input': '画布文件不许交互',
    'print': '画布文件不该打日志（要看内容用 vk check）',
}


class PurityError(DataError):
    """画布文件里混进了代码（架构违规）。"""


def audit_source(src: str, *, filename: str = '<data>') -> list[str]:
    """静态审查画布文件。返回违规列表（空=干净）。"""
    try:
        tree = ast.parse(src, filename=filename)
    except SyntaxError as e:
        return [f'{filename}:{e.lineno} 语法错误：{e.msg}']
    bad: list[str] = []

    def top(name: str) -> str:
        return name.split('.')[0]

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                t = top(a.name)
                if t in BANNED_IMPORTS:
                    bad.append(f'第{node.lineno}行 import {a.name} —— {BANNED_IMPORTS[t]}')
                elif (a.name not in ALLOWED_IMPORTS and t not in ALLOWED_IMPORTS
                      and not a.name.startswith(PART_PREFIX)):
                    bad.append(f'第{node.lineno}行 import {a.name} 不在白名单'
                               f'（画布文件只该 import videokit.model / vkpart_* 分片）')
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ''
            t = top(mod)
            if t in BANNED_IMPORTS:
                bad.append(f'第{node.lineno}行 from {mod} import … —— {BANNED_IMPORTS[t]}')
            elif (mod not in ALLOWED_IMPORTS and t not in ALLOWED_IMPORTS
                  and not mod.startswith(PART_PREFIX)):
                bad.append(f'第{node.lineno}行 from {mod} import … 不在白名单'
                           f'（画布文件只该 import videokit.model / vkpart_* 分片）')
        elif isinstance(node, ast.Call):
            f = node.func
            name = f.id if isinstance(f, ast.Name) else (
                f.attr if isinstance(f, ast.Attribute) else '')
            if name in BANNED_CALLS:
                bad.append(f'第{node.lineno}行 调用 {name}() —— {BANNED_CALLS[name]}')
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            bad.append(f'第{node.lineno}行 用了 global/nonlocal（画布文件不该有可变全局状态）')
        elif isinstance(node, ast.Attribute) and node.attr.startswith('__') \
                and node.attr.endswith('__') and node.attr != '__name__':
            bad.append(f'第{node.lineno}行 访问 dunder 属性 {node.attr}（禁止绕过审查）')
    return bad


def _part_dirs(data_path: Path) -> list[Path]:
    """分片搜索目录：画布文件同目录优先，其次 src/ 子目录（两处同名以后者报错去重）。"""
    dirs = [data_path.parent]
    src = data_path.parent / 'src'
    if src.is_dir():
        dirs.append(src)
    return dirs


def _exec_canvas(spec, mod, path: Path) -> None:
    """将数据类构造参数拼写错误指向画布里的调用位置。"""
    try:
        spec.loader.exec_module(mod)
    except (TypeError, DataError) as exc:
        from dataclasses import fields, is_dataclass
        from . import model
        error = exc
        while isinstance(error, DataError) and isinstance(error.__cause__, (DataError, TypeError)):
            error = error.__cause__
        match = re.fullmatch(r"(\w+)\.__init__\(\) (.+)", str(error))
        cls = getattr(model, match[1], None) if match and isinstance(error, TypeError) else None
        if not isinstance(cls, type) or not is_dataclass(cls):
            raise
        name, problem = match.groups()
        fix = f'用 vk explain data {name} --full 查看可用字段'
        keyword = re.fullmatch(r"got an unexpected keyword argument '(.+)'", problem)
        if keyword:
            key = keyword[1]
            problem = f'没有字段 {key!r}'
            suggestions = difflib.get_close_matches(key, [f.name for f in fields(cls) if f.init], n=1)
            if name == 'Shot' and key == 'vo':
                fix = '用 Cut(vo=True) 标记画外对白，或用 Shot(voice="tts_broll") 配置整镜旁白'
            elif suggestions:
                fix = f'你是否要写 {suggestions[0]!r}？'
        filename = spec.origin
        line = next((n for frame, n in walk_tb(exc.__traceback__)
                     if frame.f_code.co_filename == filename), None)
        loc = f'{path.name}:{line}' if line else path.name
        raise DataError(f'{loc} {name} {problem}。{fix}') from exc


def _load_parts(data_path: Path, *, audit: bool) -> list[str]:
    """装载画布文件的全部 vkpart_*.py 分片，按文件名顺序执行并注册进 sys.modules"""
    seen: dict[str, Path] = {}
    for d in _part_dirs(data_path):
        for part in sorted(d.glob(f'{PART_PREFIX}*.py')):
            if part.stem in seen:
                raise DataError(
                    f'分片重名：{seen[part.stem]} 与 {part} 都叫 {part.stem}，'
                    f'同一工单的分片名必须唯一')
            seen[part.stem] = part
    loaded: list[str] = []
    for name, part in sorted(seen.items()):
        src = part.read_text(encoding='utf-8')
        if audit:
            bad = audit_source(src, filename=part.name)
            if bad:
                raise PurityError(
                    f'{part.name} 不是纯画布文件（数据/代码分离被破坏）：\n  - '
                    + '\n  - '.join(bad))
        spec = importlib.util.spec_from_file_location(name, part)
        if spec is None or spec.loader is None:
            raise DataError(f'无法加载分片 {part}')
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod       # 先注册再执行：后面的分片可 import 前面的
        _exec_canvas(spec, mod, part)
        loaded.append(name)
    return loaded


def load_project(path: str | Path, *, audit: bool = True) -> Project:
    """加载画布文件里的 PROJECT。"""
    path = Path(path)
    src = path.read_text(encoding='utf-8')
    if audit:
        bad = audit_source(src, filename=path.name)
        if bad:
            raise PurityError(
                f'{path.name} 不是纯画布文件（数据/代码分离被破坏）：\n  - '
                + '\n  - '.join(bad)
                + '\n\n原则：画布文件只声明「要什么」；「怎么做」一律在 videokit 包里（那侧有单测）。')
    spec = importlib.util.spec_from_file_location(f'vk_data_{path.stem}', path)
    if spec is None or spec.loader is None:
        raise DataError(f'无法加载 {path}')
    _load_parts(path, audit=audit)   # vkpart_* 分片先于主文件就位
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    _exec_canvas(spec, mod, path)
    proj = getattr(mod, 'PROJECT', None)
    if proj is None:
        raise DataError(f'{path.name} 里没有 PROJECT = Project(...)')
    if not isinstance(proj, Project):
        raise DataError(f'{path.name} 的 PROJECT 不是 Project 实例（是 {type(proj).__name__}）')
    if not proj.assets_root:
        # 样本画布引用 assets/：把 assets_root 钉到画布同目录，工作区外也能按相对路径解析。
        from .samples import sample_of
        if sample_of(path):
            proj.assets_root = str(path.resolve().parent)
    # 记下画布文件位置：相对素材路径可以就近解析（见 compile._resolve_source）
    proj.meta.setdefault('_data_dir', str(path.resolve().parent))
    if not proj.job:
        proj.job = path.stem
    return proj


TEMPLATE = '''"""{title} —— 本单画布。

只写内容和素材；类型、台词标签与默认提示词由 VK 处理。
check → submit → collect --wait N → render submit。
"""
from videokit.model import Project

PROJECT = Project(
    title='{title}',
    shots=[
        {{
            'id': 'S01',
            'action': 'In a bright home study, medium close-up of a woman with short '
                      'black hair and a grey sweater, she looks at the camera and speaks.',
            'text': '这里写第一句口播原文。',
            'duration': 8,
        }},
        # 没有台词的画面：不写 text，也不用记空镜类型。
        # {{'id': 'S02', 'action': 'Close-up of paper pages turning on a wooden desk.', 'duration': 4}},
        # 已有素材：写 source，不生成；长度从素材实测。
        # {{'id': 'S03', 'source': 'assets/clip.mp4'}},
        # 一次生成内换机位：cuts=[{{'action': '…', 'text': '…', 'duration': 3}}, …]
    ],
)
'''


def write_template(dst: str | Path, *, job: str, title: str) -> Path:
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(TEMPLATE.format(job=job, title=title, file=dst.name), encoding='utf-8')
    return dst


__all__ = ['load_project', 'audit_source', 'write_template', 'PurityError',
           'ALLOWED_IMPORTS', 'BANNED_IMPORTS', 'BANNED_CALLS']
