"""videokit.fx.jobfx —— 工单级自定义特效（job-local jsx/tsx，起）"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .registry import TSX_ROOT

TSX_TARGET_RE = re.compile(r'[A-Za-z_][A-Za-z0-9_\-]*::[A-Za-z_][A-Za-z0-9_\-]*')

# SCHEMAS 里允许声明的字段类型名 → Python 类型
SCHEMA_TYPES = {
    'str': str, 'int': int, 'float': float, 'bool': bool, 'list': list, 'dict': dict,
}


@dataclass(frozen=True)
class JobFx:
    """一个工单级自定义特效绑定（kind → 本地模块 export）。"""
    kind: str
    module: Path          # 绝对路径（画布文件同目录的 .jsx/.tsx）
    export: str


def parse_target(tsx: str) -> tuple[str, str]:
    return tsx.split('::', 1)


def data_dir_of(project) -> Path | None:
    d = getattr(project, 'meta', {}).get('_data_dir')
    return Path(d) if d else None


def resolve_module(module: str, data_dir: Path | None, repo_root: Path) -> Path | None:
    """module 名 → 源文件（job-local 优先，全局库兜底）；都找不到 = None。"""
    if data_dir is not None:
        for ext in ('.jsx', '.tsx'):
            p = data_dir / f'{module}{ext}'
            if p.is_file():
                return p
    g = TSX_ROOT / f'{module}.tsx'
    return g if g.is_file() else None


def collect_job_fx(project, repo_root: Path | None) -> tuple[list[JobFx], list[str]]:
    """收集本片全部 job-local 绑定"""
    out: list[JobFx] = []
    errs: list[str] = []
    data_dir = data_dir_of(project)
    repo_root = Path(repo_root) if repo_root else Path.cwd()
    seen: dict[str, tuple[str, str]] = {}   # kind → (module, export)
    for fx in project.fx:
        if not fx.tsx:
            continue
        module, export = parse_target(fx.tsx)
        p = resolve_module(module, data_dir, repo_root)
        if p is None:
            local = (data_dir or Path('.'))
            errs.append(
                f"特效 {fx.id} 的 tsx 指向组件文件 {module}，但找不到这个文件（找过 "
                f"{local.name}/{module}.jsx、{local.name}/{module}.tsx 和公共特效库），渲染时这个特效不会出现")
            errs[-1] += (f"\n怎么改：在画布文件同目录新建 {module}.jsx，"
                         f"里面写 `export function {export}({{e}}) {{…}}`（写法见 "
                         f"vk doc custom-fx）")
            continue
        if not p.is_relative_to(data_dir) if data_dir else False:
            # 落到全局库：已注册 kind = 冗余（注册表 tsx 字段才是真源）；未注册 = 渲染不到
            from .registry import KINDS
            if fx.kind not in KINDS:
                errs.append(
                    f"特效 {fx.id} 的类型 '{fx.kind}' 不在公共特效库里，tsx 却指向公共库的文件 "
                    f"{p.name}，渲染时这个特效不会出现")
                errs[-1] += f"\n怎么改：把组件复制到画布文件同目录的 {module}.jsx，做成工单自定义特效，" \
                            f"tsx 写法不变"
            continue
        src = p.read_text(encoding='utf-8')
        if not (re.search(rf'export\s+function\s+{re.escape(export)}\b', src)
                or re.search(rf'export\s+const\s+{re.escape(export)}\b', src)
                or re.search(rf'export\s*\{{[^}}]*\b{re.escape(export)}\b[^}}]*\}}', src)):
            errs.append(f"特效 {fx.id} 的 tsx='{fx.tsx}' 指向的组件 {export} 在 {p.name} 里不存在"
                        f"（文件里没有 export {export}），渲染时这个特效不会出现")
            errs[-1] += f"\n怎么改：在 {p.name} 里加 `export function {export}({{e}}) {{…}}`，或把 tsx 改成已有的导出名"
            continue
        key = fx.kind
        if key in seen and seen[key] != (module, export):
            m0, e0 = seen[key]
            errs.append(f"特效类型 '{key}' 同时对应了两个不同组件（{m0}::{e0} 和 {module}::{export}），"
                        f"同一个类型名只能对应一个组件")
            errs[-1] += f"\n怎么改：给其中一个特效换个 kind 名"
            continue
        seen[key] = (module, export)
        if not any(j.kind == key for j in out):
            out.append(JobFx(kind=key, module=p, export=export))
    return out, errs


def _extract_object_literal(src: str, name: str) -> str | None:
    """`export const <name> = {…}` → 对象字面量源码（花括号配平，认字符串/注释）。"""
    m = re.search(rf'export\s+const\s+{re.escape(name)}\s*=\s*\{{', src)
    if not m:
        return None
    i = m.end() - 1          # 首个 {
    depth = 0
    in_str: str | None = None
    in_line = in_block = False
    while i < len(src):
        c = src[i]
        if in_line:
            if c == '\n':
                in_line = False
        elif in_block:
            if c == '*' and i + 1 < len(src) and src[i + 1] == '/':
                in_block = False
                i += 1
        elif in_str:
            if c == '\\':
                i += 1
            elif c == in_str:
                in_str = None
        else:
            if c == '/' and i + 1 < len(src) and src[i + 1] == '/':
                in_line = True
                i += 1
            elif c == '/' and i + 1 < len(src) and src[i + 1] == '*':
                in_block = True
                i += 1
            elif c in ('"', "'", '`'):
                in_str = c
            elif c == '{':
                depth += 1
            elif c == '}':
                depth -= 1
                if depth == 0:
                    return src[m.end() - 1:i + 1]
        i += 1
    return None


def _js_literal_to_py(s: str) -> Any:
    """JS 对象字面量 → Python（递归下降；容忍未加引号键/尾逗号/单引号/注释）。"""
    i, n = 0, len(s)

    def ws(j: int) -> int:
        while j < n:
            c = s[j]
            if c.isspace():
                j += 1
            elif s.startswith('//', j):
                j = s.find('\n', j)
                j = n if j < 0 else j + 1
            elif s.startswith('/*', j):
                k = s.find('*/', j + 2)
                j = n if k < 0 else k + 2
            else:
                break
        return j

    def value(j: int) -> tuple[Any, int]:
        j = ws(j)
        if j >= n:
            raise ValueError('对象字面量截断')
        c = s[j]
        if c == '{':
            return obj(j)
        if c == '[':
            return arr(j)
        if c in ('"', "'", '`'):
            k = j + 1
            while k < n:
                if s[k] == '\\':
                    k += 2
                    continue
                if s[k] == c:
                    return s[j + 1:k].replace('\\n', '\n').replace('\\"', '"') \
                        .replace("\\'", "'"), k + 1
                k += 1
            raise ValueError('字符串未闭合')
        m = re.match(r'[A-Za-z_$][A-Za-z0-9_$]*', s[j:])
        if m:
            tok = m.group(0)
            return {'true': True, 'false': False, 'null': None,
                    'undefined': None}.get(tok, tok), j + len(tok)
        m = re.match(r'-?\d+(\.\d+)?', s[j:])
        if m:
            t = m.group(0)
            return float(t) if '.' in t else int(t), j + len(t)
        raise ValueError(f'第 {j} 字符 {c!r} 无法解析')

    def obj(j: int) -> tuple[dict, int]:
        assert s[j] == '{'
        j = ws(j + 1)
        out: dict = {}
        if j < n and s[j] == '}':
            return out, j + 1
        while j < n:
            j = ws(j)
            # 键：引号串 / 裸标识符
            if s[j] in ('"', "'", '`'):
                key, j = value(j)
            else:
                m = re.match(r'[A-Za-z_$][A-Za-z0-9_$]*', s[j:])
                if not m:
                    raise ValueError(f'键位置 {s[j]!r} 无法解析')
                key, j = m.group(0), j + len(m.group(0))
            j = ws(j)
            if j >= n or s[j] != ':':
                raise ValueError(f'键 {key!r} 后缺冒号')
            v, j = value(j + 1)
            out[str(key)] = v
            j = ws(j)
            if j < n and s[j] == ',':
                j = ws(j + 1)
                if j < n and s[j] == '}':      # 尾逗号
                    return out, j + 1
                continue
            if j < n and s[j] == '}':
                return out, j + 1
            raise ValueError(f'对象里 {s[j]!r} 位置异常')
        raise ValueError('对象未闭合')

    def arr(j: int) -> tuple[list, int]:
        assert s[j] == '['
        j = ws(j + 1)
        out: list = []
        if j < n and s[j] == ']':
            return out, j + 1
        while j < n:
            v, j = value(j)
            out.append(v)
            j = ws(j)
            if j < n and s[j] == ',':
                j = ws(j + 1)
                if j < n and s[j] == ']':      # 尾逗号
                    return out, j + 1
                continue
            if j < n and s[j] == ']':
                return out, j + 1
            raise ValueError(f'数组里 {s[j]!r} 位置异常')
        raise ValueError('数组未闭合')

    v, j = value(0)
    ws(j)
    return v


def contract_of(module_path: Path) -> tuple[dict, dict, list[str]]:
    """读 jsx 可选契约"""
    warns: list[str] = []
    schemas: dict[str, dict] = {}
    meta: dict[str, dict] = {}
    try:
        src = Path(module_path).read_text(encoding='utf-8')
    except Exception as e:
        return schemas, meta, [f'读不出组件文件里的字段说明（SCHEMAS），字段检查跳过：{e}']
    for name, target in (('SCHEMAS', schemas), ('META', meta)):
        lit = _extract_object_literal(src, name)
        if lit is None:
            continue
        try:
            v = _js_literal_to_py(lit)
        except Exception as e:
            warns.append(f'组件文件 {Path(module_path).name} 里的 {name} 写法解析不了（{e}），'
                         f'这个组件的字段检查先跳过，不影响渲染')
            continue
        if not isinstance(v, dict):
            warns.append(f'组件文件 {Path(module_path).name} 里的 {name} 应该是对象，这里先跳过')
            continue
        target.update(v)
    return schemas, meta, warns


def schema_of(module_path: Path, export: str, *,
              schemas: dict | None = None) -> dict[str, tuple] | None:
    """某个组件的 data 字段契约；可复用本轮已经解析的 SCHEMAS。"""
    if schemas is None:
        schemas, _, _ = contract_of(module_path)
    raw = schemas.get(export)
    if not isinstance(raw, dict) or not raw:
        return None
    out: dict[str, tuple] = {}
    for k, v in raw.items():
        if isinstance(v, (list, tuple)) and v:
            tname = str(v[0])
            if tname not in SCHEMA_TYPES:
                continue
            req = bool(v[1]) if len(v) > 1 else True
            desc = str(v[2]) if len(v) > 2 else ''
            out[k] = (SCHEMA_TYPES[tname], req, desc)
    return out or None


def validate_data(kind: str, export: str, data: dict, schema: dict[str, tuple]) -> list[str]:
    """按 jsx SCHEMAS 校验 data（报错即教学：附完整字段契约表，与 registry 同风格）。"""
    errs: list[str] = []
    for name, v in schema.items():
        typ, required = v[0], v[1]
        desc = v[2] if len(v) > 2 else ''
        if name not in data or data[name] is None:
            if required:
                errs.append(f'{kind} 特效缺必填字段 {name}'
                            + (f'（{desc}）' if desc else ''))
            continue
        val = data[name]
        want = (typ,) if isinstance(typ, type) else typ
        if float in want:
            want = want + (int,)
        if not isinstance(val, want) or (int in want and float in want
                                         and isinstance(val, bool)):
            errs.append(f'字段 {name} 应该是 '
                        f'{"|".join(t.__name__ for t in want)}，实际写成了 {type(val).__name__}'
                        + (f'（{desc}）' if desc else ''))
    unknown = set(data) - set(schema)
    if unknown:
        errs.append(f'{kind} 特效没有这些字段（未声明字段）：{"、".join(sorted(unknown))}，'
                    f'组件读不到，会显示成 undefined')
    if errs:
        lines = [f'{kind} 特效 data 能写的全部字段（共 {len(schema)} 个）：']
        for n_, v_ in schema.items():
            t_ = v_[0]
            tname = t_.__name__ if isinstance(t_, type) else '|'.join(t.__name__ for t in t_)
            tag = '必填' if v_[1] else '可选'
            d_ = v_[2] if len(v_) > 2 else ''
            lines.append(f'  {n_:<14}{tname:<12}{tag:<4}{d_}'.rstrip())
        errs.append('\n'.join(lines))
    return errs


def job_fx_of_timeline(tl) -> list[dict]:
    """CompiledTimeline.vkfx['job_fx']（缺省空表）—— bundle 构建点共用。"""
    vk = getattr(tl, 'vkfx', None) or {}
    return vk.get('job_fx') or []


__all__ = ['JobFx', 'TSX_TARGET_RE', 'SCHEMA_TYPES', 'parse_target', 'data_dir_of',
           'resolve_module', 'collect_job_fx', 'contract_of', 'schema_of',
           'validate_data', 'job_fx_of_timeline']
