"""独立节点画布项目存储、并发控制、无字幕抽帧、比例强校验与无 LLM 直接生成。"""
from __future__ import annotations

import ast
import contextvars
import fcntl
import hashlib
import io
import ipaddress
import json
import math
import os
import re
import secrets
import shutil
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from PIL import Image, ImageOps

from . import common, execution, media_access, sandbox, store, tasks, user_config
from .common import (
    VIDEOKIT_DIR,
    find_data_file,
    invalidate_path,
    is_job_name,
    new_sid,
    now,
    now_ts,
    read_json,
    rel,
    run_vk,
    sample_id_of,
    sample_token,
    session_dir,
    vk_work_dir,
)

Image.MAX_IMAGE_PIXELS = 40_000_000

_CID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,63}\Z")
_NID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}\Z")
_SLOT_RE = re.compile(r"^[A-Za-z0-9_.-]{1,64}\Z")
_TID_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}\Z")
_REQ_ID_RE = re.compile(r"^[A-Za-z0-9_.:-]{1,128}\Z")
_RUN_RE = re.compile(r"^[A-Za-z0-9_.-]{1,128}\Z")
_REF_JOB_RE = re.compile(
    r"(?:sample-)?(?:vk-\d{6}-\d{4}-[0-9a-f]{4}(?:-v\d+)?|J\d+(?:[.\-]\w+)?)"
)
_CUSTOM_JOB_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{1,127}\Z")
_RESERVED_JOB_DIRS = frozenset(store.JOB_GROUPS) | {"legacy", "studio", "assets", "tmp"}


def _is_valid_job_id(name: str) -> bool:
    """允许标准 vk-/J<N>/sample-* 工单号，及 production/jobs/ 下真实存在的自定义命名的工单目录（如 ep01-rainy-paperboat）。"""
    s = str(name or "").strip()
    if not s:
        return False
    if is_job_name(s) or sample_id_of(s):
        return True
    if not _CUSTOM_JOB_ID_RE.fullmatch(s) or ".." in s or s in _RESERVED_JOB_DIRS or s.startswith("sample-"):
        return False
    d = store.job_dir(s)
    try:
        if d.is_symlink() or not d.is_dir():
            return False
        if not d.resolve().is_relative_to(common.JOBS_DIR.resolve()):
            return False
    except OSError:
        return False
    return (d / "manifest.json").is_file() or (find_data_file(d) is not None) or (d / ".vk").is_dir()

MAX_UPLOAD_BYTES = 25 * 1024 * 1024
MAX_AUDIO_UPLOAD_BYTES = 40 * 1024 * 1024
_MAX_SOURCE_VIDEO_BYTES = 512 * 1024 * 1024
_AUTO_CROP_TOL = 0.02
_MAX_RECEIPTS = 200
_SERVER_BOOT_TS = now_ts()
_AUDIO_STALE_TTL_S = 960.0

_AUDIO_ALLOWED_EXTS = frozenset({".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"})
_AUDIO_MIME_BY_EXT: dict[str, str] = {
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".aac": "audio/aac",
    ".ogg": "audio/ogg",
    ".flac": "audio/flac",
}
_VALID_NODE_TYPES = frozenset({
    "image", "video", "imported_film", "film", "audio", "smart_film", "section",
})
_ALLOWED_NODE_TOP_KEYS = frozenset({
    "id", "type", "position", "data", "parentId", "style", "hidden", "zIndex", "extent",
})
_STYLE_DIM_MIN = 60.0
_STYLE_DIM_MAX = 20000.0
_VALID_TRANSITIONS = frozenset({
    "", "fade", "hblur", "fadeblack", "fadewhite", "distance",
    "smoothleft", "smoothright", "smoothup", "smoothdown",
    "circleopen", "circleclose", "vertopen", "vertclose", "horzopen", "horzclose",
    "diagtl", "diagtr", "diagbl", "diagbr",
})
_SUBTITLE_STYLES_CACHE: frozenset[str] | None = None


def valid_subtitle_styles() -> frozenset[str]:
    """字幕样式名单：读 videokit 的样式文件元信息（fx_src/src/subtitle/substyles/*.ts），不再本地维护。"""
    global _SUBTITLE_STYLES_CACHE
    if _SUBTITLE_STYLES_CACHE is None:
        if str(VIDEOKIT_DIR) not in sys.path:
            sys.path.insert(0, str(VIDEOKIT_DIR))
        from videokit import substyles
        _SUBTITLE_STYLES_CACHE = substyles.ids()
    return _SUBTITLE_STYLES_CACHE


_MAX_SMART_FILM_SHOTS = 64
_MAX_SMART_FILM_BGM = 4
_MAX_SMART_FILM_VO = 1

_AUDIO_TASKS: dict[tuple[str, str], dict[str, Any]] = {}
_AUDIO_TASKS_LOCK = threading.Lock()
_BATCH_RUNS: dict[str, dict[str, Any]] = {}
_BATCH_ACTIVE_BY_CID: dict[str, str] = {}
_BATCH_CANCEL_EVENTS: dict[str, threading.Event] = {}
_BATCH_LOCK = threading.Lock()

# 当前正在工具调用内的画布会话 ID 与其工单路径（仅服务端 canvas_agent 设置，HTTP 入口保持空串）
CALLER_SESSION: contextvars.ContextVar[str] = contextvars.ContextVar("canvas_caller_session", default="")
CALLER_SESSION_JOB: contextvars.ContextVar[str] = contextvars.ContextVar("canvas_caller_session_job", default="")


def _check_not_caller_session_job(target_job_dir: Path, *, node_label: str = "") -> None:
    """R2 边界守卫：禁止画布工具对当前回合正持有 chat 租约的本会话工单发起写/生成/渲染。"""
    caller_job = CALLER_SESSION_JOB.get()
    if not caller_job:
        return
    try:
        target_resolved = str(target_job_dir.resolve())
    except OSError:
        return
    if target_resolved == caller_job:
        prefix = f"节点 {node_label} " if node_label else "该节点"
        raise CanvasError(
            409,
            f"{prefix}属于本会话工单，正在本轮回合中；请用 submit_job 处理或回合结束后在画布上生成",
        )


def classify_node_model_paid(node: dict[str, Any]) -> tuple[str, bool]:
    """统一判断节点所使用的模型标签及是否属于外部付费模型（对未知音乐模型 fail-closed）。"""
    ntype = str(node.get("type") or "")
    data = node.get("data") or {}
    if ntype == "video":
        backend, disp = normalize_video_model(data.get("model"))
        return disp, backend != "h3"
    if ntype == "image":
        model = normalize_image_model(data.get("model"))
        return model, model.lower() != "qwen-image-2.1"
    if ntype == "audio":
        amode = str(data.get("audio_mode") or "bgm_generate").strip()
        if amode == "bgm_generate":
            raw_mm = str(data.get("music_model") or "").strip()
            if not raw_mm:
                return "suno", True
            low = raw_mm.lower()
            if "suno" in low:
                return raw_mm, True
            # 仅自部署 acestep 系列免费；其余（含 V5/V4_5 等 Suno 模型及未知目录别名）一律 fail-closed 视作付费，且不在持锁路径触发网络目录查询
            if low == "acestep" or low.startswith(("acestep:", "acestep-", "acestep_", "ace-step", "ace_step")):
                return raw_mm, False
            return raw_mm, True
        if amode == "tts":
            eng = str(data.get("tts_engine") or "volcano").strip().lower()
            return f"tts:{eng}", False
        return amode or "audio", False
    return ntype, False

_CURATED_VOICES: tuple[dict[str, Any], ...] = (
    {
        "id": "BV701_streaming", "engine": "volcano", "voice_type": "BV701_streaming",
        "name": "擎苍 · 沉稳旁白男声", "gender": "male", "style": "沉稳磁性、短剧/解说旁白",
        "tags": ["男声", "旁白", "解说", "volcano"],
    },
    {
        "id": "BV700_streaming", "engine": "volcano", "voice_type": "BV700_streaming",
        "name": "灿灿 · 自然清晰女声", "gender": "female", "style": "自然流畅、通用口播/带货",
        "tags": ["女声", "口播", "通用", "volcano"],
    },
    {
        "id": "BV001_streaming", "engine": "volcano", "voice_type": "BV001_streaming",
        "name": "通用女声 · 标准播音", "gender": "female", "style": "清晰亲和、信息流广告",
        "tags": ["女声", "广告", "标准", "volcano"],
    },
    {
        "id": "BV002_streaming", "engine": "volcano", "voice_type": "BV002_streaming",
        "name": "通用男声 · 标准播音", "gender": "male", "style": "稳重清晰、知识/产品介绍",
        "tags": ["男声", "标准", "产品", "volcano"],
    },
    {
        "id": "BV102_streaming", "engine": "volcano", "voice_type": "BV102_streaming",
        "name": "儒雅青年 · 温暖男声", "gender": "male", "style": "温暖儒雅、剧情男主/讲述",
        "tags": ["男声", "青年", "短剧", "volcano"],
    },
    {
        "id": "BV115_streaming", "engine": "volcano", "voice_type": "BV115_streaming",
        "name": "古风少御 · 情感女声", "gender": "female", "style": "戏剧张力、情感短剧女主",
        "tags": ["女声", "短剧", "情感", "volcano"],
    },
    {
        "id": "BV123_streaming", "engine": "volcano", "voice_type": "BV123_streaming",
        "name": "阳光青年 · 活力男声", "gender": "male", "style": "节奏明快、种草推荐",
        "tags": ["男声", "活力", "带货", "volcano"],
    },
    {
        "id": "BV406_streaming", "engine": "volcano", "voice_type": "BV406_streaming",
        "name": "梓梓 · 温柔知性女声", "gender": "female", "style": "温柔细腻、情感/美妆讲解",
        "tags": ["女声", "温柔", "知性", "volcano"],
    },
    {
        "id": "BV056_streaming", "engine": "volcano", "voice_type": "BV056_streaming",
        "name": "阳光男声 · 带货推荐", "gender": "male", "style": "热情有感染力、商品口播",
        "tags": ["男声", "带货", "种草", "volcano"],
    },
    {
        "id": "BV007_streaming", "engine": "volcano", "voice_type": "BV007_streaming",
        "name": "亲切女声 · 剧情叙述", "gender": "female", "style": "亲切自然、日常对话/旁白",
        "tags": ["女声", "亲切", "剧情", "volcano"],
    },
    {
        "id": "qwen3:persona", "engine": "qwen3", "voice_type": "",
        "name": "人设音色复刻 (Qwen3)", "gender": "custom",
        "style": "使用人设库参考声纹或上游音频参考复刻音色",
        "tags": ["qwen3", "复刻", "人设", "克隆"],
    },
)

STANDARD_ASPECTS: dict[str, tuple[int, int]] = {
    "9:16": (9, 16),
    "16:9": (16, 9),
    "3:4": (3, 4),
    "4:3": (4, 3),
    "1:1": (1, 1),
    "21:9": (7, 3),
}

IMAGE_SIZES: dict[str, str] = {
    "9:16": "864x1536",
    "16:9": "1536x864",
    "3:4": "960x1280",
    "4:3": "1280x960",
    "1:1": "1024x1024",
    "21:9": "1792x768",
}

# 成片渲染尺寸保持在 ALLOWED_RESOLUTIONS 内；具体视频生成画幅由 GenPlan(aspect=...) 锁定。
RENDER_DIMS: dict[str, tuple[int, int]] = {
    "9:16": (1080, 1920),
    "3:4": (1080, 1920),
    "16:9": (1920, 1080),
    "4:3": (1920, 1080),
    "1:1": (1920, 1080),
    "21:9": (1920, 1080),
}
RENDERABLE_ASPECTS = frozenset({"9:16", "16:9"})

_VIDEO_MODEL_TO_BACKEND: dict[str, str] = {
    "h3": "h3",
    "seedance-2.5": "sd25",
    "sd25": "sd25",
    "seedance-2.0-fast": "sd20-fast",
    "sd20-fast": "sd20-fast",
}
_BACKEND_TO_DISPLAY: dict[str, str] = {
    "h3": "h3",
    "sd25": "Seedance-2.5",
    "sd20-fast": "Seedance-2.0-Fast",
}
_IMAGE_MODELS: dict[str, str] = {
    "qwen-image-2.1": "qwen-image-2.1",
    "gpt-image-2.5-flare": "GPT-Image-2.5-Flare",
    "kling-image-4.0": "Kling-Image-4.0",
}

_TRANSIENT_NODE_KEYS = frozenset({
    "selected", "dragging", "measured", "width", "height", "resizing", "positionAbsolute",
})
# 服务端权威字段：旧节点在 PUT /api/canvas/{cid} 与 node_data 合并中不得被客户端陈旧状态覆盖
_SERVER_OWNED_DATA_KEYS = frozenset({
    "job_id", "slot_id", "session_id", "pending_agent_op", "last_task_id", "last_task_summary",
})
_MAX_ASSET_SHA_MAP = 500


class CanvasError(Exception):
    """业务异常，携带精确 HTTP 状态码与顶层 JSON 负载（不双重嵌套 detail）。"""

    def __init__(self, status: int, detail: str | dict[str, Any]):
        if isinstance(detail, dict):
            payload = dict(detail)
            msg = str(payload.get("detail") or "")
        else:
            msg = str(detail)
            payload = {"detail": msg}
        super().__init__(msg)
        self.status = status
        self.payload = payload


class SessionNotActiveError(Exception):
    """会话已结束，无法排入 follow-up 队列。"""


# 由 app.py 启动时注入，避免 canvas_projects <-> app 循环导入
_HOOKS: dict[str, Any] = {}


def configure(*, sessions_snapshot, session_owned_by, active_hub,
              enqueue_follow_up, create_session, append_session_note,
              session_meta=None) -> None:
    _HOOKS.update({
        "sessions_snapshot": sessions_snapshot,
        "session_owned_by": session_owned_by,
        "active_hub": active_hub,
        "enqueue_follow_up": enqueue_follow_up,
        "create_session": create_session,
        "append_session_note": append_session_note,
    })
    if session_meta is not None:
        _HOOKS["session_meta"] = session_meta


def _hook(name: str):
    fn = _HOOKS.get(name)
    if fn is None:
        raise RuntimeError(f"canvas_projects hook not configured: {name}")
    return fn


# ── 路径与锁 ──────────────────────────────────────────────────────────

def _canvases_dir() -> Path:
    return common.ROOT / "production" / "studio" / "canvases"


def _canvas_trash_dir() -> Path:
    return common.ROOT / "production" / "studio" / ".trash" / "canvases"


def _to_unix_ts(val: Any) -> float:
    if isinstance(val, (int, float)):
        v = float(val)
        return v if math.isfinite(v) and v > 0 else 0.0
    if isinstance(val, str) and val.strip():
        s = val.strip()
        try:
            v = float(s)
            if math.isfinite(v) and v > 0:
                return v
        except ValueError:
            pass
        for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f"):
            try:
                return float(time.mktime(time.strptime(s[:26], fmt)))
            except ValueError:
                continue
    return 0.0


def _canvas_uploads_dir(cid: str) -> Path:
    return common.UPLOADS_DIR / f"canvas-{_valid_cid(cid)}"


def _valid_cid(cid: str) -> str:
    s = str(cid or "").strip()
    if not _CID_RE.fullmatch(s):
        raise CanvasError(400, "画布编号无效")
    return s


def _valid_nid(nid: str) -> str:
    s = str(nid or "").strip()
    if not _NID_RE.fullmatch(s):
        raise CanvasError(400, "节点编号无效")
    return s


def _valid_slot(slot: str) -> str:
    s = str(slot or "").strip()
    if not _SLOT_RE.fullmatch(s):
        raise CanvasError(400, "槽位编号无效")
    return s


def _canvas_dir(cid: str) -> Path:
    cid = _valid_cid(cid)
    base = _canvases_dir().resolve()
    d = (base / cid).resolve()
    if d.parent != base:
        raise CanvasError(400, "画布路径无效")
    return _canvases_dir() / cid


@contextmanager
def _canvas_lock(cid: str, *, create_dir: bool = False):
    """锁定同级 canvas.lock（而非 canvas.json），避免原子 os.replace 换 inode 破坏锁语义。"""
    d = _canvas_dir(cid)
    if create_dir:
        _canvases_dir().mkdir(parents=True, exist_ok=True)
        d.mkdir(parents=True, exist_ok=True)
    elif not d.is_dir():
        raise CanvasError(404, "画布不存在")
    if d.is_symlink():
        raise CanvasError(400, "画布目录不能是符号链接")
    lock_path = d / "canvas.lock"
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield d
    finally:
        os.close(fd)


def _read_canvas_doc(cid: str) -> dict:
    d = _canvas_dir(cid)
    p = d / "canvas.json"
    try:
        fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        raise CanvasError(404, "画布不存在")
    except OSError as e:
        raise CanvasError(500, f"读取画布失败：{e}")
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise CanvasError(400, "画布文件无效")
        with os.fdopen(fd, "rb") as f:
            data = json.loads(f.read().decode("utf-8"))
    except CanvasError:
        raise
    except Exception as e:  # noqa: BLE001
        raise CanvasError(500, f"画布文件已损坏：{e}")
    if not isinstance(data, dict):
        raise CanvasError(500, "画布数据格式无效")
    return data


def _write_bytes_atomic(dst: Path, raw: bytes, mode: int = 0o644) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    dir_fd = os.open(os.path.realpath(dst.parent), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    tmp = f".{dst.name}.tmp.{os.getpid()}.{secrets.token_hex(6)}"
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode, dir_fd=dir_fd)
        try:
            os.fchmod(fd, mode)
        except OSError:
            pass
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, dst.name, src_dir_fd=dir_fd, dst_dir_fd=dir_fd)
        tmp = ""
    finally:
        if tmp:
            try:
                os.unlink(tmp, dir_fd=dir_fd)
            except OSError:
                pass
        os.close(dir_fd)
    invalidate_path(dst)


def _write_canvas_doc(cid: str, doc: dict) -> None:
    p = _canvas_dir(cid) / "canvas.json"
    raw = (json.dumps(doc, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
    _write_bytes_atomic(p, raw, mode=0o600)


# ── 权限校验（ownership 仅存 canvas.json，不落 Agent 可写工单目录）────────

def _check_canvas_access(doc: dict, actor: str, restricted: bool) -> None:
    if restricted and str(doc.get("owner") or "").strip() != actor:
        raise CanvasError(403, "普通账号只能访问自己创建的画布")


@contextmanager
def _actor_context(actor: str):
    """确保后台线程或子调用内的 store._exec_project / execution.for_file 能拿到当前执行者身份。"""
    if not actor or execution.CURRENT_USER.get():
        yield
        return
    tok = execution.CURRENT_USER.set(actor)
    try:
        yield
    finally:
        execution.CURRENT_USER.reset(tok)


def require_canvas_access(cid: str, actor: str, restricted: bool) -> None:
    """上传流读取前先做画布存在性与归属鉴权，避免未授权请求占内存。"""
    doc = _read_canvas_doc(cid)
    _check_canvas_access(doc, actor, restricted)


def _actor_session_jobs(actor: str, *, sessions_snap: list[dict] | None = None) -> set[str]:
    """仅返回经服务端核验归属于 actor 的前台会话工单（绝不信任文本提取的 jobs、非前台委托会话或未核验的 client meta.job）。"""
    out: set[str] = set()
    if sessions_snap is None:
        snap_fn = _HOOKS.get("sessions_snapshot")
        sessions_snap = snap_fn() if snap_fn else []
    for m in sessions_snap:
        if str(m.get("user") or "").strip() != actor:
            continue
        sess_group = str(m.get("group") or "").strip()
        if sess_group and sess_group != common.SESSION_GROUP_FRONT:
            continue
        sid = str(m.get("id") or "").strip()
        if not sess_group and sid:
            sd = session_dir(sid)
            if sd is not None and common.session_group_of(sd) != common.SESSION_GROUP_FRONT:
                continue
        own_tag = common.job_tag_for_sid(sid) if (sid and common.SID_RE.fullmatch(sid)) else ""
        if own_tag:
            out.add(own_tag)
        meta_tag = str(m.get("job_tag") or "").strip()
        if meta_tag and (meta_tag == own_tag or execution.job_owner(meta_tag) == actor):
            out.add(meta_tag)
        meta_job = str(m.get("job") or "").strip()
        if meta_job:
            bound_user, bound_job = execution.session_job_binding(sid, require_front=True) if sid else ("", "")
            if (bound_user == actor and bound_job == meta_job) or execution.job_owner(meta_job) == actor:
                out.add(meta_job)
    return out


def _actor_canvas_jobs(actor: str) -> set[str]:
    out: set[str] = set()
    root = _canvases_dir()
    if not root.is_dir():
        return out
    try:
        entries = list(os.scandir(root))
    except OSError:
        return out
    for e in entries:
        if not e.is_dir(follow_symlinks=False) or not _CID_RE.fullmatch(e.name):
            continue
        doc = read_json(Path(e.path) / "canvas.json")
        if not isinstance(doc, dict) or str(doc.get("owner") or "").strip() != actor:
            continue
        for jid, info in (doc.get("jobs") or {}).items():
            if isinstance(info, dict) and str(info.get("owner") or "").strip() == actor:
                out.add(str(jid))
    return out


def _job_in_canvas_registry(doc: dict | None, job_id: str, actor: str) -> bool:
    if not isinstance(doc, dict):
        return False
    if str(doc.get("owner") or "").strip() != actor:
        return False
    entry = (doc.get("jobs") or {}).get(job_id)
    return isinstance(entry, dict) and str(entry.get("owner") or "").strip() == actor


def actor_owns_job(job_id: str, actor: str, *, canvas_doc: dict | None = None) -> bool:
    """校验 actor 是否真实拥有工单 job_id（服务端私有 job_owner / 画布注册表 / 经核验的会话归属）。"""
    jid = str(job_id or "").strip()
    act = str(actor or "").strip()
    if not jid or not act:
        return False
    if execution.job_owner(jid) == act:
        return True
    if _job_in_canvas_registry(canvas_doc, jid, act):
        return True
    if jid in _actor_canvas_jobs(act):
        return True
    if jid in _actor_session_jobs(act):
        return True
    return False


def verify_session_job_access(sid: str, job_id: str, actor: str) -> bool:
    """在 run_agent / 会话执行边界校验受限成员对 meta.job 的真实权限。"""
    jid = str(job_id or "").strip()
    act = str(actor or "").strip()
    if not jid or not act:
        return False
    if sample_id_of(jid):
        return False
    sid_s = str(sid or "").strip()
    if sid_s:
        bound_user, bound_job = execution.session_job_binding(sid_s, require_front=True)
        if bound_user == act and bound_job == jid:
            return True
        if common.SID_RE.fullmatch(sid_s) and jid == common.job_tag_for_sid(sid_s):
            sd = session_dir(sid_s)
            if sd is None or common.session_group_of(sd) == common.SESSION_GROUP_FRONT:
                return True
    return actor_owns_job(jid, act)


def _can_read_job(job_id: str, actor: str, restricted: bool, *,
                  canvas_doc: dict | None = None,
                  allowed_jobs: set[str] | None = None) -> bool:
    if not restricted:
        return True
    if execution.job_owner(job_id) == actor:
        return True
    if _job_in_canvas_registry(canvas_doc, job_id, actor):
        return True
    if allowed_jobs is not None:
        return job_id in allowed_jobs
    if job_id in _actor_session_jobs(actor):
        return True
    return job_id in _actor_canvas_jobs(actor)


def _require_job_read(job_id: str, actor: str, restricted: bool, *,
                      canvas_doc: dict | None = None,
                      allowed_jobs: set[str] | None = None) -> None:
    if not _can_read_job(job_id, actor, restricted, canvas_doc=canvas_doc, allowed_jobs=allowed_jobs):
        raise CanvasError(403, "普通账号只能访问自己会话或画布创建的工单")


def _require_job_write(job_id: str, actor: str, restricted: bool, *,
                       canvas_doc: dict,
                       allowed_jobs: set[str] | None = None) -> None:
    _check_canvas_access(canvas_doc, actor, restricted)
    if not restricted:
        return
    if sample_id_of(job_id):
        raise CanvasError(403, "普通账号不能修改样本工单")
    if execution.job_owner(job_id) == actor:
        return
    if _job_in_canvas_registry(canvas_doc, job_id, actor):
        return
    if allowed_jobs is not None:
        if job_id in allowed_jobs:
            return
        raise CanvasError(403, "普通账号只能修改自己画布或会话创建的工单")
    if job_id in _actor_session_jobs(actor) or job_id in _actor_canvas_jobs(actor):
        return
    raise CanvasError(403, "普通账号只能修改自己画布或会话创建的工单")


# ── 媒体探测缓存与几何比例工具 ──────────────────────────────────────────

_PROBE_CACHE: dict[str, tuple[tuple[int, int, int], dict[str, Any]]] = {}
_PROBE_LOCK = threading.Lock()
_PROBE_MAX = 2048


def _vk_child_env() -> dict[str, str]:
    if str(VIDEOKIT_DIR) not in sys.path:
        sys.path.insert(0, str(VIDEOKIT_DIR))
    from videokit.process import child_env
    return child_env()


def _parse_fps(raw: Any) -> float | None:
    s = str(raw or "").strip()
    if not s or s in ("0/0", "0"):
        return None
    try:
        if "/" in s:
            num, den = s.split("/", 1)
            d = float(den)
            if d <= 0:
                return None
            val = float(num) / d
        else:
            val = float(s)
        if not math.isfinite(val) or val <= 0 or val > 240:
            return None
        return round(val, 4)
    except (ValueError, ZeroDivisionError):
        return None


def _probe_image_dims(path: Path) -> tuple[int, int] | None:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return None
    try:
        with os.fdopen(fd, "rb") as f:
            with Image.open(f) as im:
                w, h = im.size
                orient = 1
                try:
                    exif = im.getexif()
                    orient = int(exif.get(274, 1)) if exif else 1
                except Exception:  # noqa: BLE001
                    orient = 1
                if orient in (5, 6, 7, 8):
                    w, h = h, w
                if w > 0 and h > 0:
                    return int(w), int(h)
    except Exception:  # noqa: BLE001
        return None
    return None


def _probe_video_meta(path: Path) -> dict[str, Any]:
    try:
        res = subprocess.run(
            [
                "ffprobe", "-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=width,height,avg_frame_rate,r_frame_rate,duration",
                "-show_entries", "format=duration",
                "-of", "json", str(path),
            ],
            capture_output=True, text=True, timeout=10, env=_vk_child_env(),
        )
        if res.returncode != 0:
            return {}
        data = json.loads(res.stdout or "{}")
        streams = data.get("streams") or []
        st0 = streams[0] if streams else {}
        fmt = data.get("format") or {}
        w = int(st0["width"]) if st0.get("width") else None
        h = int(st0["height"]) if st0.get("height") else None
        fps = _parse_fps(st0.get("avg_frame_rate")) or _parse_fps(st0.get("r_frame_rate"))
        dur_raw = st0.get("duration") or fmt.get("duration")
        dur = None
        if dur_raw is not None:
            try:
                fv = float(dur_raw)
                if math.isfinite(fv) and fv >= 0:
                    dur = round(fv, 4)
            except (ValueError, TypeError):
                pass
        return {"width": w, "height": h, "fps": fps, "duration": dur}
    except Exception:  # noqa: BLE001
        return {}


def _probe_audio_meta(path: Path) -> dict[str, Any]:
    try:
        res = subprocess.run(
            [
                "ffprobe", "-v", "error", "-select_streams", "a:0",
                "-show_entries", "stream=codec_name,sample_rate,channels,duration",
                "-show_entries", "format=duration",
                "-of", "json", str(path),
            ],
            capture_output=True, text=True, timeout=15, env=_vk_child_env(),
        )
        if res.returncode != 0:
            return {"has_audio": False}
        data = json.loads(res.stdout or "{}")
        streams = data.get("streams") or []
        if not streams:
            return {"has_audio": False}
        st0 = streams[0]
        fmt = data.get("format") or {}
        dur_raw = st0.get("duration") or fmt.get("duration")
        dur = None
        if dur_raw is not None:
            try:
                fv = float(dur_raw)
                if math.isfinite(fv) and fv >= 0:
                    dur = round(fv, 4)
            except (ValueError, TypeError):
                pass
        sr = None
        if st0.get("sample_rate"):
            try:
                sr = int(st0["sample_rate"])
            except (ValueError, TypeError):
                pass
        ch = None
        if st0.get("channels"):
            try:
                ch = int(st0["channels"])
            except (ValueError, TypeError):
                pass
        return {
            "has_audio": True,
            "codec": str(st0.get("codec_name") or "").lower(),
            "sample_rate": sr,
            "channels": ch,
            "duration": dur,
        }
    except Exception:  # noqa: BLE001
        return {"has_audio": False}


def _probe_media_cached(path: Path, kind: str) -> dict[str, Any]:
    try:
        st = path.stat()
    except OSError:
        return {}
    fp = (st.st_ino, st.st_mtime_ns, st.st_size)
    key = f"{kind}:{path}"
    with _PROBE_LOCK:
        hit = _PROBE_CACHE.get(key)
        if hit is not None and hit[0] == fp:
            return dict(hit[1])
    if kind == "image":
        dims = _probe_image_dims(path)
        info = {"width": dims[0], "height": dims[1], "fps": None, "duration": None} if dims else {}
    elif kind == "audio":
        info = _probe_audio_meta(path)
    else:
        info = _probe_video_meta(path)
    with _PROBE_LOCK:
        if len(_PROBE_CACHE) >= _PROBE_MAX:
            _PROBE_CACHE.clear()
        _PROBE_CACHE[key] = (fp, dict(info))
    return info


def closest_aspect(width: int | float | None, height: int | float | None) -> str:
    try:
        w, h = float(width or 0), float(height or 0)
    except (TypeError, ValueError):
        return "9:16"
    if w <= 0 or h <= 0:
        return "9:16"
    ratio = w / h
    return min(
        STANDARD_ASPECTS,
        key=lambda k: abs(math.log((STANDARD_ASPECTS[k][0] / STANDARD_ASPECTS[k][1]) / ratio)),
    )


def normalize_aspect(raw: str | None, fallback: str = "9:16") -> str:
    s = str(raw or "").strip()
    if s in STANDARD_ASPECTS:
        return s
    m = re.fullmatch(r"(\d+)\s*[:xX×]\s*(\d+)", s)
    if m:
        return closest_aspect(int(m.group(1)), int(m.group(2)))
    return fallback


def normalize_video_model(raw: str | None) -> tuple[str, str]:
    """返回 (backend, display_model)。"""
    s = str(raw or "h3").strip().lower()
    backend = _VIDEO_MODEL_TO_BACKEND.get(s)
    if not backend:
        raise CanvasError(400, f"不支持的视频模型：{raw}（可选 h3 / Seedance-2.5 / Seedance-2.0-Fast）")
    return backend, _BACKEND_TO_DISPLAY[backend]


def normalize_image_model(raw: str | None) -> str:
    if not raw or not str(raw).strip():
        if str(VIDEOKIT_DIR) not in sys.path:
            sys.path.insert(0, str(VIDEOKIT_DIR))
        from videokit.gen.defaults import DEFAULT_IMAGE_MODEL
        return _IMAGE_MODELS.get(DEFAULT_IMAGE_MODEL.lower(), DEFAULT_IMAGE_MODEL)
    s = str(raw).strip().lower()
    model = _IMAGE_MODELS.get(s)
    if not model:
        raise CanvasError(400, f"不支持的图片模型：{raw}（可选 qwen-image-2.1 / GPT-Image-2.5-Flare / Kling-Image-4.0）")
    return model


def _verified_media_path(raw: str, *, must_be_under: Path | None = None) -> Path:
    try:
        p = sandbox.media_file(raw)
    except (ValueError, PermissionError) as e:
        raise CanvasError(403, f"素材路径不可访问：{e}")
    if must_be_under is not None:
        try:
            if not p.resolve().is_relative_to(must_be_under.resolve()):
                raise CanvasError(403, "素材文件不属于指定工单")
        except OSError:
            raise CanvasError(403, "素材路径无效")
    try:
        fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        raise CanvasError(404, f"找不到素材文件：{raw}")
    except OSError as e:
        raise CanvasError(403, f"无法打开素材文件：{e}")
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise CanvasError(400, "素材路径必须是普通文件")
    finally:
        os.close(fd)
    return p


def _require_media_path_access(src: Path, cid: str, actor: str, restricted: bool, *,
                               canvas_doc: dict | None = None,
                               allowed_jobs: set[str] | None = None) -> Path:
    """对 restricted 成员按显式白名单校验媒体路径归属（拒绝越界到样本/他人目录）。"""
    if not restricted:
        return src
    try:
        resolved = src.resolve()
    except OSError:
        raise CanvasError(403, "素材路径无效")

    uploads_root = (common.ROOT / "production" / "studio" / "uploads").resolve()
    if resolved.is_relative_to(uploads_root):
        rel_parts = resolved.relative_to(uploads_root).parts
        if not rel_parts:
            raise CanvasError(403, "无权访问该上传目录")
        bucket = rel_parts[0]
        if bucket.startswith("canvas-"):
            other_cid = bucket[len("canvas-"):]
            if other_cid != cid:
                try:
                    other_doc = _read_canvas_doc(other_cid)
                    _check_canvas_access(other_doc, actor, restricted)
                except CanvasError:
                    raise CanvasError(403, "无权访问其他画布的上传素材")
            return src
        owned_fn = _HOOKS.get("session_owned_by")
        if not owned_fn or not owned_fn(bucket, actor):
            raise CanvasError(403, "无权访问其他会话的上传素材")
        return src

    jobs_root = common.JOBS_DIR.resolve()
    if resolved.is_relative_to(jobs_root):
        rel_parts = resolved.relative_to(jobs_root).parts
        if not rel_parts:
            raise CanvasError(403, "无权访问工单根目录")
        if rel_parts[0] in ("api", "legacy"):
            raise CanvasError(403, "无权访问其他分组工单的素材")
        other_jid = rel_parts[0]
        if not _can_read_job(other_jid, actor, restricted, canvas_doc=canvas_doc, allowed_jobs=allowed_jobs):
            raise CanvasError(403, f"无权访问工单 {other_jid} 的素材")
        return src

    sessions_root = (common.ROOT / "production" / "studio" / "sessions").resolve()
    if resolved.is_relative_to(sessions_root):
        rel_parts = resolved.relative_to(sessions_root).parts
        if not rel_parts or rel_parts[0] in ("api", "legacy"):
            raise CanvasError(403, "无权访问该会话目录素材")
        owned_fn = _HOOKS.get("session_owned_by")
        if not owned_fn or not owned_fn(rel_parts[0], actor):
            raise CanvasError(403, "无权访问其他会话的素材")
        return src

    # 仅放行共享资产根（人设两图与参考音色、assets、字体）；其余目录（样本/技能等）一律拒绝
    for public_root in (
        common.ROOT / "data" / "personas_v2",
        common.ROOT / "assets",
        common.ROOT / "runtime" / "fonts",
    ):
        try:
            if resolved.is_relative_to(public_root.resolve()):
                return src
        except OSError:
            continue

    raise CanvasError(403, "普通账号无权访问该目录素材")


def _open_verified_media_bytes(
    raw: str,
    *,
    cid: str,
    actor: str,
    restricted: bool,
    max_bytes: int,
    canvas_doc: dict | None = None,
    allowed_jobs: set[str] | None = None,
) -> tuple[Path, bytes]:
    """经 media_access.open_media 逐段 O_NOFOLLOW 描述符打开并校验 ACL，单次读取杜绝 TOCTOU。"""
    try:
        path, fd = media_access.open_media(raw)
    except FileNotFoundError:
        raise CanvasError(404, f"找不到素材文件：{raw}")
    except (PermissionError, ValueError) as e:
        raise CanvasError(403, f"素材路径不可访问：{e}")
    except OSError as e:
        raise CanvasError(403, f"无法打开素材文件：{e}")
    try:
        _require_media_path_access(
            path, cid, actor, restricted, canvas_doc=canvas_doc, allowed_jobs=allowed_jobs,
        )
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise CanvasError(400, "素材路径必须是普通文件")
        if st.st_size > max_bytes:
            raise CanvasError(413, f"素材文件超过大小上限（{max_bytes // (1024 * 1024)}MB）")
        with os.fdopen(fd, "rb") as f:
            fd = -1
            data = f.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise CanvasError(413, f"素材文件超过大小上限（{max_bytes // (1024 * 1024)}MB）")
        return path, data
    finally:
        if fd >= 0:
            os.close(fd)


def _probe_image_dims_from_bytes(raw_bytes: bytes) -> tuple[int, int] | None:
    try:
        with Image.open(io.BytesIO(raw_bytes)) as im:
            w, h = im.size
            orient = 1
            try:
                exif = im.getexif()
                orient = int(exif.get(274, 1)) if exif else 1
            except Exception:  # noqa: BLE001
                orient = 1
            if orient in (5, 6, 7, 8):
                w, h = h, w
            if w > 0 and h > 0:
                return int(w), int(h)
    except Exception:  # noqa: BLE001
        return None
    return None


# ── 节点与连线归一化 ────────────────────────────────────────────────────

def _sanitize_viewport(raw: Any) -> dict[str, float]:
    if not isinstance(raw, dict):
        return {"x": 0.0, "y": 0.0, "zoom": 1.0}
    out = {}
    for k, default in (("x", 0.0), ("y", 0.0), ("zoom", 1.0)):
        try:
            v = float(raw.get(k, default))
            out[k] = v if math.isfinite(v) else default
        except (TypeError, ValueError, OverflowError):
            out[k] = default
    if out["zoom"] <= 0:
        out["zoom"] = 1.0
    return out


def _sanitize_style(raw: Any) -> dict[str, float] | None:
    if not isinstance(raw, dict):
        return None
    out: dict[str, float] = {}
    for k in ("width", "height"):
        if k not in raw or raw[k] is None:
            continue
        try:
            v = float(raw[k])
        except (TypeError, ValueError, OverflowError):
            continue
        if not math.isfinite(v) or v <= 0:
            continue
        out[k] = round(max(_STYLE_DIM_MIN, min(_STYLE_DIM_MAX, v)), 2)
    return out or None


def _sanitize_node(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise CanvasError(400, "节点数据无效")
    nid = _valid_nid(raw.get("id", ""))
    ntype = str(raw.get("type") or "video").strip()
    if ntype not in _VALID_NODE_TYPES:
        raise CanvasError(400, f"不支持的节点类型：{ntype[:32]}")
    pos_raw = raw.get("position") if isinstance(raw.get("position"), dict) else {}
    try:
        px = float(pos_raw.get("x", 0.0))
        py = float(pos_raw.get("y", 0.0))
    except (TypeError, ValueError, OverflowError):
        px, py = 0.0, 0.0
    if not math.isfinite(px):
        px = 0.0
    if not math.isfinite(py):
        py = 0.0
    data_raw = raw.get("data") if isinstance(raw.get("data"), dict) else {}
    node: dict[str, Any] = {
        "id": nid,
        "type": ntype,
        "position": {"x": px, "y": py},
        "data": deepcopy(data_raw),
    }
    raw_pid = raw.get("parentId")
    if isinstance(raw_pid, str) and raw_pid.strip():
        node["parentId"] = _valid_nid(raw_pid)
    style = _sanitize_style(raw.get("style"))
    if style is not None:
        node["style"] = style
    if isinstance(raw.get("hidden"), bool) and raw["hidden"]:
        node["hidden"] = True
    if isinstance(raw.get("zIndex"), (int, float)) and not isinstance(raw.get("zIndex"), bool):
        try:
            z_raw = float(raw["zIndex"])
            if math.isfinite(z_raw):
                zv = int(z_raw)
                if -1000 <= zv <= 10000:
                    node["zIndex"] = zv
        except (TypeError, ValueError, OverflowError):
            pass
    if raw.get("extent") == "parent" and node.get("parentId"):
        node["extent"] = "parent"
    return node


def _sanitize_nodes(raw: Any) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        raise CanvasError(400, "nodes 必须是数组")
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for item in raw:
        n = _sanitize_node(item)
        if n["id"] in seen:
            raise CanvasError(400, f"节点 ID 重复：{n['id']}")
        seen.add(n["id"])
        out.append(n)
    by_id = {n["id"]: n for n in out}
    for n in out:
        pid = n.get("parentId")
        if not pid:
            continue
        if pid == n["id"]:
            raise CanvasError(400, "分组节点不能将自身设为父节点")
        parent = by_id.get(pid)
        if parent is None:
            # 父分区已被删除时清除陈旧 parentId，避免 React Flow 报 Parent node not found
            n.pop("parentId", None)
            n.pop("extent", None)
            continue
        if parent.get("type") != "section":
            raise CanvasError(400, f"父节点 {pid} 必须是分区节点（section）")
        if n.get("type") == "section":
            raise CanvasError(400, "分区节点仅支持一层分组，不能嵌套其他分区")
        # 防御性环检测
        cur = pid
        visited = {n["id"]}
        while cur:
            if cur in visited:
                raise CanvasError(400, "分组嵌套不能形成循环")
            visited.add(cur)
            cur = (by_id.get(cur) or {}).get("parentId")
    # React Flow 12 要求父分区节点必须位于其子节点之前
    out.sort(key=lambda item: 0 if item.get("type") == "section" else 1)
    return out


_VALID_SOURCE_HANDLES = frozenset({"out"})
_VALID_TARGET_HANDLES = frozenset({"ref", "first_frame", "audio_ref", "shots", "bgm", "vo"})
_TARGET_HANDLE_CAPS: dict[str, int] = {
    "ref": 9,
    "first_frame": 1,
    "audio_ref": 1,
    "shots": _MAX_SMART_FILM_SHOTS,
    "bgm": _MAX_SMART_FILM_BGM,
    "vo": _MAX_SMART_FILM_VO,
}


def _edge_types_allowed(src_type: str, tgt_type: str, target_handle: str) -> bool:
    if target_handle == "ref":
        return src_type == "image" and tgt_type in ("image", "video")
    if target_handle == "first_frame":
        return src_type == "image" and tgt_type == "video"
    if target_handle == "audio_ref":
        return src_type == "audio" and tgt_type in ("video", "audio")
    if target_handle == "shots":
        return src_type in ("video", "imported_film", "film") and tgt_type == "smart_film"
    if target_handle in ("bgm", "vo"):
        return src_type == "audio" and tgt_type == "smart_film"
    return False


def _unique_edge_id(src: str, sh: str, tgt: str, th: str, seen_ids: set[str], preferred: str = "") -> str:
    """生成不会因节点 ID 含连字符而碰撞丢边的唯一边 ID。"""
    cand = str(preferred or "").strip()[:160]
    if cand and cand not in seen_ids:
        return cand
    base = f"e-{src}-{sh}-{tgt}-{th}"[:148]
    if base not in seen_ids:
        return base
    h = hashlib.sha1(f"{src}\x00{sh}\x00{tgt}\x00{th}".encode("utf-8")).hexdigest()[:10]
    cand = f"{base[:148]}-{h}"
    n = 2
    while cand in seen_ids:
        cand = f"{base[:140]}-{h}-{n}"
        n += 1
    return cand


def _sanitize_edges(raw: Any, *, valid_node_ids: set[str] | None = None,
                    node_types: dict[str, str] | None = None) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        raise CanvasError(400, "edges 必须是数组")
    out: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    seen_pairs: set[tuple[str, str, str, str]] = set()
    counts: dict[tuple[str, str], int] = {}
    for item in raw:
        if not isinstance(item, dict):
            raise CanvasError(400, "连线数据无效")
        src = _valid_nid(item.get("source", ""))
        tgt = _valid_nid(item.get("target", ""))
        if src == tgt:
            continue
        if valid_node_ids is not None and (src not in valid_node_ids or tgt not in valid_node_ids):
            continue
        sh = str(item.get("sourceHandle") or "out").strip() or "out"
        th = str(item.get("targetHandle") or "ref").strip() or "ref"
        if sh not in _VALID_SOURCE_HANDLES or th not in _VALID_TARGET_HANDLES:
            raise CanvasError(400, "连线端口类型无效")
        if node_types is not None and src in node_types and tgt in node_types:
            st, tt = node_types[src], node_types[tgt]
            if not _edge_types_allowed(st, tt, th):
                raise CanvasError(400, f"不支持从 {st} 节点连接到 {tgt}（{tt}）的 {th} 端口")
        pair = (src, sh, tgt, th)
        if pair in seen_pairs:
            continue
        cap = _TARGET_HANDLE_CAPS.get(th)
        if cap is not None:
            cur_c = counts.get((tgt, th), 0)
            if cur_c >= cap:
                raise CanvasError(400, f"节点 {tgt} 的 {th} 端口最多支持连接 {cap} 条连线")
            counts[(tgt, th)] = cur_c + 1
        eid = _unique_edge_id(src, sh, tgt, th, seen_ids, str(item.get("id") or ""))
        seen_ids.add(eid)
        seen_pairs.add(pair)
        out.append({
            "id": eid,
            "source": src,
            "target": tgt,
            "sourceHandle": sh,
            "targetHandle": th,
        })
    return out


def _strip_server_owned(data: dict) -> dict:
    return {k: v for k, v in (data or {}).items() if k not in _SERVER_OWNED_DATA_KEYS}


def _merge_server_owned_keys(doc: dict, new_nodes: list[dict], actor: str,
                             restricted: bool) -> list[dict]:
    """保持服务端权威字段：已存在节点沿用服务端值；新增节点校验工单/会话可读性。"""
    old_by_id = {str(n.get("id") or ""): n for n in (doc.get("nodes") or [])}
    owned_fn = _HOOKS.get("session_owned_by")
    out: list[dict] = []
    for node in new_nodes:
        n2 = deepcopy(node)
        ndata = n2.setdefault("data", {})
        old = old_by_id.get(n2["id"])
        if old is not None:
            old_data = old.get("data") or {}
            for k in _SERVER_OWNED_DATA_KEYS:
                if k in old_data:
                    ndata[k] = deepcopy(old_data[k])
                else:
                    ndata.pop(k, None)
        else:
            # 新增节点（如 import-job 落点或撤销删除恢复）：校验 job_id / session_id 可访问性，其余运行态字段剥离
            jid = str(ndata.get("job_id") or "").strip()
            if jid and not _can_read_job(jid, actor, restricted, canvas_doc=doc):
                ndata.pop("job_id", None)
                ndata.pop("slot_id", None)
            sid = str(ndata.get("session_id") or "").strip()
            if sid and (session_dir(sid) is None or not (owned_fn and owned_fn(sid, actor))):
                ndata.pop("session_id", None)
            for k in ("pending_agent_op", "last_task_id", "last_task_summary"):
                ndata.pop(k, None)
        out.append(n2)
    return out


def _version_sort_key(v: dict) -> tuple[int, str]:
    key = str((v or {}).get("key") or "")
    m = re.fullmatch(r"[Vv](\d+)", key)
    return (int(m.group(1)), key) if m else (0, key)


def _nodes_semantic_equal(a: list[dict], b: list[dict]) -> bool:
    if len(a) != len(b):
        return False
    ma = {
        n["id"]: (n.get("type"), n.get("parentId") or None, _strip_server_owned(n.get("data") or {}))
        for n in a
    }
    mb = {
        n["id"]: (n.get("type"), n.get("parentId") or None, _strip_server_owned(n.get("data") or {}))
        for n in b
    }
    return ma == mb


def _edges_semantic_equal(a: list[dict], b: list[dict]) -> bool:
    sa = sorted((e.get("id"), e.get("source"), e.get("target"), e.get("sourceHandle"), e.get("targetHandle")) for e in a)
    sb = sorted((e.get("id"), e.get("source"), e.get("target"), e.get("sourceHandle"), e.get("targetHandle")) for e in b)
    return sa == sb


def _public_canvas(doc: dict, hydrated: dict[str, dict]) -> dict[str, Any]:
    raw_nodes = list(doc.get("nodes") or [])
    raw_nodes.sort(key=lambda item: 0 if isinstance(item, dict) and item.get("type") == "section" else 1)
    return {
        "id": doc["id"],
        "name": doc.get("name") or "未命名画布",
        "owner": doc.get("owner") or "",
        "rev": int(doc.get("rev") or 1),
        "created_at": _to_unix_ts(doc.get("created_at")),
        "updated_at": _to_unix_ts(doc.get("updated_at")),
        "viewport": _sanitize_viewport(doc.get("viewport")),
        "nodes": raw_nodes,
        "edges": doc.get("edges") or [],
        "hydrated": hydrated,
    }


# ── 状态聚合（HydratedNodeState）─────────────────────────────────────────

def _confined_regular_path(cand: Path, allowed_roots: list[Path]) -> Path | None:
    """确认 cand 真实位于 allowed_roots 内、无符号链接逃逸且为普通文件。"""
    opened = store._open_confined_regular(cand, allowed_roots)
    if opened is None:
        return None
    fd, _st, real_str = opened
    os.close(fd)
    # 若 cand 本身词法位于任一允许根下，再逐段 O_NOFOLLOW 排除允许根内符号链接跳转
    for root in allowed_roots:
        try:
            parts = cand.relative_to(root).parts
        except ValueError:
            continue
        if not parts:
            return None
        try:
            parent = os.open(os.path.realpath(root), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        except OSError:
            return None
        try:
            for part in parts[:-1]:
                child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
                os.close(parent)
                parent = child
            lfd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
            try:
                if not stat.S_ISREG(os.fstat(lfd).st_mode):
                    return None
            finally:
                os.close(lfd)
        except OSError:
            return None
        finally:
            os.close(parent)
        return cand
    return Path(real_str)


def _resolve_take_rel_file(d: Path, slot_kind: str, slot: str, t: dict) -> tuple[str | None, Path | None]:
    vk = store._vk_dir(d, d.name)
    sub = "images" if slot_kind == "image" else "shots"
    vault_dir = vk / "vault"
    slot_dir = vault_dir / sub / slot
    raw_file = str(t.get("file") or "").strip()
    tid = str(t.get("tid") or "").strip()
    cands: list[Path] = []
    if raw_file:
        p = Path(raw_file)
        # 拒绝绝对路径和路径穿越，仅允许落在本单 vault 内
        if not p.is_absolute() and ".." not in p.parts:
            cands.append(slot_dir / p)
            cands.append(d / p)
            cands.append(common.ROOT / p)
    ext = Path(raw_file).suffix.lower() if raw_file else (".png" if slot_kind == "image" else ".mp4")
    if ext not in (".png", ".jpg", ".jpeg", ".webp", ".mp4", ".mov", ".webm"):
        ext = ".png" if slot_kind == "image" else ".mp4"
    if tid and _TID_RE.fullmatch(tid):
        cands.append(slot_dir / f"{tid}{ext}")
        cands.append(slot_dir / tid / (("img" if slot_kind == "image" else "clip") + ext))
    for c in cands:
        safe = _confined_regular_path(c, [vault_dir])
        if safe is not None:
            try:
                return rel(safe), safe
            except ValueError:
                continue
    return None, None


def _linked_sessions_for_job(job_id: str, actor: str, restricted: bool = True,
                             preferred_sid: str | None = None, *,
                             sessions_snap: list[dict] | None = None) -> list[str]:
    """只返回当前 actor 本人拥有的关联会话（无论是否 dev_mode，绝不跨用户注入他人会话）。"""
    out: list[str] = []
    owned_fn = _HOOKS.get("session_owned_by")
    if preferred_sid and session_dir(preferred_sid) is not None:
        if owned_fn and owned_fn(preferred_sid, actor):
            out.append(preferred_sid)
    if sessions_snap is None:
        snap_fn = _HOOKS.get("sessions_snapshot")
        sessions_snap = snap_fn() if snap_fn else []
    for m in sessions_snap:
        sid = str(m.get("id") or "").strip()
        if not sid or sid in out:
            continue
        if str(m.get("user") or "").strip() != actor:
            continue
        if (job_id in (m.get("jobs") or [])
                or m.get("job") == job_id
                or m.get("job_tag") == job_id):
            out.append(sid)
    return out


def _job_latest_task(job_id: str, last_task_id: str | None = None, *,
                     tasks_by_job: dict[str, list[dict]] | None = None) -> dict | None:
    active = last = None
    task_list = (tasks_by_job.get(job_id, []) if tasks_by_job is not None
                 else tasks.list_tasks(limit=100, job=job_id))
    for t in task_list:
        if t.get("type") not in ("generate", "render"):
            continue
        if last is None:
            last = t
        if t.get("status") in ("queued", "running") and active is None:
            active = t
    if active is not None:
        return active
    if last is not None:
        return last
    if last_task_id:
        try:
            return tasks.get_task(last_task_id)
        except Exception:  # noqa: BLE001
            return None
    return None


def _normalize_take_entry(d: Path, slot_kind: str, slot: str, t: dict) -> dict[str, Any]:
    file_rel, file_abs = _resolve_take_rel_file(d, slot_kind, slot, t)
    vault_dir = store._vk_dir(d, d.name) / "vault"
    width = t.get("width")
    height = t.get("height")
    fps = t.get("fps")
    if file_abs is not None and (width is None or height is None or (slot_kind != "image" and fps is None)):
        probed = _probe_media_cached(file_abs, "image" if slot_kind == "image" else "video")
        if width is None:
            width = probed.get("width")
        if height is None:
            height = probed.get("height")
        if slot_kind != "image" and fps is None:
            fps = probed.get("fps") or 24.0
    aspect = t.get("aspect") or t.get("ar")
    if width and height and slot_kind == "image":
        # 图片以实际文件宽高为准（GPT/Kling 实际出图尺寸可能偏离请求）
        aspect = closest_aspect(width, height)
    elif not aspect and width and height:
        aspect = closest_aspect(width, height)
    img_sha = (
        store._file_sha256_cached(file_abs, allowed_roots=[vault_dir])
        if (slot_kind == "image" and file_abs is not None) else None
    )
    return {
        "tid": str(t.get("tid") or ""),
        "slot": slot,
        "active": bool(t.get("active")),
        "file": file_rel,
        "sha256": img_sha,
        "prompt": str(t.get("prompt") or ""),
        "model": t.get("model"),
        "seed": t.get("seed"),
        "attempt": t.get("attempt"),
        "aspect": aspect,
        "role_summary": t.get("role_summary") or ("image" if slot_kind == "image" else "t2va"),
        "fps": float(fps) if fps is not None else (None if slot_kind == "image" else 24.0),
        "width": int(width) if width else None,
        "height": int(height) if height else None,
    }


def _versions_for_job(d: Path, job_id: str, mf: dict | None) -> list[dict[str, Any]]:
    if not isinstance(mf, dict):
        return []
    df = find_data_file(d)
    wk = vk_work_dir(d, job_id, df)
    size_meta = mf.get("size") if isinstance(mf.get("size"), dict) else {}
    out: list[dict[str, Any]] = []
    for idx, v in enumerate(mf.get("versions") or [], 1):
        if not isinstance(v, dict):
            continue
        key = str(v.get("key") or f"V{idx}")
        run_name = str(v.get("run") or "").strip() or None
        master_rel = store._rel_to_job(d, v.get("master"))
        master_abs = None
        if master_rel and not Path(master_rel).is_absolute():
            master_abs = _confined_regular_path(common.ROOT / master_rel, [d])
        if master_abs is None:
            master_rel = None
        fps = v.get("fps") or size_meta.get("fps")
        width = v.get("width") or size_meta.get("width")
        height = v.get("height") or size_meta.get("height")
        duration = v.get("seconds")
        if master_abs is not None and (width is None or height is None or fps is None):
            probed = _probe_media_cached(master_abs, "video")
            width = width or probed.get("width")
            height = height or probed.get("height")
            fps = fps or probed.get("fps")
            if duration is None:
                duration = probed.get("duration")
        clips_rel = v.get("clips")
        has_clean = False
        if clips_rel and run_name and _RUN_RE.fullmatch(run_name):
            cdir = d / clips_rel
            tl_path = _find_raw_timeline_path(d, job_id, run_name, wk)
            try:
                has_clean = bool(tl_path and cdir.is_dir() and any(cdir.glob("*.mp4")))
            except OSError:
                has_clean = False
        out.append({
            "key": key,
            "run": run_name,
            "label": key,
            "file": master_rel,
            "has_clean_clips": has_clean,
            "fps": float(fps) if fps else 24.0,
            "width": int(width) if width else None,
            "height": int(height) if height else None,
            "duration": float(duration) if duration is not None else None,
            "created_at": v.get("published_at") or mf.get("updated"),
        })
    out.sort(key=_version_sort_key, reverse=True)
    return out


def _find_raw_timeline_path(d: Path, job_id: str, run_name: str | None, wk: Path | None = None) -> Path | None:
    if not run_name or not _RUN_RE.fullmatch(run_name):
        return None
    if wk is not None:
        exact = wk / "runs" / run_name / "timeline.json"
        if exact.is_file():
            return exact
    vk_root = d / ".vk"
    if vk_root.is_dir():
        try:
            for sub in vk_root.iterdir():
                if not sub.is_dir():
                    continue
                cand = sub / "runs" / run_name / "timeline.json"
                if cand.is_file():
                    return cand
        except OSError:
            pass
    return None


def _audio_slot_path(job_dir: Path) -> Path:
    return job_dir / ".vk" / "audio_slot.json"


def _read_audio_slot(job_dir: Path) -> dict[str, Any]:
    p = _audio_slot_path(job_dir)
    safe = _confined_regular_path(p, [job_dir])
    if safe is None:
        return {"active": None, "takes": []}
    raw = read_json(safe)
    if not isinstance(raw, dict):
        return {"active": None, "takes": []}
    takes = raw.get("takes")
    return {
        "active": str(raw.get("active") or "").strip() or None,
        "takes": [t for t in takes if isinstance(t, dict)] if isinstance(takes, list) else [],
    }


def _hydrate_audio_node(node: dict, actor: str, restricted: bool, *,
                        canvas_doc: dict | None = None,
                        hydrate_ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    data = node.get("data") or {}
    nid = str(node.get("id") or "")
    cid = str((canvas_doc or {}).get("id") or "")
    job_id = str(data.get("job_id") or "").strip()
    preferred_sid = str(data.get("session_id") or "").strip() or None
    audio_mode = str(data.get("audio_mode") or "bgm_library").strip()

    accessible = True
    job_exists = False
    takes_out: list[dict[str, Any]] = []
    active_take_id: str | None = None
    take_file: str | None = None
    take_url: str | None = None
    take_dur: float | None = None

    data_file: str | None = str(data.get("audio_file") or "").strip() or None
    data_url: str | None = str(data.get("remote_url") or "").strip() or None
    data_dur: float | None = None
    if data.get("audio_duration") is not None:
        try:
            fv = float(data["audio_duration"])
            if math.isfinite(fv) and fv > 0:
                data_dur = round(fv, 3)
        except (TypeError, ValueError):
            pass

    if job_id:
        ctx = hydrate_ctx or {}
        accessible = _can_read_job(
            job_id, actor, restricted, canvas_doc=canvas_doc, allowed_jobs=ctx.get("allowed_jobs"),
        )
        d = store.job_dir(job_id)
        job_exists = d.is_dir()
        if accessible and job_exists:
            slot_doc = _read_audio_slot(d)
            act_tid = slot_doc.get("active")
            for t in slot_doc.get("takes") or []:
                tid = str(t.get("tid") or "").strip()
                if not tid:
                    continue
                tmode = str(t.get("mode") or "").strip()
                if audio_mode in ("bgm_generate", "tts") and tmode and tmode != audio_mode:
                    continue
                tfile = str(t.get("file") or "").strip() or None
                turl = str(t.get("remote_url") or "").strip() or None
                tdur = t.get("duration")
                try:
                    tdur_f = round(float(tdur), 3) if tdur is not None and math.isfinite(float(tdur)) else None
                except (TypeError, ValueError):
                    tdur_f = None
                is_act = bool(tid == act_tid) if act_tid else False
                entry = {
                    "tid": tid,
                    "slot": "AUDIO1",
                    "active": is_act,
                    "file": tfile,
                    "remote_url": turl,
                    "sha256": t.get("sha256"),
                    "prompt": str(t.get("prompt") or ""),
                    "model": t.get("model"),
                    "mode": t.get("mode"),
                    "duration": tdur_f,
                    "seed": None,
                    "attempt": t.get("attempt"),
                    "aspect": None,
                    "role_summary": t.get("mode") or "audio",
                    "fps": None,
                    "width": None,
                    "height": None,
                }
                takes_out.append(entry)
                if is_act:
                    active_take_id = tid
                    take_file = tfile
                    take_url = turl
                    take_dur = tdur_f
            if takes_out and active_take_id is None:
                takes_out[-1]["active"] = True
                active_take_id = takes_out[-1]["tid"]
                take_file = takes_out[-1]["file"]
                take_url = takes_out[-1]["remote_url"]
                take_dur = takes_out[-1]["duration"]

    # 按 audio_mode 严格解析当前生效音源，避免切到 upload/bgm_library 后继续播放旧生成 take
    if audio_mode == "upload":
        active_file = data_file
        audio_url = data_url
        audio_duration = data_dur
    elif audio_mode == "bgm_library":
        active_file = data_file
        audio_url = data_url
        audio_duration = data_dur
        if data.get("bgm_id"):
            bgm_rec = _lookup_bgm_record(str(data.get("bgm_id") or ""))
            if bgm_rec:
                audio_url = bgm_rec.get("remote_url") or audio_url
                if audio_duration is None and bgm_rec.get("duration") is not None:
                    audio_duration = bgm_rec.get("duration")
    else:  # bgm_generate / tts — 仅取服务端 audio_slot.json 同模式激活 take，绝不泄漏旧字段
        active_file = take_file
        audio_url = take_url
        audio_duration = take_dur

    if active_file and audio_duration is None:
        try:
            p = _verified_media_path(active_file)
            _require_media_path_access(p, cid, actor, restricted, canvas_doc=canvas_doc)
            probed = _probe_media_cached(p, "audio")
            if probed.get("duration") is not None:
                audio_duration = round(float(probed["duration"]), 3)
        except Exception:  # noqa: BLE001
            pass

    with _AUDIO_TASKS_LOCK:
        live_task = dict(_AUDIO_TASKS.get((cid, nid)) or {}) if (cid and nid) else {}
    last_summary = data.get("last_task_summary") if isinstance(data.get("last_task_summary"), dict) else None
    last_task_id = str(data.get("last_task_id") or "").strip() or None

    status = "idle"
    progress_text = ""
    error: str | None = None
    task_id = live_task.get("id") or last_task_id

    if not accessible:
        status = "idle"
        error = "无权访问该音频工单"
    elif live_task.get("status") in ("queued", "running"):
        status = str(live_task["status"])
        progress_text = str(live_task.get("stage") or "音频生成中")
    elif live_task.get("status") == "failed" and (not active_file and not audio_url or live_task.get("id") == last_task_id):
        status = "failed"
        progress_text = str(live_task.get("stage") or "音频生成失败")
        error = str(live_task.get("error") or "音频生成失败")[:1000]
    elif last_summary and last_summary.get("status") in ("queued", "running"):
        # 重启恢复或超时自愈：进程重启后内存表已清空，不应永久停留在 running
        upd = _to_unix_ts(last_summary.get("updated"))
        if upd < _SERVER_BOOT_TS or (now_ts() - upd) > _AUDIO_STALE_TTL_S:
            if active_file or audio_url:
                status = "done"
            else:
                status = "failed"
                progress_text = "生成已中断"
                error = "上次音频生成任务已中断，请重新生成"
        else:
            status = str(last_summary.get("status"))
            progress_text = str(last_summary.get("stage") or "音频生成中")
    elif last_summary and last_summary.get("status") == "failed" and not active_file and not audio_url:
        status = "failed"
        progress_text = str(last_summary.get("stage") or "音频生成失败")
        error = str(last_summary.get("error") or "音频生成失败")[:1000]
    elif active_file or audio_url or (audio_mode == "bgm_library" and data.get("bgm_id")):
        status = "done"

    return {
        "job_id": job_id,
        "job_exists": job_exists,
        "accessible": accessible,
        "has_parts": False,
        "source_sha256": None,
        "source_mtime": None,
        "applied": {
            "audio_mode": str(data.get("audio_mode") or "bgm_library"),
            "bgm_id": data.get("bgm_id"),
            "remote_url": audio_url,
            "audio_file": active_file,
            "prompt": str(data.get("draft_prompt") or ""),
            "model": data.get("music_model") or data.get("tts_engine"),
            "duration": audio_duration,
        },
        "active_take_id": active_take_id,
        "active_file": active_file,
        "audio_url": audio_url,
        "audio_duration": audio_duration,
        "takes": takes_out,
        "versions": [],
        "status": status,
        "progress_text": progress_text,
        "error": error,
        "task_id": task_id,
        "session_id": preferred_sid,
        "session_busy": False,
    }


def _ordered_smart_film_shot_ids(doc: dict, node: dict) -> list[str]:
    nid = str(node.get("id") or "")
    nodes_by_id = {str(n.get("id") or ""): n for n in (doc.get("nodes") or [])}
    edges = doc.get("edges") or []
    connected: list[str] = []
    seen: set[str] = set()
    for e in edges:
        if e.get("target") != nid or e.get("targetHandle") != "shots":
            continue
        src = str(e.get("source") or "")
        sn = nodes_by_id.get(src)
        if sn is None or sn.get("type") not in ("video", "imported_film", "film"):
            continue
        if src not in seen:
            seen.add(src)
            connected.append(src)
    connected_set = set(connected)
    data = node.get("data") or {}
    ordered: list[str] = []
    used: set[str] = set()
    for raw_id in (data.get("shot_order") or []):
        sid = str(raw_id or "")
        if sid in connected_set and sid not in used:
            used.add(sid)
            ordered.append(sid)
    for sid in connected:
        if sid not in used:
            used.add(sid)
            ordered.append(sid)
    return ordered


def _resolve_upstream_shot_media(src_node: dict, actor: str, restricted: bool,
                                 canvas_doc: dict,
                                 hydrated_entry: dict[str, Any] | None = None) -> dict[str, Any]:
    """解析上游视频/成片节点的干净 MP4、时长、画幅、对话与 ASR 伴随文件。"""
    sdata = src_node.get("data") or {}
    stype = str(src_node.get("type") or "video")
    jid = str(sdata.get("job_id") or "").strip()
    slot_id = str(sdata.get("slot_id") or "").strip()
    draft_aspect = normalize_aspect(sdata.get("aspect"), fallback="9:16")
    draft_dur = 5.0
    try:
        dv = float(sdata.get("duration") if sdata.get("duration") is not None else 5.0)
        if math.isfinite(dv) and dv > 0:
            draft_dur = dv
    except (TypeError, ValueError):
        pass
    dialogue_text = str(sdata.get("dialogue_text") or "").strip()
    if not dialogue_text and hydrated_entry and isinstance(hydrated_entry.get("applied"), dict):
        dialogue_text = str(hydrated_entry["applied"].get("dialogue_text") or "").strip()

    empty = {
        "ready": False,
        "path": None,
        "rel_file": None,
        "asr_path": None,
        "duration": draft_dur,
        "aspect": draft_aspect,
        "width": None,
        "height": None,
        "dialogue_text": dialogue_text,
        "sha256": None,
    }
    if not jid or not _can_read_job(jid, actor, restricted, canvas_doc=canvas_doc):
        return empty
    d = store.job_dir(jid)
    if not d.is_dir():
        return empty

    rel_file: str | None = None
    abs_path: Path | None = None
    asr_path: Path | None = None

    if stype == "video" or slot_id:
        eff_slot = slot_id or "S01"
        if _SLOT_RE.fullmatch(eff_slot):
            slot_dir = store._vk_dir(d, jid) / "vault" / "shots" / eff_slot
            sj = read_json(slot_dir / "slot.json") or {}
            takes_list = sj.get("takes") or []
            take = next((t for t in takes_list if t.get("tid") == sj.get("active")), takes_list[-1] if takes_list else None)
            if isinstance(take, dict):
                rel_file, abs_path = _resolve_take_rel_file(d, "video", eff_slot, take)
                tid = str(take.get("tid") or "").strip()
                if abs_path is not None and tid and _TID_RE.fullmatch(tid):
                    for cand in (slot_dir / tid / "clip.asr.json", abs_path.with_suffix(".asr.json")):
                        safe_asr = _confined_regular_path(cand, [d])
                        if safe_asr is not None:
                            asr_path = safe_asr
                            break
    if abs_path is None and stype in ("imported_film", "film"):
        # 仅 imported_film / film 允许回退整片 manifest.json；video 节点槽位未生成时绝不误取整片
        mf = read_json(d / "manifest.json")
        if isinstance(mf, dict) and (mf.get("versions") or []):
            vers = _versions_for_job(d, jid, mf)
            pinned = str(sdata.get("pinned_version_key") or "").strip()
            pick_v = next((v for v in vers if v.get("key") == pinned), vers[0]) if vers else None
            if pick_v and pick_v.get("file"):
                cand = common.ROOT / str(pick_v["file"])
                safe = _confined_regular_path(cand, [d])
                if safe is not None:
                    abs_path = safe
                    rel_file = rel(safe)
        if abs_path is None and hydrated_entry and hydrated_entry.get("active_file"):
            cand = common.ROOT / str(hydrated_entry["active_file"])
            safe = _confined_regular_path(cand, [d])
            if safe is not None:
                abs_path = safe
                rel_file = rel(safe)

    if abs_path is None:
        return empty

    probed = _probe_media_cached(abs_path, "video")
    w = probed.get("width")
    h = probed.get("height")
    dur = probed.get("duration")
    eff_aspect = closest_aspect(w, h) if (w and h) else draft_aspect
    sha = store._file_sha256_cached(abs_path, allowed_roots=[d])
    return {
        "ready": True,
        "path": abs_path,
        "rel_file": rel_file,
        "asr_path": asr_path,
        "duration": float(dur) if (dur is not None and dur > 0) else draft_dur,
        "aspect": eff_aspect,
        "width": w,
        "height": h,
        "dialogue_text": dialogue_text,
        "sha256": sha,
    }


def _smart_film_compile_signature(doc: dict, node: dict, resolved_shots: list[tuple[str, dict[str, Any]]],
                                  bgm_assets: list[str], vo_sha: str | None) -> str:
    data = node.get("data") or {}
    muted = sorted(str(x) for x in (data.get("muted_shots") or []))
    trims = data.get("shot_trims") if isinstance(data.get("shot_trims"), dict) else {}
    payload = {
        "film_aspect": normalize_aspect(data.get("film_aspect"), fallback="9:16"),
        "transition": str(data.get("transition") or ""),
        "subtitles_enabled": bool(data.get("subtitles_enabled", False)),
        "subtitle_style": str(data.get("subtitle_style") or "stroke_shadow"),
        "keep_source_audio": bool(data.get("keep_source_audio", True)),
        "bgm_level_dbfs": float(data.get("bgm_level_dbfs") if data.get("bgm_level_dbfs") is not None else -32.0),
        "trim_breath": bool(data.get("trim_breath", False)),
        "muted_shots": muted,
        "shots": [
            {
                "nid": sid,
                "sha": info.get("sha256"),
                "trim": trims.get(sid) if isinstance(trims.get(sid), dict) else None,
                "text": info.get("dialogue_text") if bool(data.get("subtitles_enabled", False)) else "",
            }
            for sid, info in resolved_shots
        ],
        "bgm": bgm_assets,
        "vo": vo_sha,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def _resolve_audio_node_for_smart_film(anode: dict, actor: str, restricted: bool,
                                       canvas_doc: dict) -> dict[str, Any]:
    """按 audio_mode 严格解析音频节点当前生效音源，并标记 URL 是否来自可信库/服务端槽位。"""
    adata = anode.get("data") or {}
    audio_mode = str(adata.get("audio_mode") or "bgm_library").strip()
    bgm_id = str(adata.get("bgm_id") or "").strip() or None
    data_url = str(adata.get("remote_url") or "").strip() or None
    data_file = str(adata.get("audio_file") or "").strip() or None
    data_sha = str(adata.get("audio_sha256") or "").strip() or None

    take_file: str | None = None
    take_url: str | None = None
    take_sha: str | None = None
    jid = str(adata.get("job_id") or "").strip()
    if jid and _can_read_job(jid, actor, restricted, canvas_doc=canvas_doc):
        d = store.job_dir(jid)
        if d.is_dir():
            slot_doc = _read_audio_slot(d)
            raw_takes = slot_doc.get("takes") or []
            if audio_mode in ("bgm_generate", "tts"):
                takes = [
                    t for t in raw_takes
                    if isinstance(t, dict) and (not t.get("mode") or str(t.get("mode")) == audio_mode)
                ]
            else:
                takes = [t for t in raw_takes if isinstance(t, dict)]
            act = next((t for t in takes if t.get("tid") == slot_doc.get("active")), takes[-1] if takes else None)
            if isinstance(act, dict):
                take_file = str(act.get("file") or "").strip() or None
                take_url = str(act.get("remote_url") or "").strip() or None
                take_sha = str(act.get("sha256") or "").strip() or None

    trusted_url = False
    if audio_mode == "upload":
        audio_file = data_file
        remote_url = data_url
        audio_sha = data_sha
        bgm_id = None
    elif audio_mode == "bgm_library":
        audio_file = data_file
        remote_url = data_url
        audio_sha = data_sha
        if bgm_id:
            rec = _lookup_bgm_record(bgm_id)
            if rec and rec.get("remote_url"):
                remote_url = str(rec["remote_url"])
                trusted_url = True
    else:  # bgm_generate / tts — 仅取服务端 audio_slot.json 同模式激活 take，绝不泄漏旧字段
        audio_file = take_file
        remote_url = take_url
        trusted_url = bool(take_url)
        audio_sha = take_sha
        bgm_id = None

    return {
        "audio_mode": audio_mode,
        "bgm_id": bgm_id,
        "remote_url": remote_url,
        "trusted_url": trusted_url,
        "audio_file": audio_file,
        "audio_sha256": audio_sha,
    }


def _vo_content_fingerprint(ainfo: dict[str, Any], *, cid: str = "", actor: str = "",
                            restricted: bool = False, canvas_doc: dict | None = None) -> str | None:
    """统一 readiness 与 compile 两侧的 VO 内容指纹，避免 stale_since_last_render 卡在 True。"""
    af = ainfo.get("audio_file")
    if af:
        try:
            return _source_media_sha256(af, cid=cid, actor=actor, restricted=restricted, canvas_doc=canvas_doc)
        except CanvasError:
            pass
    return ainfo.get("audio_sha256") or ainfo.get("remote_url") or None


def _compute_smart_film_readiness(canvas_doc: dict | None, node: dict, actor: str, restricted: bool, *,
                                  hydrated_map: dict[str, dict] | None = None) -> dict[str, Any]:
    if not isinstance(canvas_doc, dict):
        return {
            "total_shots": 0,
            "ready_shots": 0,
            "missing_node_ids": [],
            "total_duration_s": 0.0,
            "aspect_mismatches": [],
            "stale_since_last_render": False,
            "asr_ready_shots": 0,
            "audio_issues": [],
        }
    nodes_by_id = {str(n.get("id") or ""): n for n in (canvas_doc.get("nodes") or [])}
    data = node.get("data") or {}
    film_aspect = normalize_aspect(data.get("film_aspect"), fallback="9:16")
    trims = data.get("shot_trims") if isinstance(data.get("shot_trims"), dict) else {}
    ordered_ids = _ordered_smart_film_shot_ids(canvas_doc, node)

    ready_shots = 0
    asr_ready_shots = 0
    missing_ids: list[str] = []
    aspect_mismatches: list[str] = []
    total_dur = 0.0
    resolved_ready: list[tuple[str, dict[str, Any]]] = []

    for sid in ordered_ids:
        sn = nodes_by_id.get(sid)
        if sn is None:
            continue
        h_ent = (hydrated_map or {}).get(sid)
        info = _resolve_upstream_shot_media(sn, actor, restricted, canvas_doc, h_ent)
        dur = float(info.get("duration") or 0.0)
        tr = trims.get(sid)
        if isinstance(tr, dict):
            try:
                t_start = float(tr["start"]) if tr.get("start") is not None else 0.0
                t_end = float(tr["end"]) if tr.get("end") is not None else dur
                if math.isfinite(t_start) and math.isfinite(t_end) and t_end > t_start:
                    dur = max(0.0, min(dur, t_end) - max(0.0, t_start)) if dur > 0 else (t_end - t_start)
            except (TypeError, ValueError):
                pass
        total_dur += max(0.0, dur)
        if info["ready"]:
            ready_shots += 1
            resolved_ready.append((sid, info))
            if info.get("asr_path") is not None:
                asr_ready_shots += 1
        else:
            missing_ids.append(sid)
        if info.get("aspect") and info["aspect"] != film_aspect:
            aspect_mismatches.append(sid)

    nid = str(node.get("id") or "")
    edges = canvas_doc.get("edges") or []
    bgm_assets: list[str] = []
    audio_issues: list[str] = []
    vo_sha: str | None = None
    pname = _provider_name()
    for e in edges:
        if e.get("target") != nid:
            continue
        th = e.get("targetHandle")
        an = nodes_by_id.get(str(e.get("source") or ""))
        if an is None or an.get("type") != "audio":
            continue
        ainfo = _resolve_audio_node_for_smart_film(an, actor, restricted, canvas_doc)
        if th == "bgm":
            rurl = str(ainfo.get("remote_url") or "")
            is_safe_http = bool(
                rurl
                and rurl.startswith(("http://", "https://"))
                and _is_safe_remote_audio_url(rurl, doc=canvas_doc, trusted_internal=bool(ainfo.get("trusted_url")))
            )
            if ainfo["bgm_id"] and _bgm_id_exists(ainfo["bgm_id"]):
                bgm_assets.append(ainfo["bgm_id"])
            elif is_safe_http:
                bgm_assets.append(rurl)
            else:
                audio_issues.append(str(an.get("id") or ""))
                if not ainfo["audio_file"]:
                    missing_ids.append(str(an.get("id") or ""))
        elif th == "vo":
            vo_sha = _vo_content_fingerprint(
                ainfo,
                cid=str(canvas_doc.get("id") or ""),
                actor=actor,
                restricted=restricted,
                canvas_doc=canvas_doc,
            )
            if not ainfo["audio_file"] and not ainfo["remote_url"]:
                missing_ids.append(str(an.get("id") or ""))

    stale = False
    film_job_id = str(data.get("job_id") or "").strip()
    if film_job_id:
        job_meta = (canvas_doc.get("jobs") or {}).get(film_job_id)
        last_sig = str((job_meta or {}).get("last_compile_sig") or "").strip()
        if last_sig:
            cur_sig = _smart_film_compile_signature(canvas_doc, node, resolved_ready, bgm_assets, vo_sha)
            stale = cur_sig != last_sig

    return {
        "total_shots": len(ordered_ids),
        "ready_shots": ready_shots,
        "missing_node_ids": list(dict.fromkeys(missing_ids)),
        "total_duration_s": round(total_dur, 2),
        "aspect_mismatches": aspect_mismatches,
        "stale_since_last_render": stale,
        "asr_ready_shots": asr_ready_shots,
        "audio_issues": audio_issues,
    }


def hydrate_node(node: dict, actor: str, restricted: bool, *,
                 canvas_doc: dict | None = None,
                 job_cache: dict[str, dict] | None = None,
                 hydrate_ctx: dict[str, Any] | None = None) -> dict[str, Any]:
    data = node.get("data") or {}
    ntype = str(node.get("type") or "video")
    if ntype == "section":
        return {
            "job_id": "",
            "job_exists": False,
            "accessible": True,
            "has_parts": False,
            "source_sha256": None,
            "source_mtime": None,
            "applied": None,
            "active_take_id": None,
            "active_file": None,
            "takes": [],
            "versions": [],
            "status": "idle",
            "progress_text": "",
            "error": None,
            "task_id": None,
            "session_id": None,
            "session_busy": False,
        }
    if ntype == "audio":
        return _hydrate_audio_node(node, actor, restricted, canvas_doc=canvas_doc, hydrate_ctx=hydrate_ctx)

    job_id = str(data.get("job_id") or "").strip()
    slot_id = str(data.get("slot_id") or "").strip()
    preferred_sid = str(data.get("session_id") or "").strip() or None

    if not job_id:
        asset_file = str(data.get("asset_file") or "").strip() or None
        w = data.get("width")
        h = data.get("height")
        accessible = True
        err_msg: str | None = None
        if asset_file:
            try:
                p = _verified_media_path(asset_file)
                _require_media_path_access(
                    p, str((canvas_doc or {}).get("id") or ""), actor, restricted, canvas_doc=canvas_doc,
                )
                if not w or not h:
                    probed = _probe_media_cached(p, "image")
                    w = w or probed.get("width")
                    h = h or probed.get("height")
            except CanvasError as ce:
                if ce.status == 403:
                    accessible = False
                    asset_file = None
                    w = None
                    h = None
                    err_msg = "无权访问该素材文件"
            except Exception:  # noqa: BLE001
                pass
        res = {
            "job_id": "",
            "job_exists": False,
            "accessible": accessible,
            "has_parts": False,
            "source_sha256": None,
            "source_mtime": None,
            "applied": None,
            "active_take_id": None,
            "active_file": asset_file,
            "takes": [],
            "versions": [],
            "status": "done" if asset_file else "idle",
            "progress_text": "",
            "error": err_msg,
            "task_id": None,
            "session_id": preferred_sid,
            "session_busy": False,
        }
        if ntype == "smart_film":
            res["smart_film_readiness"] = _compute_smart_film_readiness(
                canvas_doc, node, actor, restricted,
                hydrated_map=(hydrate_ctx or {}).get("hydrated_map"),
            )
        return res

    ctx = hydrate_ctx or {}
    accessible = _can_read_job(
        job_id, actor, restricted, canvas_doc=canvas_doc, allowed_jobs=ctx.get("allowed_jobs"),
    )
    d = store.job_dir(job_id)
    job_exists = d.is_dir()
    if not accessible or not job_exists:
        res = {
            "job_id": job_id,
            "job_exists": job_exists,
            "accessible": accessible,
            "has_parts": False,
            "source_sha256": None,
            "source_mtime": None,
            "applied": None,
            "active_take_id": None,
            "active_file": None,
            "takes": [],
            "versions": [],
            "status": "idle",
            "progress_text": "",
            "error": None if accessible else "无权访问该工单",
            "task_id": None,
            "session_id": preferred_sid,
            "session_busy": False,
        }
        if ntype == "smart_film":
            res["smart_film_readiness"] = _compute_smart_film_readiness(
                canvas_doc, node, actor, restricted,
                hydrated_map=ctx.get("hydrated_map"),
            )
        return res

    # 同一画布多个节点引用同一工单时复用读取结果
    cached = job_cache.get(job_id) if job_cache is not None else None
    if cached is None:
        with _actor_context(actor):
            geninfo = store.job_geninfo(d, job_id)
        recycled = read_json(d / ".vk" / "recycled.json")
        shot_takes, img_takes = ([], []) if recycled else store.job_vault_takes(d, job_id)
        mf = read_json(d / "manifest.json")
        mf = mf if isinstance(mf, dict) else None
        versions = _versions_for_job(d, job_id, mf)
        ledger_raw = (read_json(store._vk_dir(d, job_id) / "jobs" / "ledger.json") or {}).get("tasks") or {}
        has_parts = geninfo.get("has_parts") if isinstance(geninfo, dict) else store.has_vk_parts(d)
        cached = {
            "geninfo": geninfo,
            "shot_takes": shot_takes,
            "img_takes": img_takes,
            "mf": mf,
            "versions": versions,
            "ledger_raw": ledger_raw,
            "has_parts": bool(has_parts),
        }
        if job_cache is not None:
            job_cache[job_id] = cached

    geninfo = cached["geninfo"]
    shot_takes = cached["shot_takes"]
    img_takes = cached["img_takes"]
    versions = cached["versions"]
    ledger_raw = cached["ledger_raw"]

    is_image = ntype == "image"
    is_film = ntype in ("film", "imported_film", "smart_film")

    # 确定应用值（applied）与目标槽位（并对自动裁切过的参考图回映原图 sha256，保证脏态比对准确）
    sha_map = (canvas_doc.get("asset_source_sha") if isinstance(canvas_doc, dict) else None) or {}

    def _remap_ref(item: dict | None) -> dict | None:
        if not isinstance(item, dict):
            return item
        c = dict(item)
        fsha = c.get("sha256")
        if fsha and fsha in sha_map:
            c["file_sha256"] = fsha
            c["sha256"] = sha_map[fsha]
        return c

    applied = None
    eff_slot = slot_id
    gen_defaults = (geninfo or {}).get("gen") or {}
    if isinstance(geninfo, dict):
        if is_image:
            imgs = geninfo.get("images") or []
            im = next((x for x in imgs if x.get("name") == eff_slot), imgs[0] if imgs else None)
            if im:
                eff_slot = eff_slot or str(im.get("name") or "")
                applied = {
                    "prompt": str(im.get("prompt") or ""),
                    "full_prompt": str(im.get("prompt") or ""),
                    "model": im.get("model") or gen_defaults.get("image_model"),
                    "aspect": store._size_to_aspect(im.get("size")) or gen_defaults.get("aspect"),
                    "duration": None,
                    "ref_items": [_remap_ref(x) for x in (im.get("refs") or [])],
                    "first_frame": None,
                    "first_frame_mode": "auto",
                }
        else:
            shots = geninfo.get("shots") or []
            sh = next((x for x in shots if x.get("id") == eff_slot), None)
            if sh is None and not is_film and shots:
                sh = next((x for x in shots if x.get("kind") != "blank"), shots[0])
            if sh:
                eff_slot = eff_slot or str(sh.get("id") or "")
                ar_item = sh.get("audio_ref")
                ar_mapped = None
                if isinstance(ar_item, dict):
                    ar_mapped = dict(ar_item)
                    ar_file = str(ar_item.get("file") or "").strip()
                    if ar_file and not ar_file.startswith(("http://", "https://")):
                        try:
                            ar_p = common.ROOT / ar_file
                            ar_sha = store._file_sha256_cached(ar_p, allowed_roots=[d, common.UPLOADS_DIR])
                            if ar_sha:
                                ar_mapped["sha256"] = sha_map.get(ar_sha, ar_sha)
                        except Exception:  # noqa: BLE001
                            pass
                applied = {
                    "prompt": str(sh.get("prompt") or sh.get("action") or ""),
                    "full_prompt": str(sh.get("full_prompt") or sh.get("prompt") or sh.get("action") or ""),
                    "dialogue_text": str(sh.get("text") or ""),
                    "model": gen_defaults.get("video_model") or "h3",
                    "aspect": gen_defaults.get("aspect"),
                    "duration": sh.get("duration") if sh.get("duration") is not None else gen_defaults.get("duration_default"),
                    "ref_items": [_remap_ref(x) for x in (sh.get("ref_items") or [])],
                    "first_frame": _remap_ref(sh.get("first_frame")),
                    "first_frame_mode": sh.get("first_frame_mode") or "auto",
                    "audio_ref": ar_mapped,
                }

    # 收集候选 takes
    takes_out: list[dict[str, Any]] = []
    active_take_id: str | None = None
    active_file: str | None = None
    if is_image:
        slot_rec = next((s for s in img_takes if s.get("slot") == eff_slot), img_takes[0] if img_takes else None)
        if slot_rec:
            eff_slot = eff_slot or str(slot_rec.get("slot") or "")
            for t in slot_rec.get("takes") or []:
                norm = _normalize_take_entry(d, "image", slot_rec["slot"], t)
                takes_out.append(norm)
                if norm["active"]:
                    active_take_id = norm["tid"]
                    active_file = norm["file"]
        if not active_file and takes_out:
            active_take_id = takes_out[-1]["tid"]
            active_file = takes_out[-1]["file"]
        if not active_file and data.get("asset_file"):
            active_file = str(data.get("asset_file"))
    elif is_film and not slot_id:
        for slot_rec in shot_takes:
            for t in slot_rec.get("takes") or []:
                takes_out.append(_normalize_take_entry(d, "video", slot_rec["slot"], t))
        if versions:
            latest_v = max(versions, key=_version_sort_key)
            active_file = latest_v.get("file")
        if not active_file:
            act = next((t for t in takes_out if t.get("active") and t.get("file")), None)
            if act:
                active_take_id = act["tid"]
                active_file = act["file"]
    else:
        slot_rec = next((s for s in shot_takes if s.get("slot") == eff_slot), shot_takes[0] if shot_takes else None)
        if slot_rec:
            eff_slot = eff_slot or str(slot_rec.get("slot") or "")
            for t in slot_rec.get("takes") or []:
                norm = _normalize_take_entry(d, "video", slot_rec["slot"], t)
                takes_out.append(norm)
                if norm["active"]:
                    active_take_id = norm["tid"]
                    active_file = norm["file"]
        if not active_file and takes_out:
            active_take_id = takes_out[-1]["tid"]
            active_file = takes_out[-1]["file"]
        if not active_file and versions:
            latest_v = max(versions, key=_version_sort_key)
            active_file = latest_v.get("file")

    # 会话活跃态（只看 actor 本人会话，且复用 hydrate_canvas 预取快照）
    linked_sids = _linked_sessions_for_job(
        job_id, actor, restricted, preferred_sid=preferred_sid,
        sessions_snap=ctx.get("sessions_snap"),
    )
    hub_fn = _HOOKS.get("active_hub")
    caller_sid = CALLER_SESSION.get()
    busy_sid = next((sid for sid in linked_sids if sid != caller_sid and hub_fn and hub_fn(sid) is not None), None)
    owned_fn = _HOOKS.get("session_owned_by")
    valid_pref = preferred_sid if (preferred_sid and owned_fn and owned_fn(preferred_sid, actor)) else None
    session_id = valid_pref or (linked_sids[0] if linked_sids else None)
    session_busy = busy_sid is not None

    # 任务与台账状态（兼容 >1h 任务清理后靠 last_task_summary + ledger 恢复）
    last_task_id = str(data.get("last_task_id") or "").strip() or None
    task = _job_latest_task(job_id, last_task_id=last_task_id, tasks_by_job=ctx.get("tasks_by_job"))
    last_summary = data.get("last_task_summary") if isinstance(data.get("last_task_summary"), dict) else None

    status = "idle"
    progress_text = ""
    error: str | None = None
    task_id = task["id"] if task else last_task_id

    pending_op = data.get("pending_agent_op")
    if isinstance(pending_op, dict) and session_busy:
        status = "waiting_agent"
        progress_text = "等待对话完成并应用画布修改"
    elif task and task.get("status") in ("queued", "running"):
        status = str(task.get("status"))
        progress_text = str(task.get("stage") or ("排队中" if status == "queued" else "生成中"))
    elif task and task.get("status") == "failed":
        status = "failed"
        progress_text = str(task.get("stage") or "生成失败")
        error = str(task.get("error") or "")[:1000] or "生成失败"
    else:
        # 检查台账（跨重启 / 任务过期后依然可靠）
        slot_entries = [
            rec for rec in ledger_raw.values()
            if isinstance(rec, dict)
            and (not eff_slot or rec.get("slot") == eff_slot)
            and ((rec.get("kind") == "image") if is_image else (rec.get("kind") != "image"))
        ]
        if slot_entries:
            latest_rec = max(slot_entries, key=lambda x: int(x.get("attempt") or 0))
            lst = str(latest_rec.get("status") or "")
            if lst in ("queued", "blocked"):
                status = "queued"
                progress_text = "排队中"
            elif lst in ("submitted", "running", "generating", "fetched"):
                status = "running"
                progress_text = "生成中"
            elif lst in ("failed", "error") and not active_file:
                status = "failed"
                progress_text = "生成失败"
                error = str(latest_rec.get("error") or "")[:1000] or "生成失败"
            elif active_file:
                status = "done"
        elif active_file:
            status = "done"
        elif last_summary and last_summary.get("status") == "failed" and not active_file:
            status = "failed"
            progress_text = str(last_summary.get("stage") or "生成失败")
            error = str(last_summary.get("error") or "")[:1000] or None

    res: dict[str, Any] = {
        "job_id": job_id,
        "job_exists": True,
        "accessible": True,
        "has_parts": cached["has_parts"],
        "source_sha256": (geninfo or {}).get("source_sha256"),
        "source_mtime": (geninfo or {}).get("mtime"),
        "applied": applied,
        "active_take_id": active_take_id,
        "active_file": active_file,
        "takes": takes_out,
        "versions": versions,
        "status": status,
        "progress_text": progress_text,
        "error": error,
        "task_id": task_id,
        "session_id": session_id,
        "session_busy": session_busy,
    }
    if ntype == "smart_film":
        res["smart_film_readiness"] = _compute_smart_film_readiness(
            canvas_doc, node, actor, restricted,
            hydrated_map=ctx.get("hydrated_map"),
        )
    return res


def hydrate_canvas(doc: dict, actor: str, restricted: bool) -> dict[str, dict]:
    snap_fn = _HOOKS.get("sessions_snapshot")
    sessions_snap = snap_fn() if snap_fn else []
    allowed_jobs = (_actor_session_jobs(actor, sessions_snap=sessions_snap) | _actor_canvas_jobs(actor)) if restricted else None
    tasks_by_job: dict[str, list[dict]] = {}
    for t in tasks.list_tasks(limit=200):
        j = str((t.get("detail") or {}).get("job") or "").strip()
        if j:
            tasks_by_job.setdefault(j, []).append(t)
    ctx: dict[str, Any] = {
        "sessions_snap": sessions_snap,
        "allowed_jobs": allowed_jobs,
        "tasks_by_job": tasks_by_job,
    }
    cache: dict[str, dict] = {}
    out: dict[str, dict] = {}
    smart_nodes: list[dict] = []
    for node in doc.get("nodes") or []:
        nid = str(node.get("id") or "")
        if not nid:
            continue
        if node.get("type") == "smart_film":
            smart_nodes.append(node)
        else:
            out[nid] = hydrate_node(node, actor, restricted, canvas_doc=doc, job_cache=cache, hydrate_ctx=ctx)
    ctx["hydrated_map"] = out
    for node in smart_nodes:
        nid = str(node.get("id") or "")
        if nid:
            out[nid] = hydrate_node(node, actor, restricted, canvas_doc=doc, job_cache=cache, hydrate_ctx=ctx)
    return out


def _canvas_cover_file(doc: dict, actor: str, restricted: bool) -> str | None:
    nodes = doc.get("nodes") or []
    for n in nodes:
        data = n.get("data") or {}
        af = str(data.get("asset_file") or "").strip()
        if af:
            return af
    for n in nodes:
        data = n.get("data") or {}
        jid = str(data.get("job_id") or "").strip()
        if not jid or not _can_read_job(jid, actor, restricted, canvas_doc=doc):
            continue
        d = store.job_dir(jid)
        if not d.is_dir():
            continue
        mf = read_json(d / "manifest.json")
        if isinstance(mf, dict) and mf.get("master"):
            rel_m = store._rel_to_job(d, mf.get("master"))
            if rel_m:
                return rel_m
        slot = str(data.get("slot_id") or "").strip()
        if n.get("type") == "image":
            img = store._slot_image_take(d, jid, slot or "IMG1")
            if img:
                return img
        else:
            vid, _ = store._slot_take(d, jid, slot or "S01")
            if vid:
                return vid
    return None


# ── 画布 CRUD ──────────────────────────────────────────────────────────

def list_canvases(actor: str, restricted: bool) -> dict[str, Any]:
    root = _canvases_dir()
    if not root.is_dir():
        return {"items": []}
    items: list[dict[str, Any]] = []
    try:
        entries = list(os.scandir(root))
    except OSError:
        return {"items": []}
    for e in entries:
        if not e.is_dir(follow_symlinks=False) or not _CID_RE.fullmatch(e.name):
            continue
        doc = read_json(Path(e.path) / "canvas.json")
        if not isinstance(doc, dict):
            continue
        owner = str(doc.get("owner") or "").strip()
        if restricted and owner != actor:
            continue
        items.append({
            "id": str(doc.get("id") or e.name),
            "name": str(doc.get("name") or "未命名画布"),
            "owner": owner,
            "created_at": _to_unix_ts(doc.get("created_at")),
            "updated_at": _to_unix_ts(doc.get("updated_at")),
            "rev": int(doc.get("rev") or 1),
            "node_count": len(doc.get("nodes") or []),
            "cover_file": _canvas_cover_file(doc, actor, restricted),
        })
    items.sort(key=lambda x: (float(x.get("updated_at") or 0.0), x.get("id") or ""), reverse=True)
    return {"items": items}


def create_canvas(actor: str, body: dict | None = None) -> dict[str, Any]:
    """新建空白画布：仅落 canvas.json（rev=1），不建会话、不调 LLM、不建空工单。"""
    body = body or {}
    raw_name = str(body.get("name") or "").strip()
    name = (raw_name[:80] if raw_name else "未命名画布")
    while True:
        cid = f"cv-{time.strftime('%y%m%d-%H%M')}-{secrets.token_hex(4)}"
        if not (_canvases_dir() / cid).exists():
            break
    ts = now_ts()
    doc = {
        "id": cid,
        "name": name,
        "owner": actor,
        "rev": 1,
        "created_at": ts,
        "updated_at": ts,
        "viewport": {"x": 0.0, "y": 0.0, "zoom": 1.0},
        "nodes": [],
        "edges": [],
        "jobs": {},
        "receipts": {},
    }
    with _canvas_lock(cid, create_dir=True):
        _write_canvas_doc(cid, doc)
    return _public_canvas(doc, {})


def get_canvas(cid: str, actor: str, restricted: bool) -> dict[str, Any]:
    doc = _read_canvas_doc(cid)
    _check_canvas_access(doc, actor, restricted)
    hydrated = hydrate_canvas(doc, actor, restricted)
    return _public_canvas(doc, hydrated)


def get_canvas_status(cid: str, actor: str, restricted: bool) -> dict[str, Any]:
    doc = _read_canvas_doc(cid)
    _check_canvas_access(doc, actor, restricted)
    hydrated = hydrate_canvas(doc, actor, restricted)
    return {
        "rev": int(doc.get("rev") or 1),
        "updated_at": _to_unix_ts(doc.get("updated_at")),
        "hydrated": hydrated,
    }


def canvas_rev(cid: str, actor: str, restricted: bool) -> dict[str, Any]:
    """轻量 rev 读取（仅读 canvas.json，不做水合），供前端回退对账使用。"""
    doc = _read_canvas_doc(cid)
    _check_canvas_access(doc, actor, restricted)
    return {
        "rev": int(doc.get("rev") or 1),
        "updated_at": _to_unix_ts(doc.get("updated_at")),
    }


_MAX_CANVAS_SESSIONS = 200


def bind_session(cid: str, sid: str, actor: str, restricted: bool) -> dict[str, Any]:
    """登记/刷新画布绑定会话（唯一、最新在尾、上限 200 且绝不淘汰活跃会话，不递增 rev）。"""
    cid = _valid_cid(cid)
    sid_s = str(sid or "").strip()
    if not sid_s or not common.SID_RE.fullmatch(sid_s):
        raise CanvasError(400, "会话编号无效")
    hub_fn = _HOOKS.get("active_hub")
    with _canvas_lock(cid):
        doc = _read_canvas_doc(cid)
        _check_canvas_access(doc, actor, restricted)
        sids = [
            str(x).strip()
            for x in (doc.get("session_ids") or [])
            if isinstance(x, str) and str(x).strip()
        ]
        sids = [x for x in sids if x != sid_s]
        sids.append(sid_s)
        if len(sids) > _MAX_CANVAS_SESSIONS:
            # 先淘汰已删除的无效目录，再从最旧的非活跃会话起裁剪，始终保留活跃会话与当前 sid_s
            live_set = {x for x in sids if x == sid_s or (hub_fn and hub_fn(x) is not None)}
            existing = [x for x in sids if x in live_set or (session_dir(x) is not None)]
            if len(existing) <= _MAX_CANVAS_SESSIONS:
                sids = existing
            else:
                overflow = len(existing) - _MAX_CANVAS_SESSIONS
                kept: list[str] = []
                for x in existing:
                    if overflow > 0 and x not in live_set:
                        overflow -= 1
                        continue
                    kept.append(x)
                sids = kept
        doc["session_ids"] = sids
        doc["last_session_id"] = sid_s
        _write_canvas_doc(cid, doc)
    return {
        "ok": True,
        "cid": cid,
        "last_session_id": sid_s,
        "session_ids": sids,
    }


def list_canvas_sessions(cid: str, actor: str, restricted: bool) -> dict[str, Any]:
    """列出与该画布双向绑定的前台会话（受限成员仅见本人会话，按 updated 倒序）。"""
    doc = _read_canvas_doc(cid)
    _check_canvas_access(doc, actor, restricted)
    raw_sids = [
        str(x).strip()
        for x in (doc.get("session_ids") or [])
        if isinstance(x, str) and str(x).strip()
    ]
    owned_fn = _HOOKS.get("session_owned_by")
    hub_fn = _HOOKS.get("active_hub")
    meta_fn = _HOOKS.get("session_meta")
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for sid in raw_sids:
        if sid in seen or not common.SID_RE.fullmatch(sid):
            continue
        seen.add(sid)
        sd = session_dir(sid)
        if sd is None or not sd.is_dir():
            continue
        if common.session_group_of(sd) != "front":
            continue
        if restricted and not (owned_fn and owned_fn(sid, actor)):
            continue
        raw_meta = read_json(sd / "meta.json")
        if not isinstance(raw_meta, dict):
            continue
        # 双向绑定核验：必须反向指向本画布且未绑定节点工单
        if str(raw_meta.get("canvas_id") or "").strip() != cid or str(raw_meta.get("job") or "").strip():
            continue
        m = meta_fn(sid) if meta_fn else raw_meta
        if not isinstance(m, dict):
            m = raw_meta
        items.append({
            "id": sid,
            "title": str(m.get("title") or "新对话"),
            "updated": str(m.get("updated") or m.get("created") or ""),
            "live": bool(hub_fn and hub_fn(sid) is not None),
            "user": str(m.get("user") or ""),
            "messages": int(m.get("messages") or 0),
        })
    items.sort(key=lambda x: (x.get("updated") or "", x["id"]), reverse=True)
    valid_ids = {x["id"] for x in items}
    last_sid = str(doc.get("last_session_id") or "").strip() or None
    if last_sid not in valid_ids:
        last_sid = items[0]["id"] if items else None
    return {
        "last_session_id": last_sid,
        "items": items,
    }


def save_canvas(cid: str, actor: str, restricted: bool, body: dict | None = None) -> dict[str, Any]:
    body = body or {}
    force = bool(body.get("force", False))
    has_graph_fields = (
        ("nodes" in body and body["nodes"] is not None)
        or ("edges" in body and body["edges"] is not None)
        or ("name" in body and body["name"] is not None)
    )
    is_viewport_only = (not has_graph_fields) and ("viewport" in body and body["viewport"] is not None)

    base_rev = body.get("base_rev")
    if base_rev is not None and not force:
        try:
            base_rev = int(base_rev)
        except (TypeError, ValueError):
            raise CanvasError(400, "base_rev 必须是整数")

    with _canvas_lock(cid):
        doc = _read_canvas_doc(cid)
        _check_canvas_access(doc, actor, restricted)
        cur_rev = int(doc.get("rev") or 1)

        if is_viewport_only:
            # 仅视口保存：只写 viewport 与 updated_at，绝不递增 rev（防止旧视口推高 rev 导致下一次 PUT 静默删掉协作节点）
            doc["viewport"] = _sanitize_viewport(body["viewport"])
            doc["updated_at"] = now_ts()
            _write_canvas_doc(cid, doc)
            return {"ok": True, "rev": cur_rev, "updated_at": doc["updated_at"]}

        if not force and base_rev is not None and base_rev != cur_rev:
            hydrated = hydrate_canvas(doc, actor, restricted)
            raise CanvasError(409, {
                "detail": "画布已在其他窗口更新，已保留你的本地草稿",
                "current_rev": cur_rev,
                "canvas": _public_canvas(doc, hydrated),
            })

        new_name = str(body["name"]).strip()[:80] if "name" in body and body["name"] is not None else doc.get("name")
        if not new_name:
            new_name = "未命名画布"
        new_viewport = _sanitize_viewport(body["viewport"]) if "viewport" in body and body["viewport"] is not None else _sanitize_viewport(doc.get("viewport"))
        raw_nodes = _sanitize_nodes(body["nodes"]) if "nodes" in body and body["nodes"] is not None else list(doc.get("nodes") or [])
        new_nodes = _merge_server_owned_keys(doc, raw_nodes, actor, restricted)
        valid_ids = {n["id"] for n in new_nodes}
        node_types = {n["id"]: str(n.get("type") or "video") for n in new_nodes}
        if "edges" in body and body["edges"] is not None:
            new_edges = _sanitize_edges(body["edges"], valid_node_ids=valid_ids, node_types=node_types)
        else:
            # 即使未传 edges，也按最新节点类型矩阵过滤失效连线
            kept_raw = [
                e for e in (doc.get("edges") or [])
                if e.get("source") in valid_ids and e.get("target") in valid_ids
                and _edge_types_allowed(
                    node_types.get(str(e.get("source") or ""), ""),
                    node_types.get(str(e.get("target") or ""), ""),
                    str(e.get("targetHandle") or "ref"),
                )
            ]
            new_edges = _sanitize_edges(kept_raw, valid_node_ids=valid_ids, node_types=node_types)

        doc["name"] = new_name
        doc["viewport"] = new_viewport
        doc["nodes"] = new_nodes
        doc["edges"] = new_edges
        doc["rev"] = cur_rev + 1
        doc["updated_at"] = now_ts()
        _write_canvas_doc(cid, doc)
        return {"ok": True, "rev": doc["rev"], "updated_at": doc["updated_at"]}


def delete_canvas(cid: str, actor: str, restricted: bool) -> dict[str, Any]:
    with _canvas_lock(cid) as d:
        doc = _read_canvas_doc(cid)
        _check_canvas_access(doc, actor, restricted)
        trash = _canvas_trash_dir()
        trash.mkdir(parents=True, exist_ok=True)
        dest = trash / f"{cid}.{int(now_ts())}"
        if dest.exists():
            dest = trash / f"{cid}.{int(now_ts())}.{secrets.token_hex(3)}"
        shutil.move(str(d), str(dest))
    return {"ok": True}


# ── 上传图片（魔数嗅探 + EXIF 转正 + PNG 归一化）─────────────────────────

def _sniff_image_magic(data: bytes) -> str | None:
    if len(data) < 12:
        return None
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def save_uploaded_image(cid: str, actor: str, restricted: bool, raw_bytes: bytes) -> dict[str, Any]:
    doc = _read_canvas_doc(cid)
    _check_canvas_access(doc, actor, restricted)
    if not raw_bytes:
        raise CanvasError(400, "上传文件为空")
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise CanvasError(413, "图片大小不能超过 25MB")
    if not _sniff_image_magic(raw_bytes):
        raise CanvasError(400, "仅支持 PNG、JPG、WEBP 格式图片")
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.load()
            # 烘焙 EXIF 方向，防止竖拍手机图在生成后端变成横屏破坏画幅一致
            img = ImageOps.exif_transpose(img)
            w, h = img.size
            if w <= 0 or h <= 0:
                raise CanvasError(400, "图片尺寸无效")
            has_alpha = img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)
            out_img = img.convert("RGBA" if has_alpha else "RGB")
            buf = io.BytesIO()
            out_img.save(buf, format="PNG")
            png_bytes = buf.getvalue()
    except CanvasError:
        raise
    except Image.DecompressionBombError:
        raise CanvasError(400, "图片像素过大，请压缩后再上传")
    except Exception:  # noqa: BLE001
        raise CanvasError(400, "无法解码图片文件，请确认为完整的 PNG/JPG/WEBP 图片")

    sha = hashlib.sha256(png_bytes).hexdigest()
    dst = _canvas_uploads_dir(cid) / f"{sha[:12]}.png"
    existed = dst.exists()
    _write_bytes_atomic(dst, png_bytes, mode=0o644)
    return {
        "ok": True,
        "file": rel(dst),
        "width": int(w),
        "height": int(h),
        "aspect": closest_aspect(w, h),
        "sha256": sha,
        "existed": existed,
    }


# ── 资产库桥接（人设 / BGM / 商品 / 音色）──────────────────────────────────

def _split_tags(raw: Any) -> list[str]:
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    s = str(raw or "").strip()
    if not s:
        return []
    if s.startswith("["):
        try:
            arr = json.loads(s)
            if isinstance(arr, list):
                return [str(x).strip() for x in arr if str(x).strip()]
        except Exception:  # noqa: BLE001
            pass
    return [p.strip() for p in re.split(r"[,，、;/|\s]+", s) if p.strip()]


def _open_library_db_ro() -> sqlite3.Connection | None:
    db_path = common.ROOT / "data" / "library.db"
    if not db_path.is_file():
        return None
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=3.0)
        conn.row_factory = sqlite3.Row
        return conn
    except sqlite3.Error:
        return None


def _bgm_url_cols(cols: set[str]) -> list[str]:
    return [c for c in ("source_url", "file_path", "remote_url") if c in cols]


def _open_bgm_db_ro() -> sqlite3.Connection | None:
    try:
        with store._vk_lock:
            from videokit.lookup import connect_bgm
            return connect_bgm(common.ROOT)
    except (OSError, sqlite3.Error):
        return None


def _bgm_row_url(row: sqlite3.Row, url_cols: list[str]) -> str | None:
    for col in url_cols:
        val = str(row[col] or "").strip()
        if val.startswith(("http://", "https://")):
            return val
    return None


def _lookup_bgm_record(bgm_id: str) -> dict[str, Any] | None:
    bid = str(bgm_id or "").strip()
    if not bid:
        return None
    conn = _open_bgm_db_ro()
    if conn is None:
        return None
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(bgm_files)")}
        if "bgm_id" not in cols:
            return None
        url_cols = _bgm_url_cols(cols)
        sel_cols = ["bgm_id", "name", "mood", "artist", "duration", "tags", *url_cols]
        sel_cols = [c for c in sel_cols if c in cols]
        row = conn.execute(
            f"SELECT {', '.join(sel_cols)} FROM bgm_files WHERE bgm_id = ? LIMIT 1",
            (bid,),
        ).fetchone()
        if row is None:
            return None
        keys = set(row.keys())
        dur = row["duration"] if "duration" in keys else None
        audio_file: str | None = None
        if "file_path" in keys:
            fp_raw = str(row["file_path"] or "").strip()
            if fp_raw and not fp_raw.startswith(("http://", "https://")):
                try:
                    p_local = _verified_media_path(fp_raw)
                    if p_local.resolve().is_relative_to((common.ROOT / "assets").resolve()):
                        audio_file = rel(p_local)
                except (CanvasError, OSError):
                    audio_file = None
        return {
            "id": str(row["bgm_id"] or ""),
            "name": str((row["name"] if "name" in keys else "") or row["bgm_id"] or ""),
            "mood": str(row["mood"] or "") if "mood" in keys else "",
            "artist": str(row["artist"] or "") if "artist" in keys else "",
            "duration": round(float(dur), 2) if dur is not None else None,
            "remote_url": _bgm_row_url(row, url_cols),
            "audio_file": audio_file,
            "tags": _split_tags(row["tags"]) if "tags" in keys else [],
        }
    except (sqlite3.Error, KeyError, TypeError, ValueError):
        return None
    finally:
        conn.close()


def _bgm_id_exists(bgm_id: str) -> bool:
    return _lookup_bgm_record(bgm_id) is not None


def _bgm_url_registered(url: str) -> bool:
    u = str(url or "").strip()
    if not u:
        return False
    conn = _open_bgm_db_ro()
    if conn is None:
        return False
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(bgm_files)")}
        url_cols = _bgm_url_cols(cols)
        if not url_cols:
            return False
        where = " OR ".join(f"{c} = ?" for c in url_cols)
        row = conn.execute(
            f"SELECT 1 FROM bgm_files WHERE {where} LIMIT 1",
            tuple(u for _ in url_cols),
        ).fetchone()
        return row is not None
    except sqlite3.Error:
        return False
    finally:
        conn.close()


def _scan_local_personas(q: str, limit: int) -> list[dict[str, Any]]:
    root = common.ROOT / "data" / "personas_v2"
    if not root.is_dir():
        return []
    ql = str(q or "").strip().lower()
    items: list[dict[str, Any]] = []
    try:
        entries = sorted(os.scandir(root), key=lambda e: e.name)
    except OSError:
        return []
    for ent in entries:
        if not ent.is_dir(follow_symlinks=False) or ent.name.startswith("."):
            continue
        pdir = Path(ent.path)
        pid = ent.name
        meta = (
            read_json(pdir / "meta.json")
            or read_json(pdir / "profile.json")
            or read_json(pdir / "persona.json")
            or {}
        )
        if not isinstance(meta, dict):
            meta = {}
        front_file: str | None = None
        half_file: str | None = None
        has_voice = False
        try:
            files = sorted(os.scandir(pdir), key=lambda f: f.name)
        except OSError:
            files = []
        img_cands: list[str] = []
        for fe in files:
            if not fe.is_file(follow_symlinks=False):
                continue
            fname = fe.name.lower()
            ext = Path(fname).suffix
            if ext == ".wav" or fname.startswith("voice"):
                has_voice = True
                continue
            if ext not in (".png", ".jpg", ".jpeg", ".webp"):
                continue
            rpath = rel(Path(fe.path))
            img_cands.append(rpath)
            if not half_file and any(k in fname for k in ("full_scene", "half", "scene")):
                half_file = rpath
            elif not front_file and any(k in fname for k in ("ref_sheet", "front", "portrait", "full")):
                front_file = rpath
        if not front_file and img_cands:
            front_file = img_cands[0]
        if not half_file and len(img_cands) > 1:
            half_file = next((x for x in img_cands if x != front_file), None)
        name = str(meta.get("name") or meta.get("title") or meta.get("label") or pid).strip()
        gender = str(meta.get("gender") or meta.get("sex") or "").strip()
        age = str(meta.get("age") or meta.get("age_group") or "").strip()
        role = str(meta.get("role") or meta.get("occupation") or meta.get("archetype") or "").strip()
        tags = _split_tags(meta.get("tags") or meta.get("style_tags"))
        if not has_voice:
            has_voice = bool(meta.get("voice_url") or meta.get("voice_file") or meta.get("has_voice"))
        hay = " ".join([pid, name, gender, age, role, *tags, str(meta.get("description") or "")]).lower()
        if ql and ql not in hay:
            continue
        items.append({
            "id": pid,
            "name": name,
            "gender": gender,
            "age": age,
            "role": role,
            "tags": tags,
            "front_file": front_file,
            "half_file": half_file,
            "has_voice": has_voice,
        })
        if len(items) >= limit:
            break
    return items


def _query_personas_library(q: str, limit: int) -> list[dict[str, Any]]:
    ql = str(q or "").strip()
    try:
        from . import personas as persona_api
        lib = persona_api.library()
        docs = lib.search(terms=ql.split(), limit=limit) if hasattr(lib, "search") else []
        out: list[dict[str, Any]] = []
        for d in docs or []:
            if not isinstance(d, dict):
                continue
            pid = str(d.get("id") or "").strip()
            if not pid:
                continue
            pdir = common.ROOT / "data" / "personas_v2" / pid
            front_file: str | None = None
            half_file: str | None = None
            has_voice = bool(d.get("reference_voice") or d.get("voice_url") or (d.get("media") or {}).get("voice"))
            if pdir.is_dir() and not pdir.is_symlink():
                for fe in sorted(pdir.iterdir()):
                    if fe.is_symlink() or not fe.is_file():
                        continue
                    ext = fe.suffix.lower()
                    if ext == ".wav":
                        has_voice = True
                    elif ext in (".png", ".jpg", ".jpeg", ".webp"):
                        rp = rel(fe)
                        fl = fe.name.lower()
                        if not front_file and ("ref_sheet" in fl or "front" in fl):
                            front_file = rp
                        elif not half_file and ("full_scene" in fl or "half" in fl):
                            half_file = rp
                        elif not front_file:
                            front_file = rp
                        elif not half_file:
                            half_file = rp
            attrs = d.get("attrs") if isinstance(d.get("attrs"), dict) else {}
            out.append({
                "id": pid,
                "name": str(d.get("name") or d.get("label") or pid).strip(),
                "gender": str(d.get("gender") or attrs.get("gender") or "").strip(),
                "age": str(d.get("age") or d.get("age_band") or attrs.get("age") or "").strip(),
                "role": str(d.get("occupation") or d.get("role") or attrs.get("occupation") or "").strip(),
                "tags": _split_tags(d.get("tags") or attrs.get("tags")),
                "front_file": front_file,
                "half_file": half_file,
                "has_voice": has_voice,
            })
            if len(out) >= limit:
                break
        if out:
            return out
    except Exception:  # noqa: BLE001
        pass
    return _scan_local_personas(ql, limit)


def _query_bgm_library(q: str, limit: int) -> list[dict[str, Any]]:
    ql = str(q or "").strip()
    conn = _open_bgm_db_ro()
    if conn is None:
        return []
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(bgm_files)")}
        if "bgm_id" not in cols:
            return []
        url_cols = _bgm_url_cols(cols)
        sel_cols = [c for c in ("bgm_id", "name", "mood", "artist", "duration", "tags", *url_cols) if c in cols]
        sel_sql = ", ".join(sel_cols)
        if ql:
            like = f"%{ql}%"
            search_cols = [c for c in ("bgm_id", "name", "mood", "tags", "artist", "description") if c in cols]
            where = " OR ".join(f"{c} LIKE ?" for c in search_cols)
            params: list[Any] = [like for _ in search_cols]
            params.append(limit)
            rows = conn.execute(
                f"SELECT {sel_sql} FROM bgm_files WHERE {where} ORDER BY bgm_id LIMIT ?",
                params,
            ).fetchall()
        else:
            rows = conn.execute(
                f"SELECT {sel_sql} FROM bgm_files ORDER BY bgm_id LIMIT ?",
                (limit,),
            ).fetchall()
        items: list[dict[str, Any]] = []
        for r in rows:
            rkeys = set(r.keys())
            dur = r["duration"] if "duration" in rkeys else None
            try:
                dur_f = round(float(dur), 2) if dur is not None and math.isfinite(float(dur)) else None
            except (TypeError, ValueError):
                dur_f = None
            items.append({
                "id": str(r["bgm_id"] or ""),
                "name": str((r["name"] if "name" in rkeys else "") or r["bgm_id"] or ""),
                "mood": str(r["mood"] or "") if "mood" in rkeys else "",
                "artist": str(r["artist"] or "") if "artist" in rkeys else "",
                "duration": dur_f,
                "remote_url": _bgm_row_url(r, url_cols),
                "tags": _split_tags(r["tags"]) if "tags" in rkeys else [],
            })
        return items
    except sqlite3.Error:
        return []
    finally:
        conn.close()


def _query_prod_library(q: str, limit: int) -> list[dict[str, Any]]:
    ql = str(q or "").strip().lower()
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    conn = _open_library_db_ro()
    if conn is not None:
        try:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(product_cache)")}
            if cols:
                rows = conn.execute(
                    "SELECT catalog_id, product_outer_id, marketing_asset_id, product_name, "
                    "primary_image, ams_first_category_name_v2, ams_second_category_name_v2 "
                    "FROM product_cache ORDER BY updated_at DESC LIMIT ?",
                    (max(limit * 4, 100),),
                ).fetchall()
                for r in rows:
                    pid = str(r["marketing_asset_id"] or r["product_outer_id"] or "").strip()
                    if not pid or pid in seen:
                        continue
                    name = str(r["product_name"] or pid).strip()
                    cat = " / ".join(
                        p for p in (str(r["ams_first_category_name_v2"] or "").strip(),
                                    str(r["ams_second_category_name_v2"] or "").strip()) if p
                    )
                    if ql and ql not in f"{pid} {name} {cat}".lower():
                        continue
                    cover = str(r["primary_image"] or "").strip() or None
                    if cover:
                        try:
                            _verified_media_path(cover)
                        except CanvasError:
                            cover = None
                    seen.add(pid)
                    items.append({
                        "id": pid,
                        "name": name,
                        "cover_file": cover,
                        "category": cat,
                    })
                    if len(items) >= limit:
                        return items
        except sqlite3.Error:
            pass
        finally:
            conn.close()

    asset_root = common.ROOT / "assets" / "products"
    if asset_root.is_dir():
        try:
            entries = sorted(os.scandir(asset_root), key=lambda e: e.name)
        except OSError:
            entries = []
        for ent in entries:
            if len(items) >= limit:
                break
            if ent.name.startswith(".") or not ent.is_dir(follow_symlinks=False):
                continue
            pid = ent.name
            if pid in seen:
                continue
            if ql and ql not in pid.lower():
                continue
            pdir = Path(ent.path)
            cover: str | None = None
            try:
                for fe in sorted(os.scandir(pdir), key=lambda f: f.name):
                    if fe.is_file(follow_symlinks=False) and Path(fe.name).suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                        cover = rel(Path(fe.path))
                        break
            except OSError:
                pass
            seen.add(pid)
            items.append({
                "id": pid,
                "name": pid,
                "cover_file": cover,
                "category": "本地商品资产",
            })
    return items[:limit]


def _query_voice_library(q: str, limit: int) -> list[dict[str, Any]]:
    ql = str(q or "").strip().lower()
    items: list[dict[str, Any]] = []
    for v in _CURATED_VOICES:
        hay = " ".join([v["id"], v["engine"], v["name"], v["gender"], v["style"], *v["tags"]]).lower()
        if ql and ql not in hay:
            continue
        items.append(dict(v))
        if len(items) >= limit:
            break
    return items


def query_canvas_library(kind: str, *, q: str = "", limit: int = 24) -> dict[str, Any]:
    k = str(kind or "persona").strip().lower()
    try:
        lim = max(1, min(100, int(limit or 24)))
    except (TypeError, ValueError):
        lim = 24
    if k == "persona":
        return {"kind": k, "items": _query_personas_library(q, lim)}
    if k == "bgm":
        return {"kind": k, "items": _query_bgm_library(q, lim)}
    if k == "prod":
        return {"kind": k, "items": _query_prod_library(q, lim)}
    if k == "voice":
        return {"kind": k, "items": _query_voice_library(q, lim)}
    raise CanvasError(400, f"不支持的资产库类型：{k}（可选 persona / bgm / prod / voice）")


# ── 上传音频与安全远程音频缓存 ────────────────────────────────────────────

def _try_store_remote_audio(raw_bytes: bytes, ext: str, *, actor: str = "") -> str | None:
    """Keep local media on disk; no remote upload is performed."""
    return None


def _validate_and_store_audio_bytes(cid: str, raw_bytes: bytes, *, filename: str = "",
                                    prefix: str = "audio") -> tuple[Path, float, str, str]:
    """校验音频字节（ffprobe 音轨与 0.2..600s 时长）并原子落盘至 uploads/canvas-<cid>/。"""
    if not raw_bytes:
        raise CanvasError(400, "音频文件为空")
    if len(raw_bytes) > MAX_AUDIO_UPLOAD_BYTES:
        raise CanvasError(413, "音频大小不能超过 40MB")

    raw_ext = Path(str(filename or "")).suffix.lower()
    probe_ext = raw_ext if raw_ext in _AUDIO_ALLOWED_EXTS else ".bin"

    up_dir = _canvas_uploads_dir(cid)
    up_dir.mkdir(parents=True, exist_ok=True)
    tmp_path = up_dir / f".audio.{os.getpid()}.{secrets.token_hex(6)}{probe_ext}"
    try:
        _write_bytes_atomic(tmp_path, raw_bytes, mode=0o600)
        info = _probe_audio_meta(tmp_path)
    finally:
        tmp_path.unlink(missing_ok=True)

    if not info.get("has_audio"):
        raise CanvasError(400, "文件不含有效音频流，请上传完整的 MP3 / WAV / M4A / OGG / FLAC / AAC 音频")
    dur = info.get("duration")
    if dur is None or not math.isfinite(float(dur)):
        raise CanvasError(422, "无法读取音频时长，请确认音频文件未损坏")
    dur_f = float(dur)
    if dur_f < 0.2 or dur_f > 600.0:
        raise CanvasError(422, f"音频时长（{dur_f:.1f}s）超出允许范围（0.2s 至 600s）")

    codec = str(info.get("codec") or "").lower()
    if raw_ext in _AUDIO_ALLOWED_EXTS:
        ext = raw_ext
    elif "mp3" in codec:
        ext = ".mp3"
    elif "pcm" in codec or "wav" in codec:
        ext = ".wav"
    elif "aac" in codec:
        ext = ".m4a"
    elif "opus" in codec or "vorbis" in codec:
        ext = ".ogg"
    elif "flac" in codec:
        ext = ".flac"
    else:
        ext = ".mp3"

    sha = hashlib.sha256(raw_bytes).hexdigest()
    dst = up_dir / f"{prefix}_{sha[:12]}{ext}"
    _write_bytes_atomic(dst, raw_bytes, mode=0o644)
    return dst, round(dur_f, 3), sha, ext


def save_uploaded_audio(cid: str, actor: str, restricted: bool, raw_bytes: bytes,
                        filename: str = "") -> dict[str, Any]:
    doc = _read_canvas_doc(cid)
    _check_canvas_access(doc, actor, restricted)
    up_dir = _canvas_uploads_dir(cid)
    sha_pre = hashlib.sha256(raw_bytes).hexdigest()[:12] if raw_bytes else ""
    existed_before = bool(sha_pre and up_dir.is_dir() and any(up_dir.glob(f"audio_{sha_pre}.*")))
    dst, dur, sha, ext = _validate_and_store_audio_bytes(cid, raw_bytes, filename=filename, prefix="audio")
    remote_url = _try_store_remote_audio(raw_bytes, ext, actor=actor)
    return {
        "ok": True,
        "file": rel(dst),
        "remote_url": remote_url,
        "duration": dur,
        "sha256": sha,
        "existed": existed_before,
    }


def _is_global_ip_addr(addr: str) -> bool:
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return bool(ip.is_global)


def _pinned_public_target(url: str) -> tuple[str, str, str]:
    """校验公网 URL 并解析固定连接 IP（防 DNS 重绑定、IPv4-mapped IPv6 与凭据/控制字符注入）。"""
    from urllib.parse import urlunsplit
    u = str(url or "").strip()
    if any(ord(c) < 32 or ord(c) == 127 for c in u):
        raise CanvasError(403, "远程音频地址包含非法控制字符")
    try:
        parsed = urlsplit(u)
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError:
        raise CanvasError(403, "远程音频地址格式无效，已拒绝拉取")
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        raise CanvasError(403, "远程音频地址无效，已拒绝拉取")
    try:
        hostname = parsed.hostname.encode("idna").decode("ascii").lower()
    except UnicodeError:
        raise CanvasError(403, "远程音频主机名无效")
    if hostname in ("localhost", "localhost.localdomain") or hostname.endswith(".local"):
        raise CanvasError(403, "远程音频地址不在允许范围内，已拒绝拉取")
    try:
        addresses = {row[4][0] for row in socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)}
    except OSError:
        raise CanvasError(403, "无法解析远程音频主机地址")
    if not addresses or any(not _is_global_ip_addr(ip) for ip in addresses):
        raise CanvasError(403, "远程音频地址指向受保护网络，已拒绝拉取")
    address = sorted(addresses, key=lambda ip: (":" in ip, ip))[0]
    host_ip = f"[{address}]" if ":" in address else address
    pinned = urlunsplit((parsed.scheme, f"{host_ip}:{port}", parsed.path or "/", parsed.query, ""))
    return pinned, hostname, parsed.netloc


def _url_known_in_audio_slots(url: str, doc: dict | None) -> bool:
    """只信任服务端写入的 .vk/audio_slot.json 与服务端展开工单登记的 trusted_audio_urls（绝不信任客户端可写的 node.data['remote_url']）。"""
    if not isinstance(doc, dict):
        return False
    if url in {str(x).strip() for x in (doc.get("trusted_audio_urls") or []) if str(x).strip()}:
        return True
    for jid, meta in (doc.get("jobs") or {}).items():
        if not isinstance(meta, dict) or meta.get("tier") != "audio":
            continue
        if not _is_valid_job_id(str(jid)):
            continue
        d = store.job_dir(str(jid))
        if not d.is_dir():
            continue
        for t in (_read_audio_slot(d).get("takes") or []):
            if str(t.get("remote_url") or "").strip() == url:
                return True
    return False


def _configured_media_hosts() -> set[str]:
    hosts = {
        h.strip().lower()
        for h in str(os.environ.get("STUDIO_MEDIA_HOSTS") or "").split(",")
        if h.strip()
    }
    raw_urls = [
        os.environ.get("STUDIO_MEDIA_URL") or "",
    ]
    for raw in raw_urls:
        raw_s = str(raw).strip()
        if raw_s:
            try:
                h = (urlsplit(raw_s).hostname or "").lower()
                if h:
                    hosts.add(h)
            except ValueError:
                pass
    return hosts


def _is_safe_remote_audio_url(url: str, doc: dict | None = None, *, trusted_internal: bool = False) -> bool:
    u = str(url or "").strip()
    try:
        parsed = urlsplit(u)
        _ = parsed.port
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        return False
    host = parsed.hostname.lower()
    if trusted_internal:
        return True
    if _bgm_url_registered(u) or _url_known_in_audio_slots(u, doc):
        return True
    if host in _configured_media_hosts() or host.endswith(".myqcloud.com"):
        return True
    return False


def _download_remote_audio_bytes(url: str, *, doc: dict | None = None,
                                 trusted_internal: bool = False,
                                 total_timeout_s: float = 60.0) -> tuple[bytes, str]:
    if not _is_safe_remote_audio_url(url, doc=doc, trusted_internal=trusted_internal):
        raise CanvasError(403, "远程音频地址不在允许范围内，已拒绝拉取")
    pinned, hostname, host_header = _pinned_public_target(url)
    if str(VIDEOKIT_DIR) not in sys.path:
        sys.path.insert(0, str(VIDEOKIT_DIR))
    import requests
    from videokit.public_http import _TLSHost

    deadline = time.monotonic() + total_timeout_s
    session = requests.Session()
    session.trust_env = False
    session.verify = os.environ.get("REQUESTS_CA_BUNDLE") or os.environ.get("CURL_CA_BUNDLE") or True
    if pinned.startswith("https://"):
        session.mount("https://", _TLSHost(hostname))
    try:
        with session.get(
            pinned,
            headers={"Host": host_header},
            stream=True,
            timeout=(10, 30),
            allow_redirects=False,
        ) as resp:
            if resp.status_code in (301, 302, 303, 307, 308):
                raise CanvasError(403, "远程音频地址不允许重定向")
            resp.raise_for_status()
            cl_raw = resp.headers.get("Content-Length")
            if cl_raw is not None:
                try:
                    if int(cl_raw) > MAX_AUDIO_UPLOAD_BYTES:
                        raise CanvasError(413, "远程音频超过 40MB 上限")
                except ValueError:
                    pass
            buf = bytearray()
            for chunk in resp.iter_content(256 * 1024):
                if time.monotonic() > deadline:
                    raise CanvasError(504, "拉取远程音频超时")
                if not chunk:
                    continue
                buf.extend(chunk)
                if len(buf) > MAX_AUDIO_UPLOAD_BYTES:
                    raise CanvasError(413, "远程音频超过 40MB 上限")
    except CanvasError:
        raise
    except Exception as e:  # noqa: BLE001
        raise CanvasError(502, f"拉取远程音频失败：{e}")
    finally:
        session.close()
    path_name = Path(urlsplit(url).path).name or "audio.mp3"
    return bytes(buf), path_name


def cache_remote_audio(cid: str, actor: str, restricted: bool, body: dict | None = None) -> dict[str, Any]:
    body = body or {}
    doc = _read_canvas_doc(cid)
    _check_canvas_access(doc, actor, restricted)
    bgm_id = str(body.get("bgm_id") or "").strip()
    url = str(body.get("url") or "").strip()
    trusted = False
    pname = _provider_name()
    if bgm_id and not url:
        rec = _lookup_bgm_record(bgm_id)
        if rec and rec.get("remote_url"):
            url = str(rec["remote_url"])
            trusted = True
        else:
            raise CanvasError(404, f"BGM 库中找不到 {bgm_id} 或缺少远程音频地址")
    if not url:
        raise CanvasError(400, "缺少音频地址 url 或 bgm_id")
    orig_ref = url
    download_url = url
    if re.fullmatch(r"asset://\d+", url):
        raise CanvasError(400, "asset:// platform audio is not supported; use an http(s) URL or upload a file")
    raw_bytes, fname = _download_remote_audio_bytes(download_url, doc=doc, trusted_internal=trusted)
    dst, dur, sha, _ext = _validate_and_store_audio_bytes(cid, raw_bytes, filename=fname, prefix="bgm")
    return {
        "ok": True,
        "file": rel(dst),
        "remote_url": orig_ref,
        "duration": dur,
        "sha256": sha,
    }


# ── 无字幕干净抽帧（帧索引 floor + 中点 PTS + 像素/黑帧校验）──────────────

def _framemap_output_to_source(fm: dict, out_idx: int) -> int:
    lut = fm.get("source_to_output") or []
    src_frames = int(fm.get("source_frames") or 0)
    if not lut or src_frames <= 0:
        return max(0, int(out_idx))
    import bisect
    i = bisect.bisect_right(lut, int(out_idx)) - 1
    return max(0, min(i, src_frames - 1))


def _resolve_broll_source(d: Path, clips_rel: str | None, event_data: dict) -> Path | None:
    shot_id = str(event_data.get("shot") or "").strip()
    if shot_id and clips_rel and _SLOT_RE.fullmatch(shot_id):
        cand = d / clips_rel / f"{shot_id}.mp4"
        if cand.is_file() and cand.stat().st_size > 1024:
            return cand
    raw_src = str(event_data.get("src") or "").strip()
    if raw_src:
        for cand_str in (raw_src, str(d / raw_src)):
            try:
                p = sandbox.media_file(cand_str)
                if p.is_file():
                    return p
            except (ValueError, PermissionError, OSError):
                continue
    return None


def extract_frame(cid: str, actor: str, restricted: bool, body: dict | None = None) -> dict[str, Any]:
    body = body or {}
    doc = _read_canvas_doc(cid)
    _check_canvas_access(doc, actor, restricted)

    source_job = str(body.get("source_job") or "").strip()
    if not source_job or not _is_valid_job_id(source_job):
        raise CanvasError(400, "缺少有效的 source_job")
    _require_job_read(source_job, actor, restricted, canvas_doc=doc)

    d = store.job_dir(source_job)
    if not d.is_dir():
        raise CanvasError(404, f"工单 {source_job} 不存在")

    try:
        timestamp_s = float(body.get("timestamp_s", 0.0))
    except (TypeError, ValueError):
        raise CanvasError(400, "timestamp_s 必须是数字")
    if not math.isfinite(timestamp_s) or timestamp_s < 0:
        raise CanvasError(400, "timestamp_s 必须是非负有限数字")

    prefer_clean = body.get("prefer_clean", True) is not False
    allow_black = bool(body.get("allow_black", False))
    version_key = str(body.get("version_key") or "").strip() or None
    slot = str(body.get("slot") or "").strip() or None
    tid = str(body.get("tid") or "").strip() or None
    raw_file = str(body.get("file") or "").strip() or None

    src_video: Path | None = None
    offset_s = timestamp_s
    fps = 24.0
    clean_clip_used = False
    prov_extra: dict[str, Any] = {}

    df = find_data_file(d)
    wk = vk_work_dir(d, source_job, df)

    # 1) 显式 slot (+ 可选 tid)：直接从 vault 干净原片抽帧
    if slot:
        slot = _valid_slot(slot)
        if tid and not _TID_RE.fullmatch(tid):
            raise CanvasError(400, "候选编号 tid 无效")
        slot_dir = store._vk_dir(d, source_job) / "vault" / "shots" / slot
        sj = read_json(slot_dir / "slot.json") or {}
        takes_list = sj.get("takes") or []
        take = None
        if tid:
            take = next((t for t in takes_list if str(t.get("tid") or "") == tid), None)
            if take is None:
                take = next((t for t in takes_list if str(t.get("tid") or "").startswith(tid)), None)
            if take is None:
                raise CanvasError(404, f"镜头 {slot} 找不到指定的候选版本 {tid}")
        elif takes_list:
            take = next((t for t in takes_list if t.get("tid") == sj.get("active")), takes_list[-1])
        if take is None:
            raise CanvasError(404, f"镜头 {slot} 没有可抽帧的视频候选")
        tid = str(take.get("tid") or tid or "")
        _, file_abs = _resolve_take_rel_file(d, "video", slot, take)
        if file_abs is None:
            raise CanvasError(404, f"镜头 {slot} 的视频文件不存在")
        src_video = _verified_media_path(rel(file_abs), must_be_under=d)
        probed = _probe_media_cached(src_video, "video")
        fps = float(probed.get("fps") or (take.get("meta") or {}).get("fps") or 24.0)
        f_idx = math.floor(timestamp_s * fps + 1e-6)
        offset_s = (f_idx + 0.5) / fps
        clean_clip_used = True
        prov_extra = {"frame": f_idx, "slot": slot, "tid": tid}
    else:
        # 2) 已发布版本：优先从 timeline.json 精确定位无字幕 broll / clips/<version_key>/<shot>.mp4
        mf = read_json(d / "manifest.json")
        mf = mf if isinstance(mf, dict) else None
        ver = None
        if mf and (mf.get("versions") or []):
            vers = mf["versions"]
            if version_key:
                ver = next((v for v in vers if v.get("key") == version_key), None)
                if ver is None:
                    raise CanvasError(404, f"找不到成片版本 {version_key}")
            elif not raw_file:
                ver = max(vers, key=_version_sort_key)
                version_key = str(ver.get("key") or "")

        if ver is not None:
            run_name = str(ver.get("run") or "").strip() or None
            clips_rel = str(ver.get("clips") or "").strip() or None
            master_rel = store._rel_to_job(d, ver.get("master"))
            fps = float(ver.get("fps") or (mf.get("size") or {}).get("fps") or 24.0)
            tl_path = _find_raw_timeline_path(d, source_job, run_name, wk) if (prefer_clean and run_name) else None
            tl = read_json(tl_path) if tl_path else None
            if prefer_clean and isinstance(tl, dict) and isinstance(tl.get("shots"), list):
                fps = float(tl.get("fps") or fps or 24.0)
                total_frames = int(tl.get("total_frames") or 0)
                f_idx = math.floor(timestamp_s * fps + 1e-6)
                if total_frames > 0:
                    f_idx = max(0, min(f_idx, total_frames - 1))

                # 2a) 先查全屏 broll 覆盖（tl.inserts / tl.events[kind=='broll']）
                broll_hit = None
                for ins in (tl.get("inserts") or []):
                    if isinstance(ins, dict) and ins.get("kind") == "broll":
                        if int(ins.get("start", 0)) <= f_idx < int(ins.get("end", 0)):
                            broll_hit = ins
                            break
                if broll_hit is None:
                    for ev in (tl.get("events") or []):
                        if isinstance(ev, dict) and ev.get("kind") == "broll":
                            if int(ev.get("start", 0)) <= f_idx < int(ev.get("end", 0)):
                                broll_hit = ev
                                break
                if broll_hit is not None:
                    ev_data = broll_hit.get("data") if isinstance(broll_hit.get("data"), dict) else broll_hit
                    bsrc = _resolve_broll_source(d, clips_rel, ev_data)
                    if bsrc is not None:
                        src_video = _verified_media_path(rel(bsrc))
                        b_start = int(broll_hit.get("start", 0))
                        # broll 片段来自原始 take（_copy_raw_clip），需叠加素材入点（in / offset）与速度
                        in_point_s = 0.0
                        for k in ("in", "in_s", "trim_start", "offset"):
                            val = ev_data.get(k)
                            if val is not None:
                                try:
                                    in_point_s = max(0.0, float(val))
                                    break
                                except (TypeError, ValueError):
                                    pass
                        speed = 1.0
                        try:
                            sp = float(ev_data.get("speed") or broll_hit.get("speed") or 1.0)
                            if math.isfinite(sp) and 0.25 <= sp <= 4.0:
                                speed = sp
                        except (TypeError, ValueError):
                            speed = 1.0
                        f_local = max(0, f_idx - b_start)
                        offset_s = in_point_s + ((f_local + 0.5) / fps) * speed
                        clean_clip_used = True
                        prov_extra = {
                            "frame": f_idx,
                            "local_frame": f_local,
                            "shot": ev_data.get("shot") or broll_hit.get("id"),
                            "insert_kind": "broll",
                        }

                # 2b) 再查主时间轴镜头 tl.shots -> clips/<version_key>/<shot_id>.mp4
                if src_video is None:
                    shot_hit = next(
                        (sh for sh in tl.get("shots") or []
                         if isinstance(sh, dict) and int(sh.get("end", 0)) > int(sh.get("start", 0))
                         and int(sh.get("start", 0)) <= f_idx < int(sh.get("end", 0))),
                        None,
                    )
                    if shot_hit is not None:
                        sh_id = str(shot_hit.get("id") or "").strip()
                        f_local = max(0, f_idx - int(shot_hit.get("start", 0)))
                        clip_cand = (d / clips_rel / f"{sh_id}.mp4") if (clips_rel and sh_id and _SLOT_RE.fullmatch(sh_id)) else None
                        if clip_cand is not None and clip_cand.is_file() and clip_cand.stat().st_size > 1024:
                            src_video = _verified_media_path(rel(clip_cand), must_be_under=d)
                            offset_s = (f_local + 0.5) / fps
                            clean_clip_used = True
                            prov_extra = {"frame": f_idx, "local_frame": f_local, "shot": sh_id}
                        elif shot_hit.get("src"):
                            try:
                                src_cand = str(shot_hit["src"])
                                if Path(src_cand).is_absolute():
                                    src_cand = rel(Path(src_cand))
                                raw_s = _verified_media_path(src_cand)
                                fm = shot_hit.get("framemap") if isinstance(shot_hit.get("framemap"), dict) else None
                                src_f = _framemap_output_to_source(fm, f_local) if fm else f_local
                                src_video = raw_s
                                offset_s = (src_f + 0.5) / fps
                                clean_clip_used = True
                                prov_extra = {"frame": f_idx, "source_frame": src_f, "shot": sh_id}
                            except (CanvasError, ValueError):
                                pass

            # 回退成片 master
            if src_video is None and master_rel:
                src_video = _verified_media_path(master_rel, must_be_under=d)
                f_idx = math.floor(timestamp_s * fps + 1e-6)
                offset_s = (f_idx + 0.5) / fps
                clean_clip_used = False
                prov_extra = {"frame": f_idx}

        # 3) 仅在未能通过 slot/version 定位时，才接受客户端 file（且严格校验在 source_job 目录内）
        if src_video is None and raw_file:
            src_video = _verified_media_path(raw_file, must_be_under=d)
            probed = _probe_media_cached(src_video, "video")
            fps = float(probed.get("fps") or 24.0)
            f_idx = math.floor(timestamp_s * fps + 1e-6)
            offset_s = (f_idx + 0.5) / fps
            clean_clip_used = "/vault/shots/" in str(src_video) or "/clips/" in str(src_video)
            prov_extra = {"frame": f_idx}

    if src_video is None:
        raise CanvasError(404, "未找到可提取视频帧的源视频文件")

    # 钳制到源视频有效时长内（避免贴近 EOF 抽帧失败）
    src_probe = _probe_media_cached(src_video, "video")
    src_dur = src_probe.get("duration")
    if src_dur is not None and src_dur > 0:
        max_off = max(0.0, float(src_dur) - (0.5 / max(fps, 1.0)))
        offset_s = max(0.0, min(offset_s, max_off))
    else:
        offset_s = max(0.0, offset_s)

    up_dir = _canvas_uploads_dir(cid)
    up_dir.mkdir(parents=True, exist_ok=True)
    tmp_png = up_dir / f".frame.{os.getpid()}.{secrets.token_hex(6)}.png"

    def _run_ffmpeg(accurate_after_input: bool = False) -> None:
        if accurate_after_input:
            cmd = [
                "ffmpeg", "-v", "error", "-y",
                "-i", str(src_video), "-ss", f"{offset_s:.6f}",
                "-threads", "1", "-frames:v", "1", "-update", "1", "-vsync", "0",
                str(tmp_png),
            ]
        else:
            cmd = [
                "ffmpeg", "-v", "error", "-y",
                "-ss", f"{offset_s:.6f}", "-i", str(src_video),
                "-threads", "1", "-frames:v", "1", "-update", "1", "-vsync", "0",
                str(tmp_png),
            ]
        subprocess.run(cmd, check=False, capture_output=True, timeout=30, env=_vk_child_env())

    try:
        _run_ffmpeg(accurate_after_input=False)
        if not tmp_png.is_file() or tmp_png.stat().st_size == 0:
            tmp_png.unlink(missing_ok=True)
            _run_ffmpeg(accurate_after_input=True)
        if not tmp_png.is_file() or tmp_png.stat().st_size == 0:
            raise CanvasError(422, "未能从当前时间点提取出有效画面，请微调时间点后重试")

        try:
            with Image.open(tmp_png) as img:
                img.load()
                w, h = img.size
                if w <= 0 or h <= 0:
                    raise CanvasError(422, "提取到的视频帧尺寸异常，请微调时间点后重试")
                rgba = img.convert("RGBA")
                extrema = rgba.getextrema()
                amax = extrema[3][1]
                if amax == 0:
                    raise CanvasError(422, "提取到的视频帧无效（全透明未解码），请等待视频加载完成或微调时间点后重试")
                max_rgb = max(extrema[0][1], extrema[1][1], extrema[2][1])
                is_near_black = max_rgb <= 4
                if max_rgb <= 1 and not allow_black:
                    raise CanvasError(
                        422,
                        "当前时间点画面接近全黑（可能是片头/转场黑场），请微调时间点重试或确认使用黑帧",
                    )
                buf = io.BytesIO()
                img.convert("RGB").save(buf, format="PNG")
                png_bytes = buf.getvalue()
        except CanvasError:
            raise
        except Exception:  # noqa: BLE001
            raise CanvasError(422, "视频帧解码损坏，请微调时间点后重试")
    finally:
        tmp_png.unlink(missing_ok=True)

    sha = hashlib.sha256(png_bytes).hexdigest()
    dst = up_dir / f"frame_{sha[:12]}.png"
    existed = dst.exists()
    _write_bytes_atomic(dst, png_bytes, mode=0o644)
    aspect = closest_aspect(w, h)
    provenance = {
        "source_job": source_job,
        "version_key": version_key,
        "slot": slot,
        "tid": tid,
        "source_file": rel(src_video),
        "timestamp_s": round(timestamp_s, 4),
        "offset_s": round(offset_s, 4),
        "fps": fps,
        "clean_clip_used": clean_clip_used,
        "sha256": sha,
        **prov_extra,
    }
    return {
        "ok": True,
        "file": rel(dst),
        "width": int(w),
        "height": int(h),
        "aspect": aspect,
        "sha256": sha,
        "clean_clip_used": clean_clip_used,
        "is_near_black": is_near_black,
        "provenance": provenance,
        "existed": existed,
    }


# ── 参考图严格画幅校验与工单内物化（≤2% 自动精确偶数居中裁切）──────────────

_MAX_SOURCE_IMAGE_BYTES = 64 * 1024 * 1024


def _read_regular_bytes_nofollow(path: Path, *, max_bytes: int = _MAX_SOURCE_IMAGE_BYTES) -> bytes:
    """用 O_NOFOLLOW 读取普通文件字节并限制大小，防止软链接与超大文件读取。"""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        raise CanvasError(404, f"找不到素材文件：{path.name}")
    except OSError as e:
        raise CanvasError(403, f"无法打开素材文件：{e}")
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise CanvasError(400, "素材路径必须是普通文件")
        if st.st_size > max_bytes:
            raise CanvasError(413, "参考图文件超过大小上限（64MB）")
        with os.fdopen(fd, "rb") as f:
            fd = -1
            return f.read(max_bytes + 1)
    finally:
        if fd >= 0:
            os.close(fd)


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(_read_regular_bytes_nofollow(path)).hexdigest()


def _source_media_sha256(raw_file: str, *, cid: str = "", actor: str = "",
                         restricted: bool = False, canvas_doc: dict | None = None) -> str:
    src = _verified_media_path(raw_file)
    if restricted:
        _require_media_path_access(src, cid, actor, restricted, canvas_doc=canvas_doc)
    return _file_sha256(src)


def _write_bytes_with_headless_sandbox(df: Path, target_path: Path, data: bytes, actor: str, *,
                                       base_mtime=None, base_sha256: str = "") -> dict:
    _check_not_caller_session_job(df.resolve().parent)
    sb = execution.for_file(df, user=actor, sid="", purpose="production", bwrap=True)

    def _op():
        return sb.write_atomic(target_path, data, base_mtime=base_mtime, base_sha256=base_sha256)

    try:
        return execution.leased(_op, sb, "canvas")()
    except sandbox.FileConflictError as e:
        raise CanvasError(409, str(e))
    except PermissionError as e:
        raise CanvasError(403, str(e))
    except OSError as e:
        if getattr(e, "errno", None) in (40, 62):  # ELOOP on Linux(40) / macOS(62)
            raise CanvasError(403, "工单目录包含无效软链接，已拒绝写入")
        raise CanvasError(500, f"写入工单文件失败：{e}")


def _prepare_input_image(raw_file: str, target_aspect: str) -> tuple[str, bytes, bool, str]:
    """在内存中校验参考图画幅与解码并在容差内做精确偶数居中裁切，不触发磁盘写入。
    返回 (dst_name, out_bytes, cropped, orig_sha256)。"""
    src = _verified_media_path(raw_file)
    src_bytes = _read_regular_bytes_nofollow(src)
    if len(src_bytes) > _MAX_SOURCE_IMAGE_BYTES:
        raise CanvasError(413, "参考图文件超过大小上限（64MB）")
    orig_sha = hashlib.sha256(src_bytes).hexdigest()
    sha12 = orig_sha[:12]

    try:
        with Image.open(io.BytesIO(src_bytes)) as raw_im:
            raw_im.load()
            exif = raw_im.getexif()
            needs_orient = bool(exif and int(exif.get(274, 1)) != 1)
            im = ImageOps.exif_transpose(raw_im) if needs_orient else raw_im
            w, h = im.size
            if w <= 0 or h <= 0:
                raise CanvasError(400, f"无法读取参考图尺寸：{raw_file}")
            a, b = STANDARD_ASPECTS[target_aspect]
            g = math.gcd(a, b)
            a, b = a // g, b // g
            target_r = a / b
            img_r = w / h
            rel_diff = abs(img_r - target_r) / target_r
            if rel_diff > _AUTO_CROP_TOL:
                raise CanvasError(
                    400,
                    "参考图比例与输出比例不一致，请将输出画幅调整为与参考图一致后再生成。",
                )
            exact_ratio = (w * b == h * a) and (w % 2 == 0) and (h % 2 == 0) and not needs_orient
            if exact_ratio:
                ext = src.suffix.lower() if src.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp") else ".png"
                dst_name = f"canvas_{sha12}{ext}"
                out_bytes = src_bytes
                cropped = False
            else:
                step = 1 if (a % 2 == 0 and b % 2 == 0) else 2
                k = (min(w // a, h // b) // step) * step
                cw, ch = a * k, b * k
                if cw < 2 or ch < 2:
                    raise CanvasError(400, "参考图分辨率过小，无法按目标画幅裁切")
                x0 = (w - cw) // 2
                y0 = (h - ch) // 2
                has_alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
                cropped_im = im.crop((x0, y0, x0 + cw, y0 + ch)).convert("RGBA" if has_alpha else "RGB")
                buf = io.BytesIO()
                cropped_im.save(buf, format="PNG")
                out_bytes = buf.getvalue()
                ar_slug = target_aspect.replace(":", "x")
                dst_name = f"canvas_{sha12}_{ar_slug}.png"
                cropped = True
    except CanvasError:
        raise
    except Image.DecompressionBombError:
        raise CanvasError(400, "参考图像素过大，请压缩后再使用")
    except Exception:  # noqa: BLE001
        raise CanvasError(400, f"无法解码参考图：{raw_file}")

    return dst_name, out_bytes, cropped, orig_sha


def _write_prepared_image(prepared: tuple[str, bytes, bool, str], job_dir: Path, *,
                          df: Path, actor: str) -> tuple[str, bool, str, str]:
    """经工单沙箱 write_atomic 将内存中准备好的图片写入 <job_dir>/assets/。
    不使用宿主 mkdir/os.link/copy2/ffmpeg 写工单目录，彻底阻断 Agent 软链接逃逸。"""
    dst_name, out_bytes, cropped, orig_sha = prepared
    dst = job_dir / "assets" / dst_name
    written = _write_bytes_with_headless_sandbox(df, dst, out_bytes, actor)
    invalidate_path(dst)
    return f"assets/{dst_name}", cropped, orig_sha, written["sha256"]


def _materialize_input_image(raw_file: str, job_dir: Path, target_aspect: str, *,
                             df: Path, actor: str) -> tuple[str, bool, str, str]:
    """把上游图片在内存中校验/裁切后经工单沙箱 write_atomic 写入 <job_dir>/assets/。
    返回 (rel_asset, cropped, orig_sha256, mat_sha256)。"""
    prepared = _prepare_input_image(raw_file, target_aspect)
    return _write_prepared_image(prepared, job_dir, df=df, actor=actor)


def _prepare_audio_wav_bytes(raw_file: str, *, cid: str = "", actor: str = "",
                             restricted: bool = False, canvas_doc: dict | None = None) -> tuple[bytes, str]:
    """O_NOFOLLOW 读取本地音频并在临时目录归一为 WAV 字节，返回 (wav_bytes, orig_sha256)。"""
    src = _verified_media_path(raw_file)
    _require_media_path_access(src, cid, actor, restricted, canvas_doc=canvas_doc)
    src_bytes = _read_regular_bytes_nofollow(src, max_bytes=MAX_AUDIO_UPLOAD_BYTES)
    if len(src_bytes) > MAX_AUDIO_UPLOAD_BYTES:
        raise CanvasError(413, "参考音频超过大小上限（40MB）")
    orig_sha = hashlib.sha256(src_bytes).hexdigest()
    info = _probe_audio_meta(src)
    if not info.get("has_audio"):
        raise CanvasError(400, f"参考音频不含有效音轨：{raw_file}")
    if src.suffix.lower() == ".wav":
        return src_bytes, orig_sha
    with tempfile.TemporaryDirectory(prefix="vk_canvas_aud_") as td:
        out_wav = Path(td) / "out.wav"
        res = subprocess.run(
            [
                "ffmpeg", "-v", "error", "-y", "-i", str(src),
                "-vn", "-ac", "2", "-ar", "48000", "-c:a", "pcm_s16le", str(out_wav),
            ],
            capture_output=True, text=True, timeout=60, env=_vk_child_env(),
        )
        if res.returncode != 0 or not out_wav.is_file() or out_wav.stat().st_size == 0:
            raise CanvasError(422, f"参考音频转码 WAV 失败：{(res.stderr or '')[-400:]}")
        return out_wav.read_bytes(), orig_sha


def _materialize_audio_file(raw_file: str, job_dir: Path, *, prefix: str,
                            df: Path, actor: str, repo_relative: bool = True,
                            cid: str = "", restricted: bool = False,
                            canvas_doc: dict | None = None) -> tuple[str, str, str]:
    """将参考音频经工单沙箱 write_atomic 落盘到 <job_dir>/assets/<prefix>_<sha12>.wav。
    repo_relative=True 时返回相对仓库根的路径（AudioRef.asset 要求相对仓库根）。"""
    wav_bytes, orig_sha = _prepare_audio_wav_bytes(
        raw_file, cid=cid, actor=actor, restricted=restricted, canvas_doc=canvas_doc,
    )
    dst_name = f"{prefix}_{orig_sha[:12]}.wav"
    dst = job_dir / "assets" / dst_name
    written = _write_bytes_with_headless_sandbox(df, dst, wav_bytes, actor)
    invalidate_path(dst)
    out_ref = rel(dst) if repo_relative else f"assets/{dst_name}"
    return out_ref, orig_sha, written["sha256"]


# ── Tier A 模板与 Tier B 安全 AST 局部回写 ──────────────────────────────

def _allocate_canvas_job_id() -> str:
    while True:
        jid = "vk-" + new_sid()
        if not (common.JOBS_DIR / jid).exists():
            return jid


def _is_tier_a(doc: dict, job_id: str, job_dir: Path, df: Path | None) -> bool:
    entry = (doc.get("jobs") or {}).get(job_id)
    if not isinstance(entry, dict) or entry.get("tier") != "canvas":
        return False
    if store.has_vk_parts(job_dir):
        return False
    if df is None or not df.is_file():
        return True
    last_sha = str(entry.get("last_canvas_sha256") or "").strip().lower()
    if not last_sha:
        return False
    try:
        return _file_sha256(df) == last_sha
    except OSError:
        return False


def _assert_clean_generated_python(src: str, filename: str = "<canvas>.py") -> str:
    """对自动生成的画布 Python 做语法与纯净性审计，阻断任何注入。"""
    try:
        ast.parse(src, filename=filename)
    except SyntaxError as e:
        raise CanvasError(422, f"生成的画布文件存在语法错误：{e}")
    if str(VIDEOKIT_DIR) not in sys.path:
        sys.path.insert(0, str(VIDEOKIT_DIR))
    from videokit.story import audit_source
    issues = audit_source(src, filename=filename)
    if issues:
        raise CanvasError(422, "生成的画布文件未通过静态安全检查")
    return src


def _render_tier_a_video(*, title: str, slot_id: str, backend: str, aspect: str,
                         duration: float, prompt: str, refs: list[str],
                         first_frame: str | None,
                         audio_ref: str | None = None,
                         dialogue_text: str = "") -> str:
    w, h = RENDER_DIMS[aspect]
    strict_ff = bool(first_frame) and backend == "h3"
    decl = "off" if (strict_ff or not refs) else "auto"
    imports = ["AudioPlan", "GenPlan", "Project", "PromptBook", "RenderPlan", "Seconds", "Shot", "SubtitlePolicy"]
    if audio_ref:
        imports.insert(1, "AudioRef")
    dtxt = str(dialogue_text or "").strip()
    # 有台词或 audio_ref 时用 action=，让 videokit 自动拼装 <d>台词</d> 与 AUDIO_REF_DEF 契约
    desc_field = "action" if (dtxt or audio_ref) else "prompt"
    shot_lines = [
        f"            id={slot_id!r},",
        f"            duration_hint=Seconds({duration:g}),",
        f"            {desc_field}={prompt!r},",
    ]
    if dtxt:
        shot_lines.append(f"            text={dtxt!r},")
        shot_lines.append("            voice='native',")
    if refs:
        shot_lines.append(f"            refs={tuple(refs)!r},")
    if first_frame:
        shot_lines.append(f"            first_frame={first_frame!r},")
        if strict_ff:
            shot_lines.append("            first_frame_mode='strict',")
    if audio_ref:
        shot_lines.append(f"            audio_ref=AudioRef(asset={audio_ref!r}),")
    shot_body = "\n".join(shot_lines)
    safe_title = (title or "画布视频")[:60]
    doc_literal = repr(f"{safe_title} —— 节点画布工单。")
    import_line = ", ".join(imports)
    src = (
        f"{doc_literal}\n"
        "from videokit.model import (\n"
        f"    {import_line},\n"
        ")\n\n"
        "PROJECT = Project(\n"
        f"    title={safe_title!r},\n"
        f"    render=RenderPlan(width={w}, height={h}, fps=24),\n"
        "    gen=GenPlan(\n"
        f"        backend={backend!r},\n"
        f"        aspect={aspect!r},\n"
        "        prompts=PromptBook(\n"
        f"            declaration={decl!r},\n"
        "            music='',\n"
        "        ),\n"
        "    ),\n"
        "    audio=AudioPlan(keep_source_audio=True),\n"
        "    subtitle=SubtitlePolicy(enabled=False),\n"
        "    shots=[\n"
        "        Shot(\n"
        f"{shot_body}\n"
        "        ),\n"
        "    ],\n"
        ")\n"
    )
    return _assert_clean_generated_python(src)


def _render_tier_a_image(*, title: str, slot_id: str, model: str, aspect: str,
                         prompt: str, refs: list[str]) -> str:
    w, h = RENDER_DIMS[aspect]
    img_size = IMAGE_SIZES[aspect]
    img_lines = [
        f"            name={slot_id!r},",
        "            kind='scene',",
        f"            size={img_size!r},",
        f"            model={model!r},",
        f"            prompt={prompt!r},",
    ]
    if refs:
        img_lines.append(f"            refs={tuple(refs)!r},")
    img_body = "\n".join(img_lines)
    safe_title = (title or "画布图片")[:60]
    doc_literal = repr(f"{safe_title} —— 节点画布图片工单。")
    src = (
        f"{doc_literal}\n"
        "from videokit.model import (\n"
        "    AudioPlan, GenPlan, ImageSpec, Project, RenderPlan, Seconds, Shot, SubtitlePolicy,\n"
        ")\n\n"
        "PROJECT = Project(\n"
        f"    title={safe_title!r},\n"
        f"    render=RenderPlan(width={w}, height={h}, fps=24),\n"
        f"    gen=GenPlan(aspect={aspect!r}),\n"
        "    audio=AudioPlan(keep_source_audio=True),\n"
        "    subtitle=SubtitlePolicy(enabled=False),\n"
        "    images=[\n"
        "        ImageSpec(\n"
        f"{img_body}\n"
        "        ),\n"
        "    ],\n"
        "    shots=[\n"
        "        Shot(id='HOLD', kind='blank', duration_hint=Seconds(4.0)),\n"
        "    ],\n"
        ")\n"
    )
    return _assert_clean_generated_python(src)


def _line_starts(src: str) -> list[int]:
    starts = [0]
    for ln in src.splitlines(keepends=True):
        starts.append(starts[-1] + len(ln))
    return starts


def _byte_pos_to_char_offset(src: str, starts: list[int], lineno: int, col_byte: int) -> int:
    line_start = starts[lineno - 1]
    line_end = starts[lineno] if lineno < len(starts) else len(src)
    line_str = src[line_start:line_end]
    prefix_chars = len(line_str.encode("utf-8")[:col_byte].decode("utf-8"))
    return line_start + prefix_chars


def _is_plain_literal_expr(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, (ast.Tuple, ast.List)):
        return all(isinstance(el, ast.Constant) for el in node.elts)
    if isinstance(node, ast.Call):
        fn = node.func
        fname = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else "")
        if fname == "Seconds" and len(node.args) == 1 and not node.keywords and isinstance(node.args[0], ast.Constant):
            return True
    return False


def _ast_splice_file(path: Path, *, slot_kind: str, slot_id: str,
                     updates: dict[str, str]) -> str | None:
    """安全 AST 字面量关键字参数局部替换；若目标为计算表达式则返回 None。"""
    try:
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=path.name)
    except (OSError, SyntaxError):
        return None

    target_call: ast.Call | None = None
    target_dict: ast.Dict | None = None
    wanted_ctor = "ImageSpec" if slot_kind == "image" else "Shot"
    id_key = "name" if slot_kind == "image" else "id"

    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fn = node.func
            fname = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else "")
            if fname != wanted_ctor:
                continue
            kw_id = next((kw for kw in node.keywords if kw.arg == id_key), None)
            if kw_id and isinstance(kw_id.value, ast.Constant) and kw_id.value.value == slot_id:
                target_call = node
                break
            if not kw_id and node.args and isinstance(node.args[0], ast.Constant) and node.args[0].value == slot_id:
                target_call = node
                break
        elif slot_kind == "shot" and isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if isinstance(k, ast.Constant) and k.value == "id" and isinstance(v, ast.Constant) and v.value == slot_id:
                    target_dict = node
                    break
            if target_dict is not None:
                break

    if target_call is None and target_dict is None:
        return None

    starts = _line_starts(src)
    edits: list[tuple[int, int, str]] = []
    inserts: list[str] = []

    if target_call is not None:
        kw_map = {kw.arg: kw for kw in target_call.keywords if kw.arg}
        # 若更新 prompt 且原镜头使用 action，把 action 一并替换为 prompt（Shot 禁同时写 prompt 和 action）
        if "prompt" in updates and "prompt" not in kw_map and "action" in kw_map:
            akw = kw_map["action"]
            if not _is_plain_literal_expr(akw.value):
                return None
            s_off = _byte_pos_to_char_offset(src, starts, akw.lineno, akw.col_offset)
            e_off = _byte_pos_to_char_offset(src, starts, akw.end_lineno, akw.end_col_offset)
            edits.append((s_off, e_off, f"prompt={updates['prompt']}"))
            remaining = {k: v for k, v in updates.items() if k != "prompt"}
        else:
            remaining = dict(updates)

        for field, rendered_val in remaining.items():
            if field in kw_map:
                kw = kw_map[field]
                if not _is_plain_literal_expr(kw.value):
                    return None
                s_off = _byte_pos_to_char_offset(src, starts, kw.value.lineno, kw.value.col_offset)
                e_off = _byte_pos_to_char_offset(src, starts, kw.value.end_lineno, kw.value.end_col_offset)
                edits.append((s_off, e_off, rendered_val))
            else:
                inserts.append(f"{field}={rendered_val}")

        if inserts:
            end_pos = _byte_pos_to_char_offset(src, starts, target_call.end_lineno, target_call.end_col_offset)
            close_idx = src.rfind(")", 0, end_pos)
            if close_idx < 0:
                return None
            before = src[:close_idx].rstrip()
            sep = "" if before.endswith(("(", ",")) else ", "
            edits.append((close_idx, close_idx, sep + ", ".join(inserts)))
    else:
        assert target_dict is not None
        kv_map: dict[str, tuple[ast.AST, ast.AST]] = {}
        for k, v in zip(target_dict.keys, target_dict.values):
            if isinstance(k, ast.Constant) and isinstance(k.value, str):
                kv_map[k.value] = (k, v)
        if "prompt" in updates and "prompt" not in kv_map and "action" in kv_map:
            k_node, v_node = kv_map["action"]
            if not _is_plain_literal_expr(v_node):
                return None
            s_off = _byte_pos_to_char_offset(src, starts, k_node.lineno, k_node.col_offset)
            e_off = _byte_pos_to_char_offset(src, starts, v_node.end_lineno, v_node.end_col_offset)
            edits.append((s_off, e_off, f"'prompt': {updates['prompt']}"))
            remaining = {k: v for k, v in updates.items() if k != "prompt"}
        else:
            remaining = dict(updates)
        for field, rendered_val in remaining.items():
            if field in kv_map:
                _, v_node = kv_map[field]
                if not _is_plain_literal_expr(v_node):
                    return None
                s_off = _byte_pos_to_char_offset(src, starts, v_node.lineno, v_node.col_offset)
                e_off = _byte_pos_to_char_offset(src, starts, v_node.end_lineno, v_node.end_col_offset)
                edits.append((s_off, e_off, rendered_val))
            else:
                inserts.append(f"{field!r}: {rendered_val}")
        if inserts:
            end_pos = _byte_pos_to_char_offset(src, starts, target_dict.end_lineno, target_dict.end_col_offset)
            close_idx = src.rfind("}", 0, end_pos)
            if close_idx < 0:
                return None
            before = src[:close_idx].rstrip()
            sep = "" if before.endswith(("{", ",")) else ", "
            edits.append((close_idx, close_idx, sep + ", ".join(inserts)))

    edits.sort(key=lambda x: (x[0], x[1]), reverse=True)
    out = src
    for s_off, e_off, repl in edits:
        out = out[:s_off] + repl + out[e_off:]

    # 纯静态语法与纯净性校验（绝不在宿主直接 exec 用户画布）
    try:
        ast.parse(out, filename=path.name)
    except SyntaxError:
        return None
    if str(VIDEOKIT_DIR) not in sys.path:
        sys.path.insert(0, str(VIDEOKIT_DIR))
    from videokit.story import audit_source
    if audit_source(out, filename=path.name):
        return None
    return out


def _ast_splice_tier_b(job_dir: Path, df: Path, *, slot_kind: str, slot_id: str,
                       updates: dict[str, str]) -> tuple[Path, str] | None:
    candidates = [df]
    for sub in (job_dir, job_dir / "src"):
        if sub.is_dir():
            candidates.extend(sorted(sub.glob("vkpart_*.py")))
    for path in candidates:
        res = _ast_splice_file(path, slot_kind=slot_kind, slot_id=slot_id, updates=updates)
        if res is not None:
            return path, res
    return None


# ── 上游连线解析与校验 ───────────────────────────────────────────────────

def _resolve_upstream_image_file(src_node: dict, actor: str, restricted: bool,
                                 canvas_doc: dict) -> str:
    data = src_node.get("data") or {}
    af = str(data.get("asset_file") or "").strip()
    if af:
        p = _verified_media_path(af)
        _require_media_path_access(p, str(canvas_doc.get("id") or ""), actor, restricted, canvas_doc=canvas_doc)
        return af
    jid = str(data.get("job_id") or "").strip()
    if jid:
        _require_job_read(jid, actor, restricted, canvas_doc=canvas_doc)
        d = store.job_dir(jid)
        slot = str(data.get("slot_id") or "IMG1").strip() or "IMG1"
        img = store._slot_image_take(d, jid, slot)
        if img:
            return img
    title = str(data.get("title") or src_node.get("id") or "上游图片节点")
    raise CanvasError(400, f"上游图片节点「{title}」还没有可用图片，请先上传或生成图片后再试")


def _resolve_upstream_audio_file(cid: str, src_node: dict, actor: str, restricted: bool,
                                 canvas_doc: dict, *, allow_download: bool = True) -> str:
    """解析上游 AudioNode 的本地音频文件路径（必要时安全拉取其已登记 remote_url 至 uploads）。"""
    ainfo = _resolve_audio_node_for_smart_film(src_node, actor, restricted, canvas_doc)
    af = ainfo.get("audio_file")
    if af:
        p = _verified_media_path(af)
        _require_media_path_access(p, cid, actor, restricted, canvas_doc=canvas_doc)
        return af
    url = ainfo.get("remote_url")
    if not allow_download:
        if url:
            raise CanvasError(409, "上游音频仅含远程地址，只读检查阶段不触发远端下载")
        title = str((src_node.get("data") or {}).get("title") or src_node.get("id") or "上游音频节点")
        raise CanvasError(400, f"上游音频节点「{title}」还没有可用音频，请先选择、上传或生成音频后再试")
    if url and url.startswith(("http://", "https://")):
        raw_bytes, fname = _download_remote_audio_bytes(url, doc=canvas_doc, trusted_internal=bool(ainfo.get("trusted_url")))
        dst, _dur, _sha, _ext = _validate_and_store_audio_bytes(cid, raw_bytes, filename=fname, prefix="bgm")
        return rel(dst)
    title = str((src_node.get("data") or {}).get("title") or src_node.get("id") or "上游音频节点")
    raise CanvasError(400, f"上游音频节点「{title}」还没有可用音频，请先选择、上传或生成音频后再试")


def _collect_node_inputs(doc: dict, node: dict, edges: list[dict], actor: str,
                         restricted: bool, *, allow_download: bool = True) -> tuple[list[str], str | None, str | None]:
    """收集并校验指向目标节点的上游图片/音频输入 -> (ref_files, first_frame_file, audio_ref_file)。"""
    nid = node["id"]
    cid = str(doc.get("id") or "")
    ntype = str(node.get("type") or "video")
    nodes_by_id = {n["id"]: n for n in (doc.get("nodes") or [])}
    incoming = [e for e in edges if e.get("target") == nid]
    ff_edges = [e for e in incoming if e.get("targetHandle") == "first_frame"]
    ref_edges = [e for e in incoming if e.get("targetHandle") in ("ref", None, "")]
    audio_edges = [e for e in incoming if e.get("targetHandle") == "audio_ref"]

    if ntype == "image":
        if ff_edges:
            raise CanvasError(400, "图片节点不支持首帧端口，请连接到「参考图」端口")
        if audio_edges:
            raise CanvasError(400, "图片节点不支持音频参考端口")
        if len(ref_edges) > 9:
            raise CanvasError(400, "参考图最多支持连接 9 张")
        ref_files = []
        for e in ref_edges:
            sn = nodes_by_id.get(e["source"])
            if not sn:
                continue
            ref_files.append(_resolve_upstream_image_file(sn, actor, restricted, doc))
        return ref_files, None, None

    # video 节点
    data = node.get("data") or {}
    backend, _ = normalize_video_model(data.get("model"))
    if len(ff_edges) > 1:
        raise CanvasError(400, "首帧端口最多只能连接 1 张图片")
    if len(audio_edges) > 1:
        raise CanvasError(400, "音频参考端口最多只能连接 1 个音频节点")
    if ff_edges:
        if backend != "h3":
            raise CanvasError(400, "当前模型不支持严格首帧端口，请改接到「参考图」端口或切换为 h3 模型")
        if ref_edges:
            raise CanvasError(400, "H3 严格首帧模式不能同时连接普通参考图，请只保留首帧或全部改接参考图端口")
        if audio_edges:
            raise CanvasError(400, "H3 严格首帧与音频参考（audio_ref）互斥，请只保留其中一个")
    if audio_edges and backend != "h3":
        raise CanvasError(400, "音频参考（audio_ref）仅支持 h3 视频模型，请切换为 h3 或断开音频连线")
    if len(ref_edges) > 9:
        raise CanvasError(400, "参考图最多支持连接 9 张")

    ff_file = None
    if ff_edges:
        sn = nodes_by_id.get(ff_edges[0]["source"])
        if sn:
            ff_file = _resolve_upstream_image_file(sn, actor, restricted, doc)
    ref_files = []
    for e in ref_edges:
        sn = nodes_by_id.get(e["source"])
        if not sn:
            continue
        ref_files.append(_resolve_upstream_image_file(sn, actor, restricted, doc))
    audio_ref_file = None
    if audio_edges:
        sn = nodes_by_id.get(audio_edges[0]["source"])
        if sn:
            audio_ref_file = _resolve_upstream_audio_file(
                cid, sn, actor, restricted, doc, allow_download=allow_download,
            )
    return ref_files, ff_file, audio_ref_file


# ── 核心变更：apply / generate / pick / open-chat / import-job ───────────

def _write_with_headless_sandbox(df: Path, content: str, actor: str, *,
                                 base_mtime=None, base_sha256: str = "") -> dict:
    _check_not_caller_session_job(df.resolve().parent)
    sb = execution.for_file(df, user=actor, sid="", purpose="production", bwrap=True)
    data = content.encode("utf-8")

    def _op():
        return sb.write_atomic(df, data, base_mtime=base_mtime, base_sha256=base_sha256)

    try:
        return execution.leased(_op, sb, "canvas")()
    except sandbox.FileConflictError as e:
        raise CanvasError(409, str(e))
    except PermissionError as e:
        raise CanvasError(409, str(e))
    except OSError as e:
        raise CanvasError(500, f"写入画布文件失败：{e}")


def _check_expected_old(expected_old: dict | None, applied: dict | None,
                        source_sha256: str | None) -> None:
    if not isinstance(expected_old, dict) or not expected_old or not isinstance(applied, dict):
        return
    conflicts: list[str] = []
    for key, exp in expected_old.items():
        if key not in ("prompt", "model", "aspect", "duration", "first_frame_mode", "first_frame", "ref_items"):
            continue
        cur = applied.get(key)
        if key == "duration" and exp is not None and cur is not None:
            try:
                if abs(float(exp) - float(cur)) > 1e-3:
                    conflicts.append(key)
            except (TypeError, ValueError):
                conflicts.append(key)
        elif key == "first_frame":
            use_sha = isinstance(exp, dict) and bool(exp.get("sha256"))
            cur_id = (cur.get("sha256") if use_sha else cur.get("ref")) if isinstance(cur, dict) else cur
            exp_id = (exp.get("sha256") if use_sha else exp.get("ref")) if isinstance(exp, dict) else exp
            if (cur_id or None) != (exp_id or None):
                conflicts.append(key)
        elif key == "ref_items":
            exp_items = list(exp or [])
            use_sha = bool(exp_items) and all(isinstance(x, dict) and x.get("sha256") for x in exp_items)
            cur_list = [(x.get("sha256") if use_sha else x.get("ref")) if isinstance(x, dict) else x for x in (cur or [])]
            exp_list = [(x.get("sha256") if use_sha else x.get("ref")) if isinstance(x, dict) else x for x in exp_items]
            if cur_list != exp_list:
                conflicts.append(key)
        else:
            if (cur or "") != (exp or ""):
                conflicts.append(key)
    if conflicts:
        raise CanvasError(409, {
            "conflict_type": "job_field",
            "detail": "工单字段已被对话或其他窗口更新，已保留你的本地草稿",
            "conflict_fields": conflicts,
            "current_values": applied,
            "current_source_sha256": source_sha256,
        })


def _node_matches_applied(ntype: str, *, prompt: str, backend: str, model: str,
                          aspect: str, duration: float, ref_files: list[str],
                          ff_file: str | None, applied: dict | None,
                          tier_a: bool, audio_ref_file: str | None = None,
                          dialogue_text: str = "") -> bool:
    """判断节点当前草稿与工单已应用字段是否完全一致，一致时跳过重写/改写/排队。"""
    if not isinstance(applied, dict):
        return False
    if prompt.strip() != str(applied.get("prompt") or "").strip():
        return False
    if ntype == "video":
        if str(dialogue_text or "").strip() != str(applied.get("dialogue_text") or "").strip():
            return False
        app_dur = applied.get("duration")
        if app_dur is None:
            return False
        try:
            if abs(float(duration) - float(app_dur)) > 1e-3:
                return False
        except (TypeError, ValueError):
            return False
        if applied.get("model"):
            try:
                app_backend, _ = normalize_video_model(applied.get("model"))
                if backend != app_backend:
                    return False
            except CanvasError:
                return False
        if applied.get("aspect"):
            if aspect != normalize_aspect(applied.get("aspect"), fallback=aspect):
                return False
    else:
        if applied.get("model"):
            try:
                if normalize_image_model(model) != normalize_image_model(applied.get("model")):
                    return False
            except CanvasError:
                return False
        if applied.get("aspect"):
            if aspect != normalize_aspect(applied.get("aspect"), fallback=aspect):
                return False

    # 连线参考图与首帧/音频参考 SHA 比对（Tier B 无连线时不覆盖既有工单内参考，视作未改动）
    if not tier_a and not ref_files and not ff_file and not audio_ref_file:
        return True
    cur_ref_shas = sorted(_source_media_sha256(rf) for rf in ref_files)
    app_ref_items = applied.get("ref_items") or []
    app_ref_shas = sorted(
        str(x.get("sha256") or "") for x in app_ref_items if isinstance(x, dict) and x.get("sha256")
    )
    if len(app_ref_items) != len(cur_ref_shas) or app_ref_shas != cur_ref_shas:
        return False
    cur_ff_sha = _source_media_sha256(ff_file) if ff_file else None
    app_ff = applied.get("first_frame")
    app_ff_sha = (str(app_ff.get("sha256") or "") or None) if isinstance(app_ff, dict) else None
    if cur_ff_sha != app_ff_sha:
        return False
    if ntype == "video" and cur_ff_sha and backend == "h3":
        if (applied.get("first_frame_mode") or "auto") != "strict":
            return False
    if ntype == "video":
        cur_ar_sha = _source_media_sha256(audio_ref_file) if audio_ref_file else None
        app_ar = applied.get("audio_ref")
        app_ar_sha = (str(app_ar.get("sha256") or "") or None) if isinstance(app_ar, dict) else None
        if cur_ar_sha != app_ar_sha:
            return False
    return True


def _apply_node_locked(cid: str, doc: dict, nid: str, actor: str, restricted: bool,
                       body: dict, *, require_prompt: bool = False,
                       allow_busy_queue: bool = True) -> dict[str, Any]:
    """在已持 _canvas_lock(cid) 时将节点草稿应用到工单（Tier A 或 Tier B）。"""
    nid = _valid_nid(nid)
    cur_rev = int(doc.get("rev") or 1)
    base_rev = body.get("base_rev")
    if base_rev is not None:
        try:
            base_rev = int(base_rev)
        except (TypeError, ValueError):
            raise CanvasError(400, "base_rev 必须是整数")
        if base_rev != cur_rev:
            hydrated = hydrate_canvas(doc, actor, restricted)
            raise CanvasError(409, {
                "conflict_type": "canvas_rev",
                "detail": "画布已在其他窗口更新，已保留你的本地草稿",
                "current_rev": cur_rev,
                "canvas": _public_canvas(doc, hydrated),
            })

    node = next((n for n in (doc.get("nodes") or []) if n.get("id") == nid), None)
    if node is None:
        raise CanvasError(404, "节点不存在")

    if isinstance(body.get("node_data"), dict):
        merged_data = dict(node.get("data") or {})
        for k, v in body["node_data"].items():
            if k not in _SERVER_OWNED_DATA_KEYS:
                merged_data[k] = deepcopy(v)
        node["data"] = merged_data
    valid_ids = {str(n.get("id") or "") for n in (doc.get("nodes") or [])}
    node_types = {str(n.get("id") or ""): str(n.get("type") or "video") for n in (doc.get("nodes") or [])}
    if "edges" in body and body["edges"] is not None:
        doc["edges"] = _sanitize_edges(body["edges"], valid_node_ids=valid_ids, node_types=node_types)

    edges = doc.get("edges") or []
    data = node.setdefault("data", {})
    ntype = str(node.get("type") or "video")
    if ntype == "audio":
        return _apply_audio_node_locked(cid, doc, node, actor, restricted)
    if ntype == "smart_film":
        return _apply_smart_film_locked(cid, doc, node, actor, restricted, body)
    if ntype not in ("video", "image"):
        raise CanvasError(400, "该节点类型为只读引用，不能直接改写工单")

    prompt = str(data.get("draft_prompt") or "").strip()
    if require_prompt and not prompt:
        raise CanvasError(400, "请先填写提示词再生成")
    if not prompt:
        raise CanvasError(400, "提示词不能为空")

    aspect = normalize_aspect(data.get("aspect"), fallback="9:16")
    data["aspect"] = aspect
    dialogue_text = str(data.get("dialogue_text") or "").strip() if ntype == "video" else ""

    if ntype == "video":
        backend, display_model = normalize_video_model(data.get("model"))
        data["model"] = display_model
        try:
            dur = float(data.get("duration") if data.get("duration") is not None else 5.0)
        except (TypeError, ValueError):
            raise CanvasError(400, "视频时长无效")
        if not math.isfinite(dur) or dur < 4.0 or dur > 15.0:
            raise CanvasError(400, "视频时长需要在 4 到 15 秒之间")
        data["duration"] = dur
        default_slot = "S01"
    else:
        img_model = normalize_image_model(data.get("model"))
        data["model"] = img_model
        backend = "h3"
        dur = 4.0
        default_slot = "IMG1"

    # 校验上游连线及端口互斥
    ref_files, ff_file, audio_ref_file = _collect_node_inputs(doc, node, edges, actor, restricted)

    job_id = str(data.get("job_id") or "").strip()
    slot_id = str(data.get("slot_id") or "").strip() or default_slot
    slot_id = _valid_slot(slot_id)

    created_new_job = False
    prepped_for_new: tuple[list[tuple[str, bytes, bool, str]], tuple[str, bytes, bool, str] | None] | None = None
    if not job_id:
        # 首次建单前先在内存中校验全部上游参考图/首帧/音频，避免 400/403 留下空 vk-* 目录
        prepped_refs = [_prepare_input_image(rf, aspect) for rf in ref_files]
        prepped_ff = _prepare_input_image(ff_file, aspect) if ff_file else None
        if audio_ref_file:
            _prepare_audio_wav_bytes(audio_ref_file)
        prepped_for_new = (prepped_refs, prepped_ff)
        job_id = _allocate_canvas_job_id()
        job_dir = common.JOBS_DIR / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        doc.setdefault("jobs", {})[job_id] = {
            "owner": actor,
            "tier": "canvas",
            "last_canvas_sha256": "",
            "created_at": now_ts(),
        }
        data["job_id"] = job_id
        data["slot_id"] = slot_id
        created_new_job = True
    else:
        _require_job_write(job_id, actor, restricted, canvas_doc=doc)
        job_dir = store.job_dir(job_id)
        if not job_dir.is_dir():
            raise CanvasError(404, f"工单 {job_id} 不存在")
        _check_not_caller_session_job(job_dir, node_label=nid)
        data["slot_id"] = slot_id

    df = find_data_file(job_dir) or (job_dir / f"{job_id}.py")
    tier_a = created_new_job or _is_tier_a(doc, job_id, job_dir, df if df.is_file() else None)

    cur_hydrated: dict[str, Any] | None = None
    if not created_new_job:
        cur_hydrated = hydrate_node(node, actor, restricted, canvas_doc=doc)
        if not bool(body.get("force", False)) and _node_matches_applied(
            ntype, prompt=prompt, backend=backend, model=str(data.get("model") or ""),
            aspect=aspect, duration=dur, ref_files=ref_files, ff_file=ff_file,
            applied=cur_hydrated.get("applied"), tier_a=tier_a,
            audio_ref_file=audio_ref_file, dialogue_text=dialogue_text,
        ):
            return {
                "ok": True,
                "rev": cur_rev,
                "apply_state": "applied",
                "noop": True,
                "job_id": job_id,
                "slot_id": slot_id,
                "cropped": False,
                "node": node,
                "hydrated": cur_hydrated,
            }

    def _materialize_all(target_aspect: str,
                         prepped: tuple[list[tuple[str, bytes, bool, str]],
                                        tuple[str, bytes, bool, str] | None] | None = None) -> tuple[list[str], str | None, str | None, bool]:
        if prepped is None:
            p_refs = [_prepare_input_image(rf, target_aspect) for rf in ref_files]
            p_ff = _prepare_input_image(ff_file, target_aspect) if ff_file else None
        else:
            p_refs, p_ff = prepped
        m_refs: list[str] = []
        cropped_flag = False
        sha_map = doc.setdefault("asset_source_sha", {})
        for item in p_refs:
            rel_asset, cropped, orig_sha, mat_sha = _write_prepared_image(
                item, job_dir, df=df, actor=actor,
            )
            m_refs.append(rel_asset)
            cropped_flag = cropped_flag or cropped
            if cropped and mat_sha != orig_sha:
                sha_map[mat_sha] = orig_sha
        m_ff: str | None = None
        if p_ff is not None:
            m_ff, cropped, orig_sha, mat_sha = _write_prepared_image(
                p_ff, job_dir, df=df, actor=actor,
            )
            cropped_flag = cropped_flag or cropped
            if cropped and mat_sha != orig_sha:
                sha_map[mat_sha] = orig_sha
        m_ar: str | None = None
        if audio_ref_file:
            m_ar, orig_sha, mat_sha = _materialize_audio_file(
                audio_ref_file, job_dir, prefix="audioref", df=df, actor=actor, repo_relative=True,
                cid=cid, restricted=restricted, canvas_doc=doc,
            )
            if mat_sha != orig_sha:
                sha_map[mat_sha] = orig_sha
        if len(sha_map) > _MAX_ASSET_SHA_MAP:
            for old_k in list(sha_map.keys())[:-_MAX_ASSET_SHA_MAP]:
                sha_map.pop(old_k, None)
        return m_refs, m_ff, m_ar, cropped_flag

    title = str(data.get("title") or doc.get("name") or job_id).strip()[:60]

    if tier_a:
        try:
            mat_refs, mat_ff, mat_ar, cropped_any = _materialize_all(aspect, prepped=prepped_for_new)
            if ntype == "video":
                src = _render_tier_a_video(
                    title=title, slot_id=slot_id, backend=backend, aspect=aspect,
                    duration=dur, prompt=prompt, refs=mat_refs, first_frame=mat_ff,
                    audio_ref=mat_ar, dialogue_text=dialogue_text,
                )
            else:
                src = _render_tier_a_image(
                    title=title, slot_id=slot_id, model=data["model"], aspect=aspect,
                    prompt=prompt, refs=mat_refs,
                )
            # Tier A 原子防 TOCTOU：新建用 base_mtime=0，更新用上次记录的 last_canvas_sha256
            last_sha = str(((doc.get("jobs") or {}).get(job_id) or {}).get("last_canvas_sha256") or "").strip()
            if created_new_job or not df.exists():
                written = _write_with_headless_sandbox(df, src, actor, base_mtime=0)
            else:
                written = _write_with_headless_sandbox(df, src, actor, base_sha256=last_sha)
            invalidate_path(df)
            store.note_job(job_dir)
            doc.setdefault("jobs", {})[job_id] = {
                **(doc.get("jobs") or {}).get(job_id, {}),
                "owner": actor,
                "tier": "canvas",
                "last_canvas_sha256": written["sha256"],
            }
            if created_new_job:
                try:
                    execution.save_job_owner(job_id, actor)
                except (PermissionError, OSError):
                    pass
            data.pop("pending_agent_op", None)
            doc["rev"] = cur_rev + 1
            doc["updated_at"] = now_ts()
            _write_canvas_doc(cid, doc)
        except Exception:
            if created_new_job:
                shutil.rmtree(job_dir, ignore_errors=True)
                (doc.get("jobs") or {}).pop(job_id, None)
                data.pop("job_id", None)
            raise
        if not created_new_job:
            note_fn = _HOOKS.get("append_session_note")
            caller_sid = CALLER_SESSION.get()
            linked_sids = _linked_sessions_for_job(
                job_id, actor, restricted, preferred_sid=str(data.get("session_id") or "").strip() or None
            )
            note_sids = [s for s in linked_sids if s != caller_sid]
            if note_fn and note_sids:
                slot_label = "图片" if ntype == "image" else "镜头"
                change_summary = f"将提示词更新为「{prompt[:240]}」"
                if ntype == "video":
                    change_summary += f"（时长 {dur:g}s，画幅 {aspect}，模型 {data['model']}）"
                else:
                    change_summary += f"（尺寸 {IMAGE_SIZES[aspect]}，模型 {data['model']}）"
                note_text = f"[画布已更新] 工单 {job_id} · {slot_label} {slot_id}：{change_summary}（已写入 {df.name}）"
                for sid in note_sids[:3]:
                    try:
                        note_fn(sid, note_text, actor)
                    except Exception:  # noqa: BLE001
                        pass
        hydrated = hydrate_node(node, actor, restricted, canvas_doc=doc)
        return {
            "ok": True,
            "rev": doc["rev"],
            "apply_state": "applied",
            "noop": False,
            "job_id": job_id,
            "slot_id": slot_id,
            "cropped": cropped_any,
            "node": node,
            "hydrated": hydrated,
        }

    # ── Tier B：已有 / Agent 改写过的工单 ──
    assert cur_hydrated is not None
    applied_cur = cur_hydrated.get("applied") or {}

    # Tier B 视频节点禁止静默忽略整单模型/画幅变更；物化图片按工单实际 video_aspect() 校验
    job_aspect = aspect
    if ntype == "video":
        if applied_cur.get("aspect"):
            job_aspect = normalize_aspect(applied_cur.get("aspect"), fallback=aspect)
        model_changed = False
        if applied_cur.get("model"):
            try:
                job_backend, _ = normalize_video_model(applied_cur.get("model"))
                model_changed = backend != job_backend
            except CanvasError:
                model_changed = False
        aspect_changed = bool(applied_cur.get("aspect")) and (aspect != job_aspect)
        if model_changed or aspect_changed:
            raise CanvasError(409, "模型与画幅是整单设置，已有工单请在对话中修改")

    linked_sids = _linked_sessions_for_job(
        job_id, actor, restricted, preferred_sid=str(data.get("session_id") or "").strip() or None
    )
    hub_fn = _HOOKS.get("active_hub")
    enqueue_fn = _HOOKS.get("enqueue_follow_up")
    slot_label = "图片" if ntype == "image" else "镜头"
    change_summary = f"将提示词更新为「{prompt[:240]}」"
    if ntype == "video":
        change_summary += f"（时长 {dur:g}s，画幅 {job_aspect}，模型 {data['model']}）"
    else:
        change_summary += f"（尺寸 {IMAGE_SIZES[aspect]}，模型 {data['model']}）"
    queue_msg = (
        f"[画布修改申请] 工单 {job_id} · {slot_label} {slot_id}：{change_summary}。"
        "请只更新画布文件中的对应字段，不要自动发起生成。"
    )

    # Tier B 通过画布连线修改了 audio_ref 时直接拒绝（必须在 busy_sid 排队分支之前拦截；无连线时保留工单原有 audio_ref 允许只改提示词）
    if ntype == "video" and audio_ref_file:
        cur_ar_sha = _source_media_sha256(audio_ref_file, cid=cid, actor=actor, restricted=restricted, canvas_doc=doc)
        app_ar = applied_cur.get("audio_ref")
        app_ar_sha = (str(app_ar.get("sha256") or "") or None) if isinstance(app_ar, dict) else None
        if cur_ar_sha != app_ar_sha:
            raise CanvasError(422, "已有工单不支持从画布直接修改音频参考（audio_ref），请点击「在对话中继续」由助手修改。")

    # 检查当前 actor 本人的活跃会话（排除正在调用工具的画布会话本身，防自触发 409 / 自入队）
    caller_sid = CALLER_SESSION.get()
    busy_sid = next((s for s in linked_sids if s != caller_sid and hub_fn and hub_fn(s) is not None), None)
    if busy_sid is not None:
        if not allow_busy_queue:
            # generate 调用在会话忙且有未应用改动时直接 409，不重复排队也不推进 rev
            raise CanvasError(409, "关联对话正在执行中，请等对话完成后再应用修改或发起生成")
        if enqueue_fn is not None:
            try:
                enqueue_fn(busy_sid, queue_msg, actor)
                data["pending_agent_op"] = {
                    "session_id": busy_sid,
                    "job_id": job_id,
                    "slot_id": slot_id,
                    "requested_at": now(),
                    "summary": change_summary,
                }
                doc["rev"] = cur_rev + 1
                doc["updated_at"] = now_ts()
                _write_canvas_doc(cid, doc)
                hydrated = hydrate_node(node, actor, restricted, canvas_doc=doc)
                return {
                    "ok": True,
                    "rev": doc["rev"],
                    "apply_state": "queued_for_agent",
                    "noop": False,
                    "job_id": job_id,
                    "slot_id": slot_id,
                    "cropped": False,
                    "node": node,
                    "hydrated": hydrated,
                }
            except SessionNotActiveError:
                pass  # 会话刚结束，直接回退到空闲直写路径

    # 空闲路径：先校验 expected_old 字段级 CAS，再按工单真实画幅物化参考图
    _check_expected_old(body.get("expected_old"), cur_hydrated.get("applied"), cur_hydrated.get("source_sha256"))
    mat_refs, mat_ff, _mat_ar, cropped_any = _materialize_all(job_aspect if ntype == "video" else aspect)

    updates: dict[str, str] = {"prompt": repr(prompt)}
    if ntype == "video":
        updates["duration_hint"] = f"Seconds({dur:g})"
        if dialogue_text or str(applied_cur.get("dialogue_text") or "").strip():
            updates["text"] = repr(dialogue_text)
        if mat_refs or mat_ff:
            updates["refs"] = repr(tuple(mat_refs))
            updates["first_frame"] = repr(mat_ff)
            if mat_ff and backend == "h3":
                updates["first_frame_mode"] = "'strict'"
            elif applied_cur.get("first_frame_mode") == "strict":
                updates["first_frame_mode"] = "'auto'"
    else:
        updates["size"] = repr(IMAGE_SIZES[aspect])
        updates["model"] = repr(data["model"])
        if mat_refs:
            updates["refs"] = repr(tuple(mat_refs))

    spliced = _ast_splice_tier_b(job_dir, df, slot_kind=("image" if ntype == "image" else "shot"),
                                 slot_id=slot_id, updates=updates)
    if spliced is None:
        # 动态 Python 表达式无法安全局部替换：若已有绑定会话则记录待办并交给会话，否则提示用户打开对话
        target_sid = next((s for s in linked_sids if s != caller_sid), None)
        if target_sid:
            if not allow_busy_queue:
                raise CanvasError(422, "该工单画布包含动态 Python 表达式，无法自动直接改写；请点击「在对话中继续」由助手协助修改。")
            note_fn = _HOOKS.get("append_session_note")
            if note_fn:
                note_fn(target_sid, queue_msg, actor)
            data["pending_agent_op"] = {
                "session_id": target_sid,
                "job_id": job_id,
                "slot_id": slot_id,
                "requested_at": now(),
                "summary": change_summary,
                "reason": "computed_python",
            }
            doc["rev"] = cur_rev + 1
            doc["updated_at"] = now_ts()
            _write_canvas_doc(cid, doc)
            hydrated = hydrate_node(node, actor, restricted, canvas_doc=doc)
            return {
                "ok": True,
                "rev": doc["rev"],
                "apply_state": "queued_for_agent",
                "noop": False,
                "job_id": job_id,
                "slot_id": slot_id,
                "cropped": cropped_any,
                "node": node,
                "hydrated": hydrated,
            }
        raise CanvasError(
            422,
            "该工单画布包含动态 Python 表达式，无法自动直接改写；请点击「在对话中继续」由助手协助修改。",
        )

    target_file, new_src = spliced
    old_bytes = _read_regular_bytes_nofollow(target_file)
    old_sha = hashlib.sha256(old_bytes).hexdigest()
    _write_with_headless_sandbox(target_file, new_src, actor, base_sha256=old_sha)
    invalidate_path(target_file)
    store.note_job(job_dir)

    # 经沙箱 canvas_worker 重读 geninfo 验证改写生效，否则自动回滚
    with _actor_context(actor):
        verified = store.job_geninfo(job_dir, job_id)
    if verified is None:
        _write_with_headless_sandbox(target_file, old_bytes.decode("utf-8"), actor)
        invalidate_path(target_file)
        store.note_job(job_dir)
        raise CanvasError(422, "修改后的画布文件未通过校验，已自动回滚；请检查输入或点击「在对话中继续」。")

    # 同步写一条非 user 类型的轻量记录给当前 actor 本人的关联会话（跳过正在执行工具的调用者会话）
    note_fn = _HOOKS.get("append_session_note")
    note_sids = [s for s in linked_sids if s != caller_sid]
    if note_fn and note_sids:
        note_text = f"[画布已更新] 工单 {job_id} · {slot_label} {slot_id}：{change_summary}（已写入 {target_file.name}）"
        for sid in note_sids[:3]:
            try:
                note_fn(sid, note_text, actor)
            except Exception:  # noqa: BLE001
                pass

    data.pop("pending_agent_op", None)
    doc["rev"] = cur_rev + 1
    doc["updated_at"] = now_ts()
    _write_canvas_doc(cid, doc)
    hydrated = hydrate_node(node, actor, restricted, canvas_doc=doc)
    return {
        "ok": True,
        "rev": doc["rev"],
        "apply_state": "applied",
        "noop": False,
        "job_id": job_id,
        "slot_id": slot_id,
        "cropped": cropped_any,
        "node": node,
        "hydrated": hydrated,
    }


def apply_node(cid: str, nid: str, actor: str, restricted: bool, body: dict | None = None) -> dict[str, Any]:
    body = body or {}
    smart_prep: dict[str, Any] | None = None
    with _canvas_lock(cid):
        doc = _read_canvas_doc(cid)
        _check_canvas_access(doc, actor, restricted)
        node = next((n for n in (doc.get("nodes") or []) if n.get("id") == _valid_nid(nid)), None)
        if node is not None and node.get("type") == "smart_film":
            smart_prep = _prepare_smart_film_apply_locked(cid, doc, node, actor, restricted, body)
            if smart_prep.get("immediate") is not None:
                return smart_prep["immediate"]
        else:
            return _apply_node_locked(cid, doc, nid, actor, restricted, body)
    assert smart_prep is not None
    return _finish_smart_film_apply(cid, _valid_nid(nid), actor, restricted, prep=smart_prep)


def _slot_is_busy_in_ledger(d: Path, job_id: str, slot_id: str, is_image: bool) -> bool:
    ledger = read_json(store._vk_dir(d, job_id) / "jobs" / "ledger.json") or {}
    for rec in (ledger.get("tasks") or {}).values():
        if not isinstance(rec, dict):
            continue
        if rec.get("slot") != slot_id:
            continue
        if bool(rec.get("kind") == "image") != bool(is_image):
            continue
        if rec.get("status") in ("queued", "blocked", "submitted", "running", "generating", "fetched"):
            return True
    return False


def _trim_receipts(receipts: dict[str, dict]) -> dict[str, dict]:
    if len(receipts) <= _MAX_RECEIPTS:
        return receipts
    in_flight = [
        (k, v) for k, v in receipts.items()
        if isinstance(v, dict) and str(v.get("status") or "") in ("starting", "started", "running")
    ]
    terminal = [
        (k, v) for k, v in receipts.items()
        if not (isinstance(v, dict) and str(v.get("status") or "") in ("starting", "started", "running"))
    ]
    terminal.sort(key=lambda kv: _to_unix_ts((kv[1] or {}).get("created_at")))
    keep_term = max(0, _MAX_RECEIPTS - len(in_flight))
    kept = dict(in_flight)
    if keep_term:
        kept.update(terminal[-keep_term:])
    return kept


def _attach_caller_to_task(task_id: str, *, cid: str = "", nid: str = "") -> None:
    """将当前画布工具调用会话关联到去重复用的在途任务，便于会话停止与任务追踪。"""
    caller_sid = CALLER_SESSION.get()
    tid = str(task_id or "").strip()
    if not caller_sid or not tid:
        return
    if session_dir(caller_sid) is None:
        return
    if tid.startswith("aud-"):
        with _AUDIO_TASKS_LOCK:
            entry = _AUDIO_TASKS.get((cid, nid)) if (cid and nid) else None
            if entry is not None and str(entry.get("id") or "") != tid:
                entry = None
            if entry is None:
                entry = next(
                    (v for v in _AUDIO_TASKS.values() if isinstance(v, dict) and str(v.get("id") or "") == tid),
                    None,
                )
            if isinstance(entry, dict):
                sids = entry.setdefault("caller_sids", set())
                if isinstance(sids, set):
                    sids.add(caller_sid)
        return
    try:
        tasks.attach_task_to_sessions(tid, [caller_sid])
    except Exception:  # noqa: BLE001
        pass


_STARTING_RECEIPT_TTL_S = 600.0


def _drop_starting_receipt(cid: str, req_id: str) -> None:
    try:
        with _canvas_lock(cid):
            doc = _read_canvas_doc(cid)
            recs = doc.get("receipts")
            if isinstance(recs, dict) and (recs.get(req_id) or {}).get("status") == "starting":
                recs.pop(req_id, None)
                _write_canvas_doc(cid, doc)
    except Exception:  # noqa: BLE001
        pass


def _active_take_prompt_differs(job_dir: Path, job_id: str, slot_id: str,
                                is_image: bool, applied: dict | None) -> bool:
    if not isinstance(applied, dict):
        return False
    want = str(applied.get("prompt") or "").strip()
    if not want:
        return False
    sub = "images" if is_image else "shots"
    sj = read_json(store._vk_dir(job_dir, job_id) / "vault" / sub / slot_id / "slot.json") or {}
    takes_list = sj.get("takes") or []
    if not takes_list:
        return True
    act = next((t for t in takes_list if t.get("tid") == sj.get("active")), takes_list[-1])
    return str(act.get("prompt") or "").strip() != want


def _task_matches_slot(trec: dict, slot_id: str) -> bool:
    if trec.get("status") not in ("queued", "running") or trec.get("type") not in ("generate", "render"):
        return False
    det = trec.get("detail") or {}
    scope = det.get("shots_scope")
    if isinstance(scope, list) and scope:
        return slot_id in scope
    return True


def generate_node(cid: str, nid: str, actor: str, restricted: bool, body: dict | None = None, *,
                  allow_paid: bool | None = None,
                  require_all_ready: bool = False) -> dict[str, Any]:
    body = body or {}
    nid = _valid_nid(nid)
    req_id = str(body.get("client_request_id") or "").strip()
    if not req_id or not _REQ_ID_RE.fullmatch(req_id):
        raise CanvasError(400, "缺少有效的 client_request_id")
    action = str(body.get("action") or "generate").strip()
    if action not in ("generate", "regenerate", "render"):
        raise CanvasError(400, f"不支持的操作：{action}")

    cropped_any = False
    did_apply = False
    is_tier_a_job = False
    applied_snapshot: dict | None = None
    reserved_receipt = False
    audio_launch: dict[str, Any] | None = None
    smart_prep: dict[str, Any] | None = None

    # 第一阶段（持画布锁）：去重（含 starting 占位）→ 按需应用（busy Tier B 直接 409 不排队）→ 写 starting 占位
    with _canvas_lock(cid):
        doc = _read_canvas_doc(cid)
        _check_canvas_access(doc, actor, restricted)
        receipts = doc.setdefault("receipts", {})
        if req_id in receipts:
            rec = receipts[req_id]
            age = now_ts() - _to_unix_ts(rec.get("created_at"))
            if rec.get("status") != "starting" or age < _STARTING_RECEIPT_TTL_S:
                _attach_caller_to_task(
                    str(rec.get("task_id") or ""),
                    cid=cid,
                    nid=str(rec.get("node_id") or nid),
                )
                node = next((n for n in (doc.get("nodes") or []) if n.get("id") == nid), None)
                hydrated = hydrate_node(node, actor, restricted, canvas_doc=doc) if node else {}
                return {
                    "ok": True,
                    "deduplicated": True,
                    "status": rec.get("status") or "started",
                    "rev": int(doc.get("rev") or 1),
                    "job_id": rec.get("job_id") or "",
                    "slot_id": rec.get("slot_id") or "",
                    "task_id": rec.get("task_id") or "",
                    "node": node,
                    "hydrated": hydrated,
                }
            receipts.pop(req_id, None)

        node = next((n for n in (doc.get("nodes") or []) if n.get("id") == nid), None)
        if node is None:
            raise CanvasError(404, "节点不存在")
        ntype = str(node.get("type") or "video")
        if ntype == "audio":
            audio_launch = _prepare_audio_generate_locked(
                cid, doc, node, actor, restricted, body, req_id=req_id, action=action,
                allow_paid=allow_paid,
            )
            if audio_launch.get("immediate") is not None:
                return audio_launch["immediate"]
        elif ntype == "smart_film":
            smart_prep = _prepare_smart_film_generate_locked(
                cid, doc, node, actor, restricted, body, req_id=req_id, action=action,
                require_all_ready=require_all_ready,
            )
            if smart_prep.get("immediate") is not None:
                return smart_prep["immediate"]
        else:
            if ntype not in ("video", "image"):
                raise CanvasError(400, "该节点类型不支持直接生成")
            if action == "render" and ntype == "image":
                raise CanvasError(400, "图片节点不需要渲染成片")

            # 实时付费模型复核（防止预检后节点被并发改切到外部付费模型绕过确认）
            if allow_paid is False:
                eff_data = dict(node.get("data") or {})
                if isinstance(body.get("node_data"), dict):
                    for k, v in body["node_data"].items():
                        if k not in _SERVER_OWNED_DATA_KEYS:
                            eff_data[k] = v
                m_label, is_paid = classify_node_model_paid({"type": ntype, "data": eff_data})
                if is_paid:
                    raise CanvasError(
                        400,
                        f"节点 {nid} 使用外部付费模型（{m_label}），请先向用户确认并以 confirm_paid=true 重试",
                    )

            # 若已有工单且 action=='generate' 且已有在途任务，且调用方未改动提示词/参数，直接附着去重（按 (job_id, slot_id) 精准匹配）
            existing_job_id = str((node.get("data") or {}).get("job_id") or "").strip()
            existing_slot_id = str((node.get("data") or {}).get("slot_id") or ("IMG1" if ntype == "image" else "S01")).strip()
            if existing_job_id:
                _check_not_caller_session_job(store.job_dir(existing_job_id), node_label=nid)
            if existing_job_id and action == "generate":
                in_flight = next(
                    (t for t in tasks.list_tasks(limit=100, job=existing_job_id) if _task_matches_slot(t, existing_slot_id)),
                    None,
                )
                if in_flight is not None:
                    _require_job_write(existing_job_id, actor, restricted, canvas_doc=doc)
                    cur_data = node.get("data") or {}
                    inc_data = body.get("node_data") if isinstance(body.get("node_data"), dict) else {}
                    same_draft = all(
                        (inc_data.get(k) == cur_data.get(k))
                        for k in ("draft_prompt", "dialogue_text", "model", "aspect", "duration")
                        if k in inc_data
                    )
                    valid_ids = {str(n.get("id") or "") for n in (doc.get("nodes") or [])}
                    node_types = {str(n.get("id") or ""): str(n.get("type") or "video") for n in (doc.get("nodes") or [])}
                    same_edges = ("edges" not in body or body["edges"] is None
                                  or _edges_semantic_equal(
                                      doc.get("edges") or [],
                                      _sanitize_edges(body["edges"], valid_node_ids=valid_ids, node_types=node_types),
                                  ))
                    if same_draft and same_edges:
                        _attach_caller_to_task(in_flight["id"])
                        slot_id = str(cur_data.get("slot_id") or ("IMG1" if ntype == "image" else "S01")).strip()
                        receipts[req_id] = {
                            "status": "started", "node_id": nid, "job_id": existing_job_id,
                            "slot_id": slot_id, "task_id": in_flight["id"],
                            "action": action, "created_at": now_ts(),
                        }
                        doc["receipts"] = _trim_receipts(receipts)
                        _write_canvas_doc(cid, doc)
                        hydrated = hydrate_node(node, actor, restricted, canvas_doc=doc)
                        return {
                            "ok": True,
                            "deduplicated": True,
                            "rev": int(doc.get("rev") or 1),
                            "job_id": existing_job_id,
                            "slot_id": slot_id,
                            "task_id": in_flight["id"],
                            "cropped": False,
                            "node": node,
                            "hydrated": hydrated,
                        }

            # 若带 node_data/edges/force_apply 或还没有工单，先按需应用（无改动为 no-op，busy Tier B 直接 409 不排队）
            has_existing_job = bool(existing_job_id)
            applied_rev: int | None = None
            applied_node: dict | None = None
            applied_hydrated: dict | None = None
            if (not has_existing_job or body.get("node_data") is not None
                    or body.get("edges") is not None or bool(body.get("force_apply"))):
                applied_res = _apply_node_locked(
                    cid, doc, nid, actor, restricted, body,
                    require_prompt=(action != "render"), allow_busy_queue=False,
                )
                cropped_any = bool(applied_res.get("cropped"))
                did_apply = not bool(applied_res.get("noop"))
                job_id = applied_res["job_id"]
                slot_id = applied_res["slot_id"]
                applied_rev = int(applied_res.get("rev") or doc.get("rev") or 1)
                applied_node = deepcopy(applied_res.get("node"))
                applied_hydrated = deepcopy(applied_res.get("hydrated"))
                applied_snapshot = (applied_hydrated or {}).get("applied")
            else:
                job_id = str((node.get("data") or {}).get("job_id") or "").strip()
                slot_id = str((node.get("data") or {}).get("slot_id") or ("IMG1" if ntype == "image" else "S01")).strip()
                _require_job_write(job_id, actor, restricted, canvas_doc=doc)
                applied_snapshot = hydrate_node(node, actor, restricted, canvas_doc=doc).get("applied")

            node_data = node.get("data") or {}
            eff_aspect = normalize_aspect(
                (applied_snapshot or {}).get("aspect") or node_data.get("aspect"), fallback="9:16"
            )
            if action == "render" and eff_aspect not in RENDERABLE_ASPECTS:
                raise CanvasError(400, f"当前画幅（{eff_aspect}）暂不支持整片渲染成片（仅支持 9:16 与 16:9），可直接使用已生成的单镜视频。")

            job_dir = store.job_dir(job_id)
            _check_not_caller_session_job(job_dir, node_label=nid)
            df = find_data_file(job_dir)
            if df is None or not df.is_file():
                raise CanvasError(404, f"工单 {job_id} 缺少画布文件")
            is_tier_a_job = _is_tier_a(doc, job_id, job_dir, df)

            linked_sids = _linked_sessions_for_job(
                job_id, actor, restricted, preferred_sid=str(node_data.get("session_id") or "").strip() or None
            )
            caller_sid = CALLER_SESSION.get()
            if caller_sid and caller_sid not in linked_sids and session_dir(caller_sid) is not None:
                linked_sids.insert(0, caller_sid)

            # 在释放画布锁前落盘 starting 占位回执，防止 check/submit 窗口内同 req_id 重复触发
            receipts[req_id] = {
                "status": "starting", "node_id": nid, "job_id": job_id,
                "slot_id": slot_id, "task_id": "", "action": action, "created_at": now_ts(),
            }
            doc["receipts"] = _trim_receipts(receipts)
            _write_canvas_doc(cid, doc)
            reserved_receipt = True

    if audio_launch is not None:
        return _launch_audio_node_worker(cid, nid, actor, restricted, req_id=req_id, prep=audio_launch)
    if smart_prep is not None:
        return _finish_smart_film_generate(cid, nid, actor, restricted, req_id=req_id, prep=smart_prep)

    is_image = ntype == "image"
    try:
        active_task = next(
            (t for t in tasks.list_tasks(limit=100, job=job_id) if _task_matches_slot(t, slot_id)),
            None,
        )
        ledger_busy = _slot_is_busy_in_ledger(job_dir, job_id, slot_id, is_image)

        if action == "generate" and active_task is not None:
            _attach_caller_to_task(active_task["id"])
            with _canvas_lock(cid):
                doc = _read_canvas_doc(cid)
                doc.setdefault("receipts", {})[req_id] = {
                    "status": "started", "node_id": nid, "job_id": job_id, "slot_id": slot_id,
                    "task_id": active_task["id"], "action": action, "created_at": now_ts(),
                }
                doc["receipts"] = _trim_receipts(doc["receipts"])
                _write_canvas_doc(cid, doc)
                node = next((n for n in (doc.get("nodes") or []) if n.get("id") == nid), None)
                hydrated = hydrate_node(node, actor, restricted, canvas_doc=doc) if node else {}
            reserved_receipt = False
            return {
                "ok": True,
                "deduplicated": True,
                "rev": int(doc.get("rev") or 1),
                "job_id": job_id,
                "slot_id": slot_id,
                "task_id": active_task["id"],
                "cropped": cropped_any,
                "node": node,
                "hydrated": hydrated,
            }

        if action == "regenerate" and (active_task is not None or ledger_busy):
            raise CanvasError(409, "该节点正在生成中，请等待当前任务完成后再重新生成")

        if action == "render" and active_task is not None and active_task.get("type") == "render":
            _attach_caller_to_task(active_task["id"])
            with _canvas_lock(cid):
                doc = _read_canvas_doc(cid)
                doc.setdefault("receipts", {})[req_id] = {
                    "status": "started", "node_id": nid, "job_id": job_id, "slot_id": slot_id,
                    "task_id": active_task["id"], "action": action, "created_at": now_ts(),
                }
                doc["receipts"] = _trim_receipts(doc["receipts"])
                _write_canvas_doc(cid, doc)
                node = next((n for n in (doc.get("nodes") or []) if n.get("id") == nid), None)
                hydrated = hydrate_node(node, actor, restricted, canvas_doc=doc) if node else {}
            reserved_receipt = False
            return {
                "ok": True,
                "deduplicated": True,
                "rev": int(doc.get("rev") or 1),
                "job_id": job_id,
                "slot_id": slot_id,
                "task_id": active_task["id"],
                "cropped": cropped_any,
                "node": node,
                "hydrated": hydrated,
            }

        # 无 LLM 直调：在当前执行者的 FsSandbox（sid="", bwrap=True）下执行 check -> 严格按节点槽位 submit -> start_generate
        _check_not_caller_session_job(df.resolve().parent, node_label=nid)
        sb = execution.for_file(df, user=actor, sid="", purpose="production", bwrap=True)
        handed_off = False
        try:
            try:
                with execution.job_lease(sb.job, sb.id, "generate"):
                    code, out = run_vk(["check", str(df)], timeout=180, sandbox=sb)
                    if code != 0:
                        raise CanvasError(422, f"画布校验未通过：\n{out[-2000:]}")
                    if is_image:
                        has_active_take = bool(store._slot_image_take(job_dir, job_id, slot_id))
                    else:
                        has_active_take = bool(store._slot_take(job_dir, job_id, slot_id)[0])

                    need_submit = True
                    submit_argv: list[str] = []
                    if action == "render":
                        need_submit = not has_active_take
                        if need_submit:
                            submit_argv = ["submit", str(df), "--shots-only", "--shots", slot_id]
                            if is_tier_a_job:
                                submit_argv.append("--skip-text-gate")
                    elif action == "regenerate":
                        if is_image:
                            submit_argv = ["submit", str(df), "--images-only", "--images", slot_id]
                        else:
                            submit_argv = ["submit", str(df), "--shots-only", "--shots", slot_id]
                            if is_tier_a_job:
                                submit_argv.append("--skip-text-gate")
                    else:  # action == "generate"
                        if is_image:
                            if not has_active_take or did_apply:
                                submit_argv = ["submit", str(df), "--images-only", "--images", slot_id]
                            elif is_tier_a_job:
                                submit_argv = ["submit", str(df), "--images-only"]
                            elif _active_take_prompt_differs(job_dir, job_id, slot_id, True, applied_snapshot):
                                submit_argv = ["submit", str(df), "--images-only", "--images", slot_id]
                            else:
                                need_submit = False
                        else:
                            if not has_active_take or did_apply:
                                submit_argv = ["submit", str(df), "--shots-only", "--shots", slot_id]
                                if is_tier_a_job:
                                    submit_argv.append("--skip-text-gate")
                            elif is_tier_a_job:
                                submit_argv = ["submit", str(df), "--shots-only", "--skip-text-gate"]
                            elif _active_take_prompt_differs(job_dir, job_id, slot_id, False, applied_snapshot):
                                submit_argv = ["submit", str(df), "--shots-only", "--shots", slot_id]
                            else:
                                need_submit = False

                    if need_submit and submit_argv and not (action == "generate" and ledger_busy):
                        code, out = run_vk(submit_argv, timeout=300, sandbox=sb)
                        if code != 0:
                            raise CanvasError(422, f"提交生成失败：\n{out[-2000:]}")
            except PermissionError as e:
                raise CanvasError(409, str(e))

            task = tasks.start_generate(
                job_id,
                df,
                session_ids=linked_sids,
                render=(action == "render"),
                tts=False,
                shots=([slot_id] if not is_image else None),
                execution_id=sb.id,
                borrowed=False,
            )
            handed_off = True
        except CanvasError:
            if not handed_off:
                execution.finish(sb.id, "failed")
            raise
        except PermissionError as e:
            if not handed_off:
                execution.finish(sb.id, "failed")
            raise CanvasError(409, str(e))
        except Exception as e:  # noqa: BLE001
            if not handed_off:
                execution.finish(sb.id, "failed")
            raise CanvasError(500, f"启动生成任务失败：{e}")
    except BaseException as exc:
        if reserved_receipt:
            _drop_starting_receipt(cid, req_id)
        if isinstance(exc, CanvasError) and applied_rev is not None:
            exc.payload.setdefault("current_rev", applied_rev)
            if applied_node is not None:
                exc.payload.setdefault("node", applied_node)
            if applied_hydrated is not None:
                exc.payload.setdefault("hydrated", applied_hydrated)
        raise

    store.note_job(job_dir)
    with _canvas_lock(cid):
        doc = _read_canvas_doc(cid)
        node = next((n for n in (doc.get("nodes") or []) if n.get("id") == nid), None)
        if node is not None:
            nd = node.setdefault("data", {})
            nd["last_task_id"] = task["id"]
            nd["last_task_summary"] = {
                "id": task["id"],
                "type": task.get("type"),
                "status": task.get("status"),
                "stage": task.get("stage"),
                "updated": task.get("updated"),
            }
        doc.setdefault("receipts", {})[req_id] = {
            "status": "started", "node_id": nid, "job_id": job_id, "slot_id": slot_id,
            "task_id": task["id"], "action": action, "created_at": now_ts(),
        }
        doc["receipts"] = _trim_receipts(doc["receipts"])
        doc["rev"] = int(doc.get("rev") or 1) + 1
        doc["updated_at"] = now_ts()
        _write_canvas_doc(cid, doc)
        hydrated = hydrate_node(node, actor, restricted, canvas_doc=doc) if node else {}

    return {
        "ok": True,
        "deduplicated": False,
        "rev": doc["rev"],
        "job_id": job_id,
        "slot_id": slot_id,
        "task_id": task["id"],
        "cropped": cropped_any,
        "node": node,
        "hydrated": hydrated,
    }


def pick_node_take(cid: str, nid: str, actor: str, restricted: bool, body: dict | None = None) -> dict[str, Any]:
    body = body or {}
    nid = _valid_nid(nid)
    tid = str(body.get("tid") or "").strip()
    if not tid or not _TID_RE.fullmatch(tid):
        raise CanvasError(400, "候选编号 tid 无效")

    doc = _read_canvas_doc(cid)
    _check_canvas_access(doc, actor, restricted)
    node = next((n for n in (doc.get("nodes") or []) if n.get("id") == nid), None)
    if node is None:
        raise CanvasError(404, "节点不存在")
    data = node.get("data") or {}
    job_id = str(data.get("job_id") or "").strip()
    if not job_id:
        raise CanvasError(400, "该节点尚未绑定工单")
    _require_job_write(job_id, actor, restricted, canvas_doc=doc)

    default_kind = (
        "audio" if node.get("type") == "audio"
        else ("image" if node.get("type") == "image" else "shot")
    )
    slot_kind = str(body.get("slot_kind") or default_kind).strip()
    if slot_kind not in ("shot", "image", "audio"):
        raise CanvasError(400, "slot_kind 只能是 shot、image 或 audio")

    job_dir = store.job_dir(job_id)
    _check_not_caller_session_job(job_dir, node_label=nid)
    if slot_kind == "audio":
        if node.get("type") != "audio":
            raise CanvasError(400, "只有音频节点支持 slot_kind='audio' 采纳候选")
        if not job_dir.is_dir():
            raise CanvasError(404, f"音频工单 {job_id} 不存在")
        marker_df = find_data_file(job_dir) or (job_dir / f"{job_id}.py")
        _check_not_caller_session_job(marker_df.resolve().parent, node_label=nid)
        sb = execution.for_file(marker_df, user=actor, sid="", purpose="production", bwrap=True)

        cur_audio_mode = str(data.get("audio_mode") or "bgm_library").strip()
        if cur_audio_mode not in ("bgm_generate", "tts"):
            raise CanvasError(400, "当前音频模式不支持切换生成候选版本")

        def _pick_audio_op() -> None:
            # 持有工单租约后再读改写 audio_slot.json，防止与后台生成线程并发丢写；不改写 node.data 也不推高 canvas rev
            slot_doc = _read_audio_slot(job_dir)
            takes_list = slot_doc.get("takes") or []
            picked = next((t for t in takes_list if str(t.get("tid") or "") == tid), None)
            if picked is None:
                raise CanvasError(404, f"找不到音频候选版本：{tid}")
            picked_mode = str(picked.get("mode") or "").strip()
            if picked_mode and picked_mode != cur_audio_mode:
                raise CanvasError(400, f"候选版本模式（{picked_mode}）与当前音频模式（{cur_audio_mode}）不匹配")
            slot_doc["active"] = tid
            slot_bytes = (json.dumps(slot_doc, ensure_ascii=False, indent=1) + "\n").encode("utf-8")
            sb.write_atomic(_audio_slot_path(job_dir), slot_bytes)

        try:
            execution.leased(_pick_audio_op, sb, "canvas")()
        except CanvasError:
            raise
        except PermissionError as e:
            raise CanvasError(409, str(e))
        except OSError as e:
            raise CanvasError(500, f"更新音频候选失败：{e}")
        hydrated = hydrate_node(node, actor, restricted, canvas_doc=doc)
        return {"ok": True, "hydrated": hydrated}

    slot_id = str(body.get("slot") or data.get("slot_id") or ("IMG1" if slot_kind == "image" else "S01")).strip()
    slot_id = _valid_slot(slot_id)

    df = find_data_file(job_dir)
    if df is None or not df.is_file():
        raise CanvasError(404, f"工单 {job_id} 缺少画布文件")

    _check_not_caller_session_job(df.resolve().parent, node_label=nid)
    sb = execution.for_file(df, user=actor, sid="", purpose="production", bwrap=True)
    argv = ["pick", str(df), slot_id, tid] + (["--images"] if slot_kind == "image" else [])

    def _op():
        return run_vk(argv, timeout=120, sandbox=sb)

    try:
        code, out = execution.leased(_op, sb, "canvas")()
    except PermissionError as e:
        raise CanvasError(409, str(e))
    if code != 0:
        raise CanvasError(422, f"采纳候选失败：{out[-600:]}")
    store.note_job(job_dir)
    hydrated = hydrate_node(node, actor, restricted, canvas_doc=doc)
    return {"ok": True, "hydrated": hydrated}


def open_node_chat(cid: str, nid: str, actor: str, restricted: bool) -> dict[str, Any]:
    nid = _valid_nid(nid)
    with _canvas_lock(cid):
        doc = _read_canvas_doc(cid)
        _check_canvas_access(doc, actor, restricted)
        node = next((n for n in (doc.get("nodes") or []) if n.get("id") == nid), None)
        if node is None:
            raise CanvasError(404, "节点不存在")
        data = node.setdefault("data", {})
        job_id = str(data.get("job_id") or "").strip()
        if job_id:
            _require_job_read(job_id, actor, restricted, canvas_doc=doc)

        existing_sid = str(data.get("session_id") or "").strip()
        owned_fn = _HOOKS.get("session_owned_by")
        if existing_sid and session_dir(existing_sid) is not None:
            if owned_fn and owned_fn(existing_sid, actor):
                return {
                    "ok": True,
                    "session_id": existing_sid,
                    "job_id": job_id,
                    "rev": int(doc.get("rev") or 1),
                }

        title = str(data.get("title") or doc.get("name") or job_id or "画布对话").strip()[:60]
        create_fn = _hook("create_session")
        sid = create_fn(actor, job_id or None, title)
        data["session_id"] = sid
        doc["rev"] = int(doc.get("rev") or 1) + 1
        doc["updated_at"] = now_ts()
        _write_canvas_doc(cid, doc)
        return {"ok": True, "session_id": sid, "job_id": job_id, "rev": doc["rev"]}


# ── 工单浏览与带入成片 ───────────────────────────────────────────────────

def _parse_job_ref(raw_ref: str) -> str:
    text = str(raw_ref or "").strip()
    if not text:
        raise CanvasError(400, "请输入工单号或工单链接")
    if text.startswith("@样本:"):
        tail = text.split(":", 1)[1].strip()
        m = _REF_JOB_RE.search(tail)
        if m:
            tok = m.group(0)
            return tok if sample_id_of(tok) else sample_token(tok)
    if "#/samples/" in text or "/samples/" in text:
        part = text.split("/samples/", 1)[1].split("?", 1)[0].split("#", 1)[0].strip("/")
        if part:
            tok = part if sample_id_of(part) else sample_token(part)
            if sample_id_of(tok):
                return tok
    if "#/jobs/" in text or "/jobs/" in text:
        part = text.split("/jobs/", 1)[1].split("?", 1)[0].split("#", 1)[0].strip("/")
        if part and _is_valid_job_id(part):
            return part
    m = _REF_JOB_RE.search(text)
    if m:
        return m.group(0)
    if _is_valid_job_id(text):
        return text
    raise CanvasError(400, f"无法识别工单号：{text[:80]}")


def _job_summary_item(job_id: str, d: Path) -> dict[str, Any] | None:
    if not d.is_dir():
        return None
    mf = read_json(d / "manifest.json")
    mf = mf if isinstance(mf, dict) else None
    published = bool(mf and mf.get("master"))
    cover_file: str | None = None
    aspect: str | None = None
    updated_at: float = 0.0
    title = common.data_file_title(d) or ""
    if mf:
        title = title or str(mf.get("title") or job_id)
        updated_at = _to_unix_ts(mf.get("updated"))
        cover_file = store._rel_to_job(d, mf.get("master"))
        sz = mf.get("size") if isinstance(mf.get("size"), dict) else {}
        if sz.get("width") and sz.get("height"):
            aspect = closest_aspect(sz["width"], sz["height"])
    else:
        title = title or store._design_title(d) or job_id
        st_active = store._last_active(d, job_id)
        if st_active:
            updated_at = float(st_active)
        # 找第一张可用的镜头视频或生成图作为封面
        shot_takes, img_takes = store.job_vault_takes(d, job_id)
        for s in shot_takes:
            tlist = s.get("takes") or []
            pick = next((t for t in tlist if t.get("active")), tlist[-1] if tlist else None)
            if pick:
                cover_file, _ = _resolve_take_rel_file(d, "video", s["slot"], pick)
                aspect = aspect or pick.get("aspect") or pick.get("ar")
                if cover_file:
                    break
        if not cover_file:
            for s in img_takes:
                tlist = s.get("takes") or []
                pick = next((t for t in tlist if t.get("active")), tlist[-1] if tlist else None)
                if pick:
                    cover_file, _ = _resolve_take_rel_file(d, "image", s["slot"], pick)
                    aspect = aspect or pick.get("aspect") or pick.get("ar")
                    if cover_file:
                        break
    return {
        "job_id": job_id,
        "title": title or job_id,
        "aspect": aspect or "9:16",
        "cover_file": cover_file,
        "published": published,
        "updated_at": updated_at or None,
        "has_parts": store.has_vk_parts(d),
    }


# 列表摘要（标题 / 封面 / 比例 / 最新时间）每条都要读 manifest、画布标题和 vault 候选，
# 共享盘上一条几十毫秒；「带入/展开工单」列表要过近百条快照条目 + 几百个自定义命名工单，
# 逐条串行就是几十秒。这里按目录指纹缓存（ceph 的 rctime 一次元数据操作覆盖整棵子树），
# 未命中时再用小线程池并发取——瓶颈是元数据延迟，不是 CPU。
_SUMMARY_CACHE: dict[str, tuple[Any, float, dict[str, Any] | None]] = {}
_SUMMARY_CACHE_LOCK = threading.Lock()
_SUMMARY_CACHE_TTL_S = 120.0
_SUMMARY_CACHE_FRESH_S = 10.0   # 刚校验过的摘要不必再查指纹（封面晚 10 秒可见无感）
_SUMMARY_CACHE_MAX = 4096
_SUMMARY_POOL = ThreadPoolExecutor(max_workers=16, thread_name_prefix="job-summary")
# 整份列表（同一 q/limit 的连续请求）：打开弹窗、改一字再改回去都直接复用，不在共享盘上重扫。
_LIST_CACHE: dict[tuple, tuple[float, dict[str, Any]]] = {}
_LIST_CACHE_TTL_S = 10.0
_LIST_CACHE_MAX = 64


def _job_summary_cached(job_id: str, d: Path) -> dict[str, Any] | None:
    """摘要缓存：指纹一致且未过期直接复用，否则重建。IO 失败当作没有这条。"""
    nowm = time.monotonic()
    with _SUMMARY_CACHE_LOCK:
        hit = _SUMMARY_CACHE.get(job_id)
    if hit is not None and nowm - hit[1] < _SUMMARY_CACHE_FRESH_S:
        return hit[2]
    try:
        fingerprint: Any = store._job_fingerprint(d)
    except OSError:
        return None
    if hit is not None and hit[0] == fingerprint:
        # ceph 的 rctime 覆盖整棵子树，指纹一致就是真没变；本地盘指纹只含四个文件（新 take 不进指纹），
        # 另加时间上限兜底，避免封面停在很久以前。
        if fingerprint[0] == "rctime" or nowm - hit[1] < _SUMMARY_CACHE_TTL_S:
            with _SUMMARY_CACHE_LOCK:
                _SUMMARY_CACHE[job_id] = (fingerprint, nowm, hit[2])
            return hit[2]
    try:
        item = _job_summary_item(job_id, d)
    except OSError:
        return None
    with _SUMMARY_CACHE_LOCK:
        if len(_SUMMARY_CACHE) >= _SUMMARY_CACHE_MAX:
            _SUMMARY_CACHE.clear()
        _SUMMARY_CACHE[job_id] = (fingerprint, nowm, item)
    return item


def _job_summaries(pairs: list[tuple[str, Path]]) -> list[tuple[str, dict[str, Any]]]:
    """并发取摘要，保持入参顺序；目录不存在/读取失败的条目跳过。"""
    if not pairs:
        return []

    def one(pair: tuple[str, Path]) -> tuple[str, dict[str, Any]] | None:
        job_id, d = pair
        try:
            if not d.is_dir():
                return None
            item = _job_summary_cached(job_id, d)
        except OSError:
            return None
        return (job_id, item) if item else None

    if len(pairs) == 1:
        row = one(pairs[0])
        return [row] if row else []
    try:
        rows = list(_SUMMARY_POOL.map(one, pairs))
    except RuntimeError:          # 线程池已关闭（进程收尾）：退回串行
        rows = [one(p) for p in pairs]
    return [r for r in rows if r is not None]


def list_accessible_jobs(actor: str, restricted: bool, *, q: str = "", limit: int = 24) -> dict[str, Any]:
    limit = max(1, min(100, int(limit or 24)))
    ql = str(q or "").strip().lower()
    key = (actor if restricted else "", bool(restricted), ql, limit)
    nowm = time.monotonic()
    with _SUMMARY_CACHE_LOCK:
        cached = _LIST_CACHE.get(key)
    if cached is not None and nowm - cached[0] < _LIST_CACHE_TTL_S:
        return {"items": list(cached[1]["items"])}
    result = _list_accessible_jobs_uncached(actor, restricted, ql=ql, limit=limit)
    with _SUMMARY_CACHE_LOCK:
        if len(_LIST_CACHE) >= _LIST_CACHE_MAX:
            _LIST_CACHE.clear()
        _LIST_CACHE[key] = (nowm, result)
    return {"items": list(result["items"])}


def _list_accessible_jobs_uncached(actor: str, restricted: bool, *, ql: str, limit: int) -> dict[str, Any]:
    items: list[dict[str, Any]] = []

    if restricted:
        allowed_ids = _actor_session_jobs(actor) | _actor_canvas_jobs(actor)
        pairs = [(jid, store.job_dir(jid)) for jid in sorted(allowed_ids, reverse=True)
                 if not sample_id_of(jid)]
        for _jid, item in _job_summaries(pairs):
            if ql and ql not in (item["title"] + " " + item["job_id"]).lower():
                continue
            items.append(item)
        items.sort(key=lambda x: (float(x.get("updated_at") or 0.0), x.get("job_id") or ""), reverse=True)
        return {"items": items[:limit]}

    # 开发者 / 生产账号：从工单快照检索，并补充顶层自定义命名的真实工单目录（如 ep01-*）
    browsed = store.jobs_browse(limit=max(limit * 4, 96), q=ql)["items"]
    seen: set[str] = set()
    browsed_pairs: list[tuple[str, Path]] = []
    for row in browsed:
        jid = str(row.get("job") or "").strip()
        if not jid or jid in seen:
            continue
        seen.add(jid)
        browsed_pairs.append((jid, store.job_dir(jid)))
    custom_pairs: list[tuple[str, Path]] = []
    try:
        for entry in os.scandir(common.JOBS_DIR):
            name = entry.name
            if name in seen or name.startswith(".") or is_job_name(name) or name in _RESERVED_JOB_DIRS:
                continue
            if not entry.is_dir(follow_symlinks=False) or not _is_valid_job_id(name):
                continue
            seen.add(name)
            custom_pairs.append((name, Path(entry.path)))
    except OSError:
        pass
    items.extend(item for _jid, item in _job_summaries(browsed_pairs))
    for _jid, item in _job_summaries(custom_pairs):
        if ql and ql not in (item["title"] + " " + item["job_id"]).lower():
            continue
        items.append(item)
    items.sort(key=lambda x: (float(x.get("updated_at") or 0.0), x.get("job_id") or ""), reverse=True)
    return {"items": items[:limit]}


def import_job(cid: str, actor: str, restricted: bool, body: dict | None = None) -> dict[str, Any]:
    body = body or {}
    doc = _read_canvas_doc(cid)
    _check_canvas_access(doc, actor, restricted)
    job_id = _parse_job_ref(str(body.get("ref") or ""))
    _require_job_read(job_id, actor, restricted, canvas_doc=doc)

    d = store.job_dir(job_id)
    if not d.is_dir():
        raise CanvasError(404, f"找不到工单 {job_id}，请确认工单号是否正确")

    summary = _job_summary_item(job_id, d) or {
        "job_id": job_id,
        "title": job_id,
        "aspect": "9:16",
        "has_parts": store.has_vk_parts(d),
    }
    synthetic_node = {
        "id": "_import_",
        "type": "film",
        "data": {"job_id": job_id, "slot_id": ""},
    }
    hydrated = hydrate_node(synthetic_node, actor, restricted, canvas_doc=doc)
    aspect = summary["aspect"]
    if hydrated.get("versions"):
        v0 = max(hydrated["versions"], key=_version_sort_key)
        if v0.get("width") and v0.get("height"):
            aspect = closest_aspect(v0["width"], v0["height"])
    elif (hydrated.get("applied") or {}).get("aspect"):
        aspect = normalize_aspect(hydrated["applied"]["aspect"], fallback=aspect)

    return {
        "ok": True,
        "job_id": job_id,
        "title": summary["title"],
        "aspect": aspect,
        "has_parts": bool(summary["has_parts"]),
        "hydrated": hydrated,
    }


# ── AudioNode：应用 / 异步 tts 生成 ──────────────────────────────

def _provider_name() -> str:
    """Use the local vk provider, which reads credentials from the environment."""
    return "local"


def _apply_audio_node_locked(cid: str, doc: dict, node: dict, actor: str,
                             restricted: bool) -> dict[str, Any]:
    data = node.setdefault("data", {})
    mode = str(data.get("audio_mode") or "bgm_library").strip()
    if mode not in ("bgm_library", "bgm_generate", "tts", "upload"):
        raise CanvasError(400, f"不支持的音频模式：{mode}")
    data["audio_mode"] = mode

    if mode == "bgm_library":
        bgm_id = str(data.get("bgm_id") or "").strip()
        if bgm_id:
            rec = _lookup_bgm_record(bgm_id)
            if rec:
                if rec.get("remote_url"):
                    data["remote_url"] = rec["remote_url"]
                if rec.get("duration") is not None:
                    data["audio_duration"] = rec["duration"]

    doc["rev"] = int(doc.get("rev") or 1) + 1
    doc["updated_at"] = now_ts()
    _write_canvas_doc(cid, doc)
    hydrated = hydrate_node(node, actor, restricted, canvas_doc=doc)
    return {
        "ok": True,
        "rev": doc["rev"],
        "apply_state": "applied",
        "noop": False,
        "job_id": str(data.get("job_id") or ""),
        "slot_id": "AUDIO1",
        "cropped": False,
        "node": node,
        "hydrated": hydrated,
    }


def _prepare_audio_generate_locked(cid: str, doc: dict, node: dict, actor: str, restricted: bool,
                                   body: dict, *, req_id: str, action: str,
                                   allow_paid: bool | None = None) -> dict[str, Any]:
    nid = str(node.get("id") or "")
    if action == "render":
        raise CanvasError(400, "音频节点不需要渲染成片")

    cur_rev = int(doc.get("rev") or 1)
    base_rev = body.get("base_rev")
    if base_rev is not None:
        try:
            base_rev = int(base_rev)
        except (TypeError, ValueError):
            raise CanvasError(400, "base_rev 必须是整数")
        if base_rev != cur_rev:
            hydrated = hydrate_canvas(doc, actor, restricted)
            raise CanvasError(409, {
                "conflict_type": "canvas_rev",
                "detail": "画布已在其他窗口更新，已保留你的本地草稿",
                "current_rev": cur_rev,
                "canvas": _public_canvas(doc, hydrated),
            })

    # 在修改 node_data/edges 前先检查是否有在途音频任务（避免 dedup 提前返回时落盘未升 rev 的草稿改动）
    caller_sid = CALLER_SESSION.get()
    with _AUDIO_TASKS_LOCK:
        live_ref = _AUDIO_TASKS.get((cid, nid))
        live = dict(live_ref or {})
        if live_ref is not None and live.get("status") in ("queued", "running") and caller_sid:
            live_ref.setdefault("caller_sids", set()).add(caller_sid)
    if live.get("status") in ("queued", "running"):
        if action == "regenerate":
            raise CanvasError(409, "该音频节点正在生成中，请等待当前任务完成后再重新生成")
        data_cur = node.get("data") or {}
        doc.setdefault("receipts", {})[req_id] = {
            "status": "started", "node_id": nid, "job_id": live.get("job_id") or str(data_cur.get("job_id") or ""),
            "slot_id": "AUDIO1", "task_id": live.get("id") or "", "action": action, "created_at": now_ts(),
        }
        doc["receipts"] = _trim_receipts(doc["receipts"])
        _write_canvas_doc(cid, doc)
        hydrated = hydrate_node(node, actor, restricted, canvas_doc=doc)
        return {
            "immediate": {
                "ok": True,
                "deduplicated": True,
                "rev": cur_rev,
                "job_id": str(data_cur.get("job_id") or ""),
                "slot_id": "AUDIO1",
                "task_id": live.get("id") or "",
                "cropped": False,
                "node": node,
                "hydrated": hydrated,
            }
        }

    if isinstance(body.get("node_data"), dict):
        merged = dict(node.get("data") or {})
        for k, v in body["node_data"].items():
            if k not in _SERVER_OWNED_DATA_KEYS:
                merged[k] = deepcopy(v)
        node["data"] = merged
    valid_ids = {str(n.get("id") or "") for n in (doc.get("nodes") or [])}
    node_types = {str(n.get("id") or ""): str(n.get("type") or "video") for n in (doc.get("nodes") or [])}
    if "edges" in body and body["edges"] is not None:
        doc["edges"] = _sanitize_edges(body["edges"], valid_node_ids=valid_ids, node_types=node_types)

    if allow_paid is False:
        m_label, is_paid = classify_node_model_paid(node)
        if is_paid:
            raise CanvasError(
                400,
                f"节点 {nid} 使用外部付费模型（{m_label}），请先向用户确认并以 confirm_paid=true 重试",
            )

    data = node.setdefault("data", {})
    mode = str(data.get("audio_mode") or "bgm_generate").strip()
    if mode not in ("bgm_generate", "tts"):
        raise CanvasError(400, f"音频模式「{mode}」无需 AI 生成（仅 AI 作曲 bgm_generate 或 AI 配音 tts 支持生成）")

    # 校验上游 audio_ref 连线（Suno cover/extend 或 qwen3 参考音频）
    nodes_by_id = {str(n.get("id") or ""): n for n in (doc.get("nodes") or [])}
    in_audio_edges = [
        e for e in (doc.get("edges") or [])
        if e.get("target") == nid and e.get("targetHandle") == "audio_ref"
    ]
    if len(in_audio_edges) > 1:
        raise CanvasError(400, "音频参考端口最多连接 1 个上游音频节点")
    upstream_audio_file: str | None = None
    upstream_audio_url: str | None = None
    upstream_trusted_url = False
    if in_audio_edges:
        sn = nodes_by_id.get(str(in_audio_edges[0].get("source") or ""))
        if sn is not None:
            ainfo = _resolve_audio_node_for_smart_film(sn, actor, restricted, doc)
            upstream_audio_file = ainfo.get("audio_file")
            upstream_audio_url = ainfo.get("remote_url")
            upstream_trusted_url = bool(ainfo.get("trusted_url"))
            if not upstream_audio_file and not upstream_audio_url:
                stitle = str((sn.get("data") or {}).get("title") or sn.get("id") or "上游音频")
                raise CanvasError(400, f"上游音频节点「{stitle}」还没有可用音频")
            if upstream_audio_file:
                p_ref = _verified_media_path(upstream_audio_file)
                _require_media_path_access(p_ref, cid, actor, restricted, canvas_doc=doc)

    prompt = str(data.get("draft_prompt") or "").strip()
    params: dict[str, Any] = {"mode": mode, "prompt": prompt}

    if mode == "bgm_generate":
        raise CanvasError(400, "AI music generation is not available in this build; pick from the BGM library or upload audio")
        has_ref = bool(upstream_audio_file or upstream_audio_url)
        checked_ref_url: str | None = None
        if upstream_audio_url:
            if upstream_trusted_url or _is_safe_remote_audio_url(upstream_audio_url, doc=doc):
                _pinned_public_target(upstream_audio_url)
                checked_ref_url = upstream_audio_url
            elif not upstream_audio_file:
                raise CanvasError(403, "上游参考音频地址不在允许范围内，已拒绝作为作曲参考")
        if not prompt and not has_ref:
            raise CanvasError(400, "请填写音乐风格描述（style prompt）再生成")
        raw_model = str(data.get("music_model") or "").strip()
        if raw_model and not re.fullmatch(r"[A-Za-z0-9_.:-]{1,64}", raw_model):
            raise CanvasError(400, f"音乐模型名无效：{raw_model[:40]}")
        instrumental = data.get("instrumental", True) is not False
        lyrics = str(data.get("lyrics") or "").strip()
        if not instrumental and not lyrics and not has_ref:
            raise CanvasError(400, "非纯音乐模式请填写歌词，或切换为纯音乐（instrumental）")
        if raw_model.lower() == "acestep" and has_ref:
            raise CanvasError(400, "ACE-Step 模型不支持音频参考（cover/extend），请切换为 Suno 或断开上游音频连线")
        try:
            dur = float(data.get("duration") if data.get("duration") is not None else 30.0)
        except (TypeError, ValueError):
            raise CanvasError(400, "音乐时长无效")
        min_dur = 10.0 if has_ref else 5.0
        max_dur = 360.0 if has_ref else 240.0
        if not math.isfinite(dur) or dur < min_dur or dur > max_dur:
            raise CanvasError(400, f"AI 作曲时长需要在 {int(min_dur)} 到 {int(max_dur)} 秒之间")
        vocal_gender = str(data.get("vocal_gender") or "").strip().lower()
        if vocal_gender not in ("", "m", "f"):
            vocal_gender = ""
        params.update({
            "music_model": raw_model,
            "instrumental": instrumental,
            "lyrics": lyrics,
            "duration": dur,
            "vocal_gender": vocal_gender,
            "ref_audio_file": upstream_audio_file,
            "ref_audio_url": checked_ref_url,
        })
    else:  # tts
        if not prompt:
            raise CanvasError(400, "请填写配音文案再生成")
        engine = str(data.get("tts_engine") or "volcano").strip().lower()
        if engine not in ("volcano", "qwen3"):
            raise CanvasError(400, f"不支持的配音引擎：{engine}（可选 volcano / qwen3）")
        try:
            speed = float(data.get("tts_speed") if data.get("tts_speed") is not None else 1.0)
        except (TypeError, ValueError):
            raise CanvasError(400, "配音语速无效")
        if not math.isfinite(speed) or speed < 0.5 or speed > 2.0:
            raise CanvasError(400, "配音语速需要在 0.5 到 2.0 之间")
        voice_type = str(data.get("voice_type") or "").strip()
        persona_id = str(data.get("persona_id") or "").strip()
        if engine == "volcano":
            if not voice_type:
                voice_type = "BV701_streaming"
                data["voice_type"] = voice_type
            if not re.fullmatch(r"[A-Za-z0-9_.:-]{2,96}", voice_type):
                raise CanvasError(400, f"音色 ID 格式无效：{voice_type[:40]}")
        else:
            if not persona_id and not upstream_audio_file:
                raise CanvasError(400, "qwen3 复刻配音需要选择人设 ID（persona_id）或连接上游音频作为参考")
            if persona_id and not re.fullmatch(r"[A-Za-z0-9_-]{2,64}", persona_id):
                raise CanvasError(400, f"人设编号无效：{persona_id[:40]}")
        params.update({
            "tts_engine": engine,
            "voice_type": voice_type,
            "persona_id": persona_id,
            "tts_speed": speed,
            "ref_audio_file": upstream_audio_file,
        })

    job_id = str(data.get("job_id") or "").strip()
    if not job_id:
        job_id = _allocate_canvas_job_id()
        job_dir = common.JOBS_DIR / job_id
        job_dir.mkdir(parents=True, exist_ok=True)
        doc.setdefault("jobs", {})[job_id] = {
            "owner": actor,
            "tier": "audio",
            "created_at": now_ts(),
        }
        try:
            execution.save_job_owner(job_id, actor)
        except (PermissionError, OSError):
            pass
        data["job_id"] = job_id
        data["slot_id"] = "AUDIO1"
    else:
        _require_job_write(job_id, actor, restricted, canvas_doc=doc)
        job_dir = store.job_dir(job_id)
        _check_not_caller_session_job(job_dir, node_label=nid)
        if not job_dir.is_dir():
            job_dir.mkdir(parents=True, exist_ok=True)
        data["slot_id"] = "AUDIO1"

    task_id = f"aud-{secrets.token_hex(6)}"
    stage_txt = "正在提交 AI 作曲…" if mode == "bgm_generate" else "正在合成 AI 配音…"
    data["last_task_id"] = task_id
    data["last_task_summary"] = {
        "id": task_id,
        "type": "audio",
        "status": "running",
        "stage": stage_txt,
        "updated": now_ts(),
    }
    doc.setdefault("receipts", {})[req_id] = {
        "status": "starting", "node_id": nid, "job_id": job_id,
        "slot_id": "AUDIO1", "task_id": task_id, "action": action, "created_at": now_ts(),
    }
    doc["receipts"] = _trim_receipts(doc["receipts"])
    doc["rev"] = cur_rev + 1
    doc["updated_at"] = now_ts()
    _write_canvas_doc(cid, doc)
    cancel_ev = threading.Event()
    # 释放 canvas.lock 前立即发布 running 态，消除并发双发窗口
    _update_audio_task_state(
        cid, nid, task_id, job_id, status="running", stage=stage_txt,
        caller_sid=caller_sid, cancel_ev=cancel_ev,
    )

    return {
        "job_id": job_id,
        "job_dir": job_dir,
        "task_id": task_id,
        "stage": stage_txt,
        "params": params,
        "rev": doc["rev"],
        "cancel_ev": cancel_ev,
        "caller_sid": caller_sid,
        "caller_session_job": CALLER_SESSION_JOB.get(),
    }


def _update_audio_task_state(cid: str, nid: str, task_id: str, job_id: str, *,
                             status: str, stage: str, error: str | None = None,
                             caller_sid: str = "",
                             cancel_ev: threading.Event | None = None) -> None:
    with _AUDIO_TASKS_LOCK:
        prev = _AUDIO_TASKS.get((cid, nid)) or {}
        prev_sids = set(prev.get("caller_sids") or set()) if prev.get("id") == task_id else set()
        if caller_sid:
            prev_sids.add(caller_sid)
        eff_ev = cancel_ev if cancel_ev is not None else (prev.get("cancel_ev") if prev.get("id") == task_id else None)
        _AUDIO_TASKS[(cid, nid)] = {
            "id": task_id,
            "cid": cid,
            "nid": nid,
            "job_id": job_id,
            "status": status,
            "stage": stage,
            "error": error,
            "caller_sids": prev_sids,
            "cancel_ev": eff_ev,
            "updated": now_ts(),
        }
        if len(_AUDIO_TASKS) > 500:
            stale_keys = sorted(
                [k for k, v in _AUDIO_TASKS.items() if v.get("status") not in ("queued", "running")],
                key=lambda k: float(_AUDIO_TASKS[k].get("updated") or 0.0),
            )
            for old_k in stale_keys[:len(_AUDIO_TASKS) - 400]:
                _AUDIO_TASKS.pop(old_k, None)


def _stage_ref_audio_for_sandbox(raw_file: str, job_dir: Path, sb, *,
                                 cid: str = "", actor: str = "", restricted: bool = False,
                                 canvas_doc: dict | None = None) -> Path:
    """将上游音频经归属校验与 O_NOFOLLOW 读取后通过 sb.write_atomic 暂存到 <job_dir>/assets/，确保 headless bwrap 可读。"""
    src, raw = _open_verified_media_bytes(
        raw_file, cid=cid, actor=actor, restricted=restricted,
        max_bytes=MAX_AUDIO_UPLOAD_BYTES, canvas_doc=canvas_doc,
    )
    ext = src.suffix.lower() if src.suffix.lower() in _AUDIO_ALLOWED_EXTS else ".wav"
    sha12 = hashlib.sha256(raw).hexdigest()[:12]
    dst = job_dir / "assets" / f"ref_{sha12}{ext}"
    sb.write_atomic(dst, raw)
    return dst


def _run_audio_node_worker(cid: str, nid: str, actor: str, restricted: bool, *,
                           req_id: str, job_id: str, job_dir: Path, task_id: str,
                           params: dict[str, Any],
                           cancel_ev: threading.Event | None = None,
                           caller_sid: str = "",
                           caller_session_job: str = "") -> None:
    mode = str(params["mode"])
    marker_df = job_dir / f"{job_id}.py"
    c_tok = CALLER_SESSION.set(caller_sid) if caller_sid else None
    j_tok = CALLER_SESSION_JOB.set(caller_session_job) if caller_session_job else None
    try:
        with _actor_context(actor):
            _run_audio_node_worker_inner(
                cid, nid, actor, restricted, req_id=req_id, job_id=job_id,
                job_dir=job_dir, task_id=task_id, params=params,
                mode=mode, marker_df=marker_df, cancel_ev=cancel_ev,
            )
    finally:
        if j_tok is not None:
            CALLER_SESSION_JOB.reset(j_tok)
        if c_tok is not None:
            CALLER_SESSION.reset(c_tok)


def _run_audio_node_worker_inner(cid: str, nid: str, actor: str, restricted: bool, *,
                                 req_id: str, job_id: str, job_dir: Path, task_id: str,
                                 params: dict[str, Any], mode: str, marker_df: Path,
                                 cancel_ev: threading.Event | None = None) -> None:
    sb = None
    exec_status = "failed"
    try:
        if cancel_ev is not None and cancel_ev.is_set():
            raise RuntimeError("会话已停止，音频生成已取消")
        _check_not_caller_session_job(marker_df.resolve().parent, node_label=nid)
        sb = execution.for_file(marker_df, user=actor, sid="", purpose="production", bwrap=True)
        with execution.job_lease(sb.job, sb.id, "audio"):
            if cancel_ev is not None and cancel_ev.is_set():
                raise RuntimeError("会话已停止，音频生成已取消")
            if mode == "bgm_generate":
                _update_audio_task_state(cid, nid, task_id, job_id, status="running", stage="AI 作曲生成中…")
                # 按任务隔离输出目录，避免并发或历史 *.meta.json 串读
                out_dir = job_dir / "音乐" / task_id
                argv = ["bgmgen", "--variants", "1", "--max-wait", "900", "--out-dir", str(out_dir)]
                music_model = str(params.get("music_model") or "").strip()
                if music_model:
                    argv += ["--model", music_model]
                if params.get("prompt"):
                    argv += ["--style", str(params["prompt"])]
                lyrics_str = str(params.get("lyrics") or "").strip()
                if params.get("instrumental", True):
                    argv.append("--instrumental")
                elif lyrics_str:
                    lyrics_path = out_dir / f"lyrics_{task_id}.txt"
                    sb.write_atomic(lyrics_path, (lyrics_str + "\n").encode("utf-8"))
                    argv += ["--lyrics", str(lyrics_path)]
                argv += ["--duration", str(int(round(float(params.get("duration") or 30.0))))]
                ref_file = params.get("ref_audio_file")
                ref_url = params.get("ref_audio_url")
                if ref_url:
                    argv += ["--ref-audio", str(ref_url), "--ref-mode", "cover"]
                elif ref_file:
                    cur_doc = _read_canvas_doc(cid) if restricted else None
                    staged = _stage_ref_audio_for_sandbox(
                        str(ref_file), job_dir, sb,
                        cid=cid, actor=actor, restricted=restricted, canvas_doc=cur_doc,
                    )
                    argv += ["--ref-audio", str(staged), "--ref-mode", "cover"]
                if params.get("vocal_gender") and not params.get("instrumental", True):
                    argv += ["--vocal-gender", str(params["vocal_gender"])]

                code, out = run_vk(argv, timeout=960, stop_ev=cancel_ev, sandbox=sb)
                if cancel_ev is not None and cancel_ev.is_set():
                    raise RuntimeError("会话已停止，音频生成已取消")
                if code != 0:
                    raise RuntimeError(f"AI 作曲失败：{(out or '')[-800:]}")

                metas = sorted(out_dir.glob("*.meta.json"), key=lambda p: p.stat().st_mtime_ns, reverse=True) if out_dir.is_dir() else []
                meta = read_json(metas[0]) if metas else None
                if not isinstance(meta, dict):
                    raise RuntimeError("AI 作曲未产出有效的元数据文件（*.meta.json）")
                remote_url = str(meta.get("file") or "").strip() or None
                local_file_rel: str | None = None
                audio_sha = ""
                dur_val: float | None = None
                if meta.get("duration") is not None:
                    try:
                        dur_val = round(float(meta["duration"]), 3)
                    except (TypeError, ValueError):
                        dur_val = None

                # 安全下载/缓存 MP3 到同源 uploads/canvas-<cid>/ 供波形与 <audio> 播放
                if remote_url and remote_url.startswith(("http://", "https://")):
                    _update_audio_task_state(cid, nid, task_id, job_id, status="running", stage="正在缓存音乐到本地…")
                    raw_bytes, fname = _download_remote_audio_bytes(remote_url, trusted_internal=True)
                    dst, probed_dur, audio_sha, _ext = _validate_and_store_audio_bytes(
                        cid, raw_bytes, filename=fname, prefix="bgm",
                    )
                    local_file_rel = rel(dst)
                    dur_val = probed_dur or dur_val
                else:
                    audio_cands = sorted(
                        [p for p in out_dir.iterdir() if p.is_file() and p.suffix.lower() in _AUDIO_ALLOWED_EXTS],
                        key=lambda p: p.stat().st_mtime_ns, reverse=True,
                    ) if out_dir.is_dir() else []
                    if audio_cands:
                        raw_bytes = _read_regular_bytes_nofollow(audio_cands[0], max_bytes=MAX_AUDIO_UPLOAD_BYTES)
                        dst, probed_dur, audio_sha, ext = _validate_and_store_audio_bytes(
                            cid, raw_bytes, filename=audio_cands[0].name, prefix="bgm",
                        )
                        local_file_rel = rel(dst)
                        dur_val = probed_dur or dur_val
                        if not remote_url:
                            remote_url = _try_store_remote_audio(raw_bytes, ext, actor=actor)
                if not local_file_rel and not remote_url:
                    raise RuntimeError("AI 作曲结果缺少可播放的音频文件与远程地址")

                tid = (audio_sha[:12] if audio_sha else secrets.token_hex(6))
                model_used = str(meta.get("model") or music_model or "suno")
                take_entry = {
                    "tid": tid,
                    "file": local_file_rel,
                    "remote_url": remote_url,
                    "mode": "bgm_generate",
                    "prompt": str(params.get("prompt") or ""),
                    "model": model_used,
                    "duration": dur_val,
                    "sha256": audio_sha or None,
                    "created_at": now_ts(),
                }
            else:  # tts
                _update_audio_task_state(cid, nid, task_id, job_id, status="running", stage="AI 配音合成中…")
                out_dir = job_dir / "配音"
                out_wav = out_dir / f"tts_{task_id}.wav"
                engine = str(params.get("tts_engine") or "volcano")
                argv = ["tts", "--engine", engine, "--text", str(params["prompt"]),
                        "--speed", f"{float(params.get('tts_speed') or 1.0):g}",
                        "-o", str(out_wav), "--no-verify"]
                if engine == "volcano":
                    argv += ["--voice-type", str(params["voice_type"])]
                else:
                    if params.get("persona_id"):
                        argv += ["--voice", str(params["persona_id"])]
                    elif params.get("ref_audio_file"):
                        cur_doc = _read_canvas_doc(cid) if restricted else None
                        staged = _stage_ref_audio_for_sandbox(
                            str(params["ref_audio_file"]), job_dir, sb,
                            cid=cid, actor=actor, restricted=restricted, canvas_doc=cur_doc,
                        )
                        argv += ["--ref", str(staged)]

                code, out = run_vk(argv, timeout=300, stop_ev=cancel_ev, sandbox=sb)
                if cancel_ev is not None and cancel_ev.is_set():
                    raise RuntimeError("会话已停止，音频生成已取消")
                if code != 0:
                    raise RuntimeError(f"AI 配音失败：{(out or '')[-800:]}")
                safe_wav = _confined_regular_path(out_wav, [job_dir])
                if safe_wav is None:
                    raise RuntimeError("AI 配音未生成有效的音频输出文件")
                wav_bytes = _read_regular_bytes_nofollow(safe_wav, max_bytes=MAX_AUDIO_UPLOAD_BYTES)
                dst, dur_val, audio_sha, ext = _validate_and_store_audio_bytes(
                    cid, wav_bytes, filename=out_wav.name, prefix="tts",
                )
                local_file_rel = rel(dst)
                remote_url = _try_store_remote_audio(wav_bytes, ext, actor=actor)
                tid = audio_sha[:12]
                take_entry = {
                    "tid": tid,
                    "file": local_file_rel,
                    "remote_url": remote_url,
                    "mode": "tts",
                    "prompt": str(params.get("prompt") or ""),
                    "model": f"{engine}:{params.get('voice_type') or params.get('persona_id') or 'ref'}",
                    "duration": dur_val,
                    "sha256": audio_sha,
                    "created_at": now_ts(),
                }

            if cancel_ev is not None and cancel_ev.is_set():
                raise RuntimeError("会话已停止，音频生成已取消")

            # 经沙箱原子写入 <job_dir>/.vk/audio_slot.json（生成结果只存于 slot，不篡改用户可编辑的 node.data）
            slot_doc = _read_audio_slot(job_dir)
            takes_list = [t for t in (slot_doc.get("takes") or []) if str(t.get("tid") or "") != take_entry["tid"]]
            take_entry["attempt"] = len(takes_list) + 1
            takes_list.append(take_entry)
            new_slot = {"active": take_entry["tid"], "takes": takes_list}
            sb.write_atomic(
                _audio_slot_path(job_dir),
                (json.dumps(new_slot, ensure_ascii=False, indent=1) + "\n").encode("utf-8"),
            )
            exec_status = "done"

        # 持画布锁仅更新服务端权威任务摘要（不修改 node.data.{audio_file, remote_url, ...}，保证前端 CAS 无误冲突）
        with _canvas_lock(cid):
            doc = _read_canvas_doc(cid)
            n = next((x for x in (doc.get("nodes") or []) if x.get("id") == nid), None)
            if n is not None:
                nd = n.setdefault("data", {})
                nd["last_task_id"] = task_id
                nd["last_task_summary"] = {
                    "id": task_id,
                    "type": "audio",
                    "status": "done",
                    "stage": "生成完成",
                    "updated": now_ts(),
                }
            recs = doc.setdefault("receipts", {})
            if req_id in recs:
                recs[req_id]["status"] = "done"
            doc["rev"] = int(doc.get("rev") or 1) + 1
            doc["updated_at"] = now_ts()
            _write_canvas_doc(cid, doc)
        _update_audio_task_state(cid, nid, task_id, job_id, status="done", stage="生成完成")
    except Exception as exc:  # noqa: BLE001
        err_msg = str(exc)[:1000] or "音频生成失败"
        _update_audio_task_state(cid, nid, task_id, job_id, status="failed", stage="生成失败", error=err_msg)
        try:
            with _canvas_lock(cid):
                doc = _read_canvas_doc(cid)
                n = next((x for x in (doc.get("nodes") or []) if x.get("id") == nid), None)
                if n is not None:
                    nd = n.setdefault("data", {})
                    nd["last_task_id"] = task_id
                    nd["last_task_summary"] = {
                        "id": task_id,
                        "type": "audio",
                        "status": "failed",
                        "stage": "生成失败",
                        "error": err_msg,
                        "updated": now_ts(),
                    }
                recs = doc.get("receipts")
                if isinstance(recs, dict) and req_id in recs:
                    recs[req_id]["status"] = "failed"
                doc["rev"] = int(doc.get("rev") or 1) + 1
                doc["updated_at"] = now_ts()
                _write_canvas_doc(cid, doc)
        except Exception:  # noqa: BLE001
            pass
    finally:
        if sb is not None:
            try:
                execution.finish(sb.id, exec_status)
            except Exception:  # noqa: BLE001
                pass


def _launch_audio_node_worker(cid: str, nid: str, actor: str, restricted: bool, *,
                              req_id: str, prep: dict[str, Any]) -> dict[str, Any]:
    job_id = prep["job_id"]
    job_dir = prep["job_dir"]
    task_id = prep["task_id"]
    params = prep["params"]
    cancel_ev = prep.get("cancel_ev")
    caller_sid = str(prep.get("caller_sid") or "")
    caller_session_job = str(prep.get("caller_session_job") or "")

    t = threading.Thread(
        target=_run_audio_node_worker,
        args=(cid, nid, actor, restricted),
        kwargs={
            "req_id": req_id,
            "job_id": job_id,
            "job_dir": job_dir,
            "task_id": task_id,
            "params": params,
            "cancel_ev": cancel_ev,
            "caller_sid": caller_sid,
            "caller_session_job": caller_session_job,
        },
        name=f"canvas-audio-{task_id}",
        daemon=True,
    )
    try:
        t.start()
    except Exception as exc:  # noqa: BLE001
        _update_audio_task_state(cid, nid, task_id, job_id, status="failed", stage="启动失败", error=str(exc)[:400])
        _drop_starting_receipt(cid, req_id)
        raise CanvasError(500, f"启动音频生成线程失败：{exc}")

    with _canvas_lock(cid):
        doc = _read_canvas_doc(cid)
        recs = doc.setdefault("receipts", {})
        if req_id in recs and recs[req_id].get("status") == "starting":
            recs[req_id]["status"] = "started"
            _write_canvas_doc(cid, doc)
        node = next((n for n in (doc.get("nodes") or []) if n.get("id") == nid), None)
        hydrated = hydrate_node(node, actor, restricted, canvas_doc=doc) if node else {}
        rev = int(doc.get("rev") or 1)

    return {
        "ok": True,
        "deduplicated": False,
        "rev": rev,
        "job_id": job_id,
        "slot_id": "AUDIO1",
        "task_id": task_id,
        "cropped": False,
        "node": node,
        "hydrated": hydrated,
    }


# ── SmartFilmNode：零重费多镜头工单编译器与渲染通道 ────────────────────────

def _trim_video_bytes(src_path: Path, start_s: float | None, end_s: float | None) -> bytes:
    """在临时目录用 ffmpeg 裁切镜头片段，绝不让 ffmpeg 直接写入工单目录。"""
    cmd = ["ffmpeg", "-v", "error", "-y"]
    if start_s is not None and start_s > 0:
        cmd += ["-ss", f"{start_s:.4f}"]
    cmd += ["-i", str(src_path)]
    if end_s is not None:
        span = end_s - (start_s or 0.0)
        if span <= 0.1:
            raise CanvasError(400, "镜头裁切区间至少需要 0.1 秒")
        cmd += ["-t", f"{span:.4f}"]
    with tempfile.TemporaryDirectory(prefix="vk_canvas_trim_") as td:
        out_mp4 = Path(td) / "trimmed.mp4"
        full_cmd = [
            *cmd, "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
            str(out_mp4),
        ]
        res = subprocess.run(full_cmd, capture_output=True, text=True, timeout=180, env=_vk_child_env())
        if res.returncode != 0 or not out_mp4.is_file() or out_mp4.stat().st_size == 0:
            raise CanvasError(422, f"裁切镜头片段失败：{(res.stderr or '')[-500:]}")
        return out_mp4.read_bytes()


def _render_smart_film_project(*, title: str, film_aspect: str,
                               shots_spec: list[dict[str, Any]],
                               bgm_assets: list[str], bgm_level_dbfs: float,
                               vo_asset: str | None,
                               keep_source_audio: bool,
                               subtitles_enabled: bool, subtitle_style: str,
                               trim_breath: bool) -> str:
    w, h = RENDER_DIMS[film_aspect]
    safe_title = (title or "智能成片")[:60]
    imports = ["AudioPlan", "EditPlan", "GenPlan", "Project", "RenderPlan", "Shot", "SubtitlePolicy"]
    need_shot_at = bool(vo_asset) or len(bgm_assets) > 1
    if bgm_assets:
        imports.append("BgmCue")
    if vo_asset:
        imports.append("Sfx")
    if need_shot_at:
        imports.append("shot_at")

    bgm_lines: list[str] = []
    if len(bgm_assets) == 1:
        bgm_lines.append(
            f"            BgmCue(asset={bgm_assets[0]!r}, start='head', end='tail', "
            f"level_dbfs={bgm_level_dbfs:g}, loop=True),"
        )
    elif len(bgm_assets) > 1:
        # 多条 BGM 按镜头顺序切分无重叠段，避免整片叠播互相打架
        n_shots = len(shots_spec)
        k = len(bgm_assets)
        for idx, asset in enumerate(bgm_assets):
            s_idx = (idx * n_shots) // k
            e_idx = ((idx + 1) * n_shots) // k
            start_expr = "'head'" if idx == 0 else f"shot_at({shots_spec[s_idx]['slot_id']!r}, 'start')"
            end_expr = "'tail'" if idx == k - 1 else f"shot_at({shots_spec[e_idx]['slot_id']!r}, 'start')"
            bgm_lines.append(
                f"            BgmCue(asset={asset!r}, start={start_expr}, end={end_expr}, "
                f"level_dbfs={bgm_level_dbfs:g}, loop=True),"
            )

    audio_expr = (
        "AudioPlan(\n"
        f"        keep_source_audio={keep_source_audio!r},\n"
        "        bgm=[\n"
        + "\n".join(bgm_lines)
        + "\n        ],\n    )"
        if bgm_lines else f"AudioPlan(keep_source_audio={keep_source_audio!r})"
    )

    sfx_block = ""
    if vo_asset:
        first_slot = shots_spec[0]["slot_id"]
        sfx_block = (
            "    sfx=[\n"
            f"        Sfx(id='vo_narration', asset={vo_asset!r}, "
            f"at=shot_at({first_slot!r}, 'start'), align='start', gain=1.0),\n"
            "    ],\n"
        )

    shot_blocks: list[str] = []
    for sp in shots_spec:
        lines = [
            f"            id={sp['slot_id']!r},",
            f"            source={sp['source']!r},",
        ]
        if sp.get("mute"):
            lines.append("            mute=True,")
        if sp.get("text"):
            lines.append(f"            text={sp['text']!r},")
            lines.append("            voice='native',")
        if sp.get("transition_out"):
            lines.append(f"            transition_out={sp['transition_out']!r},")
        shot_blocks.append("        Shot(\n" + "\n".join(lines) + "\n        ),")

    any_dialogue = any(bool(sp.get("text")) for sp in shots_spec)
    eff_subs = bool(subtitles_enabled and any_dialogue)
    eff_trim_breath = bool(trim_breath and any_dialogue)
    doc_literal = repr(f"{safe_title} —— 智能成片（多镜头零重费合成工单）。")

    src = (
        f"{doc_literal}\n"
        "from videokit.model import (\n"
        f"    {', '.join(imports)},\n"
        ")\n\n"
        "PROJECT = Project(\n"
        f"    title={safe_title!r},\n"
        f"    render=RenderPlan(width={w}, height={h}, fps=24, transition_frames=8),\n"
        f"    gen=GenPlan(aspect={film_aspect!r}, lora=False),\n"
        f"    audio={audio_expr},\n"
        f"{sfx_block}"
        f"    subtitle=SubtitlePolicy(enabled={eff_subs!r}, style={subtitle_style!r}),\n"
        f"    edit=EditPlan(trim_breath={eff_trim_breath!r}),\n"
        "    shots=[\n"
        + "\n".join(shot_blocks)
        + "\n    ],\n"
        ")\n"
    )
    return _assert_clean_generated_python(src)


def _validate_and_collect_smart_film(doc: dict, node: dict, actor: str, restricted: bool, *,
                                     require_all_ready: bool = False) -> dict[str, Any]:
    """校验 SmartFilmNode 的上游镜头/BGM/旁白和包装参数（纯读，不写盘）。"""
    nid = str(node.get("id") or "")
    data = node.get("data") or {}
    nodes_by_id = {str(n.get("id") or ""): n for n in (doc.get("nodes") or [])}
    edges = doc.get("edges") or []

    film_aspect = normalize_aspect(data.get("film_aspect"), fallback="9:16")
    if film_aspect not in RENDERABLE_ASPECTS:
        raise CanvasError(400, f"智能成片画幅仅支持 9:16 或 16:9（当前：{film_aspect}）")
    transition = str(data.get("transition") or "").strip()
    if transition not in _VALID_TRANSITIONS:
        raise CanvasError(400, f"不支持的转场效果：{transition}")
    subtitles_enabled = bool(data.get("subtitles_enabled", False))
    subtitle_style = str(data.get("subtitle_style") or "stroke_shadow").strip() or "stroke_shadow"
    if subtitle_style not in valid_subtitle_styles():
        raise CanvasError(400, f"不支持的字幕样式：{subtitle_style}")
    keep_source_audio = bool(data.get("keep_source_audio", True))
    try:
        bgm_level_dbfs = float(data.get("bgm_level_dbfs") if data.get("bgm_level_dbfs") is not None else -32.0)
    except (TypeError, ValueError):
        raise CanvasError(400, "BGM 音量电平（bgm_level_dbfs）无效")
    if not math.isfinite(bgm_level_dbfs) or bgm_level_dbfs < -60.0 or bgm_level_dbfs > -6.0:
        raise CanvasError(400, "BGM 音量电平需要在 -60 到 -6 dBFS 之间")
    trim_breath = bool(data.get("trim_breath", False))
    muted_shots = {str(x) for x in (data.get("muted_shots") or [])}
    shot_trims = data.get("shot_trims") if isinstance(data.get("shot_trims"), dict) else {}

    ordered_ids = _ordered_smart_film_shot_ids(doc, node)
    ready_shots: list[tuple[str, dict[str, Any]]] = []
    not_ready_shots: list[str] = []
    for sid in ordered_ids:
        sn = nodes_by_id.get(sid)
        if sn is None:
            not_ready_shots.append(sid)
            continue
        if require_all_ready:
            sh = hydrate_node(sn, actor, restricted, canvas_doc=doc)
            if str(sh.get("status") or "") in ("queued", "running", "waiting_agent", "failed"):
                not_ready_shots.append(sid)
                continue
        info = _resolve_upstream_shot_media(sn, actor, restricted, doc)
        if info["ready"]:
            ready_shots.append((sid, info))
        else:
            not_ready_shots.append(sid)
    if require_all_ready and (not ordered_ids or not_ready_shots):
        detail = ", ".join(not_ready_shots[:8]) if not_ready_shots else "无镜头"
        raise CanvasError(422, f"智能成片上游镜头未全部就绪（{detail}），请先完成所有镜头后再合成")
    if not ready_shots:
        raise CanvasError(422, "智能成片至少需要 1 个已就绪的上游视频镜头，请先生成或连接分镜视频")
    if len(ready_shots) > _MAX_SMART_FILM_SHOTS:
        raise CanvasError(400, f"智能成片最多支持 {_MAX_SMART_FILM_SHOTS} 个分镜")

    # 校验 BGM 与旁白连线
    bgm_edges = [e for e in edges if e.get("target") == nid and e.get("targetHandle") == "bgm"]
    vo_edges = [e for e in edges if e.get("target") == nid and e.get("targetHandle") == "vo"]
    if len(bgm_edges) > _MAX_SMART_FILM_BGM:
        raise CanvasError(400, f"智能成片最多支持连接 {_MAX_SMART_FILM_BGM} 条 BGM 音轨")
    if len(vo_edges) > _MAX_SMART_FILM_VO:
        raise CanvasError(400, "智能成片最多支持连接 1 条旁白（vo）音轨")
    if len(bgm_edges) > 1 and len(ready_shots) < len(bgm_edges):
        raise CanvasError(400, f"连接了 {len(bgm_edges)} 条 BGM，但仅有 {len(ready_shots)} 个已就绪镜头，请减少 BGM 连线或补齐镜头")

    pname = _provider_name()
    bgm_assets: list[str] = []
    for e in bgm_edges:
        an = nodes_by_id.get(str(e.get("source") or ""))
        if an is None:
            continue
        atitle = str((an.get("data") or {}).get("title") or an.get("id") or "BGM 节点")
        if require_all_ready:
            ah = hydrate_node(an, actor, restricted, canvas_doc=doc)
            if str(ah.get("status") or "") in ("queued", "running", "waiting_agent", "failed"):
                raise CanvasError(422, f"上游 BGM 节点「{atitle}」尚未就绪（状态：{ah.get('status')}）")
        ainfo = _resolve_audio_node_for_smart_film(an, actor, restricted, doc)
        bgm_id = ainfo.get("bgm_id")
        rurl = str(ainfo.get("remote_url") or "")
        is_safe_http = bool(
            rurl
            and rurl.startswith(("http://", "https://"))
            and _is_safe_remote_audio_url(rurl, doc=doc, trusted_internal=bool(ainfo.get("trusted_url")))
        )
        if bgm_id and _bgm_id_exists(bgm_id):
            bgm_assets.append(bgm_id)
            continue
        if is_safe_http:
            bgm_assets.append(rurl)
            continue
        if ainfo.get("audio_file"):
            p = _verified_media_path(ainfo["audio_file"])
            _require_media_path_access(p, str(doc.get("id") or ""), actor, restricted, canvas_doc=doc)
            raw_b = _read_regular_bytes_nofollow(p, max_bytes=MAX_AUDIO_UPLOAD_BYTES)
            uploaded_url = _try_store_remote_audio(raw_b, p.suffix.lower() or ".mp3", actor=actor)
            if uploaded_url and (
                _is_safe_remote_audio_url(uploaded_url, doc=doc, trusted_internal=True)
            ):
                bgm_assets.append(uploaded_url)
                continue
        raise CanvasError(
            422,
            f"BGM 节点「{atitle}」未上传受信任云端地址且不是已登记的 BGM 库编号，无法用于智能成片（请改用 BGM 库或将该音频接到旁白 vo 端口）",
        )

    vo_file: str | None = None
    vo_sha: str | None = None
    cid_str = str(doc.get("id") or "")
    if vo_edges:
        an = nodes_by_id.get(str(vo_edges[0].get("source") or ""))
        if an is not None:
            if require_all_ready:
                ah = hydrate_node(an, actor, restricted, canvas_doc=doc)
                if str(ah.get("status") or "") in ("queued", "running", "waiting_agent", "failed"):
                    atitle = str((an.get("data") or {}).get("title") or an.get("id") or "旁白节点")
                    raise CanvasError(422, f"上游旁白节点「{atitle}」尚未就绪（状态：{ah.get('status')}）")
            ainfo = _resolve_audio_node_for_smart_film(an, actor, restricted, doc)
            # 在下载远端 VO 前与 _compute_smart_film_readiness 同步计算指纹，避免远端 VO 永久 stale
            vo_sha = _vo_content_fingerprint(ainfo, cid=cid_str, actor=actor, restricted=restricted, canvas_doc=doc)
            vo_file = _resolve_upstream_audio_file(cid_str, an, actor, restricted, doc)

    compile_sig = _smart_film_compile_signature(doc, node, ready_shots, bgm_assets, vo_sha)
    return {
        "title": str(data.get("title") or doc.get("name") or "智能成片").strip()[:60],
        "film_aspect": film_aspect,
        "transition": transition,
        "subtitles_enabled": subtitles_enabled,
        "subtitle_style": subtitle_style,
        "keep_source_audio": keep_source_audio,
        "bgm_level_dbfs": bgm_level_dbfs,
        "trim_breath": trim_breath,
        "muted_shots": muted_shots,
        "shot_trims": shot_trims,
        "ordered_ids": ordered_ids,
        "ready_shots": ready_shots,
        "bgm_assets": bgm_assets,
        "vo_file": vo_file,
        "compile_sig": compile_sig,
    }


def _compile_smart_film_files(job_id: str, job_dir: Path, actor: str,
                              plan: dict[str, Any], *, cid: str = "",
                              restricted: bool = False,
                              canvas_doc: dict | None = None) -> dict[str, Any]:
    """在工单沙箱内物化上游镜头 MP4、旁白 WAV、可选 ASR 缓存与多镜头 <job_id>.py，并执行 vk check。
    所有工单目录写入经 sb.write_atomic 完成；所有镜头使用 Shot(source=...)，零付费重生成。"""
    df = find_data_file(job_dir) or (job_dir / f"{job_id}.py")
    _check_not_caller_session_job(df.resolve().parent)
    sb = execution.for_file(df, user=actor, sid="", purpose="production", bwrap=True)

    def _op() -> dict[str, Any]:
        shots_spec: list[dict[str, Any]] = []
        missing_asr_slots: list[tuple[str, str, bool]] = []
        ready_shots: list[tuple[str, dict[str, Any]]] = plan["ready_shots"]
        trims = plan["shot_trims"]
        muted = plan["muted_shots"]
        transition = plan["transition"]
        subtitles_enabled = plan["subtitles_enabled"]
        keep_source_audio = plan["keep_source_audio"]

        eff_durs: list[float] = []
        for idx, (src_nid, info) in enumerate(ready_shots):
            slot_id = f"S{idx + 1:02d}"
            src_path: Path = info["path"]
            src_dur = float(info.get("duration") or 0.0)
            tr = trims.get(src_nid) if isinstance(trims.get(src_nid), dict) else None
            trimmed = False
            eff_dur = src_dur
            if tr and (tr.get("start") is not None or tr.get("end") is not None):
                try:
                    t_start = float(tr["start"]) if tr.get("start") is not None else 0.0
                    t_end = float(tr["end"]) if tr.get("end") is not None else (src_dur if src_dur > 0 else None)
                except (TypeError, ValueError):
                    raise CanvasError(400, f"镜头 {slot_id} 的裁切时间无效")
                if not math.isfinite(t_start) or t_start < 0:
                    raise CanvasError(400, f"镜头 {slot_id} 的裁切起点无效")
                if src_dur > 0 and t_start > src_dur - 0.25 + 1e-6:
                    raise CanvasError(400, f"镜头 {slot_id} 的裁切起点（{t_start:.2f}s）超出了原片时长（{src_dur:.2f}s）")
                if t_end is not None:
                    if not math.isfinite(t_end):
                        raise CanvasError(400, f"镜头 {slot_id} 的裁切终点无效")
                    if src_dur > 0:
                        t_end = min(t_end, src_dur)
                    if t_end < t_start + 0.25 - 1e-6:
                        raise CanvasError(400, f"镜头 {slot_id} 的裁切后有效时长至少需要 0.25 秒")
                    eff_dur = t_end - t_start
                elif src_dur > 0:
                    eff_dur = max(0.25, src_dur - t_start)
                mp4_bytes = _trim_video_bytes(src_path, t_start, t_end)
                trimmed = True
            else:
                mp4_bytes = _read_regular_bytes_nofollow(src_path, max_bytes=_MAX_SOURCE_VIDEO_BYTES)
                if len(mp4_bytes) > _MAX_SOURCE_VIDEO_BYTES:
                    raise CanvasError(413, f"镜头 {slot_id} 视频超过大小上限（512MB）")

            sha12 = hashlib.sha256(mp4_bytes).hexdigest()[:12]
            rel_shot = f"assets/shots/{slot_id}_{sha12}.mp4"
            sb.write_atomic(job_dir / rel_shot, mp4_bytes)
            eff_durs.append(eff_dur)

            dtxt = str(info.get("dialogue_text") or "").strip() if subtitles_enabled else ""
            if dtxt:
                asr_dir = df.parent / ".vk" / df.stem / "asr"
                asr_dst = asr_dir / f"{slot_id}.asr.json"
                asr_meta_dst = asr_dir / f"{slot_id}.asr.meta.json"
                if not trimmed and info.get("asr_path") is not None:
                    asr_bytes = _read_regular_bytes_nofollow(info["asr_path"], max_bytes=16 * 1024 * 1024)
                    sb.write_atomic(asr_dst, asr_bytes)
                    sb.write_atomic(
                        asr_meta_dst,
                        json.dumps({"shot_sha12": sha12, "trimmed": False}).encode("utf-8"),
                    )
                else:
                    # 校验已有 ASR 缓存是否匹配当前 clip sha12，不匹配则标记需 --force 重跑 ASR
                    cur_meta = read_json(asr_meta_dst) if asr_dst.is_file() else None
                    if not (isinstance(cur_meta, dict) and cur_meta.get("shot_sha12") == sha12 and bool(cur_meta.get("trimmed")) == trimmed):
                        missing_asr_slots.append((slot_id, sha12, trimmed))

            # 若关闭保留镜头原声且含 native 台词，同步置 mute=True 以静音原生人声轨
            shot_muted = (src_nid in muted) or (not keep_source_audio and bool(dtxt))
            shots_spec.append({
                "slot_id": slot_id,
                "source": rel_shot,
                "mute": shot_muted,
                "text": dtxt,
                "transition_out": "",
            })

        # 仅在相邻两镜有效时长都大于转场窗口（16 帧 @ 24fps ≈ 0.67s）时才附加 transition_out
        min_trans_dur = (16.0 / 24.0) + 0.05
        if transition:
            for idx in range(len(shots_spec) - 1):
                if (eff_durs[idx] <= 0 or eff_durs[idx] > min_trans_dur) and (eff_durs[idx + 1] <= 0 or eff_durs[idx + 1] > min_trans_dur):
                    shots_spec[idx]["transition_out"] = transition

        vo_repo_rel: str | None = None
        if plan.get("vo_file"):
            wav_bytes, vo_orig_sha = _prepare_audio_wav_bytes(
                plan["vo_file"], cid=cid, actor=actor, restricted=restricted, canvas_doc=canvas_doc,
            )
            vo_dst = job_dir / "assets" / f"vo_{vo_orig_sha[:12]}.wav"
            sb.write_atomic(vo_dst, wav_bytes)
            # 传仓库相对路径，确保 guards/static.py 与 compile.py:_sfx_path 都能正确解析
            vo_repo_rel = rel(vo_dst)

        src = _render_smart_film_project(
            title=plan["title"],
            film_aspect=plan["film_aspect"],
            shots_spec=shots_spec,
            bgm_assets=plan["bgm_assets"],
            bgm_level_dbfs=plan["bgm_level_dbfs"],
            vo_asset=vo_repo_rel,
            keep_source_audio=plan["keep_source_audio"],
            subtitles_enabled=plan["subtitles_enabled"],
            subtitle_style=plan["subtitle_style"],
            trim_breath=plan["trim_breath"],
        )
        written = sb.write_atomic(df, src.encode("utf-8"))
        invalidate_path(df)
        code, out = run_vk(["check", str(df)], timeout=180, sandbox=sb)
        if code != 0:
            raise CanvasError(422, f"智能成片画布校验未通过：\n{(out or '')[-2000:]}")
        return {
            "df": df,
            "sha256": written["sha256"],
            "missing_asr_slots": missing_asr_slots,
            "shot_count": len(shots_spec),
        }

    try:
        return execution.leased(_op, sb, "canvas")()
    except CanvasError:
        raise
    except sandbox.FileConflictError as e:
        raise CanvasError(409, str(e))
    except PermissionError as e:
        raise CanvasError(409, str(e))
    except OSError as e:
        if getattr(e, "errno", None) in (40, 62):
            raise CanvasError(403, "工单目录包含无效软链接，已拒绝写入")
        raise CanvasError(500, f"写入智能成片工单失败：{e}")


def _read_canvas_rev_safe(cid: str, fallback: int) -> int:
    try:
        return int(_read_canvas_doc(cid).get("rev") or fallback)
    except Exception:  # noqa: BLE001
        return fallback


def _allocate_or_reuse_smart_film_job(doc: dict, data: dict, actor: str, restricted: bool, *,
                                      register: bool = True) -> tuple[str, Path, bool]:
    """仅复用本画布 tier=='smart_film' 的工单；遇到外部/展开工单时自动新建，绝不覆写原工单！
    register=False 时仅分配私有目录而不提前发布到 canvas.json，彻底消除并发编译误删风险。"""
    job_id = str(data.get("job_id") or "").strip()
    job_entry = (doc.get("jobs") or {}).get(job_id) if job_id else None
    if job_id and isinstance(job_entry, dict) and job_entry.get("tier") == "smart_film":
        _require_job_write(job_id, actor, restricted, canvas_doc=doc)
        job_dir = store.job_dir(job_id)
        if not job_dir.is_dir():
            raise CanvasError(404, f"工单 {job_id} 不存在")
        _check_not_caller_session_job(job_dir)
        return job_id, job_dir, False

    new_jid = _allocate_canvas_job_id()
    job_dir = common.JOBS_DIR / new_jid
    job_dir.mkdir(parents=True, exist_ok=True)
    if register:
        doc.setdefault("jobs", {})[new_jid] = {
            "owner": actor,
            "tier": "smart_film",
            "last_canvas_sha256": "",
            "last_compile_sig": "",
            "created_at": now_ts(),
        }
        data["job_id"] = new_jid
        data["slot_id"] = ""
    return new_jid, job_dir, True


def _prepare_smart_film_apply_locked(cid: str, doc: dict, node: dict, actor: str, restricted: bool,
                                     body: dict) -> dict[str, Any]:
    cur_rev = int(doc.get("rev") or 1)
    base_rev = body.get("base_rev")
    if base_rev is not None:
        try:
            base_rev = int(base_rev)
        except (TypeError, ValueError):
            raise CanvasError(400, "base_rev 必须是整数")
        if base_rev != cur_rev:
            hydrated = hydrate_canvas(doc, actor, restricted)
            raise CanvasError(409, {
                "conflict_type": "canvas_rev",
                "detail": "画布已在其他窗口更新，已保留你的本地草稿",
                "current_rev": cur_rev,
                "canvas": _public_canvas(doc, hydrated),
            })

    if isinstance(body.get("node_data"), dict):
        merged = dict(node.get("data") or {})
        for k, v in body["node_data"].items():
            if k not in _SERVER_OWNED_DATA_KEYS:
                merged[k] = deepcopy(v)
        node["data"] = merged
    valid_ids = {str(n.get("id") or "") for n in (doc.get("nodes") or [])}
    node_types = {str(n.get("id") or ""): str(n.get("type") or "video") for n in (doc.get("nodes") or [])}
    if "edges" in body and body["edges"] is not None:
        doc["edges"] = _sanitize_edges(body["edges"], valid_node_ids=valid_ids, node_types=node_types)

    plan = _validate_and_collect_smart_film(doc, node, actor, restricted)
    data = node.setdefault("data", {})
    data["shot_order"] = plan["ordered_ids"]
    data["film_aspect"] = plan["film_aspect"]

    existing_jid = str(data.get("job_id") or "").strip()
    existing_entry = (doc.get("jobs") or {}).get(existing_jid) if existing_jid else None
    if (existing_jid and isinstance(existing_entry, dict)
            and existing_entry.get("tier") == "smart_film"
            and existing_entry.get("last_compile_sig") == plan["compile_sig"]
            and not bool(body.get("force", False))):
        hydrated = hydrate_node(node, actor, restricted, canvas_doc=doc)
        return {
            "immediate": {
                "ok": True,
                "rev": cur_rev,
                "apply_state": "applied",
                "noop": True,
                "job_id": existing_jid,
                "slot_id": "",
                "cropped": False,
                "node": node,
                "hydrated": hydrated,
            }
        }

    job_id, job_dir, created_new = _allocate_or_reuse_smart_film_job(doc, data, actor, restricted, register=False)
    doc["rev"] = cur_rev + 1
    doc["updated_at"] = now_ts()
    _write_canvas_doc(cid, doc)
    return {
        "job_id": job_id,
        "job_dir": job_dir,
        "created_new": created_new,
        "plan": plan,
        "rev": doc["rev"],
    }


def _finish_smart_film_apply(cid: str, nid: str, actor: str, restricted: bool, *,
                             prep: dict[str, Any]) -> dict[str, Any]:
    job_id: str = prep["job_id"]
    job_dir: Path = prep["job_dir"]
    created_new: bool = prep["created_new"]
    plan: dict[str, Any] = prep["plan"]
    cur_rev: int = int(prep["rev"])

    try:
        doc_snap = _read_canvas_doc(cid) if restricted else None
        compiled = _compile_smart_film_files(
            job_id, job_dir, actor, plan, cid=cid, restricted=restricted, canvas_doc=doc_snap,
        )
    except BaseException as exc:
        if created_new:
            # created_new 尚未注册到 canvas.json，目录完全私有，可无竞争清理
            shutil.rmtree(job_dir, ignore_errors=True)
        if isinstance(exc, CanvasError):
            exc.payload.setdefault("current_rev", _read_canvas_rev_safe(cid, cur_rev))
        raise

    store.note_job(job_dir)
    with _canvas_lock(cid):
        doc = _read_canvas_doc(cid)
        doc.setdefault("jobs", {})[job_id] = {
            **(doc.get("jobs") or {}).get(job_id, {}),
            "owner": actor,
            "tier": "smart_film",
            "last_canvas_sha256": compiled["sha256"],
            "last_compile_sig": plan["compile_sig"],
            "created_at": (doc.get("jobs") or {}).get(job_id, {}).get("created_at") or now_ts(),
        }
        if created_new:
            try:
                execution.save_job_owner(job_id, actor)
            except (PermissionError, OSError):
                pass
        node = next((n for n in (doc.get("nodes") or []) if n.get("id") == nid), None)
        if node is not None:
            nd = node.setdefault("data", {})
            nd["job_id"] = job_id
            nd["slot_id"] = ""
        doc["rev"] = int(doc.get("rev") or 1) + 1
        doc["updated_at"] = now_ts()
        _write_canvas_doc(cid, doc)
        hydrated = hydrate_node(node, actor, restricted, canvas_doc=doc) if node else {}
    return {
        "ok": True,
        "rev": doc["rev"],
        "apply_state": "applied",
        "noop": False,
        "job_id": job_id,
        "slot_id": "",
        "cropped": False,
        "node": node,
        "hydrated": hydrated,
    }


def _apply_smart_film_locked(cid: str, doc: dict, node: dict, actor: str, restricted: bool,
                             body: dict) -> dict[str, Any]:
    # 兼容直接内部调用；HTTP apply_node 已改为在锁外编译
    prep = _prepare_smart_film_apply_locked(cid, doc, node, actor, restricted, body)
    if prep.get("immediate") is not None:
        return prep["immediate"]
    compiled = _compile_smart_film_files(
        prep["job_id"], prep["job_dir"], actor, prep["plan"], cid=cid, restricted=restricted, canvas_doc=doc,
    )
    store.note_job(prep["job_dir"])
    doc.setdefault("jobs", {})[prep["job_id"]] = {
        **(doc.get("jobs") or {}).get(prep["job_id"], {}),
        "owner": actor,
        "tier": "smart_film",
        "last_canvas_sha256": compiled["sha256"],
        "last_compile_sig": prep["plan"]["compile_sig"],
        "created_at": (doc.get("jobs") or {}).get(prep["job_id"], {}).get("created_at") or now_ts(),
    }
    if prep.get("created_new"):
        try:
            execution.save_job_owner(prep["job_id"], actor)
        except (PermissionError, OSError):
            pass
    nd = node.setdefault("data", {})
    nd["job_id"] = prep["job_id"]
    nd["slot_id"] = ""
    doc["rev"] = int(doc.get("rev") or 1) + 1
    doc["updated_at"] = now_ts()
    _write_canvas_doc(cid, doc)
    hydrated = hydrate_node(node, actor, restricted, canvas_doc=doc)
    return {
        "ok": True,
        "rev": doc["rev"],
        "apply_state": "applied",
        "noop": False,
        "job_id": prep["job_id"],
        "slot_id": "",
        "cropped": False,
        "node": node,
        "hydrated": hydrated,
    }


def _prepare_smart_film_generate_locked(cid: str, doc: dict, node: dict, actor: str, restricted: bool,
                                        body: dict, *, req_id: str, action: str,
                                        require_all_ready: bool = False) -> dict[str, Any]:
    nid = str(node.get("id") or "")
    cur_rev = int(doc.get("rev") or 1)
    base_rev = body.get("base_rev")
    if base_rev is not None:
        try:
            base_rev = int(base_rev)
        except (TypeError, ValueError):
            raise CanvasError(400, "base_rev 必须是整数")
        if base_rev != cur_rev:
            hydrated = hydrate_canvas(doc, actor, restricted)
            raise CanvasError(409, {
                "conflict_type": "canvas_rev",
                "detail": "画布已在其他窗口更新，已保留你的本地草稿",
                "current_rev": cur_rev,
                "canvas": _public_canvas(doc, hydrated),
            })

    # 先检查在途渲染任务再去重（不提前改写 node_data/edges）
    cur_data = node.get("data") or {}
    existing_jid = str(cur_data.get("job_id") or "").strip()
    existing_entry = (doc.get("jobs") or {}).get(existing_jid) if existing_jid else None
    if existing_jid and isinstance(existing_entry, dict) and existing_entry.get("tier") == "smart_film":
        _require_job_write(existing_jid, actor, restricted, canvas_doc=doc)
        _check_not_caller_session_job(store.job_dir(existing_jid), node_label=nid)
        in_flight = next(
            (t for t in tasks.list_tasks(limit=100, job=existing_jid)
             if t.get("status") in ("queued", "running") and t.get("type") == "render"),
            None,
        )
        if in_flight is not None:
            _attach_caller_to_task(in_flight["id"])
            doc.setdefault("receipts", {})[req_id] = {
                "status": "started", "node_id": nid, "job_id": existing_jid,
                "slot_id": "", "task_id": in_flight["id"], "action": action, "created_at": now_ts(),
            }
            doc["receipts"] = _trim_receipts(doc["receipts"])
            _write_canvas_doc(cid, doc)
            hydrated = hydrate_node(node, actor, restricted, canvas_doc=doc)
            return {
                "immediate": {
                    "ok": True,
                    "deduplicated": True,
                    "rev": cur_rev,
                    "job_id": existing_jid,
                    "slot_id": "",
                    "task_id": in_flight["id"],
                    "cropped": False,
                    "node": node,
                    "hydrated": hydrated,
                }
            }

    if isinstance(body.get("node_data"), dict):
        merged = dict(node.get("data") or {})
        for k, v in body["node_data"].items():
            if k not in _SERVER_OWNED_DATA_KEYS:
                merged[k] = deepcopy(v)
        node["data"] = merged
    valid_ids = {str(n.get("id") or "") for n in (doc.get("nodes") or [])}
    node_types = {str(n.get("id") or ""): str(n.get("type") or "video") for n in (doc.get("nodes") or [])}
    if "edges" in body and body["edges"] is not None:
        doc["edges"] = _sanitize_edges(body["edges"], valid_node_ids=valid_ids, node_types=node_types)

    plan = _validate_and_collect_smart_film(
        doc, node, actor, restricted, require_all_ready=require_all_ready,
    )
    data = node.setdefault("data", {})
    data["shot_order"] = plan["ordered_ids"]
    data["film_aspect"] = plan["film_aspect"]

    job_id, job_dir, created_new = _allocate_or_reuse_smart_film_job(doc, data, actor, restricted, register=False)
    _check_not_caller_session_job(job_dir, node_label=nid)
    linked_sids = _linked_sessions_for_job(
        job_id, actor, restricted, preferred_sid=str(data.get("session_id") or "").strip() or None,
    )
    caller_sid = CALLER_SESSION.get()
    if caller_sid and caller_sid not in linked_sids and session_dir(caller_sid) is not None:
        linked_sids.insert(0, caller_sid)
    doc.setdefault("receipts", {})[req_id] = {
        "status": "starting", "node_id": nid, "job_id": "" if created_new else job_id,
        "slot_id": "", "task_id": "", "action": action, "created_at": now_ts(),
    }
    doc["receipts"] = _trim_receipts(doc["receipts"])
    doc["rev"] = cur_rev + 1
    doc["updated_at"] = now_ts()
    _write_canvas_doc(cid, doc)
    return {
        "job_id": job_id,
        "job_dir": job_dir,
        "created_new": created_new,
        "plan": plan,
        "linked_sids": linked_sids,
        "action": action,
        "rev": doc["rev"],
    }


def _finish_smart_film_generate(cid: str, nid: str, actor: str, restricted: bool, *,
                                req_id: str, prep: dict[str, Any]) -> dict[str, Any]:
    job_id: str = prep["job_id"]
    job_dir: Path = prep["job_dir"]
    created_new: bool = prep["created_new"]
    plan: dict[str, Any] = prep["plan"]
    linked_sids: list[str] = prep["linked_sids"]
    action: str = prep["action"]
    prep_rev: int = int(prep.get("rev") or 1)

    try:
        _check_not_caller_session_job(job_dir, node_label=nid)
        doc_snap = _read_canvas_doc(cid) if restricted else None
        compiled = _compile_smart_film_files(
            job_id, job_dir, actor, plan, cid=cid, restricted=restricted, canvas_doc=doc_snap,
        )
        df: Path = compiled["df"]
        missing_asr: list[tuple[str, str, bool]] = compiled["missing_asr_slots"]

        _check_not_caller_session_job(df.resolve().parent, node_label=nid)
        sb = execution.for_file(df, user=actor, sid="", purpose="production", bwrap=True)
        handed_off = False
        try:
            if missing_asr:
                slot_ids = [x[0] for x in missing_asr]
                with execution.job_lease(sb.job, sb.id, "asr"):
                    # 强制刷新 ASR，防止复用旧镜头/旧裁切的陈旧 S01.asr.json
                    code, out = run_vk(["asr", str(df), "--force", *slot_ids], timeout=300, sandbox=sb)
                    if code != 0:
                        raise CanvasError(422, f"字幕语音识别（ASR）失败，可关闭自动字幕后重试：\n{(out or '')[-1200:]}")
                    asr_dir = df.parent / ".vk" / df.stem / "asr"
                    for slot_id, sha12, trimmed in missing_asr:
                        sb.write_atomic(
                            asr_dir / f"{slot_id}.asr.meta.json",
                            json.dumps({"shot_sha12": sha12, "trimmed": trimmed}).encode("utf-8"),
                        )
            # 直接发起 start_render，绝不经 submit/collect，零付费视频重生成
            task = tasks.start_render(
                job_id,
                df,
                session_ids=linked_sids,
                execution_id=sb.id,
                borrowed=False,
            )
            handed_off = True
        except CanvasError:
            if not handed_off:
                execution.finish(sb.id, "failed")
            raise
        except PermissionError as e:
            if not handed_off:
                execution.finish(sb.id, "failed")
            raise CanvasError(409, str(e))
        except Exception as e:  # noqa: BLE001
            if not handed_off:
                execution.finish(sb.id, "failed")
            raise CanvasError(500, f"启动智能成片渲染失败：{e}")
    except BaseException as exc:
        _drop_starting_receipt(cid, req_id)
        if created_new:
            # created_new 尚未发布到 canvas.json，私有目录可安全删除
            shutil.rmtree(job_dir, ignore_errors=True)
        if isinstance(exc, CanvasError):
            exc.payload.setdefault("current_rev", _read_canvas_rev_safe(cid, prep_rev))
        raise

    store.note_job(job_dir)
    with _canvas_lock(cid):
        doc = _read_canvas_doc(cid)
        doc.setdefault("jobs", {})[job_id] = {
            **(doc.get("jobs") or {}).get(job_id, {}),
            "owner": actor,
            "tier": "smart_film",
            "last_canvas_sha256": compiled["sha256"],
            "last_compile_sig": plan["compile_sig"],
            "created_at": (doc.get("jobs") or {}).get(job_id, {}).get("created_at") or now_ts(),
        }
        if created_new:
            try:
                execution.save_job_owner(job_id, actor)
            except (PermissionError, OSError):
                pass
        node = next((n for n in (doc.get("nodes") or []) if n.get("id") == nid), None)
        if node is not None:
            nd = node.setdefault("data", {})
            nd["job_id"] = job_id
            nd["slot_id"] = ""
            nd["last_task_id"] = task["id"]
            nd["last_task_summary"] = {
                "id": task["id"],
                "type": task.get("type"),
                "status": task.get("status"),
                "stage": task.get("stage"),
                "updated": task.get("updated"),
            }
        doc.setdefault("receipts", {})[req_id] = {
            "status": "started", "node_id": nid, "job_id": job_id,
            "slot_id": "", "task_id": task["id"], "action": action, "created_at": now_ts(),
        }
        doc["receipts"] = _trim_receipts(doc["receipts"])
        doc["rev"] = int(doc.get("rev") or 1) + 1
        doc["updated_at"] = now_ts()
        _write_canvas_doc(cid, doc)
        hydrated = hydrate_node(node, actor, restricted, canvas_doc=doc) if node else {}

    return {
        "ok": True,
        "deduplicated": False,
        "rev": doc["rev"],
        "job_id": job_id,
        "slot_id": "",
        "task_id": task["id"],
        "cropped": False,
        "node": node,
        "hydrated": hydrated,
    }


# ── 拓扑分波批量生成（POST /api/canvas/{cid}/batch-generate）─────────────────

def _is_node_generatable(node: dict) -> bool:
    ntype = str(node.get("type") or "")
    data = node.get("data") or {}
    if ntype == "image":
        if str(data.get("draft_prompt") or "").strip():
            return True
        return False
    if ntype == "video":
        return bool(str(data.get("draft_prompt") or "").strip())
    if ntype == "audio":
        return str(data.get("audio_mode") or "") in ("bgm_generate", "tts")
    return False


def _node_already_ready_clean(
    node: dict,
    h: dict[str, Any],
    *,
    doc: dict | None = None,
    edges: list[dict] | None = None,
    actor: str = "",
    restricted: bool = False,
) -> bool:
    st = str(h.get("status") or "idle")
    if st in ("queued", "running", "waiting_agent"):
        return True
    ntype = str(node.get("type") or "")
    data = node.get("data") or {}
    if ntype == "audio":
        if st != "done" or not (h.get("active_file") or h.get("audio_url")):
            return False
        amode = str(data.get("audio_mode") or "").strip()
        if amode in ("bgm_generate", "tts"):
            takes_list = h.get("takes") or []
            act = next((t for t in takes_list if isinstance(t, dict) and t.get("active")), takes_list[-1] if takes_list else None)
            if isinstance(act, dict):
                if str(act.get("mode") or "") and str(act.get("mode")) != amode:
                    return False
                if str(data.get("draft_prompt") or "").strip() != str(act.get("prompt") or "").strip():
                    return False
                act_model = str(act.get("model") or "").strip().lower()
                if amode == "bgm_generate":
                    want_mm = str(data.get("music_model") or "").strip().lower()
                    if want_mm and act_model and want_mm not in act_model and act_model != want_mm:
                        return False
                else:
                    eng = str(data.get("tts_engine") or "volcano").strip().lower()
                    voice = str(data.get("voice_type") or data.get("persona_id") or "").strip().lower()
                    if eng and act_model and not act_model.startswith(f"{eng}:"):
                        return False
                    if voice and act_model and not act_model.endswith(f":{voice}"):
                        return False
        return True
    if ntype in ("image", "video"):
        if st != "done" or not h.get("active_file"):
            return False
        applied = h.get("applied")
        if isinstance(applied, dict):
            prompt = str(data.get("draft_prompt") or "").strip()
            if prompt != str(applied.get("prompt") or "").strip():
                return False
            aspect = normalize_aspect(data.get("aspect"), fallback="9:16")
            if ntype == "video":
                dialogue_text = str(data.get("dialogue_text") or "").strip()
                if dialogue_text != str(applied.get("dialogue_text") or "").strip():
                    return False
                try:
                    backend, _ = normalize_video_model(data.get("model"))
                except CanvasError:
                    return False
                if applied.get("model"):
                    try:
                        app_backend, _ = normalize_video_model(applied.get("model"))
                        if backend != app_backend:
                            return False
                    except CanvasError:
                        return False
                if applied.get("aspect") and aspect != normalize_aspect(applied.get("aspect"), fallback=aspect):
                    return False
                dur_val = data.get("duration") if data.get("duration") is not None else 5.0
                app_dur = applied.get("duration")
                if app_dur is not None:
                    try:
                        if abs(float(dur_val) - float(app_dur)) > 1e-3:
                            return False
                    except (TypeError, ValueError):
                        return False
            else:
                try:
                    img_model = normalize_image_model(data.get("model"))
                except CanvasError:
                    return False
                if applied.get("model"):
                    try:
                        if img_model != normalize_image_model(applied.get("model")):
                            return False
                    except CanvasError:
                        return False
                if applied.get("aspect") and aspect != normalize_aspect(applied.get("aspect"), fallback=aspect):
                    return False
            # 完整检查入边参考图/首帧/音频参考与已应用快照是否一致
            if doc is not None:
                eff_edges = edges if edges is not None else (doc.get("edges") or [])
                jid = str(data.get("job_id") or "").strip()
                job_dir = store.job_dir(jid) if jid else None
                df = find_data_file(job_dir) if (job_dir and job_dir.is_dir()) else None
                tier_a = _is_tier_a(doc, jid, job_dir, df) if (jid and job_dir) else True
                try:
                    ref_files, ff_file, audio_ref_file = _collect_node_inputs(
                        doc, node, eff_edges, actor, restricted, allow_download=False,
                    )
                    dur_f = float(data.get("duration") if data.get("duration") is not None else 5.0) if ntype == "video" else 4.0
                    bk = normalize_video_model(data.get("model"))[0] if ntype == "video" else "h3"
                    if not _node_matches_applied(
                        ntype,
                        prompt=prompt,
                        backend=bk,
                        model=str(data.get("model") or ""),
                        aspect=aspect,
                        duration=dur_f,
                        ref_files=ref_files,
                        ff_file=ff_file,
                        applied=applied,
                        tier_a=tier_a,
                        audio_ref_file=audio_ref_file,
                        dialogue_text=str(data.get("dialogue_text") or "").strip() if ntype == "video" else "",
                    ):
                        return False
                except Exception:  # noqa: BLE001
                    return False
        return True
    return True


def _build_topological_waves(target_ids: set[str], edges: list[dict],
                             nodes_by_id: dict[str, dict]) -> list[list[str]]:
    """对目标节点子图按依赖做分层拓扑排序（Wave 1: 独立图片/音频 -> Wave 2+: 依赖下游）。"""
    deps: dict[str, set[str]] = {nid: set() for nid in target_ids}
    children: dict[str, set[str]] = {nid: set() for nid in target_ids}
    for e in edges:
        src = str(e.get("source") or "")
        tgt = str(e.get("target") or "")
        if src in target_ids and tgt in target_ids and src != tgt:
            deps[tgt].add(src)
            children[src].add(tgt)

    type_rank = {"image": 0, "audio": 0, "video": 1}
    remaining = set(target_ids)
    waves: list[list[str]] = []
    while remaining:
        ready = sorted(
            [nid for nid in remaining if not (deps[nid] & remaining)],
            key=lambda nid: (type_rank.get(str((nodes_by_id.get(nid) or {}).get("type") or ""), 2), nid),
        )
        if not ready:
            raise CanvasError(400, "画布连线存在循环依赖，无法按拓扑顺序批量生成")
        waves.append(ready)
        remaining -= set(ready)
    return waves


def stop_session_work(sid: str) -> int:
    """停止与会话 sid 关联的画布批量波次与音频生成线程（由 session_runtime.stop 调用）。"""
    sid_s = str(sid or "").strip()
    if not sid_s:
        return 0
    signalled = 0
    with _BATCH_LOCK:
        for bid, st in _BATCH_RUNS.items():
            if st.get("status") == "running" and st.get("caller_sid") == sid_s:
                ev = _BATCH_CANCEL_EVENTS.get(bid)
                if isinstance(ev, threading.Event) and not ev.is_set():
                    ev.set()
                    signalled += 1
                st["cancelled"] = True
    with _AUDIO_TASKS_LOCK:
        for entry in _AUDIO_TASKS.values():
            if entry.get("status") in ("queued", "running") and sid_s in (entry.get("caller_sids") or set()):
                ev = entry.get("cancel_ev")
                if isinstance(ev, threading.Event) and not ev.is_set():
                    ev.set()
                    signalled += 1
    return signalled


def _batch_lock_path(cid: str) -> Path:
    return _canvas_dir(cid) / "batch.lock"


def _batch_lock_is_live(cid: str) -> bool:
    """跨进程判断该画布是否存在存活的批量生成锁。"""
    with _BATCH_LOCK:
        if cid in _BATCH_ACTIVE_BY_CID:
            return True
    try:
        fd = os.open(_batch_lock_path(cid), os.O_RDWR | os.O_NOFOLLOW)
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except OSError:
        return True
    else:
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        except OSError:
            pass
        return False
    finally:
        os.close(fd)


def _persist_batch_terminal(
    cid: str,
    req_id: str,
    batch_id: str,
    *,
    status: str,
    final_task_id: str = "",
    final_job_id: str = "",
    failed_node_ids: list[str] | None = None,
    errors: dict[str, str] | None = None,
    error: str = "",
) -> None:
    """将批次终态与 final_task_id 持久化到 canvas.json 的回执与 last_batch，避免重启或淘汰后丢失。"""
    try:
        with _canvas_lock(cid):
            doc = _read_canvas_doc(cid)
            recs = doc.setdefault("receipts", {})
            rkey = f"batch:{req_id}"
            rec = recs.get(rkey)
            if isinstance(rec, dict):
                rec["status"] = status
                rec["final_task_id"] = final_task_id
                rec["final_job_id"] = final_job_id
                rec["failed_node_ids"] = list(failed_node_ids or [])
                rec["errors"] = dict(errors or {})
                if error:
                    rec["error"] = error
                rec["finished_at"] = now_ts()
            doc["last_batch"] = {
                "id": batch_id,
                "cid": cid,
                "status": status,
                "waves": list((rec or {}).get("waves") or []),
                "queued_node_ids": list((rec or {}).get("queued_node_ids") or []),
                "failed_node_ids": list(failed_node_ids or []),
                "final_task_id": final_task_id,
                "final_job_id": final_job_id,
                "errors": dict(errors or {}),
                "error": error,
                "updated": now_ts(),
            }
            _write_canvas_doc(cid, doc)
    except Exception:  # noqa: BLE001
        pass


def _wait_for_wave_nodes(cid: str, submitted: dict[str, dict[str, Any]], actor: str, restricted: bool, *,
                         timeout_s: float = 1800.0,
                         cancel_ev: threading.Event | None = None,
                         errors_out: dict[str, str] | None = None) -> set[str]:
    """轮询本波全部节点的任务/音频/台账状态直到终态（响应 cancel_ev），返回失败的 node_id 集合。"""
    deadline = time.monotonic() + timeout_s
    pending = set(submitted.keys())
    failed: set[str] = set()
    while pending and time.monotonic() < deadline:
        if cancel_ev is not None and cancel_ev.is_set():
            failed.update(pending)
            if errors_out is not None:
                for nid in pending:
                    errors_out.setdefault(nid, "会话已停止，批量生成已取消")
            return failed
        try:
            doc = _read_canvas_doc(cid)
        except CanvasError:
            failed.update(pending)
            break
        nodes_by_id = {str(n.get("id") or ""): n for n in (doc.get("nodes") or [])}
        done_now: set[str] = set()
        for nid in list(pending):
            node = nodes_by_id.get(nid)
            if node is None:
                failed.add(nid)
                if errors_out is not None:
                    errors_out.setdefault(nid, "节点已被删除")
                done_now.add(nid)
                continue
            h = hydrate_node(node, actor, restricted, canvas_doc=doc)
            st = str(h.get("status") or "idle")
            if st in ("queued", "running", "waiting_agent"):
                continue
            if st == "failed":
                failed.add(nid)
                if errors_out is not None and h.get("error"):
                    errors_out[nid] = str(h["error"])[:400]
            elif st != "done" and not (h.get("active_file") or h.get("audio_url")):
                # 检查刚提交的 task_id 是否仍在 tasks 注册表里排队
                tid = str((submitted.get(nid) or {}).get("task_id") or "")
                trec = tasks.get_task(tid) if tid and not tid.startswith("aud-") else None
                if trec and trec.get("status") in ("queued", "running"):
                    continue
                failed.add(nid)
                if errors_out is not None and trec and trec.get("error"):
                    errors_out[nid] = str(trec["error"])[:400]
            done_now.add(nid)
        pending -= done_now
        if pending:
            if cancel_ev is not None:
                if cancel_ev.wait(1.0):
                    failed.update(pending)
                    if errors_out is not None:
                        for nid in pending:
                            errors_out.setdefault(nid, "会话已停止，批量生成已取消")
                    return failed
            else:
                time.sleep(1.0)
    failed.update(pending)
    if errors_out is not None:
        for nid in pending:
            errors_out.setdefault(nid, "等待节点生成超时")
    return failed


def _run_batch_worker(batch_id: str, cid: str, actor: str, restricted: bool, *,
                      req_id: str, waves: list[list[str]], edges: list[dict],
                      only_missing: bool = True,
                      caller_sid: str = "",
                      caller_session_job: str = "",
                      for_smart_film_id: str = "",
                      finalize_smart_film: bool = False,
                      finalize_smart_film_ids: list[str] | None = None,
                      approved_node_ids: frozenset[str] | None = None,
                      allow_paid: bool | None = None,
                      cancel_ev: threading.Event | None = None,
                      lock_fd: int | None = None) -> None:
    c_tok = CALLER_SESSION.set(caller_sid) if caller_sid else None
    j_tok = CALLER_SESSION_JOB.set(caller_session_job) if caller_session_job else None
    try:
        with _actor_context(actor):
            _run_batch_worker_inner(
                batch_id, cid, actor, restricted,
                req_id=req_id, waves=waves, edges=edges, only_missing=only_missing,
                caller_sid=caller_sid,
                caller_session_job=caller_session_job,
                for_smart_film_id=for_smart_film_id,
                finalize_smart_film=finalize_smart_film,
                finalize_smart_film_ids=finalize_smart_film_ids,
                approved_node_ids=approved_node_ids,
                allow_paid=allow_paid,
                cancel_ev=cancel_ev,
            )
    finally:
        if lock_fd is not None:
            try:
                os.close(lock_fd)
            except OSError:
                pass
        if j_tok is not None:
            CALLER_SESSION_JOB.reset(j_tok)
        if c_tok is not None:
            CALLER_SESSION.reset(c_tok)


def _run_batch_worker_inner(batch_id: str, cid: str, actor: str, restricted: bool, *,
                            req_id: str, waves: list[list[str]], edges: list[dict],
                            only_missing: bool = True,
                            caller_sid: str = "",
                            caller_session_job: str = "",
                            for_smart_film_id: str = "",
                            finalize_smart_film: bool = False,
                            finalize_smart_film_ids: list[str] | None = None,
                            approved_node_ids: frozenset[str] | None = None,
                            allow_paid: bool | None = None,
                            cancel_ev: threading.Event | None = None) -> None:
    failed_nodes: set[str] = set()
    succeeded_nodes: set[str] = set()
    dep_map: dict[str, set[str]] = {}
    for e in edges:
        src = str(e.get("source") or "")
        tgt = str(e.get("target") or "")
        if src and tgt:
            dep_map.setdefault(tgt, set()).add(src)
    gen_action = "generate" if only_missing else "regenerate"
    final_task_id = ""
    final_job_id = ""
    errors_map: dict[str, str] = {}
    batch_error = ""
    cancelled = False

    film_ids_to_finalize: list[str] = []
    if finalize_smart_film_ids:
        film_ids_to_finalize = list(dict.fromkeys(str(x) for x in finalize_smart_film_ids if x))
    elif finalize_smart_film and for_smart_film_id:
        film_ids_to_finalize = [for_smart_film_id]

    def _is_cancelled() -> bool:
        return bool(cancel_ev is not None and cancel_ev.is_set())

    try:
        for wave in waves:
            if _is_cancelled():
                cancelled = True
                break
            # 每波开始前重新校验画布存在性与当前执行者归属
            doc = _read_canvas_doc(cid)
            _check_canvas_access(doc, actor, restricted)
            nodes_by_id = {str(n.get("id") or ""): n for n in (doc.get("nodes") or [])}
            runnable: list[str] = []
            for nid in wave:
                if approved_node_ids is not None and nid not in approved_node_ids:
                    failed_nodes.add(nid)
                    errors_map[nid] = "节点不在已批准的批量执行计划内"
                    continue
                if dep_map.get(nid, set()) & failed_nodes:
                    failed_nodes.add(nid)
                    errors_map.setdefault(nid, "上游节点生成失败，已跳过")
                    continue
                runnable.append(nid)
            if not runnable:
                continue

            # 同 job_id 的展开工单兄弟槽位串行，避免争抢同一工单 job_lease 与 production_task
            lanes: list[list[str]] = []
            shared_job_lanes: dict[str, list[str]] = {}
            for nid in runnable:
                n_obj = nodes_by_id.get(nid) or {}
                jid = str((n_obj.get("data") or {}).get("job_id") or "").strip()
                if jid:
                    if jid not in shared_job_lanes:
                        lane: list[str] = []
                        shared_job_lanes[jid] = lane
                        lanes.append(lane)
                    shared_job_lanes[jid].append(nid)
                else:
                    lanes.append([nid])

            def _submit_one(target_nid: str) -> tuple[str, dict[str, Any] | None, str | None]:
                if _is_cancelled():
                    return target_nid, None, "会话已停止，批量生成已取消"
                if approved_node_ids is not None and target_nid not in approved_node_ids:
                    return target_nid, None, "节点不在已批准的批量执行计划内"
                sub_req = f"b-{hashlib.sha1(f'{req_id}|{target_nid}'.encode('utf-8')).hexdigest()[:24]}"
                t_tok = CALLER_SESSION.set(caller_sid) if caller_sid else None
                tj_tok = CALLER_SESSION_JOB.set(caller_session_job) if caller_session_job else None
                try:
                    # 不传过期 node_data 快照，改用 force_apply=True 让 generate_node 在锁内读最新节点数据，避免覆盖并发编辑
                    t_body: dict[str, Any] = {
                        "client_request_id": sub_req,
                        "action": gen_action,
                        "force_apply": True,
                    }
                    with _actor_context(actor):
                        res = generate_node(
                            cid, target_nid, actor, restricted, t_body,
                            allow_paid=allow_paid,
                        )
                    return target_nid, res, None
                except Exception as exc:  # noqa: BLE001
                    return target_nid, None, str(exc)[:400]
                finally:
                    if tj_tok is not None:
                        CALLER_SESSION_JOB.reset(tj_tok)
                    if t_tok is not None:
                        CALLER_SESSION.reset(t_tok)

            def _run_lane(lane_nids: list[str]) -> tuple[dict[str, dict[str, Any]], set[str], dict[str, str]]:
                """单节点直接提交交由外层统一等待；共享 job_id 多槽位车道在车道内逐槽提交并等待终态。"""
                lane_submitted: dict[str, dict[str, Any]] = {}
                lane_failed: set[str] = set()
                lane_errs: dict[str, str] = {}
                sequential = len(lane_nids) > 1
                for target_nid in lane_nids:
                    if _is_cancelled():
                        lane_failed.add(target_nid)
                        lane_errs[target_nid] = "会话已停止，批量生成已取消"
                        continue
                    tnid, res, err = _submit_one(target_nid)
                    if res is not None and res.get("ok"):
                        if sequential:
                            wf = _wait_for_wave_nodes(
                                cid, {tnid: res}, actor, restricted,
                                cancel_ev=cancel_ev, errors_out=lane_errs,
                            )
                            if wf:
                                lane_failed.update(wf)
                            else:
                                lane_submitted[tnid] = res
                        else:
                            lane_submitted[tnid] = res
                    else:
                        lane_failed.add(tnid)
                        lane_errs[tnid] = err or "提交失败"
                return lane_submitted, lane_failed, lane_errs

            submitted_async: dict[str, dict[str, Any]] = {}
            sequential_done: set[str] = set()
            max_w = max(1, min(6, len(lanes)))
            with ThreadPoolExecutor(max_workers=max_w) as pool:
                for lane_nids, (l_sub, l_fail, l_errs) in zip(lanes, pool.map(_run_lane, lanes)):
                    if l_errs:
                        errors_map.update(l_errs)
                        with _BATCH_LOCK:
                            st = _BATCH_RUNS.get(batch_id)
                            if st is not None:
                                st.setdefault("errors", {}).update(l_errs)
                    failed_nodes.update(l_fail)
                    if len(lane_nids) > 1:
                        sequential_done.update(l_sub.keys())
                    else:
                        submitted_async.update(l_sub)

            succeeded_nodes.update(sequential_done)

            # 始终等待本波（包含最后一波）全部任务到达终态，确保批次终态准确且不提前释放 batch.lock
            if submitted_async:
                wave_errs: dict[str, str] = {}
                wave_failed = _wait_for_wave_nodes(
                    cid, submitted_async, actor, restricted,
                    cancel_ev=cancel_ev, errors_out=wave_errs,
                )
                if wave_errs:
                    errors_map.update(wave_errs)
                    with _BATCH_LOCK:
                        st = _BATCH_RUNS.get(batch_id)
                        if st is not None:
                            st.setdefault("errors", {}).update(wave_errs)
                failed_nodes.update(wave_failed)
                succeeded_nodes.update(set(submitted_async.keys()) - wave_failed)

            if _is_cancelled():
                cancelled = True
                break

        if not cancelled and film_ids_to_finalize:
            for sf_nid in film_ids_to_finalize:
                if _is_cancelled():
                    cancelled = True
                    break
                doc = _read_canvas_doc(cid)
                _check_canvas_access(doc, actor, restricted)
                nodes_by_id = {str(n.get("id") or ""): n for n in (doc.get("nodes") or [])}
                sf_node = nodes_by_id.get(sf_nid)
                if sf_node is None or sf_node.get("type") != "smart_film":
                    failed_nodes.add(sf_nid)
                    errors_map[sf_nid] = "智能成片节点已不存在"
                    with _BATCH_LOCK:
                        st = _BATCH_RUNS.get(batch_id)
                        if st is not None:
                            st.setdefault("errors", {})[sf_nid] = errors_map[sf_nid]
                    continue

                ordered_shots = _ordered_smart_film_shot_ids(doc, sf_node)
                upstream_audio_failed = [
                    str(e.get("source") or "")
                    for e in (doc.get("edges") or [])
                    if e.get("target") == sf_nid
                    and e.get("targetHandle") in ("bgm", "vo")
                    and str(e.get("source") or "") in failed_nodes
                ]
                not_ready_shots: list[str] = []
                for sid in ordered_shots:
                    if sid in failed_nodes:
                        not_ready_shots.append(sid)
                        continue
                    sn = nodes_by_id.get(sid)
                    if sn is None:
                        not_ready_shots.append(sid)
                        continue
                    info = _resolve_upstream_shot_media(sn, actor, restricted, doc)
                    if not info.get("ready"):
                        not_ready_shots.append(sid)
                if not ordered_shots or not_ready_shots or upstream_audio_failed:
                    failed_nodes.add(sf_nid)
                    detail_ids = ", ".join((not_ready_shots + upstream_audio_failed)[:8]) or "无镜头"
                    errors_map[sf_nid] = f"上游节点未全部就绪（{detail_ids}），未自动启动智能成片合成"
                    with _BATCH_LOCK:
                        st = _BATCH_RUNS.get(batch_id)
                        if st is not None:
                            st.setdefault("errors", {})[sf_nid] = errors_map[sf_nid]
                else:
                    final_req = f"b-{hashlib.sha1(f'{req_id}|final|{sf_nid}'.encode('utf-8')).hexdigest()[:24]}"
                    try:
                        f_res = generate_node(
                            cid, sf_nid, actor, restricted,
                            {"client_request_id": final_req, "action": "generate"},
                            require_all_ready=True,
                        )
                        ftid = str(f_res.get("task_id") or "")
                        fjid = str(f_res.get("job_id") or "")
                        if ftid:
                            final_task_id = ftid
                        if fjid:
                            final_job_id = fjid
                        succeeded_nodes.add(sf_nid)
                        with _BATCH_LOCK:
                            st = _BATCH_RUNS.get(batch_id)
                            if st is not None:
                                st["final_task_id"] = final_task_id
                                st["final_job_id"] = final_job_id
                    except Exception as exc:  # noqa: BLE001
                        failed_nodes.add(sf_nid)
                        errors_map[sf_nid] = str(exc)[:400]
                        with _BATCH_LOCK:
                            st = _BATCH_RUNS.get(batch_id)
                            if st is not None:
                                st.setdefault("errors", {})[sf_nid] = errors_map[sf_nid]

        if cancelled:
            terminal_status = "cancelled"
            batch_error = "会话已停止，批量生成已取消"
        elif not failed_nodes:
            terminal_status = "done"
        elif succeeded_nodes:
            terminal_status = "partial"
        else:
            terminal_status = "failed"

        with _BATCH_LOCK:
            st = _BATCH_RUNS.get(batch_id)
            if st is not None:
                st["status"] = terminal_status
                st["failed_node_ids"] = sorted(failed_nodes)
                st["errors"] = dict(errors_map)
                if batch_error:
                    st["error"] = batch_error
                st["updated"] = now_ts()
        _persist_batch_terminal(
            cid, req_id, batch_id,
            status=terminal_status,
            final_task_id=final_task_id,
            final_job_id=final_job_id,
            failed_node_ids=sorted(failed_nodes),
            errors=errors_map,
            error=batch_error,
        )
    except Exception as exc:  # noqa: BLE001
        batch_error = str(exc)[:600]
        with _BATCH_LOCK:
            st = _BATCH_RUNS.get(batch_id)
            if st is not None:
                st["status"] = "failed"
                st["error"] = batch_error
                st["failed_node_ids"] = sorted(failed_nodes)
                st["errors"] = dict(errors_map)
                st["updated"] = now_ts()
        _persist_batch_terminal(
            cid, req_id, batch_id,
            status="failed",
            final_task_id=final_task_id,
            final_job_id=final_job_id,
            failed_node_ids=sorted(failed_nodes),
            errors=errors_map,
            error=batch_error,
        )
    finally:
        with _BATCH_LOCK:
            if _BATCH_ACTIVE_BY_CID.get(cid) == batch_id:
                _BATCH_ACTIVE_BY_CID.pop(cid, None)
            _BATCH_CANCEL_EVENTS.pop(batch_id, None)
            if len(_BATCH_RUNS) > 200:
                stale_bids = sorted(
                    [k for k, v in _BATCH_RUNS.items() if v.get("status") != "running"],
                    key=lambda k: float(_BATCH_RUNS[k].get("updated") or 0.0),
                )
                for old_b in stale_bids[:len(_BATCH_RUNS) - 150]:
                    _BATCH_RUNS.pop(old_b, None)
                    _BATCH_CANCEL_EVENTS.pop(old_b, None)


def batch_generate(cid: str, actor: str, restricted: bool, body: dict | None = None, *,
                   approved_node_ids: set[str] | frozenset[str] | list[str] | None = None,
                   allow_paid: bool | None = None,
                   finalize_smart_film_ids: list[str] | None = None) -> dict[str, Any]:
    body = body or {}
    req_id = str(body.get("client_request_id") or "").strip()
    if not req_id or not _REQ_ID_RE.fullmatch(req_id):
        raise CanvasError(400, "缺少有效的 client_request_id")
    only_missing = body.get("only_missing", True) is not False
    include_upstream = body.get("include_upstream", True) is not False
    caller_sid = CALLER_SESSION.get()
    caller_session_job = CALLER_SESSION_JOB.get()
    approved_set = frozenset(str(x) for x in approved_node_ids if x) if approved_node_ids is not None else None

    lock_fd: int | None = None
    cancel_ev: threading.Event | None = None
    should_spawn = False
    transferred = False
    receipt_written = False
    batch_id = ""
    receipt_key = f"batch:{req_id}"

    try:
        with _canvas_lock(cid) as cdir:
            doc = _read_canvas_doc(cid)
            _check_canvas_access(doc, actor, restricted)
            cur_rev = int(doc.get("rev") or 1)
            # 幂等去重优先于 base_rev 409，避免超时重试被已推高的 rev 拒绝；同时清理上一次进程重启遗留的孤儿回执
            receipts = doc.setdefault("receipts", {})
            if receipt_key in receipts:
                rec = receipts[receipt_key]
                rec_st = str(rec.get("status") or "")
                rec_ts = _to_unix_ts(rec.get("created_at"))
                is_stale_orphan = (
                    rec_st in ("starting", "started", "running")
                    and (rec_ts < _SERVER_BOOT_TS or (rec_st == "starting" and (now_ts() - rec_ts) > _STARTING_RECEIPT_TTL_S))
                    and not _batch_lock_is_live(cid)
                )
                if is_stale_orphan:
                    receipts.pop(receipt_key, None)
                else:
                    live_final_tid = str(rec.get("final_task_id") or "")
                    with _BATCH_LOCK:
                        bmem = _BATCH_RUNS.get(str(rec.get("batch_id") or ""))
                        if bmem and bmem.get("final_task_id"):
                            live_final_tid = str(bmem["final_task_id"])
                    return {
                        "ok": True,
                        "deduplicated": True,
                        "batch_id": rec.get("batch_id") or "",
                        "status": rec_st or "started",
                        "rev": cur_rev,
                        "waves": rec.get("waves") or [],
                        "queued_node_ids": rec.get("queued_node_ids") or [],
                        "skipped_node_ids": rec.get("skipped_node_ids") or [],
                        "finalize_smart_film": bool(rec.get("finalize_smart_film")),
                        "final_task_id": live_final_tid,
                    }

            base_rev = body.get("base_rev")
            if base_rev is not None:
                try:
                    base_rev = int(base_rev)
                except (TypeError, ValueError):
                    raise CanvasError(400, "base_rev 必须是整数")
                if base_rev != cur_rev:
                    hydrated = hydrate_canvas(doc, actor, restricted)
                    raise CanvasError(409, {
                        "conflict_type": "canvas_rev",
                        "detail": "画布已在其他窗口更新，已保留你的本地草稿",
                        "current_rev": cur_rev,
                        "canvas": _public_canvas(doc, hydrated),
                    })

            with _BATCH_LOCK:
                if cid in _BATCH_ACTIVE_BY_CID:
                    raise CanvasError(409, "当前画布已有正在执行的批量生成任务，请等待完成后再试")

            nodes = doc.get("nodes") or []
            edges = doc.get("edges") or []
            nodes_by_id = {str(n.get("id") or ""): n for n in nodes}

            seed_ids: set[str] = set()
            for_smart_film_id = str(body.get("for_smart_film_id") or "").strip()
            finalize_smart_film = bool(body.get("finalize_smart_film")) and bool(for_smart_film_id)
            eff_finalize_ids: list[str] = (
                list(dict.fromkeys(str(x) for x in finalize_smart_film_ids if x))
                if finalize_smart_film_ids
                else ([for_smart_film_id] if finalize_smart_film else [])
            )
            raw_targets = body.get("target_node_ids")

            if for_smart_film_id:
                sf = nodes_by_id.get(for_smart_film_id)
                if sf is None or sf.get("type") != "smart_film":
                    raise CanvasError(404, "指定的智能成片节点不存在")
                queue = [for_smart_film_id]
                visited = {for_smart_film_id}
                while queue:
                    cur = queue.pop(0)
                    for e in edges:
                        if e.get("target") == cur:
                            src = str(e.get("source") or "")
                            if src in nodes_by_id and src not in visited:
                                visited.add(src)
                                seed_ids.add(src)
                                queue.append(src)
            elif isinstance(raw_targets, list):
                for tid in raw_targets:
                    nid = str(tid or "").strip()
                    n = nodes_by_id.get(nid)
                    if n is None:
                        continue
                    if n.get("type") == "section":
                        for child in nodes:
                            if child.get("parentId") == nid:
                                seed_ids.add(str(child.get("id") or ""))
                    else:
                        seed_ids.add(nid)
                if include_upstream:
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
            else:
                seed_ids = set(nodes_by_id.keys())

            # 对全部 seed_ids 先做全子图环检测，避免 only_missing=True 跳过已就绪节点后放过循环依赖
            _build_topological_waves(seed_ids, edges, nodes_by_id)

            hydrated = hydrate_canvas(doc, actor, restricted)
            to_run: set[str] = set()
            skipped: list[str] = []
            for nid in sorted(seed_ids):
                if approved_set is not None and nid not in approved_set:
                    continue
                n = nodes_by_id.get(nid)
                if n is None or not _is_node_generatable(n):
                    continue
                h = hydrated.get(nid) or {}
                if only_missing and _node_already_ready_clean(
                    n, h, doc=doc, edges=edges, actor=actor, restricted=restricted,
                ):
                    skipped.append(nid)
                    continue
                to_run.add(nid)

            if allow_paid is False:
                paid_hits = []
                for nid in sorted(to_run):
                    mlabel, is_paid = classify_node_model_paid(nodes_by_id[nid])
                    if is_paid:
                        paid_hits.append(f"{nid}({mlabel})")
                if paid_hits:
                    raise CanvasError(
                        400,
                        f"以下节点使用外部付费模型：{', '.join(paid_hits)}，请先向用户确认并以 confirm_paid=true 重试",
                    )

            waves = _build_topological_waves(to_run, edges, nodes_by_id)
            flat_ids = [nid for w in waves for nid in w]
            batch_id = f"bat-{secrets.token_hex(6)}"
            should_spawn = bool(flat_ids or eff_finalize_ids)

            if should_spawn:
                # 跨进程非阻塞独占锁 <canvas_dir>/batch.lock（由后台线程持至终态关闭）
                lpath = cdir / "batch.lock"
                lfd = os.open(lpath, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
                try:
                    fcntl.flock(lfd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    os.close(lfd)
                    raise CanvasError(409, "当前画布已有正在执行的批量生成任务，请等待完成后再试")
                except OSError as e:
                    os.close(lfd)
                    raise CanvasError(500, f"无法获取批量生成锁：{e}")
                lock_fd = lfd
                try:
                    os.ftruncate(lock_fd, 0)
                    os.lseek(lock_fd, 0, os.SEEK_SET)
                    os.write(lock_fd, f"{os.getpid()}:{batch_id}:{now_ts()}\n".encode("utf-8"))
                except OSError:
                    pass

            receipts[receipt_key] = {
                "status": "starting" if should_spawn else "done",
                "batch_id": batch_id,
                "waves": waves,
                "queued_node_ids": flat_ids,
                "skipped_node_ids": skipped,
                "finalize_smart_film": bool(eff_finalize_ids),
                "for_smart_film_id": for_smart_film_id or (eff_finalize_ids[0] if eff_finalize_ids else ""),
                "finalize_smart_film_ids": eff_finalize_ids,
                "final_task_id": "",
                "created_at": now_ts(),
            }
            doc["receipts"] = _trim_receipts(doc["receipts"])
            _write_canvas_doc(cid, doc)
            receipt_written = True

            if should_spawn:
                cancel_ev = threading.Event()
                with _BATCH_LOCK:
                    _BATCH_ACTIVE_BY_CID[cid] = batch_id
                    _BATCH_CANCEL_EVENTS[batch_id] = cancel_ev
                    _BATCH_RUNS[batch_id] = {
                        "id": batch_id,
                        "cid": cid,
                        "status": "running",
                        "waves": waves,
                        "queued_node_ids": flat_ids,
                        "skipped_node_ids": skipped,
                        "for_smart_film_id": for_smart_film_id or (eff_finalize_ids[0] if eff_finalize_ids else ""),
                        "finalize_smart_film": bool(eff_finalize_ids),
                        "finalize_smart_film_ids": eff_finalize_ids,
                        "final_task_id": "",
                        "errors": {},
                        "caller_sid": caller_sid,
                        "updated": now_ts(),
                    }

        if should_spawn:
            t = threading.Thread(
                target=_run_batch_worker,
                args=(batch_id, cid, actor, restricted),
                kwargs={
                    "req_id": req_id, "waves": waves, "edges": deepcopy(edges),
                    "only_missing": only_missing,
                    "caller_sid": caller_sid,
                    "caller_session_job": caller_session_job,
                    "for_smart_film_id": for_smart_film_id,
                    "finalize_smart_film": finalize_smart_film,
                    "finalize_smart_film_ids": eff_finalize_ids,
                    "approved_node_ids": approved_set,
                    "allow_paid": allow_paid,
                    "cancel_ev": cancel_ev,
                    "lock_fd": lock_fd,
                },
                name=f"canvas-batch-{batch_id}",
                daemon=True,
            )
            try:
                t.start()
            except BaseException as exc:
                raise CanvasError(500, f"启动批量生成线程失败：{exc}") from exc
            transferred = True
    except BaseException:
        if not transferred:
            if lock_fd is not None:
                try:
                    os.close(lock_fd)
                except OSError:
                    pass
                lock_fd = None
            if batch_id:
                with _BATCH_LOCK:
                    if _BATCH_ACTIVE_BY_CID.get(cid) == batch_id:
                        _BATCH_ACTIVE_BY_CID.pop(cid, None)
                    _BATCH_RUNS.pop(batch_id, None)
                    _BATCH_CANCEL_EVENTS.pop(batch_id, None)
            if should_spawn and receipt_written:
                _drop_starting_receipt(cid, receipt_key)
        raise

    if should_spawn:
        # 线程启动成功后将回执从 starting 升级为 started（不覆盖已快速结束的终态）
        try:
            with _canvas_lock(cid):
                doc2 = _read_canvas_doc(cid)
                r2 = (doc2.get("receipts") or {}).get(receipt_key)
                if isinstance(r2, dict) and r2.get("status") == "starting":
                    r2["status"] = "started"
                    _write_canvas_doc(cid, doc2)
        except Exception:  # noqa: BLE001
            pass

    return {
        "ok": True,
        "deduplicated": False,
        "batch_id": batch_id,
        "rev": cur_rev,
        "waves": waves,
        "queued_node_ids": flat_ids,
        "skipped_node_ids": skipped,
        "finalize_smart_film": bool(eff_finalize_ids),
    }


# ── 双向工单展开（POST /api/canvas/{cid}/expand-job）────────────────────────

def _unique_nid(existing: set[str], base: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9_.:-]", "_", base).strip("_") or "n"
    if not clean[0].isalnum():
        clean = "n" + clean
    cand = clean[:56]
    if cand not in existing:
        existing.add(cand)
        return cand
    for i in range(2, 9999):
        c2 = f"{clean[:48]}_{i}"
        if c2 not in existing:
            existing.add(c2)
            return c2
    tok = f"n_{secrets.token_hex(6)}"
    existing.add(tok)
    return tok


def _remap_planned_graph_ids(
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    existing_ids: set[str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Remap any planned node IDs that collided concurrently with existing_ids."""
    taken = set(existing_ids)
    remap: dict[str, str] = {}
    for n in nodes:
        old_id = str(n.get("id") or "")
        if old_id in taken:
            remap[old_id] = _unique_nid(taken, old_id)
        else:
            taken.add(old_id)
    if not remap:
        return nodes, edges
    out_nodes: list[dict[str, Any]] = []
    for n in nodes:
        n2 = deepcopy(n)
        nid = str(n2.get("id") or "")
        n2["id"] = remap.get(nid, nid)
        if n2.get("parentId"):
            n2["parentId"] = remap.get(str(n2["parentId"]), str(n2["parentId"]))
        data = n2.get("data")
        if isinstance(data, dict):
            if isinstance(data.get("shot_order"), list):
                data["shot_order"] = [remap.get(str(x), str(x)) for x in data["shot_order"]]
            if isinstance(data.get("muted_shots"), list):
                data["muted_shots"] = [remap.get(str(x), str(x)) for x in data["muted_shots"]]
        out_nodes.append(n2)
    out_edges: list[dict[str, Any]] = []
    seen_eids: set[str] = set()
    for e in edges:
        e2 = deepcopy(e)
        src = remap.get(str(e2.get("source") or ""), str(e2.get("source") or ""))
        tgt = remap.get(str(e2.get("target") or ""), str(e2.get("target") or ""))
        sh = str(e2.get("sourceHandle") or "out")
        th = str(e2.get("targetHandle") or "ref")
        e2["source"] = src
        e2["target"] = tgt
        eid = _unique_edge_id(src, sh, tgt, th, seen_eids)
        seen_eids.add(eid)
        e2["id"] = eid
        out_edges.append(e2)
    return out_nodes, out_edges


def plan_expand_job(
    job_id: str,
    actor: str,
    restricted: bool,
    doc: dict[str, Any],
    *,
    anchor_x: float = 80.0,
    anchor_y: float = 80.0,
    id_seed: str | None = None,
    trusted_urls_out: list[str] | None = None,
    allowed_jobs: set[str] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """无锁规划工单展开为分区化画布节点与连线（供 HTTP expand_job 与 canvas_agent 共享，严格不持 _canvas_lock）。"""
    _check_canvas_access(doc, actor, restricted)
    _require_job_read(job_id, actor, restricted, canvas_doc=doc, allowed_jobs=allowed_jobs)
    _require_job_write(job_id, actor, restricted, canvas_doc=doc, allowed_jobs=allowed_jobs)

    d = store.job_dir(job_id)
    if not d.is_dir():
        raise CanvasError(404, f"找不到工单 {job_id}")

    # store.job_geninfo 与 store._job_project 均经沙箱隔离进程（vk __inspect__）读取，绝不在宿主进程 exec .py
    with _actor_context(actor):
        geninfo = store.job_geninfo(d, job_id)
        proj = store._job_project(d)
    if not isinstance(geninfo, dict):
        raise CanvasError(422, f"无法解析工单 {job_id} 的画布定义，请确认画布文件无语法或安全错误")
    summary = _job_summary_item(job_id, d) or {"title": job_id, "aspect": "9:16"}
    job_title = str(summary.get("title") or job_id)[:60]
    gen_defaults = geninfo.get("gen") or {}
    video_model = str(gen_defaults.get("video_model") or "h3")
    video_aspect = normalize_aspect(gen_defaults.get("aspect") or summary.get("aspect"), fallback="9:16")
    dur_default = float(gen_defaults.get("duration_default") or 5.0)
    images_info = list(geninfo.get("images") or [])
    shots_info = [s for s in (geninfo.get("shots") or []) if s.get("kind") != "blank"]
    if not images_info and not shots_info:
        raise CanvasError(422, f"工单 {job_id} 中没有可展开的图片或分镜镜头")

    proj_audio = getattr(proj, "audio", None) if proj is not None else None
    proj_sub = getattr(proj, "subtitle", None) if proj is not None else None
    proj_edit = getattr(proj, "edit", None) if proj is not None else None
    proj_shots_by_id = {
        str(getattr(s, "id", "")): s for s in (getattr(proj, "shots", None) or [])
    } if proj is not None else {}
    bgm_cues = list(getattr(proj_audio, "bgm", None) or [])

    # 锁外预核验公网 BGM URL（拒绝私网/回环）及查询本地 BGM 库
    verified_expanded_bgm_urls: list[str] = []
    bgm_records_by_asset: dict[str, dict[str, Any] | None] = {}
    for cue in bgm_cues[:_MAX_SMART_FILM_BGM]:
        raw_asset = str(getattr(cue, "asset", "") or "").strip()
        if not raw_asset:
            continue
        if raw_asset.startswith(("http://", "https://")):
            try:
                _pinned_public_target(raw_asset)
                if raw_asset not in verified_expanded_bgm_urls:
                    verified_expanded_bgm_urls.append(raw_asset)
            except CanvasError:
                pass
        elif not raw_asset.startswith("asset://") and raw_asset not in bgm_records_by_asset:
            bgm_records_by_asset[raw_asset] = _lookup_bgm_record(raw_asset)

    if trusted_urls_out is not None:
        for u in verified_expanded_bgm_urls:
            if u not in trusted_urls_out:
                trusted_urls_out.append(u)

    if id_seed:
        # 确定性 ID（供 canvas_mutate 幂等重放不重复创建）
        existing_ids: set[str] = set()
        tag = hashlib.sha1(f"{id_seed}|{job_id}".encode("utf-8")).hexdigest()[:8]
    else:
        existing_ids = {str(n.get("id") or "") for n in (doc.get("nodes") or [])}
        tag = re.sub(r"[^A-Za-z0-9_-]", "", job_id)[-12:] or secrets.token_hex(4)

    new_nodes: list[dict[str, Any]] = []
    new_edges: list[dict[str, Any]] = []

    img_entries: list[dict[str, Any]] = []
    ref_key_to_nid: dict[str, str] = {}
    file_to_nid: dict[str, str] = {}

    for im in images_info:
        iname = str(im.get("name") or "").strip()
        if not iname:
            continue
        ikind = str(im.get("kind") or "scene").strip().lower()
        role = {"persona": "character", "scene": "scene", "prop": "prop"}.get(ikind, "storyboard")
        nid = _unique_nid(existing_ids, f"img_{tag}_{iname}")
        img_entries.append({
            "nid": nid,
            "name": iname,
            "role": role,
            "slot_id": iname,
            "prompt": str(im.get("prompt") or ""),
            "model": str(im.get("model") or gen_defaults.get("image_model") or "qwen-image-2.1"),
            "aspect": normalize_aspect(store._size_to_aspect(im.get("size")) or video_aspect, fallback=video_aspect),
            "asset_file": str(im.get("file") or "").strip() or None,
            "direct_file": bool(im.get("direct_file")),
            "refs": list(im.get("refs") or []),
        })
        ref_key_to_nid[iname] = nid
        ref_key_to_nid[f"{ikind}:{iname}"] = nid
        ref_key_to_nid[f"img:{iname}"] = nid
        if im.get("file"):
            file_to_nid[str(im["file"])] = nid

    for sh in shots_info:
        for item in [*(sh.get("ref_items") or []), *([sh["first_frame"]] if sh.get("first_frame") else [])]:
            if not isinstance(item, dict):
                continue
            rstr = str(item.get("ref") or "").strip()
            rfile = str(item.get("file") or "").strip()
            if (rstr and rstr in ref_key_to_nid) or (rfile and rfile in file_to_nid):
                continue
            if not rfile:
                continue
            nid = _unique_nid(existing_ids, f"ref_{tag}_{len(img_entries) + 1}")
            img_entries.append({
                "nid": nid,
                "name": Path(rfile).stem[:32] or f"参考图 {len(img_entries) + 1}",
                "role": "character" if "personas_v2" in rfile else "prop",
                "slot_id": "",
                "prompt": "",
                "model": "qwen-image-2.1",
                "aspect": video_aspect,
                "asset_file": rfile,
                "direct_file": True,
                "refs": [],
            })
            if rstr:
                ref_key_to_nid[rstr] = nid
            file_to_nid[rfile] = nid

    cursor_x = anchor_x
    col_gap = 72.0
    pad_x = 28.0
    pad_top = 64.0
    pad_bot = 32.0

    if img_entries:
        sec_img_id = _unique_nid(existing_ids, f"sec_img_{tag}")
        cols = 2 if len(img_entries) > 3 else 1
        card_w, card_h, gap_x, gap_y = 280.0, 260.0, 28.0, 28.0
        rows = max(1, math.ceil(len(img_entries) / cols))
        sec_w = pad_x * 2 + cols * card_w + (cols - 1) * gap_x
        sec_h = pad_top + rows * card_h + (rows - 1) * gap_y + pad_bot
        new_nodes.append({
            "id": sec_img_id,
            "type": "section",
            "position": {"x": cursor_x, "y": anchor_y},
            "style": {"width": sec_w, "height": sec_h},
            "data": {
                "title": "角色与场景设定",
                "section_kind": "character",
                "tint": "blue",
                "collapsed": False,
            },
        })
        for idx, entry in enumerate(img_entries):
            c = idx % cols
            r = idx // cols
            ndata: dict[str, Any] = {
                "title": entry["name"],
                "image_role": entry["role"],
                "aspect": entry["aspect"],
                "model": entry["model"],
                "draft_prompt": entry["prompt"],
            }
            if entry["slot_id"] and not entry["direct_file"]:
                ndata["job_id"] = job_id
                ndata["slot_id"] = entry["slot_id"]
            elif entry["asset_file"]:
                ndata["asset_file"] = entry["asset_file"]
            new_nodes.append({
                "id": entry["nid"],
                "type": "image",
                "parentId": sec_img_id,
                "position": {"x": pad_x + c * (card_w + gap_x), "y": pad_top + r * (card_h + gap_y)},
                "data": ndata,
            })
        for entry in img_entries:
            for ref in entry["refs"]:
                if not isinstance(ref, dict):
                    continue
                src_nid = ref_key_to_nid.get(str(ref.get("ref") or "")) or file_to_nid.get(str(ref.get("file") or ""))
                if src_nid and src_nid != entry["nid"]:
                    new_edges.append({
                        "id": f"e-{src_nid}-out-{entry['nid']}-ref"[:160],
                        "source": src_nid, "target": entry["nid"],
                        "sourceHandle": "out", "targetHandle": "ref",
                    })
        cursor_x += sec_w + col_gap

    video_nids: list[str] = []
    muted_video_nids: list[str] = []
    detected_transition = ""
    if shots_info:
        sec_vid_id = _unique_nid(existing_ids, f"sec_vid_{tag}")
        cols = 3 if len(shots_info) >= 5 else (2 if len(shots_info) >= 2 else 1)
        card_w, card_h, gap_x, gap_y = 320.0, 290.0, 32.0, 32.0
        rows = max(1, math.ceil(len(shots_info) / cols))
        sec_w = pad_x * 2 + cols * card_w + (cols - 1) * gap_x
        sec_h = pad_top + rows * card_h + (rows - 1) * gap_y + pad_bot
        new_nodes.append({
            "id": sec_vid_id,
            "type": "section",
            "position": {"x": cursor_x, "y": anchor_y},
            "style": {"width": sec_w, "height": sec_h},
            "data": {
                "title": "分镜视频",
                "section_kind": "shots",
                "tint": "violet",
                "collapsed": False,
            },
        })
        for idx, sh in enumerate(shots_info):
            sid = str(sh.get("id") or f"S{idx + 1:02d}")
            vnid = _unique_nid(existing_ids, f"vid_{tag}_{sid}")
            video_nids.append(vnid)
            psh = proj_shots_by_id.get(sid)
            if psh is not None:
                if getattr(psh, "mute", False):
                    muted_video_nids.append(vnid)
                tr_out = str(getattr(psh, "transition_out", "") or "").strip()
                if tr_out and not detected_transition and tr_out in _VALID_TRANSITIONS:
                    detected_transition = tr_out
            dur_val = sh.get("duration")
            try:
                dur_f = float(dur_val) if dur_val is not None else dur_default
            except (TypeError, ValueError):
                dur_f = dur_default
            c = idx % cols
            r = idx // cols
            vdata: dict[str, Any] = {
                "title": f"{sid} 分镜",
                "shot_code": sid,
                "job_id": job_id,
                "slot_id": sid,
                "model": video_model,
                "aspect": video_aspect,
                "duration": max(4.0, min(15.0, round(dur_f, 2))),
                "draft_prompt": str(sh.get("prompt") or sh.get("action") or ""),
            }
            dtxt = str(sh.get("text") or "").strip()
            if dtxt:
                vdata["dialogue_text"] = dtxt
            new_nodes.append({
                "id": vnid,
                "type": "video",
                "parentId": sec_vid_id,
                "position": {"x": pad_x + c * (card_w + gap_x), "y": pad_top + r * (card_h + gap_y)},
                "data": vdata,
            })
            ff_item = sh.get("first_frame")
            ff_src = None
            if isinstance(ff_item, dict):
                ff_src = ref_key_to_nid.get(str(ff_item.get("ref") or "")) or file_to_nid.get(str(ff_item.get("file") or ""))
                if ff_src:
                    new_edges.append({
                        "id": f"e-{ff_src}-out-{vnid}-first_frame"[:160],
                        "source": ff_src, "target": vnid,
                        "sourceHandle": "out", "targetHandle": "first_frame",
                    })
            for r_item in (sh.get("ref_items") or []):
                if not isinstance(r_item, dict):
                    continue
                r_src = ref_key_to_nid.get(str(r_item.get("ref") or "")) or file_to_nid.get(str(r_item.get("file") or ""))
                if r_src and r_src != ff_src:
                    new_edges.append({
                        "id": f"e-{r_src}-out-{vnid}-ref"[:160],
                        "source": r_src, "target": vnid,
                        "sourceHandle": "out", "targetHandle": "ref",
                    })
        cursor_x += sec_w + col_gap

    audio_nids: list[str] = []
    bgm_level = -32.0
    if bgm_cues:
        sec_aud_id = _unique_nid(existing_ids, f"sec_aud_{tag}")
        card_w, card_h, gap_y = 288.0, 190.0, 24.0
        sec_w = pad_x * 2 + card_w
        sec_h = pad_top + len(bgm_cues) * card_h + max(0, len(bgm_cues) - 1) * gap_y + pad_bot
        new_nodes.append({
            "id": sec_aud_id,
            "type": "section",
            "position": {"x": cursor_x, "y": anchor_y},
            "style": {"width": sec_w, "height": sec_h},
            "data": {
                "title": "配乐与音频",
                "section_kind": "audio",
                "tint": "green",
                "collapsed": False,
            },
        })
        for idx, cue in enumerate(bgm_cues[:_MAX_SMART_FILM_BGM]):
            asset = str(getattr(cue, "asset", "") or "").strip()
            if not asset:
                continue
            if idx == 0 and getattr(cue, "level_dbfs", None) is not None:
                try:
                    bgm_level = float(cue.level_dbfs)
                except (TypeError, ValueError):
                    pass
            anid = _unique_nid(existing_ids, f"aud_{tag}_{idx + 1}")
            audio_nids.append(anid)
            is_url = asset.startswith(("http://", "https://", "asset://"))
            bgm_rec = None if is_url else bgm_records_by_asset.get(asset)
            adata: dict[str, Any] = {
                "title": (bgm_rec["name"] if bgm_rec else f"BGM {idx + 1}"),
                "audio_mode": "bgm_library",
                "bgm_id": None if is_url else asset,
                "remote_url": asset if is_url else (bgm_rec.get("remote_url") if bgm_rec else None),
                "audio_duration": bgm_rec.get("duration") if bgm_rec else None,
            }
            new_nodes.append({
                "id": anid,
                "type": "audio",
                "parentId": sec_aud_id,
                "position": {"x": pad_x, "y": pad_top + idx * (card_h + gap_y)},
                "data": adata,
            })
        cursor_x += sec_w + col_gap

    sec_film_id = _unique_nid(existing_ids, f"sec_film_{tag}")
    film_nid = _unique_nid(existing_ids, f"film_{tag}")
    sec_w, sec_h = 496.0, 480.0
    new_nodes.append({
        "id": sec_film_id,
        "type": "section",
        "position": {"x": cursor_x, "y": anchor_y},
        "style": {"width": sec_w, "height": sec_h},
        "data": {
            "title": "智能成片",
            "section_kind": "film",
            "tint": "amber",
            "collapsed": False,
        },
    })
    film_aspect = video_aspect if video_aspect in RENDERABLE_ASPECTS else "9:16"
    sub_enabled = bool(getattr(proj_sub, "enabled", False)) if proj_sub is not None else False
    sub_style = str(getattr(proj_sub, "style", "stroke_shadow") or "stroke_shadow")
    if sub_style not in valid_subtitle_styles():
        sub_style = "stroke_shadow"
    keep_src_audio = bool(getattr(proj_audio, "keep_source_audio", True)) if proj_audio is not None else True
    trim_b = bool(getattr(proj_edit, "trim_breath", False)) if proj_edit is not None else False
    new_nodes.append({
        "id": film_nid,
        "type": "smart_film",
        "parentId": sec_film_id,
        "position": {"x": pad_x, "y": pad_top},
        "data": {
            "title": job_title,
            # SmartFilmNode 保持未绑定（首次合成时分配独立 smart_film 工单），绝不覆写被展开的原 Studio 工单
            "job_id": "",
            "source_job_id": job_id,
            "slot_id": "",
            "shot_order": list(video_nids),
            "muted_shots": muted_video_nids,
            "film_aspect": film_aspect,
            "transition": detected_transition,
            "subtitles_enabled": sub_enabled,
            "subtitle_style": sub_style,
            "keep_source_audio": keep_src_audio,
            "bgm_level_dbfs": max(-60.0, min(-6.0, bgm_level)),
            "trim_breath": trim_b,
        },
    })
    for vnid in video_nids:
        new_edges.append({
            "id": f"e-{vnid}-out-{film_nid}-shots"[:160],
            "source": vnid, "target": film_nid,
            "sourceHandle": "out", "targetHandle": "shots",
        })
    for anid in audio_nids:
        new_edges.append({
            "id": f"e-{anid}-out-{film_nid}-bgm"[:160],
            "source": anid, "target": film_nid,
            "sourceHandle": "out", "targetHandle": "bgm",
        })

    return new_nodes, new_edges


def expand_job(cid: str, actor: str, restricted: bool, body: dict | None = None) -> dict[str, Any]:
    """将多镜头 Studio 工单展开为带分组与连线的完整画布管线（只注册 (job_id, slot_id)，不复制素材、不在宿主进程 exec .py）。"""
    body = body or {}
    raw_ref = str(body.get("ref") or "").strip()
    job_id = _parse_job_ref(raw_ref)

    try:
        anchor_x = float(body.get("anchor_x", 80.0))
        anchor_y = float(body.get("anchor_y", 80.0))
    except (TypeError, ValueError):
        anchor_x, anchor_y = 80.0, 80.0
    if not math.isfinite(anchor_x):
        anchor_x = 80.0
    if not math.isfinite(anchor_y):
        anchor_y = 80.0

    # 先验证访问权限并在锁外完成工单结构规划（含 geninfo/proj 沙箱读取与公网 BGM 预检）
    doc_check = _read_canvas_doc(cid)
    trusted_urls: list[str] = []
    planned_nodes, planned_edges = plan_expand_job(
        job_id, actor, restricted, doc_check,
        anchor_x=anchor_x, anchor_y=anchor_y,
        trusted_urls_out=trusted_urls,
    )

    with _canvas_lock(cid):
        doc = _read_canvas_doc(cid)
        _check_canvas_access(doc, actor, restricted)
        cur_rev = int(doc.get("rev") or 1)
        base_rev = body.get("base_rev")
        if base_rev is not None:
            try:
                base_rev = int(base_rev)
            except (TypeError, ValueError):
                raise CanvasError(400, "base_rev 必须是整数")
            if base_rev != cur_rev:
                hydrated = hydrate_canvas(doc, actor, restricted)
                raise CanvasError(409, {
                    "conflict_type": "canvas_rev",
                    "detail": "画布已在其他窗口更新，已保留你的本地草稿",
                    "current_rev": cur_rev,
                    "canvas": _public_canvas(doc, hydrated),
                })

        existing_ids = {str(n.get("id") or "") for n in (doc.get("nodes") or [])}
        new_nodes, new_edges = _remap_planned_graph_ids(planned_nodes, planned_edges, existing_ids)

        if trusted_urls:
            turls = list(doc.get("trusted_audio_urls") or [])
            for u in trusted_urls:
                if u not in turls:
                    turls.append(u)
            doc["trusted_audio_urls"] = turls[-128:]

        # 合并、校验并按父分区在前顺序持久化（不向 doc["jobs"] 注入外部/会话工单的伪造写归属）
        all_nodes = _sanitize_nodes([*(doc.get("nodes") or []), *new_nodes])
        valid_ids = {n["id"] for n in all_nodes}
        node_types = {n["id"]: str(n.get("type") or "video") for n in all_nodes}
        all_edges = _sanitize_edges(
            [*(doc.get("edges") or []), *new_edges],
            valid_node_ids=valid_ids,
            node_types=node_types,
        )
        doc["nodes"] = all_nodes
        doc["edges"] = all_edges
        doc["rev"] = cur_rev + 1
        doc["updated_at"] = now_ts()
        _write_canvas_doc(cid, doc)
        hydrated = hydrate_canvas(doc, actor, restricted)

    return {
        "ok": True,
        "rev": doc["rev"],
        "job_id": job_id,
        "added_node_ids": [n["id"] for n in new_nodes],
        "added_edge_ids": [e["id"] for e in new_edges],
        "canvas": _public_canvas(doc, hydrated),
    }
