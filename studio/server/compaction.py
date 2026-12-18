"""压缩（context compaction）——pi agent 压缩逻辑的严格移植（禁止自创，逐函数对照）"""
from __future__ import annotations

import json
import math

COMPACT_RESERVE_TOKENS = 48 * 1024  # 48k tokens
DEFAULT_COMPACTION_SETTINGS = {
    "enabled": True,
    "reserveTokens": COMPACT_RESERVE_TOKENS,
    "keepRecentTokens": 20000,
}

ESTIMATED_IMAGE_CHARS = 4800  # pi：一个 image 块按 4800 字符估 token
TOOL_RESULT_MAX_CHARS = 2000  # pi：序列化进摘要时工具结果的最大字符数

# ── 摘要 prompt（逐字抄自 pi compaction.js / utils.js，勿改）────────────
SUMMARIZATION_SYSTEM_PROMPT = """You are a context summarization assistant. Your task is to read a conversation between a user and an AI assistant, then produce a structured summary following the exact format specified.

Do NOT continue the conversation. Do NOT respond to any questions in the conversation. ONLY output the structured summary."""

SUMMARIZATION_PROMPT = """The messages above are a conversation to summarize. Create a structured context checkpoint summary that another LLM will use to continue the work.

Use this EXACT format:

## Goal
[What is the user trying to accomplish? Can be multiple items if the session covers different tasks.]

## Constraints & Preferences
- [Any constraints, preferences, or requirements mentioned by user]
- [Or "(none)" if none were mentioned]

## Progress
### Done
- [x] [Completed tasks/changes]

### In Progress
- [ ] [Current work]

### Blocked
- [Issues preventing progress, if any]

## Key Decisions
- **[Decision]**: [Brief rationale]

## Next Steps
1. [Ordered list of what should happen next]

## Critical Context
- [Any data, examples, or references needed to continue]
- [Or "(none)" if not applicable]

Keep each section concise. Preserve exact file paths, function names, and error messages."""

UPDATE_SUMMARIZATION_INSTRUCTIONS = """Update the existing structured summary with new information. RULES:
- PRESERVE all existing information from the previous summary
- ADD new progress, decisions, and context from the new messages
- UPDATE the Progress section: move items from "In Progress" to "Done" when completed
- UPDATE "Next Steps" based on what was accomplished
- PRESERVE exact file paths, function names, and error messages
- If something is no longer relevant, you may remove it

Use this EXACT format:

## Goal
[Preserve existing goals, add new ones if the task expanded]

## Constraints & Preferences
- [Preserve existing, add new ones discovered]

## Progress
### Done
- [x] [Include previously done items AND newly completed items]

### In Progress
- [ ] [Current work - update based on progress]

### Blocked
- [Current blockers - remove if resolved]

## Key Decisions
- **[Decision]**: [Brief rationale] (preserve all previous, add new)

## Next Steps
1. [Update based on current state]

## Critical Context
- [Preserve important context, add new if needed]

Keep each section concise. Preserve exact file paths, function names, and error messages."""

UPDATE_SUMMARIZATION_PROMPT = f"""The messages above are NEW conversation messages to incorporate into the existing summary provided in <previous-summary> tags.

{UPDATE_SUMMARIZATION_INSTRUCTIONS}"""

TURN_PREFIX_SUMMARIZATION_PROMPT = """This is the PREFIX of a turn that was too large to keep. The SUFFIX (recent work) is retained.

Summarize the prefix to provide context for the retained suffix:

## Original Request
[What did the user ask for in this turn?]

## Early Progress
- [Key decisions and work done in the prefix]

## Context for Suffix
- [Information needed to understand the retained recent work]

Be concise. Focus on what's needed to understand the kept suffix."""

# ── 摘要入上下文的形式（pi messages.js：convertToLlm 对 compactionSummary 的展开）──
COMPACTION_SUMMARY_PREFIX = """The conversation history before this point was compacted into the following summary:

<summary>
"""
COMPACTION_SUMMARY_SUFFIX = """
</summary>"""


def calculate_context_tokens(usage: dict) -> int:
    """pi calculateContextTokens：原生 totalTokens 优先，否则分量相加。"""
    return usage.get("totalTokens") or (
        usage.get("input", 0) + usage.get("output", 0)
        + usage.get("cacheRead", 0) + usage.get("cacheWrite", 0))


def _content_chars(content) -> int:
    """pi estimateTextAndImageContentChars。"""
    if isinstance(content, str):
        return len(content)
    chars = 0
    for block in content or []:
        if isinstance(block, dict):
            if block.get("type") == "text" and block.get("text"):
                chars += len(block["text"])
            elif block.get("type") == "image":
                chars += ESTIMATED_IMAGE_CHARS
    return chars


def estimate_tokens(message: dict) -> int:
    """pi estimateTokens：chars/4 保守估（向上取整）。"""
    role = message.get("role")
    if role in ("user", "toolResult"):
        return math.ceil(_content_chars(message.get("content")) / 4)
    if role == "assistant":
        chars = 0
        for block in message.get("content") or []:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text":
                chars += len(block.get("text") or "")
            elif block.get("type") == "thinking":
                chars += len(block.get("thinking") or "")
            elif block.get("type") == "toolCall":
                args = block.get("arguments")
                chars += len(block.get("name") or "") + len(
                    json.dumps(args, ensure_ascii=False, separators=(",", ":")) if args else "{}")
        return math.ceil(chars / 4)
    return 0


def _get_assistant_usage(msg: dict):
    """pi getAssistantUsage：只认有有效 usage 的 assistant 消息（aborted/全零跳过）。"""
    if msg.get("role") != "assistant":
        return None
    usage = msg.get("usage")
    if not usage:
        return None
    if msg.get("aborted"):
        return None
    if calculate_context_tokens(usage) <= 0:
        return None
    return usage


def last_assistant_usage_info(messages: list[dict]):
    """pi getLastAssistantUsageInfo：(usage, index) 或 None。"""
    for i in range(len(messages) - 1, -1, -1):
        usage = _get_assistant_usage(messages[i])
        if usage:
            return usage, i
    return None


def estimate_context_tokens(messages: list[dict]) -> dict:
    """pi estimateContextTokens：最后一个有效 usage + 其后消息的估算。"""
    info = last_assistant_usage_info(messages)
    if not info:
        estimated = sum(estimate_tokens(m) for m in messages)
        return {"tokens": estimated, "usageTokens": 0,
                "trailingTokens": estimated, "lastUsageIndex": None}
    usage, idx = info
    usage_tokens = calculate_context_tokens(usage)
    trailing = sum(estimate_tokens(m) for m in messages[idx + 1:])
    return {"tokens": usage_tokens + trailing, "usageTokens": usage_tokens,
            "trailingTokens": trailing, "lastUsageIndex": idx}


def should_compact(context_tokens: int, context_window: int, settings: dict) -> bool:
    """pi shouldCompact：contextTokens > contextWindow - reserveTokens
    （reserveTokens = COMPACT_RESERVE_TOKENS，48k 常量控制）。"""
    if not settings.get("enabled", True):
        return False
    return context_tokens > context_window - settings["reserveTokens"]


def is_cut_point_message(message: dict) -> bool:
    """pi isCutPointMessage：user/assistant 等是切点，toolResult 永远不是
    （工具结果必须跟着它的 tool call 走）。"""
    return message.get("role") in ("user", "assistant")


def is_turn_start_message(message: dict) -> bool:
    """pi isTurnStartMessage：user 起回合；引导消息（steering）与压缩摘要条目不开启新回合。"""
    if message.get("role") != "user":
        return False
    if message.get("_compaction"):
        return False
    if message.get("_steering") or message.get("kind") == "steering":
        return False
    return True


def find_turn_start_index(messages: list[dict], entry_index: int, start_index: int) -> int:
    """pi findTurnStartIndex：往回找包含该 entry 的回合起点（user），找不到 -1。"""
    for i in range(entry_index, start_index - 1, -1):
        if is_turn_start_message(messages[i]):
            return i
    return -1


def find_cut_point(messages: list[dict], start: int, end: int,
                   keep_recent_tokens: int) -> dict:
    """pi findCutPoint：从最新往回累计估算 token，累计 >= keepRecentTokens 停，"""
    cut_points = [i for i in range(start, end) if is_cut_point_message(messages[i])]
    if not cut_points:
        return {"firstKeptEntryIndex": start, "turnStartIndex": -1, "isSplitTurn": False}
    # 从最新往回累计
    accumulated = 0
    cut_index = cut_points[0]  # 默认：从第一条保留（不留 header）
    for i in range(end - 1, start - 1, -1):
        message_tokens = estimate_tokens(messages[i])
        if message_tokens == 0:
            continue
        accumulated += message_tokens
        if accumulated >= keep_recent_tokens:
            # 找该 entry 及之后的最近有效切点
            for c in cut_points:
                if c >= i:
                    cut_index = c
                    break
            break
    # （pi 此处还会往回并相邻的 metadata entry——studio 无此类 entry，空操作）
    starts_turn = is_turn_start_message(messages[cut_index])
    turn_start = -1 if starts_turn else find_turn_start_index(messages, cut_index, start)
    return {"firstKeptEntryIndex": cut_index, "turnStartIndex": turn_start,
            "isSplitTurn": (not starts_turn) and turn_start != -1}


def create_file_ops() -> dict:
    return {"read": set(), "written": set(), "edited": set()}


def extract_file_ops_from_message(message: dict, file_ops: dict) -> None:
    if message.get("role") != "assistant":
        return
    for block in message.get("content") or []:
        if not isinstance(block, dict) or block.get("type") != "toolCall":
            continue
        args = block.get("arguments")
        if not isinstance(args, dict):
            continue
        path = args.get("path")
        if not isinstance(path, str) or not path:
            continue
        name = block.get("name")
        if name == "read":
            file_ops["read"].add(path)
        elif name == "write":
            file_ops["written"].add(path)
        elif name == "edit":
            file_ops["edited"].add(path)


def compute_file_lists(file_ops: dict) -> tuple[list[str], list[str]]:
    """只读文件（未被修改的）与修改文件，各自排序（pi computeFileLists）。"""
    modified = set(file_ops["edited"]) | set(file_ops["written"])
    read_only = sorted(f for f in file_ops["read"] if f not in modified)
    return read_only, sorted(modified)


def format_file_operations(read_files: list[str], modified_files: list[str]) -> str:
    sections = []
    if read_files:
        sections.append("<read-files>\n" + "\n".join(read_files) + "\n</read-files>")
    if modified_files:
        sections.append("<modified-files>\n" + "\n".join(modified_files) + "\n</modified-files>")
    if not sections:
        return ""
    return "\n\n" + "\n\n".join(sections)


_PLAN_STATUS_GLYPH = {
    "done": "[✓]",
    "in_progress": "[→]",
    "pending": "[ ]",
    "failed": "[×]",
    "skipped": "[-]",
}


def compact_plan_record(plan: dict | None) -> dict | None:
    """提炼纯基本类型的计划快照，供压缩摘要展示与跨次压缩延续。"""
    if not isinstance(plan, dict):
        return None
    raw_steps = plan.get("steps")
    if not isinstance(raw_steps, list) or not raw_steps:
        return None
    steps: list[dict] = []
    for item in raw_steps:
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        status = str(item.get("status") or "pending").strip()
        if status not in _PLAN_STATUS_GLYPH:
            status = "pending"
        entry: dict = {"title": title, "status": status}
        sid = str(item.get("id") or "").strip()
        if sid:
            entry["id"] = sid
        note = str(item.get("note") or "").strip()
        if note:
            entry["note"] = note
        steps.append(entry)
    if not steps:
        return None
    out: dict = {"steps": steps}
    rev = plan.get("rev")
    if isinstance(rev, int) and not isinstance(rev, bool) and rev > 0:
        out["rev"] = rev
    explanation = str(plan.get("explanation") or "").strip()
    if explanation:
        out["explanation"] = explanation
    return out


def format_plan_snapshot(plan: dict | None) -> str:
    """将最新执行计划格式化为精简块，附在压缩摘要尾部防止长轮次压缩后遗忘进度。"""
    rec = compact_plan_record(plan)
    if not rec:
        return ""
    rev = rec.get("rev")
    header = f"[当前执行计划]（第 {rev} 版）" if isinstance(rev, int) else "[当前执行计划]"
    lines = [header]
    for step in rec["steps"]:
        glyph = _PLAN_STATUS_GLYPH.get(step["status"], "[ ]")
        sid = f"({step['id']}) " if step.get("id") else ""
        note = f" — {step['note']}" if step.get("note") else ""
        lines.append(f"- {glyph} {sid}{step['title']}{note}")
    if rec.get("explanation"):
        lines.append(f"说明：{rec['explanation']}")
    return "\n\n" + "\n".join(lines)


def _truncate_for_summary(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    truncated = len(text) - max_chars
    return f"{text[:max_chars]}\n\n[... {truncated} more characters truncated]"


def _content_text(content, separator: str = "\n") -> str:
    """pi-ai contentText：str 原样；块数组取 text 块 join。"""
    if isinstance(content, str):
        return content
    return separator.join(
        b.get("text") or "" for b in (content or [])
        if isinstance(b, dict) and b.get("type") == "text")


def serialize_conversation(messages: list[dict]) -> str:
    """pi serializeConversation：把对话序列化成文本，防止模型当成对话续写。
    工具结果截 TOOL_RESULT_MAX_CHARS（摘要不需要全量）。"""
    parts = []
    for msg in messages:
        role = msg.get("role")
        if role == "user":
            content = _content_text(msg.get("content"), "")
            if content:
                parts.append(f"[User]: {content}")
        elif role == "assistant":
            thinking_parts: list[str] = []
            tool_calls: list[str] = []
            for block in msg.get("content") or []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "thinking":
                    thinking_parts.append(block.get("thinking") or "")
                elif block.get("type") == "toolCall":
                    args = block.get("arguments") or {}
                    args_str = ", ".join(
                        f"{k}={json.dumps(v, ensure_ascii=False, separators=(',', ':'))}"
                        for k, v in args.items())
                    tool_calls.append(f"{block.get('name')}({args_str})")
            if thinking_parts:
                parts.append(f"[Assistant thinking]: " + "\n".join(thinking_parts))
            if any(isinstance(b, dict) and b.get("type") == "text"
                   for b in msg.get("content") or []):
                parts.append(f"[Assistant]: {_content_text(msg.get('content'))}")
            if tool_calls:
                parts.append(f"[Assistant tool calls]: " + "; ".join(tool_calls))
        elif role == "toolResult":
            content = _content_text(msg.get("content"), "")
            if content:
                parts.append(f"[Tool result]: {_truncate_for_summary(content, TOOL_RESULT_MAX_CHARS)}")
    return "\n\n".join(parts)


def _generate_summary(messages: list[dict], llm_fn, reserve_tokens: int,
                      model_max_tokens: int, custom_instructions: str | None,
                      previous_summary: str | None) -> tuple[str, dict | None]:
    """pi generateSummaryWithUsage：返回 (text, usage)。"""
    max_tokens = min(math.floor(0.8 * reserve_tokens),
                     model_max_tokens if model_max_tokens > 0 else math.inf)
    base_prompt = UPDATE_SUMMARIZATION_PROMPT if previous_summary else SUMMARIZATION_PROMPT
    if custom_instructions:
        base_prompt = f"{base_prompt}\n\nAdditional focus: {custom_instructions}"
    conversation_text = serialize_conversation(messages)
    prompt_text = f"<conversation>\n{conversation_text}\n</conversation>\n\n"
    if previous_summary:
        prompt_text += f"<previous-summary>\n{previous_summary}\n</previous-summary>\n\n"
    prompt_text += base_prompt
    text, usage = llm_fn(prompt_text, max_tokens)
    return text, usage


def _generate_turn_prefix(messages: list[dict], llm_fn, reserve_tokens: int,
                          model_max_tokens: int) -> tuple[str, dict | None]:
    """pi generateTurnPrefixSummary：回合前缀单独总结（预算 0.5*reserve）。"""
    max_tokens = min(math.floor(0.5 * reserve_tokens),
                     model_max_tokens if model_max_tokens > 0 else math.inf)
    prompt_text = (f"<conversation>\n{serialize_conversation(messages)}\n</conversation>\n\n"
                   f"{TURN_PREFIX_SUMMARIZATION_PROMPT}")
    return llm_fn(prompt_text, max_tokens)


def strip_plan_section(summary: str | None) -> str | None:
    """剥离摘要尾部附带的 [当前执行计划] 块，防止过时计划泄漏进新轮上下文或二次压缩。"""
    if not summary:
        return summary
    wrapped = (
        summary.startswith(COMPACTION_SUMMARY_PREFIX)
        and summary.endswith(COMPACTION_SUMMARY_SUFFIX)
    )
    body = (
        summary[len(COMPACTION_SUMMARY_PREFIX):-len(COMPACTION_SUMMARY_SUFFIX)]
        if wrapped else summary
    )
    marker = "\n\n[当前执行计划]"
    idx = body.rfind(marker)
    if idx != -1:
        tail = body[idx + 2:]
        if "\n## " not in tail and "<read-files>" not in tail and "<modified-files>" not in tail:
            body = body[:idx]
    elif body.startswith("[当前执行计划]"):
        if "\n## " not in body and "<read-files>" not in body and "<modified-files>" not in body:
            body = ""
    if wrapped:
        return COMPACTION_SUMMARY_PREFIX + body + COMPACTION_SUMMARY_SUFFIX
    return body


_strip_plan_snapshot_block = strip_plan_section


def prepare_compaction(context: list[dict], settings: dict,
                       previous_details: dict | None = None) -> dict | None:
    """pi prepareCompaction 的消息列表版"""
    if not context:
        return None
    boundary_start = 0
    previous_summary = None
    if context[0].get("_compaction"):
        previous_summary = _content_text(context[0].get("content"), "")
        # 剥掉前/后缀，得到纯摘要正文（pi 存的是纯 summary，前后缀在 convertToLlm 加）
        if previous_summary.startswith(COMPACTION_SUMMARY_PREFIX):
            previous_summary = previous_summary[len(COMPACTION_SUMMARY_PREFIX):]
        if previous_summary.endswith(COMPACTION_SUMMARY_SUFFIX):
            previous_summary = previous_summary[: -len(COMPACTION_SUMMARY_SUFFIX)]
        previous_summary = strip_plan_section(previous_summary)
        boundary_start = 1
    if boundary_start >= len(context):
        return None
    # pi：tokensBefore = estimateContextTokens(整个会话上下文，含压缩条目)
    tokens_before = estimate_context_tokens(context)["tokens"]
    cut = find_cut_point(context, boundary_start, len(context),
                         settings["keepRecentTokens"])
    # 切在回合中间 → 待总结历史止于回合起点，前缀单独总结
    history_end = cut["turnStartIndex"] if cut["isSplitTurn"] else cut["firstKeptEntryIndex"]
    to_summarize = [m for m in context[boundary_start:history_end] if not m.get("_compaction")]
    turn_prefix = ([m for m in context[cut["turnStartIndex"]:cut["firstKeptEntryIndex"]]
                    if not m.get("_compaction")]
                   if cut["isSplitTurn"] else [])
    if not to_summarize and not turn_prefix:
        return None
    # 文件追踪：先并入上次压缩的 details（pi 从上次 compaction.details 收集）
    file_ops = create_file_ops()
    if previous_details:
        for f in previous_details.get("readFiles") or []:
            file_ops["read"].add(f)
        for f in previous_details.get("modifiedFiles") or []:
            file_ops["edited"].add(f)
    for m in to_summarize:
        extract_file_ops_from_message(m, file_ops)
    for m in turn_prefix:
        extract_file_ops_from_message(m, file_ops)
    return {"cut": cut, "messagesToSummarize": to_summarize,
            "turnPrefixMessages": turn_prefix, "isSplitTurn": cut["isSplitTurn"],
            "tokensBefore": tokens_before, "previousSummary": previous_summary,
            "fileOps": file_ops, "settings": settings}


def compact(preparation: dict, llm_fn, model_max_tokens: int,
            custom_instructions: str | None = None,
            latest_plan: dict | None = None) -> tuple[str, dict]:
    """pi compact：生成摘要（split turn 时前缀单独总结再并入），尾部附文件清单与最新执行计划。
    llm_fn(prompt_text, max_tokens) -> (text, usage|None)。返回 (summary, details)。"""
    reserve = preparation["settings"]["reserveTokens"]
    if preparation["isSplitTurn"] and preparation["turnPrefixMessages"]:
        history_text = "No prior history."
        if preparation["messagesToSummarize"]:
            history_text = _generate_summary(
                preparation["messagesToSummarize"], llm_fn, reserve, model_max_tokens,
                custom_instructions, preparation["previousSummary"])[0]
        prefix_text = _generate_turn_prefix(
            preparation["turnPrefixMessages"], llm_fn, reserve, model_max_tokens)[0]
        summary = f"{history_text}\n\n---\n\n**Turn Context (split turn):**\n\n{prefix_text}"
    else:
        summary = _generate_summary(
            preparation["messagesToSummarize"], llm_fn, reserve, model_max_tokens,
            custom_instructions, preparation["previousSummary"])[0]
    read_files, modified_files = compute_file_lists(preparation["fileOps"])
    summary += format_file_operations(read_files, modified_files)
    plan_rec = compact_plan_record(latest_plan)
    if plan_rec:
        summary += format_plan_snapshot(plan_rec)
    details: dict = {"readFiles": read_files, "modifiedFiles": modified_files}
    if plan_rec:
        details["latestPlan"] = plan_rec
    return summary, details


def compaction_summary_message(summary: str) -> dict:
    """摘要入上下文的消息形式（pi convertToLlm: compactionSummary → user 消息）。"""
    return {"role": "user", "_compaction": True,
            "content": COMPACTION_SUMMARY_PREFIX + summary + COMPACTION_SUMMARY_SUFFIX}
