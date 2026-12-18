"""公共模型配置；复用文件指纹缓存，修改后下次读取生效。"""
from __future__ import annotations

import os
import re
from pathlib import Path
from urllib.parse import urlsplit

from .common import SESSION_GROUPS, read_json

# 子 Agent 会话（group=api）只跑这几类模型：前台人工对话用的 opus / GPT 系列思考长、单价高，
# 无人值守批量并发下被继承会把额度烧穿，也会撞网关限流。
SUBAGENT_FAMILIES = ("deepseek", "glm", "qwen")


def model_family(upstream: str | None) -> str:
    """上游模型名的家族前缀：glm-5.3-flash → glm，qwen3.8-27b → qwen，DeepSeek-V3.2 → deepseek。"""
    found = re.match(r"[a-z]+", str(upstream or "").strip().lower())
    return found.group(0) if found else ""


def subagent_model_allowed(cfg: dict | None) -> bool:
    return bool(cfg) and model_family(cfg.get("model")) in SUBAGENT_FAMILIES


def load_public_models() -> tuple[dict[str, dict], str, dict[str, dict[str, list[str]]]]:
    """模型配置：优先 `models.json`（本地私有，不提交），缺省读随包分发的 `models.example.json`。

    路径可用 STUDIO_LLM_CONFIG 覆盖。条目字段同 example：label/base/model、key 或 key_env、
    contextWindow/maxTokens、image/video/mid_convo_system、api(chat|responses) 等。"""
    configured = os.environ.get("STUDIO_LLM_CONFIG")
    if configured:
        path = Path(configured)
    else:
        path = Path(__file__).with_name("models.json")
        if not path.exists():
            path = Path(__file__).with_name("models.example.json")
    config = read_json(path, strict=True)
    if not isinstance(config, dict) or not isinstance(config.get("models"), dict) or not config["models"]:
        raise ValueError("公共模型配置的 models 必须为非空对象")
    default = config.get("default")
    if not isinstance(default, str) or default not in config["models"]:
        raise ValueError("公共模型配置的 default 必须指向已配置模型")
    routing_models = config.get("routing_models", {})
    if not isinstance(routing_models, dict) or config["models"].keys() & routing_models.keys():
        raise ValueError("routing_models 必须为对象，且不能与公共模型重名")
    entries = {**config["models"], **routing_models}
    routes = config.get("session_routes", {})
    if not isinstance(routes, dict):
        raise ValueError("session_routes 必须为按分组配置的对象")
    for group, pools in routes.items():
        if group not in SESSION_GROUPS or group == "front" or not isinstance(pools, dict):
            raise ValueError("会话分流只能配置非前台分组，分组内容必须为对象")
        for source, pool in pools.items():
            if (not isinstance(source, str) or not source.strip()
                    or not isinstance(pool, list) or not pool
                    or any(not isinstance(key, str) or not key.strip() for key in pool)
                    or len(set(pool)) != len(pool)):
                raise ValueError("会话分流必须使用非空模型名和不重复的非空候选数组")
            for key in [source, *pool]:
                if key not in entries and not re.fullmatch(r"user:[A-Za-z0-9][A-Za-z0-9_.-]{0,63}:[A-Za-z0-9][A-Za-z0-9_.-]{0,95}", key):
                    raise ValueError(f"会话分流模型 {key} 不存在或不是规范个人模型名")
    for key, entry in entries.items():
        if not key or key.startswith("user:") or not isinstance(entry, dict):
            raise ValueError("公共模型必须使用非空模型名，不能使用 user: 前缀")
        if any(field.startswith("_") for field in entry):
            raise ValueError("公共模型不能设置内部执行字段")
        for field in ("label", "base", "model"):
            if not isinstance(entry.get(field), str) or not entry[field].strip():
                raise ValueError(f"公共模型 {key} 的 {field} 必须为非空字符串")
        endpoint = urlsplit(entry["base"])
        if endpoint.scheme not in ("http", "https") or not endpoint.hostname or endpoint.username or endpoint.password:
            raise ValueError(f"公共模型 {key} 的 base 必须为不含凭据的 HTTP(S) 地址")
        for field in ("contextWindow", "maxTokens"):
            value = entry.get(field)
            if field == "maxTokens" and value is None:
                continue
            if type(value) is not int or value <= 0:
                raise ValueError(f"公共模型 {key} 的 {field} 必须为正整数")
        for field in ("key", "key_env", "reasoning_effort"):
            if entry.get(field) is not None and not isinstance(entry[field], str):
                raise ValueError(f"公共模型 {key} 的 {field} 必须为字符串")
        for field in ("image", "video", "stream_only", "reasoning_via_object", "mid_convo_system"):
            if entry.get(field) is not None and type(entry[field]) is not bool:
                raise ValueError(f"公共模型 {key} 的 {field} 必须为布尔值")
        inline = entry.get("video_inline_mb")
        if inline is not None and (type(inline) is not int or not 1 <= inline <= 512):
            raise ValueError(f"公共模型 {key} 的 video_inline_mb 必须是 1–512 的整数")
        if entry.get("thinking") is not None and not isinstance(entry["thinking"], dict):
            raise ValueError(f"公共模型 {key} 的 thinking 必须为对象")
        if entry.get("api", "chat") not in ("chat", "responses"):
            raise ValueError(f"公共模型 {key} 的 api 只支持 chat 或 responses")
    env_model = os.environ.get("STUDIO_LLM_MODEL")
    env_base = os.environ.get("STUDIO_LLM_BASE")
    for entry in entries.values():
        if env_base:
            entry["base"] = env_base
        if env_model:
            entry["model"] = entry["label"] = env_model
    for key in routing_models:
        entries[key]["_routing_only"] = True
    return entries, default, routes
