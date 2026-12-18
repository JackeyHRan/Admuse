"""子权限目录与求值引擎（单机自托管版）。

配置源：
- 角色/停用/子权限/端点与外部资源：`.studio-private/access.json`（缺失时全部用默认值）
- 开发模式资格与个人暂停开关：`.studio-private/dev_mode_users.txt`

单用户本机部署下默认全部放行；多人部署可在 access.json 的 `permissions` 段按子权限
配置 mode（all/dev/allowlist/admin/off）与 allow/deny 名单。
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import user_config

MODES = ("all", "dev", "allowlist", "admin", "off")
MODE_SET = frozenset(MODES)
_MAX_USERS_PER_LIST = 500


@dataclass(frozen=True)
class SubPermissionSpec:
    key: str
    label: str
    group: str
    group_label: str
    desc: str
    default_mode: str
    default_allow: tuple[str, ...] = ()
    legacy_access_field: str = ""
    owner_implies_dev: bool = False
    service_bypass: bool = True


SUB_PERMISSIONS: tuple[SubPermissionSpec, ...] = (
    SubPermissionSpec(
        key="canvas", label="节点画布", group="canvas", group_label="创作与画布",
        desc="访问与使用节点画布（新建/编辑/节点生成/画布 Agent）；关闭后拒绝 /api/canvas*。",
        default_mode="all",
    ),
    SubPermissionSpec(
        key="canvas_team", label="画布团队共享", group="canvas", group_label="创作与画布",
        desc="查看、编辑全部画布并引用全部工单；无此权限时仅限本人创建的画布与工单。",
        default_mode="all",
    ),
    SubPermissionSpec(
        key="jobs", label="工单库与编辑", group="production", group_label="生产工作台",
        desc="访问工单列表（/api/jobs）及工单/样本的编辑、采纳、保存、删除等写操作。",
        default_mode="all",
    ),
    SubPermissionSpec(
        key="sessions_team", label="全部会话与分组", group="production", group_label="生产工作台",
        desc="查看他人会话与关联媒体，创建 API 分组会话；无此权限时仅见本人前台会话。",
        default_mode="all",
    ),
    SubPermissionSpec(
        key="skills_manage", label="团队技能管理", group="assets", group_label="资产与扩展",
        desc="查看、编辑与删除团队共享技能及他人技能；无此权限时仅可读写个人目录。",
        default_mode="all",
    ),
    SubPermissionSpec(
        key="personas_admin", label="跨工单人设管理", group="assets", group_label="资产与扩展",
        desc="跨工单修改人设库档案（人设图、标签、参考音色等）。",
        default_mode="all",
    ),
)

SPEC_BY_KEY: dict[str, SubPermissionSpec] = {spec.key: spec for spec in SUB_PERMISSIONS}


def access_path() -> Path:
    return user_config.PRIVATE_ROOT / "access.json"


def audit_path() -> Path:
    return user_config.PRIVATE_ROOT / "permission-audit.jsonl"


def _norm_user(raw: str | None) -> str:
    return str(raw or "").strip().lower()


def _valid_user(raw: str | None) -> str:
    return user_config.user_id(str(raw or "").strip()).lower()


def _clean_user_list(values: Any, *, strict: bool = False) -> list[str]:
    if values is None:
        return []
    if not isinstance(values, (list, tuple, set)):
        if strict:
            raise ValueError("用户名单必须是数组")
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in values:
        text = str(item or "").strip()
        if not text:
            continue
        try:
            uid = user_config.user_id(text).lower()
        except ValueError:
            if strict:
                raise ValueError(f"无效的用户名：{text}") from None
            continue
        if uid not in seen:
            seen.add(uid)
            out.append(uid)
    if strict and len(out) > _MAX_USERS_PER_LIST:
        raise ValueError(f"单条名单最多 {_MAX_USERS_PER_LIST} 个账号")
    return sorted(out)


def _read_access() -> dict[str, Any]:
    try:
        raw = user_config.read_config(access_path())
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


def _rule_of(spec: SubPermissionSpec, access: dict[str, Any]) -> dict[str, Any]:
    perms_raw = access.get("permissions")
    entry = perms_raw.get(spec.key) if isinstance(perms_raw, dict) else None
    has_entry = isinstance(entry, dict)
    raw_mode = str(entry.get("mode") or "").strip().lower() if has_entry else ""
    mode = raw_mode if raw_mode in MODE_SET else spec.default_mode
    deny = _clean_user_list(entry.get("deny")) if has_entry else []
    if spec.legacy_access_field:
        allow = _clean_user_list(access.get(spec.legacy_access_field))
    elif has_entry and "allow" in entry:
        allow = _clean_user_list(entry.get("allow"))
    else:
        allow = sorted(spec.default_allow)
    default_allow = sorted(spec.default_allow)
    is_default = (
        mode == spec.default_mode
        and not deny
        and (True if spec.legacy_access_field else allow == default_allow)
        and (not has_entry or (mode == spec.default_mode and not deny))
    )
    return {
        "mode": mode,
        "allow": allow,
        "deny": deny,
        "is_default": is_default,
    }


def _evaluate_with(
    user: str | None,
    spec: SubPermissionSpec,
    access: dict[str, Any],
    *,
    auth_method: str = "",
    owners_set: set[str] | None = None,
    disabled_set: set[str] | None = None,
    dev_allowed: frozenset[str] | None = None,
    dev_off: frozenset[str] | None = None,
) -> tuple[bool, str]:
    method = str(auth_method or "").strip().lower()
    if method == "service" and spec.service_bypass:
        return True, "service"
    clean = _norm_user(user)
    if not clean:
        return False, "unauthenticated"
    try:
        user_config.user_id(clean)
    except ValueError:
        return False, "invalid_user"
    dis = disabled_set if disabled_set is not None else set(_clean_user_list(access.get("disabled")))
    if clean in dis:
        return False, "disabled"
    rule = _rule_of(spec, access)
    mode = rule["mode"]
    allow = set(rule["allow"])
    deny = set(rule["deny"])
    if mode == "off":
        return False, "off"
    if clean in deny:
        return False, "denied"
    own = owners_set if owners_set is not None else set(_clean_user_list(access.get("owners")))
    if dev_allowed is None or dev_off is None:
        dev_allowed, dev_off = user_config._read_dev_mode_file()
    is_owner = clean in own
    is_paused = clean in dev_allowed and clean in dev_off
    is_dev = (clean in dev_allowed and clean not in dev_off) or (method == "local" and not is_paused)
    if mode == "all":
        return True, "all"
    if mode == "dev":
        if clean in allow:
            return True, "allow"
        if is_dev:
            return True, "dev"
        if spec.owner_implies_dev and is_owner and not is_paused:
            return True, "admin"
        return False, "need_dev"
    if mode == "allowlist":
        return (True, "allow") if clean in allow else (False, "not_in_allowlist")
    if mode == "admin":
        if is_owner:
            return True, "admin"
        if clean in allow:
            return True, "allow"
        return False, "need_admin"
    return False, "off"


def evaluate(user: str | None, perm_key: str, *, auth_method: str = "") -> tuple[bool, str]:
    spec = SPEC_BY_KEY.get(perm_key)
    if spec is None:
        raise ValueError(f"未知的子权限：{perm_key}")
    return _evaluate_with(user, spec, _read_access(), auth_method=auth_method)


def can(user: str | None, perm_key: str, *, auth_method: str = "") -> bool:
    allowed, _source = evaluate(user, perm_key, auth_method=auth_method)
    return allowed


def effective_map(user: str | None, *, auth_method: str = "") -> dict[str, bool]:
    """一次读取配置，返回当前用户的全量子权限生效布尔表（用于 /api/me）。"""
    access = _read_access()
    owners_set = set(_clean_user_list(access.get("owners")))
    disabled_set = set(_clean_user_list(access.get("disabled")))
    dev_allowed, dev_off = user_config._read_dev_mode_file()
    return {
        spec.key: _evaluate_with(
            user,
            spec,
            access,
            auth_method=auth_method,
            owners_set=owners_set,
            disabled_set=disabled_set,
            dev_allowed=dev_allowed,
            dev_off=dev_off,
        )[0]
        for spec in SUB_PERMISSIONS
    }
