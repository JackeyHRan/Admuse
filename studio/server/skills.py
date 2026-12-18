"""技能扫描、管理与生产模板渲染。"""
from __future__ import annotations

import io
import functools
import json
import logging
import stat
from contextlib import contextmanager
from copy import deepcopy
import os
import re
import shutil
import threading
import time
import uuid
import zipfile
from html import escape
from pathlib import Path

import yaml

from .common import CORE_SKILL_NAME, ROOT, file_fingerprint, tree_attr, is_job_name
from .store import _Memo
from . import user_config

BUILTIN_DIR = ROOT / ".muse" / "skills"
USER_DIR = ROOT / ".muse" / "skills-user"
PROD_DIR = ROOT / ".muse" / "skills-prod"
SKILL_CORE = CORE_SKILL_NAME      # 正文常驻注入的主 skill

_OWNER_RE = re.compile(r'^[a-z0-9][a-z0-9_.-]{0,63}$')


def owner_name(value: str | None) -> str:
    """登录名 → 技能目录名；不合规返回空串（调用方按“不限制”处理）。"""
    text = str(value or '').strip().lower()
    return text if _OWNER_RE.fullmatch(text) else ''


def users_root() -> Path:
    """个人技能根：skills-user/.users/。顶层只放团队平铺技能，成员沙箱遮这一层
    就能挡住同事的技能（连目录名都看不到）。"""
    return USER_DIR / ".users"


def personal_root(owner: str | None) -> Path | None:
    """登录名 → 个人技能根（skills-user/.users/<登录名>）；登录名不合规返回 None。"""
    who = owner_name(owner)
    return users_root() / who if who else None

_NAME_RE = re.compile(r"^[^\W_](?:[^\W_]|-)*$")
_MAX_UPLOAD = 20 * 1024 * 1024    # 技能包 20MB 封顶
_MAX_FILES = 200

_FIELD_TYPES = {"text", "textarea", "select", "checkbox", "sample", "persona"}



def _serialized(fn):
    @functools.wraps(fn)
    def wrapped(*args, **kwargs):
        with user_config.config_lock('skills'):
            return fn(*args, **kwargs)
    return wrapped


def clear_cache() -> None:
    global _SKILL_GENERATION
    with _SKILL_META_LOCK:
        _SKILL_GENERATION += 1
        _SKILL_META_CACHE.clear()
        _SKILL_SNAPSHOTS.invalidate(())
        _OWNER_SCANS.clear()          # 新建/删除技能目录后立刻重新识别人目录


# ── frontmatter 解析 ───────────────────────────────────────────────

def _parse_frontmatter(text: str) -> tuple[dict, str]:
    """SKILL.md → (frontmatter dict, body)。无 frontmatter / YAML 坏 → 回退 regex。"""
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    fm_raw, body = parts[1], parts[2]
    fm: dict = {}
    try:
        loaded = yaml.safe_load(fm_raw)
        if isinstance(loaded, dict):
            fm = loaded
    except Exception:  # noqa: BLE001 —— YAML 坏不炸：回退 regex 取 name/description
        m = re.search(r"^name:\s*(.+)$", fm_raw, re.M)
        d = re.search(r"^description:\s*(.+)$", fm_raw, re.M)
        if m:
            fm["name"] = str(m.group(1)).strip()
        if d:
            fm["description"] = str(d.group(1)).strip()
    return fm, body.lstrip("\n")


def validate_skill_write(path: Path, text: str) -> None:
    """write 写 SKILL.md 时，严格校验 YAML name 与直接父目录一致。"""
    if path.name != "SKILL.md":
        return
    match = re.match(r"\A---[ \t]*\r?\n(.*?)^---[ \t]*\r?(?:\n|$)", text, re.M | re.S)
    if not match:
        raise ValueError("SKILL.md 缺少完整 YAML frontmatter；请在文件开头用 --- 包住 name 字段")
    try:
        fm = yaml.safe_load(match.group(1))
    except yaml.YAMLError:
        raise ValueError("SKILL.md 的 YAML frontmatter 格式错误；请修正 YAML 后再写入") from None
    name = fm.get("name") if isinstance(fm, dict) else None
    if not isinstance(name, str) or not name:
        raise ValueError("SKILL.md 的 YAML frontmatter 缺少有效 name；请填写与父目录一致的名称")
    if name != path.parent.name:
        raise ValueError(f"SKILL.md 的 name 必须与父目录「{path.parent.name}」完全一致；"
                         "请修改 name 或写入同名目录")
    # 个人技能目录（skills-user/<登录名>/<技能名>/）：不能与团队、生产或别人的技能重名
    # ——批量任务按名字解析技能，重名会让别人的技能不可达。
    if path.parent.parent.parent == users_root():
        other = {m['name']: m['location'] for m in scan_skills()}.get(name)
        if other and Path(other).parent.resolve() != path.parent.resolve():
            raise ValueError(f'技能名已存在：{name}；个人技能不能与团队或别人的技能重名，请换一个名字')


def _norm_strategy(raw: object) -> dict | None:
    if not isinstance(raw, dict):
        return None
    return {
        "label": str(raw.get("label") or ""),
        "tagline": str(raw.get("tagline") or ""),
        "icon": str(raw.get("icon") or "film"),
        "sort": raw.get("sort") if isinstance(raw.get("sort"), (int, float)) else 100,
    }


def _norm_schema(raw: object) -> list[dict]:
    """schema 字段定义归一化（坏字段跳过不炸；type 白名单外回落 text）。"""
    if not isinstance(raw, list):
        return []
    out: list[dict] = []
    seen: set[str] = set()
    for f in raw:
        if not isinstance(f, dict):
            continue
        key = str(f.get("key") or "").strip()
        if not key or key in seen:
            continue
        t = str(f.get("type") or "text")
        if t not in _FIELD_TYPES:
            t = "text"
        d: dict = {
            "key": key,
            "label": str(f.get("label") or key),
            "type": t,
            "required": bool(f.get("required", False)),
            "default": f.get("default"),
            "help": str(f.get("help") or ""),
            "placeholder": str(f.get("placeholder") or ""),
            "group": str(f.get("group") or ""),
            "show_if": f.get("show_if") if isinstance(f.get("show_if"), dict) else None,
        }
        if t == "select":
            opts: list[dict] = []
            for o in f.get("options") or []:
                if isinstance(o, dict) and o.get("value") is not None:
                    opts.append({"value": str(o["value"]),
                                 "label": str(o.get("label") or o["value"])})
                elif isinstance(o, (str, int)):
                    opts.append({"value": str(o), "label": str(o)})
            if opts:
                d["options"] = opts
            # chips: true → 平铺选项按钮（不用下拉；默认 ≤4 个选项自动平铺）
            d["chips"] = bool(f.get("chips", False)) or len(opts) <= 4
        seen.add(key)
        out.append(d)
    return out


# ── 展示快照 / 实时元信息读取 ─────────────────────────────────────

_SKILL_META_CACHE: dict[tuple, tuple[tuple, dict]] = {}
_SKILL_META_LOCK = threading.Lock()
_SKILL_GENERATION = 0
_SKILL_SNAPSHOTS = _Memo()
_SKILL_SNAPSHOT_TTL = 5.0


def read_skill_meta(sk_md: Path, *, strict: bool = False) -> dict | None:
    """真实指纹验证元信息；展示刷新 strict 时仅跳过缺文件，不发布 IO 故障空值。"""
    if sk_md.is_symlink() or (sk_md.parent.is_symlink() and not sk_md.is_relative_to(BUILTIN_DIR)):
        return None
    try:
        signature = file_fingerprint(sk_md.stat())
    except FileNotFoundError:
        return None
    except OSError:
        if strict:
            raise
        return None
    key = (str(PROD_DIR), str(sk_md))
    with _SKILL_META_LOCK:
        generation = _SKILL_GENERATION
        hit = _SKILL_META_CACHE.get(key)
        if hit is not None and hit[0] == signature:
            return deepcopy(hit[1])
    try:
        directory = sk_md.parent.resolve() if sk_md.is_relative_to(BUILTIN_DIR) else sk_md.parent
        with _open_skill_file(directory, sk_md.name) as stream:
            before = file_fingerprint(os.fstat(stream.fileno()))
            text = stream.read().decode("utf-8")
            after = file_fingerprint(os.fstat(stream.fileno()))
        current = file_fingerprint(sk_md.stat())
    except FileNotFoundError:
        return None
    except (PermissionError, ValueError):
        return None
    except (OSError, UnicodeError):
        if strict:
            raise
        return None
    try:
        meta = deepcopy(_skill_meta_from_text(sk_md, text))
    except (TypeError, ValueError) as error:
        logging.getLogger(__name__).warning('技能文件 %s 的元信息解析失败（%s），本次跳过；请检查技能配置。',
                                            sk_md, type(error).__name__)
        meta = None
    with _SKILL_META_LOCK:
        if generation == _SKILL_GENERATION and signature == before == after == current:
            if len(_SKILL_META_CACHE) >= 256:
                _SKILL_META_CACHE.clear()
            _SKILL_META_CACHE[key] = (current, meta)
    return deepcopy(meta)


def _skill_meta_from_text(sk_md: Path, text: str) -> dict | None:
    fm, body = _parse_frontmatter(text)
    name = str(fm.get("name") or "").strip()
    if not _NAME_RE.fullmatch(name) or name != name.lower():
        return None
    meta = {
        "name": name,
        "description": str(fm.get("description") or "").strip(),
        "location": str(sk_md),
        "body": body,
        "source_sample": str(fm.get("source_sample") or "").strip(),
        # 分类由宿主路径决定（frontmatter 无 kind 字段）：住 PROD_DIR = 生产技能
        "kind": "production" if sk_md.parent.parent == PROD_DIR else "tool",
        "strategy": _norm_strategy(fm.get("strategy")),
        "schema": _norm_schema(fm.get("schema")),
        "template": str(fm["template"]).strip("\n") if isinstance(fm.get("template"), str) else None,
    }
    meta['template_default'] = ((sk_md.is_relative_to(PROD_DIR) or sk_md.is_relative_to(USER_DIR))
                                and not str(meta['template'] or '').strip())
    if meta['template_default']:
        meta['template'] = f'按照「{name}」技能生成一条视频。'
    if meta["kind"] == "production" and not meta["strategy"]:
        meta["strategy"] = {"label": name, "tagline": "", "icon": "film", "sort": 100}
    if meta["strategy"] and not meta["strategy"]["label"]:
        meta["strategy"]["label"] = name
    return meta


_LIVE_SCANS: dict[tuple[str, str], tuple[float, list[tuple[Path, dict | None]]]] = {}
_LIVE_SCAN_LOCKS: dict[tuple[str, str], threading.Lock] = {}
_LIVE_SCAN_LOCKS_GUARD = threading.Lock()


def _live_scan_lock(key: tuple[str, str]) -> threading.Lock:
    """每个技能目录一把锁（键只有内置/生产/用户三层，不需要汰旧）。"""
    with _LIVE_SCAN_LOCKS_GUARD:
        lock = _LIVE_SCAN_LOCKS.get(key)
        if lock is None:
            lock = _LIVE_SCAN_LOCKS[key] = threading.Lock()
        return lock


def _scan_from_cache(entries: list[tuple[Path, dict | None]], source: str) -> list[dict]:
    """上次扫描的列表 → 本次结果（软链进来的技能每次现读元信息）。"""
    metas = [(sub, read_skill_meta(sub / "SKILL.md", strict=True) if meta is _LINKED else meta)
             for sub, meta in entries]
    return [{**meta, "source": source} for _sub, meta in metas if meta]


def _scan_dir_live(d: Path, source: str) -> list[dict]:
    """技能目录的递归改动时间（ceph rctime，一次读取）没变就复用上次列表，不再逐个 stat
    几百个技能目录与 SKILL.md；软链进来的技能不在这棵树里，每次照常现读。

    真扫整棵树时串行化：启动预热、首个请求与一次技能改动后的并发请求会同时扫同一棵树，
    重复扫描结果完全一样，但要多花几秒 I/O 并互相拖慢。拿到缓存就照旧无锁返回。"""
    key = (str(d), source)
    rctime = tree_attr(d, "rctime")
    hit = _LIVE_SCANS.get(key)
    if rctime is not None and hit and hit[0] == rctime:
        return _scan_from_cache(hit[1], source)
    with _live_scan_lock(key):
        # 等锁期间别人可能已经扫完同一版本：再确认一次，不重复扫整棵树。
        rctime = tree_attr(d, "rctime")
        hit = _LIVE_SCANS.get(key)
        if rctime is not None and hit and hit[0] == rctime:
            return _scan_from_cache(hit[1], source)
        try:
            if not stat.S_ISDIR(d.stat().st_mode):
                return []
            children = sorted(d.iterdir())
        except FileNotFoundError:
            return []
        out, cache = [], []
        for sub in children:
            if sub.name.startswith('.'):
                continue
            try:
                if not stat.S_ISDIR(sub.stat().st_mode):
                    continue
            except FileNotFoundError:
                continue
            meta = read_skill_meta(sub / "SKILL.md", strict=True)
            cache.append((sub, _LINKED if sub.is_symlink() else meta))
            if meta:
                out.append({**meta, "source": source})
        if rctime is not None:
            _LIVE_SCANS[key] = (rctime, cache)
        return out


_LINKED: dict = {}   # 缓存里的占位：软链技能每次现读


def _scan_dir(d: Path, source: str, seen: set[str], *, fresh: bool = False) -> list[dict]:
    """展示使用 SWR；去重、文件管理等执行判定显式读取实时目录。"""
    key = (str(ROOT), str(PROD_DIR), str(d), source)
    metas = (_scan_dir_live(d, source) if fresh else
             _SKILL_SNAPSHOTS.get(key, _SKILL_SNAPSHOT_TTL,
                                  lambda: _scan_dir_live(d, source)))
    out = []
    for meta in deepcopy(metas):
        if meta['name'] not in seen:
            seen.add(meta['name'])
            out.append({**meta, 'owner': meta.get('owner') or ''})
    return out


_OWNER_SCANS: dict[str, tuple[float | None, float, list[Path]]] = {}
_OWNER_TTL = 5.0            # 文件系统不给目录 rctime 时（如 /tmp）按秒缓存


def user_owner_dirs() -> list[Path]:
    """已有技能的个人目录（skills-user/.users/<登录名>）。按目录 rctime 缓存。"""
    root = users_root()
    key = str(root)
    rctime = tree_attr(root, 'rctime')
    hit = _OWNER_SCANS.get(key)
    if hit is not None and (hit[0] == rctime if rctime is not None
                            else time.time() - hit[1] < _OWNER_TTL):
        return list(hit[2])
    dirs: list[Path] = []
    try:
        for child in sorted(root.iterdir()):
            if child.name.startswith('.') or not child.is_dir():
                continue
            if _OWNER_RE.fullmatch(child.name):
                dirs.append(child)
    except OSError:
        dirs = []
    _OWNER_SCANS[key] = (rctime, time.time(), dirs)
    return list(dirs)


def _scan_user(seen: set[str], *, fresh: bool = False, actor: str = '') -> list[dict]:
    """扫 skills-user：平铺技能（owner=''）+ 人目录下的技能（owner=<登录名>）。

    actor 非空时只含平铺历史技能与该人的技能；平铺技能对所有身份可见（只读）。"""
    out = []
    for meta in _scan_dir(USER_DIR, 'user', seen, fresh=fresh):
        out.append({**meta, 'owner': ''})
    for owner_dir in user_owner_dirs():
        if actor and owner_dir.name != actor:
            continue
        for meta in _scan_dir(owner_dir, 'user', seen, fresh=fresh):
            out.append({**meta, 'owner': owner_dir.name})
    return out


def scan_skills(*, fresh: bool = False, actor: str = '') -> list[dict]:
    """扫 BUILTIN_DIR + PROD_DIR + USER_DIR → 元信息 list（同名先扫者优先：builtin → prod → user）。

    actor 传登录名时，用户技能只含平铺历史技能与他自己的。"""
    metas: list[dict] = []
    seen: set[str] = set()
    for d, source in ((BUILTIN_DIR, "builtin"), (PROD_DIR, "prod")):
        metas.extend(_scan_dir(d, source, seen, fresh=fresh))
    metas.extend(_scan_user(seen, fresh=fresh, actor=owner_name(actor)))
    return metas


def scan_page_skills(*, fresh: bool = False, actor: str = '') -> list[dict]:
    """生产/用户技能与文件管理共用同一 name 去重顺序。"""
    return [meta for meta in scan_skills(fresh=fresh, actor=actor) if meta["source"] != "builtin"]


def sample_creation_skills(sample_id: str, *, actor: str = '') -> list[dict]:
    """只展示实际保存且声明来源样本的方案，沿用当前身份的技能可见范围。"""
    if not is_job_name(sample_id):
        return []
    return [{'name': m['name'], 'description': m['description'], 'owner': m.get('owner') or ''}
            for m in scan_page_skills(fresh=True, actor=actor)
            if m.get('source_sample') == sample_id and m.get('description') and m.get('body', '').strip()]


def scan_prompt_skills() -> list[dict]:
    """系统只发现内置与生产技能；用户技能不参与冷启动扫描。"""
    seen: set[str] = set()
    return (_scan_dir(BUILTIN_DIR, "builtin", seen)
            + _scan_dir(PROD_DIR, "prod", seen))


def format_skill_metadata(metas: list[dict], tag: str = "available_skills") -> str:
    """系统清单与消息引用共用 XML；仓库内路径相对 cwd。"""
    if not metas:
        return ""
    rows = []
    for meta in metas:
        path = Path(meta["location"])
        location = str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)
        rows.append('  <skill>\n'
                    f'    <name>{escape(meta["name"])}</name>\n'
                    f'    <description>{escape(meta["description"])}</description>\n'
                    f'    <location>{escape(location)}</location>\n'
                    '  </skill>')
    return f'<{tag}>\n' + '\n'.join(rows) + f'\n</{tag}>'


def mentions_skill(text: str, name: str) -> bool:
    """正文是否提到完整 frontmatter name（提到 `x` 不算提到 `x-overseas`）。"""
    boundary = r"[A-Za-z0-9_-]" if name.isascii() else r"[\w-]"
    return bool(name and re.search(r"(?<!" + boundary + ")" + re.escape(name)
                                   + "(?!" + boundary + ")", text or ""))


def referenced_skill_metadata(text: str, disabled: set[str] | None = None,
                              actor: str = '') -> str:
    """按 frontmatter name 匹配用户技能；实际文件位置只取自技能元信息。"""
    metas = []
    try:
        candidates = scan_page_skills(actor=actor)
    except (OSError, ValueError, UnicodeError):
        return ""
    for candidate in candidates:
        if candidate["source"] != "user":
            continue
        name = candidate["name"]
        if not mentions_skill(text, name) or (disabled and name in disabled):
            continue
        sk_md = Path(candidate["location"])
        try:
            with _open_skill_file(sk_md.parent, sk_md.name) as stream:
                raw = stream.read(300 * 1024 + 1)
            if len(raw) > 300 * 1024:
                continue
            meta = _skill_meta_from_text(sk_md, raw.decode("utf-8"))
        except (OSError, ValueError, UnicodeError):
            continue
        if not meta or meta["name"] != name or not meta["description"]:
            continue
        metas.append(meta)
    return format_skill_metadata(metas, "referenced_skills")


def scan_prod_skills() -> list[dict]:
    """生产技能清单；同名内置技能优先，不读取用户库。"""
    seen = {meta["name"] for meta in _scan_dir(BUILTIN_DIR, "builtin", set())}
    return _scan_dir(PROD_DIR, "prod", seen)


def available_skills(actor: str = '') -> list[dict]:
    """前端「技能开关」数据源：当前可用 skill 清单（不注正文）"""
    return [{"name": m["name"], "description": m["description"],
             "core": m["name"] == SKILL_CORE, "kind": m["kind"], "source": m["source"],
             "owner": m.get("owner") or ""}
            for m in scan_skills(actor=actor)]


def production_strategies(*, fresh: bool = False, actor: str = '') -> list[dict]:
    """前端「先选策略」面板数据源：生产技能文件夹 + 用户技能"""
    out: list[dict] = []
    for m in scan_page_skills(fresh=fresh, actor=actor):
        if not m["strategy"]:
            continue
        out.append(_strategy_entry(m))
    out.sort(key=lambda x: (x.get("sort") or 100, x["skill"]["name"]))
    return out


def _display_value(field: dict | None, key: str, values: dict) -> str:
    """字段显示值（对齐前端 displayValue）：select=选项 label；checkbox=勾选出「是」；
    persona=逗号拼接；其余原值。无字段定义时 string 原值/其它转 str。"""
    v = (values or {}).get(key)
    if not field:
        if v is None:
            return ""
        if isinstance(v, (list, tuple)):
            return ", ".join(str(x) for x in v)
        return str(v)
    t = field.get("type")
    if t == "select":
        s = "" if v is None else str(v)
        for o in field.get("options") or []:
            if str(o.get("value")) == s:
                return str(o.get("label") or o.get("value"))
        return s
    if t == "checkbox":
        return "是" if v else ""
    if t == "persona":
        if isinstance(v, (list, tuple)):
            return ", ".join(str(x) for x in v)
        return str(v or "")
    return "" if v is None else str(v)


_TMPL_OPEN_RE = re.compile(r"^\s*\{\{#(\w+)(?:=(\S+))?\}\}\s*$")
_TMPL_CLOSE_RE = re.compile(r"^\s*\{\{/(\w+)(?:=(\S+))?\}\}\s*$")
_TMPL_PLACE_RE = re.compile(r"\{\{(\w+)(\|([^}]*))?\}\}")


def render_template(schema: list[dict], template: str, values: dict) -> str:
    """整行级模板渲染（与前端 renderStrategy 逐条对齐）"""
    fields = {f["key"]: f for f in (schema or []) if isinstance(f, dict) and f.get("key")}
    stack: list[bool] = []
    out: list[str] = []
    for line in (template or "").replace("\r\n", "\n").split("\n"):
        m = _TMPL_OPEN_RE.match(line)
        if m:
            key, want = m.group(1), m.group(2)
            f = fields.get(key)
            v = (values or {}).get(key)
            if want is not None:
                active = ("" if v is None else str(v)) == want
            elif f and f.get("type") == "checkbox":
                active = bool(v)
            else:
                active = _display_value(f, key, values) != ""
            stack.append(active)
            continue
        if _TMPL_CLOSE_RE.match(line):
            if stack:
                stack.pop()
            continue
        if not all(stack):
            continue

        def _sub(mm: re.Match) -> str:
            nonlocal drop
            k, _m, fb = mm.group(1), mm.group(2), mm.group(3)
            dv = _display_value(fields.get(k), k, values or {})
            if dv == "":
                if fb is not None:
                    return fb
                drop = True
                return ""
            return dv

        drop = False
        text = _TMPL_PLACE_RE.sub(_sub, line)
        if drop:
            continue
        out.append(text)
    while out and out[0].strip() == "":
        out.pop(0)
    while out and out[-1].strip() == "":
        out.pop()
    collapsed: list[str] = []
    blanks = 0
    for l in out:
        blanks = blanks + 1 if l.strip() == "" else 0
        if blanks <= 2:
            collapsed.append(l)
    return "\n".join(collapsed)


def _strategy_entry(m: dict) -> dict:
    """skill 元信息 → 策略卡条目（与 production_strategies 同 shape）。"""
    s = m["strategy"] or {}
    return {
        **s,
        "skill": {"name": m["name"], "description": m["description"],
                  "location": m["location"]},
        "schema": m["schema"],
        "template": m["template"] or "",
        "source": m["source"],
        "owner": m.get("owner") or "",
    }


# ── 上传 / 删除（用户上传住 USER_DIR）────────────────────────────────

def _known_names(actor: str = '') -> dict[str, str]:
    """frontmatter name → 实际宿主目录（去重顺序与生产查找一致）。

    actor 传登录名时只含平铺历史技能与该人的技能，其他人的技能解析不到。"""
    out: dict[str, str] = {}
    for m in scan_skills(fresh=True, actor=actor):
        out.setdefault(m["name"], m["location"].rsplit("/SKILL.md", 1)[0])
    return out


def validate_skill_text(text: str, origin: str = "upload", exclude_name: str | None = None,
                        kind: str = "tool") -> dict:
    """校验一份 SKILL.md 正文 → 元信息 dict；不合规抛 ValueError"""
    fm, body = _parse_frontmatter(text)
    name = str(fm.get("name") or "").strip()
    desc = str(fm.get("description") or "").strip()
    if not name:
        raise ValueError("SKILL.md frontmatter 缺 name")
    if not _NAME_RE.fullmatch(name) or name != name.lower():
        raise ValueError(f"skill name 不合规（字母需小写，可含中文、数字和连字符）：{name}")
    if not desc:
        raise ValueError("SKILL.md frontmatter 缺 description")
    raw_strategy = fm.get("strategy")
    if isinstance(raw_strategy, dict) and "id" in raw_strategy:
        raise ValueError("strategy.id 已取消，请删除该字段；技能唯一标识使用 frontmatter name")
    strategy = _norm_strategy(raw_strategy)
    schema = _norm_schema(fm.get("schema"))
    template = str(fm["template"]).strip("\n") if isinstance(fm.get("template"), str) else None
    meta = {"name": name, "description": desc, "body": body, "kind": kind,
            "strategy": strategy, "schema": schema, "template": template}
    if name in _known_names() and name != exclude_name:
        raise ValueError(f"skill 名已存在：{name}")
    return meta


# ── 文件管理（轻量文件管理器：列表 / 读 / 写 / 新建技能）───────────────

def _skill_root(name: str, actor: str = '', *, write: bool = False) -> Path:
    """skill 名 → 宿主目录（去重口径同 scan）。不存在或无权抛 ValueError。

    成员（actor 非空）只能写入自己的目录；团队平铺与生产技能对成员只读。"""
    src = _known_names(actor).get(name)
    if src is None:
        raise ValueError(f"skill 不存在：{name}")
    path = Path(src)
    if path.is_symlink() or not any(path.resolve().is_relative_to(root.resolve()) for root in (USER_DIR, PROD_DIR)):
        raise ValueError('技能目录必须位于用户或生产技能库内')
    if write and actor:
        mine_root = personal_root(actor)
        mine = (mine_root / name).resolve() if mine_root else None
        if mine is None or path.resolve() != mine:
            raise ValueError(f"「{name}」是团队或生产技能，只读；要改先复制到你自己的技能目录")
    return path


def _skill_meta(name: str) -> dict:
    """skill 名 → 元信息（不存在抛 ValueError）。"""
    for m in scan_skills(fresh=True):
        if m["name"] == name:
            return m
    raise ValueError(f"skill 不存在：{name}")


def page_skill_metas(names, *, fresh: bool = False, actor: str = '') -> dict[str, dict]:
    """批量按 frontmatter name 解析生产/用户技能（目录名不参与匹配）：一次扫描覆盖全部名字。

    逐个名字调 `get_page_skill_meta` 会把同一棵技能目录扫成 N 次，而 ceph 上每次扫描都是
    一轮目录元数据往返 + 逐个技能 stat，几十个候选就要几秒；批量入口只扫一次。

    默认走展示快照（`_SKILL_SNAPSHOTS`）：技能新增/下线最多晚一个快照周期生效，技能正文与
    模板改动仍然即时（软链技能每次现读元信息）。派发这类不要求实时的调用用它；改动要立刻
    生效的执行判定传 `fresh=True`。
    缺文件/坏链的技能不会出现在结果里（与单个查询返回 None 同口径）。"""
    remaining = {str(name).strip() for name in names or [] if str(name or '').strip()}
    found: dict[str, dict] = {}
    for meta in scan_page_skills(fresh=fresh, actor=actor):
        if meta["name"] in remaining:
            found[meta["name"]] = meta
            remaining.discard(meta["name"])
            if not remaining:
                break
    return found


def get_page_skill_meta(name: str, actor: str = '') -> dict | None:
    """按 frontmatter name 查生产/用户技能；目录名不参与匹配。改动要立刻可见，现读目录。"""
    if not name:
        return None
    return page_skill_metas([name], fresh=True, actor=actor).get(str(name).strip())


def _require_page_skill(name: str, actor: str = '') -> None:
    """「技能」页开放两个文件夹：生产技能（.muse/skills-prod/）+ 用户技能（.muse/skills-user/）；
    平台管理的 .muse/skills/ 能力技能在仓库里管，页面上不暴露。"""
    loc = _known_names(actor).get(name)
    if loc is None:
        raise ValueError(f"skill 不存在：{name}")
    if not (loc.startswith(str(PROD_DIR)) or loc.startswith(str(USER_DIR))):
        raise ValueError(f"「{name}」是平台管理技能（.muse/skills/），请直接改仓库里的文件")


def skill_file_of(path: Path) -> tuple[Path, str] | None:
    """仓库路径 → (技能目录, 包内相对路径)。只认页面可编辑的两个技能库（用户 + 生产）；
    平台管理的 .muse/skills/ 与库外路径返回 None（由调用方按普通文件处理）。"""
    for root in (USER_DIR, PROD_DIR):
        try:
            inner = path.relative_to(root)
        except ValueError:
            continue
        if len(inner.parts) >= 2:
            return root / inner.parts[0], str(Path(*inner.parts[1:]))
    return None


def _resolve_in_skill(d: Path, rel: str) -> Path:
    from .sandbox import sensitive
    path = Path((rel or '').strip())
    if not str(rel or '').strip() or path.is_absolute() or '..' in path.parts:
        raise ValueError('技能路径必须是包内相对路径')
    p = d / path
    if sensitive(p) or not p.resolve().is_relative_to(d.resolve()):
        raise ValueError('文件不在可访问的技能包内')
    return p


@contextmanager
def _open_skill_file(directory: Path, rel: str, *, write: bool = False):
    path = _resolve_in_skill(directory, rel)
    parts = path.relative_to(directory).parts
    parent = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    tmp = ''
    try:
        for part in parts[:-1]:
            if write:
                try:
                    os.mkdir(part, 0o700, dir_fd=parent)
                except FileExistsError:
                    pass
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            os.close(parent)
            parent = child
        if write:
            tmp = '.save-' + uuid.uuid4().hex
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
        else:
            fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                os.close(fd)
                raise ValueError('技能包只允许普通文件')
        with os.fdopen(fd, 'wb' if write else 'rb') as stream:
            yield stream
        if write:
            os.replace(tmp, parts[-1], src_dir_fd=parent, dst_dir_fd=parent)
            tmp = ''
    finally:
        if tmp:
            os.unlink(tmp, dir_fd=parent)
        os.close(parent)


def list_skill_files(name: str, actor: str = '') -> list[dict]:
    _require_page_skill(name, actor)
    d = _skill_root(name, actor)
    out = []
    for f in sorted(d.rglob("*")):
        if f.is_file() and ".DS_Store" not in f.parts and not f.name.endswith(".pyc"):
            try:
                _resolve_in_skill(d, str(f.relative_to(d)))
                if f.is_symlink():
                    continue
            except ValueError:
                continue
            out.append({"path": str(f.relative_to(d)), "size": f.stat().st_size})
    return out


_MAX_EXPORT = 50 * 1024 * 1024    # 打包下载封顶（正常技能包几百 KB）


def export_skill_zip(name: str, actor: str = '') -> bytes:
    """技能目录 → zip 字节流（页面「打包下载」）。只打页面管得到的两个库；
    软链接、敏感文件、缓存垃圾按文件列表同一口径跳过，打出来的包可直接再上传。"""
    _require_page_skill(name, actor)
    d = _skill_root(name, actor)
    from .sandbox import sensitive
    buf = io.BytesIO()
    total = 0
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        for f in sorted(d.rglob('*')):
            rel = f.relative_to(d)
            if (not f.is_file() or f.is_symlink() or f.suffix == '.pyc'
                    or '.DS_Store' in rel.parts or '__pycache__' in rel.parts):
                continue
            try:
                _resolve_in_skill(d, str(rel))
                if sensitive(f):
                    continue
                with _open_skill_file(d, str(rel)) as stream:
                    data = stream.read(_MAX_EXPORT + 1)
            except (OSError, ValueError):
                continue
            total += len(data)
            if total > _MAX_EXPORT:
                raise ValueError('技能包过大（>50MB），请直接在仓库里取')
            zf.writestr(str(rel), data)
    return buf.getvalue()


def read_skill_file(name: str, rel: str, actor: str = '') -> dict:
    _require_page_skill(name, actor)
    d = _skill_root(name, actor)
    p = _resolve_in_skill(d, rel)
    if not p.is_file():
        raise ValueError(f"文件不存在：{rel}")
    if p.stat().st_size > 300 * 1024:
        raise ValueError("文件太大（>300KB），请直接改仓库文件")
    with _open_skill_file(d, rel) as stream:
        content = stream.read(300 * 1024 + 1)
    if len(content) > 300 * 1024:
        raise ValueError('文件太大（>300KB）')
    return {'path': rel, 'content': content.decode('utf-8', errors='replace')}


@_serialized
def write_skill_file(name: str, rel: str, content: str, actor: str = '') -> dict:
    """技能页保存文件（按技能标识取目录）。成员只能改自己目录里的技能。"""
    _require_page_skill(name, actor)
    return _write_skill_file_at(_skill_root(name, actor, write=True), rel, content)


@_serialized
def write_skill_file_at(directory: Path, rel: str, content: str) -> dict:
    """预览面板保存技能包内文本文件（按目录，不看技能标识）。"""
    return _write_skill_file_at(directory, rel, content)


def _skill_dir_name(directory: Path) -> str:
    """目录里 SKILL.md 现有的 frontmatter name：校验用它排除自身旧名。"""
    try:
        with _open_skill_file(directory, 'SKILL.md') as stream:
            fm, _body = _parse_frontmatter(stream.read(64 * 1024).decode('utf-8', errors='replace'))
        return str(fm.get('name') or '').strip()
    except (OSError, ValueError):
        return ''


def _write_skill_file_at(directory: Path, rel: str, content: str) -> dict:
    """技能包内一个文本文件落盘：SKILL.md 校验 frontmatter（排除自身旧名）、原子替换、
    缓存失效让新 frontmatter 立即生效。"""
    p = _resolve_in_skill(directory, rel)
    if p.is_dir():
        raise ValueError("不能保存到一个目录")
    if p.name == "SKILL.md":
        try:
            validate_skill_text(content, origin="edit", exclude_name=_skill_dir_name(directory),
                                kind="production" if directory.parent == PROD_DIR else "tool")
        except ValueError as e:
            raise ValueError(f"SKILL.md 校验不通过：{e}")
    data = str(content).encode('utf-8')
    if len(data) > 300 * 1024:
        raise ValueError('文件太大（>300KB）')
    with _open_skill_file(directory, rel, write=True) as stream:
        stream.write(data)
    clear_cache()
    return {"path": rel, "size": p.stat().st_size}


def _pick_skill_root(files: dict[str, bytes]) -> tuple[str, dict[str, bytes]]:
    """zip 内容找 SKILL.md → (要剥的前缀, 相对路径→bytes)"""
    norm = {k.replace("\\", "/").lstrip("./"): v for k, v in files.items()}
    if "SKILL.md" in norm:
        return "", norm
    cands = [k for k in norm if k.endswith("/SKILL.md")]
    if len(cands) != 1:
        raise ValueError("zip 内找不到 SKILL.md（需根目录有，或全包恰好一个子文件夹里有）")
    prefix = cands[0].rsplit("/SKILL.md", 1)[0] + "/"
    return prefix, {k[len(prefix):]: v for k, v in norm.items()
                    if k.startswith(prefix) and len(k) > len(prefix)}


_TAKEOVER_LOCK = threading.Lock()   # 串行化「删旧+rename」临界区：并发上传同一技能时
                                      # 两个 rmtree 不能同时拆同一棵目录树（否则 FNF）


def _takeover_move(tmp: Path, final: Path) -> None:
    """tmp → final（同目录 rename，同盘原子）。final 已存在（重传更新/并发上传竞态）
    先删旧再接管；多 worker 部署下删-换窗口可能被另一进程抢先，rename EEXIST 则重试。"""
    with _TAKEOVER_LOCK:
        for _ in range(3):
            try:
                if final.is_symlink() or final.exists():
                    if final.is_dir() and not final.is_symlink():
                        shutil.rmtree(final, ignore_errors=True)
                    else:
                        final.unlink()
                os.rename(tmp, final)
                return
            except FileExistsError:
                continue
        raise ValueError(f"技能目录已存在且接管失败：{final}")


@_serialized
def install_zip(data: bytes, filename: str, owner: str) -> dict:
    """上传技能包（只收 .zip）→ 落 .muse/skills-user/<登录名>/<技能名>/，返回元信息。

    技能的唯一创建入口：一个包一个技能（根目录或唯一子目录里有 SKILL.md）。
    生产技能只能由开发者改仓库文件，这里不再按 frontmatter 分流到 skills-prod。
    """
    who = owner_name(owner)
    if not who:
        raise ValueError("上传技能需要有效登录名")
    if not (filename or "").lower().endswith(".zip"):
        raise ValueError("只支持 .zip：把技能目录（含 SKILL.md）打包后上传，不再支持单 .md")
    if not data:
        raise ValueError("空文件")
    if len(data) > _MAX_UPLOAD:
        raise ValueError("技能包过大（>20MB）")
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValueError("不是合法的 zip 文件")
    files: dict[str, bytes] = {}
    expanded = 0
    for info in zf.infolist():
        if info.is_dir():
            continue
        rel = info.filename.replace("\\", "/")
        if rel.startswith("/") or ".." in rel.split("/") or rel.startswith("__MACOSX"):
            continue
        from .sandbox import sensitive
        if sensitive(Path(rel)) or stat.S_ISLNK(info.external_attr >> 16):
            raise ValueError('技能包包含敏感文件或软链接')
        expanded += info.file_size
        if expanded > _MAX_UPLOAD:
            raise ValueError('技能包解压后超过 20MB')
        files[rel] = zf.read(info)
        if len(files) > _MAX_FILES:
            raise ValueError("zip 内文件过多（>200）")
    if not files:
        raise ValueError("zip 是空的")

    _prefix, files = _pick_skill_root(files)
    text = files["SKILL.md"].decode("utf-8", errors="strict")
    fm0, _ = _parse_frontmatter(text)
    name0 = str(fm0.get("name") or "").strip()
    existing = _known_names().get(name0)
    mine = users_root() / who / name0 if name0 else None
    reupload = bool(existing) and mine is not None and Path(existing).resolve() == mine.resolve()
    meta = validate_skill_text(text, kind="tool",
                               exclude_name=name0 if reupload else None)
    if existing and not reupload:
        raise ValueError(f"技能名已存在：{name0}（团队或生产技能不能被覆盖，换一个名字）")
    final = users_root() / who / meta["name"]
    tmp = users_root() / who / f".{meta['name']}.upload-{uuid.uuid4().hex}"
    try:
        tmp.mkdir(parents=True)
        for rel_p, content in files.items():
            dst = tmp / rel_p
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(content)
        _takeover_move(tmp, final)
    except Exception:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    clear_cache()
    m = read_skill_meta(final / "SKILL.md")
    assert m is not None
    return {**m, "kind": "tool", "source": "user", "owner": who,
            "location": str(final / "SKILL.md"), "updated": reupload}


@_serialized
def remove_skill(name: str, actor: str = '') -> None:
    """删 skill：生产技能不可删；团队平铺与个人技能只有开发者能删，成员只能删自己的。"""
    src = str(_skill_root(name, actor, write=True))
    if not src.startswith(str(USER_DIR) + "/"):
        if src.startswith(str(PROD_DIR) + "/"):
            raise ValueError(f"「{name}」是生产技能（.muse/skills-prod/），不再支持页面删除，请到仓库删目录")
        raise ValueError(f"「{name}」是平台管理技能（.muse/skills/），请直接改仓库里的文件")
    shutil.rmtree(src, ignore_errors=True)
    clear_cache()


def list_prod_skills() -> list[dict]:
    """「技能」页数据源：只列 .muse/skills-prod/（不扫能力技能，慢文件系统友好）。"""
    return [{"name": m["name"], "description": m["description"],
             "core": m["name"] == SKILL_CORE, "kind": "production", "source": "prod",
             "owner": ""}
            for m in scan_prod_skills()]


def list_user_skills(actor: str = '') -> list[dict]:
    """「技能」页数据源：用户技能（团队平铺 + 本人）；团队平铺只读，本人的可改可删。"""
    return [{"name": m["name"], "description": m["description"],
             "core": m["name"] == SKILL_CORE, "kind": m["kind"], "source": "user",
             "owner": m.get("owner") or ""}
            for m in scan_page_skills(actor=actor) if m["source"] == "user"]


