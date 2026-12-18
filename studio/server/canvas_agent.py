"""Canvas-bound Agent authority, turn context, and flat-schema tool executors."""
from __future__ import annotations

import hashlib
import json
import math
import re
import time
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import canvas_layout, canvas_projects, common, execution, store, tasks, user_config


class CanvasToolError(Exception):
    """Tool-level business/validation error mapped by agent.py to _ToolFailure."""


@dataclass(frozen=True)
class CanvasBinding:
    cid: str
    sid: str
    actor: str
    restricted: bool
    session_job: Path
    name: str

    def system_section(self) -> str:
        """Static system prompt section (prompt-cache stable; volatile state rides in user parts)."""
        safe_name = re.sub(r'["<>\r\n]+', " ", str(self.name or "未命名画布")).strip()[:80] or "未命名画布"
        return (
            f'<canvas_context cid="{self.cid}" name="{safe_name}">\n'
            "本会话绑定了节点画布（页面右侧那张），节点画布是唯一真源：你产出的每张图、每段视频/音频、每条成片都必须通过 canvas_mutate 落成画布节点并连线，禁止只留在工单或草稿目录里。\n"
            "工单目录里的分镜脚本（<工单号>.py）是渲染输入，不是本会话的节点画布；写分镜脚本不能替代 canvas_mutate 建节点，回复用户时也不要把它叫作“画布”。\n"
            "不要用 bash/write/edit 修改 canvas.json；只用 canvas_read / canvas_mutate / canvas_layout / canvas_generate。\n"
            "先用 canvas_mutate 搭蓝图（0 成本，不生成）；用户确认或明确要求后再 canvas_generate。外部付费模型（Seedance、GPT-Image、Kling、Suno）需 confirm_paid=true。\n"
            "每次写操作带新的 idempotency_key；同一操作重试用同一个 key。\n"
            "端口矩阵：image→image/video.ref(≤9)；image→video.first_frame(1)；audio→video/audio.audio_ref(1)；video/imported_film/film→smart_film.shots(≤64，按连线顺序成片)；audio→smart_film.bgm(≤4)/vo(1)。\n"
            "若用 submit_job/vk 产出了整单，务必用 canvas_mutate 的 import_job 把结果带回画布。\n"
            "</canvas_context>"
        )


# ── Constants & Schemas ───────────────────────────────────────────────

_IDEMPOTENCY_RE = re.compile(r"^[A-Za-z0-9_.:-]{6,96}\Z")
_REF_RE = re.compile(r"^\$[A-Za-z0-9_]{1,40}\Z")
_NODE_MENTION_RE = re.compile(r"@节点[:：]\s*([A-Za-z0-9][A-Za-z0-9_.:-]{0,63})")

_MAX_OPS = 200
_MAX_CANVAS_NODES = 600
_MAX_AGENT_RECEIPTS = 100
_MAX_RESULT_BYTES = 12 * 1024
_MAX_TURN_CONTEXT_BYTES = 3072

_VALID_SECTION_KINDS = frozenset({"character", "scene", "storyboard", "shots", "audio", "film", "custom"})
_VALID_TINTS = frozenset({"neutral", "blue", "violet", "green", "amber"})
_DEFAULT_SECTION_TINT = {
    "character": "violet",
    "scene": "blue",
    "storyboard": "blue",
    "shots": "neutral",
    "audio": "green",
    "film": "amber",
    "custom": "neutral",
}
_DEFAULT_SECTION_TITLE = {
    "character": "角色设定区",
    "scene": "场景设定区",
    "storyboard": "分镜画面区",
    "shots": "镜头视频区",
    "audio": "配乐配音区",
    "film": "成片包装区",
    "custom": "自定义分区",
}
_VALID_IMAGE_ROLES = frozenset({"character", "scene", "storyboard", "prop", "frame"})
_VALID_AUDIO_MODES = frozenset({"bgm_library", "bgm_generate", "tts", "upload"})
_VALID_MUSIC_MODELS = frozenset({"", "acestep", "suno"})
_VALID_TTS_ENGINES = frozenset({"volcano", "qwen3"})
_VALID_VOCAL_GENDERS = frozenset({"", "m", "f"})
_VALID_HANDLES = frozenset({"ref", "first_frame", "audio_ref", "shots", "bgm", "vo"})
_SINGLE_CAP_HANDLES = frozenset({"first_frame", "audio_ref", "vo"})
_VALID_ADD_TYPES = frozenset({"image", "video", "audio", "smart_film"})

_PREFIX_BY_TYPE = {
    "section": "sec",
    "image": "img",
    "video": "vid",
    "audio": "aud",
    "smart_film": "film",
    "imported_film": "film",
    "film": "film",
}
_TYPE_LABEL_CN = {
    "section": "分区",
    "image": "图片",
    "video": "视频",
    "audio": "音频",
    "smart_film": "智能成片",
    "imported_film": "导入成片",
    "film": "导入成片",
}

_WHITELIST_BY_TYPE: dict[str, frozenset[str]] = {
    "section": frozenset({"title", "section_kind", "tint", "collapsed"}),
    "image": frozenset({"title", "draft_prompt", "model", "aspect", "image_role", "shot_code"}),
    "video": frozenset({"title", "draft_prompt", "model", "aspect", "duration", "dialogue_text", "shot_code"}),
    "audio": frozenset({
        "title", "audio_mode", "draft_prompt", "music_model", "instrumental",
        "lyrics", "vocal_gender", "tts_engine", "voice_type", "voice_label",
        "tts_speed", "duration",
    }),
    "smart_film": frozenset({
        "title", "film_aspect", "transition", "subtitles_enabled", "subtitle_style",
        "keep_source_audio", "bgm_level_dbfs", "trim_breath", "muted_shots",
        "shot_trims", "shot_order",
    }),
    "imported_film": frozenset({"title"}),
    "film": frozenset({"title"}),
}

_FORBIDDEN_DATA_KEYS = frozenset({
    "job_id", "slot_id", "session_id", "pending_agent_op", "last_task_id", "last_task_summary",
    "asset_file", "asset_sha256", "audio_file", "audio_sha256", "remote_url",
    "persona_id", "bgm_id", "bgm_name", "bgm_artist", "bgm_mood", "audio_duration",
    "provenance", "origin", "width", "height", "source_job_id",
    "pinned_take_id", "pinned_version_key",
})

_PAID_EXTERNAL = {
    "video": frozenset({"sd25", "sd20-fast"}),
    "image": frozenset({"GPT-Image-2.5-Flare", "Kling-Image-4.0"}),
    "audio_music_model": frozenset({"suno"}),
}


def _fn(name: str, description: str, properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
            },
        },
    }


OP_ITEM: dict[str, Any] = {
    "type": "object",
    "properties": {
        "op": {
            "type": "string",
            "enum": [
                "add_section", "add_node", "update_node", "remove_node",
                "connect", "disconnect", "import_job",
            ],
        },
        "ref": {
            "type": "string",
            "pattern": r"^\$[A-Za-z0-9_]{1,40}$",
            "description": "新建对象的临时引用名，如 $hero",
        },
        "id": {
            "type": "string",
            "description": "已有节点 id 或本批 $ref（update_node / remove_node）",
        },
        "type": {
            "type": "string",
            "enum": ["image", "video", "audio", "smart_film"],
        },
        "kind": {
            "type": "string",
            "enum": ["character", "scene", "storyboard", "shots", "audio", "film", "custom"],
        },
        "title": {"type": "string", "maxLength": 60},
        "section": {
            "type": "string",
            "description": "所属分区 id 或 $ref；传空字符串 \"\" 表示移出分区",
        },
        "data": {
            "type": "object",
            "description": "按节点类型的白名单字段（禁止传 job_id/asset_file 等服务端或素材字段）",
        },
        "from": {
            "type": "object",
            "description": "库素材/文件/抽帧来源：{persona_id, view} | {bgm_id} | {prod_id} | {voice_id} | {file} | {frame:{source, timestamp_s}}",
        },
        "position": {
            "type": "object",
            "properties": {"x": {"type": "number"}, "y": {"type": "number"}},
        },
        "source": {"type": "string"},
        "target": {"type": "string"},
        "handle": {
            "type": "string",
            "enum": ["ref", "first_frame", "audio_ref", "shots", "bgm", "vo"],
        },
        "job": {"type": "string", "description": "import_job：工单号或工单链接"},
        "mode": {
            "type": "string",
            "enum": ["film", "expand"],
            "description": "import_job：film=作为成片节点引用；expand=拆成分区化节点管线",
        },
    },
    "required": ["op"],
}

CANVAS_TOOL_SCHEMAS: list[dict[str, Any]] = [
    _fn(
        "canvas_read",
        "读取本会话绑定画布：概要/节点详情/生成状态/资产库检索。只读、0 成本。",
        {
            "view": {
                "type": "string",
                "enum": ["summary", "nodes", "status", "library"],
                "description": "summary=分区+节点+连线概览；nodes=指定节点完整字段；status=生成状态与批次；library=检索人设/BGM/商品/音色库",
            },
            "node_ids": {"type": "array", "items": {"type": "string"}, "maxItems": 50},
            "library_kind": {"type": "string", "enum": ["persona", "bgm", "prod", "voice"]},
            "query": {"type": "string"},
            "limit": {"type": "integer", "minimum": 1, "maximum": 30},
        },
        ["view"],
    ),
    _fn(
        "canvas_mutate",
        "一次调用批量编辑画布蓝图（分区、节点、连线、库素材、抽帧、导入工单），默认 0 成本不生成。"
        "新建对象用 ref（以 $ 开头）互相引用；写入是幂等的：同一 idempotency_key 重放返回原结果。",
        {
            "idempotency_key": {"type": "string", "pattern": r"^[A-Za-z0-9_.:-]{6,96}$"},
            "ops": {"type": "array", "minItems": 1, "maxItems": _MAX_OPS, "items": OP_ITEM},
            "layout": {
                "type": "string",
                "enum": ["append", "auto", "none"],
                "description": "append=只给新节点排版、不动已有布局（默认）；auto=整张画布自动排版；none=使用 ops 里的 position",
            },
            "run": {
                "type": "boolean",
                "description": "true=提交后立即按拓扑波次生成本次新增/修改的可生成节点（会消耗算力）；默认 false",
            },
            "confirm_paid": {"type": "boolean"},
        },
        ["idempotency_key", "ops"],
    ),
    _fn(
        "canvas_layout",
        "自动排版（不改内容，0 成本）。scope=all 整张画布；section 只重排一个分区并推开重叠；nodes 只重排指定节点。",
        {
            "idempotency_key": {"type": "string", "pattern": r"^[A-Za-z0-9_.:-]{6,96}$"},
            "scope": {"type": "string", "enum": ["all", "section", "nodes"]},
            "section_id": {"type": "string"},
            "node_ids": {"type": "array", "items": {"type": "string"}, "maxItems": 200},
        },
        ["idempotency_key", "scope"],
    ),
    _fn(
        "canvas_generate",
        "按拓扑波次生成画布节点（图片/视频/配乐/配音/智能成片）。preflight=true 只做预检与费用分类、0 成本。",
        {
            "idempotency_key": {"type": "string", "pattern": r"^[A-Za-z0-9_.:-]{6,96}$"},
            "targets": {
                "type": "array",
                "items": {"type": "string"},
                "maxItems": 100,
                "description": "节点或分区 id；scope=film 时传 1 个智能成片节点",
            },
            "scope": {
                "type": "string",
                "enum": ["nodes", "upstream", "film", "all"],
                "description": "nodes=只生成这些节点；upstream=连同其上游缺失节点；film=成片节点的整条上游并在最后合成成片；all=整张画布",
            },
            "mode": {
                "type": "string",
                "enum": ["missing", "regenerate"],
                "description": "missing=只补缺/改过提示词的（默认）；regenerate=强制重生成",
            },
            "preflight": {"type": "boolean"},
            "confirm_paid": {"type": "boolean"},
            "wait_s": {
                "type": "integer",
                "minimum": 0,
                "maximum": 600,
                "description": "最多等待秒数；0=提交后立即返回（推荐，状态实时显示在画布上）",
            },
        },
        ["idempotency_key", "scope"],
    ),
]

TOOL_SCHEMAS = CANVAS_TOOL_SCHEMAS
TOOL_NAMES = frozenset({"canvas_read", "canvas_mutate", "canvas_layout", "canvas_generate"})


# ── Authority & Trusted ACL ───────────────────────────────────────────

def resolve_binding(sid: str, fsb) -> CanvasBinding | None:
    """Resolve canvas binding enforcing all 5 server-side authority invariants."""
    sid_s = str(sid or "").strip()
    if not sid_s or not common.SID_RE.fullmatch(sid_s):
        return None
    if fsb is None or getattr(fsb, "group", "") != "front":
        return None
    sd = common.session_dir(sid_s)
    if sd is None or not sd.is_dir() or common.session_group_of(sd) != "front":
        return None

    meta = common.read_json(sd / "meta.json")
    if not isinstance(meta, dict):
        return None
    # Invariant 5: canvas sessions never bind a node job
    if str(meta.get("job") or "").strip():
        return None

    raw_cid = str(meta.get("canvas_id") or "").strip()
    if not raw_cid:
        return None
    try:
        cid = canvas_projects._valid_cid(raw_cid)
        doc = canvas_projects._read_canvas_doc(cid)
    except canvas_projects.CanvasError:
        return None

    # Invariant 3: server-owned confirmation in canvas.json.session_ids
    session_ids = doc.get("session_ids") or []
    if sid_s not in session_ids:
        return None

    # Invariant 4: actor & restricted from trusted execution record (aligned strictly with auth_method)
    actor = str(getattr(fsb, "user", "") or "").strip()
    if not actor:
        return None
    rec = getattr(fsb, "record", None)
    auth_method = str((rec if isinstance(rec, dict) else {}).get("auth_method") or "").strip().lower()
    from . import permissions
    eff_auth = auth_method
    if not eff_auth and execution._is_service(actor, auth_method):
        eff_auth = "service"
    if not permissions.can(actor, "canvas", auth_method=eff_auth):
        return None
    restricted = not permissions.can(actor, "canvas_team", auth_method=eff_auth)
    try:
        canvas_projects._check_canvas_access(doc, actor, restricted)
    except canvas_projects.CanvasError:
        return None

    return CanvasBinding(
        cid=cid,
        sid=sid_s,
        actor=actor,
        restricted=restricted,
        session_job=Path(fsb.job),
        name=str(doc.get("name") or "未命名画布"),
    )


def _trusted_allowed_jobs(actor: str, doc: dict[str, Any] | None, *, session_job_name: str = "") -> set[str]:
    """Trusted verified job set for restricted members (excludes unverified client meta.job and text-scraped jobs)."""
    out: set[str] = set()
    if session_job_name and canvas_projects.actor_owns_job(session_job_name, actor, canvas_doc=doc):
        out.add(session_job_name)
    if isinstance(doc, dict) and str(doc.get("owner") or "").strip() == actor:
        for jid, info in (doc.get("jobs") or {}).items():
            if isinstance(info, dict) and str(info.get("owner") or "").strip() == actor:
                out.add(str(jid))
    out |= canvas_projects._actor_canvas_jobs(actor)
    out |= canvas_projects._actor_session_jobs(actor)
    return out


# ── Per-Turn User Context Block ───────────────────────────────────────

def _extract_mentioned_node_ids(text: str, nodes_by_id: dict[str, dict[str, Any]]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for m in _NODE_MENTION_RE.finditer(text or ""):
        raw = m.group(1)
        cand = raw
        if cand not in nodes_by_id and cand[-1:] in (".", ":"):
            cand = cand[:-1]
        if cand in nodes_by_id and cand not in seen:
            seen.add(cand)
            out.append(cand)
    return out


def _has_node_output(node: dict[str, Any], h: dict[str, Any]) -> bool:
    data = node.get("data") or {}
    return bool(
        h.get("active_file")
        or h.get("audio_url")
        or data.get("asset_file")
        or data.get("audio_file")
        or data.get("remote_url")
    )


def _format_node_detail_line(
    node: dict[str, Any],
    h: dict[str, Any],
    edges: list[dict[str, Any]],
    all_nodes: list[dict[str, Any]],
) -> str:
    nid = str(node.get("id") or "")
    ntype = str(node.get("type") or "video")
    data = node.get("data") or {}
    tlabel = _TYPE_LABEL_CN.get(ntype, ntype)
    title = str(data.get("title") or nid).strip()[:40]
    status = str(h.get("status") or "idle")
    parts: list[str] = []

    if ntype == "section":
        kind = str(data.get("section_kind") or "custom")
        kids = [str(n.get("id") or "") for n in all_nodes if n.get("parentId") == nid]
        parts.append(f"kind={kind}")
        parts.append(f"包含 {len(kids)} 节点({','.join(kids[:10])}{'…' if len(kids) > 10 else ''})")
        return f"- {nid}（{tlabel}·{title}）{' · '.join(parts)}"

    if data.get("image_role"):
        parts.append(f"role={data['image_role']}")
    if data.get("shot_code"):
        parts.append(str(data["shot_code"]))
    parts.append(status)

    if ntype == "video":
        if data.get("model"):
            parts.append(str(data["model"]))
        if data.get("duration") is not None:
            parts.append(f"{data['duration']:g}s" if isinstance(data["duration"], (int, float)) else f"{data['duration']}s")
        if data.get("aspect"):
            parts.append(str(data["aspect"]))
    elif ntype == "image":
        if data.get("model") and not data.get("asset_file"):
            parts.append(str(data["model"]))
        if data.get("aspect"):
            parts.append(str(data["aspect"]))
    elif ntype == "audio":
        if data.get("audio_mode"):
            parts.append(str(data["audio_mode"]))
        if data.get("music_model"):
            parts.append(str(data["music_model"]))
        if data.get("voice_label") or data.get("voice_type"):
            parts.append(str(data.get("voice_label") or data.get("voice_type")))
    elif ntype == "smart_film":
        if data.get("film_aspect"):
            parts.append(str(data["film_aspect"]))
        rd = h.get("smart_film_readiness") or {}
        if rd:
            parts.append(f"就绪 {rd.get('ready_shots', 0)}/{rd.get('total_shots', 0)}")

    out_file = h.get("active_file") or data.get("asset_file") or data.get("audio_file") or h.get("audio_url") or data.get("remote_url")
    if out_file:
        parts.append(f"产物 {str(out_file)[:90]}")
    if data.get("job_id"):
        parts.append(f"工单 {data['job_id']}")

    incoming = [e for e in edges if e.get("target") == nid]
    if incoming:
        in_str = ",".join(f"{e.get('targetHandle') or 'ref'}←{e.get('source')}" for e in incoming[:6])
        if len(incoming) > 6:
            in_str += f",+{len(incoming) - 6}"
        parts.append(f"上游 {in_str}")

    prompt = str(data.get("draft_prompt") or "").strip().replace("\n", " ")
    if prompt:
        parts.append(f"提示词「{prompt[:90]}{'…' if len(prompt) > 90 else ''}」")
    if h.get("error"):
        parts.append(f"报错:{str(h['error'])[:80]}")

    return f"- {nid}（{tlabel}·{title}）{' · '.join(parts)}"


def _format_compact_node_token(node: dict[str, Any], h: dict[str, Any]) -> str:
    nid = str(node.get("id") or "")
    ntype = str(node.get("type") or "video")
    data = node.get("data") or {}
    title = str(data.get("title") or "").strip()[:20]
    role_shot = str(data.get("shot_code") or data.get("image_role") or data.get("audio_mode") or "")
    status = str(h.get("status") or "idle")
    model = str(data.get("model") or data.get("music_model") or data.get("tts_engine") or "")
    aspect = str(data.get("aspect") or data.get("film_aspect") or "")
    has_out = "有产物" if _has_node_output(node, h) else "无产物"
    bits = [nid, ntype, title]
    if role_shot:
        bits.append(role_shot)
    bits.append(status)
    if model:
        bits.append(model)
    if aspect:
        bits.append(aspect)
    bits.append(has_out)
    return "|".join(bits)


def prepare_turn_context(
    sid: str,
    actor: str,
    restricted: bool,
    canvas_context: dict[str, Any] | None,
    text: str,
) -> tuple[str, dict[str, Any] | None]:
    """Validate canvas_context, refresh last_session_id, and build (turn_block, sanitized_ctx)."""
    sid_s = str(sid or "").strip()
    sd = common.session_dir(sid_s) if sid_s else None
    if sd is None or not sd.is_dir() or common.session_group_of(sd) != "front":
        return "", None
    meta = common.read_json(sd / "meta.json")
    if not isinstance(meta, dict):
        return "", None
    if str(meta.get("job") or "").strip():
        return "", None
    bound_cid = str(meta.get("canvas_id") or "").strip()
    if not bound_cid:
        return "", None

    if canvas_context is not None:
        if not isinstance(canvas_context, dict):
            raise ValueError("canvas_context 必须是对象")
        req_cid = str(canvas_context.get("cid") or "").strip()
        if req_cid and req_cid != bound_cid:
            raise ValueError(f"canvas_context.cid（{req_cid}）与当前会话绑定的画布（{bound_cid}）不匹配")

    cid = canvas_projects._valid_cid(bound_cid)
    doc = canvas_projects._read_canvas_doc(cid)
    canvas_projects._check_canvas_access(doc, actor, restricted)
    if sid_s not in (doc.get("session_ids") or []):
        return "", None

    # Refresh last_session_id without bumping rev
    canvas_projects.bind_session(cid, sid_s, actor, restricted)

    nodes = list(doc.get("nodes") or [])
    edges = list(doc.get("edges") or [])
    nodes_by_id = {str(n.get("id") or ""): n for n in nodes}
    hydrated = canvas_projects.hydrate_canvas(doc, actor, restricted)

    raw_sel = (canvas_context.get("selected_node_ids") if isinstance(canvas_context, dict) else None) or []
    valid_selected: list[str] = []
    seen_sel: set[str] = set()
    if isinstance(raw_sel, list):
        for item in raw_sel[:50]:
            nid = str(item or "").strip()
            if nid and nid in nodes_by_id and nid not in seen_sel:
                seen_sel.add(nid)
                valid_selected.append(nid)

    mentioned = _extract_mentioned_node_ids(text or "", nodes_by_id)
    focus_ids: list[str] = list(valid_selected)
    for nid in mentioned:
        if nid not in seen_sel:
            seen_sel.add(nid)
            focus_ids.append(nid)

    sanitized_ctx: dict[str, Any] | None = None
    if canvas_context is not None or valid_selected:
        sanitized_ctx = {"cid": cid, "selected_node_ids": valid_selected}

    rev = int(doc.get("rev") or 1)
    header = f"[画布状态 {cid} rev={rev} · 节点 {len(nodes)} · 连线 {len(edges)} · 选中 {len(focus_ids)}]"
    footer = "需要完整字段时调用 canvas_read(node_ids=[...])。"

    detail_lines = [
        _format_node_detail_line(nodes_by_id[nid], hydrated.get(nid) or {}, edges, nodes)
        for nid in focus_ids
    ]

    topo_lines: list[str] = []
    sections = [n for n in nodes if n.get("type") == "section"]
    data_nodes = [n for n in nodes if n.get("type") != "section"]
    if len(nodes) <= 40:
        if sections:
            sec_tokens = []
            for s in sections:
                sid_n = str(s["id"])
                sd_n = s.get("data") or {}
                cnt = sum(1 for n in data_nodes if n.get("parentId") == sid_n)
                sec_tokens.append(f"{sid_n}({str(sd_n.get('title') or sid_n)[:18]},{sd_n.get('section_kind') or 'custom'},{cnt})")
            topo_lines.append("分区：" + "；".join(sec_tokens))
        if data_nodes:
            node_tokens = [_format_compact_node_token(n, hydrated.get(str(n["id"])) or {}) for n in data_nodes]
            topo_lines.append("节点：" + "；".join(node_tokens))
        if edges:
            edge_tokens = [
                f"{e.get('source')}→{e.get('target')}:{e.get('targetHandle') or 'ref'}"
                for e in edges
            ]
            topo_lines.append("连线：" + "，".join(edge_tokens))
    else:
        by_type: dict[str, int] = {}
        by_status: dict[str, int] = {}
        for n in nodes:
            nt = str(n.get("type") or "video")
            by_type[nt] = by_type.get(nt, 0) + 1
            if nt != "section":
                st = str((hydrated.get(str(n["id"])) or {}).get("status") or "idle")
                by_status[st] = by_status.get(st, 0) + 1
        type_str = ",".join(f"{k}:{v}" for k, v in sorted(by_type.items()))
        stat_str = ",".join(f"{k}:{v}" for k, v in sorted(by_status.items()))
        topo_lines.append(f"分布：类型[{type_str}] · 状态[{stat_str}]")
        if sections:
            sec_tokens = [
                f"{s['id']}({str((s.get('data') or {}).get('title') or s['id'])[:18]},{(s.get('data') or {}).get('section_kind') or 'custom'})"
                for s in sections[:20]
            ]
            topo_lines.append("分区：" + "；".join(sec_tokens))
        footer = "画布节点较多，需要完整拓扑或节点详情时调用 canvas_read(view='summary'|'nodes')。"

    # Assemble strictly within _MAX_TURN_CONTEXT_BYTES UTF-8 budget
    fixed_head = [header]
    fixed_tail = [footer]

    def _byte_len(lines: list[str]) -> int:
        return len("\n".join(lines).encode("utf-8"))

    chosen_details: list[str] = []
    for dl in detail_lines:
        cand = fixed_head + chosen_details + [dl] + fixed_tail
        if _byte_len(cand) <= _MAX_TURN_CONTEXT_BYTES - 256:
            chosen_details.append(dl)
        else:
            chosen_details.append(f"- …（其余 {len(detail_lines) - len(chosen_details)} 个选中/提及节点请用 canvas_read 查看）")
            break

    chosen_topo: list[str] = []
    for tl in topo_lines:
        base_lines = fixed_head + chosen_details + chosen_topo + fixed_tail
        budget = _MAX_TURN_CONTEXT_BYTES - _byte_len(base_lines) - 8
        if budget <= 48:
            break
        tl_bytes = tl.encode("utf-8")
        if len(tl_bytes) <= budget:
            chosen_topo.append(tl)
        else:
            # Truncate cleanly on UTF-8 character boundary
            clipped = tl_bytes[: max(0, budget - 6)].decode("utf-8", errors="ignore").rstrip("；，|:")
            if clipped:
                chosen_topo.append(clipped + "…")
            break

    block = "\n".join(fixed_head + chosen_details + chosen_topo + fixed_tail)
    return block, sanitized_ctx


def turn_context_block(
    sid: str,
    actor: str,
    restricted: bool,
    canvas_context: dict[str, Any] | None,
    text: str,
) -> str:
    """Return the per-turn canvas context string for injection into user parts."""
    block, _ = prepare_turn_context(sid, actor, restricted, canvas_context, text)
    return block


# ── Helpers ───────────────────────────────────────────────────────────

def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _parse_bool_arg(args: dict[str, Any], key: str, *, default: bool = False) -> bool:
    if key not in args or args[key] is None:
        return default
    val = args[key]
    if not isinstance(val, bool):
        raise CanvasToolError(f"{key} 必须是布尔值（true / false）")
    return val


def _json_result(obj: dict[str, Any], *, max_bytes: int = _MAX_RESULT_BYTES) -> str:
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    if len(raw.encode("utf-8")) <= max_bytes:
        return raw
    trimmed = deepcopy(obj)
    trimmed["truncated"] = True
    for list_key in ("edges", "nodes", "items", "warnings"):
        val = trimmed.get(list_key)
        if isinstance(val, list) and len(val) > 1:
            while len(val) > 1 and len(json.dumps(trimmed, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) > max_bytes:
                val.pop()
        elif isinstance(val, dict) and len(val) > 1:
            # 按优先级裁剪字典（如 canvas_read(view="status").nodes）：优先保留进行中/失败节点，按条裁剪避免整表被丢空
            priority_rank = {"running": 0, "queued": 1, "waiting_agent": 2, "failed": 3, "done": 4, "idle": 5}
            drop_order = sorted(
                val.keys(),
                key=lambda k: (
                    -priority_rank.get(str((val.get(k) or {}).get("status") or "idle") if isinstance(val.get(k), dict) else "idle", 5),
                    k,
                ),
            )
            omitted = 0
            for k in drop_order:
                if len(val) <= 1 or len(json.dumps(trimmed, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) <= max_bytes:
                    break
                val.pop(k, None)
                omitted += 1
            if omitted:
                trimmed[f"omitted_{list_key}"] = omitted
    raw2 = json.dumps(trimmed, ensure_ascii=False, separators=(",", ":"))
    if len(raw2.encode("utf-8")) <= max_bytes:
        return raw2
    # Final safety clip on minimal payload
    minimal = {
        "ok": trimmed.get("ok", True),
        "rev": trimmed.get("rev"),
        "truncated": True,
        "summary": str(trimmed.get("summary") or trimmed.get("next") or "结果已截断，请按 node_ids 分批读取"),
    }
    return json.dumps(minimal, ensure_ascii=False, separators=(",", ":"))


def _validate_idempotency_key(args: dict[str, Any]) -> str:
    key = str(args.get("idempotency_key") or "").strip()
    if not key or not _IDEMPOTENCY_RE.fullmatch(key):
        raise CanvasToolError("idempotency_key 无效（需为 6-96 位字母/数字/下划线/点/冒号/连字符）")
    return key


def _trim_agent_receipts(receipts: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    if len(receipts) <= _MAX_AGENT_RECEIPTS:
        return receipts
    ordered = sorted(receipts.items(), key=lambda kv: float((kv[1] or {}).get("created_at") or 0.0))
    return dict(ordered[-_MAX_AGENT_RECEIPTS:])


def _strict_aspect(raw: Any, ctx_label: str) -> str:
    s = str(raw or "").strip()
    if s in canvas_projects.STANDARD_ASPECTS:
        return s
    m = re.fullmatch(r"(\d+)\s*[:xX×]\s*(\d+)", s)
    if m and int(m.group(1)) > 0 and int(m.group(2)) > 0:
        return canvas_projects.closest_aspect(int(m.group(1)), int(m.group(2)))
    raise CanvasToolError(f"{ctx_label}: 无效画幅 {raw!r}（可选 9:16 / 16:9 / 3:4 / 4:3 / 1:1 / 21:9）")


def _validate_whitelisted_data(
    ntype: str,
    raw_data: Any,
    ctx_label: str,
    *,
    is_update: bool = False,
) -> dict[str, Any]:
    if raw_data is None:
        return {}
    if not isinstance(raw_data, dict):
        raise CanvasToolError(f"{ctx_label}: data 必须是对象")
    allowed = _WHITELIST_BY_TYPE.get(ntype)
    if allowed is None:
        raise CanvasToolError(f"{ctx_label}: 不支持的节点类型 {ntype}")
    out: dict[str, Any] = {}
    for k, v in raw_data.items():
        ks = str(k)
        if ks in _FORBIDDEN_DATA_KEYS:
            raise CanvasToolError(f"{ctx_label}: 字段 {ks} 由服务端或 from 来源管理，禁止直接在 data 中写入")
        if ks not in allowed:
            raise CanvasToolError(f"{ctx_label}: {ntype} 节点不支持 data.{ks} 字段")
        if ks == "shot_order" and not is_update:
            raise CanvasToolError(f"{ctx_label}: shot_order 由 connect/disconnect 维护，新建节点请通过连线顺序指定（update_node 可显式重排）")

        if ks == "title":
            out[ks] = str(v or "").strip()[:60]
        elif ks == "section_kind":
            sv = str(v or "custom").strip()
            if sv not in _VALID_SECTION_KINDS:
                raise CanvasToolError(f"{ctx_label}: 不支持的分区类型 section_kind={sv}")
            out[ks] = sv
        elif ks == "tint":
            sv = str(v or "neutral").strip()
            if sv not in _VALID_TINTS:
                raise CanvasToolError(f"{ctx_label}: 不支持的分区色调 tint={sv}")
            out[ks] = sv
        elif ks == "collapsed":
            if not isinstance(v, bool):
                raise CanvasToolError(f"{ctx_label}: collapsed 必须是布尔值")
            out[ks] = v
        elif ks == "draft_prompt":
            sv = str(v or "")
            if len(sv) > 4000:
                raise CanvasToolError(f"{ctx_label}: draft_prompt 长度不能超过 4000 字")
            out[ks] = sv
        elif ks == "model":
            if ntype == "image":
                out[ks] = canvas_projects.normalize_image_model(str(v or ""))
            elif ntype == "video":
                _b, disp = canvas_projects.normalize_video_model(str(v or ""))
                out[ks] = disp
        elif ks == "aspect":
            out[ks] = _strict_aspect(v, ctx_label)
        elif ks == "image_role":
            sv = str(v or "").strip()
            if sv not in _VALID_IMAGE_ROLES:
                raise CanvasToolError(f"{ctx_label}: 不支持的 image_role={sv}")
            out[ks] = sv
        elif ks == "shot_code":
            sv = str(v or "").strip()
            if len(sv) > 16:
                raise CanvasToolError(f"{ctx_label}: shot_code 长度不能超过 16")
            out[ks] = sv
        elif ks == "duration":
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
                raise CanvasToolError(f"{ctx_label}: duration 必须是有限数字")
            fv = float(v)
            if ntype == "video":
                if fv < 4.0 or fv > 15.0:
                    raise CanvasToolError(f"{ctx_label}: 视频 duration 必须在 4 到 15 秒之间")
            elif ntype == "audio":
                if fv < 5.0 or fv > 360.0:
                    raise CanvasToolError(f"{ctx_label}: 音频 duration 必须在 5 到 360 秒之间")
            out[ks] = round(fv, 2)
        elif ks == "dialogue_text":
            sv = str(v or "")
            if len(sv) > 500:
                raise CanvasToolError(f"{ctx_label}: dialogue_text 长度不能超过 500 字")
            out[ks] = sv
        elif ks == "audio_mode":
            sv = str(v or "").strip()
            if sv not in _VALID_AUDIO_MODES:
                raise CanvasToolError(f"{ctx_label}: 不支持的 audio_mode={sv}")
            out[ks] = sv
        elif ks == "music_model":
            sv = str(v or "").strip().lower()
            if sv not in _VALID_MUSIC_MODELS:
                raise CanvasToolError(f"{ctx_label}: 不支持的 music_model={v}（可选 acestep / suno）")
            out[ks] = sv
        elif ks == "instrumental":
            if not isinstance(v, bool):
                raise CanvasToolError(f"{ctx_label}: instrumental 必须是布尔值")
            out[ks] = v
        elif ks == "lyrics":
            sv = str(v or "")
            if len(sv) > 2000:
                raise CanvasToolError(f"{ctx_label}: lyrics 长度不能超过 2000 字")
            out[ks] = sv
        elif ks == "vocal_gender":
            sv = str(v or "").strip().lower()
            if sv not in _VALID_VOCAL_GENDERS:
                raise CanvasToolError(f"{ctx_label}: vocal_gender 只能是 \"\" / \"m\" / \"f\"")
            out[ks] = sv
        elif ks == "tts_engine":
            sv = str(v or "").strip().lower()
            if sv not in _VALID_TTS_ENGINES:
                raise CanvasToolError(f"{ctx_label}: tts_engine 只能是 volcano 或 qwen3")
            out[ks] = sv
        elif ks == "voice_type":
            sv = str(v or "").strip()
            if sv and not re.fullmatch(r"[A-Za-z0-9_.:-]{2,96}", sv):
                raise CanvasToolError(f"{ctx_label}: voice_type 格式无效")
            out[ks] = sv
        elif ks == "voice_label":
            out[ks] = str(v or "").strip()[:80]
        elif ks == "tts_speed":
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
                raise CanvasToolError(f"{ctx_label}: tts_speed 必须是数字")
            fv = float(v)
            if fv < 0.5 or fv > 2.0:
                raise CanvasToolError(f"{ctx_label}: tts_speed 必须在 0.5 到 2.0 之间")
            out[ks] = round(fv, 3)
        elif ks == "film_aspect":
            sv = str(v or "").strip()
            if sv not in canvas_projects.RENDERABLE_ASPECTS:
                raise CanvasToolError(f"{ctx_label}: film_aspect 仅支持 9:16 或 16:9")
            out[ks] = sv
        elif ks == "transition":
            sv = str(v or "").strip()
            if sv not in canvas_projects._VALID_TRANSITIONS:
                raise CanvasToolError(f"{ctx_label}: 不支持的转场效果 transition={sv}")
            out[ks] = sv
        elif ks in ("subtitles_enabled", "keep_source_audio", "trim_breath"):
            if not isinstance(v, bool):
                raise CanvasToolError(f"{ctx_label}: {ks} 必须是布尔值")
            out[ks] = v
        elif ks == "subtitle_style":
            sv = str(v or "").strip()
            if sv not in canvas_projects.valid_subtitle_styles():
                raise CanvasToolError(f"{ctx_label}: 不支持的字幕样式 subtitle_style={sv}")
            out[ks] = sv
        elif ks == "bgm_level_dbfs":
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)):
                raise CanvasToolError(f"{ctx_label}: bgm_level_dbfs 必须是数字")
            fv = float(v)
            if fv < -60.0 or fv > -6.0:
                raise CanvasToolError(f"{ctx_label}: bgm_level_dbfs 须在 -60 到 -6 之间")
            out[ks] = round(fv, 2)
        elif ks in ("muted_shots", "shot_order"):
            if not isinstance(v, list) or not all(isinstance(x, str) and x.strip() for x in v):
                raise CanvasToolError(f"{ctx_label}: {ks} 必须是字符串数组")
            out[ks] = [x.strip() for x in v]
        elif ks == "shot_trims":
            if not isinstance(v, dict):
                raise CanvasToolError(f"{ctx_label}: shot_trims 必须是对象")
            trims_clean: dict[str, dict[str, float]] = {}
            for tk, tv in v.items():
                if not isinstance(tv, dict):
                    raise CanvasToolError(f"{ctx_label}: shot_trims[{tk}] 必须是对象")
                entry: dict[str, float] = {}
                for bound_k in ("start", "end"):
                    if bound_k in tv and tv[bound_k] is not None:
                        bv = tv[bound_k]
                        if isinstance(bv, bool) or not isinstance(bv, (int, float)) or not math.isfinite(float(bv)) or float(bv) < 0:
                            raise CanvasToolError(f"{ctx_label}: shot_trims[{tk}].{bound_k} 必须是非负数字")
                        entry[bound_k] = round(float(bv), 3)
                if "start" in entry and "end" in entry and entry["end"] <= entry["start"]:
                    raise CanvasToolError(f"{ctx_label}: shot_trims[{tk}] 的 end 必须大于 start")
                trims_clean[str(tk)] = entry
            out[ks] = trims_clean
    return out


def _validate_position(raw: Any, ctx_label: str) -> dict[str, float] | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise CanvasToolError(f"{ctx_label}: position 必须是 {{x, y}} 对象")
    x, y = raw.get("x"), raw.get("y")
    if (
        isinstance(x, bool) or isinstance(y, bool)
        or not isinstance(x, (int, float)) or not isinstance(y, (int, float))
        or not math.isfinite(float(x)) or not math.isfinite(float(y))
    ):
        raise CanvasToolError(f"{ctx_label}: position.x / position.y 必须是有限数字")
    return {"x": round(float(x), 2), "y": round(float(y), 2)}


def _deterministic_nid(cid: str, sid: str, key: str, seed: str, ntype: str) -> str:
    prefix = _PREFIX_BY_TYPE.get(ntype, "nod")
    h = hashlib.sha1(f"{cid}|{sid}|{key}|{seed}".encode("utf-8")).hexdigest()[:8]
    return f"{prefix}-{h}"


def _active_batch_for_cid(cid: str, doc: dict[str, Any] | None = None) -> dict[str, Any] | None:
    with canvas_projects._BATCH_LOCK:
        active_bid = canvas_projects._BATCH_ACTIVE_BY_CID.get(cid)
        if active_bid and active_bid in canvas_projects._BATCH_RUNS:
            return deepcopy(canvas_projects._BATCH_RUNS[active_bid])
        # Fall back to most recent batch for this cid in memory
        cands = [v for v in canvas_projects._BATCH_RUNS.values() if v.get("cid") == cid]
        if cands:
            latest = max(cands, key=lambda v: float(v.get("updated") or 0.0))
            return deepcopy(latest)
    # Fall back to persisted last_batch in canvas.json across restarts/eviction
    if doc is None:
        try:
            doc = canvas_projects._read_canvas_doc(cid)
        except canvas_projects.CanvasError:
            doc = None
    if isinstance(doc, dict) and isinstance(doc.get("last_batch"), dict):
        return deepcopy(doc["last_batch"])
    return None


def _format_batch_summary(b: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(b, dict):
        return None
    out: dict[str, Any] = {
        "id": b.get("id") or "",
        "status": b.get("status") or "",
        "waves": b.get("waves") or [],
        "queued_node_ids": b.get("queued_node_ids") or [],
        "failed_node_ids": b.get("failed_node_ids") or [],
        "final_task_id": b.get("final_task_id") or "",
        "errors": b.get("errors") or {},
    }
    if b.get("error"):
        out["error"] = str(b["error"])[:400]
    return out


def _emit_canvas_sync(
    emit,
    *,
    cid: str,
    rev: int,
    base_rev: int,
    op: str,
    call_id: str,
    idempotency_key: str,
    replayed: bool,
    summary: str,
    changes: dict[str, Any],
    focus_node_ids: list[str],
    active: bool,
    fit: str,
    statuses: dict[str, str] | None = None,
    batch_id: str | None = None,
    task_id: str | None = None,
) -> None:
    if emit is None:
        return
    kw: dict[str, Any] = {
        "v": 1,
        "cid": cid,
        "rev": rev,
        "base_rev": base_rev,
        "op": op,
        "call_id": call_id,
        "idempotency_key": idempotency_key,
        "replayed": replayed,
        "summary": summary,
        "changes": changes,
        "focus_node_ids": list(focus_node_ids)[:40],
        "active": active,
        "fit": fit,
    }
    if statuses is not None:
        kw["statuses"] = statuses
    if batch_id:
        kw["batch_id"] = batch_id
    if task_id:
        kw["task_id"] = task_id
    emit("canvas_sync", persist=False, **kw)


def _dominant_aspect(nodes: list[dict[str, Any]]) -> str:
    counts: dict[str, int] = {}
    for n in nodes:
        if n.get("type") in ("video", "smart_film", "imported_film", "film"):
            d = n.get("data") or {}
            ar = str(d.get("aspect") or d.get("film_aspect") or "").strip()
            if ar in canvas_projects.STANDARD_ASPECTS:
                counts[ar] = counts.get(ar, 0) + 1
    if not counts:
        return "9:16"
    return max(counts.items(), key=lambda kv: (kv[1], kv[0] == "9:16"))[0]


def _diff_canvas(
    before_nodes: dict[str, dict[str, Any]],
    before_edges: dict[str, dict[str, Any]],
    after_nodes_list: list[dict[str, Any]],
    after_edges_list: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[str], list[str]]:
    """Return (changes_lists, semantically_updated_ids, focus_node_ids)."""
    after_nodes = {str(n["id"]): n for n in after_nodes_list}
    after_edges = {str(e["id"]): e for e in after_edges_list}

    added_nodes = [nid for nid in after_nodes if nid not in before_nodes]
    removed_nodes = [nid for nid in before_nodes if nid not in after_nodes]
    updated_nodes: list[str] = []
    semantically_updated: list[str] = []

    for nid, an in after_nodes.items():
        bn = before_nodes.get(nid)
        if bn is None:
            continue
        b_sem = (bn.get("type"), bn.get("parentId") or None, canvas_projects._strip_server_owned(bn.get("data") or {}))
        a_sem = (an.get("type"), an.get("parentId") or None, canvas_projects._strip_server_owned(an.get("data") or {}))
        if b_sem != a_sem:
            updated_nodes.append(nid)
            semantically_updated.append(nid)
        elif bn.get("position") != an.get("position") or bn.get("style") != an.get("style") or bn.get("hidden") != an.get("hidden"):
            updated_nodes.append(nid)

    added_edges = [eid for eid in after_edges if eid not in before_edges]
    removed_edges = [eid for eid in before_edges if eid not in after_edges]
    layout_only = (
        not added_nodes
        and not removed_nodes
        and not added_edges
        and not removed_edges
        and not semantically_updated
        and bool(updated_nodes)
    )
    changes = {
        "added_nodes": added_nodes,
        "updated_nodes": updated_nodes,
        "removed_nodes": removed_nodes,
        "added_edges": added_edges,
        "removed_edges": removed_edges,
        "layout_only": layout_only,
    }
    focus_ids = (added_nodes + semantically_updated)[:40]
    return changes, semantically_updated, focus_ids


# ── Tool 1: canvas_read ───────────────────────────────────────────────

def _exec_canvas_read(args: dict[str, Any], *, binding: CanvasBinding) -> str:
    view = str(args.get("view") or "").strip()
    if view not in ("summary", "nodes", "status", "library"):
        raise CanvasToolError("view 必须是 summary / nodes / status / library 之一")

    doc = canvas_projects._read_canvas_doc(binding.cid)
    canvas_projects._check_canvas_access(doc, binding.actor, binding.restricted)
    rev = int(doc.get("rev") or 1)
    nodes = list(doc.get("nodes") or [])
    edges = list(doc.get("edges") or [])
    nodes_by_id = {str(n.get("id") or ""): n for n in nodes}

    if view == "library":
        lkind = str(args.get("library_kind") or "").strip().lower()
        if lkind not in ("persona", "bgm", "prod", "voice"):
            raise CanvasToolError("view=library 时必须提供 library_kind（persona / bgm / prod / voice）")
        query = str(args.get("query") or "").strip()
        try:
            limit = max(1, min(30, int(args.get("limit") or 12)))
        except (TypeError, ValueError):
            limit = 12
        res = canvas_projects.query_canvas_library(lkind, q=query, limit=limit)
        items_out: list[dict[str, Any]] = []
        for it in (res.get("items") or [])[:limit]:
            if lkind == "persona":
                items_out.append({
                    "id": it.get("id"), "name": it.get("name"),
                    "gender": it.get("gender"), "age": it.get("age"), "role": it.get("role"),
                    "tags": (it.get("tags") or [])[:6],
                    "has_front": bool(it.get("front_file")),
                    "has_half": bool(it.get("half_file")),
                    "has_voice": bool(it.get("has_voice")),
                })
            elif lkind == "bgm":
                items_out.append({
                    "id": it.get("id"), "name": it.get("name"),
                    "mood": it.get("mood"), "artist": it.get("artist"),
                    "duration": it.get("duration"),
                    "tags": (it.get("tags") or [])[:6],
                })
            elif lkind == "prod":
                items_out.append({
                    "id": it.get("id"), "name": it.get("name"),
                    "category": it.get("category"),
                    "has_cover": bool(it.get("cover_file")),
                })
            else:
                items_out.append({
                    "id": it.get("id"), "name": it.get("name"),
                    "engine": it.get("engine"), "gender": it.get("gender"),
                    "style": it.get("style"),
                })
        return _json_result({
            "ok": True,
            "view": "library",
            "library_kind": lkind,
            "items": items_out,
            "hint": "创建节点时通过 from 字段引用上述 id（{persona_id,view} / {bgm_id} / {prod_id} / {voice_id}），不要手动填文件路径。",
        })

    if view == "summary":
        hydrated = canvas_projects.hydrate_canvas(doc, binding.actor, binding.restricted)
        by_type: dict[str, int] = {}
        by_status: dict[str, int] = {}
        sections_out: list[dict[str, Any]] = []
        nodes_out: list[dict[str, Any]] = []
        for n in nodes:
            nid = str(n.get("id") or "")
            nt = str(n.get("type") or "video")
            data = n.get("data") or {}
            by_type[nt] = by_type.get(nt, 0) + 1
            if nt == "section":
                kids = [str(c.get("id") or "") for c in nodes if c.get("parentId") == nid]
                sections_out.append({
                    "id": nid,
                    "title": str(data.get("title") or nid)[:40],
                    "kind": str(data.get("section_kind") or "custom"),
                    "collapsed": bool(data.get("collapsed")),
                    "children": kids,
                })
                continue
            h = hydrated.get(nid) or {}
            st = str(h.get("status") or "idle")
            by_status[st] = by_status.get(st, 0) + 1
            entry: dict[str, Any] = {
                "id": nid,
                "type": nt,
                "title": str(data.get("title") or nid)[:40],
                "status": st,
                "has_output": _has_node_output(n, h),
            }
            if n.get("parentId"):
                entry["section"] = n["parentId"]
            if data.get("image_role"):
                entry["role"] = data["image_role"]
            if data.get("shot_code"):
                entry["shot"] = data["shot_code"]
            if data.get("audio_mode"):
                entry["audio_mode"] = data["audio_mode"]
            model = data.get("model") or data.get("music_model") or data.get("tts_engine")
            if model:
                entry["model"] = model
            aspect = data.get("aspect") or data.get("film_aspect")
            if aspect:
                entry["aspect"] = aspect
            if data.get("duration") is not None:
                entry["dur"] = data["duration"]
            prompt = str(data.get("draft_prompt") or "").strip().replace("\n", " ")
            if prompt:
                entry["prompt"] = prompt[:80]
            if data.get("job_id"):
                entry["job"] = data["job_id"]
            if nt == "smart_film" and h.get("smart_film_readiness"):
                rd = h["smart_film_readiness"]
                entry["readiness"] = f"{rd.get('ready_shots', 0)}/{rd.get('total_shots', 0)}"
            nodes_out.append(entry)

        edges_out = [
            f"{e.get('source')}→{e.get('target')}:{e.get('targetHandle') or 'ref'}"
            for e in edges
        ]
        payload: dict[str, Any] = {
            "ok": True,
            "view": "summary",
            "cid": binding.cid,
            "name": str(doc.get("name") or "未命名画布"),
            "rev": rev,
            "counts": {"total": len(nodes), "by_type": by_type, "by_status": by_status},
            "sections": sections_out,
            "nodes": nodes_out,
            "edges": edges_out,
        }
        ab = _format_batch_summary(_active_batch_for_cid(binding.cid))
        if ab and ab.get("status") == "running":
            payload["active_batch"] = ab
        return _json_result(payload, max_bytes=8192)

    if view == "nodes":
        raw_ids = args.get("node_ids")
        if not isinstance(raw_ids, list) or not raw_ids:
            raise CanvasToolError("view=nodes 时必须提供非空 node_ids 数组")
        req_ids = [str(x or "").strip() for x in raw_ids[:50] if str(x or "").strip()]
        need_full = any((nodes_by_id.get(nid) or {}).get("type") == "smart_film" for nid in req_ids)
        if need_full:
            hydrated_map = canvas_projects.hydrate_canvas(doc, binding.actor, binding.restricted)
        else:
            job_cache: dict[str, dict] = {}
            hydrated_map = {}
            for nid in req_ids:
                n = nodes_by_id.get(nid)
                if n is not None:
                    hydrated_map[nid] = canvas_projects.hydrate_node(
                        n, binding.actor, binding.restricted, canvas_doc=doc, job_cache=job_cache,
                    )
        out_nodes: list[dict[str, Any]] = []
        missing: list[str] = []
        for nid in req_ids:
            n = nodes_by_id.get(nid)
            if n is None:
                missing.append(nid)
                continue
            h = hydrated_map.get(nid) or {}
            takes_short = [
                {"tid": t.get("tid"), "active": bool(t.get("active")), "file": t.get("file")}
                for t in (h.get("takes") or [])[:5]
                if isinstance(t, dict)
            ]
            applied_raw = h.get("applied") if isinstance(h.get("applied"), dict) else None
            applied_short = (
                {
                    k: applied_raw.get(k)
                    for k in ("prompt", "model", "aspect", "duration", "dialogue_text")
                    if applied_raw.get(k) is not None
                }
                if applied_raw
                else None
            )
            h_sub: dict[str, Any] = {
                "status": h.get("status") or "idle",
                "progress_text": h.get("progress_text") or "",
                "error": h.get("error"),
                "active_file": h.get("active_file"),
                "takes": takes_short,
                "applied": applied_short,
            }
            if h.get("audio_url"):
                h_sub["audio_url"] = h["audio_url"]
            if h.get("audio_duration") is not None:
                h_sub["audio_duration"] = h["audio_duration"]
            if h.get("smart_film_readiness"):
                h_sub["smart_film_readiness"] = h["smart_film_readiness"]
            in_edges = [
                f"{e.get('source')}→{e.get('targetHandle') or 'ref'}"
                for e in edges if e.get("target") == nid
            ]
            out_edges = [
                f"{e.get('target')}:{e.get('targetHandle') or 'ref'}"
                for e in edges if e.get("source") == nid
            ]
            item: dict[str, Any] = {
                "id": nid,
                "type": n.get("type"),
                "section": n.get("parentId"),
                "position": n.get("position"),
                "data": n.get("data") or {},
                "incoming": in_edges,
                "outgoing": out_edges,
                "hydrated": h_sub,
            }
            if n.get("type") == "section":
                item["style"] = n.get("style")
                item["children"] = [str(c.get("id") or "") for c in nodes if c.get("parentId") == nid]
            out_nodes.append(item)
        return _json_result({
            "ok": True,
            "view": "nodes",
            "rev": rev,
            "nodes": out_nodes,
            "missing_ids": missing,
        })

    # view == "status"
    hydrated = canvas_projects.hydrate_canvas(doc, binding.actor, binding.restricted)
    statuses: dict[str, dict[str, Any]] = {}
    for n in nodes:
        nid = str(n.get("id") or "")
        nt = str(n.get("type") or "")
        if nt == "section":
            continue
        if nt == "smart_film" or canvas_projects._is_node_generatable(n) or (n.get("data") or {}).get("job_id"):
            h = hydrated.get(nid) or {}
            ent: dict[str, Any] = {
                "type": nt,
                "title": str((n.get("data") or {}).get("title") or nid)[:32],
                "status": h.get("status") or "idle",
                "has_output": _has_node_output(n, h),
            }
            if h.get("progress_text"):
                ent["progress_text"] = h["progress_text"]
            if h.get("error"):
                ent["error"] = str(h["error"])[:240]
            if h.get("task_id"):
                ent["task_id"] = h["task_id"]
            if nt == "smart_film" and h.get("smart_film_readiness"):
                ent["readiness"] = h["smart_film_readiness"]
            statuses[nid] = ent
    return _json_result({
        "ok": True,
        "view": "status",
        "rev": rev,
        "nodes": statuses,
        "batch": _format_batch_summary(_active_batch_for_cid(binding.cid)),
    })


# ── Tool 2: canvas_mutate ─────────────────────────────────────────────

def _materialize_from_source(
    op_idx: int,
    ntype: str,
    from_spec: dict[str, Any],
    *,
    binding: CanvasBinding,
    doc_snap: dict[str, Any],
    trusted_allowed: set[str] | None,
    created_files: list[Path] | None = None,
) -> tuple[dict[str, Any], str | None]:
    """Preflight materialization OUTSIDE _canvas_lock (Rule R1). Returns (extra_data, default_title)."""
    ctx = f"ops[{op_idx}] from"
    if not isinstance(from_spec, dict) or not from_spec:
        raise CanvasToolError(f"{ctx}: from 必须是非空对象")

    src_keys = [k for k in ("persona_id", "bgm_id", "prod_id", "voice_id", "file", "frame") if k in from_spec and from_spec[k] is not None]
    if len(src_keys) != 1:
        raise CanvasToolError(f"{ctx}: from 必须且只能指定一个来源（persona_id / bgm_id / prod_id / voice_id / file / frame）")
    src_key = src_keys[0]

    if src_key == "persona_id":
        if ntype not in ("image", "audio"):
            raise CanvasToolError(f"{ctx}: persona_id 仅可用于 image 或 audio（Qwen3 音色复刻）节点")
        pid = str(from_spec.get("persona_id") or "").strip()
        if not pid:
            raise CanvasToolError(f"{ctx}: persona_id 不能为空")
        hits = canvas_projects._query_personas_library(pid, 10)
        rec = next((x for x in hits if str(x.get("id") or "") == pid), None)
        if rec is None:
            hits2 = canvas_projects._scan_local_personas(pid, 10)
            rec = next((x for x in hits2 if str(x.get("id") or "") == pid), None)
        if rec is None:
            raise CanvasToolError(f"{ctx}: 找不到人设 {pid}，请先用 canvas_read(view='library', library_kind='persona') 查询")
        if ntype == "audio":
            pname = str(rec.get("name") or pid).strip()
            extra: dict[str, Any] = {
                "audio_mode": "tts",
                "tts_engine": "qwen3",
                "persona_id": pid,
                "voice_label": f"{pname}（人设音色）"[:80],
            }
            return extra, f"{pname}配音"[:60]
        view = str(from_spec.get("view") or "front").strip().lower()
        if view not in ("front", "half"):
            raise CanvasToolError(f"{ctx}: persona view 仅支持 front 或 half")
        chosen = (rec.get("half_file") if view == "half" else rec.get("front_file")) or rec.get("front_file") or rec.get("half_file")
        if not chosen:
            raise CanvasToolError(f"{ctx}: 人设 {pid} 没有可用图片文件")
        _p, raw_b = canvas_projects._open_verified_media_bytes(
            chosen,
            cid=binding.cid,
            actor=binding.actor,
            restricted=binding.restricted,
            max_bytes=canvas_projects.MAX_UPLOAD_BYTES,
            canvas_doc=doc_snap,
            allowed_jobs=trusted_allowed,
        )
        dims = canvas_projects._probe_image_dims_from_bytes(raw_b)
        extra = {
            "asset_file": chosen,
            "origin": "upload",
            "persona_id": pid,
            "image_role": "character",
        }
        if dims:
            extra["width"], extra["height"] = dims[0], dims[1]
            extra["aspect"] = canvas_projects.closest_aspect(dims[0], dims[1])
        return extra, str(rec.get("name") or pid)[:60]

    if src_key == "bgm_id":
        if ntype != "audio":
            raise CanvasToolError(f"{ctx}: bgm_id 仅可用于 audio 节点")
        bid = str(from_spec.get("bgm_id") or "").strip()
        if not bid:
            raise CanvasToolError(f"{ctx}: bgm_id 不能为空")
        rec = canvas_projects._lookup_bgm_record(bid)
        if rec is None:
            hits = canvas_projects._query_bgm_library(bid, 10)
            rec = next((x for x in hits if str(x.get("id") or "") == bid), None)
        if rec is None:
            raise CanvasToolError(f"{ctx}: 找不到 BGM {bid}，请先用 canvas_read(view='library', library_kind='bgm') 查询")
        bname = str(rec.get("name") or bid)[:80]
        extra = {
            "audio_mode": "bgm_library",
            "bgm_id": str(rec.get("id") or bid),
            "bgm_name": bname,
            "remote_url": rec.get("remote_url"),
            "audio_duration": rec.get("duration"),
            "bgm_artist": rec.get("artist") or "",
            "bgm_mood": rec.get("mood") or "",
        }
        if rec.get("audio_file"):
            extra["audio_file"] = rec["audio_file"]
        return extra, bname[:60]

    if src_key == "prod_id":
        if ntype != "image":
            raise CanvasToolError(f"{ctx}: prod_id 仅可用于 image 节点")
        pid = str(from_spec.get("prod_id") or "").strip()
        if not pid:
            raise CanvasToolError(f"{ctx}: prod_id 不能为空")
        hits = canvas_projects._query_prod_library(pid, 10)
        rec = next((x for x in hits if str(x.get("id") or "") == pid), None)
        if rec is None:
            raise CanvasToolError(f"{ctx}: 找不到商品 {pid}，请先用 canvas_read(view='library', library_kind='prod') 查询")
        cover = str(rec.get("cover_file") or "").strip()
        if not cover:
            raise CanvasToolError(f"{ctx}: 商品 {pid} 缺少可用主图文件")
        _p, raw_b = canvas_projects._open_verified_media_bytes(
            cover,
            cid=binding.cid,
            actor=binding.actor,
            restricted=binding.restricted,
            max_bytes=canvas_projects.MAX_UPLOAD_BYTES,
            canvas_doc=doc_snap,
            allowed_jobs=trusted_allowed,
        )
        dims = canvas_projects._probe_image_dims_from_bytes(raw_b)
        extra = {
            "asset_file": cover,
            "origin": "upload",
            "image_role": "prop",
        }
        if dims:
            extra["width"], extra["height"] = dims[0], dims[1]
            extra["aspect"] = canvas_projects.closest_aspect(dims[0], dims[1])
        return extra, str(rec.get("name") or pid)[:60]

    if src_key == "voice_id":
        if ntype != "audio":
            raise CanvasToolError(f"{ctx}: voice_id 仅可用于 audio 节点")
        vid = str(from_spec.get("voice_id") or "").strip()
        if not vid:
            raise CanvasToolError(f"{ctx}: voice_id 不能为空")
        rec = next((dict(v) for v in canvas_projects._CURATED_VOICES if v["id"] == vid), None)
        if rec is None:
            hits = canvas_projects._query_voice_library(vid, 20)
            rec = next((x for x in hits if str(x.get("id") or "") == vid), None)
        if rec is None:
            raise CanvasToolError(f"{ctx}: 找不到音色 {vid}，请先用 canvas_read(view='library', library_kind='voice') 查询")
        extra = {
            "audio_mode": "tts",
            "tts_engine": str(rec.get("engine") or "volcano"),
            "voice_type": str(rec.get("voice_type") or rec.get("id") or vid),
            "voice_label": str(rec.get("name") or vid)[:80],
        }
        return extra, None

    if src_key == "file":
        if ntype not in ("image", "audio"):
            raise CanvasToolError(f"{ctx}: file 来源仅支持 image 或 audio 节点")
        raw_file = str(from_spec.get("file") or "").strip()
        if not raw_file:
            raise CanvasToolError(f"{ctx}: file 路径不能为空")
        max_b = canvas_projects.MAX_UPLOAD_BYTES if ntype == "image" else canvas_projects.MAX_AUDIO_UPLOAD_BYTES
        src, raw_bytes = canvas_projects._open_verified_media_bytes(
            raw_file,
            cid=binding.cid,
            actor=binding.actor,
            restricted=binding.restricted,
            max_bytes=max_b,
            canvas_doc=doc_snap,
            allowed_jobs=trusted_allowed,
        )
        if ntype == "image":
            up = canvas_projects.save_uploaded_image(binding.cid, binding.actor, binding.restricted, raw_bytes)
            if created_files is not None and not up.get("existed") and up.get("file"):
                created_files.append(common.ROOT / str(up["file"]))
            extra = {
                "asset_file": up["file"],
                "asset_sha256": up["sha256"],
                "width": up["width"],
                "height": up["height"],
                "aspect": up["aspect"],
                "origin": "upload",
            }
            return extra, src.stem[:60] or None
        up = canvas_projects.save_uploaded_audio(
            binding.cid, binding.actor, binding.restricted, raw_bytes, filename=src.name,
        )
        if created_files is not None and not up.get("existed") and up.get("file"):
            created_files.append(common.ROOT / str(up["file"]))
        extra = {
            "audio_mode": "upload",
            "audio_file": up["file"],
            "audio_sha256": up["sha256"],
            "audio_duration": up["duration"],
            "remote_url": up.get("remote_url"),
        }
        return extra, src.stem[:60] or None

    # src_key == "frame"
    if ntype != "image":
        raise CanvasToolError(f"{ctx}: frame 抽帧仅可用于 image 节点")
    fspec = from_spec.get("frame")
    if not isinstance(fspec, dict):
        raise CanvasToolError(f"{ctx}: frame 必须是对象 {{source, timestamp_s, ...}}")
    src_nid = str(fspec.get("source") or "").strip()
    if not src_nid or src_nid.startswith("$"):
        raise CanvasToolError(f"{ctx}: frame.source 必须是画布中已有视频/成片节点 id（不支持 $ref）")
    src_node = next((n for n in (doc_snap.get("nodes") or []) if n.get("id") == src_nid), None)
    if src_node is None or src_node.get("type") not in ("video", "imported_film", "film", "smart_film"):
        raise CanvasToolError(f"{ctx}: 找不到可抽帧的源视频节点 {src_nid}")
    sdata = src_node.get("data") or {}
    source_job = str(sdata.get("job_id") or "").strip()
    if not source_job:
        raise CanvasToolError(f"{ctx}: 源节点 {src_nid} 还没有已生成的视频工单，无法抽帧")
    if binding.restricted and not canvas_projects._can_read_job(
        source_job, binding.actor, True, canvas_doc=doc_snap, allowed_jobs=trusted_allowed,
    ):
        raise CanvasToolError(f"{ctx}: 无权从工单 {source_job} 抽帧")
    ts_s = fspec.get("timestamp_s", 0.0)
    ef_body: dict[str, Any] = {
        "source_job": source_job,
        "timestamp_s": ts_s,
        "prefer_clean": fspec.get("prefer_clean", True) is not False,
        "allow_black": bool(fspec.get("allow_black", False)),
    }
    slot_val = str(fspec.get("slot") or sdata.get("slot_id") or "").strip()
    tid_val = str(fspec.get("tid") or sdata.get("pinned_take_id") or "").strip()
    ver_val = str(fspec.get("version_key") or sdata.get("pinned_version_key") or "").strip()
    if slot_val:
        ef_body["slot"] = slot_val
    if tid_val:
        ef_body["tid"] = tid_val
    if ver_val:
        ef_body["version_key"] = ver_val
    fr = canvas_projects.extract_frame(binding.cid, binding.actor, binding.restricted, ef_body)
    if created_files is not None and not fr.get("existed") and fr.get("file"):
        created_files.append(common.ROOT / str(fr["file"]))
    extra = {
        "asset_file": fr["file"],
        "asset_sha256": fr["sha256"],
        "width": fr["width"],
        "height": fr["height"],
        "aspect": fr["aspect"],
        "origin": "frame",
        "image_role": "frame",
        "provenance": fr["provenance"],
    }
    stitle = str(sdata.get("title") or src_nid)[:36]
    return extra, f"{stitle} {float(ts_s):.1f}s 抽帧"[:60]


def _summarize_mutate_changes(changes: dict[str, Any], nodes_by_id: dict[str, dict[str, Any]]) -> str:
    added = changes.get("added_nodes") or []
    added_secs = sum(1 for nid in added if (nodes_by_id.get(nid) or {}).get("type") == "section")
    added_cards = len(added) - added_secs
    upd = len(changes.get("updated_nodes") or [])
    rem = len(changes.get("removed_nodes") or [])
    ae = len(changes.get("added_edges") or [])
    re_ = len(changes.get("removed_edges") or [])
    parts: list[str] = []
    if added_secs:
        parts.append(f"新增 {added_secs} 个分区")
    if added_cards:
        parts.append(f"新增 {added_cards} 个节点")
    if upd:
        parts.append(f"更新 {upd} 个节点")
    if rem:
        parts.append(f"删除 {rem} 个节点")
    if ae:
        parts.append(f"新增 {ae} 条连线")
    if re_:
        parts.append(f"移除 {re_} 条连线")
    return "、".join(parts) if parts else "画布已同步"


def _exec_canvas_mutate(
    args: dict[str, Any],
    *,
    binding: CanvasBinding,
    call_id: str,
    emit,
    stop_ev,
) -> str:
    key = _validate_idempotency_key(args)
    ops = args.get("ops")
    if not isinstance(ops, list) or not ops or len(ops) > _MAX_OPS:
        raise CanvasToolError(f"ops 必须是包含 1 到 {_MAX_OPS} 项的数组")
    layout_mode = str(args.get("layout") or "append").strip()
    if layout_mode not in ("append", "auto", "none"):
        raise CanvasToolError("layout 必须是 append / auto / none 之一")
    run_after = _parse_bool_arg(args, "run", default=False)
    confirm_paid = _parse_bool_arg(args, "confirm_paid", default=False)

    receipt_key = f"{binding.sid}:{key}"
    fp = hashlib.sha256(_canonical_json({"kind": "mutate", "ops": ops, "layout": layout_mode, "run": run_after}).encode("utf-8")).hexdigest()

    def _run_mutate_generate(gen_targets: list[str], res_obj: dict[str, Any]) -> None:
        if not gen_targets:
            return
        targets_to_run = list(gen_targets)
        if len(targets_to_run) > 100:
            res_obj.setdefault("warnings", []).append(
                f"本次修改涉及 {len(targets_to_run)} 个可生成节点，已提交前 100 个，其余请调用 canvas_generate(scope='all') 继续生成"
            )
            targets_to_run = targets_to_run[:100]
        run_key = (
            f"{key}:run"
            if len(key) + 4 <= 96
            else f"run-{hashlib.sha1(key.encode('utf-8')).hexdigest()[:24]}"
        )
        try:
            gen_raw = _exec_canvas_generate(
                {
                    "idempotency_key": run_key,
                    "targets": targets_to_run,
                    "scope": "upstream",
                    "mode": "missing",
                    "confirm_paid": confirm_paid,
                    "wait_s": 0,
                },
                binding=binding,
                call_id=call_id,
                emit=emit,
                stop_ev=stop_ev,
            )
            gen_obj = json.loads(gen_raw)
            res_obj["generate"] = gen_obj
            if gen_obj.get("ok") is True:
                # 只有生成提交成功才将 run_pending 置为 False 并落盘最终 result
                with canvas_projects._canvas_lock(binding.cid):
                    d_upd = canvas_projects._read_canvas_doc(binding.cid)
                    r_upd = (d_upd.get("agent_receipts") or {}).get(receipt_key)
                    if isinstance(r_upd, dict):
                        r_upd["run_pending"] = False
                        r_res = dict(r_upd.get("result") or {})
                        r_res["generate"] = gen_obj
                        r_upd["result"] = r_res
                        canvas_projects._write_canvas_doc(binding.cid, d_upd)
        except (CanvasToolError, canvas_projects.CanvasError) as ge:
            res_obj["generate"] = {"ok": False, "error": str(ge)}

    # 1. Read-only receipt check (NO lock)
    doc_snap = canvas_projects._read_canvas_doc(binding.cid)
    canvas_projects._check_canvas_access(doc_snap, binding.actor, binding.restricted)
    existing_rec = (doc_snap.get("agent_receipts") or {}).get(receipt_key)
    if isinstance(existing_rec, dict):
        if existing_rec.get("fp") != fp:
            raise CanvasToolError("idempotency_key 已用于不同内容，请换一个 key")
        replay_res = dict(existing_rec.get("result") or {})
        replay_res["replayed"] = True
        _emit_canvas_sync(
            emit,
            cid=binding.cid,
            rev=int(replay_res.get("rev") or doc_snap.get("rev") or 1),
            base_rev=int(replay_res.get("base_rev") or doc_snap.get("rev") or 1),
            op="mutate",
            call_id=call_id,
            idempotency_key=key,
            replayed=True,
            summary=str(existing_rec.get("summary") or "幂等重放画布编辑"),
            changes=existing_rec.get("sync_changes") or {
                "added_nodes": [], "updated_nodes": [], "removed_nodes": [],
                "added_edges": [], "removed_edges": [], "layout_only": False,
            },
            focus_node_ids=existing_rec.get("focus_node_ids") or [],
            active=False,
            fit=str(existing_rec.get("fit") or "none"),
        )
        if run_after and existing_rec.get("run_pending"):
            _run_mutate_generate(list(existing_rec.get("gen_targets") or []), replay_res)
        return _json_result(replay_res)

    # 2. Static validation (NO IO, NO lock)
    snap_nodes_by_id = {str(n.get("id") or ""): n for n in (doc_snap.get("nodes") or [])}
    known_types: dict[str, str] = {nid: str(n.get("type") or "video") for nid, n in snap_nodes_by_id.items()}
    ref_types: dict[str, str] = {}
    ref_to_det_nid: dict[str, str] = {}
    parsed_ops: list[dict[str, Any]] = []
    est_added = 0
    est_removed = 0

    def _resolve_static_type(ident: str, ctx_label: str) -> str:
        if ident.startswith("$"):
            if ident not in ref_types:
                raise CanvasToolError(f"{ctx_label}: 引用 {ident} 尚未在前面的 op 中声明")
            return ref_types[ident]
        if ident not in known_types:
            raise CanvasToolError(f"{ctx_label}: 节点 {ident} 不存在")
        return known_types[ident]

    for i, raw_op in enumerate(ops):
        if not isinstance(raw_op, dict):
            raise CanvasToolError(f"ops[{i}]: 必须是对象")
        op_name = str(raw_op.get("op") or "").strip()
        ctx = f"ops[{i}] {op_name or '?'}"
        if op_name not in ("add_section", "add_node", "update_node", "remove_node", "connect", "disconnect", "import_job"):
            raise CanvasToolError(f"ops[{i}]: 不支持的操作 op={op_name}")

        ref = raw_op.get("ref")
        if ref is not None:
            ref_s = str(ref).strip()
            if not _REF_RE.fullmatch(ref_s):
                raise CanvasToolError(f"{ctx}: ref 格式无效（需以 $ 开头，如 $hero）")
            if ref_s in ref_types:
                raise CanvasToolError(f"{ctx}: ref {ref_s} 在本批中重复定义")
            ref = ref_s

        if op_name == "add_section":
            kind = str(raw_op.get("kind") or (raw_op.get("data") or {}).get("section_kind") or "custom").strip()
            if kind not in _VALID_SECTION_KINDS:
                raise CanvasToolError(f"{ctx}: 不支持的分区类型 kind={kind}")
            data_clean = _validate_whitelisted_data("section", raw_op.get("data"), ctx)
            data_clean["section_kind"] = kind
            if raw_op.get("title") is not None:
                data_clean["title"] = str(raw_op["title"]).strip()[:60]
            data_clean.setdefault("title", _DEFAULT_SECTION_TITLE.get(kind, "自定义分区"))
            data_clean.setdefault("tint", _DEFAULT_SECTION_TINT.get(kind, "neutral"))
            data_clean.setdefault("collapsed", False)
            pos = _validate_position(raw_op.get("position"), ctx)
            seed = ref or f"idx:{i}"
            det_nid = _deterministic_nid(binding.cid, binding.sid, key, seed, "section")
            if ref:
                ref_types[ref] = "section"
                ref_to_det_nid[ref] = det_nid
            known_types[det_nid] = "section"
            est_added += 1
            parsed_ops.append({"idx": i, "op": op_name, "ref": ref, "det_nid": det_nid, "data": data_clean, "position": pos})

        elif op_name == "add_node":
            ntype = str(raw_op.get("type") or "").strip()
            if ntype not in _VALID_ADD_TYPES:
                raise CanvasToolError(f"{ctx}: type 必须是 image / video / audio / smart_film 之一")
            data_clean = _validate_whitelisted_data(ntype, raw_op.get("data"), ctx)
            if raw_op.get("title") is not None:
                data_clean["title"] = str(raw_op["title"]).strip()[:60]
            sec_raw = raw_op.get("section")
            sec_ref: str | None = None
            if sec_raw is not None and str(sec_raw).strip() and str(sec_raw).strip().lower() != "null":
                sec_ref = str(sec_raw).strip()
                st = _resolve_static_type(sec_ref, ctx)
                if st != "section":
                    raise CanvasToolError(f"{ctx}: section {sec_ref} 必须是分区节点（section）")
            from_spec = raw_op.get("from")
            if from_spec is not None and not isinstance(from_spec, dict):
                raise CanvasToolError(f"{ctx}: from 必须是对象")
            if ntype == "audio" and not data_clean.get("audio_mode"):
                if isinstance(from_spec, dict) and from_spec.get("bgm_id"):
                    data_clean["audio_mode"] = "bgm_library"
                elif isinstance(from_spec, dict) and from_spec.get("file"):
                    data_clean["audio_mode"] = "upload"
                elif isinstance(from_spec, dict) and (from_spec.get("voice_id") or from_spec.get("persona_id")):
                    data_clean["audio_mode"] = "tts"
                else:
                    raise CanvasToolError(f"{ctx}: audio 节点必须指定 data.audio_mode（bgm_library / bgm_generate / tts / upload）或提供 from")
            pos = _validate_position(raw_op.get("position"), ctx)
            seed = ref or f"idx:{i}"
            det_nid = _deterministic_nid(binding.cid, binding.sid, key, seed, ntype)
            if ref:
                ref_types[ref] = ntype
                ref_to_det_nid[ref] = det_nid
            known_types[det_nid] = ntype
            est_added += 1
            parsed_ops.append({
                "idx": i, "op": op_name, "ref": ref, "det_nid": det_nid, "type": ntype,
                "section": sec_ref, "data": data_clean, "from": from_spec, "position": pos,
            })

        elif op_name == "update_node":
            target_id = str(raw_op.get("id") or "").strip()
            if not target_id:
                raise CanvasToolError(f"{ctx}: 缺少目标节点 id")
            cur_type = _resolve_static_type(target_id, ctx)
            if raw_op.get("type") is not None and str(raw_op.get("type")).strip() != cur_type:
                raise CanvasToolError(f"{ctx}: 不允许修改已有节点的 type（当前 {cur_type}）")
            data_clean = _validate_whitelisted_data(cur_type, raw_op.get("data"), ctx, is_update=True)
            if raw_op.get("title") is not None:
                data_clean["title"] = str(raw_op["title"]).strip()[:60]
            has_section = "section" in raw_op
            sec_ref = None
            if has_section:
                sv = raw_op.get("section")
                if sv is not None and str(sv).strip() and str(sv).strip().lower() != "null":
                    if cur_type == "section":
                        raise CanvasToolError(f"{ctx}: 分区节点不支持嵌套在其他分区内")
                    sec_ref = str(sv).strip()
                    if _resolve_static_type(sec_ref, ctx) != "section":
                        raise CanvasToolError(f"{ctx}: section {sec_ref} 必须是分区节点")
            from_spec = raw_op.get("from")
            if from_spec is not None and not isinstance(from_spec, dict):
                raise CanvasToolError(f"{ctx}: from 必须是对象")
            pos = _validate_position(raw_op.get("position"), ctx)
            parsed_ops.append({
                "idx": i, "op": op_name, "id": target_id, "cur_type": cur_type,
                "data": data_clean, "has_section": has_section, "section": sec_ref,
                "from": from_spec, "position": pos,
            })

        elif op_name == "remove_node":
            target_id = str(raw_op.get("id") or "").strip()
            if not target_id:
                raise CanvasToolError(f"{ctx}: 缺少目标节点 id")
            _resolve_static_type(target_id, ctx)
            est_removed += 1
            parsed_ops.append({"idx": i, "op": op_name, "id": target_id})

        elif op_name == "connect":
            src = str(raw_op.get("source") or "").strip()
            tgt = str(raw_op.get("target") or "").strip()
            handle = str(raw_op.get("handle") or "").strip()
            if not src or not tgt or handle not in _VALID_HANDLES:
                raise CanvasToolError(f"{ctx}: connect 需要有效的 source、target 与 handle")
            if src == tgt:
                raise CanvasToolError(f"{ctx}: 不能将节点连接到自身")
            st = _resolve_static_type(src, ctx)
            tt = _resolve_static_type(tgt, ctx)
            if not canvas_projects._edge_types_allowed(st, tt, handle):
                raise CanvasToolError(f"{ctx}: 不支持从 {st} 连接到 {tgt}（{tt}）的 {handle} 端口")
            parsed_ops.append({"idx": i, "op": op_name, "source": src, "target": tgt, "handle": handle})

        elif op_name == "disconnect":
            src = str(raw_op.get("source") or "").strip()
            tgt = str(raw_op.get("target") or "").strip()
            handle_raw = raw_op.get("handle")
            handle = str(handle_raw).strip() if handle_raw is not None and str(handle_raw).strip() else None
            if not src or not tgt:
                raise CanvasToolError(f"{ctx}: disconnect 需要有效的 source 与 target")
            if handle is not None and handle not in _VALID_HANDLES:
                raise CanvasToolError(f"{ctx}: 不支持的 handle={handle}")
            _resolve_static_type(src, ctx)
            _resolve_static_type(tgt, ctx)
            parsed_ops.append({"idx": i, "op": op_name, "source": src, "target": tgt, "handle": handle})

        elif op_name == "import_job":
            raw_job = str(raw_op.get("job") or "").strip()
            if not raw_job:
                raise CanvasToolError(f"{ctx}: 缺少工单号或链接 job")
            mode = str(raw_op.get("mode") or "film").strip()
            if mode not in ("film", "expand"):
                raise CanvasToolError(f"{ctx}: import_job.mode 仅支持 film 或 expand")
            sec_raw = raw_op.get("section")
            sec_ref = None
            if mode == "film" and sec_raw is not None and str(sec_raw).strip() and str(sec_raw).strip().lower() != "null":
                sec_ref = str(sec_raw).strip()
                if _resolve_static_type(sec_ref, ctx) != "section":
                    raise CanvasToolError(f"{ctx}: section {sec_ref} 必须是分区节点")
            pos = _validate_position(raw_op.get("position"), ctx)
            det_nid = None
            if mode == "film":
                seed = ref or f"idx:{i}"
                det_nid = _deterministic_nid(binding.cid, binding.sid, key, seed, "imported_film")
                if ref:
                    ref_types[ref] = "imported_film"
                    ref_to_det_nid[ref] = det_nid
                known_types[det_nid] = "imported_film"
                est_added += 1
            elif ref:
                # expand 模式若传 ref，绑定到展开产出的 SmartFilmNode，可供后续 op 引用
                ref_types[ref] = "smart_film"
            parsed_ops.append({
                "idx": i, "op": op_name, "ref": ref, "det_nid": det_nid,
                "job": raw_job, "mode": mode, "section": sec_ref,
                "title": str(raw_op.get("title") or "").strip()[:60] or None,
                "position": pos,
            })

    if len(snap_nodes_by_id) + est_added - est_removed > _MAX_CANVAS_NODES:
        raise CanvasToolError(f"画布节点总数不能超过 {_MAX_CANVAS_NODES} 个")

    # 3. Preflight / materialization OUTSIDE _canvas_lock (Rule R1)
    trusted_allowed = (
        _trusted_allowed_jobs(binding.actor, doc_snap, session_job_name=binding.session_job.name)
        if binding.restricted
        else None
    )
    materialized_by_idx: dict[int, dict[str, Any]] = {}
    expanded_by_idx: dict[int, tuple[list[dict[str, Any]], list[dict[str, Any]]]] = {}
    trusted_bgm_urls: list[str] = []
    created_files: list[Path] = []
    committed = False

    def _cleanup_orphaned_files() -> None:
        if committed or not created_files:
            return
        up_root = canvas_projects._canvas_uploads_dir(binding.cid).resolve()
        try:
            with canvas_projects._canvas_lock(binding.cid):
                live_doc = canvas_projects._read_canvas_doc(binding.cid)
                referenced: set[str] = set()
                referenced_resolved: set[Path] = set()
                for n in (live_doc.get("nodes") or []):
                    nd = n.get("data") or {}
                    for k in ("asset_file", "audio_file"):
                        v = str(nd.get(k) or "").strip()
                        if v:
                            referenced.add(v)
                            try:
                                referenced_resolved.add((common.ROOT / v).resolve())
                            except OSError:
                                pass
                for fp_path in created_files:
                    try:
                        rp = fp_path.resolve()
                        if not rp.is_relative_to(up_root):
                            continue
                        if common.rel(fp_path) in referenced or rp in referenced_resolved:
                            continue
                        fp_path.unlink(missing_ok=True)
                    except OSError:
                        pass
        except (canvas_projects.CanvasError, OSError):
            # 画布已删除或无法安全读取实时文档时放弃清理，避免误删并发已提交的内容寻址上传文件
            return

    replay_payload: dict[str, Any] | None = None
    replay_sync: dict[str, Any] | None = None
    replay_run_pending = False
    replay_gen_targets: list[str] = []
    sync_info: dict[str, Any] = {}
    result: dict[str, Any] = {}
    gen_targets: list[str] = []

    try:
        for pop in parsed_ops:
            idx = pop["idx"]
            op_name = pop["op"]
            if op_name in ("add_node", "update_node") and pop.get("from"):
                ntype = pop["type"] if op_name == "add_node" else pop["cur_type"]
                extra, default_title = _materialize_from_source(
                    idx, ntype, pop["from"],
                    binding=binding, doc_snap=doc_snap, trusted_allowed=trusted_allowed,
                    created_files=created_files,
                )
                materialized_by_idx[idx] = {"extra": extra, "default_title": default_title}
            elif op_name == "import_job":
                job_id = canvas_projects._parse_job_ref(pop["job"])
                if binding.restricted and not canvas_projects._can_read_job(
                    job_id, binding.actor, True, canvas_doc=doc_snap, allowed_jobs=trusted_allowed,
                ):
                    raise CanvasToolError(f"ops[{idx}] import_job: 无权访问工单 {job_id}")
                if pop["mode"] == "film":
                    imp = canvas_projects.import_job(binding.cid, binding.actor, binding.restricted, {"ref": job_id})
                    materialized_by_idx[idx] = {
                        "job_id": imp["job_id"],
                        "title": pop["title"] or imp.get("title") or imp["job_id"],
                        "aspect": imp.get("aspect") or "9:16",
                    }
                else:
                    plan_nodes, plan_edges = canvas_projects.plan_expand_job(
                        job_id, binding.actor, binding.restricted, doc_snap,
                        anchor_x=80.0, anchor_y=80.0,
                        id_seed=f"{binding.cid}|{binding.sid}|{key}|{idx}",
                        trusted_urls_out=trusted_bgm_urls,
                        allowed_jobs=trusted_allowed,
                    )
                    expanded_by_idx[idx] = (plan_nodes, plan_edges)

        # 4. Single atomic commit inside _canvas_lock (Rule R1: zero public canvas_projects calls inside)
        with canvas_projects._canvas_lock(binding.cid):
            doc = canvas_projects._read_canvas_doc(binding.cid)
            canvas_projects._check_canvas_access(doc, binding.actor, binding.restricted)

            # Re-check receipt under lock
            rec2 = (doc.get("agent_receipts") or {}).get(receipt_key)
            if isinstance(rec2, dict):
                if rec2.get("fp") != fp:
                    raise CanvasToolError("idempotency_key 已用于不同内容，请换一个 key")
                replay_payload = dict(rec2.get("result") or {})
                replay_payload["replayed"] = True
                replay_run_pending = bool(rec2.get("run_pending"))
                replay_gen_targets = list(rec2.get("gen_targets") or [])
                replay_sync = {
                    "rev": int(replay_payload.get("rev") or doc.get("rev") or 1),
                    "base_rev": int(replay_payload.get("base_rev") or doc.get("rev") or 1),
                    "summary": str(rec2.get("summary") or "幂等重放画布编辑"),
                    "changes": rec2.get("sync_changes") or {
                        "added_nodes": [], "updated_nodes": [], "removed_nodes": [],
                        "added_edges": [], "removed_edges": [], "layout_only": False,
                    },
                    "focus_node_ids": rec2.get("focus_node_ids") or [],
                    "fit": str(rec2.get("fit") or "none"),
                }
            else:
                base_rev = int(doc.get("rev") or 1)
                before_nodes = {str(n["id"]): deepcopy(n) for n in (doc.get("nodes") or [])}
                before_edges = {str(e["id"]): deepcopy(e) for e in (doc.get("edges") or [])}

                nodes = deepcopy(doc.get("nodes") or [])
                edges = deepcopy(doc.get("edges") or [])
                nodes_by_id = {str(n["id"]): n for n in nodes}
                dom_aspect = _dominant_aspect(nodes)

                ref_map: dict[str, str] = {}
                created_map: dict[str, str] = {}
                new_ids: list[str] = []
                explicit_pos_ids: set[str] = set()
                warnings: list[str] = []
                pending_shot_order_checks: list[tuple[int, str]] = []

                def _resolve_id(ident: str, ctx_label: str) -> str:
                    if ident.startswith("$"):
                        if ident not in ref_map:
                            raise CanvasToolError(f"{ctx_label}: 引用 {ident} 未解析")
                        return ref_map[ident]
                    return ident

                def _alloc_unique_det_id(det_nid: str) -> str:
                    """分配唯一节点 ID；绝不覆写已存在的无关节点。"""
                    if det_nid not in nodes_by_id:
                        return det_nid
                    for suffix in range(2, 1000):
                        cand = f"{det_nid}-{suffix}"
                        if cand not in nodes_by_id:
                            return cand
                    raise CanvasToolError(f"无法为节点分配唯一 ID：{det_nid}")

                def _resolve_list_refs(items: list[str], ctx_label: str) -> list[str]:
                    return [_resolve_id(x, ctx_label) for x in items]

                def _resolve_trims_refs(trims: dict[str, dict[str, float]], ctx_label: str) -> dict[str, dict[str, float]]:
                    return {_resolve_id(k, ctx_label): v for k, v in trims.items()}

                def _active_batch_protected_nids() -> set[str]:
                    protected: set[str] = set()
                    with canvas_projects._BATCH_LOCK:
                        abid = canvas_projects._BATCH_ACTIVE_BY_CID.get(binding.cid)
                        bs = canvas_projects._BATCH_RUNS.get(abid) if abid else None
                        if isinstance(bs, dict) and bs.get("status") == "running":
                            failed_s = set(bs.get("failed_node_ids") or [])
                            for x in (bs.get("queued_node_ids") or []):
                                if x not in failed_s:
                                    protected.add(str(x))
                            for x in (bs.get("finalize_smart_film_ids") or []):
                                if x not in failed_s:
                                    protected.add(str(x))
                            if bs.get("for_smart_film_id") and bs["for_smart_film_id"] not in failed_s:
                                protected.add(str(bs["for_smart_film_id"]))
                    if not protected and canvas_projects._batch_lock_is_live(binding.cid):
                        for r in (doc.get("receipts") or {}).values():
                            if isinstance(r, dict) and r.get("batch_id") and r.get("status") in ("starting", "started", "running"):
                                for x in (r.get("queued_node_ids") or []):
                                    protected.add(str(x))
                                for x in (r.get("finalize_smart_film_ids") or []):
                                    protected.add(str(x))
                                if r.get("for_smart_film_id"):
                                    protected.add(str(r["for_smart_film_id"]))
                    return protected

                _MAT_IMMUTABLE_KEYS = (
                    "asset_file", "asset_sha256", "audio_file", "audio_sha256",
                    "remote_url", "persona_id", "bgm_id", "bgm_name", "bgm_artist", "bgm_mood",
                    "audio_duration", "provenance", "origin", "width", "height",
                )

                for pop in parsed_ops:
                    idx = pop["idx"]
                    op_name = pop["op"]
                    ctx = f"ops[{idx}] {op_name}"

                    if op_name == "add_section":
                        nid = _alloc_unique_det_id(pop["det_nid"])
                        if pop["ref"]:
                            ref_map[pop["ref"]] = nid
                            created_map[pop["ref"]] = nid
                        node_obj: dict[str, Any] = {
                            "id": nid,
                            "type": "section",
                            "position": dict(pop["position"]) if pop["position"] is not None else {"x": 80.0, "y": 80.0},
                            "style": {"width": 460.0, "height": 360.0},
                            "data": deepcopy(pop["data"]),
                        }
                        if pop["position"] is not None:
                            explicit_pos_ids.add(nid)
                        nodes.append(node_obj)
                        nodes_by_id[nid] = node_obj
                        new_ids.append(nid)

                    elif op_name == "add_node":
                        ntype = pop["type"]
                        nid = _alloc_unique_det_id(pop["det_nid"])
                        if pop["ref"]:
                            ref_map[pop["ref"]] = nid
                            created_map[pop["ref"]] = nid

                        mat = materialized_by_idx.get(idx) or {}
                        extra_data = deepcopy(mat.get("extra") or {})
                        data = deepcopy(pop["data"])
                        if "muted_shots" in data:
                            data["muted_shots"] = _resolve_list_refs(data["muted_shots"], ctx)
                        if "shot_trims" in data:
                            data["shot_trims"] = _resolve_trims_refs(data["shot_trims"], ctx)

                        merged_data: dict[str, Any] = {}
                        if ntype == "image":
                            merged_data["model"] = "qwen-image-2.1"
                            merged_data["aspect"] = dom_aspect
                            merged_data["title"] = mat.get("default_title") or "图片节点"
                        elif ntype == "video":
                            merged_data["model"] = "h3"
                            merged_data["duration"] = 5
                            merged_data["aspect"] = dom_aspect
                            merged_data["title"] = "分镜视频"
                        elif ntype == "audio":
                            merged_data["title"] = mat.get("default_title") or "音频节点"
                        elif ntype == "smart_film":
                            merged_data.update({
                                "title": "智能成片",
                                "film_aspect": dom_aspect if dom_aspect in canvas_projects.RENDERABLE_ASPECTS else "9:16",
                                "transition": "",
                                "subtitles_enabled": False,
                                "subtitle_style": "stroke_shadow",
                                "keep_source_audio": True,
                                "bgm_level_dbfs": -32.0,
                                "trim_breath": False,
                                "shot_order": [],
                            })
                        merged_data.update(extra_data)
                        merged_data.update(data)
                        for k_mat in _MAT_IMMUTABLE_KEYS:
                            if k_mat in extra_data:
                                merged_data[k_mat] = extra_data[k_mat]
                        if ntype == "audio" and "audio_mode" in extra_data and "audio_mode" not in pop["data"]:
                            merged_data["audio_mode"] = extra_data["audio_mode"]

                        sec_id = _resolve_id(pop["section"], ctx) if pop["section"] else None
                        if sec_id and (sec_id not in nodes_by_id or nodes_by_id[sec_id].get("type") != "section"):
                            raise CanvasToolError(f"{ctx}: 找不到目标分区 {sec_id}")

                        node_obj = {
                            "id": nid,
                            "type": ntype,
                            "position": dict(pop["position"]) if pop["position"] is not None else {"x": 80.0, "y": 80.0},
                            "data": merged_data,
                        }
                        if sec_id:
                            node_obj["parentId"] = sec_id
                            node_obj["extent"] = "parent"
                        if pop["position"] is not None:
                            explicit_pos_ids.add(nid)
                        nodes.append(node_obj)
                        nodes_by_id[nid] = node_obj
                        new_ids.append(nid)

                    elif op_name == "update_node":
                        nid = _resolve_id(pop["id"], ctx)
                        target = nodes_by_id.get(nid)
                        if target is None:
                            raise CanvasToolError(f"{ctx}: 节点 {nid} 不存在")
                        # 锁内复核节点实时类型，防止并发替换为不同类型的节点
                        live_type = str(target.get("type") or "")
                        if live_type != pop["cur_type"]:
                            raise CanvasToolError(
                                f"{ctx}: 节点 {nid} 类型已并发变更为 {live_type}（预期 {pop['cur_type']}），请重新读取画布后重试"
                            )
                        mat = materialized_by_idx.get(idx) or {}
                        extra_data = deepcopy(mat.get("extra") or {})
                        upd_data = deepcopy(pop["data"])
                        if "muted_shots" in upd_data:
                            upd_data["muted_shots"] = _resolve_list_refs(upd_data["muted_shots"], ctx)
                        if "shot_trims" in upd_data:
                            upd_data["shot_trims"] = _resolve_trims_refs(upd_data["shot_trims"], ctx)
                        if "shot_order" in upd_data:
                            resolved_order = _resolve_list_refs(upd_data["shot_order"], ctx)
                            if len(set(resolved_order)) != len(resolved_order):
                                raise CanvasToolError(f"{ctx}: shot_order 不能包含重复镜头 ID")
                            upd_data["shot_order"] = resolved_order
                            pending_shot_order_checks.append((idx, nid))

                        tdata = target.setdefault("data", {})
                        tdata.update(extra_data)
                        tdata.update(upd_data)
                        for k_mat in _MAT_IMMUTABLE_KEYS:
                            if k_mat in extra_data:
                                tdata[k_mat] = extra_data[k_mat]

                        if pop["has_section"]:
                            abs_x, abs_y = canvas_layout.get_abs_position(target, nodes_by_id)
                            new_sec = _resolve_id(pop["section"], ctx) if pop["section"] else None
                            if new_sec is None:
                                target.pop("parentId", None)
                                target.pop("extent", None)
                                target["position"] = (
                                    dict(pop["position"])
                                    if pop["position"] is not None
                                    else {"x": round(abs_x, 2), "y": round(abs_y, 2)}
                                )
                            else:
                                sec_node = nodes_by_id.get(new_sec)
                                if sec_node is None or sec_node.get("type") != "section":
                                    raise CanvasToolError(f"{ctx}: 目标分区 {new_sec} 不存在")
                                sx, sy = canvas_layout.get_abs_position(sec_node, nodes_by_id)
                                target["parentId"] = new_sec
                                target["extent"] = "parent"
                                target["position"] = (
                                    dict(pop["position"])
                                    if pop["position"] is not None
                                    else {"x": round(abs_x - sx, 2), "y": round(abs_y - sy, 2)}
                                )
                        elif pop["position"] is not None:
                            target["position"] = dict(pop["position"])

                    elif op_name == "remove_node":
                        nid = _resolve_id(pop["id"], ctx)
                        target = nodes_by_id.get(nid)
                        if target is None:
                            raise CanvasToolError(f"{ctx}: 节点 {nid} 不存在")
                        # Refuse deleting nodes with an in-flight task, active starting receipt, or active batch membership
                        if target.get("type") != "section" and nid in before_nodes:
                            h_check = canvas_projects.hydrate_node(
                                target, binding.actor, binding.restricted, canvas_doc=doc,
                            )
                            if str(h_check.get("status") or "") in ("queued", "running", "waiting_agent"):
                                raise CanvasToolError(f"{ctx}: 节点 {nid} 正在生成，不能删除")
                            now_t = common.now_ts()
                            for rec_item in (doc.get("receipts") or {}).values():
                                if (
                                    isinstance(rec_item, dict)
                                    and rec_item.get("status") == "starting"
                                    and rec_item.get("node_id") == nid
                                    and (now_t - canvas_projects._to_unix_ts(rec_item.get("created_at"))) < canvas_projects._STARTING_RECEIPT_TTL_S
                                ):
                                    raise CanvasToolError(f"{ctx}: 节点 {nid} 正在提交生成，不能删除")
                            if nid in _active_batch_protected_nids():
                                raise CanvasToolError(f"{ctx}: 节点 {nid} 已在当前批量生成队列中，不能删除")
                        if target.get("type") == "section":
                            sx, sy = canvas_layout.get_abs_position(target, nodes_by_id)
                            for child in nodes:
                                if child.get("parentId") == nid:
                                    cx = float((child.get("position") or {}).get("x") or 0.0)
                                    cy = float((child.get("position") or {}).get("y") or 0.0)
                                    child.pop("parentId", None)
                                    child.pop("extent", None)
                                    child["position"] = {"x": round(sx + cx, 2), "y": round(sy + cy, 2)}
                        nodes = [n for n in nodes if n.get("id") != nid]
                        nodes_by_id.pop(nid, None)
                        edges = [e for e in edges if e.get("source") != nid and e.get("target") != nid]
                        for n in nodes:
                            if n.get("type") == "smart_film":
                                nd = n.get("data") or {}
                                if isinstance(nd.get("shot_order"), list):
                                    nd["shot_order"] = [x for x in nd["shot_order"] if x != nid]
                                if isinstance(nd.get("muted_shots"), list):
                                    nd["muted_shots"] = [x for x in nd["muted_shots"] if x != nid]
                                if isinstance(nd.get("shot_trims"), dict):
                                    nd["shot_trims"].pop(nid, None)

                    elif op_name == "connect":
                        src = _resolve_id(pop["source"], ctx)
                        tgt = _resolve_id(pop["target"], ctx)
                        handle = pop["handle"]
                        sn = nodes_by_id.get(src)
                        tn = nodes_by_id.get(tgt)
                        if sn is None or tn is None:
                            raise CanvasToolError(f"{ctx}: 连线端点不存在（{src} -> {tgt}）")
                        st = str(sn.get("type") or "")
                        tt = str(tn.get("type") or "")
                        if not canvas_projects._edge_types_allowed(st, tt, handle):
                            raise CanvasToolError(f"{ctx}: 不支持从 {st} 连接到 {tgt}（{tt}）的 {handle} 端口")
                        if handle in _SINGLE_CAP_HANDLES:
                            replaced = [
                                e for e in edges
                                if e.get("target") == tgt and (e.get("targetHandle") or "ref") == handle and e.get("source") != src
                            ]
                            if replaced:
                                edges = [e for e in edges if e not in replaced]
                                warnings.append(f"ops[{idx}]: {tgt} 的 {handle} 已替换为 {src}")
                        if not any(
                            e.get("source") == src and e.get("target") == tgt and (e.get("targetHandle") or "ref") == handle
                            for e in edges
                        ):
                            seen_eids = {str(e.get("id") or "") for e in edges}
                            eid = canvas_projects._unique_edge_id(src, "out", tgt, handle, seen_eids)
                            edges.append({
                                "id": eid,
                                "source": src,
                                "target": tgt,
                                "sourceHandle": "out",
                                "targetHandle": handle,
                            })
                        if handle == "shots" and tt == "smart_film":
                            sorder = list((tn.setdefault("data", {})).get("shot_order") or [])
                            if src not in sorder:
                                sorder.append(src)
                                tn["data"]["shot_order"] = sorder

                    elif op_name == "disconnect":
                        src = _resolve_id(pop["source"], ctx)
                        tgt = _resolve_id(pop["target"], ctx)
                        handle = pop["handle"]
                        kept_edges: list[dict[str, Any]] = []
                        removed_shots = False
                        for e in edges:
                            e_handle = e.get("targetHandle") or "ref"
                            if e.get("source") == src and e.get("target") == tgt and (handle is None or e_handle == handle):
                                if e_handle == "shots":
                                    removed_shots = True
                                continue
                            kept_edges.append(e)
                        edges = kept_edges
                        if removed_shots:
                            tn = nodes_by_id.get(tgt)
                            if tn is not None and tn.get("type") == "smart_film":
                                nd = tn.get("data") or {}
                                if isinstance(nd.get("shot_order"), list):
                                    nd["shot_order"] = [x for x in nd["shot_order"] if x != src]

                    elif op_name == "import_job":
                        if pop["mode"] == "film":
                            nid = _alloc_unique_det_id(pop["det_nid"])
                            if pop["ref"]:
                                ref_map[pop["ref"]] = nid
                                created_map[pop["ref"]] = nid
                            mat = materialized_by_idx[idx]
                            sec_id = _resolve_id(pop["section"], ctx) if pop["section"] else None
                            if sec_id and (sec_id not in nodes_by_id or nodes_by_id[sec_id].get("type") != "section"):
                                raise CanvasToolError(f"{ctx}: 找不到目标分区 {sec_id}")
                            fdata = {
                                "title": mat["title"],
                                "job_id": mat["job_id"],
                                "slot_id": "",
                                "aspect": mat["aspect"],
                            }
                            node_obj = {
                                "id": nid,
                                "type": "imported_film",
                                "position": dict(pop["position"]) if pop["position"] is not None else {"x": 80.0, "y": 80.0},
                                "data": fdata,
                            }
                            if sec_id:
                                node_obj["parentId"] = sec_id
                                node_obj["extent"] = "parent"
                            if pop["position"] is not None:
                                explicit_pos_ids.add(nid)
                            nodes.append(node_obj)
                            nodes_by_id[nid] = node_obj
                            new_ids.append(nid)
                        else:
                            plan_nodes, plan_edges = expanded_by_idx[idx]
                            existing_set = set(nodes_by_id.keys())
                            p_nodes, p_edges = canvas_projects._remap_planned_graph_ids(
                                deepcopy(plan_nodes), deepcopy(plan_edges), existing_set,
                            )
                            expanded_sf_id = ""
                            for pn in p_nodes:
                                nodes.append(pn)
                                pnid = str(pn["id"])
                                nodes_by_id[pnid] = pn
                                new_ids.append(pnid)
                                if pn.get("type") == "smart_film" and not expanded_sf_id:
                                    expanded_sf_id = pnid
                            edges.extend(p_edges)
                            if pop["ref"]:
                                if not expanded_sf_id:
                                    raise CanvasToolError(f"{ctx}: 展开工单未产出智能成片节点，无法绑定引用 {pop['ref']}")
                                ref_map[pop["ref"]] = expanded_sf_id
                                created_map[pop["ref"]] = expanded_sf_id

                # Validate final smart_film shot_order against final post-batch connected shots
                for chk_idx, film_nid in pending_shot_order_checks:
                    sf_obj = nodes_by_id.get(film_nid)
                    if sf_obj is None:
                        continue
                    final_order = list((sf_obj.get("data") or {}).get("shot_order") or [])
                    connected_shots = [
                        str(e.get("source") or "")
                        for e in edges
                        if e.get("target") == film_nid and (e.get("targetHandle") or "ref") == "shots"
                    ]
                    if sorted(final_order) != sorted(connected_shots) or len(set(final_order)) != len(final_order):
                        raise CanvasToolError(
                            f"ops[{chk_idx}] update_node: shot_order 必须是该智能成片已连入镜头（{connected_shots}）的完整排列"
                        )

                if len(nodes) > _MAX_CANVAS_NODES:
                    raise CanvasToolError(f"画布节点总数不能超过 {_MAX_CANVAS_NODES} 个（当前将达 {len(nodes)}）")

                if trusted_bgm_urls:
                    turls = list(doc.get("trusted_audio_urls") or [])
                    for u in trusted_bgm_urls:
                        if u not in turls:
                            turls.append(u)
                    doc["trusted_audio_urls"] = turls[-128:]

                # Run the exact save_canvas normalization pipeline
                nodes = canvas_projects._sanitize_nodes(nodes)
                nodes = canvas_projects._merge_server_owned_keys(doc, nodes, binding.actor, binding.restricted)
                valid_ids = {n["id"] for n in nodes}
                node_types = {n["id"]: str(n.get("type") or "video") for n in nodes}
                edges = canvas_projects._sanitize_edges(edges, valid_node_ids=valid_ids, node_types=node_types)

                # Layout (pure, in-memory)
                if layout_mode == "auto":
                    nodes = canvas_layout.auto_layout(nodes, edges)
                elif layout_mode == "append":
                    nodes = canvas_layout.append_layout(nodes, edges, new_ids, pinned_ids=explicit_pos_ids)
                else:
                    placed_so_far = [n for n in nodes if n["id"] not in set(new_ids) or n["id"] in explicit_pos_ids]
                    for n in nodes:
                        nid = n["id"]
                        if nid in new_ids and nid not in explicit_pos_ids and not n.get("parentId"):
                            nw, nh = canvas_layout.default_size(n)
                            n["position"] = canvas_layout.find_free_position(80.0, 80.0, nw, nh, placed_so_far)
                            placed_so_far.append(n)
                    nodes = canvas_layout.sort_nodes_parents_first(nodes)

                changes_lists, semantically_updated_list, focus_node_ids = _diff_canvas(
                    before_nodes, before_edges, nodes, edges,
                )
                added_nodes_list = list(changes_lists["added_nodes"])
                final_nodes_by_id = {str(n["id"]): n for n in nodes}
                after_edges_by_id = {str(e["id"]): e for e in edges}

                # 收集因入边增删而受影响的下游节点，确保纯改连线时 run=true 也能触发目标重生成
                edge_touched_targets: list[str] = []
                for eid in changes_lists["added_edges"]:
                    tgt_id = str((after_edges_by_id.get(eid) or {}).get("target") or "")
                    if tgt_id and tgt_id in final_nodes_by_id:
                        edge_touched_targets.append(tgt_id)
                for eid in changes_lists["removed_edges"]:
                    tgt_id = str((before_edges.get(eid) or {}).get("target") or "")
                    if tgt_id and tgt_id in final_nodes_by_id:
                        edge_touched_targets.append(tgt_id)

                touched_all = list(dict.fromkeys(added_nodes_list + semantically_updated_list + edge_touched_targets))
                gen_targets = [
                    nid for nid in touched_all
                    if nid in final_nodes_by_id
                    and (
                        canvas_projects._is_node_generatable(final_nodes_by_id[nid])
                        or final_nodes_by_id[nid].get("type") == "smart_film"
                    )
                ]

                was_empty = len(before_nodes) == 0 and len(nodes) > 0
                fit_hint = "all" if was_empty else ("focus" if focus_node_ids else "none")
                summary_text = _summarize_mutate_changes(changes_lists, final_nodes_by_id)

                new_rev = base_rev + 1
                doc["nodes"] = nodes
                doc["edges"] = edges
                doc["rev"] = new_rev
                doc["updated_at"] = common.now_ts()

                film_nids = [nid for nid, n in final_nodes_by_id.items() if n.get("type") == "smart_film"]
                if run_after:
                    next_hint = "蓝图已落盘并触发生成。"
                elif film_nids:
                    next_hint = f"蓝图已就绪（0 成本）。确认后用 canvas_generate(scope='film', targets=['{film_nids[0]}']) 生成。"
                else:
                    next_hint = "蓝图已就绪（0 成本）。确认后用 canvas_generate 发起生成。"

                result = {
                    "ok": True,
                    "rev": new_rev,
                    "base_rev": base_rev,
                    "replayed": False,
                    "created": created_map,
                    "changes": {
                        "added_nodes": len(changes_lists["added_nodes"]),
                        "updated_nodes": len(changes_lists["updated_nodes"]),
                        "removed_nodes": len(changes_lists["removed_nodes"]),
                        "added_edges": len(changes_lists["added_edges"]),
                        "removed_edges": len(changes_lists["removed_edges"]),
                    },
                    "focus_node_ids": focus_node_ids,
                    "warnings": warnings,
                    "next": next_hint,
                }
                agent_recs = doc.setdefault("agent_receipts", {})
                agent_recs[receipt_key] = {
                    "kind": "mutate",
                    "fp": fp,
                    "created_at": common.now_ts(),
                    "summary": summary_text,
                    "sync_changes": changes_lists,
                    "focus_node_ids": focus_node_ids,
                    "fit": fit_hint,
                    "run_pending": bool(run_after and gen_targets),
                    "gen_targets": list(gen_targets),
                    "result": deepcopy(result),
                }
                doc["agent_receipts"] = _trim_agent_receipts(agent_recs)
                canvas_projects._write_canvas_doc(binding.cid, doc)
                committed = True

                sync_info = {
                    "rev": new_rev,
                    "base_rev": base_rev,
                    "summary": summary_text,
                    "changes": changes_lists,
                    "focus_node_ids": focus_node_ids,
                    "fit": fit_hint,
                }
    except BaseException:
        _cleanup_orphaned_files()
        raise

    # 5. Outside lock: replay or emit sync + optional run
    if replay_payload is not None:
        _cleanup_orphaned_files()
        assert replay_sync is not None
        _emit_canvas_sync(
            emit,
            cid=binding.cid,
            rev=replay_sync["rev"],
            base_rev=replay_sync["base_rev"],
            op="mutate",
            call_id=call_id,
            idempotency_key=key,
            replayed=True,
            summary=replay_sync["summary"],
            changes=replay_sync["changes"],
            focus_node_ids=replay_sync["focus_node_ids"],
            active=False,
            fit=replay_sync["fit"],
        )
        if run_after and replay_run_pending:
            _run_mutate_generate(replay_gen_targets, replay_payload)
        return _json_result(replay_payload)

    _emit_canvas_sync(
        emit,
        cid=binding.cid,
        rev=sync_info["rev"],
        base_rev=sync_info["base_rev"],
        op="mutate",
        call_id=call_id,
        idempotency_key=key,
        replayed=False,
        summary=sync_info["summary"],
        changes=sync_info["changes"],
        focus_node_ids=sync_info["focus_node_ids"],
        active=False,
        fit=sync_info["fit"],
    )

    if run_after and gen_targets:
        _run_mutate_generate(gen_targets, result)

    return _json_result(result)


# ── Tool 3: canvas_layout ─────────────────────────────────────────────

def _exec_canvas_layout(
    args: dict[str, Any],
    *,
    binding: CanvasBinding,
    call_id: str,
    emit,
) -> str:
    key = _validate_idempotency_key(args)
    scope = str(args.get("scope") or "").strip()
    if scope not in ("all", "section", "nodes"):
        raise CanvasToolError("scope 必须是 all / section / nodes 之一")
    section_id = str(args.get("section_id") or "").strip() or None
    node_ids_raw = args.get("node_ids")
    node_ids = [str(x).strip() for x in node_ids_raw[:200] if str(x).strip()] if isinstance(node_ids_raw, list) else []

    if scope == "section" and not section_id:
        raise CanvasToolError("scope=section 时必须提供 section_id")
    if scope == "nodes" and not node_ids:
        raise CanvasToolError("scope=nodes 时必须提供非空 node_ids")

    receipt_key = f"{binding.sid}:{key}"
    fp = hashlib.sha256(_canonical_json({"kind": "layout", "scope": scope, "section_id": section_id, "node_ids": node_ids}).encode("utf-8")).hexdigest()

    replay_payload: dict[str, Any] | None = None
    replay_sync: dict[str, Any] | None = None
    sync_info: dict[str, Any] = {}
    result: dict[str, Any] = {}

    # Single commit lock (Rule R1)
    with canvas_projects._canvas_lock(binding.cid):
        doc = canvas_projects._read_canvas_doc(binding.cid)
        canvas_projects._check_canvas_access(doc, binding.actor, binding.restricted)

        rec = (doc.get("agent_receipts") or {}).get(receipt_key)
        if isinstance(rec, dict):
            if rec.get("fp") != fp:
                raise CanvasToolError("idempotency_key 已用于不同内容，请换一个 key")
            replay_payload = dict(rec.get("result") or {})
            replay_payload["replayed"] = True
            replay_sync = {
                "rev": int(replay_payload.get("rev") or doc.get("rev") or 1),
                "base_rev": int(replay_payload.get("base_rev") or doc.get("rev") or 1),
                "summary": str(rec.get("summary") or "幂等重放自动排版"),
                "changes": rec.get("sync_changes") or {
                    "added_nodes": [], "updated_nodes": [], "removed_nodes": [],
                    "added_edges": [], "removed_edges": [], "layout_only": True,
                },
                "focus_node_ids": rec.get("focus_node_ids") or [],
                "fit": str(rec.get("fit") or "none"),
            }
        else:
            base_rev = int(doc.get("rev") or 1)
            nodes = deepcopy(doc.get("nodes") or [])
            edges = deepcopy(doc.get("edges") or [])
            nodes_by_id = {str(n["id"]): n for n in nodes}
            before_nodes = {nid: deepcopy(n) for nid, n in nodes_by_id.items()}
            before_edges = {str(e["id"]): deepcopy(e) for e in edges}

            if scope == "all":
                laid = canvas_layout.auto_layout(nodes, edges)
                summary_text = f"整张画布自动排版（{len(laid)} 个节点）"
                fit_hint = "all"
            elif scope == "section":
                assert section_id is not None
                sec = nodes_by_id.get(section_id)
                if sec is None or sec.get("type") != "section":
                    raise CanvasToolError(f"找不到分区节点 {section_id}")
                laid = canvas_layout.relayout_section(nodes, edges, section_id)
                laid = canvas_layout.resolve_overlaps(laid, [section_id])
                summary_text = f"重排分区「{str((sec.get('data') or {}).get('title') or section_id)[:24]}」并推开重叠"
                fit_hint = "focus"
            else:
                missing = [nid for nid in node_ids if nid not in nodes_by_id]
                if missing:
                    raise CanvasToolError(f"找不到以下节点：{', '.join(missing[:10])}")
                laid = canvas_layout.relayout_nodes(nodes, edges, node_ids)
                summary_text = f"重排 {len(node_ids)} 个指定节点"
                fit_hint = "focus"

            changes_lists, _, _ = _diff_canvas(before_nodes, before_edges, laid, edges)
            changes_lists["layout_only"] = True
            focus_ids = (
                [section_id] if scope == "section" and section_id
                else (node_ids[:40] if scope == "nodes" else list(changes_lists["updated_nodes"])[:40])
            )

            new_rev = base_rev + 1
            doc["nodes"] = laid
            doc["rev"] = new_rev
            doc["updated_at"] = common.now_ts()

            result = {
                "ok": True,
                "rev": new_rev,
                "base_rev": base_rev,
                "replayed": False,
                "scope": scope,
                "updated_nodes": len(changes_lists["updated_nodes"]),
                "focus_node_ids": focus_ids,
            }
            agent_recs = doc.setdefault("agent_receipts", {})
            agent_recs[receipt_key] = {
                "kind": "layout",
                "fp": fp,
                "created_at": common.now_ts(),
                "summary": summary_text,
                "sync_changes": changes_lists,
                "focus_node_ids": focus_ids,
                "fit": fit_hint,
                "result": result,
            }
            doc["agent_receipts"] = _trim_agent_receipts(agent_recs)
            canvas_projects._write_canvas_doc(binding.cid, doc)

            sync_info = {
                "rev": new_rev,
                "base_rev": base_rev,
                "summary": summary_text,
                "changes": changes_lists,
                "focus_node_ids": focus_ids,
                "fit": fit_hint,
            }

    if replay_payload is not None:
        assert replay_sync is not None
        _emit_canvas_sync(
            emit,
            cid=binding.cid,
            rev=replay_sync["rev"],
            base_rev=replay_sync["base_rev"],
            op="layout",
            call_id=call_id,
            idempotency_key=key,
            replayed=True,
            summary=replay_sync["summary"],
            changes=replay_sync["changes"],
            focus_node_ids=replay_sync["focus_node_ids"],
            active=False,
            fit=replay_sync["fit"],
        )
        return _json_result(replay_payload)

    _emit_canvas_sync(
        emit,
        cid=binding.cid,
        rev=sync_info["rev"],
        base_rev=sync_info["base_rev"],
        op="layout",
        call_id=call_id,
        idempotency_key=key,
        replayed=False,
        summary=sync_info["summary"],
        changes=sync_info["changes"],
        focus_node_ids=sync_info["focus_node_ids"],
        active=False,
        fit=sync_info["fit"],
    )
    return _json_result(result)


# ── Tool 4: canvas_generate ───────────────────────────────────────────

def _dry_check_node_blocker(
    node: dict[str, Any],
    edges: list[dict[str, Any]],
    nodes_by_id: dict[str, dict[str, Any]],
    hydrated: dict[str, dict[str, Any]],
    will_run_ids: set[str],
    session_job_resolved: Path,
) -> str | None:
    """Pure dry validation for preflight/guard (no lock, no disk writes)."""
    nid = str(node.get("id") or "")
    ntype = str(node.get("type") or "")
    data = node.get("data") or {}

    # Rule R2: own-job lease collision
    jid = str(data.get("job_id") or "").strip()
    if jid and ntype in ("image", "video", "audio", "smart_film"):
        try:
            jdir = store.job_dir(jid)
            df_chk = store.find_data_file(jdir) if jdir.is_dir() else None
            if jdir.resolve() == session_job_resolved or (df_chk is not None and df_chk.resolve().parent == session_job_resolved):
                return "该节点属于本会话工单，正在本轮回合中；请用 submit_job 处理或回合结束后在画布上生成"
        except OSError:
            pass

    incoming = [e for e in edges if e.get("target") == nid]
    ff_edges = [e for e in incoming if e.get("targetHandle") == "first_frame"]
    ref_edges = [e for e in incoming if e.get("targetHandle") in ("ref", None, "")]
    audio_edges = [e for e in incoming if e.get("targetHandle") == "audio_ref"]

    if ntype == "image":
        if not str(data.get("draft_prompt") or "").strip():
            return "缺少提示词 draft_prompt"
        if ff_edges:
            return "图片节点不支持首帧端口，请连接到参考图（ref）端口"
        if audio_edges:
            return "图片节点不支持音频参考端口"
        if len(ref_edges) > 9:
            return "参考图最多支持连接 9 张"
        try:
            canvas_projects.normalize_image_model(data.get("model"))
        except canvas_projects.CanvasError as e:
            return str(e)
        for e in ref_edges:
            src_id = str(e.get("source") or "")
            sn = nodes_by_id.get(src_id)
            if sn and src_id not in will_run_ids and not _has_node_output(sn, hydrated.get(src_id) or {}):
                return f"上游图片节点 {src_id} 尚无可用产物且不在本次生成范围内"
        return None

    if ntype == "video":
        if not str(data.get("draft_prompt") or "").strip():
            return "缺少提示词 draft_prompt"
        try:
            backend, _ = canvas_projects.normalize_video_model(data.get("model"))
        except canvas_projects.CanvasError as e:
            return str(e)
        if len(ff_edges) > 1:
            return "首帧端口最多只能连接 1 张图片"
        if len(audio_edges) > 1:
            return "音频参考端口最多只能连接 1 个音频节点"
        if ff_edges:
            if backend != "h3":
                return "当前模型不支持严格首帧端口，请改接到参考图端口或切换为 h3"
            if ref_edges:
                return "H3 严格首帧模式不能同时连接普通参考图"
            if audio_edges:
                return "H3 严格首帧与音频参考（audio_ref）互斥"
        if audio_edges and backend != "h3":
            return "音频参考（audio_ref）仅支持 h3 视频模型"
        if len(ref_edges) > 9:
            return "参考图最多支持连接 9 张"
        for e in (*ff_edges, *ref_edges, *audio_edges):
            src_id = str(e.get("source") or "")
            sn = nodes_by_id.get(src_id)
            if sn and src_id not in will_run_ids and not _has_node_output(sn, hydrated.get(src_id) or {}):
                return f"上游节点 {src_id} 尚无可用产物且不在本次生成范围内"
        return None

    if ntype == "audio":
        amode = str(data.get("audio_mode") or "").strip()
        if amode not in ("bgm_generate", "tts"):
            return f"音频模式 {amode or '未知'} 无需生成"
        prompt = str(data.get("draft_prompt") or "").strip()
        if amode == "bgm_generate":
            return "AI music generation is not available in this build; use the BGM library or upload audio"
            has_ref = bool(audio_edges)
            if not prompt and not has_ref:
                return "请填写音乐风格描述（draft_prompt）"
            mm = str(data.get("music_model") or "").strip().lower()
            if mm == "acestep" and has_ref:
                return "ACE-Step 模型不支持音频参考（audio_ref），请切换为 suno 或断开连线"
            if data.get("instrumental", True) is False and not str(data.get("lyrics") or "").strip() and not has_ref:
                return "非纯音乐模式请填写歌词（lyrics）"
        else:
            if not prompt:
                return "请填写配音文案（draft_prompt）"
            eng = str(data.get("tts_engine") or "volcano").strip().lower()
            if eng == "qwen3" and not str(data.get("persona_id") or "").strip() and not audio_edges:
                return "qwen3 复刻配音需要人设或连接上游参考音频"
            if eng == "qwen3" and not str(data.get("persona_id") or "").strip() and audio_edges:
                ref_src_id = str(audio_edges[0].get("source") or "")
                ref_sn = nodes_by_id.get(ref_src_id)
                if ref_sn is not None and ref_src_id not in will_run_ids:
                    ref_h = hydrated.get(ref_src_id) or {}
                    ref_local = str(ref_h.get("active_file") or (ref_sn.get("data") or {}).get("audio_file") or "").strip()
                    if not ref_local:
                        return "qwen3 复刻配音的参考音频必须是本地音频文件（上传或生成的音频），不支持仅含远程链接的 BGM 库曲目"
        for e in audio_edges:
            src_id = str(e.get("source") or "")
            sn = nodes_by_id.get(src_id)
            if sn and src_id not in will_run_ids and not _has_node_output(sn, hydrated.get(src_id) or {}):
                return f"上游音频节点 {src_id} 尚无可用产物且不在本次生成范围内"
        return None

    return None


def _classify_model_and_paid(node: dict[str, Any]) -> tuple[str, bool]:
    """Return (model_label, is_paid_external)."""
    return canvas_projects.classify_node_model_paid(node)


def _exec_canvas_generate(
    args: dict[str, Any],
    *,
    binding: CanvasBinding,
    call_id: str,
    emit,
    stop_ev,
) -> str:
    key = _validate_idempotency_key(args)
    scope = str(args.get("scope") or "").strip()
    if scope not in ("nodes", "upstream", "film", "all"):
        raise CanvasToolError("scope 必须是 nodes / upstream / film / all 之一")
    mode = str(args.get("mode") or "missing").strip()
    if mode not in ("missing", "regenerate"):
        raise CanvasToolError("mode 必须是 missing 或 regenerate")
    preflight = _parse_bool_arg(args, "preflight", default=False)
    confirm_paid = _parse_bool_arg(args, "confirm_paid", default=False)
    try:
        wait_s = max(0, min(600, int(args.get("wait_s") or 0)))
    except (TypeError, ValueError):
        wait_s = 0
    raw_targets = args.get("targets")
    if isinstance(raw_targets, list) and len(raw_targets) > 100:
        raise CanvasToolError("targets 最多支持传入 100 个节点，请分批调用或使用 scope='all'")
    targets_list = [str(x).strip() for x in raw_targets if str(x).strip()] if isinstance(raw_targets, list) else []

    doc = canvas_projects._read_canvas_doc(binding.cid)
    canvas_projects._check_canvas_access(doc, binding.actor, binding.restricted)

    receipt_key = f"{binding.sid}:{key}"
    fp = hashlib.sha256(
        _canonical_json({"kind": "generate", "scope": scope, "targets": targets_list, "mode": mode}).encode("utf-8")
    ).hexdigest()

    # 非预检调用先查 agent_receipts（早于 direct vs batch 分支选择），校验参数指纹防复键串用
    if not preflight:
        existing_rec = (doc.get("agent_receipts") or {}).get(receipt_key)
        if isinstance(existing_rec, dict):
            if existing_rec.get("fp") != fp:
                raise CanvasToolError("idempotency_key 已用于不同内容，请换一个 key")
            replay_res = dict(existing_rec.get("result") or {})
            replay_res["replayed"] = True
            replay_res["deduplicated"] = True
            _emit_canvas_sync(
                emit,
                cid=binding.cid,
                rev=int(replay_res.get("rev") or doc.get("rev") or 1),
                base_rev=int(doc.get("rev") or 1),
                op="generate",
                call_id=call_id,
                idempotency_key=key,
                replayed=True,
                summary=str(existing_rec.get("summary") or "幂等重放画布生成"),
                changes={
                    "added_nodes": [], "updated_nodes": [], "removed_nodes": [],
                    "added_edges": [], "removed_edges": [], "layout_only": False,
                },
                focus_node_ids=list(existing_rec.get("focus_node_ids") or [])[:40],
                batch_id=str(replay_res.get("batch_id") or "") or None,
                task_id=str(replay_res.get("task_id") or "") or None,
                active=False,
                fit="none",
            )
            return _json_result(replay_res)

    nodes = list(doc.get("nodes") or [])
    edges = list(doc.get("edges") or [])
    nodes_by_id = {str(n.get("id") or ""): n for n in nodes}

    sf_id = ""
    seed_ids: set[str] = set()
    explicit_non_section_targets: set[str] = set()

    if scope == "all":
        seed_ids = set(nodes_by_id.keys())
    elif scope == "film":
        if len(targets_list) != 1:
            raise CanvasToolError("scope=film 时 targets 必须传入恰好 1 个智能成片节点 id")
        sf_id = targets_list[0]
        sf_node = nodes_by_id.get(sf_id)
        if sf_node is None or sf_node.get("type") != "smart_film":
            raise CanvasToolError(f"找不到指定的智能成片节点：{sf_id}")
        seed_ids.add(sf_id)
        queue = [sf_id]
        visited = {sf_id}
        while queue:
            cur = queue.pop(0)
            for e in edges:
                if e.get("target") == cur:
                    src = str(e.get("source") or "")
                    if src in nodes_by_id and src not in visited:
                        visited.add(src)
                        seed_ids.add(src)
                        queue.append(src)
    else:
        if not targets_list:
            raise CanvasToolError(f"scope={scope} 时必须提供非空 targets")
        missing = [t for t in targets_list if t not in nodes_by_id]
        if missing:
            raise CanvasToolError(f"找不到以下目标节点：{', '.join(missing[:10])}")
        for tid in targets_list:
            n = nodes_by_id[tid]
            if n.get("type") == "section":
                for child in nodes:
                    if child.get("parentId") == tid:
                        cid_n = str(child.get("id") or "")
                        seed_ids.add(cid_n)
                        explicit_non_section_targets.add(cid_n)
            else:
                seed_ids.add(tid)
                explicit_non_section_targets.add(tid)
        if scope == "upstream":
            queue = list(seed_ids)
            visited = set(seed_ids)
            while queue:
                cur = queue.pop(0)
                for e in edges:
                    if e.get("target") == cur:
                        src = str(e.get("source") or "")
                        if src in nodes_by_id and src not in visited:
                            visited.add(src)
                            seed_ids.add(src)
                            queue.append(src)

    # Full subgraph cycle detection (same as batch_generate)
    canvas_projects._build_topological_waves(seed_ids, edges, nodes_by_id)

    hydrated = canvas_projects.hydrate_canvas(doc, binding.actor, binding.restricted)
    only_missing = mode == "missing"
    session_job_resolved = binding.session_job.resolve()

    smart_film_targets: list[str] = (
        [sf_id] if scope == "film" and sf_id
        else sorted(
            nid for nid in seed_ids
            if (nodes_by_id.get(nid) or {}).get("type") == "smart_film"
        )
    )
    if not sf_id and len(smart_film_targets) == 1:
        sf_id = smart_film_targets[0]

    candidate_run: list[str] = []
    skip_ids: list[str] = []
    blocked: dict[str, str] = {}
    own_job_blocked: list[str] = []

    for nid in sorted(seed_ids):
        n = nodes_by_id.get(nid)
        if n is None or n.get("type") in ("section", "smart_film"):
            continue
        if not canvas_projects._is_node_generatable(n):
            # Explicitly targeted (or direct upstream of targeted film) image/video missing prompt -> report blocker
            if (
                (nid in explicit_non_section_targets or scope == "film")
                and n.get("type") in ("image", "video")
                and not _has_node_output(n, hydrated.get(nid) or {})
            ):
                blocked[nid] = "缺少提示词 draft_prompt"
            continue
        h = hydrated.get(nid) or {}
        if only_missing and canvas_projects._node_already_ready_clean(
            n, h, doc=doc, edges=edges, actor=binding.actor, restricted=binding.restricted,
        ):
            skip_ids.append(nid)
            continue
        candidate_run.append(nid)

    # Check R2 & structural blockers on candidate_run (knowing which upstream nodes will run)
    will_run_set = set(candidate_run)
    run_ids: list[str] = []
    for nid in candidate_run:
        n = nodes_by_id[nid]
        reason = _dry_check_node_blocker(n, edges, nodes_by_id, hydrated, will_run_set, session_job_resolved)
        if reason:
            blocked[nid] = reason
            if "本会话工单" in reason:
                own_job_blocked.append(nid)
        else:
            run_ids.append(nid)

    run_set = set(run_ids)

    # Evaluate SmartFilm targets cleanly across film/all/section/nodes scopes (BE-H3 + BE-M4)
    film_run_ids: list[str] = []
    for f_nid in smart_film_targets:
        sf_node = nodes_by_id.get(f_nid)
        if sf_node is None:
            continue
        sf_jid = str((sf_node.get("data") or {}).get("job_id") or "").strip()
        if sf_jid:
            try:
                sf_jdir = store.job_dir(sf_jid)
                sf_df = store.find_data_file(sf_jdir) if sf_jdir.is_dir() else None
                if sf_jdir.resolve() == session_job_resolved or (sf_df is not None and sf_df.resolve().parent == session_job_resolved):
                    reason = "该节点属于本会话工单，正在本轮回合中；请用 submit_job 处理或回合结束后在画布上生成"
                    blocked[f_nid] = reason
                    own_job_blocked.append(f_nid)
                    continue
            except OSError:
                pass

        # Collect upstream subgraph of this SmartFilm node
        sf_upstream: set[str] = set()
        q_sf = [f_nid]
        seen_sf = {f_nid}
        while q_sf:
            cur_sf = q_sf.pop(0)
            for e in edges:
                if e.get("target") == cur_sf:
                    s_id = str(e.get("source") or "")
                    if s_id in nodes_by_id and s_id not in seen_sf:
                        seen_sf.add(s_id)
                        sf_upstream.add(s_id)
                        q_sf.append(s_id)

        sf_h = hydrated.get(f_nid) or {}
        sf_rd = sf_h.get("smart_film_readiness") or {}
        upstream_will_run = bool(sf_upstream & run_set)

        # mode="missing": skip smart_film if already rendered, clean, not stale, and no upstream will run
        if (
            only_missing
            and not upstream_will_run
            and str(sf_h.get("status") or "") == "done"
            and bool(sf_h.get("active_file"))
            and not sf_rd.get("stale_since_last_render")
            and not sf_rd.get("missing_node_ids")
            and not sf_rd.get("audio_issues")
        ):
            skip_ids.append(f_nid)
            continue

        # Check all directly connected shots and bgm/vo audio nodes
        shot_ids = canvas_projects._ordered_smart_film_shot_ids(doc, sf_node)
        audio_in_ids = [
            str(e.get("source") or "")
            for e in edges
            if e.get("target") == f_nid and e.get("targetHandle") in ("bgm", "vo")
        ]
        if not shot_ids:
            blocked[f_nid] = "智能成片未连接任何上游视频镜头"
            continue

        sf_blocked_reasons: list[str] = []
        blocked_ups = sorted(u for u in sf_upstream if u in blocked)
        if blocked_ups:
            sf_blocked_reasons.append(f"上游节点被阻塞（{', '.join(blocked_ups[:6])}）")

        for sid_n in shot_ids:
            if sid_n in run_set:
                continue
            sn = nodes_by_id.get(sid_n)
            sh = hydrated.get(sid_n) or {}
            st = str(sh.get("status") or "idle")
            if sn is None:
                sf_blocked_reasons.append(f"镜头 {sid_n} 不存在")
            elif st in ("queued", "running", "waiting_agent"):
                sf_blocked_reasons.append(f"镜头 {sid_n} 正在生成中（{st}）")
            elif st == "failed" or not _has_node_output(sn, sh):
                sf_blocked_reasons.append(f"镜头 {sid_n} 尚无就绪视频产物")

        for aid_n in audio_in_ids:
            if aid_n in run_set:
                continue
            an = nodes_by_id.get(aid_n)
            ah = hydrated.get(aid_n) or {}
            st = str(ah.get("status") or "idle")
            if an is None:
                sf_blocked_reasons.append(f"音频 {aid_n} 不存在")
            elif st in ("queued", "running", "waiting_agent"):
                sf_blocked_reasons.append(f"音频 {aid_n} 正在生成中（{st}）")
            elif st == "failed" or not _has_node_output(an, ah):
                sf_blocked_reasons.append(f"音频 {aid_n} 尚无就绪产物")

        if sf_blocked_reasons:
            blocked[f_nid] = "；".join(dict.fromkeys(sf_blocked_reasons))[:300]
        else:
            film_run_ids.append(f_nid)

    paid_external: list[str] = []
    counts_by_model: dict[str, int] = {}
    for nid in run_ids:
        model_label, is_paid = _classify_model_and_paid(nodes_by_id[nid])
        counts_by_model[model_label] = counts_by_model.get(model_label, 0) + 1
        if is_paid:
            paid_external.append(nid)
    for f_nid in film_run_ids:
        counts_by_model["smart_film"] = counts_by_model.get("smart_film", 0) + 1

    waves = canvas_projects._build_topological_waves(set(run_ids), edges, nodes_by_id)
    preflight_waves = list(waves) + ([list(film_run_ids)] if film_run_ids else [])
    preflight_run = list(run_ids) + list(film_run_ids)
    film_readiness = (hydrated.get(sf_id) or {}).get("smart_film_readiness") if sf_id else None

    if preflight:
        return _json_result({
            "ok": True,
            "preflight": True,
            "scope": scope,
            "mode": mode,
            "waves": preflight_waves,
            "run": preflight_run,
            "skip": skip_ids,
            "blocked": blocked,
            "paid_external": paid_external,
            "counts_by_model": counts_by_model,
            "film_readiness": film_readiness,
        })

    # R2 guard: refuse own-job collision explicitly
    if own_job_blocked:
        raise CanvasToolError(
            f"节点 {', '.join(own_job_blocked)} 属于本会话工单，正在本轮回合中；请用 submit_job 处理或回合结束后在画布上生成"
        )

    # Paid external model guard
    if paid_external and not confirm_paid:
        models_hit = sorted({_classify_model_and_paid(nodes_by_id[nid])[0] for nid in paid_external})
        raise CanvasToolError(
            f"以下节点使用外部付费模型（{', '.join(models_hit)}）：{', '.join(paid_external)}。"
            "请先向用户确认付费模型与预计数量，用户同意后再以 confirm_paid=true 重试。"
        )

    # scope=film strict guard: refuse partial/blocked film execution
    if scope == "film" and blocked:
        raise CanvasToolError(f"无法合成智能成片，存在阻塞节点：{json.dumps(blocked, ensure_ascii=False)}")

    if not run_ids and not film_run_ids:
        if blocked:
            raise CanvasToolError(f"没有可执行生成的节点，阻塞原因：{json.dumps(blocked, ensure_ascii=False)}")
        return _json_result({
            "ok": True,
            "deduplicated": False,
            "waves": [],
            "queued": [],
            "skipped": skip_ids,
            "blocked": blocked,
            "rev": int(doc.get("rev") or 1),
            "message": "所有目标节点均已就绪，无需重新生成。",
        })

    req = f"ag-{hashlib.sha1(f'{binding.sid}|{key}'.encode('utf-8')).hexdigest()[:20]}"
    gen_action = "regenerate" if mode == "regenerate" else "generate"

    batch_id = ""
    task_id = ""
    deduplicated = False
    queued_ids: list[str] = []
    res_rev = int(doc.get("rev") or 1)
    watch_ids: list[str] = []

    if not run_ids and len(film_run_ids) == 1:
        # All upstream verified ready -> direct smart_film render with strict server-side require_all_ready=True
        target_sf = film_run_ids[0]
        res = canvas_projects.generate_node(
            binding.cid, target_sf, binding.actor, binding.restricted,
            {"client_request_id": req, "action": "generate"},
            allow_paid=confirm_paid,
            require_all_ready=True,
        )
        task_id = str(res.get("task_id") or "")
        deduplicated = bool(res.get("deduplicated"))
        res_rev = int(res.get("rev") or res_rev)
        queued_ids = [target_sf]
        watch_ids = [target_sf]
        waves = [[target_sf]]
    elif len(run_ids) == 1 and not film_run_ids:
        nid = run_ids[0]
        res = canvas_projects.generate_node(
            binding.cid, nid, binding.actor, binding.restricted,
            {"client_request_id": req, "action": gen_action, "force_apply": True},
            allow_paid=confirm_paid,
        )
        task_id = str(res.get("task_id") or "")
        deduplicated = bool(res.get("deduplicated"))
        res_rev = int(res.get("rev") or res_rev)
        queued_ids = [nid]
        watch_ids = [nid]
    else:
        batch_body: dict[str, Any] = {
            "client_request_id": req,
            "only_missing": only_missing,
        }
        if scope == "film" and sf_id:
            batch_body["for_smart_film_id"] = sf_id
            batch_body["finalize_smart_film"] = bool(film_run_ids)
        else:
            batch_body["target_node_ids"] = run_ids
            batch_body["include_upstream"] = False
        try:
            res = canvas_projects.batch_generate(
                binding.cid, binding.actor, binding.restricted, batch_body,
                approved_node_ids=set(run_ids),
                allow_paid=confirm_paid,
                finalize_smart_film_ids=film_run_ids,
            )
        except canvas_projects.CanvasError as ce:
            if ce.status == 409 and "批量生成" in str(ce):
                busy = _format_batch_summary(_active_batch_for_cid(binding.cid))
                raise CanvasToolError(json.dumps({
                    "ok": False,
                    "detail": "当前画布已有正在执行的批量生成任务，请等待完成后再用 canvas_read(view='status') 查看进度。",
                    "busy_batch": busy,
                }, ensure_ascii=False))
            raise
        batch_id = str(res.get("batch_id") or "")
        deduplicated = bool(res.get("deduplicated"))
        res_rev = int(res.get("rev") or res_rev)
        waves = res.get("waves") or waves
        queued_ids = list(res.get("queued_node_ids") or [])
        skip_ids = list(res.get("skipped_node_ids") or skip_ids)
        watch_ids = list(dict.fromkeys(list(queued_ids) + list(film_run_ids)))

    summary_str = f"已提交 {len(queued_ids)} 个节点生成" + ("（完成后自动合成智能成片）" if film_run_ids and batch_id else "")
    initial_statuses = {nid: "queued" for nid in watch_ids}
    _emit_canvas_sync(
        emit,
        cid=binding.cid,
        rev=res_rev,
        base_rev=int(doc.get("rev") or 1),
        op="generate",
        call_id=call_id,
        idempotency_key=key,
        replayed=deduplicated,
        summary=summary_str,
        changes={
            "added_nodes": [], "updated_nodes": [], "removed_nodes": [],
            "added_edges": [], "removed_edges": [], "layout_only": False,
        },
        focus_node_ids=watch_ids[:40],
        statuses=initial_statuses,
        batch_id=batch_id or None,
        task_id=task_id or None,
        active=bool(watch_ids),
        fit="none",
    )

    out_payload: dict[str, Any] = {
        "ok": True,
        "deduplicated": deduplicated,
        "waves": waves,
        "queued": queued_ids,
        "skipped": skip_ids,
        "blocked": blocked,
        "rev": res_rev,
    }
    if batch_id:
        out_payload["batch_id"] = batch_id
    if task_id:
        out_payload["task_id"] = task_id
    if film_run_ids:
        out_payload["finalize_smart_film"] = True
        out_payload["smart_film_id"] = film_run_ids[0]
        if len(film_run_ids) > 1:
            out_payload["smart_film_ids"] = film_run_ids

    # 持久化 generate 幂等回执（确保相同 idempotency_key 重放直接返回原结果，不因画布状态变化切换分支重复扣费）
    try:
        with canvas_projects._canvas_lock(binding.cid):
            d_rec = canvas_projects._read_canvas_doc(binding.cid)
            agent_recs = d_rec.setdefault("agent_receipts", {})
            agent_recs[receipt_key] = {
                "kind": "generate",
                "fp": fp,
                "created_at": common.now_ts(),
                "summary": summary_str,
                "focus_node_ids": watch_ids[:40],
                "result": deepcopy(out_payload),
            }
            d_rec["agent_receipts"] = _trim_agent_receipts(agent_recs)
            canvas_projects._write_canvas_doc(binding.cid, d_rec)
    except Exception:  # noqa: BLE001
        pass

    # Optional wait loop (NO locks held, checks stop_ev every tick, exits immediately on batch failure/cancel)
    if wait_s > 0 and watch_ids:
        deadline = time.monotonic() + float(wait_s)
        last_statuses = dict(initial_statuses)
        last_emit_at = time.monotonic()
        stopped = False
        timed_out = False
        final_batch_state: dict[str, Any] | None = None
        while True:
            if stop_ev is not None and stop_ev.is_set():
                stopped = True
                break
            rem = deadline - time.monotonic()
            if rem <= 0:
                timed_out = True
                break
            sleep_for = min(2.0, rem)
            if stop_ev is not None:
                if stop_ev.wait(sleep_for):
                    stopped = True
                    break
            else:
                time.sleep(sleep_for)

            cur_doc = canvas_projects._read_canvas_doc(binding.cid)
            cur_h = canvas_projects.hydrate_canvas(cur_doc, binding.actor, binding.restricted)
            cur_statuses = {nid: str((cur_h.get(nid) or {}).get("status") or "idle") for nid in watch_ids}
            batch_running = False
            batch_status = ""
            batch_state: dict[str, Any] | None = None
            if batch_id:
                with canvas_projects._BATCH_LOCK:
                    bs = canvas_projects._BATCH_RUNS.get(batch_id)
                    if bs is not None:
                        batch_state = deepcopy(bs)
                if batch_state is None and isinstance(cur_doc.get("last_batch"), dict) and cur_doc["last_batch"].get("id") == batch_id:
                    batch_state = deepcopy(cur_doc["last_batch"])
                batch_status = str((batch_state or {}).get("status") or "")
                batch_running = batch_status == "running"
                final_batch_state = batch_state

            any_in_flight = any(st in ("queued", "running", "waiting_agent") for st in cur_statuses.values())
            batch_aborted = bool(batch_id and not batch_running and batch_status in ("failed", "cancelled"))
            batch_settled = bool(batch_id and not batch_running and batch_status in ("done", "partial") and not any_in_flight)
            all_terminal = (
                batch_aborted
                or batch_settled
                or ((not batch_running) and all(st in ("done", "failed") for st in cur_statuses.values()))
            )
            now_m = time.monotonic()
            if (cur_statuses != last_statuses and (now_m - last_emit_at >= 1.0 or all_terminal)) or (all_terminal and batch_aborted):
                _emit_canvas_sync(
                    emit,
                    cid=binding.cid,
                    rev=int(cur_doc.get("rev") or res_rev),
                    base_rev=res_rev,
                    op="status",
                    call_id=call_id,
                    idempotency_key=key,
                    replayed=False,
                    summary="批量生成已结束" if all_terminal else "生成进度已更新",
                    changes={
                        "added_nodes": [], "updated_nodes": [], "removed_nodes": [],
                        "added_edges": [], "removed_edges": [], "layout_only": False,
                    },
                    focus_node_ids=watch_ids[:40],
                    statuses=cur_statuses,
                    batch_id=batch_id or None,
                    task_id=task_id or None,
                    active=not all_terminal,
                    fit="none",
                )
                last_statuses = cur_statuses
                last_emit_at = now_m
                res_rev = int(cur_doc.get("rev") or res_rev)
            if all_terminal:
                break

        out_payload["statuses"] = last_statuses
        out_payload["rev"] = res_rev
        if stopped:
            out_payload["stopped"] = True
        elif timed_out:
            out_payload["timed_out"] = True
        if batch_id and isinstance(final_batch_state, dict):
            if final_batch_state.get("status"):
                out_payload["batch_status"] = final_batch_state["status"]
            if final_batch_state.get("final_task_id"):
                out_payload["final_task_id"] = final_batch_state["final_task_id"]
            if final_batch_state.get("error"):
                out_payload["batch_error"] = final_batch_state["error"]
            if final_batch_state.get("errors"):
                out_payload["batch_errors"] = final_batch_state["errors"]
            if final_batch_state.get("failed_node_ids"):
                out_payload["failed"] = final_batch_state["failed_node_ids"]

    return _json_result(out_payload)


# ── Unified Tool Entrypoint ───────────────────────────────────────────

def run_tool(
    name: str,
    args: dict[str, Any],
    *,
    binding: CanvasBinding,
    call_id: str,
    emit,
    stop_ev,
) -> str:
    """Execute one canvas_* tool with CALLER_SESSION + CALLER_SESSION_JOB bound and errors normalized."""
    if not isinstance(args, dict):
        raise CanvasToolError("工具参数必须是对象")
    c_tok = canvas_projects.CALLER_SESSION.set(binding.sid)
    j_tok = canvas_projects.CALLER_SESSION_JOB.set(str(binding.session_job.resolve()))
    try:
        if name == "canvas_read":
            return _exec_canvas_read(args, binding=binding)
        if name == "canvas_mutate":
            return _exec_canvas_mutate(args, binding=binding, call_id=call_id, emit=emit, stop_ev=stop_ev)
        if name == "canvas_layout":
            return _exec_canvas_layout(args, binding=binding, call_id=call_id, emit=emit)
        if name == "canvas_generate":
            return _exec_canvas_generate(args, binding=binding, call_id=call_id, emit=emit, stop_ev=stop_ev)
        raise CanvasToolError(f"未知画布工具：{name}")
    except canvas_projects.CanvasError as ce:
        cur_rev = ce.payload.get("current_rev") if isinstance(ce.payload, dict) else None
        suffix = f"（current_rev={cur_rev}）" if cur_rev is not None else ""
        raise CanvasToolError(f"[{ce.status}] {ce}{suffix}") from None
    finally:
        canvas_projects.CALLER_SESSION_JOB.reset(j_tok)
        canvas_projects.CALLER_SESSION.reset(c_tok)
